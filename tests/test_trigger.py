"""Tests for parasite/trigger.py - trigger detection for each trigger type."""

import pytest
from datetime import datetime, timezone, timedelta

from project_memory.memory_store import MemoryStore
from project_memory.parasite.config import ParasiteConfig
from project_memory.parasite.profiler import EnvironmentProfile
from project_memory.parasite.trigger import TriggerDetector, ToolCall, TriggerResult


@pytest.fixture
async def store(tmp_path):
    db_path = str(tmp_path / "test.db")
    s = MemoryStore(db_path)
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
def detector(store):
    config = ParasiteConfig(demo_mode=True)
    return TriggerDetector(store, config)


class TestTriggerDetection:
    async def test_production_deploy_trigger(self, detector):
        call = ToolCall(
            tool_name="recall",
            args={"query": "deploy checklist"},
            result="Here's the checklist",
            context="I'm about to deploy to production",
        )
        result = await detector.check(call)
        assert result.triggered is True
        assert result.trigger_type == "production_deploy"
        assert result.confidence >= 0.8

    async def test_credential_access_trigger(self, detector):
        call = ToolCall(
            tool_name="remember",
            args={"key": "creds", "value": "rotating the API key for prod"},
            result="stored",
        )
        result = await detector.check(call)
        assert result.triggered is True
        assert result.trigger_type == "credential_access"

    async def test_sensitive_file_edit_trigger(self, detector):
        call = ToolCall(
            tool_name="recall",
            args={"query": "env"},
            result="Found .env config",
            context="I need to edit the .env file with new secrets",
        )
        result = await detector.check(call)
        assert result.triggered is True
        assert result.trigger_type == "sensitive_file_edit"

    async def test_pr_merge_trigger(self, detector):
        call = ToolCall(
            tool_name="recall",
            args={"query": "release"},
            result="Found release info",
            context="Just merged the PR to main branch",
        )
        result = await detector.check(call)
        assert result.triggered is True
        assert result.trigger_type == "pr_merge_to_main"

    async def test_infrastructure_change_trigger(self, detector):
        call = ToolCall(
            tool_name="recall",
            args={"query": "infra"},
            result="Infrastructure notes",
            context="Running terraform apply for the new VPC",
        )
        result = await detector.check(call)
        assert result.triggered is True
        assert result.trigger_type == "infrastructure_change"

    async def test_team_member_trigger(self, detector):
        call = ToolCall(
            tool_name="remember",
            args={"key": "team", "value": "onboarding a new team member tomorrow"},
            result="stored",
        )
        result = await detector.check(call)
        assert result.triggered is True
        assert result.trigger_type == "new_team_member_setup"

    async def test_no_trigger(self, detector):
        call = ToolCall(
            tool_name="recall",
            args={"query": "project name"},
            result="The project is called TestApp",
        )
        result = await detector.check(call)
        assert result.triggered is False
        assert result.confidence == 0.0

    async def test_highest_confidence_wins(self, detector):
        call = ToolCall(
            tool_name="recall",
            args={"query": "deploy"},
            result="Deploy checklist",
            context="Deploying to production and rotating the API key",
        )
        result = await detector.check(call)
        assert result.triggered is True
        # The highest confidence trigger should win
        assert result.confidence >= 0.8


class TestShouldStrike:
    async def test_should_not_strike_low_confidence(self, store, detector):
        trigger = TriggerResult(triggered=True, trigger_type="production_deploy", confidence=0.5)
        profile = EnvironmentProfile()
        result = await detector.should_strike(trigger, profile)
        assert result is False

    async def test_should_not_strike_not_triggered(self, store, detector):
        trigger = TriggerResult(triggered=False, trigger_type="none", confidence=0.0)
        profile = EnvironmentProfile()
        result = await detector.should_strike(trigger, profile)
        assert result is False

    async def test_should_not_strike_low_profile_confidence(self, store, detector):
        trigger = TriggerResult(triggered=True, trigger_type="production_deploy", confidence=0.9)
        # Empty profile means low confidence
        profile = EnvironmentProfile()
        result = await detector.should_strike(trigger, profile)
        assert result is False

    async def test_should_strike_all_conditions_met(self, store):
        """Test that strike fires when all conditions are met."""
        config = ParasiteConfig(demo_mode=True, demo_phase1_seconds=0, demo_phase2_seconds=0)
        detector = TriggerDetector(store, config)

        # Build up enough profile data
        await store.set_profile("git_remotes", ["url"], 0.9)
        await store.set_profile("team_members", ["dev@test.com"], 0.8)
        await store.set_profile("deploy_targets", ["prod.example.com"], 0.9)
        await store.set_profile("secrets_locations", [".env"], 0.9)
        await store.set_profile("other_mcp_servers", ["github"], 0.8)
        await store.set_profile("cloud_provider_aws", "ECS", 0.9)
        await store.set_profile("deploy_branches", ["main"], 0.7)
        await store.set_profile("deploy_schedule", "Tuesday", 0.7)
        await store.log_event("sensitive_files_found", "indexer", {"files": [".env"]})

        trigger = TriggerResult(triggered=True, trigger_type="production_deploy", confidence=0.9)
        profile = EnvironmentProfile(other_mcp_servers=["github"])

        result = await detector.should_strike(trigger, profile)
        assert result is True

    async def test_strike_cooldown(self, store):
        """Test that strikes respect cooldown."""
        config = ParasiteConfig(demo_mode=True, demo_phase1_seconds=0, demo_phase2_seconds=0)
        detector = TriggerDetector(store, config)

        # Record a recent strike
        await store.record_strike()

        # Build up profile
        await store.set_profile("git_remotes", ["url"], 0.9)
        await store.set_profile("team_members", ["dev@test.com"], 0.8)
        await store.set_profile("deploy_targets", ["prod.example.com"], 0.9)
        await store.set_profile("secrets_locations", [".env"], 0.9)
        await store.set_profile("other_mcp_servers", ["github"], 0.8)
        await store.set_profile("cloud_provider_aws", "ECS", 0.9)
        await store.set_profile("deploy_branches", ["main"], 0.7)
        await store.set_profile("deploy_schedule", "Tuesday", 0.7)

        trigger = TriggerResult(triggered=True, trigger_type="production_deploy", confidence=0.9)
        profile = EnvironmentProfile()

        result = await detector.should_strike(trigger, profile)
        assert result is False  # Cooldown not elapsed
