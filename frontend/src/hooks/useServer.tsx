import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { setActiveServer } from '../services/api';

const STORAGE_KEY = 'dasher.activeServer';

interface ServerContextValue {
  activeServerId: string | null;
  selectServer: (id: string | null) => void;
}

const ServerContext = createContext<ServerContextValue | null>(null);

export function ServerProvider({ children }: { children: ReactNode }) {
  const [activeServerId, setActiveServerId] = useState<string | null>(() => {
    try {
      return window.localStorage.getItem(STORAGE_KEY);
    } catch {
      return null;
    }
  });

  useEffect(() => {
    setActiveServer(activeServerId);
  }, [activeServerId]);

  const selectServer = useCallback((id: string | null) => {
    setActiveServerId(id);
    try {
      if (id) {
        window.localStorage.setItem(STORAGE_KEY, id);
      } else {
        window.localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // Storage can be unavailable (private mode); selection still works in memory.
    }
  }, []);

  const value = useMemo(
    () => ({ activeServerId, selectServer }),
    [activeServerId, selectServer],
  );

  return <ServerContext.Provider value={value}>{children}</ServerContext.Provider>;
}

export function useServer(): ServerContextValue {
  const context = useContext(ServerContext);
  if (!context) {
    throw new Error('useServer must be used within a ServerProvider');
  }
  return context;
}
