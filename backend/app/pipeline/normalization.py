import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING = {"ref", "fbclid", "gclid", "msclkid", "s", "t", "si", "ref_src", "ref_url",
            "mc_cid", "mc_eid", "feature"}
HOST_ALIASES = {"twitter.com":"x.com","mobile.twitter.com":"x.com","mobile.x.com":"x.com",
                "m.youtube.com":"youtube.com","music.youtube.com":"youtube.com"}


def canonicalize_url(url: str | None) -> str:
    if not url:
        return ""
    value = url.strip().strip("<>")
    if value.startswith("//"):
        value = "https:" + value
    if re.match(r"^(?:www\.|x\.com/|twitter\.com/|youtu\.be/|youtube\.com/|github\.com/)",value,re.I):
        value = "https://" + value
    try:
        parts = urlsplit(value)
        if (parts.scheme not in {"http","https"} or not parts.hostname or parts.username is not None
                or "\\" in value or any(c.isspace() or ord(c)<32 for c in value)):
            return ""
        host = parts.hostname.lower().rstrip(".").removeprefix("www.")
        host = HOST_ALIASES.get(host,host)
        if ":" in host:
            host = f"[{host}]"
        port = parts.port
        if port and (parts.scheme,port) not in {("https",443),("http",80)}:
            host += f":{port}"
    except ValueError:
        return ""
    path = parts.path.rstrip("/")
    query = [(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True)
             if k.lower() not in TRACKING and not k.lower().startswith("utm_")]
    if host in {"youtube.com","youtu.be"}:
        video = dict(query).get("v","")
        if host=="youtu.be":
            video = path.lstrip("/").split("/")[0]
        elif match := re.match(r"^/(?:shorts|live|embed)/([\w-]+)",path):
            video = match[1]
        if video:
            host,path,query = "youtube.com","/watch",[("v",video)]
    if host == "x.com" and (match:=re.match(r"^/([\w]+|i/web)/status/(\d+)",path)):
        path,query = f"/{match[1].lower()}/status/{match[2]}",[]
    if host=="github.com":
        segments = path.split("/")
        path = "/".join(p.lower() if i<3 else p for i,p in enumerate(segments))
    return urlunsplit(("https",host,path,urlencode(sorted(query)),""))


def dedup_key(platform: str, canonical_url: str, external_id: str, title: str) -> str:
    if canonical_url:
        return f"{platform}:url:{canonical_url}"
    if external_id:
        return f"{platform}:id:{external_id}"
    normalized = " ".join(title.casefold().split())
    return f"{platform}:title:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
