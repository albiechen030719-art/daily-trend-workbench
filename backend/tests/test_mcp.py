"""End-to-end MCP coverage. Every server uses the test workspace and a private SQLite file."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import stat
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import LATEST_PROTOCOL_VERSION

from app import cli
from app.common import now_utc, stamp, today
from app.config import ROOT, Settings
from app.connectors import ConnectorResult
from app.db import Database
from app.fetch import FetchService
from app.main import create_app
from app.mcp_server import create_http_app, create_mcp_server
from app.models import Item

TOKEN = "test-only_mcp_token-for-integration"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
TOOLS = {
    "ingest_muse_trends", "get_overview", "list_trends", "get_trend_detail",
    "list_cross_platform_clusters", "update_workbench_item", "get_daily_briefing",
    "get_muse_collection_prompt", "trigger_source_fetch",
    "get_benchmark_collection_prompt", "ingest_benchmark_accounts",
    "list_benchmark_accounts", "update_benchmark_account",
}
INIT = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {
        "protocolVersion": LATEST_PROTOCOL_VERSION, "capabilities": {},
        "clientInfo": {"name": "workbench-tests", "version": "1"},
    },
}


@pytest.fixture
def mixed_drop():
    shared = "https://github.com/example/local-inference"
    return [
        {
            "title": "Local inference for compact machines", "title_zh": "超轻量本地推理发布",
            "url": "https://x.com/builder/status/111", "external_url": shared,
            "summary": "离线也可以使用", "author": "@builder", "metrics": {"likes": 500},
            "published_at": stamp(), "category": "opensource",
        },
        {
            "title": "Benchmark on a laptop", "platform": "reddit",
            "url": "https://www.reddit.com/r/LocalLLaMA/comments/abc123/benchmark/",
            "external_url": shared, "metrics": {"score": 72, "comments": 11},
            "published_at": stamp(), "category": "ai",
        },
    ]


@asynccontextmanager
async def connected(settings: Settings):
    """Real SDK client and server over ASGI, including the SDK session manager lifespan."""
    app = create_http_app(replace(settings, mcp_token=TOKEN))
    url = "https://temporary-host.trycloudflare.com/mcp"
    async with (
        asyncio.timeout(15),
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=AUTH) as http,
        streamable_http_client(url, http_client=http) as (read, write, session_id),
        ClientSession(read, write) as session,
    ):
        init = await session.initialize()
        assert init.serverInfo.name == "Daily Trend Workbench"
        assert session_id() is None
        yield session


async def call(session: ClientSession, name: str, **arguments):
    response = await session.call_tool(name, arguments)
    assert not response.isError, response.content
    assert TOKEN not in response.model_dump_json()
    if response.structuredContent is not None:
        assert json.loads(response.content[0].text) == response.structuredContent
        return response.structuredContent
    return response.content[0].text


async def test_http_sdk_ingest_search_cluster_curate_and_resources(settings, mixed_drop):
    doc = (ROOT / "docs/muse-x-prompt.md").read_text(encoding="utf-8")
    (settings.root / "docs/muse-x-prompt.md").write_text(doc, encoding="utf-8")
    expected = doc.split("<!-- MUSE_PROMPT_START -->")[1].split("<!-- MUSE_PROMPT_END -->")[0].strip()
    day = today().isoformat()

    async with connected(settings) as session:
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == TOOLS
        assert tools["list_trends"].annotations.readOnlyHint
        assert not tools["update_workbench_item"].annotations.readOnlyHint
        assert tools["trigger_source_fetch"].annotations.openWorldHint
        assert tools["get_trend_detail"].inputSchema["required"] == ["item_id"]
        info = await call(session, "ingest_muse_trends", payload={"items": mixed_drop})
        assert info["total_new"] == info["total_fetched"] == 2
        assert set(info["sources_updated"]) == {"x-muse-feed", "reddit-muse-feed"}

        overview = await call(session, "get_overview", date=day)
        assert overview["total"] == overview["new"] == 2
        assert overview["by_platform"] == {"x": 1, "reddit": 1}
        assert overview["muse_status"] == "ok" and overview["muse_last_ingest_at"]
        assert overview["muse_sources"]["reddit-muse-feed"]["item_count_24h"] == 1
        assert overview["cross_platform_count"] == 1
        assert len(overview["top_clusters"]) == 1 and len(overview["top_items"]) == 2
        assert "last_run" not in overview

        listing = await call(
            session, "list_trends", date=day, days=2, platform="x", category="opensource",
            query="本地推理", sort="cross_platform", trend_state="new", workbench_status="inbox",
            starred=False, page_size=1000,
        )
        assert listing["total"] == 1 and listing["page_size"] == 50
        row = listing["items"][0]
        assert row["score_final"] > 0 and row["cluster_platform_count"] == 2
        assert row["category"] == "opensource" and {"opensource", "ai"} <= set(row["topics"])
        all_ai = await call(session, "list_trends", date=day, days=1, category="ai")
        assert all_ai["total"] == overview["by_category"]["ai"] == 2
        assert not {"note", "content_snippet", "raw_payload", "transcript"} & row.keys()
        item_id = row["id"]
        page = await call(session, "list_trends", page_size=-1, page=2, sort="time")
        assert (page["page_size"], page["pages"], len(page["items"])) == (1, 2, 1)
        assert (await call(session, "list_trends", query="benchmark", days=0))["total"] == 1

        result = await call(session, "list_cross_platform_clusters", min_platforms=2, limit=1)
        assert result["total"] == 1
        cluster = result["clusters"][0]
        assert {member["platform"] for member in cluster["items"]} == {"x", "reddit"}
        assert cluster["id"] == row["cluster_id"]
        assert (await call(session, "list_cross_platform_clusters", min_platforms=3))["total"] == 0

        detail = await call(session, "get_trend_detail", item_id=item_id)
        assert detail["topics"] == row["topics"] and "auto_tags" not in detail
        assert detail["content_snippet"] == mixed_drop[0]["title"]
        assert detail["note"] == "" and detail["user_tags"] == []
        assert detail["has_transcript"] is False
        assert detail["cluster_items"][0]["platform"] == "reddit"
        assert "raw_payload" not in json.dumps(detail) and "dedup_key" not in detail

        updated = await call(
            session, "update_workbench_item", item_id=item_id, workbench_status="drafting",
            note="  选题备忘  ", user_tags=["开源", " 开源 ", "", "效率"], starred=True,
        )
        assert updated["starred"] and updated["workbench_status"] == "drafting"
        assert updated["note"] == "选题备忘" and updated["user_tags"] == ["开源", "效率"]
        picks = await call(session, "list_trends", query="备忘", starred=True, sort="engagement")
        assert picks["total"] == 1 and picks["items"][0]["id"] == item_id

        mixed_drop[0]["metrics"]["likes"] += 500
        repeat = await call(session, "ingest_muse_trends", payload=mixed_drop)
        assert repeat["total_updated"] == 2 and repeat["total_new"] == 0
        changed = await call(session, "get_trend_detail", item_id=item_id)
        assert changed["trend_state"] == "rising" and changed["note"] == "选题备忘"
        md = await call(session, "get_daily_briefing")
        assert md.startswith("# 每日趋势简报") and "选题备忘" in md and "跨平台共振主题" in md
        assert await call(session, "get_muse_collection_prompt") == expected

        resources = (await session.list_resources()).resources
        assert {str(resource.uri) for resource in resources} == {
            "workbench://overview/today", "workbench://briefing/today", "workbench://prompt/muse"
        }
        for resource in resources:
            text = (await session.read_resource(resource.uri)).contents[0].text
            if "overview" in str(resource.uri):
                assert json.loads(text)["starred"] == 1
            elif "briefing" in str(resource.uri):
                assert text == md
            else:
                assert text == expected

        cleared = await call(session, "update_workbench_item", item_id=item_id,
                             note="", user_tags=[], starred=False)
        assert cleared["note"] == "" and cleared["user_tags"] == [] and not cleared["starred"]
        assert cleared["workbench_status"] == "drafting"


async def test_validation_errors_are_actionable_and_do_not_echo_inputs(settings, mixed_drop):
    async with connected(settings) as session:
        for field in ("platform", "category", "trend_state", "workbench_status", "sort"):
            result = await session.call_tool("list_trends", {field: "PRIVATE_MISTYPED_VALUE"})
            assert result.isError and field in result.content[0].text
            assert "PRIVATE_MISTYPED_VALUE" not in result.model_dump_json()
        for name, args, message in [
            ("get_overview", {"date": "2026-02-30"}, "YYYY-MM-DD"),
            ("get_overview", {"date": "9999-12-31"}, "YYYY-MM-DD"),
            ("get_daily_briefing", {"days": 0}, "days"),
            ("list_trends", {"page": 0}, "page"),
            ("list_trends", {"query": "x" * 257}, "query"),
            ("list_cross_platform_clusters", {"min_platforms": 7}, "min_platforms"),
            ("get_trend_detail", {"item_id": 88}, "Item not found"),
            ("get_trend_detail", {"item_id": 2**64}, "item_id"),
            ("update_workbench_item", {"item_id": 88}, "at least one"),
            ("update_workbench_item", {"item_id": 88, "starred": True}, "Item not found"),
            ("update_workbench_item", {"item_id": 1, "note": "x" * 20001}, "note"),
            ("update_workbench_item", {"item_id": 1, "user_tags": ["x"] * 51}, "user_tags"),
            ("update_workbench_item", {"item_id": 1, "user_tags": ["x" * 81]}, "80"),
            ("update_workbench_item", {"item_id": 1, "workbench_status": "gone"}, "workbench_status"),
            ("ingest_muse_trends", {"payload": "{bad json"}, "get_muse_collection_prompt"),
            ("ingest_muse_trends", {"payload": [], "format": "bad"}, "format"),
            ("get_muse_collection_prompt", {}, "MUSE_PROMPT_START"),
        ]:
            result = await session.call_tool(name, args)
            assert result.isError and message in result.content[0].text, result
            assert str(settings.root) not in result.model_dump_json()

        with Database(settings).connect(write=True) as db:
            db.execute("UPDATE sources SET enabled=0 WHERE id='reddit-muse-feed'")
        result = await session.call_tool("ingest_muse_trends", {"payload": mixed_drop})
        assert result.isError and "Enable" in result.content[0].text
        assert (await call(session, "get_overview"))["total"] == 0  # Mixed drop rolled back.
        csv = "title,url\n新工具,https://x.com/test/status/102"
        assert (await call(session, "ingest_muse_trends", payload=csv, format="csv"))["total_new"] == 1


async def test_fetch_uses_only_enabled_network_sources_and_respects_live_jobs(
    database, settings, monkeypatch
):
    seen = set()

    async def offline_check(self, source, *, doctor):
        assert not doctor
        seen.add(source.id)
        return ConnectorResult(
            [Item(title=source.name, url=f"https://example.org/{source.id}")], "offline",
            diagnostics={"private": "hidden diagnostics"},
        )

    monkeypatch.setattr(FetchService, "check", offline_check)
    async with httpx.AsyncClient() as client:
        service = FetchService(database, client)
        reserved = service.reserve("manual", "github")
        server = create_mcp_server(settings)
        with pytest.raises(ToolError, match="already running"):
            await server.call_tool("trigger_source_fetch", {})
        assert service.current()["id"] == reserved.id
        assert not seen
        with database.connect(write=True) as db:
            assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
            db.execute("UPDATE fetch_runs SET started_at=? WHERE id=?",
                       (stamp(now_utc() - timedelta(hours=2)), reserved.id))
        _, report = await server.call_tool("trigger_source_fetch", {})
        assert report["status"] == "completed" and report["total_new"] == report["source_count"] == 4
        assert seen == {"yt-fireship", "hn-front-page", "github-all", "rss-hf"}
        assert "hidden diagnostics" not in json.dumps(report)
        with pytest.raises(ToolError, match="ingest_muse_trends"):
            await server.call_tool("trigger_source_fetch", {"platform": "x"})
        with database.connect(write=True) as db:
            db.execute("UPDATE sources SET enabled=1 WHERE id='reddit-localllama'")
        seen.clear()
        await server.call_tool("trigger_source_fetch", {"platform": "reddit"})
        assert seen == {"reddit-localllama"}


def test_http_auth_isolation_origin_and_health(settings):
    app = create_http_app(replace(settings, mcp_token=TOKEN))
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"ok": True, "service": "workbench-mcp"}
        for path in ("/", "/api/items", "/api/settings", "/openapi.json", "/docs", "/sse", "/mcp/"):
            for headers in ({}, AUTH):
                assert client.get(path, headers=headers, follow_redirects=False).status_code == 404
        for method in ("GET", "POST", "OPTIONS", "DELETE", "PUT"):
            response = client.request(method, "/mcp")
            assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"
        for value in ("Bearer wrong", "Basic " + TOKEN, TOKEN, "Bearer " + TOKEN + "extra"):
            response = client.post("/mcp", headers={"Authorization": value}, json=INIT)
            assert response.status_code == 401 and TOKEN not in response.text
        assert client.post("/mcp?token=" + TOKEN, json=INIT).status_code == 401
        duplicate = [("Authorization", "Bearer " + TOKEN), ("Authorization", "Bearer other")]
        assert client.post("/mcp", headers=duplicate, json=INIT).status_code == 401
        for origin in ("https://untrusted.example", "null", "http://localhost:8765"):
            assert client.post("/mcp", headers={**AUTH, "Origin": origin}, json=INIT).status_code == 403
        response = client.post("/mcp", headers={
            **AUTH, "Accept": "application/json, text/event-stream", "Host": "desktop.example.ts.net",
        }, json=INIT)
        assert response.status_code == 200 and "mcp-session-id" not in response.headers
        assert response.json()["result"]["protocolVersion"] == LATEST_PROTOCOL_VERSION
        assert TOKEN not in response.text
        assert client.get("/mcp", headers=AUTH).status_code == 405


@pytest.mark.parametrize("value", ["", "short", "x" * 23, " " * 30])
def test_http_cli_and_middleware_fail_closed(settings, monkeypatch, capsys, value):
    cfg = replace(settings, mcp_token=value)
    monkeypatch.setattr(cli.Settings, "load", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["workbench", "mcp-http"])
    assert cli.main() == 1
    assert "workbench mcp-token" in capsys.readouterr().err
    assert not settings.db_path.exists()
    with TestClient(create_http_app(cfg)) as client:
        assert client.post("/mcp", headers=AUTH, json=INIT).status_code == 503


def test_settings_and_http_port_override(settings, monkeypatch, capsys):
    for name in ("WORKBENCH_MCP_TOKEN", "WORKBENCH_MCP_PORT", "WORKBENCH_DB_PATH", "WORKBENCH_PORT"):
        monkeypatch.delenv(name, raising=False)
    assert Settings.load(settings.root).mcp_port == 8766
    (settings.root / ".env").write_text(f"WORKBENCH_MCP_TOKEN={TOKEN}\nWORKBENCH_MCP_PORT=9010\n")
    cfg = Settings.load(settings.root)
    assert cfg.mcp_port == 9010 and cfg.capabilities()["mcp_configured"]
    assert TOKEN not in repr(cfg) and cfg.redact(f"hide {TOKEN}") == "hide [redacted]"
    monkeypatch.setenv("WORKBENCH_MCP_PORT", "9020")
    monkeypatch.setenv("WORKBENCH_MCP_TOKEN", "s" * 24)
    assert Settings.load(settings.root).mcp_port == 9020
    assert Settings.load(settings.root).mcp_token == "s" * 24
    with TestClient(create_app(cfg, enable_scheduler=False)) as client:
        response = client.get("/api/settings")
        assert response.json()["mcp_configured"] is True
        assert "mcp_token" not in response.json() and TOKEN not in response.text
        assert client.patch("/api/settings", json={"mcp_token": "bad"}).status_code == 422

    launches = []
    monkeypatch.setattr(cli.Settings, "load", lambda: cfg)
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: launches.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["workbench", "mcp-http"])
    assert cli.main() == 0 and launches[-1]["port"] == 9010 and launches[-1]["host"] == "127.0.0.1"
    monkeypatch.setattr(sys, "argv", ["workbench", "mcp-http", "--port", "9030", "--host", "::1"])
    assert cli.main() == 0 and launches[-1]["port"] == 9030 and launches[-1]["host"] == "::1"
    for port in ("0", "65536", "8765"):
        monkeypatch.setattr(sys, "argv", ["workbench", "mcp-http", "--port", port])
        assert cli.main() == 1
    assert len(launches) == 2 and TOKEN not in capsys.readouterr().err


def test_token_helper_creates_preserves_rotates_and_never_prints_secrets(settings, monkeypatch, capsys):
    path = settings.root / ".env"
    monkeypatch.delenv("WORKBENCH_MCP_TOKEN", raising=False)
    monkeypatch.setattr(cli.Settings, "load", lambda: settings)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["workbench", "mcp-token", *args])
        assert cli.main() == 0
        token = dotenv_values(path)["WORKBENCH_MCP_TOKEN"]
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        output = capsys.readouterr().out
        assert token not in output and "keep-me" not in output
        assert "mcp-stdio" in output and "cloudflared tunnel --url http://127.0.0.1:8766" in output
        return token

    initial = run()
    path.write_text("# existing\nGITHUB_TOKEN='keep-me'\nWORKBENCH_MCP_TOKEN=too-short\nOTHER=ok")
    path.chmod(0o644)
    token = run()
    assert initial != token and run() == token
    assert run("--rotate") != token
    assert path.read_text().count("WORKBENCH_MCP_TOKEN=") == 1
    assert "# existing" in path.read_text() and dotenv_values(path)["GITHUB_TOKEN"] == "keep-me"
    assert dotenv_values(path)["OTHER"] == "ok"
    assert not settings.db_path.exists()


async def test_stdio_only_emits_json_rpc_frames(settings):
    # Copy the package so even the child process resolves ROOT and .env inside tmp_path.
    backend = settings.root / "backend"
    shutil.copytree(ROOT / "backend/app", backend / "app", ignore=shutil.ignore_patterns("__pycache__"))
    child = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "app.cli", "mcp-stdio", cwd=backend,
        env={**os.environ, "WORKBENCH_DB_PATH": str(settings.db_path), "WORKBENCH_MCP_TOKEN": ""},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )

    async def send(message):
        child.stdin.write(json.dumps(message).encode() + b"\n")
        await child.stdin.drain()

    try:
        async with asyncio.timeout(15):
            await send(INIT)
            first = json.loads(await child.stdout.readline())
            assert first["jsonrpc"] == "2.0" and first["id"] == 1
            assert first["result"]["serverInfo"]["name"] == "Daily Trend Workbench"
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            await send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            second = json.loads(await child.stdout.readline())
            assert second["jsonrpc"] == "2.0" and second["id"] == 2
            assert {t["name"] for t in second["result"]["tools"]} == TOOLS
            child.stdin.close()
            assert await child.wait() == 0
            assert await child.stdout.read() == b""
            assert settings.db_path.is_file()
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
