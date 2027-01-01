import type { Category, Platform, TrendState, WorkbenchStatus } from '../types';

export const PLATFORM_META: Record<
  Platform,
  { label: string; short: string; badge: string; dot: string; accent: string }
> = {
  x: {
    label: 'X',
    short: 'X',
    badge: 'bg-zinc-900 text-zinc-100 border-zinc-700 dark:bg-zinc-100 dark:text-zinc-950 dark:border-zinc-300',
    dot: 'bg-zinc-900 dark:bg-zinc-100',
    accent: 'text-zinc-900 dark:text-zinc-100',
  },
  youtube: {
    label: 'YouTube',
    short: 'YT',
    badge: 'bg-rose-500/12 text-rose-700 border-rose-500/25 dark:text-rose-300 dark:border-rose-400/30',
    dot: 'bg-rose-500',
    accent: 'text-rose-600 dark:text-rose-400',
  },
  reddit: {
    label: 'Reddit',
    short: 'RD',
    badge: 'bg-orange-500/12 text-orange-700 border-orange-500/25 dark:text-orange-300 dark:border-orange-400/30',
    dot: 'bg-orange-500',
    accent: 'text-orange-600 dark:text-orange-400',
  },
  hackernews: {
    label: 'Hacker News',
    short: 'HN',
    badge: 'bg-amber-500/12 text-amber-800 border-amber-500/25 dark:text-amber-300 dark:border-amber-400/30',
    dot: 'bg-amber-500',
    accent: 'text-amber-600 dark:text-amber-400',
  },
  github: {
    label: 'GitHub',
    short: 'GH',
    badge: 'bg-violet-500/12 text-violet-700 border-violet-500/25 dark:text-violet-300 dark:border-violet-400/30',
    dot: 'bg-violet-500',
    accent: 'text-violet-600 dark:text-violet-400',
  },
  rss: {
    label: '精选 RSS',
    short: 'RSS',
    badge: 'bg-emerald-500/12 text-emerald-700 border-emerald-500/25 dark:text-emerald-300 dark:border-emerald-400/30',
    dot: 'bg-emerald-500',
    accent: 'text-emerald-600 dark:text-emerald-400',
  },
};

export const CATEGORY_LABELS: Record<Category, string> = {
  ai: 'AI 大模型',
  tech: '科技工程',
  productivity: '效率工具',
  opensource: '开源项目',
};

export const WORKBENCH_STATUS_META: Record<
  WorkbenchStatus,
  { label: string; color: string; pill: string }
> = {
  inbox: {
    label: '收件箱',
    color: 'text-slate-500 dark:text-slate-400',
    pill: 'bg-slate-500/10 text-slate-600 dark:text-slate-300 border-slate-500/20',
  },
  interested: {
    label: '感兴趣',
    color: 'text-sky-600 dark:text-sky-400',
    pill: 'bg-sky-500/12 text-sky-700 dark:text-sky-300 border-sky-500/25',
  },
  drafting: {
    label: '待创作',
    color: 'text-amber-600 dark:text-amber-400',
    pill: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25',
  },
  archived: {
    label: '已归档',
    color: 'text-emerald-600 dark:text-emerald-400',
    pill: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/25',
  },
};

export const TREND_STATE_META: Record<TrendState, { label: string; pill: string }> = {
  new: {
    label: 'NEW',
    pill: 'bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30',
  },
  rising: {
    label: 'RISING ▲',
    pill: 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30',
  },
  steady: {
    label: '在榜',
    pill: 'bg-zinc-500/10 text-zinc-600 dark:text-zinc-400 border-zinc-500/20',
  },
};

export const METRIC_LABELS: Record<string, string> = {
  likes: '赞',
  reposts: '转推',
  replies: '回复',
  bookmarks: '书签',
  views: '浏览',
  score: '赞同',
  points: '热度',
  comments: '评论',
  stars: 'Stars',
  stars_today: '今日+',
  forks: 'Forks',
  awards: '奖励',
};

export function formatNumber(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return '0';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1)}k`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(Math.round(n));
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.round((Date.now() - ts) / 1000);
  if (diffSec < 60) return '刚刚';
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} 小时前`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 7) return `${diffDay} 天前`;
  return new Date(ts).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  return new Date(ts).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

export interface DeadlineInfo {
  label: string;
  state: 'ok' | 'soon' | 'overdue';
  badge: string;
  exact: string;
}

export function formatDeadline(
  dueAt: string | null | undefined,
  nowMs: number = Date.now(),
): DeadlineInfo | null {
  if (!dueAt) return null;
  const dueMs = Date.parse(dueAt);
  if (Number.isNaN(dueMs)) return null;
  const exact = formatDateTime(dueAt);
  const diffMs = dueMs - nowMs;

  if (diffMs <= 0) {
    const overMin = Math.max(1, Math.floor(Math.abs(diffMs) / 60_000));
    const overHr = Math.floor(overMin / 60);
    const overDay = Math.floor(overHr / 24);
    const remHr = overHr % 24;
    const text =
      overDay > 0
        ? `已超时 ${overDay}天${remHr ? `${remHr}小时` : ''}`
        : overHr > 0
          ? `已超时 ${overHr}小时`
          : `已超时 ${overMin}分钟`;
    return {
      label: text,
      state: 'overdue',
      badge:
        'bg-rose-500/12 text-rose-700 border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-400/30',
      exact,
    };
  }

  const totalMin = Math.max(1, Math.ceil(diffMs / 60_000));
  const totalHr = Math.floor(totalMin / 60);
  const days = Math.floor(totalHr / 24);
  const hours = totalHr % 24;
  const mins = totalMin % 60;

  if (diffMs <= 12 * 3600_000) {
    const text = totalHr > 0 ? `即将到期 · 剩${totalHr}小时${mins ? `${mins}分` : ''}` : `即将到期 · 剩${mins}分钟`;
    return {
      label: text,
      state: 'soon',
      badge:
        'bg-amber-500/15 text-amber-800 border-amber-500/35 dark:bg-amber-500/18 dark:text-amber-300 dark:border-amber-400/35',
      exact,
    };
  }

  const text = days > 0 ? `限时剩 ${days}天${hours ? `${hours}小时` : ''}` : `限时剩 ${totalHr}小时`;
  return {
    label: text,
    state: 'ok',
    badge:
      'bg-sky-500/10 text-sky-700 border-sky-500/25 dark:bg-sky-500/15 dark:text-sky-300 dark:border-sky-400/30',
    exact,
  };
}

export function todayLocalISO(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export function statusDotClass(status: string): string {
  switch (status) {
    case 'ok':
      return 'bg-emerald-500';
    case 'degraded':
      return 'bg-amber-500';
    case 'waiting_ingest':
      return 'bg-sky-500';
    case 'error':
      return 'bg-rose-500';
    default:
      return 'bg-zinc-400';
  }
}

export function statusLabel(status: string): string {
  switch (status) {
    case 'ok':
      return '正常';
    case 'degraded':
      return '降级';
    case 'waiting_ingest':
      return '待 Muse 投喂';
    case 'error':
      return '异常';
    default:
      return '待抓取';
  }
}
