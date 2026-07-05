# Scripts inventory

Operational scripts for Lakebase workers, UC sync, and workspace verification. Run via `uv run python scripts/<name>.py` unless noted.

| Script | Purpose | Bundle job |
|--------|---------|------------|
| `bundle_paths.py` | Shared repo root + `sys.path` + job env bootstrap | (library) |
| `turn_utils.py` | Turn history helpers for judge worker | (library) |
| `mlflow_eval_from_lakebase.py` | MLflow sidecar — read Lakebase, log runs | (library) |
| `run_judge_worker.py` | Async LLM-as-judge worker | `turn_judge_worker` |
| `log_mlflow_from_lakebase.py` | MLflow sidecar CLI wrapper | `turn_mlflow_sidecar` |
| `run_pulse_integrator.py` | Temperature integrator batch | `pulse_integrator` |
| `sync_analysis_to_uc.py` | `conversation_analysis` → UC MERGE | `sync_conversation_analysis` |
| `sync_turn_routing_to_uc.py` | `turn_routing` metadata → UC | manual |
| `sync_pulse_to_uc.py` | Pulse scalars → UC | manual |
| `verify_phase3_live.py` | Live Phase 3 smoke (`PREFLIGHT_LIVE=1`) | — |
| `verify_phase4_workspace.py` | Live Phase 4 smoke | — |
| `verify_phase5_workspace.py` | Live Phase 5 smoke | — |
| `apply_lakebase_sql.py` | Apply one Lakebase SQL file via OAuth | — |
| `ensure_genai_experiment.py` | One-time MLflow GenAI experiment tag | — |

The three `sync_*_to_uc.py` scripts share MERGE helpers in `uc_sync_utils.py`.

Tests for script logic: `tests/scripts/`.

**Job env:** Serverless workers call `setup_script(bootstrap_env=True)`, which loads `config/job_env.defaults.json` (deployed with the bundle) then optional gitignored `config/job_env.json`.
