"""Network operations happen outside SQLite write transactions."""
from __future__ import annotations

import asyncio
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

import httpx

from app.common import dumps, now_utc, stamp
from app.config import LOCAL_TZ
from app.connectors import ConnectorResult, registry
from app.connectors.opencli import OpenCLIRedditConnector, OpenCLIXConnector
from app.db import Database, decode, read_preferences, recover_runs
from app.models import Source
from app.pipeline import refresh_pipeline, save_items


class FetchConflict(Exception):
    pass


@dataclass
class FetchRequest:
    id: int
    sources: list[Source]


class FetchService:
    def __init__(self,database: Database,client: httpx.AsyncClient):
        self.db=database
        self.client=client
        self.connectors=registry(client,database.settings)
        self.opencli = OpenCLIXConnector(client, database.settings)
        self.opencli_reddit = OpenCLIRedditConnector(client, database.settings)
        self._limit=asyncio.Semaphore(6)
        self.tasks=set()

    async def check(self,source: Source, *, doctor: bool=True) -> ConnectorResult:
        if source.config.get("mode") == "opencli" and source.platform == "x":
            connector = self.opencli
        elif source.config.get("mode") == "opencli" and source.platform == "reddit":
            connector = self.opencli_reddit
        else:
            connector = self.connectors[source.platform]
        method=connector.health_check if doctor else connector.fetch
        # Reddit already limits its own requests. Don't occupy every shared slot waiting for it.
        if source.platform=="reddit":
            return await method(source)
        async with self._limit:
            return await method(source)

    async def doctor(self, platform: str|None=None) -> dict:
        sources=self.db.sources(platform=platform)
        results=await asyncio.gather(*(self.check(s) for s in sources))
        reports=[{**r.report(s),"enabled":s.enabled} for s,r in zip(sources,results,strict=True)]
        with self.db.connect() as db:
            sqlite_info={"journal_mode":db.execute("PRAGMA journal_mode").fetchone()[0],
                         "foreign_keys":bool(db.execute("PRAGMA foreign_keys").fetchone()[0]),
                         "busy_timeout":db.execute("PRAGMA busy_timeout").fetchone()[0],
                         "fts5":db.execute("SELECT count(*) FROM trend_items_fts").fetchone()[0]>=0,
                         "quick_check":db.execute("PRAGMA quick_check").fetchone()[0]}
        counts=Counter(r.status for r in results)
        return {"ok":not counts["error"] and sqlite_info["quick_check"]=="ok",
                "checked_at":stamp(),"timezone":str(LOCAL_TZ),"database":sqlite_info,
                "counts":{key:counts[key] for key in ("ok","degraded","error","waiting_ingest")},
                "sources":reports,**self.db.settings.capabilities()}

    def reserve(self,trigger: str="manual",platform: str|None=None,
                source_ids: list[str]|None=None, *, exclude_muse: bool=False) -> FetchRequest:
        sources=self.db.sources(enabled_only=True,platform=platform)
        if exclude_muse:
            sources = [s for s in sources if not s.is_muse]
        if source_ids:
            sources=[s for s in sources if s.id in source_ids]
            if {s.id for s in sources}!=set(source_ids):
                raise ValueError("Unknown, disabled or mismatched source IDs")
        if not sources:
            raise ValueError("No enabled sources match")
        with self.db.connect(write=True) as db:
            recover_runs(db)
            try:
                run_id=db.execute("""INSERT INTO fetch_runs(trigger,status,started_at,details_json)
                                      VALUES(?,'running',?,?)""",
                                   (trigger,stamp(),dumps({"source_count":len(sources),"sources":[]}))).lastrowid
            except sqlite3.IntegrityError as exc:
                raise FetchConflict("A fetch is already running") from exc
        return FetchRequest(run_id,sources)

    def current(self) -> dict|None:
        with self.db.connect() as db:
            row=db.execute("SELECT * FROM fetch_runs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
        if row and row["started_at"] < stamp(now_utc()-timedelta(hours=1)):
            with self.db.connect(write=True) as db:
                recover_runs(db)
                row=db.execute("SELECT * FROM fetch_runs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
        return decode(row) if row else None

    def start(self,request: FetchRequest) -> asyncio.Task:
        task=asyncio.create_task(self.execute(request))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def close(self):
        if self.tasks:
            await asyncio.gather(*list(self.tasks),return_exceptions=True)

    async def execute(self,request: FetchRequest) -> dict:
        try:
            results=await asyncio.gather(*(self.check(s,doctor=False) for s in request.sources))
            summary = await asyncio.to_thread(self._finish,request,results)
        except (Exception,asyncio.CancelledError) as exc:
            with self.db.connect(write=True) as db:
                db.execute("""UPDATE fetch_runs SET status='failed',finished_at=?,details_json=?
                            WHERE id=? AND status='running'""",
                            (stamp(),dumps({"error":type(exc).__name__}),request.id))
            raise
        prefs = self.db.preferences()
        if prefs.auto_summarize_top_n > 0:
            from contextlib import suppress

            from app.pipeline.ai import AIClient, AIError, AIUnavailable

            with suppress(AIUnavailable, AIError, Exception):
                await AIClient(self.db, self.client).batch_summarize_top(prefs.auto_summarize_top_n)
        return summary

    def _finish(self,request: FetchRequest,results: list[ConnectorResult]) -> dict:
        now=now_utc()
        totals={"total_fetched":0,"total_new":0,"total_updated":0}
        details=[]
        seen_in_run: set[str]=set()
        with self.db.connect(write=True) as db:
            for source,result in zip(request.sources,results,strict=True):
                if result.status=="waiting_ingest":
                    # A scheduled check must not erase successful Muse ingestion metadata.
                    details.append(result.report(source))
                    continue
                counts={}
                if result.items:
                    db.execute("SAVEPOINT source_batch")
                    try:
                        counts=save_items(db,source,result.items,now,seen_in_run=seen_in_run)
                    except (ValueError,sqlite3.IntegrityError,TypeError) as exc:
                        db.execute("ROLLBACK TO source_batch")
                        result.status="error"
                        result.error=f"Invalid source data ({type(exc).__name__})"
                    finally:
                        db.execute("RELEASE source_batch")
                for key,value in counts.items():
                    totals[key]+=value
                db.execute("""UPDATE sources SET last_fetched_at=?,last_status=?,last_mode=?,last_error=?,
                    consecutive_failures=CASE WHEN ?='error' THEN consecutive_failures+1 ELSE 0 END,
                    updated_at=? WHERE id=?""",
                    (stamp(now),result.status,result.mode_used,result.error,result.status,stamp(now),source.id))
                details.append({**result.report(source),**counts})
            refresh_pipeline(db,now=now,retention_days=read_preferences(db).retention_days)
            states={result.status for result in results}-{"waiting_ingest"}
            status=("failed" if states=={"error"} else "partial" if states & {"error","degraded"} else "completed")
            db.execute("""UPDATE fetch_runs SET status=?,finished_at=?,total_fetched=?,total_new=?,
                        total_updated=?,details_json=? WHERE id=?""",
                        (status,stamp(),totals["total_fetched"],totals["total_new"],totals["total_updated"],
                         dumps({"source_count":len(details),"sources":details}),request.id))
            return decode(db.execute("SELECT * FROM fetch_runs WHERE id=?",(request.id,)).fetchone())
