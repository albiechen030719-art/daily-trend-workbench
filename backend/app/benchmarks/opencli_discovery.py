"""Small, user-triggered OpenCLI searches. No inferred followers or author identities."""

import re

from app.benchmarks.models import (
    DEFAULT_MAX_FOLLOWERS,
    DEFAULT_MIN_FOLLOWERS,
    BenchmarkAccountCreate,
    BenchmarkPostInput,
)
from app.common import count, parse_date, stamp
from app.connectors.base import ConnectorError
from app.connectors.opencli import read_rows


async def discover(platform: str, query: str) -> tuple[list[BenchmarkAccountCreate], int, str]:
    if platform == "xiaohongshu":
        rows = await read_rows(platform, "search", query, "--type", "user", "--limit", "15")
    else:
        rows = await read_rows(platform, "search", query, "--limit", "3")
    accounts: dict[str, BenchmarkAccountCreate] = {}
    warning = ""
    try:
        for row in rows[: 15 if platform == "xiaohongshu" else 3]:
            if platform == "xiaohongshu":
                uid = str(row.get("user_id") or "")
                fans = count(row.get("fans"))
                name = str(row.get("nickname") or "").strip()
                if not DEFAULT_MIN_FOLLOWERS <= fans <= DEFAULT_MAX_FOLLOWERS:
                    continue
                if not re.fullmatch(r"[a-zA-Z0-9]{1,80}", uid) or not name or uid in accounts:
                    continue
                account = BenchmarkAccountCreate(
                    platform=platform,
                    name=name[:200],
                    handle=str(row.get("red_id") or "")[:160],
                    profile_url=f"https://www.xiaohongshu.com/user/profile/{uid}",
                    followers=fans,
                    video_count=count(row.get("notes_count")),
                    bio=str(row.get("desc") or "")[:4000],
                    source_channel="opencli",
                )
                accounts[uid] = account
                notes = await read_rows(platform, "user", uid, "--limit", "8", "--timeout", "20")
                for note in notes[:8]:
                    nid = str(note.get("id") or "")
                    title = str(note.get("title") or "").strip()
                    if re.fullmatch(r"[a-zA-Z0-9]{1,80}", nid) and title:
                        account.posts.append(
                            BenchmarkPostInput(
                                external_id=nid,
                                title=title[:500],
                                likes=count(note.get("likes")),
                                url=f"https://www.xiaohongshu.com/explore/{nid}",
                            )
                        )
                if len(accounts) >= 3:
                    break
            else:
                match = re.fullmatch(
                    r"https://(?:www\.)?douyin\.com/video/(\d{1,25})(?:[?#].*)?",
                    str(row.get("url") or ""),
                )
                if not match:
                    continue
                vid = match[1]
                details = await read_rows(platform, "detail", vid)
                if not details or str(details[0].get("aweme_id")) != vid:
                    continue
                detail = details[0]
                uid = str(detail.get("author_sec_uid") or "")
                name = str(detail.get("author") or "").strip()
                title = str(detail.get("desc") or row.get("desc") or "").strip()
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", uid) or not name or not title:
                    continue
                if uid not in accounts:
                    accounts[uid] = BenchmarkAccountCreate(
                        platform=platform,
                        name=name[:200],
                        source_channel="opencli",
                        profile_url=f"https://www.douyin.com/user/{uid}",
                    )
                # OpenCLI 2.2 formats Unix time as UTC without a timezone suffix.
                created = str(detail.get("created") or "")
                if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", created):
                    created += "Z"
                date = parse_date(created)
                accounts[uid].posts.append(
                    BenchmarkPostInput(
                        external_id=vid,
                        title=title[:500],
                        url=f"https://www.douyin.com/video/{vid}",
                        likes=count(detail.get("digg")),
                        comments=count(detail.get("comment")),
                        collects=count(detail.get("collect")),
                        shares=count(detail.get("share")),
                        duration_sec=count(detail.get("duration_s")),
                        published_at=stamp(date) if date else "",
                    )
                )
    except ConnectorError as exc:
        if not accounts:
            raise
        warning = f"采集提前结束，已保留部分结果。{exc}"
    return list(accounts.values()), len(rows), warning
