import { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Database,
  Download,
  FlaskConical,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  Wand2,
  X,
} from 'lucide-react';
import { api } from '../api';
import {
  CATEGORY_LABELS,
  PLATFORM_META,
  formatDateTime,
  formatRelativeTime,
  statusDotClass,
  statusLabel,
} from '../lib/format';
import type { Category, DoctorResponse, FetchRun, Platform, SourceRecord, SourceReport } from '../types';

interface Props {
  refreshKey: number;
  onSourcesChanged: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

const PLATFORMS: Platform[] = ['x', 'youtube', 'hackernews', 'github', 'rss', 'reddit'];

function displayConfigSummary(config: Record<string, string | number>): string {
  const parts = Object.entries(config)
    .filter(([, v]) => v !== '' && v !== null && v !== undefined)
    .map(([k, v]) => {
      const s = String(v);
      if (k === 'url') {
        const idx = s.indexOf('?');
        return idx >= 0 ? s.slice(0, idx) + '?…' : s;
      }
      return s;
    });
  return parts.join(' · ') || 'muse_ingest';
}

export function SourcesView({ refreshKey, onSourcesChanged, onToast }: Props) {
  const [sources, setSources] = useState<SourceRecord[]>([]);
  const [runs, setRuns] = useState<FetchRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, SourceReport>>({});
  const [doctorData, setDoctorData] = useState<DoctorResponse | null>(null);
  const [fetchingId, setFetchingId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [searchText, setSearchText] = useState('');
  const [runningDoctor, setRunningDoctor] = useState(false);
  const [syncingYaml, setSyncingYaml] = useState(false);
  const [showAdd, setShowAdd] = useState(false);

  // Add source form
  const [newPlatform, setNewPlatform] = useState<Platform>('youtube');
  const [newCategory, setNewCategory] = useState<Category>('ai');
  const [newId, setNewId] = useState('');
  const [newName, setNewName] = useState('');
  const [newConfigValue, setNewConfigValue] = useState('');
  const [ytInput, setYtInput] = useState('');
  const [resolvingYt, setResolvingYt] = useState(false);
  const [creating, setCreating] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [sRes, rRes] = await Promise.all([api.sources(), api.fetchRuns(15)]);
      setSources(sRes.sources);
      setRuns(rRes.runs);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '加载数据源失败', 'err');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [refreshKey]);

  const toggleEnabled = async (src: SourceRecord) => {
    try {
      const updated = await api.patchSource(src.id, { enabled: !src.enabled });
      setSources((prev) => prev.map((s) => (s.id === src.id ? updated : s)));
      onSourcesChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '切换失败', 'err');
    }
  };

  const fetchOne = async (id: string) => {
    setFetchingId(id);
    try {
      const run = await api.fetchOneSource(id);
      const report = run.details.sources?.[0];
      if (report) setTestResults((prev) => ({ ...prev, [id]: report }));
      if (run.status === 'failed') onToast(report?.error || 'OpenCLI 采集失败', 'err');
      else {
        const label = report?.platform === 'reddit' ? 'Reddit' : 'X 近 24 小时';
        onToast(`${label} · 新增 ${run.total_new} 条，更新 ${run.total_updated} 条`);
      }
      await load();
      onSourcesChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '采集失败', 'err');
    } finally {
      setFetchingId(null);
    }
  };

  const saveQuery = async (src: SourceRecord) => {
    try {
      const updated = await api.patchSource(src.id, { config: { ...src.config, query: searchText.trim() } });
      setSources((prev) => prev.map((s) => s.id === updated.id ? updated : s));
      setEditingId(null);
      onToast('已保存，下次抓取时生效');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '保存失败', 'err');
    }
  };

  const runTest = async (id: string) => {
    setTestingId(id);
    try {
      const report = await api.testSource(id);
      setTestResults((prev) => ({ ...prev, [id]: report }));
      onToast(
        `${id}: ${statusLabel(report.status)} (${report.item_count} 条, ${report.duration_ms}ms)`,
        report.status === 'error' ? 'err' : 'ok',
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : '测试失败', 'err');
    } finally {
      setTestingId(null);
    }
  };

  const runDoctor = async () => {
    setRunningDoctor(true);
    try {
      const data = await api.doctor();
      setDoctorData(data);
      const map: Record<string, SourceReport> = {};
      for (const s of data.sources) map[s.source_id] = s;
      setTestResults((prev) => ({ ...prev, ...map }));
      onToast(`全量体检完成：正常 ${data.counts.ok || 0} · 降级 ${data.counts.degraded || 0} · 异常 ${data.counts.error || 0}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '全量体检失败', 'err');
    } finally {
      setRunningDoctor(false);
    }
  };

  const removeSource = async (src: SourceRecord) => {
    if (src.id === 'x-muse-feed' || src.id === 'reddit-muse-feed') {
      onToast('默认 Muse 投喂通道不支持删除，可切换停用', 'err');
      return;
    }
    try {
      await api.deleteSource(src.id);
      setSources((prev) => prev.filter((s) => s.id !== src.id));
      onSourcesChanged();
      onToast(`已移除数据源 ${src.name}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '删除失败', 'err');
    }
  };

  const syncYaml = async () => {
    setSyncingYaml(true);
    try {
      const res = await api.syncYaml();
      onToast(`已将 ${res.synced} 个数据源同步写回 ${res.path}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '同步失败', 'err');
    } finally {
      setSyncingYaml(false);
    }
  };

  const resolveYt = async () => {
    if (!ytInput.trim()) return;
    setResolvingYt(true);
    try {
      const res = await api.resolveYouTube(ytInput.trim());
      setNewConfigValue(res.channel_id);
      if (!newName) setNewName(res.name);
      if (!newId) {
        const slug = res.name
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '-')
          .replace(/^-|-$/g, '')
          .slice(0, 40);
        setNewId(`yt-${slug || res.channel_id.slice(2, 10).toLowerCase()}`);
      }
      onToast(`已解析频道：${res.name} (${res.channel_id})`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '无法解析 YouTube 频道', 'err');
    } finally {
      setResolvingYt(false);
    }
  };

  const createSource = async () => {
    const config: Record<string, string> = {};
    if (newPlatform === 'x') {
      config.mode = 'opencli';
      config.query = newConfigValue.trim();
    } else if (newPlatform === 'reddit') config.subreddit = newConfigValue.replace(/^r\//i, '').trim();
    else if (newPlatform === 'youtube') config.channel_id = newConfigValue.trim();
    else if (newPlatform === 'rss') config.url = newConfigValue.trim();
    else if (newPlatform === 'github') config.language = newConfigValue.trim();
    else if (newPlatform === 'hackernews') config.feed = newConfigValue.trim() || 'front_page';

    setCreating(true);
    try {
      const created = await api.createSource({
        id: newId.trim().toLowerCase(),
        name: newName.trim(),
        platform: newPlatform,
        category: newCategory,
        enabled: true,
        config,
      });
      setSources((prev) => [...prev, created]);
      setShowAdd(false);
      setNewId('');
      setNewName('');
      setNewConfigValue('');
      setYtInput('');
      onSourcesChanged();
      onToast(`已新增数据源：${created.name}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '新增失败', 'err');
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Action Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            数据源管理与通道健康体检 ({sources.length} 个源)
          </h2>
          <p className="text-xs text-zinc-500">
            可视化增删监控目标，支持 YouTube @handle 自动解析、单源测试、全量 Doctor 体检与 YAML 双向同步
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={runDoctor}
            disabled={runningDoctor}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800"
          >
            {runningDoctor ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Activity className="h-3.5 w-3.5 text-emerald-500" />}
            全量体检 Doctor
          </button>
          <button
            onClick={syncYaml}
            disabled={syncingYaml}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800"
          >
            {syncingYaml ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
            写回 sources.yaml
          </button>
          <button
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500"
          >
            <Plus className="h-3.5 w-3.5" />
            新增数据源
          </button>
        </div>
      </div>

      {/* Doctor Summary Banner */}
      {doctorData && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/[0.06] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-emerald-800 dark:text-emerald-300">
              <Database className="h-4 w-4" />
              SQLite: {doctorData.database.journal_mode.toUpperCase()} · FTS5{' '}
              {doctorData.database.fts5 ? '已启用' : '未启用'} · quick_check: {doctorData.database.quick_check}
            </div>
            <div className="font-mono-num flex flex-wrap gap-3 text-xs">
              <span className="text-emerald-600 dark:text-emerald-400">正常 {doctorData.counts.ok || 0}</span>
              <span className="text-amber-600 dark:text-amber-400">降级 {doctorData.counts.degraded || 0}</span>
              <span className="text-sky-600 dark:text-sky-400">待投喂 {doctorData.counts.waiting_ingest || 0}</span>
              <span className="text-rose-600 dark:text-rose-400">异常 {doctorData.counts.error || 0}</span>
            </div>
          </div>
        </div>
      )}

      {/* Sources Grouped by Platform */}
      {loading ? (
        <div className="flex h-48 items-center justify-center text-sm text-zinc-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          加载中…
        </div>
      ) : (
        <div className="space-y-4">
          {PLATFORMS.map((platform) => {
            const list = sources.filter((s) => s.platform === platform);
            if (list.length === 0) return null;
            const pm = PLATFORM_META[platform];
            return (
              <section
                key={platform}
                className="surface-card overflow-hidden rounded-2xl"
              >
                <div className="flex items-center justify-between border-b border-zinc-200/80 px-4 py-2.5 dark:border-zinc-800">
                  <div className="flex items-center gap-2">
                    <span className={`h-2 w-2 rounded-full ${pm.dot}`} />
                    <h3 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">{pm.label}</h3>
                    <span className="font-mono-num text-[11px] text-zinc-500">({list.length})</span>
                  </div>
                  {platform === 'reddit' && (
                    <span className="text-[11px] text-zinc-500">
                      提示：若出口 IP 触发 Reddit 403/429，在 .env 填入免费 OAuth 凭证即可满速直连
                    </span>
                  )}
                </div>
                <div className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
                  {list.map((src) => {
                    const live = testResults[src.id];
                    const status = live?.status || src.last_status;
                    const errText = live ? live.error : src.last_error;
                    return (
                      <div
                        key={src.id}
                        className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-xs"
                      >
                        <div className="flex min-w-[220px] flex-1 items-center gap-3">
                          <input
                            type="checkbox"
                            checked={src.enabled}
                            onChange={() => toggleEnabled(src)}
                            className="h-3.5 w-3.5 accent-sky-600"
                          />
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`font-medium ${
                                  src.enabled
                                    ? 'text-zinc-900 dark:text-zinc-100'
                                    : 'text-zinc-400 line-through'
                                }`}
                              >
                                {src.name}
                              </span>
                              <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] text-zinc-500 dark:bg-zinc-800 dark:text-zinc-400">
                                {CATEGORY_LABELS[src.category]}
                              </span>
                              <span className="break-all font-mono text-[10px] text-zinc-400">
                                {displayConfigSummary(src.config)}
                              </span>
                            </div>
                            {src.config.mode === 'opencli' && src.platform === 'x' && (
                              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
                                {editingId === src.id ? (
                                  <>
                                    <input aria-label="X 搜索词" value={searchText} maxLength={300}
                                      onChange={(e) => setSearchText(e.target.value)}
                                      className="min-w-52 flex-1 rounded border bg-transparent px-2 py-1 dark:border-zinc-700" />
                                    <button disabled={!searchText.trim()} onClick={() => saveQuery(src)} className="text-sky-600">保存</button>
                                    <button onClick={() => setEditingId(null)}>取消</button>
                                  </>
                                ) : (
                                  <>
                                    <button onClick={() => fetchOne(src.id)} disabled={!src.enabled || !!fetchingId || !!testingId}
                                      className="rounded bg-sky-600 px-2.5 py-1 text-white disabled:opacity-50">
                                      {fetchingId === src.id ? '采集中…' : '抓取 X'}
                                    </button>
                                    <button onClick={() => { setEditingId(src.id); setSearchText(String(src.config.query)); }}
                                      className="text-sky-600">编辑搜索词</button>
                                    <span>近 24 小时 · 请保持 Chrome 已登录 X</span>
                                    <a href="https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk"
                                      target="_blank" rel="noreferrer" className="underline">安装 OpenCLI 扩展</a>
                                  </>
                                )}
                              </div>
                            )}
                            {src.config.mode === 'opencli' && src.platform === 'reddit' && (
                              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
                                <button
                                  onClick={() => fetchOne(src.id)}
                                  disabled={!src.enabled || !!fetchingId || !!testingId}
                                  className="rounded bg-orange-600 px-2.5 py-1 text-white disabled:opacity-50"
                                >
                                  {fetchingId === src.id ? '采集中…' : '抓取 Reddit'}
                                </button>
                                <span>OpenCLI 脚本采集 · 请保持 Chrome 已连接 OpenCLI 扩展</span>
                              </div>
                            )}
                            {errText && (
                              <p className="mt-0.5 line-clamp-1 text-[11px] text-rose-600 dark:text-rose-400">
                                {errText}
                              </p>
                            )}
                          </div>
                        </div>

                        <div className="flex items-center gap-3">
                          <div className="flex items-center gap-1.5 text-[11px]">
                            <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass(status)}`} />
                            <span className="text-zinc-600 dark:text-zinc-300">{statusLabel(status)}</span>
                            {(live?.mode_used || src.last_mode) && (
                              <span className="font-mono text-[10px] text-zinc-400">
                                [{live?.mode_used || src.last_mode}]
                              </span>
                            )}
                          </div>
                          <span className="font-mono-num w-14 text-right text-[11px] text-zinc-500">
                            24h: {src.item_count_24h}
                          </span>
                          <span className="hidden w-16 text-right text-[11px] text-zinc-400 sm:inline">
                            {formatRelativeTime(src.last_fetched_at)}
                          </span>
                          <button
                            onClick={() => runTest(src.id)}
                            disabled={testingId === src.id}
                            title="测试此数据源"
                            className="rounded-md border border-zinc-200 p-1.5 text-zinc-600 hover:bg-zinc-100 disabled:opacity-40 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-800"
                          >
                            {testingId === src.id ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <FlaskConical className="h-3.5 w-3.5" />
                            )}
                          </button>
                          {src.id !== 'x-muse-feed' && src.id !== 'reddit-muse-feed' && (
                            <button
                              onClick={() => removeSource(src)}
                              title="删除数据源"
                              className="rounded-md p-1.5 text-zinc-400 hover:bg-rose-500/10 hover:text-rose-500"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {/* Recent Fetch Runs */}
      <section className="overflow-hidden rounded-2xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900/60">
        <div className="flex items-center justify-between border-b border-zinc-200/80 px-4 py-3 dark:border-zinc-800">
          <h3 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">最近抓取与导入任务日志</h3>
          <button
            onClick={load}
            className="inline-flex items-center gap-1 text-xs text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-200"
          >
            <RefreshCw className="h-3 w-3" /> 刷新
          </button>
        </div>
        {runs.length === 0 ? (
          <div className="p-8 text-center text-xs text-zinc-500">暂无运行记录</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-50 text-[11px] text-zinc-500 dark:bg-zinc-950/60">
                <tr>
                  <th className="px-4 py-2 font-medium">#</th>
                  <th className="px-4 py-2 font-medium">触发方式</th>
                  <th className="px-4 py-2 font-medium">状态</th>
                  <th className="px-4 py-2 font-medium">抓取 / 新增 / 更新</th>
                  <th className="px-4 py-2 font-medium">开始时间</th>
                  <th className="px-4 py-2 font-medium">完成时间</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td className="font-mono-num px-4 py-2 text-zinc-500">{r.id}</td>
                    <td className="px-4 py-2 font-medium text-zinc-800 dark:text-zinc-200">{r.trigger}</td>
                    <td className="px-4 py-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          r.status === 'completed'
                            ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                            : r.status === 'partial'
                              ? 'bg-amber-500/12 text-amber-700 dark:text-amber-300'
                              : r.status === 'running'
                                ? 'bg-sky-500/12 text-sky-700 dark:text-sky-300'
                                : 'bg-rose-500/12 text-rose-700 dark:text-rose-300'
                        }`}
                      >
                        {r.status === 'completed' && <CheckCircle2 className="h-3 w-3" />}
                        {r.status}
                      </span>
                    </td>
                    <td className="font-mono-num px-4 py-2 text-zinc-700 dark:text-zinc-300">
                      {r.total_fetched} / <span className="text-emerald-600 dark:text-emerald-400">+{r.total_new}</span> /{' '}
                      {r.total_updated}
                    </td>
                    <td className="font-mono-num px-4 py-2 text-zinc-500">{formatDateTime(r.started_at)}</td>
                    <td className="font-mono-num px-4 py-2 text-zinc-500">{formatDateTime(r.finished_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Add Source Modal */}
      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-black/55 backdrop-blur-[2px]" onClick={() => setShowAdd(false)} />
          <div className="relative z-10 w-full max-w-lg rounded-2xl border border-zinc-200 bg-white p-5 shadow-2xl dark:border-zinc-800 dark:bg-zinc-950">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-base font-semibold text-zinc-950 dark:text-zinc-50">新增监控数据源</h3>
              <button onClick={() => setShowAdd(false)} className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <label className="text-zinc-500">
                  平台
                  <select
                    value={newPlatform}
                    onChange={(e) => {
                      setNewPlatform(e.target.value as Platform);
                      setNewConfigValue('');
                    }}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-2 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  >
                    <option value="x">X · OpenCLI 搜索</option>
                    <option value="youtube">YouTube 频道 RSS</option>
                    <option value="rss">通用 RSS / Atom</option>
                    <option value="reddit">Reddit Subreddit</option>
                    <option value="github">GitHub Trending 语言</option>
                    <option value="hackernews">Hacker News</option>
                  </select>
                </label>
                <label className="text-zinc-500">
                  垂类标签
                  <select
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value as Category)}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-2 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  >
                    {(Object.keys(CATEGORY_LABELS) as Category[]).map((c) => (
                      <option key={c} value={c}>
                        {CATEGORY_LABELS[c]}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {newPlatform === 'youtube' && (
                <div className="rounded-xl border border-sky-500/25 bg-sky-500/[0.05] p-3">
                  <div className="mb-1.5 font-medium text-sky-700 dark:text-sky-300">
                    粘贴 YouTube 频道链接或 @handle 一键解析 Channel ID
                  </div>
                  <div className="flex gap-2">
                    <input
                      value={ytInput}
                      onChange={(e) => setYtInput(e.target.value)}
                      placeholder="https://www.youtube.com/@Fireship 或 @3blue1brown"
                      className="flex-1 rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                    />
                    <button
                      onClick={resolveYt}
                      disabled={resolvingYt || !ytInput.trim()}
                      className="inline-flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
                    >
                      {resolvingYt ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
                      解析
                    </button>
                  </div>
                </div>
              )}

              <label className="block text-zinc-500">
                {newPlatform === 'youtube'
                  ? 'YouTube Channel ID (UC...)'
                  : newPlatform === 'rss'
                    ? 'RSS / Atom URL'
                    : newPlatform === 'reddit'
                      ? 'Subreddit 名称（不含 r/）'
                      : newPlatform === 'github'
                        ? '编程语言（如 go、python，留空表示全站）'
                        : newPlatform === 'x' ? 'X 搜索词（自动限定近 24 小时）' : 'Feed 类型 (front_page / show_hn)'}
                <input
                  value={newConfigValue}
                  onChange={(e) => setNewConfigValue(e.target.value)}
                  placeholder={
                    newPlatform === 'youtube'
                      ? 'UC...'
                      : newPlatform === 'rss'
                        ? 'https://example.com/feed.xml'
                        : newPlatform === 'reddit'
                          ? 'LocalLLaMA'
                          : newPlatform === 'github'
                            ? 'go'
                            : newPlatform === 'x' ? 'from:OpenAI OR "Claude Code"' : 'front_page'
                  }
                  className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-2 font-mono text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                />
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="text-zinc-500">
                  显示名称
                  <input
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="例如：3Blue1Brown"
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-2 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>
                <label className="text-zinc-500">
                  唯一 ID (小写字母/数字/-)
                  <input
                    value={newId}
                    onChange={(e) => setNewId(e.target.value)}
                    placeholder="例如：yt-3blue1brown"
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-2 font-mono text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  onClick={() => setShowAdd(false)}
                  className="rounded-lg border border-zinc-200 px-3.5 py-2 font-medium text-zinc-600 dark:border-zinc-800 dark:text-zinc-300"
                >
                  取消
                </button>
                <button
                  onClick={createSource}
                  disabled={creating || !newId.trim() || !newName.trim()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-2 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
                >
                  {creating && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  确认添加
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
