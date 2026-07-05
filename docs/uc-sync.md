# Unity Catalog sync

Lakebase Postgres is authoritative for operational data (`app.*`). Unity Catalog holds governed analytics copies for leadership visibility — not for bypassing the human-in-the-loop task gate.

## Dev defaults

| Resource | Name |
|----------|------|
| UC catalog | `dev_llm_chat` |
| UC schema | `dev_llm_chat.analytics` |
| Bundle job | `sync-conversation-analysis-dev` |

Replace catalog and Lakebase project names for your workspace (see `databricks.yml`).

## Source → target

| Lakebase | UC table | Sync |
|----------|----------|------|
| `app.conversation_analysis` | `analytics.conversation_analysis` | batch job (T37) |
| `app.turn_routing` (metadata) | `analytics.turn_routing_summary` | manual script |
| `app.pulse_timeseries` (scalars) | `analytics.pulse_temperature_summary` | manual script |
| Other `app.*` tables | stub targets in `sql/uc/002_tags_sync_stub.sql` | not enabled |

## Run conversation_analysis sync

```bash
set -a; [[ -f .env ]] && . ./.env; set +a
uv run python scripts/sync_analysis_to_uc.py
# dry-run: uv run python scripts/sync_analysis_to_uc.py --dry-run
```

Or via bundle: `uv run databricks bundle run sync_conversation_analysis -t dev`

## Related files

- `sql/uc/001_dev_catalog_schema.sql` — catalog/schema DDL
- `sql/uc/003_leadership_analysis.sql` — leadership table + tags
- `scripts/sync_analysis_to_uc.py`, `sync_turn_routing_to_uc.py`, `sync_pulse_to_uc.py`
- `resources/jobs.yml` — scheduled sync job

See [`SECURITY.md`](../SECURITY.md) for data-handling rules.
