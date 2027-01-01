"""Offline classification, ownership, FTS and migration tests on temporary workspaces."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app import cli
from app.common import dumps
from app.db import Database, queries
from app.models import CATEGORIES, Item, ItemPatch
from app.pipeline import save_items
from app.pipeline.ai import AIClient
from app.pipeline.tagging import classify_item, reindex_items


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("昂贵ＧＰＵ过时？HF测家用最强本地AI", {"GPU", "LocalAI", "HuggingFace"}),
        ("本地大语言模型与智能体", {"LocalAI", "LLM", "Agent"}),
        ("研究论文：DeepSeek-R1 和通义千问", {"DeepSeek", "Qwen", "Paper"}),
        ("Qwen3-32B meets GPT-4o", {"Qwen", "OpenAI", "GPT"}),
        ("GraphRAG for a self-hosted MCP server", {"RAG", "MCP", "SelfHosted"}),
        ("Claude Code and Codex CLI", {"Claude", "Codex", "Coding"}),
        ("Gemini model demos with Hugging Face", {"Gemini", "HuggingFace"}),
        ("Retrieval-augmented generation with diffusion models", {"RAG", "Diffusion"}),
        ("cheaper-inference/OmniRoute", {"Inference"}),
        ("Open-source workflow for an AI agent", {"Agent", "Workflow", "OpenSource"}),
        ("生成式 AI 和模型训练", {"AI"}),
    ],
)
def test_classifier_recognizes_boundaries_and_aliases(title, expected):
    topics, badges = classify_item(title, "tech")
    assert topics[0] == "tech" and "ai" in topics and set(topics) <= set(CATEGORIES)
    assert expected <= set(badges)
    assert len(badges) == len(set(badges)) <= 8


@pytest.mark.parametrize(
    "title",
    [
        "An email client for the main railway",
        "The business model of a travel agent",
        "A 3D model viewer with user-agent detection",
        "A haiku and a sonnet about summer",
        "An Opus audio codec for voice chat",
        "Tail latency and the storage engine",
    ],
)
def test_classifier_ignores_ambiguous_or_partial_words(title):
    topics, _ = classify_item(title, "tech", canonical_url="https://example.com/claude/ai")
    assert "ai" not in topics


def test_classifier_badge_limit_productivity_and_description_noise():
    signals = "Obsidian Raycast macOS 自动化工作流 GitHub release 开源 GPU 安全漏洞"
    topics, badges = classify_item(signals, "tech")
    assert topics == ["tech", "productivity", "opensource"]
    assert {"GitHub", "Mac", "Raycast", "Obsidian", "Workflow", "GPU", "Security"} <= set(badges)
    noisy = (
        "Use our AI coding agent: https://ad.test\n\nFixing a Linux kernel bug.\n\nAI newsletter!"
    )
    topics, _ = classify_item("Computer clocks", "tech", platform="youtube", content_snippet=noisy)
    assert topics == ["tech"]
    signal = "本地大模型 AI Agent Claude GPT Gemini Qwen DeepSeek Codex Llama MCP RAG Hugging Face"
    first = classify_item(signal, "productivity")
    assert len(first[1]) == 8 and first == classify_item(signal, "productivity")
    assert classify_item("没有明显关键词", "ai") == (["ai"], [])


def test_multitopic_filters_totals_and_search(database):
    now = datetime(2026, 12, 20, 8, tzinfo=UTC)
    day = now.date()
    repos = {
        "google-gemini/demolab": "",
        "cheaper-inference/OmniRoute": "",
        "Thysrael/Horizon": "Your own AI-powered news radar",
        "stablyai/orca": "Run bots with Claude Code and Codex",
        "pingdotgg/t3code": "Control your coding agents",
        "future-agi/future-agi": "Evaluation platform for LLM and AI agents",
    }
    with database.connect(write=True) as db:
        save_items(
            db,
            database.source("github-all"),
            [
                Item(
                    title=name,
                    url=f"https://github.com/{name}",
                    content_snippet=description,
                    tags=["Python"],
                )
                for name, description in repos.items()
            ]
            + [Item(title="example/terminal", summary="Open source Rust terminal")],
            now,
        )
        save_items(
            db,
            database.source("hn-front-page"),
            [
                Item(title="Qwen3-32B evaluation", external_url="https://arxiv.org/abs/1234.56789"),
                Item(
                    title="A standalone RSS reader", external_url="https://github.com/acme/reader"
                ),
                Item(title="Obsidian on Mac", tags=["Raycast"]),
                Item(title="Machine learning", published_at=now - timedelta(days=1)),
            ],
            now,
        )
        save_items(db, database.source("rss-hf"), [Item(title="Native feed entry")], now)
        ai = queries.list_items(db, day=day, category="ai")
        assert ai["total"] == len(repos) + 2
        github_ai = queries.list_items(db, day=day, category="ai", platform="github")
        assert {r["title"] for r in github_ai["items"]} == set(repos)
        assert queries.list_items(db, day=day, category="opensource")["total"] == len(repos) + 2
        for row in github_ai["items"]:
            assert row["category"] == "opensource"
            assert {"ai", "opensource"} <= set(row["topics"])
            assert {"Python", "GitHub"} <= set(row["tags"])
            detail = queries.get_item(db, row["id"])
            assert detail["topics"] == row["topics"] and "auto_tags" not in detail
        assert queries.list_items(db, day=day, category="ai", q="Paper")["total"] == 1
        assert queries.list_items(db, days=0, category="ai")["total"] == len(repos) + 3
        # Defaults on rows inserted by an older server must also count, exactly once.
        db.execute("UPDATE trend_items SET topics_json='[]' WHERE title='Native feed entry'")
        for days in (1, 2):
            overview = queries.overview(db, day=day, days=days)
            assert sum(overview["by_category"].values()) > overview["total"]
            for category in CATEGORIES:
                listing = queries.list_items(db, day=day, days=days, category=category, page_size=1)
                assert overview["by_category"][category] == listing["total"]
            assert overview["by_category"]["ai"] == len(repos) + 1 + days


def test_refetch_drops_old_badges_but_keeps_adopted_tags_and_search(database):
    hn = database.source("hn-front-page")
    url = "https://example.com/one"
    with database.connect(write=True) as db:
        save_items(db, hn, [Item(title="本地大模型与显卡", url=url, tags=["source"])])
        assert (
            db.execute(
                "SELECT count(*) FROM trend_items_fts WHERE trend_items_fts MATCH 'LocalAI'"
            ).fetchone()[0]
            == 1
        )
        save_items(db, hn, [Item(title="A new compiler", url=url, tags=["GPU"])])
        item = queries.list_items(db, days=0)["items"][0]
        assert item["topics"] == ["tech"] and item["tags"] == ["source", "GPU"]
        assert queries.list_items(db, days=0, category="ai")["total"] == 0
        assert (
            db.execute(
                "SELECT count(*) FROM trend_items_fts WHERE trend_items_fts MATCH 'LocalAI'"
            ).fetchone()[0]
            == 0
        )
        assert reindex_items(db) == 1
        assert queries.get_item(db, item["id"])["tags"] == ["source", "GPU"]


async def test_summary_refetch_and_cli_reindex_preserve_provenance(database, monkeypatch, capsys):
    cfg = replace(
        database.settings,
        llm_api_base="https://test.example/v1",
        llm_api_key="test-key",
        llm_model="test-model",
    )
    hn = database.source("hn-front-page")
    url = "https://example.com/story"
    with database.connect(write=True) as db:
        save_items(db, hn, [Item(title="A new GPU benchmark", url=url, tags=["SourceTag"])])
        item_id = db.execute("SELECT id FROM trend_items").fetchone()[0]
        original = queries.update_item(
            db,
            item_id,
            ItemPatch(
                note="private note",
                user_tags=["private tag", "MCP"],
                starred=True,
                workbench_status="drafting",
            ),
        )
        assert original["topics"] == ["tech"] and "GPU" in original["tags"]

    calls = []

    def respond(request):
        assert b"private" not in request.content
        calls.append(request)
        # A fetch while the AI request is pending changes the source tags.
        with database.connect(write=True) as db:
            save_items(db, hn, [Item(title="A new GPU benchmark", url=url, tags=["LateTag"])])
        summary = {
            "title_zh": "本地模型工作流",
            "summary": "使用本地 AI 完成自动化任务",
            "why_trending": "仅据输入资料整理",
            "tags": ["GPU", "AITag" if len(calls) == 1 else "SecondTag"],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": dumps(summary)}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        ai = AIClient(Database(cfg), client)
        result = await ai.summarize_item(original)
        with database.connect() as db:
            saved = queries.get_item(db, item_id)
        assert saved["tags"] == result["tags"]
        assert {"SourceTag", "LateTag", "AITag", "GPU", "LocalAI"} <= set(result["tags"])
        assert set(saved["topics"]) == {"tech", "ai", "productivity"}
        assert await ai.summarize_item(saved) == result and len(calls) == 1
        await ai.summarize_item(saved, force=True)
    with database.connect(write=True) as db:
        save_items(
            db,
            hn,
            [Item(title="Revised", url=url, title_zh="忽略", summary="忽略", tags=["Followup"])],
        )
        saved = queries.get_item(db, item_id)
        assert saved["title_zh"] == result["title_zh"] and saved["summary"] == result["summary"]
        assert saved["ai_summarized_at"] and "GPU" in saved["tags"]
        db.execute(
            """UPDATE trend_items SET tags_json=json_insert(tags_json,'$[#]','MCP'),
                      auto_tags_json=json_insert(auto_tags_json,'$[#]','MCP'),topics_json='["tech"]'
                      WHERE id=?""",
            (item_id,),
        )
        assert (
            db.execute(
                "SELECT count(*) FROM trend_items_fts WHERE trend_items_fts MATCH 'tags_json:MCP'"
            ).fetchone()[0]
            == 1
        )

    monkeypatch.setattr(cli.Settings, "load", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["workbench", "reindex"])
    for _ in range(2):
        assert cli.main() == 0
        assert "Reindexed 1 items" in capsys.readouterr().out
        with database.connect() as db:
            item = queries.get_item(db, item_id)
            assert item["tags"] == saved["tags"] and item["topics"] == saved["topics"]
            assert {"AITag", "SecondTag", "GPU", "SourceTag", "LateTag", "Followup"} <= set(
                item["tags"]
            )
            assert "MCP" not in item["tags"] and item["tags"].count("GPU") == 1
            assert item["note"] == "private note" and item["user_tags"] == ["private tag", "MCP"]
            assert item["starred"] and item["workbench_status"] == "drafting"
            assert (
                item["updated_at"] == saved["updated_at"]
                and item["seen_count"] == saved["seen_count"]
            )
            assert (
                db.execute(
                    "SELECT count(*) FROM trend_items_fts WHERE trend_items_fts MATCH 'tags_json:MCP'"
                ).fetchone()[0]
                == 0
            )
            assert (
                db.execute(
                    "SELECT count(*) FROM trend_items_fts WHERE trend_items_fts MATCH 'user_tags_json:MCP'"
                ).fetchone()[0]
                == 1
            )
            assert "GPU" not in json.loads(
                db.execute("SELECT auto_tags_json FROM trend_items").fetchone()[0]
            )


def test_v1_migration_is_idempotent_with_active_wal_reader(database):
    with database.connect(write=True) as db:
        save_items(
            db, database.source("github-all"), [Item(title="acme/worker", summary="本地大模型工具")]
        )
        db.execute("""UPDATE trend_items SET tags_json='["LegacyTag"]',user_tags_json='["收藏"]',
                      note='keep',starred=1""")
        db.execute("ALTER TABLE trend_items DROP COLUMN topics_json")
        db.execute("ALTER TABLE trend_items DROP COLUMN auto_tags_json")
        db.execute("PRAGMA user_version=1")
    with database.connect() as reader:
        reader.execute("BEGIN")
        assert reader.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert reader.execute("SELECT tags_json FROM trend_items").fetchone()[0] == '["LegacyTag"]'
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(database.initialize) for _ in range(2)]
            for task in tasks:
                task.result(timeout=10)
        assert reader.execute("SELECT tags_json FROM trend_items").fetchone()[0] == '["LegacyTag"]'
    with database.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        columns = [row["name"] for row in db.execute("PRAGMA table_info(trend_items)")]
        assert columns.count("topics_json") == columns.count("auto_tags_json") == 1
        row = queries.list_items(db, days=0, category="ai")["items"][0]
        assert {"LocalAI", "LegacyTag", "GitHub"} <= set(row["tags"])
        assert row["topics"] == ["opensource", "ai"]
        assert row["user_tags"] == ["收藏"] and row["note"] == "keep" and row["starred"]
        assert (
            db.execute(
                "SELECT count(*) FROM trend_items_fts WHERE trend_items_fts MATCH 'LocalAI'"
            ).fetchone()[0]
            == 1
        )
    database.initialize()
    with database.connect(write=True) as db:
        assert queries.get_item(db, row["id"])["tags"] == row["tags"]
        assert reindex_items(db, missing_only=True) == 0
        db.execute("UPDATE trend_items SET topics_json='[]'")
    database.initialize()
    with database.connect() as db:
        assert queries.get_item(db, row["id"])["topics"] == row["topics"]


def test_legacy_key_collision_preserves_supplied_tags_and_both_annotations(database):
    url = "https://example.com/topic"
    with database.connect(write=True) as db:
        hn = database.source("hn-front-page")
        save_items(db, hn, [Item(title="Old Claude label", url=url, tags=["SourceTag", "Raycast"])])
        db.execute(
            "UPDATE trend_items SET dedup_key=?,note='legacy',user_tags_json='[\"A\"]'",
            ("url:" + url,),
        )
        save_items(db, hn, [Item(title="Updated headline", url=url, tags=["SummaryTag"])])
        db.execute("""UPDATE trend_items SET note='current',user_tags_json='["B"]',starred=1
                      WHERE dedup_key LIKE 'hackernews:%'""")
    database.initialize()
    database.initialize()
    with database.connect() as db:
        results = queries.list_items(db, days=0)
        assert results["total"] == 1
        item = results["items"][0]
        assert set(item["tags"]) == {"SummaryTag", "SourceTag", "Raycast"}
        assert set(item["topics"]) == {"tech", "productivity"}
        assert item["note"] == "current\n\nlegacy" and set(item["user_tags"]) == {"A", "B"}
        assert item["starred"]
