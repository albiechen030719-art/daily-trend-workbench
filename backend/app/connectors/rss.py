import asyncio
import calendar
import html
import re
from datetime import UTC, datetime
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

from app.common import parse_date
from app.connectors.base import BaseConnector, ConnectorError, ConnectorResult
from app.models import Item, Source
from app.pipeline.normalization import canonicalize_url


def clean_html(value: str) -> str:
    text=html.unescape(value or "")
    if re.search(r"</?[a-zA-Z][^>]*>",text):
        soup=BeautifulSoup(text,"lxml")
        for tag in soup.select("script,style,noscript,template"):
            tag.decompose()
        text=soup.get_text(" ",strip=True)
    return " ".join(text.split())


def parse_feed(data: bytes, *, atom: bool=False):
    if len(data)>12*1024*1024:
        raise ConnectorError("Feed exceeds 12 MiB")
    feed=feedparser.parse(data)
    version=feed.get("version","")
    if not version.startswith(("atom",) if atom else ("atom","rss","rdf")):
        raise ConnectorError("Invalid Atom/RSS document")
    if not feed.entries:
        raise ConnectorError("Feed returned no entries")
    if atom and feed.bozo:
        raise ConnectorError("Malformed Atom XML")
    return feed


def entry_date(entry: dict) -> datetime | None:
    for name in ("published","updated","created"):
        parsed=entry.get(f"{name}_parsed")
        if parsed:
            try:
                return datetime.fromtimestamp(calendar.timegm(parsed),UTC)
            except (OverflowError,ValueError,OSError):
                pass
        if dt:=parse_date(entry.get(name)):
            return dt
    return None


def read_rss(data: bytes,base_url: str,limit: int) -> tuple[list[Item],dict]:
    feed=parse_feed(data)
    items=[]
    for entry in feed.entries[:limit]:
        url=urljoin(base_url,entry["link"]) if entry.get("link") else ""
        title=clean_html(entry.get("title",""))
        if not title or (url and not canonicalize_url(url)):
            continue
        summary=entry.get("summary") or (entry.get("content") or [{}])[0].get("value","")
        snippet=clean_html(summary)[:3000]
        tags=[t["term"] for t in entry.get("tags",[]) if t.get("term")]
        items.append(Item(title=title,url=url,author=entry.get("author",""),
                          external_id=entry.get("id",""),content_snippet=snippet,
                          summary=snippet[:400],published_at=entry_date(entry),tags=tags[:15],
                          raw_payload={"id":entry.get("id"),"link":url,"title":title,
                                       "published":entry.get("published")}))
    if not items:
        raise ConnectorError("No usable feed entries")
    return items,{"feed_title":feed.feed.get("title",""),"format":feed.version,
                  "valid_xml":not bool(feed.bozo)}


class RSSConnector(BaseConnector):
    mode="rss"

    async def collect(self,source: Source) -> ConnectorResult:
        response=await self.request(source.config["url"])
        items,info=await asyncio.to_thread(read_rss,response.content,str(response.url),source.limit)
        info["http_status"]=response.status_code
        if not info["valid_xml"]:
            return ConnectorResult(items,self.mode,"degraded","Recovered malformed XML",diagnostics=info)
        return ConnectorResult(items,self.mode,diagnostics=info)
