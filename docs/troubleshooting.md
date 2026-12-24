# Troubleshooting Cookbook

Practical **Issue / Cause / Fix** recipes for common configuration, LLM routing, Unity patching, glossary, and test issues in `lom-vie-translate`.

---

## 1. Missing `config.toml`

- **Symptom**:
  ```text
  Configuration file not found: 'config.toml'. Copy 'config.toml.template' to 'config.toml' and customize your settings, or pass --config-file / set LOM_CONFIG_FILE.
  ```
- **Cause**: `config.toml` is gitignored so local provider settings stay private. `load_config()` checks `-c`/`--config-file`, then `LOM_CONFIG_FILE`, then `./config.toml`.
- **Fix**:
  1. Copy the templates in the repository root:
     ```bash
     cp .env.template .env
     cp config.toml.template config.toml
     ```
  2. Or point to a custom path via `-c /path/to/config.toml` or `LOM_CONFIG_FILE=/path/to/config.toml` in `.env`.

---

## 2. Empty API Keys or Skipped Routes

- **Symptom**:
  ```text
  WARNING Skipping unconfigured route 'gemini.free.gemma-3-27b': no API keys found in env var 'GEMINI_FREE_API_KEYS'.
  ```
  Or the run fails immediately with `All routes failed for task '...' after retries` without waiting for `quota_cooldown`.
- **Cause**:
  - A tier specifies `api_key_env` and its provider has no `default_api_key`, so `requires_api_key` is `True`.
  - Either `.env` does not exist, the env var is blank, or the route you selected via `--provider`/`--tier`/`--model` has no keys configured.
  - When **zero** routes in the chain are runnable (`attempted_any_route == False`), `TranslationEngine` breaks out immediately instead of idling through cooldown cycles.
- **Fix**:
  1. Add one or more comma-separated keys to `.env` for the matching env var (e.g. `GEMINI_FREE_API_KEYS=key1,key2`).
  2. Confirm the env var name in `.env` matches `api_key_env` in `config.toml` (see [Configuration Guide](./configuration.md)).
  3. Remember: failed entries are **never** cached in `translation_pairs`, so after fixing `.env`, simply re-run the command (optionally passing `-old` / `-olf` from a partial run if you want to reuse prior hits).

---

## 3. Local OpenAI-Compatible Server Timeouts, Endpoints, or Model Errors

- **Symptom**: Connection refused (`ConnectionError`), HTTP 404/400 from localhost, or `TimeoutError` during `local_openai.local.*` calls.
- **Cause**:
  - Local server is not running or listens on a different port than `api_base = "http://localhost:1234/v1"`.
  - Model ID is missing the `openai/` prefix required by LiteLLM for custom OpenAI-compatible endpoints, or does not match the model loaded in the server.
  - Heavy 14B–35B local models take longer per prompt than `timeout`, or `max_concurrent` saturates GPU VRAM / KV cache.
- **Fix**:
  1. Match `api_base` to your local runtime:
     - **LM Studio**: `http://localhost:1234/v1`
     - **llama.cpp (`llama-server`)**: `http://localhost:8080/v1`
     - **vLLM**: `http://localhost:8000/v1`
  2. Keep the `openai/` prefix in `model_id` (e.g. `model_id = "openai/qwen3-14b"`).
  3. Keep `max_concurrent = 1` or `2` and increase `timeout = 180.0` (or `300.0` for slower GPUs / long story contexts) under `[providers.local_openai]`.
  4. If your local server requires a bearer token, set `LOCAL_OPENAI_API_KEYS` in `.env`; if keyless, leave `LOCAL_OPENAI_API_KEYS=` empty so `default_api_key = "local-no-key"` is used.

---

## 4. Cloud `429` Rate Limits & Quota Cooldown Tuning

- **Symptom**: Repeated `429 Resource Exhausted` / `RateLimitError` logs on `gemini.free.*` or `openrouter.free.*`, causing slow throughput or fallback exhaustion.
- **Cause**:
  - Google AI Studio's free tier enforces strict per-key limits (e.g., **15 RPM / 1,500 RPD** for a single key), whereas `config.toml.template`'s default `gemini.free` settings (`max_concurrent = 5`, `rate_limit_delay = 2.0`, `quota_cooldown = 30.0`) assume multiple rotated keys.
  - OpenRouter free models (`model_suffix = ":free"`) share upstream free-tier capacity and frequently return transient `429` bursts.
- **Fix**:
  1. **Single Gemini AI Studio free key**: Update `[providers.gemini.tiers.free]` in `config.toml`:
     ```toml
     [providers.gemini.tiers.free]
     api_key_env = "GEMINI_FREE_API_KEYS"
     max_concurrent = 2
     rate_limit_delay = 4.2
     quota_cooldown = 60.0
     ```
  2. **Multiple keys (recommended)**: Provide comma-separated keys in `.env` (`GEMINI_FREE_API_KEYS=key1,key2,key3`). `KeyPool` automatically rotates keys round-robin per `(provider, tier)`, and default `max_retries` scales to `len(api_keys)`.
  3. **Fallback ordering**: Place a local model or a secondary provider/tier in `fallbacks`, and raise `max_global_retries` if you want more cooldown-separated retry cycles.

---

## 5. Restoring `Mortal_Data/` from `.bak` Backups

- **Symptom**: Need to revert an installed Vietnamese patch back to the original *Legend of Mortal* assets (or before a game update / Steam file verification).
- **Cause**: `lom-patch-game --mode install` copies each modified Unity asset into `Mortal_Data/` after saving the original file as `<asset>.bak` (only when `<asset>.bak` does not already exist, so repeated installs never overwrite your original backup).
- **Fix**:
  - Run the built-in restore command:
    ```bash
    .venv/bin/lom-patch-game \
        --mode restore \
        --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data
    ```
    This copies every `*.bak` in `Mortal_Data/` back to `<asset>` and deletes the `.bak` file.
  - If you installed using the standalone patch bundle (`patch_output/`), you can equivalently run `patch_output/uninstall_patch.sh` (Linux/macOS) or `patch_output\uninstall_patch.bat` (Windows).
  - **Best practice**: When iterating on translations, prefer `--mode build` (which keeps `Mortal_Data/` strictly read-only) until you are ready to test in-game.

---

## 6. Late `"Language"` Key (> 4096 Bytes) & `entries.Array` vs Direct List JSONs

- **Symptom**: Confusion over why some JSON files are skipped by `lom-translate`, or why legacy `tool/` scripts return empty output on direct-list JSONs.
- **Cause**:
  - `file_producer` (`src/main.py`) reads the first 4096 bytes for a fast `"Language": "ChineseSimplified"` check:
    - If `"Language": "ChineseSimplified"` is found in the first 4096 bytes -> queued immediately.
    - If a *different* `"Language"` value is found in the first 4096 bytes -> fast-skipped.
    - If `"Language"` does not appear in the first 4096 bytes (e.g., `"entries"` appears first in the JSON) -> falls back to reading and parsing the full JSON file to check `data.get("Language") == "ChineseSimplified"`. Invalid JSON files are logged and skipped.
  - Core modules (`src/file_processor.py`, `src/prompt_preparer.py`, `src/glossary.py`, `src/unity_assets.py`, `tool/translation_mapper.py`, `tool/improve_glossary.py`) all use `parse_json_entries()` and support **both** `{"entries": {"Array": [...]}}` and `{"entries": [...]}`.
  - However, legacy scripts `tool/create_glossary.py` and `tool/filter_entries_by_category.py` still read `data.get("entries", {}).get("Array", [])` directly.
- **Fix**:
  1. Ensure every source file you want translated has top-level `"Language": "ChineseSimplified"` and valid UTF-8 JSON.
  2. For glossary generation from either JSON schema, prefer `.venv/bin/lom-translate -m glossary` instead of legacy `tool/create_glossary.py`.

---

## 7. Glossary Outdated Terms, Anonymous Names, and Failed Glossary Translations

- **Symptom**:
  - Certain character entries (`？？？`, `???`, `蒙面人`, `少女`, `玄衣少年`, `斗笠人`, `商人`) or `{title}` strings do not appear in `glossary.json`.
  - Previously translated glossary entries were re-translated after a game update.
  - `Glossary sync summary` reports `failed > 0`.
- **Cause**:
  - `_should_skip_candidate()` intentionally filters `SPECIAL_CHARS`, `ANONYMOUS_CHARACTER_NAMES`, `{title}`/`{{title}}` templates, and pure numeric/punctuation strings so anonymous speakers never corrupt character name lookup or overwrite real `vi_name` values in `story_flowchart.json` / `relationship_matrix.json`.
  - `_match_curated_character()` also guards curated character IDs and `_` variant IDs so mismatched Chinese source text is never force-mapped to a curated Vietnamese name.
  - When a game update changes the `Original` Chinese text for an existing `Name`, `autocheck_and_sync_glossary()` marks it outdated, invalidates the stale translation, and re-translates it (`outdated_updated`).
  - Failed/empty LLM calls during glossary sync are **never** written to `glossary.json` so broken Chinese text cannot poison downstream translations.
- **Fix**:
  1. To retry only missing/failed glossary terms without running the full translation pipeline, re-run:
     ```bash
     .venv/bin/lom-translate -c config.toml -m glossary -id Resource/LeanLocalJson -gf Resource/glossary/glossary.json
     ```
     In-sync entries are preserved with 0 LLM calls.
  2. To keep a fixed glossary untouched during a `translate`/`improve` run, pass `--no-auto-glossary` (or set `auto_sync_glossary = false` in `[run]`).

---

## 8. `pytest-asyncio` `asyncio_default_fixture_loop_scope` Deprecation Warning (Resolved)

- **Symptom**: An older test run emits:
  ```text
  PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
  The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope.
  ```
- **Cause**: `pytest-asyncio >= 0.24` warns when `asyncio_mode = "auto"` is set under `[tool.pytest.ini_options]` without explicitly setting `asyncio_default_fixture_loop_scope`.
- **Fix / current status**: `pyproject.toml` now configures:
  ```toml
  [tool.pytest.ini_options]
  testpaths = ["tests"]
  asyncio_mode = "auto"
  asyncio_default_fixture_loop_scope = "function"
  ```
  With this repository config, `.venv/bin/pytest -v` emits no deprecation warning. If you run against an alternate config file that omits it, pass `.venv/bin/pytest -v -o asyncio_default_fixture_loop_scope=function`. For full test suite guidance, see [Testing & QA](./testing.md).

---

## 9. Common CLI & Environment Pitfalls

| Symptom | Cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: No module named 'litellm'` (or `pydantic`) | Invoked system `python` / `pytest` instead of `.venv` | Always run `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`, `.venv/bin/lom-*`, or `uv run ...`. Run `uv sync --group dev` if `.venv` is missing. |
| `error: --raw-dir is required for --mode=improve` | Running `-m improve` without `-rd` / `--raw-dir` (or `[run].raw_dir`) | Pass `-rd /path/to/raw_jsons` or configure `raw_dir` in `[run]`. |
| `error: Provide either --old-dir or --old-file for caching, not both.` | Both `-old` and `-olf` set via CLI and/or `[run]` | Specify only one of `--old-dir` or `--old-file`. |
| `error: unrecognized arguments: --src-folder` (or `--input_file`) | Mixing hyphenated and underscored flags across `tool/` scripts | Legacy `tool/create_glossary.py`, `tool/filter_entries_by_category.py`, and `tool/filter_languages.py` use **underscores** (`--src_folder`, `--dst_base_folder`, `--output_json`, `--output_txt`). `tool/convert_translation_details.py` and all `lom-*` scripts use **hyphens**. See [CLI Usage](./cli-usage.md). |
| `error: Invalid route configuration for task '...': ...` | Overriding `--provider` without matching `--tier`/`--model`, or selecting a tier disallowed by `allowed_tiers` | Specify compatible `--provider`, `--tier`, and `--model` values defined in `config.toml` (see [Configuration Guide](./configuration.md)). |

---

## See Also

- [Configuration Guide](./configuration.md)
- [CLI Usage](./cli-usage.md)
- [Game-Text Integrity](./game-text-integrity.md)
- [Testing & QA](./testing.md)
- [Documentation Home](./README.md)
