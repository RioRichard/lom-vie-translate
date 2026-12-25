# `lom-vie-translate` — Legend of Mortal Vietnamese Translator

An asynchronous Python 3.12 localization toolkit for translating ***Legend of Mortal*** game text from **Chinese (Simplified)** (`ChineseSimplified`) to **Vietnamese**, preserving wuxia/historical tone, consistent terminology, Vietnamese *xưng hô* pronouns, and in-game formatting markers.

## Highlights (`v0.2.0`)

- **Zero-UABEA Game Unpack & Patch:** Extract `LeanLanguageCSV` JSONs directly from Unity 2020.3.49f1 (SerializedFile v22) `Mortal_Data/` (`lom-unpack-game`) and build, install (with `.bak` backups), or restore patches (`lom-patch-game`).
- **Story Flowchart & *Xưng Hô* Context:** Parse Lua story scripts (`story_flowchart.json`) and character relationships (`relationship_matrix.json`) to translate `Story/` dialogues in script order with a live sliding window and context-safe `{Name}::{Original}` caching.
- **Multi-Provider Async Engine (`litellm`):** Route tasks across local OpenAI-compatible servers (`local_openai`: LM Studio, llama.cpp, vLLM) and cloud APIs (`gemini`, `openrouter`) with per-`(provider, tier)` multi-key round-robin rotation, independent rate limits, optional category-aware `Story/` vs UI task profiles, and fallback chains.
- **Pre-Flight Glossary Auto-Check & Sync:** Automatically extract 4 term categories (`characters`, `martial_arts`, `locations`, `items_lore`), invalidate outdated `Original` text, translate missing terms in dependency waves, write `glossary.json` + `glossary.txt`, and sync character `vi_name` into flowchart and relationship files (`-m glossary` or automatic before `translate`/`improve`).
- **Failure-Safe 3-Tier Caching & Structured Outputs:** Exact glossary lookup → in-run deduplication (never caches failed LLM calls) → optional old-translation cache, exporting per-file JSONs, `translation_details.json`, `translation_pairs.txt`, a `failed_entries.json` report when failures remain (recoverable via `--retry-failed`), crash-safe incremental checkpoints (`--resume`), and lazy masked logs. Optional `[batching]` mode reduces API calls for short non-story strings via strict JSON multi-item prompts with per-item validation and single-entry fallback.
- **Dry-Run Preview & Proofreading Diffs:** `lom-translate --dry-run` previews cache hits, category counts, estimated volume, and active routes with zero LLM calls and no artifacts; `lom-export-diff` exports UTF-8 side-by-side HTML/CSV proofreading diffs with glossary highlights and validation warnings.

---

## Quick Start

### 1. Environment & Config Setup

Requires [`uv`](https://docs.astral.sh/uv/) (Python 3.12 is provisioned automatically via `.python-version`). Always run commands through `.venv/bin/...` or `uv run ...`:

```bash
# Install runtime + dev dependencies into project-local .venv
uv sync --group dev

# Create local secrets and routing configuration (both are gitignored)
cp .env.template .env
cp config.toml.template config.toml

# Install local Git hooks (Ruff, mypy, pytest, doc links, hygiene, commit-msg)
.venv/bin/pre-commit install --install-hooks
.venv/bin/pre-commit install --hook-type commit-msg
```

Add your API keys (comma-separated per tier for rotation) to `.env`, or leave `LOCAL_OPENAI_API_KEYS` blank for keyless local servers (LM Studio / llama.cpp / vLLM). See [`docs/configuration.md`](./docs/configuration.md) for all provider and routing options.

### 2. Zero-UABEA 3-Step Localization Workflow

```bash
# Step 1 — Unpack game JSONs, story flowchart, and relationship matrix (Mortal_Data is read-only)
.venv/bin/lom-unpack-game \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data \
    --output-json-dir Resource/LeanLocalJson \
    --flowchart-file Resource/story_flowchart.json \
    --relationship-file Resource/relationship_matrix.json

# Step 2 — Translate with automatic pre-flight glossary sync, story context, and xưng hô rules
.venv/bin/lom-translate \
    -c config.toml \
    -m translate \
    -id Resource/LeanLocalJson \
    -od translated_output \
    -ff Resource/story_flowchart.json \
    -rf Resource/relationship_matrix.json \
    -dw 4

# Step 3 — Build a standalone patch + zip (or use --mode install / --mode restore)
.venv/bin/lom-patch-game \
    --mode build \
    --mortal-data-dir /path/to/LegendOfMortal/Mortal_Data \
    --json-dir translated_output/json \
    --output-patch-dir patch_output \
    --zip
```

### 3. Common Modes & Overrides

```bash
# Standalone glossary check & sync (creates/updates glossary.json + .txt, no translation outputs)
.venv/bin/lom-translate -c config.toml -m glossary -id Resource/LeanLocalJson -gf Resource/glossary/glossary.json

# Refine existing raw translations against Chinese originals with a runtime provider/model override
.venv/bin/lom-translate -c config.toml -m improve -id Resource/LeanLocalJson -rd raw_translations \
    -od improved_output --provider gemini --tier free --model gemma-3-27b

# Retry only failed entries from a failed_entries.json report (atomic updates, skips pre-flight sync)
.venv/bin/lom-translate -c config.toml -m translate -id Resource/LeanLocalJson -od translated_output \
    --retry-failed translated_output/failed_entries.json

# Resume an interrupted run from its checkpoint without duplicate LLM calls
.venv/bin/lom-translate -c config.toml -m translate -id Resource/LeanLocalJson -od translated_output \
    --resume

# Preview cache hits, category counts, volume, and active routes with zero LLM calls/artifacts
.venv/bin/lom-translate -c config.toml -m translate -id Resource/LeanLocalJson -od translated_output \
    --dry-run

# Export a UTF-8 side-by-side HTML/CSV proofreading diff with glossary highlights
.venv/bin/lom-export-diff -d translated_output/details/translation_details.json \
    -o translated_output/proofreading_diff.html -gf Resource/glossary/glossary.json

# Verify formatting, lint, types, tests, and local hooks (strictly inside .venv)
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -v
.venv/bin/pre-commit run --all-files
```

> **Pre-Configured Providers:** `config.toml.template` ships local-first with `local_openai` (LM Studio `:1234`, llama.cpp `:8080`, vLLM `:8000`) and ordered fallbacks for `gemini` (`free` / `paid`) and `openrouter` (`free` / `paid`). Routes without configured API keys are skipped automatically. See [`docs/configuration.md`](./docs/configuration.md) and [`docs/cli-usage.md`](./docs/cli-usage.md) for all flags and utilities.

---

## Documentation Map

Browse the master index at [`docs/README.md`](./docs/README.md), or jump straight to an article:

| Category | Document | What You'll Find |
| --- | --- | --- |
| **Overview** | [`docs/README.md`](./docs/README.md) | Master documentation hub and suggested reading paths. |
| **Users** | [`docs/features.md`](./docs/features.md) | Implemented v0.2.0 capabilities and Phased Improvement Roadmap (Phases 0–3). |
| **Users** | [`docs/v2-refactor-plan.md`](./docs/v2-refactor-plan.md) | Live v2 refactor **Session Progress Board**, Stage 0a–9 cards, cross-session protocol, and acceptance criteria (all v2 stages M0–M3.5 complete). |
| **Users** | [`docs/configuration.md`](./docs/configuration.md) | Complete `.env` and `config.toml` schema, provider presets, and CLI route overrides. |
| **Users** | [`docs/cli-usage.md`](./docs/cli-usage.md) | All `lom-translate` modes/flags (including `--dry-run`), 7 installed console scripts, 11 user `tool/` utilities, and developer guardrails. |
| **Users** | [`docs/troubleshooting.md`](./docs/troubleshooting.md) | Common issues, rate limits, local server tips, `.bak` restore, and format caveats. |
| **Architecture** | [`docs/architecture.md`](./docs/architecture.md) | Mermaid architecture diagrams, async pipeline, retry/fallback engine, and data schemas. |
| **Architecture** | [`docs/modules.md`](./docs/modules.md) | Repository layout, dependency graph, and module map for `src/` and `tool/`. |
| **Architecture** | [`docs/function-reference.md`](./docs/function-reference.md) | Detailed function-by-function walkthrough of algorithms and invariants. |
| **QA & Domain** | [`docs/testing.md`](./docs/testing.md) | Running tests, mocking/fixture patterns, Ruff/mypy/pre-commit gates, and full catalog of all 156 tests (12 test files). |
| **QA & Domain** | [`docs/game-text-integrity.md`](./docs/game-text-integrity.md) | UTF-8 rules, preserved *Legend of Mortal* markers, *xưng hô* tone, and Unity v22 invariants. |
| **Contributors** | [`docs/contributing.md`](./docs/contributing.md) | Dev setup, Ruff/mypy/Python 3.12 standards, adding providers/tools/tests, and PR checklist. |
| **Contributors** | [`docs/agent-workflow.md`](./docs/agent-workflow.md) | AI/coding agent guardrails, 7-step workflow, pre-commit gates, and doc-sync matrix. |
| **History** | [`docs/changelog.md`](./docs/changelog.md) | Full release and commit history from `0.1.x` through `0.2.0` and `[Unreleased]`. |

---

## Research Hub

External translation studies, open-weight technique surveys, and model benchmarks for upcoming roadmap phases live in [`research/README.md`](./research/README.md) (distinct from implemented features in `docs/`):

- [`research/llm-translation-tools-report.md`](./research/llm-translation-tools-report.md) — LLM translation tools, engines, and orchestration techniques (EN, Dec 2026).
- [`research/prompt-language-guidance.md`](./research/prompt-language-guidance.md) — Prompt language architecture (VN-first hybrid) and drift prevention (EN, Dec 2026).
- [`research/translation-techniques-openweight.md`](./research/translation-techniques-openweight.md) — Open-weight glossary injection, TM/RAG, context caching, and QE judges (EN, Dec 2026).
- [`research/update-2026-12-newest-models.vi.md`](./research/update-2026-12-newest-models.vi.md) — *Cập nhật Nghiên cứu Dịch thuật bằng LLM — Tháng 12/2026* (Qwen 4, Gemma 4, Gemini 4 & Vietnamese focus; VI, Dec 2026).
- [`research/update-2026-12-newest-models.md`](./research/update-2026-12-newest-models.md) — December 2026 newest-models update, English edition (EN, Dec 2026).
- [`research/address-and-names-cn-en-jp-to-vn.md`](./research/address-and-names-cn-en-jp-to-vn.md) — Character address (*xưng hô*) matrices, register rules, and name-locking policies for CN/EN/JP → Vietnamese (EN, Dec 2026).

---

## For AI & Coding Assistants

Start at [`AGENTS.md`](./AGENTS.md) for the compact engineering guardrails, 7-step session loop, and task-to-doc routing table, and follow [`docs/agent-workflow.md`](./docs/agent-workflow.md) for formatting, verification, doc-sync, and commit rules.
