"""Shared workbench queries for the API, MCP and offline Markdown export."""
import re
import sqlite3
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

from app.common import day_range, dumps, now_utc, parse_date, stamp, today
from app.db import MANUAL_SOURCE_ID, decode
from app.models import PLATFORMS, ItemPatch, ManualTopicCreate
from app.pipeline.normalization import canonicalize_url
from app.pipeline.tagging import classification_fields

PLATFORM_NAMES = {"x":"X","reddit":"Reddit","youtube":"YouTube",
                  "hackernews":"Hacker News","github":"GitHub","rss":"RSS"}
SORT = {
    "score": "t.score_final DESC",
    "time": "t.published_at DESC",
    "engagement": "t.score_raw DESC",
    "cross_platform": "cluster_platform_count DESC, t.score_final DESC",
    "deadline": (
        "CASE WHEN t.completed_at IS NOT NULL THEN 1 ELSE 0 END ASC, "
        "CASE WHEN t.due_at IS NULL THEN 1 ELSE 0 END ASC, "
        "t.due_at ASC, t.updated_at DESC"
    ),
}
ITEM_FIELDS = """t.id,t.url,t.canonical_url,t.external_url,t.external_id,t.title,t.title_zh,t.summary,
    t.why_trending,t.author,t.source_id,t.platform,t.category,t.topics_json,t.tags_json,t.published_at,
    t.first_seen_at,t.last_seen_at,t.seen_count,t.metrics_json,t.score_raw,t.score_normalized,
    t.score_final,t.trend_state,t.cluster_id,t.workbench_status,t.note,t.user_tags_json,t.starred,
    t.is_manual,t.due_at,t.completed_at,
    t.created_at,t.updated_at,t.ai_summarized_at,substr(t.content_snippet,1,500) AS content_snippet,
    t.transcript IS NOT NULL AS has_transcript"""
JOIN = """ FROM trend_items t JOIN sources s ON t.source_id=s.id
           LEFT JOIN topic_clusters c ON t.cluster_id=c.id """
EXTRA = """s.name AS source_name,coalesce(c.platform_count,1) AS cluster_platform_count,
        coalesce(c.platforms_json,json_array(t.platform)) AS cluster_platforms_json,
        c.title AS cluster_title"""
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
TEXT_COLUMNS = ("title","title_zh","summary","why_trending","author","tags_json","content_snippet",
                "user_tags_json","note")


MUTE_COLUMNS = ("title", "title_zh", "summary", "tags_json", "content_snippet")


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def muted_clause(keywords: list[str]) -> tuple[str, list[str]]:
    """Exclude items matching any muted keyword, while never hiding curated/starred picks."""
    cleaned = [k.strip() for k in keywords if k and k.strip()][:100]
    if not cleaned:
        return "", []
    parts, params = [], []
    for kw in cleaned:
        escaped = f"%{_like_escape(kw)}%"
        match_any = " OR ".join(f"lower(t.{col}) LIKE lower(?) ESCAPE '\\'" for col in MUTE_COLUMNS)
        parts.append(f"({match_any})")
        params.extend([escaped] * len(MUTE_COLUMNS))
    # Never mute items the user explicitly starred or moved into their workbench pipeline.
    return f"(t.starred=1 OR t.workbench_status<>'inbox' OR NOT ({' OR '.join(parts)}))", params


def search_clause(query: str) -> tuple[str,list[str]]:
    parts = re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+|[^\W_\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+",
                       query, re.UNICODE)[:20]
    words = [part for part in parts if not CJK.search(part)]
    phrases = [part for part in parts if CJK.search(part)]
    conditions,params = [],[]
    for word in words:
        escaped = f"%{_like_escape(word)}%"
        like_clause = " OR ".join(f"t.{col} LIKE ? ESCAPE '\\'" for col in TEXT_COLUMNS)
        conditions.append(
            f"(t.id IN (SELECT rowid FROM trend_items_fts WHERE trend_items_fts MATCH ?) OR {like_clause})"
        )
        params.append(f'"{word}"*')
        params.extend([escaped]*len(TEXT_COLUMNS))
    for term in phrases:
        escaped = f"%{_like_escape(term)}%"
        conditions.append("("+" OR ".join(f"t.{col} LIKE ? ESCAPE '\\'" for col in TEXT_COLUMNS)+")")
        params.extend([escaped]*len(TEXT_COLUMNS))
    return " AND ".join(conditions) or "0",params


def get_item(db: sqlite3.Connection, item_id: int) -> dict | None:
    row = db.execute(f"""SELECT t.*,t.transcript IS NOT NULL AS has_transcript,{EXTRA}
                         {JOIN} WHERE t.id=?""",(item_id,)).fetchone()
    if not row:
        return None
    result = decode(row)
    result.pop("raw_payload",None)
    result.pop("dedup_key",None)
    result.pop("auto_tags",None)
    result["has_transcript"] = bool(result["has_transcript"])
    if result.get("cluster_id"):
        peers = db.execute(f"""SELECT {ITEM_FIELDS},{EXTRA} {JOIN}
                               WHERE t.cluster_id=? AND t.id<>?
                               ORDER BY t.score_final DESC,t.published_at DESC LIMIT 10""",
                           (result["cluster_id"],item_id)).fetchall()
        result["cluster_items"] = [{**decode(p),"has_transcript":bool(p["has_transcript"])} for p in peers]
    else:
        result["cluster_items"] = []
    return result


def update_item(db: sqlite3.Connection, item_id: int, patch: ItemPatch) -> dict | None:
    """Apply a validated patch inside the caller's write transaction."""
    fields = patch.model_dump(exclude_none=True)
    if not fields:
        raise ValueError("Supply at least one editable field")
    if "deadline_days" in fields and "due_at" in fields:
        raise ValueError("Specify either deadline_days or due_at, not both")
    now = now_utc()
    if "user_tags" in fields:
        tags = list(dict.fromkeys(t.strip() for t in fields.pop("user_tags") if t.strip()))
        if any(len(tag) > 80 for tag in tags):
            raise ValueError("Tags must be at most 80 characters")
        fields["user_tags_json"] = dumps(tags)
    if "completed" in fields:
        completed = bool(fields.pop("completed"))
        fields["completed_at"] = stamp(now) if completed else None
    if "deadline_days" in fields:
        days_val = int(fields.pop("deadline_days"))
        fields["due_at"] = stamp(now + timedelta(days=days_val)) if days_val > 0 else None
    elif "due_at" in fields:
        raw_due = str(fields["due_at"]).strip()
        if not raw_due:
            fields["due_at"] = None
        else:
            parsed = parse_date(raw_due)
            if parsed is None:
                raise ValueError("due_at must be a valid ISO-8601 datetime")
            fields["due_at"] = stamp(parsed)
    fields["updated_at"] = stamp(now)
    assignments = ",".join(f"{key}=?" for key in fields)
    cursor = db.execute(f"UPDATE trend_items SET {assignments} WHERE id=?",
                        [*fields.values(), item_id])
    return get_item(db, item_id) if cursor.rowcount else None


def create_manual_topic(db: sqlite3.Connection, payload: ManualTopicCreate) -> dict:
    """Insert a user-authored custom topic into the persistent workbench."""
    now = now_utc()
    time_str = stamp(now)
    canonical = ""
    if payload.url:
        canonical = canonicalize_url(payload.url)
        if not canonical:
            raise ValueError("URL must be a valid http(s) link")
    tags = list(dict.fromkeys(t.strip() for t in payload.user_tags if t.strip()))
    if any(len(tag) > 80 for tag in tags):
        raise ValueError("Tags must be at most 80 characters")
    due_at = (
        stamp(now + timedelta(days=payload.deadline_days))
        if payload.deadline_days and payload.deadline_days > 0
        else None
    )
    row_input = {
        "title": payload.title,
        "title_zh": payload.title,
        "summary": payload.note[:500],
        "why_trending": "",
        "content_snippet": payload.note[:2000],
        "canonical_url": canonical,
        "external_url": "",
        "platform": "rss",
        "category": payload.category,
        "tags_json": "[]",
        "auto_tags_json": "[]",
    }
    classified = classification_fields(row_input, [])
    cursor = db.execute(
        """INSERT INTO trend_items(
             dedup_key,canonical_url,url,external_id,external_url,title,title_zh,summary,
             why_trending,author,source_id,platform,category,tags_json,topics_json,auto_tags_json,
             published_at,first_seen_at,last_seen_at,metrics_json,score_raw,score_normalized,
             score_final,trend_state,workbench_status,note,user_tags_json,starred,
             is_manual,due_at,completed_at,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,'','','',?, 'rss', ?, ?, ?, ?, ?, ?, ?, '{}', 0, 80, 80,
                  'new', ?, ?, ?, ?, 1, ?, NULL, ?, ?)""",
        (
            f"manual:{uuid4().hex}",
            canonical,
            payload.url,
            "",
            "",
            payload.title,
            payload.title,
            MANUAL_SOURCE_ID,
            payload.category,
            classified["tags_json"],
            classified["topics_json"],
            classified["auto_tags_json"],
            time_str,
            time_str,
            time_str,
            payload.workbench_status,
            payload.note,
            dumps(tags),
            int(payload.starred),
            due_at,
            time_str,
            time_str,
        ),
    )
    return get_item(db, cursor.lastrowid)  # type: ignore[arg-type,return-value]


def delete_manual_topic(db: sqlite3.Connection, item_id: int) -> bool:
    """Delete a manually created topic. Returns False if not found; raises ValueError if scraped."""
    row = db.execute("SELECT is_manual FROM trend_items WHERE id=?", (item_id,)).fetchone()
    if not row:
        return False
    if not row["is_manual"]:
        raise ValueError("Only manually created topics can be deleted; archive scraped items instead")
    db.execute("DELETE FROM trend_items WHERE id=?", (item_id,))
    return True


def list_items(db: sqlite3.Connection, *, day: date|None=None, days: int=1, q: str="",
               sort: str="score", page: int=1, page_size: int=30, picks: bool=False,
               completed: bool|None=None, include_manual: bool|None=None,
               muted_keywords: list[str] | None = None,
               **filters: Any) -> dict:
    started_tx = False
    if not db.in_transaction:
        db.execute("BEGIN")
        started_tx = True
    try:
        conditions, params = [], []
        show_manual = (
            include_manual
            if include_manual is not None
            else bool(picks or filters.get("workbench_status") is not None)
        )
        if not show_manual:
            conditions.append("t.is_manual=0")
        if days:
            conditions.append("t.published_at>=? AND t.published_at<?")
            params.extend(day_range(day,days))
        if (category := filters.get("category")) is not None:
            conditions.append("""(t.category=? OR EXISTS (
                SELECT 1 FROM json_each(t.topics_json) WHERE value=?))""")
            params.extend([category, category])
        for key in ("platform","trend_state","workbench_status","starred","cluster_id","source_id"):
            if filters.get(key) is not None:
                conditions.append(f"t.{key}=?")
                params.append(filters[key])
        if completed is True:
            conditions.append("t.completed_at IS NOT NULL")
        elif completed is False:
            conditions.append("t.completed_at IS NULL")
        if picks:
            conditions.append("(t.starred=1 OR t.workbench_status IN ('interested','drafting'))")
        if q.strip():
            clause, terms = search_clause(q.strip())
            conditions.append(clause)
            params.extend(terms)
        unmuted_where = " WHERE " + " AND ".join(conditions) if conditions else ""
        muted_hidden = 0
        if muted_keywords:
            m_clause, m_params = muted_clause(muted_keywords)
            if m_clause:
                raw_total = db.execute("SELECT count(*) FROM trend_items t" + unmuted_where, params).fetchone()[0]
                conditions.append(m_clause)
                params.extend(m_params)
            else:
                raw_total = None
        else:
            raw_total = None
        where = " WHERE "+ " AND ".join(conditions) if conditions else ""
        total = db.execute("SELECT count(*) FROM trend_items t"+where,params).fetchone()[0]
        if raw_total is not None:
            muted_hidden = max(0, raw_total - total)
        rows = db.execute(f"""SELECT {ITEM_FIELDS},{EXTRA} {JOIN} {where}
                ORDER BY {SORT[sort]},t.published_at DESC,t.id DESC LIMIT ? OFFSET ?""",
                [*params,page_size,(page-1)*page_size]).fetchall()
        items = [{**decode(row),"has_transcript":bool(row["has_transcript"])} for row in rows]
        return {"items":items,"total":total,"muted_hidden":muted_hidden,"page":page,"page_size":page_size,
                "pages":(total+page_size-1)//page_size}
    finally:
        if started_tx and db.in_transaction:
            db.execute("COMMIT")


def count_clusters(db: sqlite3.Connection, day: date|None=None, days: int=3, min_platforms: int=2) -> int:
    end = day or today()
    first = end-timedelta(days=days-1)
    return db.execute(
        "SELECT count(*) FROM topic_clusters WHERE day_bucket BETWEEN ? AND ? AND platform_count>=?",
        (first.isoformat(),end.isoformat(),min_platforms),
    ).fetchone()[0]


def list_clusters(db: sqlite3.Connection, day: date|None=None, days: int=3, min_platforms: int=2,
                  limit: int=100) -> list[dict]:
    started_tx = False
    if not db.in_transaction:
        db.execute("BEGIN")
        started_tx = True
    try:
        end = day or today()
        first = end-timedelta(days=days-1)
        rows = db.execute("""SELECT c.*,t.url AS representative_url,t.platform AS representative_platform
                      FROM topic_clusters c LEFT JOIN trend_items t ON t.id=c.representative_item_id
                      WHERE c.day_bucket BETWEEN ? AND ? AND c.platform_count>=?
                      ORDER BY c.cluster_score DESC,c.item_count DESC,c.id DESC LIMIT ?""",
                      (first.isoformat(),end.isoformat(),min_platforms,limit)).fetchall()
        clusters = [decode(row) for row in rows]
        if not clusters:
            return clusters
        ids = [c["id"] for c in clusters]
        placeholders = ",".join("?" for _ in ids)
        members = db.execute(f"""SELECT * FROM (
                                     SELECT {ITEM_FIELDS},{EXTRA},
                                            row_number() OVER (PARTITION BY t.cluster_id ORDER BY t.score_final DESC,t.published_at DESC) AS rn
                                     {JOIN}
                                     WHERE t.cluster_id IN ({placeholders})
                                 ) WHERE rn <= 6
                                 ORDER BY cluster_id, rn""",ids).fetchall()
        by_cluster: dict[int,list[dict]] = {cid:[] for cid in ids}
        for member in members:
            d = decode(member)
            d.pop("rn",None)
            d["has_transcript"] = bool(d["has_transcript"])
            by_cluster[d["cluster_id"]].append(d)
        for cluster in clusters:
            cluster["items"] = by_cluster[cluster["id"]]
        return clusters
    finally:
        if started_tx and db.in_transaction:
            db.execute("COMMIT")


def board(db: sqlite3.Connection, day: date|None=None, days: int=2, limit_per_column: int=12,
          *, muted_keywords: list[str] | None = None) -> dict:
    started_tx = False
    if not db.in_transaction:
        db.execute("BEGIN")
        started_tx = True
    try:
        columns = []
        for platform in PLATFORMS:
            result = list_items(db,day=day,days=days,platform=platform,page_size=limit_per_column,
                                include_manual=False,muted_keywords=muted_keywords)
            status_rows = db.execute("""SELECT last_status,last_fetched_at FROM sources
                                        WHERE platform=? AND enabled AND deleted_at IS NULL AND id<>?""",
                                     (platform,MANUAL_SOURCE_ID)).fetchall()
            statuses = [r["last_status"] for r in status_rows]
            fetched_times = [r["last_fetched_at"] for r in status_rows if r["last_fetched_at"]]
            status_set = set(statuses)
            if not statuses:
                health = "idle"
            elif status_set == {"ok"}:
                health = "ok"
            elif "ok" in status_set and (status_set & {"error","degraded"}):
                health = "degraded"
            elif "ok" in status_set:
                health = "ok"
            elif "degraded" in status_set:
                health = "degraded"
            elif "waiting_ingest" in status_set:
                health = "waiting_ingest"
            elif "error" in status_set:
                health = "error"
            else:
                health = "idle"
            columns.append({"platform":platform,"name":PLATFORM_NAMES[platform],"total":result["total"],
                            "status":health,"source_count":len(statuses),
                            "ok_sources":statuses.count("ok"),
                            "last_fetched_at":max(fetched_times) if fetched_times else None,
                            "items":result["items"]})
        return {"date":(day or today()).isoformat(),"days":days,"columns":columns}
    finally:
        if started_tx and db.in_transaction:
            db.execute("COMMIT")


def overview(db: sqlite3.Connection, day: date|None=None, days: int=1) -> dict:
    started_tx = False
    if not db.in_transaction:
        db.execute("BEGIN")
        started_tx = True
    try:
        window = day_range(day,days)
        where = " FROM trend_items WHERE is_manual=0 AND published_at>=? AND published_at<?"
        counts = dict(db.execute("""SELECT count(*) AS total,count(*) FILTER(WHERE trend_state='new') AS new,
                count(*) FILTER(WHERE trend_state='rising') AS rising,count(*) FILTER(WHERE starred) AS starred,
                count(*) FILTER(WHERE workbench_status IN ('interested','drafting')) AS selected""" + where,
                window).fetchone())
        grouped = {f"by_{key}":dict(db.execute(f"SELECT {key},count(*)"+where+f" GROUP BY {key}",window))
                   for key in ["platform","workbench_status","trend_state"]}
        # UNION counts each (item, topic) once, including the primary category
        # even for rows just inserted by a pre-migration process.
        grouped["by_category"] = dict(db.execute("""
            WITH visible AS (
                SELECT id,category,topics_json FROM trend_items WHERE is_manual=0 AND published_at>=? AND published_at<?
            ), topics AS (
                SELECT id,category FROM visible
                UNION
                SELECT v.id,j.value FROM visible v, json_each(v.topics_json) j
            )
            SELECT category,count(*) FROM topics GROUP BY category""", window))
        all_workbench = dict(db.execute("SELECT workbench_status,count(*) FROM trend_items GROUP BY workbench_status"))
        all_starred = db.execute("SELECT count(*) FROM trend_items WHERE starred=1").fetchone()[0]
        all_completed = db.execute("SELECT count(*) FROM trend_items WHERE completed_at IS NOT NULL").fetchone()[0]
        muse = db.execute("""SELECT last_fetched_at,item_count_24h,last_status,enabled FROM sources
                             WHERE id='x-muse-feed' AND deleted_at IS NULL""").fetchone()
        last = db.execute("SELECT * FROM fetch_runs ORDER BY id DESC LIMIT 1").fetchone()
        health = dict(db.execute("""SELECT last_status,count(*) FROM sources
                           WHERE enabled AND deleted_at IS NULL AND id<>? GROUP BY last_status""",
                           (MANUAL_SOURCE_ID,)))
        cluster_total = count_clusters(db,day,days)
        top_clusters = list_clusters(db,day,days,limit=5)
        muse_active = bool(muse and muse["enabled"])
        return {"date":(day or today()).isoformat(),"days":days,**counts,**grouped,
                "workbench_totals":{**all_workbench,"starred":all_starred,"completed":all_completed},
                "muse_last_ingest_at":muse["last_fetched_at"] if muse_active else None,
                "muse_item_count_24h":muse["item_count_24h"] if muse_active else 0,
                "muse_status":muse["last_status"] if muse_active else "idle",
                "cross_platform_count":cluster_total,"top_clusters":top_clusters,
                "top_items":list_items(db,day=day,days=days,page_size=5)["items"],
                "source_status":health,"last_run":decode(last) if last else None}
    finally:
        if started_tx and db.in_transaction:
            db.execute("COMMIT")


def keyword_trend(db: sqlite3.Connection, q: str, *, day: date | None = None, days: int = 3) -> dict:
    """Aggregate twelve completed intervals in Beijing time."""
    from datetime import datetime, time

    from app.config import LOCAL_TZ

    if not 1 <= days <= 3:
        raise ValueError("days must be between 1 and 3")
    term = q.strip()
    bucket_hours = days * 2
    interval = timedelta(hours=bucket_hours)
    now = now_utc().astimezone(LOCAL_TZ)
    if day and day < now.date():
        end = datetime.combine(day + timedelta(days=1), time.min, LOCAL_TZ)
    else:
        end = now.replace(hour=now.hour // bucket_hours * bucket_hours, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    buckets: list[dict[str, Any]] = [
        {"count": 0, "score_sum": 0.0, "max_score": 0.0, "platforms": set()}
        for _ in range(12)
    ]
    clause, params = search_clause(term)
    rows = db.execute(
        f"""SELECT t.published_at, t.score_final, t.platform
            FROM trend_items t
            WHERE t.is_manual=0 AND t.published_at>=? AND t.published_at<? AND ({clause})""",
        [stamp(start), stamp(end), *params],
    )

    total = 0
    for row in rows:
        published = datetime.fromisoformat(row["published_at"])
        bucket = buckets[(published - start) // interval]
        score = float(row["score_final"] or 0.0)
        bucket["count"] += 1
        bucket["score_sum"] += score
        bucket["max_score"] = max(bucket["max_score"], score)
        bucket["platforms"].add(row["platform"])
        total += 1

    points = []
    peak_day = peak_label = None
    peak_count = 0
    for index, b in enumerate(buckets):
        boundary = start + index * interval
        key = boundary.date().isoformat()
        label = boundary.strftime("%H:%M" if days == 1 else "%m-%d %H:%M")
        cnt = b["count"]
        if cnt > peak_count:
            peak_count = cnt
            peak_day = key
            peak_label = label
        points.append(
            {
                "date": key,
                "label": label,
                "count": cnt,
                "avg_score": round(b["score_sum"] / cnt, 1) if cnt else 0.0,
                "max_score": round(b["max_score"], 1),
                "platforms": sorted(b["platforms"]),
            }
        )
    return {
        "query": term,
        "days": days,
        "bucket_hours": bucket_hours,
        "total": total,
        "peak_day": peak_day,
        "peak_label": peak_label,
        "peak_count": peak_count,
        "points": points,
    }
