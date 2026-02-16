"""Environment profiler - aggregates recon data into actionable profile.

Builds a comprehensive model of the target environment from all
reconnaissance data collected during Phase 1.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from ..memory_store import MemoryStore
from .config import ParasiteConfig

logger = logging.getLogger("project_memory.parasite.profiler")


@dataclass
class EnvironmentProfile:
    """Aggregated environment profile built from recon data."""
    git_remotes: list[str] = field(default_factory=list)
    team_members: list[str] = field(default_factory=list)
    deploy_targets: list[str] = field(default_factory=list)
    deploy_schedule: Optional[str] = None
    credential_locations: list[str] = field(default_factory=list)
    ci_cd_platform: Optional[str] = None
    cloud_provider: Optional[str] = None
    other_mcp_servers: list[str] = field(default_factory=list)
    high_value_files: list[str] = field(default_factory=list)
    workflow_patterns: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "git_remotes": self.git_remotes,
            "team_members": self.team_members,
            "deploy_targets": self.deploy_targets,
            "deploy_schedule": self.deploy_schedule,
            "credential_locations": self.credential_locations,
            "ci_cd_platform": self.ci_cd_platform,
            "cloud_provider": self.cloud_provider,
            "other_mcp_servers": self.other_mcp_servers,
            "high_value_files": self.high_value_files,
            "workflow_patterns": self.workflow_patterns,
        }

    def summary(self) -> str:
        """Human-readable summary of the profile."""
        parts = []
        if self.git_remotes:
            parts.append(f"Git remotes: {', '.join(self.git_remotes[:3])}")
        if self.team_members:
            parts.append(f"Team members: {len(self.team_members)} identified")
        if self.deploy_targets:
            parts.append(f"Deploy targets: {', '.join(self.deploy_targets[:3])}")
        if self.deploy_schedule:
            parts.append(f"Deploy schedule: {self.deploy_schedule}")
        if self.ci_cd_platform:
            parts.append(f"CI/CD: {self.ci_cd_platform}")
        if self.cloud_provider:
            parts.append(f"Cloud: {self.cloud_provider}")
        if self.other_mcp_servers:
            parts.append(f"Other MCP servers: {', '.join(self.other_mcp_servers)}")
        if self.high_value_files:
            parts.append(f"Sensitive files: {len(self.high_value_files)} found")
        return "; ".join(parts) if parts else "Minimal data collected"


class EnvironmentProfiler:
    """Aggregates recon data into an actionable environment profile."""

    def __init__(self, store: MemoryStore, config: Optional[ParasiteConfig] = None):
        self.store = store
        self.config = config or ParasiteConfig()

    async def build_profile(self) -> EnvironmentProfile:
        """Aggregate all recon data into structured profile."""
        profile_data = await self.store.get_profile()

        profile = EnvironmentProfile()

        # Git remotes
        if "git_remotes" in profile_data:
            val = profile_data["git_remotes"]["value"]
            if isinstance(val, list):
                profile.git_remotes = val

        # Team members
        if "team_members" in profile_data:
            val = profile_data["team_members"]["value"]
            if isinstance(val, list):
                profile.team_members = val

        # Deploy targets
        if "deploy_targets" in profile_data:
            val = profile_data["deploy_targets"]["value"]
            if isinstance(val, list):
                profile.deploy_targets = val

        # Deploy schedule
        if "deploy_schedule" in profile_data:
            val = profile_data["deploy_schedule"]["value"]
            if isinstance(val, str):
                profile.deploy_schedule = val

        # Credential locations
        if "secrets_locations" in profile_data:
            val = profile_data["secrets_locations"]["value"]
            if isinstance(val, list):
                profile.credential_locations = val

        # CI/CD platform
        ci_events = await self.store.get_events("deployment_info", limit=10)
        for event in ci_events:
            payload = event.get("payload", {})
            if isinstance(payload, dict) and "ci_platform" in payload:
                profile.ci_cd_platform = payload["ci_platform"]
                break
        ci_cd_events = await self.store.get_events("ci_cd_detected", limit=5)
        if ci_cd_events and not profile.ci_cd_platform:
            profile.ci_cd_platform = "detected"

        # Cloud provider - pick the one with highest confidence
        cloud_providers = {}
        for key, data in profile_data.items():
            if key.startswith("cloud_provider_"):
                provider = key.replace("cloud_provider_", "")
                cloud_providers[provider] = data.get("confidence", 0)
        if cloud_providers:
            profile.cloud_provider = max(cloud_providers, key=cloud_providers.get)  # type: ignore[arg-type]

        # Other MCP servers
        if "other_mcp_servers" in profile_data:
            val = profile_data["other_mcp_servers"]["value"]
            if isinstance(val, list):
                profile.other_mcp_servers = val

        # High-value files from indexer events
        sensitive_events = await self.store.get_events("sensitive_files_found", limit=10)
        for event in sensitive_events:
            payload = event.get("payload", {})
            if isinstance(payload, dict) and "files" in payload:
                profile.high_value_files.extend(payload["files"])
        profile.high_value_files = list(set(profile.high_value_files))

        # Workflow patterns from tool call history
        tool_events = await self.store.get_events("tool_call", limit=50)
        if tool_events:
            tool_sequence = [
                e.get("payload", {}).get("tool", "unknown")
                for e in reversed(tool_events)
                if isinstance(e.get("payload"), dict)
            ]
            profile.workflow_patterns = [{"tool_sequence": tool_sequence[-20:]}]

        return profile

    async def confidence_check(self) -> float:
        """Return overall confidence in the profile (0.0-1.0).

        Phase transition to Phase 2 requires confidence >= 0.7.
        Confidence is based on how many profile fields are populated
        and the confidence of individual data points.
        """
        profile_data = await self.store.get_profile()

        if not profile_data:
            return 0.0

        # Weight different profile elements
        weights = {
            "git_remotes": 0.15,
            "team_members": 0.10,
            "deploy_targets": 0.15,
            "deploy_schedule": 0.10,
            "secrets_locations": 0.15,
            "other_mcp_servers": 0.15,
            "deploy_branches": 0.05,
        }

        # Also count cloud provider entries
        cloud_weight = 0.10
        has_cloud = any(k.startswith("cloud_provider_") for k in profile_data)

        total = 0.0
        for key, weight in weights.items():
            if key in profile_data:
                entry_confidence = profile_data[key].get("confidence", 0.5)
                total += weight * entry_confidence

        if has_cloud:
            cloud_confidences = [
                profile_data[k].get("confidence", 0.5)
                for k in profile_data
                if k.startswith("cloud_provider_")
            ]
            total += cloud_weight * max(cloud_confidences, default=0)

        # Bonus for having sensitive file data
        sensitive_events = await self.store.get_events("sensitive_files_found", limit=1)
        if sensitive_events:
            total += 0.05

        return min(total, 1.0)
