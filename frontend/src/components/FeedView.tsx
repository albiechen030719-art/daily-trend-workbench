import { useEffect, useRef, useState } from 'react';
import {
  Bookmark,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Eye,
  EyeOff,
  Flame,
  Layers,
  Loader2,
  Search,
  Sparkles,
  Star,
  TrendingUp,
  X,
} from 'lucide-react';
import {
  CATEGORY_LABELS,
  METRIC_LABELS,
  PLATFORM_META,
  TREND_STATE_META,
  WORKBENCH_STATUS_META,
  formatNumber,
  formatRelativeTime,
} from '../lib/format';
import type {
  Category,
  ItemsResponse,
  OverviewResponse,
  Platform,
  SortMode,
  TopicCluster,
  TrendItem,
  TrendState,
  WorkbenchStatus,
} from '../types';
import { KeywordTrendCard } from './KeywordTrendCard';

const PLATFORMS: Platform[] = ['x', 'youtube', 'hackernews', 'github', 'rss', 'reddit'];
const CATEGORIES: Category[] = ['ai', 'tech', 'productivity', 'opensource'];

interface Props {
  overview: OverviewResponse | null;
  itemsData: ItemsResponse | null;
  clusters: TopicCluster[];
  loading: boolean;
  date: string;
  days: number;
  platform: Platform | '';
  category: Category | '';
  trendState: TrendState | '';
  clusterId: number | null;
  sort: SortMode;
  query: string;
  includeMuted: boolean;
  page: number;
  focusedIndex: number;
  searchInputRef?: React.RefObject<HTMLInputElement | null>;
  aiConfigured: boolean;
  batchSummarizing: boolean;
  onDateChange: (d: string) => void;
  onDaysChange: (days: number) => void;
  onPlatformChange: (p: Platform | '') => void;
  onCategoryChange: (c: Category | '') => void;
  onTrendStateChange: (s: TrendState | '') => void;
  onClusterChange: (id: number | null) => void;
  onSortChange: (s: SortMode) => void;
  onQueryChange: (q: string) => void;
  onIncludeMutedChange: (v: boolean) => void;
  onPageChange: (p: number) => void;
  onFocusIndexChange: (idx: number) => void;
  onSelectItem: (id: number) => void;
  onQuickPatch: (id: number, patch: Partial<{ starred: boolean; workbench_status: WorkbenchStatus }>) => void;
  onOpenMuseImport: () => void;
  onBatchSummarize: () => void;
}

export function FeedView({
  overview,
  itemsData,
  clusters,
  loading,
  date,
  days,
  platform,
  category,
  trendState,
  clusterId,
  sort,
  query,
  includeMuted,
  page,
  focusedIndex,
  searchInputRef,
  aiConfigured,
  batchSummarizing,
  onDateChange,
  onDaysChange,
  onPlatformChange,
  onCategoryChange,
  onTrendStateChange,
  onClusterChange,
  onSortChange,
  onQueryChange,
  onIncludeMutedChange,
  onPageChange,
  onFocusIndexChange,
  onSelectItem,
  onQuickPatch,
  onOpenMuseImport,
  onBatchSummarize,
}: Props) {
  const [trendOpen, setTrendOpen] = useState(false);
  const rowRefs = useRef<Array<HTMLElement | null>>([]);
  const activeCluster = clusterId ? clusters.find((c) => c.id === clusterId) : null;

  useEffect(() => {
    if (focusedIndex >= 0 && rowRefs.current[focusedIndex]) {
      rowRefs.current[focusedIndex]?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
    }
  }, [focusedIndex]);

  return (
    <div className="space-y-5">
      {/* KPI Strip — Editorial Porcelain White */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <div className="surface-card rounded-2xl p-4 transition hover:border-slate-300/90 dark:hover:border-zinc-700">
          <div className="text-xs font-medium text-slate-500 dark:text-zinc-400">窗口期收录动态</div>
          <div className="font-mono-num mt-1.5 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 dark:text-zinc-50">
              {overview ? overview.total : '—'}
            </span>
            {overview && (
              <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-semibold text-sky-600 dark:bg-sky-500/15 dark:text-sky-300">
                NEW {overview.new}
              </span>
            )}
          </div>
        </div>

        <div className="surface-card rounded-2xl p-4 transition hover:border-sky-300/80 dark:hover:border-sky-500/40">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-zinc-400">
            <span className="flex h-5 w-5 items-center justify-center rounded-md bg-sky-500/10 text-sky-600 dark:text-sky-400">
              <Layers className="h-3 w-3" />
            </span>
            跨平台共振主题
          </div>
          <div className="font-mono-num mt-1.5 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 dark:text-zinc-50">
              {overview ? overview.cross_platform_count : '—'}
            </span>
            <span className="text-xs text-slate-400 dark:text-zinc-500">≥2 平台热议</span>
          </div>
        </div>

        <div className="surface-card rounded-2xl p-4 transition hover:border-rose-300/80 dark:hover:border-rose-500/40">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-zinc-400">
            <span className="flex h-5 w-5 items-center justify-center rounded-md bg-rose-500/10 text-rose-600 dark:text-rose-400">
              <TrendingUp className="h-3 w-3" />
            </span>
            持续升温 (RISING)
          </div>
          <div className="font-mono-num mt-1.5 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 dark:text-zinc-50">
              {overview ? overview.rising : '—'}
            </span>
            <span className="text-xs text-slate-400 dark:text-zinc-500">互动走高</span>
          </div>
        </div>

        <div className="surface-card rounded-2xl p-4 transition hover:border-amber-300/80 dark:hover:border-amber-500/40">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-zinc-400">
            <span className="flex h-5 w-5 items-center justify-center rounded-md bg-amber-500/12 text-amber-600 dark:text-amber-400">
              <Bookmark className="h-3 w-3" />
            </span>
            选题池沉淀
          </div>
          <div className="font-mono-num mt-1.5 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 dark:text-zinc-50">
              {overview
                ? (overview.workbench_totals?.interested || 0) +
                  (overview.workbench_totals?.drafting || 0)
                : '—'}
            </span>
            <span className="text-xs text-slate-400 dark:text-zinc-500">
              星标 {overview?.workbench_totals?.starred || 0}
            </span>
          </div>
        </div>

        <button
          onClick={onOpenMuseImport}
          className="group col-span-2 rounded-2xl border border-sky-200/90 bg-gradient-to-br from-sky-50/90 via-white to-indigo-50/70 p-4 text-left shadow-xs transition hover:border-sky-400/80 hover:shadow-md dark:border-sky-500/30 dark:from-sky-950/40 dark:via-zinc-900/80 dark:to-indigo-950/30 lg:col-span-1"
        >
          <div className="flex items-center justify-between text-xs font-semibold text-sky-700 dark:text-sky-300">
            <span className="flex items-center gap-1.5">
              <Sparkles className="h-3.5 w-3.5" />
              Muse 投喂通道
            </span>
            <span className="text-[11px] opacity-75 transition group-hover:translate-x-0.5 group-hover:opacity-100">
              导入 →
            </span>
          </div>
          <div className="mt-2 text-xs text-slate-600 dark:text-zinc-300">
            {overview?.muse_last_ingest_at ? (
              <>
                <span className="font-mono-num font-bold text-slate-900 dark:text-zinc-100">
                  {overview.muse_item_count_24h}
                </span>{' '}
                条/24h · {formatRelativeTime(overview.muse_last_ingest_at)}
              </>
            ) : (
              '粘贴 JSON 或丢进 inbox/'
            )}
          </div>
        </button>
      </div>

      {/* Cross-Platform Resonance Spotlight Hero */}
      {clusters.length > 0 && (
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-slate-600 dark:text-zinc-400">
              <Flame className="h-3.5 w-3.5 text-amber-500" />
              跨平台共振爆点（点击卡片聚焦）
            </h2>
            {clusterId !== null && (
              <button
                onClick={() => onClusterChange(null)}
                className="inline-flex items-center gap-1 text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
              >
                清除主题聚焦 <X className="h-3 w-3" />
              </button>
            )}
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {clusters.slice(0, 6).map((c) => {
              const selected = clusterId === c.id;
              return (
                <button
                  key={c.id}
                  onClick={() => onClusterChange(selected ? null : c.id)}
                  className={`flex flex-col justify-between rounded-2xl border p-4 text-left transition ${
                    selected
                      ? 'border-sky-400 bg-sky-50/90 ring-2 ring-sky-400/30 dark:border-sky-500 dark:bg-sky-950/35'
                      : 'surface-card hover:-translate-y-0.5 hover:border-sky-300/90 dark:hover:border-sky-500/50'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap gap-1">
                        {c.platforms.map((p) => (
                          <span
                            key={p}
                            className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${PLATFORM_META[p].badge}`}
                          >
                            {PLATFORM_META[p].short}
                          </span>
                        ))}
                      </div>
                      <span className="font-mono-num rounded-full bg-amber-50 px-2 py-0.5 text-xs font-bold text-amber-700 dark:bg-amber-500/15 dark:text-amber-300">
                        {c.cluster_score.toFixed(0)}
                      </span>
                    </div>
                    <p className="mt-2.5 line-clamp-2 text-sm font-semibold leading-snug text-slate-900 dark:text-zinc-100">
                      {c.title}
                    </p>
                  </div>
                  <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2 text-[11px] text-slate-500 dark:border-zinc-800/80 dark:text-zinc-400">
                    <span>
                      {c.platform_count} 个平台 · {c.item_count} 条关联动态
                    </span>
                    <span className="font-mono-num">{c.day_bucket}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Optional Keyword Trend Analytics Panel */}
      <KeywordTrendCard
        open={trendOpen}
        initialQuery={query}
        onClose={() => setTrendOpen(false)}
        onApplySearch={(q) => onQueryChange(q)}
      />

      {/* Filter Bar */}
      <div className="surface-card space-y-3 rounded-2xl p-4">
        <div className="flex flex-wrap items-center gap-2.5">
          {/* Search */}
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              ref={searchInputRef}
              value={query}
              onChange={(e) => onQueryChange(e.target.value)}
              placeholder="全文检索中英文关键词、作者、仓库名、笔记…（按 / 聚焦）"
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 py-1.5 pr-8 pl-8 text-xs text-slate-900 outline-none transition focus:border-sky-400 focus:bg-white focus:ring-2 focus:ring-sky-500/15 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
            />
            {query && (
              <button
                onClick={() => onQueryChange('')}
                className="absolute top-1/2 right-2.5 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                aria-label="清空搜索"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          {/* Time Range */}
          <div className="flex items-center rounded-xl border border-slate-200 bg-slate-50/80 p-0.5 dark:border-zinc-800 dark:bg-zinc-950">
            {[
              { label: '今日', value: 1 },
              { label: '近3天', value: 3 },
              { label: '近7天', value: 7 },
              { label: '全部', value: 0 },
            ].map((opt) => (
              <button
                key={opt.value}
                onClick={() => onDaysChange(opt.value)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                  days === opt.value
                    ? 'bg-white text-slate-900 shadow-xs dark:bg-zinc-800 dark:text-zinc-50'
                    : 'text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {days > 0 && (
            <input
              type="date"
              value={date}
              onChange={(e) => onDateChange(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200"
            />
          )}

          {/* Sort */}
          <select
            value={sort}
            onChange={(e) => onSortChange(e.target.value as SortMode)}
            className="rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200"
          >
            <option value="score">排序：综合热度</option>
            <option value="cross_platform">排序：跨平台共振</option>
            <option value="time">排序：最新发布</option>
            <option value="engagement">排序：原始互动量</option>
          </select>

          <button
            onClick={() => setTrendOpen((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium transition ${
              trendOpen
                ? 'border-sky-400 bg-sky-50 text-sky-700 dark:border-sky-500/50 dark:bg-sky-500/15 dark:text-sky-300'
                : 'border-slate-200 bg-white text-slate-600 hover:border-sky-300 hover:text-sky-700 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-300'
            }`}
          >
            <TrendingUp className="h-3.5 w-3.5" />
            热度走势
          </button>

          {aiConfigured && (
            <button
              onClick={onBatchSummarize}
              disabled={batchSummarizing}
              className="inline-flex items-center gap-1 rounded-xl border border-amber-300/80 bg-amber-50/80 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100/80 disabled:opacity-50 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
            >
              {batchSummarizing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              批量 AI 提炼
            </button>
          )}
        </div>

        {/* Platform + Category + TrendState Chips */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => onPlatformChange('')}
            className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
              platform === ''
                ? 'border-slate-900 bg-slate-900 text-white shadow-2xs dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-950'
                : 'border-slate-200 bg-white/80 text-slate-600 hover:border-slate-300 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400'
            }`}
          >
            全部平台
          </button>
          {PLATFORMS.map((p) => {
            const active = platform === p;
            const count = overview?.by_platform?.[p] ?? 0;
            return (
              <button
                key={p}
                onClick={() => onPlatformChange(active ? '' : p)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                  active
                    ? PLATFORM_META[p].badge + ' ring-1 ring-current/30'
                    : 'border-slate-200 bg-white/80 text-slate-600 hover:border-slate-300 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400'
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${PLATFORM_META[p].dot}`} />
                {PLATFORM_META[p].label}
                <span className="font-mono-num text-[10px] opacity-70">{count}</span>
              </button>
            );
          })}

          <span className="mx-1 h-4 w-px bg-slate-200 dark:bg-zinc-800" />

          {CATEGORIES.map((c) => {
            const active = category === c;
            const count = overview?.by_category?.[c];
            return (
              <button
                key={c}
                onClick={() => onCategoryChange(active ? '' : c)}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs transition ${
                  active
                    ? 'border-sky-400/70 bg-sky-50 font-semibold text-sky-700 dark:border-sky-500/40 dark:bg-sky-500/15 dark:text-sky-300'
                    : 'border-slate-200 bg-white/80 text-slate-600 hover:border-slate-300 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400'
                }`}
              >
                {CATEGORY_LABELS[c]}
                {count !== undefined && (
                  <span className="font-mono-num text-[10px] opacity-65">{count}</span>
                )}
              </button>
            );
          })}

          <span className="mx-1 h-4 w-px bg-slate-200 dark:bg-zinc-800" />

          {(['new', 'rising'] as TrendState[]).map((st) => {
            const active = trendState === st;
            return (
              <button
                key={st}
                onClick={() => onTrendStateChange(active ? '' : st)}
                className={`rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${
                  active
                    ? TREND_STATE_META[st].pill
                    : 'border-slate-200 bg-white/80 text-slate-500 hover:border-slate-300 dark:border-zinc-800 dark:bg-zinc-900'
                }`}
              >
                {TREND_STATE_META[st].label}
              </button>
            );
          })}
        </div>

        {/* Active Cluster Banner */}
        {clusterId !== null && (
          <div className="flex items-center justify-between rounded-xl border border-sky-200 bg-sky-50/90 px-3 py-1.5 text-xs text-sky-800 dark:border-sky-500/30 dark:bg-sky-500/10 dark:text-sky-300">
            <span>
              正在聚焦共振主题：{activeCluster ? activeCluster.title : `#${clusterId}`}
            </span>
            <button onClick={() => onClusterChange(null)} className="font-semibold hover:underline">
              清除主题聚焦
            </button>
          </div>
        )}

        {/* Muted Notice Banner */}
        {((itemsData?.muted_hidden || 0) > 0 || includeMuted) && (
          <div className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50/90 px-3 py-1.5 text-xs text-slate-600 dark:border-zinc-800 dark:bg-zinc-900/70 dark:text-zinc-400">
            <span>
              {includeMuted
                ? '当前已展开显示静音降噪词命中的条目'
                : `已按静音词自动降噪隐藏 ${itemsData?.muted_hidden || 0} 条热点`}
            </span>
            <button
              onClick={() => onIncludeMutedChange(!includeMuted)}
              className="inline-flex items-center gap-1 font-medium text-sky-600 hover:underline dark:text-sky-400"
            >
              {includeMuted ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {includeMuted ? '重新隐藏' : '临时显示全部'}
            </button>
          </div>
        )}
      </div>

      {/* Items List */}
      <div className="space-y-2.5">
        {loading && !itemsData ? (
          <div className="flex h-44 items-center justify-center text-sm text-slate-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-sky-500" />
            正在加载热点…
          </div>
        ) : !itemsData || itemsData.items.length === 0 ? (
          <div className="surface-card rounded-2xl border-dashed p-12 text-center">
            <p className="text-sm font-medium text-slate-700 dark:text-zinc-300">当前筛选条件下暂无热点数据</p>
            <p className="mt-1 text-xs text-slate-500">
              可以点击右上角「立即抓取」拉取各平台最新内容，或点击「导入 Muse (X/Reddit)」投喂热点，也可以切换为「近3天 / 全部」。
            </p>
          </div>
        ) : (
          itemsData.items.map((item, idx) => (
            <FeedRow
              key={item.id}
              item={item}
              focused={idx === focusedIndex}
              rowRef={(el) => {
                rowRefs.current[idx] = el;
              }}
              onSelect={() => {
                onFocusIndexChange(idx);
                onSelectItem(item.id);
              }}
              onQuickPatch={(patch) => onQuickPatch(item.id, patch)}
            />
          ))
        )}
      </div>

      {/* Pagination */}
      {itemsData && (itemsData.pages > 1 || page > 1) && (
        <div className="flex items-center justify-between pt-2 text-xs text-slate-500">
          <span>
            共 <span className="font-mono-num font-semibold text-slate-800 dark:text-zinc-200">{itemsData.total}</span>{' '}
            条 · 第 {itemsData.page} / {Math.max(1, itemsData.pages)} 页
          </span>
          <div className="flex items-center gap-1.5">
            <button
              disabled={page <= 1}
              onClick={() => onPageChange(Math.max(1, page - 1))}
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300"
            >
              <ChevronLeft className="h-3.5 w-3.5" /> 上一页
            </button>
            <button
              disabled={page >= itemsData.pages}
              onClick={() => onPageChange(page + 1)}
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300"
            >
              下一页 <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function FeedRow({
  item,
  focused,
  rowRef,
  onSelect,
  onQuickPatch,
}: {
  item: TrendItem;
  focused: boolean;
  rowRef: (el: HTMLElement | null) => void;
  onSelect: () => void;
  onQuickPatch: (patch: Partial<{ starred: boolean; workbench_status: WorkbenchStatus }>) => void;
}) {
  const pm = PLATFORM_META[item.platform];
  const tm = TREND_STATE_META[item.trend_state];
  const topMetrics = Object.entries(item.metrics || {})
    .filter(([, v]) => Number(v) > 0)
    .slice(0, 3);
  const topics = item.topics && item.topics.length > 0 ? item.topics : [item.category];
  const highHeat = item.score_final >= 70;

  return (
    <article
      ref={rowRef}
      onClick={onSelect}
      data-focused={focused ? 'true' : undefined}
      className={`group flex cursor-pointer items-start gap-3.5 rounded-2xl px-4 py-3.5 transition-all ${
        focused
          ? 'border border-sky-400 bg-sky-50/75 ring-2 ring-sky-400/50 dark:border-sky-500 dark:bg-sky-950/30'
          : 'surface-card hover:-translate-y-[1px] hover:border-sky-300/90 dark:hover:border-sky-500/45'
      }`}
    >
      {/* Score Pill */}
      <div
        className={`flex w-12 shrink-0 flex-col items-center rounded-xl border py-1.5 ${
          highHeat
            ? 'border-amber-200/90 bg-gradient-to-b from-amber-50 to-orange-50/70 text-amber-800 dark:border-amber-500/30 dark:from-amber-500/15 dark:to-orange-500/10 dark:text-amber-300'
            : 'border-slate-200/80 bg-slate-50/90 text-slate-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200'
        }`}
      >
        <span className="font-mono-num text-sm font-bold">{item.score_final.toFixed(0)}</span>
        <span className="text-[10px] opacity-65">热度</span>
      </div>

      {/* Main Content */}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className={`rounded-md border px-1.5 py-0.2 text-[10px] font-semibold ${pm.badge}`}>
            {pm.label}
          </span>
          <span className="text-[11px] text-slate-500 dark:text-zinc-400">{item.source_name}</span>
          {item.trend_state !== 'steady' && (
            <span className={`rounded-md border px-1.5 py-0.2 text-[10px] font-semibold ${tm.pill}`}>
              {tm.label}
            </span>
          )}
          {item.cluster_platform_count > 1 && (
            <span className="inline-flex items-center gap-0.5 rounded-md bg-sky-500/12 px-1.5 py-0.2 text-[10px] font-semibold text-sky-700 dark:text-sky-300">
              <Layers className="h-2.5 w-2.5" />
              {item.cluster_platform_count} 平台共振
            </span>
          )}
          {item.workbench_status !== 'inbox' && (
            <span
              className={`rounded-md border px-1.5 py-0.2 text-[10px] font-medium ${WORKBENCH_STATUS_META[item.workbench_status].pill}`}
            >
              {WORKBENCH_STATUS_META[item.workbench_status].label}
            </span>
          )}
          <span className="ml-auto text-[11px] text-slate-400">{formatRelativeTime(item.published_at)}</span>
        </div>

        <h3 className="mt-1.5 text-[15px] font-semibold leading-snug text-slate-900 group-hover:text-sky-600 dark:text-zinc-100 dark:group-hover:text-sky-400">
          {item.title_zh || item.title}
        </h3>
        {item.title_zh && item.title_zh !== item.title && (
          <p className="mt-0.5 truncate text-xs text-slate-500 dark:text-zinc-400">{item.title}</p>
        )}
        {(item.summary || item.content_snippet) && (
          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-slate-600 dark:text-zinc-400">
            {item.summary || item.content_snippet}
          </p>
        )}

        {/* Topics + Auto Tags + Metrics + Quick Actions */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-zinc-400">
            <div className="flex flex-wrap items-center gap-1">
              {topics.map((tp) => (
                <span
                  key={tp}
                  className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium ${
                    tp === 'ai'
                      ? 'bg-sky-50 text-sky-700 dark:bg-sky-500/12 dark:text-sky-300'
                      : 'bg-slate-100 text-slate-600 dark:bg-zinc-800 dark:text-zinc-300'
                  }`}
                >
                  {CATEGORY_LABELS[tp]}
                </span>
              ))}
              {(item.tags || []).slice(0, 2).map((tag) => (
                <span
                  key={tag}
                  className="rounded-md border border-slate-200/80 bg-white px-1.5 py-0.5 text-[10px] text-slate-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
                >
                  #{tag}
                </span>
              ))}
            </div>
            {item.author && <span className="max-w-[130px] truncate">{item.author}</span>}
            {topMetrics.map(([k, v]) => (
              <span key={k} className="font-mono-num">
                {METRIC_LABELS[k] || k}{' '}
                <strong className="text-slate-700 dark:text-zinc-300">{formatNumber(v)}</strong>
              </span>
            ))}
          </div>

          <div
            className="flex items-center gap-1"
            onClick={(e) => {
              e.stopPropagation();
            }}
          >
            <button
              onClick={() => onQuickPatch({ starred: !item.starred })}
              title={item.starred ? '取消星标 (S)' : '加星标 (S)'}
              className={`rounded-lg p-1.5 transition ${
                item.starred
                  ? 'text-amber-500 hover:bg-amber-50'
                  : 'text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-zinc-800'
              }`}
            >
              <Star className={`h-3.5 w-3.5 ${item.starred ? 'fill-current' : ''}`} />
            </button>
            <button
              onClick={() =>
                onQuickPatch({
                  workbench_status: item.workbench_status === 'interested' ? 'drafting' : 'interested',
                })
              }
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-sky-400 hover:text-sky-700 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-300 dark:hover:text-sky-400"
            >
              {item.workbench_status === 'interested' ? '→ 待创作' : '+ 感兴趣'}
            </button>
            {item.canonical_url && (
              <a
                href={item.canonical_url}
                target="_blank"
                rel="noreferrer"
                title="新标签打开原文"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}
