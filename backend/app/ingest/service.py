"""Atomic per-file ingestion, shared by HTTP, CLI, and the inbox watcher."""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

from app.common import dumps, now_utc, stamp
from app.config import MAX_FILE_BYTES
from app.db import Database, as_source, read_preferences
from app.ingest.muse_parser import FORMATS, MuseParseError, parse_muse
from app.pipeline import refresh_pipeline, save_items


def _safe_archive_name(prefix: str, original_name: str, max_bytes: int = 190) -> str:
    """Ensure archive filename + optional `.error.txt` stays well under POSIX 255-byte NAME_MAX."""
    p = Path(original_name)
    suffix = p.suffix[:16]
    stem = p.stem or "drop"
    budget = max(8, max_bytes - len(prefix.encode("utf-8")) - len(suffix.encode("utf-8")))
    encoded = stem.encode("utf-8")
    if len(encoded) > budget:
        stem = encoded[:budget].decode("utf-8", errors="ignore") or "drop"
    return f"{prefix}{stem}{suffix}"


class IngestUnavailable(ValueError):
    pass


def read_drop(path: Path) -> bytes:
    with path.open("rb") as f:
        return f.read(MAX_FILE_BYTES+1)


def _resolve_target_source(db: sqlite3.Connection, platform: str, requested_source_id: str):
    if platform == "reddit":
        candidate_id = requested_source_id if requested_source_id.startswith("reddit-") else "reddit-muse-feed"
        row = db.execute(
            """SELECT * FROM sources WHERE id=? AND platform='reddit'
               AND enabled AND deleted_at IS NULL""",
            (candidate_id,),
        ).fetchone()
        if not row:
            row = db.execute(
                """SELECT * FROM sources WHERE id='reddit-muse-feed' AND platform='reddit'
                   AND enabled AND deleted_at IS NULL"""
            ).fetchone()
        if not row:
            raise IngestUnavailable("Muse Reddit source (reddit-muse-feed) is missing or disabled")
        return row
    row = db.execute(
        """SELECT * FROM sources WHERE id=? AND platform='x'
           AND enabled AND deleted_at IS NULL""",
        (requested_source_id,),
    ).fetchone()
    if not row or not as_source(row).is_muse:
        raise IngestUnavailable("Muse X source is missing or disabled")
    return row


def ingest_data(database: Database, data: bytes|str|dict|list, *, trigger: str="ingest_api",
                filename: str|None=None, format: str="auto", source_id: str="x-muse-feed") -> dict:
    started=now_utc()
    details={"source_id":source_id,"mode_used":"muse","filename":Path(filename).name if filename else None}
    try:
        items=parse_muse(data,format,filename=filename)
        grouped: dict[str, list] = {}
        for item in items:
            plat = item.platform or ("reddit" if source_id.startswith("reddit-") else "x")
            grouped.setdefault(plat, []).append(item)

        totals = {"total_fetched": 0, "total_new": 0, "total_updated": 0}
        touched_sources: list[str] = []
        with database.connect(write=True) as db:
            seen_in_run: set[str] = set()
            for plat, batch in grouped.items():
                row = _resolve_target_source(db, plat, source_id)
                src = as_source(row)
                counts = save_items(db, src, batch, started, seen_in_run=seen_in_run)
                for key, val in counts.items():
                    totals[key] += val
                touched_sources.append(src.id)
            refresh_pipeline(db,now=started,retention_days=read_preferences(db).retention_days)
            finished=stamp()
            for sid in touched_sources:
                db.execute("""UPDATE sources SET last_fetched_at=?,last_status='ok',last_mode='muse',
                            last_error=NULL,consecutive_failures=0,updated_at=? WHERE id=?""",
                            (finished,finished,sid))
            details["sources_updated"] = touched_sources
            if len(touched_sources) == 1:
                details["source_id"] = touched_sources[0]
            run_id=db.execute("""INSERT INTO fetch_runs(trigger,status,started_at,finished_at,
                        total_fetched,total_new,total_updated,details_json) VALUES(?, 'completed',?,?,?,?,?,?)""",
                        (trigger,stamp(started),finished,totals["total_fetched"],totals["total_new"],
                         totals["total_updated"],dumps(details))).lastrowid
        return {"run_id":run_id,"status":"completed",**totals,**details}
    except MuseParseError as exc:
        with database.connect(write=True) as db:
            db.execute("""INSERT INTO fetch_runs(trigger,status,started_at,finished_at,details_json)
                       VALUES(?,'failed',?,?,?)""",
                       (trigger,stamp(started),stamp(),dumps({**details,"error":str(exc)})))
        raise


class InboxWatcher:
    def __init__(self,database: Database):
        self.database=database
        self.folder=database.settings.inbox

    def _recover_abandoned_claims(self, max_age_seconds: float = 120.0) -> None:
        now = time.time()
        for entry in sorted(self.folder.iterdir()):
            if not entry.name.startswith(".reading_") or not entry.is_file() or entry.is_symlink():
                continue
            try:
                if now - entry.stat().st_mtime < max_age_seconds:
                    continue
                recovered = self.folder / _safe_archive_name(
                    "recovered_" + now_utc().strftime("%Y%m%dT%H%M%SZ_"), entry.name.removeprefix(".reading_") + ".txt"
                )
                entry.rename(recovered)
            except OSError:
                continue

    def scan(self, *, min_age: float=0.0) -> dict:
        result={"processed":0,"failed":0,"skipped":0,"total_fetched":0,"total_new":0,
                "total_updated":0,"files":[]}
        x_src=self.database.source("x-muse-feed")
        r_src=self.database.source("reddit-muse-feed")
        if not ((x_src and x_src.enabled) or (r_src and r_src.enabled)):
            return {**result,"waiting":"Muse sources (x-muse-feed / reddit-muse-feed) are missing or disabled"}
        self._recover_abandoned_claims()
        for path in sorted(self.folder.iterdir()):
            if (path.name.startswith(".") or path.name.lower()=="readme.md"
                    or path.suffix.lower() not in FORMATS or path.is_symlink() or not path.is_file()):
                continue
            token=uuid4().hex[:8]
            prefix=now_utc().strftime("%Y%m%dT%H%M%S%fZ_")+token+"_"
            archive=_safe_archive_name(prefix,path.name)
            claim=self.folder/(".reading_"+token)
            try:
                if time.time()-path.stat().st_mtime<min_age:
                    result["skipped"]+=1
                    continue
                # Atomic claim: a simultaneous HTTP and scheduled scan cannot import twice.
                path.rename(claim)
            except FileNotFoundError:
                continue
            try:
                info=ingest_data(self.database,read_drop(claim),trigger="inbox_watcher",filename=path.name)
            except MuseParseError as exc:
                dest=self.folder/"failed"/archive
                try:
                    claim.rename(dest)
                    Path(str(dest)+".error.txt").write_text(str(exc)+"\n",encoding="utf-8")
                except OSError:
                    fallback=self.folder/"failed"/(prefix+"drop"+path.suffix[:16])
                    os.replace(claim,fallback)
                    dest=fallback
                result["failed"]+=1
                result["files"].append({"filename":path.name,"status":"failed","error":str(exc),
                                       "archive":str(dest.relative_to(self.folder))})
            except (OSError,sqlite3.Error,IngestUnavailable):
                # A local DB or disk error should not classify a valid file as malformed.
                dest=path if not path.exists() else self.folder/archive
                os.replace(claim,dest)
                raise
            else:
                dest=self.folder/"processed"/archive
                try:
                    claim.rename(dest)
                except OSError:
                    fallback=self.folder/"processed"/(prefix+"drop"+path.suffix[:16])
                    os.replace(claim,fallback)
                    dest=fallback
                result["processed"]+=1
                for key in ("total_fetched","total_new","total_updated"):
                    result[key]+=info[key]
                result["files"].append({**info,"archive":str(dest.relative_to(self.folder))})
        return result
