import { useCallback, useEffect, useState } from "react";

import { readError } from "../lib/api";

export type LakebaseTableMeta = {
  key: string;
  label: string;
  classification: string;
};

export type LakebaseBrowsePage = {
  table: string;
  columns: string[];
  rows: Record<string, unknown>[];
  total: number;
  limit: number;
  offset: number;
};

const PAGE_SIZE = 50;

export function useLakebaseBrowser(enabled: boolean) {
  const [tables, setTables] = useState<LakebaseTableMeta[]>([]);
  const [activeTable, setActiveTable] = useState<string | null>(null);
  const [page, setPage] = useState<LakebaseBrowsePage | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadTables = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setError(null);
    try {
      const response = await fetch("/api/lakebase/browse/tables");
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to list tables"));
      }
      const body = (await response.json()) as LakebaseTableMeta[];
      setTables(body);
      if (body.length > 0) {
        setActiveTable((current) => current ?? body[0].key);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to list tables");
    }
  }, [enabled]);

  const loadPage = useCallback(
    async (tableKey: string, pageOffset: number) => {
      if (!enabled) {
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const params = new URLSearchParams({
          limit: String(PAGE_SIZE),
          offset: String(pageOffset),
        });
        const response = await fetch(`/api/lakebase/browse/${tableKey}?${params}`);
        if (!response.ok) {
          throw new Error(await readError(response, "Failed to load table"));
        }
        const body = (await response.json()) as LakebaseBrowsePage;
        setPage(body);
      } catch (err) {
        setPage(null);
        setError(err instanceof Error ? err.message : "Failed to load table");
      } finally {
        setLoading(false);
      }
    },
    [enabled],
  );

  useEffect(() => {
    void loadTables();
  }, [loadTables]);

  useEffect(() => {
    if (activeTable) {
      void loadPage(activeTable, offset);
    }
  }, [activeTable, offset, loadPage]);

  const selectTable = useCallback((tableKey: string) => {
    setActiveTable(tableKey);
    setOffset(0);
  }, []);

  const refresh = useCallback(() => {
    if (activeTable) {
      void loadPage(activeTable, offset);
    }
  }, [activeTable, offset, loadPage]);

  const canPrev = offset > 0;
  const canNext = page ? offset + page.limit < page.total : false;

  return {
    tables,
    activeTable,
    page,
    loading,
    error,
    selectTable,
    refresh,
    prevPage: () => canPrev && setOffset((value) => Math.max(0, value - PAGE_SIZE)),
    nextPage: () => canNext && setOffset((value) => value + PAGE_SIZE),
    canPrev,
    canNext,
  };
}
