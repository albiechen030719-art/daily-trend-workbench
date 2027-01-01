# 每日热点工作台 · Daily Trend Workbench

本地轻量、零强制 Key 的跨平台每日热点采集与选题沉淀工作台，聚焦 **AI / 科技 / 效率工具 / 开源项目**。

## 核心能力
- **6 大通道统一聚合**：X (OpenCLI 搜索 + Muse 导入)、YouTube (官方频道 Atom RSS + 按需字幕提取)、Hacker News (Algolia + Firebase 降级)、GitHub Trending (HTML + Search API 降级)、精选科技/AI/效率 RSS、Reddit (OAuth2 + 公开 JSON/RSS 降级)。
- **跨平台共振与热度评分**：按平台内互动分位数归一化 + 36h 时效衰减 + 跨平台共振加权，自动识别 `NEW` 与持续升温 `RISING ▲`。
- **离线多主题归类**保留原分类，并根据中英文标题、摘要和来源标签补充主题。AI 开源仓库可同时出现在「AI」和「开源项目」中，每个分类内只计一次。跨平台聚类使用最近 72 小时的内容，结合原文链接和中英实体、话题匹配。
- **双视图阅读 + 选题工作台**：支持「聚合信息流」「NewsNow 风格 6 列热榜看板」「选题池（感兴趣 → 待创作 → 已归档）」「离线中文 Markdown 早报导出」「数据源与 Doctor 健康体检」。
- **对标雷达（抖音 / 小红书 / YouTube · 5k–10w 粉起号黑马）**：内置 5k–10w 起号黑马评分引擎（体量甜点区 + 赞粉比/播粉比 + 爆款率 + AI/效率/口播赛道匹配度 + 活跃度）、YouTube 零 Key 自动黑马扫描与单频道抓取、抖音/小红书搜索直达 + AI 采集提示词（[benchmark-radar-prompt.md](docs/benchmark-radar-prompt.md)）+ JSON/CSV/Markdown/主页链接万能导入，支持一键生成离线/AI 对标拆解卡与翻拍选题，并开放 MCP 工具 `ingest_benchmark_accounts` / `list_benchmark_accounts`。
- **Muse 支持 X + Reddit 联合投喂**，同一批帖子按平台分流，自动去重、评分和聚类，无需 X API。可直接使用[联合采集提示词](docs/muse-x-prompt.md)。

---

## 快速启动

### 1. 一键启动工作台（单端口前后端一体）
```bash
./start.sh
```
启动后浏览器访问：**http://127.0.0.1:8765**

### 2. 开发模式（前后端热重载）
```bash
./scripts/dev.sh
```
前端开发地址：http://127.0.0.1:5173（自动代理 `/api` 到 `:8765`）

---

## OpenCLI 采集

1. 本机安装 `npm install -g @jackwener/opencli@2.2.0`，在采集用 Chrome 配置中安装 [OpenCLI 扩展](https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk)。扩展需要广泛的网站、调试和 Cookie 权限，建议使用单独的 Chrome 配置。保持该配置打开并登录目标平台，通过 `opencli doctor` 检查 `data.extensionConnected`。无需向工作台提供 Cookie。
2. **数据源 → X · OpenCLI AI 资讯** 支持编辑搜索词、试读和单独抓取。默认启用，使用 X 最新搜索。预设词单独关注四个官方账号，关键词分支设 20 赞门槛并排除部分推广词。每次取最多 20 条搜索结果，再按发布时间过滤至最近 24 小时。全量抓取、现有每日计划和 MCP 的 `trigger_source_fetch(platform="x")` 也会使用这个源。如果 X 搜索结果结构无法识别，工作台会按搜索词中独立的 `from:账号` 逐个读取（最多 4 个账号，各 10 条），仍按 24 小时过滤，显示“降级”。备用模式不覆盖关键词搜索。停用它仍可导入 Muse。扩展断开或登录失效时检查数据源错误信息，其他来源可继续采集。
3. **对标雷达 → 抖音与小红书 · OpenCLI** 仅手动触发。小红书搜索前 15 个用户，依次收录最多 3 个 5,000–100,000 粉的账号，每人最多取 8 条公开笔记。抖音读取前 3 条视频的详情，按作者主页归并，缺少粉丝数时显示待补。采集结果直接写入对标库，重复采集保留已有笔记、星标和状态。遇到登录或验证错误会停止本轮，已取得的部分结果可入库。
4. 工作台仅调用上述搜索和读取命令。搜索结果和互动数受平台展示限制，空结果不代表当天没有资讯。小红书笔记链接不保存访问令牌，若直达失败可从作者主页查看。

## 常用 CLI 命令
```bash
# 立即全量抓取一次
uv run --directory backend workbench fetch

# 仅抓取指定平台（x / youtube / hackernews / github / rss / reddit）
uv run --directory backend workbench fetch --platform youtube

# 全量通道与数据库健康体检
uv run --directory backend workbench doctor

# 导入 Muse 采集的 X + Reddit 混合文件（支持 .json / .csv / .md / .txt）
uv run --directory backend workbench ingest /path/to/muse_today.json

# 更新词表后，离线重算全部条目的主题与自动标签，并刷新近期评分和聚类
uv run --directory backend workbench reindex
```

`reindex` 无需 API Key，不触发抓取或清理历史数据。来源标签、AI 摘要标签、笔记、个人标签和选题状态都会保留。

---

## MCP Server 接入（直连 Muse / AI Agent）

通过 MCP 可导入 X + Reddit 热点、查询共振主题、整理选题和生成早报。[MCP 接入指南](docs/mcp-setup.md)提供可粘贴的客户端配置、远程接入三步和完整工具表。

**本机接入**时，Muse Code、Claude Code、Codex 或 Cursor 直接启动 stdio 进程，无需令牌，也不监听端口。等效命令可在项目根目录运行。

```bash
uv run --directory backend workbench mcp-stdio
```

**远程接入**时，先在项目根目录生成或保留令牌，再启动独立的 MCP HTTP 服务，供 Meta Muse Desktop（Muse.app）自定义连接器通过 HTTPS 访问。

```bash
uv run --directory backend workbench mcp-token
./scripts/start-mcp-http.sh
```

**隧道只转发 MCP 端口 `8766`。** Web 工作台和本地 API（`8765`）没有登录鉴权，请勿对外开放。

---

## Muse 联合投喂 X + Reddit（无需 MCP 也可导入）
1. 将 Muse 导出的 `.json`、`.csv`、`.md` 或 `.txt` 文件放进**自动收件箱** `inbox/`。工作台默认每 60 秒导入并归档到 `inbox/processed/`，失败的文件和错误说明保存在 `inbox/failed/`。
2. 点击网页顶部的 **「导入 Muse (X/Reddit)」**，可粘贴回复、拖拽上传或一键复制采集提示词。
3. 通过 **API 或 CLI** 导入，使用 `POST http://127.0.0.1:8765/api/ingest/items` 或 `workbench ingest <file>`。

---

## 精简口播稿、图文大纲与中文提炼

在「设置 → AI 脚本与摘要引擎」中选择引擎和模型。自动模式优先沿用配置完整的外部 LLM API，其次调用本机已登录的 Gemini CLI（`agy`），两者都不可用时提供离线模板。手动指定的引擎不可用时不会切换到另一家服务。CLI 就绪只表示检测到可执行文件，登录、模型权限和配额在实际调用时检查。无需注册工作台 MCP。

- 在选题详情输入可选的切入角度，选择「精简口播稿」或「图文大纲」。提词器展示痛点、吸引点和 220～350 字正文，按每秒约 4.5 个有效字符估时。「复制纯口播稿」只复制正文。离线模式提供通用示例，无法按原帖定制。点击「换个思路」会附上上一版的角度、题材和小标题，便于换一种讲法。口播稿和大纲均不写入选题库。
- 可在设置里粘贴 1～2 段口播原话（共 4000 字符以内）。样本保存在本机，生成 AI 口播时会随素材发给所选引擎，也会包含在 Gemini 桌面端提示词里。图文大纲和中文提炼不附带样本。清空后保存即可停用。
- 本机 CLI 仍会使用 Gemini 云端服务。主动生成 AI 口播或图文大纲会把本条个人笔记、标签、正文和字幕摘录、关联讨论发给所选引擎。CLI 提示词作为命令行参数传递，可能出现在本机进程信息或 CLI 会话记录中。请勿在素材中放入密钥。中文提炼不附带个人笔记，结果会保存到条目。
- 「发给 Gemini 桌面端」会复制包含当前笔记和已有思路的共创提示词并打开应用。按 ⌘V 粘贴，检查后自行发送。即使选择离线模板，也可单独使用这个按钮。

## 可选 `.env` 增强配置
首次配置可复制 `.env.example` 为 `.env`。如果 `mcp-token` 已创建该文件，请直接补充所需配置，避免覆盖令牌。
- `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET`：Reddit 免费 OAuth 凭证（解决部分出口 IP 匿名访问 403/429）。
- `YOUTUBE_API_KEY`：补充视频播放/点赞/评论数与关键词搜索。
- `GITHUB_TOKEN`：提高 GitHub Search API 降级配额。
- `LLM_API_BASE` / `LLM_API_KEY` / `LLM_MODEL`：OpenAI 兼容或 Gemini 接口，开启详情抽屉中的「AI 中文提炼」。

---

## 可选：macOS 后台常驻（可选每 2 小时（北京时间偶数小时）或每天一次自动抓取 + 持续监听 `inbox/`）
```bash
sed "s|__WORKBENCH_DIR__|$(pwd)|g" scripts/com.local.trend-workbench.plist > ~/Library/LaunchAgents/com.local.trend-workbench.plist
launchctl load ~/Library/LaunchAgents/com.local.trend-workbench.plist
```
停止并卸载：
```bash
launchctl unload ~/Library/LaunchAgents/com.local.trend-workbench.plist
rm ~/Library/LaunchAgents/com.local.trend-workbench.plist
```
