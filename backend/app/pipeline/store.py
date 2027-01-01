import json
import re
import sqlite3
from datetime import datetime, timedelta

from app.common import count, dumps, now_utc, parse_date, stamp
from app.db import refresh_counts
from app.models import Item, Source
from app.pipeline.clustering import refresh_clusters
from app.pipeline.normalization import canonicalize_url, dedup_key
from app.pipeline.scoring import final_score, raw_score
from app.pipeline.tagging import classification_fields


def save_items(
    db: sqlite3.Connection,
    source: Source,
    items: list[Item],
    now: datetime | None = None,
    *,
    seen_in_run: set[str] | None = None,
) -> dict[str, int]:
    """Upsert one batch inside the caller's transaction. Never overwrite user edits."""
    now = now or now_utc()
    time = stamp(now)
    added = updated = 0
    local_seen = seen_in_run if seen_in_run is not None else set()
    for item in items:
        title = " ".join(item.title.split())[:1000]
        url = canonicalize_url(item.url)
        if not title or (item.url and not url):
            raise ValueError("An item needs a title and a valid HTTP(S) link if provided")
        key = dedup_key(source.platform, url, str(item.external_id), title)
        # X may return /i/status, /i/web/status or the author's handle for the same post.
        if source.platform == "x" and (match := re.fullmatch(r"https://x\.com/(?:\w+|i/web)/status/(\d+)", url)):
            prior = db.execute(
                "SELECT dedup_key FROM trend_items WHERE platform='x' AND external_id=? ORDER BY id LIMIT 1",
                (match[1],),
            ).fetchone()
            if prior:
                key = prior[0]
        same_run_dup = key in local_seen
        local_seen.add(key)
        existing = db.execute(
            """SELECT id,category,metrics_json,score_raw,trend_state,last_seen_at,
            content_snippet,external_url,summary,title_zh,why_trending,ai_summarized_at,tags_json,
            auto_tags_json FROM trend_items WHERE dedup_key=?""",
            (key,),
        ).fetchone()
        metrics = {k: count(v) for k, v in item.metrics.items() if v is not None}
        published = parse_date(item.published_at)
        values = {
            "time": time,
            "title": title,
            "title_zh": item.title_zh,
            "summary": item.summary,
            "why_trending": item.why_trending,
            "author": item.author,
            "canonical_url": url,
            "external_url": canonicalize_url(item.external_url),
            "platform": source.platform,
            "category": item.category or source.category,
            "content_snippet": item.content_snippet[:8000],
            "raw_payload_json": dumps(item.raw_payload),
            "tags_json": "[]",
            "auto_tags_json": "[]",
        }
        if existing:
            # Missing counters or text in a fallback feed do not erase earlier observations.
            metrics = {**json.loads(existing["metrics_json"]), **metrics}
            for field in ("category", "tags_json", "auto_tags_json"):
                values[field] = existing[field]
            for field in ("content_snippet", "external_url"):
                values[field] = values[field] or existing[field]
            for field in ("summary", "title_zh", "why_trending"):
                if existing["ai_summarized_at"] is not None or not values[field]:
                    values[field] = existing[field]

        # Classify exactly the fields being persisted, including any cached AI text.
        values.update(classification_fields(values, item.tags))
        score = raw_score(source.platform, metrics)
        values.update(metrics_json=dumps(metrics), score_raw=score)
        if existing:
            if same_run_dup:
                state = existing["trend_state"]
            else:
                state = "rising" if score > existing["score_raw"] else "steady"
            # Undated GitHub leaderboards refresh on a later observation or a score increase.
            if published is None and not same_run_dup and source.platform == "github":
                prev_seen = parse_date(existing["last_seen_at"])
                if (
                    prev_seen is None
                    or (now - prev_seen) >= timedelta(hours=12)
                    or score > existing["score_raw"]
                ):
                    published = now
            values.update(
                id=existing["id"],
                seen_inc=int(not same_run_dup),
                trend_state=state,
                published_at=stamp(published) if published else None,
            )
            db.execute(
                """UPDATE trend_items SET last_seen_at=:time,seen_count=seen_count+:seen_inc,
                metrics_json=:metrics_json,score_raw=:score_raw,trend_state=:trend_state,updated_at=:time,
                raw_payload_json=:raw_payload_json,content_snippet=:content_snippet,external_url=:external_url,
                author=coalesce(nullif(:author,''),author),title=:title,tags_json=:tags_json,
                topics_json=:topics_json,auto_tags_json=:auto_tags_json,summary=:summary,
                title_zh=:title_zh,why_trending=:why_trending,published_at=coalesce(:published_at,published_at)
                WHERE id=:id""",
                values,
            )
            updated += 1
        else:
            published = published or now
            values.update(
                dedup_key=key,
                url=item.url,
                external_id=str(item.external_id),
                source_id=source.id,
                published_at=stamp(published),
                score_final=final_score(50, published, now),
            )
            db.execute(
                """INSERT INTO trend_items(
                  dedup_key,canonical_url,url,external_id,external_url,title,title_zh,summary,
                  why_trending,author,source_id,platform,category,tags_json,topics_json,auto_tags_json,
                  published_at,first_seen_at,last_seen_at,metrics_json,score_raw,score_normalized,
                  score_final,content_snippet,raw_payload_json,created_at,updated_at)
                  VALUES(:dedup_key,:canonical_url,:url,:external_id,:external_url,:title,:title_zh,:summary,
                  :why_trending,:author,:source_id,:platform,:category,:tags_json,:topics_json,:auto_tags_json,
                  :published_at,:time,:time,:metrics_json,:score_raw,50,
                  :score_final,:content_snippet,:raw_payload_json,:time,:time)""",
                values,
            )
            added += 1
    return {"total_fetched": len(items), "total_new": added, "total_updated": updated}


def refresh_pipeline(
    db: sqlite3.Connection, *, now: datetime | None = None, retention_days: int = 0
) -> int:
    now = now or now_utc()
    if retention_days:
        # Default retention is unlimited. Never remove annotated or selected items.
        db.execute(
            """DELETE FROM trend_items WHERE last_seen_at<? AND starred=0 AND is_manual=0
                   AND workbench_status='inbox' AND note='' AND user_tags_json='[]'""",
            (stamp(now - timedelta(days=retention_days)),),
        )
        db.execute("""DELETE FROM topic_clusters WHERE representative_item_id IS NULL
                   OR item_count<>(SELECT count(*) FROM trend_items WHERE cluster_id=topic_clusters.id)""")
    refresh_counts(db)
    return refresh_clusters(db, now)
