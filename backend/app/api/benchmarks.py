"""REST API endpoints for the Benchmark Account Radar (抖音 / YouTube / 小红书)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from pydantic import Field

from app.benchmarks import (
    BenchmarkParseError,
    analyze_benchmark_account,
    discover_youtube_dark_horses,
    extract_benchmark_prompt,
    fetch_youtube_account_snapshot,
    parse_benchmark_payload,
    store,
)
from app.benchmarks.models import (
    DEFAULT_MAX_FOLLOWERS,
    DEFAULT_MIN_FOLLOWERS,
    BenchmarkAccountCreate,
    BenchmarkAccountPatch,
    BenchmarkFormat,
    BenchmarkImportRequest,
    BenchmarkNiche,
    BenchmarkPlatform,
    BenchmarkPostInput,
    BenchmarkPostPatch,
    BenchmarkSort,
    BenchmarkStatus,
    YouTubeAddChannelRequest,
    YouTubeDiscoverRequest,
)
from app.benchmarks.opencli_discovery import discover
from app.config import MAX_FILE_BYTES
from app.connectors.base import ConnectorError
from app.models import StrictModel
from app.pipeline.ai import AIError

router = APIRouter(prefix="/api/benchmarks", tags=["benchmarks"])

# Curated quick-launch search keywords tailored for 5k-10w AI / productivity / talking-head creators.
SEARCH_PRESETS = [
    {
        "label": "AI 效率工具",
        "douyin": "AI效率工具 博主",
        "xiaohongshu": "AI效率工具 宝藏工作流",
        "youtube": "AI productivity tools workflow",
    },
    {
        "label": "AI 口播拆解",
        "douyin": "AI口播 干货分享",
        "xiaohongshu": "AI口播 干货 提效",
        "youtube": "AI 工具 口播 实测",
    },
    {
        "label": "Claude / Cursor 实战",
        "douyin": "Claude Cursor AI编程 效率",
        "xiaohongshu": "Claude Cursor AI神器",
        "youtube": "Claude Code Cursor workflow",
    },
    {
        "label": "Agent / 自动化",
        "douyin": "AI智能体 自动化工作流",
        "xiaohongshu": "AI Agent 自动化 效率",
        "youtube": "AI Agent n8n automation workflow",
    },
    {
        "label": "一人公司 / 科研效率",
        "douyin": "AI科研效率 一人公司",
        "xiaohongshu": "AI科研 效率神器 一人公司",
        "youtube": "AI workflow solopreneur productivity",
    },
]


@router.get("/overview")
def benchmark_overview(request: Request):
    with request.app.state.db.connect() as db:
        data = store.overview_stats(db)
    return {**data, "search_presets": SEARCH_PRESETS}


@router.get("/prompt")
def benchmark_prompt(request: Request):
    path = request.app.state.db.settings.root / "docs/benchmark-radar-prompt.md"
    if not path.exists():
        raise HTTPException(404, "Prompt template not found")
    doc = path.read_text(encoding="utf-8")
    return {"prompt": extract_benchmark_prompt(doc), "doc": doc}


@router.get("/accounts")
def list_benchmark_accounts(
    request: Request,
    platform: BenchmarkPlatform | None = None,
    niche: BenchmarkNiche | None = None,
    content_format: BenchmarkFormat | None = None,
    status: BenchmarkStatus | None = None,
    starred: bool | None = None,
    sweet_spot_only: bool = False,
    min_followers: int | None = Query(None, ge=0),
    max_followers: int | None = Query(None, ge=0),
    q: str = Query("", max_length=256),
    sort: BenchmarkSort = "dark_horse",
    page: int = Query(1, ge=1, le=100000),
    page_size: int = Query(30, ge=1, le=200),
):
    with request.app.state.db.connect() as db:
        return store.list_accounts(
            db,
            platform=platform,
            niche=niche,
            content_format=content_format,
            status=status,
            starred=starred,
            sweet_spot_only=sweet_spot_only,
            min_followers=min_followers,
            max_followers=max_followers,
            q=q,
            sort=sort,
            page=page,
            page_size=page_size,
        )


@router.post("/accounts")
def create_benchmark_account(request: Request, payload: BenchmarkAccountCreate):
    with request.app.state.db.connect(write=True) as db:
        account, created = store.upsert_account(db, payload)
    return {"account": account, "created": created}


@router.get("/accounts/{account_id}")
def get_benchmark_account(request: Request, account_id: int):
    with request.app.state.db.connect() as db:
        account = store.get_account(db, account_id)
    if account is None:
        raise HTTPException(404, "Benchmark account not found")
    return account


@router.patch("/accounts/{account_id}")
def patch_benchmark_account(request: Request, account_id: int, patch: BenchmarkAccountPatch):
    with request.app.state.db.connect(write=True) as db:
        account = store.patch_account(db, account_id, patch)
    if account is None:
        raise HTTPException(404, "Benchmark account not found")
    return account


@router.delete("/accounts/{account_id}")
def delete_benchmark_account(request: Request, account_id: int):
    with request.app.state.db.connect(write=True) as db:
        deleted = store.delete_account(db, account_id)
    if not deleted:
        raise HTTPException(404, "Benchmark account not found")
    return {"deleted": True, "id": account_id}


@router.post("/accounts/{account_id}/posts")
def add_benchmark_post(request: Request, account_id: int, post: BenchmarkPostInput):
    with request.app.state.db.connect(write=True) as db:
        existing = store.get_account(db, account_id)
        if existing is None:
            raise HTTPException(404, "Benchmark account not found")
        created_post = store.upsert_post(db, account_id, existing["platform"], post, recompute=True)
        account = store.get_account(db, account_id)
    return {"post": created_post, "account": account}


@router.patch("/posts/{post_id}")
def patch_benchmark_post(request: Request, post_id: int, patch: BenchmarkPostPatch):
    with request.app.state.db.connect(write=True) as db:
        updated = store.patch_post(db, post_id, patch)
    if updated is None:
        raise HTTPException(404, "Benchmark post not found")
    return updated


@router.delete("/posts/{post_id}")
def delete_benchmark_post(request: Request, post_id: int):
    with request.app.state.db.connect(write=True) as db:
        deleted = store.delete_post(db, post_id)
    if not deleted:
        raise HTTPException(404, "Benchmark post not found")
    return {"deleted": True, "id": post_id}


@router.post("/accounts/{account_id}/analyze")
async def analyze_account(request: Request, account_id: int, force: bool = False):
    with request.app.state.db.connect() as db:
        account = store.get_account(db, account_id)
    if account is None:
        raise HTTPException(404, "Benchmark account not found")
    try:
        analysis = await analyze_benchmark_account(
            request.app.state.db, request.app.state.client, account, force=force
        )
    except AIError as exc:
        raise HTTPException(502, str(exc)) from exc
    with request.app.state.db.connect(write=True) as db:
        updated = store.save_analysis(db, account_id, analysis)
    return {"analysis": analysis, "account": updated}


@router.post("/accounts/{account_id}/refresh-youtube")
async def refresh_youtube_account(request: Request, account_id: int):
    with request.app.state.db.connect() as db:
        account = store.get_account(db, account_id)
    if account is None:
        raise HTTPException(404, "Benchmark account not found")
    if account["platform"] != "youtube":
        raise HTTPException(422, "仅 YouTube 账号支持一键在线刷新视频与订阅数据")
    target = account.get("profile_url") or account.get("handle")
    if not target:
        raise HTTPException(422, "该 YouTube 账号缺少主页链接或频道 ID")
    try:
        snapshot = await fetch_youtube_account_snapshot(
            target, request.app.state.client, request.app.state.db.settings, source_channel="youtube_refresh"
        )
    except ConnectorError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"刷新 YouTube 频道失败（{type(exc).__name__}）") from exc
    with request.app.state.db.connect(write=True) as db:
        updated, _ = store.upsert_account(db, snapshot, synced=True)
    return {"account": updated}


@router.post("/youtube/add")
async def add_youtube_channel(request: Request, body: YouTubeAddChannelRequest):
    try:
        snapshot = await fetch_youtube_account_snapshot(
            body.url_or_handle,
            request.app.state.client,
            request.app.state.db.settings,
            source_channel="youtube_manual",
        )
    except ConnectorError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"解析 YouTube 频道失败（{type(exc).__name__}）") from exc

    if body.niche:
        snapshot.niche = body.niche
    if body.content_format:
        snapshot.content_format = body.content_format
    snapshot.status = body.status

    with request.app.state.db.connect(write=True) as db:
        account, created = store.upsert_account(db, snapshot, synced=True)
    return {"account": account, "created": created}


@router.post("/youtube/discover")
async def discover_youtube(request: Request, body: YouTubeDiscoverRequest):
    if body.min_followers > body.max_followers:
        raise HTTPException(422, "最小粉丝数不能大于最大粉丝数")
    try:
        result = await discover_youtube_dark_horses(
            body.query,
            request.app.state.client,
            request.app.state.db.settings,
            min_followers=body.min_followers,
            max_followers=body.max_followers,
            max_channels=body.max_channels,
            include_outside_range=body.include_outside_range,
        )
    except ConnectorError as exc:
        raise HTTPException(502, str(exc)) from exc

    added = updated = 0
    saved_accounts = []
    with request.app.state.db.connect(write=True) as db:
        for snap in result["matched"]:
            acc, created = store.upsert_account(db, snap, synced=True)
            if created:
                added += 1
            else:
                updated += 1
            saved_accounts.append(acc)

    return {
        "mode": result["mode"],
        "query": result["query"],
        "scanned": result["scanned"],
        "imported": len(saved_accounts),
        "added": added,
        "updated": updated,
        "skipped_outside_range": result["skipped_outside_range"],
        "errors": result["errors"],
        "accounts": saved_accounts,
    }


@router.post("/import/text")
def import_benchmarks_text(request: Request, body: BenchmarkImportRequest):
    try:
        parsed = parse_benchmark_payload(
            body.text, fmt=body.format, default_platform=body.default_platform, source_channel="text_import"
        )
    except BenchmarkParseError as exc:
        raise HTTPException(422, str(exc)) from exc

    added = updated = 0
    saved = []
    with request.app.state.db.connect(write=True) as db:
        for item in parsed:
            acc, created = store.upsert_account(db, item)
            if created:
                added += 1
            else:
                updated += 1
            saved.append(acc)
    return {"total": len(saved), "added": added, "updated": updated, "accounts": saved}


@router.post("/import/file")
async def import_benchmarks_file(
    request: Request,
    file: UploadFile = File(...),
    default_platform: BenchmarkPlatform | None = Query(None),
):
    raw = await file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(413, "文件超过 8MB 大小限制")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise HTTPException(422, "无法解码文件，请使用 UTF-8 编码的 JSON / CSV / Markdown 文件") from exc
    try:
        parsed = parse_benchmark_payload(
            text, fmt="auto", default_platform=default_platform, source_channel="file_import"
        )
    except BenchmarkParseError as exc:
        raise HTTPException(422, str(exc)) from exc

    added = updated = 0
    saved = []
    with request.app.state.db.connect(write=True) as db:
        for item in parsed:
            acc, created = store.upsert_account(db, item)
            if created:
                added += 1
            else:
                updated += 1
            saved.append(acc)
    return {
        "filename": file.filename,
        "total": len(saved),
        "added": added,
        "updated": updated,
        "accounts": saved,
    }


@router.post("/recompute")
def recompute_all_benchmarks(
    request: Request,
    min_followers: int = Query(DEFAULT_MIN_FOLLOWERS, ge=0),
    max_followers: int = Query(DEFAULT_MAX_FOLLOWERS, ge=100),
):
    with request.app.state.db.connect(write=True) as db:
        ids = [int(r["id"]) for r in db.execute("SELECT id FROM benchmark_accounts")]
        for aid in ids:
            store.recompute_account(db, aid, min_followers=min_followers, max_followers=max_followers)
    return {"recomputed": len(ids), "min_followers": min_followers, "max_followers": max_followers}

class OpenCLISearch(StrictModel):
    platform: Literal["xiaohongshu", "douyin"]
    query: str = Field(min_length=1, max_length=100)


@router.post("/opencli/discover")
async def opencli_discover(request: Request, payload: OpenCLISearch):
    try:
        accounts, scanned, warning = await discover(payload.platform, payload.query)
    except ConnectorError as exc:
        raise HTTPException(502, str(exc)) from exc
    added = 0
    with request.app.state.db.connect(write=True) as db:
        for account in accounts:
            _, created = store.upsert_account(db, account, synced=True)
            added += int(created)
    return {"scanned": scanned, "added": added, "updated": len(accounts) - added,
            "posts": sum(len(a.posts) for a in accounts), "warning": warning}
