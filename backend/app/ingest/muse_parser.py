"""Parse a complete Muse drop before opening a write transaction."""
from __future__ import annotations

import csv
import io
import json
import math
import re
from pathlib import Path
from typing import Any

from app.common import count, parse_date
from app.config import MAX_FILE_BYTES, MAX_INGEST_ITEMS
from app.models import Item
from app.pipeline.normalization import canonicalize_url

FORMATS={".json":"json",".csv":"csv",".md":"markdown",".txt":"auto"}
ALIASES={
    "url":"url link tweet_url post_url permalink 原帖 原文 链接 原帖链接 推文链接 网址",
    "title":"title headline text content tweet 标题 内容 正文 帖子 推文",
    "platform":"platform source 平台 来源",
    "subreddit":"subreddit sub 版块 板块 社区",
    "author":"author handle username user screen_name 作者 用户 用户名 账号",
    "likes":"likes like like_count favorite_count favourites favorites 赞 点赞 点赞数 喜欢",
    "score":"score upvotes upvote ups 顶 赞同 赞同数 票数",
    "reposts":"reposts repost repost_count retweet_count retweets rt 转发 转推 转发数",
    "replies":"replies reply_count 回复 回复数",
    "comments":"comments comment_count num_comments 评论 评论数",
    "views":"views impressions view_count impression_count 浏览 阅读 浏览量 展示量",
    "bookmarks":"bookmarks bookmark_count 收藏 收藏数 书签",
    "awards":"awards total_awards_received 奖励",
    "published_at":"published_at created_at published date time 时间 发布时间 发布日期 日期",
    "tags":"tags topics keywords 标签 话题 关键词",
    "category":"category vertical 分类 类别 领域 方向",
    "summary":"summary description 摘要 总结 简介",
    "title_zh":"title_zh 中文标题",
    "why_trending":"why_trending reason 热点原因 上榜理由",
    "external_url":"external_url target_url source_url 外链 项目链接",
    "external_id":"external_id tweet_id id post_id",
}
FIELDS={alias:key for key,aliases in ALIASES.items() for alias in aliases.split()}
METRICS=("likes","score","reposts","replies","comments","views","bookmarks","awards")
CATEGORIES={"ai":"ai","人工智能":"ai","tech":"tech","technology":"tech","科技":"tech","技术":"tech",
            "productivity":"productivity","效率":"productivity","效率工具":"productivity",
            "opensource":"opensource","oss":"opensource","开源项目":"opensource","开源":"opensource"}
PLATFORMS_MAP={"x":"x","twitter":"x","x.com":"x","reddit":"reddit","reddit.com":"reddit"}
LINK=re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)",re.I)
X_URL=re.compile(r"https?://(?:(?:www|mobile)\.)?(?:twitter|x)\.com/([\w]+|i/web)/status/(\d+)(?:[?/#][^\s)\]<>，。]*)?",re.I)
REDDIT_URL=re.compile(r"https?://(?:(?:www|old|np|m)\.)?reddit\.com/r/([A-Za-z0-9_]+)/comments/([a-z0-9]+)(?:/[^\s)\]<>，。]*)?|https?://redd\.it/([a-z0-9]+)",re.I)
POST_URL=re.compile(f"(?:{X_URL.pattern})|(?:{REDDIT_URL.pattern})",re.I)
BULLET=re.compile(r"^(?:[-*+]|\d+[.)、])\s+")
FIELD_LINE=re.compile(r"^([\w -]{1,24})\s*[:：=]\s*(.+)$")
NUMBER=r"(\d[\d,，]*(?:\.\d+)?\s*[KkMmBb万亿]?)"


class MuseParseError(ValueError):
    pass


def _key(value: str) -> str:
    return FIELDS.get(re.sub(r"[ -]+","_",str(value).strip().casefold()),"")


def _text(value: Any) -> str:
    if isinstance(value,dict|list):
        raise MuseParseError("Expected text, received a nested value")
    return str(value).strip() if value is not None else ""


def _category(value: str) -> str | None:
    return CATEGORIES.get(re.sub(r"[\s_-]","",value.casefold()))


def _item(row: dict) -> Item:
    if not isinstance(row,dict):
        raise MuseParseError("Expected a JSON object")
    fields={}
    nested=row.get("metrics") or {}
    if not isinstance(nested,dict):
        raise MuseParseError("metrics must be an object")
    for key,value in [*nested.items(),*row.items()]:
        if (name:=_key(key)) and value not in ("",None):
            fields[name]=value
    url=_text(fields.get("url"))
    title=_text(fields.get("title"))
    if not url and (match:=POST_URL.search(title)):
        url=match[0]
    if not title and not url:
        raise MuseParseError("Missing title/text or post URL")
    if url and not canonicalize_url(url):
        raise MuseParseError("Invalid post URL")
    author=_text(fields.get("author"))
    identifier=_text(fields.get("external_id"))
    subreddit=_text(fields.get("subreddit")).removeprefix("r/").strip("/")
    platform_hint=PLATFORMS_MAP.get(_text(fields.get("platform")).casefold())
    if match:=X_URL.search(url):
        platform="x"
        author=author or ("@"+match[1] if match[1]!="i/web" else "")
        identifier=identifier or match[2]
    elif match:=REDDIT_URL.search(url):
        platform="reddit"
        if match[1]:
            subreddit=subreddit or match[1]
            identifier=identifier or match[2]
        elif match[3]:
            identifier=identifier or match[3]
    elif platform_hint:
        platform=platform_hint
    elif subreddit:
        platform="reddit"
    else:
        platform="x"
    external_url=_text(fields.get("external_url"))
    if external_url and not canonicalize_url(external_url):
        raise MuseParseError("Invalid external_url")
    category=_category(_text(fields.get("category")))
    if fields.get("category") and not category:
        raise MuseParseError("category must be ai, tech, productivity or opensource")
    published=parse_date(fields.get("published_at"))
    if fields.get("published_at") is not None and not published:
        raise MuseParseError("Invalid published_at. Use ISO 8601 with a timezone.")
    tags=fields.get("tags",[])
    if not isinstance(tags,list):
        tags=re.split(r"[,，、;；|#\n]+",_text(tags))
    if subreddit:
        tags=[f"r/{subreddit}",*tags]
    tags=list(dict.fromkeys(_text(t).lstrip("#") for t in tags if _text(t).strip("#")))[:40]
    raw_metrics={k:count(fields[k]) for k in METRICS if k in fields}
    if platform=="reddit":
        metrics={}
        score_val=raw_metrics.get("score",raw_metrics.get("likes",0))
        comments_val=raw_metrics.get("comments",raw_metrics.get("replies",0))
        if score_val or "score" in raw_metrics or "likes" in raw_metrics:
            metrics["score"]=score_val
        if comments_val or "comments" in raw_metrics or "replies" in raw_metrics:
            metrics["comments"]=comments_val
        if "awards" in raw_metrics:
            metrics["awards"]=raw_metrics["awards"]
    else:
        metrics={}
        for k in ("likes","reposts","views","bookmarks"):
            if k in raw_metrics:
                metrics[k]=raw_metrics[k]
        if "replies" in raw_metrics or "comments" in raw_metrics:
            metrics["replies"]=raw_metrics.get("replies",raw_metrics.get("comments",0))
        if "score" in raw_metrics and "likes" not in metrics:
            metrics["likes"]=raw_metrics["score"]
    if platform=="reddit" and not author and subreddit:
        author=f"r/{subreddit}"
    return Item(title=(title or _text(fields.get("summary")) or url)[:500],url=url,
                platform=platform,author=author,external_id=identifier,external_url=external_url,
                category=category,published_at=published,tags=tags,metrics=metrics,
                summary=_text(fields.get("summary"))[:4000],title_zh=_text(fields.get("title_zh"))[:500],
                why_trending=_text(fields.get("why_trending"))[:2000],
                content_snippet=title[:8000],raw_payload=fields)


def _csv(text: str) -> list[dict]:
    reader=csv.DictReader(io.StringIO(text,newline=""),strict=True)
    if not reader.fieldnames or not {"title","url"} & {_key(v) for v in reader.fieldnames}:
        raise MuseParseError("CSV requires a title/text or url/link header")
    rows=[]
    for row in reader:
        if None in row:
            raise MuseParseError(f"CSV line {reader.line_num} has extra columns. Quote values containing commas.")
        if any(v and v.strip() for v in row.values()):
            rows.append(row)
    return rows


def _cells(line: str) -> list[str]:
    return [v.strip().replace("\\|","|").replace("**","") for v in
            re.split(r"(?<!\\)\|",line.strip().strip("|"))]


def _extract_counts(line: str) -> dict[str,str]:
    found={}
    for key in METRICS:
        aliases="|".join(sorted(ALIASES[key].split(),key=len,reverse=True))
        prefix=rf"(?<![A-Za-z])(?:{aliases})\s*[:：=]?\s*"
        suffix=rf"\s*(?:{aliases})(?![A-Za-z])"
        if match:=re.search(prefix+NUMBER,line,re.I) or re.search(NUMBER+suffix,line,re.I):
            found[key]=match[1].rstrip("，, ")
    return found


def _markdown(text: str) -> list[dict]:
    lines=text.splitlines()
    rows=[]
    current={}
    category=None
    heading=""

    def flush():
        nonlocal current
        if current.get("url"):
            if category:
                current.setdefault("category",category)
            rows.append(current)
        current={}

    i=0
    while i<len(lines):
        raw=lines[i].strip()
        i+=1
        if not raw:
            continue
        if "|" in raw and i<len(lines) and all(re.fullmatch(r":?-{2,}:?",c) for c in _cells(lines[i])):
            flush()
            headers=[_key(c) for c in _cells(raw)]
            i+=1
            while i<len(lines) and "|" in lines[i]:
                cells=_cells(lines[i])
                i+=1
                if not {"title","url"} & set(headers):
                    continue
                row={}
                for key,cell in zip(headers,cells,strict=False):
                    if not key or not cell:
                        continue
                    if link:=LINK.search(cell):
                        if key=="title":
                            row["url"]=link[2]
                        cell=link[2] if key in {"url","external_url"} else link[1]
                    row[key]=cell
                if category:
                    row.setdefault("category",category)
                if row:
                    rows.append(row)
            continue
        is_heading=bool(re.match(r"^#{1,6}\s+",raw))
        line=re.sub(r"^#{1,6}\s+","",raw)
        line=BULLET.sub("",line).replace("**","").replace("`","").strip()
        match=POST_URL.search(line)
        if is_heading:
            flush()
            heading=""
            if not match:
                if hint:=_category(line):
                    category=hint
                else:
                    heading=line
                continue
        field=FIELD_LINE.match(line)
        key=_key(field[1]) if field else ""
        if match:
            if current.get("url"):
                flush()
            current["url"]=match[0].rstrip(".,;，。；")
            label=LINK.sub(r"\1",line)
            label=POST_URL.sub("",label)
            label=re.split(r"[|｜]|\s+[-—·]\s+|(?:likes|views|score|upvotes|comments|点赞|赞同|转发|浏览|评论)\s*[:：]",label,maxsplit=1,flags=re.I)[0]
            label=re.sub(r"@[\w_]+","",label).strip(" []<>():：-–—·*")
            if key=="url" or label.casefold() in {"link","source","post","tweet","原帖","链接","查看原文","原文","x","reddit"}:
                label=""
            current.setdefault("title",label or heading)
            heading=""
            if author:=re.search(r"@[A-Za-z0-9_]+",line):
                current.setdefault("author",author[0])
            elif sub:=re.search(r"\br/([A-Za-z0-9_]+)\b",line):
                current.setdefault("subreddit",sub[1])
        elif key and key not in METRICS:
            if key=="title" and current.get("url"):
                flush()
            current[key]=field[2].strip()
        elif BULLET.match(raw) and not _extract_counts(line):
            if current.get("url"):
                flush()
            current["title"]=line
        current.update(_extract_counts(line))
    flush()
    return rows


def _validate_value(value: Any) -> None:
    if isinstance(value, str):
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise MuseParseError("Text contains invalid Unicode surrogate characters") from exc
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise MuseParseError("Numeric values must be finite")
    elif isinstance(value, list):
        for entry in value:
            _validate_value(entry)
    elif isinstance(value, dict):
        for k, v in value.items():
            _validate_value(k)
            _validate_value(v)


def _extract_json_fences(text: str) -> list[tuple[str, str]]:
    blocks = []
    for match in re.finditer(r"^[ \t]*(`{3,})([A-Za-z0-9_-]*)[ \t]*\n(.*?)\n[ \t]*\1[ \t]*$", text, re.S | re.M):
        blocks.append(((match[2] or "").lower(), match[3].strip()))
    return blocks


def _coerce_json_rows(parsed: Any) -> list[dict] | None:
    if isinstance(parsed, dict):
        if "items" in parsed:
            rows = parsed["items"]
            return rows if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows) else None
        rows = [parsed]
    elif isinstance(parsed, list):
        rows = parsed
    else:
        return None
    if not rows or not all(isinstance(r, dict) for r in rows):
        return None
    # Verify at least one record looks like a Muse item (has title/url alias)
    if not any(any(_key(k) in {"title", "url"} for k in row) for row in rows):
        return None
    return rows


def parse_muse(data: bytes|str|dict|list, format: str="auto", *, filename: str|None=None) -> list[Item]:
    """Accept JSON, UTF-8/BOM CSV, reports and fenced JSON pasted from Muse."""
    if filename:
        ext=Path(filename).suffix.lower()
        if ext not in FORMATS:
            raise MuseParseError("Expected a .json, .csv, .md or .txt file")
        format=FORMATS[ext]
    try:
        if isinstance(data,bytes|str):
            if isinstance(data,bytes):
                if len(data)>MAX_FILE_BYTES:
                    raise MuseParseError("Muse drop exceeds 8 MiB")
                text=data.decode("utf-8-sig")
            else:
                encoded=data.encode("utf-8",errors="strict")
                if len(encoded)>MAX_FILE_BYTES:
                    raise MuseParseError("Muse drop exceeds 8 MiB")
                text=data.lstrip("\ufeff")
            text=text.replace("\r\n","\n").replace("\r","\n").strip()
            if not text:
                raise MuseParseError("Empty Muse drop")

            # Check whole-document single fence first
            whole_fence=re.fullmatch(r"(`{3,})([A-Za-z0-9_-]*)[ \t]*\n(.*?)\n[ \t]*\1",text,re.S)
            if whole_fence and format=="auto":
                lang=(whole_fence[2] or "").lower()
                inner=whole_fence[3].strip()
                if lang in {"json","csv","markdown","md"}:
                    format="markdown" if lang=="md" else lang
                    text=inner
                elif not lang:
                    text=inner

            if format=="auto":
                first=text.splitlines()[0]
                if text.startswith("{") or re.match(r"^\[\s*(?:\{|\])",text):
                    format="json"
                elif "," in first and {"title","url"} & {_key(c.strip('"')) for c in first.split(",")}:
                    format="csv"
                else:
                    # Only treat embedded ```json blocks as Muse payload if they parse cleanly AND
                    # look like Muse items (and don't throw away genuine Markdown X posts).
                    json_rows: list[dict]=[]
                    for lang,body in _extract_json_fences(text):
                        if lang=="json":
                            try:
                                parsed=json.loads(body,parse_constant=lambda _:None)
                            except json.JSONDecodeError:
                                continue
                            coerced=_coerce_json_rows(parsed)
                            if coerced:
                                json_rows.extend(coerced)
                    md_rows=_markdown(text)
                    if json_rows and not md_rows:
                        data=json_rows
                        format="_parsed"
                    elif md_rows:
                        data=md_rows
                        format="_parsed"
                    elif json_rows:
                        data=json_rows
                        format="_parsed"
                    else:
                        format="markdown"

            if format=="json":
                data=json.loads(text,parse_constant=lambda _:None)
            elif format=="csv":
                data=_csv(text)
            elif format in {"markdown","md","txt","text"}:
                data=_markdown(text)
            elif format!="_parsed":
                raise MuseParseError("Unsupported Muse format")
        else:
            _validate_value(data)
            try:
                raw_bytes=json.dumps(data,ensure_ascii=False,allow_nan=False).encode("utf-8",errors="strict")
            except (TypeError,ValueError,UnicodeEncodeError) as exc:
                raise MuseParseError("Invalid JSON payload values") from exc
            if len(raw_bytes)>MAX_FILE_BYTES:
                raise MuseParseError("Muse drop exceeds 8 MiB")

        _validate_value(data)
        if isinstance(data,dict):
            data=data.get("items",[data])
        if not isinstance(data,list) or not data:
            raise MuseParseError("No items found. Use JSON, a CSV header or Markdown with X post links.")
        if len(data)>MAX_INGEST_ITEMS:
            raise MuseParseError(f"Maximum {MAX_INGEST_ITEMS} items per drop")
        items=[]
        for index,row in enumerate(data,1):
            try:
                items.append(_item(row))
            except MuseParseError as exc:
                raise MuseParseError(f"Item {index}: {exc}") from exc
        return items
    except UnicodeEncodeError as exc:
        raise MuseParseError("Text contains invalid Unicode surrogate characters") from exc
    except UnicodeDecodeError as exc:
        raise MuseParseError("File must be UTF-8 or UTF-8-BOM") from exc
    except json.JSONDecodeError as exc:
        raise MuseParseError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
    except csv.Error as exc:
        raise MuseParseError(f"Invalid CSV: {exc}") from exc
