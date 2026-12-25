# Function Reference

This document provides a technical walkthrough of every module, key class, and function across `src/` (12 modules) and `tool/` (12 scripts: 11 user CLI utilities + 1 developer guardrail script) in **`lom-vie-translate`** (`v0.2.0`), documenting signatures, inputs/outputs, internal algorithms, and critical invariants verified directly against the source code.

For architectural diagrams and on-disk schemas, see [System Architecture](./architecture.md). For the repository layout and dependency graph, see [Modules & Repository Map](./modules.md).

---

## Table of Contents

- [Core Modules (`src/`)](#core-modules-src)
  1. [`src/config.py`](#1-srcconfigpy)
  2. [`src/translator.py`](#2-srctranslatorpy)
  3. [`src/file_processor.py`](#3-srcfile_processorpy)
  4. [`src/prompt_preparer.py`](#4-srcprompt_preparerpy)
  5. [`src/glossary.py`](#5-srcglossarypy)
  6. [`src/unity_assets.py`](#6-srcunity_assetspy)
  7. [`src/story_flowchart.py`](#7-srcstory_flowchartpy)
  8. [`src/relationship_matrix.py`](#8-srcrelationship_matrixpy)
  9. [`src/utils.py`](#9-srcutilspy)
  10. [`src/logger.py`](#10-srcloggerpy)
  11. [`src/main.py`](#11-srcmainpy)
  12. [`src/validation.py`](#12-srcvalidationpy)
- [Tooling Scripts (`tool/`)](#tooling-scripts-tool)
  13. [`tool/unpack_game.py`](#13-toolunpack_gamepy-lom-unpack-game)
  14. [`tool/patch_game.py`](#14-toolpatch_gamepy-lom-patch-game)
  15. [`tool/build_story_flowchart.py`](#15-toolbuild_story_flowchartpy-lom-build-flowchart)
  16. [`tool/build_relationship_matrix.py`](#16-toolbuild_relationship_matrixpy-lom-build-matrix)
  17. [`tool/improve_glossary.py`](#17-toolimprove_glossarypy-lom-improve-glossary)
  18. [`tool/create_glossary.py`](#18-toolcreate_glossarypy)
  19. [`tool/filter_entries_by_category.py`](#19-toolfilter_entries_by_categorypy)
  20. [`tool/filter_languages.py`](#20-toolfilter_languagespy)
  21. [`tool/convert_translation_details.py`](#21-toolconvert_translation_detailspy)
  22. [`tool/translation_mapper.py`](#22-tooltranslation_mapperpy)
  23. [`tool/export_diff.py`](#23-toolexport_diffpy-lom-export-diff)
  24. [`tool/dev_checks.py`](#24-tooldev_checkspy)

---

## Core Modules (`src/`)

### 1. `src/config.py`

Implements the `Provider -> Tier & Model -> Task` TOML configuration schema via Pydantic v2 and Python's stdlib `tomllib`.

- **Zero import side effects**: Importing `src.config` never calls `load_dotenv()` or touches the filesystem.

#### Configuration Models
- **`TierConfig`**: `api_key_env`, `max_concurrent >= 1` (default `5`), `rate_limit_delay >= 0.0` (default `0.0`), `quota_cooldown >= 0.0` (default `30.0`), `max_retries >= 1 | None`, `model_suffix` (default `""`), `extra_headers`.
- **`ModelConfig`**: `model_id`, `temperature` (`0.0..2.0`, default `0.1`), `max_tokens >= 1` (default `1500`), `timeout > 0 | None`, `allowed_tiers: list[str] | None`, `tier_model_ids: dict[str, str]`, `extra_params`.
- **`ProviderConfig`**: `api_base`, `timeout > 0` (default `120.0`), `default_api_key`, `tiers`, `models`.
- **`RouteRef`**: `(provider, tier, model)` triplet referencing a provider, tier, and model.
- **`TaskConfig`**: `primary: RouteRef`, `fallbacks: list[RouteRef]`, `max_global_retries >= 0` (default `3`), optional `temperature` and `max_tokens` overrides.
- **`RunConfig`**: `mode` (`"translate" | "improve" | "glossary"`), `input_dir` (`"Resource/LeanLocalJson"`), `output_dir` (`"translated_output"`), `glossary_dir` (`"Resource/glossary"`), `auto_sync_glossary` (`True`), `dialogue_window >= 0` (`4`), `max_concurrent_file_opens >= 1` (`100`), `checkpoint_file` (`None`, effective `<output_dir>/state/checkpoint.json`), `checkpoint_interval >= 1` (`10`), `resume` (`False`), plus optional path fields (`raw_dir`, `json_output_dir`, `details_output_dir`, `pairs_output_dir`, `glossary_file`, `old_dir`, `old_file`, `flowchart_file`, `relationship_file`).
- **`ValidationConfig`**: `enabled` (`True`), `auto_heal` (`True`), `soft_max_retries >= 0` (`2`), hard toggles (`output_existence`, `token_integrity`, `rich_text_tag_integrity`), soft toggles (`lingering_cjk`, `verbatim_identity`, `glossary_compliance`, `length_ratio`), and thresholds (`length_ratio_min` `0.0 < x <= 1.0` default `0.3`, `length_ratio_max >= 1.0` default `6.0`, `length_ratio_min_chars >= 1` default `6`, `short_phrase_max_chars >= 1` default `60`); model validator enforces `length_ratio_min < length_ratio_max`.
- **`BatchingConfig`**: `enabled` (`False`), `batch_size >= 2` (`4`), `max_entry_chars >= 1` (`80`), `eligible_categories: list[str]` (default `["ui"]`); model validator rejects unknown categories and always rejects `"story"`.
- **`ResolvedRoute`**: Flattened runtime route with all effective values merged; exposes `@property route_label -> "{provider_name}.{tier_name}.{model_name}"`.
- **`AppConfig`**: Combines `run: RunConfig`, `providers`, `tasks`, `validation: ValidationConfig`, and `batching: BatchingConfig` (optional `[validation]`/`[batching]` tables default to their model defaults). `ROUTING_CATEGORIES = ("story", "ui")` defines the supported category-routing labels.

#### `parse_api_keys(env_var: str | None) -> list[str]`
- **Algorithm**: Returns `[]` if `env_var` is falsy or unset; otherwise splits `os.getenv(env_var, "")` on `,`, strips whitespace, and discards empty tokens.

#### `AppConfig._validate_route_ref(route: RouteRef, context: str = "route")` & `_validate_all_task_routes()`
- **Purpose**: Validates every `RouteRef` during model construction (`@model_validator(mode="after")`) and on CLI override resolution.
- **Checks**:
  1. `route.provider` exists in `self.providers`.
  2. `route.tier` exists in `provider_cfg.tiers`.
  3. `route.model` exists in `provider_cfg.models`.
  4. If `model_cfg.allowed_tiers is not None`, `route.tier` must appear in `allowed_tiers`.

#### `AppConfig.resolve_route(route: RouteRef, task_cfg: TaskConfig | None = None) -> ResolvedRoute`
- **Model ID precedence**: `model_cfg.tier_model_ids.get(route.tier)` takes precedence over `f"{model_cfg.model_id}{tier_cfg.model_suffix}"`.
- **Key resolution**:
  1. `env_keys = parse_api_keys(tier_cfg.api_key_env)`.
  2. If `env_keys` is non-empty -> `api_keys = env_keys`, `uses_default_key = False`.
  3. Else if `provider_cfg.default_api_key` is set -> `api_keys = [provider_cfg.default_api_key]`, `uses_default_key = True`.
  4. Else -> `api_keys = []`, `uses_default_key = False`.
  5. `requires_api_key = bool(tier_cfg.api_key_env) and not provider_cfg.default_api_key`.
- **Parameter precedence**: `task_cfg.temperature` / `task_cfg.max_tokens` override `model_cfg`; `model_cfg.timeout` overrides `provider_cfg.timeout`.

#### `AppConfig.resolve_task_routes(task_name, provider=None, tier=None, model=None) -> tuple[list[ResolvedRoute], int]`
- **Algorithm**:
  1. Looks up `task_name` in `self.tasks` (raises `ValueError` if missing).
  2. If any of `provider`, `tier`, or `model` is passed, merges unspecified fields from `task_cfg.primary` and validates the new `RouteRef`.
  3. Appends `task_cfg.fallbacks`, deduplicating by `(provider, tier, model)` tuple while preserving order.
  4. Resolves each `RouteRef` via `resolve_route()` and returns `(resolved_routes, task_cfg.max_global_retries)`.

#### `AppConfig.resolve_task_for_category(mode: str, category: str) -> str`
- **Purpose**: Maps an entry routing category to its optional category task name.
- **Algorithm**:
  1. Rejects unknown categories with `ValueError` listing `ROUTING_CATEGORIES` (`story`, `ui`).
  2. Returns `f"{mode}_{category}"` when that task exists in `self.tasks` (for example `translate_story`, `translate_ui`, `improve_story`, `improve_ui`).
  3. Otherwise returns the default `mode` task (`translate` / `improve`) so unconfigured category profiles fall back seamlessly.

#### `AppConfig.resolve_category_routes(mode, category, provider=None, tier=None, model=None) -> tuple[list[ResolvedRoute], int]`
- Resolves `resolve_task_for_category(mode, category)` then delegates to `resolve_task_routes(task_name, provider=..., tier=..., model=...)`, applying CLI overrides to the selected category task's primary route and returning its ordered `(routes, max_global_retries)`.

#### `load_config(config_path: str | Path | None = None, load_env: bool = True) -> AppConfig`
- **Lookup order**:
  1. Calls `load_dotenv()` when `load_env=True`.
  2. Explicit `config_path` -> `os.getenv("LOM_CONFIG_FILE")` -> `"config.toml"`.
  3. Raises `FileNotFoundError` referencing `config.toml.template` if missing.
  4. Loads binary TOML via `tomllib.load()` and validates with `AppConfig.model_validate()`.

---

### 2. `src/translator.py`

Multi-provider, multi-tier asynchronous LLM engine powered by `litellm.acompletion`. Sets `litellm.suppress_debug_info = True` at module level.

#### `TranslationResult`
- Dataclass `(text: str, succeeded: bool, route_used: str | None = None, error: str | None = None, validation_warnings: list[str] = [], validation_result: ValidationResult | None = None, validation_retries: int = 0, validation_outcome: str = "not_run", last_route: str | None = None)`. `last_route` records the final attempted route label on exhaustion so failure reports retain the route context even when `route_used` is `None`.

#### Batch Translation Helpers (Stage 8 / M3.4)
- **`BatchTranslationItem`**: Dataclass `(item_id: str, name: str, original_text: str, raw_translation: str | None = None, glossary_matches: list[Any] = [])` representing one short non-story entry in a batch prompt.
- **`BatchTranslationResult`**: Dataclass `(succeeded: bool, items: dict[str, TranslationResult] = {}, error: str | None = None, route_used: str | None = None, last_route: str | None = None, validation_outcome: str = "not_run")`.
- **`build_batch_translation_prompt(items, *, mode="translate") -> str`**: Builds the batch prompt using the shared base/story/rule headers (plus `IMPROVE_RULE_PROMPT` in `improve` mode), batch rules explicitly overriding plain-text rule 6, and a JSON payload `{"items": [{"id", "name", "text", optional "raw_translation"/"glossary_matches"}]}` in item order.
- **`parse_batch_translation_response(content, expected_ids) -> dict[str, str]`**: Accepts optional markdown-fenced JSON shaped as `{"translations": [{"id", "text"}, ...]}`, `{"translations": {"id": "text"}}` (or `items`), or a top-level list. Raises `ValueError` for invalid JSON, duplicate/empty ids, missing/empty text, missing expected ids, or unexpected ids; returns `{id: text}` in expected-id order.
- **`TranslationEngine.translate_batch(items, task_name="translate", *, mode="translate", override_provider=None, override_tier=None, override_model=None) -> BatchTranslationResult`**: Rejects empty/duplicate-id batches, sends one prompt through `_request_batch_content()` (same route/key rotation, fallback, and tier-limiter semantics as `translate_text()`), parses the response strictly, then validates every item with `validate_translation()` (or skips validation with `postprocess_text()` when validation is disabled). Any malformed/partial response, hard-invalid item, empty post-processed output, or request failure returns `succeeded=False` with error metadata; otherwise each item becomes a `TranslationResult` (`clean` or `soft_accepted` with warnings, or `disabled`).

#### `KeyPool`
- **Purpose**: Thread-safe universal round-robin API key rotator.
- **Algorithm**: Stores `list(keys)` (or `[None]` when empty) guarded by a `threading.Lock`. `next_key()` returns `(idx, key)` and advances `_index = (_index + 1) % len(self._keys)`.

#### `_TierLimiter`
- **Purpose**: Per-`(provider, tier)` concurrency cap and minimum inter-request spacing.
- **Algorithm**: Holds `asyncio.Semaphore(max(1, max_concurrent))` and an `asyncio.Lock` protecting monotonic timestamp `_next_allowed`. `acquire_slot()` returns immediately when `rate_limit_delay <= 0.0`; otherwise computes `wait_time = self._next_allowed - time.monotonic()`, sleeps only if `wait_time > 0.0` (never sleeps negative time), and advances `_next_allowed = now + self.rate_limit_delay`.

#### `_extract_response_content(response: Any) -> str | None`
- Safely reads `choices[0].message.content` whether LiteLLM returns Pydantic/attribute objects or plain dictionaries; returns `None` unless `content` is a `str`.

#### `_sanitize_error(error: Exception, api_key: str | None) -> str`
- Replaces any verbatim occurrence of `api_key` in `str(error)` with `logger.mask_api_key(api_key)` so secrets never leak to logs or `TranslationResult.error`.

#### `_validation_error_summary(val_result: ValidationResult) -> str`
- Concise secret-free summary of missing/extra tokens, corrupted tags, or first hard-issue messages for logs and `TranslationResult.error`.

#### `TranslationEngine`
- **Lazy Tier State**: `_get_key_pool(route)` and `_get_limiter(route)` cache instances by `(route.provider_name, route.tier_name)`, so multiple models on the same provider tier share rotation and rate-limit state.
- **`async translate_text(text, task_name="translate", name=None, prompt_data=None, override_provider=None, override_tier=None, override_model=None, validate_output=True) -> TranslationResult`**:
  1. **Prompt selection**: Uses `prompt_data["prompt"]` if dict with prompt, else `prompt_data` if non-empty string, else `build_translation_prompt(text)`. Extracts marker-space `validation_original` (`prompt_data["original_text"]` or `preprocess_text(text)`), optional `glossary_matches`, and optional `raw_translation` reference.
  2. **Route resolution**: Calls `self.config.resolve_task_routes(...)`. Returns `succeeded=False` (`validation_outcome="disabled"` or `"not_run"`) if empty.
  3. **Validation state**: `validation_active = validation_enabled and validate_output` (`enabled` from `[validation]`). Initializes `soft_retries_remaining = max(0, soft_max_retries)`, `validation_retries = 0`, and `current_prompt = prompt`.
  4. **Global cycle loop** (`for global_attempt in range(max_global_retries + 1)`):
     - Iterates `routes` in order.
     - **Unconfigured route skip**: If `route.requires_api_key and not route.api_keys`, logs a warning and continues without consuming retries.
     - **Per-route attempts**: `attempts = route.max_retries if route.max_retries is not None else max(len(route.api_keys), 1)`.
     - Rotates key via `pool.next_key()`, builds `litellm.acompletion` kwargs with `num_retries=0` (disabling LiteLLM's internal retries so the engine controls rotation/fallback), merges `api_key`, `api_base`, `extra_headers`, and `extra_params`, and sends `current_prompt`.
     - Inside `async with limiter.semaphore:`, calls `await limiter.acquire_slot()`, logs masked API call, and invokes `litellm.acompletion(**kwargs)`.
     - **Empty response**: logs error and, when `validation_active`, records a hard-failure result/diagnostic, increments `validation_retries`, and builds a corrective `current_prompt` before moving to the next attempt.
     - **Validation skipped**: if `not validation_active`, runs `postprocess_text(content)` and returns `TranslationResult(..., succeeded=True, validation_outcome="disabled" if not validation_enabled else "not_run")`.
     - **Validation active**: calls `validate_translation(validation_original, content, glossary_matches=..., validation_config=...)`, post-processes `val_result.healed_text`, and:
       - Hard failure -> logs concise summary, increments `validation_retries`, replaces `current_prompt` with `build_corrective_prompt(...)`, and breaks to the next bounded attempt.
       - Clean/soft-valid -> returns `TranslationResult(..., validation_outcome="clean", validation_result=val_result)`.
       - Soft-only failure -> if `soft_retries_remaining > 0`, decrements the budget, increments `validation_retries`, rebuilds `current_prompt` and re-prompts on the same attempt; otherwise accepts the candidate with `validation_warnings=val_result.warning_messages` and `validation_outcome="soft_accepted"`.
     - On exception, sanitizes error, logs it, and sleeps `route.rate_limit_delay` if more attempts remain on this route.
     - **Early exit**: If `not attempted_any_route` (every route lacked required API keys), breaks immediately without sleeping.
     - **Global cooldown**: If more global cycles remain, sleeps `routes[0].quota_cooldown` seconds.
  5. **Exhaustion fallback**: Logs `critical` and returns `TranslationResult(text=text, succeeded=False, error=last_error, validation_warnings=..., validation_result=..., validation_retries=..., validation_outcome="hard_failed"|"disabled"|"not_run", last_route=last_attempted_route)`; hard failures return the original text and are never cached by `process_entry()`.

---

### 3. `src/file_processor.py`

Orchestrates per-entry caching/translation and per-file concurrent execution with flowchart-ordered sliding dialogue windows.

#### `classify_entry_category(entry: Any, prompt_data: Any = None) -> str`
- **Purpose**: Classifies an entry for category-aware task routing as `"story"` or `"ui"`.
- **Algorithm**: Reads `Name` (or `key`) from a dict entry; returns `"story"` when it starts with `Story/` or when dict `prompt_data` carries a truthy `story_context_header` or `script_id` (flowchart-mapped dialogue). All other entries (`UI`, `LegendInfo`, items/skills, short non-story labels) classify as `"ui"`.

#### `resolve_entry_task_name(engine, mode: str, entry: Any, prompt_data: Any = None) -> str`
- **Purpose**: Selects the task name for an entry when no explicit `task_name` override is passed.
- **Algorithm**: Classifies the entry with `classify_entry_category()` and checks `engine.config.resolve_task_for_category(mode, category)` when available (returning the result only if it is a non-empty `str`); otherwise safely returns `mode`. This tolerates mock/fake engines used in tests while honoring configured category tasks on real `TranslationEngine` instances.

#### Batch Eligibility & Execution Helpers (Stage 8 / M3.4)
- **`_get_batching_config(engine) -> Any | None`**: Returns the engine's `config.batching` only when it is an enabled `BatchingConfig` (or a test double with a real bool `enabled=True`); disabled or missing configs return `None`.
- **`is_batch_eligible_entry(entry, prompt_data, *, mode, batching_config, glossary_text=None, translation_pairs=None, translation_cache=None, checkpoint=None, file_name=None, entry_index=None) -> bool`**: Requires `mode in ("translate", "improve")`, enabled config, dict entry with `Name`/`Text`, dict prompt data without `story_context_header`/`script_id`, category `"ui"` (or another allowed non-story category) in `eligible_categories`, non-empty `Name`/stripped `Text` not in `SPECIAL_CHARS`, `len(Text.strip()) <= max_entry_chars`, and no glossary exact match, in-run `translation_pairs` hit, old-cache hit, or checkpoint completed record.
- **`_make_batch_item(entry_index, entry, prompt_data) -> BatchTranslationItem`**: Converts an eligible entry/prompt pair into a batch item using `item_id=str(entry_index)`, entry `Name`/`key`, marker-space `original_text` (falling back to `preprocess_text`), optional `raw_translation`, and `glossary_matches`.
- **`_run_validated_batch(engine, batch_items, entry_indices, task_name, *, mode, override_provider, override_tier, override_model, semaphore) -> tuple[dict[int, Any] | None, float, str | None]`**: Calls `engine.translate_batch()` under the per-file semaphore and requires a successful result containing a non-empty succeeded item for every expected index; returns `(items_by_index, duration, None)` or `(None, duration, error)`.
- **`_record_batch_validation_warnings(run_stats, entry_name, item_result)`**: Counts/logs accepted batch-item warnings (`validation_warnings` non-empty or `validation_outcome == "soft_accepted"`) in `run_stats["validation_warnings"]`.
- **`process_json_file()` / `_retry_file_entries()` batching**: Eligible `unmapped_items` are grouped by resolved task name in source order and chunked by `batch_size`; chunks with fewer than 2 entries remain single-entry. `run_batch_chunk()` calls `_run_validated_batch()`, and on any failure logs a warning and runs `run_single_entry()`/`run_retry_entry()` for every item in that chunk via `asyncio.gather()`. Successful batch items write per-index output, shared cache, checkpoint completion (normal runs), details/pairs (retries), and logs while preserving exact source order; failed fallback entries follow single-entry failure/cache-safety behavior.

#### `_key_variants(key)`, `_lookup_by_key(mapping, key)`, `_store_by_key(mapping, key, value)`
- Transparently normalizes keys with and without the `"Story/"` prefix (`(key, key.removeprefix("Story/"))` or `(key, f"Story/{key}")`) so flowchart keys and JSON entry names always match.

#### `_order_script_items(items, script_id, flowchart)`
- **Purpose**: Sorts a script's mapped entries into chronological flowchart execution order before running sequential sliding-window translation.
- **Algorithm**:
  1. **Primary path**: When `flowchart.scripts` contains `script_id`, builds `order_by_key` from `script_obj.lines` positions and sorts by `(position_or_fallback, orig_idx)` where unmapped items receive `len(script_lines) + orig_idx`.
  2. **Fallback path**: When `flowchart.scripts` is unpopulated, runs Kahn's topological sort using a min-heap (`heapq`) over edges induced by `prev_keys` and `next_keys` so ties break deterministically by original file index. Any remaining cyclic nodes are appended in ascending `orig_idx` order.

#### `_inject_dialogue_window(prompt_data, orig_by_key, translated_by_key, speaker_by_key)`
- **Purpose**: Rebuilds `prompt_data["prompt"]` just before an entry executes so it sees live Vietnamese translations of preceding dialogue turns.
- **Algorithm**:
  - Returns immediately if `story_context_header` is absent.
  - Iterates `prev_keys`: formats lines with both original and translated text as `- {speaker}: {orig} => {preprocess_text(trans)}` (or `- {speaker}: {orig}` if not yet translated) under `"Hội thoại trước đó:"`.
  - Iterates `next_keys`: formats lookahead original lines as `- {speaker}: {orig}` under `"Lời thoại kế tiếp (để tham khảo ngữ cảnh):"`.
  - Calls `build_translation_prompt(...)` with the combined `story_context` and overwrites `prompt_data["prompt"]`.

#### `async process_entry(entry, translate_pairs, engine, ..., failed_entries=None, file_name=None, entry_index=None) -> dict[str, Any]`
- **3-Tier Context-Safe Cache + LLM Fallback**:
  - Validates `"Name"` and `"Text"` exist (returns `entry` unchanged with warning if missing).
  - **Tier 0 (Short-circuit)**: Empty `original_text` increments `run_stats["empty"]`; `original_text in SPECIAL_CHARS` increments `run_stats["special_chars"]` and returns verbatim.
  - **Tier 1 (Glossary exact match)**: Looks up `glossary_text.get(original_text)`; increments `run_stats["from_glossary"]`.
  - **Tier 2 (Context-safe in-run cache)**:
    - Detects `has_story_context = isinstance(prompt_data, dict) and bool(prompt_data.get("story_context_header"))`.
    - Story-contextual entries look up `contextual_pairs[f"{name}::{original_text}"]` — **never** bare `original_text` — preventing cross-speaker pronoun collisions on identical Chinese phrases.
    - Non-contextual entries look up `translate_pairs[original_text]`.
    - Hits increment `run_stats["from_pairs"]`.
  - **Tier 3 (Old translation cache)**: Looks up `translation_cache.get(original_text)`; increments `run_stats["from_cache"]`.
  - **Tier 4 (LLM call)**: Selects `resolved_task = task_name or resolve_entry_task_name(engine, mode, entry, prompt_data)` — explicit `task_name` wins; otherwise `story` entries use `<mode>_story`, `ui` entries use `<mode>_ui`, and missing category tasks fall back to `mode` (debug logs record inferred routing). Normalizes `engine_prompt_data` (ensuring marker-space `original_text` via `preprocess_text()` and default `glossary_matches=[]` when missing; passes string prompt_data through unchanged) and calls `await engine.translate_text(text=original_text, task_name=resolved_task, ...)`.
    - Reads `result.validation_warnings`, `result.validation_retries`, and `result.validation_outcome`; increments `run_stats["validation_retries"]` and, on failed hard validation (`succeeded=False`, `validation_outcome="hard_failed"`), `run_stats["validation_failures"]`.
    - **Cache integrity invariant**: If `not result.succeeded`, increments `run_stats["failed"]`, logs warning plus any failed-entry validation warnings, and returns `{"Name": name, "Text": result.text}` **without writing to `contextual_pairs` or `translate_pairs`**. When `failed_entries` is supplied, appends a structured failure record (`File`, `Name`, `Original`, `Mode`, `Task`, `Route` from `route_used` or `last_route` fallback, `Error`, `ValidationOutcome`, `ValidationRetries`, `ValidationWarnings`, plus `Index` when `entry_index` is not `None`).
    - If `result.succeeded` with validation warnings (`validation_warnings` non-empty or `validation_outcome=="soft_accepted"`), increments `run_stats["validation_warnings"]` and logs accepted warnings.
    - Caches raw unescaped `result.text` in `contextual_pairs` (when contextual) or `translate_pairs` (when non-contextual) and logs `logger.translation_detail(...)`.

#### `async process_json_file(file_path, file_content, translated_file_content, all_data_dict, translation_pairs, engine, ..., failed_entries=None, checkpoint=None)`
- **Algorithm**:
  1. Validates `translated_dir` is provided in `improve` mode.
  2. Parses JSON and extracts `(entries_list, is_array_format)` via `parse_json_entries(data)`.
  3. **Fast completed-file resume**: When `checkpoint` is supplied, ensures file state, seeds shared `translation_pairs` from `Cache.Shared`, looks up every entry by `(index, Name, stripped Original)`, and — if all entries have completed records — rebuilds `final_translations`, writes the per-file JSON atomically, appends details via `_process_and_store_results()`, increments `run_stats["resumed"]`, flushes the completed file, and returns **without** prompt preparation or LLM calls.
  4. Otherwise runs `await prepare_prompt_data(...)`, pairs entries with prompts via `_create_translation_tasks()`, initializes per-file `contextual_pairs` from checkpoint when present, and creates `failure_sink` (`failed_entries` or a local list).
  5. Indexes `orig_by_key` and `speaker_by_key`; partitions entries into `script_groups` (when `flowchart` is active and entry has `script_id` or `story_context_header`) vs `unmapped_items`.
  6. `run_single_entry`: checks checkpoint completed record first for entries with both `Name` and `Text`; a hit updates progress, increments `run_stats["resumed"]`, stores the cached result, and returns with no LLM call. Otherwise acquires the per-file semaphore, snapshots contextual/shared cache membership, calls `process_entry(...)` (omitting explicit `task_name`, so category-aware routing selects `<mode>_story`/`<mode>_ui` with fallback to `mode`) with `failed_entries=failure_sink`, `file_name`, and original `idx`, and — when the entry succeeded (no failure record) and has identity fields — records completion in the checkpoint, caching the translation in `Cache.Shared` or `Cache.Contextual` only if it was newly added to the corresponding in-run cache.
  7. `run_script_group` executes mapped entries sequentially in flowchart order, calls `_inject_dialogue_window()` before each entry (resumed entries therefore repopulate `translated_by_key` for following lines), and stores successful `result_text` in `translated_by_key` only when `_entry_has_failure_record(failure_sink, file_name, idx)` is false.
  8. When `[batching].enabled = true`, batch-eligible unmapped entries (see Batch Eligibility & Execution Helpers) are grouped by resolved task name in source order and chunked by `batch_size`; chunks of at least 2 run via `run_batch_chunk()` (one `translate_batch()` call, per-item validation/cache/checkpoint/log updates), with any batch failure falling back to individual `run_single_entry()` calls for every item in that chunk. Story entries, long/cached/glossary/resumed entries, and singleton chunks stay on the single-entry path.
  9. Runs script groups, single unmapped entries, and batch chunks concurrently via `asyncio.gather()`; reassembles `final_translations` in exact source index order; writes `<json_output_dir>/<file_name>` atomically with `ensure_ascii=False, indent=2` preserving `entries.Array` vs direct `entries`; appends valid details via `_process_and_store_results()`.
  10. Marks the file completed in the checkpoint with `all_succeeded` false when any failure record belongs to that file; failed files stay `Completed=false`, retain successful entry records/caches, and set `checkpoint.has_errors=True` so the checkpoint is retained. Exceptions also set `checkpoint.has_errors=True` and are logged.

#### Incremental Checkpoint & Resume (Stage 6 / M3.2)

- **`CHECKPOINT_FILENAME = "checkpoint.json"`**, **`CHECKPOINT_VERSION = 1`**: Default filename under `<output_dir>/state/` and schema version.
- **Checkpoint schema (`load_checkpoint_state(path, *, mode) -> dict[str, Any]`)**: Validates UTF-8 JSON object with `Version == 1`, matching `Mode`, `Files` mapping file names to `{"Completed": bool, "Entries": {index: {"Name", "Original", "Translated", "Contextual"}}}`, and `Cache` (`Shared`: `{original: translated}`, `Contextual`: `{file: {Name::Original: translated}}`). Index keys must be canonical non-negative integer strings; missing `Cache` defaults to empty maps; invalid structure/version/mode raises `ValueError`.
- **`class CheckpointManager(path, *, mode, resume=False, flush_interval=10)`**:
  - On `resume=True`, loads/validates the checkpoint; `FileNotFoundError` or corrupt/version/mode mismatch logs a warning and starts from fresh state. On `resume=False`, logs (but does not load) an existing file, and the initial forced flush in `main_async` overwrites it.
  - Tracks `completed_entry_count`, `completed_file_count`, `has_errors`, and `flush_interval` (`max(int(interval), 1)`).
  - `ensure_file(file_name)`, `seed_shared_cache(translation_pairs)` (uses `setdefault` to seed resumed shared cache), and `contextual_cache_for_file(file_name)` (returns a per-file copy of `Cache.Contextual`).
  - `get_completed_entry(file_name, index, entry_name, original_text)` requires exact index + `Name` + stripped `Original` identity match and returns a copy; changed/reordered entries are reprocessed.
  - `async record_entry_completion(...)` records only successful entries (`Name`, `Original`, `Translated`, `Contextual`), adds only newly cached raw translations to `Cache.Shared` or per-file `Cache.Contextual["{Name}::{Original}"]` with `setdefault`, and flushes when updates reach `flush_interval`.
  - `async mark_file_completed(file_name, *, all_succeeded=True)` sets `Completed=bool(all_succeeded)`, sets `has_errors=True` when any failure exists, and force-flushes atomically.
  - `async flush(*, force=False)` snapshots a deep copy under an `asyncio.Lock` and writes through `async_atomic_write_json(..., indent=2)` after ensuring parent dirs; write failures log a warning and restore the pending update count. `async clear()` unlinks the checkpoint and resets state; unlink errors are logged. `record_error()` sets `has_errors=True`.

#### Failed-Entries Report & Targeted Retry (Stage 5 / M3.1)

- **`FAILED_ENTRIES_FILENAME = "failed_entries.json"`**: Standard report filename under `<output_dir>/`.
- **`load_failed_entries_report(path) -> list[dict[str, Any]]`**: Reads UTF-8 JSON from either a top-level list, an object with `Entries`, `entries`, or `FailedEntries`, or the full report schema; validates every record is an object containing non-empty `File` and `Name` plus an `Original` field (raising `ValueError` otherwise), coerces those three fields to strings, and drops non-integer `Index` values.
- **`async write_failed_entries_report(path, failed_entries, mode) -> bool`**: When `failed_entries` is empty, unlinks any stale report file and returns `False`. Otherwise writes `{"Mode": mode, "FailedCount": len(failed_entries), "Entries": [...]}` atomically via `async_atomic_write_json(path, report, indent=2)` (creating parent dirs) and returns `True`.
- **`async retry_failed_entries(failed_records, input_dir, json_output_dir, engine, ..., mode="translate", raw_dir=None, glossary_text=None, translation_cache=None, all_data_dict=None, run_stats=None, max_concurrent=5, override_provider=None, override_tier=None, override_model=None, flowchart=None, relationship_matrix=None, dialogue_window=4) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]`**:
  1. Groups records by source `File` in first-seen order while preserving per-file concurrency via `asyncio.Semaphore(max(max_concurrent, 1))`; records missing `File` stay failed with an explicit error.
  2. Per file (`_retry_file_entries`), reads the source JSON from `input_dir/<File>` and existing output JSON from `json_output_dir/<File>` (if present), validates output schema compatibility, and prepares prompt data with the same glossary/flowchart/relationship/dialogue parameters as normal runs. Missing/unreadable source or mismatched layout leaves all of that file's records failed with updated errors and never overwrites output.
  3. Matches each record to a source entry via `_match_failed_record()`: when `Index` is an in-range integer and matches `Name` + stripped `Original`, uses it; otherwise scans for the first unclaimed entry with matching `Name` + stripped `Original` (falling back to the first match when all are claimed). Unmatched records stay failed with an explanatory error.
  4. Reprocesses **only** matched entries through `process_entry()` (omitting explicit `task_name` so category-aware routing applies per entry) with fresh local shared/contextual caches (failure-safe: failed retries are never cached), preserving flowchart script ordering and live dialogue windows for mapped story entries. When batching is enabled, batch-eligible unmapped retry entries are grouped by resolved task and chunked (`run_retry_batch_chunk()`), falling back to individual `run_retry_entry()` calls for the whole chunk on any batch failure. On recovery, updates the output entry in place (preserving original order/other keys), upserts a `translation_details` record matched by `Name` + stripped `Original` (`Raw` from existing raw JSON in `improve` mode), and returns non-contextual `(original, translated)` pairs. Per-file output JSON is written atomically only if at least one entry recovered; successful output entries and details remain untouched.
  5. Collects failed retries from `process_entry()` (with refreshed route/error/validation metadata) plus helper `_record_still_failed()` records for setup/matching/prompt failures (`Route=""`, `Error` message, `ValidationOutcome="not_run"`, zero retries/warnings).

---

### 4. `src/prompt_preparer.py`

Constructs per-file prompt payloads with preprocessed text, glossary matches, raw translations, and StoryFlowchart / RelationshipMatrix headers.

#### `_format_character_label(char_id, flowchart, custom_name=None, include_title=False) -> str`
- Returns `"Dẫn truyện"` (or `custom_name`) for empty/`"narrative"` IDs.
- Resolves `vi_name`, `zh_name`, and `zh_title` from `flowchart.characters`:
  - With `custom_name`: `"{vi_name} [{custom_name}]"` (or `custom_name` if `vi_name` is missing/identical).
  - Else if `vi_name` differs from `zh_name`: `"{vi_name} ({zh_name})"`.
  - Appends `" [{zh_title}]"` when `include_title=True` and `zh_title` is non-empty.

#### `_format_pronoun_rule(speaker_label, listener_label, rule) -> str | None`
- Formats a `PronounRule` into `- {speaker_label} -> {listener_label}: tự xưng '...', gọi '...', ngôi 3: '...', giọng điệu: ..., giai đoạn: ...` (omitting empty fields; returns `None` if all fields are empty).

#### `_build_story_context(name, flowchart, relationship_matrix, dialogue_window) -> dict[str, Any]`
- Calls `flowchart.get_line_context(name, window=dialogue_window, lookahead=1)`.
- Builds `story_context_header` lines:
  - Scene metadata: `Cảnh: <script_id> (<title_zh>) | Nhánh: <branch_path> | Kết cục: <ending_ids>`.
  - Speaker metadata: `Người nói: <speaker_display> [<line_type>, biểu cảm: <mood>]`.
  - Stage participants: `Nhân vật trên sân khấu: <listener_labels>`.
  - Pronoun rules (`Quy tắc xưng hô:`): when `relationship_matrix` is present and `speaker_id != "narrative"`, calls `relationship_matrix.resolve_pair(speaker_id, listener_id, script_id=script_id, branch_path=branch_path)` for each non-narrative listener != speaker.
- Returns `prev_keys`, `next_keys`, `prev_speakers`, `next_speakers`, `speaker_label`, `script_id`, and `story_context_header`.

#### `async prepare_prompt_data(original_file_path, original_data, translated_file_content=None, original_to_translated=None, flowchart=None, relationship_matrix=None, dialogue_window=4)`
- Parses `original_data` and optional `translated_file_content` via `parse_json_entries()`.
- Indexes raw translations by `key`/`Name` (`raw_by_name`).
- For each entry: applies `preprocess_text()` to original text and raw translation, finds substring glossary matches via `find_original_matches()`, builds `_build_story_context()`, and generates the base prompt via `build_translation_prompt()`.
- Returns `(prompt_data, translated_file_entries)`.

---

### 5. `src/glossary.py`

Handles glossary/old-cache loading, structured candidate extraction, and the 3-way wave-ordered pre-flight glossary auto-sync.

#### Glossary & Cache Loaders
- **`_resolve_glossary_files(glossary_file_path, glossary_dir)`**: Returns `[Path(glossary_file_path)]` (raising `FileNotFoundError` if missing) or all sorted `*.json` files in `glossary_dir` (warning and returning `[]` if absent).
- **`_parse_glossary_content(content, suffix, name_to_translated, original_to_translated)`**:
  - `.json` list: maps `Name -> Translated` and `Original -> Translated`.
  - `.json` dict: maps `key -> value` into **both** `name_to_translated` and `original_to_translated`.
  - `.txt`: splits each line on first `=`, populating **both** `original_to_translated` and `name_to_translated`.
- **`load_glossary()` / `load_glossary_async()`**: Sync and `aiofiles` async wrappers returning `(name_to_translated, original_to_translated)`.
- **`_extract_old_pairs(original_data, translated_data)`**, **`load_old_translations()` / `load_old_translations_async()`**: Pairs same-named JSON files across `input_dir` and `translated_dir`, aligning entries by `key`/`Name` to return `{original_text: translated_text}`.
- **`get_translated_by_name(name, name_to_translated)`**: Direct lookup by entry `Name`.
- **`_GlossaryAutomatonEntry` / `_build_glossary_automaton(entries)` / `_get_glossary_automaton(original_to_translated)`**: Cache up to 8 Aho-Corasick automata (`pyahocorasick`, imported as `ahocorasick`) keyed by glossary dictionary identity and bound to a full `(key, value)` item snapshot. Repeated calls reuse the automaton; any in-place value/key mutation, insertion, deletion, or reordering rebuilds it automatically. Empty keys are skipped and no automaton is built at import time.
- **`find_original_matches(text, original_to_translated) -> list[tuple[str, str]]`**: Aho-Corasick single-pass substring search returning every `(orig, trans)` pair whose non-empty `orig` appears in `text`, deduplicated across repeated occurrences and sorted longest `orig` first with stable glossary insertion-order ties (exact parity with the prior linear scan, including nested substrings and duplicate translations).

#### Structured Candidate Extraction
- **`_CANDIDATE_PREFIX_RULES`**: 23 key prefixes mapped to 4 categories:
  - `characters`: `Character/`, `CharacterTitle/`, `CombatCharacter/Name/`, `CombatCharacter/Title/`, `PlayerInfo/Lover/`, `PlayerInfo/Title/`, `EnemyTeam/`.
  - `martial_arts`: `Book/Name/`, `CombatSkill/Name/`, `BattleSkill/Name/`, `BattleSkill/Brother1/`, `PlayerTalent/Name/`.
  - `locations`: `Position/Name/`, `Position/title/`, `MapPosition/Name/`, `Facility/Name/`, `Facility/Title/`.
  - `items_lore`: `Equip/Name/`, `Misc/Name/`, `_Misc/Name/`, `Special/Name/`, `Library/Title/`, `Flag/Name/`.
- **`_should_skip_candidate(text) -> bool`**: Filters out empty text, `SPECIAL_CHARS`, `ANONYMOUS_CHARACTER_NAMES`, strings containing `{title}` or `{{title}}`, and strings with no Unicode letter (`unicodedata.category(ch).startswith("L")`) after stripping `{...}` placeholders.
- **`_build_character_context()` & `_build_candidate_context()`**: Attaches paired game context:
  - Characters: companion title/name, `CharacterIntro0..4`, and flowchart `zh_title`, `gender`, `aliases`, `traits`.
  - Positions: companion `Position/title` or `Position/Name` + `Position/desc` (with case-insensitive fallback).
  - Facilities: deduplicated `Facility/Effect/<id>` (and `<base_id>` before `_`), filtering out header-only `"【效果】"`.
  - Skills/Items/Books/etc.: paired `*/Desc/<id>` (with `BattleSkill/Brother1/` falling back to `BattleSkill/Desc/brother1`).
- **`extract_game_glossary_candidates(input_dir, flowchart=None) -> list[dict[str, str]]`**: Scans all `ChineseSimplified` JSONs in `input_dir`, emits deduplicated `{"Name", "Original", "Category", "Context"}` candidates, and backfills any unemitted non-anonymous characters/titles from `flowchart.characters`.

#### Pre-Flight Auto-Check & Wave-Ordered Sync
- **`build_glossary_term_prompt(original_text, category, context="", glossary_matches=None)`**: Builds a domain-specific wuxia Vietnamese glossary prompt including category guidance, paired context, and standardized component sub-terms.
- **`_resolve_sync_target_paths(glossary_file_path, glossary_dir)`**: Maps `.txt` -> `(stem.json, given.txt, given.txt)`, `.json` -> `(given.json, stem.txt, None)`, or default -> `(glossary_dir/glossary.json, glossary_dir/glossary.txt, None)`.
- **`_load_existing_glossary_entries(...)`**: Loads target JSON (migrating legacy dict or `entries` wrapper formats and flagging `format_migrated=True`), falls back to `.txt` seed when target JSON is missing, and merges auxiliary `*.json` files when using the default `glossary_dir`.
- **`_match_curated_character(name, curr_orig, curated_base_zh)`**: Resolves curated Vietnamese names for `Character/<cid>` and `CombatCharacter/Name/<cid>` while guarding against `ANONYMOUS_CHARACTER_NAMES`, `"narrative"`, and variant IDs (`<base_id>_...`) whose Chinese name differs from the base character's canonical `zh_name`.
- **`_translate_glossary_wave(...)`**: Deduplicates pending candidates by `Original`, reuses any translation produced earlier in the sync, groups remaining terms by `Original`, injects sub-term `find_original_matches()` (excluding self-match) into `build_glossary_term_prompt()`, and runs `engine.translate_text()` concurrently under a semaphore. Failed or empty results (`succeeded=False`) increment `stats["failed"]` and are never written to the glossary.
- **`async autocheck_and_sync_glossary(...) -> tuple[dict[str, str], dict[str, str], dict[str, int]]`**:
  1. **Outdated check**: Invalidates any existing `Name` whose `Original` Chinese text changed (`outdated_names`).
  2. **In-sync & deterministic reuse**: Counts unchanged entries (`in_sync`), reuses active translations by `Original` (`reused`), and matches `CURATED_CHARACTERS` (`reused`).
  3. **Wave-ordered LLM translation**: Translates **Wave 1 (`characters`)** completely before **Wave 2 (non-characters)** so compound martial arts, locations, and items automatically receive newly standardized character names as sub-term hints.
  4. **Persistence**: Writes UTF-8 JSON list (`ensure_ascii=False`) and deduplicated escaped TXT (`\r`/`\n` -> `\\r`/`\\n`) whenever modified or missing.
  5. **Character sync**: Calls `sync_characters_from_glossary()` and `sync_matrix_characters()`, rewriting `story_flowchart.json` and `relationship_matrix.json` on disk when `vi_name` updates occur.

---

### 6. `src/unity_assets.py`

Pure-Python reader, extractor, repacker, and patch manager for Unity `2020.3.49f1` (`SerializedFile` format `v22`) assets.

#### Constants & Data Models
- **`LEAN_CSV_SIG`**: 28-byte binary signature matching LeanLocalization's `LeanLanguageCSV` separator fields (`" = "`, `"\\n"`, `" // "`, empty string, each length-prefixed and 4-byte aligned).
- **`SerializedType(class_id, is_stripped, script_type_index)`**, **`ObjectInfo(path_id, byte_start, byte_size, type_id)`**, **`SerializedFile`** (with `get_object_bytes(obj)`), **`LeanLanguageCSVData(language, prefix_bytes, entries)`**.

#### Binary Alignment & SerializedFile Parsing
- **`_align4(value)`** (`(value + 3) & ~3`) and **`_pack_aligned_string(text)`** (little-endian `uint32` UTF-8 byte length + UTF-8 bytes + `0..3` NUL padding bytes).
- **`parse_serialized_file(source) -> SerializedFile`**:
  - Validates minimum 48-byte header, big-endian `version == 22`, and `endian == 0` (little-endian body).
  - Unpacks big-endian `meta_size`, `file_size`, `data_offset`, `unknown` at offset `20` (`>IQQQ`) and verifies bounds.
  - Reads NUL-terminated `unity_version` starting at offset `48`, followed by little-endian `platform`, `has_type_tree` (must be `0`), and `type_count` (`<iBi`).
  - Parses each `SerializedType` (`<iBh`), skipping 16-byte script hash when `class_id == 114 or class_id < 0` plus 16-byte type hash.
  - Reads `obj_count`, aligns to a 4-byte boundary (`table_pos = _align4(p)`), validates `table_pos + obj_count * 24 <= data_offset`, and unpacks each 24-byte `ObjectInfo` (`<qQII`) with full range verification.

#### `LeanLanguageCSV` Parsing & Serialization
- **`_extract_preceding_language(obj_bytes, sig_idx) -> str`**: Scans backward in 4-byte word steps (up to 64 words) from `sig_idx` for a valid `<I` length `1..128` whose `pos + 4 + _align4(slen) == sig_idx`, with all-zero padding bytes and printable UTF-8 content.
- **`parse_lean_language_csv(obj_bytes) -> LeanLanguageCSVData | None`**: Returns `None` if `LEAN_CSV_SIG` is absent; extracts `language`, reads `<I` `entry_count` and `(name, text)` 4-byte-aligned UTF-8 pairs, and asserts exact byte consumption (`p == len(obj_bytes)`). Preserves `prefix_bytes = obj_bytes[:sig_end]`.
- **`serialize_lean_language_csv(prefix_bytes, entries) -> bytes`**: Emits `prefix_bytes` + `<I` entry count + `_pack_aligned_string(name) + _pack_aligned_string(text)` for each entry.

#### Extraction, Repacking & Patch Management
- **`_iter_level_asset_names(mortal_data_dir)` & `_resolve_clean_asset_path(mortal_data_dir, asset_name)`**: Lists logical `level*` asset names (skipping `.resS`, `.resource`, `.meta`, `.txt`, `.json`) and always prefers `<asset>.bak` over `<asset>` when reading source assets for patching.
- **`extract_lean_local_jsons(mortal_data_dir, output_dir, language="ChineseSimplified") -> list[Path]`**: Scans `level*` files, extracts matching `LeanLanguageCSV` objects, names output files `<asset>_<path_id:05d>_<sanitized_category>.json`, and embeds `"Language"`, `"AssetFile"`, `"PathId"`, and `"entries": {"Array": [...]}`.
- **`_match_translated_jsons(mortal_dir, json_dir)`**: 3-tier target resolution:
  1. Exact `"AssetFile"` + integer `"PathId"` JSON metadata.
  2. Filename regex `^(level\d+|sharedassets\d+\.assets|resources\.assets)_0*(\d+)`.
  3. Fallback index matching `(entry_count, first_entry_name)` + language across clean `level*` assets.
- **`_rebuild_serialized_file(sf, updates_by_path_id) -> tuple[bytes, int, int]`**:
  - Copies header/metadata up to `sf.data_offset`; packs every object into `data_buf` with **8-byte alignment** between objects (`i > 0`).
  - For patched objects: replaces entries directly when names/order match exactly, or merges via `dict(incoming)` preserving original order/untranslated entries otherwise.
  - Updates each 24-byte `ObjectInfo` entry (`new_byte_start`, `len(new_obj_bytes)`) in `table_pos` and rewrites `new_file_size` in the big-endian header at offset `20`.
  - **Mandatory verification**: Immediately calls `parse_serialized_file(rebuilt)` and verifies `file_size`, object count, and every patched `LeanLanguageCSV` entry list before returning.
- **`_render_patch_scripts(asset_names)`**: Generates `install_patch.sh`, `uninstall_patch.sh`, `install_patch.bat`, `uninstall_patch.bat`, and `README_PATCH.txt`.
- **`build_patched_assets(mortal_data_dir, translated_json_dir, output_patch_dir, create_zip=False, zip_path=None)`**: Rebuilds patched assets into `<output_patch_dir>/Mortal_Data/`, writes installer scripts (`chmod 0o755` for `.sh`), and optionally creates a `ZIP_DEFLATED` archive (`lom_vietnamese_patch.zip`). Never modifies `mortal_data_dir`.
- **`install_patch(mortal_data_dir, translated_json_dir=None, patch_dir=None, backup=True)`**: Installs from an existing `patch_dir` or builds into a `tempfile.TemporaryDirectory` first, then copies assets via `_copy_patched_assets_into_game()` creating `<asset>.bak` only if missing (never overwriting an existing clean backup).
- **`restore_backup(mortal_data_dir)`**: Restores all `*.bak` files back to their original names via `shutil.copy2` and deletes the `.bak` files.

---

### 7. `src/story_flowchart.py`

Parses *Legend of Mortal*'s embedded Lua story scripts, builds the character catalog, and provides O(1) sliding-window dialogue context lookup.

#### Constants & Data Models
- **`ANONYMOUS_CHARACTER_NAMES`**: `{"？？？", "???", "蒙面人", "少女", "玄衣少年", "斗笠人", "商人", ""}`.
- **`CURATED_CHARACTERS`**: Curated Vietnamese names (`vi_name`), genders, and character trait summaries for 39 core characters (including `player`, `master`, `brother1..4`, `sister`/`sister1`, `girl1..9`, key `special*` NPCs, and `narrative`).
- **`normalize_story_key(key)`**: Ensures non-empty keys start with `"Story/"`.
- **Pydantic Models**: `CharacterInfo`, `RelationshipDelta`, `DialogueLineNode` (validates/normalizes `key`), `ScriptNode`, `LineContext`, and `StoryFlowchart`.

#### `StoryFlowchart` Indexing & Lookup
- **`rebuild_index()` / `_lookup(key)`**: Maintains private `_index_by_key: dict[str, tuple[str, int]]` (automatically rebuilt if `len(self.scripts)` changes) for O(1) lookup by normalized key.
- **`get_line_context(key, window=4, lookahead=1) -> LineContext | None`**:
  - Walks backward along `prev_key` up to `window` steps (reversing into chronological order) and forward along `next_key` up to `lookahead` steps.
  - **Cycle safety**: Tracks `visited` / `visited_next` sets and verifies each neighbor stays within the same `script_id` so loops or corrupted links cannot cause infinite traversal.
- **`to_json_file()` / `from_json_file()`**: UTF-8 JSON persistence (`ensure_ascii=False`).

#### `parse_lua_story_script(script_id: str, lua_text: str) -> ScriptNode`
- **State machine**: Tracks `on_stage`, `char_moods`, `custom_names`, `current_dialog_type`, `current_speaker`, `branch_path`, `last_key_in_branch`, `var_sources`, `choose_tables`, `option_tables`, `block_stack`, and `pending_tails`.
- **Comment handling**: Captures `--index:O_...` option markers *before* stripping Lua inline comments outside single/double quotes via `_strip_lua_inline_comment()`.
- **Branch snapshots (`_BranchSnapshot` & `_IfFrame`)**:
  - Single-line `if ... then ... end` statements do not push a frame.
  - Multi-line `if` pushes an `_IfFrame(kind="if", snapshot=make_snapshot())` and appends a derived branch segment (`_derive_branch_segment`) to `branch_path`.
  - `elseif` / `else` record the outgoing branch tail `(set(on_stage), last_key_in_branch, current_branch_terminal)`, restore `frame.snapshot`, and switch `branch_path`.
  - `for` / `while` / `function` push `kind="other"` frames so their matching `end` does not prematurely close an enclosing `if`.
  - `end` pops the frame; for `if` frames, restores parent `branch_path`, unions `on_stage` across non-terminal branches (branches without `SetNextScript` / `endgamepanel.Open`), and records non-terminal branch tail keys into `pending_tails` so the first line after `end` links all converging branches' `next_key`.
- **Command & dialogue extraction**: Parses `stage.show`/`hide`, `LoadCharacterPortrait`/`GetPortrait`, `characters.SetName`, `setsaydialog`, `setcharacter`, `statmodifymanager.Character`/`AddFlag`, `luamanager.SetNextScript`, `endgamepanel.Open`, and `say(luamanager.GetStoryText(...))`. Infers `line_type` via `_infer_line_type()` (`T_` -> thought, `N_` -> narrative, `O_` -> option, `D_` -> dialogue, else current `setsaydialog` type).

#### Unity Asset Extraction & Character Sync
- **`_scan_unity_v22_objects(asset_path)`**, **`_read_aligned_utf8(buf, offset)`**, **`_extract_lean_csv_chinese_simplified(level_path)`**: Self-contained Unity v22 reader used to scan `resources.assets` (`class_id == 49` TextAssets), `level0` (`ChineseSimplified` `LeanLanguageCSV`), and `globalgamemanagers.assets`.
- **`_extract_checkpoint_titles(ggm_assets_path)`**: Reads `class_id == 114` checkpoint MonoBehaviours (`44..1024` bytes) starting at offset `28` to map entry script IDs and checkpoint prefixes (`_CHECKPOINT_ID_RE`) to Chinese scene titles.
- **`_build_characters_catalog(level0_strings, fungus_raw)`**: Combines `Character/*`, `CharacterTitle/*`, `CombatCharacter/*`, `CharacterIntro0/*`, and relaxed-JSON-parsed `fungus_character_name` (stripping trailing commas, mirroring `sister` aliases to `sister1`), seeds `CURATED_CHARACTERS`, resolves base IDs (`_resolve_curated_base`), and infers missing genders (`_infer_gender_from_info`).
- **`extract_story_flowchart_from_mortal_data(mortal_data_dir) -> StoryFlowchart`**: Scans `resources.assets` for scripts matching `_STORY_SCRIPT_MARKERS`, preferring localized versions containing `luamanager.GetStoryText` when duplicate TextAsset names exist; parses every script and attaches checkpoint titles.
- **`resolve_character_vi_name()` & `sync_characters_from_glossary()`**: Looks up `Character/<cid>`, `CombatCharacter/Name/<cid>`, and non-anonymous `zh_name` in glossary maps and updates `cinfo.vi_name` across `flowchart.characters`, returning the updated count.

---

### 8. `src/relationship_matrix.py`

Resolves Vietnamese wuxia pronoun rules (*xưng hô*) per directed character pair and story stage.

#### Data Models & Constants
- **`PronounRule`**: `stage_id`, `self_pronoun`, `target_pronoun`, `third_person`, `tone`, `notes`.
- **`PairRelationship`**: `speaker_id`, `listener_id`, `interaction_count`, `scripts_with_deltas`, `default`, `stages`, `script_stage_map`.
- **`DEFAULT_ARCHETYPES`**: 7 reusable archetypes (`default`, `disciple`, `master`, `friend`, `lover`, `enemy`, `betrayed`).
- **`_curated_pair_specs()`**: Hand-crafted multi-stage wuxia pronoun definitions for key directed pairs (protagonist `player` <-> `master`, `brother1..4`, `sister`/`sister1`, `girl1..9`, `special3`, `special999`, `special102`, `special103`, plus key Đường Môn and Diệp family inter-character pairs).

#### `RelationshipMatrix.resolve_pair(speaker_id, listener_id, script_id=None, branch_path=None) -> PronounRule | None`
- **Pair lookup with base-ID fallback**:
  1. Exact `f"{speaker_id}->{listener_id}"`.
  2. Splits variant suffixes on first `_` (`base_speaker`, `base_listener`) and checks `base_speaker->listener_id`, `speaker_id->base_listener`, then `base_speaker->base_listener`.
- **Stage resolution priority**:
  1. `pair.script_stage_map.get(f"{script_id}#{branch_path}")` (when `branch_path != "main"`).
  2. `pair.script_stage_map.get(script_id)`.
  3. Case-insensitive substring match of any key in `pair.stages` inside `branch_path`.
  4. Resolves matched `stage_id` against `pair.stages`, then `self.archetypes`, falling back to `pair.default`.

#### `_default_rule_for_pair(speaker_id, listener_id, characters) -> PronounRule`
- Heuristic fallback for uncurated pairs: checks `master` / `"掌门"` in `zh_title`, `trainee*` <-> Đường Môn seniors, listener/speaker gender, and finally neutral wuxia (`tại hạ / ta` -> `các hạ / ngươi`).

#### `build_matrix_from_flowchart(flowchart, glossary_name_map=None) -> RelationshipMatrix`
- Summarizes all characters (optionally overriding `vi_name` from `glossary_name_map`).
- Counts directed `(speaker, listener)` interactions across all non-narrative dialogue lines and records `scripts_with_deltas` where either character has a `RelationshipDelta`.
- Merges observed pairs with `_curated_pair_specs()`, sorts descending by `interaction_count` then `(speaker_id, listener_id)`, and populates `RelationshipMatrix`.

#### `sync_matrix_characters(matrix, flowchart, name_to_translated, original_to_translated) -> int`
- Updates `matrix.characters[cid]["vi_name"]` from glossary maps (falling back to non-anonymous `flowchart.characters[cid].vi_name`), adds any missing characters from `flowchart`, and also refreshes matrix-only characters not present in `flowchart`. Returns total changed entries.

---

### 9. `src/utils.py`

Shared text normalization, schema parsing, special-token definitions, atomic write helpers, and LLM prompt assembly.

- **`atomic_write_text(path, content) -> Path`**: Atomically writes UTF-8 text (exact newlines, no platform translation) via a unique dot-prefixed sibling `.tmp` file, `flush()` + `os.fsync()`, preserved existing permissions, and `os.replace()`. Creates parent directories; on any failure removes the temp file and leaves the previous target untouched.
- **`atomic_write_json(path, data, *, indent=2) -> Path`**: Serializes with `json.dumps(..., ensure_ascii=False, indent=indent)` before creating any temp file (so serialization errors never touch the target), then delegates to `atomic_write_text()`.
- **`async_atomic_write_text(path, content)` / `async_atomic_write_json(path, data, *, indent=2)`**: Async wrappers delegating to the sync helpers via `asyncio.to_thread()` for use in producer-consumer pipelines and async glossary sync.
- **`preprocess_text(text: str) -> str`**: Strips outer whitespace and replaces `\r` -> `[|]` and `\n` -> `[||]` so in-game line breaks survive LLM generation intact.
- **`postprocess_text(text: str, for_json: bool = True) -> str`**:
  - Strips whitespace, restores `[|]` -> `\r` and `[||]` -> `\n`, removes stray markdown `**`, collapses `\n\n` -> `\n` and `\\n\\n` -> `\\n`, and strips leading `"Đây là bản dịch:\n"`.
  - When `for_json=True`: converts literal `\\r`/`\\n` to real `\r`/`\n` characters.
  - When `for_json=False`: escapes real `\r`/`\n` to literal `\\r`/`\\n` for single-line `.txt` pair files.
- **`parse_json_entries(data: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]`**: Supports both `{"entries": {"Array": [...]}}` (`is_array_format=True`) and `{"entries": [...]}` (`is_array_format=False`); returns `([], False)` for missing/invalid structures.
- **`SPECIAL_CHARS`**: `["？？？", "{{title}}", "???", "[{{0}}]", "[{0}]", "[|]", "[||]", "……。", "……！"]` — short-circuited verbatim during translation.
- **`build_translation_prompt(original_text, raw_translation=None, glossary_matches=None, story_context=None) -> str`**:
  - Composes `START_PROMPT` + `STORY_CONTEXT_PROMPT` + `RULES_PROMPT`.
  - When `raw_translation` is present, appends Rule 9: `CONTEXT_AWARE_IMPROVE_RULE_PROMPT` if `story_context` is non-empty, else `IMPROVE_RULE_PROMPT`.
  - Appends optional sections in order: story context & pronoun rules, matched glossary `- orig=trans` list, `"Văn bản cần được dịch:"`, and optional `"Bản dịch thô để tham khảo:"`.
- **`_normalize_glossary_pairs(glossary_matches)` & `_normalize_for_match(text)`**: Normalize tuple/list/dict (`Original`/`Translated` plus aliases) glossary pairs and NFC + casefold + whitespace-collapsed matching text for diagnostics.
- **`format_diagnostic_feedback(val_result, glossary_matches=None, original_text="") -> str`**: Formats hard/soft `ValidationResult` issues into structured Vietnamese corrective blocks (token/tag, output existence, lingering CJK, verbatim, glossary, length ratio, fallback warnings) without secrets; returns `""` for `None`/clean results.
- **`build_corrective_prompt(original_text, failed_translation, val_result=None, diagnostic_messages=None, glossary_matches=None, raw_translation=None, base_prompt=None) -> str`**: Builds an Anchor-and-Patch corrective re-prompt preserving the base prompt, original text, optional raw reference, glossary table, failed candidate, diagnostic feedback, and explicit correction rules; shows `"(Không có phản hồi / nội dung rỗng)"` for empty candidates.

---

### 10. `src/logger.py`

Singleton logging utility (`logger = TranslationLogger()`) designed for zero import-time file I/O and safe console coexistence with `tqdm` progress bars.

- **Custom Level**: `TRANSLATION = 25` (between `INFO=20` and `WARNING=30`).
- **Third-Party Noise Suppression**: Clamps `"LiteLLM"`, `"litellm"`, `"httpx"`, and `"httpcore"` loggers to `logging.WARNING` on initialization.
- **`enable_file_logging(log_dir=None) -> Path`**: Idempotently creates `logs/` (or `log_dir`) and attaches a `DEBUG`-level UTF-8 `FileHandler` named `translation_<YYYYMMDD_HHMMSS>.log`.
- **`mask_api_key(api_key) -> str`**: Returns `"<none>"` if falsy, `"***"` if `len <= 14`, else `f"{api_key[:6]}...{api_key[-4:]}"`.
- **Console Methods (`info`, `translation`, `warning`, `error`, `critical`)**: Log to Python's `logging` handlers AND emit to stdout via `tqdm.write(..., nolock=False)` so progress bars are never corrupted (`debug()` writes only to file handlers).
- **`translation_detail(...)`**: Logs per-entry duration, `Name`, `Original`, optional `Raw Translation` (in `improve` mode), and `Final Output` at `TRANSLATION` level.
- **`run_summary(...)`**: Computes `new_translations = max(0, total_translations - from_cache - from_glossary - from_reuse_translation - empty_lines - special_chars - failed)` and logs the formatted summary table including validation counters (`validation_warnings`, `validation_retries`, `validation_failures`, all defaulting to `0`).

---

### 11. `src/main.py`

CLI entry point (`lom-translate`) managing validation, pre-flight glossary sync, and the async producer-consumer file pipeline.

#### `async file_producer(file_paths, queue, semaphore, progress_bar, mode, translated_dir)`
- **Algorithm**:
  1. In `improve` mode, pre-indexes `translated_dir/*.json` by filename.
  2. For each file (bounded by `semaphore = asyncio.Semaphore(max_concurrent_file_opens)`):
     - **4096-byte fast scan**: Reads first `4096` bytes via `aiofiles`.
     - If regex `"Language"\s*:\s*"ChineseSimplified"` matches -> reads remainder of file.
     - Else if regex `"Language"\s*:\s*"([^"]+)"` matches another language -> skips immediately without reading the rest of the file.
     - **Full-file fallback**: If `"Language"` does not appear in the first 4096 bytes, reads the entire file, parses with `json.loads()`, and verifies `data.get("Language") == "ChineseSimplified"` (skipping invalid JSON or non-matching languages).
  3. In `improve` mode, reads the matching raw file if found (or warns and proceeds original-only).
  4. Enqueues `(original_file_path, original_content, translated_file_path, translated_content)`.

#### `async file_consumer(queue, ...)`
- Loops indefinitely pulling tuples from `queue`, awaiting `process_json_file(...)`, updating the file progress bar, and calling `queue.task_done()` inside `finally`.

#### `build_parser() -> argparse.ArgumentParser`
- Defines all `lom-translate` CLI flags (`-c/--config-file`, `-m/--mode`, `-id/--input-dir`, `-od/--output-dir`, `-rd/--raw-dir`, `-jod`, `-dod`, `-pod`, `-gf/--glossary-file`, `--no-auto-glossary`, `-old/--old-dir`, `-olf/--old-file`, `-ff/--flowchart-file`, `-rf/--relationship-file`, `-dw/--dialogue-window`, `--retry-failed`, `--resume`, `--checkpoint-file`, `--provider`, `--tier`, `--model`).

#### `async main_async(argv=None)` & `main(argv=None)`
- **Precedence & Validation**:
  1. Loads `config = load_config(args.config_file)` and merges CLI flags over `[run]` defaults (`resume = args.resume if provided else run_cfg.resume`; `checkpoint_file = args.checkpoint_file if provided else run_cfg.checkpoint_file`).
  2. Validates `mode`, `--raw-dir` (required in `improve`), mutual exclusion of `--old-dir` and `--old-file`, `dialogue_window >= 0`, explicit flowchart/relationship paths, non-empty `input_dir/*.json`, and route resolution (`improve_glossary` fallback to `translate` in `glossary` mode). In `translate`/`improve` modes, resolves `translate`/`improve` plus optional configured category tasks (`<mode>_story`, `<mode>_ui`) for every `ROUTING_CATEGORIES` key, validating CLI route overrides against each active task before logging. When `--retry-failed` is provided, rejects `glossary` mode (`parser.error`), verifies the report file exists, and validates it with `load_failed_entries_report()` before any logging setup. Explicit `--resume`/`--checkpoint-file` are rejected in `glossary` mode, and explicit `--resume` cannot combine with `--retry-failed`. `--dry-run` is rejected in `glossary` mode and when combined with `--retry-failed`.
  3. Calls `logger.enable_file_logging()` **only after all validation succeeds** and **only when not `--dry-run`** (so `--help`, bad CLI flags, missing/malformed failed reports, and dry-run previews never create `logs/`).
- **Output setup & context loading**:
  - Logs the resolved default mode task routes and, in `translate`/`improve` mode, the selected category task mapping (for example `story -> 'translate_story', ui -> 'translate_ui'`).
  - Skips creating `output_dir/(json, details, pairs)` in `glossary` mode and in `--dry-run` mode.
  - Lazily imports and loads `StoryFlowchart` and `RelationshipMatrix` (explicit CLI flags fail fast via `parser.error`; config paths warn and continue on missing/corrupt files).
- **Dry-run preview branch (`--dry-run`)**:
  - Pre-flight glossary auto-sync is always disabled (`auto_sync_active=False`), so no LLM calls can occur; existing glossary and old-translation caches are loaded read-only via `asyncio.gather()`.
  - Calls `build_dry_run_report()` to scan `ChineseSimplified` input JSONs, prepare prompt data for category/story-context classification, simulate the `process_entry()` cache order, and aggregate cache hits (`glossary`, `pairs`, `old_cache`), skips (`empty`, `special_chars`), entries needing translation by `story`/`ui`, estimated characters/`ceil(chars/4)` tokens, category task mapping, and active route chains per task; `log_dry_run_report()` logs the console-only preview and `main_async` returns before any output/state/report writes.
- **Pre-flight glossary sync**:
  - Active when `mode == "glossary"` or `(not dry_run and not retry_failed_active and run_cfg.auto_sync_glossary and not args.no_auto_glossary)`; skipped entirely when `--retry-failed` or `--dry-run` is active.
  - Runs `autocheck_and_sync_glossary()`, logs sync stats, and returns immediately when `mode == "glossary"`.
- **Targeted retry branch (`--retry-failed`)**:
  - Loads existing `translation_details.json` (`_load_existing_details()`) and `translation_pairs.txt` lines safely, aborting with an error log if either is unreadable/malformed.
  - Calls `retry_failed_entries()` with the active engine, loaded glossary/cache/flowchart/matrix, route overrides, and a fresh validation/failure `run_stats` dict; atomically rewrites `translation_details.json`, updates recovered non-contextual pairs in place via `_apply_recovered_pairs()` (escaped `original=translated`, replacing matching lines or appending new ones while preserving successful lines/order), atomically rewrites `translation_pairs.txt`, and calls `write_failed_entries_report()` on the loaded report path (updating remaining failures or unlinking the report when empty).
  - Logs recovered/still-failed counts and validation stats, then returns without running the producer-consumer pipeline or touching checkpoints.
- **Checkpoint setup**:
  - Resolves `checkpoint_path = checkpoint_file_arg or base_output_dir / "state" / CHECKPOINT_FILENAME`, constructs `CheckpointManager(checkpoint_path, mode=mode, resume=resume_enabled, flush_interval=run_cfg.checkpoint_interval)`, and immediately force-flushes initial/resumed state (overwriting stale state on fresh runs).
  - Initializes `run_stats` (including `"resumed": 0`), loads remaining caches concurrently via `asyncio.gather()`, and passes `checkpoint` through `file_consumer()` -> `process_json_file()` with the shared `failed_entries` list.
- **Pipeline execution & persistence**:
  - Launches `producer_task` and `consumer_task`, awaits `producer_task`, awaits `queue.join()`, then cancels and reaps `consumer_task`.
  - Writes `details/translation_details.json` and `pairs/translation_pairs.txt` (escaped via `postprocess_text(..., for_json=False)`), then calls `write_failed_entries_report(base_output_dir / "failed_entries.json", failed_entries, mode)` (writing only when failures exist, otherwise removing stale reports; write errors log and continue).
  - Logs a warning and retains the checkpoint when `checkpoint.has_errors` is true (file exception or any failed entry); otherwise clears it atomically after clean completion.
  - Logs `logger.run_summary(...)`, written artifact paths, and resumed-entry count when nonzero.
- **Dry-run helpers (`build_dry_run_report()`, `log_dry_run_report()`)**:
  - `build_dry_run_report(input_dir=..., mode=..., glossary_text=..., translation_cache=..., category_tasks=..., routes_by_task=..., flowchart=..., relationship_matrix=..., dialogue_window=...) -> dict[str, Any]`: Reads each sorted `*.json` file (UTF-8), skips non-`ChineseSimplified`/unreadable files, calls `prepare_prompt_data()` per file, and simulates `process_entry()`'s exact cache order (`empty` -> `SPECIAL_CHARS` -> glossary exact match -> `{Name}::{Original}` contextual cache or bare shared pair dedup -> old cache -> LLM needed) to report `files_total`, `files_scanned`, `total_entries`, `entries_by_category`, `to_translate`, `to_translate_by_category`, `estimated_characters`, `estimated_tokens`, `cache_hits` (`glossary`, `pairs`, `old_cache`, `total`), `skipped`, `category_tasks`, and `routes_by_task` route labels. Never calls an LLM or writes files.
  - `log_dry_run_report(report)`: Logs the human-readable dry-run summary lines to the console logger.

---

### 12. `src/validation.py`

Dual-tier game-text validation and auto-healing engine (Stages 1–2 / M1.1–M1.2), wired into `src/translator.py` and `src/file_processor.py`. Imports only the Python standard library, reads no files or environment variables, and creates no logs at import time.

#### Data Models & Constants
- **`ValidationSeverity`**: `StrEnum` with `HARD` / `SOFT`.
- **`ValidationIssue`**: `severity`, `category`, `message`, optional Vietnamese `diagnostic`, and `details` list.
- **`ValidationContext`**: `original_text`, `raw_translation` (`str | None`), pre-healed `healed_text`, and normalized `glossary_matches` (`list[tuple[str, str]]`).
- **`ValidationResult`**: `healed_text`, `is_hard_valid`, `is_soft_valid`, `is_clean`, `issues`, aggregated `missing_tokens`/`extra_tokens`/`corrupted_tags`/`untranslated_cjk`/`missing_glossary`, `has_untranslated_cjk`, `warning_messages`, plus properties `hard_issues`, `soft_issues`, and `diagnostic_feedback` (Vietnamese corrective re-prompt block or `""` when clean).
- **Patterns & thresholds**: `TOKEN_PATTERN` (ordered alternation matching bracketed double-brace `[{{...}}]`, bracketed params/digits, injected breaks `[|]+`, double-brace and single-brace interpolations, and rich-text tags without collapsing outer tokens into inner `{...}` matches), `RICH_TEXT_SCANNER`, `CJK_EXTENDED_PATTERN` (U+4E00–9FFF, Extension A U+3400–4DBF, Compatibility U+F900–FAFF), heal regexes, `REJECTED_PLACEHOLDERS`, `VOID_RICH_TEXT_TAGS` (`sprite`, `quad`), `LENGTH_RATIO_MIN = 0.3`, `LENGTH_RATIO_MAX = 6.0`, `SHORT_PHRASE_MAX_CHARS = 60`, `DEFAULT_HARD_VALIDATORS` (3 validators), `DEFAULT_SOFT_VALIDATORS` (4 validators), and backward-compatible pattern aliases (`TOKEN_INTERPOLATION`, `TOKEN_INJECTED_BREAKS`, `TOKEN_BRACKETED_PARAMS`, `RICH_TEXT_TAGS`, `CJK_CHAR_PATTERN`, `HEAL_TAG_SPACES`).

#### `auto_heal_tokens(text: str) -> str`
Normalizes only recognized marker/tag spacing artifacts and leaves plain Vietnamese prose untouched:
1. `[ || ]`/`[ | | ]` -> `[||]`; `[ | ]` -> `[|]`.
2. `{ 0 : N0 }` -> `{0:N0}`, `{ title }` -> `{title}`, and inner normalization also handles `{{ ... }}`.
3. `[ {{ 0 }} ]` -> `[{{0}}]`, `[ {0} ]` -> `[{0}]`, `[ 0 ]` -> `[0]`.
4. Closing tags `</ color >` -> `</color>`; openings `< color = #FF0000 >` -> `<color=#FF0000>`, `< sprite name = gold >` -> `<sprite name=gold>`, and `< b >` -> `<b>`.

Returns `""` for empty or non-string input; falls back to empty candidate text for validation.

#### `extract_all_tokens(text: str) -> list[str]`
Returns non-overlapping token matches in source order. `[|]`/`[||]` are first-class tokens so marker-space validation (`\r` -> `[|]`, `\n` -> `[||]`) runs before `postprocess_text()` without false failures.

#### `build_validators_from_config(validation_config=None) -> tuple[list[BaseValidator], list[BaseValidator]]`
Builds the enabled hard and soft validator sequences from a `ValidationConfig`-like object (duck-typed to keep `src.validation` import-independent), honoring per-validator toggles and injecting `LengthRatioValidator(min_ratio, max_ratio, min_chars, short_phrase_max_chars)` thresholds.

#### `validate_translation(original_text, raw_translation, glossary_matches=None, *, hard_validators=None, soft_validators=None, auto_heal=None, validation_config=None) -> ValidationResult`
1. Coerces non-string source/candidate inputs safely, auto-heals the candidate when `auto_heal` is `True` (explicit override, else `validation_config.auto_heal`, else `True`), and normalizes glossary tuples/lists or dicts (`Original`/`Translated`, plus `original`/`orig`/`source`/`name` and `translated`/`trans`/`target`/`translation` aliases).
2. Runs configured hard then soft validators (from `validation_config` via `build_validators_from_config()`, defaults, or custom `hard_validators`/`soft_validators` overrides) over one `ValidationContext`.
3. Computes count-aware missing/extra tokens when token integrity is enabled, aggregates per-category details, derives `is_hard_valid`/`is_soft_valid`/`is_clean`, and emits structured `warning_messages`.
4. `soft_validate_translation(...)` is a backward-compatible alias for `validate_translation(...)`.
- **Marker-space contract:** Pass preprocessed `original_text`, candidate translation before `postprocess_text()`, and `prompt_data["glossary_matches"]`; post-process `ValidationResult.healed_text` afterward.

#### Built-in Validators
- **`OutputExistenceValidator`** (HARD): rejects `None`/empty/whitespace and rejected placeholders (`null`, `none`, `nil`, `undefined`, `(null)`, `[empty]`, `todo`, `(trống)`, `n/a`).
- **`TokenIntegrityValidator`** (HARD): count-aware comparison of all source-vs-candidate tokens; emits separate missing-token and extra-token issues with Vietnamese diagnostics.
- **`RichTextTagIntegrityValidator`** (HARD): stack-checks nesting and unclosed/unmatched tags, rejects closing tags for void `sprite`/`quad` tags, and diffs attributed opening tags in both directions (missing/altered and unexpected extra attribute tags).
- **`LingeringCJKValidator`** (SOFT): detects CJK Unified Ideographs, Extension A, and Compatibility Ideographs left in output and reports occurrences/unique chars.
- **`VerbatimIdentityValidator`** (SOFT): flags stripped candidate identical to stripped source only when the source contains CJK (supports numeric/ASCII identity).
- **`GlossaryComplianceValidator`** (SOFT): ensures every relevant glossary pair's target appears in output using NFC-normalized, case-folded, whitespace-collapsed matching; accumulates missing `orig=trans` pairs.
- **`LengthRatioValidator`** (SOFT, configurable `min_ratio`, `max_ratio`, `min_chars`, `short_phrase_max_chars`): strips tokens/tags; for sources `>= min_chars` checks ratio boundaries `[min_ratio, max_ratio]` (defaults `[0.3, 6.0]`), and for shorter phrases only rejects outputs over `short_phrase_max_chars` (default `60`).

---

## Tooling Scripts (`tool/`)

### 13. `tool/unpack_game.py` (`lom-unpack-game`)

- **`build_parser()`**: Flags `-md/--mortal-data-dir` (required), `-od/--output-json-dir` (`Resource/LeanLocalJson`), `-ff/--flowchart-file` (`Resource/story_flowchart.json`), `-rf/--relationship-file` (`Resource/relationship_matrix.json`), `--language` (`ChineseSimplified`), `-gf/--glossary-file`, `--skip-json`, `--skip-flowchart`, `--skip-relationship`.
- **`main(argv=None) -> dict[str, Any]`**:
  1. Extracts `LeanLanguageCSV` JSONs via lazy-imported `extract_lean_local_jsons()` unless `--skip-json`.
  2. Builds and writes `StoryFlowchart` via `extract_story_flowchart_from_mortal_data()` unless `--skip-flowchart`.
  3. Builds and writes `RelationshipMatrix` via `build_matrix_from_flowchart()` (optionally enriched with `load_glossary()`) unless `--skip-relationship` or `--skip-flowchart`.
- **`main_cli(argv=None)`**: Console script entry point.

### 14. `tool/patch_game.py` (`lom-patch-game`)

- **`build_parser()`**: Flags `--mode {build,install,restore}` (default `build`), `-md/--mortal-data-dir` (required), `-jd/--json-dir` (`translated_output/json`), `-opd/--output-patch-dir` (`patch_output`), `-pd/--patch-dir`, `--zip`.
- **`main(argv=None) -> dict[str, Any]`**:
  - `build`: Calls `build_patched_assets(..., create_zip=args.zip)`.
  - `install`: Calls `install_patch(..., patch_dir=..., backup=True)` when `-pd` is set, otherwise builds and installs directly from `--json-dir`.
  - `restore`: Calls `restore_backup(mortal_data_dir=mortal_dir)`.
- **`main_cli(argv=None)`**: Console script entry point.

### 15. `tool/build_story_flowchart.py` (`lom-build-flowchart`)

- **`build_parser()`**: Flags `-md/--mortal-data-dir` (required), `-o/--output` (`Resource/story_flowchart.json`), `--compact` (minified JSON with `indent=None`).
- **`main(argv=None) -> StoryFlowchart`**: Calls `extract_story_flowchart_from_mortal_data()`, serializes with `to_json_file()`, and prints script, line, relationship-delta, and ending counts.
- **`main_cli(argv=None)`**: Console script entry point.

### 16. `tool/build_relationship_matrix.py` (`lom-build-matrix`)

- **`_load_story_text_lookup(json_dir)`**: Loads `Story/*` Chinese text from `ChineseSimplified` JSONs in `json_dir` for sample dialogue context.
- **`_extract_json_object(raw_text)`**: Extracts the first flat JSON object (`\{[^{}]*\}`) from an LLM response and parses it via `json.loads()`.
- **`async enrich_matrix_with_llm(matrix, flowchart, engine, max_pairs=20, story_texts=None, ...)`**:
  - Uses task `analyze_relationships` if defined in `config.toml`, falling back to `translate`.
  - Collects up to 3 sample dialogue snippets per pair and refines the top `max_pairs` interacting pairs (`interaction_count > 0`), calling `engine.translate_text(..., validate_output=False)` so JSON payloads bypass game-text token/length validation, and updating `pair.default` and `pair.stages["default"]` only when `result.succeeded` and both `self_pronoun` and `target_pronoun` are non-empty.
- **`main(argv=None) -> RelationshipMatrix`**: Loads `StoryFlowchart`, optionally loads glossary names, calls `build_matrix_from_flowchart()`, optionally runs `asyncio.run(enrich_matrix_with_llm(...))`, and writes `relationship_matrix.json`.
- **`main_cli(argv=None)`**: Console script entry point.

### 17. `tool/improve_glossary.py` (`lom-improve-glossary`)

- **`async improve_glossary_prompts(glossary_file_path, engine, ..., max_concurrent=None) -> list[dict[str, str]]`**:
  - Supports both JSON lists and `parse_json_entries()` dicts; skips entries missing `Original` or `Translated`.
  - Builds improvement prompts via `build_translation_prompt(original_text, raw_translation=raw_translation)`.
  - Runs `engine.translate_text(..., task_name="improve_glossary")` concurrently under `asyncio.Semaphore(max_concurrent)` (defaulting to primary route's `max_concurrent` or `5`).
  - Returns records shaped `{"Name", "Original", "RawTranslated", "Translated"}`.
- **`async main(argv=None)` & `main_cli(argv=None)`**: Validates `-gf/--glossary-file`, loads config/routes, lazily enables file logging, runs `improve_glossary_prompts()`, and writes `<output_dir>/improved_glossary_prompts_<stem>.json` (`indent=4`, `ensure_ascii=False`).

### 18. `tool/create_glossary.py`

- **`text_process(text)`**: Escapes `\n`/`\r` to literal `\\n`/`\\r` and strips whitespace.
- **`load_entries(json_path)`**: Reads `entries.Array` into `{Name: Text}`.
- **`create_grossary(original_json_path, translated_json_path, output_json_path, output_txt_path)`** *(note exact function spelling in source)*: Aligns a single original/translated JSON pair into JSON list + `original=translated` TXT.
- **`create_aggregated_glossary(src_folder, tgt_folder, output_json_path, output_txt_path, skip_keys)`**: Iterates `ChineseSimplified` JSONs in `src_folder`, matches filenames in `tgt_folder`, skips any `Name` containing a token in `skip_keys` (CLI default: `{"Desc", "desc", "intro", "Intro", "Dialog", "dialog", "talking", "Talking"}`), writes aggregated JSON list, and writes deduplicated TXT lines via `dict.fromkeys()`.

### 19. `tool/filter_entries_by_category.py`

- **`get_entry_categories(entries) -> set`**: Classifies entries into `"Story"` (`"Story/" in name`), `"LegendInfo"` (`"LegendInfo/" in name`), or `"Other"`.
- **`filter_json_by_entry_category(src_folder, dst_base_folder)`**: Reads `entries.Array` from each JSON in `src_folder` and copies (`shutil.copy2`) the file into `<dst_base_folder>/<category>/` for every matching category (a file containing mixed categories is copied into each matching subfolder).

### 20. `tool/filter_languages.py`

- **`filter_json_by_language(src_folder, dst_base_folder)`**: Parses each `*.json` in `src_folder`, reads `data.get("Language", "Unknown")`, and copies (`shutil.copy2`) the file into `<dst_base_folder>/<language>/`.

### 21. `tool/convert_translation_details.py`

- **`convert_old_to_new_format(old_data: dict[str, dict[str, str]]) -> list[dict[str, str]]`**: Converts legacy `{Name: {"original": ..., "final": ..., "raw"?: ...}}` dicts into `[{"Name", "Original", "Translated", "Raw"?}]` lists.
- **`main()`**: CLI (`--input-file`, `--output-file`) validating input existence and dict structure, then writing UTF-8 JSON (`ensure_ascii=False, indent=2`).

### 22. `tool/translation_mapper.py`

- **`load_entries(json_path)`**: Loads entries via `parse_json_entries()` (supporting both `entries.Array` and direct `entries` list).
- **`map_translation_context(json_path, glossary_file_path=None, glossary_dir="Resource/glossary")`**: Maps each entry to `{"original_text", "raw_translated_text", "glossary_matches"}` using `find_original_matches()`.
- **`map_all_files(input_dir, glossary_file_path=None, glossary_dir="Resource/glossary")`**: Runs `map_translation_context()` across sorted `input_dir/*.json`.
- **`main(argv=None)`**: CLI (`-c/--config-file`, `--input-dir`, `--glossary-file`). When `--input-dir` is provided without `-c`, skips `load_config()` completely so the tool can run without a `config.toml`; otherwise loads `config.toml` for default `input_dir`, `glossary_dir`, and `glossary_file`. Prints mapped results per file to stdout.

### 23. `tool/export_diff.py` (`lom-export-diff`)

- **`_normalize_details(details) -> list[dict[str, str]]`**: Accepts a detail list or object with `Entries`/`entries`/`Details`; validates every item is a dict and normalizes `Name`, `Original`, `Raw` (empty string for `None`), and `Translated`.
- **`_warning_lookup(warnings) -> dict[tuple[str, str], list[str]]`**: Normalizes either a `{(Name, stripped Original): [warnings]}` mapping or `failed_entries.json` records into deduplicated warning lists keyed by `Name` + stripped `Original`.
- **`render_diff_html(details, *, glossary=None, warnings=None, title="Translation Proofreading Diff") -> str`**: Renders a UTF-8 HTML document (`<meta charset="utf-8">`) with a fixed side-by-side table (`Name`, `Original`, `Raw`, `Translated`, `Glossary`, `Validation Warnings`). HTML-escapes all values, preserves newlines as `<br>`, wraps matched glossary source terms and translations in `<mark class="glossary">` using `find_original_matches()`, and renders warnings as `<span class="warning">`.
- **`render_diff_csv(details, *, glossary=None, warnings=None) -> str`**: Renders CSV via `csv.writer` with header `Name,Original,Raw,Translated,Glossary,ValidationWarnings`; glossary matches are `orig => trans` joined with `; ` and warnings joined with ` | `.
- **`export_diff(details, output_path, *, fmt=None, glossary=None, warnings=None, title=...) -> Path`**: Chooses HTML or CSV (`fmt` overrides; otherwise `.csv` suffix selects CSV, else HTML), validates format/details, and writes atomically through `atomic_write_text()`.
- **`build_parser()`, `main(argv=None) -> int`, `main_cli(argv=None)`**: CLI flags `-d/--details`, `-o/--output`, `--format html|csv`, `-gf/--glossary-file`, `-fe/--failed-entries`, `--title`; validates details/glossary/report existence, loads glossary via `load_glossary()` and failed reports via `load_failed_entries_report()`, prints the written output path, and exits via `parser.error()` on invalid inputs.

### 24. `tool/dev_checks.py`

- **`validate_commit_message(message: str) -> list[str]`**: Extracts the first non-empty, non-comment line as the subject; accepts Git-generated `Merge ...` / `Revert "..."` subjects; otherwise enforces Conventional Commit format (`feat|fix|docs|refactor|test|chore|perf|style|build` with optional lowercase scope), subject `<= 72` characters, no trailing period, and a lowercase summary after `: `.
- **`check_staged_paths(paths: list[str]) -> list[str]`**: Rejects staged `.env`, `config.toml`, virtualenv/cache paths (`.venv`, `__pycache__`, `.pytest_cache`, `.ruff_cache`), local/generated artifact prefixes (`logs/`, `Resource/`, `testcase/`, `translated_output/`, `improved_output/`, `translated_output_json/`, `patch_output/`, `old_code/`), and `.bak`/`.pyc`/`.pyo` files while allowing templates, source, tests, docs, research, `.github/`, and `.pre-commit-config.yaml`.
- **`get_staged_files() -> list[str]`**: Runs `git diff --cached --name-only --diff-filter=ACMR` with UTF-8 decoding to list staged paths.
- **`check_doc_links(root: Path | None = None) -> list[tuple[Path, str]]`**: Scans `README.md`, `AGENTS.md`, `docs/**/*.md`, and `research/**/*.md`, strips fenced/inline code, ignores external URLs/mailto/anchors, and verifies every relative link target exists on disk.
- **`main(argv=None) -> int` / `main_cli(argv=None)`**: CLI with subcommands `commit-msg <file>`, `hygiene`, and `doc-links [--root .]`; prints diagnostics to stderr and returns `0` on success, `1` on violations. Used by `.pre-commit-config.yaml` (`commit-msg`, `hygiene`, `doc-links` hooks) and directly in CI/debugging.

---

## Related Documentation

- [System Architecture](./architecture.md)
- [Modules & Repository Map](./modules.md)
- [Configuration Guide](./configuration.md)
- [CLI Usage](./cli-usage.md)
- [Game-Text Integrity](./game-text-integrity.md)
- [Testing & Quality Gate](./testing.md)
