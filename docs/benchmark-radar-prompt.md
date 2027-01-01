# 对标黑马雷达 · 抖音 / 小红书 / YouTube 采集提示词模板

用于配合 **Muse / Kimi / 豆包 / Perplexity / 浏览器 AI 助手** 批量挖掘 **5k–10w 粉（5,000–100,000）的 AI / 效率工具 / 分享 AI / AI 口播起号黑马账号**。
把下方提示词发给 AI（或通过 MCP `ingest_benchmark_accounts` 直接推送），得到的 JSON 粘贴进工作台 **「对标雷达 → 批量导入」** 即可自动计算黑马分、爆款率与赞粉比。

---

<!-- BENCHMARK_PROMPT_START -->
请帮我挖掘 15~25 个在 **抖音（douyin）**、**小红书（xiaohongshu）** 和 **YouTube（youtube）** 上表现亮眼的 **起号黑马对标账号**，聚焦赛道：**AI / 效率工具 / 分享 AI / AI 口播**。

### 核心筛选标准（非常重要）
1. **粉丝体量优先落在 5,000 – 100,000（5k–10w 粉）**：重点找**低粉高赞 / 低粉高播**、近 30~90 天正在快速起量、方法论可复制的个人博主，**剔除**机构矩阵搬运号、纯新闻播报搬运号、百万粉超大 V 和停更超过 2 个月的账号。
2. **内容方向匹配**：
   - `ai_talk`：AI 口播、AI 趋势拆解、认知干货、一人公司/AI 提效观点
   - `ai_tools`：AI 效率工具测评、Cursor/Claude/DeepSeek/Agent/工作流实操神器
   - `productivity`：科研/办公效率提升、Mac 软件、知识管理、自动化提效
   - `ai_share`：分享 AI 实战玩法、保姆级教程、普通人用 AI 落地案例
3. **尽量附上该账号最近 3~5 条代表性爆款作品**（含真实标题、点赞/播放/收藏数与链接），便于工作台自动计算「爆款率」和拆解标题公式。
4. **字段规范**：
   - `platform` 仅限：`"douyin"`、`"xiaohongshu"`、`"youtube"`
   - `niche` 仅限：`"ai_tools"`、`"ai_talk"`、`"productivity"`、`"ai_share"`
   - `content_format` 仅限：`"talking_head"`（口播）、`"screen_demo"`（录屏实操）、`"image_text"`（图文卡片）、`"mixed"`（混合）
   - `followers` / `total_likes` / `views` / `likes` / `collects` 请填整数（或如 `"2.3万"`）；未知项可填 `0`，**不要编造虚假链接**。

请严格输出为一个 JSON 代码块：

```json
{
  "accounts": [
    {
      "platform": "xiaohongshu",
      "name": "示例·效率AI实验室",
      "handle": "ai_lab_01",
      "profile_url": "https://www.xiaohongshu.com/user/profile/示例ID",
      "bio": "每天分享 1 个真正在用的 AI 效率工作流，帮打工人每天省 2 小时",
      "niche": "ai_tools",
      "content_format": "image_text",
      "followers": 28500,
      "total_likes": 196000,
      "video_count": 64,
      "tags": ["AI工具", "效率工作流", "小红书起号"],
      "note": "赞粉比接近 7x，首图大字报痛点清晰，高频用清单+实测对比拉收藏",
      "posts": [
        {
          "title": "别再乱装插件了！这 3 个免费 AI 工作流直接帮我省下 3 小时",
          "url": "",
          "published_at": "2026-12-20",
          "likes": 8600,
          "collects": 6200,
          "comments": 310
        }
      ]
    },
    {
      "platform": "douyin",
      "name": "示例·阿明讲AI口播",
      "handle": "aming_ai",
      "profile_url": "https://www.douyin.com/user/示例ID",
      "bio": "说人话讲 AI 工具与个人提效，不卖焦虑只给实操",
      "niche": "ai_talk",
      "content_format": "talking_head",
      "followers": 42000,
      "total_likes": 310000,
      "video_count": 52,
      "tags": ["AI口播", "效率神器", "打工人提效"],
      "note": "前 3 秒先亮结果画面再口播，单条点赞经常突破粉丝数 20%",
      "posts": [
        {
          "title": "实测 3 款 AI 效率工具，第 2 个免费开源直接替代付费软件",
          "url": "",
          "published_at": "2026-12-24",
          "views": 260000,
          "likes": 14200,
          "collects": 9800,
          "comments": 480
        }
      ]
    },
    {
      "platform": "youtube",
      "name": "Example AI Workflow",
      "handle": "@example_ai",
      "profile_url": "https://www.youtube.com/@example_ai",
      "bio": "Practical AI agents, Claude/Cursor workflows, and solo creator systems.",
      "niche": "ai_tools",
      "content_format": "screen_demo",
      "followers": 19400,
      "video_count": 38,
      "tags": ["AI Workflow", "Claude", "Productivity"],
      "posts": [
        {
          "title": "My Full AI Productivity System in 12 Minutes (Zero Hype)",
          "url": "",
          "published_at": "2026-12-22",
          "views": 68000,
          "likes": 3100,
          "comments": 195
        }
      ]
    }
  ]
}
```
<!-- BENCHMARK_PROMPT_END -->
