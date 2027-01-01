"""Read-only OpenCLI adapters. Never forward process output or browser data on error."""

import asyncio
import json
import os
import re
from datetime import timedelta
from urllib.parse import urljoin

from app.common import count, now_utc, parse_date
from app.connectors.base import BaseConnector, ConnectorError, ConnectorResult
from app.connectors.rss import clean_html
from app.models import Item, Source
from app.pipeline.normalization import canonicalize_url

_ALLOWED = {
    ("twitter", "search"),
    ("twitter", "tweets"),
    ("reddit", "subreddit"),
    ("xiaohongshu", "search"),
    ("xiaohongshu", "user"),
    ("douyin", "search"),
    ("douyin", "detail"),
}


class SearchTimelineError(ConnectorError):
    """Only a broken search result format permits switching to account timelines."""


def _failure(raw: bytes) -> ConnectorError:
    msg = raw.decode(errors="ignore").lower()
    if any(s in msg for s in ("extension", "browser bridge", "daemon", "profile")):
        return ConnectorError("请打开 Chrome 并连接 OpenCLI 扩展，用 opencli doctor 检查连接和配置")
    if any(s in msg for s in ("429", "captcha", "rate limit", "验证", "限流")):
        return ConnectorError("平台限流或要求验证，已停止本次采集。请稍后在 Chrome 中查看")
    if any(s in msg for s in ("login", "log in", "auth", "cookie", "登录", "401", "403")):
        return ConnectorError("请在已连接 OpenCLI 的 Chrome 中登录目标平台并检查访问权限")
    if "searchtimeline returned an incomplete or unrecognized timeline" in msg:
        return SearchTimelineError(
            "X 搜索返回格式异常，可在搜索词中加入单独的 from:账号 作为备用来源"
        )
    return ConnectorError("OpenCLI 读取失败，请检查 opencli doctor 和平台登录状态")


async def read_rows(site: str, action: str, value: str, *options: str) -> list[dict]:
    if (
        (site, action) not in _ALLOWED
        or not value.strip()
        or value.lstrip().startswith("-")
        or "\0" in value
    ):
        raise ConnectorError("无效的 OpenCLI 查询，请以关键词开头")
    # Only pass the environment needed by Node and the local bridge.
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "TMPDIR", "USER", "SYSTEMROOT", "LOCALAPPDATA"}
    }
    env["OPENCLI_BROWSER_CONNECT_TIMEOUT"] = "8"
    env["PATH"] = os.pathsep.join(
        [env.get("PATH", os.defpath), "/opt/homebrew/bin", "/usr/local/bin"]
    )
    try:
        proc = await asyncio.create_subprocess_exec(
            "opencli",
            site,
            action,
            value,
            *options,
            "-f",
            "json",
            "--window",
            "background",
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        raise ConnectorError("无法启动 OpenCLI，请检查 opencli --version") from exc
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=70)
    except TimeoutError as exc:
        raise ConnectorError("OpenCLI 超时，请检查 Chrome 扩展和平台登录状态") from exc
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
    if proc.returncode:
        raise _failure(err + out)
    try:
        data = json.loads(out)
    except (ValueError, UnicodeError) as exc:
        raise ConnectorError("OpenCLI 未返回有效 JSON，请检查版本") from exc
    if isinstance(data, dict):
        if data.get("ok") is False:
            raise _failure(out)
        data = data.get("data")
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ConnectorError("OpenCLI 返回结构异常，请检查版本")
    return data


class OpenCLIXConnector(BaseConnector):
    mode = "opencli"

    def __init__(self, client, settings):
        super().__init__(client, settings)
        self.lock = asyncio.Lock()

    async def collect(self, source: Source) -> ConnectorResult:
        async with self.lock:
            now = now_utc()
            cutoff = now - timedelta(hours=24)
            query = f"({source.config['query']}) since:{cutoff.date()} -filter:replies -filter:nativeretweets"
            warning = None
            try:
                rows = await read_rows(
                    "twitter", "search", query, "--product", "live", "--limit", str(source.limit)
                )
            except SearchTimelineError:
                # Only standalone OR terms qualify. Never drop filters from a constrained query.
                handles = list(
                    dict.fromkeys(
                        m[1]
                        for part in source.config["query"].split(" OR ")
                        if (m := re.fullmatch(r"from:@?([a-zA-Z0-9_]{1,15})", part.strip()))
                    )
                )[:4]
                if not handles:
                    raise
                rows = []
                checked = 0
                warning = "X 搜索格式异常，仅按账号读取"
                for name in handles:
                    try:
                        batch = await read_rows(
                            "twitter", "tweets", name, "--limit", str(min(10, source.limit))
                        )
                    except ConnectorError as exc:
                        if not checked:
                            raise
                        warning += f"，提前结束（{exc}）"
                        break
                    checked += 1
                    rows.extend(
                        r
                        for r in batch
                        if not r.get("is_retweet")
                        and str(r.get("author")).lstrip("@").lower() == name.lower()
                    )
                warning += f" · 已检查 {checked} 个账号"
                rows.sort(key=lambda r: parse_date(r.get("created_at")) or cutoff, reverse=True)
        items = []
        skipped = 0
        for row in rows:
            if len(items) >= source.limit:
                break
            uid = str(row.get("id", ""))
            author = str(row.get("author") or "").lstrip("@")
            text = row.get("text")
            date = parse_date(row.get("created_at"))
            if (
                not re.fullmatch(r"[0-9]{1,25}", uid)
                or not isinstance(text, str)
                or not text.strip()
                or not date
            ):
                skipped += 1
                continue
            if date < cutoff or date > now_utc() + timedelta(minutes=5):
                continue
            handle = author if re.fullmatch(r"[A-Za-z0-9_]{1,30}", author) else "i"
            metrics = {
                ("reposts" if k == "retweets" else k): count(row[k])
                for k in ("likes", "retweets", "replies", "views", "bookmarks")
                if row.get(k) is not None
            }
            items.append(
                Item(
                    title=text.strip()[:500],
                    content_snippet=text[:8000],
                    url=f"https://x.com/{handle}/status/{uid}",
                    external_id=uid,
                    author=f"@{handle}" if handle != "i" else "",
                    published_at=date,
                    metrics=metrics,
                    platform="x",
                )
            )
        if skipped and not items:
            raise ConnectorError("OpenCLI 未返回可用推文，请检查字段或登录状态")
        return ConnectorResult(
            items,
            "opencli_accounts" if warning else self.mode,
            "degraded" if warning else "ok",
            error=warning,
            diagnostics={"invalid_rows": skipped},
        )


class OpenCLIRedditConnector(BaseConnector):
    mode = "opencli"

    def __init__(self, client, settings):
        super().__init__(client, settings)
        self.lock = asyncio.Lock()

    async def collect(self, source: Source) -> ConnectorResult:
        sub = source.config["subreddit"]
        async with self.lock:
            rows = await read_rows(
                "reddit", "subreddit", sub, "--sort", "hot", "--limit", str(source.limit)
            )
        items: list[Item] = []
        skipped = 0
        for row in rows:
            if len(items) >= source.limit:
                break
            uid = str(row.get("id") or "").strip()
            raw_title = row.get("title")
            if not uid or not isinstance(raw_title, str) or not raw_title.strip():
                skipped += 1
                continue
            title = clean_html(raw_title).strip()[:500]
            raw_url = str(row.get("url") or "").strip()
            raw_permalink = str(row.get("permalink") or "").strip()
            if raw_permalink:
                permalink = urljoin("https://www.reddit.com", raw_permalink)
            elif raw_url.startswith("/r/"):
                permalink = urljoin("https://www.reddit.com", raw_url)
            elif raw_url.startswith(("https://www.reddit.com/", "https://reddit.com/", "https://old.reddit.com/")):
                permalink = raw_url
            else:
                permalink = f"https://www.reddit.com/r/{sub}/comments/{uid}/"

            target = str(row.get("url_overridden_by_dest") or "").strip()
            if not target and raw_url.startswith(("http://", "https://")) and canonicalize_url(raw_url) != canonicalize_url(permalink):
                target = raw_url
            if target and canonicalize_url(target) == canonicalize_url(permalink):
                target = ""

            upvotes = row.get("upvotes")
            if upvotes is None:
                upvotes = row.get("score")
            comments = row.get("comments")
            if comments is None:
                comments = row.get("num_comments")
            metrics = {
                "score": count(upvotes),
                "comments": count(comments),
            }
            if row.get("awards") is not None:
                metrics["awards"] = count(row.get("awards"))

            published = parse_date(row.get("created_utc") or row.get("created_at"))
            author = str(row.get("author") or "").strip()
            selftext = clean_html(str(row.get("selftext") or ""))[:3000]
            flair = str(row.get("link_flair_text") or "").strip()
            items.append(
                Item(
                    title=title,
                    url=permalink,
                    external_url=target,
                    external_id=uid,
                    author=author,
                    published_at=published,
                    content_snippet=selftext,
                    tags=[flair] if flair else [],
                    metrics=metrics,
                    platform="reddit",
                    raw_payload={
                        k: row.get(k)
                        for k in ("id", "subreddit", "url", "upvotes", "comments", "post_hint")
                    },
                )
            )
        if skipped and not items:
            raise ConnectorError("OpenCLI 未返回可用 Reddit 帖子，请检查 Chrome 扩展或 Reddit 访问状态")
        return ConnectorResult(
            items,
            self.mode,
            "ok",
            diagnostics={"invalid_rows": skipped},
        )
