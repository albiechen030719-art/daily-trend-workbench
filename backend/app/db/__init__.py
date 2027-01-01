"""Every request or job gets its own short-lived SQLite connection."""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

from app.common import dumps, now_utc, stamp
from app.config import Settings
from app.models import Preferences, Source

MANUAL_SOURCE_ID = "manual-workbench"


def decode(row: sqlite3.Row | dict) -> dict[str, Any]:
    out = {}
    for key, value in dict(row).items():
        if key.endswith("_json"):
            out[key[:-5]] = json.loads(value) if value is not None else []
        elif key in {"enabled", "starred", "in_sweet_spot", "is_breakout", "is_manual"}:
            out[key] = bool(value)
        elif key not in {"deleted_at"}:
            out[key] = value
    return out


def as_source(row: sqlite3.Row) -> Source:
    values = decode(row)
    return Source.model_validate({key: values[key] for key in Source.model_fields})


def insert_source(db: sqlite3.Connection, source: Source, *, seed: bool = False) -> None:
    now = stamp()
    # Soft deletion keeps the source FK and prevents a deleted preset returning on restart.
    conflict = "DO NOTHING" if seed else """DO UPDATE SET
        name=excluded.name,category=excluded.category,enabled=excluded.enabled,
        config_json=excluded.config_json,updated_at=excluded.updated_at,
        deleted_at=NULL,last_status=excluded.last_status,last_error=NULL,
        last_mode=NULL,consecutive_failures=0
        WHERE sources.deleted_at IS NOT NULL AND sources.platform=excluded.platform"""
    cursor = db.execute(f"""INSERT INTO sources
        (id,name,platform,category,enabled,config_json,last_status,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) {conflict}""",
        (source.id, source.name, source.platform, source.category, source.enabled,
         dumps(source.config),
         "waiting_ingest" if source.is_muse else "idle",
         now, now))
    if not cursor.rowcount and not seed:
        raise ValueError("Source ID already exists or belongs to another platform")


def refresh_counts(db: sqlite3.Connection) -> None:
    db.execute("""UPDATE sources SET item_count_24h=(
        SELECT count(*) FROM trend_items t WHERE t.source_id=sources.id AND t.last_seen_at>=?)""",
        (stamp(now_utc()-timedelta(hours=24)),))


def read_preferences(db: sqlite3.Connection) -> Preferences:
    return Preferences.model_validate({k: json.loads(v) for k,v in db.execute(
        "SELECT key,value_json FROM app_settings") if k in Preferences.model_fields})


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.settings.db_path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=5000")
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def initialize(self) -> None:
        self.settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        for folder in ("processed","failed"):
            (self.settings.inbox/folder).mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        path = self.settings.sources_path
        presets = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        sources = [Source.model_validate(s) for s in (presets or {}).get("sources",[])]
        if len({s.id for s in sources}) != len(sources):
            raise ValueError("Duplicate source IDs in sources.yaml")
        with self.connect(write=True) as db:
            for source in sources:
                insert_source(db,source,seed=True)
            # Voice samples are opt-in. Only persist them on an explicit settings change.
            db.executemany("INSERT OR IGNORE INTO app_settings VALUES (?,?,?)",
                        [(k,dumps(v),stamp()) for k,v in Preferences().model_dump(exclude={"voice_samples"}).items()])
            _migrate_topics(db)
            _migrate_workbench_fields(db)
            _migrate_dedup_keys(db)
            _ensure_manual_source(db)
            refresh_counts(db)
            # Other web, CLI or MCP processes may still own a live reservation.
            recover_runs(db)

    def sources(self, *, enabled_only: bool = False, platform: str | None = None) -> list[Source]:
        with self.connect() as db:
            rows = db.execute("""SELECT * FROM sources WHERE deleted_at IS NULL AND id<>?
                                AND (?=0 OR enabled) AND (? IS NULL OR platform=?) ORDER BY rowid""",
                              (MANUAL_SOURCE_ID,enabled_only,platform,platform))
            return [as_source(row) for row in rows]

    def source(self, source_id: str) -> Source | None:
        if source_id == MANUAL_SOURCE_ID:
            return None
        with self.connect() as db:
            row = db.execute("SELECT * FROM sources WHERE id=? AND deleted_at IS NULL",
                            (source_id,)).fetchone()
            return as_source(row) if row else None

    def preferences(self) -> Preferences:
        with self.connect() as db:
            return read_preferences(db)

    def sync_yaml(self) -> int:
        path = self.settings.sources_path
        path.parent.mkdir(exist_ok=True,parents=True)
        sources = [s.model_dump() for s in self.sources()]
        # A crash during export must not corrupt the next startup.
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            yaml.safe_dump({"sources":sources}, f, sort_keys=False,allow_unicode=True)
        try:
            os.replace(f.name,path)
        finally:
            Path(f.name).unlink(missing_ok=True)
        return len(sources)


def _migrate_topics(db: sqlite3.Connection) -> None:
    """Check and alter under the same IMMEDIATE lock for concurrent CLI/web startup."""
    from app.pipeline.tagging import reindex_items

    columns = {row["name"] for row in db.execute("PRAGMA table_info(trend_items)")}
    for column in ("topics_json", "auto_tags_json"):
        if column not in columns:
            db.execute(f"ALTER TABLE trend_items ADD COLUMN {column} TEXT NOT NULL DEFAULT '[]'")
    # A still-running pre-migration server can insert rows with the new defaults.
    reindex_items(db, missing_only=True)
    if db.execute("PRAGMA user_version").fetchone()[0] < 2:
        db.execute("PRAGMA user_version=2")


def _migrate_workbench_fields(db: sqlite3.Connection) -> None:
    """Idempotently add manual-topic, deadline (`due_at`) and completion (`completed_at`) columns."""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(trend_items)")}
    if "is_manual" not in columns:
        db.execute(
            "ALTER TABLE trend_items ADD COLUMN is_manual INTEGER NOT NULL DEFAULT 0 CHECK (is_manual IN (0,1))"
        )
    if "due_at" not in columns:
        db.execute("ALTER TABLE trend_items ADD COLUMN due_at TEXT")
    if "completed_at" not in columns:
        db.execute("ALTER TABLE trend_items ADD COLUMN completed_at TEXT")


def _ensure_manual_source(db: sqlite3.Connection) -> None:
    """Ensure the hidden internal source exists so manual topics satisfy the sources FK."""
    now = stamp()
    db.execute(
        """INSERT OR IGNORE INTO sources
           (id,name,platform,category,enabled,config_json,last_status,created_at,updated_at)
           VALUES(?,?,?,?,0,'{}','idle',?,?)""",
        (MANUAL_SOURCE_ID, "自建选题", "rss", "ai", now, now),
    )


def _migrate_dedup_keys(db: sqlite3.Connection) -> int:
    """Idempotently migrate legacy global `url:...` dedup keys to `<platform>:url:...`."""
    from app.pipeline.tagging import CLASSIFICATION_COLUMNS, classification_fields, supplied_tags

    legacy = db.execute(
        """SELECT id, platform, dedup_key, starred, workbench_status, note, user_tags_json,
                  transcript, seen_count, tags_json, auto_tags_json
           FROM trend_items WHERE dedup_key LIKE 'url:%' ORDER BY id"""
    ).fetchall()
    if not legacy:
        return 0
    for row in legacy:
        new_key = f"{row['platform']}:{row['dedup_key']}"
        existing = db.execute(
            f"""SELECT {CLASSIFICATION_COLUMNS}, starred, workbench_status, note, user_tags_json, transcript
               FROM trend_items WHERE dedup_key=?""",
            (new_key,),
        ).fetchone()
        if existing:
            merged_starred = int(bool(existing["starred"] or row["starred"]))
            merged_status = (
                existing["workbench_status"]
                if existing["workbench_status"] != "inbox"
                else row["workbench_status"]
            )
            merged_note = "\n\n".join(dict.fromkeys(n for n in (existing["note"], row["note"]) if n))
            fields = classification_fields(existing, supplied_tags(row))
            merged_tags = dumps(
                list(dict.fromkeys([*json.loads(existing["user_tags_json"]), *json.loads(row["user_tags_json"])]))
            )
            merged_transcript = existing["transcript"] or row["transcript"]
            db.execute(
                """UPDATE trend_items SET starred=?,workbench_status=?,note=?,user_tags_json=?,
                   transcript=?,seen_count=max(seen_count,?),tags_json=?,topics_json=?,auto_tags_json=?
                   WHERE id=?""",
                (
                    merged_starred,
                    merged_status,
                    merged_note,
                    merged_tags,
                    merged_transcript,
                    row["seen_count"],
                    fields["tags_json"],
                    fields["topics_json"],
                    fields["auto_tags_json"],
                    existing["id"],
                ),
            )
            db.execute("DELETE FROM trend_items WHERE id=?", (row["id"],))
        else:
            db.execute("UPDATE trend_items SET dedup_key=? WHERE id=?", (new_key, row["id"]))
    return len(legacy)


def recover_runs(db: sqlite3.Connection) -> None:
    db.execute("""UPDATE fetch_runs SET status='failed',finished_at=?,details_json=?
               WHERE status='running' AND started_at < ?""",
               (stamp(),dumps({"error":"Interrupted fetch timed out"}),stamp(now_utc()-timedelta(hours=1))))
