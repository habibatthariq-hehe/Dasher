import { Link } from 'react-router-dom';

export default function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 p-6">
      <h1 className="text-3xl font-semibold text-white">404</h1>
      <p className="text-sm text-slate-400">The page you requested does not exist.</p>
      <Link to="/" className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 focus:outline-none focus-visible:outline-2 focus-visible:outline-indigo-600 focus-visible:outline-offset-2">
        Back to dashboard
      </Link>
    </div>
  );
}