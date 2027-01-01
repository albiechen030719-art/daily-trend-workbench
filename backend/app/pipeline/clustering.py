"""Sparse title matching with bilingual story keys and explicit shared links."""

import math
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from app.common import dumps, stamp
from app.config import LOCAL_TZ
from app.db.queries import PLATFORM_NAMES
from app.pipeline.scoring import final_score, normalize
from app.pipeline.vocabulary import CLAUDE_FAMILY, STORY_TERMS, TERMS, aligned_terms, normalize_text

STOP = set(
    """a about an and are as at by can for from here's how i in into is it its just
launched launches launch new of on opensource open or out release releases released show source
that the their this to today using vs what why with you your ai llm llms model models tool tools
hn github video best free built build building app will now introducing announced announces
开源 发布 模型 最新 工具 推出 项目 一个 使用 今天 如何 正式 更新 大模""".split()
)
TOKEN = re.compile(r"[a-z0-9]+(?:[+.][a-z0-9]+)*|[\u3400-\u9fff]+")
GENERIC = set(
    """openai google microsoft meta anthropic apple amazon nvidia deepmind
agent agents agentic gpt chatgpt claude gemini opus sonnet haiku codex grok qwen llama deepseek
hf hugging face huggingface mcp rag local prompt prompts code coding python data research
system systems developer developers project framework server servers api apps skills
大语言 语言 智能 人工 能体 产品 系统 助手 开发 工作 效率 支持 本地 提示 示词""".split()
)
_URL = re.compile(r"https?://\S+")
_VERSION = re.compile(
    r"(?<![a-z0-9])(claude|opus|sonnet|haiku|(?:chat[- ]?)?gpt|gemini|deep[- ]?seek|"
    r"qwen|千问|llama|grok|codex|t3[- ]?code)[- ]?([vr]?\d+(?:\.\d+)*(?:[a-z](?![a-z]))?)"
)
_ENTITIES = {
    "claude": "Claude",
    "openai": "OpenAI",
    "gemini": "Gemini",
    "deepseek": "DeepSeek",
    "qwen": "Qwen",
    "llama": "Llama",
    "codex": "Codex",
    "grok": "Grok",
    "huggingface": "Hugging Face",
    "mcp": "MCP",
    "rag": "RAG",
    "cursor": "Cursor",
    "copilot": "Copilot",
    "obsidian": "Obsidian",
    "raycast": "Raycast",
    "zotero": "Zotero",
    "t3code": "T3 Code",
    "cloudflare": "Cloudflare",
}
# Keep these ordered. The first shared, specific subject is used for the Chinese summary.
_SUBJECTS = {
    "local_ai": "本地 AI",
    "riemann": "黎曼猜想",
    "distill": "模型蒸馏",
    "architecture": "架构设计",
    "reliability": "可靠性",
    "sandbox": "沙箱",
    "memory": "记忆与上下文",
    "video": "视频制作",
    "game": "游戏开发",
    "computer_use": "电脑操作",
    "code_mode": "Code Mode",
    "quantization": "模型量化",
    "fine_tuning": "模型微调",
    "gpu": "GPU",
    "benchmark": "性能评测",
    "price": "价格与成本",
    "privacy": "隐私保护",
    "security": "安全",
    "course": "课程",
    "prompt": "提示词",
}
_AGENT_SUBJECTS = {"architecture", "reliability", "sandbox", "memory", "computer_use", "price"}
_MODEL_FAMILIES = {"claude", "openai", "gemini", "deepseek", "qwen", "llama", "grok", "codex"}
_VARIANTS = {"opus", "sonnet", "haiku"}
_SPECIFIC = _SUBJECTS.keys() - {"local_ai", "prompt"}
_LOCAL_OVERVIEW = {
    "who",
    "really",
    "everyone",
    "consumers",
    "home",
    "guide",
    "家用",
    "入门",
    "指南",
}


def tokens(text: str) -> Counter:
    clean = _URL.sub(" ", normalize_text(text))
    clean = re.sub(r"([a-z]+)[ -](\d+)", r"\1\2", clean)
    result = []
    for term in TOKEN.findall(clean):
        if "\u3400" <= term[0] <= "\u9fff":
            result.extend(term[i : i + 2] for i in range(len(term) - 1))
        elif len(term) > 1:
            result.append(term)
    return Counter(w for w in result if w not in STOP)


def _family(name: str) -> str:
    if name in CLAUDE_FAMILY:
        return "claude"
    if name.endswith("gpt"):
        return "openai"
    if name == "千问":
        return "qwen"
    return name.replace("-", "").replace(" ", "")


@dataclass
class _Story:
    words: Counter
    entities: set[str]
    subjects: set[str]
    versions: dict[str, set[str]]
    keys: set[tuple[str, str]]


def _story(row) -> _Story:
    title = row["title"]
    if row["title_zh"] and row["title_zh"] != title:
        title += "\n" + row["title_zh"]
    text = _URL.sub(" ", normalize_text(title))
    terms = aligned_terms(text)
    subjects = {k.removeprefix("concept_") for k in terms if k.startswith("concept_")}
    subjects.update(terms & _VARIANTS)
    subjects.update(name for name, pattern in STORY_TERMS.items() if pattern.search(text))
    entities = {_family(t) for t in terms} & _ENTITIES.keys()
    versions = defaultdict(set)
    for name, version in _VERSION.findall(text):
        versions[_family(name)].add(version.removeprefix("v"))

    # A GitHub title is usually only owner/repo. Use the short description
    # for precise compound concepts, never its list of supported model names.
    if row["platform"] == "github" and "summary" in row.keys():
        description = re.split(
            r"[.!?。！？;；:：]", normalize_text((row["summary"] or "")[:240]), maxsplit=1
        )[0]
        desc_terms = aligned_terms(description)
        if "concept_local_ai" in desc_terms:
            subjects.add("local_ai")
        if "concept_ai_agent" in desc_terms or "ai_agent" in subjects:
            subjects.add("ai_agent")
            subjects.update(s for s in _AGENT_SUBJECTS if STORY_TERMS[s].search(description))

    # Each key is a specific entity + subject. Broad words like AI, Agent,
    # Claude, LLM, or "open source" never form a key on their own.
    keys = {(e, s) for e in entities for s in subjects & _SUBJECTS.keys()}
    if "ai_agent" in subjects:
        keys.update(("agent", s) for s in subjects & _AGENT_SUBJECTS)
    if "llm" in subjects:
        keys.update(("llm", s) for s in subjects & {"distill", "quantization", "fine_tuning"})
    if "local_ai" in subjects:
        keys.add(("", "local_ai"))
        keys.update(("local_ai", s) for s in subjects & _SPECIFIC)
        # An overview can match a concrete example. Two specific applications
        # of local inference need some evidence beyond that umbrella phrase.
        remainder = TERMS["concept_local_ai"].sub(" ", text)
        if not (tokens(remainder).keys() - _LOCAL_OVERVIEW):
            subjects.add("local_overview")
    if "mcp" in entities:
        keys.update((e, "mcp") for e in entities & {"obsidian", "raycast", "zotero", "cloudflare"})
    if "t3code" in entities and (
        row["platform"] == "github" or "t3code" in versions or "release" in subjects
    ):
        keys.add(("t3code", "product"))
    if "release" in subjects:
        for name, numbers in versions.items():
            keys.update((name, "release:" + number) for number in numbers)
    return _Story(tokens(title), entities, subjects, dict(versions), keys)


def _conflict(a: _Story, b: _Story) -> bool:
    for family in a.versions.keys() & b.versions.keys():
        if a.versions[family].isdisjoint(b.versions[family]):
            return True
    left, right = a.entities & _MODEL_FAMILIES, b.entities & _MODEL_FAMILIES
    if left and right and left.isdisjoint(right):
        return True
    left, right = a.subjects & _VARIANTS, b.subjects & _VARIANTS
    if left and right and left.isdisjoint(right):
        return True
    # A shared umbrella topic or model version must not bridge distinct stories,
    # e.g. a local GPU benchmark, local data privacy and a local security incident.
    left, right = a.subjects & _SPECIFIC, b.subjects & _SPECIFIC
    return bool(left and right and left.isdisjoint(right))


def _links(row) -> set[str]:
    links = set()
    for url in (row["canonical_url"], row["external_url"]):
        if not url:
            continue
        parsed = urlsplit(url)
        path = parsed.path.rstrip("/")
        if path in {"", "/home", "/explore", "/trending"}:
            continue
        # Profiles, channels and community landing pages are shared by many
        # unrelated items. Only a content link can override a title conflict.
        if parsed.hostname in {"github.com", "x.com"} and path.count("/") < 2:
            continue
        if parsed.hostname == "youtube.com" and path.startswith(("/@", "/channel/", "/user/")):
            continue
        if parsed.hostname == "reddit.com" and re.fullmatch(r"/(?:r|user)/[^/]+", path):
            continue
        links.add(url)
    return links


def _link_blocks(rows: list) -> list[list[int]]:
    """A discussion linking directly to a post/repo belongs with that item."""
    roots = list(range(len(rows)))

    def root(i: int) -> int:
        while roots[i] != i:
            roots[i] = roots[roots[i]]
            i = roots[i]
        return i

    by_link = {}
    for i, row in enumerate(rows):
        for url in _links(row):
            other = by_link.setdefault(url, i)
            a, b = root(i), root(other)
            roots[max(a, b)] = min(a, b)
    blocks = defaultdict(list)
    for i in range(len(rows)):
        blocks[root(i)].append(i)
    return list(blocks.values())


def _group_items(rows: list, stories: list[_Story]) -> list[list[int]]:
    df = Counter(term for story in stories for term in story.words)
    # A phrase that dominates the window is a poor discriminator. Let a more
    # precise key, a rare lexical match or a direct link establish the group.
    key_df = Counter(key for story in stories for key in story.keys)
    common_keys = {key for key, count in key_df.items() if count > max(8, len(rows) * 0.1)}
    vectors = []
    for story in stories:
        vector = {
            w: (1 + math.log(n)) * (1 + math.log((len(rows) + 1) / (df[w] + 1)))
            for w, n in story.words.items()
        }
        norm = math.sqrt(sum(v * v for v in vector.values())) or 1
        vectors.append({w: v / norm for w, v in vector.items()})

    def similarity(i: int, j: int) -> float:
        a, b = stories[i], stories[j]
        if _conflict(a, b):
            return 0
        common = (a.keys & b.keys) - common_keys
        if common == {("", "local_ai")} and "local_overview" not in a.subjects | b.subjects:
            common.clear()
        if common:
            return 1 + len(common) / 10
        # Retain precise lexical matches for stories outside the dictionary.
        shared = a.words.keys() & b.words.keys()
        distinctive = {w for w in shared - GENERIC if not w.isnumeric()}
        if not distinctive:
            return 0
        if len(distinctive) < 2 and not (a.words == b.words and max(map(len, distinctive)) >= 5):
            return 0
        cosine = sum(vectors[i][w] * vectors[j][w] for w in sorted(shared))
        overlap = len(shared) / min(len(a.words), len(b.words))
        if cosine >= 0.52 or (cosine >= 0.32 and overlap >= 0.66):
            return cosine
        return 0

    def match(block: list[int], group: list[list[int]]) -> float:
        # Complete linkage between URL blocks, so a bilingual or multi-subject
        # post cannot pull two unrelated stories together through an anchor.
        score = math.inf
        for other in group:
            pair = max(similarity(i, j) for i in block for j in other)
            if not pair:
                return 0
            score = min(score, pair)
        return score

    anchors = defaultdict(list)
    groups = {}
    for block in _link_blocks(rows):
        features = {key for i in block for key in stories[i].keys} - common_keys
        features.update(
            ("word", w)
            for i in block
            for w in stories[i].words
            if w not in GENERIC and not w.isnumeric() and df[w] <= max(25, len(rows) * 0.25)
        )
        candidates = {j for feature in features for j in anchors.get(feature, ())}
        best, anchor = max(((match(block, groups[j]), -j) for j in candidates), default=(0, 0))
        if best:
            groups[-anchor].append(block)
        else:
            groups[block[0]] = [block]
            for feature in features:
                anchors[feature].append(block[0])
    flat = [[i for block in group for i in block] for group in groups.values()]
    return [g for g in flat if len(g) >= 3 or len({rows[i]["platform"] for i in g}) >= 2]


def group_items(rows: list) -> list[list[int]]:
    """Group by shared links or cohesive, aligned title evidence."""
    return _group_items(rows, [_story(row) for row in rows])


def _summary(stories: list[_Story], platforms: list[str]) -> str:
    common = set.intersection(*(story.keys for story in stories))
    labels = {**_ENTITIES, "agent": "AI 智能体", "llm": "大模型", "local_ai": "本地 AI", "": ""}
    focus = ""
    for subject, label in {**_SUBJECTS, "mcp": "MCP 集成", "product": ""}.items():
        names = sorted(name for name, s in common if s == subject)
        if names:
            prefix = labels[names[0]]
            spacer = " " if prefix and prefix[-1].isascii() and label else ""
            focus = f"{prefix}{spacer}{label}"
            break
    if not focus and common:
        name, release = min(common)
        model = "GPT" if name == "openai" else labels[name]
        focus = f"{model} {release.removeprefix('release:')} 发布"
    names = "、".join(PLATFORM_NAMES[p] for p in platforms)
    suffix = f"，共同关注「{focus}」" if focus else ""
    return f"{len(platforms)} 个平台（{names}）共收录 {len(stories)} 条相关动态{suffix}。"


def refresh_clusters(db: sqlite3.Connection, now: datetime) -> int:
    """Rebuild a rolling 72h window, retaining stable IDs and frozen older clusters."""
    cutoff = stamp(now - timedelta(hours=72))
    rows = db.execute(
        """SELECT id,title,title_zh,platform,score_raw,published_at,
                        CASE WHEN platform='github'
                             THEN substr(coalesce(nullif(summary,''),content_snippet),1,240)
                             ELSE '' END AS summary,
                        canonical_url,external_url,cluster_id FROM trend_items
                        WHERE is_manual=0 AND published_at>=? ORDER BY id""",
        (cutoff,),
    ).fetchall()
    stories = [_story(row) for row in rows]
    groups = _group_items(rows, stories)
    scores = normalize(rows)
    old_ids = {r["cluster_id"] for r in rows if r["cluster_id"] is not None}
    # Detach expired members of mixed clusters while leaving history intact.
    db.executemany(
        "UPDATE trend_items SET cluster_id=NULL WHERE cluster_id=? AND published_at<?",
        [(cid, cutoff) for cid in old_ids],
    )
    # Reserve the old ID for its largest surviving group after a split.
    overlaps = []
    for index, group in enumerate(groups):
        previous = Counter(rows[i]["cluster_id"] for i in group if rows[i]["cluster_id"] in old_ids)
        overlaps.extend((-count, index, cid) for cid, count in previous.items())
    retained = {}
    for _, index, cid in sorted(overlaps):
        if index not in retained and cid in old_ids:
            retained[index] = cid
            old_ids.remove(cid)

    assigned = {}
    results = {
        r["id"]: final_score(scores[r["id"]], datetime.fromisoformat(r["published_at"]), now)
        for r in rows
    }
    for index, group in enumerate(groups):
        members = [rows[i] for i in group]
        platforms = sorted({r["platform"] for r in members})
        for r in members:
            results[r["id"]] = final_score(
                scores[r["id"]], datetime.fromisoformat(r["published_at"]), now, len(platforms)
            )
        rep = max(members, key=lambda r: (results[r["id"]], r["published_at"], -r["id"]))
        bucket = (
            datetime.fromisoformat(max(r["published_at"] for r in members))
            .astimezone(LOCAL_TZ)
            .date()
        )
        title = rep["title_zh"] or rep["title"]
        summary = _summary([stories[i] for i in group], platforms)
        params = (
            bucket.isoformat(),
            title,
            summary,
            dumps(platforms),
            len(platforms),
            len(members),
            results[rep["id"]],
            rep["id"],
            stamp(now),
        )
        if index in retained:
            cluster_id = retained[index]
            db.execute(
                """UPDATE topic_clusters SET day_bucket=?,title=?,summary_zh=?,platforms_json=?,
                       platform_count=?,item_count=?,cluster_score=?,representative_item_id=?,updated_at=?
                       WHERE id=?""",
                (*params, cluster_id),
            )
        else:
            cluster_id = db.execute(
                """INSERT INTO topic_clusters(day_bucket,title,summary_zh,
                platforms_json,platform_count,item_count,cluster_score,representative_item_id,
                updated_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (*params, stamp(now)),
            ).lastrowid
        for r in members:
            assigned[r["id"]] = cluster_id

    db.executemany("DELETE FROM topic_clusters WHERE id=?", [(cid,) for cid in old_ids])
    db.executemany(
        "UPDATE trend_items SET score_normalized=?,score_final=?,cluster_id=? WHERE id=?",
        [(s, results[i], assigned.get(i), i) for i, s in scores.items()],
    )
    return len(groups)
