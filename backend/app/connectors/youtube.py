from __future__ import annotations

import asyncio
import html
import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

import httpx
from bs4 import BeautifulSoup
from youtube_transcript_api import YouTubeTranscriptApi

from app.common import count
from app.connectors.base import BaseConnector, ConnectorError, ConnectorResult, http_client, reason
from app.connectors.rss import entry_date, parse_feed
from app.models import CHANNEL_ID, Item, Source
from app.pipeline.normalization import canonicalize_url

ATOM_URL="https://www.youtube.com/feeds/videos.xml"
API_URL="https://www.googleapis.com/youtube/v3"


def parse_youtube(data: bytes,limit: int,channel_id: str) -> tuple[list[Item],dict]:
    feed=parse_feed(data,atom=True)
    own=feed.feed.get("yt_channelid","")
    if own and own not in {channel_id,channel_id[2:]}:
        raise ConnectorError("Atom channel identity mismatch")
    items=[]
    for entry in feed.entries[:limit]:
        video=entry.get("yt_videoid") or entry.get("id","").removeprefix("yt:video:")
        if not video or not entry.get("title"):
            continue
        metrics={}
        for field,sub,key in (("media_statistics","views","views"),("media_starrating","count","likes")):
            if sub in entry.get(field,{}):
                metrics[key]=count(entry[field][sub])
        items.append(Item(title=entry["title"],external_id=video,
                     url=f"https://www.youtube.com/watch?v={video}",
                     author=entry.get("author",feed.feed.get("title","")),published_at=entry_date(entry),
                     content_snippet=entry.get("summary","")[:4000],metrics=metrics,
                     raw_payload={"video_id":video,"channel_id":channel_id,"title":entry["title"]}))
    if not items:
        raise ConnectorError("No videos in the Atom feed")
    return items,{"channel_id":channel_id,"feed_title":feed.feed.get("title",""),
                  "format":feed.version,"valid_xml":True}


def _channel_from_page(text: str) -> str:
    # A channel page often contains other creators' channelId fields first.
    soup=BeautifulSoup(text,"lxml")
    for selector,attr in (('link[rel="canonical"]',"href"),('link[type="application/rss+xml"]',"href"),
                          ('meta[itemprop="channelId"]',"content"),('meta[property="og:url"]',"content")):
        tag=soup.select_one(selector)
        if tag and (match:=re.search(CHANNEL_ID,tag.get(attr,""))):
            return match[0]
    if match:=re.search(r'"externalId"\s*:\s*"('+CHANNEL_ID+')"',text):
        return match[1]
    raise ConnectorError("Could not find the owner channel ID")


async def resolve_youtube_channel(url_or_handle: str,client: httpx.AsyncClient|None=None) -> dict[str,str]:
    if client is None:
        async with http_client() as own:
            return await resolve_youtube_channel(url_or_handle,own)
    value=url_or_handle.strip()
    if re.fullmatch(CHANNEL_ID,value):
        channel=value
    else:
        if value.startswith("@"):
            value="https://www.youtube.com/"+value
        elif value.startswith(("youtube.com/","www.youtube.com/","m.youtube.com/")):
            value="https://"+value
        parts=urlsplit(value)
        if parts.hostname not in {"youtube.com","www.youtube.com","m.youtube.com"}:
            raise ConnectorError("Expected a YouTube channel URL, channel ID or @handle")
        path=unquote(parts.path).strip("/")
        if m:=re.fullmatch(r"channel/("+CHANNEL_ID+r")(?:/.*)?",path):
            channel=m[1]
        elif m:=re.fullmatch(r"((?:@|c/|user/)[\w.·-]+)(?:/.*)?",path):
            page=await client.get("https://www.youtube.com/"+quote(m[1],safe="/@"))
            page.raise_for_status()
            channel=await asyncio.to_thread(_channel_from_page,page.text)
        else:
            raise ConnectorError("Invalid YouTube channel path")
    response=await client.get(ATOM_URL,params={"channel_id":channel})
    response.raise_for_status()
    _,info=await asyncio.to_thread(parse_youtube,response.content,1,channel)
    return {"channel_id":channel,"name":info["feed_title"]}


class YouTubeConnector(BaseConnector):
    mode="atom"

    async def _api(self,endpoint: str,**params) -> list:
        if not self.settings.youtube_api_key:
            raise ConnectorError("Keyword search requires YOUTUBE_API_KEY")
        response=await self.request(f"{API_URL}/{endpoint}",params=params,
                        headers={"X-Goog-Api-Key":self.settings.youtube_api_key},follow_redirects=False)
        return response.json()["items"]

    async def collect(self,source: Source) -> ConnectorResult:
        info={}
        if query:=source.config.get("query"):
            mode="search"
            try:
                hits=await self._api("search",part="snippet",type="video",q=query,
                                     order="date",maxResults=source.limit)
                items=[]
                for hit in hits:
                    video=hit["id"]["videoId"]
                    snippet=hit["snippet"]
                    items.append(Item(title=html.unescape(snippet["title"]),
                                url=f"https://www.youtube.com/watch?v={video}",external_id=video,
                                published_at=snippet.get("publishedAt"),author=snippet.get("channelTitle",""),
                                content_snippet=snippet.get("description",""),raw_payload=hit))
            except Exception as exc:
                return ConnectorResult([],mode,"error",reason(exc))
        else:
            mode=self.mode
            channel=source.config["channel_id"]
            response=await self.request(ATOM_URL,params={"channel_id":channel})
            items,info=await asyncio.to_thread(parse_youtube,response.content,source.limit,channel)
            info["http_status"]=response.status_code
        if self.settings.youtube_api_key and items:
            try:
                results=await self._api("videos",part="statistics",id=",".join(i.external_id for i in items))
                stats={row["id"]:row.get("statistics",{}) for row in results}
                for item in items:
                    data=stats.get(item.external_id,{})
                    for key,name in (("viewCount","views"),("likeCount","likes"),("commentCount","comments")):
                        if key in data:
                            item.metrics[name]=count(data[key])
                mode+="+statistics"
            except Exception as exc:
                return ConnectorResult(items,mode,"degraded",f"Statistics: {reason(exc)}",diagnostics=info)
        return ConnectorResult(items,mode,diagnostics=info)


def fetch_transcript(url: str) -> str:
    """Blocking library call. API invokes this in a worker thread and caches successful text."""
    parts=urlsplit(canonicalize_url(url))
    video=parse_qs(parts.query).get("v",[""])[0]
    if parts.hostname!="youtube.com" or not re.fullmatch(r"[\w-]{11}",video):
        raise ConnectorError("Invalid YouTube video URL")
    api=YouTubeTranscriptApi()
    try:
        transcript=api.fetch(video,languages=["zh-Hans","zh-CN","zh","zh-Hant","en","en-US"])
    except Exception as exc:
        raise ConnectorError(f"Transcript unavailable ({type(exc).__name__})") from exc
    text="\n".join(snippet.text for snippet in transcript if snippet.text.strip())
    if not text:
        raise ConnectorError("Empty transcript")
    return text
