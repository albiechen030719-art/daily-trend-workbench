from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.db import Database, queries
from app.models import Item
from app.pipeline import refresh_pipeline, save_items
from app.pipeline.briefing import generate_markdown_briefing
from app.pipeline.normalization import canonicalize_url, dedup_key


def test_canonicalize_url_normalizes_platforms_and_tracking():
    assert canonicalize_url("https://twitter.com/Karpathy/status/123456?s=20&t=abc") == (
        "https://x.com/karpathy/status/123456"
    )
    assert canonicalize_url("https://youtu.be/dQw4w9WgXcQ?si=xyz") == (
        "https://youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert canonicalize_url("https://www.github.com/OpenAI/Codex/?utm_source=hn&ref=front") == (
        "https://github.com/openai/codex"
    )
    assert canonicalize_url("javascript:alert(1)") == ""
    assert dedup_key("x", "https://x.com/a/status/1", "1", "t") == "x:url:https://x.com/a/status/1"


def test_dedup_trend_state_and_cross_platform_clustering(database: Database):
    now = datetime.now(UTC)
    hn = database.source("hn-front-page")
    gh = database.source("github-all")
    x_src = database.source("x-muse-feed")
    assert hn and gh and x_src

    shared_repo = "https://github.com/acme/turbo-agent"
    with database.connect(write=True) as db:
        first = save_items(
            db,
            gh,
            [
                Item(
                    title="acme/turbo-agent",
                    url=shared_repo,
                    external_id="acme/turbo-agent",
                    published_at=now - timedelta(hours=2),
                    metrics={"stars": 2400, "stars_today": 650},
                    summary="极速开源本地 Agent 框架",
                )
            ],
            now,
        )
        assert first == {"total_fetched": 1, "total_new": 1, "total_updated": 0}

        # Re-seeing with higher engagement transitions trend_state to rising
        second = save_items(
            db,
            gh,
            [
                Item(
                    title="acme/turbo-agent",
                    url=shared_repo + "?utm_source=test",
                    external_id="acme/turbo-agent",
                    published_at=now - timedelta(hours=2),
                    metrics={"stars": 3100, "stars_today": 980},
                )
            ],
            now,
        )
        assert second == {"total_fetched": 1, "total_new": 0, "total_updated": 1}

        save_items(
            db,
            hn,
            [
                Item(
                    title="Show HN: Turbo Agent – fast local coding agent",
                    url="https://news.ycombinator.com/item?id=99999",
                    external_url=shared_repo,
                    external_id="99999",
                    published_at=now - timedelta(hours=1),
                    metrics={"points": 420, "comments": 190},
                )
            ],
            now,
        )
        save_items(
            db,
            x_src,
            [
                Item(
                    title="Turbo Agent just dropped on GitHub and it's blazing fast",
                    title_zh="开源本地 Agent 框架 Turbo Agent 刷屏",
                    url="https://x.com/devbuilder/status/888888888888",
                    external_url=shared_repo,
                    published_at=now - timedelta(minutes=30),
                    metrics={"likes": 1800, "reposts": 420, "bookmarks": 900},
                )
            ],
            now,
        )
        cluster_count = refresh_pipeline(db, now=now)
        assert cluster_count == 1

        clusters = queries.list_clusters(db, days=3, min_platforms=2)
        assert len(clusters) == 1
        assert clusters[0]["platform_count"] == 3
        assert set(clusters[0]["platforms"]) == {"github", "hackernews", "x"}
        assert len(clusters[0]["items"]) == 3

        # Verify rising state on updated GitHub item
        gh_items = queries.list_items(db, days=2, platform="github")["items"]
        assert len(gh_items) == 1
        assert gh_items[0]["trend_state"] == "rising"
        assert gh_items[0]["seen_count"] == 2
        assert gh_items[0]["cluster_platform_count"] == 3

        # Verify English FTS5 and Chinese CJK search
        en_hits = queries.list_items(db, days=2, q="Turbo")["items"]
        assert len(en_hits) == 3
        zh_hits = queries.list_items(db, days=2, q="开源本地")["items"]
        assert len(zh_hits) == 2

    md = generate_markdown_briefing(days=2, database=database)
    assert "# 每日趋势简报" in md
    assert "跨平台共振主题" in md
    assert "Turbo Agent" in md or "开源本地" in md


def test_regressions_same_run_dedup_mixed_cjk_search_github_reappear_and_markdown_escape(database: Database):
    now = datetime.now(UTC)
    gh = database.source("github-all")
    rss = database.source("rss-hf")
    assert gh and rss

    # 1. Same-run overlap across two batches keeps trend_state='new' and seen_count=1
    seen_in_run: set[str] = set()
    repo_url = "https://github.com/acme/codex-helper"
    with database.connect(write=True) as db:
        save_items(
            db,
            gh,
            [
                Item(
                    title="acme/codex-helper",
                    title_zh="发布Codex工具",
                    url=repo_url,
                    external_id="acme/codex-helper",
                    metrics={"stars": 1000, "stars_today": 200},
                )
            ],
            now - timedelta(days=5),
            seen_in_run=seen_in_run,
        )
        save_items(
            db,
            gh,
            [
                Item(
                    title="acme/codex-helper",
                    url=repo_url,
                    external_id="acme/codex-helper",
                    metrics={"stars": 1000, "stars_today": 250},
                )
            ],
            now - timedelta(days=5),
            seen_in_run=seen_in_run,
        )
        row = db.execute("SELECT trend_state, seen_count FROM trend_items WHERE platform='github'").fetchone()
        assert row["trend_state"] == "new"
        assert row["seen_count"] == 1

        # 2. RSS pointing to same GitHub repo keeps separate platform attribution (no overwrite)
        save_items(
            db,
            rss,
            [
                Item(
                    title="[Evil](https://evil.example) \\ * _",
                    url=repo_url,
                    published_at=now,
                )
            ],
            now,
        )
        assert db.execute("SELECT count(*) FROM trend_items").fetchone()[0] == 2

        # 3. GitHub repo reappearing 5 days later refreshes published_at so it appears today
        save_items(
            db,
            gh,
            [
                Item(
                    title="acme/codex-helper",
                    url=repo_url,
                    external_id="acme/codex-helper",
                    metrics={"stars": 4000, "stars_today": 900},
                )
            ],
            now,
        )
        refresh_pipeline(db, now=now)
        today_gh = queries.list_items(db, days=1, platform="github")["items"]
        assert len(today_gh) == 1
        assert today_gh[0]["trend_state"] == "rising"

        # 4. Mixed CJK+English search matches both 'Codex' and '发布Codex工具'
        assert queries.list_items(db, days=2, q="Codex")["total"] == 1
        assert queries.list_items(db, days=2, q="发布Codex工具")["total"] == 1

    # 5. Markdown briefing properly escapes malicious brackets/backslashes
    md = generate_markdown_briefing(days=2, database=database)
    assert "(https://evil.example)" not in md
    assert r"\[Evil\]" in md
