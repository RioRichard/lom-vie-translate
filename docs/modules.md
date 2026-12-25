# Modules & Repository Map

This document provides the complete directory layout, module catalog (`src/` and `tool/`), inter-module dependency graph, and `pyproject.toml` packaging and console-script definitions for **`lom-vie-translate`** (`v0.2.0`).

For line-by-line behavioral walkthroughs of every class and function, see [Function Reference](./function-reference.md). For high-level data flow and schemas, see [System Architecture](./architecture.md).

---

## 1. Repository Layout

```text
lom-vie-translate/
├── .python-version              # Pinned Python 3.12 runtime
├── pyproject.toml               # uv / hatchling packaging, deps, scripts, pytest, ruff & mypy config
├── uv.lock                      # Committed dependency lockfile
├── .pre-commit-config.yaml      # Local hooks: Ruff, mypy, pytest, doc links, hygiene, commit-msg
├── .github/workflows/ci.yml     # CI quality gates: format, lint, mypy, pytest
├── .env.template                # Template for provider/tier API keys & optional LOM_CONFIG_FILE
├── config.toml.template         # Template for [run], [validation], [batching], [providers.*], and [tasks.*] routing
├── .gitignore                   # Ignores .venv, .env, config.toml, logs/, outputs, Resource/, *.bak
├── README.md                    # Project landing page and quickstart
├── AGENTS.md                    # Engineering rules and LLM/coding agent entry point
├── docs/                        # Structured technical/user documentation + v2 refactor plan
├── research/                    # Localization & LLM translation research notes (6 reports + hub)
├── src/                         # Core application package (12 modules + __init__.py)
│   ├── __init__.py
│   ├── config.py                # Pydantic v2 config models (incl. ValidationConfig/BatchingConfig), tomllib loader, route/category-task validation & resolution
│   ├── translator.py            # Async LiteLLM engine, KeyPool rotation, _TierLimiter, batch prompt/parser & validation, validation/re-prompt & retry/fallback loop
│   ├── file_processor.py        # Per-entry & per-file async processor, category routing, opt-in batching with fallback, context-safe cache, validation stats, sliding window
│   ├── prompt_preparer.py       # Per-file prompt construction, glossary/flowchart/pronoun header assembly
│   ├── glossary.py              # Sync/async glossary & cache loaders, cached Aho-Corasick matcher, candidate extraction, 3-way auto-sync
│   ├── unity_assets.py          # Unity 2020.3.49f1 (v22) SerializedFile & LeanLanguageCSV parser/repacker
│   ├── story_flowchart.py       # Lua story script parser, character catalog, StoryFlowchart & vi_name sync
│   ├── relationship_matrix.py   # Vietnamese wuxia pronoun (xưng hô) matrix, curated specs & resolver
│   ├── utils.py                 # Atomic UTF-8/JSON writes, text pre/post-processing, SPECIAL_CHARS, JSON parser, prompt & corrective re-prompt builders
│   ├── validation.py            # Dual-tier validators, token auto-heal, Vietnamese diagnostics (wired into translator/file processor)
│   ├── logger.py                # TranslationLogger singleton, lazy UTF-8 file logging, key masking
│   └── main.py                  # lom-translate CLI entry point, category-route startup validation, pre-flight sync, producer-consumer runner
├── tool/                        # CLI utilities & developer guardrails (12 scripts + __init__.py)
│   ├── __init__.py
│   ├── unpack_game.py           # Zero-UABEA unpacker: LeanLocalJson + story_flowchart + relationship_matrix
│   ├── patch_game.py            # Zero-UABEA patcher: build bundle/zip, install with .bak, restore backups
│   ├── build_story_flowchart.py # Standalone CLI to generate story_flowchart.json from Mortal_Data
│   ├── build_relationship_matrix.py # Standalone CLI to build/LLM-enrich relationship_matrix.json
│   ├── improve_glossary.py      # LLM-assisted glossary refinement via task improve_glossary
│   ├── create_glossary.py       # Aggregate original + translated JSON folders into JSON & TXT glossaries
│   ├── filter_entries_by_category.py # Categorize JSON files into Story / LegendInfo / Other
│   ├── filter_languages.py      # Split JSON files into per-Language subdirectories
│   ├── convert_translation_details.py # Migrate legacy dict translation_details.json to list schema
│   ├── translation_mapper.py    # Diagnostic CLI mapping input entries to raw text & glossary matches
│   ├── export_diff.py           # Side-by-side HTML/CSV proofreading diff exporter (glossary highlights + validation warnings)
│   └── dev_checks.py            # Pre-commit/CI guardrails: commit-msg, hygiene, markdown doc-links
└── tests/                       # Automated pytest + pytest-asyncio test suite (12 test modules)
    ├── test_config.py
    ├── test_dev_checks.py
    ├── test_export_diff.py
    ├── test_file_processor.py
    ├── test_glossary_and_utils.py
    ├── test_glossary_autocheck.py
    ├── test_improve_glossary.py
    ├── test_relationship_matrix.py
    ├── test_story_flowchart.py
    ├── test_translator.py
    ├── test_unity_assets.py
    └── test_validation.py
```

*(Runtime/local artifacts such as `.venv/`, `.env`, `config.toml`, `logs/`, `Resource/`, `translated_output/`, `patch_output/`, `testcase/`, and `*.bak` are gitignored.)*

---

## 2. Core Package (`src/`)

`src/__init__.py` is an empty package marker (0 lines). The 12 implementation modules total **10,262 lines**:

| Module | Lines | Role | Key Exported Classes / Functions / Constants | Inputs -> Outputs |
| --- | ---: | --- | --- | --- |
| `src/config.py` | ~365 | Zero-side-effect Pydantic v2 TOML configuration schema (incl. `[validation]`, `[batching]`, and checkpoint fields), route validation, category-aware task resolution, API key parsing, and CLI override resolution. | `VALID_MODES`, `ROUTING_CATEGORIES`, `DEFAULT_CONFIG_FILENAME`, `TierConfig`, `ModelConfig`, `ProviderConfig`, `RouteRef`, `TaskConfig`, `RunConfig` (`checkpoint_file`, `checkpoint_interval`, `resume`), `ValidationConfig`, `BatchingConfig`, `ResolvedRoute`, `AppConfig` (`resolve_task_routes()`, `resolve_task_for_category()`, `resolve_category_routes()`), `parse_api_keys()`, `load_config()` | `config.toml` + `.env` -> validated `AppConfig` & ordered `list[ResolvedRoute]` |
| `src/translator.py` | ~894 | Multi-provider, multi-tier asynchronous LLM engine built on `litellm.acompletion` with dual-tier validation, bounded corrective re-prompts, and opt-in strict-JSON multi-entry batching. | `TranslationResult`, `BatchTranslationItem`, `BatchTranslationResult`, `build_batch_translation_prompt()`, `parse_batch_translation_response()`, `KeyPool`, `_TierLimiter`, `_validation_error_summary()`, `TranslationEngine` (`translate_text(..., validate_output=True)`, `translate_batch()`) | Prompt/text/batch items + `AppConfig` + task/overrides -> `TranslationResult` / `BatchTranslationResult` (validated per-item texts, route/error/validation metadata) |
| `src/file_processor.py` | ~1,889 | Per-entry 3-tier context-safe cache processor and per-file async orchestrator with category-aware task classification/routing, opt-in short non-story batching with single-entry fallback, flowchart script ordering, live sliding dialogue window, validation context/stats propagation, atomic per-file JSON persistence, failed-entries report export, targeted retry (`retry_failed_entries`), and crash-safe atomic checkpoint/resume management (`CheckpointManager`) preserving context isolation and failure safety. | `CHECKPOINT_FILENAME`, `CHECKPOINT_VERSION`, `CheckpointManager`, `load_checkpoint_state()`, `FAILED_ENTRIES_FILENAME`, `classify_entry_category()`, `resolve_entry_task_name()`, `is_batch_eligible_entry()`, `_make_batch_item()`, `_run_validated_batch()`, `process_entry()`, `process_json_file()`, `load_failed_entries_report()`, `write_failed_entries_report()`, `retry_failed_entries()`, `_order_script_items()`, `_inject_dialogue_window()`, `_create_translation_tasks()`, `_process_and_store_results()` | Raw JSON file content + `TranslationEngine` + optional glossary/cache/flowchart/matrix/checkpoint -> translated `<file>.json` + updated `all_data_dict`, `translation_pairs`, `run_stats` (incl. `validation_*`, `resumed`), structured failure records/reports, and resumable checkpoint state |
| `src/prompt_preparer.py` | ~271 | Builds per-entry prompt records combining preprocessed Chinese text, matched raw translations, glossary sub-matches, and flowchart/pronoun context headers. | `prepare_prompt_data()`, `_build_story_context()`, `_format_character_label()`, `_format_pronoun_rule()` | Original JSON dict + optional raw JSON text + glossary/flowchart/matrix -> `(prompt_data_list, translated_file_entries)` |
| `src/glossary.py` | ~1,226 | Sync/async glossary and old-translation cache loaders, cached Aho-Corasick matcher (`pyahocorasick`), structured 4-category candidate extractor, and 3-way wave-ordered glossary auto-sync with atomic persistence. | `load_glossary()`, `load_glossary_async()`, `load_old_translations()`, `load_old_translations_async()`, `get_translated_by_name()`, `_build_glossary_automaton()`, `_get_glossary_automaton()`, `find_original_matches()`, `extract_game_glossary_candidates()`, `build_glossary_term_prompt()`, `autocheck_and_sync_glossary()` | `ChineseSimplified` JSONs + existing glossary + optional `TranslationEngine`/flowchart/matrix -> `(name_to_translated, original_to_translated, stats)` + synced `glossary.json`/`.txt` & character `vi_name` updates |
| `src/unity_assets.py` | ~910 | Pure-Python Unity 2020.3.49f1 (`SerializedFile` v22) binary parser, `LeanLanguageCSV` extractor/repacker, patch bundler, installer, and backup restorer. | `LEAN_CSV_SIG`, `SerializedType`, `ObjectInfo`, `SerializedFile`, `LeanLanguageCSVData`, `parse_serialized_file()`, `parse_lean_language_csv()`, `serialize_lean_language_csv()`, `extract_lean_local_jsons()`, `build_patched_assets()`, `install_patch()`, `restore_backup()` | `Mortal_Data/level*` <-> `LeanLocalJson/*.json` <-> patched `Mortal_Data/level*` + scripts/zip/backups |
| `src/story_flowchart.py` | ~1,184 | Lua story script state-machine parser, self-contained Unity v22 reader (`resources.assets`, `level0`, `globalgamemanagers.assets`), character catalog, and O(1) context lookup. | `LEAN_CSV_SIG`, `STORY_KEY_PREFIX`, `ANONYMOUS_CHARACTER_NAMES`, `CURATED_CHARACTERS`, `CharacterInfo`, `RelationshipDelta`, `DialogueLineNode`, `ScriptNode`, `LineContext`, `StoryFlowchart`, `normalize_story_key()`, `parse_lua_story_script()`, `extract_story_flowchart_from_mortal_data()`, `resolve_character_vi_name()`, `sync_characters_from_glossary()` | `Mortal_Data/` -> `StoryFlowchart` (`story_flowchart.json`) + `LineContext` queries |
| `src/relationship_matrix.py` | ~889 | Wuxia Vietnamese pronoun (*xưng hô*) rule engine with 7 archetypes, curated multi-stage character-pair specs, frequency-ranked matrix builder, and glossary sync. | `PronounRule`, `PairRelationship`, `RelationshipMatrix` (`resolve_pair()`), `DEFAULT_ARCHETYPES`, `build_matrix_from_flowchart()`, `sync_matrix_characters()` | `StoryFlowchart` (+ optional glossary) -> `RelationshipMatrix` (`relationship_matrix.json`) + contextual `PronounRule` lookups |
| `src/utils.py` | ~464 | Atomic UTF-8 text/JSON write helpers (sync + async), markup-preserving text pre/post-processing, dual-schema JSON entry extraction, `SPECIAL_CHARS` list, Vietnamese prompt builders, diagnostic feedback formatter, and Anchor-and-Patch corrective prompt builder. | `atomic_write_text()`, `atomic_write_json()`, `async_atomic_write_text()`, `async_atomic_write_json()`, `preprocess_text()`, `postprocess_text()`, `parse_json_entries()`, `SPECIAL_CHARS`, `START_PROMPT`, `RULES_PROMPT`, `IMPROVE_RULE_PROMPT`, `CONTEXT_AWARE_IMPROVE_RULE_PROMPT`, `STORY_CONTEXT_PROMPT`, `build_translation_prompt()`, `format_diagnostic_feedback()`, `build_corrective_prompt()` | Raw/translated strings, validation results, JSON dicts & output paths -> atomically persisted UTF-8 files, normalized strings, `(entries, is_array_format)`, complete LLM prompts, or corrective re-prompts |
| `src/validation.py` | ~915 | Dual-tier game-text validation engine (Stages 1–2 / M1.1–M1.2) with stacking token/tag validators, benign spacing auto-heal, configurable validator construction, and Vietnamese corrective diagnostics. | `ValidationSeverity`, `ValidationIssue`, `ValidationContext`, `ValidationResult` (`diagnostic_feedback`), `BaseValidator`, `TOKEN_PATTERN`, `RICH_TEXT_SCANNER`, `CJK_EXTENDED_PATTERN`, `REJECTED_PLACEHOLDERS`, `DEFAULT_HARD_VALIDATORS`, `DEFAULT_SOFT_VALIDATORS`, `auto_heal_tokens()`, `extract_all_tokens()`, `OutputExistenceValidator`, `TokenIntegrityValidator`, `RichTextTagIntegrityValidator`, `LingeringCJKValidator`, `VerbatimIdentityValidator`, `GlossaryComplianceValidator`, `LengthRatioValidator`, `build_validators_from_config()`, `validate_translation()`, `soft_validate_translation()` | Marker-space `original_text` + raw candidate + optional glossary pairs / `ValidationConfig` -> healed candidate text, hard/soft validity flags, token/tag/CJK/glossary issue lists, and Vietnamese corrective feedback |
| `src/logger.py` | ~187 | Global `TranslationLogger` singleton with custom `TRANSLATION` (25) level, lazy UTF-8 file logging, noisy third-party logger clamping, `tqdm.write` console output, API key masking, and validation summary counters. | `TRANSLATION`, `TranslationLogger`, `logger` (`enable_file_logging()`, `mask_api_key()`, `translation_detail()`, `run_summary()`, `api_call()`, `translation_start()`, `translation_output()`, `concurrent_info()`) | Log events -> console (`tqdm.write`) + lazy `logs/translation_<timestamp>.log` |
| `src/main.py` | ~1,068 | Primary `lom-translate` CLI (`translate`, `improve`, `glossary`), argument/report/checkpoint/category-route validation, pre-flight glossary sync, async file producer-consumer runner, atomic consolidated artifact writers, `--retry-failed` workflow, crash-safe checkpoint/resume lifecycle, failed-report export/clear, validation run stats, and zero-LLM `--dry-run` preview/reporting. | `file_producer()`, `file_consumer()`, `_load_existing_details()`, `_apply_recovered_pairs()`, `build_dry_run_report()`, `log_dry_run_report()`, `build_parser()`, `main_async()`, `main()` | CLI args + `config.toml` + `input_dir/*.json` -> `json/`, `details/translation_details.json`, `pairs/translation_pairs.txt`, `failed_entries.json` (only on failures), optional retained `state/checkpoint.json`, `logs/`; `--retry-failed` -> atomically updated outputs/pairs/details and updated/cleared report; `--resume` -> checkpoint-seeded continuation; `--dry-run` -> console-only preview (no artifacts) |

---

## 3. Tooling Package (`tool/`)

`tool/__init__.py` is an empty package marker (0 lines). The 12 scripts (11 user CLI utilities + 1 developer guardrail script) total **1,722 lines**:

| Script | Lines | Console Script / Invocation | Role | Key Functions | Inputs -> Outputs |
| --- | ---: | --- | --- | --- | --- |
| `tool/unpack_game.py` | ~125 | `lom-unpack-game` (`python -m tool.unpack_game`) | One-command Zero-UABEA extractor for localization JSONs, `story_flowchart.json`, and `relationship_matrix.json`. | `build_parser()`, `main()`, `main_cli()` | `Mortal_Data/` -> `Resource/LeanLocalJson/*.json`, `Resource/story_flowchart.json`, `Resource/relationship_matrix.json` |
| `tool/patch_game.py` | ~120 | `lom-patch-game` (`python -m tool.patch_game`) | Zero-UABEA Unity asset patcher supporting `build`, `install`, and `restore` modes. | `build_parser()`, `main()`, `main_cli()` | `Mortal_Data/` + `translated_output/json/` -> `patch_output/` (+ `.zip`) or patched `Mortal_Data/` (with `.bak`) |
| `tool/build_story_flowchart.py` | ~63 | `lom-build-flowchart` (`python -m tool.build_story_flowchart`) | Standalone CLI wrapper around `extract_story_flowchart_from_mortal_data()` with optional `--compact` output. | `build_parser()`, `main()`, `main_cli()` | `Mortal_Data/` -> `story_flowchart.json` |
| `tool/build_relationship_matrix.py` | ~248 | `lom-build-matrix` (`python -m tool.build_relationship_matrix`) | Standalone CLI to generate `relationship_matrix.json` from a flowchart with optional `--enrich-with-llm` pass (JSON enrichment opts out of game-text validation via `validate_output=False`). | `_load_story_text_lookup()`, `_extract_json_object()`, `enrich_matrix_with_llm()`, `build_parser()`, `main()`, `main_cli()` | `story_flowchart.json` (+ optional glossary/config/JSON dir) -> `relationship_matrix.json` |
| `tool/improve_glossary.py` | ~193 | `lom-improve-glossary` (`python -m tool.improve_glossary`) | Async LLM glossary refinement script using task `improve_glossary` and `TranslationEngine`. | `improve_glossary_prompts()`, `build_parser()`, `main()`, `main_cli()` | Input glossary JSON + `config.toml` -> `<output_dir>/improved_glossary_prompts_<stem>.json` |
| `tool/create_glossary.py` | ~140 | `python -m tool.create_glossary` | Legacy/utility aggregator aligning original and translated `entries.Array` JSON folders into JSON + TXT glossaries while filtering out descriptions/dialogues. | `text_process()`, `load_entries()`, `create_grossary()`, `create_aggregated_glossary()` | `--src_folder` + `--tgt_folder` -> `--output_json` + `--output_txt` |
| `tool/filter_entries_by_category.py` | ~59 | `python -m tool.filter_entries_by_category` | Copies `entries.Array` JSON files into `Story/`, `LegendInfo/`, and/or `Other/` subfolders based on entry `Name` prefixes. | `get_entry_categories()`, `filter_json_by_entry_category()` | `--src_folder` -> `--dst_base_folder/{Story,LegendInfo,Other}/` |
| `tool/filter_languages.py` | ~44 | `python -m tool.filter_languages` | Splits raw JSON dumps into `<dst_base_folder>/<Language>/` subdirectories based on top-level `"Language"`. | `filter_json_by_language()` | `--src_folder` -> `--dst_base_folder/<Language>/` |
| `tool/convert_translation_details.py` | ~82 | `python -m tool.convert_translation_details` | Migrates legacy dictionary-keyed `translation_details.json` files to the current list-of-objects schema. | `convert_old_to_new_format()`, `main()` | `--input-file` (dict JSON) -> `--output-file` (list JSON) |
| `tool/translation_mapper.py` | ~115 | `python -m tool.translation_mapper` | Diagnostic inspector printing each entry's `original_text`, `raw_translated_text`, and matched glossary terms to stdout. | `load_entries()`, `map_translation_context()`, `map_all_files()`, `main()` | `--input-dir` (or `config.toml`) + glossary -> stdout mapping report |
| `tool/export_diff.py` | ~335 | `lom-export-diff` (`python -m tool.export_diff`) | Export side-by-side UTF-8 HTML/CSV proofreading diffs from `translation_details.json` with optional glossary highlights and `failed_entries.json` validation warnings. | `render_diff_html()`, `render_diff_csv()`, `export_diff()`, `build_parser()`, `main()`, `main_cli()` | `translation_details.json` (+ optional glossary file & failed-entries report) -> atomic `.html`/`.csv` proofreading diff |
| `tool/dev_checks.py` | ~198 | `python -m tool.dev_checks <subcommand>` (pre-commit hooks) | Developer guardrail CLI: Conventional Commit validation (`commit-msg`), staged-file secret/artifact hygiene (`hygiene`), and relative markdown link checking (`doc-links`). | `validate_commit_message()`, `check_staged_paths()`, `get_staged_files()`, `check_doc_links()`, `build_parser()`, `main()`, `main_cli()` | Commit-message file / staged paths / Markdown tree -> exit `0` or violation report on stderr |

---

## 4. Module Dependency Graph

The graph below reflects actual import relationships across `src/` and `tool/` (dashed arrows indicate lazy or `TYPE_CHECKING`-only imports). Stdlib-only modules (`src/validation.py` — still free of project imports despite being called by `translator.py` — plus `create_glossary.py`, `filter_entries_by_category.py`, `filter_languages.py`, `convert_translation_details.py`, and `dev_checks.py`) have no internal project imports.

```mermaid
flowchart LR
    subgraph Tools["tool/ CLI Scripts"]
        t_unpack["tool/unpack_game.py"]
        t_patch["tool/patch_game.py"]
        t_fc["tool/build_story_flowchart.py"]
        t_rm["tool/build_relationship_matrix.py"]
        t_ig["tool/improve_glossary.py"]
        t_tm["tool/translation_mapper.py"]
        t_ed["tool/export_diff.py"]
        t_std["Standalone stdlib scripts:\ncreate_glossary, filter_entries_by_category,\nfilter_languages, convert_translation_details, dev_checks"]
    end

    subgraph Core["src/ Core Package"]
        s_main["src/main.py"]
        s_fp["src/file_processor.py"]
        s_pp["src/prompt_preparer.py"]
        s_gl["src/glossary.py"]
        s_tr["src/translator.py"]
        s_cfg["src/config.py"]
        s_rm["src/relationship_matrix.py"]
        s_fc["src/story_flowchart.py"]
        s_ua["src/unity_assets.py"]
        s_ut["src/utils.py"]
        s_lg["src/logger.py"]
        s_val["src/validation.py<br/>(stdlib-only)"]
    end

    s_main --> s_cfg
    s_main --> s_fp
    s_main --> s_gl
    s_main --> s_lg
    s_main --> s_tr
    s_main --> s_ut
    s_main -.->|"lazy"| s_fc
    s_main -.->|"lazy"| s_rm

    s_fp --> s_lg
    s_fp --> s_pp
    s_fp --> s_ut
    s_fp -.->|"TYPE_CHECKING"| s_tr

    s_pp --> s_gl
    s_pp --> s_lg
    s_pp --> s_ut

    s_gl --> s_lg
    s_gl --> s_rm
    s_gl --> s_fc
    s_gl --> s_ut

    s_tr --> s_lg
    s_tr --> s_ut
    s_tr --> s_val
    s_tr -.->|"TYPE_CHECKING"| s_cfg

    s_rm --> s_fc
    s_ua --> s_ut

    t_unpack --> s_gl
    t_unpack --> s_rm
    t_unpack --> s_fc
    t_unpack -.->|"lazy"| s_ua

    t_patch --> s_ua
    t_fc --> s_fc

    t_rm --> s_cfg
    t_rm --> s_gl
    t_rm --> s_rm
    t_rm --> s_fc
    t_rm --> s_tr
    t_rm --> s_ut

    t_ig --> s_cfg
    t_ig --> s_lg
    t_ig --> s_tr
    t_ig --> s_ut

    t_tm --> s_cfg
    t_tm --> s_gl
    t_tm --> s_ut

    t_ed --> s_fp
    t_ed --> s_gl
    t_ed --> s_ut
```

---

## 5. Packaging & Console Scripts (`pyproject.toml`)

The project is managed strictly with **`uv`** (`uv.lock` committed) and built with **`hatchling`**, bundling both `src` and `tool` into the wheel (`packages = ["src", "tool"]`).

### Project Metadata & Dependencies

| Field | Value |
| --- | --- |
| Package Name | `lom-vie-translate` |
| Version | `0.2.0` |
| Build Backend | `hatchling.build` (`[tool.hatch.build.targets.wheel] packages = ["src", "tool"]`) |
| Python Constraint | `>=3.11,<3.14` (pinned to `3.12` in `.python-version`) |
| Runtime Dependencies | `litellm>=1.60.0`, `pydantic>=2.0.0`, `python-dotenv>=1.0.0`, `aiofiles>=24.1.0`, `tqdm>=4.66.0`, `pyahocorasick>=2.0` |
| Dev Dependency Group (`dev`) | `pytest>=8.0.0`, `pytest-asyncio>=0.24.0`, `ruff>=0.8.0`, `mypy>=1.10.0`, `pre-commit>=3.7.0`, `types-aiofiles>=25.1.0.20261220`, `types-tqdm>=4.70.0.20261217` |
| Pytest Config | `testpaths = ["tests"]`, `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "function"` |
| Ruff Config | `target-version = "py312"`, `line-length = 100`, `extend-exclude = ["docs", "research"]`, `select = ["E", "F", "I", "UP", "B"]`, `ignore = ["E501"]` |
| Mypy Config | `files = ["src", "tool"]`, `python_version = "3.12"`, `ignore_missing_imports = true`, `warn_unused_configs = true`, `warn_unused_ignores = true`, `check_untyped_defs = true`, `plugins = ["pydantic.mypy"]` |
| Git Hooks & CI | `.pre-commit-config.yaml` (Ruff check/format, mypy, pytest, doc links, staged hygiene, commit-msg) and `.github/workflows/ci.yml` (format, lint, mypy, pytest) |

### Installed Console Script Entry Points (`.venv/bin/`)

| Console Script | Target Entry Point | Description |
| --- | --- | --- |
| `lom-translate` | `src.main:main` | Main async translator, improver, and pre-flight/standalone glossary sync CLI. |
| `lom-improve-glossary` | `tool.improve_glossary:main_cli` | Refine an existing glossary JSON using LLM task `improve_glossary`. |
| `lom-unpack-game` | `tool.unpack_game:main_cli` | Extract `LeanLocalJson`, `story_flowchart.json`, and `relationship_matrix.json` from `Mortal_Data/`. |
| `lom-patch-game` | `tool.patch_game:main_cli` | Build standalone patch bundles/zips, install into `Mortal_Data/` with `.bak` backups, or restore backups. |
| `lom-build-flowchart` | `tool.build_story_flowchart:main_cli` | Build `story_flowchart.json` directly from `Mortal_Data/`. |
| `lom-build-matrix` | `tool.build_relationship_matrix:main_cli` | Build (and optionally LLM-enrich) `relationship_matrix.json` from `story_flowchart.json`. |
| `lom-export-diff` | `tool.export_diff:main_cli` | Export side-by-side HTML/CSV proofreading diffs from `translation_details.json` with optional glossary highlights and validation warnings. |

---

## Related Documentation

- [System Architecture](./architecture.md)
- [Function Reference](./function-reference.md)
- [CLI Usage](./cli-usage.md)
- [Testing & Quality Gate](./testing.md)
- [Contributing Guide](./contributing.md)
