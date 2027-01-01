from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app


@pytest.fixture
def tmp_root(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "inbox").mkdir()
    sources = {
        "sources": [
            {"id": "x-muse-feed", "name": "X · Muse", "platform": "x", "category": "ai", "config": {}},
            {
                "id": "reddit-muse-feed",
                "name": "Reddit · Muse",
                "platform": "reddit",
                "category": "ai",
                "config": {"mode": "muse"},
            },
            {
                "id": "reddit-localllama",
                "name": "r/LocalLLaMA",
                "platform": "reddit",
                "category": "ai",
                "enabled": False,
                "config": {"subreddit": "LocalLLaMA"},
            },
            {
                "id": "yt-fireship",
                "name": "Fireship",
                "platform": "youtube",
                "category": "tech",
                "config": {"channel_id": "UCsBjURrPoezykLs9EqgamOA"},
            },
            {
                "id": "hn-front-page",
                "name": "Hacker News",
                "platform": "hackernews",
                "category": "tech",
                "config": {"feed": "front_page"},
            },
            {
                "id": "github-all",
                "name": "GitHub Trending",
                "platform": "github",
                "category": "opensource",
                "config": {"language": ""},
            },
            {
                "id": "rss-hf",
                "name": "Hugging Face Blog",
                "platform": "rss",
                "category": "ai",
                "config": {"url": "https://huggingface.co/blog/feed.xml"},
            },
        ]
    }
    (tmp_path / "config/sources.yaml").write_text(yaml.safe_dump(sources), encoding="utf-8")
    (tmp_path / "docs/muse-x-prompt.md").write_text("# Muse Prompt\nSample prompt.", encoding="utf-8")
    return tmp_path


@pytest.fixture
def settings(tmp_root: Path) -> Settings:
    return Settings(root=tmp_root, db_path=Path("data/test.db"))


@pytest.fixture
def database(settings: Settings) -> Database:
    db = Database(settings)
    db.initialize()
    return db


@pytest.fixture
def client(settings: Settings):
    app = create_app(settings, enable_scheduler=False)
    with TestClient(app) as tc:
        yield tc


@pytest.fixture
def no_gemini_cli(monkeypatch):
    """Simulate a host without agy, even when a developer has signed in locally."""
    monkeypatch.setattr("app.pipeline.ai.gemini_cli_path", lambda: None)
