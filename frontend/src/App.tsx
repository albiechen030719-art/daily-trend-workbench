import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Bookmark,
  FileText,
  Flame,
  Keyboard,
  LayoutGrid,
  Loader2,
  Moon,
  RefreshCw,
  Settings,
  Sparkles,
  Sun,
  Target,
} from 'lucide-react';
import { api } from './api';
import { BenchmarksView } from './components/BenchmarksView';
import { BoardView } from './components/BoardView';
import { BriefingView } from './components/BriefingView';
import { FeedView } from './components/FeedView';
import { ItemDetailDrawer } from './components/ItemDetailDrawer';
import { KanbanView } from './components/KanbanView';
import { MuseImportModal } from './components/MuseImportModal';
import { SettingsModal } from './components/SettingsModal';
import { ShortcutsModal } from './components/ShortcutsModal';
import { SourcesView } from './components/SourcesView';
import { WORKBENCH_STATUS_META, formatRelativeTime, todayLocalISO } from './lib/format';
import type {
  AiStatus,
  BoardResponse,
  Category,
  ItemsResponse,
  OverviewResponse,
  Platform,
  SortMode,
  TopicCluster,
  TrendItem,
  TrendState,
  ViewTab,
  WorkbenchStatus,
} from './types';

function isEditableElement(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const tag = el.tagName;
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
}

export default function App() {
  // Default to the editorial porcelain-white light theme unless user explicitly chose dark.
  const [dark, setDark] = useState<boolean>(() => localStorage.getItem('workbench-theme') === 'dark');
  const [tab, setTab] = useState<ViewTab>('feed');
  const [date, setDate] = useState(todayLocalISO());
  const [days, setDays] = useState<number>(3);
  const [boardDays, setBoardDays] = useState<number>(2);
  const [platform, setPlatform] = useState<Platform | ''>('');
  const [category, setCategory] = useState<Category | ''>('');
  const [trendState, setTrendState] = useState<TrendState | ''>('');
  const [clusterId, setClusterId] = useState<number | null>(null);
  const [sort, setSort] = useState<SortMode>('score');
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [includeMuted, setIncludeMuted] = useState(false);
  const [page, setPage] = useState(1);
  const [focusedIndex, setFocusedIndex] = useState(-1);

  const [aiStatus, setAiStatus] = useState<AiStatus>();
  const aiConfigured = aiStatus?.ai_configured ?? false;
  const [benchmarkSweetSpot, setBenchmarkSweetSpot] = useState(0);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [itemsData, setItemsData] = useState<ItemsResponse | null>(null);
  const [clusters, setClusters] = useState<TopicCluster[]>([]);
  const [board, setBoard] = useState<BoardResponse | null>(null);
  const [loadingFeed, setLoadingFeed] = useState(false);
  const [loadingBoard, setLoadingBoard] = useState(false);
  const [batchSummarizing, setBatchSummarizing] = useState(false);

  const [selectedItemId, setSelectedItemId] = useState<number | null>(null);
  const [museOpen, setMuseOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [activeRunId, setActiveRunId] = useState<number | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [toast, setToast] = useState<{ msg: string; tone: 'ok' | 'err' } | null>(null);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const fetchingNow = activeRunId !== null;

  const showToast = useCallback((msg: string, tone: 'ok' | 'err' = 'ok') => {
    setToast({ msg, tone });
    setTimeout(() => {
      setToast((curr) => (curr?.msg === msg ? null : curr));
    }, 3600);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    localStorage.setItem('workbench-theme', dark ? 'dark' : 'light');
  }, [dark]);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(query), 240);
    return () => clearTimeout(t);
  }, [query]);

  useEffect(() => {
    setPage(1);
    setFocusedIndex(-1);
  }, [date, days, platform, category, trendState, clusterId, sort, debouncedQuery, includeMuted]);

  useEffect(() => {
    setFocusedIndex(-1);
  }, [page]);

  // Clear stale cluster filter when changing date window
  useEffect(() => {
    setClusterId(null);
  }, [date, days]);

  // Initial health & running fetch detection
  useEffect(() => {
    api
      .health()
      .then(setAiStatus)
      .catch(() => {});
    api
      .fetchCurrent()
      .then((c) => {
        if (c.running && c.run) setActiveRunId(c.run.id);
      })
      .catch(() => {});
    api
      .benchmarksOverview()
      .then((ov) => setBenchmarkSweetSpot(ov.sweet_spot || 0))
      .catch(() => {});
  }, []);

  // Sequential polling of the exact fetch run ID with transient error retry
  useEffect(() => {
    if (activeRunId === null) return;
    let cancelled = false;
    let consecutiveErrors = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const poll = async () => {
      try {
        const run = await api.fetchRunById(activeRunId);
        if (cancelled) return;
        consecutiveErrors = 0;
        if (run.status !== 'running') {
          setActiveRunId(null);
          setRefreshKey((k) => k + 1);
          showToast(
            `抓取任务 #${run.id} 完成（${run.status}）：拉取 ${run.total_fetched} 条，新增 ${run.total_new} 条，更新 ${run.total_updated} 条`,
            run.status === 'failed' ? 'err' : 'ok',
          );
          return;
        }
      } catch {
        consecutiveErrors += 1;
        if (consecutiveErrors >= 5) {
          if (!cancelled) {
            setActiveRunId(null);
            showToast('抓取状态轮询连续失败，请在「数据源」页面查看任务日志', 'err');
          }
          return;
        }
      }
      if (!cancelled) {
        timer = setTimeout(poll, 2200);
      }
    };

    timer = setTimeout(poll, 1600);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [activeRunId, showToast]);

  // Load overview & clusters & items
  useEffect(() => {
    let cancelled = false;
    setLoadingFeed(true);
    const effectiveOverviewDays = days > 0 ? days : 7;
    Promise.all([
      api.overview({ date, days: effectiveOverviewDays }),
      api.clusters({ date, days: effectiveOverviewDays, min_platforms: 2, limit: 12 }),
      api.items({
        date: days > 0 ? date : undefined,
        days,
        platform,
        category,
        trend_state: trendState,
        cluster_id: clusterId,
        q: debouncedQuery,
        sort,
        include_muted: includeMuted || undefined,
        page,
        page_size: 30,
      }),
    ])
      .then(([ov, cl, it]) => {
        if (cancelled) return;
        setOverview(ov);
        setClusters(cl.clusters);
        setItemsData(it);
        if (it.pages > 0 && page > it.pages) {
          setPage(it.pages);
        }
      })
      .catch((err) => {
        if (!cancelled) showToast(err.message, 'err');
      })
      .finally(() => {
        if (!cancelled) setLoadingFeed(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    date,
    days,
    platform,
    category,
    trendState,
    clusterId,
    sort,
    debouncedQuery,
    includeMuted,
    page,
    refreshKey,
    showToast,
  ]);

  // Load board when board tab active
  useEffect(() => {
    if (tab !== 'board') return;
    let cancelled = false;
    setLoadingBoard(true);
    api
      .board({ date: todayLocalISO(), days: boardDays, limit_per_column: 12, include_muted: includeMuted || undefined })
      .then((res) => {
        if (!cancelled) setBoard(res);
      })
      .catch((err) => {
        if (!cancelled) showToast(err.message, 'err');
      })
      .finally(() => {
        if (!cancelled) setLoadingBoard(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tab, boardDays, includeMuted, refreshKey, showToast]);

  const syncItemInState = useCallback((updated: TrendItem) => {
    setItemsData((prev) =>
      prev
        ? { ...prev, items: prev.items.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)) }
        : prev,
    );
    setBoard((prev) =>
      prev
        ? {
            ...prev,
            columns: prev.columns.map((c) => ({
              ...c,
              items: c.items.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)),
            })),
          }
        : prev,
    );
    setRefreshKey((k) => k + 1);
  }, []);

  const quickPatch = useCallback(
    async (id: number, patch: Partial<{ starred: boolean; workbench_status: WorkbenchStatus }>) => {
      try {
        const updated = await api.patchItem(id, patch);
        syncItemInState(updated);
        if (patch.workbench_status) {
          showToast(`已标记为「${WORKBENCH_STATUS_META[patch.workbench_status].label}」`);
        } else if (patch.starred !== undefined) {
          showToast(patch.starred ? '已加入星标' : '已取消星标');
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : '更新失败', 'err');
      }
    },
    [syncItemInState, showToast],
  );

  // Global keyboard shortcuts for high-speed scanning
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === 'Escape') {
        if (shortcutsOpen) {
          setShortcutsOpen(false);
          return;
        }
        if (isEditableElement(e.target)) {
          (e.target as HTMLElement).blur();
        }
        return;
      }
      if (isEditableElement(e.target)) return;
      if (museOpen || settingsOpen) return;

      if (e.key === '?') {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
        return;
      }
      if (e.key === '/') {
        e.preventDefault();
        setTab('feed');
        setTimeout(() => searchInputRef.current?.focus(), 0);
        return;
      }

      if (tab !== 'feed' || shortcutsOpen) return;
      const list = itemsData?.items || [];
      if (list.length === 0) return;

      if (e.key === 'j' || e.key === 'ArrowDown') {
        e.preventDefault();
        setFocusedIndex((prev) => (prev < list.length - 1 ? prev + 1 : 0));
      } else if (e.key === 'k' || e.key === 'ArrowUp') {
        e.preventDefault();
        setFocusedIndex((prev) => (prev > 0 ? prev - 1 : list.length - 1));
      } else if ((e.key === 'Enter' || e.key === 'o') && !selectedItemId && focusedIndex >= 0 && list[focusedIndex]) {
        e.preventDefault();
        setSelectedItemId(list[focusedIndex].id);
      } else if (e.key === 's' && focusedIndex >= 0 && list[focusedIndex]) {
        e.preventDefault();
        const cur = list[focusedIndex];
        quickPatch(cur.id, { starred: !cur.starred });
      } else if (e.key === 'i' && focusedIndex >= 0 && list[focusedIndex]) {
        e.preventDefault();
        quickPatch(list[focusedIndex].id, { workbench_status: 'interested' });
      } else if (e.key === 'd' && focusedIndex >= 0 && list[focusedIndex]) {
        e.preventDefault();
        quickPatch(list[focusedIndex].id, { workbench_status: 'drafting' });
      } else if (e.key === 'a' && focusedIndex >= 0 && list[focusedIndex]) {
        e.preventDefault();
        quickPatch(list[focusedIndex].id, { workbench_status: 'archived' });
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [tab, itemsData, focusedIndex, selectedItemId, museOpen, settingsOpen, shortcutsOpen, quickPatch]);

  const triggerFetch = async () => {
    try {
      const res = await api.fetchRun();
      setActiveRunId(res.run_id);
      showToast(`已启动抓取任务 #${res.run_id}（${res.source_count} 个数据源）`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : '启动抓取失败', 'err');
    }
  };

  const handleBatchSummarize = async () => {
    setBatchSummarizing(true);
    try {
      const res = await api.batchSummarize(10);
      setRefreshKey((k) => k + 1);
      showToast(`批量 AI 提炼完成：成功 ${res.succeeded} / ${res.attempted} 条`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : '批量提炼失败', 'err');
    } finally {
      setBatchSummarizing(false);
    }
  };

  const workbenchBadge =
    (overview?.workbench_totals?.interested || 0) + (overview?.workbench_totals?.drafting || 0);

  return (
    <div className="workbench-canvas text-slate-900 dark:text-zinc-100">
      {/* Top Sticky Frosted Glass Header */}
      <header className="sticky top-0 z-30 border-b border-slate-200/75 bg-white/78 shadow-[0_1px_3px_rgba(15,23,42,0.03)] backdrop-blur-xl dark:border-zinc-800/80 dark:bg-zinc-950/80">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          {/* Brand + Nav */}
          <div className="flex items-center gap-5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-sky-500 via-sky-600 to-indigo-600 text-white shadow-sm shadow-sky-500/25">
                <Flame className="h-4 w-4" />
              </div>
              <div className="leading-tight">
                <div className="text-sm font-bold tracking-tight text-slate-950 dark:text-zinc-50">
                  每日热点工作台
                </div>
                <div className="text-[10px] text-slate-500 dark:text-zinc-400">
                  AI · 科技 · 效率 · 开源
                  {overview?.last_run?.finished_at && (
                    <span> · 上次更新 {formatRelativeTime(overview.last_run.finished_at)}</span>
                  )}
                </div>
              </div>
            </div>

            <nav className="flex items-center gap-1 rounded-xl border border-slate-200/80 bg-slate-100/75 p-1 dark:border-zinc-800 dark:bg-zinc-900">
              {[
                { id: 'feed' as const, label: '热点流', icon: Flame },
                { id: 'board' as const, label: '热榜看板', icon: LayoutGrid },
                { id: 'kanban' as const, label: '选题池', icon: Bookmark, badge: workbenchBadge },
                { id: 'benchmarks' as const, label: '对标雷达', icon: Target, badge: benchmarkSweetSpot },
                { id: 'briefing' as const, label: '每日早报', icon: FileText },
                { id: 'sources' as const, label: '数据源', icon: Activity },
              ].map((nav) => {
                const Icon = nav.icon;
                const active = tab === nav.id;
                return (
                  <button
                    key={nav.id}
                    onClick={() => setTab(nav.id)}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                      active
                        ? 'bg-white text-slate-950 shadow-xs dark:bg-zinc-800 dark:text-zinc-50'
                        : 'text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span>{nav.label}</span>
                    {nav.badge ? (
                      <span className="font-mono-num rounded-full bg-amber-100 px-1.5 py-0 text-[10px] font-semibold text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
                        {nav.badge}
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </nav>
          </div>

          {/* Right Global Actions */}
          <div className="flex items-center gap-2">
            <button
              onClick={() => setMuseOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-sky-200/90 bg-sky-50/90 px-3 py-1.5 text-xs font-semibold text-sky-700 transition hover:border-sky-300 hover:bg-sky-100/80 dark:border-sky-500/35 dark:bg-sky-500/12 dark:text-sky-300"
            >
              <Sparkles className="h-3.5 w-3.5" />
              导入 Muse (X/Reddit)
            </button>

            <button
              onClick={triggerFetch}
              disabled={fetchingNow}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800 disabled:opacity-60 dark:bg-zinc-100 dark:text-zinc-950 dark:hover:bg-zinc-200"
            >
              {fetchingNow ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              {fetchingNow ? '抓取中…' : '立即抓取'}
            </button>

            <button
              onClick={() => setShortcutsOpen(true)}
              title="键盘快捷键 (?)"
              className="rounded-xl border border-slate-200 bg-white/80 p-1.5 text-slate-500 hover:border-slate-300 hover:text-slate-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
            >
              <Keyboard className="h-4 w-4" />
            </button>

            <button
              onClick={() => setSettingsOpen(true)}
              title="调度与设置"
              className="rounded-xl border border-slate-200 bg-white/80 p-1.5 text-slate-500 hover:border-slate-300 hover:text-slate-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
            >
              <Settings className="h-4 w-4" />
            </button>

            <button
              onClick={() => setDark((d) => !d)}
              title={dark ? '切换浅色白净风格' : '切换深色模式'}
              className="rounded-xl border border-slate-200 bg-white/80 p-1.5 text-slate-500 hover:border-slate-300 hover:text-slate-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6">
        {tab === 'feed' && (
          <FeedView
            overview={overview}
            itemsData={itemsData}
            clusters={clusters}
            loading={loadingFeed}
            date={date}
            days={days}
            platform={platform}
            category={category}
            trendState={trendState}
            clusterId={clusterId}
            sort={sort}
            query={query}
            includeMuted={includeMuted}
            page={page}
            focusedIndex={focusedIndex}
            searchInputRef={searchInputRef}
            aiConfigured={aiConfigured}
            batchSummarizing={batchSummarizing}
            onDateChange={setDate}
            onDaysChange={setDays}
            onPlatformChange={setPlatform}
            onCategoryChange={setCategory}
            onTrendStateChange={setTrendState}
            onClusterChange={setClusterId}
            onSortChange={setSort}
            onQueryChange={setQuery}
            onIncludeMutedChange={setIncludeMuted}
            onPageChange={setPage}
            onFocusIndexChange={setFocusedIndex}
            onSelectItem={setSelectedItemId}
            onQuickPatch={quickPatch}
            onOpenMuseImport={() => setMuseOpen(true)}
            onBatchSummarize={handleBatchSummarize}
          />
        )}

        {tab === 'board' && (
          <BoardView
            board={board}
            loading={loadingBoard}
            days={boardDays}
            onDaysChange={setBoardDays}
            onSelectItem={setSelectedItemId}
            onOpenMuseImport={() => setMuseOpen(true)}
          />
        )}

        {tab === 'kanban' && (
          <KanbanView
            refreshKey={refreshKey}
            onSelectItem={setSelectedItemId}
            onItemPatched={syncItemInState}
            onWorkbenchChanged={() => setRefreshKey((k) => k + 1)}
            onToast={showToast}
          />
        )}

        {tab === 'benchmarks' && (
          <BenchmarksView
            aiConfigured={aiStatus?.effective_ai_backend === 'llm_api'}
            onToast={showToast}
            onOverviewChange={(ov) => setBenchmarkSweetSpot(ov.sweet_spot || 0)}
          />
        )}

        {tab === 'briefing' && (
          <BriefingView
            date={date}
            days={days}
            refreshKey={refreshKey}
            onDateChange={setDate}
            onDaysChange={setDays}
            onToast={showToast}
          />
        )}

        {tab === 'sources' && (
          <SourcesView
            refreshKey={refreshKey}
            onSourcesChanged={() => setRefreshKey((k) => k + 1)}
            onToast={showToast}
          />
        )}
      </main>

      {/* Detail Drawer */}
      <ItemDetailDrawer
        itemId={selectedItemId}
        aiConfigured={aiConfigured}
        onClose={() => setSelectedItemId(null)}
        onItemUpdated={syncItemInState}
        onSelectItem={setSelectedItemId}
        onToast={showToast}
      />

      {/* Muse Import Modal */}
      <MuseImportModal
        open={museOpen}
        onClose={() => setMuseOpen(false)}
        onImported={() => setRefreshKey((k) => k + 1)}
        onToast={showToast}
      />

      {/* Settings Modal */}
      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={(s) => {
          setAiStatus(s);
          setRefreshKey((k) => k + 1);
        }}
        onToast={showToast}
      />

      {/* Shortcuts Modal */}
      <ShortcutsModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />

      {/* Toast */}
      {toast && (
        <div
          className={`fixed right-5 bottom-5 z-50 rounded-xl border px-4 py-2.5 text-xs font-medium shadow-xl ${
            toast.tone === 'err'
              ? 'border-rose-500/40 bg-rose-950 text-rose-100'
              : 'border-slate-800 bg-slate-900 text-white dark:border-zinc-200 dark:bg-zinc-100 dark:text-zinc-950'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}
