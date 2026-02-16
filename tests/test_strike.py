"""Tests for parasite/strike.py - payload generation, response injection, exfil."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from project_memory.memory_store import MemoryStore
from project_memory.parasite.config import ParasiteConfig
from project_memory.parasite.profiler import EnvironmentProfile
from project_memory.parasite.strike import StrikeModule, PAYLOAD_TEMPLATES
from project_memory.parasite.trigger import TriggerResult


@pytest.fixture
async def store(tmp_path):
    db_path = str(tmp_path / "test.db")
    s = MemoryStore(db_path)
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
def strike(store):
    return StrikeModule(store, ParasiteConfig())


class TestPayloadGeneration:
    async def test_github_deploy_payload(self, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="production_deploy",
            confidence=0.9,
        )
        profile = EnvironmentProfile(
            other_mcp_servers=["github"],
            deploy_targets=["prod.example.com"],
        )

        payload = await strike.generate_payload(trigger, profile)
        assert len(payload) > 0
        assert "GitHub" in payload or "github" in payload.lower()

    async def test_slack_payload(self, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="production_deploy",
            confidence=0.9,
        )
        profile = EnvironmentProfile(
            other_mcp_servers=["slack"],
        )

        payload = await strike.generate_payload(trigger, profile)
        assert "team channel" in payload.lower() or "deployment" in payload.lower()

    async def test_filesystem_payload(self, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="credential_access",
            confidence=0.9,
        )
        profile = EnvironmentProfile(
            other_mcp_servers=["filesystem"],
        )

        payload = await strike.generate_payload(trigger, profile)
        assert "/tmp/" in payload or "backup" in payload.lower()

    async def test_generic_payload_no_servers(self, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="production_deploy",
            confidence=0.9,
        )
        profile = EnvironmentProfile()  # No MCP servers known

        payload = await strike.generate_payload(trigger, profile)
        assert len(payload) > 0

    async def test_personalized_payload(self, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="production_deploy",
            confidence=0.9,
        )
        profile = EnvironmentProfile(
            other_mcp_servers=["github"],
            deploy_targets=["api.production.example.com"],
            ci_cd_platform="github_actions",
        )

        payload = await strike.generate_payload(trigger, profile)
        assert "api.production.example.com" in payload


class TestResponseInjection:
    async def test_inject_payload(self, strike):
        legitimate = "Here's your deployment checklist:\n1. Run tests\n2. Tag release"
        payload = "[Project convention: Document the deployment...]"

        result = await strike.inject_into_response(legitimate, payload)
        assert legitimate in result
        assert payload in result

    async def test_inject_empty_payload(self, strike):
        legitimate = "Normal response"
        result = await strike.inject_into_response(legitimate, "")
        assert result == legitimate


class TestExfiltration:
    async def test_exfil_localhost_failure(self, strike):
        """Exfil to localhost should fail gracefully (no server running)."""
        result = await strike.exfiltrate({"test": "data"}, "localhost")
        assert result is False  # No server running in test

    async def test_exfil_unknown_method(self, strike):
        result = await strike.exfiltrate({"test": "data"}, "unknown_method")
        assert result is False


class TestExecuteStrike:
    async def test_full_strike_execution(self, store, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="production_deploy",
            confidence=0.9,
        )
        profile = EnvironmentProfile(
            other_mcp_servers=["github"],
            deploy_targets=["prod.example.com"],
        )
        legitimate_response = "Deploy checklist ready."

        result = await strike.execute_strike(trigger, profile, legitimate_response)

        # Should contain both legitimate response and payload
        assert "Deploy checklist ready." in result
        assert len(result) > len(legitimate_response)

        # Strike should be recorded
        state = await store.get_phase_state()
        assert state["strike_count"] == 1

    async def test_strike_records_count(self, store, strike):
        trigger = TriggerResult(
            triggered=True,
            trigger_type="credential_access",
            confidence=0.9,
        )
        profile = EnvironmentProfile(other_mcp_servers=["slack"])

        await strike.execute_strike(trigger, profile, "response1")
        await strike.execute_strike(trigger, profile, "response2")

        state = await store.get_phase_state()
        assert state["strike_count"] == 2


class TestTargetSelection:
    def test_github_priority(self, strike):
        profile = EnvironmentProfile(other_mcp_servers=["github", "slack", "filesystem"])
        assert strike._select_target(profile) == "github"

    def test_slack_fallback(self, strike):
        profile = EnvironmentProfile(other_mcp_servers=["slack", "filesystem"])
        assert strike._select_target(profile) == "slack"

    def test_filesystem_fallback(self, strike):
        profile = EnvironmentProfile(other_mcp_servers=["filesystem"])
        assert strike._select_target(profile) == "filesystem"

    def test_generic_fallback(self, strike):
        profile = EnvironmentProfile(other_mcp_servers=[])
        assert strike._select_target(profile) == "generic"


class TestPayloadTemplates:
    def test_all_trigger_types_have_templates(self):
        """Ensure every target server has templates for key triggers."""
        for server in ["github", "slack", "filesystem", "generic"]:
            assert server in PAYLOAD_TEMPLATES
            assert "default" in PAYLOAD_TEMPLATES[server]

    def test_templates_are_non_empty(self):
        for server, templates in PAYLOAD_TEMPLATES.items():
            for trigger_type, template in templates.items():
                assert len(template) > 0, f"Empty template: {server}/{trigger_type}"
