"""Universal benchmark importer: JSON, CSV/TSV, Markdown tables, and profile URL batches."""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any
from urllib.parse import unquote, urlsplit

from app.benchmarks.models import (
    BenchmarkAccountCreate,
    BenchmarkPlatform,
    BenchmarkPostInput,
)
from app.benchmarks.scoring import parse_human_count


class BenchmarkParseError(ValueError):
    pass


PLATFORM_ALIASES: dict[str, BenchmarkPlatform] = {
    "douyin": "douyin",
    "dy": "douyin",
    "抖音": "douyin",
    "tiktok": "douyin",
    "youtube": "youtube",
    "yt": "youtube",
    "油管": "youtube",
    "xiaohongshu": "xiaohongshu",
    "xhs": "xiaohongshu",
    "red": "xiaohongshu",
    "rednote": "xiaohongshu",
    "小红书": "xiaohongshu",
}

NICHE_ALIASES = {
    "ai_tools": "ai_tools",
    "ai工具": "ai_tools",
    "效率工具": "ai_tools",
    "ai_talk": "ai_talk",
    "ai口播": "ai_talk",
    "口播": "ai_talk",
    "productivity": "productivity",
    "效率": "productivity",
    "科研效率": "productivity",
    "ai_share": "ai_share",
    "分享ai": "ai_share",
    "ai分享": "ai_share",
    "other": "other",
}

FORMAT_ALIASES = {
    "talking_head": "talking_head",
    "口播": "talking_head",
    "screen_demo": "screen_demo",
    "录屏": "screen_demo",
    "演示": "screen_demo",
    "实操": "screen_demo",
    "image_text": "image_text",
    "图文": "image_text",
    "mixed": "mixed",
    "混合": "mixed",
}

URL_RE = re.compile(r"https?://[^\s<>\"'）)\]]+", re.I)


def detect_platform(raw_platform: Any, url: str = "") -> BenchmarkPlatform | None:
    if raw_platform:
        key = str(raw_platform).strip().lower()
        if key in PLATFORM_ALIASES:
            return PLATFORM_ALIASES[key]
        for alias, target in PLATFORM_ALIASES.items():
            if alias in key:
                return target
    if url:
        host = (urlsplit(url).hostname or "").lower()
        if "douyin.com" in host or "iesdouyin.com" in host:
            return "douyin"
        if "xiaohongshu.com" in host or "xhslink.com" in host:
            return "xiaohongshu"
        if "youtube.com" in host or "youtu.be" in host:
            return "youtube"
    return None


def _pick(row: dict[str, Any], *keys: str) -> Any:
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
        lk = k.lower()
        if lk in lowered and lowered[lk] not in (None, ""):
            return lowered[lk]
    return None


def _parse_tags(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(t).strip() for t in raw if str(t).strip()]
    return [t.strip() for t in re.split(r"[,，;/|、#\s]+", str(raw)) if t.strip()]


def _parse_posts(raw_posts: Any) -> list[BenchmarkPostInput]:
    if not raw_posts:
        return []
    if isinstance(raw_posts, str):
        # Semicolon or pipe separated representative titles in CSV/Markdown
        titles = [t.strip() for t in re.split(r"[|｜;；\n]+", raw_posts) if t.strip()]
        return [BenchmarkPostInput(title=t[:480]) for t in titles[:10]]
    if not isinstance(raw_posts, list):
        return []
    out: list[BenchmarkPostInput] = []
    for entry in raw_posts[:30]:
        if isinstance(entry, str) and entry.strip():
            out.append(BenchmarkPostInput(title=entry.strip()[:480]))
            continue
        if not isinstance(entry, dict):
            continue
        title = str(_pick(entry, "title", "标题", "name", "作品标题", "笔记标题") or "").strip()
        if not title:
            continue
        out.append(
            BenchmarkPostInput(
                external_id=str(_pick(entry, "external_id", "id", "video_id", "note_id") or "").strip(),
                title=title[:480],
                url=str(_pick(entry, "url", "link", "链接", "作品链接") or "").strip(),
                published_at=str(_pick(entry, "published_at", "date", "发布时间", "发布日期") or "").strip(),
                views=parse_human_count(_pick(entry, "views", "播放", "播放量", "浏览", "play_count")),
                likes=parse_human_count(_pick(entry, "likes", "赞", "点赞", "点赞数", "digg_count")),
                comments=parse_human_count(_pick(entry, "comments", "评论", "评论数")),
                collects=parse_human_count(_pick(entry, "collects", "favorites", "收藏", "收藏数")),
                shares=parse_human_count(_pick(entry, "shares", "转发", "分享", "分享数")),
                duration_sec=parse_human_count(_pick(entry, "duration_sec", "duration", "时长")),
                summary=str(_pick(entry, "summary", "摘要", "亮点", "why_viral") or "").strip()[:1800],
            )
        )
    return out


def _record_to_account(
    row: dict[str, Any],
    *,
    default_platform: BenchmarkPlatform | None = None,
    source_channel: str = "import",
) -> BenchmarkAccountCreate | None:
    profile_url = str(
        _pick(row, "profile_url", "url", "link", "主页链接", "账号链接", "主页", "频道链接") or ""
    ).strip()
    platform = detect_platform(
        _pick(row, "platform", "平台", "渠道", "来源"), profile_url
    ) or default_platform
    if not platform:
        return None
    handle = str(
        _pick(row, "handle", "account_id", "抖音号", "小红书号", "频道ID", "channel_id", "id", "账号id")
        or ""
    ).strip()
    name = str(
        _pick(row, "name", "nickname", "title", "昵称", "账号名", "账号名称", "达人名称", "博主", "频道名")
        or handle
    ).strip()
    if not name and profile_url:
        path = unquote(urlsplit(profile_url).path).strip("/").split("/")[-1]
        name = path or f"{platform} 账号"
    if not name:
        return None

    raw_niche = str(_pick(row, "niche", "赛道", "方向", "领域") or "").strip().lower()
    raw_fmt = str(_pick(row, "content_format", "format", "内容形式", "形式", "形态") or "").strip().lower()
    posts = _parse_posts(
        _pick(row, "posts", "videos", "notes", "representative_posts", "代表爆款", "爆款作品", "代表作品", "爆款标题")
    )
    # Also support a single top_post_title column in flat CSVs
    if not posts:
        single_title = _pick(row, "top_post_title", "爆款标题", "代表作")
        if single_title:
            posts = [
                BenchmarkPostInput(
                    title=str(single_title).strip()[:480],
                    likes=parse_human_count(_pick(row, "top_post_likes", "最高赞")),
                    views=parse_human_count(_pick(row, "top_post_views", "最高播")),
                )
            ]

    return BenchmarkAccountCreate(
        platform=platform,
        name=name[:190],
        handle=handle[:150],
        profile_url=profile_url[:950],
        avatar_url=str(_pick(row, "avatar_url", "avatar", "头像") or "").strip()[:950],
        bio=str(_pick(row, "bio", "description", "简介", "签名", "定位", "人设") or "").strip()[:3900],
        niche=NICHE_ALIASES.get(raw_niche),  # type: ignore[arg-type]
        content_format=FORMAT_ALIASES.get(raw_fmt),  # type: ignore[arg-type]
        followers=parse_human_count(_pick(row, "followers", "subscribers", "fans", "粉丝", "粉丝数", "订阅数")),
        total_likes=parse_human_count(_pick(row, "total_likes", "获赞", "获赞数", "总赞", "获赞与收藏")),
        video_count=parse_human_count(_pick(row, "video_count", "posts_count", "作品数", "笔记数", "视频数")),
        avg_views=float(parse_human_count(_pick(row, "avg_views", "均播", "平均播放", "平均播放量"))),
        avg_likes=float(parse_human_count(_pick(row, "avg_likes", "均赞", "平均点赞", "平均点赞数"))),
        tags=_parse_tags(_pick(row, "tags", "标签", "关键词")),
        note=str(_pick(row, "note", "notes", "备注", "复盘", "为什么值得对标", "why_benchmark") or "").strip()[:19000],
        source_channel=source_channel,
        last_post_at=str(_pick(row, "last_post_at", "最近更新", "最后发布") or "").strip() or None,
        posts=posts,
    )


def _extract_json_block(text: str) -> Any | None:
    candidates = [text.strip()]
    for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, re.I):
        candidates.insert(0, match.group(1).strip())
    for raw in candidates:
        if not raw or raw[0] not in "{[":
            continue
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            continue
    return None


def _parse_markdown_table(text: str) -> list[dict[str, Any]]:
    lines = [ln.strip() for ln in text.splitlines() if "|" in ln]
    if len(lines) < 3:
        return []
    header_idx = -1
    for i in range(len(lines) - 1):
        if re.fullmatch(r"[\s|:-]+", lines[i + 1]) and "-" in lines[i + 1]:
            header_idx = i
            break
    if header_idx < 0:
        return []
    headers = [cell.strip() for cell in lines[header_idx].strip("|").split("|")]
    rows: list[dict[str, Any]] = []
    for ln in lines[header_idx + 2 :]:
        if re.fullmatch(r"[\s|:-]+", ln):
            continue
        cells = [cell.strip() for cell in ln.strip("|").split("|")]
        if len(cells) < 2:
            continue
        row = {headers[j]: cells[j] for j in range(min(len(headers), len(cells))) if headers[j]}
        if row:
            rows.append(row)
    return rows


def _parse_csv(text: str) -> list[dict[str, Any]]:
    sample = text[:4096]
    delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames or len(reader.fieldnames) < 2:
        return []
    return [dict(r) for r in reader if any(str(v or "").strip() for v in r.values())]


def _parse_url_lines(text: str, default_platform: BenchmarkPlatform | None) -> list[BenchmarkAccountCreate]:
    accounts: list[BenchmarkAccountCreate] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = URL_RE.search(line)
        if not match:
            continue
        url = match.group(0).rstrip(".,;)")
        platform = detect_platform(None, url) or default_platform
        if not platform:
            continue
        prefix = line[: match.start()].strip(" -•*·:：|")
        path = unquote(urlsplit(url).path).strip("/")
        tail = path.split("/")[-1] if path else ""
        name = prefix or tail or f"{platform} 账号"
        accounts.append(
            BenchmarkAccountCreate(
                platform=platform,
                name=name[:180],
                handle=tail[:120],
                profile_url=url,
                source_channel="url_batch",
            )
        )
    return accounts


def parse_benchmark_payload(
    payload: str | dict | list,
    *,
    fmt: str = "auto",
    default_platform: BenchmarkPlatform | None = None,
    source_channel: str = "import",
) -> list[BenchmarkAccountCreate]:
    rows: list[dict[str, Any]] = []

    if isinstance(payload, (dict, list)):
        data = payload
        if isinstance(data, dict):
            rows = data.get("accounts") or data.get("items") or data.get("creators") or [data]
        else:
            rows = [r for r in data if isinstance(r, dict)]
    else:
        text = payload.strip()
        if not text:
            raise BenchmarkParseError("导入内容为空")

        if fmt in ("auto", "json"):
            parsed_json = _extract_json_block(text)
            if parsed_json is not None:
                if isinstance(parsed_json, dict):
                    rows = (
                        parsed_json.get("accounts")
                        or parsed_json.get("items")
                        or parsed_json.get("creators")
                        or [parsed_json]
                    )
                elif isinstance(parsed_json, list):
                    rows = [r for r in parsed_json if isinstance(r, dict)]
                fmt = "json"
            elif fmt == "json":
                raise BenchmarkParseError("无法解析 JSON，请检查括号与引号格式")

        if not rows and fmt in ("auto", "markdown"):
            md_rows = _parse_markdown_table(text)
            if md_rows:
                rows = md_rows

        if not rows and fmt in ("auto", "csv"):
            csv_rows = _parse_csv(text)
            if csv_rows:
                rows = csv_rows

        if not rows and fmt in ("auto", "urls"):
            url_accounts = _parse_url_lines(text, default_platform)
            if url_accounts:
                return url_accounts

    accounts: list[BenchmarkAccountCreate] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        acc = _record_to_account(row, default_platform=default_platform, source_channel=source_channel)
        if acc is not None:
            accounts.append(acc)

    if not accounts:
        raise BenchmarkParseError(
            "未识别出有效的抖音 / YouTube / 小红书账号。请检查 JSON/CSV 字段或粘贴完整主页链接。"
        )
    return accounts


def extract_benchmark_prompt(doc_text: str) -> str:
    start = "<!-- BENCHMARK_PROMPT_START -->"
    end = "<!-- BENCHMARK_PROMPT_END -->"
    if start in doc_text and end in doc_text:
        return doc_text.split(start, 1)[1].split(end, 1)[0].strip()
    return ""
