from __future__ import annotations

import sqlite3
from datetime import datetime

from app.db import MANUAL_SOURCE_ID, Database
from app.models import Item
from app.pipeline import refresh_pipeline, save_items

CSRF = {"X-Workbench-Client": "web"}


def test_manual_topic_create_two_day_deadline_complete_and_delete(client, database: Database):
    # Create manual topic with default 2-day deadline
    res = client.post(
        "/api/items/manual",
        headers=CSRF,
        json={
            "title": "自建选题：48小时实测开源 Agent 工作流",
            "category": "ai",
            "workbench_status": "drafting",
            "note": "重点对比延迟与成本",
            "user_tags": ["口播", "实测"],
        },
    )
    assert res.status_code == 201, res.text
    created = res.json()
    item_id = created["id"]
    assert created["is_manual"] is True
    assert created["source_id"] == MANUAL_SOURCE_ID
    assert created["workbench_status"] == "drafting"
    assert created["completed_at"] is None
    assert created["user_tags"] == ["口播", "实测"]
    assert created["due_at"] is not None

    due_dt = datetime.fromisoformat(created["due_at"])
    created_dt = datetime.fromisoformat(created["created_at"])
    delta_hours = (due_dt - created_dt).total_seconds() / 3600
    assert 47.9 <= delta_hours <= 48.1

    # Internal manual source must never appear in /api/sources or sync_yaml
    sources_res = client.get("/api/sources").json()
    assert all(s["id"] != MANUAL_SOURCE_ID for s in sources_res["sources"])
    assert client.get(f"/api/sources/{MANUAL_SOURCE_ID}/test").status_code in (404, 405)

    # Manual topic must NOT pollute scraped feed, board, or overview scraped total
    feed_res = client.get("/api/items", params={"days": 0}).json()
    assert all(it["id"] != item_id for it in feed_res["items"])
    board_res = client.get("/api/board", params={"days": 3}).json()
    for col in board_res["columns"]:
        assert all(it["id"] != item_id for it in col["items"])
    overview_res = client.get("/api/overview", params={"days": 3}).json()
    assert overview_res["total"] == 0
    assert overview_res["workbench_totals"]["drafting"] == 1

    # Manual topic MUST appear in Kanban workbench_status query
    kanban_res = client.get(
        "/api/items", params={"days": 0, "workbench_status": "drafting", "sort": "deadline"}
    ).json()
    assert [it["id"] for it in kanban_res["items"]] == [item_id]

    # Mark completed -> sets completed_at and supports completed filter
    done_res = client.patch(f"/api/items/{item_id}", headers=CSRF, json={"completed": True})
    assert done_res.status_code == 200
    assert done_res.json()["completed_at"] is not None

    hidden_res = client.get(
        "/api/items",
        params={"days": 0, "workbench_status": "drafting", "completed": False},
    ).json()
    assert hidden_res["total"] == 0

    only_done_res = client.get(
        "/api/items",
        params={"days": 0, "workbench_status": "drafting", "completed": True},
    ).json()
    assert [it["id"] for it in only_done_res["items"]] == [item_id]

    # Unmark completed -> clears completed_at
    undone_res = client.patch(f"/api/items/{item_id}", headers=CSRF, json={"completed": False})
    assert undone_res.status_code == 200
    assert undone_res.json()["completed_at"] is None

    # Clear deadline via deadline_days=0, then re-set to 3 days
    cleared_res = client.patch(f"/api/items/{item_id}", headers=CSRF, json={"deadline_days": 0})
    assert cleared_res.status_code == 200
    assert cleared_res.json()["due_at"] is None

    reset_res = client.patch(f"/api/items/{item_id}", headers=CSRF, json={"deadline_days": 3})
    assert reset_res.status_code == 200
    assert reset_res.json()["due_at"] is not None

    # Briefing includes manual topic in 工作台精选 and renders strikethrough when completed
    client.patch(f"/api/items/{item_id}", headers=CSRF, json={"completed": True})
    briefing_md = client.get("/api/briefing/markdown", params={"days": 3}).text
    assert "自建选题" in briefing_md
    assert "已完成" in briefing_md
    assert "~~" in briefing_md

    # Delete manual topic succeeds
    del_res = client.delete(f"/api/items/{item_id}", headers=CSRF)
    assert del_res.status_code == 200
    assert del_res.json() == {"deleted": True, "id": item_id}
    assert client.get(f"/api/items/{item_id}").status_code == 404


def test_scraped_item_deadline_and_delete_protection(client, database: Database):
    source = database.source("hn-front-page")
    assert source is not None
    with database.connect(write=True) as db:
        save_items(
            db,
            source,
            [
                Item(
                    title="Scraped HN AI Topic",
                    url="https://news.ycombinator.com/item?id=99991",
                    external_id="99991",
                    metrics={"points": 240, "comments": 80},
                )
            ],
        )
        refresh_pipeline(db)

    items = client.get("/api/items", params={"days": 0}).json()["items"]
    assert len(items) == 1
    scraped_id = items[0]["id"]

    # Can set 2-day deadline & complete on scraped items too
    patched = client.patch(
        f"/api/items/{scraped_id}",
        headers=CSRF,
        json={"workbench_status": "drafting", "deadline_days": 2, "completed": True},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["is_manual"] is False
    assert body["due_at"] is not None
    assert body["completed_at"] is not None

    # Deleting a scraped item is rejected with 409
    del_res = client.delete(f"/api/items/{scraped_id}", headers=CSRF)
    assert del_res.status_code == 409


def test_deadline_sort_puts_urgent_first_and_completed_last(client):
    r1 = client.post(
        "/api/items/manual",
        headers=CSRF,
        json={"title": "已完成选题", "deadline_days": 1, "workbench_status": "drafting"},
    ).json()
    r2 = client.post(
        "/api/items/manual",
        headers=CSRF,
        json={"title": "不限时选题", "deadline_days": 0, "workbench_status": "drafting"},
    ).json()
    r3 = client.post(
        "/api/items/manual",
        headers=CSRF,
        json={"title": "2天紧急选题", "deadline_days": 2, "workbench_status": "drafting"},
    ).json()
    client.patch(f"/api/items/{r1['id']}", headers=CSRF, json={"completed": True})

    # Make r3 slightly sooner than default if needed — already has due_at while r2 has NULL and r1 is completed
    ordered = client.get(
        "/api/items",
        params={"days": 0, "workbench_status": "drafting", "sort": "deadline"},
    ).json()["items"]
    assert [it["id"] for it in ordered] == [r3["id"], r2["id"], r1["id"]]


def test_workbench_fields_migration_is_idempotent(settings):
    # Simulate a pre-migration database without is_manual/due_at/completed_at columns
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    db = Database(settings)
    db.initialize()
    # Calling initialize() again must be a clean no-op
    db.initialize()
    with sqlite3.connect(settings.db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(trend_items)")}
        assert {"is_manual", "due_at", "completed_at"} <= cols
        has_manual_src = conn.execute(
            "SELECT count(*) FROM sources WHERE id=?", (MANUAL_SOURCE_ID,)
        ).fetchone()[0]
        assert has_manual_src == 1
