from __future__ import annotations

import asyncio
from datetime import date as Date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.common import stamp
from app.connectors.base import ConnectorError
from app.connectors.youtube import fetch_transcript
from app.db import queries
from app.models import (
    Category,
    ItemPatch,
    ManualTopicCreate,
    Platform,
    StrictModel,
    TrendSort,
    TrendState,
    WorkbenchStatus,
)
from app.pipeline.ai import AIError, AIUnavailable, OutlineResponse, PreviousOutline
from app.pipeline.briefing import generate_item_card_markdown, generate_markdown_briefing

router=APIRouter(prefix="/api")


@router.get("/overview")
def overview(request: Request,date: Date|None=None,days: int=Query(1,ge=1,le=3650)):
    with request.app.state.db.connect() as db:
        return queries.overview(db,date,days)


@router.get("/items")
def items(request: Request,date: Date|None=None,days: int=Query(1,ge=0,le=3650),
          platform: Platform|None=None,category: Category|None=None,
          trend_state: TrendState|None=None,workbench_status: WorkbenchStatus|None=None,
          starred: bool|None=None,completed: bool|None=None,include_manual: bool|None=None,
          cluster_id: int|None=Query(None,ge=1),source_id: str|None=None,
          q: str=Query("",max_length=256),
          sort: TrendSort="score",
          include_muted: bool=False,
          page: int=Query(1,ge=1,le=1000000),page_size: int=Query(30,ge=1,le=200)):
    muted = None if include_muted else request.app.state.db.preferences().muted_keywords
    with request.app.state.db.connect() as db:
        return queries.list_items(db,day=date,days=days,platform=platform,category=category,
               trend_state=trend_state,workbench_status=workbench_status,starred=starred,
               completed=completed,include_manual=include_manual,
               cluster_id=cluster_id,source_id=source_id,q=q,sort=sort,
               muted_keywords=muted,page=page,page_size=page_size)


@router.post("/items/manual", status_code=201)
def create_manual_item(request: Request, payload: ManualTopicCreate):
    with request.app.state.db.connect(write=True) as db:
        try:
            return queries.create_manual_topic(db, payload)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


@router.post("/items/batch-summarize")
async def batch_summarize(request: Request, limit: int = Query(10, ge=1, le=20)):
    try:
        return await request.app.state.ai.batch_summarize_top(limit=limit)
    except AIUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except AIError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/items/{item_id}")
def get_item(request: Request,item_id: int):
    with request.app.state.db.connect() as db:
        item=queries.get_item(db,item_id)
    if not item:
        raise HTTPException(404,"Item not found")
    return item


@router.get("/items/{item_id}/card", response_class=PlainTextResponse)
def item_card(request: Request, item_id: int):
    item = get_item(request, item_id)
    return PlainTextResponse(
        generate_item_card_markdown(item, request.app.state.db.settings),
        media_type="text/markdown",
    )


class GeminiPromptRequest(StrictModel):
    note: str = ""
    angle_hint: str = ""
    outline: dict | None = None


@router.post("/items/{item_id}/outline", response_model=OutlineResponse)
async def item_outline(
    request: Request,
    item_id: int,
    style: Literal["video", "article"] = Query("video"),
    angle_hint: str = Query("", max_length=200),
    variety: bool = False,
    previous: PreviousOutline | None = None,
):
    item = get_item(request, item_id)
    try:
        return await request.app.state.ai.outline_item(
            item, style=style, angle_hint=angle_hint, variety=variety, previous=previous
        )
    except AIError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/items/{item_id}/gemini-prompt")
async def item_gemini_prompt(
    request: Request,
    item_id: int,
    payload: GeminiPromptRequest | None = None,
):
    item = get_item(request, item_id)
    body = payload or GeminiPromptRequest()
    return await request.app.state.ai.gemini_desktop_prompt(
        item,
        note=body.note or item.get("note") or "",
        angle_hint=body.angle_hint,
        outline=body.outline,
    )


@router.patch("/items/{item_id}")
def patch_item(request: Request,item_id: int,patch: ItemPatch):
    with request.app.state.db.connect(write=True) as db:
        try:
            item = queries.update_item(db, item_id, patch)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if not item:
            raise HTTPException(404,"Item not found")
        return item


@router.delete("/items/{item_id}")
def delete_item(request: Request, item_id: int):
    with request.app.state.db.connect(write=True) as db:
        try:
            deleted = queries.delete_manual_topic(db, item_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not deleted:
            raise HTTPException(404, "Item not found")
        return {"deleted": True, "id": item_id}


@router.post("/items/{item_id}/transcript")
async def transcript(request: Request,item_id: int,force: bool=False):
    item=get_item(request,item_id)
    if item["platform"]!="youtube":
        raise HTTPException(422,"Transcripts are only available for YouTube items")
    if item["transcript"] and not force:
        return {"transcript":item["transcript"],"cached":True}
    try:
        text=await asyncio.wait_for(asyncio.to_thread(fetch_transcript,item["canonical_url"]),timeout=35)
    except (ConnectorError,TimeoutError) as exc:
        raise HTTPException(502,str(exc) or "Transcript request timed out") from exc
    with request.app.state.db.connect(write=True) as db:
        db.execute("UPDATE trend_items SET transcript=?,updated_at=? WHERE id=?",(text,stamp(),item_id))
    return {"transcript":text,"cached":False}


@router.post("/items/{item_id}/summarize")
async def summarize(request: Request,item_id: int,force: bool=False):
    item=get_item(request,item_id)
    try:
        summary=await request.app.state.ai.summarize_item(item,force=force)
    except AIUnavailable as exc:
        raise HTTPException(503,str(exc)) from exc
    except AIError as exc:
        raise HTTPException(502,str(exc)) from exc
    return {**summary,"cached":bool(item["ai_summarized_at"] and not force)}


@router.get("/clusters")
def clusters(request: Request,date: Date|None=None,days: int=Query(3,ge=1,le=3650),
             min_platforms: int=Query(2,ge=1,le=6),limit: int=Query(100,ge=1,le=1000)):
    with request.app.state.db.connect() as db:
        rows=queries.list_clusters(db,date,days,min_platforms,limit)
    return {"clusters":rows,"total":len(rows)}


@router.get("/board")
def board(request: Request,date: Date|None=None,days: int=Query(2,ge=1,le=3650),
          limit_per_column: int=Query(12,ge=1,le=100),include_muted: bool=False):
    muted = None if include_muted else request.app.state.db.preferences().muted_keywords
    with request.app.state.db.connect() as db:
        return queries.board(db,date,days,limit_per_column,muted_keywords=muted)


@router.get("/analytics/keyword-trend")
def analytics_keyword_trend(
    request: Request,
    q: str = Query(..., min_length=1, max_length=120),
    days: int = Query(3, ge=1, le=3),
    date: Date | None = None,
):
    with request.app.state.db.connect() as db:
        return queries.keyword_trend(db, q, day=date, days=days)


@router.get("/briefing/markdown",response_class=PlainTextResponse)
def briefing(request: Request,date: Date|None=None,days: int=Query(1,ge=1,le=3650)):
    text=generate_markdown_briefing(date,days,database=request.app.state.db)
    return PlainTextResponse(text,media_type="text/markdown")
