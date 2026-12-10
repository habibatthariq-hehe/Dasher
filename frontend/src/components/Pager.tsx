const PAGE_SIZE = 10;

export { PAGE_SIZE };

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  if (pages <= 1) {
    return null;
  }
  const button =
    'rounded-sm border border-slate-700 px-2 py-1 text-xs text-slate-300 hover:border-slate-500 disabled:cursor-not-allowed disabled:opacity-40';
  return (
    <nav className="mt-3 flex items-center justify-between gap-2" aria-label="Pagination">
      <button type="button" className={button} onClick={() => onPage(page - 1)} disabled={page === 0}>
        Previous
      </button>
      <span className="text-xs text-slate-500" aria-live="polite">
        Page {page + 1} of {pages}
      </span>
      <button type="button" className={button} onClick={() => onPage(page + 1)} disabled={page >= pages - 1}>
        Next
      </button>
    </nav>
  );
}
