import { ExternalLink, Layers, Loader2, Sparkles } from 'lucide-react';
import {
  PLATFORM_META,
  TREND_STATE_META,
  formatRelativeTime,
  statusDotClass,
  statusLabel,
} from '../lib/format';
import type { BoardResponse } from '../types';

interface Props {
  board: BoardResponse | null;
  loading: boolean;
  days: number;
  onDaysChange: (d: number) => void;
  onSelectItem: (id: number) => void;
  onOpenMuseImport: () => void;
}

export function BoardView({
  board,
  loading,
  days,
  onDaysChange,
  onSelectItem,
  onOpenMuseImport,
}: Props) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            全平台高密度热榜看板（截止 {board?.date || '今日'} · 近 {days} 天）
          </h2>
          <p className="text-xs text-zinc-500">
            一眼并行扫遍 6 大通道高热条目，点击任意标题打开右侧研判抽屉
          </p>
        </div>
        <div className="flex items-center rounded-lg border border-zinc-200 bg-white p-0.5 dark:border-zinc-800 dark:bg-zinc-900">
          {[
            { label: '当日', value: 1 },
            { label: '近2天', value: 2 },
            { label: '近7天', value: 7 },
          ].map((opt) => (
            <button
              key={opt.value}
              onClick={() => onDaysChange(opt.value)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                days === opt.value
                  ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-950'
                  : 'text-zinc-600 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {loading && !board ? (
        <div className="flex h-64 items-center justify-center text-sm text-zinc-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          正在构建热榜看板…
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {board?.columns.map((col) => {
            const pm = PLATFORM_META[col.platform];
            return (
              <section
                key={col.platform}
                className="surface-card flex h-[520px] flex-col overflow-hidden rounded-2xl"
              >
                {/* Column Header */}
                <div className="flex items-center justify-between border-b border-zinc-200/80 px-4 py-3 dark:border-zinc-800">
                  <div className="flex items-center gap-2">
                    <span className={`h-2 w-2 rounded-full ${pm.dot}`} />
                    <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">{col.name}</h3>
                    <span className="font-mono-num rounded bg-zinc-100 px-1.5 py-0.5 text-[11px] font-medium text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
                      {col.total}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-zinc-500">
                    <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass(col.status)}`} />
                    <span>{statusLabel(col.status)}</span>
                    {(col.platform === 'x' || col.platform === 'reddit') && (
                      <button
                        onClick={onOpenMuseImport}
                        className="ml-1 inline-flex items-center gap-0.5 rounded bg-sky-500/12 px-1.5 py-0.5 font-medium text-sky-700 hover:bg-sky-500/20 dark:text-sky-300"
                      >
                        <Sparkles className="h-2.5 w-2.5" />
                        导入
                      </button>
                    )}
                  </div>
                </div>

                {/* Items */}
                <div className="flex-1 divide-y divide-zinc-100 overflow-y-auto dark:divide-zinc-800/70">
                  {col.items.length === 0 ? (
                    <div className="flex h-full flex-col items-center justify-center px-6 text-center">
                      <p className="text-xs text-zinc-500">
                        {col.platform === 'x'
                          ? '可通过 OpenCLI 抓取最近 24 小时的 X 资讯，或从 Muse 导入。'
                          : col.platform === 'reddit'
                            ? 'Reddit 已默认切换为 Muse 联合投喂通道（也可在 .env 配免费 Reddit OAuth 后直抓）。'
                            : '当前时间窗口暂无新条目'}
                      </p>
                      {(col.platform === 'x' || col.platform === 'reddit') && (
                        <button
                          onClick={onOpenMuseImport}
                          className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          导入 Muse (X / Reddit)
                        </button>
                      )}
                    </div>
                  ) : (
                    col.items.map((item, idx) => (
                      <div
                        key={item.id}
                        onClick={() => onSelectItem(item.id)}
                        className="group flex cursor-pointer items-start gap-2.5 px-3.5 py-2.5 transition hover:bg-zinc-50 dark:hover:bg-zinc-800/50"
                      >
                        <span
                          className={`font-mono-num mt-0.5 w-5 shrink-0 text-right text-xs font-bold ${
                            idx < 3 ? 'text-amber-500' : 'text-zinc-400'
                          }`}
                        >
                          {idx + 1}
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="line-clamp-2 text-[13px] font-medium leading-snug text-zinc-900 group-hover:text-sky-600 dark:text-zinc-100 dark:group-hover:text-sky-400">
                            {item.title_zh || item.title}
                          </p>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-zinc-400">
                            <span className="max-w-[110px] truncate">{item.source_name}</span>
                            <span>·</span>
                            <span>{formatRelativeTime(item.published_at)}</span>
                            {item.trend_state !== 'steady' && (
                              <span
                                className={`rounded border px-1 py-0 text-[9px] font-semibold ${TREND_STATE_META[item.trend_state].pill}`}
                              >
                                {TREND_STATE_META[item.trend_state].label}
                              </span>
                            )}
                            {item.cluster_platform_count > 1 && (
                              <span className="inline-flex items-center gap-0.5 text-sky-600 dark:text-sky-400">
                                <Layers className="h-2.5 w-2.5" />
                                {item.cluster_platform_count}
                              </span>
                            )}
                          </div>
                        </div>
                        <div className="flex shrink-0 flex-col items-end gap-1">
                          <span className="font-mono-num text-[11px] font-semibold text-zinc-500">
                            {item.score_final.toFixed(0)}
                          </span>
                          {item.canonical_url && (
                            <a
                              href={item.canonical_url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="text-zinc-400 opacity-0 transition hover:text-sky-500 group-hover:opacity-100"
                            >
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
