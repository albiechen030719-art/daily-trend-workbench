from __future__ import annotations

import asyncio
import subprocess

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import Field, ValidationError

from app.common import dumps, stamp
from app.config import LOCAL_TZ
from app.db import decode, read_preferences
from app.fetch import FetchConflict
from app.models import Platform, Preferences, StrictModel
from app.pipeline.ai import GEMINI_APP, effective_settings

router=APIRouter(prefix="/api")


class FetchOptions(StrictModel):
    platform: Platform|None=None
    source_ids: list[str]|None=Field(default=None,max_length=500)
    wait: bool=False


@router.get("/health")
def health(request: Request):
    database=request.app.state.db
    cfg=effective_settings(database.settings,database.preferences())
    job = request.app.state.scheduler.scheduler.get_job("daily")
    return {"next_fetch_at": job.next_run_time.isoformat() if job and job.next_run_time else None,
            "status":"ok","ok":True,"timezone":str(LOCAL_TZ),"time":stamp(),
            "ai_configured":cfg["ai_configured"],
            "gemini_cli_available":cfg["gemini_cli_available"],
            "gemini_app_available":cfg["gemini_app_available"],
            "effective_ai_backend":cfg["effective_ai_backend"],
            "scheduler_running":request.app.state.scheduler.scheduler.running}


@router.post("/system/open-gemini-app")
async def open_gemini_app(request: Request):
    if request.query_params or await request.body():
        raise HTTPException(422, "此操作不接受参数")
    if not GEMINI_APP.is_dir():
        raise HTTPException(404, "未找到 Gemini 桌面端")
    try:
        await asyncio.to_thread(
            subprocess.run, ["/usr/bin/open", "-a", str(GEMINI_APP)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(502, "无法打开 Gemini 桌面端") from None
    return {"opened": True}


@router.get("/doctor")
async def doctor(request: Request,platform: Platform|None=None):
    result=await request.app.state.fetch.doctor(platform)
    result["ai_configured"]=settings(request)["ai_configured"]
    return result


@router.get("/settings")
def settings(request: Request):
    database=request.app.state.db
    return {**effective_settings(database.settings,database.preferences()),"timezone":str(LOCAL_TZ)}


@router.patch("/settings")
async def update_settings(request: Request,patch: dict):
    database=request.app.state.db
    if not patch or set(patch)-Preferences.model_fields.keys():
        raise HTTPException(422,"Unknown or empty settings patch")
    with database.connect(write=True) as db:
        try:
            prefs=Preferences.model_validate({**read_preferences(db).model_dump(),**patch})
        except ValidationError as exc:
            raise HTTPException(422,exc.errors()[0]["msg"]) from exc
        db.executemany("INSERT OR REPLACE INTO app_settings VALUES(?,?,?)",
                       [(k,dumps(v),stamp()) for k,v in prefs.model_dump().items() if k in patch])
    scheduler=request.app.state.scheduler
    if scheduler.scheduler.running:
        scheduler.configure()
    return settings(request)


@router.post("/fetch/run")
async def fetch_run(request: Request,response: Response,options: FetchOptions|None=None,
                    platform: Platform|None=None,wait: bool=False):
    service=request.app.state.fetch
    opts=options or FetchOptions()
    try:
        job=service.reserve("manual",platform or opts.platform,opts.source_ids)
    except FetchConflict as exc:
        raise HTTPException(409,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    task=service.start(job)
    if wait or opts.wait:
        return await asyncio.shield(task)
    response.status_code=202
    return {"run_id":job.id,"status":"running","source_count":len(job.sources)}


@router.get("/fetch/current")
def current(request: Request):
    job=request.app.state.fetch.current()
    return {"running":job is not None,"run":job}


@router.get("/fetch/runs")
def runs(request: Request,limit: int=Query(20,ge=1,le=200)):
    with request.app.state.db.connect() as db:
        rows=db.execute("SELECT * FROM fetch_runs ORDER BY id DESC LIMIT ?",(limit,))
        return {"runs":[decode(row) for row in rows]}


@router.get("/fetch/runs/{run_id}")
def get_run(request: Request,run_id: int):
    with request.app.state.db.connect() as db:
        row=db.execute("SELECT * FROM fetch_runs WHERE id=?",(run_id,)).fetchone()
    if not row:
        raise HTTPException(404,"Fetch run not found")
    return decode(row)
