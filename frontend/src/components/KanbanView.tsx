import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Clock,
  ExternalLink,
  EyeOff,
  Loader2,
  Plus,
  RotateCcw,
  Star,
  StickyNote,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api';
import {
  CATEGORY_LABELS,
  PLATFORM_META,
  WORKBENCH_STATUS_META,
  formatDateTime,
  formatDeadline,
  formatRelativeTime,
} from '../lib/format';
import type { Category, TrendItem, WorkbenchStatus } from '../types';

interface Props {
  refreshKey: number;
  onSelectItem: (id: number) => void;
  onItemPatched: (item: TrendItem) => void;
  onWorkbenchChanged?: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

type ColumnKey = 'starred_inbox' | 'interested' | 'drafting' | 'archived';

const COLUMNS: Array<{
  key: ColumnKey;
  status: WorkbenchStatus;
  title: string;
  next?: WorkbenchStatus;
  nextLabel?: string;
}> = [
  { key: 'starred_inbox', status: 'inbox', title: '星标待归类 · 收件箱', next: 'interested', nextLabel: '移至感兴趣' },
  { key: 'interested', status: 'interested', title: '感兴趣 · 待评估', next: 'drafting', nextLabel: '转入待创作' },
  { key: 'drafting', status: 'drafting', title: '待创作 · 选题中', next: 'archived', nextLabel: '完成归档' },
  { key: 'archived', status: 'archived', title: '已归档 · 已沉淀' },
];

const DEADLINE_OPTIONS: Array<{ days: number; label: string }> = [
  { days: 1, label: '限时 1 天' },
  { days: 2, label: '限时 2 天' },
  { days: 3, label: '限时 3 天' },
  { days: 7, label: '限时 7 天' },
  { days: 0, label: '不限时' },
];

const CATEGORIES: Category[] = ['ai', 'tech', 'productivity', 'opensource'];

interface ColumnState {
  items: TrendItem[];
  total: number;
  page: number;
  pages: number;
}

const EMPTY_COL: ColumnState = { items: [], total: 0, page: 1, pages: 0 };

export function KanbanView({
  refreshKey,
  onSelectItem,
  onItemPatched,
  onWorkbenchChanged,
  onToast,
}: Props) {
  const [starredOnly, setStarredOnly] = useState(false);
  const [hideCompleted, setHideCompleted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState<ColumnKey | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [columns, setColumns] = useState<Record<ColumnKey, ColumnState>>({
    starred_inbox: EMPTY_COL,
    interested: EMPTY_COL,
    drafting: EMPTY_COL,
    archived: EMPTY_COL,
  });

  // Manual topic composer state (default: 2-day sprint deadline in "待创作 · 选题中")
  const [composerOpen, setComposerOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [url, setUrl] = useState('');
  const [category, setCategory] = useState<Category>('ai');
  const [targetStatus, setTargetStatus] = useState<'drafting' | 'interested'>('drafting');
  const [deadlineDays, setDeadlineDays] = useState<number>(2);
  const [tagsText, setTagsText] = useState('');
  const [note, setNote] = useState('');
  const [creating, setCreating] = useState(false);

  const reqGenRef = useRef(0);

  // Refresh countdown labels every 60s
  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);

  const loadAll = useCallback(async () => {
    const gen = ++reqGenRef.current;
    setLoading(true);
    try {
      const completedFilter = hideCompleted ? false : undefined;
      const [starredInbox, interested, drafting, archived] = await Promise.all([
        api.items({
          days: 0,
          workbench_status: 'inbox',
          starred: true,
          completed: completedFilter,
          sort: 'deadline',
          page: 1,
          page_size: 50,
        }),
        api.items({
          days: 0,
          workbench_status: 'interested',
          starred: starredOnly ? true : undefined,
          completed: completedFilter,
          sort: 'deadline',
          page: 1,
          page_size: 50,
        }),
        api.items({
          days: 0,
          workbench_status: 'drafting',
          starred: starredOnly ? true : undefined,
          completed: completedFilter,
          sort: 'deadline',
          page: 1,
          page_size: 50,
        }),
        api.items({
          days: 0,
          workbench_status: 'archived',
          starred: starredOnly ? true : undefined,
          completed: completedFilter,
          sort: 'deadline',
          page: 1,
          page_size: 50,
        }),
      ]);
      if (reqGenRef.current !== gen) return;
      setColumns({
        starred_inbox: {
          items: starredInbox.items,
          total: starredInbox.total,
          page: starredInbox.page,
          pages: starredInbox.pages,
        },
        interested: {
          items: interested.items,
          total: interested.total,
          page: interested.page,
          pages: interested.pages,
        },
        drafting: {
          items: drafting.items,
          total: drafting.total,
          page: drafting.page,
          pages: drafting.pages,
        },
        archived: {
          items: archived.items,
          total: archived.total,
          page: archived.page,
          pages: archived.pages,
        },
      });
    } catch (err) {
      if (reqGenRef.current === gen) {
        onToast(err instanceof Error ? err.message : '加载选题看板失败', 'err');
      }
    } finally {
      if (reqGenRef.current === gen) setLoading(false);
    }
  }, [starredOnly, hideCompleted, onToast]);

  useEffect(() => {
    loadAll();
  }, [refreshKey, loadAll]);

  const loadMore = async (col: (typeof COLUMNS)[number]) => {
    const state = columns[col.key];
    if (state.page >= state.pages) return;
    const gen = reqGenRef.current;
    setLoadingMore(col.key);
    try {
      const next = await api.items({
        days: 0,
        workbench_status: col.status,
        starred: col.key === 'starred_inbox' ? true : starredOnly ? true : undefined,
        completed: hideCompleted ? false : undefined,
        sort: 'deadline',
        page: state.page + 1,
        page_size: 50,
      });
      if (reqGenRef.current !== gen) return;
      setColumns((prev) => {
        const curr = prev[col.key];
        const existing = new Set(curr.items.map((x) => x.id));
        return {
          ...prev,
          [col.key]: {
            items: [...curr.items, ...next.items.filter((x) => !existing.has(x.id))],
            total: next.total,
            page: next.page,
            pages: next.pages,
          },
        };
      });
    } catch (err) {
      if (reqGenRef.current === gen) {
        onToast(err instanceof Error ? err.message : '加载更多失败', 'err');
      }
    } finally {
      if (reqGenRef.current === gen) setLoadingMore(null);
    }
  };

  const applyLocalPatch = (updated: TrendItem) => {
    setColumns((prev) => {
      const next = { ...prev };
      for (const k of Object.keys(next) as ColumnKey[]) {
        next[k] = {
          ...next[k],
          items: next[k].items.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)),
        };
      }
      return next;
    });
  };

  const move = async (item: TrendItem, nextStatus: WorkbenchStatus) => {
    try {
      const updated = await api.patchItem(item.id, { workbench_status: nextStatus });
      onItemPatched(updated);
      onToast(`已移至「${WORKBENCH_STATUS_META[nextStatus].label}」`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '更新失败', 'err');
    }
  };

  const toggleStar = async (item: TrendItem) => {
    try {
      const updated = await api.patchItem(item.id, { starred: !item.starred });
      applyLocalPatch(updated);
      onItemPatched(updated);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '更新失败', 'err');
    }
  };

  const toggleCompleted = async (item: TrendItem) => {
    const nextCompleted = !item.completed_at;
    try {
      const updated = await api.patchItem(item.id, { completed: nextCompleted });
      applyLocalPatch(updated);
      onItemPatched(updated);
      onToast(nextCompleted ? '已完成并划掉该选题' : '已恢复为进行中');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '更新完成状态失败', 'err');
    }
  };

  const setTwoDayDeadline = async (item: TrendItem) => {
    try {
      const updated = await api.patchItem(item.id, { deadline_days: 2 });
      applyLocalPatch(updated);
      onItemPatched(updated);
      onToast('已开启 2 天限时倒计时');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '设置限时失败', 'err');
    }
  };

  const handleDeleteManual = async (item: TrendItem) => {
    try {
      await api.deleteManualTopic(item.id);
      setColumns((prev) => {
        const next = { ...prev };
        for (const k of Object.keys(next) as ColumnKey[]) {
          const filtered = next[k].items.filter((x) => x.id !== item.id);
          if (filtered.length !== next[k].items.length) {
            next[k] = { ...next[k], items: filtered, total: Math.max(0, next[k].total - 1) };
          }
        }
        return next;
      });
      onWorkbenchChanged?.();
      onToast('已删除自建选题');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '删除失败', 'err');
    }
  };

  const handleCreateManual = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) {
      onToast('请先输入选题标题', 'err');
      return;
    }
    setCreating(true);
    try {
      const userTags = tagsText
        .split(/[,，\s]+/)
        .map((t) => t.trim().replace(/^#/, ''))
        .filter(Boolean);
      const created = await api.createManualTopic({
        title: trimmed,
        url: url.trim(),
        category,
        workbench_status: targetStatus,
        deadline_days: deadlineDays,
        note: note.trim(),
        user_tags: userTags,
      });
      setTitle('');
      setUrl('');
      setTagsText('');
      setNote('');
      setDeadlineDays(2);
      setComposerOpen(false);
      // Immediately prepend into target column so UI reacts instantaneously even before reload
      setColumns((prev) => {
        const key: ColumnKey = created.workbench_status === 'interested' ? 'interested' : 'drafting';
        const curr = prev[key];
        const exists = curr.items.some((x) => x.id === created.id);
        return {
          ...prev,
          [key]: exists
            ? curr
            : { ...curr, items: [created, ...curr.items], total: curr.total + 1 },
        };
      });
      onItemPatched(created);
      onToast(
        deadlineDays > 0
          ? `已添加自建选题（限时 ${deadlineDays} 天）`
          : '已添加自建选题（不限时）',
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : '创建选题失败', 'err');
    } finally {
      setCreating(false);
    }
  };

  const visibleColumns =
    columns.starred_inbox.total > 0 ? COLUMNS : COLUMNS.filter((c) => c.key !== 'starred_inbox');

  const allLoadedItems = visibleColumns.flatMap((c) => columns[c.key].items);
  const completedCount = allLoadedItems.filter((it) => Boolean(it.completed_at)).length;
  const overdueCount = allLoadedItems.filter(
    (it) => !it.completed_at && formatDeadline(it.due_at, nowMs)?.state === 'overdue',
  ).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
              选题沉淀工作台（跨日期全量持久化）
            </h2>
            {completedCount > 0 && (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3 w-3" />
                已完成 {completedCount}
              </span>
            )}
            {overdueCount > 0 && (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/12 px-2 py-0.5 text-[11px] font-medium text-rose-700 dark:text-rose-300">
                <Clock className="h-3 w-3" />
                已超时 {overdueCount}
              </span>
            )}
          </div>
          <p className="mt-0.5 text-xs text-zinc-500">
            支持自主添加限时 2 天选题，点击卡片左侧圆圈即可一键完成划掉；所有沉淀选题跨日期永久保留
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setComposerOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800 dark:bg-zinc-100 dark:text-zinc-950 dark:hover:bg-zinc-200"
          >
            {composerOpen ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
            {composerOpen ? '收起新建' : '自主添加选题（限时2天）'}
          </button>

          <button
            type="button"
            onClick={() => setHideCompleted((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              hideCompleted
                ? 'border-emerald-500/40 bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                : 'border-zinc-200 bg-white text-zinc-600 hover:bg-zinc-100 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300'
            }`}
          >
            <EyeOff className="h-3.5 w-3.5" />
            {hideCompleted ? '显示已完成' : '隐藏已完成'}
          </button>

          <button
            type="button"
            onClick={() => setStarredOnly((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              starredOnly
                ? 'border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300'
                : 'border-zinc-200 bg-white text-zinc-600 hover:bg-zinc-100 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300'
            }`}
          >
            <Star className={`h-3.5 w-3.5 ${starredOnly ? 'fill-current' : ''}`} />
            仅看星标
          </button>
        </div>
      </div>

      {/* Inline Manual Topic Composer */}
      {composerOpen && (
        <form
          onSubmit={handleCreateManual}
          className="surface-card space-y-3 rounded-2xl border border-sky-200/80 bg-white/95 p-4 shadow-sm dark:border-sky-500/30 dark:bg-zinc-900/90"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-900 dark:text-zinc-100">
              <Clock className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
              新建自建选题（默认限时 2 天倒计时）
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              {DEADLINE_OPTIONS.map((opt) => (
                <button
                  key={opt.days}
                  type="button"
                  onClick={() => setDeadlineDays(opt.days)}
                  className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                    deadlineDays === opt.days
                      ? 'border-sky-500 bg-sky-500/12 text-sky-700 dark:text-sky-300'
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-400'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12">
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="输入你的选题标题（例如：实测最新开源 Agent 框架，48 小时内出片）…"
              autoFocus
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-500 md:col-span-6 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100"
            />
            <select
              value={targetStatus}
              onChange={(e) => setTargetStatus(e.target.value as 'drafting' | 'interested')}
              aria-label="目标列"
              className="rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-700 outline-none focus:border-sky-500 md:col-span-3 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-200"
            >
              <option value="drafting">放入：待创作 · 选题中</option>
              <option value="interested">放入：感兴趣 · 待评估</option>
            </select>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as Category)}
              aria-label="选题分类"
              className="rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-700 outline-none focus:border-sky-500 md:col-span-3 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-200"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  分类：{CATEGORY_LABELS[c]}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12">
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="参考链接（可选，https://…）"
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-sky-500 md:col-span-4 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-200"
            />
            <input
              value={tagsText}
              onChange={(e) => setTagsText(e.target.value)}
              placeholder="标签（可选，逗号或空格分隔，如：口播 实测）"
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-sky-500 md:col-span-4 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-200"
            />
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="切入角度 / 脚本灵感（可选）"
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-sky-500 md:col-span-4 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-200"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => setComposerOpen(false)}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={creating || !title.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-sky-500 disabled:opacity-50"
            >
              {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              {deadlineDays > 0 ? `添加选题（限时 ${deadlineDays} 天）` : '添加选题（不限时）'}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="flex h-56 items-center justify-center text-sm text-zinc-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          加载选题看板…
        </div>
      ) : (
        <div
          className={`grid grid-cols-1 gap-4 ${
            visibleColumns.length === 4 ? 'lg:grid-cols-2 xl:grid-cols-4' : 'lg:grid-cols-3'
          }`}
        >
          {visibleColumns.map((col) => {
            const state = columns[col.key];
            return (
              <div
                key={col.key}
                className="surface-card flex min-h-[460px] flex-col rounded-2xl p-3.5"
              >
                <div className="mb-3 flex items-center justify-between px-1">
                  <span className={`text-xs font-semibold ${WORKBENCH_STATUS_META[col.status].color}`}>
                    {col.title}
                  </span>
                  <span className="font-mono-num rounded-full bg-white px-2 py-0.5 text-[11px] font-semibold text-zinc-600 shadow-xs dark:bg-zinc-900 dark:text-zinc-300">
                    {state.total}
                  </span>
                </div>

                <div className="flex-1 space-y-2.5">
                  {state.items.length === 0 ? (
                    <div className="flex h-36 items-center justify-center rounded-xl border border-dashed border-zinc-300 text-xs text-zinc-400 dark:border-zinc-800">
                      暂无选题卡片
                    </div>
                  ) : (
                    state.items.map((item) => {
                      const pm = PLATFORM_META[item.platform];
                      const isCompleted = Boolean(item.completed_at);
                      const deadline = formatDeadline(item.due_at, nowMs);
                      const cardTone = isCompleted
                        ? 'border-slate-200/80 bg-slate-50/75 opacity-80 dark:border-zinc-800/80 dark:bg-zinc-950/60'
                        : deadline?.state === 'overdue'
                          ? 'border-rose-200/90 border-l-4 border-l-rose-500 bg-white dark:border-rose-500/35 dark:bg-zinc-950'
                          : deadline?.state === 'soon'
                            ? 'border-amber-200/90 border-l-4 border-l-amber-400 bg-white dark:border-amber-500/35 dark:bg-zinc-950'
                            : 'border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-950';

                      return (
                        <div
                          key={item.id}
                          onClick={() => onSelectItem(item.id)}
                          className={`cursor-pointer rounded-xl border p-3.5 shadow-2xs transition hover:border-sky-500/45 ${cardTone}`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {item.is_manual ? (
                                <span className="rounded border border-indigo-500/25 bg-indigo-500/10 px-1.5 py-0.2 text-[10px] font-semibold text-indigo-700 dark:text-indigo-300">
                                  自建选题
                                </span>
                              ) : (
                                <span className={`rounded border px-1.5 py-0.2 text-[10px] font-semibold ${pm.badge}`}>
                                  {pm.label}
                                </span>
                              )}

                              {isCompleted ? (
                                <span
                                  title={`完成于 ${formatDateTime(item.completed_at)}`}
                                  className="inline-flex items-center gap-0.5 rounded border border-emerald-500/30 bg-emerald-500/12 px-1.5 py-0.2 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300"
                                >
                                  <Check className="h-2.5 w-2.5" />
                                  已完成
                                </span>
                              ) : deadline ? (
                                <span
                                  title={`截止时间：${deadline.exact}`}
                                  className={`inline-flex items-center gap-0.5 rounded border px-1.5 py-0.2 text-[10px] font-semibold ${deadline.badge}`}
                                >
                                  <Clock className="h-2.5 w-2.5" />
                                  {deadline.label}
                                </span>
                              ) : null}
                            </div>

                            <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                              <button
                                type="button"
                                onClick={() => toggleStar(item)}
                                title={item.starred ? '取消星标' : '加星标'}
                                className={`p-1 ${item.starred ? 'text-amber-500' : 'text-zinc-400 hover:text-zinc-700'}`}
                              >
                                <Star className={`h-3.5 w-3.5 ${item.starred ? 'fill-current' : ''}`} />
                              </button>
                              {item.canonical_url && (
                                <a
                                  href={item.canonical_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  title="打开链接"
                                  className="p-1 text-zinc-400 hover:text-sky-500"
                                >
                                  <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                              )}
                              {item.is_manual && (
                                <button
                                  type="button"
                                  onClick={() => handleDeleteManual(item)}
                                  title="删除自建选题"
                                  aria-label="删除自建选题"
                                  className="p-1 text-zinc-400 hover:text-rose-500"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              )}
                            </div>
                          </div>

                          {/* Title row with 1-click Complete & Strike-through Checkbox */}
                          <div className="mt-2 flex items-start gap-2">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                toggleCompleted(item);
                              }}
                              aria-label={isCompleted ? '取消完成划掉' : '标记完成并划掉'}
                              title={isCompleted ? '点击取消划掉' : '点击标记完成并划掉'}
                              className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition ${
                                isCompleted
                                  ? 'border-emerald-500 bg-emerald-500 text-white'
                                  : 'border-slate-300 bg-white text-transparent hover:border-emerald-500 hover:text-emerald-500/60 dark:border-zinc-600 dark:bg-zinc-900'
                              }`}
                            >
                              <Check className="h-3 w-3 stroke-[2.5]" />
                            </button>
                            <h4
                              className={`text-sm font-semibold leading-snug transition ${
                                isCompleted
                                  ? 'text-slate-400 line-through decoration-slate-400 decoration-2 dark:text-zinc-500'
                                  : 'text-zinc-900 dark:text-zinc-100'
                              }`}
                            >
                              {item.title_zh || item.title}
                            </h4>
                          </div>

                          {item.note && (
                            <div
                              className={`mt-2 flex items-start gap-1.5 rounded-lg p-2 text-xs ${
                                isCompleted
                                  ? 'bg-slate-200/50 text-slate-400 line-through dark:bg-zinc-900/60 dark:text-zinc-500'
                                  : 'bg-amber-500/8 text-zinc-700 dark:text-zinc-300'
                              }`}
                            >
                              <StickyNote className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" />
                              <p className="line-clamp-3">{item.note}</p>
                            </div>
                          )}

                          {item.user_tags && item.user_tags.length > 0 && (
                            <div className="mt-2 flex flex-wrap gap-1">
                              {item.user_tags.map((t) => (
                                <span
                                  key={t}
                                  className="rounded bg-sky-500/10 px-1.5 py-0.5 text-[10px] text-sky-700 dark:text-sky-300"
                                >
                                  #{t}
                                </span>
                              ))}
                            </div>
                          )}

                          <div
                            className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 pt-2 text-[11px] text-zinc-400 dark:border-zinc-800/80"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <div className="flex items-center gap-2">
                              <span>
                                {item.is_manual
                                  ? `创建于 ${formatRelativeTime(item.created_at)}`
                                  : `热度 ${item.score_final.toFixed(0)} · ${formatRelativeTime(item.published_at)}`}
                              </span>
                              {!isCompleted && !deadline && (
                                <button
                                  type="button"
                                  onClick={() => setTwoDayDeadline(item)}
                                  className="inline-flex items-center gap-0.5 rounded bg-sky-500/10 px-1.5 py-0.5 text-[10px] font-medium text-sky-700 hover:bg-sky-500/20 dark:text-sky-300"
                                >
                                  <Clock className="h-2.5 w-2.5" />
                                  限时2天
                                </button>
                              )}
                              {!isCompleted && deadline?.state === 'overdue' && (
                                <button
                                  type="button"
                                  onClick={() => setTwoDayDeadline(item)}
                                  className="inline-flex items-center gap-0.5 rounded bg-rose-500/10 px-1.5 py-0.5 text-[10px] font-medium text-rose-700 hover:bg-rose-500/20 dark:text-rose-300"
                                >
                                  <RotateCcw className="h-2.5 w-2.5" />
                                  续2天
                                </button>
                              )}
                            </div>

                            {col.next && (
                              <button
                                type="button"
                                onClick={() => move(item, col.next!)}
                                className="inline-flex items-center gap-1 font-medium text-sky-600 hover:underline dark:text-sky-400"
                              >
                                {col.nextLabel}
                                <ArrowRight className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}

                  {state.page < state.pages && (
                    <button
                      type="button"
                      onClick={() => loadMore(col)}
                      disabled={loadingMore === col.key}
                      className="w-full rounded-lg border border-zinc-200 bg-white py-2 text-xs font-medium text-zinc-600 hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-300"
                    >
                      {loadingMore === col.key
                        ? '加载中…'
                        : `加载更多（剩余 ${state.total - state.items.length} 条）`}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
