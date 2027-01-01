from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi.testclient import TestClient


def test_health_settings_and_sources_crud(client: TestClient, no_gemini_cli):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["ok"] is True

    settings_res = client.get("/api/settings")
    assert settings_res.status_code == 200
    body = settings_res.json()
    assert body["ai_configured"] is False
    assert "llm_api_key" not in body

    patch_res = client.patch("/api/settings", json={"schedule_hour": 9, "schedule_minute": 30})
    assert patch_res.status_code == 200
    assert patch_res.json()["schedule_hour"] == 9
    assert patch_res.json()["schedule_minute"] == 30

    bad_patch = client.patch("/api/settings", json={"llm_api_key": "sk-secret"})
    assert bad_patch.status_code == 422

    sources = client.get("/api/sources").json()["sources"]
    assert len(sources) == 7

    created = client.post(
        "/api/sources",
        json={
            "id": "rss-custom-demo",
            "name": "Custom Tech Blog",
            "platform": "rss",
            "category": "tech",
            "config": {"url": "https://example.com/feed.xml"},
        },
    )
    assert created.status_code == 201
    assert created.json()["id"] == "rss-custom-demo"

    toggled = client.patch("/api/sources/rss-custom-demo", json={"enabled": False})
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False

    deleted = client.delete("/api/sources/rss-custom-demo")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_ingest_items_workbench_flow_and_briefing(client: TestClient, no_gemini_cli):
    now_iso = datetime.now(UTC).isoformat()
    ingest = client.post(
        "/api/ingest/items",
        json={
            "items": [
                {
                    "title": "Open-source local AI workbench released",
                    "title_zh": "本地开源热点工作台发布",
                    "url": "https://x.com/openbuilder/status/19000001001",
                    "author": "@openbuilder",
                    "category": "opensource",
                    "published_at": now_iso,
                    "likes": 2500,
                    "reposts": 500,
                    "bookmarks": 1100,
                    "summary": "支持多平台聚合与 Muse 导入",
                }
            ]
        },
    )
    assert ingest.status_code == 200
    assert ingest.json()["total_new"] == 1

    # Malformed Muse drop returns clean 422
    bad = client.post("/api/ingest/text", json={"text": "hello world no urls", "format": "markdown"})
    assert bad.status_code == 422

    # Prompt endpoint works
    prompt = client.get("/api/ingest/muse-prompt")
    assert prompt.status_code == 200
    assert "Muse Prompt" in prompt.json()["prompt"]

    # Overview + Board + Items list + Search
    overview = client.get("/api/overview?days=2").json()
    assert overview["total"] == 1
    assert overview["muse_last_ingest_at"] is not None

    board = client.get("/api/board?days=2").json()
    x_col = next(c for c in board["columns"] if c["platform"] == "x")
    assert x_col["total"] == 1
    assert x_col["status"] == "ok"

    listing = client.get("/api/items?days=2&q=热点工作台").json()
    assert listing["total"] == 1
    item_id = listing["items"][0]["id"]

    # Update workbench status, starred, note, and tags
    updated = client.patch(
        f"/api/items/{item_id}",
        json={
            "workbench_status": "drafting",
            "starred": True,
            "note": "非常适合作为下期效率工具选题",
            "user_tags": ["选题", "开源"],
        },
    )
    assert updated.status_code == 200
    detail = updated.json()
    assert detail["workbench_status"] == "drafting"
    assert detail["starred"] is True
    assert detail["user_tags"] == ["选题", "开源"]

    # Summarize returns 503 gracefully when LLM is unconfigured
    ai_res = client.post(f"/api/items/{item_id}/summarize")
    assert ai_res.status_code == 503

    # Markdown briefing includes workbench pick & note
    md = client.get("/api/briefing/markdown?days=2")
    assert md.status_code == 200
    assert "本地开源热点工作台发布" in md.text
    assert "非常适合作为下期效率工具选题" in md.text

    # File upload ingest works
    file_payload = json.dumps(
        [{"title": "Uploaded from file", "url": "https://x.com/test/status/19000001002", "likes": 300}]
    ).encode("utf-8")
    upload = client.post("/api/ingest/file", files={"file": ("drop.json", file_payload, "application/json")})
    assert upload.status_code == 200
    assert upload.json()["total_new"] == 1
    run_id = upload.json()["run_id"]
    run_res = client.get(f"/api/fetch/runs/{run_id}")
    assert run_res.status_code == 200
    assert run_res.json()["id"] == run_id


def test_security_csrf_secret_sanitization_and_default_source_protection(client: TestClient):
    # 1. Cross-origin browser POST blocked by CSRF guard
    cross = client.post(
        "/api/ingest/scan-inbox",
        headers={"Origin": "https://evil.example"},
    )
    assert cross.status_code == 403

    # Same-origin browser simple request without X-Workbench-Client blocked
    simple = client.post(
        "/api/ingest/scan-inbox",
        headers={"Origin": "http://localhost:5173"},
    )
    assert simple.status_code == 403

    # Authorized frontend header passes
    allowed = client.post(
        "/api/ingest/scan-inbox",
        headers={"Origin": "http://localhost:5173", "X-Workbench-Client": "web"},
    )
    assert allowed.status_code == 200

    # 2. Rejected credential URL never echoed in 422 response
    secret_marker = "SUPER_SECRET_RSS_TOKEN_999"
    bad_rss = client.post(
        "/api/sources",
        json={
            "id": "rss-secret-test",
            "name": "Secret RSS",
            "platform": "rss",
            "category": "tech",
            "config": {"url": f"https://example.com/feed.xml?my_auth_token={secret_marker}"},
        },
    )
    assert bad_rss.status_code == 422
    assert secret_marker not in bad_rss.text

    # 3. Remote plain HTTP LLM API base rejected; loopback HTTP allowed
    bad_llm = client.patch("/api/settings", json={"llm_api_base": "http://api.example.com/v1"})
    assert bad_llm.status_code == 422
    local_llm = client.patch("/api/settings", json={"llm_api_base": "http://127.0.0.1:11434/v1"})
    assert local_llm.status_code == 200

    # 4. Default Muse source cannot be deleted via API
    del_muse = client.delete("/api/sources/x-muse-feed")
    assert del_muse.status_code == 409


def test_two_hour_schedule(client):
    from datetime import timedelta

    from app.config import LOCAL_TZ

    assert client.patch("/api/settings", json={"schedule_interval_hours": 2}).status_code == 200
    scheduler = client.app.state.scheduler
    scheduler.configure()
    trigger = scheduler.scheduler.get_job("daily").trigger
    start = datetime(2027, 1, 1, 0, tzinfo=LOCAL_TZ)
    previous = None
    for i in range(13):
        previous = trigger.get_next_fire_time(previous, previous or start)
        assert previous == start + timedelta(hours=i * 2)
