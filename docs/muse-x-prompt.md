# Muse · X & Reddit 每日热点联合采集提示词模板

本工作台**不依赖付费 X API，也不强依赖 Reddit OAuth**，而是将 **Muse** 作为 **X (Twitter) + Reddit** 的统一采集通道。
同一份 Muse 输出里可以同时混排 X 推文与 Reddit 帖子，工作台会按链接/`platform` 自动分流到 **X · Muse** 和 **Reddit · Muse** 栏目，并自动与 YouTube / Hacker News / GitHub / RSS 做跨平台共振聚类！

点击网页「导入 Muse (X/Reddit)」→「一键复制 Muse 提示词」会自动仅复制下方正文，不包含本机路径或说明文字。

---

## 一、复制给 Muse 的提示词正文

<!-- MUSE_PROMPT_START -->
请帮我收集过去 24 小时内 **X (Twitter)** 和 **Reddit** 上最值得关注的 25~35 条高热讨论（X 约 15~20 条，Reddit 约 10~15 条），聚焦以下四个方向：
1. ai：大模型发布、Agent/Coding Agent、开源权重、重要论文、AI 产品爆款
2. tech：前端/后端/系统工程、开发者工具、芯片与终端硬件、重要科技事件
3. productivity：效率工具、Mac/工作流神器、个人知识管理、AI 自动化实践
4. opensource：GitHub 爆火新仓库、开发者自建项目（Show & Tell）、开源生态动态

重点优先巡检但不限于以下信号：
- **X 官方与研究者**：@OpenAI, @AnthropicAI, @GoogleDeepMind, @huggingface, @xai, @github, @vercel, @cursor_ai, @karpathy, @simonw, @sama, @ylecun, @drjimfan, @emollick, @levelsio, @rauchg, @swyx, @hwchase17, @dotey, @op7418
- **Reddit 核心板块**：r/LocalLLaMA, r/MachineLearning, r/artificial, r/OpenAI, r/ClaudeAI, r/programming, r/selfhosted, r/SideProject, r/productivity, r/macapps
- **高频关键词**：LLM, AI Agent, open source, GitHub repo, MCP, Claude Code, Codex, Gemini, DeepSeek, Qwen, local LLM, productivity app, macOS app

筛选与字段规范：
- 按真实互动热度（X 的赞/转推/书签/浏览；Reddit 的 upvotes/评论数）排序，剔除广告、抽奖与灌水贴。
- 如果帖子附带 GitHub 仓库、论文或产品外链，请务必填入 `external_url`（便于工作台自动发现 X + Reddit + GitHub + HN 跨平台共振爆点）。
- `platform` 填 `"x"` 或 `"reddit"`；Reddit 帖子请填写 `subreddit`（如 `"LocalLLaMA"`）。
- `category` 仅允许取值：`ai`、`tech`、`productivity`、`opensource`。
- `published_at` 请使用带时区的 ISO 8601 格式（如 `2026-12-27T08:30:00+08:00`）。

请严格输出为一个 JSON 代码块，结构如下（缺失的指标可不写或填 0）：

```json
{
  "items": [
    {
      "platform": "x",
      "title": "简明准确的英文或中文标题（概括核心事件）",
      "title_zh": "简体中文标题",
      "url": "https://x.com/handle/status/1234567890123456789",
      "external_url": "https://github.com/owner/repo",
      "author": "@handle",
      "category": "ai",
      "published_at": "2026-12-27T08:30:00+08:00",
      "summary": "2~3 句中文提炼核心内容与亮点",
      "why_trending": "一句话说明为什么爆火",
      "tags": ["Agent", "OpenSource"],
      "metrics": {
        "likes": 3200,
        "reposts": 640,
        "replies": 210,
        "bookmarks": 1850,
        "views": 420000
      }
    },
    {
      "platform": "reddit",
      "subreddit": "LocalLLaMA",
      "title": "New local 14B model benchmark breakthrough",
      "title_zh": "新款 14B 本地开源模型评测登顶",
      "url": "https://www.reddit.com/r/LocalLLaMA/comments/abc123/new_local_model/",
      "external_url": "https://github.com/owner/repo",
      "author": "u/researcher",
      "category": "ai",
      "published_at": "2026-12-27T09:10:00+08:00",
      "summary": "社区实测在消费级显卡上吞吐翻倍，附量化权重与对比数据。",
      "why_trending": "高赞讨论集中在其编程能力与显存占用表现",
      "tags": ["LocalLLM", "Benchmark"],
      "metrics": {
        "score": 1450,
        "comments": 320
      }
    }
  ]
}
```
<!-- MUSE_PROMPT_END -->

---

## 二、3 种零摩擦导入方式

### 方式 1：丢进 `inbox/` 目录（全自动监听）
将 Muse 导出的 `.json` / `.csv` / `.md` / `.txt` 文件直接放进工作台根目录下的 `inbox/` 文件夹（如果让 Muse 桌面端跑定时任务，可直接指示它写入 `inbox/muse_today.json`）。
后台每分钟自动扫描、按平台分流入库并归档到 `inbox/processed/`。

### 方式 2：网页一键导入
点击顶部导航栏 **「导入 Muse」**，直接粘贴 Muse 回复或拖拽文件上传。

### 方式 3：CLI 或本地 API 推送
```bash
uv run --directory backend workbench ingest /path/to/muse_today.json
```
