"""Dark-horse scoring engine tuned for 5k-100k AI / productivity / talking-head creators."""
from __future__ import annotations

import math
import re
from datetime import datetime
from statistics import median
from typing import Any

from app.benchmarks.models import (
    DEFAULT_MAX_FOLLOWERS,
    DEFAULT_MIN_FOLLOWERS,
    BenchmarkFormat,
    BenchmarkNiche,
)
from app.common import now_utc, parse_date

NICHE_KEYWORDS: dict[BenchmarkNiche, tuple[str, ...]] = {
    "ai_talk": (
        "口播", "ai口播", "ai科普", "讲ai", "聊ai", "ai趋势", "ai思考", "ai观察",
        "talking head", "ai news", "ai explained", "ai breakdown", "ai深度", "ai认知",
    ),
    "ai_tools": (
        "ai工具", "效率工具", "ai神器", "神器", "工作流", "workflow", "cursor", "claude",
        "chatgpt", "deepseek", "gemini", "codex", "mcp", "agent", "智能体", "coze", "dify",
        "n8n", "prompt", "提示词", "自动化", "automation", "notion", "obsidian", "raycast",
        "ai coding", "vibe coding", "ai编程", "大模型", "开源", "llm", "ai插件",
    ),
    "productivity": (
        "效率", "提效", "生产力", "productivity", "知识管理", "第二大脑", "科研效率",
        "论文", "笔记", "mac", "软件推荐", "宝藏软件", "办公", "打工人", "副业", "一人公司",
        "独立开发", "solopreneur", "indie hacker",
    ),
    "ai_share": (
        "分享ai", "ai分享", "ai实战", "ai教程", "ai教学", "ai玩法", "ai落地", "ai应用",
        "ai博主", "ai干货", "玩转ai", "用ai", "学ai", "ai guide", "ai tutorial", "ai tips",
    ),
    "other": (),
}

FORMAT_HINTS: dict[BenchmarkFormat, tuple[str, ...]] = {
    "talking_head": ("口播", "干货", "拆解", "聊", "讲", "深度", "观点", "揭秘", "盘点", "实话"),
    "screen_demo": ("实操", "教程", "演示", "保姆级", "手把手", "工作流", "workflow", "tutorial", "demo", "coding", "部署"),
    "image_text": ("图文", "合集", "清单", "笔记", "长图", "一图看懂", "卡片", "整理好了"),
    "mixed": (),
}

COUNT_PATTERN = re.compile(
    r"([0-9]+(?:[.,][0-9]+)?)\s*(亿|万|w|W|k|K|m|M|千|百万)?",
)


def parse_human_count(raw: Any) -> int:
    """Parse counts like '2.45万', '18.3K', '3.2w', '12,400', '1.1M' into integer."""
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(round(raw)))
    text = str(raw).strip().replace(",", "").replace("，", "").replace("+", "").replace(" ", "")
    if not text:
        return 0
    match = COUNT_PATTERN.search(text)
    if not match:
        return 0
    number = float(match.group(1).replace(",", ""))
    unit = (match.group(2) or "").lower()
    multiplier = {
        "": 1,
        "千": 1_000,
        "k": 1_000,
        "万": 10_000,
        "w": 10_000,
        "百万": 1_000_000,
        "m": 1_000_000,
        "亿": 100_000_000,
    }.get(unit, 1)
    return max(0, int(round(number * multiplier)))


def infer_niche(text: str, explicit: str | None = None) -> BenchmarkNiche:
    if explicit in ("ai_tools", "ai_talk", "productivity", "ai_share", "other"):
        return explicit  # type: ignore[return-value]
    hay = text.lower()
    scores: dict[BenchmarkNiche, int] = {
        niche: sum(1 for kw in kws if kw in hay)
        for niche, kws in NICHE_KEYWORDS.items()
        if niche != "other"
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] > 0:
        return best
    if re.search(r"\bai\b|人工智能|gpt|大模型", hay):
        return "ai_share"
    return "other"


def infer_format(platform: str, text: str, explicit: str | None = None) -> BenchmarkFormat:
    if explicit in ("talking_head", "screen_demo", "image_text", "mixed"):
        return explicit  # type: ignore[return-value]
    hay = text.lower()
    scores: dict[BenchmarkFormat, int] = {
        fmt: sum(1 for kw in kws if kw in hay)
        for fmt, kws in FORMAT_HINTS.items()
        if fmt != "mixed"
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] > 0:
        return best
    if platform == "xiaohongshu":
        return "image_text"
    if platform == "douyin":
        return "talking_head"
    return "screen_demo"


def _sweet_spot_points(followers: int, low: int, high: int) -> tuple[float, bool, str | None]:
    if followers <= 0:
        return 12.0, False, None
    if low <= followers <= high:
        # Peak reward in the 8k-60k sweet spot where creator-market fit is proven yet replicable.
        if 8_000 <= followers <= 60_000:
            return 30.0, True, "精准命中 5k–10w 起号黑马甜点区"
        return 27.0, True, "落在 5k–10w 粉目标对标区间"
    if 2_000 <= followers < low:
        return 21.0, False, "2k–5k 早期起号潜力苗子"
    if high < followers <= 250_000:
        return 16.0, False, "10w–25w 中腰部进阶参考"
    if followers > 250_000:
        return 8.0, False, None
    return 11.0, False, None


def evaluate_account(
    account: dict[str, Any],
    posts: list[dict[str, Any]],
    *,
    min_followers: int = DEFAULT_MIN_FOLLOWERS,
    max_followers: int = DEFAULT_MAX_FOLLOWERS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute dark-horse metrics, breakout rate, explainable reasons, and per-post flags."""
    now = now or now_utc()
    platform = account["platform"]
    followers = max(0, int(account.get("followers") or 0))
    total_likes = max(0, int(account.get("total_likes") or 0))
    baseline_followers = max(followers, 1_000)

    # 1. Post-level engagement & breakout evaluation
    scored_posts: list[dict[str, Any]] = []
    views_list = [int(p.get("views") or 0) for p in posts if int(p.get("views") or 0) > 0]
    likes_list = [int(p.get("likes") or 0) for p in posts if int(p.get("likes") or 0) > 0]

    def post_eng(p: dict[str, Any]) -> float:
        views = int(p.get("views") or 0)
        likes = int(p.get("likes") or 0)
        comments = int(p.get("comments") or 0)
        collects = int(p.get("collects") or 0)
        shares = int(p.get("shares") or 0)
        if platform == "youtube" and views > 0:
            return float(views)
        if likes > 0 or collects > 0 or comments > 0 or shares > 0:
            return float(likes + collects * 1.5 + comments * 2.0 + shares * 2.0)
        return float(views)

    eng_values = [post_eng(p) for p in posts if post_eng(p) > 0]
    med_eng = float(median(eng_values)) if eng_values else 0.0

    breakout_count = 0
    for p in posts:
        views = int(p.get("views") or 0)
        likes = int(p.get("likes") or 0)
        collects = int(p.get("collects") or 0)
        eng = post_eng(p)
        if platform == "youtube":
            ratio = (views / baseline_followers) if views > 0 else (likes * 20.0 / baseline_followers)
            is_breakout = (
                (followers > 0 and views >= baseline_followers * 1.5)
                or (med_eng > 0 and len(eng_values) >= 3 and views >= med_eng * 2.2)
                or (followers == 0 and views >= 30_000)
            )
        else:
            weighted_likes = likes + collects * 1.2
            ratio = (
                (weighted_likes / baseline_followers)
                if weighted_likes > 0
                else (views / (baseline_followers * 10.0))
            )
            is_breakout = (
                (followers > 0 and weighted_likes >= baseline_followers * 0.12)
                or (followers > 0 and views >= baseline_followers * 2.5)
                or (med_eng > 0 and len(eng_values) >= 3 and eng >= med_eng * 2.2)
                or (followers == 0 and weighted_likes >= 2_000)
            )
        if is_breakout:
            breakout_count += 1
        scored_posts.append({**p, "is_breakout": is_breakout, "engagement_ratio": round(ratio, 3)})

    avg_views = (
        round(sum(views_list) / len(views_list), 1)
        if views_list
        else float(account.get("avg_views") or 0)
    )
    avg_likes = (
        round(sum(likes_list) / len(likes_list), 1)
        if likes_list
        else float(account.get("avg_likes") or 0)
    )
    breakout_rate = round((breakout_count / len(posts)) * 100.0, 1) if posts else 0.0
    likes_to_followers = round(total_likes / baseline_followers, 2) if total_likes > 0 else (
        round((avg_likes * max(len(posts), 1)) / baseline_followers, 2) if avg_likes > 0 else 0.0
    )
    views_to_followers = round(avg_views / baseline_followers, 2) if avg_views > 0 else 0.0

    # 2. Compute Dark-Horse Score (0-100)
    reasons: list[str] = []
    sweet_pts, in_sweet_spot, sweet_reason = _sweet_spot_points(followers, min_followers, max_followers)
    if sweet_reason:
        reasons.append(sweet_reason)

    # Low-follower breakout power (0-35 pts)
    power_pts = 0.0
    if platform == "youtube":
        if views_to_followers > 0:
            # 1x avg views/subs -> ~14pts, 3x -> ~22pts
            power_pts += min(23.0, 10.5 * math.log1p(views_to_followers * 2.0))
            if views_to_followers >= 1.2:
                reasons.append(f"近作均播达粉丝数的 {views_to_followers:.1f}x")
        elif avg_likes > 0:
            power_pts += min(16.0, 8.0 * math.log1p((avg_likes / baseline_followers) * 20))
    else:
        ratio_signal = max(likes_to_followers / 3.0, (avg_likes / baseline_followers) * 12.0)
        if ratio_signal > 0:
            power_pts += min(23.0, 10.0 * math.log1p(ratio_signal * 2.2))
        if likes_to_followers >= 4.0:
            reasons.append(f"赞粉比高达 {likes_to_followers:.1f}x（强爆款体质）")
        elif avg_likes > 0 and (avg_likes / baseline_followers) >= 0.08:
            reasons.append(f"单条均赞达粉丝数的 {avg_likes / baseline_followers * 100:.0f}%")

    if breakout_rate > 0:
        power_pts += min(12.0, breakout_rate * 0.22)
        if breakout_rate >= 25:
            reasons.append(f"近作爆款率 {breakout_rate:.0f}%")
    elif not posts and total_likes > 0 and platform != "youtube":
        # Partial credit when only account summary stats were imported without post rows yet.
        power_pts += min(6.0, likes_to_followers * 0.7)
    power_pts = min(35.0, power_pts)

    # Niche relevance for AI / 效率工具 / 分享 AI / AI 口播 (0-20 pts)
    corpus = " ".join(
        [
            str(account.get("name") or ""),
            str(account.get("bio") or ""),
            " ".join(account.get("tags") or []),
            " ".join(str(p.get("title") or "") for p in posts[:15]),
        ]
    ).lower()
    matched_kws: set[str] = set()
    for niche_key, kws in NICHE_KEYWORDS.items():
        if niche_key == "other":
            continue
        for kw in kws:
            if kw in corpus:
                matched_kws.add(kw)
    if re.search(r"\bai\b", corpus):
        matched_kws.add("ai")
    rel_pts = min(20.0, len(matched_kws) * 4.0)
    if len(matched_kws) >= 2:
        reasons.append("高度契合 AI / 效率 / 口播赛道")
    elif len(matched_kws) == 1:
        reasons.append("命中 AI / 效率相关关键词")

    # Recency & Activity (0-15 pts)
    dates = [
        dt
        for dt in (
            parse_date(p.get("published_at")) for p in posts if p.get("published_at")
        )
        if dt is not None
    ]
    if account.get("last_post_at"):
        parsed_last = parse_date(account["last_post_at"])
        if parsed_last is not None:
            dates.append(parsed_last)
    latest_dt = max(dates) if dates else None
    if latest_dt is not None:
        age_days = max(0.0, (now - latest_dt).total_seconds() / 86400.0)
        if age_days <= 7:
            recency_pts = 15.0
            reasons.append("近 7 天活跃更新")
        elif age_days <= 14:
            recency_pts = 12.5
        elif age_days <= 30:
            recency_pts = 9.0
        elif age_days <= 60:
            recency_pts = 5.0
        else:
            recency_pts = 2.0
    else:
        recency_pts = 7.5

    total_score = round(min(100.0, max(0.0, sweet_pts + power_pts + rel_pts + recency_pts)), 1)
    niche = infer_niche(corpus, account.get("niche"))
    content_format = infer_format(platform, corpus, account.get("content_format"))

    return {
        "niche": niche,
        "content_format": content_format,
        "avg_views": avg_views,
        "avg_likes": avg_likes,
        "median_engagement": round(med_eng, 1),
        "breakout_rate": breakout_rate,
        "likes_to_followers": likes_to_followers,
        "views_to_followers": views_to_followers,
        "dark_horse_score": total_score,
        "score_reasons": reasons[:5],
        "in_sweet_spot": in_sweet_spot,
        "last_post_at": latest_dt.isoformat() if latest_dt else account.get("last_post_at"),
        "posts": scored_posts,
    }
