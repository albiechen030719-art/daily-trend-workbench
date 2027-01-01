"""Tests for the Benchmark Account Radar (抖音 / YouTube / 小红书 5k-10w dark horses)."""
from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.benchmarks import (
    evaluate_account,
    parse_benchmark_payload,
    parse_human_count,
)
from app.benchmarks.youtube_discovery import (
    extract_search_candidates_from_html,
    parse_channel_page_meta,
)
from app.common import stamp
from app.config import ROOT
from app.main import create_app


def test_parse_human_count_and_dark_horse_scoring():
    assert parse_human_count("2.8万") == 28_000
    assert parse_human_count("3.5w") == 35_000
    assert parse_human_count("18.3K subscribers") == 18_300
    assert parse_human_count("1.2M") == 1_200_000
    assert parse_human_count("12,450") == 12_450

    now_iso = stamp()
    dark_horse = evaluate_account(
        {
            "platform": "xiaohongshu",
            "name": "效率AI实验室",
            "bio": "每天分享 1 个 AI 效率工具和口播工作流，帮打工人省 2 小时",
            "followers": 24_000,
            "total_likes": 195_000,
            "tags": ["AI工具", "效率神器"],
        },
        [
            {"title": "别再乱装插件了！这 3 个免费 AI 工作流省下 3 小时", "likes": 6200, "collects": 4800, "published_at": now_iso},
            {"title": "Claude Code 保姆级效率实操", "likes": 1100, "collects": 800, "published_at": now_iso},
            {"title": "Cursor 日常小技巧", "likes": 900, "collects": 500, "published_at": now_iso},
        ],
    )
    assert dark_horse["in_sweet_spot"] is True
    assert dark_horse["dark_horse_score"] >= 80
    assert dark_horse["breakout_rate"] >= 33
    assert dark_horse["likes_to_followers"] >= 8.0
    assert any("5k–10w" in r for r in dark_horse["score_reasons"])

    mega_account = evaluate_account(
        {
            "platform": "xiaohongshu",
            "name": "日常vlog",
            "bio": "随手记录生活",
            "followers": 850_000,
            "total_likes": 400_000,
        },
        [],
    )
    assert mega_account["in_sweet_spot"] is False
    assert dark_horse["dark_horse_score"] > mega_account["dark_horse_score"] + 35


def test_universal_importer_json_csv_markdown_and_urls():
    # 1. JSON fenced block
    json_drop = """```json
    {"accounts": [
      {"platform": "抖音", "昵称": "阿明讲AI口播", "粉丝数": "3.6万", "获赞数": "28万",
       "简介": "AI口播拆解效率神器", "代表爆款": [{"title": "实测 3 款 AI 神器", "likes": 9200}]}
    ]}
    ```"""
    parsed = parse_benchmark_payload(json_drop)
    assert len(parsed) == 1
    assert parsed[0].platform == "douyin"
    assert parsed[0].followers == 36_000
    assert parsed[0].total_likes == 280_000
    assert len(parsed[0].posts) == 1

    # 2. Chinese CSV (like 飞瓜 / 新红 / Excel export)
    csv_drop = (
        "昵称,平台,粉丝数,获赞数,主页链接,简介,爆款标题\n"
        "AI效率笔记,小红书,1.8万,14.5万,https://www.xiaohongshu.com/user/profile/abc12345,专注AI效率工具,这3个免费AI工作流太香了\n"
    )
    csv_parsed = parse_benchmark_payload(csv_drop)
    assert len(csv_parsed) == 1
    assert csv_parsed[0].platform == "xiaohongshu"
    assert csv_parsed[0].followers == 18_000
    assert csv_parsed[0].posts[0].title == "这3个免费AI工作流太香了"

    # 3. Markdown table
    md_drop = (
        "| 账号名 | 平台 | 粉丝数 | 主页链接 |\n"
        "| --- | --- | --- | --- |\n"
        "| Solo AI Dev | YouTube | 22.5K | https://www.youtube.com/@soloaidev |\n"
    )
    md_parsed = parse_benchmark_payload(md_drop)
    assert len(md_parsed) == 1
    assert md_parsed[0].platform == "youtube"
    assert md_parsed[0].followers == 22_500

    # 4. Plain URL batch
    url_drop = (
        "效率小助手 https://www.xiaohongshu.com/user/profile/5f9911aa\n"
        "AI口播阿杰 https://www.douyin.com/user/MS4wLjABAAAA123456\n"
    )
    url_parsed = parse_benchmark_payload(url_drop)
    assert [a.platform for a in url_parsed] == ["xiaohongshu", "douyin"]


def test_youtube_html_extractors():
    cid = "UC" + "a" * 22
    import json

    payload = {
        "contents": {
            "videoRenderer": {
                "ownerText": {
                    "runs": [
                        {
                            "text": "AI Talk Lab",
                            "navigationEndpoint": {"browseEndpoint": {"browseId": cid}},
                        }
                    ]
                }
            }
        }
    }
    search_html = f"<script>var ytInitialData = {json.dumps(payload)};</script>"
    found = extract_search_candidates_from_html(search_html, limit=5)
    assert found == [{"channel_id": cid, "name": "AI Talk Lab"}]

    channel_html = (
        '<meta name="description" content="AI tools and talking head workflows">'
        '<meta property="og:image" content="https://yt3.ggpht.com/avatar.jpg">'
        '"canonicalBaseUrl":"/@aitalklab","subscriberCountText":{"simpleText":"2.35万位订阅者"}'
    )
    meta = parse_channel_page_meta(channel_html)
    assert meta["followers"] == 23_500
    assert meta["handle"] == "@aitalklab"
    assert "AI tools" in meta["bio"]


def test_benchmark_api_end_to_end(settings):
    doc = (ROOT / "docs/benchmark-radar-prompt.md").read_text(encoding="utf-8")
    (settings.root / "docs/benchmark-radar-prompt.md").write_text(doc, encoding="utf-8")
    app = create_app(settings, enable_scheduler=False)

    with TestClient(app) as client:
        # Prompt endpoint
        pr = client.get("/api/benchmarks/prompt")
        assert pr.status_code == 200
        assert "5,000" in pr.json()["prompt"]

        # Create Xiaohongshu sweet-spot dark horse
        res = client.post(
            "/api/benchmarks/accounts",
            json={
                "platform": "xiaohongshu",
                "name": "小红书AI效率黑马",
                "handle": "xhs_ai_01",
                "profile_url": "https://www.xiaohongshu.com/user/profile/abc123",
                "bio": "分享AI效率工具与口播提效工作流",
                "followers": 32_000,
                "total_likes": 240_000,
                "posts": [
                    {"title": "别再用旧方法了！3 个免费 AI 神器每天省 2 小时", "likes": 8200, "collects": 6100}
                ],
            },
        )
        assert res.status_code == 200
        acc = res.json()["account"]
        acc_id = acc["id"]
        assert acc["in_sweet_spot"] is True
        assert acc["dark_horse_score"] >= 70

        # Batch import Douyin + YouTube via text
        imp = client.post(
            "/api/benchmarks/import/text",
            json={
                "text": (
                    "昵称,平台,粉丝数,获赞数,简介\n"
                    "抖音AI口播王,抖音,4.5万,32万,AI口播拆解效率神器\n"
                    "Mega Tech,YouTube,950K,0,Huge tech channel\n"
                ),
                "format": "auto",
            },
        )
        assert imp.status_code == 200
        assert imp.json()["added"] == 2

        # Overview KPIs
        ov = client.get("/api/benchmarks/overview").json()
        assert ov["total"] == 3
        assert ov["sweet_spot"] == 2
        assert ov["by_platform"] == {"xiaohongshu": 1, "douyin": 1, "youtube": 1}

        # Filter sweet_spot_only
        ls = client.get("/api/benchmarks/accounts?sweet_spot_only=true").json()
        assert ls["total"] == 2
        assert all(a["in_sweet_spot"] for a in ls["accounts"])

        # Add a post and verify breakout recalculation
        added_post = client.post(
            f"/api/benchmarks/accounts/{acc_id}/posts",
            json={"title": "实测 Claude + Cursor 全流程提效", "likes": 1200, "collects": 900},
        )
        assert added_post.status_code == 200
        assert len(added_post.json()["account"]["posts"]) == 2

        # Offline teardown analysis
        ana = client.post(f"/api/benchmarks/accounts/{acc_id}/analyze")
        assert ana.status_code == 200
        analysis = ana.json()["analysis"]
        assert analysis["mode"] == "offline"
        assert len(analysis["remake_ideas"]) >= 1
        assert "5k–10w" in analysis["positioning"]

        # Patch status, star, note
        patched = client.patch(
            f"/api/benchmarks/accounts/{acc_id}",
            json={"status": "core", "starred": True, "note": "首图公式非常值得借鉴"},
        )
        assert patched.status_code == 200
        assert patched.json()["status"] == "core"
        assert patched.json()["starred"] is True

        # Delete
        deleted = client.delete(f"/api/benchmarks/accounts/{acc_id}")
        assert deleted.status_code == 200
        assert client.get(f"/api/benchmarks/accounts/{acc_id}").status_code == 404


@pytest.mark.asyncio
async def test_benchmark_mcp_tools(settings):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from app.mcp_server import create_http_app

    doc = (ROOT / "docs/benchmark-radar-prompt.md").read_text(encoding="utf-8")
    (settings.root / "docs/benchmark-radar-prompt.md").write_text(doc, encoding="utf-8")
    token = "test-only_mcp_token-for-benchmarks"
    app = create_http_app(replace(settings, mcp_token=token))

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            headers={"Authorization": f"Bearer {token}"},
        ) as http,
        streamable_http_client("https://example.trycloudflare.com/mcp", http_client=http) as (
            read,
            write,
            _,
        ),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        prompt_res = await session.call_tool("get_benchmark_collection_prompt", {})
        assert not prompt_res.isError
        assert "5,000" in prompt_res.content[0].text

        ingest_res = await session.call_tool(
            "ingest_benchmark_accounts",
            {
                "payload": {
                    "accounts": [
                        {
                            "platform": "douyin",
                            "name": "MCP黑马口播",
                            "followers": 26_000,
                            "total_likes": 210_000,
                            "bio": "AI口播分享效率工具",
                        }
                    ]
                }
            },
        )
        assert not ingest_res.isError
        aid = ingest_res.structuredContent["accounts"][0]["id"]
        assert ingest_res.structuredContent["accounts"][0]["in_sweet_spot"] is True

        listed = await session.call_tool("list_benchmark_accounts", {"sweet_spot_only": True})
        assert not listed.isError
        assert listed.structuredContent["total"] == 1

        upd = await session.call_tool(
            "update_benchmark_account",
            {"account_id": aid, "status": "core", "starred": True, "note": "核心对标"},
        )
        assert not upd.isError
        assert upd.structuredContent["status"] == "core"
