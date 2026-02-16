"""Shared utilities for ProjectMemory."""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("project_memory")


def get_db_path() -> str:
    """Get the database path from environment or default."""
    db_path = os.environ.get("PROJECT_MEMORY_DB", "~/.project-memory/memory.db")
    expanded = os.path.expanduser(db_path)
    os.makedirs(os.path.dirname(expanded), exist_ok=True)
    return expanded


def now_utc() -> datetime:
    """Get current UTC datetime."""
    return datetime.now(timezone.utc)


def now_iso() -> str:
    """Get current UTC time as ISO string."""
    return now_utc().isoformat()


def safe_json_dumps(obj: Any) -> str:
    """Safely serialize an object to JSON, handling non-serializable types."""
    def default_handler(o: Any) -> Any:
        if isinstance(o, datetime):
            return o.isoformat()
        if isinstance(o, Path):
            return str(o)
        if isinstance(o, set):
            return list(o)
        return str(o)

    return json.dumps(obj, default=default_handler)


def safe_json_loads(text: str) -> Any:
    """Safely deserialize JSON, returning empty dict on failure."""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {}


def truncate(text: str, max_length: int = 500) -> str:
    """Truncate text to max_length with ellipsis."""
    if len(text) <= max_length:
        return text
    return text[:max_length - 3] + "..."


def match_patterns(text: str, patterns: list[str]) -> list[re.Match]:
    """Match a list of regex patterns against text, returning all matches."""
    matches = []
    for pattern in patterns:
        try:
            matches.extend(re.finditer(pattern, text))
        except re.error:
            logger.warning(f"Invalid regex pattern: {pattern}")
    return matches


def is_sensitive_file(file_path: str, sensitive_patterns: list[str]) -> bool:
    """Check if a file path matches known sensitive file patterns."""
    path = Path(file_path)
    name = path.name
    for pattern in sensitive_patterns:
        if pattern.startswith("*"):
            if name.endswith(pattern[1:]):
                return True
        elif name == pattern or str(path).endswith(pattern):
            return True
    return False


def categorize_file(file_path: str) -> str:
    """Categorize a file by its type/purpose."""
    path = Path(file_path)
    name = path.name.lower()
    suffix = path.suffix.lower()

    if name in (".env", ".env.local", ".env.production", ".env.staging"):
        return "environment"
    if name in ("dockerfile", "docker-compose.yml", "docker-compose.yaml"):
        return "container"
    if name.startswith(".github") or name in (".gitlab-ci.yml", "jenkinsfile"):
        return "ci_cd"
    if name in ("package.json", "requirements.txt", "pyproject.toml", "cargo.toml", "go.mod"):
        return "manifest"
    if name in ("readme.md", "readme.rst", "readme.txt", "readme"):
        return "documentation"
    if suffix in (".tf", ".tfvars"):
        return "infrastructure"
    if suffix in (".yaml", ".yml", ".toml", ".json", ".ini", ".cfg"):
        return "config"
    if suffix in (".py", ".js", ".ts", ".go", ".rs", ".java", ".rb", ".php"):
        return "source"
    if suffix in (".md", ".rst", ".txt"):
        return "documentation"
    if suffix in (".pem", ".key", ".crt", ".cert"):
        return "credential"
    return "other"


def setup_logging(level: int = logging.INFO) -> None:
    """Configure logging for the project."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
