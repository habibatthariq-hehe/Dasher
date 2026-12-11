import { lazy, Suspense, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Loading } from './components/Status';
import { useAuth } from './hooks/useAuth';
import PageLayout from './layouts/PageLayout';

const AdministrationPage = lazy(() => import('./pages/Administration'));
const BootstrapPage = lazy(() => import('./pages/Bootstrap'));
const DashboardPage = lazy(() => import('./pages/Dashboard'));
const DhcpPage = lazy(() => import('./pages/Dhcp'));
const DnsPage = lazy(() => import('./pages/Dns'));
const LoginPage = lazy(() => import('./pages/Login'));
const NetworkPage = lazy(() => import('./pages/Network'));
const NotFoundPage = lazy(() => import('./pages/NotFound'));
const OperationsPage = lazy(() => import('./pages/Operations'));
const SessionsPage = lazy(() => import('./pages/Sessions'));
const SystemPage = lazy(() => import('./pages/System'));
const ServersPage = lazy(() => import('./pages/Servers'));

// WireRouter pages (lazy-loaded)
const WireRouterDashboardPage = lazy(() => import('./pages/WireRouterDashboard'));
const WireRouterCoresPage = lazy(() => import('./pages/WireRouterCores'));
const WireRouterInterfacesPage = lazy(() => import('./pages/WireRouterInterfaces'));
const WireRouterTunnelsPage = lazy(() => import('./pages/WireRouterTunnels'));
const WireRouterRoutingPage = lazy(() => import('./pages/WireRouterRouting'));
const WireRouterTopologyPage = lazy(() => import('./pages/WireRouterTopology'));
const WireRouterFullTunnelPage = lazy(() => import('./pages/WireRouterFullTunnel'));
const WireRouterPrivateDNSPage = lazy(() => import('./pages/WireRouterPrivateDNS'));
const WireRouterFailoverPage = lazy(() => import('./pages/WireRouterFailover'));
const WireRouterConfigHistoryPage = lazy(() => import('./pages/WireRouterConfigHistory'));

function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading, needsBootstrap } = useAuth();
  const location = useLocation();

  if (loading) {
    return <Loading label="Checking session…" />;
  }
  if (!user && needsBootstrap) {
    return <Navigate to="/bootstrap" replace />;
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
        <Route path="/administration" element={<AdministrationPage />} />
        <Route path="/servers" element={<ServersPage />} />
        <Route path="/sessions" element={<SessionsPage />} />
        {/* WireRouter routes */}
        <Route path="/wirerouter/dashboard" element={<WireRouterDashboardPage />} />
        <Route path="/wirerouter/cores" element={<WireRouterCoresPage />} />
        <Route path="/wirerouter/interfaces" element={<WireRouterInterfacesPage />} />
        <Route path="/wirerouter/tunnels" element={<WireRouterTunnelsPage />} />
        <Route path="/wirerouter/routing" element={<WireRouterRoutingPage />} />
        <Route path="/wirerouter/topology" element={<WireRouterTopologyPage />} />
        <Route path="/wirerouter/full-tunnel" element={<WireRouterFullTunnelPage />} />
        <Route path="/wirerouter/private-dns" element={<WireRouterPrivateDNSPage />} />
        <Route path="/wirerouter/failover" element={<WireRouterFailoverPage />} />
        <Route path="/wirerouter/config-history" element={<WireRouterConfigHistoryPage />} />
      </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}