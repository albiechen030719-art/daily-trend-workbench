"""Deterministic local classification. Only feed content and supplied tags are inputs."""

import json
import re
import sqlite3
from collections.abc import Iterable

from app.common import dumps
from app.models import CATEGORIES, Category
from app.pipeline.vocabulary import CLAUDE_FAMILY, aligned_terms, normalize_text, word

_AI = re.compile(
    word(
        r"ai|gen[- ]?ai|agi|artificial intelligence|machine[- ]?learning|deep[- ]learning|"
        r"neural networks?|generative (?:ui|models?)|chatbots?|deepmind|transformers?|"
        r"fine[- ]?tun(?:e|ing)|embeddings?|text[- ]to[- ](?:image|video)|"
        r"(?:reasoning|multimodal|generative|open|frontier|foundation|base|vision)[- ]models?|"
        r"models?[- ](?:training|weights|serving|inference|routing|demos?|evals?|context|fine-tuning)"
    )
    + r"|人工智能|机器学习|深度学习|神经网络|生成式|多模态|模型(?:训练|微调|权重|评测|部署)|文生(?:图|视频)"
)
_AGENT = re.compile(word(r"agents?"))
_OTHER_AGENT = re.compile(
    word(r"(?:user|ssh|travel|real[- ]estate|insurance|secret|federal|sales)[- ]agents?")
)
_TECH = re.compile(
    word(
        r"systems?|software|dev(?:ops|tools?)?|apis?|sdks?|cli|tui|ide|linux|kernel|ubuntu|"
        r"compilers?|databases?|sql(?:ite)?|postgres(?:ql)?|servers?|cloud|networks?|"
        r"containers?|kubernetes|docker|hardware|processors?|chips?|cpus?|semiconductors?|"
        r"rust|python|golang|typescript|javascript|java|git|webgl|infrastructure"
    )
    + r"|系统|软件开发|开发工具|数据库|操作系统|内核|服务器|编译器|芯片|硬件|网络|处理器|基础设施"
)
_REPO = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w.-]+/[\w.-]+", re.I)
_GITHUB = re.compile(word("github"))
_REPO_TEXT = re.compile(
    word(r"github[- ](?:repo(?:s|sitories|sitory)?|releases?)") + r"|github\s*(?:项目|仓库)"
)
_PAPER_URL = re.compile(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/", re.I)
_URL = re.compile(r"https?://\S+", re.I)
_PROMOTION = re.compile(
    r"https?://|newsletter|sponsor|socials?:|my links|sharing the latest news|^#|订阅|赞助", re.I
)
_AI_TERMS = {
    "concept_llm",
    "concept_ai_agent",
    "concept_local_ai",
    "concept_inference",
    "concept_diffusion",
    "claude_code",
    "claude",
    "anthropic",
    "gpt",
    "openai",
    "gemini",
    "deepseek",
    "qwen",
    "llama",
    "codex",
    "grok",
    "huggingface",
    "mcp",
    "rag",
    "t3code",
    "copilot",
}
_PRODUCTIVITY = {"concept_workflow", "concept_mac", "obsidian", "raycast", "zotero"}
_TECH_TERMS = {
    "concept_coding",
    "concept_gpu",
    "concept_security",
    "concept_selfhosted",
    "cloudflare",
}
# Ordered by display priority. Source and summary tags are never subject to this limit.
_BADGES = (
    ("LocalAI", "concept_local_ai"),
    ("Agent", "concept_ai_agent"),
    ("LLM", "concept_llm"),
    ("Claude", "claude"),
    ("OpenAI", "openai"),
    ("GPT", "gpt"),
    ("Gemini", "gemini"),
    ("DeepSeek", "deepseek"),
    ("Qwen", "qwen"),
    ("Llama", "llama"),
    ("Grok", "grok"),
    ("Codex", "codex"),
    ("HuggingFace", "huggingface"),
    ("MCP", "mcp"),
    ("RAG", "rag"),
    ("Diffusion", "concept_diffusion"),
    ("Coding", "concept_coding"),
    ("SelfHosted", "concept_selfhosted"),
    ("Mac", "concept_mac"),
    ("GitHub", "github"),
    ("Paper", "concept_paper"),
    ("Obsidian", "obsidian"),
    ("Raycast", "raycast"),
    ("Zotero", "zotero"),
    ("GPU", "concept_gpu"),
    ("Security", "concept_security"),
    ("Inference", "concept_inference"),
    ("Prompt", "concept_prompt"),
    ("Workflow", "concept_workflow"),
    ("OpenSource", "concept_opensource"),
    ("AI", "ai"),
)


def classify_item(
    title: str,
    source_category: Category,
    *,
    platform: str = "",
    title_zh: str = "",
    summary: str = "",
    content_snippet: str = "",
    tags: Iterable[str] = (),
    canonical_url: str = "",
    external_url: str = "",
) -> tuple[list[str], list[str]]:
    """Return the primary category first, followed by any additional topics and up to 8 badges."""
    # Links can identify the kind of resource, but a path or tracking parameter
    # is not evidence that the post itself mentions a model.
    links = (canonical_url, external_url)
    if platform == "youtube":
        # Video descriptions often start with a sponsor and end with the same
        # channel boilerplate on every video. Keep the first editorial paragraph.
        paragraphs = re.split(r"\n\s*\n", content_snippet[:1500].strip())
        content_snippet = next((p for p in paragraphs if p and not _PROMOTION.search(p)), "")
    parts = dict.fromkeys([title, title_zh, summary[:1000], content_snippet[:1000], *tags])
    text = normalize_text("\n".join(_URL.sub("", part) for part in parts if part))
    terms = aligned_terms(text)
    topics = {source_category}
    if _AGENT.search(_OTHER_AGENT.sub("", text)):
        terms.add("concept_ai_agent")
    if terms & {"claude_code", "codex", "t3code", "copilot"}:
        terms.add("concept_coding")
    if "cursor" in terms and ("concept_coding" in terms or "cursor ide" in text):
        terms.add("ai")
    if "gpt" in terms:
        terms.add("openai")
    if "concept_local_ai" in terms and ("llm" in text or "大模型" in text):
        terms.add("concept_llm")
    # Avoid treating a haiku, a sonnet or an audio codec as a model on its own.
    if terms & CLAUDE_FAMILY and (
        terms & _AI_TERMS
        or _AI.search(text)
        or re.search(word(r"(?:opus|sonnet|haiku)[- ]?\d+(?:\.\d+)?"), text)
    ):
        terms.add("claude")
    if terms & _AI_TERMS or "ai" in terms or _AI.search(text):
        topics.add("ai")
        terms.add("ai")
    if platform == "github" or any(_REPO.match(url) for url in links) or _REPO_TEXT.search(text):
        topics.add("opensource")
        terms.add("github")
    elif _GITHUB.search(text):
        terms.add("github")
    if "concept_opensource" in terms:
        topics.add("opensource")
    if terms & _PRODUCTIVITY:
        topics.add("productivity")
    if terms & _TECH_TERMS or _TECH.search(text):
        topics.add("tech")
    if any(_PAPER_URL.match(url) for url in links):
        terms.add("concept_paper")
    ordered_topics = [
        source_category,
        *(c for c in CATEGORIES if c != source_category and c in topics),
    ]
    badges = [label for label, key in _BADGES if key in terms]
    return ordered_topics, badges[:8]


CLASSIFICATION_COLUMNS = """id,category,platform,title,title_zh,summary,content_snippet,
                          canonical_url,external_url,tags_json,auto_tags_json,topics_json"""


def supplied_tags(row: sqlite3.Row | dict) -> list[str]:
    """Return source and AI tags, including all unmarked pre-migration tags."""
    old_auto = set(json.loads(row["auto_tags_json"]))
    return [tag for tag in json.loads(row["tags_json"]) if tag not in old_auto]


def classification_fields(row: sqlite3.Row | dict, new_tags: Iterable[str] = ()) -> dict[str, str]:
    """Only exclusively generated badges belong to auto_tags_json.

    Strip those *before* accepting new source/AI tags. If a source adopts an
    existing badge it becomes durable, even if a future rule stops emitting it.
    Never feed the classifier its own previous output.
    """
    supplied = list(dict.fromkeys([*supplied_tags(row), *new_tags]))
    topics, badges = classify_item(
        title=row["title"],
        source_category=row["category"],
        platform=row["platform"],
        title_zh=row["title_zh"],
        summary=row["summary"],
        content_snippet=row["content_snippet"],
        canonical_url=row["canonical_url"],
        external_url=row["external_url"],
        tags=supplied,
    )
    present = {tag.strip().casefold() for tag in supplied}
    additions = [tag for tag in badges if tag.casefold() not in present]
    return {
        "topics_json": dumps(topics),
        "tags_json": dumps([*supplied, *additions]),
        "auto_tags_json": dumps(additions),
    }


def reindex_items(db: sqlite3.Connection, *, missing_only: bool = False) -> int:
    """Refresh derived fields in the caller's transaction. Avoid redundant FTS updates."""
    where = (
        "WHERE topics_json='[]' OR topics_json IS NULL OR topics_json=''" if missing_only else ""
    )
    cursor = db.execute(f"SELECT {CLASSIFICATION_COLUMNS} FROM trend_items {where} ORDER BY id")
    count = 0
    while rows := cursor.fetchmany(256):
        updates = []
        for row in rows:
            fields = classification_fields(row)
            if any(row[key] != value for key, value in fields.items()):
                updates.append({"id": row["id"], **fields})
        db.executemany(
            """UPDATE trend_items SET topics_json=:topics_json, tags_json=:tags_json,
                          auto_tags_json=:auto_tags_json WHERE id=:id""",
            updates,
        )
        count += len(rows)
    return count
