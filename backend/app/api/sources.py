from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import AliasChoices, Field, ValidationError

from app.common import dumps, stamp
from app.connectors.base import ConnectorError, reason
from app.connectors.youtube import resolve_youtube_channel
from app.db import MANUAL_SOURCE_ID, as_source, decode, insert_source
from app.models import Category, Source, StrictModel

router=APIRouter(prefix="/api/sources")


class SourcePatch(StrictModel):
    name: str|None=None
    category: Category|None=None
    enabled: bool|None=None
    config: dict[str,Any]|None=None


class ChannelLookup(StrictModel):
    url_or_handle: str=Field(min_length=1,max_length=500,
                            validation_alias=AliasChoices("url_or_handle","url","handle"))


def _find(db,source_id: str):
    if source_id == MANUAL_SOURCE_ID:
        raise HTTPException(404,"Source not found")
    row=db.execute("SELECT * FROM sources WHERE id=? AND deleted_at IS NULL",(source_id,)).fetchone()
    if not row:
        raise HTTPException(404,"Source not found")
    return row


@router.get("")
def sources(request: Request):
    with request.app.state.db.connect() as db:
        rows=db.execute("""SELECT * FROM sources WHERE deleted_at IS NULL AND id<>? ORDER BY rowid""",
                        (MANUAL_SOURCE_ID,))
        values=[decode(r) for r in rows]
    return {"sources":values,"total":len(values)}


@router.post("",status_code=201)
def create(request: Request,source: Source):
    if source.id == MANUAL_SOURCE_ID:
        raise HTTPException(409,"Source ID is reserved")
    with request.app.state.db.connect(write=True) as db:
        try:
            insert_source(db,source)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return decode(_find(db,source.id))


@router.patch("/{source_id}")
def patch(request: Request,source_id: str,patch: SourcePatch):
    with request.app.state.db.connect(write=True) as db:
        previous=as_source(_find(db,source_id))
        try:
            updated=Source.model_validate({**previous.model_dump(),**patch.model_dump(exclude_none=True)})
        except ValidationError as exc:
            raise HTTPException(422,exc.errors()[0]["msg"]) from exc
        db.execute("""UPDATE sources SET name=?,category=?,enabled=?,config_json=?,updated_at=?
                        WHERE id=?""",
                   (updated.name,updated.category,updated.enabled,dumps(updated.config),stamp(),source_id))
        return decode(_find(db,source_id))


@router.delete("/{source_id}")
def delete(request: Request,source_id: str):
    if source_id in {"x-muse-feed","reddit-muse-feed"}:
        raise HTTPException(409,"Default Muse source cannot be deleted; disable it instead")
    with request.app.state.db.connect(write=True) as db:
        _find(db,source_id)
        db.execute("UPDATE sources SET deleted_at=?,enabled=0,updated_at=? WHERE id=?",
                   (stamp(),stamp(),source_id))
    return {"deleted":True,"id":source_id}


@router.post("/{source_id}/test")
async def test_source(request: Request,source_id: str):
    source=request.app.state.db.source(source_id)
    if not source:
        raise HTTPException(404,"Source not found")
    result=await request.app.state.fetch.check(source)
    return result.report(source)


@router.post("/resolve-youtube")
async def resolve(request: Request,channel: ChannelLookup):
    try:
        return await resolve_youtube_channel(channel.url_or_handle,request.app.state.client)
    except (ValueError,ConnectorError,httpx.HTTPError) as exc:
        raise HTTPException(422,reason(exc)) from exc


@router.post("/sync-yaml")
def sync(request: Request):
    return {"synced":request.app.state.db.sync_yaml(),"path":"config/sources.yaml"}
