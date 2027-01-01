"""Bilingual matching and cohesion regressions, all database writes use tmp_path."""

from datetime import UTC, datetime, timedelta

import pytest

from app.db import queries
from app.models import Item
from app.pipeline import refresh_pipeline, save_items
from app.pipeline.clustering import group_items


def _row(title, platform, *, link="", external="", summary=""):
    return {
        "title": title,
        "title_zh": "",
        "platform": platform,
        "canonical_url": link,
        "external_url": external,
        "summary": summary,
    }


def test_bilingual_topics_across_all_feeds_and_stable_ids(database):
    now = datetime(2026, 12, 20, 8, tzinfo=UTC)
    feeds = {
        "x-muse-feed": [
            Item(title="昂贵GPU过时？HF测家用最强本地AI"),
            Item(title="Anthropic提示词把Opus变成电影剧组"),
            Item(title="可靠AI Agent的11条架构经验"),
            Item(title="Cloudflare的Code Mode真的能代替MCP吗？"),
        ],
        "yt-fireship": [
            Item(title="Who Is Local AI Really For?"),
            Item(title="Claude Can Say No"),
            Item(title="How I Keep AI Working for Hours With One Prompt"),
            Item(title="Why a Researcher Called Claude a $200 Paperweight"),
        ],
        "hn-front-page": [
            Item(title="Show HN: Video Skills – Claude makes finished videos in code"),
            Item(title="What Cloudflare's code mode misses about MCP and tool calling"),
        ],
        "github-all": [
            Item(title="acme/agent-architecture", summary="Architecture for reliable AI agents")
        ],
        "reddit-muse-feed": [Item(title="Local LLM GPU benchmarks on a budget")],
        "rss-hf": [
            Item(title="Architecture patterns for reliable AI agents"),
            Item(title="North Korean crypto hacks are reportedly powered by AI"),
        ],
    }
    with database.connect(write=True) as db:
        for name, items in feeds.items():
            save_items(db, database.source(name), items, now)
        assert refresh_pipeline(db, now=now) == 4
        clusters = queries.list_clusters(db, day=now.date())
        expected = {
            "本地 AI": {"x", "reddit", "youtube"},
            "Claude 视频制作": {"x", "hackernews"},
            "智能体架构": {"x", "github", "rss"},
            "Code Mode": {"x", "hackernews"},
        }
        for label, platforms in expected.items():
            matches = [c for c in clusters if label in c["summary_zh"]]
            assert len(matches) == 1
            cluster = matches[0]
            assert set(cluster["platforms"]) == platforms
            assert cluster["platform_count"] == cluster["item_count"] == len(platforms)
            assert len(cluster["items"]) == len(platforms)
            assert all("topics" in item for item in cluster["items"])
        unrelated = {
            r["title"] for r in db.execute("SELECT title FROM trend_items WHERE cluster_id IS NULL")
        }
        assert unrelated == {item.title for item in feeds["yt-fireship"][1:] + feeds["rss-hf"][1:]}
        original = dict(db.execute("SELECT id,cluster_id FROM trend_items"))
        assert refresh_pipeline(db, now=now + timedelta(minutes=2)) == 4
        assert dict(db.execute("SELECT id,cluster_id FROM trend_items")) == original
        # An additional source should retain the existing topic ID.
        save_items(
            db, database.source("hn-front-page"), [Item(title="Local inference on a GPU")], now
        )
        assert refresh_pipeline(db, now=now) == 4
        local = queries.list_items(db, day=now.date(), q="Local inference")["items"][0]
        assert (
            local["cluster_platform_count"] == 4 and local["cluster_id"] == original[min(original)]
        )


@pytest.mark.parametrize(
    ("zh", "en"),
    [
        ("通义千问3新版本发布", "Qwen3 released today"),
        ("DeepSeek-R1 模型蒸馏", "Distilling DeepSeek R1"),
        ("在端侧大模型上运行推理", "On-device AI for everyone"),
        ("十一条可靠智能体架构实践", "Lessons on architecture for reliable AI agents"),
        ("Zotero MCP 打通 Claude Code", "Connect Zotero using Model Context Protocol"),
        ("Anthropic 的黎曼猜想进展", "Claude and the Riemann hypothesis"),
        ("开源大模型量化入门", "Quantization of large language models"),
    ],
)
def test_alias_alignment_without_urls(zh, en):
    rows = [_row(zh, "x"), _row(en, "youtube")]
    assert group_items(rows) == [[0, 1]]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("North Korean crypto hacks powered by AI", "HF local AI GPU benchmark"),
        ("Anthropic提示词把Opus变成电影剧组", "Claude Can Say No"),
        ("Claude for doctors", "Anthropic pricing updates"),
        ("Anthropic Opus 5.6 movie generator", "Claude Opus 5.6 gaming prompts"),
        ("Claude Sonnet 4.5 价格", "Claude Opus 4.5 pricing"),
        ("GPT-4o release and benchmark results", "GPT-5 release and benchmark results"),
        ("Qwen3 benchmark results", "Gemini 3 benchmark results"),
        ("Claude Code version control", "Claude Code editor updates"),
        ("Reliability of AI agents", "AI agent token cost"),
        ("本地AI的隐私问题", "HF local AI GPU benchmark"),
        ("MCP Server for calendar", "MCP Server for network security"),
        ("开源大语言模型发布", "New open source LLM released"),
    ],
)
def test_broad_or_conflicting_features_are_not_enough(first, second):
    rows = [
        _row(first, "x", external="https://github.com/trending"),
        _row(second, "hackernews", external="https://github.com/trending"),
    ]
    assert group_items(rows) == []


def test_cohesion_prevents_bridge_in_any_order_and_shared_urls_take_precedence():
    bridge = _row("Local AI", "youtube")
    hardware = _row("本地大模型显卡基准测试", "x")
    privacy = _row("Local AI data privacy", "reddit")
    for rows in (
        [bridge, hardware, privacy],
        [hardware, bridge, privacy],
        [privacy, hardware, bridge],
    ):
        groups = group_items(rows)
        assert len(groups) == 1 and len(groups[0]) == 2
        assert rows.index(bridge) in groups[0]
    link = "https://example.org/story"
    hardware["external_url"] = link
    privacy["canonical_url"] = link
    assert group_items([hardware, privacy]) == [[0, 1]]


def test_github_description_requires_focused_evidence():
    post = _row("可靠 AI Agent 的架构经验", "x")
    incidental = _row(
        "team/open-code-review",
        "github",
        summary=(
            "Secure, fast, efficient. Hybrid architecture code review tool: deterministic pipelines + LLM Agent."
        ),
    )
    relevant = _row("team/handbook", "github", summary="Design patterns for reliable AI agents.")
    assert group_items([post, incidental, relevant]) == [[0, 2]]


def test_refresh_ages_mixed_cluster_and_freezes_historical_members(database):
    now = datetime(2026, 12, 20, 8, tzinfo=UTC)
    with database.connect(write=True) as db:
        for name, title, hours in [
            ("x-muse-feed", "家用本地AI", 71),
            ("yt-fireship", "Local AI", 2),
            ("rss-hf", "On-device AI", 1),
        ]:
            save_items(
                db,
                database.source(name),
                [Item(title=title, published_at=now - timedelta(hours=hours))],
                now,
            )
        assert refresh_pipeline(db, now=now) == 1
        cluster_id = db.execute("SELECT id FROM topic_clusters").fetchone()[0]
        assert refresh_pipeline(db, now=now + timedelta(hours=2)) == 1
        assert (
            db.execute("SELECT cluster_id FROM trend_items WHERE platform='x'").fetchone()[0]
            is None
        )
        assert tuple(db.execute("SELECT id,item_count FROM topic_clusters").fetchone()) == (
            cluster_id,
            2,
        )
        assert refresh_pipeline(db, now=now + timedelta(days=4)) == 0
        assert tuple(db.execute("SELECT id,item_count FROM topic_clusters").fetchone()) == (
            cluster_id,
            2,
        )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_popular_phrase_does_not_create_a_mega_cluster():
    uses = [
        "hospital diagnosis",
        "marketing",
        "soil testing",
        "school attendance",
        "voice translation",
    ]
    rows = [_row(f"Local AI for {use}", "x" if i % 2 else "rss") for i, use in enumerate(uses)]
    assert group_items(rows) == []
    rows = [_row(f"Claude prompt for project {i}", "x" if i % 2 else "youtube") for i in range(76)]
    # A URL remains decisive even when a news cycle is saturated with the same phrase.
    rows[0]["external_url"] = rows[-1]["canonical_url"] = "https://example.org/news/42"
    assert group_items(rows) == [[0, 75]]


@pytest.mark.parametrize(
    "link",
    [
        "https://github.com/acme",
        "https://x.com/publisher",
        "https://youtube.com/@creator",
        "https://youtube.com/channel/ACME",
        "https://reddit.com/r/News",
    ],
)
def test_profile_links_are_not_shared_story_evidence(link):
    rows = [
        _row("Unrelated article", "rss", external=link),
        _row("Local AI", "youtube", external=link),
    ]
    assert group_items(rows) == []


def test_split_keeps_id_with_largest_surviving_group(database):
    now = datetime(2026, 12, 20, 8, tzinfo=UTC)
    common = "https://example.org/roundup"
    feeds = [
        ("x-muse-feed", "本地AI显卡基准测试"),
        ("yt-fireship", "Local AI GPU benchmarks"),
        ("hn-front-page", "Claude makes videos"),
        ("rss-hf", "Making movies with Anthropic Opus"),
        ("reddit-muse-feed", "Claude 电影剧组"),
    ]
    with database.connect(write=True) as db:
        for index, (name, title) in enumerate(feeds):
            save_items(
                db,
                database.source(name),
                [Item(title=title, url=f"https://example.org/{index}", external_url=common)],
                now,
            )
        assert refresh_pipeline(db, now=now) == 1
        old_id = db.execute("SELECT id FROM topic_clusters").fetchone()[0]
        db.execute("UPDATE trend_items SET external_url=''")
        assert refresh_pipeline(db, now=now) == 2
        counts = dict(db.execute("SELECT id,item_count FROM topic_clusters"))
        assert counts[old_id] == 3 and sorted(counts.values()) == [2, 3]
        for _ in range(2):
            assert refresh_pipeline(db, now=now) == 2
            assert dict(db.execute("SELECT id,item_count FROM topic_clusters")) == counts
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
