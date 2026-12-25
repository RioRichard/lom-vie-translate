# v2 Refactor Plan & Live Stage Tracker

> **Status:** All planned v2 stages are complete: Milestones 0 (Stages 0a–0b), Milestone 1 (Stages 1–2), Milestone 2 (Stages 3–4), and Milestone 3 (Stages 5–9 / `M3.1`–`M3.5`). Nothing below is considered implemented until code, tests, and `docs/` updates land together in the same commit. Current implemented behavior remains documented in [`features.md`](./features.md), [`architecture.md`](./architecture.md), and [`modules.md`](./modules.md).

This document is the **single source of truth for the v2 refactor across coding sessions**. It turns the complementary work from the earlier `origin/refactor/v2` branch (`873aa15`) and the repository research reports into ordered, independently committable stages on top of the **v0.2.0** baseline (`main`, commit `e04e0f8`; branch `refactor/v2-next`).

---

## 1. How Cross-Session Tracking Works

Any coding agent or contributor continuing the v2 refactor must follow this protocol:

1. **Start of session:**
   - Read [`AGENTS.md`](../AGENTS.md), this document's **Session Progress Board**, and the card for the next non-`Done` stage.
   - Verify dependencies listed on the Stage Card are `Done`; if not, pick the first unblocked stage unless the user explicitly directs another task.
   - Check `git status --short` and `git log -3 --oneline` for a clean starting tree and the latest commit/test count.
2. **Work scope:** Keep the session scoped to one Stage Card (one cohesive concern = one atomic commit). If a stage reveals necessary scope splitting, update the card's handoff note in the same commit before stopping.
3. **End of session (same atomic commit):**
   - Check off completed items in the Stage Card and add a concise **Handoff Note** (edge cases, decisions, follow-ups) for the next session.
   - Update the **Session Progress Board** row: `Status`, `Commit` (`HEAD` or actual short hash), `Tests` (collected test count), and `Next Session`.
   - Synchronize every affected document per the Documentation Sync Matrix in [`agent-workflow.md`](./agent-workflow.md) and add an entry under `[Unreleased]` in [`changelog.md`](./changelog.md).
   - Run all quality gates and commit atomically with a Conventional Commit (validated by the `commit-msg` pre-commit hook).
4. **Status values:** `Planned` -> `In Progress` -> `Done`. Never leave a session half-finished on a broken test/lint/type state; if blocked, record the blocker in the Handoff Note and leave the stage `In Progress`.

---

## 2. Session Progress Board

| Stage | Milestone | Scope | Status | Commit | Tests | Next Session |
| --- | --- | --- | --- | --- | --- | --- |
| **Stage 0a** (`M0.1`) | M0 Readiness | Baseline branch, research preservation, mypy/format baseline, pre-commit, CI, `tool/dev_checks.py` guardrails | **Done** | `c77b437` | 69 collected (10 test modules) | Completed |
| **Stage 0b** (`M0.2`) | M0 Readiness | Doc parity cleanup + this live Session Progress Board & Stage Cards + cross-session protocol | **Done** | `d04ae89` | 69 collected (10 test modules) | Completed |
| **Stage 1** (`M1.1`) | M1 Validation | Core Validation & Auto-Heal Engine: `src/validation.py` + unit tests (standalone; not wired to engine yet) | **Done** | `6767068` | 100 collected (11 test modules) | Completed |
| **Stage 2** (`M1.2`) | M1 Validation | Validation config (`[validation]`) + bounded corrective re-prompt loop integration in engine/file processor | **Done** | `15244fa` | 115 collected (11 test modules) | Completed |
| **Stage 3** (`M2.1`) | M2 Performance | Fast glossary matching with Aho-Corasick automaton + cache invalidation & parity tests | **Done** | `32c945d` | 119 collected (11 test modules) | Completed |
| **Stage 4** (`M2.2`) | M2 Persistence | Shared atomic UTF-8/JSON write helpers + atomic persistence across outputs/glossary/flowchart/matrix | **Done** | `5db50c1` | 124 collected (11 test modules) | Completed |
| **Stage 5** (`M3.1`) | M3 Workflow | Failed-entries report (`failed_entries.json`) + `--retry-failed` targeted reprocessing | **Done** | `1580c58` | 131 collected (11 test modules) | Completed |
| **Stage 6** (`M3.2`) | M3 Workflow | Crash-safe incremental checkpoint & `--resume` recovery | **Done** | `5a8ad6c` | 137 collected (11 test modules) | Completed |
| **Stage 7** (`M3.3`) | M3 Workflow | Category-aware task routing (`Story/` vs UI/LegendInfo/short labels) with fallback to default tasks | **Done** | `ae409e6` | 141 collected (11 test modules) | Completed |
| **Stage 8** (`M3.4`) | M3 Workflow | Multi-entry batching for short non-story strings with per-item validation & single-entry fallback | **Done** | `4a95e37` | 152 collected (11 test modules) | Completed |
| **Stage 9** (`M3.5`) | M3 Workflow | `--dry-run` preview + side-by-side HTML/CSV proofreading diff export (`tool/export_diff.py`) | **Done** | `HEAD` | 156 collected (12 test modules) | Completed — v2 plan complete |

> **Stage 1 handoff note:** Standalone `src/validation.py` (822 lines) and `tests/test_validation.py` (23 test functions / 31 collected tests) are complete; total suite is 100 collected tests across 11 modules. Stage 2 starts from a clean tree after this commit (`d04ae89` docs baseline) and should wire these validators into `config.py`, `translator.py`, and `file_processor.py`.
>
> **Stage 2 handoff note:** Validation is now wired into `TranslationEngine.translate_text()` and `process_entry()` with `ValidationConfig` under `[validation]` (defaults: `enabled=true`, `auto_heal=true`, `soft_max_retries=2`, all 7 validator toggles `true`, `length_ratio_min=0.3`, `length_ratio_max=6.0`, `length_ratio_min_chars=6`, `short_phrase_max_chars=60`). Hard failures consume existing route/global attempts with corrective prompts and exhaust to original text (`succeeded=False`, `validation_outcome="hard_failed"`); soft failures re-prompt up to `soft_max_retries` then accept with warnings (`"soft_accepted"`). Auxiliary non-game JSON calls can pass `validate_output=False` (used by relationship enrichment). New `run_stats`/logger fields: `validation_warnings`, `validation_retries`, `validation_failures`. Suite is 115 collected tests (99 test functions across 11 modules); Stage 3 starts from a clean tree.
>
> **Stage 3 handoff note:** `find_original_matches()` now uses `pyahocorasick>=2.0` (locked at `2.3.1`) through a bounded 8-entry LRU cache keyed by glossary dictionary identity plus a full `(key, value)` snapshot; in-place value/key changes and reordering rebuild the automaton automatically. Output parity with the old linear implementation is exact, including nested/substring matches (not filtered), duplicate translation values, once-per-term deduplication across repeated occurrences, empty-key skipping, and stable longest-first ordering with insertion-order ties. Importing `src.glossary` constructs no automaton. Suite is 119 collected tests (103 test functions across 11 modules); Stage 4 (`M2.2`) starts from a clean tree.
>
> **Stage 4 handoff note:** `src/utils.py` adds synchronous and async atomic UTF-8 text/JSON helpers (`atomic_write_text`, `atomic_write_json`, `async_atomic_write_text`, `async_atomic_write_json`) using sibling temp files, `os.replace`, fsync, preserved target permissions, and cleanup on error. Adopted across per-file translated JSONs, `translation_details.json`, `translation_pairs.txt`, glossary JSON/TXT, flowchart/matrix JSON, Unity extraction JSON/patch scripts, and glossary CLI tools. Suite is 124 collected tests (108 test functions across 11 modules); Stage 5 (`M3.1`) starts from a clean tree.
>
> **Stage 5 handoff note:** Failed entries are collected in `process_entry()` with `File`, optional `Index`, `Name`, `Original`, `Mode`, `Task`, `Route` (`route_used` then `last_route` fallback), `Error`, `ValidationOutcome`, `ValidationRetries`, and `ValidationWarnings`. Normal runs atomically write `<output_dir>/failed_entries.json` (`Mode`/`FailedCount`/`Entries`) only when failures exist and unlink stale reports on clean completion. `--retry-failed <path>` validates reports before creating `logs/` (object with `Entries`/`entries`/`FailedEntries` or top-level list; requires `File`/`Name`/`Original`; rejected in `glossary` mode), skips pre-flight glossary sync, and reprocesses only matched records grouped by source file with `Index` + `Name` + stripped `Original` matching (scan fallback), preserving flowchart order and dialogue windows. Recovered entries atomically update only touched per-file JSONs (successful entries/order preserved), matching `translation_details.json` records, and `translation_pairs.txt` lines (replace/append escaped non-contextual pairs, preserve successful lines); the report is rewritten in place or removed when empty. Exhausted/missing/unmatched retries stay uncached and recorded with refreshed errors. Suite is 131 collected tests (115 test functions across 11 modules); Stage 6 (`M3.2`) starts from a clean tree.
>
> **Stage 6 handoff note:** `RunConfig` adds `checkpoint_file` (`None` -> `<output_dir>/state/checkpoint.json`), `checkpoint_interval >= 1` (`10`), and `resume` (`False`); CLI adds `--resume` and `--checkpoint-file` (rejected in `glossary` mode; explicit `--resume` cannot combine with `--retry-failed`). `src/file_processor.py` adds `CHECKPOINT_FILENAME`, `CHECKPOINT_VERSION = 1`, `load_checkpoint_state()`, and `CheckpointManager`, persisting atomic JSON with `Files.<file>.Completed`, `Entries.<index>.{Name, Original, Translated, Contextual}`, `Cache.Shared`, and per-file `Cache.Contextual` (`{Name}::{Original}`). Completed files/entries are skipped on resume without prompt prep or LLM calls; completed entries in partial files repopulate `translated_by_key` so later story lines keep live dialogue windows. Failed entries are never recorded/cached, failed files remain `Completed=false` and set `has_errors`, and checkpoints flush per file and per `checkpoint_interval` entries; `main_async` clears only on clean completion and retains on errors/failures. Missing/corrupt/version/mode-mismatched checkpoints warn and start fresh; existing checkpoints are ignored/overwritten without `--resume`. Suite is 137 collected tests (121 test functions across 11 modules); Stage 7 (`M3.3`) starts from a clean tree.
>
> **Stage 7 handoff note:** `src/config.py` adds `ROUTING_CATEGORIES = ("story", "ui")` plus `AppConfig.resolve_task_for_category(mode, category)` (optional `<mode>_<category>` task, falling back to `<mode>`) and `resolve_category_routes()`. `src/file_processor.py` adds `classify_entry_category()` (`Story/` prefix or prompt `story_context_header`/`script_id` -> `story`; all other entries -> `ui`) and `resolve_entry_task_name()`; `process_entry()` uses explicit `task_name` when supplied, otherwise resolves category tasks, and `process_json_file()`/`retry_failed_entries()` omit the fixed mode task so both paths route per entry while preserving cache isolation, script order, and dialogue windows. `src/main.py` resolves and validates CLI route overrides for the default task plus all active configured category tasks before logging and logs the category-to-task mapping; `config.toml.template` documents commented `translate_story`/`translate_ui`/`improve_story`/`improve_ui` examples. Suite is 141 collected tests (125 test functions across 11 modules); Stage 8 (`M3.4`) starts from a clean tree.
>
> **Stage 8 handoff note:** `src/config.py` adds `BatchingConfig` (`enabled=False`, `batch_size >= 2` default `4`, `max_entry_chars >= 1` default `80`, `eligible_categories=["ui"]`) and `AppConfig.batching`; config validation rejects unknown categories and always rejects `"story"`. `src/translator.py` adds `BatchTranslationItem`, `BatchTranslationResult`, `build_batch_translation_prompt()`, `parse_batch_translation_response()`, `_request_batch_content()`, and `TranslationEngine.translate_batch()` (one structured JSON call, strict per-id parsing accepting fenced list/dict/top-level list shapes, per-item `validate_translation()` + auto-heal + postprocess, soft warnings surfaced as `soft_accepted`, any malformed/partial/hard-invalid/empty item failing the whole batch). `src/file_processor.py` adds `_get_batching_config()`, `is_batch_eligible_entry()` (excludes story/`story_context_header`/`script_id`, non-`translate`/`improve` modes, disabled config, long/`SPECIAL_CHARS`/malformed entries, glossary/in-run pair/old-cache/checkpoint hits), `_make_batch_item()`, `_run_validated_batch()`, and `_record_batch_validation_warnings()`; both `process_json_file()` and `retry_failed_entries()` group eligible `unmapped_items` by resolved task in source order into chunks of `>= 2` (max `batch_size`) and fall back to individual `run_single_entry()`/`run_retry_entry()` calls for every item in a failed chunk via `asyncio.gather()`, preserving output order, shared-pair/checkpoint/`failed_entries.json` semantics, and validation stats. Story entries and mapped script groups are never batched; default `enabled=false` preserves existing single-entry behavior. Suite is 152 collected tests (136 test functions across 11 modules); Stage 9 (`M3.5`, `--dry-run` preview + proofreading diff export) starts from a clean tree.
>
> **Stage 9 handoff note:** `src/main.py` adds `--dry-run` for `translate`/`improve` (rejected in `glossary` mode and with `--retry-failed`): it validates config/routes as usual, skips pre-flight glossary LLM sync, loads existing glossary/cache files read-only, keeps logs console-only, writes no output directories/JSON/details/pairs/checkpoint/report, and logs a preview from `build_dry_run_report()`/`log_dry_run_report()` covering files/entries scanned, estimated cache hits (`glossary`/`pairs`/`old_cache`), empty/`SPECIAL_CHARS` skips, entries needing translation by category (`story`/`ui`), estimated source characters and `ceil(chars/4)` tokens, category task mapping, and active route chain per task without calling `litellm.acompletion`. New `tool/export_diff.py` (`lom-export-diff` console script) exports UTF-8 side-by-side HTML or CSV proofreading diffs from `translation_details.json` via reusable `render_diff_html()`, `render_diff_csv()`, and `export_diff()` functions plus CLI (`-d/--details`, `-o/--output`, `--format html|csv`, `-gf/--glossary-file`, `-fe/--failed-entries`, `--title`); optional glossary files highlight matched source/target terms (`<mark class="glossary">` in HTML, `Glossary` column in CSV) using `find_original_matches()`, and optional `failed_entries.json` reports attach `ValidationWarnings` keyed by `Name` + stripped `Original` (`Validation Warnings` column / warning spans). Exports use `atomic_write_text()` with no `.tmp` leftovers. Suite is 156 collected tests (140 test functions across 12 modules); the v2 plan is complete.

---

## 3. Milestones & Stage Cards

### Milestone 0 — Refactor Readiness & Documentation Parity *(Completed)*

#### Stage 0a (`M0.1`) — Baseline, Tooling & Guardrails *(Done — `c77b437`)*

- Started `refactor/v2-next` from `main` (`e04e0f8`), which is newer and already includes `uv` + `pyproject.toml`, the `litellm` multi-provider `TranslationEngine`, Zero-UABEA Unity v22 unpack/patch, story flowchart + relationship matrix *xưng hô* context, pre-flight glossary auto-check/sync, 6 `lom-*` console scripts, and the original 55-test baseline.
- Decided to port only complementary capabilities from `origin/refactor/v2` (`873aa15`) into the existing `src/` + `tool/` layout; never reintroduce the old `lom_translate/` package or replace the `litellm` engine with an OpenAI-only client.
- Preserved newer research reports in [`research/README.md`](../research/README.md): `address-and-names-cn-en-jp-to-vn.md` and the English `update-2026-12-newest-models.md` alongside the existing Vietnamese `.vi.md` report.
- Added `mypy` (`plugins = ["pydantic.mypy"]`), `pre-commit`, `types-aiofiles`, `types-tqdm` to the `dev` group; normalized repository Python formatting once (`docs/` and `research/` excluded from Ruff formatting so Markdown code fences remain verbatim); added minimal annotations in `src/file_processor.py`, `src/main.py`, and `src/story_flowchart.py`.
- Added `tool/dev_checks.py` (`commit-msg`, `hygiene`, `doc-links`), `tests/test_dev_checks.py` (14 collected tests), local-only `.pre-commit-config.yaml`, and `.github/workflows/ci.yml`.
- **Verification:** `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest -v` (69 passed), `.venv/bin/pre-commit run --all-files` all exit `0`.

#### Stage 0b (`M0.2`) — Documentation Parity & Live Stage Tracker *(Done — `d04ae89`)*

**Goal:** Finish v2 readiness with zero doc drift and a shared tracking surface any future session can follow.

- [x] Fixed `docs/troubleshooting.md` §8 to reflect that `asyncio_default_fixture_loop_scope = "function"` is now configured in `pyproject.toml` and the warning is resolved (no stale claim about unset config).
- [x] Fixed `docs/agent-workflow.md` §1 Rule 6 to allow explicitly marked planned milestones under `docs/` (not only implemented code), matching `AGENTS.md` and `docs/README.md`.
- [x] Fixed `docs/agent-workflow.md` §4 split-commit gate list to include format check, lint, `mypy`, and `pytest` (all enforced gates).
- [x] Fixed `docs/agent-workflow.md` §6 Sync Matrix duplicate research link and added a dedicated cross-session tracking section (§7).
- [x] Replaced this document with the live Session Progress Board + Stage 0a–9 cards and added the `AGENTS.md` active-stage pointer.
- [x] Updated `docs/README.md`, `README.md`, `docs/features.md`, and `docs/changelog.md` to reference the live tracker and record the doc parity cleanup.
- **Acceptance:** `tool/dev_checks.py doc-links` valid across all Markdown files; all quality gates pass with 69 collected tests.

**Handoff Note:** No code or test behavior changed in Stage 0b; baseline `c77b437` documentation parity fixes landed in `d04ae89` with 69 collected tests.

---

### Milestone 1 — Dual-Tier Validation & Auto-Healing *(Completed)*

#### Stage 1 (`M1.1`) — Core Validation & Auto-Heal Engine *(Done — `6767068`)*

**Goal:** Build a standalone `src/validation.py` module that validates every candidate translation against hard game-text invariants and soft quality signals, auto-heals benign spacing drift, and produces concise Vietnamese corrective feedback. Do not wire it into the engine in this stage.

**Reference implementation to adapt:** `origin/refactor/v2:lom_translate/validation.py` (`873aa15`) — port semantics into `src/validation.py`, not the old package layout.

**Target files:**
- `src/validation.py` (new)
- `tests/test_validation.py` (new)
- Documentation after code lands: `docs/testing.md`, `docs/modules.md`, `docs/function-reference.md`, `docs/changelog.md`, this tracker, and `AGENTS.md` baseline if test counts change.

**Implementation checklist:**
- [x] Define validation data models (`ValidationSeverity`, `ValidationIssue`, `ValidationContext`, `ValidationResult` with `diagnostic_feedback`) and typed validator interfaces.
- [x] Implement `auto_heal_tokens(text)`: normalize benign LLM spacing around markers/tokens/tags (`[ || ]` -> `[||]`, `[ | ]` -> `[|]`, `[ {0} ]` -> `[{0}]`, `[ 0 ]` -> `[0]`, `{ 0 : N0 }` -> `{0:N0}`, `{{ 0 : N0 }}` -> `{{0:N0}}`, `{ title }` -> `{title}`, `{{ title }}` -> `{{title}}`, `</ color>` -> `</color>`, `< color = value >` -> `<color=value>`, `< color >` -> `<color>`) without altering normal Vietnamese text or dropping tokens.
- [x] Implement hard validators:
  - `OutputExistenceValidator`: reject empty, whitespace-only, `null`, or placeholder outputs.
  - `TokenIntegrityValidator`: preserve all source tokens and [Legend of Mortal](./game-text-integrity.md) markers (`[|]`, `[||]`, `{{0:N0}}`, `{0:N0}`, `{title}`, `{{title}}`, `[{0}]`, `[{{0}}]`, and any source tokens) exactly; report missing/extra tokens.
  - `RichTextTagIntegrityValidator`: preserve balanced/well-formed Unity rich-text tags (`<color=...>`, `</color>`, `<b>`, `</b>`, `<i>`, `</i>`, `<size=...>`, `</size>`, `<material=...>`, `</material>`, including void tags `sprite`/`quad`).
  - **Marker-space note:** `src/utils.py:preprocess_text()` encodes `\r` -> `[|]` and `\n` -> `[||]`, and `postprocess_text(for_json=True)` restores them. Stage 1 must treat `[|]`/`[||]` as first-class tokens so validation runs consistently before post-processing and does not false-fail newline markers.
- [x] Implement soft validators:
  - `LingeringCJKValidator`: detect untranslated Chinese/CJK characters left in Vietnamese output (CJK Unified Ideographs, Extension A, Compatibility Ideographs).
  - `VerbatimIdentityValidator`: detect output identical to non-trivial source text.
  - `GlossaryComplianceValidator`: check injected source -> target glossary pairs appear in the translation (use matched terms for the entry; avoid false warnings on valid variants).
  - `LengthRatioValidator`: detect extreme source/target length ratio anomalies.
- [x] Implement `validate_translation(...)` and `soft_validate_translation(...)` entry points returning structured results and concise Vietnamese corrective feedback (validator name, failed rule, violated tokens/terms; never include secrets).
- [x] Ensure importing `src.validation` has zero side effects (no file/env reads, no log creation).

**Acceptance tests & checks:**
- [x] Unit tests cover auto-heal cases, every hard/soft validator with valid and failing cases, placeholder rejection, CJK detection, balanced vs unbalanced rich-text tags, glossary term variants, length-ratio boundaries, empty/None inputs, and diagnostic feedback content.
- [x] Confirm auto-healing does not alter normal Vietnamese text or strip valid tokens.
- [x] Add `tests/test_validation.py` entries to the Testcase Catalog in [`docs/testing.md`](./testing.md) and update test totals.
- [x] All quality gates pass (`ruff format --check .`, `ruff check .`, `mypy`, `pytest -v`, `pre-commit run --all-files`).

**Handoff notes for Stage 2:** `tests/test_validation.py` may be updated in Stage 2 only if shared test fixtures are needed. Stage 2 will wire these validators into `src/config.py`, `src/translator.py`, and `src/file_processor.py`.
- **Ported decisions:** full-brace token alternation recognizes `[{{0}}]`/`{{0:N0}}` before inner `{...}` and `[|]`/`[||]` as first-class markers; `auto_heal_tokens()` normalizes double-brace bracketed spacing before validation; extra tokens fail hard alongside missing tokens; glossary matching is NFC + casefold + whitespace-normalized and accepts tuple/list/dict (`Original`/`Translated` plus common aliases).
- **Integration contract:** pass marker-space `original_text` and candidate text to `validate_translation()` before `postprocess_text()`; `glossary_matches` accepts `prompt_data["glossary_matches"]`. `ValidationResult.healed_text` is the validated candidate to post-process. Optional `hard_validators`/`soft_validators` sequences override defaults; `ValidationResult.diagnostic_feedback` is ready for corrective re-prompts and contains no secrets. Stage 1 is standalone and imports no project modules at runtime.

---

#### Stage 2 (`M1.2`) — Validation Config & Bounded Corrective Re-Prompt Integration *(Done — `15244fa`)*

**Goal:** Wire Stage 1 validation into the translation pipeline with configurable switches, auto-healing, bounded corrective re-prompts, safe hard-exhaustion fallback, and soft-exhaustion warnings.

**Depends on:** Stage 1 (`M1.1`) — Done
**Reference implementation to adapt:** `origin/refactor/v2:lom_translate/translator.py` and `prompt.py` (`873aa15`) — adapt retry/correction semantics to the existing `TranslationEngine`.

**Target files:**
- `src/config.py` + `config.toml.template`
- `src/translator.py`
- `src/file_processor.py`
- `src/logger.py` (only if structured validation warning logging requires it)
- `tests/test_config.py`, `tests/test_translator.py`, `tests/test_file_processor.py` (plus validation integration tests)
- Documentation: `docs/configuration.md`, `docs/features.md`, `docs/architecture.md`, `docs/testing.md`, `docs/function-reference.md`, `docs/changelog.md`, this tracker.

**Implementation checklist:**
- [x] Add `ValidationConfig` under `[validation]` in `config.py` and `config.toml.template` with at least `enabled = true`, `auto_heal = true`, `soft_max_retries = 2`, and per-validator toggles/thresholds (e.g., lingering CJK, verbatim identity, glossary compliance, length ratio) with Pydantic validation constraints and zero import-time side effects.
- [x] Integrate validation into `TranslationEngine.translate_text()` (or a clearly documented helper called by it):
  - Apply `auto_heal_tokens()` to candidate responses before validation, then post-process for output.
  - Hard validator failure -> retry with concise corrective feedback appended to the next attempt prompt within bounded attempts; if exhausted, return original text with `TranslationResult.succeeded=False` so failed output is never cached.
  - Soft validator failure -> corrective re-prompt up to `soft_max_retries` (default `2`); after exhaustion accept the candidate translation and log structured warnings.
  - Guarantee finite total attempts (hard/soft budgets compose without an infinite loop when the model keeps returning invalid output).
- [x] Pass entry context needed by validators from `process_entry()` (`original_text`, preprocessed text/marker form, and `glossary_matches` from `prompt_data`) and propagate validation warnings/outcomes into stats/logging without putting failed translations into `translation_pairs`, `contextual_pairs`, or logs containing secrets.
- [x] Update existing translator/routing tests so validation defaults do not break pure routing/key-rotation tests (either mock compliant outputs or explicitly configure validation in those tests), and add integration tests for hard/soft paths.

**Acceptance tests & checks:**
- [x] Unit/integration tests cover: hard failure -> corrective re-prompt -> success; exhausted hard failure -> original returned with `succeeded=False` and never cached; soft failure -> re-prompted up to `soft_max_retries` then accepted with warnings; convergence/no infinite retry loop when mocked LLM repeatedly returns invalid output.
- [x] Auto-heal integration test verifies `[|]`/`[||]` markers and spacing artifacts survive validation and post-processing correctly.
- [x] Existing routing, key-rotation, fallback, cooldown, and caching tests remain green.
- [x] Docs updated (`configuration.md` schema, `features.md` marks M1 complete, `architecture.md`, `testing.md` catalog/totals, `function-reference.md`, `changelog.md`).

**Handoff notes for next session:** `ValidationConfig` defaults are `enabled=True`, `auto_heal=True`, `soft_max_retries=2`, all hard/soft validator toggles `True`, and thresholds `length_ratio_min=0.3`, `length_ratio_max=6.0`, `length_ratio_min_chars=6`, `short_phrase_max_chars=60` (model validator enforces `length_ratio_min < length_ratio_max`). `TranslationResult` now exposes `validation_warnings`, `validation_result`, `validation_retries`, and `validation_outcome` (`clean`, `soft_accepted`, `hard_failed`, `disabled`, `not_run`); `run_stats` and `TranslationLogger.run_summary()` add `validation_warnings`, `validation_retries`, and `validation_failures`. Auxiliary non-game-text LLM calls (e.g. relationship matrix JSON enrichment) opt out via `translate_text(..., validate_output=False)`. Suite is 115 collected tests across 11 modules; docs synchronized.

---

### Milestone 2 — Performance & Crash-Safe Persistence *(Completed)*

#### Stage 3 (`M2.1`) — Fast Glossary Matching (Aho-Corasick) *(Done — `32c945d`)*

**Goal:** Replace linear glossary substring scanning in `find_original_matches()` with a cached Aho-Corasick automaton while preserving exact output semantics.

**Depends on:** Stage 0b (independent of M1; can run in parallel if needed)
**Reference implementation to adapt:** `origin/refactor/v2:lom_translate/glossary.py` (`873aa15`) — adapt automaton + cache invalidation to the existing sync/async glossary loaders.

**Target files:**
- `pyproject.toml` + `uv.lock` (add `pyahocorasick>=2.0`; use a vetted fallback only if dependency policy blocks it)
- `src/glossary.py`
- `tests/test_glossary_and_utils.py`
- Documentation: `docs/modules.md`, `docs/function-reference.md`, `docs/changelog.md`, this tracker.

**Implementation checklist:**
- [x] Add `pyahocorasick>=2.0` dependency and update lockfile via `uv sync --group dev` (`uv add 'pyahocorasick>=2.0'`; locked at `2.3.1`).
- [x] Build/cache an Aho-Corasick automaton for glossary original -> translated lookup, including automatic invalidation when glossary contents change and no import-time construction.
- [x] Preserve longest-match-first ordering, duplicate-term behavior, and exact parity with the current linear implementation for overlapping terms, empty inputs, and large glossaries.

**Acceptance tests & checks:**
- [x] Parity tests compare old linear behavior vs Aho-Corasick on overlapping/substring terms, duplicate translations, empty glossary/empty text, and a large synthetic glossary.
- [x] Cache invalidation test mutates glossary entries and verifies updated matches are returned.
- [x] Importing `src.glossary` remains side-effect free.
- [x] Existing glossary auto-check, prompt-preparer, and translation tests remain green.
- [x] Docs updated (`modules.md`, `function-reference.md`, `features.md`, `testing.md`, `changelog.md`, tracker, README/AGENTS counts).

**Handoff notes for next session:** `pyahocorasick>=2.0` is a runtime dependency (`2.3.1` locked). The matcher caches up to 8 automata keyed by glossary dict identity + full item snapshot, rebuilds automatically on any content/order mutation, skips empty keys, deduplicates repeated occurrences, and preserves exact stable longest-first parity with the prior linear implementation. Suite is 119 collected tests across 11 modules; Stage 4 (`M2.2`) starts clean.

---

#### Stage 4 (`M2.2`) — Shared Atomic UTF-8 / JSON Persistence *(Done — `5db50c1`)*

**Goal:** Prevent partially-written or corrupted output files by adding shared atomic write helpers and adopting them across all generated outputs, glossaries, flowcharts, and matrices.

**Depends on:** Stage 0b
**Reference implementation to adapt:** `origin/refactor/v2` atomic write helpers (port into `src/utils.py`).

**Target files:**
- `src/utils.py` (new atomic helpers)
- `src/file_processor.py`, `src/main.py`, `src/glossary.py`, `src/story_flowchart.py`, `src/relationship_matrix.py` (all artifact/state writes)
- `tests/test_glossary_and_utils.py`, `tests/test_file_processor.py`, `tests/test_unity_assets.py` (and targeted tests for failure cleanup)
- Documentation: `docs/modules.md`, `docs/function-reference.md`, `docs/architecture.md`, `docs/game-text-integrity.md` (if line-break/UTF-8 write contract clarified), `docs/testing.md`, `docs/changelog.md`, tracker.

**Implementation checklist:**
- [x] Add shared atomic text and JSON write helpers in `src/utils.py` using UTF-8, `ensure_ascii=False`, a temporary file in the target directory, `os.replace`, and cleanup on error (support async callers cleanly where needed).
- [x] Adopt atomic writes for per-file translated JSONs, `translation_details.json`, `translation_pairs.txt`, glossary `.json`/`.txt`, `story_flowchart.json`, `relationship_matrix.json`, and related state/output files.
- [x] Preserve existing formatting contracts (JSON indentation/UTF-8, line-break escaping in `.txt` pairs, permissions where relevant).

**Acceptance tests & checks:**
- [x] Atomic helper tests verify UTF-8 + `ensure_ascii=False`, previous target file remains intact when a simulated write/serialization failure occurs, and no temp files are left behind.
- [x] Output writer tests confirm atomic adoption across JSON/TXT details/pairs/glossary/flowchart/matrix paths.
- [x] Existing Unity asset, flowchart, matrix, and glossary tests remain green.
- [x] Docs updated.

**Handoff notes for next session:** Atomic helpers live in `src/utils.py` (`atomic_write_text`, `atomic_write_json`, `async_atomic_write_text`, `async_atomic_write_json`) and preserve target permissions on overwrite. Per-file JSONs, details/pairs, glossary JSON/TXT, flowchart/matrix JSON, Unity extraction JSON/patch scripts, and `tool/` glossary writers now use them. Suite is 124 collected tests across 11 modules; Stage 5 (`M3.1`) starts clean.

---

### Milestone 3 — Reliability, Throughput & Workflow UX *(Completed — Stages 5–9 Done)*

#### Stage 5 (`M3.1`) — Failed-Entries Report & `--retry-failed` Workflow *(Done — `1580c58`)*

**Goal:** Make failed translations inspectable and recoverable without re-running an entire job.

**Depends on:** Stages 2 & 4
**Target files:** `src/file_processor.py`, `src/main.py`, `tests/`; docs (`docs/cli-usage.md`, `docs/configuration.md` if new defaults, `docs/features.md`, `docs/testing.md`, `docs/modules.md`, `docs/function-reference.md`, `docs/changelog.md`, tracker).

**Implementation checklist:**
- [x] Export failed entries to `<output_dir>/failed_entries.json` (atomic write) with source file, optional entry `Index`, `Name`, original text, `Mode`, `Task`, route/attempt context, error, and validation failure details; omitted/removed when zero failures remain.
- [x] Add `--retry-failed <path>` CLI flag to `lom-translate` to load and validate failed entries, reprocess only those entries, and atomically update per-file JSONs, `translation_details.json`, and `translation_pairs.txt` without overwriting successful translations.
- [x] Clear/update the failed report as entries recover; failed retries remain uncached and recorded (including refresh of route/error/validation metadata and errors for missing/unmatched entries).

**Acceptance tests & checks:**
- [x] Tests simulate partial failures followed by retry success: failed entries report schema, only failed entries reprocessed, successful entries untouched, outputs/details/pairs updated atomically.
- [x] Exhausted retries keep failures uncached and preserve original text.
- [x] CLI flag help/validation tests and docs updated.

**Handoff notes for next session:** `FAILED_ENTRIES_FILENAME`/`load_failed_entries_report()`/`write_failed_entries_report()`/`retry_failed_entries()` live in `src/file_processor.py`; `TranslationResult.last_route` provides route metadata on exhaustion, and `--retry-failed` is wired in `src/main.py` only for `translate`/`improve` with pre-log report validation and skipped pre-flight glossary sync. Reports use `{"Mode", "FailedCount", "Entries": [{File, Index?, Name, Original, Mode, Task, Route, Error, ValidationOutcome, ValidationRetries, ValidationWarnings}]}` and are written only when failures exist; stale reports are removed on clean runs or when retry clears all failures. Retry updates only recovered per-file outputs, matching details records, and replacement/appended pairs lines atomically while preserving successful data, flowchart order, and dialogue windows. Suite is 131 collected tests across 11 modules; Stage 6 (`M3.2`) starts from a clean tree.

---

#### Stage 6 (`M3.2`) — Crash-Safe Incremental Checkpoint & Resume *(Done — `5a8ad6c`)*

**Goal:** Let interrupted multi-hour runs resume without duplicate LLM calls.

**Depends on:** Stage 4
**Target files:** `src/file_processor.py`, `src/main.py`, `src/config.py`, `tests/`; docs (`docs/configuration.md`, `docs/cli-usage.md`, `docs/architecture.md`, `docs/features.md`, `docs/testing.md`, `docs/changelog.md`, tracker).

**Implementation checklist:**
- [x] Add an atomic checkpoint state file (path/configurable under output/state dir) recording completed entries/files and safe cache entries with file/entry keys that preserve `{Name}::{Original}` story isolation.
- [x] Flush checkpoints periodically and/or per completed file; resume via `--resume` (and config/documentation) skips already-completed entries/files without LLM calls.
- [x] Handle missing/corrupt checkpoint gracefully with warning; remove/archive checkpoint on clean completion.

**Acceptance tests & checks:**
- [x] Simulated interruption mid-run + resume test proves completed entries make no duplicate LLM calls and final outputs match an uninterrupted run.
- [x] Failed entries are never marked completed in checkpoint state.
- [x] Corrupt/missing checkpoint recovery test passes.
- [x] Docs updated.

**Handoff notes for next session:** `CheckpointManager`/`load_checkpoint_state()` live in `src/file_processor.py`; default checkpoint path is `<output_dir>/state/checkpoint.json`, overridden by `[run].checkpoint_file` or `--checkpoint-file`. State schema V1 stores `Files.<file>.{Completed, Entries}` plus `Cache.Shared` and per-file `Cache.Contextual` (`{Name}::{Original}`); entry identity is index + `Name` + stripped `Original`. Flushes are atomic after every completed file and every `checkpoint_interval` completed entries (`10` default); failed entries are never recorded/cached, failed files stay `Completed=false`, and `has_errors` retains the checkpoint on file errors or failures. `--resume` (or `[run].resume=true`) skips fully completed files without prompt prep/LLM calls and reuses/records completed entries in partial files while rebuilding live story dialogue windows; clean runs clear the checkpoint, missing/corrupt/version/mode-mismatched checkpoints warn and start fresh, and fresh runs overwrite ignored checkpoints. CLI `--resume`/`--checkpoint-file` are rejected in `glossary` mode and explicit `--resume` conflicts with `--retry-failed`. Suite is 137 collected tests (121 test functions across 11 modules); Stage 7 (`M3.3`) starts from a clean tree.

---

#### Stage 7 (`M3.3`) — Category-Aware Task Routing *(Done — `ae409e6`)*

**Goal:** Allow distinct task profiles for story dialogue versus UI/LegendInfo/short labels, falling back seamlessly to existing `translate`/`improve` tasks when unconfigured.

**Depends on:** Stage 0b
**Target files:** `src/config.py`, `config.toml.template`, `src/file_processor.py`, `src/main.py`, `tests/`; docs (`docs/configuration.md`, `docs/features.md`, `docs/architecture.md`, `docs/modules.md`, `docs/function-reference.md`, `docs/testing.md`, `docs/changelog.md`, tracker).

**Implementation checklist:**
- [x] Classify entries into routing categories (e.g., `Story/` / flowchart-mapped dialogue vs UI/LegendInfo/short non-story strings).
- [x] Support optional task profiles (e.g., `[tasks.translate_story]`, `[tasks.translate_ui]`, and improve equivalents) while defaulting missing task names to `[tasks.translate]` / `[tasks.improve]` so existing configs work unchanged.
- [x] Preserve cache safety, script-ordered story execution, and route override precedence (`--provider`/`--tier`/`--model`).

**Acceptance tests & checks:**
- [x] Config validation/resolution tests for optional category tasks and fallback to default tasks.
- [x] File processor tests prove story vs UI entries select distinct tasks when configured and default tasks when not.
- [x] CLI override compatibility tests pass; docs updated.

**Handoff notes for next session:** `ROUTING_CATEGORIES = ("story", "ui")` and `AppConfig.resolve_task_for_category()`/`resolve_category_routes()` live in `src/config.py`; `classify_entry_category()`/`resolve_entry_task_name()` live in `src/file_processor.py`, where `process_entry()` honors explicit `task_name` first, otherwise selects `<mode>_story`/`<mode>_ui` with fallback to `mode`, and `process_json_file()`/`retry_failed_entries()` leave `task_name` unset so both paths route per entry. `src/main.py` validates CLI overrides against the default task and all configured active category tasks before enabling file logging and logs the category mapping; `glossary` mode remains uncategorized. Optional category profiles are commented in `config.toml.template`. Suite is 141 collected tests (125 test functions across 11 modules); Stage 8 (`M3.4`, multi-entry batching for short non-story strings) starts from a clean tree and should keep story entries out of batches and preserve per-item cache/failure safety.

---

#### Stage 8 (`M3.4`) — Multi-Entry Batching for Short Non-Story Strings *(Done — `4a95e37`)*

**Goal:** Reduce API overhead and improve throughput for short UI/item/skill labels by batching them into structured multi-item prompts with automatic single-entry fallback.

**Depends on:** Stages 2 & 7
**Target files:** `src/file_processor.py`, `src/translator.py`, `src/config.py`, `config.toml.template`, `tests/`; docs (`docs/configuration.md`, `docs/features.md`, `docs/architecture.md`, `docs/testing.md`, `docs/changelog.md`, tracker).

**Implementation checklist:**
- [x] Add configurable batching (enable/size/category eligibility) for short non-story entries; build structured JSON-output prompts that preserve entry keys/order.
- [x] Validate every batched item using Stage 1/2 validators; if the batch response is malformed, partial, or hard-invalid, fall back to individual single-entry calls without losing order or poisoning caches.
- [x] Keep story entries out of batching (preserve dialogue window/context and `{Name}::{Original}` caching).

**Acceptance tests & checks:**
- [x] Mocked batch response test proves fewer LLM calls, correct order restored, and per-item validation passes.
- [x] Malformed/partial batch response triggers single-entry fallback with identical final output.
- [x] Existing story/cache/validation tests remain green; docs updated.

**Handoff notes for next session:** `BatchingConfig` (`[batching]`: `enabled=False`, `batch_size>=2` default 4, `max_entry_chars>=1` default 80, `eligible_categories=["ui"]` rejecting `"story"`) lives in `src/config.py`; batch prompt/parser/engine validation live in `src/translator.py` (`BatchTranslationItem`, `BatchTranslationResult`, `build_batch_translation_prompt()`, `parse_batch_translation_response()`, `TranslationEngine.translate_batch()`); eligibility/grouping/fallback live in `src/file_processor.py` (`is_batch_eligible_entry()`, `_make_batch_item()`, `_run_validated_batch()`, batch chunks in both `process_json_file()` and `retry_failed_entries()`). Batch chunks require `>=2` entries and group by resolved category task; any batch failure falls back to individual calls for the entire chunk, so output order, shared/contextual caches, checkpoint records, failure reports, and validation stats stay identical to single-entry execution. Suite is 152 collected tests (136 test functions across 11 modules); Stage 9 (`M3.5`) starts from a clean tree.

---

#### Stage 9 (`M3.5`) — `--dry-run` Preview & Proofreading Diff Export *(Done — `HEAD`)*

**Goal:** Give users cost/throughput visibility before running and human-reviewable side-by-side diffs after running.

**Depends on:** Stages 3, 4 & 7
**Target files:** `src/main.py`, new `tool/export_diff.py` (if implemented as a standalone utility, register/document it), tests; docs (`docs/cli-usage.md`, `docs/modules.md`, `docs/function-reference.md`, `docs/features.md`, `docs/testing.md`, `docs/changelog.md`, tracker).

**Implementation checklist:**
- [x] Add `--dry-run` to `lom-translate`: perform zero LLM calls, report cache hit estimate (glossary/pairs/old cache), entries to translate by category, approximate token/character volume, and active route chain; avoid writing translation outputs.
- [x] Add proofreading diff export (side-by-side HTML and/or CSV: `Name`, `Original`, `Raw`, `Translated`, glossary highlights, validation warnings) as a reusable function/CLI (`tool/export_diff.py`).
- [x] Document flags/usage and keep exports UTF-8 (`ensure_ascii=False` for JSON/data artifacts).

**Acceptance tests & checks:**
- [x] Dry-run tests assert zero calls to `litellm.acompletion`, accurate cache/task-count reporting on synthetic inputs, and no output artifact creation.
- [x] Export tests verify UTF-8 HTML/CSV content, side-by-side columns, glossary highlights, and validation warnings.
- [x] Docs updated (including any new tool script registration per `docs/agent-workflow.md` Sync Matrix).

**Handoff notes for next session:** `--dry-run` is wired in `src/main.py` (`build_dry_run_report()`, `log_dry_run_report()`), validates mode/report combinations before any writes, skips pre-flight glossary LLM sync, never enables file logging, and never creates output/state/log artifacts. `tool/export_diff.py` (`lom-export-diff`) supports HTML and CSV via `render_diff_html()`, `render_diff_csv()`, and `export_diff()`, loads optional glossary JSON/TXT and `failed_entries.json` warning reports, infers CSV from `.csv` output suffix (otherwise HTML), and writes atomically. Suite is 156 collected tests (140 test functions across 12 modules); the v2 refactor plan is complete and no further stages are planned.

---

## 4. Per-Stage Quality Gates & Definition of Done

Run from the repository root before every commit; all must exit `0`:

```bash
.venv/bin/ruff format <changed_py_files>
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -v
.venv/bin/pre-commit run --all-files
.venv/bin/python tool/dev_checks.py doc-links
```

Definition of Done for any stage:
1. Code follows `src/` Python 3.12 typing, explicit `encoding="utf-8"`, `ensure_ascii=False`, zero import side effects, and failure-safe caching (failed translations never cached).
2. Tests mock `src.translator.litellm.acompletion` and `src.translator.asyncio.sleep`; no live API keys or game files required.
3. `docs/testing.md` Testcase Catalog and test totals are synchronized.
4. Every affected doc is updated in the same session, including [`docs/changelog.md`](./changelog.md), and this Stage Tracker's Progress Board + Stage Card Handoff Note.
5. Commit is atomic and follows Conventional Commits (validated by the `commit-msg` pre-commit hook).

---

## 5. Milestone-to-Roadmap Mapping

| Milestone / Stage | Roadmap Phase in [`features.md`](./features.md) | Relevant Research |
| --- | --- | --- |
| M1 (Stages 1–2): dual-tier validation, auto-heal, bounded re-prompt | Phase 1 — Translation QA & Reliability | [`research/translation-techniques-openweight.md`](../research/translation-techniques-openweight.md), [`research/update-2026-12-newest-models.vi.md`](../research/update-2026-12-newest-models.vi.md), [`research/llm-translation-tools-report.md`](../research/llm-translation-tools-report.md) |
| M2 (Stages 3–4): Aho-Corasick matching, atomic persistence | Phase 2 — Translation Quality & Throughput / reliability | [`research/translation-techniques-openweight.md`](../research/translation-techniques-openweight.md) |
| M3 (Stages 5–9): retry-failed, checkpoint/resume, category routing, batching, dry-run & diff export | Phase 1 reliability + Phase 2 throughput + Phase 3 workflow UX | [`research/llm-translation-tools-report.md`](../research/llm-translation-tools-report.md), [`research/translation-techniques-openweight.md`](../research/translation-techniques-openweight.md), [`research/prompt-language-guidance.md`](../research/prompt-language-guidance.md), [`research/address-and-names-cn-en-jp-to-vn.md`](../research/address-and-names-cn-en-jp-to-vn.md) |
