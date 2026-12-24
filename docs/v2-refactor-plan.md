# v2 Refactor Plan — Roadmap for Code Readiness (Planned)

> **Status:** M0 readiness setup is complete (this setup session); M1–M3 are planned and **not** implemented. Nothing below is considered implemented until code, tests, and `docs/` updates land together. Current implemented behavior remains documented in [`features.md`](./features.md), [`architecture.md`](./architecture.md), and [`modules.md`](./modules.md).

This plan turns the complementary work from the earlier `origin/refactor/v2` branch (`873aa15`) and the repository research reports into an ordered, testable backlog on top of the current **v0.2.0** baseline (`main`, commit `e04e0f8`).

---

## 1. Baseline & Architectural Decisions

- **Current branch:** `refactor/v2-next`, created from `main` (`e04e0f8`) on 2026-12-24. Baseline verification: `ruff check .`, `ruff format --check .`, `mypy`, and `pytest -v` pass.
- **Earlier refactor branch inspected:** `origin/refactor/v2` (`873aa15`, 2026-09-17) used a separate `lom_translate/` package with an OpenAI-compatible client, per-call round-robin routing, Aho-Corasick glossary matching, atomic writes, and dual-tier validators.
- **Why `main` is the base:** `main` is newer and already contains `uv` + `pyproject.toml`, the `litellm` multi-provider `TranslationEngine`, Zero-UABEA Unity v22 unpack/patch, story flowchart + relationship matrix *xưng hô* context, pre-flight glossary auto-check/sync, the 6 `lom-*` console scripts, and the 55-test baseline.
- **Decision:** Port only the **complementary capabilities** from `origin/refactor/v2` (dual-tier validation/auto-heal, Aho-Corasick glossary matching, atomic disk writes, typing/tooling) into the existing `src/` + `tool/` layout. Do **not** reintroduce `lom_translate/`, replace the `litellm` engine, or duplicate `OpenAI`-only routing that `main` already generalizes.
- **Research preserved:** Newer research reports previously held in an untracked legacy `docs/research/` folder were moved into the proper [`research/`](../research/README.md) hub: `address-and-names-cn-en-jp-to-vn.md` and the English `update-2026-12-newest-models.md` alongside the existing Vietnamese `.vi.md` report.

---

## 2. Milestones

### M0 — Refactor Readiness *(Completed in this setup)*

- Branch cleanup (`origin/refactor/v2` local branch deleted, fresh `refactor/v2-next` from `main`).
- New research reports registered in [`research/README.md`](../research/README.md), [`AGENTS.md`](../AGENTS.md), [`README.md`](../README.md), and [`docs/README.md`](./README.md).
- Type-checking gate: `mypy` added to the dev dependency group with `pyproject.toml` configuration (`src` + `tool`) and the `pydantic.mypy` plugin; minimal type annotations added in `src/file_processor.py`, `src/main.py`, and `src/story_flowchart.py`.
- Formatting baseline: repo-wide `ruff format` normalized all Python files; `docs/` and `research/` are excluded from Ruff formatting so Markdown code fences remain untouched. 10 test files / 69 tests pass.
- Local guardrails: `.pre-commit-config.yaml` runs Ruff check/format, `mypy`, full `pytest`, relative markdown link checks, staged-file hygiene, and Conventional Commit message validation through [`tool/dev_checks.py`](../tool/dev_checks.py); `tests/test_dev_checks.py` covers the guardrails.
- CI: `.github/workflows/ci.yml` runs format check, lint, `mypy`, and `pytest -v` via `uv sync --group dev` and `.venv/bin/...`.

**Verification:** `.venv/bin/ruff format --check .`, `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest -v`, and `.venv/bin/pre-commit run --all-files` all exit `0`.

---

### M1 — Dual-Tier Validation & Auto-Healing *(Planned — highest priority)*

**Goal:** Validate every LLM translation against hard game-text invariants and soft quality signals, auto-heal benign spacing drift, and retry with corrective feedback within a strictly bounded budget.

**Reference implementation to adapt:** `origin/refactor/v2:lom_translate/validation.py` (`873aa15`) — port semantics into `src/validation.py`, not the old package layout.

**Target files:**
- `src/validation.py` (new): validators, token extraction, auto-healing, `validate_translation` / soft validation entry points.
- `src/translator.py`: integrate correction feedback into the iterative re-prompt loop; track hard/soft retry budgets.
- `src/config.py` + `config.toml.template`: configurable validation switches and soft retry limit (default `2`), documented in [`configuration.md`](./configuration.md).
- `src/file_processor.py` / `src/logger.py`: preserve original text on exhausted hard failures, log soft warnings.
- `tests/test_validation.py` (new), `tests/test_translator.py`, `tests/test_config.py`, [`docs/testing.md`](./testing.md).

**Required behavior:**

1. **Auto-heal before validation:** normalize benign spacing introduced by LLMs around markers/tokens/tags, e.g. `[ || ]` → `[||]`, `[ | ]` → `[|]`, `{ 0 : N0 }` → `{0:N0}`, `</ color>` → `</color>`, `{[ title ]}`-style spacing where applicable, without altering valid text.
2. **Hard validators** (corrective re-prompt; if retries are exhausted, return original text with `TranslationResult.succeeded=False` so failed output is never cached):
   - `OutputExistenceValidator`: reject empty, whitespace-only, or null outputs.
   - `TokenIntegrityValidator`: preserve injected markers and interpolation tokens (`[|]`, `[||]`, `{{0:N0}}`, `{0:N0}`, `{title}`, `{{title}}`, `[{0}]`, `[{{0}}]`, and any source tokens).
   - `RichTextTagIntegrityValidator`: preserve balanced/well-formed Unity rich-text tags (`<color=...>`, `</color>`, `<b>`, `</b>`, `<i>`, `</i>`, `<size=...>`, `</size>`, `<material=...>`, `</material>`).
3. **Soft validators** (corrective re-prompt up to configurable max retries, default `2`; after exhaustion accept the translation and log warnings):
   - `LingeringCJKValidator`: detect untranslated Chinese/CJK characters left in Vietnamese output.
   - `VerbatimIdentityValidator`: detect output identical to non-trivial source text.
   - `GlossaryComplianceValidator`: check injected source→target glossary pairs appear in the translation (use matched terms for the entry; avoid false warnings on term variants).
   - `LengthRatioValidator`: detect extreme source/target length ratio anomalies.
4. **Corrective feedback re-prompting:** failed hard/soft validators produce concise diagnostics (validator name, failed rule, violated tokens/terms) appended to the next attempt's prompt; feedback must not leak secrets or break prompt structure.
5. **Bounded retry budgets / loop prevention:** every validation retry decrements a remaining budget; soft attempts are capped by `soft_validation_max_retries` (default `2`); hard attempts are capped by the existing model/route retry budget; total attempts per entry are finite.

**Acceptance criteria & tests:**
- [ ] Unit tests cover every Hard and Soft validator with valid and failing cases, plus `auto_heal_tokens` cases.
- [ ] Integration tests simulate mocked LLM outputs: hard failure → corrective re-prompt → success; exhausted hard failure → safe fallback original with `succeeded=False` (never cached); soft failure → re-prompted up to 2 attempts → accepted with warnings.
- [ ] A regression test proves no infinite retry loop when the model keeps returning invalid output.
- [ ] `docs/features.md`, `docs/architecture.md`, `docs/configuration.md`, `docs/testing.md`, and `docs/changelog.md` updated when code lands.

---

### M2 — Fast Glossary Matching & Atomic Persistence *(Planned)*

**Goal:** Remove linear glossary substring scanning and prevent partially-written/corrupted output files.

**Target files:**
- `pyproject.toml` + `uv.lock`: add `pyahocorasick>=2.0` (or implement a vetted fallback if dependency policy changes).
- `src/glossary.py`: build/cache Aho-Corasick automaton for `find_original_matches`; preserve longest-match-first ordering and duplicate-term behavior identical to the current linear implementation.
- `src/utils.py`: add shared atomic text/JSON write helpers (UTF-8, `ensure_ascii=False`, temp file in target directory + `os.replace`, cleanup on error).
- `src/file_processor.py`, `src/main.py`, `src/glossary.py`, flowchart/matrix tools: use atomic writes for output JSON, `translation_details.json`, `translation_pairs.txt`, glossary `.json`/`.txt`, and state files.
- Tests: `tests/test_glossary_and_utils.py`, `tests/test_file_processor.py`, `tests/test_unity_assets.py`.

**Acceptance criteria & tests:**
- [ ] `find_original_matches` output is parity-tested against the previous linear algorithm on overlapping terms, empty inputs, and large glossaries; automaton cache invalidates when glossary contents change.
- [ ] Atomic write helper preserves UTF-8 and `ensure_ascii=False`; simulated write failure leaves any previous target file intact and removes temp files.
- [ ] Importing `src/glossary.py` or `src/utils.py` remains side-effect free.
- [ ] All existing glossary auto-check and flowchart/matrix tests remain green.

---

### M3 — Reliability, Throughput & Workflow Features *(Planned)*

These extend the existing phased roadmap in [`features.md`](./features.md) (Phases 1–3) once M1/M2 are stable:

- **Failed-entries report & targeted retry:** export `failed_entries.json` with entry name, error metadata, route attempts, and validation failure details; add `--retry-failed` workflow to reprocess only failed entries.
- **Crash-safe checkpoint/resume:** flush completed entries/files to an incremental checkpoint and resume interrupted runs without duplicate LLM calls.
- **Category-aware task routing:** route `Story/` entries and short `UI` / item / skill strings to distinct `[tasks.*]` profiles (stronger literary model for story, cheaper/faster model for short labels).
- **Multi-entry batching:** batch short UI/item/skill strings into structured prompts with constrained JSON output support where local backends allow it.
- **`--dry-run` preview:** estimate cache hits, token volume, active routes, and projected cost without calling the LLM.
- **Proofreading diff export:** side-by-side HTML/CSV export (`Original`, `Raw`, `Translated`, glossary highlights) for human reviewers.

---

## 3. Milestone Summary

| Milestone | Scope | Source / Rationale | Main files | Status |
| --- | --- | --- | --- | --- |
| **M0** | Refactor readiness: branch, research, mypy, pre-commit, CI, dev checks | Setup | `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `tool/dev_checks.py` | **Done** |
| **M1** | Dual-tier validators, auto-heal, bounded corrective re-prompting | `origin/refactor/v2` (`873aa15`), `research/translation-techniques-openweight.md`, `research/update-2026-12-newest-models.vi.md` | `src/validation.py`, `src/translator.py`, `src/config.py`, `tests/test_validation.py` | Planned |
| **M2** | Aho-Corasick glossary matching + atomic disk writes | `origin/refactor/v2` (`873aa15`), `research/translation-techniques-openweight.md` | `src/glossary.py`, `src/utils.py`, outputs in `src/`/`tool/` | Planned |
| **M3** | Failed-entries retry, checkpoint/resume, routing, batching, dry-run, diff export | `docs/features.md` Phases 1–3, `research/` | `src/main.py`, `src/file_processor.py`, `src/config.py`, `tool/` | Planned |

---

## 4. Per-Milestone Quality Gates

Run from the repository root before every commit (all must exit `0`):

```bash
.venv/bin/ruff format <changed_py_files>
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -v
.venv/bin/pre-commit run --all-files
```

Definition of done for any feature in this plan:
1. Code follows `src/` modern Python 3.12 typing, explicit `encoding="utf-8"`, `ensure_ascii=False`, zero import side effects, and failure-safe caching.
2. Tests mock `src.translator.litellm.acompletion` and `src.translator.asyncio.sleep`; no live API keys or game files required.
3. `docs/testing.md` Testcase Catalog and test totals are synchronized.
4. [`docs/changelog.md`](./changelog.md) records the change and all affected docs are updated in the same session.
5. Commit is atomic and follows Conventional Commits (validated by the `commit-msg` pre-commit hook).
