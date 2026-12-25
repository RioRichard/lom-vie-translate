# Changelog

All notable changes to `lom-vie-translate` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and release history is reconstructed directly from the repository Git log.

---

## [Unreleased]

### Added
- **Standalone Dual-Tier Validation & Auto-Heal Engine (Stage 1 / M1.1)**:
  - Added [`src/validation.py`](../src/validation.py) with validation data models (`ValidationSeverity`, `ValidationIssue`, `ValidationContext`, `ValidationResult.diagnostic_feedback`), typed `BaseValidator` interfaces, and zero import-time side effects.
  - Implemented `auto_heal_tokens()` for benign spacing artifacts (`[ || ]`/`[ | ]`, single/double-brace interpolations, `[ {0} ]`/`[ 0 ]`/`[ {{ 0 }} ]`, and rich-text tags) while preserving plain Vietnamese text, plus `extract_all_tokens()` treating `[|]`/`[||]` and full-brace tokens as first-class markers.
  - Implemented hard validators (`OutputExistenceValidator`, `TokenIntegrityValidator`, `RichTextTagIntegrityValidator`) and soft validators (`LingeringCJKValidator`, `VerbatimIdentityValidator`, `GlossaryComplianceValidator`, `LengthRatioValidator`) orchestrated by `validate_translation()` / `soft_validate_translation()` with structured warnings and Vietnamese corrective feedback.
  - Added [`tests/test_validation.py`](../tests/test_validation.py) (23 test functions / 31 collected tests), bringing the suite to 100 collected tests across 11 test modules; updated testing, modules, function-reference, and stage-tracker docs.
- **Validation Config & Bounded Corrective Re-Prompt Integration (Stage 2 / M1.2)**:
  - Added `ValidationConfig` under `[validation]` in [`config.toml.template`](../config.toml.template) and [`src/config.py`](../src/config.py) with defaults `enabled = true`, `auto_heal = true`, `soft_max_retries = 2`, per-validator toggles, and Pydantic-constrained length-ratio thresholds (`length_ratio_min < length_ratio_max`).
  - Wired marker-space dual-tier validation, auto-healing, bounded hard/soft corrective re-prompts, and failure-safe exhaustion into [`src/translator.py`](../src/translator.py), [`src/file_processor.py`](../src/file_processor.py), and [`src/validation.py`](../src/validation.py); hard exhaustion returns the original text with `succeeded=False` and never caches failed results, while soft exhaustion accepts with structured warnings.
  - Added Vietnamese `format_diagnostic_feedback()` / `build_corrective_prompt()` helpers in [`src/utils.py`](../src/utils.py), `TranslationResult` validation metadata, `run_stats`/summary validation counters in [`src/logger.py`](../src/logger.py) and [`src/main.py`](../src/main.py), and an explicit `validate_output=False` opt-out for auxiliary JSON enrichment in [`tool/build_relationship_matrix.py`](../tool/build_relationship_matrix.py).
  - Added 15 integration/unit tests across [`tests/test_config.py`](../tests/test_config.py), [`tests/test_translator.py`](../tests/test_translator.py), [`tests/test_file_processor.py`](../tests/test_file_processor.py), and [`tests/test_validation.py`](../tests/test_validation.py), bringing the suite to 115 collected tests across 11 test modules; updated configuration, architecture, feature, function-reference, module, and testing docs.
- **Fast Glossary Matching with Aho-Corasick (Stage 3 / M2.1)**:
  - Added `pyahocorasick>=2.0` to runtime dependencies (`uv.lock` locks `2.3.1`) and replaced the linear substring scan in `find_original_matches()` (`src/glossary.py`) with a cached Aho-Corasick automaton.
  - The matcher caches up to 8 automata keyed by glossary dictionary identity and a full `(key, value)` item snapshot, rebuilding automatically on in-place value/key mutation, insertion, deletion, or reordering; no automaton is built at import time.
  - Preserved exact parity with the prior linear implementation (nested substrings, duplicate translation values, once-per-term deduplication, empty-key skipping, stable longest-first sorting with insertion-order ties) and added 4 tests in [`tests/test_glossary_and_utils.py`](../tests/test_glossary_and_utils.py) for parity, 1,200-term synthetic glossaries, cache invalidation, and import-side-effect freedom (119 collected tests total).
- **Shared Atomic UTF-8/JSON Persistence (Stage 4 / M2.2)**:
  - Added `atomic_write_text()`, `atomic_write_json()`, `async_atomic_write_text()`, and `async_atomic_write_json()` in [`src/utils.py`](../src/utils.py) with sibling temp files, `fsync`, `os.replace`, target permission preservation, and guaranteed cleanup on serialization/write/replace failures.
  - Adopted atomic writes across per-file translated JSONs (`src/file_processor.py`), `translation_details.json`/`translation_pairs.txt` (`src/main.py`), glossary JSON/TXT (`src/glossary.py`), flowchart/matrix JSON (`to_json_file` in `src/story_flowchart.py` and `src/relationship_matrix.py`), Unity extraction JSON/patch scripts (`src/unity_assets.py`), and `tool/create_glossary.py`, `tool/convert_translation_details.py`, and `tool/improve_glossary.py`.
  - Added 5 tests (helper sync/async behavior, failure cleanup, writer adoption, and per-file output failure preservation) bringing the suite to 124 collected tests across 11 test modules; updated testing, module, function-reference, architecture/integrity, feature, and tracker docs.
- **Failed-Entries Report & Targeted Retry Workflow (Stage 5 / M3.1)**:
  - Added `TranslationResult.last_route` in [`src/translator.py`](../src/translator.py) and structured failure collection in [`src/file_processor.py`](../src/file_processor.py) capturing `File`, optional `Index`, `Name`, `Original`, `Mode`, `Task`, `Route`, `Error`, `ValidationOutcome`, `ValidationRetries`, and `ValidationWarnings` for failed translations.
  - Normal `translate`/`improve` runs atomically export `<output_dir>/failed_entries.json` (`Mode`/`FailedCount`/`Entries`) only when failures exist and remove stale reports on clean completion.
  - Added `--retry-failed <path>` to `lom-translate` ([`src/main.py`](../src/main.py)) with pre-log validation (missing/malformed reports and `glossary` mode rejected), skipped pre-flight glossary sync, and atomic updates to only recovered per-file JSONs, `translation_details.json` records, and `translation_pairs.txt` lines while preserving successful outputs; flowchart script order and dialogue windows remain intact, failed retries stay uncached and recorded, and the report is updated in place or removed when clear.
  - Added 7 tests in [`tests/test_file_processor.py`](../tests/test_file_processor.py) (failure record schema, report round-trip/validation/clear, partial retry, exhausted uncached retry, CLI flag/report validation, end-to-end retry, normal report export/cleanup), bringing the suite to 131 collected tests across 11 test modules; updated CLI, feature, architecture, integrity, module, function-reference, testing, tracker, and entry docs.
- **Crash-Safe Incremental Checkpoint & Resume (Stage 6 / M3.2)**:
  - Added `checkpoint_file`, `checkpoint_interval` (`>= 1`, default `10`), and `resume` fields to `RunConfig` in [`src/config.py`](../src/config.py) and documented them in [`config.toml.template`](../config.toml.template), with `--resume` and `--checkpoint-file` CLI flags in [`src/main.py`](../src/main.py) (rejected in `glossary` mode; explicit `--resume` cannot combine with `--retry-failed`).
  - Added `CHECKPOINT_FILENAME`, `CHECKPOINT_VERSION`, `load_checkpoint_state()`, and `CheckpointManager` in [`src/file_processor.py`](../src/file_processor.py) with atomic JSON persistence under `<output_dir>/state/checkpoint.json` (configurable), schema version/mode validation, completed entry records keyed by index + `Name` + stripped `Original`, and safe `Cache.Shared` + per-file `Cache.Contextual` (`{Name}::{Original}`) maps.
  - Checkpoints flush after every completed file and `checkpoint_interval` completed entries; completed entries/files are skipped on `--resume` without prompt preparation or LLM calls (partial files reconstruct live flowchart dialogue windows), failed entries are never recorded or cached, failed files stay `Completed=false`, and the checkpoint is retained after errors/failures and cleared only on clean completion. Missing/corrupt/version/mismatched checkpoints warn and start fresh; fresh runs ignore existing checkpoints.
  - Added 6 tests (1 in [`tests/test_config.py`](../tests/test_config.py), 5 in [`tests/test_file_processor.py`](../tests/test_file_processor.py)) covering config validation, mid-file interruption/resume parity, failed-entry checkpoint safety, missing/corrupt/mode-mismatch recovery, CLI resume skipping/cleanup, and missing/corrupt CLI resume, bringing the suite to 137 collected tests (121 test functions) across 11 test modules; updated configuration, CLI, architecture, feature, integrity, module, function-reference, testing, tracker, changelog, README, and agent entry docs.
- **Category-Aware Task Routing (Stage 7 / M3.3)**:
  - Added `ROUTING_CATEGORIES = ("story", "ui")` and `AppConfig.resolve_task_for_category()` / `resolve_category_routes()` in [`src/config.py`](../src/config.py), selecting optional `[tasks.<mode>_story]` and `[tasks.<mode>_ui]` profiles (`translate_story`, `translate_ui`, `improve_story`, `improve_ui`) and falling back to `[tasks.translate]` / `[tasks.improve]` when unconfigured; route overrides resolve against the selected category task.
  - Added `classify_entry_category()` and `resolve_entry_task_name()` in [`src/file_processor.py`](../src/file_processor.py): `Story/` entries and flowchart-mapped dialogue (`story_context_header`/`script_id`) route as `story`, while UI, `LegendInfo`, items/skills, and short non-story labels route as `ui`. `process_entry()` respects explicit `task_name` overrides, and `process_json_file()` plus targeted retries omit fixed mode tasks so per-entry routing preserves `{Name}::{Original}` contextual caching, flowchart script order, dialogue windows, and failure-safe non-caching.
  - Wired [`src/main.py`](../src/main.py) to validate CLI `--provider`/`--tier`/`--model` overrides across every active configured category task before creating `logs/`, log the category-to-task mapping, and apply overrides to the selected task per entry/retry. Added commented optional category profiles to [`config.toml.template`](../config.toml.template); `glossary` mode remains uncategorized.
  - Added 4 tests (1 in [`tests/test_config.py`](../tests/test_config.py), 3 in [`tests/test_file_processor.py`](../tests/test_file_processor.py)) covering category task resolution/fallback/overrides/validation, distinct story-vs-UI routing, default task fallback, and CLI override validation/application, bringing the suite to 141 collected tests (125 test functions) across 11 test modules; updated configuration, CLI, architecture, feature, module, function-reference, testing, tracker, changelog, README, and agent entry docs.
- **Multi-Entry Batching for Short Non-Story Strings (Stage 8 / M3.4)**:
  - Added `BatchingConfig` under `[batching]` in [`src/config.py`](../src/config.py) and [`config.toml.template`](../config.toml.template) with `enabled = false`, `batch_size = 4` (`>= 2`), `max_entry_chars = 80` (`>= 1`), and `eligible_categories = ["ui"]`; config validation rejects unknown categories and always rejects `"story"`.
  - Added `BatchTranslationItem`, `BatchTranslationResult`, `build_batch_translation_prompt()`, `parse_batch_translation_response()`, and `TranslationEngine.translate_batch()` in [`src/translator.py`](../src/translator.py) for strict JSON multi-item prompts (embedding id/name/marker-space text, optional raw translation and glossary pairs), strict response parsing, and per-item Stage 1/2 validation/auto-heal/post-processing with fail-whole-batch semantics.
  - Added `is_batch_eligible_entry()`, `_make_batch_item()`, `_run_validated_batch()`, and batch wiring in [`src/file_processor.py`](../src/file_processor.py) for `process_json_file()` and `retry_failed_entries()`: only short non-story entries without glossary/cache/checkpoint hits are grouped by resolved category task and chunked (`>= 2` entries per batch), story/long/cached/resumed entries stay single-entry, and any batch failure (transport, malformed/partial response, hard-invalid/empty item) falls back to individual `process_entry()` calls for the whole chunk without losing order or poisoning caches/checkpoints; failed fallback entries are reported uncached.
  - Added 11 tests (1 in [`tests/test_config.py`](../tests/test_config.py), 7 in [`tests/test_file_processor.py`](../tests/test_file_processor.py), 3 in [`tests/test_translator.py`](../tests/test_translator.py)) covering config constraints, prompt/parser/engine validation, eligibility exclusions, fewer LLM calls with order restore, story exclusion, malformed/partial/hard-invalid fallback, cache/failure safety, and retry batching, bringing the suite to 152 collected tests (136 test functions) across 11 test modules; updated configuration, architecture, feature, module, function-reference, testing, tracker, changelog, README, and agent entry docs.
- **Dry-Run Preview & Proofreading Diff Export (Stage 9 / M3.5)**:
  - Added `--dry-run` to `lom-translate` ([`src/main.py`](../src/main.py)) with `build_dry_run_report()` and `log_dry_run_report()`: previews `translate`/`improve` runs with zero LLM calls (pre-flight glossary LLM sync skipped), no output/checkpoint/report/log artifacts, and console reporting for files/entries scanned, estimated cache hits (`glossary`, in-run `pairs`, `old_cache`), empty/`SPECIAL_CHARS` skips, entries needing translation by `story`/`ui`, estimated characters and `ceil(chars/4)` tokens, category task mapping, and active route chains; rejected in `glossary` mode and with `--retry-failed`.
  - Added [`tool/export_diff.py`](../tool/export_diff.py) and the `lom-export-diff` console script in [`pyproject.toml`](../pyproject.toml) with reusable `render_diff_html()`, `render_diff_csv()`, and `export_diff()` helpers that export UTF-8 side-by-side HTML/CSV proofreading diffs (`Name`, `Original`, `Raw`, `Translated`, optional glossary highlights, optional `failed_entries.json` validation warnings keyed by `Name` + stripped `Original`) atomically via `atomic_write_text()`.
  - Added 4 tests (2 in [`tests/test_file_processor.py`](../tests/test_file_processor.py), 2 in new [`tests/test_export_diff.py`](../tests/test_export_diff.py)) covering `--dry-run` CLI validation, zero-LLM/no-artifact preview accuracy, UTF-8 HTML/CSV side-by-side export, glossary highlights, validation warnings, and CLI validation, bringing the suite to 156 collected tests (140 test functions across 12 test modules); updated CLI, feature, architecture, module, function-reference, testing, tracker, changelog, README, and agent entry docs.
- **v2 Refactor Readiness & Developer Guardrails**:
  - Added [`v2-refactor-plan.md`](./v2-refactor-plan.md) turning complementary work from `origin/refactor/v2` (`873aa15`) and research reports into ordered M0–M3 milestones with explicit acceptance criteria; started branch `refactor/v2-next` from `main` (`e04e0f8`).
  - Preserved and registered two December 2026 research reports in [`research/`](../research/README.md): [`address-and-names-cn-en-jp-to-vn.md`](../research/address-and-names-cn-en-jp-to-vn.md) and the English [`update-2026-12-newest-models.md`](../research/update-2026-12-newest-models.md) (companion to the existing Vietnamese `.vi.md` edition).
  - Added [`tool/dev_checks.py`](../tool/dev_checks.py) (`commit-msg`, `hygiene`, `doc-links` guardrails), local-only `.pre-commit-config.yaml` hooks, `.github/workflows/ci.yml`, and guardrail coverage in [`tests/test_dev_checks.py`](../tests/test_dev_checks.py) (14 collected tests).
  - Added `mypy>=1.10.0` (with `plugins = ["pydantic.mypy"]`), `pre-commit>=3.7.0`, `types-aiofiles`, and `types-tqdm` to the `dev` dependency group, with `[tool.mypy]` targeting `src` and `tool`.

### Changed
- Reconstructed repository documentation into a modular multi-audience structure:
  - Refactored [`README.md`](../README.md) into a concise human user and contributor entry point.
  - Added [`AGENTS.md`](../AGENTS.md) as a compact, high-signal entry point and doc-routing hub for LLM / coding agents.
  - Replaced monolithic `GEMINI.md` with dedicated documentation under [`docs/`](./README.md): [`features.md`](./features.md), [`v2-refactor-plan.md`](./v2-refactor-plan.md), [`architecture.md`](./architecture.md), [`configuration.md`](./configuration.md), [`cli-usage.md`](./cli-usage.md), [`modules.md`](./modules.md), [`function-reference.md`](./function-reference.md), [`testing.md`](./testing.md), [`game-text-integrity.md`](./game-text-integrity.md), [`troubleshooting.md`](./troubleshooting.md), [`contributing.md`](./contributing.md), [`agent-workflow.md`](./agent-workflow.md), and [`changelog.md`](./changelog.md).
  - Organized external studies under [`research/`](../research/README.md) with [`research/README.md`](../research/README.md) governing the six December 2026 reports (`llm-translation-tools-report.md`, `prompt-language-guidance.md`, `translation-techniques-openweight.md`, `update-2026-12-newest-models.vi.md`, `update-2026-12-newest-models.md`, and `address-and-names-cn-en-jp-to-vn.md`).
  - Updated `.gitignore` to allow `AGENTS.md`, `docs/`, and `research/` while retiring `GEMINI.md`.
- Applied a repo-wide `ruff format` baseline and excluded `docs/` and `research/` from Ruff formatting so Markdown code fences remain verbatim; added minimal typing annotations in `src/file_processor.py`, `src/main.py`, and `src/story_flowchart.py`.
- Synced remaining readiness documentation (`docs/troubleshooting.md` resolved pytest-asyncio warning, `docs/agent-workflow.md` boundary/gates/sync matrix) and upgraded [`docs/v2-refactor-plan.md`](./v2-refactor-plan.md) into a live cross-session Stage Tracker (Session Progress Board, Stage 0a–9 cards, handoff protocol) linked from [`AGENTS.md`](../AGENTS.md), [`README.md`](../README.md), [`docs/README.md`](./README.md), and [`docs/features.md`](./features.md).
- Configured pytest `asyncio_default_fixture_loop_scope = "function"` and updated docs/guardrails to require `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest -v`, and `.venv/bin/pre-commit run --all-files` (baseline then 10 test modules / 69 collected tests and 11 `tool/` scripts).

---

## [0.2.0] - 2026-11-20

Major modernization release introducing `uv`/Python 3.12 packaging, a multi-provider `litellm` translation engine, Zero-UABEA Unity asset unpacking/patching, story flowchart & *xưng hô* relationship context, pre-flight glossary auto-check/sync, and an automated `pytest` + `ruff` test suite.

### Added
- **Pre-Flight Glossary Auto-Check & Sync** (`c46f4f6`):
  - Added structured 4-category term extraction (`characters`, `martial_arts`, `locations`, `items_lore`) with paired descriptions/biographies and anonymous-name safeguards in `src/glossary.py`.
  - Added 3-way `autocheck_and_sync_glossary` (preserving in-sync/manual entries, invalidating outdated `Original` text, wave-ordered LLM translation with characters first, UTF-8 JSON + TXT output).
  - Integrated `-m glossary` mode, `[run].auto_sync_glossary` (default `true`), and `--no-auto-glossary` CLI flag into `src/main.py` and `src/config.py`.
  - Added automatic character `vi_name` synchronization into `story_flowchart.json` (`src/story_flowchart.py`) and `relationship_matrix.json` (`src/relationship_matrix.py`).
  - Added comprehensive test coverage in `tests/test_glossary_autocheck.py`.
- **Multi-Provider Async Engine & TOML Configuration** (`63176ce`):
  - Introduced `pyproject.toml`, `.python-version` (`3.12`), `uv.lock`, and `config.toml.template` using `uv` + `hatchling` with 6 installed console scripts (`lom-translate`, `lom-improve-glossary`, `lom-unpack-game`, `lom-patch-game`, `lom-build-flowchart`, `lom-build-matrix`).
  - Replaced legacy Gemini SDK with `litellm`-powered `TranslationEngine` (`src/translator.py`) supporting `local_openai`, `gemini`, and `openrouter`, universal per-`(provider, tier)` multi-key round-robin `KeyPool`, `_TierLimiter` concurrency/rate limiting, ordered fallback chains, and global retry cycles.
  - Added Pydantic v2 `AppConfig` loader (`src/config.py`) with `Provider -> Tier & Model -> Task` routing, zero import-time side effects, and `--provider` / `--tier` / `--model` CLI overrides.
- **Zero-UABEA Unity Asset Unpack & Patch** (`63176ce`):
  - Added pure-Python Unity 2020.3.49f1 (SerializedFile v22) `LeanLanguageCSV` parser and repacker (`src/unity_assets.py`).
  - Added `tool/unpack_game.py` (`lom-unpack-game`) and `tool/patch_game.py` (`lom-patch-game` with `build`, `install` + `.bak` backups, and `restore` modes).
- **Story Flowchart & Relationship Matrix (*Xưng Hô*)** (`63176ce`):
  - Added Lua story script parser and sliding dialogue context manager (`src/story_flowchart.py`, `tool/build_story_flowchart.py`).
  - Added Vietnamese wuxia pronoun resolver (`src/relationship_matrix.py`, `tool/build_relationship_matrix.py`).
  - Added script-ordered `Story/` execution with live `prev_lines` (`Original => Translated`) + `next_lines` lookahead, context-safe `{Name}::{Original}` caching, and `CONTEXT_AWARE_IMPROVE_RULE_PROMPT`.
- **Automated Testing & Linting** (`63176ce`, `c46f4f6`):
  - Added 9 `pytest` / `pytest-asyncio` test modules (55 tests) under `tests/` and configured `ruff` linting in `pyproject.toml`.

### Fixed
- **Cache & Parsing Reliability** (`63176ce`):
  - Fixed multiline cache corruption by storing raw unescaped strings in `translation_pairs` and escaping only when writing `translation_pairs.txt`.
  - Prevented failed translations from polluting `translation_pairs` cache via explicit `TranslationResult.succeeded` tracking.
  - Fixed direct-list `entries` handling in `improve` mode and `tool/translation_mapper.py` via shared `parse_json_entries`.
  - Fixed JSON dictionary glossaries to populate both `name_to_translated` and `original_to_translated`.
  - Added full-file JSON fallback when `"Language"` appears after byte 4096 during fast language scanning.
  - Fixed `tool/improve_glossary.py` prompt construction and switched it to the shared async `TranslationEngine`.
  - Made `logs/` creation lazy (`enable_file_logging()`) so imports and `--help` never create log directories, and masked API keys in logs.

### Removed
- Removed legacy build and configuration files (`build.py`, `GameTextTranslator.spec`, `config.cfg`, `requirements.txt`) in favor of `uv`, `pyproject.toml`, and `config.toml` (`63176ce`).

---

## [0.1.x] - 2025-09-26 to 2025-12-12

Initial development series building the core async translator, prompt engineering, glossary utilities, caching, and CLI ergonomics.

### Added
- Initial project repository and async Chinese-to-Vietnamese game text translation pipeline (`fe3ab26`).
- Command-line path arguments across `tool/` scripts (`5bc7d4c`), old-translation reuse (`2ef6cab`), and `tool/convert_translation_details.py` (`b169316`).
- Fast language header detection (`71d8f40`) and AI-assisted glossary improvement script `tool/improve_glossary.py` (`3ede034`).
- Structured logging, short CLI flags, and `.env` / README / `GEMINI.md` documentation updates (`951fe3f`, `9cac938`, `e9c7c1d`, `75d037a`, `4a1b58b`, `30787ee`).

### Changed & Fixed
- Iterative prompt refinements for wuxia tone, formatting preservation, and accuracy (`2ef6cab`, `784bf67`, `f4a9bbb`, `91c816a`, `aa24384`, `75d037a`, `4a1b58b`, `e3a4d13`, `a1edc02`, `8fd8ac6`).
- Skip-translation support for updated game versions (`3fd6f73`), per-run glossary reload fixes (`7ce91aa`), glossary module refactor (`9cac938`), code optimizations (`1dcd0d0`), and legacy build fixes (`ffdda9d`).
- Async file-open concurrency fixes, logging fixes, cache logging improvements, and rate-limit delay placement tuning (`0b1e815`, `edcb5e1`, `75d037a`, `f5555c2`, `4a1b58b`, `40edbe3`, `a1edc02`).

### Full `0.1.x` & `0.2.0` Commit Ledger

| Commit | Date | Summary |
| --- | --- | --- |
| `c46f4f6` | 2026-11-20 | `feat: integrate pre-flight glossary auto-check and sync into main CLI` |
| `63176ce` | 2026-11-20 | `feat: modernize multi-provider engine, zero-UABEA unpack/patch, story flowchart & relationship matrix` |
| `8fd8ac6` | 2025-12-12 | `fix: fix prompt, change code structure, etc...` |
| `a1edc02` | 2025-10-27 | `fix: change prompt and change how to rate limit delay` |
| `40edbe3` | 2025-10-16 | `fix: improve cache and add log for cache` |
| `e3a4d13` | 2025-10-16 | `fix: fix prompt` |
| `3ede034` | 2025-10-15 | `feat: add tool to use AI for improve glossary` |
| `30787ee` | 2025-10-15 | `fix: update readme and gemini` |
| `4a1b58b` | 2025-10-15 | `fix: improve prompt, change place to rate limit, add short args` |
| `f5555c2` | 2025-10-15 | `fix: change RateLimit delay for each run and update .env` |
| `75d037a` | 2025-10-15 | `fix: readded rate limit each run to help run more stable. Update Readme - Gemini and Env temple. Improve prompt.` |
| `aa24384` | 2025-10-14 | `fix: improve prompt` |
| `91c816a` | 2025-10-14 | `fix: improve prompt` |
| `e9c7c1d` | 2025-10-13 | `feat: update logging and args` |
| `edcb5e1` | 2025-10-10 | `commiting: fixed concurrent and async open file.` |
| `71d8f40` | 2025-10-09 | `feat: fast check language` |
| `ffdda9d` | 2025-10-09 | `fix: fix build` |
| `1dcd0d0` | 2025-10-09 | `feat: optimize code` |
| `9cac938` | 2025-10-09 | `feat: Refactor glossary module and improve documentation` |
| `0b1e815` | 2025-10-09 | `commit: fixing open file and logging` |
| `7ce91aa` | 2025-10-08 | `fix: load glossary each time run` |
| `f4a9bbb` | 2025-10-07 | `fix: fix prompt.` |
| `784bf67` | 2025-10-06 | `fix: improve prompt.` |
| `951fe3f` | 2025-10-06 | `fix: update readme and gemini` |
| `b169316` | 2025-10-06 | `feat: add tool to convert old files details to new files details` |
| `3fd6f73` | 2025-10-06 | `fix: skip translation for new version of game if needed` |
| `2ef6cab` | 2025-10-03 | `fix: improve prompt - feat: func use old translation` |
| `5bc7d4c` | 2025-09-26 | `feat: Enhance tool scripts with command-line arguments for file paths` |
| `fe3ab26` | 2025-09-26 | `init project` |
