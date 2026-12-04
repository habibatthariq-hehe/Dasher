import type { ReactNode } from 'react';
import type { ConfigDiff, DiffLine } from '../types';

export function Card({ title, children, subtitle, variant }: { title: string; children: ReactNode; subtitle?: string; variant?: 'primary' | 'default' }) {
  const accent = variant === 'primary' ? 'border-indigo-600' : 'border-slate-800';
  return (
    <section className={`rounded-md border bg-slate-900 p-5 ${accent}`}>
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-400">{title}</h2>
      {subtitle && <p className="mt-1 text-xs text-slate-500">{subtitle}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

export function Banner({ tone, children }: { tone: 'info' | 'warn' | 'error' | 'success'; children: ReactNode }) {
  const tones: Record<string, string> = {
    info: 'border-sky-800 bg-sky-950/40 text-sky-200',
    warn: 'border-amber-800 bg-amber-950/40 text-amber-200',
    error: 'border-rose-800 bg-rose-950/40 text-rose-200',
    success: 'border-emerald-800 bg-emerald-950/40 text-emerald-200',
  };
  return <div className={`rounded-md border px-4 py-3 text-sm ${tones[tone]}`}>{children}</div>;
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="text-slate-300">{label}</span>
      <div className="mt-1">{children}</div>
    </label>
  );
}

export const inputClass =
  'w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-600 focus:outline-none';

export const buttonBase =
  'rounded-md px-4 py-2 text-sm font-medium transition-colors focus:outline-none focus-visible:outline-2 focus-visible:outline-indigo-600 focus-visible:outline-offset-2';

export const buttonPrimary =
  `${buttonBase} bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-60 disabled:cursor-not-allowed`;

export const buttonSecondary =
  `${buttonBase} border border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800 hover:text-white disabled:opacity-60 disabled:cursor-not-allowed`;

export const buttonDanger =
  `${buttonBase} border border-rose-800 bg-transparent text-rose-400 hover:bg-rose-950/40 disabled:opacity-60 disabled:cursor-not-allowed`;

export const buttonGhost =
  `${buttonBase} text-slate-300 hover:bg-slate-800 hover:text-white disabled:opacity-60 disabled:cursor-not-allowed`;

export const buttonIcon =
  `${buttonBase} p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white disabled:opacity-60 disabled:cursor-not-allowed`;

export function Button({
  children,
  variant = 'secondary',
  disabled,
  onClick,
  type = 'button',
  className,
}: {
  children?: ReactNode;
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost';
  disabled?: boolean;
  onClick?: () => void;
  type?: 'button' | 'submit' | 'reset';
  className?: string;
}) {
  const variants: Record<string, string> = {
    primary: buttonPrimary,
    secondary: buttonSecondary,
    danger: buttonDanger,
    ghost: buttonGhost,
  };
  return (
    <button
      type={type}
      disabled={disabled}
      onClick={onClick}
      className={`${variants[variant]} ${disabled ? 'disabled:opacity-60 disabled:cursor-not-allowed' : ''} ${className ?? ''}`}
    >
      {children}
    </button>
  );
}

export function IconButton({ icon, label, onClick, disabled, className }: { icon: ReactNode; label: string; onClick?: () => void; disabled?: boolean; className?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className={`${buttonIcon} ${disabled ? 'opacity-40 cursor-not-allowed' : ''} ${className ?? ''}`}
    >
      {icon}
    </button>
  );
}

export function StatusDot({ status }: { status: 'up' | 'down' | 'stopped' | 'degraded' }) {
  const styles: Record<string, string> = {
    up: 'bg-emerald-600',
    down: 'bg-rose-600',
    stopped: 'border border-slate-500 bg-transparent',
    degraded: 'bg-amber-600',
  };
  return (
    <span className={`inline-block w-2 h-2 rounded-full ${styles[status]}`} aria-hidden="true" />
  );
}

export function StateBadge({ state }: { state: string }) {
  const color =
    state === 'SUCCEEDED'
      ? 'bg-emerald-900 text-emerald-300'
      : state === 'RECOVERY_REQUIRED' || state === 'ROLLED_BACK'
        ? 'bg-rose-900 text-rose-300'
        : 'bg-slate-800 text-slate-300';
  return <span className={`rounded-md px-2 py-1 text-xs font-medium ${color}`}>{state}</span>;
}

export function CustomTooltip({ active, payload }: { active?: boolean; payload?: Array<{ value: number; name: string; payload?: { percent?: number } }> }) {
  if (!active || !payload || payload.length === 0) return null;
  const item = payload[0];
  return (
    <div className="rounded-md border border-slate-800 bg-slate-900 px-3 py-2 text-sm shadow-lg">
      <div className="text-slate-400 text-xs uppercase tracking-wide mb-1">{item.name}</div>
      <div className="flex items-baseline gap-1">
        <span className="text-indigo-400 font-semibold">{item.value}</span>
        <span className="text-slate-500 text-xs">%</span>
      </div>
    </div>
  );
}

export function PreviewBlock({ content }: { content: string }) {
  const lines = content.split('\n');
  return (
    <pre className="max-h-72 overflow-auto rounded-md bg-slate-950 p-3 text-xs leading-relaxed text-slate-300">
      {lines.map((line, index) => (
        <div key={index} className="flex gap-3">
          <span className="w-8 shrink-0 select-none text-right text-slate-600">{index + 1}</span>
          <span className="whitespace-pre-wrap">{line}</span>
        </div>
      ))}
    </pre>
  );
}

const diffRowClass: Record<DiffLine['kind'], string> = {
  header: 'text-slate-500',
  hunk: 'text-sky-300',
  meta: 'italic text-slate-500',
  context: 'text-slate-300',
  add: 'bg-emerald-950/50 text-emerald-300',
  remove: 'bg-rose-950/50 text-rose-300',
};

export function DiffBlock({ diff }: { diff: ConfigDiff }) {
  return (
    <div>
      <p className="mb-2 text-xs text-slate-500">
        {diff.added} added · {diff.removed} removed{diff.truncated ? ' · diff truncated' : ''}
      </p>
      <pre className="max-h-72 overflow-auto rounded-md bg-slate-950 p-3 text-xs leading-relaxed">
        {diff.lines.map((line, index) => (
          <div key={index} className={`flex gap-3 ${diffRowClass[line.kind]}`}>
            <span className="w-10 shrink-0 select-none text-right text-slate-600">{line.old_line ?? line.new_line ?? ''}</span>
            <span className="w-3 shrink-0 select-none">{line.kind === 'add' ? '+' : line.kind === 'remove' ? '-' : ' '}</span>
            <span className="whitespace-pre-wrap">{line.text}</span>
          </div>
        ))}
      </pre>
    </div>
  );
}