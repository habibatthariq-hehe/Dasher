export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex min-h-[12rem] items-center justify-center text-sm text-slate-400">
      {label}
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-rose-800 bg-rose-950/40 p-4 text-sm text-rose-200">
      {message}
    </div>
  );
}
