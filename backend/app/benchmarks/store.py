"""SQLite persistence and query helpers for benchmark accounts and representative posts."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any
from urllib.parse import unquote, urlsplit

from app.benchmarks.models import (
    DEFAULT_MAX_FOLLOWERS,
    DEFAULT_MIN_FOLLOWERS,
    BenchmarkAccountCreate,
    BenchmarkAccountPatch,
    BenchmarkPostInput,
    BenchmarkPostPatch,
)
from app.benchmarks.scoring import evaluate_account
from app.common import dumps, stamp
from app.db import decode
from app.pipeline.normalization import canonicalize_url


def make_account_key(platform: str, account_key: str, profile_url: str, handle: str, name: str) -> str:
    raw = account_key.strip()
    if raw:
        return raw if raw.startswith(f"{platform}:") else f"{platform}:{raw.lower()}"
    url = canonicalize_url(profile_url) if profile_url else ""
    if url:
        parts = urlsplit(url)
        path = unquote(parts.path).strip("/")
        if platform == "youtube":
            m = re.search(r"(UC[A-Za-z0-9_-]{22})", path)
            if m:
                return f"youtube:{m.group(1)}"
            if path:
                return f"youtube:{path.lower()}"
        elif platform == "xiaohongshu":
            m = re.search(r"user/profile/([A-Za-z0-9]+)", path)
            if m:
                return f"xiaohongshu:{m.group(1).lower()}"
        elif platform == "douyin":
            m = re.search(r"user/([A-Za-z0-9_-]+)", path)
            if m:
                return f"douyin:{m.group(1)}"
        digest = hashlib.sha1(url.lower().encode("utf-8")).hexdigest()[:16]
        return f"{platform}:url:{digest}"
    clean_handle = re.sub(r"^[@#]+", "", handle.strip()).lower()
    if clean_handle:
        return f"{platform}:handle:{clean_handle}"
    clean_name = re.sub(r"\s+", " ", name.strip()).lower()
    digest = hashlib.sha1(clean_name.encode("utf-8")).hexdigest()[:16]
    return f"{platform}:name:{digest}"


def make_post_key(platform: str, external_id: str, url: str, title: str, account_id: int) -> str:
    ext = external_id.strip()
    if ext:
        return f"{platform}:{ext}"
    clean_url = canonicalize_url(url) if url else ""
    if clean_url:
        digest = hashlib.sha1(clean_url.lower().encode("utf-8")).hexdigest()[:16]
        return f"{platform}:url:{digest}"
    digest = hashlib.sha1(f"{account_id}:{title.strip().lower()}".encode()).hexdigest()[:16]
    return f"{platform}:title:{digest}"


def _decode_account(row: sqlite3.Row, posts: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    out = decode(row)
    if not isinstance(out.get("analysis"), dict):
        out["analysis"] = {}
    if not isinstance(out.get("score_reasons"), list):
        out["score_reasons"] = []
    if not isinstance(out.get("tags"), list):
        out["tags"] = []
    if posts is not None:
        out["posts"] = posts
        out["post_count"] = len(posts)
    return out


def get_account_posts(db: sqlite3.Connection, account_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        """SELECT * FROM benchmark_posts WHERE account_id=?
           ORDER BY is_breakout DESC, likes DESC, views DESC, published_at DESC, id DESC""",
        (account_id,),
    ).fetchall()
    return [decode(r) for r in rows]


def recompute_account(
    db: sqlite3.Connection,
    account_id: int,
    *,
    min_followers: int = DEFAULT_MIN_FOLLOWERS,
    max_followers: int = DEFAULT_MAX_FOLLOWERS,
) -> dict[str, Any] | None:
    row = db.execute("SELECT * FROM benchmark_accounts WHERE id=?", (account_id,)).fetchone()
    if row is None:
        return None
    acc = _decode_account(row)
    posts = get_account_posts(db, account_id)
    evaluated = evaluate_account(
        acc,
        posts,
        min_followers=min_followers,
        max_followers=max_followers,
    )
    now = stamp()
    for p in evaluated["posts"]:
        if p.get("id"):
            db.execute(
                """UPDATE benchmark_posts SET is_breakout=?, engagement_ratio=?, updated_at=?
                   WHERE id=?""",
                (int(p["is_breakout"]), p["engagement_ratio"], now, p["id"]),
            )
    db.execute(
        """UPDATE benchmark_accounts SET
           niche=?, content_format=?, avg_views=?, avg_likes=?, median_engagement=?,
           breakout_rate=?, likes_to_followers=?, views_to_followers=?,
           dark_horse_score=?, score_reasons_json=?, in_sweet_spot=?,
           last_post_at=?, updated_at=?
           WHERE id=?""",
        (
            evaluated["niche"],
            evaluated["content_format"],
            evaluated["avg_views"],
            evaluated["avg_likes"],
            evaluated["median_engagement"],
            evaluated["breakout_rate"],
            evaluated["likes_to_followers"],
            evaluated["views_to_followers"],
            evaluated["dark_horse_score"],
            dumps(evaluated["score_reasons"]),
            int(evaluated["in_sweet_spot"]),
            evaluated["last_post_at"],
            now,
            account_id,
        ),
    )
    return get_account(db, account_id)


def upsert_account(
    db: sqlite3.Connection,
    payload: BenchmarkAccountCreate,
    *,
    synced: bool = False,
) -> tuple[dict[str, Any], bool]:
    """Insert or update a benchmark account and its posts. Preserves user status/notes/stars."""
    now = stamp()
    profile_url = canonicalize_url(payload.profile_url) if payload.profile_url else ""
    key = make_account_key(
        payload.platform, payload.account_key, profile_url, payload.handle, payload.name
    )
    existing = db.execute(
        "SELECT * FROM benchmark_accounts WHERE account_key=?", (key,)
    ).fetchone()

    created = existing is None
    if existing:
        account_id = int(existing["id"])
        merged_tags = list(
            dict.fromkeys([*json.loads(existing["tags_json"] or "[]"), *payload.tags])
        )
        # Preserve higher/non-zero observed metrics and keep user status/star/note untouched.
        followers = payload.followers if payload.followers > 0 else int(existing["followers"])
        total_likes = payload.total_likes if payload.total_likes > 0 else int(existing["total_likes"])
        video_count = payload.video_count if payload.video_count > 0 else int(existing["video_count"])
        avg_views = payload.avg_views if payload.avg_views > 0 else float(existing["avg_views"])
        avg_likes = payload.avg_likes if payload.avg_likes > 0 else float(existing["avg_likes"])
        note = existing["note"] or payload.note
        db.execute(
            """UPDATE benchmark_accounts SET
               handle=coalesce(nullif(?,''), handle),
               name=?,
               profile_url=coalesce(nullif(?,''), profile_url),
               avatar_url=coalesce(nullif(?,''), avatar_url),
               bio=coalesce(nullif(?,''), bio),
               niche=coalesce(?, niche),
               content_format=coalesce(?, content_format),
               followers=?, total_likes=?, video_count=?,
               avg_views=?, avg_likes=?,
               tags_json=?, note=?,
               last_post_at=coalesce(?, last_post_at),
               last_synced_at=coalesce(?, last_synced_at),
               updated_at=?
               WHERE id=?""",
            (
                payload.handle,
                payload.name,
                profile_url,
                payload.avatar_url,
                payload.bio,
                payload.niche,
                payload.content_format,
                followers,
                total_likes,
                video_count,
                avg_views,
                avg_likes,
                dumps(merged_tags),
                note,
                payload.last_post_at,
                now if synced else None,
                now,
                account_id,
            ),
        )
    else:
        cursor = db.execute(
            """INSERT INTO benchmark_accounts (
               platform, account_key, handle, name, profile_url, avatar_url, bio,
               niche, content_format, followers, total_likes, video_count,
               avg_views, avg_likes, status, starred, tags_json, note,
               source_channel, last_post_at, last_synced_at, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                payload.platform,
                key,
                payload.handle,
                payload.name,
                profile_url,
                payload.avatar_url,
                payload.bio,
                payload.niche or "ai_tools",
                payload.content_format or "talking_head",
                payload.followers,
                payload.total_likes,
                payload.video_count,
                payload.avg_views,
                payload.avg_likes,
                payload.status,
                int(payload.starred),
                dumps(payload.tags),
                payload.note,
                payload.source_channel,
                payload.last_post_at,
                now if synced else None,
                now,
                now,
            ),
        )
        account_id = int(cursor.lastrowid)

    for post in payload.posts:
        upsert_post(db, account_id, payload.platform, post, recompute=False)

    account = recompute_account(db, account_id)
    assert account is not None
    return account, created


def upsert_post(
    db: sqlite3.Connection,
    account_id: int,
    platform: str,
    post: BenchmarkPostInput,
    *,
    recompute: bool = True,
) -> dict[str, Any]:
    now = stamp()
    url = canonicalize_url(post.url) if post.url else ""
    pkey = make_post_key(platform, post.external_id, url, post.title, account_id)
    existing = db.execute("SELECT id FROM benchmark_posts WHERE post_key=?", (pkey,)).fetchone()
    if existing:
        pid = int(existing["id"])
        db.execute(
            """UPDATE benchmark_posts SET
               title=?, url=coalesce(nullif(?,''), url),
               published_at=coalesce(nullif(?,''), published_at),
               views=max(views, ?), likes=max(likes, ?), comments=max(comments, ?),
               collects=max(collects, ?), shares=max(shares, ?),
               duration_sec=CASE WHEN ?>0 THEN ? ELSE duration_sec END,
               summary=coalesce(nullif(?,''), summary),
               updated_at=?
               WHERE id=?""",
            (
                post.title,
                url,
                post.published_at,
                post.views,
                post.likes,
                post.comments,
                post.collects,
                post.shares,
                post.duration_sec,
                post.duration_sec,
                post.summary,
                now,
                pid,
            ),
        )
    else:
        cursor = db.execute(
            """INSERT INTO benchmark_posts (
               account_id, platform, post_key, external_id, title, url, published_at,
               views, likes, comments, collects, shares, duration_sec, summary,
               created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                account_id,
                platform,
                pkey,
                post.external_id,
                post.title,
                url,
                post.published_at,
                post.views,
                post.likes,
                post.comments,
                post.collects,
                post.shares,
                post.duration_sec,
                post.summary,
                now,
                now,
            ),
        )
        pid = int(cursor.lastrowid)

    if recompute:
        recompute_account(db, account_id)
    row = db.execute("SELECT * FROM benchmark_posts WHERE id=?", (pid,)).fetchone()
    assert row is not None
    return decode(row)


def get_account(db: sqlite3.Connection, account_id: int) -> dict[str, Any] | None:
    row = db.execute("SELECT * FROM benchmark_accounts WHERE id=?", (account_id,)).fetchone()
    if row is None:
        return None
    posts = get_account_posts(db, account_id)
    return _decode_account(row, posts)


def patch_account(
    db: sqlite3.Connection, account_id: int, patch: BenchmarkAccountPatch
) -> dict[str, Any] | None:
    existing = db.execute("SELECT id FROM benchmark_accounts WHERE id=?", (account_id,)).fetchone()
    if existing is None:
        return None
    data = patch.model_dump(exclude_unset=True)
    if not data:
        return get_account(db, account_id)

    sets: list[str] = []
    params: list[Any] = []
    for key, val in data.items():
        if key == "tags":
            cleaned = list(dict.fromkeys(str(t).strip()[:40] for t in (val or []) if str(t).strip()))
            sets.append("tags_json=?")
            params.append(dumps(cleaned))
        elif key == "starred":
            sets.append("starred=?")
            params.append(int(bool(val)))
        elif key == "profile_url":
            sets.append("profile_url=?")
            params.append(canonicalize_url(val) if val else "")
        else:
            sets.append(f"{key}=?")
            params.append(val)
    sets.append("updated_at=?")
    params.append(stamp())
    params.append(account_id)
    db.execute(f"UPDATE benchmark_accounts SET {', '.join(sets)} WHERE id=?", params)

    recompute_keys = {"name", "bio", "niche", "content_format", "followers", "total_likes", "avg_views", "avg_likes", "tags"}
    if recompute_keys & set(data):
        return recompute_account(db, account_id)
    return get_account(db, account_id)


def patch_post(db: sqlite3.Connection, post_id: int, patch: BenchmarkPostPatch) -> dict[str, Any] | None:
    existing = db.execute("SELECT id FROM benchmark_posts WHERE id=?", (post_id,)).fetchone()
    if existing is None:
        return None
    data = patch.model_dump(exclude_unset=True)
    if not data:
        row = db.execute("SELECT * FROM benchmark_posts WHERE id=?", (post_id,)).fetchone()
        return decode(row) if row else None
    sets = [f"{k}=?" for k in data]
    params = [*data.values(), stamp(), post_id]
    db.execute(f"UPDATE benchmark_posts SET {', '.join(sets)}, updated_at=? WHERE id=?", params)
    row = db.execute("SELECT * FROM benchmark_posts WHERE id=?", (post_id,)).fetchone()
    return decode(row) if row else None


def delete_account(db: sqlite3.Connection, account_id: int) -> bool:
    cur = db.execute("DELETE FROM benchmark_accounts WHERE id=?", (account_id,))
    return cur.rowcount > 0


def delete_post(db: sqlite3.Connection, post_id: int) -> bool:
    row = db.execute("SELECT account_id FROM benchmark_posts WHERE id=?", (post_id,)).fetchone()
    if row is None:
        return False
    db.execute("DELETE FROM benchmark_posts WHERE id=?", (post_id,))
    recompute_account(db, int(row["account_id"]))
    return True


def save_analysis(db: sqlite3.Connection, account_id: int, analysis: dict[str, Any]) -> dict[str, Any] | None:
    existing = db.execute("SELECT id FROM benchmark_accounts WHERE id=?", (account_id,)).fetchone()
    if existing is None:
        return None
    db.execute(
        "UPDATE benchmark_accounts SET analysis_json=?, updated_at=? WHERE id=?",
        (dumps(analysis), stamp(), account_id),
    )
    return get_account(db, account_id)


def list_accounts(
    db: sqlite3.Connection,
    *,
    platform: str | None = None,
    niche: str | None = None,
    content_format: str | None = None,
    status: str | None = None,
    starred: bool | None = None,
    sweet_spot_only: bool = False,
    min_followers: int | None = None,
    max_followers: int | None = None,
    q: str = "",
    sort: str = "dark_horse",
    page: int = 1,
    page_size: int = 30,
) -> dict[str, Any]:
    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if platform:
        clauses.append("platform=?")
        params.append(platform)
    if niche:
        clauses.append("niche=?")
        params.append(niche)
    if content_format:
        clauses.append("content_format=?")
        params.append(content_format)
    if status:
        clauses.append("status=?")
        params.append(status)
    if starred is not None:
        clauses.append("starred=?")
        params.append(int(starred))
    if sweet_spot_only:
        clauses.append("in_sweet_spot=1")
    if min_followers is not None:
        clauses.append("followers>=?")
        params.append(min_followers)
    if max_followers is not None:
        clauses.append("followers<=?")
        params.append(max_followers)
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append(
            "(name LIKE ? OR handle LIKE ? OR bio LIKE ? OR note LIKE ? OR tags_json LIKE ? "
            "OR EXISTS (SELECT 1 FROM benchmark_posts bp WHERE bp.account_id=benchmark_accounts.id AND bp.title LIKE ?))"
        )
        params.extend([like] * 6)

    order_map = {
        "dark_horse": "dark_horse_score DESC, breakout_rate DESC, followers ASC",
        "breakout": "breakout_rate DESC, dark_horse_score DESC",
        "followers": "followers ASC, dark_horse_score DESC",
        "likes_ratio": "likes_to_followers DESC, views_to_followers DESC, dark_horse_score DESC",
        "recent": "coalesce(last_post_at, updated_at) DESC, dark_horse_score DESC",
    }
    order_sql = order_map.get(sort, order_map["dark_horse"])
    where_sql = " AND ".join(clauses)

    total = int(
        db.execute(f"SELECT count(*) FROM benchmark_accounts WHERE {where_sql}", params).fetchone()[0]
    )
    offset = (page - 1) * page_size
    rows = db.execute(
        f"SELECT * FROM benchmark_accounts WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
        [*params, page_size, offset],
    ).fetchall()

    accounts: list[dict[str, Any]] = []
    if rows:
        ids = [int(r["id"]) for r in rows]
        placeholders = ",".join("?" for _ in ids)
        post_rows = db.execute(
            f"""SELECT * FROM benchmark_posts WHERE account_id IN ({placeholders})
                ORDER BY is_breakout DESC, likes DESC, views DESC, id DESC""",
            ids,
        ).fetchall()
        by_acc: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
        for pr in post_rows:
            aid = int(pr["account_id"])
            if len(by_acc[aid]) < 4:
                by_acc[aid].append(decode(pr))
        for r in rows:
            aid = int(r["id"])
            total_posts = int(
                db.execute("SELECT count(*) FROM benchmark_posts WHERE account_id=?", (aid,)).fetchone()[0]
            )
            acc = _decode_account(r, by_acc[aid])
            acc["post_count"] = total_posts
            accounts.append(acc)

    pages = (total + page_size - 1) // page_size if total else 0
    return {
        "accounts": accounts,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def overview_stats(db: sqlite3.Connection) -> dict[str, Any]:
    total = int(db.execute("SELECT count(*) FROM benchmark_accounts").fetchone()[0])
    sweet_spot = int(db.execute("SELECT count(*) FROM benchmark_accounts WHERE in_sweet_spot=1").fetchone()[0])
    core = int(db.execute("SELECT count(*) FROM benchmark_accounts WHERE status='core'").fetchone()[0])
    watching = int(db.execute("SELECT count(*) FROM benchmark_accounts WHERE status='watching'").fetchone()[0])
    starred = int(db.execute("SELECT count(*) FROM benchmark_accounts WHERE starred=1").fetchone()[0])
    total_posts = int(db.execute("SELECT count(*) FROM benchmark_posts").fetchone()[0])
    breakout_posts = int(db.execute("SELECT count(*) FROM benchmark_posts WHERE is_breakout=1").fetchone()[0])
    saved_ideas = int(
        db.execute("SELECT count(*) FROM benchmark_posts WHERE idea_status IN ('saved','drafting')").fetchone()[0]
    )

    by_platform = {
        r["platform"]: int(r["cnt"])
        for r in db.execute("SELECT platform, count(*) AS cnt FROM benchmark_accounts GROUP BY platform")
    }
    by_status = {
        r["status"]: int(r["cnt"])
        for r in db.execute("SELECT status, count(*) AS cnt FROM benchmark_accounts GROUP BY status")
    }
    by_niche = {
        r["niche"]: int(r["cnt"])
        for r in db.execute("SELECT niche, count(*) AS cnt FROM benchmark_accounts GROUP BY niche")
    }
    return {
        "total": total,
        "sweet_spot": sweet_spot,
        "core": core,
        "watching": watching,
        "starred": starred,
        "total_posts": total_posts,
        "breakout_posts": breakout_posts,
        "saved_ideas": saved_ideas,
        "by_platform": by_platform,
        "by_status": by_status,
        "by_niche": by_niche,
        "target_followers": {"min": DEFAULT_MIN_FOLLOWERS, "max": DEFAULT_MAX_FOLLOWERS},
    }
