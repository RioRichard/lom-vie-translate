# Testing & QA Guide

This guide covers how to run the automated test, lint, type-check, and pre-commit suites for `lom-vie-translate`, catalogs all 156 collected tests (140 test functions) across the 12 test modules, and documents the testing architecture and patterns used across `tests/`.

> **Strict Environment Rule:** Always execute `pytest`, `ruff`, `mypy`, and `pre-commit` via `.venv/bin/...` or `uv run ...`. Never invoke system `python`, `python3`, or `pip` directly.

---

## 1. Running Tests & Linting

Ensure development dependencies are installed first (`uv sync --group dev`; see [Contributing Guide](./contributing.md)).

### Common Commands

```bash
# Run the full test suite with verbose per-test output
.venv/bin/pytest -v

# Run a single test module
.venv/bin/pytest -v tests/test_translator.py

# Run a single test function
.venv/bin/pytest -v tests/test_unity_assets.py::test_parse_lean_language_csv_rejects_trailing_bytes

# Filter tests by keyword expression
.venv/bin/pytest -v -k "flowchart or matrix"

# Collect and list all test IDs without running them
.venv/bin/pytest --collect-only -q

# Run the Ruff linter (must exit 0 before every commit)
.venv/bin/ruff check .

# Check formatting (or format modified files with: .venv/bin/ruff format <files>)
.venv/bin/ruff format --check .

# Run the mypy type checker over src/ and tool/
.venv/bin/mypy

# Verify markdown links and developer guardrails
.venv/bin/python tool/dev_checks.py doc-links

# Run all configured local pre-commit hooks
.venv/bin/pre-commit run --all-files

# Equivalent execution via uv run
uv run pytest -v
uv run ruff check .
```

CI (`.github/workflows/ci.yml`) runs `uv sync --group dev`, `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, and `.venv/bin/pytest -v` on pushes to `main` / `refactor/**` and pull requests.

### Pytest Configuration (`pyproject.toml`)

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

Because `asyncio_mode = "auto"` is configured in `pyproject.toml`, `async def test_*` functions are automatically discovered and executed by `pytest-asyncio` without needing an explicit `@pytest.mark.asyncio` decorator. `asyncio_default_fixture_loop_scope = "function"` keeps fixture loop scope explicit and silences the pytest-asyncio deprecation warning.

---

## 2. Complete Testcase Catalog (12 Files, 140 Test Functions / 156 Collected Tests)

All 156 collected tests across 140 test functions below run completely offline (no live LLM API keys and no real `Mortal_Data/` game installation are required). Numbered rows list test functions; `test_validate_commit_message_rejects_invalid_subjects` and `test_output_existence_rejects_placeholders` are each parametrized over 9 cases, accounting for the difference between 140 functions and 156 collected tests.

### 2.1 `tests/test_config.py` (13 tests)

Validates Pydantic v2 TOML schema loading (including `[validation]` and `[batching]` defaults and constraints), route validation, category-aware task resolution/fallback/overrides, key fallback semantics, model ID resolution, CLI route overrides, and zero import-time side effects in `src/config.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 1 | `test_template_config_loads_and_validates` | `config.toml.template` loads cleanly with `load_env=False`, contains expected providers (`local_openai`, `gemini`, `openrouter`) and tasks (`translate`, `improve`, `improve_glossary`), and resolves the default 4-route `translate` chain with `max_global_retries == 3`. |
| 2 | `test_invalid_provider_raises_value_error` | Referencing an unknown provider in a task route raises `ValueError` (`unknown provider`). |
| 3 | `test_invalid_tier_raises_value_error` | Referencing an unknown tier under a valid provider raises `ValueError` (`unknown tier`). |
| 4 | `test_invalid_model_raises_value_error` | Referencing an unknown model alias in a fallback route raises `ValueError` (`unknown model`). |
| 5 | `test_disallowed_tier_raises_value_error` | Pairing a model with a tier excluded by `allowed_tiers` raises `ValueError` (`not allowed for model`). |
| 6 | `test_parse_api_keys_and_key_fallback_semantics` | `parse_api_keys` handles `None`, blanks, whitespace, and comma-separated keys; keyless `local_openai` falls back to `default_api_key` (`uses_default_key=True`, `requires_api_key=False`), env keys override `default_api_key`, and cloud tiers without env keys set `requires_api_key=True` with `api_keys=[]`. |
| 7 | `test_model_suffix_and_tier_model_ids_precedence` | `tier.model_suffix` (e.g., `:free` on OpenRouter) appends automatically, while explicit `model.tier_model_ids[tier]` overrides `model_id + model_suffix`. |
| 8 | `test_resolve_task_routes_with_overrides_and_deduplication` | CLI overrides (`provider`, `tier`, `model`) prepend the overridden route, deduplicate matching fallbacks, preserve non-duplicate fallbacks, and raise `ValueError` on invalid tiers or unknown tasks. |
| 9 | `test_import_src_config_has_zero_side_effects` | Importing `src.config` in a clean subprocess inside an empty temp directory (no `config.toml`, no `.env`, no `LOM_CONFIG_FILE`) exits 0 and creates zero files or directories. |
| 10 | `test_validation_config_defaults_template_and_constraints` | Loads `config.toml.template` and verifies `ValidationConfig` defaults (`enabled=true`, `auto_heal=true`, `soft_max_retries=2`, all 7 validator toggles `true`, thresholds `0.3`/`6.0`/`6`/`60`), confirms configs without `[validation]` default to `ValidationConfig()`, accepts valid custom values, and raises `ValidationError` for invalid retry counts, ratio bounds (`0`, `>1`, `<1`, `min >= max`), and char thresholds `< 1`. |
| 11 | `test_checkpoint_config_defaults_template_and_constraints` | Loads `config.toml.template` and verifies checkpoint defaults (`checkpoint_file=None`, `checkpoint_interval=10`, `resume=False`), confirms `RunConfig()` defaults match, and raises `ValidationError` for `checkpoint_interval=0`. |
| 12 | `test_category_task_routing_resolution_fallback_overrides_and_validation` | Confirms the template leaves optional category tasks unconfigured and resolves `story`/`ui` to `translate`/`improve` for both modes; verifies configured `translate_story`/`translate_ui` tasks resolve distinctly, unresolved improve categories still fall back, `resolve_category_routes()` returns category retries/routes and applies CLI overrides to the selected category task, and unknown categories or invalid category task routes raise `ValueError`. |
| 13 | `test_batching_config_defaults_template_and_constraints` | Loads `config.toml.template` and verifies `BatchingConfig` defaults (`enabled=false`, `batch_size=4`, `max_entry_chars=80`, `eligible_categories=["ui"]`), confirms configs without `[batching]` default to `BatchingConfig()`, accepts valid custom values, and raises `ValidationError` for `batch_size < 2`, `max_entry_chars < 1`, unknown categories, and `"story"` eligibility. |

### 2.2 `tests/test_file_processor.py` (38 tests)

Validates async entry/file processing, multiline caching, failure-safe caching, both JSON entry schemas, `file_producer` language detection, `TranslationLogger` summary math, context-safe caching, flowchart script ordering + sliding dialogue window, validation stats/warning propagation, marker/glossary context hand-off, failed-validation cache protection, failed-entry report export/retry workflows, atomic failure preservation, crash-safe checkpoint/resume recovery, category-aware story/UI task routing with fallback and CLI override validation, opt-in short non-story batching (eligibility, fewer calls/order restore, story exclusion, malformed/partial/hard-invalid fallback, cache/failure safety, retry batching), and CLI flowchart/retry/resume/dry-run flags and zero-LLM preview reporting in `src/file_processor.py`, `src/main.py`, and `src/logger.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 14 | `test_multiline_cache_hit_preserves_newlines_and_skips_duplicate_llm_call` | Identical multiline entries reuse `translation_pairs` raw strings without a duplicate LLM call, increment `from_pairs`, and preserve real `\n` (not literal `\\n`) in output JSON. |
| 15 | `test_failed_translation_increments_failed_stat_and_is_not_cached` | When `TranslationEngine.translate_text` returns `succeeded=False`, `run_stats["failed"]` increments, original text is preserved, and the failed string is never written to `translate_pairs` so subsequent identical entries retry the engine. |
| 16 | `test_process_and_store_results_supports_array_and_direct_list_in_improve_mode` | `_process_and_store_results` in `improve` mode matches raw translations cleanly for both `entries.Array` and direct `entries` list JSON schemas, trimming raw text into `translation_details` records. |
| 17 | `test_file_producer_skips_english_and_queues_late_language_chinese` | `file_producer` fast-skips `English`, fast-queues `ChineseSimplified`, falls back to full JSON parse when `"Language"` appears past byte 4096 (queuing late `ChineseSimplified` and skipping late `Japanese`). |
| 18 | `test_logger_run_summary_math_and_no_implicit_logs_dir` | `TranslationLogger.run_summary` computes `New Translations` accurately, clamps negative totals to `0`, and creates no `logs/` directory unless `enable_file_logging()` is explicitly called. |
| 19 | `test_context_safe_caching_prevents_cross_speaker_collision_and_keeps_pairs_clean` | Identical Chinese dialogue spoken by different characters in story context uses per-file `contextual_pairs` (`{Name}::{Original}`) so speakers never collide, keeps shared `translate_pairs` clean of contextual entries, and still caches non-contextual UI entries normally. |
| 20 | `test_process_json_file_flowchart_execution_order_and_sliding_window` | Mapped `Story/` entries execute in flowchart order (`L1 -> L2 -> L3`) regardless of source JSON order, inject live `prev_lines` (`Original => Translated`) and `next_lines` lookahead within `dialogue_window`, run unmapped UI entries alongside, and restore exact original `entries_list` index order in output JSON and `all_data_dict`. |
| 21 | `test_process_json_file_improve_mode_with_flowchart_uses_context_aware_rule` | `improve` mode with an active flowchart switches Rule 9 to `CONTEXT_AWARE_IMPROVE_RULE_PROMPT` (excluding `IMPROVE_RULE_PROMPT`), preprocesses raw linebreaks into `[|][||]`, and records original/raw/translated details accurately. |
| 22 | `test_config_and_main_cli_flowchart_flags_and_validation` | `RunConfig` defaults (`flowchart_file=None`, `relationship_file=None`, `dialogue_window=4`), CLI parsing of `-ff`/`-rf`/`-dw`, and `SystemExit` on a missing explicit `--flowchart-file` before creating `logs/`. |
| 23 | `test_process_entry_validation_failure_not_cached_and_stats_propagated` | A failed hard-validation result increments `run_stats["failed"]`, `validation_failures`, and `validation_retries`, logs warnings, returns the failed/original payload, and leaves both `translation_pairs` and `contextual_pairs` empty. |
| 24 | `test_process_entry_accepted_validation_warnings_cached_and_counted` | A succeeded `soft_accepted` result increments `validation_warnings` and `validation_retries`, logs accepted warnings, and caches the translation in `translation_pairs` without counting a failure. |
| 25 | `test_process_entry_passes_marker_original_and_glossary_context` | Verifies `process_entry()` ensures marker-space `original_text` via `preprocess_text()` and forwards `glossary_matches` from dict `prompt_data` or defaults to `[]` when absent / `prompt_data=None`. |
| 26 | `test_process_entry_real_engine_hard_exhaustion_returns_original_and_never_caches` | Runs a real `TranslationEngine` with mocked LiteLLM always returning `Xin chào{title}` for source `你好{title}\n再见`; two attempts exhaust hard validation, return original text with `succeeded=False`, increment failed/validation stats, poison neither cache, and a repeat call invokes the LLM again. |
| 27 | `test_process_json_file_atomic_write_preserves_existing_output_on_failure` | With `os.replace` patched to fail, `process_json_file` leaves a pre-existing output JSON untouched, leaves no `.tmp` files, and does not record translation details from the failed run. |
| 28 | `test_process_entry_failure_record_includes_route_mode_task_and_index` | A failed `process_entry()` appends a structured failure record containing `File`, `Index`, `Name`, `Original`, `Mode`, `Task`, `Route` (from `last_route`), `Error`, `ValidationOutcome`, `ValidationRetries`, and `ValidationWarnings`. |
| 29 | `test_failed_entries_report_round_trip_validation_and_clear` | `write_failed_entries_report()` atomically writes the `Mode`/`FailedCount`/`Entries` schema with no temp leftovers, accepts top-level list reports on load, rejects malformed records, and removes the report when failures are empty. |
| 30 | `test_retry_failed_entries_recovers_only_failed_and_preserves_success` | `retry_failed_entries()` reprocesses only the reported failed entry (1 LLM call), updates that per-file output atomically while preserving successful translations/order, updates matching details, returns recovered pairs, and leaves no `.tmp` files. |
| 31 | `test_retry_failed_entries_exhausted_failures_remain_uncached_and_recorded` | An exhausted retry returns updated failure metadata with route/validation details, leaves output/details untouched, increments failed/validation stats, and retries the LLM again on a second attempt because failures are never cached. |
| 32 | `test_main_cli_retry_failed_flag_and_invalid_report_validation` | Parses `--retry-failed <path>` in `build_parser()`, rejects missing or malformed reports with `SystemExit` before creating `logs/`, and verifies CLI help integration. |
| 33 | `test_main_retry_failed_updates_outputs_atomically_and_clears_report` | End-to-end `main_async --retry-failed` with mocked completion updates only the failed output entry, preserves successful per-file JSON/details/pairs lines, appends the recovered pair, clears the report, and skips pre-flight glossary sync. |
| 34 | `test_main_normal_run_writes_failed_report_and_clears_after_success` | Normal `main_async` writes `<output_dir>/failed_entries.json` with source/route/error metadata on failure while keeping failed text out of pairs, then removes the stale report on a subsequent clean run. |
| 35 | `test_checkpoint_mid_file_interruption_resume_reuses_completed_entries` | Interrupts `process_json_file` with `CancelledError` after the first story entry, verifies only that success is recorded under `Files.story.json.Entries` and isolated in `Cache.Contextual` (shared cache empty, no partial output JSON), then resumes with a fresh `CheckpointManager`: only `Story/S1_L2` calls the LLM, the live dialogue window contains the resumed translation, final output/details/pairs match an uninterrupted baseline, and file `Completed=true`. |
| 36 | `test_checkpoint_failed_entries_never_marked_completed_and_complete_file_skips` | Mixed success/failure file records only `UI/Ok` (shared cache includes only `确认`, not `重试`), marks file `Completed=false`, and sets `has_errors=True`; resume retries only `UI/Fail`, then a subsequent resume skips the fully completed file with 0 LLM calls while reproducing output/details/pairs. |
| 37 | `test_checkpoint_missing_corrupt_and_mode_mismatch_recovery` | Missing, malformed, and wrong-mode checkpoint files log warnings and start fresh; `flush(force=True)` writes a valid empty schema; unsupported checkpoint version raises `ValueError` from `load_checkpoint_state`. |
| 38 | `test_main_cli_resume_skips_checkpoint_entries_and_clears_file` | Parses `--resume --checkpoint-file`, rejects `-m glossary --resume` before creating `logs/`, runs `main_async --resume` with a partial checkpoint, makes exactly one LLM call for the missing entry, rebuilds outputs/details/pairs with resumed translation, and removes the checkpoint after clean completion with no `.tmp` leftovers. |
| 39 | `test_main_resume_missing_and_corrupt_checkpoint_recovers_fresh` | `main_async --resume` with a missing checkpoint and with a corrupt custom `--checkpoint-file` both warn, process the input via one LLM call, write outputs, and clear the checkpoint after clean completion. |
| 40 | `test_process_json_file_category_routing_selects_configured_story_and_ui_tasks` | With `translate_story` and `translate_ui` configured, `Story/` entries route to `translate_story` while `UI`, `LegendInfo`, and item short labels route to `translate_ui`; `classify_entry_category()` marks flowchart story context as `story`, calls succeed with preserved entry order/output JSON, and translations remain clean. |
| 41 | `test_process_json_file_category_routing_falls_back_to_default_tasks` | Without optional category tasks configured, both story and UI entries select the default `translate` task in `translate` mode and `improve` task in `improve` mode, producing successful outputs unchanged. |
| 42 | `test_main_category_routing_cli_overrides_validate_and_apply_to_category_tasks` | End-to-end `main_async` with configured story/UI category tasks verifies `--provider`/`--tier`/`--model` overrides apply to both category calls and outputs; an override valid only for `translate` but invalid for `translate_story` exits with `SystemExit` before creating `logs/`. |
| 43 | `test_batch_eligibility_excludes_story_long_cached_glossary_and_resumed` | Verifies `is_batch_eligible_entry()` accepts short `UI` entries in `translate`/`improve` mode with batching enabled, rejects disabled batching and non-translate/improve modes, rejects `Story/` names plus prompt `story_context_header`/`script_id`, rejects long strings, `SPECIAL_CHARS`, malformed entries/prompts, glossary/in-run cache/old-cache hits, and checkpoint-completed entries. |
| 44 | `test_process_json_file_batches_short_ui_entries_in_one_call` | Four short UI entries with `batch_size=4` make exactly one mocked `litellm.acompletion` call carrying ids `0`–`3` and names; an out-of-order JSON response is restored to source order in output JSON, `translation_pairs`, `all_data_dict`, and checkpoint records, with zero failures and file `Completed=true`. |
| 45 | `test_process_json_file_keeps_story_entries_out_of_batches` | A mixed file keeps `Story/` entries out of the batch prompt (asserting no story names/text in the batch payload) and runs them as individual calls while three eligible UI entries batch in one call; final output order and shared UI pairs are correct. |
| 46 | `test_process_json_file_partial_batch_response_falls_back_to_single_calls` | A batch response missing one expected id triggers two individual single-entry calls (3 total LLM calls), producing output and `translation_pairs` identical to normal processing. |
| 47 | `test_process_json_file_hard_invalid_batch_item_falls_back_without_poisoning_cache` | A batch item missing its required `{{0:N0}}` token fails hard validation, causing the whole chunk to fall back to two single-entry calls; final output and caches contain only the valid translations and never the invalid batch text. |
| 48 | `test_process_json_file_batch_fallback_failure_is_not_cached_and_is_reported` | After malformed batch JSON, one fallback single-entry call succeeds and one returns empty; only the success is cached/checkpointed, the failure is reported in `failed_entries` with route/validation metadata, and the file stays `Completed=false` with only entry `0` recorded. |
| 49 | `test_retry_failed_entries_batches_short_ui_entries` | Two failed short UI records are retried in a single batch call with out-of-order ids; output JSON, details records, recovered pairs, and `run_stats["failed"]` match successful recovery while the untouched third entry stays preserved. |
| 50 | `test_main_cli_dry_run_flag_and_validation` | Parses `--dry-run` in `build_parser()`, rejects `-m glossary --dry-run` and `--dry-run --retry-failed` with `SystemExit` before creating `logs/`. |
| 51 | `test_main_dry_run_previews_cache_categories_volume_and_routes_without_side_effects` | Runs `main_async --dry-run` with auto-glossary enabled and a synthetic mixed Chinese/English input, existing glossary, and `--old-file` cache: asserts zero `litellm.acompletion` calls, no output directory or `logs/`, and console preview reporting files/entries scanned, cache hits (`glossary=1`, `pairs=1`, `old_cache=1`), empty/`SPECIAL_CHARS` skips, `story`/`ui` translation counts, 7 source chars (~2 tokens), category tasks, and active route chains. |

### 2.3 `tests/test_glossary_and_utils.py` (15 tests)

Validates text preprocessing/postprocessing, JSON schema parsing, sync/async glossary loading, cached Aho-Corasick glossary matching parity/invalidation, atomic UTF-8/JSON write helpers and writer adoption, prompt construction, prompt data preparation, and zero import-time side effects in `src/utils.py`, `src/glossary.py`, and `src/prompt_preparer.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 52 | `test_preprocess_and_postprocess_preserve_markers_and_linebreaks` | `preprocess_text` converts `\r`/`\n` to `[|]`/`[||]` while keeping `{{0:N0}}`, `{title}`, `[{0}]`, and existing markers intact; `postprocess_text` strips wrapper noise (`**`, `Đây là bản dịch:\n`), restores real `\r`/`\n` when `for_json=True`, and escapes literal `\r`/`\n` when `for_json=False`. |
| 53 | `test_parse_json_entries_array_direct_and_missing` | `parse_json_entries` handles `entries.Array` (`is_array=True`), direct `entries` list (`is_array=False`), empty containers, `None`, and malformed dicts safely. |
| 54 | `test_load_glossary_sync_and_async_all_formats` | `load_glossary` and `load_glossary_async` load JSON list, JSON dict (populating both `name_to_translated` and `original_to_translated`), and `.txt` (`orig=trans`, ignoring malformed lines), and raise `FileNotFoundError` for missing explicit files. |
| 55 | `test_find_original_matches_longest_first` | `find_original_matches` returns matching glossary terms sorted longest-first and returns `[]` for empty text or empty/`None` glossaries. |
| 56 | `test_find_original_matches_parity_with_linear_reference` | Cached Aho-Corasick matching exactly mirrors the legacy linear substring scan for overlapping/substring terms, same-length insertion-order ties, duplicate translations, empty keys, empty/`None` glossaries, empty text, and no-match inputs. |
| 57 | `test_find_original_matches_large_glossary_duplicates_and_repeats` | A 1,200-term synthetic glossary plus overlapping terms yields exact linear parity, deduplicates repeated occurrences of each term while keeping duplicate translation values and longest-first ordering. |
| 58 | `test_find_original_matches_cache_reuse_and_invalidation` | Repeated calls reuse the cached automaton (one build), while in-place value mutation, term addition, and term deletion each trigger automatic rebuild and updated matches. |
| 59 | `test_import_src_glossary_has_zero_side_effects` | Importing `src.glossary` in a clean subprocess inside an empty temp directory exits 0, constructs no automaton at import (`_AUTOMATON_CACHE` empty), and creates zero files/directories. |
| 60 | `test_atomic_write_helpers_utf8_json_and_permissions` | Sync `atomic_write_json`/`atomic_write_text` create parent directories, emit UTF-8 with `ensure_ascii=False` and expected indentation, preserve exact line endings and existing file permissions, and leave no `.tmp` files. |
| 61 | `test_atomic_write_preserves_target_and_cleans_temp_on_failure` | Serialization failure (`TypeError`) and simulated `os.replace` failure leave the previous target files intact and remove temporary files. |
| 62 | `test_async_atomic_write_helpers_utf8_json_and_failure_cleanup` | Async helpers write UTF-8 JSON/text and, on simulated `os.replace` failure, preserve the previous file with no temp leftovers. |
| 63 | `test_atomic_output_writers_leave_no_temp_files_and_are_failure_safe` | `StoryFlowchart.to_json_file`, `RelationshipMatrix.to_json_file`, and `_persist_synced_glossary` write cleanly with no `.tmp` files and preserve sentinel targets for JSON/TXT outputs when replace fails. |
| 64 | `test_build_translation_prompt_numbering_and_optional_sections` | `build_translation_prompt` includes rules 1–8 in `translate` mode (omitting rule 9 and raw section) and appends rule 9 (`IMPROVE_RULE_PROMPT`) plus raw reference section in `improve` mode, conditionally rendering glossary terms. |
| 65 | `test_build_translation_prompt_with_story_context_translate_and_improve` | Whitespace-only `story_context` preserves backward compatibility; non-empty `story_context` inserts the context block before glossary and target text, and switches rule 9 to `CONTEXT_AWARE_IMPROVE_RULE_PROMPT` when `raw_translation` is also present. |
| 66 | `test_prepare_prompt_data_raw_preprocessing_and_story_context` | `prepare_prompt_data` normalizes raw translations consistently with `original_text`, attaches scene/branch/ending/speaker/mood/listener/pronoun headers from `StoryFlowchart` and `RelationshipMatrix`, sets `prev_keys`/`next_keys`, and keeps unmapped UI entries clean. |

### 2.4 `tests/test_glossary_autocheck.py` (8 tests)

Validates structured 4-category glossary candidate extraction, 3-way pre-flight sync, wave-ordered LLM translation, failure safety, flowchart/matrix character synchronization with anonymous safeguards, and `-m glossary` / `--no-auto-glossary` CLI flows in `src/glossary.py` and `src/main.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 67 | `test_extract_game_glossary_candidates_all_categories_and_paired_context` | Extracts all 4 categories (`characters`, `martial_arts`, `locations`, `items_lore`) across both JSON formats plus flowchart characters, attaches paired bios/titles/descriptions/facility effects (filtering placeholder `【效果】`), and skips English files, `Story/` lines, anonymous names, `{title}` placeholders, blanks, numbers, punctuation, and `narrative`. |
| 68 | `test_autocheck_in_sync_preservation_zero_llm_calls` | When all candidates are already in sync, `autocheck_and_sync_glossary` makes 0 LLM calls, preserves custom/manual glossary entries, and writes the companion `.txt` glossary. |
| 69 | `test_autocheck_outdated_term_detection_invalidates_and_retranslates` | Detects when an existing entry's `Original` Chinese text changed, invalidates the stale mapping, re-translates only the outdated entry with paired description context, and removes the stale key from both JSON and TXT outputs. |
| 70 | `test_autocheck_missing_terms_waves_submatches_and_failure_safety` | Reuses curated `CURATED_CHARACTERS` deterministically without LLM calls, translates characters (Wave 1) before martial arts/items (Wave 2) so compound terms receive standardized sub-term matches, deduplicates identical Chinese terms to 1 LLM call, and ensures failed (`succeeded=False`) or blank LLM outputs never poison glossary maps or disk files. |
| 71 | `test_build_glossary_term_prompt_formats_optional_sections` | `build_glossary_term_prompt` formats category metadata, optional context block, standardized sub-term list, and target term cleanly. |
| 72 | `test_autocheck_syncs_flowchart_and_relationship_matrix_with_anonymous_safeguard` | Syncs translated character `vi_name` into both `story_flowchart.json` and `relationship_matrix.json` in clean UTF-8 (no `\u` escapes) while guaranteeing anonymous characters (`？？？`, `蒙面人`) are never populated even if a glossary contains bogus entries for them. |
| 73 | `test_main_async_glossary_mode_auto_preflight_and_no_auto_glossary` | End-to-end `main_async` tests for: (a) `-m glossary` creating a new glossary + syncing flowchart/matrix without creating `output_dir`, (b) `-m translate` auto-running pre-flight sync and hitting newly synced glossary terms, and (c) `--no-auto-glossary` skipping sync and leaving existing glossary files untouched. |
| 74 | `test_main_async_glossary_fallback_to_translate_task_and_improve_autosync` | Verifies `-m glossary` falls back from `improve_glossary` to `translate` when `[tasks.improve_glossary]` is absent, and `-m improve` runs automatic pre-flight glossary sync when `auto_sync_glossary = true`. |

### 2.5 `tests/test_improve_glossary.py` (2 tests)

Validates the standalone glossary refinement utility in `tool/improve_glossary.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 75 | `test_improve_glossary_prompts_passes_task_and_dict_prompt_data` | Skips empty-`Original` rows, falls back to `Original` when `Name` is blank, passes `task_name="improve_glossary"`, CLI route overrides, and dict-shaped `prompt_data` containing rule 9 (`build_translation_prompt`), and returns `Name`/`Original`/`RawTranslated`/`Translated` dicts. |
| 76 | `test_improve_glossary_prompts_integrates_with_translation_engine` | Integrates `improve_glossary_prompts` with a real `TranslationEngine` backed by mocked `litellm.acompletion`, verifying prompt contents and `num_retries=0`. |

### 2.6 `tests/test_relationship_matrix.py` (3 tests)

Validates wuxia Vietnamese *xưng hô* (pronoun) matrix building, stage resolution precedence, JSON persistence, and CLI `--enrich-with-llm` in `src/relationship_matrix.py` and `tool/build_relationship_matrix.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 77 | `test_build_matrix_from_flowchart_ranks_pairs_and_curated_rules` | Ranks `(speaker -> listener)` pairs by descending interaction frequency, applies `glossary_name_map` overrides, attaches curated multi-stage pronoun rules (e.g., `player->girl6`), tracks `scripts_with_deltas`, and generates sensible wuxia defaults for non-curated NPC pairs. |
| 78 | `test_resolve_pair_across_stages_and_script_stage_map` | Verifies full resolution precedence: `script_id#branch_path` > `script_id` > branch-path stage keyword > `default`, plus variant character ID fallback (`girl6_2 -> girl6`) and `None` for unknown pairs. |
| 79 | `test_relationship_matrix_json_roundtrip_and_cli_with_llm_enrich` | Tests `tool.build_relationship_matrix.main` UTF-8 JSON roundtrip (no `\u` escapes) and `--enrich-with-llm` using mocked `litellm.acompletion` to update non-curated pair rules (`player->npc_elder`). |

### 2.7 `tests/test_story_flowchart.py` (4 tests)

Validates Lua story script parsing, branch state isolation, sliding context lookup, cycle safety, and synthetic `Mortal_Data` extraction in `src/story_flowchart.py`, `tool/build_story_flowchart.py`, and `tool/unpack_game.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 80 | `test_parse_lua_story_script_branch_isolation_and_non_sequential_keys` | Parses `stage.show`/`stage.hide`, portraits, choices (`O_*`), `if/elseif/else` branch isolation (stage state and `prev_key` do not leak across sibling branches), `checkpointmanager.Switch`, relationship/flag deltas, `SetNextScript`, and `endgamepanel.Open`. |
| 81 | `test_parse_lua_line_types_custom_names_and_loop_safety` | Handles inline `if ... then ... end`, `for ... end` loops without corrupting branch stacks, classifies `option`/`dialogue`/`narrative`/`thought` line types, and captures `characters.SetName` custom display names. |
| 82 | `test_story_flowchart_index_get_line_context_and_json_roundtrip` | `get_line_context` supports keys with or without `Story/` prefix, returns accurate `prev_lines`/`next_lines` windows, terminates safely on cyclic `prev_key`/`next_key` graphs, and preserves UTF-8 + index lookup across `to_json_file`/`from_json_file`. |
| 83 | `test_extract_story_flowchart_from_synthetic_mortal_data` | Builds synthetic Unity v22 `resources.assets`, `level0`, and `globalgamemanagers.assets`, verifies preference for localized `GetStoryText` Lua scripts over older duplicates, ignores non-Chinese CSVs, merges `fungus_character_name` aliases and checkpoint titles, and tests `build_story_flowchart` and `unpack_game` CLIs (including `--skip-json` and missing-dir error handling). |

### 2.8 `tests/test_translator.py` (17 tests)

Validates `TranslationEngine` multi-key rotation, keyless local calls, route fallback chains, unconfigured route skipping, global retry cycles with cooldowns, secret redaction on failure, `prompt_data` handling, hard/soft validation remediation, bounded exhaustion, auto-healing integration, validation disable/auxiliary opt-out paths, and structured batch prompt/parser/engine validation in `src/translator.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 84 | `test_universal_multi_key_rotation_local_and_gemini` | Round-robin `KeyPool` rotates keys across requests identically for both `local_openai` (`LOCAL_OPENAI_API_KEYS`) and `gemini` (`GEMINI_FREE_API_KEYS`). |
| 85 | `test_keyless_local_provider_uses_api_base_and_default_key` | Keyless `local_openai` passes `api_base`, `default_api_key="local-no-key"`, `model="openai/qwen3-14b"`, and `num_retries=0` to `litellm.acompletion`. |
| 86 | `test_fallback_chain_recovers_on_second_route` | After exhausting `local_max_retries` on the primary route, `TranslationEngine` seamlessly falls back to the second route (`gemini.free.gemma-3-27b`) and reports `route_used`. |
| 87 | `test_unconfigured_cloud_route_skipped_cleanly` | Cloud routes missing required API keys are skipped without calling LiteLLM; when zero routes have credentials, `litellm.acompletion` and `asyncio.sleep` are never called and `succeeded=False` is returned. |
| 88 | `test_global_retry_cycle_recovers_after_cooldown` | When all routes fail in cycle 1, `TranslationEngine` sleeps `routes[0].quota_cooldown` seconds and succeeds on cycle 2. |
| 89 | `test_exhausting_all_global_retries_returns_failed_result` | Exhausting all `max_global_retries + 1` cycles returns `TranslationResult(text=original, succeeded=False, route_used=None)` and strips raw API key material from `result.error`. |
| 90 | `test_prompt_data_dict_string_default_and_num_retries_zero` | `translate_text` accepts dict `prompt_data`, raw string `prompt_data`, or `None` (falling back to `build_translation_prompt`), always passing `num_retries=0`. |
| 91 | `test_hard_validation_failure_reprompts_with_feedback_and_recovers` | First response misses required `{title}`; engine appends Vietnamese corrective feedback while preserving the base prompt, second response passes cleanly, and `validation_retries == 1` with two LLM calls. |
| 92 | `test_hard_validation_exhaustion_returns_original_failed_result` | Always-invalid response exhausts `local_max_retries=2`, returning original text with `succeeded=False`, `route_used=None`, `validation_outcome="hard_failed"`, `validation_retries=2`, and a `hard validation failed` error. |
| 93 | `test_soft_validation_reprompts_then_accepts_with_warnings` | Soft CJK leakage re-prompts with corrective feedback up to `soft_max_retries=2` (3 total calls), then accepts the candidate as `soft_accepted` with structured warnings. |
| 94 | `test_soft_validation_retry_can_converge_to_clean_output` | A soft CJK warning on the first response followed by a clean translation converges to `validation_outcome="clean"` with `validation_retries=1` and no warnings. |
| 95 | `test_disabled_validation_and_auxiliary_opt_out_skip_validators` | `ValidationConfig(enabled=False)` skips validation (`validation_outcome="disabled"`); `validate_output=False` on an enabled engine lets aux JSON pass in one call (`"not_run"`). |
| 96 | `test_auto_heal_integration_heals_spacing_and_preserves_markers` | Candidate with spaced `{ 0 : N0 }` and `[ | | ]` heals to marker-space `[||]`, validates clean, and post-processes to real newlines in one call. |
| 97 | `test_auto_heal_disabled_fails_spaced_marker_artifacts` | With `auto_heal=False`, the same spaced marker/token candidate hard-fails in one call (`num_retries=0`) and returns original text as `hard_failed`. |
| 98 | `test_batch_prompt_and_response_parser_preserve_ids_order_and_glossary` | `build_batch_translation_prompt()` embeds ids/names/raw/glossary pairs in order and switches rule 9 in `improve` mode; `parse_batch_translation_response()` restores expected id order from fenced list, dict, and top-level list forms while rejecting invalid JSON, missing/duplicate/extra ids, blank text, and invalid containers. |
| 99 | `test_translate_batch_validates_each_item_in_one_call` | One mocked LLM call serves two batch items; auto-heal normalizes spaced `{ 0 : N0 }` to `{0:N0}`, both items return clean validated `TranslationResult`s in expected order, and route metadata is populated. |
| 100 | `test_translate_batch_hard_invalid_item_fails_entire_batch` | A batch response whose second item drops required `{{0:N0}}` fails the whole batch (`succeeded=False`, `items={}`, `validation_outcome="hard_failed"`, `missing_tokens` error) after exactly one LLM call. |

### 2.9 `tests/test_unity_assets.py` (6 tests)

Validates Unity 2020.3.49f1 (SerializedFile v22) binary parsing, `LeanLanguageCSV` serialization/validation, end-to-end unpack/build/install/restore, fallback JSON matching, `.bak` source precedence, and `tool/patch_game.py` CLI modes in `src/unity_assets.py` and `tool/patch_game.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 101 | `test_parse_serialized_file_and_csv_roundtrip` | Parses synthetic Unity v22 `level0` headers, object table, and `ChineseSimplified` `LeanLanguageCSV` entries while returning `None` for non-CSV objects and preserving untouched binary neighbors. |
| 102 | `test_parse_lean_language_csv_rejects_trailing_bytes` | Strictly rejects `LeanLanguageCSV` payloads with unconsumed trailing bytes (`ValueError: did not consume object`). |
| 103 | `test_extract_build_install_and_restore_end_to_end` | Full roundtrip: extracts `ChineseSimplified` JSON (ignoring `.resS`/`.bak`), builds standalone patch + executable `.sh`/`.bat`/`README_PATCH.txt` + zip without modifying `Mortal_Data`, verifies repacked UTF-8 entries and untouched neighbor objects, installs with `.bak` creation (preserving `.bak` on re-install), and restores byte-identical originals. |
| 104 | `test_build_patched_assets_matching_fallbacks_and_bak_source` | Prefers clean `<asset>.bak` over an already-patched asset when rebuilding, and resolves translated JSONs via both filename regex (`level0_00030_Story.json`) and fallback `(entry_count, first_entry_name)` matching. |
| 105 | `test_patch_game_cli_build_install_restore` | Exercises `tool.patch_game.main` across `--mode build --zip`, `--mode install -pd`, and `--mode restore`, confirming patched binary contents and byte-identical restoration. |
| 106 | `test_install_from_json_dir_and_invalid_serialized_file` | Exercises direct `--mode install -jd` (building into a temp directory before installing), restores backup, and verifies `parse_serialized_file` rejects truncated headers (`too small`) and non-v22 versions (`Unsupported SerializedFile version: 21`). |

### 2.10 `tests/test_dev_checks.py` (6 functions / 14 collected tests)

Validates Conventional Commit message enforcement, staged-file secret/artifact hygiene, relative markdown link verification, and CLI exit codes in `tool/dev_checks.py`. `test_validate_commit_message_rejects_invalid_subjects` is parametrized over 9 invalid subjects, accounting for the 14 collected tests in this module.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 107 | `test_validate_commit_message_accepts_conventional_commits` | Accepts all allowed Conventional Commit types with optional scopes, body/verification text, and Git-generated `Revert "..."` / `Merge ...` subjects. |
| 108 | `test_validate_commit_message_rejects_invalid_subjects` | Rejects empty/comment-only messages, missing types/scopes, wrong case, trailing periods, over-72-character subjects, and invalid scope syntax across 9 parametrized cases. |
| 109 | `test_check_staged_paths_blocks_secrets_and_artifacts` | Blocks staged `.env`, `config.toml`, virtualenv/cache directories, `logs/`, `Resource/`, `testcase/`, output directories, `old_code/`, and `.bak`/bytecode files while allowing templates, `src/`, `tool/`, `tests/`, `docs/`, `research/`, `.github/`, and `.pre-commit-config.yaml`. |
| 110 | `test_check_doc_links_repo_is_clean` | Confirms all relative markdown links in `README.md`, `AGENTS.md`, `docs/*.md`, and `research/*.md` resolve to existing files. |
| 111 | `test_check_doc_links_detects_broken_relative_link` | Verifies broken relative links are reported while external URLs, anchors, fenced code blocks, and inline code snippets are ignored. |
| 112 | `test_dev_checks_cli_exit_codes` | Exercises `commit-msg`, `hygiene`, and `doc-links` CLI paths for both success and failure exit codes and error output. |

### 2.11 `tests/test_validation.py` (26 test functions / 34 collected tests)

Validates dual-tier validation, token auto-healing, marker-space preservation, hard/soft validators, glossary variants, length-ratio boundaries, `ValidationConfig` toggles/thresholds, auto-heal flag overrides, Vietnamese diagnostic/corrective prompt helpers, and zero import side effects in `src/validation.py` and `src/utils.py`. `test_output_existence_rejects_placeholders` is parametrized over 9 placeholder cases, accounting for the 34 collected tests in this module.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 113 | `test_auto_heal_spaced_injected_breaks` | Normalizes spaced injected breaks `[ || ]`, `[ | | ]`, and `[ | ]` into `[||]`/`[|]`. |
| 114 | `test_auto_heal_single_and_double_brace_tokens` | Heals `{ 0 : N0 }`, `{ title }`, `{{ 0 : N0 }}`, and `{{ title }}` while preserving outer double braces. |
| 115 | `test_auto_heal_bracketed_params_and_digits` | Heals `[ {{ 0 }} ]`, `[ { 0 } ]`, `[ { title } ]`, and `[ 0 ]` to compact bracketed tokens. |
| 116 | `test_auto_heal_rich_text_tags` | Restores spaced closing/opening tags, attribute assignments, simple tags, and `<sprite name=gold>`. |
| 117 | `test_auto_heal_combined_sentence_and_preserves_plain_vietnamese` | Handles a combined multi-artifact sentence, leaves plain Vietnamese prose byte-identical, and returns `""` for empty/`None`. |
| 118 | `test_preprocess_marker_space_validation_and_missing_breaks` | Validates preprocessed `[|]`/`[||]` in marker space, heals spaced breaks, and reports dropped newline markers as missing tokens. |
| 119 | `test_token_integrity_preserves_full_marker_inventory` | Extracts/preserves full-brace `{{0:N0}}`, bracketed `[{0}]`/`[{{0}}]`, single-brace tokens, and `[|]`/`[||]` without inner-token collisions. |
| 120 | `test_token_integrity_reports_missing_and_extra_tokens` | Fails hard on missing and extra tokens, records each list, and emits both structured warning messages. |
| 121 | `test_token_integrity_bracketed_placeholder_does_not_collide` | Distinguishes `[{0}]` from `{0}` in source/output, failing hard only when `[{0}]` is dropped. |
| 122 | `test_auto_heal_prevents_false_hard_failure` | Spaced tags/tokens heal before validation so a valid candidate is clean and returns healed text. |
| 123 | `test_output_existence_empty_none_and_whitespace` | Rejects `None`, empty strings, and whitespace-only outputs via `output_existence` hard issues. |
| 124 | `test_output_existence_rejects_placeholders` | Parametrized over 9 placeholder values (`null`, `None`, `nil`, `undefined`, `(null)`, `[empty]`, `TODO`, `(trống)`, `N/A`) and rejects each. |
| 125 | `test_rich_text_balanced_and_void_tags_valid` | Accepts nested balanced tags and self-contained `<sprite name=gold>` / `<quad material=mat>` void tags. |
| 126 | `test_rich_text_unclosed_and_unmatched_closing_tags` | Reports unclosed opening tags and unmatched closing tags as hard rich-text corruption with Vietnamese details. |
| 127 | `test_rich_text_mismatched_nesting` | Detects improperly nested closing tags (`<b><color=...>...</b></color>`) as hard failures. |
| 128 | `test_rich_text_missing_and_extra_attribute_tags` | Fails when attributed tags lose/change attributes or add unexpected extra attribute tags. |
| 129 | `test_lingering_cjk_detects_standard_extended_a_and_compatibility` | Soft-fails on CJK Unified Ideographs, Extension A (`\u3400`), and Compatibility (`\uf90e`), tracking `has_untranslated_cjk` and warnings. |
| 130 | `test_verbatim_identity_and_numeric_ascii_exemption` | Soft-fails when a Chinese source is echoed verbatim, but exempts ASCII/numeric identities like `"100"`. |
| 131 | `test_glossary_compliance_variants` | Passes exact, lowercase, NFD, and dict glossary pair variants; reports missing `orig=trans` terms on failure. |
| 132 | `test_length_ratio_extremes_and_boundaries` | Verifies exact `0.3`/`6.0` ratio boundaries for normal-length text and 60/61-char boundary for short phrases. |
| 133 | `test_diagnostic_feedback_formatting` | Assembles the Vietnamese corrective header, hard/soft issue diagnostics, tokens/terms, and closing re-prompt instruction. |
| 134 | `test_validation_result_defaults_alias_and_feedback_empty` | Checks `ValidationResult` clean defaults, empty feedback, and equality between `validate_translation` and `soft_validate_translation`. |
| 135 | `test_import_src_validation_has_zero_side_effects` | Imports `src.validation` in a clean subprocess inside an empty temp directory, exits 0, and creates no files/directories. |
| 136 | `test_validate_translation_auto_heal_flag_and_config_toggle` | Default validation heals spaced `[ | | ]` to `[||]`; explicit `auto_heal=False` and `ValidationConfig(auto_heal=False)` leave the missing marker hard-invalid; explicit `auto_heal=True` overrides a config with healing off. |
| 137 | `test_validation_config_validator_toggles_and_thresholds` | Disabling `token_integrity` skips missing-token hard failure and token lists; disabling `lingering_cjk` ignores CJK; custom length-ratio thresholds flag short/long 4-char sources while default `length_ratio_min_chars=6` ignores them. |
| 138 | `test_diagnostic_feedback_and_corrective_prompt_helpers` | `format_diagnostic_feedback()` emits token/tag Vietnamese blocks and returns `""` for `None`/clean; `build_corrective_prompt()` preserves base prompt, candidate, diagnostics, glossary table, raw reference, and renders `(Không có phản hồi / nội dung rỗng)` for empty output. |

### 2.12 `tests/test_export_diff.py` (2 tests)

Validates side-by-side HTML/CSV proofreading diff export, glossary highlighting, validation warning joining, UTF-8 output, atomic writes, and CLI wrappers in `tool/export_diff.py`.

| # | Test Function | What It Verifies |
| --- | --- | --- |
| 139 | `test_export_diff_html_and_csv_include_side_by_side_glossary_and_warnings` | Runs `tool.export_diff.main()` to write HTML and `.csv` outputs from `translation_details.json` with a glossary file and `failed_entries.json`: asserts UTF-8 meta/title escaping, side-by-side columns (`Name`, `Original`, `Raw`, `Translated`, `Glossary`, `Validation Warnings`), `<mark class="glossary">` source/target highlights, warning spans, raw Vietnamese text (`ensure_ascii=False`), CSV header/rows including `师兄 => Sư huynh` and joined warnings, and no `.tmp` leftovers. |
| 140 | `test_export_diff_wrapper_validation_and_cli_errors` | Parses CLI defaults, verifies `export_diff()` accepts an `Entries` wrapper, rejects unsupported formats and malformed details with `ValueError`, and confirms missing details/glossary/failed-report CLI inputs exit via `SystemExit`. |

---

## 3. Testing Architecture & Patterns

### 3.1 Mocking `litellm.acompletion` and Environment Isolation

Never make real network calls in unit tests. Follow the standard pattern from `tests/test_translator.py` and `tests/test_glossary_autocheck.py`:

```python
from types import SimpleNamespace
from unittest.mock import AsyncMock

mock_completion = AsyncMock(
    return_value=SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Đường Môn"))]
    )
)
monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
```

When testing retry cooldowns, also patch `src.translator.asyncio.sleep` with an `AsyncMock` so tests verify cooldown durations instantaneously without wall-clock delays.

When tests load `config.toml.template` or call `main_async`, isolate them from the developer's local `.env` and environment variables:
- Pass `load_env=False` to `load_config(TEMPLATE_CONFIG, load_env=False)` where possible.
- For `main_async` tests, patch `monkeypatch.setattr("src.config.load_dotenv", lambda *a, **kw: False)` and clear keys with `monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)` (or set explicit dummy keys via `monkeypatch.setenv`).

### 3.2 Synthetic Unity v22 Binary & Lua Script Fixtures

Binary asset tests (`tests/test_unity_assets.py` and `tests/test_story_flowchart.py`) construct minimal, spec-compliant Unity 2020.3.49f1 (`version=22`, `endian=0`, `has_type_tree=0`) `SerializedFile` fixtures in memory and write them to `tmp_path / "Mortal_Data"`:

- **4-byte aligned strings**: `<I` byte length + UTF-8 payload + `0..3` NUL padding bytes.
- **8-byte object alignment**: Object payloads inside the data segment are padded to 8-byte boundaries.
- **16-byte `data_offset` alignment**: Metadata + object table are padded to 16 bytes before the data segment begins.
- **Component builders**: `_make_lean_csv_object` (with `LEAN_CSV_SIG`), `_make_text_asset_bytes` (for Lua story scripts and `fungus_character_name`), and `_make_checkpoint_monobehaviour_bytes` (for `globalgamemanagers.assets` chapter titles).

This design tests the real binary parser, repacker, and verifier without committing copyrighted game files to Git.

### 3.3 Resetting `TranslationLogger` File Handlers

`src.logger.logger` is a module-level singleton. Any test that invokes `main_async` (which calls `logger.enable_file_logging()`) **must** clean up the attached `logging.FileHandler` so handlers and log file handles do not leak across tests. Use the `autouse` fixture pattern from `tests/test_glossary_autocheck.py`:

```python
@pytest.fixture(autouse=True)
def _reset_logger_file_handler():
    """Ensure tests calling main_async do not leak FileHandlers across tests."""
    yield
    if logger._file_handler is not None:
        logger.logger.removeHandler(logger._file_handler)
        logger._file_handler.close()
        logger._file_handler = None
        logger._log_file = None
```

Pair this with `monkeypatch.chdir(tmp_path)` so any `logs/` directory created during CLI tests stays confined inside pytest's temporary directory and never pollutes the repository root.

---

## 4. Checklist for Writing New Testcases

Before submitting a PR or ending an agent session (see [Agent Workflow](./agent-workflow.md)):

- [ ] Place tests in the matching `tests/test_<module>.py` file (or a new `tests/test_<feature>.py` for a new module).
- [ ] Use `tmp_path` for all file I/O; always specify `encoding="utf-8"` and `ensure_ascii=False` when reading/writing test JSON fixtures.
- [ ] Mock `src.translator.litellm.acompletion` and `src.translator.asyncio.sleep` — zero real API calls or wall-clock sleeps.
- [ ] Isolate `.env` and API key environment variables with `monkeypatch` (`delenv` / `setenv` / `load_dotenv`).
- [ ] Reset `logger._file_handler` and use `monkeypatch.chdir(tmp_path)` whenever testing `main_async` or `enable_file_logging()`.
- [ ] Cover both happy paths and failure/edge cases (e.g., `succeeded=False` cache non-pollution, anonymous character safeguards, invalid binary/config inputs, missing files).
- [ ] Run `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest -v`, and `.venv/bin/pre-commit run --all-files` and confirm 0 errors, 100% passing tests (currently 156), and all pre-commit hooks pass.
- [ ] Update the Testcase Catalog in this file (`docs/testing.md`) whenever tests are added, renamed, or removed.

---

## Related Documentation

- [Documentation Index](./README.md)
- [Game-Text Integrity & Localization Rules](./game-text-integrity.md)
- [Modules Overview](./modules.md)
- [Function Reference](./function-reference.md)
- [Contributing Guide](./contributing.md)
- [Agent Workflow & Playbook](./agent-workflow.md)
