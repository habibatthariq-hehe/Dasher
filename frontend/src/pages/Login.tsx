import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Loading } from '../components/Status';
import { useAuth } from '../hooks/useAuth';
import { Button, inputClass } from '../components/Ui';

export default function LoginPage() {
  const { user, loading, needsBootstrap, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  const mutation = useMutation({
    mutationFn: () => login(username, password),
    onSuccess: () => {
      const state = location.state as { from?: string } | null;
      navigate(state?.from ?? '/', { replace: true });
    },
  });

  if (loading) {
    return <Loading label="Checking session…" />;
  }
  if (user) {
    return <Navigate to="/" replace />;
  }
  if (needsBootstrap) {
    return <Navigate to="/bootstrap" replace />;
  }

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    mutation.mutate();
  };

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <form
        onSubmit={submit}
        className="w-full max-w-sm space-y-5 rounded-md border border-slate-800 bg-slate-900 p-8"
      >
        <div>
          <h1 className="text-xl font-semibold text-white">Dasher Manager</h1>
          <p className="mt-1 text-sm text-slate-400">Sign in to manage your server.</p>
        </div>
        <label className="block text-sm">
          <span className="text-slate-300">Username</span>
          <input
            type="text"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            className={inputClass}
          />
        </label>
        <label className="block text-sm">
          <span className="text-slate-300">Password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className={inputClass}
          />
        </label>
        {mutation.error instanceof Error && (
          <p className="text-sm text-rose-400" role="alert">{mutation.error.message}</p>
        )}
        <Button
          variant="primary"
          type="submit"
          disabled={mutation.isPending}
          className="w-full"
        >
          {mutation.isPending ? 'Signing in…' : 'Sign in'}
        </Button>
        <p className="text-xs leading-5 text-slate-400">
          Forgot your password? An Administrator or Operator with terminal access to this server can reset it with{' '}
          <code className="rounded bg-slate-800 px-1 py-0.5 text-slate-200">sudo dasher-admin reset-password &lt;username&gt;</code>
        </p>
      </form>
    </div>
  );
}