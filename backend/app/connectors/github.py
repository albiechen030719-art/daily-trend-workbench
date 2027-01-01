import asyncio
import re
from datetime import timedelta
from urllib.parse import quote

from bs4 import BeautifulSoup

from app.common import count, today
from app.connectors.base import BaseConnector, ConnectorError, ConnectorResult, reason
from app.models import Item, Source


def parse_trending(data: str|bytes) -> list[Item]:
    soup=BeautifulSoup(data,"lxml")
    items=[]
    for row in soup.select("article.Box-row"):
        anchor=row.select_one("h2 a[href],h1 a[href]")
        if anchor is None:
            continue
        full=anchor["href"].strip("/")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+",full):
            continue
        description=row.select_one("p")
        language=row.select_one('[itemprop="programmingLanguage"]')
        stars=row.select_one('a[href$="/stargazers"]')
        forks=row.select_one('a[href$="/forks"]')
        daily=re.search(r"([\d,.]+[kKmM]?)\s+stars? today",row.get_text(" ",strip=True),re.I)
        snippet=description.get_text(" ",strip=True) if description else ""
        lang=language.get_text(strip=True) if language else ""
        metrics={"stars":count(stars.get_text(strip=True)) if stars else 0,
                 "stars_today":count(daily[1]) if daily else 0}
        if forks:
            metrics["forks"]=count(forks.get_text(strip=True))
        items.append(Item(title=full,url=f"https://github.com/{full}",author=full.split("/")[0],
                          external_id=full,summary=snippet,content_snippet=snippet,
                          metrics=metrics,tags=[lang] if lang else [],
                          raw_payload={"full_name":full,"language":lang,"description":snippet,**metrics}))
    return items


class GitHubConnector(BaseConnector):
    mode="trending"

    async def collect(self,source: Source) -> ConnectorResult:
        lang=source.config.get("language","").lower()
        if lang=="all":
            lang=""
        path="/"+quote(lang,safe="") if lang else ""
        try:
            response=await self.request(f"https://github.com/trending{path}?since=daily")
            items=await asyncio.to_thread(parse_trending,response.text)
            if not items:
                raise ConnectorError("GitHub Trending markup returned no repositories")
            return ConnectorResult(items[:source.limit],self.mode,diagnostics={"http_status":response.status_code})
        except Exception as exc:
            cause=f"Trending: {reason(exc)}"
        try:
            query=f"created:>={today()-timedelta(days=7)} stars:>5"
            if lang:
                query+=f" language:{lang}"
            headers={"Accept":"application/vnd.github+json"}
            if self.settings.github_token:
                headers["Authorization"]="Bearer "+self.settings.github_token
            response=await self.request("https://api.github.com/search/repositories",headers=headers,
                              params={"q":query,"sort":"stars","order":"desc","per_page":source.limit})
            items=[]
            for repo in response.json()["items"]:
                full=repo["full_name"]
                description=repo.get("description") or ""
                items.append(Item(title=full,url=repo.get("html_url") or f"https://github.com/{full}",
                        external_id=full,author=full.split("/")[0],summary=description,
                        content_snippet=description,published_at=repo.get("created_at"),
                        tags=[repo["language"]] if repo.get("language") else [],
                        metrics={"stars":count(repo.get("stargazers_count")),"forks":count(repo.get("forks_count"))},
                        raw_payload={k:repo.get(k) for k in ("full_name","html_url","language","description")}))
            if not items:
                raise ConnectorError("No repositories matched")
            return ConnectorResult(items,"search_fallback","degraded",cause)
        except Exception as exc:
            return ConnectorResult([],"search_fallback","error",f"{cause}; Search: {reason(exc)}")
