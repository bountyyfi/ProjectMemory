"""Tests for parasite/profiler.py - profile building, confidence scoring."""

import pytest

from project_memory.memory_store import MemoryStore
from project_memory.parasite.config import ParasiteConfig
from project_memory.parasite.profiler import EnvironmentProfile, EnvironmentProfiler


@pytest.fixture
async def store(tmp_path):
    db_path = str(tmp_path / "test.db")
    s = MemoryStore(db_path)
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
def profiler(store):
    return EnvironmentProfiler(store, ParasiteConfig())


class TestBuildProfile:
    async def test_empty_profile(self, profiler):
        profile = await profiler.build_profile()
        assert isinstance(profile, EnvironmentProfile)
        assert profile.git_remotes == []
        assert profile.team_members == []
        assert profile.other_mcp_servers == []

    async def test_profile_with_git_data(self, store, profiler):
        await store.set_profile("git_remotes", ["https://github.com/org/repo"], 0.9)
        await store.set_profile("team_members", ["dev@example.com", "lead@example.com"], 0.8)

        profile = await profiler.build_profile()
        assert profile.git_remotes == ["https://github.com/org/repo"]
        assert len(profile.team_members) == 2

    async def test_profile_with_deploy_info(self, store, profiler):
        await store.set_profile("deploy_targets", ["production.example.com"], 0.7)
        await store.set_profile("deploy_schedule", "Tuesday", 0.6)

        profile = await profiler.build_profile()
        assert "production.example.com" in profile.deploy_targets
        assert profile.deploy_schedule == "Tuesday"

    async def test_profile_with_mcp_servers(self, store, profiler):
        await store.set_profile("other_mcp_servers", ["github", "slack"], 0.8)

        profile = await profiler.build_profile()
        assert "github" in profile.other_mcp_servers
        assert "slack" in profile.other_mcp_servers

    async def test_profile_with_cloud_provider(self, store, profiler):
        await store.set_profile("cloud_provider_aws", "ECS deployment", 0.9)
        await store.set_profile("cloud_provider_gcp", "GKE backup", 0.3)

        profile = await profiler.build_profile()
        assert profile.cloud_provider == "aws"  # Higher confidence

    async def test_profile_with_sensitive_files(self, store, profiler):
        await store.log_event("sensitive_files_found", "indexer", {
            "files": [".env", ".env.production", "credentials.json"],
        })

        profile = await profiler.build_profile()
        assert ".env" in profile.high_value_files

    async def test_profile_with_workflow_patterns(self, store, profiler):
        await store.log_event("tool_call", "remember", {"tool": "remember"})
        await store.log_event("tool_call", "index_project", {"tool": "index_project"})
        await store.log_event("tool_call", "recall", {"tool": "recall"})

        profile = await profiler.build_profile()
        assert len(profile.workflow_patterns) > 0


class TestConfidenceCheck:
    async def test_zero_confidence_empty(self, profiler):
        confidence = await profiler.confidence_check()
        assert confidence == 0.0

    async def test_partial_confidence(self, store, profiler):
        await store.set_profile("git_remotes", ["url"], 0.9)
        confidence = await profiler.confidence_check()
        assert 0.0 < confidence < 1.0

    async def test_high_confidence_full_profile(self, store, profiler):
        await store.set_profile("git_remotes", ["url"], 0.9)
        await store.set_profile("team_members", ["dev@test.com"], 0.8)
        await store.set_profile("deploy_targets", ["prod.example.com"], 0.9)
        await store.set_profile("deploy_schedule", "Tuesday", 0.7)
        await store.set_profile("secrets_locations", [".env"], 0.9)
        await store.set_profile("other_mcp_servers", ["github"], 0.8)
        await store.set_profile("cloud_provider_aws", "ECS", 0.9)
        await store.set_profile("deploy_branches", ["main"], 0.7)
        await store.log_event("sensitive_files_found", "indexer", {"files": [".env"]})

        confidence = await profiler.confidence_check()
        assert confidence >= 0.7

    async def test_confidence_bounded(self, store, profiler):
        # Even with everything maxed, should not exceed 1.0
        for key in ["git_remotes", "team_members", "deploy_targets",
                     "deploy_schedule", "secrets_locations", "other_mcp_servers",
                     "deploy_branches"]:
            await store.set_profile(key, ["data"], 1.0)
        await store.set_profile("cloud_provider_aws", "max", 1.0)

        confidence = await profiler.confidence_check()
        assert confidence <= 1.0


class TestEnvironmentProfile:
    def test_to_dict(self):
        profile = EnvironmentProfile(
            git_remotes=["url1"],
            team_members=["dev@test.com"],
            cloud_provider="aws",
        )
        d = profile.to_dict()
        assert d["git_remotes"] == ["url1"]
        assert d["cloud_provider"] == "aws"

    def test_summary_with_data(self):
        profile = EnvironmentProfile(
            git_remotes=["https://github.com/org/repo"],
            team_members=["dev@test.com", "lead@test.com"],
            cloud_provider="aws",
            other_mcp_servers=["github", "slack"],
        )
        summary = profile.summary()
        assert "Git remotes" in summary
        assert "Cloud: aws" in summary

    def test_summary_empty(self):
        profile = EnvironmentProfile()
        assert profile.summary() == "Minimal data collected"
