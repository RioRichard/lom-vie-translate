# AGENTS.md — Coding Agent Entry Point (`lom-vie-translate`)

This file is the fast-start operational guide for AI and coding agents working in `lom-vie-translate`. Read this first, then load only the task-specific documents mapped below.

## Project Snapshot

- **Project:** `lom-vie-translate` **v0.2.0** — async **Chinese (Simplified)** (`ChineseSimplified`) → **Vietnamese** localization toolkit for ***Legend of Mortal***.
- **Active refactor branch:** `refactor/v2-next` (created from `main` `e04e0f8`).
- **Live v2 stage tracker:** Milestone 0 (Stages 0a–0b), Milestone 1 (Stages 1–2), and Stage 3 (`M2.1`) are complete; check the **Session Progress Board** in [`docs/v2-refactor-plan.md`](./docs/v2-refactor-plan.md) first and start the first non-`Done` stage (next: **Stage 4 (`M2.2`) — Shared Atomic UTF-8 / JSON Persistence**).
- **Stack:** Python **3.12** (`>=3.11,<3.14`), managed strictly with **`uv`** + `pyproject.toml` (`hatchling`, `uv.lock`) into `.venv`.
- **Core dependencies:** `litellm`, `pydantic` v2, `python-dotenv`, `aiofiles`, `tqdm`, `pyahocorasick`; dev tools: `pytest`, `pytest-asyncio`, `ruff`, `mypy`, `pre-commit` (plus `types-aiofiles`, `types-tqdm`).
- **Console scripts (`.venv/bin/`):** `lom-translate`, `lom-improve-glossary`, `lom-unpack-game`, `lom-patch-game`, `lom-build-flowchart`, `lom-build-matrix`.
- **Current verification baseline:** `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest -v` (11 test files, 119 tests), and `.venv/bin/pre-commit run --all-files` all exit `0`.

## Repository Map at a Glance

```text
├── README.md                       # Human user & contributor entry point
├── AGENTS.md                       # AI/coding agent entry point (this file)
├── pyproject.toml / uv.lock        # uv + hatchling packaging, scripts, ruff, mypy, pytest config
├── .env.template                   # Template for provider/tier API keys & optional LOM_CONFIG_FILE
├── config.toml.template            # Template for [run], [validation], [providers.*], and [tasks.*] routing
├── .pre-commit-config.yaml         # Local Ruff/mypy/pytest/doc-link/hygiene/commit-msg hooks
├── .github/workflows/ci.yml        # CI quality gates (format, lint, mypy, pytest)
├── docs/                           # Authoritative docs of implemented system + v2 refactor plan
├── research/                       # External studies & benchmarks for future phases (6 reports + hub)
├── src/                            # 12 core modules (config, translator, file_processor, prompt_preparer,
│                                   #   glossary, unity_assets, story_flowchart, relationship_matrix,
│                                   #   utils, logger, main, validation)
├── tool/                           # 10 CLI utilities + dev_checks.py developer guardrails
└── tests/                          # 11 pytest / pytest-asyncio test modules (119 tests)
```

## Strict Boundary: `docs/` vs. `research/`

- **`docs/` = Implemented Reality + explicitly marked plans.** Authoritative documentation of current code, CLI flags, schemas, tests, engineering rules, and planned milestones (`v2-refactor-plan.md`).
- **`research/` = External Research & Future Candidates.** Benchmarks, model updates, and candidate techniques for future roadmap phases. **Never** treat a `research/` technique as already implemented unless confirmed in `src/` and `docs/`.

## Non-Negotiable Guardrails

Full specifications live in [`docs/agent-workflow.md`](./docs/agent-workflow.md) and [`docs/game-text-integrity.md`](./docs/game-text-integrity.md). Never violate these rules:

1. **Strict `.venv` execution:** Always invoke Python, `pytest`, `ruff`, `mypy`, `pre-commit`, and CLIs via `.venv/bin/...` or `uv run ...`. Never call system `python`, `python3`, or `pip`.
2. **Secrets & git hygiene:** API keys belong only in `.env` (gitignored). `config.toml` holds env var names (`api_key_env`) only and stays gitignored. Never log raw API keys. Never commit `.env`, `config.toml`, `logs/`, `Resource/`, `translated_output/`, `improved_output/`, `translated_output_json/`, `patch_output/`, `testcase/`, `old_code/`, or `*.bak`. Keep `uv.lock` committed.
3. **UTF-8 & game-text integrity:** Always pass `encoding="utf-8"` for file I/O and `ensure_ascii=False` for JSON serialization. Preserve all *Legend of Mortal* markers verbatim (`[|]`, `[||]`, `{{0:N0}}`, `{0:N0}`, `{title}`, `{{title}}`, `[{0}]`, `[{{0}}]`, `???`, `？？？`, `……。`, `……！`, `\r\n`).
4. **Zero import side effects & cache integrity:** Importing modules (especially `src/config.py`, `src/logger.py`) must never read `.env`/disk files or create `logs/`. Failed LLM translations (`succeeded=False`) must never be written into `translation_pairs`; story-contextual entries must remain isolated under `{Name}::{Original}`.
5. **Format, lint, type-check, test, sync docs, and commit cleanly:** Format modified Python files with `.venv/bin/ruff format <changed_files>` (do not mass-reformat untouched files in feature/fix commits), pass `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest -v`, and `.venv/bin/pre-commit run --all-files`, update all affected docs in the same session, and make atomic Conventional Commits.

## Commit Rules (Enforced by Pre-Commit Hook)

- **One atomic commit per completed session**; never commit half-finished code, failing gates, secrets, or local artifacts.
- **Subject format:** `<type>(<optional-scope>): <imperative lowercase summary>`; subject `<= 72` characters, no trailing period, lowercase after `: `.
- **Allowed types:** `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `perf`, `style`, `build`.
- **Common scopes:** `translator`, `validation`, `glossary`, `unity`, `flowchart`, `matrix`, `config`, `cli`, `docs`, `tests`, `ci`, `tooling`.
- **Enforced locally:** `.pre-commit-config.yaml` `commit-msg` hook runs `.venv/bin/python tool/dev_checks.py commit-msg <file>` after hooks are installed with `.venv/bin/pre-commit install --hook-type commit-msg`.
- **Full playbook:** [`docs/agent-workflow.md`](./docs/agent-workflow.md) Sections 4–5.

## 7-Step Agent Session Loop

Follow the complete playbook in [`docs/agent-workflow.md`](./docs/agent-workflow.md):

1. **Orient:** Read `AGENTS.md` and the mapped `docs/` (plus `research/` if designing new capabilities). For v2 refactor work, check the **Session Progress Board** in [`docs/v2-refactor-plan.md`](./docs/v2-refactor-plan.md) and start the first non-`Done` stage whose dependencies are complete.
2. **Inspect:** Read target `src/` or `tool/` files and their matching `tests/` before editing.
3. **Implement:** Make minimal, scoped changes honoring all guardrails above.
4. **Test:** Add or update unit/async tests in `tests/` covering new behavior and edge cases.
5. **Format & Verify:** Run `.venv/bin/ruff format <changed_py_files>`, `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, and `.venv/bin/pytest -v`.
6. **Sync Docs:** Update every affected file per the Documentation Sync Matrix in [`docs/agent-workflow.md`](./docs/agent-workflow.md) (including [`docs/changelog.md`](./docs/changelog.md)). For v2 stages, also check off the Stage Card, add its Handoff Note, and update its row in the Session Progress Board.
7. **Audit & Commit:** Inspect `git status` and `git diff --cached` for hygiene/broken links, then create an atomic session commit using Conventional Commits (validated by the `commit-msg` hook).

## Task-to-Doc & Research Routing Table

Read the mapped documents **before** making changes in any area:

| Task / Area | Read First (`docs/`) | Optional Future Context (`research/`) |
| --- | --- | --- |
| **Session rules, formatting, commits, doc sync** | [`docs/agent-workflow.md`](./docs/agent-workflow.md), [`docs/contributing.md`](./docs/contributing.md) | — |
| **Features, scope & v2 refactor roadmap** | [`docs/features.md`](./docs/features.md), [`docs/v2-refactor-plan.md`](./docs/v2-refactor-plan.md), [`docs/changelog.md`](./docs/changelog.md) | [`research/README.md`](./research/README.md) |
| **Config schema, `.env`, providers, routing** | [`docs/configuration.md`](./docs/configuration.md), [`docs/function-reference.md`](./docs/function-reference.md) | [`research/update-2026-12-newest-models.vi.md`](./research/update-2026-12-newest-models.vi.md), [`research/update-2026-12-newest-models.md`](./research/update-2026-12-newest-models.md) |
| **CLI flags, modes, or `tool/` scripts** | [`docs/cli-usage.md`](./docs/cli-usage.md), [`docs/modules.md`](./docs/modules.md) | — |
| **Core pipeline, engine, caching, schemas** | [`docs/architecture.md`](./docs/architecture.md), [`docs/modules.md`](./docs/modules.md), [`docs/function-reference.md`](./docs/function-reference.md) | [`research/llm-translation-tools-report.md`](./research/llm-translation-tools-report.md) |
| **Glossary sync, matching, or TM/RAG ideas** | [`docs/function-reference.md`](./docs/function-reference.md), [`docs/game-text-integrity.md`](./docs/game-text-integrity.md) | [`research/translation-techniques-openweight.md`](./research/translation-techniques-openweight.md) |
| **Prompts, wuxia tone, *xưng hô*, flowchart/matrix** | [`docs/game-text-integrity.md`](./docs/game-text-integrity.md), [`docs/function-reference.md`](./docs/function-reference.md) | [`research/prompt-language-guidance.md`](./research/prompt-language-guidance.md), [`research/address-and-names-cn-en-jp-to-vn.md`](./research/address-and-names-cn-en-jp-to-vn.md) |
| **Unity v22 unpack/patch (`unity_assets.py`)** | [`docs/architecture.md`](./docs/architecture.md), [`docs/game-text-integrity.md`](./docs/game-text-integrity.md), [`docs/function-reference.md`](./docs/function-reference.md) | — |
| **Writing or debugging tests / QA** | [`docs/testing.md`](./docs/testing.md), [`docs/troubleshooting.md`](./docs/troubleshooting.md), [`docs/v2-refactor-plan.md`](./docs/v2-refactor-plan.md) | [`research/translation-techniques-openweight.md`](./research/translation-techniques-openweight.md) |
| **Diagnosing runtime / provider / asset issues** | [`docs/troubleshooting.md`](./docs/troubleshooting.md), [`docs/configuration.md`](./docs/configuration.md) | — |

## Quick Verification & Git Commands

```bash
# First-time setup (after uv sync --group dev)
uv sync --group dev
.venv/bin/pre-commit install --install-hooks
.venv/bin/pre-commit install --hook-type commit-msg

# Format only modified Python files before committing (avoid mass-reformatting untouched files)
.venv/bin/ruff format <changed_py_files>

# Mandatory quality gates (all must pass with exit code 0)
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -v
.venv/bin/pre-commit run --all-files

# Individual developer checks
.venv/bin/python tool/dev_checks.py doc-links
.venv/bin/lom-translate --help

# Pre-commit hygiene audit (verify zero secrets, outputs, or .bak files are staged)
git status --short
git diff --cached --stat
```

## Critical Invariants to Preserve

- **Ruff config (`pyproject.toml`):** `target-version = "py312"`, `line-length = 100`, `extend-exclude = ["docs", "research"]` (markdown code fences are prose examples), `select = ["E", "F", "I", "UP", "B"]`, `ignore = ["E501"]`.
- **Mypy config (`pyproject.toml`):** `files = ["src", "tool"]`, `python_version = "3.12"`, `ignore_missing_imports = true`, `warn_unused_configs = true`, `warn_unused_ignores = true`, `check_untyped_defs = true`, `plugins = ["pydantic.mypy"]`.
- **Pytest config (`pyproject.toml`):** `testpaths = ["tests"]`, `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "function"`.
- **Input JSON formats:** Always support both `entries.Array` and direct `entries` list via `src.utils.parse_json_entries`, plus the >4096-byte `"Language"` fallback scan.
- **Unity v22 assets:** Maintain 4-byte alignment, strict trailing-byte validation, read-only `Mortal_Data/` during unpack/build, and `.bak` backups before install overwrites.
- **Documentation parity:** Never leave CLI flags, `config.toml`/`.env` fields, module exports, test counts, or roadmap status out of sync with [`docs/`](./docs/README.md) or [`docs/changelog.md`](./docs/changelog.md).
