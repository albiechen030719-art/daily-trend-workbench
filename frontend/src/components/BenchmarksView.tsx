import { useCallback, useEffect, useState } from 'react';
import {
  Check,
  Compass,
  Copy,
  ExternalLink,
  Flame,
  Loader2,
  Plus,
  Radar,
  Search,
  Sparkles,
  Star,
  Target,
  Upload,
  Youtube,
} from 'lucide-react';
import { api } from '../api';
import { formatNumber } from '../lib/format';
import type {
  BenchmarkAccount,
  BenchmarkListResponse,
  BenchmarkNiche,
  BenchmarkOverviewResponse,
  BenchmarkPlatform,
  BenchmarkSort,
  BenchmarkStatus,
} from '../types';
import {
  BENCHMARK_FORMAT_LABELS,
  BENCHMARK_NICHE_LABELS,
  BENCHMARK_PLATFORM_META,
  BENCHMARK_STATUS_META,
  BenchmarkDetailDrawer,
} from './BenchmarkDetailDrawer';
import { BenchmarkImportModal } from './BenchmarkImportModal';

interface Props {
  aiConfigured: boolean;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
  onOverviewChange?: (ov: BenchmarkOverviewResponse) => void;
}

type FollowerBand = 'all' | 'sweet' | 'early' | 'large';

export function BenchmarksView({ aiConfigured, onToast, onOverviewChange }: Props) {
  const [overview, setOverview] = useState<BenchmarkOverviewResponse | null>(null);
  const [listData, setListData] = useState<BenchmarkListResponse | null>(null);
  const [loading, setLoading] = useState(false);

  // Filters
  const [platform, setPlatform] = useState<BenchmarkPlatform | ''>('');
  const [niche, setNiche] = useState<BenchmarkNiche | ''>('');
  const [status, setStatus] = useState<BenchmarkStatus | ''>('');
  const [followerBand, setFollowerBand] = useState<FollowerBand>('all');
  const [starredOnly, setStarredOnly] = useState(false);
  const [sort, setSort] = useState<BenchmarkSort>('dark_horse');
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [page, setPage] = useState(1);
  const [refreshKey, setRefreshKey] = useState(0);

  // YouTube Discovery Radar
  const [ytQuery, setYtQuery] = useState('AI 工具 效率 口播');
  const [ytMin, setYtMin] = useState('5000');
  const [ytMax, setYtMax] = useState('100000');
  const [discovering, setDiscovering] = useState(false);

  const [cliQuery, setCliQuery] = useState('AI工具');
  const [scanning, setScanning] = useState<'xiaohongshu' | 'douyin' | null>(null);
  const [cliReport, setCliReport] = useState('');

  const scanOpenCLI = async (site: 'xiaohongshu' | 'douyin') => {
    setScanning(site);
    setCliReport('');
    try {
      const r = await api.discoverOpenCLI(site, cliQuery.trim());
      const label = site === 'douyin' ? '抖音视频' : '小红书用户';
      setCliReport(`${label}扫描 ${r.scanned} 条，新增 ${r.added} 个账号，更新 ${r.updated} 个，作品 ${r.posts} 条。${r.warning}`);
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setCliReport(err instanceof Error ? err.message : 'OpenCLI 采集失败');
    } finally {
      setScanning(null);
    }
  };

  // Modals & Drawer
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importMode, setImportMode] = useState<'batch' | 'manual' | 'youtube'>('batch');
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(query), 220);
    return () => clearTimeout(t);
  }, [query]);

  useEffect(() => {
    setPage(1);
  }, [platform, niche, status, followerBand, starredOnly, sort, debouncedQuery]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const bandParams =
        followerBand === 'sweet'
          ? { sweet_spot_only: true }
          : followerBand === 'early'
            ? { min_followers: 1, max_followers: 4999 }
            : followerBand === 'large'
              ? { min_followers: 100001 }
              : {};
      const [ov, ls] = await Promise.all([
        api.benchmarksOverview(),
        api.benchmarkAccounts({
          platform,
          niche,
          status,
          starred: starredOnly ? true : undefined,
          ...bandParams,
          q: debouncedQuery,
          sort,
          page,
          page_size: 24,
        }),
      ]);
      setOverview(ov);
      onOverviewChange?.(ov);
      setListData(ls);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '加载对标账号失败', 'err');
    } finally {
      setLoading(false);
    }
  }, [
    platform,
    niche,
    status,
    followerBand,
    starredOnly,
    debouncedQuery,
    sort,
    page,
    onToast,
    onOverviewChange,
  ]);

  useEffect(() => {
    loadData();
  }, [loadData, refreshKey]);

  const handleYouTubeDiscover = async () => {
    if (!ytQuery.trim()) return;
    setDiscovering(true);
    try {
      const res = await api.discoverYouTubeBenchmarks({
        query: ytQuery.trim(),
        min_followers: parseInt(ytMin, 10) || 5000,
        max_followers: parseInt(ytMax, 10) || 100000,
        max_channels: 8,
      });
      setRefreshKey((k) => k + 1);
      if (res.imported > 0) {
        onToast(
          `YouTube 雷达完成：扫描 ${res.scanned} 个频道，命中 ${res.imported} 个目标区间黑马（新增 ${res.added}，更新 ${res.updated}，过滤区间外 ${res.skipped_outside_range} 个）`,
        );
      } else {
        onToast(
          `扫描了 ${res.scanned} 个频道，但未命中 ${ytMin}–${ytMax} 区间（区间外 ${res.skipped_outside_range} 个），可尝试换关键词或放宽上限`,
        );
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'YouTube 黑马发现失败', 'err');
    } finally {
      setDiscovering(false);
    }
  };

  const copyBenchmarkPrompt = async () => {
    try {
      const res = await api.benchmarksPrompt();
      await navigator.clipboard.writeText(res.prompt || res.doc);
      setCopiedPrompt(true);
      onToast('已复制「抖音 / 小红书 / YouTube 5k–10w 黑马采集提示词」');
      setTimeout(() => setCopiedPrompt(false), 2200);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '复制失败', 'err');
    }
  };

  const quickToggleStar = async (e: React.MouseEvent, acc: BenchmarkAccount) => {
    e.stopPropagation();
    try {
      const updated = await api.patchBenchmarkAccount(acc.id, { starred: !acc.starred });
      setListData((prev) =>
        prev
          ? { ...prev, accounts: prev.accounts.map((a) => (a.id === updated.id ? updated : a)) }
          : prev,
      );
      setRefreshKey((k) => k + 1);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '操作失败', 'err');
    }
  };

  const quickChangeStatus = async (
    e: React.ChangeEvent<HTMLSelectElement>,
    acc: BenchmarkAccount,
  ) => {
    e.stopPropagation();
    const next = e.target.value as BenchmarkStatus;
    try {
      const updated = await api.patchBenchmarkAccount(acc.id, { status: next });
      setListData((prev) =>
        prev
          ? { ...prev, accounts: prev.accounts.map((a) => (a.id === updated.id ? updated : a)) }
          : prev,
      );
      setRefreshKey((k) => k + 1);
      onToast(`已将「${acc.name}」设为「${BENCHMARK_STATUS_META[next].label}」`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '更新状态失败', 'err');
    }
  };

  const openSearchUrl = (targetPlatform: BenchmarkPlatform, kw: string) => {
    const encoded = encodeURIComponent(kw);
    const url =
      targetPlatform === 'xiaohongshu'
        ? `https://www.xiaohongshu.com/search_result?keyword=${encoded}&source=web_search_result_notes`
        : targetPlatform === 'douyin'
          ? `https://www.douyin.com/search/${encoded}?type=user`
          : `https://www.youtube.com/results?search_query=${encoded}&sp=EgIIBA%253D%253D`;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  const accounts = listData?.accounts || [];
  const presets = overview?.search_presets || [];

  return (
    <div className="space-y-5">
      {/* KPI Header Strip */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="surface-card rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-zinc-400">
            <span>对标账号库</span>
            <Target className="h-4 w-4 text-sky-500" />
          </div>
          <div className="font-mono-num mt-2 text-2xl font-bold text-slate-950 dark:text-zinc-50">
            {overview?.total ?? 0}
          </div>
          <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-500 dark:text-zinc-400">
            <span>抖音 {overview?.by_platform?.douyin ?? 0}</span>
            <span>· 小红书 {overview?.by_platform?.xiaohongshu ?? 0}</span>
            <span>· YT {overview?.by_platform?.youtube ?? 0}</span>
          </div>
        </div>

        <button
          onClick={() => setFollowerBand((b) => (b === 'sweet' ? 'all' : 'sweet'))}
          className={`surface-card rounded-2xl p-4 text-left transition ${
            followerBand === 'sweet'
              ? 'ring-2 ring-amber-400 dark:ring-amber-500'
              : 'hover:border-amber-300'
          }`}
        >
          <div className="flex items-center justify-between text-xs text-amber-700 dark:text-amber-300">
            <span className="font-semibold">5k–10w 黑马甜点区</span>
            <Flame className="h-4 w-4 text-amber-500" />
          </div>
          <div className="font-mono-num mt-2 text-2xl font-bold text-amber-700 dark:text-amber-200">
            {overview?.sweet_spot ?? 0}
          </div>
          <div className="mt-1 text-[11px] text-slate-500 dark:text-zinc-400">
            {followerBand === 'sweet' ? '已开启甜点区过滤（点击取消）' : '点击一键只看 5k–10w 起号黑马'}
          </div>
        </button>

        <button
          onClick={() => setStatus((s) => (s === 'core' ? '' : 'core'))}
          className={`surface-card rounded-2xl p-4 text-left transition ${
            status === 'core'
              ? 'ring-2 ring-sky-400 dark:ring-sky-500'
              : 'hover:border-sky-300'
          }`}
        >
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-zinc-400">
            <span>核心对标 / 重点观察</span>
            <Star className="h-4 w-4 text-amber-500" />
          </div>
          <div className="font-mono-num mt-2 text-2xl font-bold text-slate-950 dark:text-zinc-50">
            {overview?.core ?? 0}
            <span className="ml-1.5 text-sm font-medium text-slate-400">
              / {overview?.watching ?? 0}
            </span>
          </div>
          <div className="mt-1 text-[11px] text-slate-500 dark:text-zinc-400">
            {status === 'core' ? '当前仅显示核心对标' : '点击筛选已锁定的核心对标'}
          </div>
        </button>

        <div className="surface-card rounded-2xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-zinc-400">
            <span>收录爆款样本</span>
            <Sparkles className="h-4 w-4 text-emerald-500" />
          </div>
          <div className="font-mono-num mt-2 text-2xl font-bold text-slate-950 dark:text-zinc-50">
            {overview?.breakout_posts ?? 0}
            <span className="ml-1.5 text-sm font-medium text-slate-400">
              / {overview?.total_posts ?? 0}
            </span>
          </div>
          <div className="mt-1 text-[11px] text-slate-500 dark:text-zinc-400">
            待翻拍选题 {overview?.saved_ideas ?? 0} 条
          </div>
        </div>
      </section>

      {/* Discovery Radar Panel */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: YouTube Automated Dark-Horse Discovery */}
        <div className="surface-card space-y-3 rounded-2xl p-4 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-500/12 text-rose-600 dark:text-rose-400">
                <Radar className="h-4 w-4" />
              </div>
              <div>
                <h2 className="text-sm font-bold text-slate-950 dark:text-zinc-50">
                  YouTube 黑马雷达（支持零 Key 自动发现）
                </h2>
                <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                  自动搜近期活跃视频 → 查订阅量与近 15 条视频播放 → 精准筛出 5k–10w 起号黑马
                </p>
              </div>
            </div>
            <button
              onClick={() => {
                setImportMode('youtube');
                setImportOpen(true);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50/70 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
            >
              <Youtube className="h-3.5 w-3.5" />
              收录指定频道
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={ytQuery}
              onChange={(e) => setYtQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleYouTubeDiscover();
              }}
              placeholder="输入关键词，例如：AI 工具 效率 口播 / Claude Code workflow"
              className="min-w-[200px] flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-400 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
            />
            <div className="flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-900">
              <span className="text-[11px] text-slate-400">粉丝</span>
              <input
                value={ytMin}
                onChange={(e) => setYtMin(e.target.value)}
                className="font-mono-num w-14 bg-transparent text-center text-xs focus:outline-none"
                title="最小粉丝数"
              />
              <span className="text-slate-400">–</span>
              <input
                value={ytMax}
                onChange={(e) => setYtMax(e.target.value)}
                className="font-mono-num w-16 bg-transparent text-center text-xs focus:outline-none"
                title="最大粉丝数"
              />
            </div>
            <button
              onClick={handleYouTubeDiscover}
              disabled={discovering || !ytQuery.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-950"
            >
              {discovering ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Radar className="h-3.5 w-3.5" />
              )}
              {discovering ? '扫描频道中…' : '扫描黑马'}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] text-slate-400">赛道推荐词：</span>
            {[
              'AI 工具 效率 口播',
              'AI 效率神器 工作流',
              'Claude Code Cursor 实战',
              'AI productivity workflow 2026',
              'AI Agent n8n automation',
            ].map((kw) => (
              <button
                key={kw}
                onClick={() => setYtQuery(kw)}
                className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] text-slate-600 transition hover:border-sky-300 hover:bg-sky-50 hover:text-sky-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
              >
                {kw}
              </button>
            ))}
          </div>
        </div>

        {/* Right: Douyin & Xiaohongshu Search Launchpad + AI Ingest */}
        <div className="surface-card flex flex-col justify-between space-y-3 rounded-2xl p-4 lg:col-span-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/12 text-sky-600 dark:text-sky-400">
                  <Compass className="h-4 w-4" />
                </div>
                <div>
                  <h2 className="text-sm font-bold text-slate-950 dark:text-zinc-50">
                    抖音与小红书 · OpenCLI
                  </h2>
                  <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                    请在装有 OpenCLI 扩展的 Chrome 中登录对应平台。
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
              <input value={cliQuery} onChange={(e) => setCliQuery(e.target.value)} maxLength={100}
                aria-label="OpenCLI 对标搜索词" placeholder="AI 口播、效率工具…"
                className="min-w-28 flex-1 rounded-xl border border-slate-200 bg-transparent px-3 py-2 dark:border-zinc-700" />
              {(['xiaohongshu', 'douyin'] as const).map((site) => (
                <button key={site} disabled={!!scanning || !cliQuery.trim()} onClick={() => scanOpenCLI(site)}
                  className="rounded-xl bg-sky-600 px-3 py-2 font-medium text-white disabled:opacity-50">
                  {scanning === site ? '采集中…' : site === 'douyin' ? '采集抖音' : '采集小红书'}
                </button>
              ))}
            </div>
            <p className="mt-2 text-[11px] text-slate-500 dark:text-zinc-400">
              小红书最多收录 3 个 5千–10万粉账号。抖音从前 3 条视频收录作者，粉丝数待核实。
            </p>
            {cliReport && <p role="status" className="mt-2 text-xs text-sky-700 dark:text-sky-300">{cliReport}</p>}
            <div className="mt-3 flex flex-wrap gap-1.5">
              {presets.slice(0, 4).map((p) => (
                <div
                  key={p.label}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200/80 bg-slate-50/80 px-2 py-1 text-[11px] dark:border-zinc-800 dark:bg-zinc-900/70"
                >
                  <span className="font-medium text-slate-700 dark:text-zinc-300">{p.label}</span>
                  <button
                    onClick={() => openSearchUrl('xiaohongshu', p.xiaohongshu)}
                    className="rounded bg-rose-500/12 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700 hover:bg-rose-500/20 dark:text-rose-300"
                    title={`在小红书搜索：${p.xiaohongshu}`}
                  >
                    小红书
                  </button>
                  <button
                    onClick={() => openSearchUrl('douyin', p.douyin)}
                    className="rounded bg-zinc-900/10 px-1.5 py-0.5 text-[10px] font-semibold text-zinc-800 hover:bg-zinc-900/20 dark:bg-zinc-100/15 dark:text-zinc-200"
                    title={`在抖音搜索：${p.douyin}`}
                  >
                    抖音
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button
              onClick={copyBenchmarkPrompt}
              className="inline-flex items-center gap-1.5 rounded-xl border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-700 hover:bg-sky-100 dark:border-sky-500/35 dark:bg-sky-500/12 dark:text-sky-300"
            >
              {copiedPrompt ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedPrompt ? '已复制提示词' : '复制采集提示词'}
            </button>
            <button
              onClick={() => {
                setImportMode('batch');
                setImportOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-700"
            >
              <Upload className="h-3.5 w-3.5" />
              批量导入
            </button>
            <button
              onClick={() => {
                setImportMode('manual');
                setImportOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
            >
              <Plus className="h-3.5 w-3.5" />
              录入账号
            </button>
          </div>
        </div>
      </section>

      {/* Filter Bar */}
      <section className="surface-card flex flex-wrap items-center justify-between gap-2.5 rounded-2xl p-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {/* Platform pills */}
          {(
            [
              { id: '', label: '全部平台' },
              { id: 'xiaohongshu', label: '小红书' },
              { id: 'douyin', label: '抖音' },
              { id: 'youtube', label: 'YouTube' },
            ] as const
          ).map((p) => (
            <button
              key={p.id || 'all'}
              onClick={() => setPlatform(p.id)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                platform === p.id
                  ? 'bg-slate-900 text-white dark:bg-zinc-100 dark:text-zinc-950'
                  : 'text-slate-600 hover:bg-slate-100 dark:text-zinc-400 dark:hover:bg-zinc-800'
              }`}
            >
              {p.label}
            </button>
          ))}

          <span className="mx-1 h-4 w-px bg-slate-200 dark:bg-zinc-800" />

          {/* Follower band */}
          <select
            value={followerBand}
            onChange={(e) => setFollowerBand(e.target.value as FollowerBand)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
          >
            <option value="all">全部体量</option>
            <option value="sweet">🎯 5k–10w 黑马甜点区</option>
            <option value="early">🌱 &lt;5k 早期潜力苗子</option>
            <option value="large">🏔 &gt;10w 进阶大号参考</option>
          </select>

          <select
            value={niche}
            onChange={(e) => setNiche(e.target.value as BenchmarkNiche | '')}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
          >
            <option value="">全部赛道</option>
            <option value="ai_tools">AI 效率工具</option>
            <option value="ai_talk">AI 口播拆解</option>
            <option value="productivity">科研 / 办公效率</option>
            <option value="ai_share">分享 AI 实战</option>
          </select>

          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as BenchmarkStatus | '')}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
          >
            <option value="">全部状态</option>
            <option value="candidate">候选发现</option>
            <option value="watching">重点观察</option>
            <option value="core">核心对标</option>
            <option value="studied">已拆解</option>
            <option value="rejected">已淘汰</option>
          </select>

          <button
            onClick={() => setStarredOnly((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
              starredOnly
                ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                : 'border-slate-200 bg-white text-slate-600 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400'
            }`}
          >
            <Star className={`h-3.5 w-3.5 ${starredOnly ? 'fill-current text-amber-500' : ''}`} />
            仅星标
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜昵称 / 简介 / 爆款标题…"
              className="w-48 rounded-lg border border-slate-200 bg-white py-1.5 pr-2.5 pl-8 text-xs text-slate-900 focus:border-sky-400 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
            />
          </div>

          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as BenchmarkSort)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
          >
            <option value="dark_horse">按黑马分排序</option>
            <option value="breakout">按爆款率排序</option>
            <option value="likes_ratio">按赞粉比排序</option>
            <option value="followers">按粉丝从低到高</option>
            <option value="recent">按最近活跃排序</option>
          </select>
        </div>
      </section>

      {/* Account Cards List */}
      {loading && accounts.length === 0 ? (
        <div className="surface-card flex items-center justify-center rounded-2xl py-16 text-xs text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          加载对标账号库…
        </div>
      ) : accounts.length === 0 ? (
        <div className="surface-card rounded-2xl px-6 py-14 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-500/12 text-sky-600 dark:text-sky-400">
            <Target className="h-6 w-6" />
          </div>
          <h3 className="mt-3 text-sm font-bold text-slate-900 dark:text-zinc-100">
            还没有符合条件的对标黑马账号
          </h3>
          <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-slate-500 dark:text-zinc-400">
            你可以直接点击上方「扫描黑马」自动发现 5k–10w 粉的 YouTube AI/效率频道，或者复制采集提示词让 Muse / AI 帮你整理抖音和小红书黑马清单，再一键导入！
          </p>
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            <button
              onClick={handleYouTubeDiscover}
              disabled={discovering}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 dark:bg-zinc-100 dark:text-zinc-950"
            >
              <Radar className="h-3.5 w-3.5" />
              先扫一批 YouTube 黑马
            </button>
            <button
              onClick={() => {
                setImportMode('batch');
                setImportOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-sky-200 bg-sky-50 px-4 py-2 text-xs font-semibold text-sky-700 hover:bg-sky-100 dark:border-sky-500/35 dark:bg-sky-500/12 dark:text-sky-300"
            >
              <Upload className="h-3.5 w-3.5" />
              批量导入抖音 / 小红书账号
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          {accounts.map((acc) => {
            const pMeta = BENCHMARK_PLATFORM_META[acc.platform];
            const scoreTone =
              acc.dark_horse_score >= 75
                ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                : acc.dark_horse_score >= 55
                  ? 'border-sky-200 bg-sky-50 text-sky-800 dark:border-sky-500/35 dark:bg-sky-500/12 dark:text-sky-300'
                  : 'border-slate-200 bg-slate-50 text-slate-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300';

            return (
              <article
                key={acc.id}
                onClick={() => setSelectedId(acc.id)}
                className="surface-card group cursor-pointer rounded-2xl p-4 transition hover:-translate-y-0.5 hover:border-sky-300/80 dark:hover:border-sky-500/40"
              >
                {/* Header */}
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold ${pMeta.badge}`}
                      >
                        {pMeta.label}
                      </span>
                      {acc.in_sweet_spot && (
                        <span className="rounded-md border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300">
                          5k–10w 黑马区
                        </span>
                      )}
                      <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600 dark:bg-zinc-800 dark:text-zinc-300">
                        {BENCHMARK_NICHE_LABELS[acc.niche]}
                      </span>
                      <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500 dark:bg-zinc-800 dark:text-zinc-400">
                        {BENCHMARK_FORMAT_LABELS[acc.content_format]}
                      </span>
                    </div>

                    <div className="mt-2 flex items-center gap-2">
                      <h3 className="truncate text-sm font-bold text-slate-950 group-hover:text-sky-700 dark:text-zinc-50 dark:group-hover:text-sky-400">
                        {acc.name}
                      </h3>
                      {acc.profile_url && (
                        <a
                          href={acc.profile_url}
                          target="_blank"
                          rel="noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          className="text-slate-400 hover:text-sky-600"
                          title="打开主页"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>

                    {acc.bio && (
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-slate-500 dark:text-zinc-400">
                        {acc.bio}
                      </p>
                    )}
                  </div>

                  {/* Dark horse score pill */}
                  <div className={`shrink-0 rounded-xl border px-3 py-1.5 text-center ${scoreTone}`}>
                    <div className="text-[10px] font-medium opacity-80">黑马分</div>
                    <div className="font-mono-num text-lg leading-tight font-bold">
                      {acc.dark_horse_score.toFixed(0)}
                    </div>
                  </div>
                </div>

                {/* Key Metrics Strip */}
                <div className="font-mono-num mt-3 grid grid-cols-3 gap-2 rounded-xl bg-slate-50/90 px-3 py-2 text-xs dark:bg-zinc-900/70">
                  <div>
                    <span className="text-[10px] text-slate-400">粉丝 </span>
                    <span className="font-semibold text-slate-900 dark:text-zinc-100">
                      {acc.followers ? formatNumber(acc.followers) : '待补'}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400">
                      {acc.platform === 'youtube' ? '播粉比 ' : '赞粉比 '}
                    </span>
                    <span className="font-semibold text-slate-900 dark:text-zinc-100">
                      {acc.platform === 'youtube'
                        ? `${acc.views_to_followers.toFixed(1)}x`
                        : `${acc.likes_to_followers.toFixed(1)}x`}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400">爆款率 </span>
                    <span className="font-semibold text-emerald-700 dark:text-emerald-400">
                      {acc.breakout_rate.toFixed(0)}%
                    </span>
                  </div>
                </div>

                {/* Reasons */}
                {acc.score_reasons.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1">
                    {acc.score_reasons.slice(0, 3).map((r) => (
                      <span
                        key={r}
                        className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-medium text-sky-700 dark:bg-sky-500/12 dark:text-sky-300"
                      >
                        {r}
                      </span>
                    ))}
                  </div>
                )}

                {/* Top 2 Posts Preview */}
                {acc.posts.length > 0 && (
                  <div className="mt-2.5 space-y-1 border-t border-slate-100 pt-2.5 dark:border-zinc-800/80">
                    {acc.posts.slice(0, 2).map((p) => (
                      <div key={p.id} className="flex items-center justify-between gap-2 text-[11px]">
                        <div className="flex min-w-0 items-center gap-1.5">
                          {p.is_breakout && (
                            <span className="shrink-0 rounded bg-rose-500/15 px-1 py-0 text-[10px] font-bold text-rose-600 dark:text-rose-300">
                              爆
                            </span>
                          )}
                          <span className="truncate text-slate-700 dark:text-zinc-300">
                            {p.title}
                          </span>
                        </div>
                        <span className="font-mono-num shrink-0 text-[10px] text-slate-400">
                          {p.views > 0
                            ? `${formatNumber(p.views)}播`
                            : p.likes > 0
                              ? `${formatNumber(p.likes)}赞`
                              : ''}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                {/* Card Footer Actions */}
                <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5 dark:border-zinc-800/80">
                  <div className="flex items-center gap-1.5">
                    <select
                      value={acc.status}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) => quickChangeStatus(e, acc)}
                      className={`rounded-lg border px-2 py-0.5 text-[11px] font-medium ${BENCHMARK_STATUS_META[acc.status].pill}`}
                    >
                      <option value="candidate">候选发现</option>
                      <option value="watching">重点观察</option>
                      <option value="core">核心对标</option>
                      <option value="studied">已拆解</option>
                      <option value="rejected">已淘汰</option>
                    </select>
                    {acc.analysis?.positioning && (
                      <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300">
                        已生成拆解卡
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={(e) => quickToggleStar(e, acc)}
                      className={`rounded-lg p-1 transition ${
                        acc.starred
                          ? 'text-amber-500'
                          : 'text-slate-300 hover:text-amber-500 dark:text-zinc-600'
                      }`}
                      title="星标"
                    >
                      <Star className={`h-3.5 w-3.5 ${acc.starred ? 'fill-current' : ''}`} />
                    </button>
                    <span className="text-[11px] font-medium text-sky-600 dark:text-sky-400">
                      拆解详情 →
                    </span>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      {listData && listData.pages > 1 && (
        <div className="flex items-center justify-center gap-2 pt-2">
          <button
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs disabled:opacity-40 dark:border-zinc-800 dark:bg-zinc-900"
          >
            上一页
          </button>
          <span className="font-mono-num text-xs text-slate-500">
            {page} / {listData.pages}
          </span>
          <button
            disabled={page >= listData.pages}
            onClick={() => setPage((p) => Math.min(listData.pages, p + 1))}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs disabled:opacity-40 dark:border-zinc-800 dark:bg-zinc-900"
          >
            下一页
          </button>
        </div>
      )}

      {/* Detail Drawer */}
      <BenchmarkDetailDrawer
        accountId={selectedId}
        aiConfigured={aiConfigured}
        onClose={() => setSelectedId(null)}
        onUpdated={(updated) => {
          setListData((prev) =>
            prev
              ? {
                  ...prev,
                  accounts: prev.accounts.map((a) => (a.id === updated.id ? updated : a)),
                }
              : prev,
          );
          setRefreshKey((k) => k + 1);
        }}
        onDeleted={(id) => {
          setListData((prev) =>
            prev ? { ...prev, accounts: prev.accounts.filter((a) => a.id !== id) } : prev,
          );
          setRefreshKey((k) => k + 1);
        }}
        onToast={onToast}
      />

      {/* Import / Manual / YouTube Add Modal */}
      <BenchmarkImportModal
        key={`${importOpen}-${importMode}`}
        open={importOpen}
        initialMode={importMode}
        onClose={() => setImportOpen(false)}
        onImported={() => setRefreshKey((k) => k + 1)}
        onToast={onToast}
      />
    </div>
  );
}
