import re

from app.ingest.muse_parser import MuseParseError, parse_muse
from app.ingest.service import InboxWatcher, IngestUnavailable, ingest_data, read_drop

__all__=["MuseParseError","parse_muse","InboxWatcher","IngestUnavailable","ingest_data","read_drop",
         "extract_muse_prompt"]


def extract_muse_prompt(doc: str) -> str:
    match = re.search(r"<!--\s*MUSE_PROMPT_START\s*-->(.*?)<!--\s*MUSE_PROMPT_END\s*-->", doc, re.S)
    return match[1].strip() if match else ""
