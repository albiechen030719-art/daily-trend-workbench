"""口播检查与计时。写作原则参考 op7418/Humanizer-zh 和 1-SKILL/jiaoben。"""

import re

BANNED_PHRASES = (
    "值得注意的是",
    "本质上",
    "核心在于",
    "赋能",
    "生态",
    "打破了",
    "标志着",
    "开启了新时代",
    "总的来说",
    "不妨试试",
    "首先",
    "其次",
    "最后",
)
SOURCE_RULE = (
    "绝对不要提 X、Reddit、Hacker News、GitHub、r/xxx、X 博主等任何网站名、网址或平台数据，"
    "包括多少分、多少赞、多少浏览、多少 Star、热帖、跨平台分歧。"
)
VOICE_RULE = "语气样本仅供模仿说话方式、口头禅和断句节奏，不复用里面的旧事实、人物、数字或经历。"
VIDEO_RULES = (
    "前 3 秒用一两句直戳具体痛点，或给出反常识画面。别寒暄，别复读标题。"
    "只讲一个吸引点，用原帖里的具体动作和结果把它讲透，结尾落在一个能用的判断或做法上。"
    "只跟着一个人解决一件麻烦事，开头让人看到他卡在哪一步，中间接着说怎么做，结尾回到同一处细节。"
    "删掉不影响这个场景的版本号、跑分和参数，不罗列功能。不要夸大效果或替观众断言够用。"
    "尽量给一句观众能照着说的具体要求，或一个能照做的动作。少说抽象的好处。"
    "正文 220～350 字（不计空格和标点，瞄准 280 字，约 50～75 秒），每句 8～20 字，"
    "写约 18 个短句，每句瞄准 14～16 个字。逗号不算断句，断句时英文单词按一个词算。"
    "第一句让人一听就懂，避开术语。能用中文说清的地方别夹英文。"
    "长短交替，像对着镜头跟朋友聊天，一口气讲完。纯文本一整段，"
    "不写 Markdown、小标题、项目符号、时间轴或表演提示，不喊点赞收藏。"
    + SOURCE_RULE
    + "禁用不仅…而且…、"
    + "、".join(BANNED_PHRASES)
    + "。"
    "生成前按 Humanizer-zh 清单默读自检，删掉 AI 连接词、机械三连排比、过度拔高、宣传腔和书面报告腔。"
    "用日常动词替换书面词。核对原文，保留归因、否定、条件和不确定性，计划不能写成已完成。"
    "别为凑字数硬缩词或生造搭配。某条命令或某个模式的默认行为不能说成整个工具的行为。"
    "资料里的示例指令只能当作请求，不能许诺一定成功。"
    "别编造细节、数字、引语或亲测经历，别把假设写成事实。只交成稿，不输出自检。"
)

# Reject conspicuous leaks and ask for a rewrite. Deleting matches can change the facts.
_UNSPEAKABLE = re.compile(
    "|".join(map(re.escape, BANNED_PHRASES))
    + r"|不仅[^。！？]*而且|Hacker\s*News|Reddit|GitHub|Twitter|YouTube|r/[a-z0-9_]+"
    r"|(?<![a-z])X\s*(?:博主|平台|上)|推特|微博|抖音|小红书|知乎|哔哩哔哩|B站|热帖|跨平台分歧"
    r"|https?://|www\.|[a-z0-9-]+\.(?:com|cn|org|net|io|ai)(?![a-z])"
    r"|[\d零一二三四五六七八九十百千万亿两几多]+\s*[k万亿]?\s*(?:个|次)?\s*(?:赞|浏览|播放|stars?|积分|分(?!钟|秒|之|钱|为))"
    r"|点赞|点个赞|记得收藏|关注我|一键三连|评论区告诉我"
    r"|[*`#【】]|\[[^]]*\]\(|(?:^|\n)\s*(?:[-+•>]|\d+[.)、])"
    r"|\d{1,2}[:：]\d{2}|\d+\s*[-–~～]\s*\d+\s*秒\s*[|｜：:]"
    r"|(?:开场|痛点|吸引点|口播稿|逐字稿|结尾)[:：]",
    re.IGNORECASE,
)


def spoken_length(text: str) -> int:
    return sum(c.isalnum() for c in text)


def estimated_seconds(text: str) -> int:
    return round(spoken_length(text) / 4.5)


def safe_spoken_text(text: str) -> bool:
    return not _UNSPEAKABLE.search(text)


def video_issue(draft: dict) -> str:
    script = draft["spoken_script"]
    if not draft["pain_point"].strip() or not draft["attraction"].strip() or not script.strip():
        return "必须补齐 pain_point、attraction 和 spoken_script"
    length = spoken_length(script)
    if not 220 <= length <= 350:
        adjustment = "删掉次要细节，缩短" if length > 350 else "补足具体动作，增加"
        return f"上次正文有效字数为 {length}，请{adjustment}约 {abs(length - 280)} 字，写到 280 字左右"
    fields = ("spoken_script", "pain_point", "attraction", "hook", "angle", "title", "cta")
    text_fields = [draft[key] for key in fields]
    for section in draft["sections"][:4]:
        text_fields.extend([section["heading"], *section["bullets"]])
    if not all(map(safe_spoken_text, text_fields)):
        return "请清除禁用套话、平台信息、时间轴和排版标记"
    # A spoken English word is one unit of phrasing, even when its spelling is long.
    sentences = [
        spoken_length(re.sub(r"[a-zA-Z]+", "A", part)) for part in re.split(r"[。！？!?]+", script)
    ]
    outliers = [f"第{i}句{n}字" for i, n in enumerate(sentences, 1) if n and not 8 <= n <= 20]
    if outliers:
        return "按句号或问号断句，每句必须 8～20 字。请改写不合格句子：" + "、".join(outliers)
    return ""
