# 每日热点工作台 MCP 接入指南

在同一台 Mac 上运行 Muse Code、Claude Code、Codex 或 Cursor，选 **模式 A**。要从 **Meta Muse Desktop（Muse.app）** 的自定义连接器访问工作台，选 **模式 B**。两种方式共用本地 SQLite 数据、9 个工具和 3 个资源，都可以独立于网页运行。

| 接入方式 | 客户端如何连接 | 需要准备 |
| --- | --- | --- |
| A · 本机 stdio | 客户端启动 `workbench mcp-stdio`，通过标准输入输出通信 | 安装 `uv`，无需令牌，不监听端口 |
| B · 远程 Streamable HTTP | Muse 经 HTTPS 隧道访问 `workbench mcp-http` | `uv`、`cloudflared` 和 Bearer 令牌 |

**为什么单独用 8766？** 网页和本地 API 默认在 `127.0.0.1:8765`，没有登录鉴权。转发这个端口会把工作台和管理接口一起暴露出去。独立的 `127.0.0.1:8766` 只提供需要令牌的 `POST /mcp` 和公开的 `GET /healthz`，没有网页、`/api/*` 或文档路由。**只给 8766 建隧道，切勿转发 8765。**

下面的命令从项目根目录 `<path-to-workbench>` 执行。MCP 进程不会启动定时抓取和收件箱监听，需要这两项功能时可另行运行 [Web 工作台](../README.md)。

## 模式 A · 本机 stdio

选择对应客户端的配置即可。示例使用这台 Mac 的绝对路径，换机器时请用 `command -v uv` 的结果替换 `command`，并把 `--directory` 后面的路径改为实际的 `backend` 目录。已有配置请合并 `workbench` 这一项，保留其他服务器和设置。

### Muse Code

将以下 JSON 合并到 [Muse Code 设置](https://meta-models.github.io/muse-code-sdk/1.5/guides/extend/mcp-servers/) `~/.config/muse/settings.json`。如已设置 `XDG_CONFIG_HOME`，文件位于 `$XDG_CONFIG_HOME/muse/settings.json`。保留顶层 `schema_version`，已有 `mcp_servers` 时沿用原键，避免同时写入两种拼法。

```json
{
  "schema_version": 1,
  "mcpServers": {
    "workbench": {
      "type": "stdio",
      "command": "<path-to-uv>",
      "args": ["run", "--directory", "<path-to-workbench>/backend", "workbench", "mcp-stdio"]
    }
  }
}
```

### Claude Code 和 Cursor

这两个客户端可以共用下方 JSON。按客户端选择保存位置。

- [Claude Code](https://code.claude.com/docs/en/mcp) 使用当前项目根目录的 `.mcp.json`，首次连接时按提示确认该服务器。
- [Cursor](https://cursor.com/docs/context/mcp) 使用项目内的 `.cursor/mcp.json`，或在 `~/.cursor/mcp.json` 中为所有项目启用。

```json
{
  "mcpServers": {
    "workbench": {
      "type": "stdio",
      "command": "<path-to-uv>",
      "args": ["run", "--directory", "<path-to-workbench>/backend", "workbench", "mcp-stdio"]
    }
  }
}
```

### Codex

[Codex CLI](https://developers.openai.com/codex/mcp/) 可直接运行这一条命令注册本机服务。

```bash
codex mcp add workbench -- uv run --directory "<path-to-workbench>/backend" workbench mcp-stdio
```

也可以手动合并以下 TOML 到 `~/.codex/config.toml`，两种方法选一种即可。

```toml
[mcp_servers.workbench]
command = "<path-to-uv>"
args = ["run", "--directory", "<path-to-workbench>/backend", "workbench", "mcp-stdio"]
```

如果维护的是 [Codex 插件](https://developers.openai.com/plugins/deploy/submission)，可将上方 Claude Code 和 Cursor 的 JSON 放在插件根目录的 `.mcp.json`，并在 `.codex-plugin/plugin.json` 中指定 `"mcpServers": "./.mcp.json"`。

要**验证本机连接**，启动新会话，让客户端「仅调用 `get_overview`，告诉我今天各平台的条目数」。即使返回 0 条也表示调用成功。客户端会自行启动进程，手动运行 `uv run --directory backend workbench mcp-stdio` 时，终端会安静地等待 MCP 消息，可按 `Ctrl+C` 退出。

## 模式 B · Meta Muse Desktop（Muse.app）通过 HTTPS 访问

[Muse 的代理在云端运行](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)，需要可访问的 HTTPS 地址。下方使用 [Cloudflare 临时隧道](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) 测试连接。若缺少 `cloudflared`，macOS 可用 [Homebrew](https://formulae.brew.sh/formula/cloudflared) 安装，运行 `brew install cloudflared`。

### 1. 生成或保留令牌

```bash
uv run --directory backend workbench mcp-token
```

命令把 `WORKBENCH_MCP_TOKEN` 写入项目根目录的 `.env`，文件权限设为 `0600`。已有至少 24 个字符的令牌会保留，终端只显示操作结果和配置示例。若 shell 已设置同名环境变量，它会优先于文件。要用文件里的值，请在相关终端先运行 `unset WORKBENCH_MCP_TOKEN`。

### 2. 启动独立的 MCP HTTP 服务

```bash
./scripts/start-mcp-http.sh
```

脚本运行 `uv run --directory backend workbench mcp-http`。保持这个终端开启。在另一个终端运行 `curl -fsS http://127.0.0.1:8766/healthz`，应得到 `{"ok":true,"service":"workbench-mcp"}`。这只验证服务存活，连接器鉴权还需下一步。

### 3. 打开 HTTPS 隧道并接入 Muse.app

```bash
cloudflared tunnel --url http://127.0.0.1:8766
```

保持隧道终端开启。用输出中的域名（如 `example.trycloudflare.com`）替换下文的 `<tunnel>`，保留 `https://` 和末尾的 `/mcp`。在 Muse.app 中按 [Meta 的自定义连接器说明](https://www.meta.com/help/superintelligence/1687253048996149/) 发送下段文字，不要在对话里提供令牌。

> 请创建名为 workbench 的自定义 MCP 连接器。使用 Streamable HTTP，地址为 `https://<tunnel>/mcp`。请通过安全凭证输入框向我索取 Bearer 令牌，让每次请求带上 `Authorization: Bearer <token>`。连接后只调用 get_overview，报告今天的条目总数。

看到安全凭证框后，在项目根目录的空闲终端运行下方命令，把令牌直接复制到 macOS 剪贴板。命令不会把令牌显示在终端或写进命令历史，也不会复制末尾换行。

```bash
uv run --directory backend python -c 'from app.config import Settings; print(Settings.load().mcp_token, end="")' | pbcopy
```

- **Bearer Token 专用栏**只粘贴令牌原文。若使用自定义请求头，名称填 `Authorization`，值先输入 `Bearer `（含一个空格），再粘贴令牌。只设置一次。
- 持有令牌的连接器可以读取笔记、修改选题并触发抓取，**只把令牌粘贴到可信的安全凭证框**。如果当前版本没有这个入口，请停止隧道，避免把令牌放进 URL、聊天或截图。粘贴后可用 `printf '' | pbcopy` 清空当前剪贴板。
- **结束远程访问**时，先在隧道终端按 `Ctrl+C`，再停止 MCP HTTP 进程。重开临时隧道后，用新域名更新连接器地址。

## 9 个 MCP 工具

日期按上海时区（`Asia/Shanghai`）计算。`date` 是包含在内的截止日，格式为 `YYYY-MM-DD`，省略时取今天。`days` 为含截止日在内的自然日数，范围 1–3650，只有 `list_trends` 还可传 `0` 查询全部日期。表中粗体参数必填，其余按需传入。

| 工具 | 参数与默认值 | 用途 |
| --- | --- | --- |
| `ingest_muse_trends` | **`payload`**，`format="auto"`，`source_id="x-muse-feed"` | 写入 X 和 Reddit 帖子，自动分流、去重、评分、聚类，返回新增和更新数量。 |
| `get_overview` | `date`，`days=1` | 读取条目统计、平台分布、热门主题与最近的 Muse 投喂状态。 |
| `list_trends` | `date`，`days=3`，`platform`，`category`，`trend_state`，`workbench_status`，`starred`，`query=""`，`sort="score"`，`page=1`，`page_size=20` | 按条件筛选并搜索标题、正文、标签和笔记，返回摘要和条目 ID。 |
| `get_trend_detail` | **`item_id`** | 读取单条详情、互动指标、笔记、标签和同主题的其他帖子。 |
| `list_cross_platform_clusters` | `date`，`days=3`，`min_platforms=2`，`limit=15` | 按共振得分列出主题，每个主题最多附 6 条帖子。平台下限可选 1–6，返回主题数上限可选 1–50。 |
| `update_workbench_item` | **`item_id`**，`workbench_status`，`note`，`user_tags`，`starred` | 至少提供一个修改字段。只更新所传字段，返回更新后的详情。 |
| `get_daily_briefing` | `date`，`days=1` | 根据已有数据离线生成中文 Markdown 早报。 |
| `get_muse_collection_prompt` | 无 | 读取带 JSON 示例的 X + Reddit 联合采集提示词。 |
| `trigger_source_fetch` | `platform` | 联网抓取已启用的直连源并等待完成。省略平台时抓取所有直连源，跳过两个 Muse 投喂源。 |

### 常用参数

**联合导入**时，`payload` 可传字符串、JSON 对象或数组。推荐把[联合采集模板](muse-x-prompt.md)中的 `{"items": [...]}` 对象整个作为 `payload`。`format` 支持 `auto`、`json`、`csv`、`markdown`、`md`、`txt`、`text`。单批最多 2,000 条、8 MiB。混合批次请省略 `source_id`，并启用 `x-muse-feed` 和 `reddit-muse-feed`。原帖链接填 `url`，共同指向的仓库、论文或产品链接填 `external_url`，便于聚类。

| 筛选与排序参数 | 可选值或限制 |
| --- | --- |
| `platform` | `x`、`reddit`、`youtube`、`hackernews`、`github`、`rss`。抓取工具的 `reddit` 只抓直连源，X 帖子由 Muse 采集后导入。 |
| `category` | `ai`、`tech`、`productivity`、`opensource` |
| `trend_state` | `new`、`rising`、`steady` |
| `sort` | `score`、`time`、`engagement`、`cross_platform` |
| `query`、`page`、`page_size` | 搜索词最多 256 字符，页码为 1–1,000,000，每页条数自动限制在 1–50。 |
| `workbench_status` | `inbox`、`interested`、`drafting`、`archived` |
| `starred` | `true` 或 `false` |

**按分类筛选**时，`list_trends` 同时匹配主分类 `category` 与多主题列表 `topics`。例如，GitHub 上的 AI 项目可以保留 `category="opensource"`，也能用 `category="ai"` 查到。`get_overview.by_category` 采用相同口径，各分类的计数之和可能大于条目总数。

**编辑选题**时，`item_id` 使用条目的正整数 `id`，不要传主题的 `cluster_id`。`note` 最多 20,000 字符，`user_tags` 为字符串数组，最多 50 个标签，每个最多 80 字符。传入笔记或标签会覆盖原值，追加前先读详情。`note=""` 清空笔记，`user_tags=[]` 清空标签。

## 3 个只读资源

| 资源 URI | 内容类型 | 返回内容 |
| --- | --- | --- |
| `workbench://overview/today` | `application/json` | 今日总览，等同于无参数调用 `get_overview`。 |
| `workbench://briefing/today` | `text/markdown` | 今日中文早报，等同于无参数调用 `get_daily_briefing`。 |
| `workbench://prompt/muse` | `text/markdown` | 联合采集提示词正文，等同于调用 `get_muse_collection_prompt`。 |

## 直接发给 Muse 的 4 个例子

**采集并导入今天的 AI 热点**

> 先调用 `get_muse_collection_prompt` 参考字段格式，再采集过去 24 小时 X 和 Reddit 的 AI 热帖。只保留能核实原帖链接的内容，填好 platform、published_at 和已有的 external_url。把两个平台合成一批，用 `ingest_muse_trends` 导入，保留默认 source_id。报告 total_new、total_updated 和 sources_updated。

**寻找跨平台共振**

> 调用 `list_cross_platform_clusters`，设置 days=3、min_platforms=2、limit=10。挑出同时出现在 X 和 Reddit 的主题，按得分列出前三个，附原帖链接和不同平台的讨论重点。证据不足时请标明，不要补造例子。

**把选题移到待创作**

> 用 `list_trends` 找最近 7 天已加星的 AI 条目，列出标题和 id 让我选。只对我选中的条目逐条读 `get_trend_detail`，在原笔记后追加一行「对比官方发布和社区实测」，用 `update_workbench_item` 将 `workbench_status` 设为 `drafting` 并保存笔记。保留标签和星标。

**生成早报**

> 调用 `get_daily_briefing` 生成今天的中文早报，把最值得跟进的三条放在开头，每条保留来源链接。仅使用已有数据，无需抓取或写入。

## 快速排查

| 现象 | 怎么处理 |
| --- | --- |
| 连接器返回 `401` | 确认只发送一个 `Authorization: Bearer <token>` 请求头，检查环境变量是否覆盖 `.env`。令牌泄露时先停隧道，执行 `uv run --directory backend workbench mcp-token --rotate`，重启 MCP HTTP 服务并更新连接器凭证。 |
| 返回 `403`、`404` 或 `405` | `403` 常见于浏览器带入非本机 `Origin`。请用原生 MCP 客户端。`404` 先检查地址末尾是 `/mcp`，避免 `/mcp/` 或 `/sse`。`405` 表示方法错误，MCP 请求使用 `POST`，浏览器探活用 `GET /healthz`。 |
| 端口冲突 | 可用 `WORKBENCH_MCP_PORT` 或 `./scripts/start-mcp-http.sh --port 8767` 改端口，隧道和探活地址同步改动。MCP 端口必须与 Web 端口不同，`--host` 仅允许 `127.0.0.1`、`localhost`、`::1`。 |
| 网页设置里的「MCP HTTP Token」状态与连接情况不一致 | 徽标显示 Web 进程启动时读到的令牌配置，不反映隧道连通性。修改 `.env` 后，Web 进程下次启动时才会读取新值。 |
