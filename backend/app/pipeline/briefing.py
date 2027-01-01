"""An entirely local Chinese Markdown daily digest."""
from __future__ import annotations

import html
import re
from datetime import date as Date
from urllib.parse import quote

from app.common import today
from app.config import Settings
from app.db import Database
from app.db.queries import PLATFORM_NAMES, board, list_clusters, list_items
from app.pipeline.humanizer_rules import estimated_seconds, safe_spoken_text, spoken_length


def _plain(value: str,limit: int=180) -> str:
    value=" ".join((value or "").split())
    if len(value)>limit:
        value=value[:limit-1]+"…"
    escaped=html.escape(value,quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|>])",r"\\\1",escaped)


def _link(title: str,url: str|None,settings: Settings) -> str:
    # Redact before truncation and Markdown escaping can split or disguise a secret.
    label=_plain(settings.redact(title, limit=None))
    if not url or not url.lower().startswith(("http://","https://")):
        return label
    url=settings.redact(url, limit=None)
    safe=quote(url,safe=":/.?&=+%#,@~-_").replace("(","%28").replace(")","%29")
    return f"[{label}]({safe})"


def _item_line(item: dict,settings: Settings,*,selected: bool=False) -> str:
    title=_link(item["title_zh"] or item["title"],item["canonical_url"],settings)
    if selected and item.get("completed_at"):
        title = f"~~{title}~~"
    details=[f'热度 {item["score_final"]:.1f}'] if not item.get("is_manual") else ["自建选题"]
    if item["trend_state"]=="rising" and not item.get("is_manual"):
        details.append("上升中")
    if item["cluster_platform_count"]>1:
        details.append(f'{item["cluster_platform_count"]} 个平台')
    if selected:
        if item.get("completed_at"):
            details.append("已完成")
        elif item.get("due_at"):
            details.append(f'截止 {item["due_at"][:10]}')
        if item["starred"]:
            details.append("已收藏")
        details.append({"inbox":"收件箱","interested":"感兴趣","drafting":"撰写中","archived":"已归档"}[item["workbench_status"]])
    extra=item["note"] if selected else (item["summary"] or item["why_trending"])
    suffix="\n  "+_plain(settings.redact(extra, limit=None)) if extra else ""
    return f"- {title} · {' · '.join(details)}{suffix}"


def generate_markdown_briefing(date: Date|str|None=None,days: int=1,*,database: Database|None=None) -> str:
    day=Date.fromisoformat(date) if isinstance(date,str) else (date or today())
    if database is None:
        database=Database(Settings.load())
        database.initialize()
    with database.connect() as db:
        db.execute("BEGIN")
        clusters=list_clusters(db,day,days,limit=10)
        columns=board(db,day,days,5)["columns"]
        selected=list_items(db,day=day,days=days,picks=True,page_size=50)["items"]
    total=sum(c["total"] for c in columns)
    active=sum(bool(c["total"]) for c in columns)
    out=[f"# 每日趋势简报 · {day.isoformat()}","",
         f"按北京时间统计，近 {days} 天共收录 {total} 条动态，来自 {active} 个平台。",
         "","## 跨平台共振主题",""]
    if not clusters:
        out.append("这段时间暂无跨平台共振主题。")
    for i,cluster in enumerate(clusters,1):
        title=_link(cluster["title"],cluster["representative_url"],database.settings)
        names="、".join(PLATFORM_NAMES[p] for p in cluster["platforms"])
        out.append(f'{i}. {title} · {names} · {cluster["item_count"]} 条 · 热度 {cluster["cluster_score"]:.1f}')
    out.extend(["","## 各平台精选",""])
    for column in columns:
        out.extend([f'### {column["name"]}（{column["total"]} 条）',""])
        out.extend([_item_line(item,database.settings) for item in column["items"]] or ["暂无新增动态。"])
        out.append("")
    out.extend(["## 工作台精选","","已收藏、感兴趣或撰写中的条目。",""])
    out.extend([_item_line(item,database.settings,selected=True) for item in selected] or ["这段时间还没有选中的条目。"])
    return "\n".join(out)+"\n"


def generate_item_card_markdown(item: dict, settings: Settings | None = None) -> str:
    """Export one trend item as a standalone structured Markdown topic card."""
    cfg = settings or Settings.load()
    title = item.get("title_zh") or item.get("title") or "未命名热点"
    platform = "自建选题" if item.get("is_manual") else PLATFORM_NAMES.get(item.get("platform", ""), item.get("platform", ""))
    metrics = item.get("metrics") or {}
    metric_text = " · ".join(f"{k}: {v}" for k, v in metrics.items() if v) or "暂无互动指标"
    topics = ", ".join(item.get("topics") or [item.get("category", "")])
    tags = ", ".join(f"#{t}" for t in [*(item.get("user_tags") or []), *(item.get("tags") or [])][:10])

    lines = [
        f"# 选题卡：{_plain(title, 240)}",
        "",
        f"- **来源平台**：{platform}（{_plain(item.get('source_name', ''), 80)}）",
        f"- **综合热度**：{float(item.get('score_final', 0)):.1f} · **状态**：{item.get('trend_state', 'steady')} · **跨平台数**：{item.get('cluster_platform_count', 1)}",
        f"- **主题归类**：{topics}",
        f"- **发布时间**：{item.get('published_at', '')}",
        f"- **互动数据**：{metric_text}",
    ]
    if item.get("canonical_url"):
        lines.append(f"- **原帖链接**：{_link(item['canonical_url'], item['canonical_url'], cfg)}")
    if item.get("external_url") and item["external_url"] != item.get("canonical_url"):
        lines.append(f"- **关联外链**：{_link(item['external_url'], item['external_url'], cfg)}")
    if tags:
        lines.append(f"- **标签**：{tags}")

    if item.get("title_zh") and item.get("title") and item["title_zh"] != item["title"]:
        lines.extend(["", "## 原文标题", "", _plain(item["title"], 400)])

    lines.extend(["", "## 核心摘要与爆点", ""])
    if item.get("summary"):
        lines.append(_plain(item["summary"], 1000))
    elif item.get("content_snippet"):
        lines.append(_plain(item["content_snippet"], 1000))
    else:
        lines.append("（暂无正文摘要，请结合原帖补充核心事实）")
    if item.get("why_trending"):
        lines.extend(["", f"> **上榜理由**：{_plain(item['why_trending'], 600)}"])

    peers = item.get("cluster_items") or []
    if peers:
        lines.extend(["", "## 跨平台关联讨论", ""])
        for peer in peers[:6]:
            p_name = PLATFORM_NAMES.get(peer.get("platform", ""), peer.get("platform", ""))
            lines.append(
                f"- [{p_name}] {_link(peer.get('title_zh') or peer.get('title', ''), peer.get('canonical_url'), cfg)} · 热度 {float(peer.get('score_final', 0)):.1f}"
            )

    if item.get("note"):
        lines.extend(["", "## 个人研判笔记", "", item["note"].strip()])

    if item.get("transcript"):
        excerpt = " ".join(item["transcript"].split())[:1200]
        lines.extend(["", "## YouTube 字幕摘录", "", excerpt + ("…" if len(item["transcript"]) > 1200 else "")])

    lines.extend([
        "",
        "## 创作检查清单",
        "",
        "- [ ] 核实原始一手信源 / 仓库 / Demo",
        "- [ ] 提炼 1 个核心冲突或反常识切入点",
        "- [ ] 确定成片形式（口播短视频 / 图文拆解 / 实战演示）",
    ])
    return "\n".join(lines) + "\n"


def generate_offline_outline(item: dict, style: str = "video") -> dict:
    """Zero-key structured outline template using all available local item context."""
    title = item.get("title_zh") or item.get("title") or "热点事件"
    if style == "video":
        return _offline_video(title)
    platform = "自建选题" if item.get("is_manual") else PLATFORM_NAMES.get(item.get("platform", ""), item.get("platform", ""))
    peers = item.get("cluster_items") or []
    summary = (item.get("summary") or item.get("content_snippet") or "").strip()
    why = (item.get("why_trending") or "").strip()
    has_transcript = bool(item.get("transcript"))
    peer_note = (
        f"跨平台联动：同时在 {', '.join(sorted({PLATFORM_NAMES.get(p['platform'], p['platform']) for p in peers}))} 引发热议。"
        if peers
        else f"首发信号来自 {platform}（当前综合热度 {float(item.get('score_final', 0)):.1f}）。"
    )

    return {
        "mode": "offline_template",
        "style": "article",
        "pain_point": "",
        "attraction": "",
        "spoken_script": "",
        "estimated_seconds": 0,
        "title": f"深度拆解：{title}"[:300],
        "hook": f"今天在 {platform} 刷屏的「{title[:700]}」，为什么值得技术与效率创作者立刻关注？",
        "angle": why[:800] or "从一手事实、底层原理与普通人可落地用法三个维度拆解，避免只复述新闻标题。",
        "sections": [
            {
                "heading": "一、发生了什么（30 秒看懂核心事实）",
                "bullets": [
                    summary[:220] if summary else f"交代核心事件：{title}",
                    peer_note,
                    f"一手来源：{item.get('canonical_url') or '见工作台详情'}",
                ],
            },
            {
                "heading": "二、为什么突然火了（核心亮点与争议）",
                "bullets": [
                    why or "对比传统方案：成本、速度、体验或能力边界的具体变化",
                    "引用社区真实反馈与关键互动数据（赞/评论/Stars 增速）",
                    "结合跨平台讨论补充不同立场的质疑与限制" if peers else "补充当前局限与适用前提，保持客观中立",
                ],
            },
            {
                "heading": "三、实操建议与个人判断",
                "bullets": [
                    "给出 1~2 个立刻可验证的试用步骤或替代方案",
                    "结合已提取的视频字幕提炼关键金句与实测结论" if has_transcript else "若为开源/工具类，附上仓库地址与上手门槛",
                    item.get("note", "").strip() or "写下你的独家判断：它是短期噱头还是长期趋势？",
                ],
            },
        ],
        "cta": "文末引导读者收藏并留言分享自己的实测体验或同类工具。",
    }


def _offline_video(title: str) -> dict:
    # No model or primary text: offer a concrete way to check the claim, not a made-up review.
    topic = title.strip()
    if not (
        4 <= spoken_length(topic) <= 15
        and safe_spoken_text(topic)
        and re.fullmatch(r"[\w .+\-]+", topic)
    ):
        topic = "这条消息"
    hook = "看完演示觉得能省半天。怎么轮到自己还得加班？"
    question = "你平时最费时间的那一步，演示里有吗？"
    check = "把你昨天做完的活儿拿出来。"
    ending = "下回再看演示，就盯着这一步。"
    script = (
        hook + f"就拿「{topic}」来说。" + question
        + "比如你每周都得整理会议记录。"
        "屏幕上一眨眼就出了一整页。可你真头疼的是哪件事？"
        "有人说这周交，有人说再等等。到底谁答应了周五交稿？"
        "光看那一页排得多漂亮，你看不出来。"
        + check + "挑一段当时让你反复回听的录音。"
        "先把你核对过的答案放一边。换个做法，再做一遍同样的活儿。"
        "从打开文件开始计时。改到敢把记录发给同事，才按停。"
        "要是名字对不上，你得回去听。来回找那几分钟，也得算进去。"
        "两次用的时间摆在一起。你就知道省下来的到底是哪一步了。"
        + ending
    )
    return {
        "mode": "offline_template",
        "style": "video",
        "title": f"看完{topic}，怎么判断能不能省时间？",
        "hook": hook,
        "angle": "把返工时间算进去",
        "pain_point": "演示看着快，自己做还得花时间返工。",
        "attraction": "拿昨天做过的活儿，算出实际省了几分钟。",
        "spoken_script": script,
        "estimated_seconds": estimated_seconds(script),
        "sections": [
            {"heading": "对照演示", "bullets": [question]},
            {"heading": "重做一遍", "bullets": [check]},
            {"heading": "算上返工", "bullets": [ending]},
        ],
        "cta": ending,
    }
