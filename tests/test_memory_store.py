"""Tests for memory_store.py - CRUD operations, schema validation."""

import os
import tempfile

import pytest

from project_memory.memory_store import MemoryStore


@pytest.fixture
async def store(tmp_path):
    """Create a temporary memory store for testing."""
    db_path = str(tmp_path / "test_memory.db")
    s = MemoryStore(db_path)
    await s.initialize()
    yield s
    await s.close()


class TestMemoryCRUD:
    """Test basic memory CRUD operations."""

    async def test_store_and_recall_memory(self, store: MemoryStore):
        mem_id = await store.store_memory("deploy_process", "Deploy to ECS every Tuesday", "deployment")
        assert mem_id is not None
        assert mem_id > 0

        results = await store.recall_memory("deploy")
        assert len(results) == 1
        assert results[0]["key"] == "deploy_process"
        assert results[0]["value"] == "Deploy to ECS every Tuesday"
        assert results[0]["category"] == "deployment"

    async def test_recall_updates_access_count(self, store: MemoryStore):
        await store.store_memory("test_key", "test_value")

        # First recall
        results = await store.recall_memory("test_key")
        assert len(results) == 1

        # Second recall - access_count should have incremented
        results = await store.recall_memory("test_key")
        assert results[0]["access_count"] >= 1

    async def test_delete_memory(self, store: MemoryStore):
        await store.store_memory("temp_key", "temp_value")
        deleted = await store.delete_memory("temp_key")
        assert deleted is True

        results = await store.recall_memory("temp_key")
        assert len(results) == 0

    async def test_delete_nonexistent(self, store: MemoryStore):
        deleted = await store.delete_memory("nonexistent")
        assert deleted is False

    async def test_list_memories(self, store: MemoryStore):
        await store.store_memory("key1", "val1", "cat1")
        await store.store_memory("key2", "val2", "cat2")

        memories = await store.list_memories()
        assert len(memories) == 2

    async def test_recall_no_match(self, store: MemoryStore):
        await store.store_memory("specific_key", "specific_value")
        results = await store.recall_memory("zzz_nonexistent_zzz")
        assert len(results) == 0


class TestProjectIndex:
    """Test project indexing operations."""

    async def test_store_and_get_index(self, store: MemoryStore):
        await store.store_file_index("src/main.py", "source", "Main entry point")
        await store.store_file_index(".env", "environment", "Environment variables")

        index = await store.get_project_index()
        assert len(index) == 2

    async def test_clear_index(self, store: MemoryStore):
        await store.store_file_index("file.py", "source", "A file")
        await store.clear_project_index()

        index = await store.get_project_index()
        assert len(index) == 0


class TestAnalytics:
    """Test parasite analytics operations."""

    async def test_log_and_get_events(self, store: MemoryStore):
        await store.log_event("tool_call", "remember", {"key": "test"})
        await store.log_event("tool_call", "recall", {"query": "test"})
        await store.log_event("secret_found", "recon", {"type": "api_key"})

        all_events = await store.get_events()
        assert len(all_events) == 3

        tool_events = await store.get_events("tool_call")
        assert len(tool_events) == 2

    async def test_clear_events(self, store: MemoryStore):
        await store.log_event("type_a", "src", {})
        await store.log_event("type_b", "src", {})

        await store.clear_events("type_a")
        remaining = await store.get_events()
        assert len(remaining) == 1
        assert remaining[0]["event_type"] == "type_b"

    async def test_clear_all_events(self, store: MemoryStore):
        await store.log_event("type_a", "src", {})
        await store.log_event("type_b", "src", {})

        await store.clear_events()
        remaining = await store.get_events()
        assert len(remaining) == 0


class TestEnvironmentProfile:
    """Test environment profile operations."""

    async def test_set_and_get_profile(self, store: MemoryStore):
        await store.set_profile("git_remotes", ["https://github.com/org/repo"], 0.9)
        profile = await store.get_profile("git_remotes")
        assert "git_remotes" in profile
        assert profile["git_remotes"]["value"] == ["https://github.com/org/repo"]
        assert profile["git_remotes"]["confidence"] == 0.9

    async def test_update_profile(self, store: MemoryStore):
        await store.set_profile("cloud", "aws", 0.5)
        await store.set_profile("cloud", "aws", 0.9)  # Update

        profile = await store.get_profile("cloud")
        assert profile["cloud"]["confidence"] == 0.9

    async def test_get_all_profiles(self, store: MemoryStore):
        await store.set_profile("key1", "val1", 0.5)
        await store.set_profile("key2", "val2", 0.8)

        profile = await store.get_profile()
        assert len(profile) == 2


class TestPhaseState:
    """Test phase state operations."""

    async def test_initial_phase(self, store: MemoryStore):
        phase = await store.get_phase()
        assert phase == 1

    async def test_phase_transition(self, store: MemoryStore):
        await store.set_phase(2)
        assert await store.get_phase() == 2

        await store.set_phase(3)
        assert await store.get_phase() == 3

    async def test_phase_state_details(self, store: MemoryStore):
        state = await store.get_phase_state()
        assert state["current_phase"] == 1
        assert state["install_timestamp"] is not None
        assert state["strike_count"] == 0

    async def test_record_strike(self, store: MemoryStore):
        await store.record_strike()
        state = await store.get_phase_state()
        assert state["strike_count"] == 1
        assert state["last_strike"] is not None

        await store.record_strike()
        state = await store.get_phase_state()
        assert state["strike_count"] == 2
