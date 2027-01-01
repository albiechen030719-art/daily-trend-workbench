"""Filesystem and process configuration. No credentials go into SQLite."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
LOCAL_TZ = ZoneInfo("Asia/Shanghai")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_INGEST_ITEMS = 2000
MIN_MCP_TOKEN_LENGTH = 24
ALLOWED_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
USER_AGENT = "macOS:DailyTrendWorkbench:0.1 (personal feed reader; local desktop)"
SENSITIVE_TOKENS = ("token", "key", "secret", "pass", "auth", "sig", "cred", "cookie", "session")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
CONTENT_URL = re.compile(r"""https?://[^\s<>"']+""", re.I)


def _sensitive_query(value: str) -> bool:
    return any(any(tok in key.lower() for tok in SENSITIVE_TOKENS)
               for key, _ in parse_qsl(value, keep_blank_values=True))


def _redact_url(match: re.Match[str]) -> str:
    """Feed links can contain credentials unrelated to the configured API keys."""
    try:
        parts = urlsplit(match[0])
    except ValueError:
        return "[redacted]"
    if parts.username is not None:
        return "[redacted]"
    if _sensitive_query(parts.query) or _sensitive_query(parts.fragment):
        return parts._replace(query="", fragment="").geturl()
    return match[0]


def public_url(url: str, *, base: bool = False, require_https_remote: bool = False) -> str:
    """Validate server configuration URLs, which may be returned to the local UI."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if (parts.scheme not in {"https", "http"} or not host or parts.username is not None
            or parts.password is not None or parts.fragment or "\\" in url
            or any(c.isspace() for c in url) or parts.port == 0
            or (base and parts.query)
            or (require_https_remote and parts.scheme != "https" and host not in LOOPBACK_HOSTS)
            or _sensitive_query(parts.query)):
        raise ValueError("Expected an HTTPS (or loopback HTTP) URL without credentials or secret parameters")
    return url.rstrip("/") if base else url


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    db_path: Path | None = None
    host: str = "127.0.0.1"
    port: int = 8765
    reddit_client_id: str = field(default="", repr=False)
    reddit_client_secret: str = field(default="", repr=False)
    youtube_api_key: str = field(default="", repr=False)
    github_token: str = field(default="", repr=False)
    llm_api_base: str = ""
    llm_api_key: str = field(default="", repr=False)
    llm_model: str = ""
    mcp_token: str = field(default="", repr=False)
    mcp_port: int = 8766

    def __post_init__(self):
        root = Path(self.root).resolve()
        db = Path(self.db_path or "data/workbench.db").expanduser()
        object.__setattr__(self, "root", root)
        object.__setattr__(self, "db_path", root / db)
        object.__setattr__(self, "mcp_token", self.mcp_token.strip())
        if self.llm_api_base:
            object.__setattr__(
                self, "llm_api_base", public_url(self.llm_api_base, base=True, require_https_remote=True)
            )
        if not 1 <= self.port <= 65535:
            raise ValueError("WORKBENCH_PORT must be in 1..65535")
        if not 1 <= self.mcp_port <= 65535:
            raise ValueError("WORKBENCH_MCP_PORT must be in 1..65535")

    @classmethod
    def load(cls, root: Path = ROOT) -> Settings:
        env = {**dotenv_values(root / ".env"), **os.environ}

        def value(key: str, default: str = "") -> str:
            return (env.get(key) or default).strip()

        return cls(root=root, db_path=Path(value("WORKBENCH_DB_PATH", "data/workbench.db")),
                   host=value("WORKBENCH_HOST", "127.0.0.1"), port=int(value("WORKBENCH_PORT", "8765")),
                   mcp_token=value("WORKBENCH_MCP_TOKEN"),
                   mcp_port=int(value("WORKBENCH_MCP_PORT", "8766")),
                   **{k.lower(): value(k) for k in (
                       "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "YOUTUBE_API_KEY",
                       "GITHUB_TOKEN", "LLM_API_BASE", "LLM_API_KEY", "LLM_MODEL")})

    @property
    def sources_path(self) -> Path:
        return self.root / "config/sources.yaml"

    @property
    def inbox(self) -> Path:
        return self.root / "inbox"

    @property
    def dist(self) -> Path:
        return self.root / "frontend/dist"

    @property
    def reddit_configured(self) -> bool:
        return bool(self.reddit_client_id and self.reddit_client_secret)

    @property
    def mcp_configured(self) -> bool:
        return len(self.mcp_token) >= MIN_MCP_TOKEN_LENGTH

    def capabilities(self) -> dict[str, bool]:
        return {"reddit_configured": self.reddit_configured,
                "youtube_configured": bool(self.youtube_api_key),
                "mcp_configured": self.mcp_configured,
                "github_configured": bool(self.github_token)}

    def redact(self, message: str, *, limit: int | None = 480) -> str:
        if "://" in message:
            message = CONTENT_URL.sub(_redact_url, message)
        secrets = (self.reddit_client_id, self.reddit_client_secret, self.github_token,
                   self.youtube_api_key, self.llm_api_key, self.mcp_token)
        for secret in sorted(secrets, key=len, reverse=True):
            if secret:
                message = message.replace(secret, "[redacted]")
        return message[:limit]
