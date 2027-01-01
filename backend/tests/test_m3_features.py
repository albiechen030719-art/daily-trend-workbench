from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.db import queries


def test_muted_keywords_filtering_and_curated_protection(client: TestClient):
    now = datetime.now(UTC).isoformat()
    ingest = client.post(
        "/api/ingest/items",
        json={
            "items": [
                {
                    "title": "Crypto meme coin hype on X",
                    "url": "https://x.com/spam/status/19100000001",
                    "category": "tech",
                    "published_at": now,
                    "likes": 500,
                },
                {
                    "title": "Claude Code architecture deep dive",
                    "url": "https://x.com/dev/status/19100000002",
                    "category": "ai",
                    "published_at": now,
                    "likes": 2200,
                },
            ]
        },
    )
    assert ingest.status_code == 200

    # Configure muted keyword "crypto"
    saved = client.patch("/api/settings", json={"muted_keywords": ["Crypto", "crypto", "  "], "auto_summarize_top_n": 5})
    assert saved.status_code == 200
    assert saved.json()["muted_keywords"] == ["Crypto"]
    assert saved.json()["auto_summarize_top_n"] == 5

    # Default listing hides muted inbox items and reports muted_hidden
    filtered = client.get("/api/items?days=2").json()
    assert filtered["total"] == 1
    assert filtered["muted_hidden"] == 1
    assert "Claude" in filtered["items"][0]["title"]

    # include_muted=true reveals all
    all_items = client.get("/api/items?days=2&include_muted=true").json()
    assert all_items["total"] == 2
    assert all_items["muted_hidden"] == 0

    # Starring a muted item protects it from being hidden
    crypto_id = next(i["id"] for i in all_items["items"] if "Crypto" in i["title"])
    client.patch(f"/api/items/{crypto_id}", json={"starred": True})
    after_star = client.get("/api/items?days=2").json()
    assert after_star["total"] == 2
    assert after_star["muted_hidden"] == 0


def test_keyword_trend_windows(client: TestClient, monkeypatch):
    url = "/api/analytics/keyword-trend?q=Claude"
    now = datetime(2026, 1, 2, 3, 37, tzinfo=UTC)  # 11:37 Beijing
    monkeypatch.setattr(queries, "now_utc", lambda: now)
    for days, first, last in [(1, "10:00", "08:00"), (2, "12-31 08:00", "01-02 04:00"),
                              (3, "12-30 06:00", "01-02 00:00")]:
        response = client.get(f"{url}&days={days}")
        assert response.status_code == 200
        body = response.json()
        assert body["days"] == days
        assert body["bucket_hours"] == days * 2
        assert len(body["points"]) == 12
        assert body["points"][0]["label"] == first
        assert body["points"][-1]["label"] == last
        assert body["peak_label"] is None
        assert client.get(f"{url}&days={days}&date=2026-01-02").json() == body
    assert client.get(url).json() == body
    for invalid in (0, 4, 7):
        assert client.get(f"{url}&days={invalid}").status_code == 422


def test_keyword_trend_historical_boundaries(client: TestClient):
    start = datetime(2025, 12, 31, 16, tzinfo=UTC)
    items = [
        {"title": f"Claude release {i}", "url": f"https://x.com/dev/status/{19100000200+i}",
         "category": "ai", "published_at": (start + timedelta(hours=offset)).isoformat()}
        for i, offset in enumerate((-1, 0, 2, 3, 24))
    ]
    assert client.post("/api/ingest/items", json={"items": items}).status_code == 200
    body = client.get("/api/analytics/keyword-trend?q=Claude&days=1&date=2026-01-01").json()
    assert body["total"] == 3
    assert [point["count"] for point in body["points"]] == [1, 2] + [0] * 10
    assert body["peak_day"] == "2026-01-01"
    assert body["peak_label"] == "02:00"
    assert body["peak_count"] == 2


def test_keyword_trend_analytics_card_export_and_offline_outline(client: TestClient, no_gemini_cli, monkeypatch):
    now = datetime.now(UTC)
    ingest = client.post(
        "/api/ingest/items",
        json={
            "items": [
                {
                    "title": "Claude 4 agent benchmark",
                    "title_zh": "Claude 智能体基准测试",
                    "url": "https://x.com/a/status/19100000101",
                    "category": "ai",
                    "published_at": now.isoformat(),
                    "likes": 1800,
                    "summary": "实测长程任务表现大幅提升",
                },
                {
                    "title": "Claude MCP workflow guide",
                    "url": "https://x.com/b/status/19100000102",
                    "category": "ai",
                    "published_at": (now - timedelta(days=2)).isoformat(),
                    "likes": 900,
                },
            ]
        },
    )
    assert ingest.status_code == 200

    assert client.post("/api/items/manual", json={"title": "Claude manual"}).status_code == 201
    with monkeypatch.context() as patch:
        patch.setattr(queries, "now_utc", lambda: now + timedelta(hours=7))
        trend = client.get("/api/analytics/keyword-trend?q=Claude")
    assert trend.status_code == 200
    body = trend.json()
    assert body["query"] == "Claude"
    assert body["total"] == 2
    assert len(body["points"]) == 12
    assert body["peak_count"] == 1

    # Standalone Markdown topic card export
    items = client.get("/api/items?days=3").json()["items"]
    item_id = items[0]["id"]
    card = client.get(f"/api/items/{item_id}/card")
    assert card.status_code == 200
    assert "# 选题卡：" in card.text
    assert "## 创作检查清单" in card.text

    # Offline structured outline works cleanly without LLM key (both video & article)
    video_outline = client.post(f"/api/items/{item_id}/outline?style=video")
    assert video_outline.status_code == 200
    assert video_outline.json()["mode"] == "offline_template"
    assert video_outline.json()["style"] == "video"
    video = video_outline.json()
    assert 3 <= len(video["sections"]) <= 4
    assert video["pain_point"] and video["attraction"]
    count = sum(c.isalnum() for c in video["spoken_script"])
    assert 220 <= count <= 350 and video["estimated_seconds"] == round(count / 4.5)
    assert "点赞" not in video["spoken_script"] and "热度" not in video["spoken_script"]

    article_outline = client.post(f"/api/items/{item_id}/outline?style=article")
    assert article_outline.status_code == 200
    assert article_outline.json()["style"] == "article"
    assert article_outline.json()["sections"] and not article_outline.json()["spoken_script"]

    # Batch summarize returns graceful 503 when LLM unconfigured
    batch = client.post("/api/items/batch-summarize?limit=5")
    assert batch.status_code == 503
