# Contributing Guide

Thank you for contributing to `lom-vie-translate`! This guide explains how to set up your local environment, follow project code standards, extend providers/tools/tests/research, and prepare clean pull requests.

> **Using an AI coding assistant?** Direct it to [`AGENTS.md`](../AGENTS.md) and the [Agent Workflow & Playbook](./agent-workflow.md) for the mandatory step-by-step execution loop and pre-commit rules.

---

## 1. Development Environment Setup

### Prerequisites

- **Python:** `3.12` (pinned in `.python-version`; `requires-python = ">=3.11,<3.14"` in `pyproject.toml`).
- **Package Manager:** [`uv`](https://docs.astral.sh/uv/) (manages `.venv` and the committed `uv.lock`).

### Bootstrap Commands

```bash
# 1. Create project-local .venv (Python 3.12) and install runtime + dev dependencies
uv sync --group dev

# 2. Copy local templates (both .env and config.toml are gitignored)
cp .env.template .env
cp config.toml.template config.toml

# 3. Install local pre-commit hooks (including Conventional Commit validation)
.venv/bin/pre-commit install --install-hooks
.venv/bin/pre-commit install --hook-type commit-msg

# 4. Verify environment, format, lint, types, and tests
.venv/bin/python --version
.venv/bin/lom-translate --help
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -v
.venv/bin/pre-commit run --all-files
```

### Strict `.venv` Rule

Always invoke Python, `pytest`, `ruff`, and console scripts via `.venv/bin/...` or `uv run ...`. Never invoke system `python`, `python3`, or `pip` directly, and never commit `.env` or `config.toml` (only `.env.template` and `config.toml.template` belong in version control).

---

## 2. Code Standards

### Formatting & Linting (`pyproject.toml`)

Ruff is the single formatter and linter for the repository:

```toml
[tool.ruff]
target-version = "py312"
line-length = 100
# Markdown code fences in docs/research are prose examples, not formatted sources.
extend-exclude = ["docs", "research"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
ignore = ["E501"]
```

- Format files you modify with `.venv/bin/ruff format <changed_files>` (avoid reformatting untouched legacy files in the same commit as a feature or bugfix).
- Verify `.venv/bin/ruff format --check .` and `.venv/bin/ruff check .` both exit with code `0` before committing.
- The repo-wide baseline was normalized once during v2 readiness; future feature/fix commits should only format files they touch. `docs/` and `research/` are excluded because Ruff 0.17+ can format Python code fences inside Markdown, which would alter prose examples and preserved research reports.

### Static Type Checking (`mypy`)

`mypy` checks `src` and `tool` under Python 3.12 typing rules:

```toml
[tool.mypy]
files = ["src", "tool"]
python_version = "3.12"
ignore_missing_imports = true
warn_unused_configs = true
warn_unused_ignores = true
check_untyped_defs = true
plugins = ["pydantic.mypy"]
```

- Run `.venv/bin/mypy` before every commit (CI and pre-commit enforce it).
- The `pydantic.mypy` plugin understands `BaseModel` field/default-factory signatures, so no per-call `# type: ignore[call-arg]` workarounds are needed; `mypy src tool tests` also passes cleanly.
- Use modern Python 3.12 annotations (`list[str]`, `dict[str, Any]`, `str | None`) and avoid unused `# type: ignore` comments.

### Local Hooks & CI Gates

- `.pre-commit-config.yaml` runs local-only hooks: `ruff check --fix`, `ruff format`, `mypy`, full `pytest`, markdown link checking, staged-file hygiene, and `commit-msg` Conventional Commit validation (`tool/dev_checks.py`).
- `.github/workflows/ci.yml` runs format check, lint, `mypy`, and `pytest -v` on pushes to `main` / `refactor/**` and on pull requests.
- Run `.venv/bin/pre-commit run --all-files` before committing to execute every local gate at once.

### Architectural & Python 3.12 Conventions

- **Modern Python 3.12 Typing:** Use built-in generic types (`list[str]`, `dict[str, Any]`, `tuple[int, str]`) and PEP 604 unions (`str | None`) rather than legacy `typing.List`/`Optional`.
- **Zero Import Side Effects:** Importing any module in `src/` or `tool/` must **never** call `load_dotenv()`, read `config.toml`, open log files, or create directories (`logs/` is created lazily only when `logger.enable_file_logging()` runs after CLI validation).
- **Explicit UTF-8 Everywhere:** Always pass `encoding="utf-8"` when reading/writing files and `ensure_ascii=False` when serializing JSON. See [Game-Text Integrity](./game-text-integrity.md).
- **Clean Async Patterns:**
  - Use `aiofiles` for async file I/O inside coroutine pipelines (`src/main.py`, `src/file_processor.py`, `src/glossary.py`).
  - Bound concurrency with `asyncio.Semaphore` and enforce pacing with monotonic clocks (`_TierLimiter` in `src/translator.py`) rather than blocking `time.sleep()`.
  - Never cache failed LLM results (`result.succeeded is False`) into `translation_pairs` or glossary files.
- **Secrets Hygiene:** Store API keys only in `.env`, reference only environment variable **names** (`api_key_env`) in `config.toml`, and never log raw API keys (use `logger.mask_api_key` / `logger.api_call` and sanitize error strings).

---

## 3. How to Extend the Project

### 3.1 Adding a New LLM Provider, Tier, or Model

1. **Config & Env Templates:**
   - Add the provider block `[providers.<name>]`, tier `[providers.<name>.tiers.<tier>]`, and model `[providers.<name>.models.<alias>]` to `config.toml.template` (and your local `config.toml`).
   - Add the corresponding `*_API_KEYS=` variable name to `.env.template` (never real keys).
2. **Schema Changes (if needed):**
   - Most OpenAI-compatible and LiteLLM-supported providers work out of the box with `ProviderConfig`, `TierConfig`, and `ModelConfig` in `src/config.py`.
   - If you add a new config field, update the Pydantic v2 models in `src/config.py` and keep `load_config(..., load_env=False)` side-effect-free.
3. **Tests & Docs:**
   - Add validation/resolution tests in `tests/test_config.py` and engine routing/key-rotation tests in `tests/test_translator.py`.
   - Document the new provider/schema in [Configuration](./configuration.md) and update [Changelog](./changelog.md).

### 3.2 Adding a New Utility Script in `tool/`

1. Create `tool/<script_name>.py` with a clean `build_parser()` + `main(argv: list[str] | None = None)` + `main_cli()` entrypoint so the CLI can be unit-tested in-process without spawning subprocesses.
2. If the tool is part of the primary user workflow, register a console script in `pyproject.toml` under `[project.scripts]` (e.g., `lom-<command> = "tool.<script_name>:main_cli"`) and run `uv sync --group dev` to install it into `.venv/bin/`.
3. Add tests in `tests/` exercising argument parsing, UTF-8 I/O, and error handling.
4. Update [CLI Usage](./cli-usage.md), [Modules Overview](./modules.md), [Function Reference](./function-reference.md), and [Changelog](./changelog.md).

### 3.3 Adding New Tests

Follow the conventions and mocking patterns in the [Testing & QA Guide](./testing.md):
- Mock `src.translator.litellm.acompletion` and `src.translator.asyncio.sleep`.
- Use `tmp_path` and synthetic Unity/Lua fixtures rather than external game files.
- Reset `logger._file_handler` when testing `main_async`.
- Add every new test function to the Testcase Catalog in [`docs/testing.md`](./testing.md).

### 3.4 Adding a Research Report

External benchmarks, literature surveys, model comparisons, and candidate techniques belong in `research/`, **never** mixed into `docs/`:
- Follow the naming convention and report template in [`research/README.md`](../research/README.md).
- Register the new report in [`research/README.md`](../research/README.md) and link relevant candidate ideas to future roadmap phases in [`docs/features.md`](./features.md).

---

## 4. Pull Request & Commit Checklist

Before opening a pull request or finalizing a commit:

- [ ] **Formatting:** `.venv/bin/ruff format <changed_py_files>` applied to modified Python files and `.venv/bin/ruff format --check .` exits `0`.
- [ ] **Lint Gate:** `.venv/bin/ruff check .` exits with `0` errors.
- [ ] **Type Gate:** `.venv/bin/mypy` exits with `0` errors.
- [ ] **Test Gate:** `.venv/bin/pytest -v` passes with `0` failures and covers all new/changed behavior.
- [ ] **Pre-Commit Gate:** `.venv/bin/pre-commit run --all-files` passes all hooks (format, lint, mypy, pytest, doc links, hygiene).
- [ ] **Game-Text Integrity:** Explicit `encoding="utf-8"`, `ensure_ascii=False`, preserved game markup/placeholders, and failed translations never cached (see [Game-Text Integrity](./game-text-integrity.md)).
- [ ] **Documentation Sync:** Updated all affected files in `docs/`, `README.md`, `AGENTS.md`, and `docs/changelog.md` (see the Documentation Sync Matrix in [Agent Workflow](./agent-workflow.md)).
- [ ] **Git Hygiene:** Checked `git status` and `git diff --cached` — zero `.env`, `config.toml`, `logs/`, `Resource/`, `patch_output/`, `translated_output/`, `improved_output/`, `translated_output_json/`, `testcase/`, `old_code/`, or `*.bak` files staged. Keep `uv.lock` committed if dependencies changed.
- [ ] **Commit Messages:** Follow [Conventional Commits](./agent-workflow.md#5-commit-message-convention-conventional-commits) (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`, `perf:`, `style:`, `build:`) and verify the `commit-msg` hook passes.
- [ ] **CI:** `.github/workflows/ci.yml` passes on the branch before requesting merge.

---

## Related Documentation

- [Documentation Index](./README.md)
- [Testing & QA Guide](./testing.md)
- [Game-Text Integrity](./game-text-integrity.md)
- [Agent Workflow & Playbook](./agent-workflow.md)
- [Research Hub](../research/README.md)
