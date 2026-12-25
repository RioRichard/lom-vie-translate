# Configuration Guide

`lom-vie-translate` splits configuration cleanly into two local, gitignored files:

1. **`.env`** (copied from `.env.template`): Holds **API keys** and optional `LOM_CONFIG_FILE`.
2. **`config.toml`** (copied from `config.toml.template`): Holds runtime defaults (`[run]`), provider/tier/model definitions (`[providers.*]`), and task routing chains (`[tasks.*]`).

All TOML parsing uses Python's stdlib `tomllib` and is strictly validated by Pydantic v2 models in `src/config.py`.

---

## Quick Setup

```bash
cp .env.template .env
cp config.toml.template config.toml
```

> **Secrets Hygiene**: Never put raw API keys in `config.toml`, never commit `.env` or `config.toml` to git, and never log raw keys. Only `.env.template` and `config.toml.template` are tracked in version control.

---

## Config Lookup Order & Zero Import Side Effects

`src/config.py` guarantees **zero import-time side effects**: importing `src.config` never calls `load_dotenv()` and never reads any file from disk.

Configuration is loaded only when `load_config(config_path=None, load_env=True)` is called:

1. If `load_env=True` (the default), `load_dotenv()` loads variables from `.env` into the process environment.
2. Config file path resolution follows this exact precedence:
   1. Explicit `config_path` argument (passed via CLI `-c` / `--config-file`).
   2. `LOM_CONFIG_FILE` environment variable (from `.env` or shell).
   3. Default `./config.toml` (`DEFAULT_CONFIG_FILENAME`).
3. If the resolved path does not exist, `load_config` raises `FileNotFoundError` instructing you to copy `config.toml.template` to `config.toml` or pass `--config-file` / `LOM_CONFIG_FILE`.
4. The file is parsed with `tomllib.load` and validated via `AppConfig.model_validate(...)`.

---

## `.env` Secrets Format

Every `(provider, tier)` supports **universal multi-key round-robin rotation** by listing comma-separated keys in the environment variable referenced by `api_key_env`:

```env
# Local OpenAI-compatible server (optional; falls back to `default_api_key` in config.toml if empty)
LOCAL_OPENAI_API_KEYS=

# Google Gemini (comma-separated keys enable round-robin rotation per tier)
GEMINI_FREE_API_KEYS=your-gemini-free-key-1,your-gemini-free-key-2
GEMINI_PAID_API_KEYS=

# OpenRouter
OPENROUTER_FREE_API_KEYS=
OPENROUTER_PAID_API_KEYS=

# Optional custom path to TOML configuration file
# LOM_CONFIG_FILE=config.toml
```

`parse_api_keys(env_var)` splits on commas (`,`), trims leading/trailing whitespace from each segment, and discards blank entries.

---

## `config.toml` Architecture (`Provider -> Tier & Model -> Task`)

`config.toml` has five top-level sections: `[run]`, `[validation]`, `[batching]`, `[providers.*]`, and `[tasks.*]`.

### 1. `[run]` (`RunConfig`)

Runtime defaults used by `lom-translate` (`src/main.py`) whenever the corresponding CLI flag is omitted:

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `mode` | `Literal["translate", "improve", "glossary"]` | `"translate"` | Must be in `VALID_MODES` | Default CLI operation mode. |
| `input_dir` | `str` | `"Resource/LeanLocalJson"` | — | Source directory containing `ChineseSimplified` JSON files. |
| `output_dir` | `str` | `"translated_output"` | — | Base output directory (unused in `glossary` mode). |
| `raw_dir` | `str \| None` | `None` | — | Raw translation JSON directory (required in `improve` mode if not passed via `-rd`). |
| `json_output_dir` | `str \| None` | `None` | — | Per-file JSON output directory (defaults to `<output_dir>/json`). |
| `details_output_dir` | `str \| None` | `None` | — | `translation_details.json` directory (defaults to `<output_dir>/details`). |
| `pairs_output_dir` | `str \| None` | `None` | — | `translation_pairs.txt` directory (defaults to `<output_dir>/pairs`). |
| `glossary_dir` | `str` | `"Resource/glossary"` | — | Default directory scanned for `*.json` glossaries (and target folder for synced `glossary.json`/`.txt`). |
| `glossary_file` | `str \| None` | `None` | — | Specific glossary `.json` or `.txt` file override. |
| `auto_sync_glossary` | `bool` | `true` | — | Automatically run pre-flight glossary auto-check & sync before `translate`/`improve` runs unless `--no-auto-glossary` is passed. |
| `old_dir` | `str \| None` | `None` | Mutually exclusive with `old_file` | Optional directory of previously translated JSONs for cache reuse. |
| `old_file` | `str \| None` | `None` | Mutually exclusive with `old_dir` | Optional single previous translation file for cache reuse. |
| `flowchart_file` | `str \| None` | `None` | — | Optional path to `story_flowchart.json` for script-ordered `Story/` context. |
| `relationship_file` | `str \| None` | `None` | — | Optional path to `relationship_matrix.json` for Vietnamese *xưng hô* rules. |
| `dialogue_window` | `int` | `4` | `>= 0` | Number of preceding dialogue turns injected into the sliding context window. |
| `max_concurrent_file_opens` | `int` | `100` | `>= 1` | Semaphore limit for concurrent file reads in `file_producer`. |
| `checkpoint_file` | `str \| None` | `None` | — | Optional checkpoint state file path overrides `<output_dir>/state/checkpoint.json` for `translate`/`improve` runs (`--checkpoint-file` overrides this value). |
| `checkpoint_interval` | `int` | `10` | `>= 1` | Flush the checkpoint atomically after this many completed entries (completed files always flush immediately). |
| `resume` | `bool` | `false` | — | Enable checkpoint resume by default for `translate`/`improve` runs (equivalent to `--resume`). |

**Checkpoint semantics (`translate`/`improve` only):**
- State is stored atomically at `checkpoint_file` or, by default, `<output_dir>/state/checkpoint.json` with schema `{"Version": 1, "Mode": mode, "Files": {file: {"Completed": bool, "Entries": {index: {Name, Original, Translated, Contextual}}}}, "Cache": {"Shared": {orig: translated}, "Contextual": {file: {Name::Original: translated}}}}`.
- Completed entries are keyed by entry index plus `Name` and stripped `Original`, so changed/reordered source entries are re-translated. Failed entries (`succeeded=False`) are never recorded as completed or cached; a file with any failure is marked `Completed=false`.
- `--resume` (or `resume = true`) seeds safe shared/contextual caches, skips completed files (no prompt preparation or LLM calls) and completed entries within partial files, then retries failed/unprocessed entries. Contextual cache entries stay isolated under `{Name}::{Original}` and per-file scope.
- Missing, corrupt, version-mismatched, or mode-mismatched checkpoints log a warning and start a fresh run. A fresh run without `--resume` ignores and overwrites any existing checkpoint. The checkpoint is removed atomically after a fully clean run; it is retained for recovery when any file fails or errors.
- `--resume`/`--checkpoint-file` are rejected in `glossary` mode, and explicit `--resume` cannot be combined with `--retry-failed` (which uses `failed_entries.json` instead).

---

### 2. `[providers.<provider>]` (`ProviderConfig`)

Defines a backend provider, its nested `tiers`, and its nested `models`:

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `api_base` | `str \| None` | `None` | — | Optional OpenAI-compatible endpoint URL (e.g., `"http://localhost:1234/v1"`). |
| `timeout` | `float` | `120.0` | `> 0` | Default request timeout in seconds (overridable per model). |
| `default_api_key` | `str \| None` | `None` | — | Optional fallback API key (e.g., `"local-no-key"`) for keyless local servers when `api_key_env` is unset/empty. |
| `tiers` | `dict[str, TierConfig]` | `{}` | — | Named rate-limit / credential tiers under `[providers.<provider>.tiers.<tier>]`. |
| `models` | `dict[str, ModelConfig]` | `{}` | — | Named model aliases under `[providers.<provider>.models.<model>]`. |

#### `[providers.<provider>.tiers.<tier>]` (`TierConfig`)

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `api_key_env` | `str \| None` | `None` | — | Environment variable name in `.env` containing comma-separated API keys. |
| `max_concurrent` | `int` | `5` | `>= 1` | Maximum simultaneous in-flight requests on this `(provider, tier)`. |
| `rate_limit_delay` | `float` | `0.0` | `>= 0.0` | Minimum spacing in seconds between consecutive requests on this `(provider, tier)`. |
| `quota_cooldown` | `float` | `30.0` | `>= 0.0` | Seconds to sleep between global retry cycles when all routes fail (uses `routes[0].quota_cooldown`). |
| `max_retries` | `int \| None` | `None` | `>= 1` when set | Maximum per-route attempts in one cycle. When `None`, defaults at runtime to `max(len(api_keys), 1)`. |
| `model_suffix` | `str` | `""` | — | Suffix appended to `model_id` unless overridden by `tier_model_ids` (e.g., `":free"` on OpenRouter). |
| `extra_headers` | `dict[str, str]` | `{}` | — | Optional HTTP headers forwarded as `extra_headers` to `litellm.acompletion`. |

#### `[providers.<provider>.models.<model>]` (`ModelConfig`)

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `model_id` | `str` | *(required)* | — | LiteLLM model identifier (e.g., `"openai/qwen3-14b"`, `"gemini/gemma-3-27b-it"`). |
| `temperature` | `float` | `0.1` | `0.0 <= x <= 2.0` | Sampling temperature (overridable per task). |
| `max_tokens` | `int` | `1500` | `>= 1` | Maximum completion tokens (overridable per task). |
| `timeout` | `float \| None` | `None` | `> 0` when set | Per-model timeout override; falls back to `provider.timeout` when `None`. |
| `allowed_tiers` | `list[str] \| None` | `None` | — | Optional allowlist restricting which tiers on this provider may serve this model. |
| `tier_model_ids` | `dict[str, str]` | `{}` | — | Optional per-tier exact LiteLLM model ID overrides (takes precedence over `model_id + model_suffix`). |
| `extra_params` | `dict[str, Any]` | `{}` | — | Additional keyword arguments merged into `litellm.acompletion(**kwargs)`. |

> **TOML Quoting Tip**: Model alias names containing dots (like `"gemini-2.5-flash"` or `"gemma-4-26b"`) must be quoted in TOML table headers: `[providers.gemini.models."gemini-2.5-flash"]`.

---

### 3. `[tasks.<task>]` (`TaskConfig`)

Maps logical tasks (`translate`, `improve`, `improve_glossary`, or custom tasks like `analyze_relationships`) to ordered route chains:

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `primary` | `RouteRef` | *(required)* | Valid `{ provider, tier, model }` | Primary route tried first. |
| `fallbacks` | `list[RouteRef]` | `[]` | Valid `{ provider, tier, model }` items | Ordered fallback routes tried when `primary` exhausts its attempts. |
| `max_global_retries` | `int` | `3` | `>= 0` | Number of full-chain retry cycles **after** the initial pass (total cycles = `max_global_retries + 1`). |
| `temperature` | `float \| None` | `None` | `0.0 <= x <= 2.0` when set | Optional task-level temperature override (takes precedence over `model.temperature`). |
| `max_tokens` | `int \| None` | `None` | `>= 1` when set | Optional task-level `max_tokens` override (takes precedence over `model.max_tokens`). |

Each `RouteRef` contains `{ provider = "...", tier = "...", model = "..." }`.

#### Category-Aware Task Routing (`translate` / `improve`)

When `lom-translate` runs in `translate` or `improve` mode, each entry is classified before task/route resolution:

| Category | Entry criteria | Optional category task | Fallback task |
| --- | --- | --- | --- |
| `story` | `Name` starts with `Story/`, or the prepared prompt data carries `story_context_header` / `script_id` (flowchart-mapped dialogue) | `[tasks.translate_story]` or `[tasks.improve_story]` | `[tasks.translate]` / `[tasks.improve]` |
| `ui` | All other entries (`UI`, `LegendInfo`, items/skills, short non-story labels) | `[tasks.translate_ui]` or `[tasks.improve_ui]` | `[tasks.translate]` / `[tasks.improve]` |

- Category task profiles use the same `TaskConfig` schema (`primary`, `fallbacks`, `max_global_retries`, optional `temperature`/`max_tokens`) and are validated by `_validate_all_task_routes()` like every other task.
- Optional category tasks are resolved via `AppConfig.resolve_task_for_category(mode, category)` (`story`/`ui` only). When a category task is not configured, that category transparently falls back to the default mode task, so existing configs and cache/flowchart behavior work unchanged.
- CLI route overrides (`--provider`, `--tier`, `--model`) are validated at startup against every active category task (`translate`, `translate_story`, `translate_ui` or improve equivalents) and then applied to the selected category task's primary route for each entry.
- `glossary` mode is unaffected: it continues to use `improve_glossary` (falling back to `translate`) without category routing. `config.toml.template` includes commented examples for the optional category task profiles.

---

### 4. `[validation]` (`ValidationConfig`)

Controls dual-tier validation, benign token auto-healing, and bounded corrective re-prompts inside `TranslationEngine.translate_text()` (`src/translator.py`). The table is optional; omitted fields fall back to these defaults:

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `enabled` | `bool` | `true` | — | Master switch for validation during translation. When `false`, outputs skip validation (`validation_outcome="disabled"`). |
| `auto_heal` | `bool` | `true` | — | Normalize benign LLM spacing around markers/tokens/tags (`auto_heal_tokens()`) before validation and post-processing. |
| `soft_max_retries` | `int` | `2` | `>= 0` | Maximum corrective re-prompts for soft-only issues before accepting the candidate with warnings (`"soft_accepted"`). |
| `output_existence` | `bool` | `true` | — | Hard validator: reject empty/whitespace/placeholder responses. |
| `token_integrity` | `bool` | `true` | — | Hard validator: preserve all source tokens/markers (`[|]`, `[||]`, `{...}`, `{{...}}`, `[{...}]`, tags). |
| `rich_text_tag_integrity` | `bool` | `true` | — | Hard validator: balanced/well-formed Unity rich-text tags and attributes. |
| `lingering_cjk` | `bool` | `true` | — | Soft validator: detect untranslated CJK characters left in output. |
| `verbatim_identity` | `bool` | `true` | — | Soft validator: detect Chinese source echoed verbatim. |
| `glossary_compliance` | `bool` | `true` | — | Soft validator: verify matched glossary target terms appear in output. |
| `length_ratio` | `bool` | `true` | — | Soft validator: detect extreme source/target length-ratio anomalies. |
| `length_ratio_min` | `float` | `0.3` | `0.0 < x <= 1.0`, `< length_ratio_max` | Minimum target/source character ratio for sources at least `length_ratio_min_chars`. |
| `length_ratio_max` | `float` | `6.0` | `>= 1.0`, `> length_ratio_min` | Maximum target/source character ratio. |
| `length_ratio_min_chars` | `int` | `6` | `>= 1` | Minimum source length before ratio bounds apply. |
| `short_phrase_max_chars` | `int` | `60` | `>= 1` | Maximum output length allowed for short source phrases below `length_ratio_min_chars`. |

**Runtime semantics:**
- Validation runs in **marker space** on `original_text` (`\r` -> `[|]`, `\n` -> `[||]`) and the raw candidate **before** `postprocess_text()`; the healed candidate from `ValidationResult.healed_text` is then post-processed for output.
- **Hard failure** appends concise Vietnamese corrective feedback (`build_corrective_prompt()`) to the next bounded route/global attempt. If attempts exhaust, the original text is returned with `TranslationResult.succeeded=False` (`validation_outcome="hard_failed"`) so failed outputs are never cached.
- **Soft failure** re-prompts up to `soft_max_retries` on the same attempt; after exhaustion the candidate is accepted with structured warnings (`validation_outcome="soft_accepted"`).
- **Auxiliary non-game-text calls** can pass `translate_text(..., validate_output=False)` to skip game-text validation (for example `tool/build_relationship_matrix.py` JSON enrichment, which records `validation_outcome="not_run"`).

---

### 5. `[batching]` (`BatchingConfig`)

Controls opt-in multi-entry batching for short non-story strings in `translate`/`improve` mode (`Stage 8 / M3.4`). The table is optional; omitted fields fall back to these defaults:

| Field | Type | Default | Constraint | Description |
| --- | --- | --- | --- | --- |
| `enabled` | `bool` | `false` | — | Master switch for multi-entry batch calls. Disabled by default so existing single-entry behavior is unchanged. |
| `batch_size` | `int` | `4` | `>= 2` | Maximum number of eligible entries grouped into one batch call. Chunks with fewer than 2 eligible entries run as normal single-entry calls. |
| `max_entry_chars` | `int` | `80` | `>= 1` | Maximum stripped source text length for an entry to be batch-eligible. |
| `eligible_categories` | `list[str]` | `["ui"]` | Values must be known `ROUTING_CATEGORIES` excluding `"story"` | Categories allowed to join batches. `"story"` is always rejected at config validation; story entries are never batched regardless of this list. |

**Batching semantics:**
- Eligibility requires: `translate`/`improve` mode, batching enabled, entry category in `eligible_categories`, non-empty `Name`/`Text`, not a `SPECIAL_CHARS` entry, `len(Text.strip()) <= max_entry_chars`, and no existing answer from glossary matching, in-run `translation_pairs`, `--old-dir`/`--old-file` cache, or a resumed checkpoint record.
- Eligible entries are grouped by resolved task name (category-aware routing from Stage 7) in source order and chunked by `batch_size`; only chunks of at least 2 entries use `TranslationEngine.translate_batch()`. Story entries, long strings, cached/glossary/resumed entries, and singleton chunks run through the existing single-entry path. Both `process_json_file()` and `retry_failed_entries()` (`--retry-failed`) batch eligible retry entries.
- Batch prompts embed each item's `id` (entry index string), `name`, marker-space `text`, optional `raw_translation`, and optional `glossary_matches`, and require strict JSON output (`{"translations": [{"id": ..., "text": ...}]}`; an optional markdown fence, top-level list, or `translations`/`items` object mapping id to text is also accepted). Every expected id must appear exactly once with non-empty text and no extras.
- Each batch item is validated with `validate_translation()` (auto-heal + hard/soft tiers) and post-processed. If the LLM call fails, the JSON is malformed/partial, ids are missing/duplicated/extra, or any item is hard-invalid or empty, the entire batch fails and the caller falls back to individual `process_entry()` calls for every item in that chunk, preserving output order and never caching or checkpointing failed/invalid results. Soft-only warnings are accepted and counted/logged like single-entry `soft_accepted` results.

---

## Validation & Resolution Semantics

### Startup Validation (`AppConfig._validate_all_task_routes`)

Every `RouteRef` in `primary` and `fallbacks` across all tasks is validated immediately upon loading `config.toml`:

1. `route.provider` exists in `providers`.
2. `route.tier` exists in `providers[route.provider].tiers`.
3. `route.model` exists in `providers[route.provider].models`.
4. If `model.allowed_tiers` is not `None`, `route.tier` must be listed in `model.allowed_tiers`.

Any violation raises a descriptive `ValueError` listing the available providers, tiers, or models.

### Model ID Precedence (`tier_model_ids` vs `model_suffix`)

When resolving a route into a `ResolvedRoute`, `AppConfig.resolve_route()` computes `litellm_model` using:

```python
litellm_model = (
    model_cfg.tier_model_ids.get(route.tier)
    or f"{model_cfg.model_id}{tier_cfg.model_suffix}"
)
```

- **`tier_model_ids[tier]` wins first**: If the model defines an explicit mapping for that tier, it is used verbatim and `tier.model_suffix` is **not** appended.
- **Otherwise `model_id + tier.model_suffix`**: For example, OpenRouter's `free` tier sets `model_suffix = ":free"`, turning `openrouter/deepseek/deepseek-chat-v3-0324` into `openrouter/deepseek/deepseek-chat-v3-0324:free` automatically, while `paid` leaves `model_suffix = ""`.

### Keyless `default_api_key` vs Unconfigured-Route Skip Semantics

`resolve_route()` resolves credentials as follows:

1. `env_keys = parse_api_keys(tier.api_key_env)`
2. If `env_keys` is non-empty:
   - `api_keys = env_keys`
   - `uses_default_key = False`
   - `requires_api_key = bool(tier.api_key_env) and not provider.default_api_key`
3. Else if `provider.default_api_key` is set (e.g., `local_openai` uses `"local-no-key"`):
   - `api_keys = [provider.default_api_key]`
   - `uses_default_key = True`
   - `requires_api_key = False`
4. Else (no env keys and no `default_api_key`):
   - `api_keys = []`
   - `uses_default_key = False`
   - `requires_api_key = bool(tier.api_key_env)`

At runtime in `TranslationEngine.translate_text()`:

- If `route.requires_api_key and not route.api_keys`, the engine logs a warning (`Skipping unconfigured route '...'`) and moves immediately to the next route in the fallback chain.
- If **no** routes in the chain are runnable (`attempted_any_route == False`), the engine aborts immediately without sleeping through `quota_cooldown` cycles.
- You can therefore keep Gemini and OpenRouter in `fallbacks` even if you only supply keys for one provider in `.env`.

### Parameter Override Precedence

| Parameter | Resolution Order (Highest -> Lowest) |
| --- | --- |
| `temperature` | `task.temperature` -> `model.temperature` (default `0.1`) |
| `max_tokens` | `task.max_tokens` -> `model.max_tokens` (default `1500`) |
| `timeout` | `model.timeout` -> `provider.timeout` (default `120.0`) |
| `max_retries` (per-route) | `tier.max_retries` -> `max(len(api_keys), 1)` |

### CLI Route Override Merging (`--provider`, `--tier`, `--model`)

Passing any subset of `--provider`, `--tier`, and `--model` to `lom-translate`, `lom-improve-glossary`, or `lom-build-matrix` calls `config.resolve_task_routes(task_name, provider=..., tier=..., model=...)`:

1. Unspecified fields inherit from `task.primary` (for example, passing only `--tier paid` keeps `task.primary.provider` and `task.primary.model`).
2. The merged `RouteRef` is validated against `providers`, `tiers`, `models`, and `allowed_tiers` (raising a CLI error immediately if invalid, such as pairing `--provider gemini` with a `local_openai` tier/model without also overriding `--tier` and `--model`).
3. The overridden route is placed first, followed by all configured `fallbacks` with exact duplicates `(provider, tier, model)` deduplicated.
4. In `translate`/`improve` modes the override is resolved against the category task selected for each entry (`translate_story`, `translate_ui`, or fallback `translate`; likewise for `improve`), and startup validation checks the override against every active configured category task before `logs/` is created.

---

## Pre-Configured Providers in `config.toml.template`

| Provider | Base URL / Backend | Timeout | Tiers (`api_key_env`) | Tier Limits | Pre-Configured Models (`model_id`) |
| --- | --- | --- | --- | --- | --- |
| `local_openai` | `http://localhost:1234/v1` (LM Studio; also `:8080/v1` llama.cpp, `:8000/v1` vLLM) | `180.0s` | `local` (`LOCAL_OPENAI_API_KEYS`, fallback `default_api_key = "local-no-key"`) | `max_concurrent=2`, `rate_limit_delay=0.0`, `quota_cooldown=5.0`, `max_retries=2` | `qwen3-14b` (`openai/qwen3-14b`) |
| `gemini` | Google AI Studio (via LiteLLM) | `60.0s` | `free` (`GEMINI_FREE_API_KEYS`)<br>`paid` (`GEMINI_PAID_API_KEYS`) | `free`: `5 / 2.0s / 30.0s`<br>`paid`: `15 / 0.2s / 10.0s` | `gemma-4-26b` (`gemini/gemma-4-26b-a4b-it`)<br>`gemma-3-27b` (`gemini/gemma-3-27b-it`)<br>`gemini-2.5-flash` (`gemini/gemini-2.5-flash`) |
| `openrouter` | OpenRouter (via LiteLLM) | `90.0s` | `free` (`OPENROUTER_FREE_API_KEYS`, `model_suffix=":free"`)<br>`paid` (`OPENROUTER_PAID_API_KEYS`) | `free`: `3 / 2.0s / 30.0s`<br>`paid`: `10 / 0.2s / 10.0s` | `deepseek-v3` (`openrouter/deepseek/deepseek-chat-v3-0324`) |

> **Single Gemini AI Studio Free Key Tip**: As noted in `config.toml.template`, for a single AI Studio free-tier key (15 RPM / 1,500 RPD), tune `[providers.gemini.tiers.free]` to `max_concurrent = 2`, `rate_limit_delay = 4.2`, `quota_cooldown = 60.0` (or add multiple keys in `GEMINI_FREE_API_KEYS`).

### Default Task Routing (`config.toml.template`)

All three built-in tasks are configured **local-first** with cloud fallbacks (`max_global_retries = 3`):

- **`[tasks.translate]`**: `local_openai.local.qwen3-14b` -> `gemini.free.gemma-3-27b` -> `gemini.free.gemini-2.5-flash` -> `openrouter.free.deepseek-v3`
- **`[tasks.improve]`**: `local_openai.local.qwen3-14b` -> `gemini.free.gemini-2.5-flash` -> `gemini.free.gemma-3-27b` -> `openrouter.free.deepseek-v3`
- **`[tasks.improve_glossary]`**: `local_openai.local.qwen3-14b` -> `gemini.free.gemini-2.5-flash` -> `openrouter.free.deepseek-v3`

Optional category profiles (`[tasks.translate_story]`, `[tasks.translate_ui]`, `[tasks.improve_story]`, `[tasks.improve_ui]`) are provided as commented examples in `config.toml.template`; leaving them unconfigured falls back to the default tasks above.

---

## Customizing Local Endpoints & Adding Models

To switch `local_openai` from LM Studio to **llama.cpp** or **vLLM**, update `api_base` and `model_id` in `config.toml`:

```toml
[providers.local_openai]
api_base = "http://localhost:8080/v1"  # llama.cpp server (or :8000/v1 for vLLM)
timeout = 180.0
default_api_key = "local-no-key"

[providers.local_openai.models.gemma4-26b]
model_id = "openai/gemma-4-26b-a4b-it"
temperature = 0.1
max_tokens = 1500
extra_params = { top_p = 0.9 }
```

Remember to keep the `openai/` prefix on `model_id` for OpenAI-compatible local servers so LiteLLM routes the request through its OpenAI client against your custom `api_base`.

---

## See Also

- [CLI Usage](./cli-usage.md)
- [Troubleshooting](./troubleshooting.md)
- [System Architecture](./architecture.md)
- [Features & Roadmap](./features.md)
