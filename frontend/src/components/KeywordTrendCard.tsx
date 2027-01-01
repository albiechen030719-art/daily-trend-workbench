import { useEffect, useState } from 'react';
import { Loader2, Search, TrendingUp, X } from 'lucide-react';
import { api } from '../api';
import { PLATFORM_META } from '../lib/format';
import type { KeywordTrendResponse } from '../types';

const PRESETS = ['Claude', 'Agent', 'Local', 'OpenAI', 'Gemini', 'MCP', 'GitHub'];

interface Props {
  open: boolean;
  initialQuery?: string;
  onClose: () => void;
  onApplySearch: (q: string) => void;
}

export function KeywordTrendCard({ open, initialQuery, onClose, onApplySearch }: Props) {
  const [term, setTerm] = useState(initialQuery?.trim() || 'Claude');
  const [input, setInput] = useState(initialQuery?.trim() || 'Claude');
  const [days, setDays] = useState<number>(3);
  const [data, setData] = useState<KeywordTrendResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (initialQuery && initialQuery.trim()) {
      setTerm(initialQuery.trim());
      setInput(initialQuery.trim());
    }
  }, [initialQuery]);

  useEffect(() => {
    if (!open || !term.trim()) return;
    let cancelled = false;
    setLoading(true);
    api
      .keywordTrend({ q: term.trim(), days })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {
        if (!cancelled) setData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, term, days]);

  if (!open) return null;

  const bucketHours = data?.days === days ? data.bucket_hours ?? days * 2 : days * 2;
  const points = data?.points || [];
  const maxVal = Math.max(1, ...points.map((p) => p.count));
  const width = 640;
  const height = 128;
  const padX = 16;
  const padY = 16;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;

  const coords = points.map((p, idx) => {
    const x = points.length <= 1 ? width / 2 : padX + (idx / (points.length - 1)) * plotW;
    const y = padY + plotH - (p.count / maxVal) * plotH;
    return { x, y, ...p };
  });

  const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ');
  const areaPath =
    coords.length > 0
      ? `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(height - padY).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(height - padY).toFixed(1)} Z`
      : '';

  const allPlatforms = Array.from(new Set(points.flatMap((p) => p.platforms)));

  return (
    <section className="surface-card rounded-2xl p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/12 text-sky-600 dark:text-sky-400">
            <TrendingUp className="h-4 w-4" />
          </span>
          <div>
            <h3 className="text-xs font-semibold text-slate-900 dark:text-zinc-100">
              关键词热度走势（近 {days} 天 · 每 {bucketHours} 小时）
            </h3>
            <p className="text-[11px] text-slate-500 dark:text-zinc-400">
              按北京时间统计最近 12 个完整时段的提及次数，横轴为时段起点
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (input.trim()) setTerm(input.trim());
            }}
            className="flex items-center gap-1"
          >
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3 w-3 -translate-y-1/2 text-slate-400" />
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="输入关键词…"
                className="w-36 rounded-lg border border-slate-200 bg-white py-1 pr-2 pl-7 text-xs text-slate-900 outline-none focus:border-sky-400 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
              />
            </div>
            <button
              type="submit"
              className="rounded-lg bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-700 dark:bg-zinc-100 dark:text-zinc-950"
            >
              分析
            </button>
          </form>

          <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 dark:border-zinc-800 dark:bg-zinc-950">
            {[1, 2, 3].map((d) => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                  days === d
                    ? 'bg-white text-slate-900 shadow-2xs dark:bg-zinc-800 dark:text-zinc-100'
                    : 'text-slate-500 hover:text-slate-800 dark:text-zinc-400'
                }`}
              >
                {d}天
              </button>
            ))}
          </div>

          <button
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-zinc-800"
            title="收起走势面板"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Quick Presets */}
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        {PRESETS.map((p) => (
          <button
            key={p}
            onClick={() => {
              setInput(p);
              setTerm(p);
            }}
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
              term.toLowerCase() === p.toLowerCase()
                ? 'border-sky-400/60 bg-sky-500/12 text-sky-700 dark:text-sky-300'
                : 'border-slate-200 bg-white/80 text-slate-600 hover:border-sky-300 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400'
            }`}
          >
            {p}
          </button>
        ))}
        {data && data.total > 0 && (
          <button
            onClick={() => onApplySearch(data.query)}
            className="ml-auto text-[11px] font-medium text-sky-600 hover:underline dark:text-sky-400"
          >
            在下方筛选「{data.query}」({data.total} 条) →
          </button>
        )}
      </div>

      {/* SVG Area Chart */}
      <div className="mt-3">
        {loading ? (
          <div className="flex h-32 items-center justify-center text-xs text-slate-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-sky-500" />
            计算走势中…
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
            <div className="lg:col-span-3">
              <svg
                viewBox={`0 0 ${width} ${height}`}
                className="h-32 w-full overflow-visible"
                role="img"
                aria-label={`${term} 近 ${days} 天热度走势，每 ${bucketHours} 小时统计一次`}
              >
                <defs>
                  <linearGradient id="trendAreaFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#0ea5e9" stopOpacity="0.28" />
                    <stop offset="100%" stopColor="#0ea5e9" stopOpacity="0.01" />
                  </linearGradient>
                </defs>
                {/* Baseline */}
                <line
                  x1={padX}
                  y1={height - padY}
                  x2={width - padX}
                  y2={height - padY}
                  stroke="currentColor"
                  className="text-slate-200 dark:text-zinc-800"
                  strokeWidth="1"
                />
                {areaPath && <path d={areaPath} fill="url(#trendAreaFill)" />}
                {linePath && (
                  <path
                    d={linePath}
                    fill="none"
                    stroke="#0ea5e9"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                )}
                {coords.map((c) => (
                  <g key={c.label ?? c.date}>
                    <circle
                      cx={c.x}
                      cy={c.y}
                      r={c.count > 0 ? 3.5 : 2}
                      className={c.count > 0 ? 'fill-sky-500 stroke-white dark:stroke-zinc-950' : 'fill-slate-300 dark:fill-zinc-700'}
                      strokeWidth="1.5"
                    >
                      <title>{`${c.label ?? c.date} 起 ${bucketHours} 小时 · ${c.count} 条 · 最高热度 ${c.max_score}`}</title>
                    </circle>
                  </g>
                ))}
              </svg>
              {points.length > 0 && (
                <div className="font-mono-num mt-1 flex justify-between px-2 text-[10px] text-slate-400">
                  {[points[0], points[Math.floor(points.length / 2)], points[points.length - 1]].map((point) => (
                    <span key={point.label ?? point.date}>{point.label ?? point.date.slice(5)}</span>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-col justify-between rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-zinc-800 dark:bg-zinc-950/60">
              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">累计提及</span>
                  <span className="font-mono-num text-base font-bold text-slate-900 dark:text-zinc-100">
                    {data?.total ?? 0} 条
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">峰值时段</span>
                  <span className="font-mono-num font-semibold text-sky-600 dark:text-sky-400">
                    {data?.peak_day ? `${data.peak_label ?? data.peak_day.slice(5)} (${data.peak_count}条)` : '—'}
                  </span>
                </div>
              </div>
              <div className="mt-2.5">
                <div className="mb-1 text-[10px] text-slate-400">涉及平台</div>
                <div className="flex flex-wrap gap-1">
                  {allPlatforms.length > 0 ? (
                    allPlatforms.map((p) => (
                      <span
                        key={p}
                        className={`rounded border px-1.5 py-0.2 text-[10px] font-medium ${PLATFORM_META[p].badge}`}
                      >
                        {PLATFORM_META[p].short}
                      </span>
                    ))
                  ) : (
                    <span className="text-[11px] text-slate-400">暂无匹配</span>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
