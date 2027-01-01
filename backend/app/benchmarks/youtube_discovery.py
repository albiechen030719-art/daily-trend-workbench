"""YouTube dark-horse channel discovery (API + Zero-Key fallback) & single-channel snapshot."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx

from app.benchmarks.models import (
    DEFAULT_MAX_FOLLOWERS,
    DEFAULT_MIN_FOLLOWERS,
    BenchmarkAccountCreate,
    BenchmarkPostInput,
)
from app.benchmarks.scoring import parse_human_count
from app.config import Settings
from app.connectors.base import ConnectorError
from app.connectors.youtube import API_URL, ATOM_URL, parse_youtube, resolve_youtube_channel
from app.models import CHANNEL_ID

YT_INITIAL_DATA_RE = re.compile(r"var\s+ytInitialData\s*=\s*(\{.*?\})\s*;\s*</script>", re.S)
YT_SUB_COUNT_RE = re.compile(
    r'"subscriberCountText"\s*:\s*\{[^}]*"(?:simpleText|content)"\s*:\s*"([^"]+)"'
)
YT_SUB_METADATA_RE = re.compile(
    r'"content"\s*:\s*"([0-9.,]+\s*(?:[KkMm万亿]|千)?\s*(?:位订阅者|subscribers?|subs))"'
)
YT_HANDLE_RE = re.compile(r'"canonicalBaseUrl"\s*:\s*"(/[@][^"]+)"')
YT_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="([^"]*)"', re.I)
YT_AVATAR_RE = re.compile(r'<meta\s+property="og:image"\s+content="([^"]+)"', re.I)


def _walk_videos(node: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(node, dict):
        vr = node.get("videoRenderer")
        if isinstance(vr, dict):
            out.append(vr)
            return
        for v in node.values():
            _walk_videos(v, out)
    elif isinstance(node, list):
        for item in node:
            _walk_videos(item, out)


def extract_search_candidates_from_html(html_text: str, limit: int = 20) -> list[dict[str, str]]:
    """Extract unique candidate YouTube channels from public search HTML (zero-key)."""
    match = YT_INITIAL_DATA_RE.search(html_text)
    if not match:
        # Fallback regex extraction if ytInitialData script wrapper differs
        ids = list(dict.fromkeys(re.findall(r'"browseId"\s*:\s*"(' + CHANNEL_ID + r')"', html_text)))
        return [{"channel_id": cid, "name": ""} for cid in ids[:limit]]
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        ids = list(dict.fromkeys(re.findall(r'"browseId"\s*:\s*"(' + CHANNEL_ID + r')"', html_text)))
        return [{"channel_id": cid, "name": ""} for cid in ids[:limit]]
    videos: list[dict[str, Any]] = []
    _walk_videos(data, videos)
    seen: set[str] = set()
    candidates: list[dict[str, str]] = []
    for vr in videos:
        owner_runs = (vr.get("ownerText") or vr.get("longBylineText") or {}).get("runs") or []
        channel_id = ""
        name = ""
        for run in owner_runs:
            name = run.get("text") or name
            browse = (run.get("navigationEndpoint") or {}).get("browseEndpoint") or {}
            cid = browse.get("browseId") or ""
            if re.fullmatch(CHANNEL_ID, cid):
                channel_id = cid
                break
        if not channel_id or channel_id in seen:
            continue
        seen.add(channel_id)
        candidates.append({"channel_id": channel_id, "name": name})
        if len(candidates) >= limit:
            break
    return candidates


def parse_channel_page_meta(html_text: str) -> dict[str, Any]:
    """Extract subscriber count, handle, bio, and avatar from a YouTube channel page."""
    sub_text = ""
    if m := YT_SUB_COUNT_RE.search(html_text):
        sub_text = m.group(1)
    elif m := YT_SUB_METADATA_RE.search(html_text):
        sub_text = m.group(1)
    followers = parse_human_count(sub_text)

    handle = ""
    if m := YT_HANDLE_RE.search(html_text):
        handle = m.group(1).lstrip("/")

    bio = ""
    if m := YT_DESC_RE.search(html_text):
        bio = m.group(1).strip()

    avatar = ""
    if m := YT_AVATAR_RE.search(html_text):
        avatar = m.group(1).strip()

    return {
        "followers": followers,
        "handle": handle,
        "bio": bio,
        "avatar_url": avatar,
    }


async def fetch_youtube_account_snapshot(
    url_or_handle: str,
    client: httpx.AsyncClient,
    settings: Settings,
    *,
    source_channel: str = "youtube_radar",
) -> BenchmarkAccountCreate:
    """Fetch a YouTube channel's metadata + recent 15 videos from Atom RSS (+ API stats if available)."""
    resolved = await resolve_youtube_channel(url_or_handle, client)
    channel_id = resolved["channel_id"]
    name = resolved["name"] or channel_id

    followers = 0
    video_count = 0
    handle = ""
    bio = ""
    avatar_url = ""

    if settings.youtube_api_key:
        try:
            resp = await client.get(
                f"{API_URL}/channels",
                params={"part": "snippet,statistics", "id": channel_id},
                headers={"X-Goog-Api-Key": settings.youtube_api_key},
                follow_redirects=False,
            )
            resp.raise_for_status()
            rows = resp.json().get("items") or []
            if rows:
                row = rows[0]
                snippet = row.get("snippet") or {}
                stats = row.get("statistics") or {}
                name = snippet.get("title") or name
                handle = snippet.get("customUrl") or ""
                bio = (snippet.get("description") or "")[:3000]
                thumbs = snippet.get("thumbnails") or {}
                avatar_url = (thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
                followers = parse_human_count(stats.get("subscriberCount"))
                video_count = parse_human_count(stats.get("videoCount"))
        except httpx.HTTPError:
            pass

    if followers == 0 or not bio:
        try:
            page = await client.get(
                f"https://www.youtube.com/channel/{channel_id}",
                headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
            )
            page.raise_for_status()
            meta = await asyncio.to_thread(parse_channel_page_meta, page.text)
            followers = followers or meta["followers"]
            handle = handle or meta["handle"]
            bio = bio or meta["bio"]
            avatar_url = avatar_url or meta["avatar_url"]
        except httpx.HTTPError:
            pass

    atom = await client.get(ATOM_URL, params={"channel_id": channel_id})
    atom.raise_for_status()
    items, info = await asyncio.to_thread(parse_youtube, atom.content, 15, channel_id)
    name = name or info.get("feed_title") or channel_id

    posts: list[BenchmarkPostInput] = []
    for item in items:
        pub = item.published_at.isoformat() if hasattr(item.published_at, "isoformat") else str(item.published_at or "")
        posts.append(
            BenchmarkPostInput(
                external_id=item.external_id,
                title=item.title,
                url=item.url,
                published_at=pub,
                views=int(item.metrics.get("views") or 0),
                likes=int(item.metrics.get("likes") or 0),
                summary=(item.content_snippet or "")[:400],
            )
        )

    return BenchmarkAccountCreate(
        platform="youtube",
        account_key=f"youtube:{channel_id}",
        name=name,
        handle=handle or channel_id,
        profile_url=f"https://www.youtube.com/channel/{channel_id}",
        avatar_url=avatar_url,
        bio=bio,
        followers=followers,
        video_count=video_count or len(posts),
        source_channel=source_channel,
        posts=posts,
    )


async def discover_youtube_dark_horses(
    query: str,
    client: httpx.AsyncClient,
    settings: Settings,
    *,
    min_followers: int = DEFAULT_MIN_FOLLOWERS,
    max_followers: int = DEFAULT_MAX_FOLLOWERS,
    max_channels: int = 8,
    include_outside_range: bool = False,
) -> dict[str, Any]:
    """Search YouTube for recent niche videos and inspect candidate channels for 5k-100k dark horses."""
    mode = "youtube_api" if settings.youtube_api_key else "youtube_web_zero_key"
    channel_ids: list[str] = []

    if settings.youtube_api_key:
        try:
            resp = await client.get(
                f"{API_URL}/search",
                params={
                    "part": "snippet",
                    "type": "video",
                    "q": query,
                    "order": "relevance",
                    "maxResults": min(25, max(10, max_channels * 3)),
                },
                headers={"X-Goog-Api-Key": settings.youtube_api_key},
                follow_redirects=False,
            )
            resp.raise_for_status()
            for hit in resp.json().get("items") or []:
                cid = (hit.get("snippet") or {}).get("channelId") or ""
                if re.fullmatch(CHANNEL_ID, cid) and cid not in channel_ids:
                    channel_ids.append(cid)
        except httpx.HTTPError:
            mode = "youtube_web_zero_key"

    if not channel_ids:
        try:
            # sp=EgIIBA%3D%3D biases toward videos uploaded this month (fresh active creators)
            resp = await client.get(
                "https://www.youtube.com/results",
                params={"search_query": query, "sp": "EgIIBA%3D%3D"},
                headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
            )
            resp.raise_for_status()
            candidates = await asyncio.to_thread(
                extract_search_candidates_from_html, resp.text, min(18, max_channels * 2 + 4)
            )
            channel_ids = [c["channel_id"] for c in candidates]
        except httpx.HTTPError as exc:
            raise ConnectorError(f"YouTube 搜索请求失败（{type(exc).__name__}）") from exc

    if not channel_ids:
        return {
            "mode": mode,
            "query": query,
            "scanned": 0,
            "matched": [],
            "skipped_outside_range": 0,
            "errors": [],
        }

    sem = asyncio.Semaphore(4)
    matched: list[BenchmarkAccountCreate] = []
    skipped = 0
    errors: list[str] = []

    async def inspect(cid: str) -> BenchmarkAccountCreate | None:
        async with sem:
            try:
                return await fetch_youtube_account_snapshot(
                    cid, client, settings, source_channel="youtube_discover"
                )
            except Exception as exc:
                errors.append(f"{cid}: {type(exc).__name__}")
                return None

    snapshots = await asyncio.gather(*(inspect(cid) for cid in channel_ids[: max_channels * 2]))
    for snap in snapshots:
        if snap is None:
            continue
        in_range = (
            snap.followers == 0
            or (min_followers <= snap.followers <= max_followers)
        )
        if in_range or include_outside_range:
            matched.append(snap)
            if len(matched) >= max_channels:
                break
        else:
            skipped += 1

    return {
        "mode": mode,
        "query": query,
        "scanned": len([s for s in snapshots if s is not None]),
        "matched": matched,
        "skipped_outside_range": skipped,
        "errors": errors[:5],
    }
