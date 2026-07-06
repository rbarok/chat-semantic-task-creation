import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  readFilterToCurrentChat,
  readStoredTab,
  writeFilterToCurrentChat,
  writeStoredTab,
  type AppTab,
} from "../lib/uiStorage";

type AppUiContextValue = {
  tab: AppTab;
  setTab: (tab: AppTab) => void;
  filterToCurrentChat: boolean;
  setFilterToCurrentChat: (enabled: boolean) => void;
};

const AppUiContext = createContext<AppUiContextValue | null>(null);

export function AppUiProvider({ userId, children }: { userId: string; children: ReactNode }) {
  const [tab, setTabState] = useState<AppTab>(() => readStoredTab(userId) ?? "chat");
  const [filterToCurrentChat, setFilterState] = useState(() => readFilterToCurrentChat(userId));

  const setTab = useCallback(
    (next: AppTab) => {
      setTabState(next);
      writeStoredTab(userId, next);
    },
    [userId],
  );

  const setFilterToCurrentChat = useCallback(
    (enabled: boolean) => {
      setFilterState(enabled);
      writeFilterToCurrentChat(userId, enabled);
    },
    [userId],
  );

  const value = useMemo(
    () => ({ tab, setTab, filterToCurrentChat, setFilterToCurrentChat }),
    [tab, setTab, filterToCurrentChat, setFilterToCurrentChat],
  );

  return <AppUiContext.Provider value={value}>{children}</AppUiContext.Provider>;
}

export function useAppUi(): AppUiContextValue {
  const ctx = useContext(AppUiContext);
  if (!ctx) {
    throw new Error("useAppUi must be used within AppUiProvider");
  }
  return ctx;
}
