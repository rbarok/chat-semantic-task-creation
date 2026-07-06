# Unity Catalog sync

Lakebase Postgres is authoritative for operational data (`app.*`). Unity Catalog holds governed analytics copies for leadership visibility — not for bypassing the human-in-the-loop task gate.

## Dev defaults

| Resource | Name |
|----------|------|
| UC catalog | `dev_llm_chat` |
| UC schema | `dev_llm_chat.analytics` |
| Bundle job | `sync-conversation-analysis-dev` |

Replace catalog and Lakebase project names for your workspace (see `databricks.yml`).

## One-time UC DDL

Run on a SQL warehouse after updating catalog names if needed:

```text
sql/uc/001_dev_catalog_schema.sql
sql/uc/002_tags_sync_stub.sql
sql/uc/003_leadership_analysis.sql
sql/uc/004_turn_routing_summary.sql
sql/uc/005_pulse_temperature_summary.sql
```

Use the SQL Editor or statement API with `DEV_WAREHOUSE_ID` set in `.env`.

## Source → target

| Lakebase | UC table | Sync |
|----------|----------|------|
| `app.conversation_analysis` | `analytics.conversation_analysis` | batch job |
| `app.turn_routing` (metadata) | `analytics.turn_routing_summary` | manual script |
| `app.pulse_timeseries` (scalars) | `analytics.pulse_temperature_summary` | manual script |
| Other `app.*` tables | stub targets in `sql/uc/002_tags_sync_stub.sql` | not enabled |

## Sync commands

**Conversation analysis** (bundle job or script):

```bash
set -a; [[ -f .env ]] && . ./.env; set +a
uv run python scripts/sync_analysis_to_uc.py
# or: uv run databricks bundle run sync_conversation_analysis -t dev
```

**Turn routing metadata:**

```bash
uv run python scripts/sync_turn_routing_to_uc.py --dry-run
uv run python scripts/sync_turn_routing_to_uc.py
```

**Pulse temperature scalars** (run pulse integrator job first if Lakebase is empty):

```bash
uv run python scripts/sync_pulse_to_uc.py --dry-run
uv run python scripts/sync_pulse_to_uc.py
```

## Related files

- `sql/uc/001`–`005` — catalog, tags, analytics tables
- `scripts/sync_analysis_to_uc.py`, `sync_turn_routing_to_uc.py`, `sync_pulse_to_uc.py`
- `resources/jobs.yml` — scheduled conversation_analysis sync job

See [`SECURITY.md`](../SECURITY.md) for data-handling rules.
