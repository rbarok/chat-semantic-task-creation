import { useLakebaseBrowser } from "../hooks/useLakebaseBrowser";
import { LeadershipPanel } from "./LeadershipPanel";

type LakebaseBrowserProps = {
  enabled: boolean;
};

function formatCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

export function LakebaseBrowser({ enabled }: LakebaseBrowserProps) {
  const {
    tables,
    activeTable,
    page,
    loading,
    error,
    selectTable,
    refresh,
    prevPage,
    nextPage,
    canPrev,
    canNext,
  } = useLakebaseBrowser(enabled);

  return (
    <LeadershipPanel
      enabled={enabled}
      message="Lakebase browser requires leadership access and is enabled in dev only."
    >
      <div className="lakebase-browser">
      <p className="panel__notice" role="note">
        Dev leadership browser — allowlisted columns only. IDs are opaque refs; message and task
        text is truncated. No credentials or MLflow run IDs are exposed.
      </p>
      <header className="panel__header">
        <div>
          <h2 className="panel__title">Lakebase tables</h2>
          <p className="panel__subtitle">
            Read-only snapshots from the app schema — refreshed on demand, no manual SQL required.
          </p>
        </div>
        <button type="button" className="btn btn--secondary" onClick={refresh} disabled={loading}>
          Refresh
        </button>
      </header>

      <nav className="table-tabs" aria-label="Lakebase tables">
        {tables.map((table) => (
          <button
            key={table.key}
            type="button"
            className={`table-tabs__item${activeTable === table.key ? " table-tabs__item--active" : ""}`}
            onClick={() => selectTable(table.key)}
          >
            {table.label}
            <span className={`badge badge--${table.classification}`}>{table.classification}</span>
          </button>
        ))}
      </nav>

      {error ? (
        <p className="alert alert--error" role="alert">
          {error}
        </p>
      ) : null}

      {loading && !page ? <p className="panel__status">Loading table…</p> : null}

      {page ? (
        <>
          <div className="table-toolbar">
            <span className="table-toolbar__meta">
              {page.total} row{page.total === 1 ? "" : "s"} · showing {page.offset + 1}–
              {Math.min(page.offset + page.rows.length, page.total)}
            </span>
            <div className="table-toolbar__pager">
              <button type="button" className="btn btn--ghost" onClick={prevPage} disabled={!canPrev}>
                Previous
              </button>
              <button type="button" className="btn btn--ghost" onClick={nextPage} disabled={!canNext}>
                Next
              </button>
            </div>
          </div>

          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  {page.columns.map((column) => (
                    <th key={column} scope="col">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {page.rows.length === 0 ? (
                  <tr>
                    <td colSpan={page.columns.length || 1} className="data-table__empty">
                      No rows yet.
                    </td>
                  </tr>
                ) : (
                  page.rows.map((row, index) => (
                    <tr key={index}>
                      {page.columns.map((column) => (
                        <td key={column} title={formatCell(row[column])}>
                          {formatCell(row[column])}
                        </td>
                      ))}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
    </LeadershipPanel>
  );
}
