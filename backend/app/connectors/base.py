from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.config import USER_AGENT, Settings
from app.models import Item, Source


@dataclass
class ConnectorResult:
    items: list[Item]
    mode_used: str
    status: Literal["ok","degraded","error","waiting_ingest"] = "ok"
    error: str | None = None
    duration_ms: int = 0
    diagnostics: dict = field(default_factory=dict)

    def report(self, source: Source) -> dict:
        return {"source_id":source.id,"name":source.name,"platform":source.platform,
                "status":self.status,"mode_used":self.mode_used,"error":self.error,
                "duration_ms":self.duration_ms,"item_count":len(self.items),**self.diagnostics}


class ConnectorError(Exception):
    """An explicitly safe, human-readable connector error."""


def reason(exc: Exception) -> str:
    if isinstance(exc, ConnectorError):
        return str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc,httpx.TimeoutException):
        return "Network timeout"
    if isinstance(exc,httpx.HTTPError):
        return f"Network error ({type(exc).__name__})"
    return f"Invalid upstream response ({type(exc).__name__})"


def http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"User-Agent":USER_AGENT},timeout=httpx.Timeout(15,connect=8),
                             follow_redirects=True,max_redirects=5,
                             limits=httpx.Limits(max_connections=10,max_keepalive_connections=8))


class BaseConnector(ABC):
    mode = "default"

    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client,self.settings = client,settings

    async def request(self,url: str, *, method: str="GET", retries: int=1,
                      retry_rate_limit: bool=False, **kwargs: Any) -> httpx.Response:
        for attempt in range(retries+1):
            wait = .5*2**attempt
            try:
                response = await self.client.request(method,url,**kwargs)
                response.raise_for_status()
                return response
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code==429 and retry_rate_limit:
                    after=exc.response.headers.get("Retry-After")
                    if after and (not after.isdigit() or int(after)>3):
                        raise
                    wait=max(wait,float(after or 1))
                elif exc.response.status_code not in {500,502,503,504}:
                    raise
                if attempt==retries:
                    raise
            except httpx.TransportError:
                if attempt==retries:
                    raise
            await asyncio.sleep(wait)
        raise ConnectorError("Request failed")

    async def fetch(self,source: Source) -> ConnectorResult:
        started=time.perf_counter()
        try:
            result=await self.collect(source)
        except Exception as exc:
            result=ConnectorResult([],self.mode,"error",reason(exc))
        result.duration_ms=round((time.perf_counter()-started)*1000)
        if result.error:
            result.error=self.settings.redact(result.error)
        return result

    async def health_check(self,source: Source) -> ConnectorResult:
        return await self.fetch(source)

    @abstractmethod
    async def collect(self,source: Source) -> ConnectorResult:
        pass
