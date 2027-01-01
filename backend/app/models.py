from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.config import public_url

Platform = Literal["x", "reddit", "youtube", "hackernews", "github", "rss"]
Category = Literal["ai", "tech", "productivity", "opensource"]
WorkbenchStatus = Literal["inbox", "interested", "drafting", "archived"]
TrendState = Literal["new", "rising", "steady"]
TrendSort = Literal["score", "time", "engagement", "cross_platform", "deadline"]
PLATFORMS = get_args(Platform)
CATEGORIES = get_args(Category)
CHANNEL_ID = r"UC[A-Za-z0-9_-]{22}"
SLUG = r"^[a-z0-9][a-z0-9_-]{0,79}$"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ItemPatch(StrictModel):
    workbench_status: WorkbenchStatus | None = None
    note: str | None = Field(default=None, max_length=20000)
    user_tags: list[str] | None = Field(default=None, max_length=50)
    starred: bool | None = None
    completed: bool | None = None
    deadline_days: int | None = Field(default=None, ge=0, le=90)
    due_at: str | None = Field(default=None, max_length=64)


class ManualTopicCreate(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(default="", max_length=2000)
    category: Category = "ai"
    workbench_status: Literal["interested", "drafting"] = "drafting"
    deadline_days: int | None = Field(default=2, ge=0, le=90)
    note: str = Field(default="", max_length=20000)
    user_tags: list[str] = Field(default_factory=list, max_length=50)
    starred: bool = False


class Source(StrictModel):
    id: str = Field(pattern=SLUG)
    name: str = Field(min_length=1, max_length=150)
    platform: Platform
    category: Category
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_config(self) -> Source:
        allowed = {"reddit": {"subreddit", "mode"}, "youtube": {"channel_id", "query"},
                   "hackernews": {"feed"}, "github": {"language"}, "rss": {"url"}, "x": {"mode", "query"}}
        cfg = self.config
        if set(cfg) - allowed[self.platform] - {"limit"}:
            raise ValueError("Unsupported config fields. Credentials belong in .env only.")
        if "limit" in cfg and (type(cfg["limit"]) is not int or not 1 <= cfg["limit"] <= 50):
            raise ValueError("limit must be an integer from 1 to 50")
        if any(not isinstance(v, str) for k, v in cfg.items() if k != "limit"):
            raise ValueError("Source config values must be strings")
        if self.platform == "x":
            mode = cfg.get("mode", "muse")
            query = cfg.get("query", "").strip()
            if mode == "opencli":
                if self.id == "x-muse-feed" or not 1 <= len(query) <= 300 or any(ord(c)<32 for c in query):
                    raise ValueError("OpenCLI requires a separate X source and a 1–300 character query")
            elif mode != "muse" or "query" in cfg:
                raise ValueError("Use mode=opencli for X search")
        if self.platform == "reddit":
            mode = cfg.get("mode", "")
            if mode == "muse":
                if "subreddit" in cfg and cfg["subreddit"]:
                    raise ValueError("Muse Reddit source should not specify a single subreddit")
            elif mode in ("", "opencli"):
                if not re.fullmatch(r"[A-Za-z0-9_]{2,30}", cfg.get("subreddit", "")):
                    raise ValueError("Supply a subreddit name without r/")
            else:
                raise ValueError("Reddit mode must be muse, opencli, or omitted")
        if self.platform == "youtube":
            channel, query = cfg.get("channel_id", ""), cfg.get("query", "").strip()
            if bool(channel) == bool(query) or (channel and not re.fullmatch(CHANNEL_ID, channel)) or len(query)>200:
                raise ValueError("Supply one valid channel_id or search query")
        if self.platform == "rss":
            public_url(cfg.get("url", ""))
        if self.platform == "hackernews" and cfg.get("feed", "front_page") not in {"front_page","show_hn"}:
            raise ValueError("feed must be front_page or show_hn")
        if self.platform == "github" and not re.fullmatch(r"[\w.+#-]{0,40}", cfg.get("language","")):
            raise ValueError("Invalid language")
        return self

    @property
    def is_muse(self) -> bool:
        return self.config.get("mode", "muse" if self.platform == "x" else "") == "muse"

    @property
    def limit(self) -> int:
        return self.config.get("limit", 20)


DEFAULT_GEMINI_MODEL = "gemini-4-carbon-low"


class Preferences(StrictModel):
    schedule_enabled: bool = True
    schedule_interval_hours: Literal[2, 24] = 24
    schedule_hour: int = Field(default=8, ge=0, le=23)
    schedule_minute: int = Field(default=0, ge=0, le=59)
    inbox_poll_seconds: int = Field(default=60, ge=5, le=86400)
    retention_days: int = Field(default=0, ge=0, le=3650)
    ai_backend: Literal["auto", "gemini_cli", "llm_api", "offline"] = "auto"
    gemini_cli_model: str = Field(
        default=DEFAULT_GEMINI_MODEL, max_length=80, pattern=r"^[A-Za-z0-9._-]{0,80}$"
    )
    voice_samples: str = Field(default="", max_length=4000)
    llm_api_base: str = Field(default="", max_length=512)
    llm_model: str = Field(default="", max_length=150)
    muted_keywords: list[str] = Field(default_factory=list, max_length=100)
    auto_summarize_top_n: int = Field(default=0, ge=0, le=20)

    @field_validator("llm_api_base")
    @classmethod
    def validate_base(cls, value: str) -> str:
        return public_url(value, base=True, require_https_remote=True) if value else ""

    @field_validator("muted_keywords")
    @classmethod
    def validate_muted(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            word = str(raw).strip()
            if not word:
                continue
            if len(word) > 80:
                raise ValueError("Each muted keyword must be at most 80 characters")
            key = word.casefold()
            if key not in seen:
                seen.add(key)
                cleaned.append(word)
        return cleaned


@dataclass
class Item:
    title: str
    url: str = ""
    platform: Platform | None = None
    external_id: str = ""
    external_url: str = ""
    author: str = ""
    published_at: str | int | float | datetime | None = None
    category: Category | None = None
    tags: list[str] = field(default_factory=list)
    metrics: dict[str, int | float] = field(default_factory=dict)
    summary: str = ""
    title_zh: str = ""
    why_trending: str = ""
    content_snippet: str = ""
    raw_payload: dict[str, Any] = field(default_factory=dict)
