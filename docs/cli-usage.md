# CLI Usage & Tools Reference

> **Environment Rule**: Always invoke Python and CLI commands through `.venv/bin/...` or `uv run ...` — never system `python`, `python3`, or `pip`.

First-time setup:

```bash
uv sync --group dev
cp .env.template .env
cp config.toml.template config.toml
.venv/bin/pre-commit install --install-hooks
.venv/bin/pre-commit install --hook-type commit-msg
```

---

## Installed Console Scripts (`pyproject.toml`)

Seven console scripts are installed into `.venv/bin/` via `uv sync`:

| Console Script | Module Entry Point | Purpose |
| --- | --- | --- |
| `.venv/bin/lom-translate` | `src.main:main` | Main translation, improvement, and glossary sync pipeline |
| `.venv/bin/lom-improve-glossary` | `tool.improve_glossary:main_cli` | Async LLM refinement of an existing glossary JSON |
| `.venv/bin/lom-unpack-game` | `tool.unpack_game:main_cli` | Zero-UABEA extractor for `Mortal_Data/` -> JSONs, flowchart & matrix |
| `.venv/bin/lom-patch-game` | `tool.patch_game:main_cli` | Zero-UABEA Unity patch builder, installer (`.bak` backup), and restorer |
| `.venv/bin/lom-build-flowchart` | `tool.build_story_flowchart:main_cli` | Standalone `story_flowchart.json` builder from `Mortal_Data/` |
| `.venv/bin/lom-build-matrix` | `tool.build_relationship_matrix:main_cli` | Standalone `relationship_matrix.json` builder (with optional LLM enrichment) |
| `.venv/bin/lom-export-diff` | `tool.export_diff:main_cli` | Export side-by-side HTML/CSV proofreading diffs from `translation_details.json` |

Every console script can also be executed as `.venv/bin/python -m <module>` or `uv run <script>`.

---

## Zero-UABEA 3-Step Localization Workflow

### Step 1 — Unpack `Mortal_Data/` (Read-Only)

Extracts all `ChineseSimplified` `LeanLanguageCSV` JSONs, `story_flowchart.json`, and `relationship_matrix.json` directly from the game directory without modifying game files:

```bash
.venv/bin/lom-unpack-game \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data \
    --output-json-dir Resource/LeanLocalJson \
    --flowchart-file Resource/story_flowchart.json \
    --relationship-file Resource/relationship_matrix.json
```

### Step 2 — Check/Sync Glossary & Translate (or Improve)

```bash
# Optional standalone glossary check & sync (creates/updates glossary.json + .txt & syncs character vi_name)
.venv/bin/lom-translate \
    -c config.toml \
    -m glossary \
    -id Resource/LeanLocalJson \
    -gf Resource/glossary/glossary.json \
    -ff Resource/story_flowchart.json \
    -rf Resource/relationship_matrix.json

# Translate with story dialogue context & Vietnamese xưng hô rules
# (automatically runs pre-flight glossary sync when auto_sync_glossary = true; pass --no-auto-glossary to skip)
.venv/bin/lom-translate \
    -c config.toml \
    -m translate \
    -id Resource/LeanLocalJson \
    -od translated_output \
    -ff Resource/story_flowchart.json \
    -rf Resource/relationship_matrix.json \
    -dw 4
```

### Step 3 — Build Patch, Install, or Restore `.bak` Backups

```bash
# 3a. Build standalone patch folder + install/uninstall scripts + zip (Mortal_Data stays untouched)
.venv/bin/lom-patch-game \
    --mode build \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data \
    --json-dir translated_output/json \
    --output-patch-dir patch_output \
    --zip

# 3b. Install patch directly from translated JSONs (creates <asset>.bak backups first)
.venv/bin/lom-patch-game \
    --mode install \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data \
    --json-dir translated_output/json

# 3c. Or install from an already-built patch directory
.venv/bin/lom-patch-game \
    --mode install \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data \
    --patch-dir patch_output

# 3d. Restore original .bak backups inside Mortal_Data
.venv/bin/lom-patch-game \
    --mode restore \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data
```

---

## Main CLI: `lom-translate` (`src/main.py`)

Any omitted path or mode option falls back to `[run]` in `config.toml` (see [Configuration Guide](./configuration.md)).

### Mode 1: `glossary` (`-m glossary`)

Extracts structured candidates (`characters`, `martial_arts`, `locations`, `items_lore`) directly from `ChineseSimplified` JSONs in `--input-dir` (no `--old-dir` or pre-translated folder needed), runs the 3-way outdated/in-sync/missing check, translates missing/outdated terms via task `improve_glossary` (falling back to `translate` if `improve_glossary` is not defined), writes `glossary.json` + `glossary.txt` (creating `-gf` if missing), syncs `vi_name` into `story_flowchart.json` and `relationship_matrix.json`, and exits **without** creating `output_dir/(json, details, pairs)`:

```bash
.venv/bin/lom-translate \
    -c config.toml \
    -m glossary \
    -id Resource/LeanLocalJson \
    -gf Resource/glossary/glossary.json \
    -ff Resource/story_flowchart.json \
    -rf Resource/relationship_matrix.json
```

### Mode 2: `translate` (`-m translate`)

Translates source JSON files into Vietnamese using task `translate`. Runs pre-flight glossary auto-check & sync automatically when `[run].auto_sync_glossary = true` (pass `--no-auto-glossary` to load existing glossaries as-is):

```bash
.venv/bin/lom-translate \
    -c config.toml \
    -m translate \
    -id Resource/LeanLocalJson \
    -od translated_output \
    -jod translated_output/json \
    -dod translated_output/details \
    -pod translated_output/pairs \
    -gf Resource/glossary/glossary.json

# With runtime route override and pre-flight glossary sync skipped:
.venv/bin/lom-translate \
    --mode translate \
    --input-dir Resource/LeanLocalJson \
    --output-dir translated_output \
    --no-auto-glossary \
    --provider gemini \
    --tier free \
    --model gemma-3-27b
```

### Mode 3: `improve` (`-m improve`)

Refines existing raw translations in `--raw-dir` against Chinese originals in `--input-dir` using task `improve`. Uses `CONTEXT_AWARE_IMPROVE_RULE_PROMPT` whenever a flowchart is active on a `Story/` entry:

```bash
.venv/bin/lom-translate \
    -c config.toml \
    -m improve \
    -id Resource/LeanLocalJson \
    -rd raw_translations \
    -od improved_output \
    -gf Resource/glossary/glossary.json \
    -olf old_translations/translation_details.json \
    -ff Resource/story_flowchart.json \
    -rf Resource/relationship_matrix.json \
    --provider openrouter \
    --tier paid \
    --model deepseek-v3
```

### Category-Aware Task Routing (`translate` / `improve`)

`translate` and `improve` runs classify every entry before resolving its task:

- **Story (`story`)**: entries whose `Name` starts with `Story/`, or flowchart-mapped dialogue carrying story context / `script_id` (including `improve` runs). Uses optional `[tasks.translate_story]` / `[tasks.improve_story]` when configured, otherwise `[tasks.translate]` / `[tasks.improve]`.
- **UI (`ui`)**: all remaining entries (`UI`, `LegendInfo`, items/skills, and short non-story labels). Uses optional `[tasks.translate_ui]` / `[tasks.improve_ui]` when configured, otherwise `[tasks.translate]` / `[tasks.improve]`.

Missing category task profiles fall back per category to the default task, so existing `config.toml` files behave unchanged. `--provider` / `--tier` / `--model` overrides are validated against every active configured category task before `logs/` is created and applied to whichever task each entry resolves to. Story entries keep script ordering, live dialogue windows, and `{Name}::{Original}` cache isolation. `glossary` mode does not use category routing.

### Opt-In Multi-Entry Batching (`[batching]`)

`translate` and `improve` runs support opt-in batching of short non-story strings via `[batching]` in `config.toml` (`enabled = false` by default, `batch_size = 4`, `max_entry_chars = 80`, `eligible_categories = ["ui"]`). Story entries, long/`SPECIAL_CHARS` strings, entries already answered by glossary/pairs/old-cache/checkpoint, and chunks smaller than 2 entries always use the single-entry path. Eligible entries are grouped by resolved category task and sent in one strict-JSON multi-item call (normal runs and `--retry-failed`); every item is validated, and any malformed/partial/hard-invalid response automatically falls back to individual calls for every item in that chunk without changing output order or caching failures. See [Configuration Guide](./configuration.md#5-batching-batchingconfig) for the full schema and semantics.

### Failed-Entries Report & `--retry-failed`

Any `translate` or `improve` run that leaves failed entries atomically writes `<output_dir>/failed_entries.json`:

```json
{
  "Mode": "translate",
  "FailedCount": 1,
  "Entries": [
    {
      "File": "sample.json",
      "Index": 3,
      "Name": "Story/Fail",
      "Original": "原文{title}",
      "Mode": "translate",
      "Task": "translate",
      "Route": "local.t.m",
      "Error": "local.t.m: hard validation failed: missing_tokens=['{title}']",
      "ValidationOutcome": "hard_failed",
      "ValidationRetries": 1,
      "ValidationWarnings": ["Missing required tokens: ['{title}']"]
    }
  ]
}
```

- The report is written only when failures exist; `Index` is omitted when unavailable, and a subsequent clean run removes any stale report.
- `--retry-failed <path>` reloads a report (the object schema above, a top-level list, or an `Entries`/`entries`/`FailedEntries` field), reprocesses only matching entries in `translate`/`improve` mode, and skips pre-flight glossary auto-sync. Missing/malformed reports (requiring `File`, `Name`, and `Original`) and `glossary` mode are rejected before `logs/` is created.
- Retry groups entries by source `File`, matches by `Index` + `Name` + stripped `Original` (with a `Name`/`Original` scan fallback), and preserves flowchart script ordering and dialogue windows for mapped story entries. Existing successful output JSON entries, `translation_details.json` records, and `translation_pairs.txt` lines remain intact; per-file JSONs, details, pairs, and the report itself are updated atomically only for recovered entries. Failed retries stay uncached, keep original text, and remain recorded with updated error/validation metadata; the report is removed when nothing remains failed.

```bash
.venv/bin/lom-translate \
    -c config.toml \
    -m translate \
    -id Resource/LeanLocalJson \
    -od translated_output \
    --retry-failed translated_output/failed_entries.json
```

### Crash-Safe Checkpoint & `--resume`

`translate`/`improve` runs persist incremental progress to `<output_dir>/state/checkpoint.json` (override with `[run].checkpoint_file` or `--checkpoint-file`) and flush atomically after every completed file or `checkpoint_interval` completed entries:

- Completed entries store `Name`, stripped `Original`, `Translated`, and `Contextual` keyed by file and index; failed entries (`succeeded=False`) are never marked completed or cached.
- Safe shared cache and per-file story-contextual cache (`{Name}::{Original}`) are checkpointed so resumed runs preserve cache behavior without cross-speaker collisions.
- Pass `--resume` (or set `[run].resume = true`) to skip fully completed files without prompt preparation or LLM calls, reuse completed entries in partial files, reconstruct optional dialogue windows, and retry only remaining failed/unprocessed entries.
- A clean run removes the checkpoint; interrupted or error runs retain it. Missing, corrupt, version-mismatched, or mode-mismatched checkpoints log a warning and start fresh. Running without `--resume` ignores any existing checkpoint and starts a fresh run.
- `--resume`/`--checkpoint-file` are rejected in `glossary` mode, and explicit `--resume` cannot be combined with `--retry-failed`.

```bash
# Resume an interrupted multi-hour run without duplicate LLM calls
.venv/bin/lom-translate \
    -c config.toml \
    -m translate \
    -id Resource/LeanLocalJson \
    -od translated_output \
    --resume
```

### Dry-Run Preview (`--dry-run`)

`--dry-run` previews a `translate`/`improve` run with **zero LLM calls** and without writing translation outputs, checkpoints, reports, or log files:

- Skips pre-flight glossary LLM sync (loads existing glossary/cache files read-only) and keeps logging console-only.
- Reports files/entries scanned, estimated cache hits (`glossary`, in-run `pairs`, `old_cache`), empty/`SPECIAL_CHARS` skips, entries needing translation by category (`story`/`ui`), estimated source character and token volume (`ceil(chars / 4)` heuristic), category-to-task mapping, and the active route chain for each active task.
- Output directories are not created and per-file JSONs, `translation_details.json`, `translation_pairs.txt`, `failed_entries.json`, and checkpoint state are never written.
- Rejected in `glossary` mode and when combined with `--retry-failed`.

```bash
.venv/bin/lom-translate \
    -c config.toml \
    -m translate \
    -id Resource/LeanLocalJson \
    -od translated_output \
    -ff Resource/story_flowchart.json \
    --dry-run
```

### Full Flag Table (`lom-translate` / `src.main`)

Verified directly against `build_parser()` in `src/main.py`:

| Short | Long | Type / Choices | Default / Fallback | Description |
| --- | --- | --- | --- | --- |
| `-c` | `--config-file` | `str` | `LOM_CONFIG_FILE` or `config.toml` | Path to TOML configuration file. |
| `-m` | `--mode` | `translate` \| `improve` \| `glossary` | `[run].mode` (`"translate"`) | Operation mode. |
| `-id` | `--input-dir` | `str` | `[run].input_dir` | Input directory containing source `*.json` files (must exist and contain at least one `*.json`). |
| `-od` | `--output-dir` | `str` | `[run].output_dir` | Base output directory (unused in `glossary` mode). |
| `-rd` | `--raw-dir` | `str` | `[run].raw_dir` | Raw translations directory (**required** when `mode == "improve"`). |
| `-jod` | `--json-output-dir` | `str` | `[run].json_output_dir` or `<output_dir>/json` | Output directory for per-file translated JSONs. |
| `-dod` | `--details-output-dir` | `str` | `[run].details_output_dir` or `<output_dir>/details` | Output directory for `translation_details.json`. |
| `-pod` | `--pairs-output-dir` | `str` | `[run].pairs_output_dir` or `<output_dir>/pairs` | Output directory for `translation_pairs.txt`. |
| `-gf` | `--glossary-file` | `str` | `[run].glossary_file` (or all `*.json` in `[run].glossary_dir`) | Specific glossary `.json` or `.txt` file (auto-created/synced when auto-sync is active). |
| — | `--no-auto-glossary` | flag (`store_true`) | `False` | Skip pre-flight glossary auto-check & sync before `translate`/`improve` runs. |
| `-old` | `--old-dir` | `str` | `[run].old_dir` | Optional directory of previous translated JSONs for cache reuse (**mutually exclusive** with `-olf`). |
| `-olf` | `--old-file` | `str` | `[run].old_file` | Optional single previous translation file for cache reuse (**mutually exclusive** with `-old`). |
| `-ff` | `--flowchart-file` | `str` | `[run].flowchart_file` | Path to `story_flowchart.json` (must exist if explicitly passed via CLI; warning-and-continue if configured in TOML and missing). |
| `-rf` | `--relationship-file` | `str` | `[run].relationship_file` | Path to `relationship_matrix.json` (must exist if explicitly passed via CLI; warning-and-continue if configured in TOML and missing). |
| `-dw` | `--dialogue-window` | `int` (`>= 0`) | `[run].dialogue_window` (`4`) | Number of preceding dialogue turns injected into the sliding context window. |
| — | `--retry-failed` | `str` | `None` | Path to a `failed_entries.json` report; reprocess only failed entries atomically (`translate`/`improve` only; skips pre-flight glossary sync). |
| — | `--resume` | flag (`store_true`) | `[run].resume` (`False`) | Resume from the checkpoint file, skipping completed entries/files without LLM calls (`translate`/`improve` only; cannot combine with `--retry-failed`). |
| — | `--checkpoint-file` | `str` | `[run].checkpoint_file` or `<output_dir>/state/checkpoint.json` | Override checkpoint state path (`translate`/`improve` only). |
| — | `--dry-run` | flag (`store_true`) | `False` | Preview cache hits, category counts, estimated volume, and active routes with zero LLM calls and no output/state/log artifacts (`translate`/`improve` only; rejected with `--retry-failed`). |
| — | `--provider` | `str` | `task.primary.provider` | Override primary provider for the selected task (category task if configured, otherwise the mode task). |
| — | `--tier` | `str` | `task.primary.tier` | Override primary tier for the selected task (category task if configured, otherwise the mode task). |
| — | `--model` | `str` | `task.primary.model` | Override primary model alias for the selected task (category task if configured, otherwise the mode task). |

---

## User Utility Scripts Reference (`tool/`)

`tool/` contains 11 user/CLI utilities plus a developer guardrail script (`tool/dev_checks.py`, documented separately below).

> **Important Flag-Style Note**: The 7 modern tools (`unpack_game`, `patch_game`, `build_story_flowchart`, `build_relationship_matrix`, `improve_glossary`, `translation_mapper`, `export_diff`) plus `convert_translation_details.py` use **hyphenated** flags (`--input-file`, `--mortal-data-dir`). The 3 legacy folder scripts (`create_glossary.py`, `filter_entries_by_category.py`, `filter_languages.py`) use **underscored** flags (`--src_folder`, `--dst_base_folder`). Exact flag names are verified below.

### 1. `tool/unpack_game.py` (`lom-unpack-game`)

Extracts `LeanLanguageCSV` JSONs, `story_flowchart.json`, and `relationship_matrix.json` directly from `Mortal_Data/` (strictly read-only).

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `-md` | `--mortal-data-dir` | Yes | — | Path to `Mortal_Data/` directory. |
| `-od` | `--output-json-dir` | No | `Resource/LeanLocalJson` | Output directory for unpacked JSON files. |
| `-ff` | `--flowchart-file` | No | `Resource/story_flowchart.json` | Output path for `StoryFlowchart` JSON. |
| `-rf` | `--relationship-file` | No | `Resource/relationship_matrix.json` | Output path for `RelationshipMatrix` JSON. |
| — | `--language` | No | `ChineseSimplified` | Language table to extract from `LeanLanguageCSV` assets. |
| `-gf` | `--glossary-file` | No | `None` | Optional glossary file to enrich Vietnamese character names in the matrix. |
| — | `--skip-json` | No | `False` | Skip extracting `LeanLocalJson` files. |
| — | `--skip-flowchart` | No | `False` | Skip building `story_flowchart.json` (also skips building `relationship_matrix.json`). |
| — | `--skip-relationship` | No | `False` | Skip building `relationship_matrix.json`. |

```bash
.venv/bin/lom-unpack-game \
    -md /path/to/LegendOfMortal/Mortal_Data \
    -od Resource/LeanLocalJson \
    -ff Resource/story_flowchart.json \
    -rf Resource/relationship_matrix.json
```

---

### 2. `tool/patch_game.py` (`lom-patch-game`)

Builds standalone Unity v22 asset patches, installs them with `.bak` backups, or restores backups.

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| — | `--mode` | No | `build` | Action: `build`, `install`, or `restore`. |
| `-md` | `--mortal-data-dir` | Yes | — | Path to the game's `Mortal_Data/` directory. |
| `-jd` | `--json-dir` | No | `translated_output/json` | Directory containing translated JSON files (`build` mode, or `install` mode without `--patch-dir`). |
| `-opd` | `--output-patch-dir` | No | `patch_output` | Output directory for generated patch assets, scripts, and optional zip (`build` mode). |
| `-pd` | `--patch-dir` | No | `None` | Existing patch directory (containing `Mortal_Data/`) to install in `install` mode. |
| — | `--zip` | No | `False` | Bundle output patch directory into `<output-patch-dir>/lom_vietnamese_patch.zip` (`build` mode). |

```bash
.venv/bin/lom-patch-game --mode build -md /path/to/Mortal_Data -jd translated_output/json -opd patch_output --zip
.venv/bin/lom-patch-game --mode install -md /path/to/Mortal_Data -pd patch_output
.venv/bin/lom-patch-game --mode restore -md /path/to/Mortal_Data
```

---

### 3. `tool/build_story_flowchart.py` (`lom-build-flowchart`)

Standalone CLI to regenerate `story_flowchart.json` from `Mortal_Data/`.

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `-md` | `--mortal-data-dir` | Yes | — | Path to `Mortal_Data/` directory. |
| `-o` | `--output` | No | `Resource/story_flowchart.json` | Output path for `story_flowchart.json`. |
| — | `--compact` | No | `False` | Write minified JSON (`indent=None`) instead of indented JSON (`indent=2`). |

```bash
.venv/bin/lom-build-flowchart -md /path/to/Mortal_Data -o Resource/story_flowchart.json
```

---

### 4. `tool/build_relationship_matrix.py` (`lom-build-matrix`)

Builds `relationship_matrix.json` from a `story_flowchart.json`, with optional glossary enrichment and optional LLM refinement of the top interacting character pairs (uses task `analyze_relationships` if defined in `config.toml`, otherwise falls back to `translate`).

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `-ff` | `--flowchart-file` | No | `Resource/story_flowchart.json` | Path to input `story_flowchart.json`. |
| `-o` | `--output` | No | `Resource/relationship_matrix.json` | Output path for `relationship_matrix.json`. |
| `-gf` | `--glossary-file` | No | `None` | Optional glossary JSON/TXT file to enrich Vietnamese character names. |
| — | `--enrich-with-llm` | No | `False` | Enrich top interacting pairs via LLM. |
| `-c` | `--config-file` | No | `None` | Path to TOML config file (used with `--enrich-with-llm`). |
| `-jd` | `--json-dir` | No | `None` | Optional unpacked `LeanLocalJson` directory to attach sample Chinese dialogues for `--enrich-with-llm`. |
| — | `--max-pairs` | No | `20` | Maximum number of top interacting pairs to enrich when `--enrich-with-llm` is set. |
| — | `--provider` | No | `None` | Override primary provider for LLM enrichment. |
| — | `--tier` | No | `None` | Override primary tier for LLM enrichment. |
| — | `--model` | No | `None` | Override primary model alias for LLM enrichment. |

```bash
.venv/bin/lom-build-matrix \
    -ff Resource/story_flowchart.json \
    -o Resource/relationship_matrix.json \
    -gf Resource/glossary/glossary.json \
    --enrich-with-llm \
    -c config.toml \
    -jd Resource/LeanLocalJson \
    --max-pairs 20
```

---

### 5. `tool/improve_glossary.py` (`lom-improve-glossary`)

Refines every entry in an existing glossary JSON asynchronously via task `improve_glossary` in `config.toml` and writes `<output-dir>/improved_glossary_prompts_<stem>.json` with fields `Name`, `Original`, `RawTranslated`, and `Translated`.

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `-c` | `--config-file` | No | `LOM_CONFIG_FILE` or `config.toml` | Path to TOML configuration file. |
| `-gf` | `--glossary-file` | Yes | — | Path to the input glossary JSON file. |
| `-od` | `--output-dir` | Yes | — | Directory to save the improved glossary JSON. |
| — | `--provider` | No | `None` | Override primary provider for task `improve_glossary`. |
| — | `--tier` | No | `None` | Override primary tier for task `improve_glossary`. |
| — | `--model` | No | `None` | Override primary model alias for task `improve_glossary`. |

```bash
.venv/bin/lom-improve-glossary \
    -c config.toml \
    -gf Resource/glossary/glossary.json \
    -od improved_output \
    --provider gemini \
    --tier free \
    --model gemma-3-27b
```

---

### 6. `tool/create_glossary.py` *(Legacy Helper — Underscored Flags)*

Aggregates matching `ChineseSimplified` original and already-translated JSON folders (`entries.Array` schema) into a JSON glossary and a deduplicated `.txt` glossary, skipping keys containing `Desc`, `desc`, `intro`, `Intro`, `Dialog`, `dialog`, `talking`, or `Talking`. For building/syncing glossaries directly from source JSONs without a pre-translated folder, prefer `.venv/bin/lom-translate -m glossary`.

| Flag | Required | Description |
| --- | --- | --- |
| `--src_folder` | Yes | Source folder containing original Chinese JSON files. |
| `--tgt_folder` | Yes | Target folder containing already-translated JSON files. |
| `--output_json` | Yes | Output path for the aggregated JSON glossary. |
| `--output_txt` | Yes | Output path for the deduplicated TXT glossary. |

```bash
.venv/bin/python tool/create_glossary.py \
    --src_folder Resource/LeanLocalJson \
    --tgt_folder translated_output/json \
    --output_json Resource/glossary/glossary.json \
    --output_txt Resource/glossary/glossary.txt
```

---

### 7. `tool/filter_entries_by_category.py` *(Underscored Flags)*

Copies JSON files (`entries.Array` schema) into `Story/`, `LegendInfo/`, and/or `Other/` subdirectories under `--dst_base_folder` based on entry `Name` prefixes (`Story/`, `LegendInfo/`).

| Flag | Required | Description |
| --- | --- | --- |
| `--src_folder` | Yes | Source folder containing input JSON files. |
| `--dst_base_folder` | Yes | Destination base folder for categorized copies. |

```bash
.venv/bin/python tool/filter_entries_by_category.py \
    --src_folder Resource/LeanLocalJson \
    --dst_base_folder Resource/categorized_jsons
```

---

### 8. `tool/filter_languages.py` *(Underscored Flags)*

Copies JSON files into per-`Language` subdirectories (e.g., `ChineseSimplified/`, `English/`, `Unknown/`) under `--dst_base_folder`.

| Flag | Required | Description |
| --- | --- | --- |
| `--src_folder` | Yes | Source folder containing input JSON files. |
| `--dst_base_folder` | Yes | Destination base folder for language-filtered copies. |

```bash
.venv/bin/python tool/filter_languages.py \
    --src_folder Resource/all_jsons \
    --dst_base_folder Resource/by_language
```

---

### 9. `tool/convert_translation_details.py` *(Hyphenated Flags)*

Converts legacy dictionary-format `translation_details.json` (`{name: {original, final, raw?}}`) to the current list format (`[{"Name", "Original", "Translated", "Raw"?}]`).

| Flag | Required | Description |
| --- | --- | --- |
| `--input-file` | Yes | Path to the legacy dictionary-format `translation_details.json`. |
| `--output-file` | Yes | Output path for the converted list-format JSON. |

```bash
.venv/bin/python tool/convert_translation_details.py \
    --input-file old_details.json \
    --output-file translation_details.json
```

---

### 10. `tool/translation_mapper.py` *(Hyphenated Flags)*

Inspects input JSON entries (`entries.Array` or direct `entries` list) alongside matched glossary terms and prints the mapped records to stdout. When `--input-dir` is provided without `-c`/`--config-file`, `config.toml` is not required.

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `-c` | `--config-file` | No | `None` | Path to TOML config file (loaded when `--input-dir` is omitted or `-c` is explicitly passed). |
| — | `--input-dir` | No | `[run].input_dir` | Directory containing input JSON files (no `config.toml` needed if passed without `-c`). |
| — | `--glossary-file` | No | `[run].glossary_file` or `Resource/glossary` | Specific glossary file to match against. |

```bash
.venv/bin/python -m tool.translation_mapper \
    --input-dir Resource/LeanLocalJson \
    --glossary-file Resource/glossary/glossary.json
```

---

### 11. `tool/export_diff.py` (`lom-export-diff`)

Exports a UTF-8 side-by-side proofreading diff (HTML or CSV) from `translation_details.json` with optional glossary highlights and validation warnings joined from `failed_entries.json`. Can also be used programmatically via `render_diff_html()`, `render_diff_csv()`, and `export_diff()` after importing `tool.export_diff` (no import-time side effects).

| Short | Long | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `-d` | `--details` | No | `translated_output/details/translation_details.json` | Path to `translation_details.json` (list schema, or object with `Entries`/`entries`/`Details`). |
| `-o` | `--output` | No | `translated_output/proofreading_diff.html` | Output path; `.csv` suffix selects CSV when `--format` is omitted, otherwise HTML. |
| — | `--format` | No | `None` | Explicit output format: `html` or `csv`. |
| `-gf` | `--glossary-file` | No | `None` | Optional glossary JSON or TXT file used to highlight matched source and target terms. |
| `-fe` | `--failed-entries` | No | `None` | Optional `failed_entries.json` report used to attach `ValidationWarnings` per `Name` + stripped `Original`. |
| — | `--title` | No | `Translation Proofreading Diff` | HTML document title/heading. |

- **HTML**: UTF-8 document with `Name`, `Original`, `Raw`, `Translated`, `Glossary`, and `Validation Warnings` columns; matched glossary source/target terms are wrapped in `<mark class="glossary">`, warnings render as warning spans, and values are HTML-escaped with newlines preserved.
- **CSV**: Header `Name,Original,Raw,Translated,Glossary,ValidationWarnings`; glossary pairs are joined as `orig => trans; ...` and warnings as `warning1 | warning2`.
- Writes atomically via `atomic_write_text()` (UTF-8, no `.tmp` leftovers); missing inputs or invalid formats exit non-zero via `parser.error()`.

```bash
.venv/bin/lom-export-diff \
    --details translated_output/details/translation_details.json \
    --output translated_output/proofreading_diff.html \
    --glossary-file Resource/glossary/glossary.json \
    --failed-entries translated_output/failed_entries.json

.venv/bin/lom-export-diff \
    --details translated_output/details/translation_details.json \
    --output translated_output/proofreading_diff.csv \
    --glossary-file Resource/glossary/glossary.json
```

---

## Developer Guardrail Script (`tool/dev_checks.py`)

Not a console script; used by `.pre-commit-config.yaml` hooks and can be run manually. All checks exit `0` on success and `1` with diagnostics on stderr.

| Subcommand | Invocation | Purpose |
| --- | --- | --- |
| `commit-msg <file>` | `.venv/bin/python tool/dev_checks.py commit-msg .git/COMMIT_EDITMSG` | Validates Conventional Commit subjects (`<type>(<optional-scope>): <lowercase summary>`, `<= 72` chars, no trailing period) while permitting Git `Merge ...` / `Revert "..."` subjects. |
| `hygiene` | `.venv/bin/python tool/dev_checks.py hygiene` | Inspects staged paths (`git diff --cached`) and blocks `.env`, `config.toml`, cache/virtualenv directories, `logs/`, `Resource/`, `testcase/`, output directories, `old_code/`, and `.bak`/bytecode artifacts. |
| `doc-links` | `.venv/bin/python tool/dev_checks.py doc-links [--root .]` | Verifies every relative markdown link in `README.md`, `AGENTS.md`, `docs/**/*.md`, and `research/**/*.md` resolves to an existing file. |

```bash
.venv/bin/python tool/dev_checks.py doc-links
.venv/bin/python -m tool.dev_checks commit-msg /path/to/commit-message.txt
```

Pre-commit hooks (`.pre-commit-config.yaml`) additionally run `ruff check --fix`, `ruff format`, `mypy`, and full `pytest`; CI (`.github/workflows/ci.yml`) runs format check, lint, `mypy`, and `pytest -v`.

---

## See Also

- [Configuration Guide](./configuration.md)
- [Features & Roadmap](./features.md)
- [Troubleshooting](./troubleshooting.md)
- [Modules Overview](./modules.md)
- [Function Reference](./function-reference.md)
