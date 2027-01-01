"""Benchmark account radar models, validation, and constants."""
from __future__ import annotations

from typing import Literal, get_args

from pydantic import Field, field_validator

from app.models import StrictModel

BenchmarkPlatform = Literal["douyin", "youtube", "xiaohongshu"]
BenchmarkNiche = Literal["ai_tools", "ai_talk", "productivity", "ai_share", "other"]
BenchmarkFormat = Literal["talking_head", "screen_demo", "image_text", "mixed"]
BenchmarkStatus = Literal["candidate", "watching", "core", "studied", "rejected"]
BenchmarkSort = Literal["dark_horse", "breakout", "followers", "likes_ratio", "recent"]
BenchmarkPostIdeaStatus = Literal["none", "saved", "drafting", "done"]

BENCHMARK_PLATFORMS = get_args(BenchmarkPlatform)
BENCHMARK_NICHES = get_args(BenchmarkNiche)
BENCHMARK_FORMATS = get_args(BenchmarkFormat)
BENCHMARK_STATUSES = get_args(BenchmarkStatus)

DEFAULT_MIN_FOLLOWERS = 5_000
DEFAULT_MAX_FOLLOWERS = 100_000


class BenchmarkPostInput(StrictModel):
    external_id: str = Field(default="", max_length=200)
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(default="", max_length=1000)
    published_at: str = Field(default="", max_length=100)
    views: int = Field(default=0, ge=0)
    likes: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    collects: int = Field(default=0, ge=0)
    shares: int = Field(default=0, ge=0)
    duration_sec: int = Field(default=0, ge=0)
    summary: str = Field(default="", max_length=2000)


class BenchmarkAccountCreate(StrictModel):
    platform: BenchmarkPlatform
    name: str = Field(min_length=1, max_length=200)
    handle: str = Field(default="", max_length=160)
    account_key: str = Field(default="", max_length=240)
    profile_url: str = Field(default="", max_length=1000)
    avatar_url: str = Field(default="", max_length=1000)
    bio: str = Field(default="", max_length=4000)
    niche: BenchmarkNiche | None = None
    content_format: BenchmarkFormat | None = None
    followers: int = Field(default=0, ge=0)
    total_likes: int = Field(default=0, ge=0)
    video_count: int = Field(default=0, ge=0)
    avg_views: float = Field(default=0, ge=0)
    avg_likes: float = Field(default=0, ge=0)
    status: BenchmarkStatus = "candidate"
    starred: bool = False
    tags: list[str] = Field(default_factory=list, max_length=40)
    note: str = Field(default="", max_length=20000)
    source_channel: str = Field(default="manual", max_length=60)
    last_post_at: str | None = Field(default=None, max_length=100)
    posts: list[BenchmarkPostInput] = Field(default_factory=list, max_length=50)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in value:
            tag = str(raw).strip()
            if not tag:
                continue
            key = tag.casefold()
            if key not in seen:
                seen.add(key)
                out.append(tag[:40])
        return out


class BenchmarkAccountPatch(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    handle: str | None = Field(default=None, max_length=160)
    profile_url: str | None = Field(default=None, max_length=1000)
    bio: str | None = Field(default=None, max_length=4000)
    niche: BenchmarkNiche | None = None
    content_format: BenchmarkFormat | None = None
    followers: int | None = Field(default=None, ge=0)
    total_likes: int | None = Field(default=None, ge=0)
    video_count: int | None = Field(default=None, ge=0)
    avg_views: float | None = Field(default=None, ge=0)
    avg_likes: float | None = Field(default=None, ge=0)
    status: BenchmarkStatus | None = None
    starred: bool | None = None
    tags: list[str] | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=20000)


class BenchmarkPostPatch(StrictModel):
    idea_status: BenchmarkPostIdeaStatus | None = None
    summary: str | None = Field(default=None, max_length=2000)


class BenchmarkImportRequest(StrictModel):
    text: str = Field(min_length=1, max_length=2_000_000)
    format: Literal["auto", "json", "csv", "markdown", "urls"] = "auto"
    default_platform: BenchmarkPlatform | None = None


class YouTubeDiscoverRequest(StrictModel):
    query: str = Field(min_length=1, max_length=160)
    min_followers: int = Field(default=DEFAULT_MIN_FOLLOWERS, ge=0, le=10_000_000)
    max_followers: int = Field(default=DEFAULT_MAX_FOLLOWERS, ge=100, le=50_000_000)
    max_channels: int = Field(default=8, ge=1, le=20)
    include_outside_range: bool = False


class YouTubeAddChannelRequest(StrictModel):
    url_or_handle: str = Field(min_length=1, max_length=300)
    niche: BenchmarkNiche | None = None
    content_format: BenchmarkFormat | None = None
    status: BenchmarkStatus = "candidate"
