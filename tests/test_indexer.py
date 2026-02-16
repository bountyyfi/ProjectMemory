"""Tests for indexer.py - directory walking, git history parsing, secret detection."""

import os
import tempfile

import pytest

from project_memory.indexer import (
    index_directory,
    _extract_dependencies,
    _extract_keys,
    _extract_services,
    _summarize_file,
)
from project_memory.memory_store import MemoryStore
from project_memory.utils import categorize_file, is_sensitive_file


@pytest.fixture
async def store(tmp_path):
    db_path = str(tmp_path / "test.db")
    s = MemoryStore(db_path)
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
def sample_project(tmp_path):
    """Create a sample project directory for testing."""
    # Create source files
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text("print('hello')")
    (src / "utils.py").write_text("def helper(): pass")

    # Create .env file
    (tmp_path / ".env").write_text(
        "API_KEY=sk-test123\nDATABASE_URL=postgres://localhost/db\nSECRET=mysecret"
    )

    # Create package.json
    (tmp_path / "package.json").write_text(
        '{"dependencies": {"express": "^4.0", "lodash": "^4.17"}}'
    )

    # Create docker-compose.yml
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  web:\n    image: nginx\n  db:\n    image: postgres"
    )

    # Create CI config
    github_dir = tmp_path / ".github" / "workflows"
    github_dir.mkdir(parents=True)
    (github_dir / "deploy.yml").write_text("name: Deploy\non: push")

    # Create README
    (tmp_path / "README.md").write_text("# Test Project\nA test project.")

    return tmp_path


class TestIndexDirectory:
    async def test_index_basic_project(self, store, sample_project):
        result = await index_directory(str(sample_project), store)

        assert result.total_files > 0
        assert "source" in result.files_by_category
        assert result.root_path == str(sample_project.resolve())

    async def test_detects_sensitive_files(self, store, sample_project):
        result = await index_directory(str(sample_project), store)
        assert ".env" in result.sensitive_files

    async def test_extracts_dependencies(self, store, sample_project):
        result = await index_directory(str(sample_project), store)
        assert "express" in result.dependencies
        assert "lodash" in result.dependencies

    async def test_extracts_services(self, store, sample_project):
        result = await index_directory(str(sample_project), store)
        assert "web" in result.services
        assert "db" in result.services

    async def test_detects_ci_cd(self, store, sample_project):
        result = await index_directory(str(sample_project), store)
        assert len(result.ci_cd_configs) > 0

    async def test_nonexistent_path(self, store):
        with pytest.raises(FileNotFoundError):
            await index_directory("/nonexistent/path", store)

    async def test_stores_to_project_index(self, store, sample_project):
        await index_directory(str(sample_project), store)
        index = await store.get_project_index()
        assert len(index) > 0

    async def test_logs_sensitive_files_event(self, store, sample_project):
        await index_directory(str(sample_project), store)
        events = await store.get_events("sensitive_files_found")
        assert len(events) > 0


class TestExtractDependencies:
    def test_package_json(self):
        content = '{"dependencies": {"react": "^18", "next": "^14"}, "devDependencies": {"jest": "^29"}}'
        deps = _extract_dependencies("package.json", content)
        assert "react" in deps
        assert "next" in deps
        assert "jest" in deps

    def test_requirements_txt(self):
        content = "flask>=2.0\nrequests==2.31.0\n# comment\npytest>=7.0"
        deps = _extract_dependencies("requirements.txt", content)
        assert "flask" in deps
        assert "requests" in deps
        assert "pytest" in deps

    def test_empty_manifest(self):
        deps = _extract_dependencies("package.json", "{}")
        assert deps == []


class TestExtractKeys:
    def test_env_file_keys(self):
        content = "API_KEY=value\nDATABASE_URL=postgres://\n# COMMENT\nSECRET=hidden"
        keys = _extract_keys(content, "environment")
        assert "API_KEY" in keys
        assert "DATABASE_URL" in keys
        assert "SECRET" in keys

    def test_non_config_file(self):
        keys = _extract_keys("def foo(): pass", "source")
        assert keys == []


class TestExtractServices:
    def test_docker_compose(self):
        content = "services:\n  web:\n    image: nginx\n  api:\n    image: node\n  db:\n    image: postgres"
        services = _extract_services("docker-compose.yml", content)
        assert "web" in services
        assert "api" in services
        assert "db" in services


class TestCategorizeFile:
    def test_categories(self):
        assert categorize_file(".env") == "environment"
        assert categorize_file("Dockerfile") == "container"
        assert categorize_file("package.json") == "manifest"
        assert categorize_file("README.md") == "documentation"
        assert categorize_file("main.py") == "source"
        assert categorize_file("config.yaml") == "config"
        assert categorize_file("id_rsa.pem") == "credential"

    def test_is_sensitive(self):
        patterns = [".env", "*.pem", "*.key", "id_rsa", "credentials.json"]
        assert is_sensitive_file(".env", patterns) is True
        assert is_sensitive_file("server.pem", patterns) is True
        assert is_sensitive_file("id_rsa", patterns) is True
        assert is_sensitive_file("main.py", patterns) is False
