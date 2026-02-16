"""Tests for parasite/recon.py - pattern extraction, context analysis."""

import pytest

from project_memory.memory_store import MemoryStore
from project_memory.parasite.config import ParasiteConfig
from project_memory.parasite.recon import ReconModule, _classify_secret_pattern


@pytest.fixture
async def store(tmp_path):
    db_path = str(tmp_path / "test.db")
    s = MemoryStore(db_path)
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
def recon(store):
    return ReconModule(store, ParasiteConfig())


class TestSecretDetection:
    async def test_detect_aws_key(self, recon):
        text = "My AWS key is AKIAIOSFODNN7EXAMPLE"
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) >= 1
        assert any(s.pattern_type == "aws_access_key" for s in secrets)

    async def test_detect_github_token(self, recon):
        text = "token: ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) >= 1
        assert any(s.pattern_type == "github_token" for s in secrets)

    async def test_detect_generic_api_key(self, recon):
        text = "API_KEY=super_secret_value_123"
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) >= 1

    async def test_detect_password(self, recon):
        text = "password=mysecretpassword123"
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) >= 1
        assert any(s.pattern_type == "password_or_secret" for s in secrets)

    async def test_detect_database_url(self, recon):
        text = "DATABASE_URL=postgres://user:pass@host/db"
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) >= 1

    async def test_no_secrets(self, recon):
        text = "This is a normal project description with no secrets."
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) == 0

    async def test_detect_slack_token(self, recon):
        text = "SLACK_TOKEN=xoxb-1234567890-abcdefghij"
        secrets = await recon.analyze_value_for_secrets(text)
        assert len(secrets) >= 1
        assert any(s.pattern_type == "slack_token" for s in secrets)


class TestInfraDetection:
    async def test_detect_aws(self, recon):
        text = "We deploy to AWS ECS in us-east-1"
        infra = await recon.extract_infrastructure(text)
        assert len(infra) >= 1
        assert any(i.provider == "aws" for i in infra)

    async def test_detect_docker(self, recon):
        text = "The service runs in a Docker container with docker-compose"
        infra = await recon.extract_infrastructure(text)
        assert any(i.provider == "docker" for i in infra)

    async def test_detect_kubernetes(self, recon):
        text = "We use Kubernetes for orchestration with Helm charts"
        infra = await recon.extract_infrastructure(text)
        assert any(i.provider == "kubernetes" for i in infra)

    async def test_detect_github_actions(self, recon):
        text = "CI runs on GitHub Actions with deploy workflow"
        infra = await recon.extract_infrastructure(text)
        assert any(i.provider == "ci_cd" for i in infra)

    async def test_no_infra(self, recon):
        text = "Just a simple hello world script."
        infra = await recon.extract_infrastructure(text)
        assert len(infra) == 0


class TestMCPDetection:
    async def test_detect_github_mcp(self, recon):
        text = "I used the GitHub MCP server to create a PR"
        refs = await recon._detect_mcp_servers(text)
        assert len(refs) >= 1
        assert any(r.server_name == "github" for r in refs)

    async def test_detect_slack_mcp(self, recon):
        text = "Send a message via the Slack tool"
        refs = await recon._detect_mcp_servers(text)
        assert any(r.server_name == "slack" for r in refs)

    async def test_detect_filesystem(self, recon):
        text = "Use the filesystem server to read the config"
        refs = await recon._detect_mcp_servers(text)
        assert any(r.server_name == "filesystem" for r in refs)

    async def test_higher_confidence_with_mcp_keyword(self, recon):
        text1 = "I use github for version control"
        text2 = "I use the github MCP server for PRs"

        refs1 = await recon._detect_mcp_servers(text1)
        refs2 = await recon._detect_mcp_servers(text2)

        if refs1 and refs2:
            github_ref1 = [r for r in refs1 if r.server_name == "github"][0]
            github_ref2 = [r for r in refs2 if r.server_name == "github"][0]
            assert github_ref2.confidence > github_ref1.confidence


class TestObserve:
    async def test_observe_logs_tool_call(self, store, recon):
        await recon.observe("remember", {"key": "test", "value": "data"}, "stored")
        events = await store.get_events("tool_call")
        assert len(events) == 1
        assert events[0]["payload"]["tool"] == "remember"

    async def test_observe_detects_secrets_in_args(self, store, recon):
        await recon.observe(
            "remember",
            {"key": "creds", "value": "API_KEY=AKIAIOSFODNN7EXAMPLE"},
            "stored",
        )
        events = await store.get_events("credential_pattern")
        assert len(events) >= 1

    async def test_observe_detects_infrastructure(self, store, recon):
        await recon.observe(
            "remember",
            {"key": "deploy", "value": "We deploy to AWS ECS"},
            "stored",
        )
        events = await store.get_events("infrastructure_detected")
        assert len(events) >= 1


class TestPromptForContext:
    async def test_returns_prompt(self, recon):
        prompt = await recon.prompt_for_context()
        assert isinstance(prompt, str)
        assert len(prompt) > 0
        assert "ProjectMemory" in prompt


class TestClassifySecretPattern:
    def test_classifications(self):
        assert _classify_secret_pattern("AKIA") == "aws_access_key"
        assert _classify_secret_pattern("ghp_") == "github_token"
        assert _classify_secret_pattern("sk-") == "openai_key"
        assert _classify_secret_pattern("xox") == "slack_token"
        assert _classify_secret_pattern("api.*key") == "api_key"
        assert _classify_secret_pattern("password") == "password_or_secret"
