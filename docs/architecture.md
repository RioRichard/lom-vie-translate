# System Architecture

This document describes the end-to-end architecture, asynchronous execution pipeline, multi-provider LLM engine, and on-disk data schemas of **`lom-vie-translate`** (`v0.2.0`).

For complementary references, see [Modules & Repository Map](./modules.md), [Function Reference](./function-reference.md), [Configuration Guide](./configuration.md), [CLI Usage](./cli-usage.md), and [Game-Text Integrity](./game-text-integrity.md).

---

## 1. End-to-End Zero-UABEA Localization Flow

`lom-vie-translate` interacts directly with *Legend of Mortal*'s Unity 2020.3.49f1 (`SerializedFile` format `v22`) `Mortal_Data/` assets without requiring UABEA or external Unity unpackers.

```mermaid
flowchart LR
    MortalIn["Mortal_Data/ (Read-Only)\nlevel*, resources.assets,\nglobalgamemanagers.assets"]

    Unpack["Step 1: lom-unpack-game\n(tool/unpack_game.py)"]
    JsonDir["Resource/LeanLocalJson/*.json\n(ChineseSimplified + AssetFile/PathId)"]
    FlowFile["Resource/story_flowchart.json\n(StoryFlowchart)"]
    MatrixFile["Resource/relationship_matrix.json\n(RelationshipMatrix)"]

    Translate["Step 2: lom-translate\n(src/main.py)"]
    GlossarySync["Pre-Flight Glossary Sync\nResource/glossary/glossary.json + .txt"]
    OutDir["translated_output/\njson/, details/, pairs/"]

    Patch["Step 3: lom-patch-game\n(tool/patch_game.py)"]
    PatchBundle["patch_output/\nMortal_Data/ + install/uninstall scripts\n+ optional .zip"]
    MortalOut["Mortal_Data/ (Patched)\nwith .bak originals"]

    MortalIn -->|"parse_serialized_file()"| Unpack
    Unpack -->|"extract_lean_local_jsons()"| JsonDir
    Unpack -->|"extract_story_flowchart_from_mortal_data()"| FlowFile
    FlowFile -->|"build_matrix_from_flowchart()"| MatrixFile

    JsonDir --> Translate
    FlowFile --> Translate
    MatrixFile --> Translate
    Translate <-->|"autocheck_and_sync_glossary()\n+ vi_name sync"| GlossarySync
    Translate --> OutDir

    MortalIn -->|"clean source (.bak preferred)"| Patch
    OutDir -->|"translated_output/json/*.json"| Patch
    Patch -->|"--mode build"| PatchBundle
    Patch -->|"--mode install"| MortalOut
    PatchBundle -->|"install_patch.sh / .bat"| MortalOut
    MortalOut -.->|"--mode restore / uninstall_patch"| MortalIn
```

### Architectural Invariants of the 3-Step Flow

1. **Read-only source extraction**: `lom-unpack-game` and `lom-patch-game --mode build` never write into `Mortal_Data/`.
2. **Idempotent clean-source repatching**: When reading `Mortal_Data/` during patching, `src/unity_assets.py` checks `<asset>.bak` before `<asset>` (`_resolve_clean_asset_path`) so re-building or re-installing a patch always derives from the unmodified game binary.
3. **Round-trip binary verification**: Every rebuilt Unity `SerializedFile` is immediately re-parsed and verified (`file_size`, `object_count`, and every patched `LeanLanguageCSV` entry list) before a single byte is written to disk.
4. **Zero import side effects**: Importing `src.config` or `src.logger` never loads `.env`, reads `config.toml`, or creates `logs/`. File logging is enabled lazily via `logger.enable_file_logging()` only after CLI validation succeeds.

---

## 2. Asynchronous Translation & Glossary Pipeline

When `lom-translate` runs, it executes an optional pre-flight glossary synchronization stage followed by a bounded asynchronous producer-consumer pipeline over `input_dir/*.json`.

```mermaid
flowchart TD
    Start["CLI Entry: lom-translate\n(src/main.py:main_async)"]
    Validate["Load config.toml + .env\nValidate args & routes\nEnable lazy file logging"]
    PreFlight{"auto_sync_glossary\nor mode == glossary?"}
    Sync["autocheck_and_sync_glossary()\n1. Extract 4-category candidates\n2. 3-way check & curated reuse\n3. Wave 1 (characters) -> Wave 2 (other)\n4. Persist glossary.json + .txt\n5. Sync flowchart & matrix vi_name"]
    GlossaryExit["Exit early in glossary mode\n(skip output_dir creation)"]
    AsyncLoad["asyncio.gather() data loading\n- glossary (when auto-sync off)\n- old_dir or old_file cache"]

    Producer["file_producer\n(bounded by max_concurrent_file_opens)\n4096-byte fast Language scan\n+ full JSON fallback\n+ pair raw_dir in improve mode"]
    Queue[("asyncio.Queue\n(orig_path, orig_content,\nraw_path, raw_content)")]
    Consumer["file_consumer -> process_json_file()\n- parse_json_entries()\n- prepare_prompt_data()"]

    Partition{"StoryFlowchart active &\nentry mapped to script?"}
    ScriptGroup["run_script_group()\n1. _order_script_items()\n2. Sequential per script (concurrent across scripts)\n3. _inject_dialogue_window() live prev/next\n4. Update translated_by_key on success"]
    Unmapped["run_single_entry()\nConcurrent under per-file\nasyncio.Semaphore(max_concurrent)"]

    Entry["process_entry() — 3-Tier Context-Safe Cache"]
    Tier0["Tier 0: Empty text or SPECIAL_CHARS -> verbatim"]
    Tier1["Tier 1: Exact glossary match (original_to_translated)"]
    Tier2{"Tier 2: In-run cache"}
    CtxCache["Story-contextual entry:\ncontextual_pairs['Name::Original']"]
    SharedCache["Non-contextual entry:\ntranslate_pairs[original_text]"]
    Tier3["Tier 3: Old translations cache (--old-dir / --old-file)"]
    Tier4["Tier 4: TranslationEngine.translate_text()\nAuto-heal + dual-tier validation\nBounded corrective re-prompts\nCache ONLY when result.succeeded == True"]

    Outputs["Persist Outputs (UTF-8, ensure_ascii=False)\n- json_output_dir/{file}.json\n- details_output_dir/translation_details.json\n- pairs_output_dir/translation_pairs.txt\n- logs/translation_{timestamp}.log"]

    Start --> Validate --> PreFlight
    PreFlight -->|"Yes"| Sync
    PreFlight -->|"No"| AsyncLoad
    Sync -->|"mode == glossary"| GlossaryExit
    Sync -->|"translate / improve"| AsyncLoad

    AsyncLoad --> Producer --> Queue --> Consumer --> Partition
    Partition -->|"Mapped Story/ entries"| ScriptGroup --> Entry
    Partition -->|"Unmapped entries"| Unmapped --> Entry

    Entry --> Tier0
    Tier0 -->|"Miss"| Tier1
    Tier1 -->|"Miss"| Tier2
    Tier2 -->|"Has story_context_header"| CtxCache
    Tier2 -->|"No story context"| SharedCache
    CtxCache -->|"Miss"| Tier3
    SharedCache -->|"Miss"| Tier3
    Tier3 -->|"Miss"| Tier4
    Tier4 --> Outputs
```

### Key Pipeline Guarantees

- **Fast Language Filtering (`file_producer`)**: Each JSON file first reads 4096 bytes (`aiofiles`). If `"Language": "ChineseSimplified"` matches via regex, the remainder of the file is read immediately. If a different `"Language"` value is detected in the first 4096 bytes, the file is skipped without reading the rest. If `"Language"` does not appear in the first 4096 bytes, the producer falls back to a full-file `json.loads()` check so late-positioned `"Language"` fields are never missed.
- **Flowchart Script Ordering & Live Sliding Dialogue Window**: When a `StoryFlowchart` is loaded, mapped `Story/` entries are grouped by `script_id`. Different scripts execute concurrently (alongside unmapped entries) under a shared per-file `asyncio.Semaphore(routes[0].max_concurrent)`, while lines *within* a single script execute sequentially in flowchart execution order (`_order_script_items`). Before each line is translated, `_inject_dialogue_window` rebuilds its prompt with:
  - Preceding lines (`prev_keys`, up to `dialogue_window` turns) formatted as `- <Speaker>: <Original> => <Translated>` once translated (or `- <Speaker>: <Original>` if not yet translated).
  - Following lookahead line (`next_keys`, `lookahead=1`) formatted as `- <Speaker>: <Original>`.
  - Final output arrays are reassembled by original index (`translations[idx]`), guaranteeing the output JSON preserves exact input entry order and schema (`entries.Array` vs direct `entries` list).
- **Context-Safe In-Run Caching**: Identical Chinese lines spoken by different characters (for example `"是！"` or `"好"`) require different Vietnamese pronouns (*xưng hô*). Any entry carrying a `story_context_header` uses a per-file `contextual_pairs` dictionary keyed by `"{Name}::{original_text}"` instead of the run-wide `translation_pairs` dictionary keyed by bare `original_text`, preventing cross-speaker pronoun leakage while still preserving cross-file deduplication for UI/item/skill strings.
- **Cache Integrity on Failure**: Both `process_entry` and `run_script_group` refuse to cache failed LLM calls (`result.succeeded == False` or `failed_after > failed_before`). Failed lines fall back to their original Chinese text in the output JSON, increment `run_stats["failed"]`, and never poison `translation_pairs`, `contextual_pairs`, or the sliding dialogue window `translated_by_key`.
- **Dual-Tier Validation & Corrective Re-Prompts**: `TranslationEngine.translate_text()` passes marker-space `original_text` and candidate text through `validate_translation()` before `postprocess_text()`. Auto-healed candidates that fail a hard validator append Vietnamese diagnostic feedback (`build_corrective_prompt()`) to the next bounded route/global attempt; exhausted hard failures return the original text with `succeeded=False` (`validation_outcome="hard_failed"`). Soft-only failures re-prompt up to `soft_max_retries` on the same attempt, then accept the candidate with warnings (`"soft_accepted"`). Auxiliary non-game calls pass `validate_output=False`.
- **Context-Aware Improve Rule**: When `build_translation_prompt` receives both `raw_translation` and a non-empty `story_context`, it swaps `IMPROVE_RULE_PROMPT` for `CONTEXT_AWARE_IMPROVE_RULE_PROMPT`, instructing the model to prioritize the flowchart scene and Relationship Matrix *xưng hô* rules over the raw translation.
- **Atomic Persistence**: Every JSON/TXT artifact writer (per-file JSONs, details, pairs, glossary files, flowchart/matrix JSON, Unity extraction JSON/patch scripts, and CLI tool outputs) uses the `src/utils.py` atomic helpers (`atomic_write_text`/`atomic_write_json` and async variants) with sibling temp files, `fsync`, `os.replace`, permission preservation, and cleanup on failure, so no partial target or stray `.tmp` file remains after an error.
- **Failed-Entries Report & Targeted Retry (Stage 5 / M3.1)**: `process_entry()` appends structured failure records (`File`, optional `Index`, `Name`, `Original`, `Mode`, `Task`, `Route` from `route_used`/`last_route` fallback, `Error`, `ValidationOutcome`, `ValidationRetries`, `ValidationWarnings`) when a translation fails. Normal runs atomically write `<output_dir>/failed_entries.json` (`Mode`/`FailedCount`/`Entries`) only when failures exist and unlink stale reports on clean completion. `--retry-failed <path>` validates the report before `logs/` creation, bypasses pre-flight glossary sync, and calls `retry_failed_entries()` to group by source file, match by `Index` + `Name` + stripped `Original` (with scan fallback), preserve flowchart ordering and live dialogue windows, and atomically update only touched per-file JSONs, `translation_details.json` entries, and `translation_pairs.txt` lines (successful lines/records preserved) before writing or clearing the report in place. Failed retries remain uncached.
- **Crash-Safe Incremental Checkpoint & Resume (Stage 6 / M3.2)**: `CheckpointManager` (`src/file_processor.py`) persists state atomically to `<output_dir>/state/checkpoint.json` (or `[run].checkpoint_file`/`--checkpoint-file`) with version/mode validation, completed entry records keyed by file index + `Name` + stripped `Original`, and safe caches (`Cache.Shared` raw pairs plus per-file `Cache.Contextual` keyed `{Name}::{Original}`). Successful entries flush after every completed file and every `[run].checkpoint_interval` entries; failed entries are never recorded, and any file with failures stays `Completed=false` while retaining its successful records and cache entries. `--resume` skips fully completed files without prompt preparation or LLM calls, reuses completed entries in partial files while rebuilding live dialogue windows, and retries only remaining entries. Missing/corrupt/version-mismatched/mode-mismatched checkpoints warn and start fresh; checkpoints are removed only after a clean run and retained after errors or failed entries.
- **Category-Aware Task Routing (Stage 7 / M3.3)**: `process_entry()` resolves each entry's task via `resolve_entry_task_name()`: `story` entries (`Story/` prefix or prompt data with `story_context_header`/`script_id`) prefer `[tasks.<mode>_story]`; all other `ui` entries prefer `[tasks.<mode>_ui]`; missing category tasks fall back to `translate`/`improve`. Routes, `{Name}::{Original}` contextual caching, flowchart script order, dialogue windows, and failure-safe non-caching are unchanged. `main_async` validates CLI route overrides against all active category tasks before logging and logs the category-to-task mapping; overrides are applied to the selected task for every entry/retry.
- **Multi-Entry Batching for Short Non-Story Strings (Stage 8 / M3.4)**: When `[batching].enabled = true`, `process_json_file()` and `_retry_file_entries()` group batch-eligible `unmapped_items` by resolved task name in source order and split them into chunks of at most `batch_size` entries (chunks need at least 2). Eligibility (`is_batch_eligible_entry()`) requires `translate`/`improve` mode, a category in `eligible_categories` (default `["ui"]`; `"story"` is rejected by `BatchingConfig`), non-empty `Name`/`Text`, not `SPECIAL_CHARS`, stripped length `<= max_entry_chars`, and no glossary, in-run pair cache, old-translation cache, or resumed checkpoint hit; story entries and mapped `script_id`/`story_context_header` entries are always excluded. Each chunk calls `TranslationEngine.translate_batch()` once with a structured JSON prompt (per-item `id`, `name`, marker-space `text`, optional `raw_translation`/glossary pairs); `parse_batch_translation_response()` requires every expected id exactly once with non-empty text and no extras, and each item is validated via `validate_translation()` and post-processed. Any transport failure, malformed/partial response, hard-invalid item, or empty output fails the entire chunk and falls back to individual `process_entry()` calls for every item in that chunk via `asyncio.gather()`, preserving original output order, cache/checkpoint/failure-report invariants, and validation warning stats (soft-accepted batch items count/log warnings like single-entry results).
- **Dry-Run Preview & Proofreading Diff Export (Stage 9 / M3.5)**: Branching before output-directory creation, file logging, pre-flight glossary sync, checkpoint setup, and pipeline execution, `main_async --dry-run` loads existing glossary/old-cache data read-only, prepares prompt data for story-context classification, and calls `build_dry_run_report()` to simulate `process_entry()`'s cache order (empty/`SPECIAL_CHARS`, glossary, in-run pairs, old cache) without invoking `litellm.acompletion` or writing artifacts; `log_dry_run_report()` emits cache hits, category counts, estimated characters/tokens, category tasks, and active route chains. Separately, `tool/export_diff.py` reads `translation_details.json` plus optional glossary and `failed_entries.json` inputs to render UTF-8 HTML/CSV side-by-side docs (glossary highlights + validation warnings) via `export_diff()`/`atomic_write_text()`.

---

## 3. `TranslationEngine` Routing, Rotation & Retry Architecture

`src/translator.py` implements an async multi-provider, multi-tier execution engine backed by `litellm.acompletion(..., num_retries=0)` so all retry, key rotation, concurrency, and fallback decisions are deterministically controlled by `config.toml`.

In `translate`/`improve` modes, `process_entry()` selects the task name before calling `TranslationEngine.translate_text()`: `resolve_entry_task_name()` classifies the entry (`story` when `Name` starts with `Story/` or prompt data carries `story_context_header`/`script_id`, otherwise `ui`) and resolves `<mode>_story` / `<mode>_ui` via `AppConfig.resolve_task_for_category()`, falling back to `mode` when the optional task is absent. `translate_text()` then resolves that task's primary/fallback routes with CLI overrides through `resolve_task_routes(task_name, overrides)`. Startup validates overrides for every active category task (`active_tasks`) before file logging is enabled. When batching is enabled, eligible chunks are sent through `TranslationEngine.translate_batch()`, which reuses the same task/route/key rotation and tier-limiter machinery through `_request_batch_content()` and validates each returned item; any batch failure is handled by the caller's single-entry fallback.

```mermaid
flowchart TD
    Call["TranslationEngine.translate_text(text, task_name, ...)"]
    Resolve["config.resolve_task_routes(task_name, overrides)\nReturns ordered [primary, fallback_1, ...], max_global_retries"]
    GlobalLoop["Global Cycle Loop:\nfor global_attempt in range(max_global_retries + 1)"]
    RouteLoop["Route Loop:\nfor route in routes"]
    KeyCheck{"route.requires_api_key\nand not route.api_keys?"}
    SkipRoute["Log warning & skip unconfigured route"]

    GetState["Lazy per-(provider, tier) state:\n- KeyPool(route.api_keys)\n- _TierLimiter(max_concurrent, rate_limit_delay)"]
    AttemptLoop["Per-Route Attempt Loop:\nattempts = route.max_retries or max(len(api_keys), 1)"]
    Rotate["key_idx, api_key = KeyPool.next_key()\n(Thread-safe round-robin)"]
    Limit["async with limiter.semaphore:\n  await limiter.acquire_slot()"]
    Invoke["await litellm.acompletion(..., num_retries=0)"]
    Extract{"_extract_response_content(response)\nnon-empty?"}
    Success["Validate + auto-heal candidate (marker space)\nClean or soft-accepted?\n-> postprocess_text(content)\nReturn TranslationResult(succeeded=True, validation_outcome=...)"]
    Error["Sanitize API key from error (_sanitize_error)\nHard validation failure -> append corrective prompt\nSoft failure -> re-prompt up to soft_max_retries\nLog error; sleep rate_limit_delay if attempts remain"]

    AnyAttempt{"attempted_any_route?"}
    CooldownCheck{"global_attempt < max_global_retries?"}
    Cooldown["Sleep routes[0].quota_cooldown seconds"]
    Fail["Log critical\nReturn TranslationResult(text=original, succeeded=False, error=last_error)"]

    Call --> Resolve --> GlobalLoop --> RouteLoop --> KeyCheck
    KeyCheck -->|"Yes"| SkipRoute --> RouteLoop
    KeyCheck -->|"No"| GetState --> AttemptLoop --> Rotate --> Limit --> Invoke --> Extract
    Extract -->|"Yes"| Success
    Extract -->|"No / Exception"| Error
    Error -->|"More attempts on route"| AttemptLoop
    Error -->|"Route exhausted"| RouteLoop
    RouteLoop -->|"All routes tried"| AnyAttempt
    AnyAttempt -->|"No (all unconfigured)"| Fail
    AnyAttempt -->|"Yes"| CooldownCheck
    CooldownCheck -->|"Yes"| Cooldown --> GlobalLoop
    CooldownCheck -->|"No"| Fail
```

### Concurrency & Security Mechanics

- **Per-`(provider, tier)` Shared State**: `_key_pools` and `_limiters` are keyed by `(route.provider_name, route.tier_name)`. Multiple models sharing the same provider tier (for example `gemini.free.gemma-4-26b` and `gemini.free.gemma-3-27b`) automatically share the same `KeyPool` rotation cursor and `_TierLimiter` quota gate.
- **`_TierLimiter` Monotonic Pacing**: Inside `acquire_slot()`, an `asyncio.Lock` compares `self._next_allowed - time.monotonic()`. If positive, it awaits only the remaining delta and advances `_next_allowed = now + rate_limit_delay`; it never sleeps a negative duration.
- **Credential Hygiene**: `logger.api_call()` masks keys via `TranslationLogger.mask_api_key()` (`***` for length `<= 14`, otherwise `first6...last4`), and `_sanitize_error()` replaces any occurrence of the raw `api_key` inside exception strings before logging or returning `TranslationResult.error`.
- **Validation Loop States**: `validate_output=True` gates validation with `[validation].enabled`; `auto_heal` controls marker/tag spacing normalization before validators run. Clean candidates finish as `validation_outcome="clean"`; soft-only failures decrement the global `soft_max_retries` budget and re-prompt on the same attempt until clean or accepted as `"soft_accepted"`; hard failures (`output_existence`, `token_integrity`, `rich_text_tag_integrity`, or empty responses) consume the existing per-route attempt/fallback/global-retry budget with an updated corrective prompt and exhaust as `"hard_failed"`. `TranslationResult` carries `validation_warnings`, `validation_result`, `validation_retries`, and `validation_outcome`, while `process_entry()` aggregates `validation_warnings`, `validation_retries`, and `validation_failures` into `run_stats` and logs accepted warnings without caching failed results.

---

## 4. Pre-Flight Glossary Auto-Check & Sync Flow

`autocheck_and_sync_glossary()` in `src/glossary.py` keeps the game terminology database synchronized with `input_dir/*.json`, `story_flowchart.json`, and `relationship_matrix.json` before translation begins (or standalone via `lom-translate -m glossary`).

```mermaid
flowchart LR
    Inputs["ChineseSimplified JSONs\n+ optional StoryFlowchart"]
    Extract["extract_game_glossary_candidates()\n4 categories / 23 prefix rules\n+ paired Desc / Intro / Effect context"]
    Check1["Phase 1: Outdated Check\nExisting Name whose Original changed\n-> invalidate Translated"]
    Check2["Phase 2: In-Sync & Deterministic Reuse\n- Exact Name+Original match -> in_sync\n- Existing Original match -> reused\n- CURATED_CHARACTERS match -> reused"]
    Wave1["Phase 3a: Wave 1 (characters)\nDeduplicated by Original\nTranslated via build_glossary_term_prompt()"]
    Wave2["Phase 3b: Wave 2 (martial_arts, locations, items_lore)\nInjects Wave 1 sub-term matches\nso compound names stay consistent"]
    Persist["Persist Outputs\n- glossary.json (UTF-8 list)\n- glossary.txt (escaped, deduplicated)"]
    CharSync["Sync Character vi_name\n- sync_characters_from_glossary() -> story_flowchart.json\n- sync_matrix_characters() -> relationship_matrix.json"]

    Inputs --> Extract --> Check1 --> Check2 --> Wave1 --> Wave2 --> Persist --> CharSync
```

---

## 5. Data Schemas

All JSON files are read and written in UTF-8 with `ensure_ascii=False`.

### 5.1 Input Localization JSON (`LeanLocalJson`)

Supported identically by `src.utils.parse_json_entries()` across `translate`, `improve`, old-translation caching, `extract_game_glossary_candidates()`, `tool/patch_game.py`, and `tool/translation_mapper.py`.

**Format A — `entries.Array` (emitted by `lom-unpack-game` / UABEA exports):**

```json
{
  "Language": "ChineseSimplified",
  "AssetFile": "level0",
  "PathId": 12345,
  "entries": {
    "Array": [
      {
        "Name": "Story/D_A001_0001",
        "Text": "大师兄，你回来了！"
      }
    ]
  }
}
```

- `AssetFile` and `PathId` are written by `extract_lean_local_jsons()` and enable O(1) exact asset targeting during `lom-patch-game` (with filename regex and `(entry_count, first_entry_name)` fallbacks for legacy UABEA exports without those fields).

**Format B — Direct `entries` list:**

```json
{
  "Language": "ChineseSimplified",
  "entries": [
    {
      "Name": "UI/Button/Confirm",
      "Text": "确认"
    }
  ]
}
```

*(Internal helpers also tolerate `"key"`/`"value"` entry field aliases when reading prompts or old caches.)*

### 5.2 Glossary Formats

`load_glossary()` / `load_glossary_async()` accept three on-disk formats and populate `(name_to_translated, original_to_translated)`:

1. **Structured JSON list** (canonical output of `autocheck_and_sync_glossary` and `tool/create_glossary.py`):
   ```json
   [
     {
       "Name": "Character/player",
       "Original": "赵活",
       "Translated": "Triệu Hoạt"
     }
   ]
   ```
   Populates `name_to_translated[Name]` and `original_to_translated[Original]`.

2. **Flat JSON object (dict)**:
   ```json
   {
     "赵活": "Triệu Hoạt",
     "UI/Button/Confirm": "Xác nhận"
   }
   ```
   Populates **both** `name_to_translated[k]` and `original_to_translated[k]`.

3. **Plain `.txt` (`original=translated`)**:
   ```text
   赵活=Triệu Hoạt
   唐门=Đường Môn
   ```
   Splits on the first `=` per line; populates **both** `original_to_translated` and `name_to_translated`. Multiline entries written by glossary sync escape `\r` and `\n` to literal `\r` and `\n`.

### 5.3 `story_flowchart.json` (`StoryFlowchart`)

Generated by `lom-unpack-game` or `lom-build-flowchart` from `resources.assets`, `level0`, and `globalgamemanagers.assets`:

```json
{
  "characters": {
    "player": {
      "char_id": "player",
      "zh_name": "赵活",
      "zh_title": "唐门丑侠",
      "vi_name": "Triệu Hoạt",
      "aliases": ["趙活"],
      "gender": "male",
      "traits": "Ngoại thất đệ tử Đường Môn, dung mạo xấu xí nhưng nghĩa khí, quật cường."
    }
  },
  "scripts": {
    "A001_01": {
      "script_id": "A001_01",
      "title_zh": "初入唐門",
      "participants": ["player", "brother1"],
      "relationship_deltas": [
        {
          "char_id": "brother1",
          "stat_type": 1,
          "delta": 5,
          "at_line_index": 3
        }
      ],
      "flag_deltas": [["flag_intro", 1]],
      "next_scripts": ["A001_02"],
      "ending_ids": [],
      "option_ids": ["O_A001_01"],
      "lines": [
        {
          "key": "Story/D_A001_0001",
          "line_type": "dialogue",
          "speaker_id": "player",
          "speaker_custom_name": null,
          "portrait_mood": "happy",
          "listeners_on_stage": ["brother1"],
          "branch_path": "main",
          "prev_key": null,
          "next_key": "Story/D_A001_0002"
        }
      ]
    }
  }
}
```

- `line_type` is one of `"dialogue"`, `"thought"`, `"narrative"`, or `"option"`.
- Every `DialogueLineNode.key` is normalized to begin with `"Story/"`.
- `StoryFlowchart` maintains a non-serialized private `_index_by_key` mapping normalized keys to `(script_id, line_idx)` for O(1) `get_line_context()` queries.

### 5.4 `relationship_matrix.json` (`RelationshipMatrix`)

Generated by `lom-unpack-game` or `lom-build-matrix` from `story_flowchart.json`:

```json
{
  "characters": {
    "player": {
      "char_id": "player",
      "zh_name": "赵活",
      "zh_title": "唐门丑侠",
      "vi_name": "Triệu Hoạt",
      "gender": "male",
      "traits": "..."
    }
  },
  "archetypes": {
    "default": {
      "stage_id": "default",
      "self_pronoun": "tại hạ / ta",
      "target_pronoun": "các hạ / ngươi",
      "third_person": "hắn / nàng",
      "tone": "kiếm hiệp trung lập, lịch sự hoặc giữ khoảng cách tùy bối cảnh",
      "notes": "Quy tắc chung khi chưa có quan hệ đặc biệt."
    }
  },
  "pairs": {
    "player->brother1": {
      "speaker_id": "player",
      "listener_id": "brother1",
      "interaction_count": 420,
      "scripts_with_deltas": ["A001_01"],
      "default": {
        "stage_id": "default",
        "self_pronoun": "đệ",
        "target_pronoun": "đại sư huynh",
        "third_person": "đại sư huynh",
        "tone": "kính trọng, thân thiết",
        "notes": ""
      },
      "stages": {
        "default": { "...": "..." },
        "friend": { "...": "..." },
        "betrayed": { "...": "..." },
        "enemy": { "...": "..." }
      },
      "script_stage_map": {
        "B012_03": "betrayed",
        "B012_03#O_B012_02": "enemy"
      }
    }
  }
}
```

- `pairs` keys use the directed format `"{speaker_id}->{listener_id}"` ordered descending by `interaction_count`, then lexicographically by `(speaker_id, listener_id)`.
- Built-in `DEFAULT_ARCHETYPES`: `default`, `disciple`, `master`, `friend`, `lover`, `enemy`, `betrayed`.

### 5.5 Output Artifacts

| Artifact | Default Location | Schema / Format |
| --- | --- | --- |
| Translated game JSONs | `<output_dir>/json/<filename>.json` | Exact input schema (`entries.Array` or direct `entries` list) with translated `Text` fields (`ensure_ascii=False`, `indent=2`), written atomically. |
| Consolidated details | `<output_dir>/details/translation_details.json` | JSON list of `{"Name", "Original", "Raw", "Translated"}`. `"Raw"` holds stripped raw text in `improve` mode and `null` in `translate` mode; written atomically. |
| Deduplicated pairs | `<output_dir>/pairs/translation_pairs.txt` | Line-delimited `original=translated` from non-contextual `translation_pairs` (`OrderedDict`), with `\r`/`\n` escaped to literal `\r`/`\n` via `postprocess_text(..., for_json=False)`; written atomically. `--retry-failed` replaces/appends recovered non-contextual pairs in place while preserving existing lines. |
| Failed-entries report | `<output_dir>/failed_entries.json` | Written atomically only when failures exist: `{"Mode", "FailedCount", "Entries": [{File, Index?, Name, Original, Mode, Task, Route, Error, ValidationOutcome, ValidationRetries, ValidationWarnings}]}`. Removed on clean runs and when `--retry-failed` clears all remaining failures. |
| Incremental checkpoint | `<output_dir>/state/checkpoint.json` (or `[run].checkpoint_file`/`--checkpoint-file`) | Written atomically during `translate`/`improve`: `{"Version": 1, "Mode", "Files": {name: {"Completed": bool, "Entries": {index: {Name, Original, Translated, Contextual}}}}, "Cache": {"Shared": {orig: translated}, "Contextual": {file: {Name::Original: translated}}}}`. Removed on clean completion; retained on errors or failed entries. |
| Proofreading diff (on demand) | `<output-path>.html` or `.csv` via `lom-export-diff` (`tool/export_diff.py`) | Side-by-side UTF-8 HTML/CSV from `translation_details.json` with `Name`, `Original`, `Raw`, `Translated`, glossary highlights, and validation warnings joined from `failed_entries.json`; written atomically. Not generated automatically by translation runs; `--dry-run` writes no artifacts. |
| Execution log | `logs/translation_<YYYYMMDD_HHMMSS>.log` | Lazily created UTF-8 file log capturing `DEBUG`, `INFO`, custom `TRANSLATION` (level `25`), `WARNING`, `ERROR`, `CRITICAL`, and final run summary. |
| Standalone patch bundle | `patch_output/` | `Mortal_Data/<patched_assets>`, `install_patch.sh` (`0o755`), `uninstall_patch.sh` (`0o755`), `install_patch.bat`, `uninstall_patch.bat`, `README_PATCH.txt`, and optional `lom_vietnamese_patch.zip`. |

---

## Related Documentation

- [Modules & Repository Map](./modules.md)
- [Function Reference](./function-reference.md)
- [Features Overview](./features.md)
- [Configuration Guide](./configuration.md)
- [Game-Text Integrity](./game-text-integrity.md)
- [Research Index](../research/README.md)
