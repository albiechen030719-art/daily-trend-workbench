"""Shared bilingual terms for the offline classifier and title matcher."""

import re
import unicodedata

_DASHES = str.maketrans("‐‑‒–—_", "------")


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().translate(_DASHES)


def word(pattern: str) -> str:
    # Unicode \b misses boundaries like "昂贵GPU过时" and "Claude提示词".
    return rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])"


def _model(pattern: str) -> str:
    # Allow an attached version (Qwen3, GPT4o, Llama3.2).
    return rf"(?<![a-z0-9])(?:{pattern})(?![a-z])"


# Match independently so "LLM agent" and "Claude Code" retain both meanings.
# English aliases work in ordinary prose and in hyphenated repository names.
ALIASES = {
    "concept_local_ai": (
        word(
            r"(?:local|on[- ]device|offline|on[- ]premise)[- ]?(?:ai|llms?|llamas?|"
            r"inference|language models?|large language models?)"
        )
        + r"|(?:本地|离线|端侧|本机)\s*(?:运行|部署)?\s*(?:大语言模型|大模型|模型|推理|ai|llm)"
    ),
    "concept_ai_agent": (
        word(r"(?:ai|coding|code|llm|autonomous|multi)[- ]?agents?|agentic(?: ai)?")
        + "|"
        + word(r"agents?[- ](?:architecture|sandbox|memory)|(?:reliable|robust)[- ]agents?")
        + r"|智能体|(?:编程|编码|自主)\s*agent|agent(?=的?(?:架构|沙箱|框架|工具|工作流))"
    ),
    "concept_llm": word(
        r"llms?|(?:large[- ])?language[- ]models?|(?:frontier|foundation|open[- ]weight)[- ]models?"
    )
    + r"|大语言模型|大模型|语言模型",
    "concept_prompt": word(r"prompts?|prompting") + r"|提示词|提示工程",
    "concept_distill": word(r"distill(?:s|ed|ing|ation)?") + r"|蒸馏",
    "concept_riemann": word(r"riemann(?: hypothesis)?") + r"|黎曼(?:猜想|假设)",
    "concept_opensource": word(r"open[- ]?sourc(?:e|ed|ing)|oss|foss") + r"|开源",
    "concept_diffusion": word(r"(?:stable[- ])?diffusion(?:[- ]models?)?|diffusers") + r"|扩散模型",
    "concept_inference": word(r"inference|vllm|ollama|llama\.cpp") + r"|模型推理|推理引擎|推理服务",
    "concept_coding": word(
        r"coding|programming|code[- ]review|programmers?|developers?|"
        r"(?:write|writes|writing|generate|generates|generating) code"
    )
    + r"|编程|代码|开发者",
    "concept_workflow": word(
        r"workflows?|automati(?:on|ng|cally)|automate[sd]?|productivity|shortcuts?|n8n"
    )
    + r"|工作流|自动化|效率工具|快捷指令|生产力",
    "concept_selfhosted": word(r"self[- ]?host(?:ed|ing|able)?") + r"|自托管|私有部署",
    "concept_mac": word(r"macs?|macos|macbooks?|macbook pro|macbook air|imac|macapps")
    + r"|苹果电脑",
    "concept_paper": word(r"papers?|arxiv|preprints?") + r"|论文|预印本",
    "concept_gpu": word(r"gpus?|graphics cards?|vram|cuda") + r"|显卡|显存|图形处理器",
    "concept_security": word(
        r"(?:cyber)?security|vulnerabilit(?:y|ies)|breaches|breach|malware|"
        r"hack(?:s|ers?|ed|ing)?|ransomware|buffer overflow|cve-\d+"
    )
    + r"|安全|漏洞|黑客|入侵|攻击|勒索软件",
    "claude_code": word(r"claude[- ]?code"),
    "claude": _model(r"claude(?:ai)?"),
    "opus": _model("opus"),
    "sonnet": _model("sonnet"),
    "haiku": _model("haiku"),
    "anthropic": word("anthropics?"),
    "openai": word(r"open[- ]?ai"),
    "gpt": _model(r"(?:chat[- ]?)?gpt"),
    "gemini": _model("gemini") + r"|双子座模型",
    "deepseek": _model(r"deep[- ]?seek(?:[- ]?[rv])?") + r"|深度求索",
    "qwen": _model(r"qwen(?:dive)?") + r"|(?:通义)?千问",
    "llama": _model("llama"),
    "codex": _model("codex"),
    "grok": _model("grok"),
    "huggingface": word(r"hugging[- ]?face|hf") + r"|抱抱脸",
    "mcp": word(r"(?:fast)?mcp|model[- ]context[- ]protocol") + r"|模型上下文协议",
    "rag": word(r"(?:graph)?rags?|retrieval[- ]augmented[- ]generation") + r"|检索增强生成",
    "cursor": word(r"cursor(?: ide)?"),
    "copilot": word(r"(?:github|microsoft)[- ]copilot"),
    "obsidian": word("obsidian"),
    "raycast": word("raycast"),
    "zotero": word("zotero"),
    "t3code": word(r"t3[- ]?code"),
    "cloudflare": word("cloudflare"),
}
TERMS = {name: re.compile(pattern) for name, pattern in ALIASES.items()}
CLAUDE_FAMILY = frozenset({"claude", "anthropic", "opus", "sonnet", "haiku", "claude_code"})


def aligned_terms(normalized: str) -> set[str]:
    """Extract independent, canonical features from normalized text."""
    return {name for name, expression in TERMS.items() if expression.search(normalized)}


# These are story modifiers, not category signals. A product name alone (or
# three synonyms for it) must never count as name + subject evidence.
_STORY_ALIASES = {
    "architecture": word(r"architecture[s]?|architecting|design[- ]patterns?") + r"|架构|设计模式",
    "reliability": word(r"reliab(?:ility|le)|robust(?:ness)?|long[- ]running|working for hours")
    + r"|可靠|稳健|长时运行|持续运行",
    "sandbox": word(r"sandbox(?:es|ing)?") + r"|沙箱",
    "memory": word(r"(?:long[- ]term[- ])?memory|context[- ]management") + r"|长期记忆|上下文管理",
    "video": word(r"movies?|films?|filmmaking|videos?|cinematic|video[- ]editing")
    + r"|电影|影视|视频|剧组|剪辑",
    "game": word(r"games?|gaming|gameplay") + r"|游戏",
    "price": word(r"pric(?:es?|ing)|costs?|overpaying|cheaper")
    + r"|定价|价格|成本|降价|低价|涨价|资费",
    "benchmark": word(r"benchmarks?|benchmarking|evals?|evaluations?")
    + r"|测评|评测|基准测试|跑分",
    "privacy": word(r"privacy|private[- ]data") + r"|隐私|数据保护",
    "course": word(r"courses?|university|curriculum") + r"|课程|大学",
    "release": word(
        r"launch(?:es|ed)?|releases?|released|announc(?:es|ed)|unveils?|introducing|arrives?|is here"
    )
    + r"|发布|推出|上线|开售",
    "code_mode": word(r"code[- ]mode") + r"|代码模式",
    "computer_use": word(r"computer[- ]use") + r"|电脑操作|电脑使用|计算机使用",
    "quantization": word(r"quanti[zs](?:e|ed|ation|ing)") + r"|量化",
    "fine_tuning": word(r"fine[- ]?tun(?:e|ed|ing)") + r"|微调",
}
STORY_TERMS = {name: re.compile(pattern) for name, pattern in _STORY_ALIASES.items()}
