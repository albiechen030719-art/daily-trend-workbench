from typing import Literal

from fastapi import APIRouter, Body, HTTPException, Request, UploadFile
from pydantic import Field

from app.config import MAX_FILE_BYTES
from app.ingest import extract_muse_prompt, ingest_data
from app.models import SLUG, StrictModel

router=APIRouter(prefix="/api/ingest")


class TextDrop(StrictModel):
    text: str=Field(min_length=1,max_length=MAX_FILE_BYTES)
    format: Literal["auto","json","csv","markdown","md","txt","text"]="auto"
    source_id: str=Field(default="x-muse-feed",pattern=SLUG)


@router.post("/items")
def ingest_items(request: Request,payload: dict|list=Body(...)):
    source_id=payload.get("source_id","x-muse-feed") if isinstance(payload,dict) else "x-muse-feed"
    if not isinstance(source_id,str):
        raise HTTPException(422,"Invalid source ID")
    return ingest_data(request.app.state.db,payload,source_id=source_id)


@router.post("/text")
def ingest_text(request: Request,drop: TextDrop):
    return ingest_data(request.app.state.db,drop.text,format=drop.format,source_id=drop.source_id)


@router.post("/file")
def ingest_file(request: Request,file: UploadFile,source_id: str="x-muse-feed"):
    data=file.file.read(MAX_FILE_BYTES+1)
    if len(data)>MAX_FILE_BYTES:
        raise HTTPException(413,"File exceeds 8 MiB")
    return ingest_data(request.app.state.db,data,filename=file.filename or "upload.txt",source_id=source_id)


@router.post("/scan-inbox")
def scan_inbox(request: Request):
    return request.app.state.watcher.scan()


@router.get("/muse-prompt")
def muse_prompt(request: Request):
    path=request.app.state.db.settings.root/"docs/muse-x-prompt.md"
    if not path.is_file():
        raise HTTPException(404,"Muse prompt not found")
    doc=path.read_text(encoding="utf-8")
    return {"prompt":extract_muse_prompt(doc) or doc,"doc":doc}
