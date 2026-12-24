# LLM & Coding Agent Workflow Playbook

This document is the authoritative execution playbook for every LLM / coding agent working in `lom-vie-translate`. It expands the quick rules in [`AGENTS.md`](../AGENTS.md) into concrete per-session procedures, quality gates, commit policies, and documentation sync requirements.

---

## 1. Non-Negotiable Engineering Guardrails

Every agent run MUST obey these guardrails without exception:

1. **Strict `.venv` Execution Only:**
   - ALWAYS run Python, `pytest`, `ruff`, `mypy`, `pre-commit`, and console scripts via `.venv/bin/...` or `uv run ...`.
   - NEVER invoke system `python`, `python3`, or `pip` directly.
2. **Secrets & Config Hygiene:**
   - API keys live **only** in `.env` (gitignored).
   - `config.toml` stores only environment variable **names** (`api_key_env`), never plaintext secrets, and MUST remain gitignored.
   - Only `.env.template` and `config.toml.template` may be committed.
   - Never print or log raw API keys (use `logger.mask_api_key` / `logger.api_call`, and sanitize credentials out of exception strings).
3. **Game-Text & Binary Integrity:**
   - Always pass explicit `encoding="utf-8"` when reading/writing files and `ensure_ascii=False` when serializing JSON.
   - Preserve all *Legend of Mortal* markup, line-break markers, and placeholders verbatim (`[|]`, `[||]`, `{{0:N0}}`, `{0:N0}`, `{title}`, `{{title}}`, `[{0}]`, `[{{0}}]`, `???`, `？？？`, `……。`, `……！`).
   - Preserve anonymous character safeguards (`ANONYMOUS_CHARACTER_NAMES`, curated base-Chinese checks) and Unity 2020.3.49f1 (v22) binary invariants (4-byte string alignment, strict trailing-byte rejection, `.bak` backup safety). Full contract: [Game-Text Integrity](./game-text-integrity.md).
4. **Zero Import Side Effects:**
   - Importing any module in `src/` or `tool/` must NEVER call `load_dotenv()`, read `config.toml`, open log files, or create `logs/`.
   - File logging is enabled lazily via `logger.enable_file_logging()` only after CLI validation succeeds.
5. **Never Cache Failed Translations:**
   - When `TranslationEngine.translate_text()` returns `TranslationResult(..., succeeded=False)`, increment `run_stats["failed"]`, keep original text in output JSON, and NEVER insert the failed result into `translation_pairs`, `contextual_pairs`, or glossary files.
6. **Strict `docs/` vs. `research/` Boundary:**
   - `docs/` documents **currently implemented code, CLI flags, schemas, tests, and active rules**, plus explicitly marked planned milestones (for example [`v2-refactor-plan.md`](./v2-refactor-plan.md)). Planned items must stay clearly marked as planned until code, tests, and docs land together.
   - `research/` holds **external studies, model benchmarks, and candidate techniques** for future phases.
   - NEVER claim a technique from `research/` is implemented in `src/` or `tool/` until code and tests actually exist.

---

## 2. Step-by-Step Per-Run Implementation Lifecycle

Follow these 7 steps in order on every implementation session:

### Step 1: Read `AGENTS.md` and Mapped Docs / Research
- Start at [`AGENTS.md`](../AGENTS.md) and consult the Task-to-Doc Routing Table.
- Read only the relevant `docs/*.md` files for your task (and `research/*.md` if designing a new roadmap capability).
- If working on the v2 refactor, open the **Session Progress Board** in [`v2-refactor-plan.md`](./v2-refactor-plan.md), confirm dependencies are `Done`, and start the first non-`Done` stage unless the user directs otherwise.
- Verify whether the feature is already implemented (`docs/`) or still a planned/research concept (`docs/features.md` / `research/`).

### Step 2: Inspect Target Code and Existing Tests
- Read the exact modules in `src/` or `tool/` you plan to modify before designing edits.
- Read the corresponding test file(s) in `tests/` (see [Testing & QA Guide](./testing.md)) to understand existing invariants, fixtures, and edge cases.
- Check `git status` and recent `git log -n 5 --oneline` to confirm a clean starting tree and match local commit conventions.

### Step 3: Implement Minimal, Scoped Changes
- Keep edits tightly focused on the requested task; avoid drive-by refactors of unrelated modules.
- Preserve backwards compatibility for both JSON schemas (`entries.Array` and direct `entries` list via `parse_json_entries`), config loading (`load_env=False`), and CLI defaults unless the task explicitly changes them.
- Uphold all guardrails in Section 1 (UTF-8, `ensure_ascii=False`, zero import side effects, failure-safe caching, masked secrets).

### Step 4: Add or Update Automated Tests
- Add unit/integration tests covering every new behavior, bugfix regression, and edge case in the matching `tests/test_*.py` file.
- Mock `src.translator.litellm.acompletion` and `src.translator.asyncio.sleep`; never make real API calls or depend on local `Mortal_Data/` or `.env` files.
- Reset `logger._file_handler` and `monkeypatch.chdir(tmp_path)` whenever testing `main_async`.

### Step 5: Format & Run Quality Gates
- Run all formatting, lint, type, test, link, and pre-commit checks defined in [Section 3](#3-pre-commit-formatting--quality-gate).
- Do not proceed to Step 6/7 until every gate passes with exit code `0`.

### Step 6: Sync Affected Documentation & Changelog
- Consult the [Documentation Sync Matrix](#6-documentation-sync-matrix) and update every affected file in `docs/`, `README.md`, `AGENTS.md`, and `docs/changelog.md` **in the same session**.
- For v2 stages, also update the Stage Card checklist/handoff note and the **Session Progress Board** row in [`v2-refactor-plan.md`](./v2-refactor-plan.md) in the same commit.
- If you added, renamed, or removed tests, update the Testcase Catalog in [`docs/testing.md`](./testing.md).
- Re-run relative markdown link verification after editing docs.

### Step 7: Pre-Commit Audit & Session Commit
- Run `git status` and `git diff --cached` to verify only intended, clean files are staged (zero secrets, zero ignored/generated artifacts).
- Create a cohesive Conventional Commit (see [Sections 4 & 5](#4-commit-per-session-policy)) unless the user explicitly asked not to commit.
- Report modified files, verification commands run, and test/lint results concisely to the user.

---

## 3. Pre-Commit Formatting & Quality Gate

Run every applicable check below **before** staging and committing:

### 3.1 Format Modified Python Files Only

```bash
.venv/bin/ruff format <changed_py_file_1> <changed_py_file_2>
```

> **Important:** Do **NOT** run `.venv/bin/ruff format .` blindly inside a `feat:` or `fix:` commit if it reformats untouched legacy files. Mixing unrelated formatting diffs with logic changes obscures review history. If repo-wide formatting is ever desired, do it in a dedicated `style:` commit. During the v2 readiness setup, the baseline was formatted once so `ruff format --check .` is enforceable; `docs/` and `research/` are excluded in `[tool.ruff].extend-exclude` so Markdown code fences stay verbatim.

### 3.2 Format Check (Must Exit `0`)

```bash
.venv/bin/ruff format --check .
```

> If the check fails, run `.venv/bin/ruff format <changed_py_files>` and re-check. Never leave formatting diffs for CI.

### 3.3 Lint Check (Must Exit `0`)

```bash
.venv/bin/ruff check .
```

### 3.4 Type Check (Must Exit `0`)

```bash
.venv/bin/mypy
```

`[tool.mypy]` in `pyproject.toml` targets `src` and `tool` with `python_version = "3.12"`, `ignore_missing_imports = true`, `warn_unused_configs = true`, `warn_unused_ignores = true`, `check_untyped_defs = true`, and `plugins = ["pydantic.mypy"]` (so Pydantic `BaseModel` constructors and `default_factory` calls type-check without ignores). Use modern Python 3.12 annotations and avoid `# type: ignore` unless truly needed.

### 3.5 Full Test Suite (Must Exit `0`, `0` Failures)

```bash
.venv/bin/pytest -v
```

### 3.6 Working Tree & Secret-Leak Audit

```bash
git status
git diff --cached --stat
```

Verify that **none** of the following are staged or untracked-by-mistake:
- Secrets or local configs: `.env`, `config.toml`
- Runtime/build/test artifacts: `logs/`, `translated_output/`, `improved_output/`, `translated_output_json/`, `patch_output/`, `Resource/`, `testcase/`, `old_code/`, `*.bak`, `*.pyc`
- Plaintext API keys inside diffs, test fixtures, logs, or docs

The pre-commit `hygiene` hook runs this same check automatically before each commit via `tool/dev_checks.py hygiene`.

### 3.7 Markdown Relative Link Check (When Modifying Docs)

Whenever creating or editing `.md` files in `README.md`, `AGENTS.md`, `docs/`, or `research/`, verify that every relative markdown link resolves to an existing file on disk:

```bash
.venv/bin/python tool/dev_checks.py doc-links
```

This check is also covered by the `doc-links` pre-commit hook and by `pytest` through `tests/test_dev_checks.py`.

### 3.8 Pre-Commit Full Hook Run

```bash
# One-time local hook installation (includes the commit-msg hook)
.venv/bin/pre-commit install --install-hooks
.venv/bin/pre-commit install --hook-type commit-msg

# Run all configured hooks manually before committing
.venv/bin/pre-commit run --all-files
```

The local hooks in `.pre-commit-config.yaml` run `ruff check --fix`, `ruff format`, `mypy`, full `pytest`, markdown link checking, staged-file hygiene, and Conventional Commit message validation (`tool/dev_checks.py commit-msg`). CI repeats the hard gates in `.github/workflows/ci.yml`.

---

## 4. Commit-Per-Session Policy

- **One Atomic Commit per Session:** Aim for **one cohesive, self-contained commit** per completed work session covering the code change, its tests, and its synchronized documentation.
- **Logical Splitting Allowed for Independent Scopes:** When a session legitimately spans independent concerns (for example, a pure `docs:` reconstruction or a standalone `style:` formatting pass alongside a `feat:` change), split them into cleanly separated, independently valid commits where **every commit passes `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, and `.venv/bin/pytest -v`**.
- **Never Commit Broken State:** Never commit half-finished code, failing tests, or lint/type errors.
- **Enforced local commit-msg hook:** `.pre-commit-config.yaml` validates commit subjects via `.venv/bin/python tool/dev_checks.py commit-msg <file>` after hooks are installed (`pre-commit install --hook-type commit-msg`).
- **Protect Published History:** Never `git commit --amend`, `git rebase`, or `git push --force` on published/shared history unless explicitly instructed by the user. Never push to a remote unless the user asks.

---

## 5. Commit Message Convention (Conventional Commits)

### Format

```text
<type>(<optional-scope>): <imperative lowercase summary>

<optional body explaining WHY the change was made, key design choices,
and verification results such as ruff + pytest counts>
```

- **Subject line:** `<= 72` characters, imperative mood (`add`, `fix`, `update`, not `added`/`fixes`), lowercase after the colon, no trailing period.
- **Scope (optional):** Short module or subsystem noun, e.g., `translator`, `glossary`, `unity`, `flowchart`, `matrix`, `config`, `cli`, `docs`, `tests`.
- **Body (recommended for non-trivial commits):** Explain *why* rather than repeating the diff, note any domain invariants preserved, and summarize verification (e.g., `Verified: ruff check (0 errors), mypy (0 errors), pytest (100 passed).`).

### Allowed Commit Types

| Type | When to Use |
| --- | --- |
| `feat` | New user-facing or internal capability (new CLI flag, pipeline stage, provider feature, utility script) |
| `fix` | Bug fix (cache corruption, parser edge case, retry/fallback bug, broken link) |
| `docs` | Documentation-only changes (`README.md`, `AGENTS.md`, `docs/*.md`, `research/*.md`) |
| `refactor` | Code restructuring that neither fixes a bug nor adds a feature |
| `test` | Adding or updating tests/fixtures only |
| `chore` | Maintenance tasks (`.gitignore`, template tweaks, lockfile updates, tooling housekeeping) |
| `perf` | Performance improvements (e.g., Aho-Corasick glossary matching, concurrency tuning) |
| `style` | Pure code formatting / whitespace changes (`ruff format` pass with zero behavioral change) |
| `build` | Packaging, `pyproject.toml` dependencies, build backend, or `.python-version` changes |

### Concrete Examples

**Good:**
```text
feat(glossary): add pre-flight 3-way auto-sync and -m glossary mode

Extracts 4 structured term categories with paired context, translates
missing/outdated entries in two waves, and syncs character vi_name into
story_flowchart.json and relationship_matrix.json.

Verified: .venv/bin/ruff check . (0 errors), .venv/bin/mypy (0 errors), .venv/bin/pytest -v (100 passed).
```
```text
fix(unity): reject trailing bytes in LeanLanguageCSV binary parser
```
```text
docs(testing): add testcase catalog for glossary autocheck suite
```
```text
test(translator): verify raw API key redaction in exhausted retry errors
```

**Bad (avoid):**
```text
Update files                          # No type, vague, capitalized
feat: Fixed bug and formatted all     # Past tense, mixed scopes, wrong type
WIP: trying new prompt                # Half-finished state
fix(src/file_processor.py): fixed caching issue when multiline strings broke translation_pairs.txt  # >72 chars, file path as scope
```

---

## 6. Documentation Sync Matrix

Whenever you change any category in the left column, you **MUST** update every corresponding file in the right column within the same session:

| Change Category | Files That MUST Be Updated |
| --- | --- |
| **CLI flags, modes, defaults, or console scripts** (`src/main.py`, `tool/*.py`, `pyproject.toml` `[project.scripts]`) | [`docs/cli-usage.md`](./cli-usage.md), [`docs/features.md`](./features.md) (if capability changed), [`README.md`](../README.md) (if Quick Start or primary workflow changed), [`docs/changelog.md`](./changelog.md) |
| **TOML / `.env` configuration schema or providers** (`src/config.py`, `config.toml.template`, `.env.template`) | [`docs/configuration.md`](./configuration.md), [`docs/troubleshooting.md`](./troubleshooting.md) (if new failure modes apply), [`docs/changelog.md`](./changelog.md) |
| **Module responsibilities, classes, or public functions** (`src/*.py`, `tool/*.py`) | [`docs/modules.md`](./modules.md), [`docs/function-reference.md`](./function-reference.md), [`docs/architecture.md`](./architecture.md) (if data flow changed), [`docs/changelog.md`](./changelog.md) |
| **New, renamed, or removed tests** (`tests/test_*.py`) | [`docs/testing.md`](./testing.md) (Testcase Catalog & total count) |
| **New or modified `tool/` utility script** (`tool/*.py`) | [`docs/cli-usage.md`](./cli-usage.md), [`docs/modules.md`](./modules.md), [`docs/function-reference.md`](./function-reference.md), [`docs/changelog.md`](./changelog.md) |
| **Game-text markers, *xưng hô* rules, character safeguards, or Unity binary invariants** (`src/utils.py`, `src/glossary.py`, `src/story_flowchart.py`, `src/relationship_matrix.py`, `src/unity_assets.py`) | [`docs/game-text-integrity.md`](./game-text-integrity.md), [`docs/testing.md`](./testing.md), [`docs/changelog.md`](./changelog.md) |
| **Architecture, pipeline stages, or roadmap status** (completing or adding roadmap items) | [`docs/architecture.md`](./architecture.md), [`docs/features.md`](./features.md), [`docs/v2-refactor-plan.md`](./v2-refactor-plan.md) (if milestone status changed), [`README.md`](../README.md) (highlights if major), [`docs/changelog.md`](./changelog.md) |
| **Agent rules, routing table, or doc structure** (`docs/*.md`, `AGENTS.md`) | [`AGENTS.md`](../AGENTS.md), [`docs/README.md`](./README.md), [`docs/agent-workflow.md`](./agent-workflow.md), [`README.md`](../README.md) (if doc map changed) |
| **CI, pre-commit hooks, or developer guardrail scripts** (`.github/workflows/ci.yml`, `.pre-commit-config.yaml`, `tool/dev_checks.py`) | [`docs/agent-workflow.md`](./agent-workflow.md), [`docs/contributing.md`](./contributing.md), [`docs/cli-usage.md`](./cli-usage.md), [`docs/modules.md`](./modules.md), [`docs/function-reference.md`](./function-reference.md), [`docs/testing.md`](./testing.md) (if tests added), [`AGENTS.md`](../AGENTS.md), [`docs/changelog.md`](./changelog.md) |
| **External research reports** (`research/*.md`) | [`research/README.md`](../research/README.md), [`docs/features.md`](./features.md), [`docs/v2-refactor-plan.md`](./v2-refactor-plan.md) (roadmap pointer only — do not mark as implemented) |

---

## 7. Cross-Session Stage Tracking (v2 Refactor)

The v2 refactor spans multiple sessions and coding agents. [`v2-refactor-plan.md`](./v2-refactor-plan.md) is the single live tracker:

1. **Start of session:** Read the **Session Progress Board** at the top, confirm the next non-`Done` stage and its dependencies, and open that stage's **Stage Card**. Verify `git status --short` is clean and `git log -3 --oneline` matches the recorded commit.
2. **During the session:** Keep changes scoped to that Stage Card. If scope shifts, record the decision and follow-ups in the card's Handoff Note in the same commit.
3. **End of session (same atomic commit):**
   - Check off completed items in the Stage Card and add a concise **Handoff Note** (decisions, edge cases, follow-up work).
   - Update the **Session Progress Board** row: `Status`, `Commit` (`HEAD` or short hash), `Tests` (collected test count), and `Next Session`.
   - Update [`docs/changelog.md`](./changelog.md) and every affected document per the [Documentation Sync Matrix](#6-documentation-sync-matrix).
   - Run all Section 3 quality gates and commit with a Conventional Commit.
4. **Status rules:** `Planned` -> `In Progress` -> `Done`. Never leave a stage `In Progress` without recording the blocker in its Handoff Note. `Done` requires code + tests + synchronized docs in one passing commit.

---

## Related Documentation

- [Agent Entry Point (`AGENTS.md`)](../AGENTS.md)
- [Documentation Index](./README.md)
- [v2 Refactor Plan & Stage Tracker](./v2-refactor-plan.md)
- [Testing & QA Guide](./testing.md)
- [Game-Text Integrity](./game-text-integrity.md)
- [Contributing Guide](./contributing.md)
- [Changelog](./changelog.md)
