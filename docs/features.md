# Features & Roadmap

This document catalogs every implemented capability of **`lom-vie-translate` (`v0.2.0`)** and outlines the phased improvement roadmap grounded in the repository's localization research.

For architecture diagrams and internal algorithms, see [System Architecture](./architecture.md) and [Function Reference](./function-reference.md). For setup and commands, see [Configuration Guide](./configuration.md) and [CLI Usage](./cli-usage.md).

---

## Implemented Features (`v0.2.0`)

### 1. Zero-UABEA Unity Asset Unpack & Patch

Direct binary parsing and repacking for ***Legend of Mortal***'s **Unity 2020.3.49f1 (`SerializedFile` format v22)** assets inside `Mortal_Data/` (`src/unity_assets.py`), removing any need for external UABEA workflows:

- **Read-Only Unpacking (`lom-unpack-game`)**:
  - Scans `Mortal_Data/` without modifying game files and extracts all `LeanLanguageCSV` `MonoBehaviour` localization tables matching `--language` (default `ChineseSimplified`) to UTF-8 JSON files (`Resource/LeanLocalJson/`).
  - Simultaneously extracts Lua story scripts and character metadata into `story_flowchart.json` and builds the Vietnamese wuxia pronoun ruleset in `relationship_matrix.json`.
- **Safe Patch Building, Installation & Restore (`lom-patch-game`)**:
  - **`build` mode**: Rebuilds modified Unity v22 assets (with exact 4-byte alignment) into a standalone patch directory (`patch_output/Mortal_Data/`) without touching `Mortal_Data/`. Automatically generates cross-platform installer/uninstaller scripts (`install_patch.sh`, `uninstall_patch.sh`, `install_patch.bat`, `uninstall_patch.bat`), `README_PATCH.txt`, and an optional distributable `lom_vietnamese_patch.zip` (`--zip`).
  - **`install` mode**: Installs either from a pre-built `--patch-dir` or directly from `--json-dir`. Creates `<asset>.bak` backups before overwriting each asset (preserving existing `.bak` files on repeated installs so original game files are never overwritten by a prior patch).
  - **`restore` mode**: Restores every `<asset>.bak` inside `Mortal_Data/` back to its original `<asset>` filename and removes the `.bak` file.

---

### 2. Multi-Provider Async LLM Engine (`litellm`)

Built in `src/translator.py` and configured through a validated Pydantic v2 TOML schema (`src/config.py`):

- **Local & Cloud Backends from One Config**:
  - **Local OpenAI-compatible servers** (`local_openai`): LM Studio (`http://localhost:1234/v1`), llama.cpp (`http://localhost:8080/v1`), and vLLM (`http://localhost:8000/v1`), with keyless `default_api_key` support.
  - **Google Gemini** (`gemini`): Separate `free` and `paid` tiers with pre-configured `gemma-4-26b`, `gemma-3-27b`, and `gemini-2.5-flash`.
  - **OpenRouter** (`openrouter`): Separate `free` (auto-applying `:free` `model_suffix`) and `paid` tiers with pre-configured `deepseek-v3`.
- **Universal Per-`(provider, tier)` Multi-Key Round-Robin Rotation**:
  - Every provider tier reads comma-separated API keys from its `.env` variable (`api_key_env`) into a thread-safe `KeyPool`, rotating round-robin across attempts.
- **Independent Per-Tier Concurrency & Rate Limiting**:
  - Each `(provider, tier)` pair maintains its own `_TierLimiter` (`asyncio.Semaphore(max_concurrent)` + monotonic clock lock enforcing `rate_limit_delay` without negative sleeps).
- **Ordered Fallback Chains & Global Cooldown Cycles**:
  - Tasks define `primary` + ordered `fallbacks` and `max_global_retries`.
  - Unconfigured routes (`requires_api_key = True` with no env keys) are skipped with a warning so fallbacks proceed cleanly.
  - When all routes fail in a pass, the engine waits `routes[0].quota_cooldown` seconds before starting the next global retry cycle (skipping cooldown if zero routes were runnable).
  - Internal LiteLLM retries are disabled (`num_retries=0`) so key rotation and route fallback remain strictly deterministic.
- **Secret Hygiene**:
  - Raw API keys are masked in logs (`logger.api_call`) and scrubbed from exception strings (`_sanitize_error`) before logging or returning error metadata.

---

### 3. Three CLI Modes + Dedicated Glossary Refinement

`lom-translate` (`src/main.py`) and `lom-improve-glossary` (`tool/improve_glossary.py`) support four distinct localization workflows:

| Workflow | Entry Point | LLM Task Used | Behavior |
| --- | --- | --- | --- |
| **Translate** | `lom-translate -m translate` | `translate` (or optional `translate_story` / `translate_ui`) | Translates `ChineseSimplified` JSONs to Vietnamese; runs pre-flight glossary auto-check & sync by default; optional `[batching]` batches short non-story entries. |
| **Improve** | `lom-translate -m improve -rd <raw_dir>` | `improve` (or optional `improve_story` / `improve_ui`) | Refines existing raw Vietnamese translations against Chinese originals; runs pre-flight glossary auto-check & sync by default; optional `[batching]` batches short non-story entries. |
| **Glossary Sync** | `lom-translate -m glossary` | `improve_glossary` (fallback: `translate`) | Standalone glossary extraction, outdated check, LLM translation of missing terms, and flowchart/matrix `vi_name` sync; exits without creating `output_dir/(json, details, pairs)` and requires no `--old-dir`. |
| **Glossary Refinement** | `lom-improve-glossary` | `improve_glossary` | Asynchronously refines every entry of an existing glossary JSON using `build_translation_prompt`, writing `improved_glossary_prompts_<stem>.json` (`Name`, `Original`, `RawTranslated`, `Translated`). |

Per-entry category routing selects `[tasks.translate_story]` / `[tasks.improve_story]` for `Story/` and flowchart-mapped dialogue, `[tasks.translate_ui]` / `[tasks.improve_ui]` for UI, `LegendInfo`, items/skills, and short non-story labels, and falls back to `[tasks.translate]` / `[tasks.improve]` when those optional tasks are absent.

---

### 4. Pre-Flight Glossary Auto-Check & Sync

Implemented in `autocheck_and_sync_glossary` (`src/glossary.py`) and enabled automatically before `translate`/`improve` runs when `[run].auto_sync_glossary = true` (skip with `--no-auto-glossary`):

- **Structured 4-Category Candidate Extraction (`extract_game_glossary_candidates`)**:
  - Scans `ChineseSimplified` JSONs in `--input-dir` (plus `flowchart.characters` when provided) across 4 domain categories:
    1. `characters`: `Character/`, `CharacterTitle/`, `CombatCharacter/Name/`, `CombatCharacter/Title/`, `PlayerInfo/Lover/`, `PlayerInfo/Title/`, `EnemyTeam/`
    2. `martial_arts`: `Book/Name/`, `CombatSkill/Name/`, `BattleSkill/Name/`, `BattleSkill/Brother1/`, `PlayerTalent/Name/`
    3. `locations`: `Position/Name/`, `Position/title/`, `MapPosition/Name/`, `Facility/Name/`, `Facility/Title/`
    4. `items_lore`: `Equip/Name/`, `Misc/Name/`, `_Misc/Name/`, `Special/Name/`, `Library/Title/`, `Flag/Name/`
  - Attaches rich paired context to each term: character biographies (`CharacterIntro0..4`), companion names/titles, flowchart gender/aliases/traits, item/skill descriptions (`*/Desc/`), `Position/desc`, and deduplicated `Facility/Effect` lines.
  - Automatically filters out empty text, `SPECIAL_CHARS`, `ANONYMOUS_CHARACTER_NAMES` (`？？？`, `???`, `蒙面人`, `少女`, `玄衣少年`, `斗笠人`, `商人`), `{title}`/`{{title}}` templates, and pure punctuation/numbers.
- **3-Way Glossary Synchronization**:
  1. **Outdated check**: Any existing `Name` whose source `Original` Chinese text changed is invalidated and queued for re-translation.
  2. **In-sync & deterministic reuse**: Matching entries (and manual/custom entries not in the candidate scan) are preserved with **zero LLM calls**; duplicate originals and curated characters (`CURATED_CHARACTERS`, with safeguards for anonymous names and variant IDs) are reused deterministically.
  3. **Wave-ordered LLM translation**: Missing/outdated terms are deduplicated by `Original` and translated in two waves via `build_glossary_term_prompt`:
     - **Wave 1 (`characters`)** translates character names and titles first.
     - **Wave 2 (`martial_arts`, `locations`, `items_lore`)** translates afterwards so compound martial arts, locations, and items automatically receive newly translated character names as sub-term glossary matches.
- **Failure Safety & Persistence**:
  - Failed or empty LLM responses (`succeeded=False`) are counted in `stats["failed"]` and **never** written into the glossary.
  - Persists both UTF-8 JSON list (`ensure_ascii=False`) and deduplicated escaped `.txt` (`original=translated`), creating missing files/directories automatically.
  - Automatically calls `sync_characters_from_glossary` and `sync_matrix_characters` to update `vi_name` in `story_flowchart.json` and `relationship_matrix.json` on disk when updated.

---

### 5. Story Flowchart & Relationship Matrix (*Xưng Hô*) Context

Implemented across `src/story_flowchart.py`, `src/relationship_matrix.py`, `src/prompt_preparer.py`, and `src/file_processor.py`:

- **Lua Story Script Extraction**: Parses *Legend of Mortal* Lua scripts in `Mortal_Data/` to recover scene IDs, titles, branch paths, ending IDs, speaker IDs, custom speaker names, line types, portrait moods, listeners on stage, and relationship deltas.
- **Vietnamese Wuxia *Xưng Hô* Resolution**: `RelationshipMatrix.resolve_pair()` supplies `PronounRule` directives (`self_pronoun`, `target_pronoun`, `third_person`, `tone`, `stage_id`) for each active `(speaker, listener)` pair on stage, with optional LLM enrichment via `lom-build-matrix --enrich-with-llm`.
- **Script-Ordered Execution with Sliding Dialogue Window**:
  - Mapped `Story/` entries are grouped by `script_id` and executed in flowchart order (`_order_script_items`, with topological fallback on `prev_keys`/`next_keys`), while distinct scripts and non-story entries execute concurrently under the shared semaphore.
  - Before translating each story line, `_inject_dialogue_window()` injects up to `dialogue_window` (default `4`, `-dw`) preceding lines as `- Speaker: Original => Translated` plus `lookahead=1` upcoming line as `- Speaker: Original`.
  - Final output JSON preserves the exact original entry order of the source file.
- **Context-Safe Caching (`{Name}::{Original}`)**:
  - Story-contextual entries cache only inside per-file `contextual_pairs` keyed by `f"{Name}::{original_text}"` and never read/write the bare-text shared `translation_pairs`. Identical short Chinese lines (e.g. `"是。"` or `"住手！"`) spoken by different characters in different relationships therefore never collide.
- **Context-Aware Improvement Prompt**:
  - In `improve` mode, entries with active story context use `CONTEXT_AWARE_IMPROVE_RULE_PROMPT` (instructing the LLM to prioritize the flowchart & *xưng hô* matrix and fix incorrect pronouns in the raw translation) instead of the generic `IMPROVE_RULE_PROMPT`.

---

### 6. 3-Tier Cache with Failure Protection & Game-Text Integrity

Implemented in `process_entry` (`src/file_processor.py`) and `src/utils.py`:

- **Tier 0 (Short-Circuit)**: Empty/whitespace strings and exact `SPECIAL_CHARS` (`？？？`, `{{title}}`, `???`, `[{{0}}]`, `[{0}]`, `[|]`, `[||]`, `……。`, `……！`) pass through verbatim without calling an LLM.
- **Tier 1 (Glossary Exact Match)**: Exact match on stripped `original_text` in `original_to_translated`.
- **Tier 2 (In-Run Deduplication)**: `contextual_pairs` (`{Name}::{Original}`) for story-contextual lines; raw unescaped `translation_pairs` for non-contextual lines (escaping to literal `\r`/`\n` occurs only when writing `translation_pairs.txt`).
- **Tier 3 (Previous-Translation Cache)**: Optional reuse from `--old-dir` (aligned JSON folder) or `--old-file` (single JSON/TXT file).
- **Cache Integrity Guarantee**: `process_entry` checks `result.succeeded`. Failed translations increment `run_stats["failed"]`, keep original text in output JSON, and are **never** stored in `translation_pairs`, `contextual_pairs`, or the sliding window's `translated_by_key`.
- **Dual-Tier Validation, Auto-Healing & Bounded Corrective Re-Prompts (Stage 2 / M1.2)**:
  - `config.toml` `[validation]` (`ValidationConfig`) configures `enabled`, `auto_heal`, `soft_max_retries` (default `2`), all hard/soft validator toggles, and length-ratio thresholds with Pydantic constraints.
  - Candidate responses are auto-healed and validated in marker space before post-processing. Hard failures append Vietnamese corrective feedback to the next bounded route/global attempt; exhaustion returns the original text with `succeeded=False` (`validation_outcome="hard_failed"`) and never poisons caches. Soft failures re-prompt up to `soft_max_retries`, then accept with warnings (`"soft_accepted"`).
  - `run_stats` and `TranslationLogger.run_summary()` report `validation_warnings`, `validation_retries`, and `validation_failures`; auxiliary JSON enrichment opts out via `translate_text(..., validate_output=False)`.
- **Format & Encoding Preservation**: Supports both `{"entries": {"Array": [...]}}` and direct `{"entries": [...]}` schemas via `parse_json_entries()`; uses 4096-byte fast language header scanning with full-file JSON fallback; always writes UTF-8 with `ensure_ascii=False`. See [Game-Text Integrity](./game-text-integrity.md).

---

### 7. Structured Outputs & Lazy Logging

Every `translate`/`improve` run produces:

1. **Per-File Translated JSONs** (`<output_dir>/json/<filename>.json`): Preserves exact input schema (`entries.Array` or direct `entries` list).
2. **Consolidated Details** (`<output_dir>/details/translation_details.json`): List of `{"Name", "Original", "Raw", "Translated"}` (`"Raw"` is populated in `improve` mode and `null` in `translate` mode).
3. **Deduplicated Pairs** (`<output_dir>/pairs/translation_pairs.txt`): `original=translated` lines with `\r`/`\n` escaped to literal `\r`/`\n`.
4. **Failed-Entries Report** (`<output_dir>/failed_entries.json`, written only when failures exist): `{"Mode", "FailedCount", "Entries": [...]}` where each record captures `File`, optional `Index`, `Name`, `Original`, `Mode`, `Task`, `Route`, `Error`, `ValidationOutcome`, `ValidationRetries`, and `ValidationWarnings`; stale reports are removed on clean runs.
5. **Incremental Checkpoint** (`<output_dir>/state/checkpoint.json` or configured path, `translate`/`improve` only): Atomic JSON state recording completed entries/files and safe shared/contextual caches for `--resume`; removed on clean completion and retained after errors/failures.
6. **Lazy Run Logs** (`logs/translation_<timestamp>.log`): Opened via `logger.enable_file_logging()` only after CLI argument, report, and route validation succeed (running `--help` or importing modules never creates `logs/`).

### 8. Failed-Entries Report & Targeted Retry (Stage 5 / M3.1)

- **Report Export**: `process_entry()` collects structured failure metadata (`succeeded=False`) from `translate`/`improve` runs, including the last attempted route (`TranslationResult.last_route` fallback when `route_used` is absent), task, mode, validation outcome/retries/warnings, and entry index. `write_failed_entries_report()` persists the report atomically only when failures exist and removes stale reports when zero failures remain.
- **`--retry-failed <path>`**: Validates the report before creating `logs/` (accepting the report object, top-level list, or `Entries`/`entries`/`FailedEntries`, requiring `File`, `Name`, and `Original`; unsupported in `glossary` mode), skips pre-flight glossary auto-sync, and reprocesses only reported entries grouped by source file. Matching uses `Index` + `Name` + stripped `Original` with scan fallback; mapped story entries preserve flowchart script order and live dialogue windows.
- **Atomic Recovery Semantics**: Only files with at least one recovered entry rewrite their output JSON atomically, preserving successful translations and order; `translation_details.json` records are updated by `Name`/`Original`, and `translation_pairs.txt` lines are replaced or appended for recovered non-contextual pairs while preserving existing successful lines. The report is updated in place and removed when all entries recover; exhausted retries stay uncached, preserve original text, and remain recorded with refreshed error/validation fields.

### 9. Crash-Safe Incremental Checkpoint & Resume (Stage 6 / M3.2)

- **Checkpoint State (`CheckpointManager`)**: Writes atomically to `<output_dir>/state/checkpoint.json` (override with `[run].checkpoint_file` or `--checkpoint-file`) using `{"Version": 1, "Mode", "Files", "Cache"}`. Each completed entry stores `Name`, stripped `Original`, `Translated`, and `Contextual` keyed by source file and entry index; caches store safe raw shared pairs and per-file story-contextual pairs keyed `{Name}::{Original}`.
- **Flush & Failure Semantics**: Flushes atomically after every completed file and every `checkpoint_interval` (default `10`) completed entries (`--resume`/`[run].resume`). Failed entries are never recorded or cached; a file with any failure stays `Completed=false` while preserving successful entry records, and the checkpoint is retained after any file error or failure. Clean completion removes the checkpoint. Missing, corrupt, version-mismatched, or mode-mismatched checkpoints log a warning and start fresh; without `--resume` an existing checkpoint is ignored and overwritten.
- **Resume Behavior**: `--resume` seeds safe caches, skips fully completed files without prompt preparation or LLM calls, reuses completed entries (by index + `Name` + stripped `Original`) in partial files while reconstructing flowchart ordering and live dialogue windows for remaining lines, and retries failed/unprocessed entries. `--resume`/`--checkpoint-file` are rejected in `glossary` mode and explicit `--resume` cannot combine with `--retry-failed`.

### 10. Category-Aware Task Routing (Stage 7 / M3.3)

- **Entry Classification**: Before task/route resolution, `process_entry()` classifies each entry via `classify_entry_category()` as `story` (`Story/` prefix, or prepared prompt data carrying `story_context_header` / `script_id` from flowchart mapping) or `ui` (all other UI, `LegendInfo`, item/skill, and short non-story labels).
- **Optional Task Profiles & Fallback**: Configure `[tasks.translate_story]`, `[tasks.translate_ui]`, `[tasks.improve_story]`, and `[tasks.improve_ui]` using the standard `TaskConfig` schema; missing category tasks transparently fall back to `[tasks.translate]` / `[tasks.improve]`, keeping existing configs and behavior unchanged. `glossary` mode is not category-routed.
- **CLI Overrides, Cache & Flowchart Safety**: `--provider` / `--tier` / `--model` overrides are validated at startup against every active configured category task (before `logs/` creation) and applied to whichever task each entry resolves to. Story entries keep `{Name}::{Original}` contextual caching, script ordering, live dialogue windows, and failure-safe non-caching.

### 11. Multi-Entry Batching for Short Non-Story Strings (Stage 8 / M3.4)

- **Opt-In Config**: `[batching]` (`BatchingConfig`) exposes `enabled` (default `false`), `batch_size` (`>= 2`, default `4`), `max_entry_chars` (`>= 1`, default `80`), and `eligible_categories` (default `["ui"]`; `"story"` is rejected by validation).
- **Eligibility & Grouping**: Only short non-story entries in `translate`/`improve` mode whose category is allowed and that have no glossary, in-run pair cache, old-translation cache, or checkpoint hit are grouped by resolved task (Stage 7 routing) in source order; chunks require at least 2 entries. Story entries, long strings, cached/glossary/resumed entries, and singleton chunks always use the existing single-entry path. Both normal runs and `--retry-failed` retries batch eligible entries.
- **Structured Batch Prompt & Strict Parsing**: `TranslationEngine.translate_batch()` sends one JSON-output prompt listing `id`, `name`, marker-space `text`, optional `raw_translation`, and optional glossary pairs per item and requires a strict JSON response containing every expected id exactly once (`validate_translation` runs per item). Responses accept the documented `{"translations": [...]}` object (optionally fenced), a top-level list, or an id-to-text mapping; missing/duplicate/extra ids or malformed JSON fail the batch.
- **Fail-Closed Per-Item Validation & Fallback**: Any batch call failure, malformed/partial response, hard-invalid item, or empty post-processed item fails the whole chunk and automatically falls back to individual `process_entry()` calls for every item in that chunk. Final output order, `translation_pairs`, details, checkpoint records, `failed_entries.json`, and validation stats remain identical to single-entry execution; failed fallback entries are never cached or marked completed.

### 12. Dry-Run Preview & Proofreading Diff Export (Stage 9 / M3.5)

- **Zero-Call `--dry-run` Preview**: `lom-translate --dry-run` previews a `translate`/`improve` run without calling `litellm.acompletion`, skipping pre-flight glossary LLM sync, and without creating output directories, translated JSONs, details/pairs, failed reports, checkpoints, or log files. It loads existing glossary/cache files read-only and reports files/entries scanned, estimated cache hits (`glossary`, in-run `pairs`, `old_cache`), empty/`SPECIAL_CHARS` skips, entries needing translation by category (`story`/`ui`), estimated source characters and tokens, category-to-task mapping, and active route chain per task. Rejected in `glossary` mode and with `--retry-failed`.
- **Proofreading Diff Export (`lom-export-diff` / `tool/export_diff.py`)**: Reusable `render_diff_html()`, `render_diff_csv()`, and `export_diff()` helpers plus a CLI export side-by-side UTF-8 HTML or CSV from `translation_details.json` with `Name`, `Original`, `Raw`, `Translated`, optional glossary highlights (matched source/target terms highlighted in HTML, glossary column in CSV), and optional validation warnings joined from `failed_entries.json` by `Name` + stripped `Original`. Outputs are written atomically; `.csv` suffix selects CSV unless `--format` is specified.

---

## Phased Improvement Roadmap

The roadmap tracks completed modernization work and upcoming enhancements informed by our internal translation research (see [Research Index](../research/README.md)). Concrete v2 milestones, reference implementations, and acceptance criteria live in [`v2-refactor-plan.md`](./v2-refactor-plan.md).

### Phase 0 — Core Modernization & Multi-Provider Engine *(Completed)*

- Migrated packaging and environment management to `uv` + `pyproject.toml` + `.venv` (Python 3.12); removed legacy `build.py`, `GameTextTranslator.spec`, `config.cfg`, and `requirements.txt`.
- Replaced legacy `google.generativeai` SDK with `litellm`-based `TranslationEngine` supporting local OpenAI-compatible servers (`local_openai`) and cloud APIs (`gemini`, `openrouter`), with universal per-`(provider, tier)` multi-key round-robin rotation, per-tier rate limiting, ordered fallbacks, and global retry cycles.
- Introduced validated Pydantic v2 TOML configuration (`Provider -> Tier & Model -> Task`) with CLI route overrides (`--provider`, `--tier`, `--model`) and zero import-time side effects.
- Resolved critical bugs: multiline cache corruption, failed-translation cache pollution, direct-list `entries` crash in `improve` mode, JSON `dict`-format glossary missing `original_to_translated`, late `"Language"` key beyond byte 4096, `tool/improve_glossary.py` prompt/delay issues, lazy file logging, API key masking, and duplicate rule numbering in `improve` prompts.
- Established the `pytest` + `pytest-asyncio` test suite and `ruff` quality gate (see [Testing & QA](./testing.md)).

### Phase 0.5 — v2 Refactor Readiness & Developer Guardrails *(Completed)*

- **Clean v2 Baseline & Backlog:** Started `refactor/v2-next` from `main` (`e04e0f8`), preserved the August–December 2026 research reports under [`research/`](../research/README.md), and specified M1–M3 (dual-tier validation, Aho-Corasick/atomic writes, reliability/throughput) with acceptance criteria in [`v2-refactor-plan.md`](./v2-refactor-plan.md).
- **Type & Format Gates:** Added `mypy` (with the `pydantic.mypy` plugin) to dev dependencies, normalized all Python files to `ruff format` (excluding prose code fences under `docs/` and `research/`), and enforced type checks over `src/` and `tool/`.
- **Local Pre-Commit Hooks & CI:** Added `.pre-commit-config.yaml` hooks for Ruff check/format, `mypy`, full `pytest`, markdown relative-link checking, staged-file secret/artifact hygiene, and Conventional Commit validation via [`tool/dev_checks.py`](../tool/dev_checks.py), plus `.github/workflows/ci.yml` repeating the hard gates.
- **Doc Parity & Live Stage Tracker:** Fixed remaining readiness doc drift (resolved pytest-asyncio warning note, docs-vs-research boundary, split-commit gate list, duplicate sync-matrix link) and upgraded [`v2-refactor-plan.md`](./v2-refactor-plan.md) with a live Session Progress Board, Stage 0a–9 cards, and cross-session handoff protocol.
  - *Research/Workflow rationale*: Establishes repeatable automated QA and guarded commits before implementing M1–M3, complementing the automated post-generation QA loop in [Open-Weight Translation Techniques](../research/translation-techniques-openweight.md).
- **Dual-Tier Validation, Auto-Heal & Bounded Corrective Re-Prompts (Stages 1–2 / M1.1–M1.2 — Completed):** `src/validation.py` implements hard game-text checks (placeholder rejection, token/marker integrity in marker space, rich-text tag balancing/attributes), soft quality signals (CJK leakage, verbatim identity, glossary compliance, length ratio), `auto_heal_tokens()`, and Vietnamese `diagnostic_feedback`. Stage 2 wires these validators into `TranslationEngine.translate_text()` and `process_entry()` with `[validation]` config, bounded corrective re-prompts, failure-safe exhaustion, and validation stats/logging.
- **Fast Glossary Matching (Stage 3 / M2.1 — Completed):** `find_original_matches()` now uses a cached `pyahocorasick` Aho-Corasick automaton (bounded LRU keyed by dict identity + content snapshot, automatic invalidation on mutation) with exact longest-first parity to the prior linear scan.
- **Shared Atomic UTF-8/JSON Persistence (Stage 4 / M2.2 — Completed):** Added sync/async `atomic_write_text()`, `atomic_write_json()`, `async_atomic_write_text()`, and `async_atomic_write_json()` in `src/utils.py` (sibling temp file, `fsync`, `os.replace`, permission preservation, failure cleanup) and adopted them across per-file JSON outputs, `translation_details.json`, `translation_pairs.txt`, glossary JSON/TXT, flowchart/matrix JSON, Unity extraction JSON/patch scripts, and `tool/` glossary writers.

### Phase 1 — Translation QA & Reliability *(M1 Validation & Stages 5–6 Completed; Remaining Reliability Items Planned)*

- **Automated Placeholder & Leftover-CJK Validator**: Validate translated outputs against source game markers (`[|]`, `[||]`, `{{0:N0}}`, `{title}`, `[{0}]`, etc.) and unexpected remaining CJK characters, triggering targeted auto-retry with corrective feedback on violations. *(Completed: M1 in [`v2-refactor-plan.md`](./v2-refactor-plan.md) — Stage 1 standalone validators/auto-heal engine in `src/validation.py` and Stage 2 config + bounded corrective re-prompt integration are done.)*
  - *Research rationale*: Open-weight models (such as Qwen 4) can exhibit CJK script leakage (~1 in 7 outputs in independent evaluations), and automated post-generation QA + fallback retries are essential to prevent production defects — see [LLM Translation Tools Report](../research/llm-translation-tools-report.md), [Open-Weight Translation Techniques](../research/translation-techniques-openweight.md), and [December 2026 Model Update (VI)](../research/update-2026-12-newest-models.vi.md).
- **Failed-Entries Report & Targeted Retry** *(Completed — Stage 5 / M3.1)*: Export failed entries to `<output_dir>/failed_entries.json` with source/route/error/validation metadata and add `--retry-failed <path>` to atomically reprocess only failed entries (preserving successful outputs and flowchart/dialogue context) while clearing or updating the report. *(M3 in [`v2-refactor-plan.md`](./v2-refactor-plan.md).)*
- **Crash-Safe Incremental Checkpoint / Resume** *(Completed — Stage 6 / M3.2)*: Periodically flush completed entries/files and safe caches to an atomic checkpoint so interrupted runs resume via `--resume` without duplicate LLM calls. *(M3 in [`v2-refactor-plan.md`](./v2-refactor-plan.md).)*

### Phase 2 — Translation Quality & Throughput *(Partially Completed)*

- **Zero-UABEA Unity Asset Unpack & Repack** *(Completed)*: Direct Unity 2020.3.49f1 (v22) `LeanLanguageCSV` extraction (`lom-unpack-game`) and patch building/installation/restore (`lom-patch-game`).
- **Sliding-Window Dialogue Context & Relationship Matrix (`Story/`)** *(Completed)*: Lua script flowchart extraction (`story_flowchart.py`), Vietnamese wuxia *xưng hô* rules (`relationship_matrix.py`), script-ordered execution with live `prev_lines` (`Original => Translated`) + `next_lines` lookahead, context-safe `{Name}::{Original}` caching, and `CONTEXT_AWARE_IMPROVE_RULE_PROMPT`.
  - *Research rationale*: Addresses Vietnamese register/pronoun accuracy — identified as the single hardest challenge for LLMs in Vietnamese translation — and applies document-context + segment-level refinement principles documented in [December 2026 Model Update (VI)](../research/update-2026-12-newest-models.vi.md), [Prompt Language Guidance](../research/prompt-language-guidance.md), and [Open-Weight Translation Techniques](../research/translation-techniques-openweight.md).
- **Pre-Flight Glossary Auto-Check & Sync (`-m glossary` / `auto_sync_glossary`)** *(Completed)*: Structured 4-category extraction with paired context, 3-way sync, two-wave character-first translation, UTF-8 JSON/TXT persistence, and automatic character `vi_name` sync across `story_flowchart.json` and `relationship_matrix.json`.
  - *Research rationale*: Prompt-level terminology injection raises terminology consistency to 95%+ in WMT26 evaluations — see [LLM Translation Tools Report](../research/llm-translation-tools-report.md).
- **Multi-Entry Batching** *(Completed — Stage 8 / M3.4)*: Opt-in `[batching]` mode batches short non-story entries (grouped by resolved category task) into strict JSON multi-item prompts with per-item validation and automatic single-entry fallback on malformed/partial/hard-invalid batch responses; story entries are always excluded. See [Open-Weight Translation Techniques](../research/translation-techniques-openweight.md).
- **Category-Aware Task Routing** *(Completed — Stage 7 / M3.3)*: Route entry categories (`Story/` / flowchart-mapped dialogue vs UI / `LegendInfo` / short non-story labels) to optional `[tasks.translate_story]`, `[tasks.translate_ui]`, `[tasks.improve_story]`, and `[tasks.improve_ui]` profiles (e.g., stronger literary model for story dialogue, faster/cheaper model for short UI labels), falling back to `[tasks.translate]` / `[tasks.improve]` when unconfigured and preserving CLI route override precedence. See [LLM Translation Tools Report](../research/llm-translation-tools-report.md) and [December 2026 Model Update (VI)](../research/update-2026-12-newest-models.vi.md).
- **Fast Glossary Matching** *(Completed — Stage 3 / M2.1)*: Replaced the linear substring scan in `find_original_matches` with a cached `pyahocorasick` Aho-Corasick automaton (automatic content-snapshot invalidation, bounded 8-entry cache, exact longest-first parity incl. nested matches).
- **Shared Atomic UTF-8/JSON Persistence** *(Completed — Stage 4 / M2.2)*: Added `src/utils.py` atomic text/JSON write helpers with sibling temp files, `os.replace`, permission preservation, and error cleanup, adopted across all generated outputs, glossaries, flowcharts, matrices, and CLI tool writers.

### Phase 3 — Workflow & Developer Experience *(Completed)*

- **Dry-Run Preview (`--dry-run`)** *(Completed — Stage 9 / M3.5)*: `lom-translate --dry-run` estimates cache hit rates (`glossary`/`pairs`/`old_cache`), entries to translate by category, character/token volume, and active route chains with zero LLM calls and no output/checkpoint/log artifacts.
- **Human Proofreading Diff Export** *(Completed — Stage 9 / M3.5)*: `lom-export-diff` (`tool/export_diff.py`) exports side-by-side HTML/CSV diffs (`Name`, `Original`, `Raw`, `Translated`, glossary highlights, validation warnings) for community editors, recognizing that human review is the dominant quality bottleneck in localization pipelines — see [LLM Translation Tools Report](../research/llm-translation-tools-report.md).
- *Completed in Phase 0.5:* Local `pre-commit` hooks and CI now enforce formatting, lint, `mypy`, tests, doc links, staged-file hygiene, and Conventional Commit validation.

---

## See Also

- [Documentation Home](./README.md)
- [System Architecture](./architecture.md)
- [Configuration Guide](./configuration.md)
- [CLI Usage](./cli-usage.md)
- [Changelog](./changelog.md)
- [Research Index](../research/README.md)
