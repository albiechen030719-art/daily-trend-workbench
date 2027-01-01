# Muse 投喂收件箱 (`inbox/`)

将 **Muse** 抓取的 X (Twitter) 热点文件直接放到本目录，工作台会自动扫描、解析、去重、计算热度分并参与跨平台共振聚合。

## 支持的文件格式
- `.json`：标准 JSON 数组或 `{"items": [...]}`（推荐，见 `docs/muse-x-prompt.md`）
- `.csv`：UTF-8 / UTF-8-BOM 表格（支持中英文常见列名）
- `.md` / `.txt`：含 X 推文链接的 Markdown 列表或表格

## 自动归档机制
- 入库成功后文件会移动到 `inbox/processed/`
- 若解析失败，文件会移动到 `inbox/failed/`，并附带 `.error.txt` 错误说明
- 也可在工作台网页点击「立即扫描收件箱」或直接粘贴/拖拽上传
