from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.connectors.github import GitHubConnector
from app.connectors.hackernews import HackerNewsConnector
from app.connectors.reddit import RedditConnector
from app.connectors.rss import RSSConnector
from app.connectors.x_muse import XMuseConnector
from app.connectors.youtube import YouTubeConnector
from app.models import Source

YOUTUBE_ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
  <title>Fireship</title>
  <yt:channelId>UCsBjURrPoezykLs9EqgamOA</yt:channelId>
  <entry>
    <id>yt:video:abc123def45</id>
    <yt:videoId>abc123def45</yt:videoId>
    <title>AI Agents in 100 Seconds</title>
    <author><name>Fireship</name></author>
    <published>2026-12-27T04:00:00+00:00</published>
    <media:group>
      <media:description>Fast rundown of agent loops.</media:description>
      <media:community>
        <media:starRating count="12000" average="4.95" min="1" max="5"/>
        <media:statistics views="250000"/>
      </media:community>
    </media:group>
  </entry>
</feed>
"""

REDDIT_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>LocalLLaMA</title>
  <entry>
    <id>t3_abc123</id>
    <title>New 8B local model beats 70B on coding</title>
    <link href="https://www.reddit.com/r/LocalLLaMA/comments/abc123/new_model/"/>
    <author><name>/u/tester</name></author>
    <updated>2026-12-27T05:00:00+00:00</updated>
    <content type="html">&lt;p&gt;Benchmarks look great.&lt;/p&gt;</content>
  </entry>
</feed>
"""

GITHUB_HTML = """
<html><body>
<article class="Box-row">
  <h2><a href="/coolorg/awesome-agent">coolorg / awesome-agent</a></h2>
  <p>Zero-config daily research agent.</p>
  <span itemprop="programmingLanguage">Python</span>
  <a href="/coolorg/awesome-agent/stargazers">4,210</a>
  <a href="/coolorg/awesome-agent/forks">312</a>
  <span>512 stars today</span>
</article>
</body></html>
"""


@pytest.mark.asyncio
async def test_reddit_json_and_rss_fallback(settings: Settings):
    source = Source(
        id="reddit-localllama",
        name="r/LocalLLaMA",
        platform="reddit",
        category="ai",
        config={"subreddit": "LocalLLaMA"},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".json"):
            return httpx.Response(403, request=request)
        if request.url.path.endswith(".rss"):
            return httpx.Response(200, content=REDDIT_RSS, request=request)
        return httpx.Response(404, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        connector = RedditConnector(client, settings)
        result = await connector.fetch(source)
        assert result.status == "degraded"
        assert result.mode_used == "rss_fallback"
        assert len(result.items) == 1
        assert "8B local model" in result.items[0].title


@pytest.mark.asyncio
async def test_youtube_atom_connector(settings: Settings):
    source = Source(
        id="yt-fireship",
        name="Fireship",
        platform="youtube",
        category="tech",
        config={"channel_id": "UCsBjURrPoezykLs9EqgamOA"},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=YOUTUBE_ATOM, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        connector = YouTubeConnector(client, settings)
        result = await connector.fetch(source)
        assert result.status == "ok"
        assert result.mode_used == "atom"
        assert len(result.items) == 1
        assert result.items[0].metrics["views"] == 250000
        assert result.items[0].url == "https://www.youtube.com/watch?v=abc123def45"


@pytest.mark.asyncio
async def test_hackernews_algolia_and_firebase_fallback(settings: Settings):
    source = Source(
        id="hn-front-page",
        name="HN",
        platform="hackernews",
        category="tech",
        config={"feed": "front_page", "limit": 2},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "algolia.com" in str(request.url):
            return httpx.Response(503, request=request)
        if request.url.path.endswith("topstories.json"):
            return httpx.Response(200, json=[101, 102], request=request)
        if request.url.path.endswith("101.json"):
            return httpx.Response(
                200,
                json={"id": 101, "title": "SQLite FTS5 Tricks", "by": "alice", "score": 320, "descendants": 88, "time": 1798350000},
                request=request,
            )
        return httpx.Response(200, json={"id": 102, "deleted": True}, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        connector = HackerNewsConnector(client, settings)
        result = await connector.fetch(source)
        assert result.status == "degraded"
        assert result.mode_used == "firebase_fallback"
        assert len(result.items) == 1
        assert result.items[0].metrics["points"] == 320


@pytest.mark.asyncio
async def test_github_trending_and_fallback(settings: Settings):
    source = Source(
        id="github-all",
        name="GitHub",
        platform="github",
        category="opensource",
        config={"language": ""},
    )

    def trending_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=GITHUB_HTML, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(trending_handler)) as client:
        result = await GitHubConnector(client, settings).fetch(source)
        assert result.status == "ok"
        assert result.mode_used == "trending"
        assert result.items[0].title == "coolorg/awesome-agent"
        assert result.items[0].metrics["stars_today"] == 512

    def fallback_handler(request: httpx.Request) -> httpx.Response:
        if "github.com/trending" in str(request.url):
            return httpx.Response(500, request=request)
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "full_name": "demo/new-tool",
                        "html_url": "https://github.com/demo/new-tool",
                        "description": "Fast CLI",
                        "language": "Rust",
                        "stargazers_count": 900,
                        "forks_count": 40,
                        "created_at": "2026-12-26T00:00:00Z",
                    }
                ]
            },
            request=request,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(fallback_handler)) as client:
        result = await GitHubConnector(client, settings).fetch(source)
        assert result.status == "degraded"
        assert result.mode_used == "search_fallback"
        assert result.items[0].title == "demo/new-tool"


@pytest.mark.asyncio
async def test_rss_and_xmuse_connectors(settings: Settings):
    rss_src = Source(
        id="rss-hf",
        name="HF",
        platform="rss",
        category="ai",
        config={"url": "https://huggingface.co/blog/feed.xml"},
    )
    x_src = Source(id="x-muse-feed", name="X · Muse", platform="x", category="ai", config={})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=REDDIT_RSS, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rss_res = await RSSConnector(client, settings).fetch(rss_src)
        assert rss_res.status == "ok"
        assert len(rss_res.items) == 1

        x_res = await XMuseConnector(client, settings).fetch(x_src)
        assert x_res.status == "waiting_ingest"
        assert x_res.items == []
