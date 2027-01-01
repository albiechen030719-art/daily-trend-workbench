import httpx

from app.config import Settings
from app.connectors.base import BaseConnector, ConnectorResult, http_client
from app.connectors.github import GitHubConnector
from app.connectors.hackernews import HackerNewsConnector
from app.connectors.reddit import RedditConnector
from app.connectors.rss import RSSConnector
from app.connectors.x_muse import XMuseConnector
from app.connectors.youtube import YouTubeConnector

CONNECTORS={"reddit":RedditConnector,"youtube":YouTubeConnector,"github":GitHubConnector,
            "hackernews":HackerNewsConnector,"rss":RSSConnector,"x":XMuseConnector}


def registry(client: httpx.AsyncClient,settings: Settings) -> dict[str,BaseConnector]:
    return {name:cls(client,settings) for name,cls in CONNECTORS.items()}


__all__=["BaseConnector","ConnectorResult","http_client","registry"]
