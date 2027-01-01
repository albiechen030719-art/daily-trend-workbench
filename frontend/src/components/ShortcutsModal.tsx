import { Keyboard, X } from 'lucide-react';

interface Props {
  open: boolean;
  onClose: () => void;
}

const SHORTCUTS = [
  { keys: ['J', '↓'], desc: '聚焦下一条热点' },
  { keys: ['K', '↑'], desc: '聚焦上一条热点' },
  { keys: ['Enter', 'O'], desc: '打开当前热点详情抽屉' },
  { keys: ['S'], desc: '收藏 / 取消星标' },
  { keys: ['I'], desc: '标记为「感兴趣」' },
  { keys: ['D'], desc: '标记为「待创作」' },
  { keys: ['A'], desc: '标记为「已归档」' },
  { keys: ['/'], desc: '聚焦全文搜索框' },
  { keys: ['?'], desc: '打开 / 关闭快捷键面板' },
  { keys: ['Esc'], desc: '关闭弹窗或详情抽屉' },
];

export function ShortcutsModal({ open, onClose }: Props) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-slate-900/35 backdrop-blur-[2px] dark:bg-black/60" onClick={onClose} />
      <div className="relative z-10 w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950">
        <div className="flex items-center justify-between border-b border-slate-200/80 px-5 py-3.5 dark:border-zinc-800">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-zinc-100">
            <Keyboard className="h-4 w-4 text-sky-500" />
            键盘极速扫榜快捷键
          </h2>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="divide-y divide-slate-100 px-5 py-2 dark:divide-zinc-800/70">
          {SHORTCUTS.map((row) => (
            <div key={row.desc} className="flex items-center justify-between py-2.5 text-xs">
              <span className="text-slate-600 dark:text-zinc-300">{row.desc}</span>
              <div className="flex items-center gap-1">
                {row.keys.map((k) => (
                  <kbd
                    key={k}
                    className="font-mono-num rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-semibold text-slate-700 shadow-2xs dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
                  >
                    {k}
                  </kbd>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
