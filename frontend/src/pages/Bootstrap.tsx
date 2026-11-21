import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Navigate, useNavigate } from 'react-router-dom';
import { Loading } from '../components/Status';
import { useAuth } from '../hooks/useAuth';

export default function BootstrapPage() {
  const { user, loading, needsBootstrap, bootstrap } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');

  const mutation = useMutation({
    mutationFn: () => bootstrap(username, password),
    onSuccess: () => navigate('/', { replace: true }),
  });

  if (loading) {
    return <Loading label="Checking setup status…" />;
  }
  if (user) {
    return <Navigate to="/" replace />;
  }
  if (!needsBootstrap) {
    return <Navigate to="/login" replace />;
  }

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    mutation.mutate();
  };

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <form
        onSubmit={submit}
        className="w-full max-w-md space-y-5 rounded-xl border border-slate-800 bg-slate-900 p-8"
      >
        <div>
          <h1 className="text-xl font-semibold text-white">Initial setup</h1>
          <p className="mt-1 text-sm text-slate-400">
            Create the first administrator account. Use at least 12 characters with letters and digits.
          </p>
        </div>
        <label className="block text-sm">
          <span className="text-slate-300">Username</span>
          <input
            type="text"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 outline-none focus:border-indigo-500"
          />
        </label>
        <label className="block text-sm">
          <span className="text-slate-300">Password</span>
          <input
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 outline-none focus:border-indigo-500"
          />
        </label>
        {mutation.error instanceof Error && (
          <p className="text-sm text-rose-400" role="alert">{mutation.error.message}</p>
        )}
        <button
          type="submit"
          disabled={mutation.isPending}
          className="w-full rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
        >
          {mutation.isPending ? 'Creating…' : 'Create administrator'}
        </button>
      </form>
    </div>
  );
}
