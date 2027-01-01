import json
import os
import sys
from datetime import timedelta

import pytest

from app.common import now_utc, stamp
from app.connectors.base import ConnectorError
from app.connectors.opencli import read_rows
from app.ingest import ingest_data

SOURCE = {
    "id": "x-test",
    "platform": "x",
    "name": "X test",
    "category": "ai",
    "config": {"mode": "opencli", "query": 'AI OR "Claude Code"'},
}


def fake_cli(tmp_path, monkeypatch, body):
    exe = tmp_path / "opencli"
    exe.write_text(f"#!{sys.executable}\nimport sys, json, os\n" + body)
    exe.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])


def test_opencli_x_fetch(client, tmp_path, monkeypatch):
    rows = [
        {
            "id": "119",
            "author": "Example",
            "text": "New AI tool",
            "retweets": 12,
            "likes": 123,
            "views": "1.5K",
            "created_at": now_utc().strftime("%a %b %d %H:%M:%S +0000 %Y"),
        },
        {"id": "120", "text": "stale", "created_at": stamp(now_utc() - timedelta(days=2))},
        {"id": "121", "text": ""},
    ]
    monkeypatch.setenv("WORKBENCH_MCP_TOKEN", "do-not-pass")
    fake_cli(
        tmp_path,
        monkeypatch,
        f"""
assert sys.argv[1:3] == ['twitter', 'search']
assert sys.argv[4:6] == ['--product', 'live']
assert 'since:' in sys.argv[3] and 'Claude Code' in sys.argv[3]
assert 'WORKBENCH_MCP_TOKEN' not in os.environ
print(json.dumps({{"ok": True, "data": {rows!r}}}))
""",
    )
    assert client.post("/api/sources", json=SOURCE).json()["last_status"] == "idle"
    db = client.app.state.db
    report = client.post("/api/sources/x-test/test").json()
    assert report["item_count"] == 1 and report["mode_used"] == "opencli"
    run = client.post("/api/fetch/run?wait=true", json={"platform": "x"}).json()
    assert run["total_new"] == 1
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM trend_items").fetchone()
        assert row["canonical_url"] == "https://x.com/example/status/119"
        assert json.loads(row["metrics_json"]) == {"likes": 123, "reposts": 12, "views": 1500}
    stats = ingest_data(db, [{"url": "https://x.com/i/status/119", "title": "AI tool"}])
    assert stats["total_updated"] == 1 and stats["total_new"] == 0
    job = client.app.state.fetch.reserve("manual", "x", exclude_muse=True)
    assert [s.id for s in job.sources] == ["x-test"]


async def test_cli_errors_do_not_leak(tmp_path, monkeypatch):
    fake_cli(
        tmp_path,
        monkeypatch,
        'print("extension not connected: SENSITIVE",file=sys.stderr)\nsys.exit(1)',
    )
    with pytest.raises(ConnectorError, match="Chrome") as err:
        await read_rows("twitter", "search", "AI")
    assert "SENSITIVE" not in str(err.value)
    with pytest.raises(ConnectorError, match="无效"):
        await read_rows("douyin", "publish", "foo")
    with pytest.raises(ConnectorError, match="无效"):
        await read_rows("douyin", "search", "--help")


def test_radar_opencli(client, monkeypatch):
    async def run(site, action, value, *opts):
        if site == "xiaohongshu":
            if action == "search":
                return [
                    {"user_id": "abcd", "fans": "1.5万", "nickname": "AI tools"},
                    {"user_id": "abce", "fans": 4999, "nickname": "small"},
                ]
            assert value == "abcd"
            return [{"id": "note1", "title": "AI 教程", "likes": "3K"}]
        if action == "search":
            return [{"url": "https://www.douyin.com/video/123"}, {"url": "https://example.com"}]
        assert value == "123"
        return [
            {
                "aweme_id": "123",
                "author_sec_uid": "Stable_ID",
                "author": "Agent",
                "desc": "AI 工具",
                "digg": 865,
                "created": "2026-04-10 01:02:03",
            }
        ]

    monkeypatch.setattr("app.benchmarks.opencli_discovery.read_rows", run)
    for site in ["xiaohongshu", "douyin"]:

        def scan(platform):
            return client.post(
                "/api/benchmarks/opencli/discover", json={"platform": platform, "query": "AI 工具"}
            ).json()

        assert scan(site)["added"] == 1
        assert scan(site)["updated"] == 1
    with client.app.state.db.connect() as db:
        assert dict(db.execute("SELECT platform,followers FROM benchmark_accounts")) == {
            "xiaohongshu": 15000,
            "douyin": 0,
        }
        assert dict(db.execute("SELECT platform,likes FROM benchmark_posts")) == {
            "xiaohongshu": 3000,
            "douyin": 865,
        }
        assert (
            db.execute("SELECT published_at FROM benchmark_posts WHERE platform='douyin'")
            .fetchone()[0]
            .startswith("2026-04-10T01:")
        )


def test_x_search_fallback_keeps_time_window(client, tmp_path, monkeypatch):
    rows = [
        {"id": "11", "author": "OpenAI", "text": "news", "created_at": stamp()},
        {
            "id": "12",
            "author": "OpenAI",
            "text": "old",
            "created_at": stamp(now_utc() - timedelta(days=3)),
        },
        {"id": "13", "author": "Other", "text": "unrelated", "created_at": stamp()},
    ]
    fake_cli(
        tmp_path,
        monkeypatch,
        f"""
if sys.argv[2] == 'search':
    print('SearchTimeline returned an incomplete or unrecognized timeline.')
    sys.exit(1)
assert sys.argv[2:4] == ['tweets','OpenAI']
print(json.dumps({rows!r}))
""",
    )
    config = {"mode": "opencli", "query": "from:OpenAI OR from:Other filter:media OR AI"}
    assert client.post("/api/sources", json={**SOURCE, "config": config}).status_code == 201
    report = client.post("/api/sources/x-test/test").json()
    assert report["item_count"] == 1
    assert report["mode_used"] == "opencli_accounts" and report["status"] == "degraded"
    fake_cli(tmp_path, monkeypatch, 'print("429 rate limit")\nsys.exit(1)')
    report = client.post("/api/sources/x-test/test").json()
    assert report["status"] == "error" and "限流" in report["error"]


def test_opencli_reddit_fetch(client, tmp_path, monkeypatch):
    rows = [
        {
            "id": "1ywi0i6",
            "author": "EntropyMagnets",
            "subreddit": "r/LocalLLaMA",
            "title": "New open-weight model released",
            "upvotes": 2513,
            "comments": 556,
            "created_utc": int(now_utc().timestamp()),
            "url": "https://www.reddit.com/r/LocalLLaMA/comments/1ywi0i6/new_open_weight_model/",
            "url_overridden_by_dest": "https://github.com/example/open-model",
            "selftext": "Benchmarks inside.",
        },
        {"id": "", "title": "missing id"},
    ]
    fake_cli(
        tmp_path,
        monkeypatch,
        f"""
assert sys.argv[1:4] == ['reddit', 'subreddit', 'LocalLLaMA']
assert '--sort' in sys.argv and 'hot' in sys.argv
print(json.dumps({{"ok": True, "data": {rows!r}}}))
""",
    )
    patch_res = client.patch(
        "/api/sources/reddit-localllama",
        headers={"X-Workbench-Client": "web"},
        json={"enabled": True, "config": {"mode": "opencli", "subreddit": "LocalLLaMA", "limit": 15}},
    )
    assert patch_res.status_code == 200
    report = client.post(
        "/api/sources/reddit-localllama/test",
        headers={"X-Workbench-Client": "web"},
    ).json()
    assert report["item_count"] == 1 and report["mode_used"] == "opencli" and report["status"] == "ok"

    run = client.post(
        "/api/fetch/run?wait=true",
        headers={"X-Workbench-Client": "web"},
        json={"source_ids": ["reddit-localllama"]},
    ).json()
    assert run["status"] == "completed" and run["total_new"] == 1
    with client.app.state.db.connect() as conn:
        row = conn.execute("SELECT * FROM trend_items WHERE platform='reddit'").fetchone()
        assert row["external_id"] == "1ywi0i6"
        assert row["external_url"] == "https://github.com/example/open-model"
        assert json.loads(row["metrics_json"]) == {"score": 2513, "comments": 556}
