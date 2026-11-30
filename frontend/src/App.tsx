import { lazy, Suspense, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Loading } from './components/Status';
import { useAuth } from './hooks/useAuth';
import PageLayout from './layouts/PageLayout';
import BootstrapPage from './pages/Bootstrap';
const DashboardPage = lazy(() => import('./pages/Dashboard'));
import DhcpPage from './pages/Dhcp';
import DnsPage from './pages/Dns';
import LoginPage from './pages/Login';
import NetworkPage from './pages/Network';
import NotFoundPage from './pages/NotFound';
import OperationsPage from './pages/Operations';
import SystemPage from './pages/System';

function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return <Loading label="Checking session…" />;
  }
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <Suspense fallback={<Loading label="Loading page…" />}>
      <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/bootstrap" element={<BootstrapPage />} />
      <Route element={<ProtectedRoute><PageLayout /></ProtectedRoute>}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/system" element={<SystemPage />} />
        <Route path="/network" element={<NetworkPage />} />
        <Route path="/dhcp" element={<DhcpPage />} />
        <Route path="/dns" element={<DnsPage />} />
        <Route path="/operations" element={<OperationsPage />} />
      </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}
