# Documentation Index — `lom-vie-translate`

Welcome to the documentation hub for **`lom-vie-translate` (v0.2.0)** — an asynchronous Python 3.12 localization toolkit for translating ***Legend of Mortal*** game text from **Chinese (Simplified)** (`ChineseSimplified`) to **Vietnamese**.

> **Scope Boundary:** Everything in `docs/` describes **currently implemented** code, configuration, CLI behavior, tests, and engineering rules in this repository, plus explicit plans/milestones clearly marked as planned in [`v2-refactor-plan.md`](./v2-refactor-plan.md). External benchmarks, model evaluations, and candidate techniques for future releases live in [`../research/README.md`](../research/README.md).

---

## Documentation by Audience

### Users & Localizers

| Document | Description |
| --- | --- |
| [`features.md`](./features.md) | Complete inventory of implemented v0.2.0 features and the phased improvement roadmap (Phases 0–3, including Phase 0.5 readiness). |
| [`v2-refactor-plan.md`](./v2-refactor-plan.md) | Concrete v2 refactor backlog with the live **Session Progress Board**, Stage 0a–9 cards, cross-session handoff protocol, and acceptance criteria (all v2 stages M0–M3.5 complete). |
| [`configuration.md`](./configuration.md) | Full `.env` secrets and `config.toml` (`Provider -> Tier & Model -> Task`, `[run]`, `[validation]`, `[batching]`) schema, provider presets, category-aware task routing, batch eligibility/fallback semantics, and route overrides. |
| [`cli-usage.md`](./cli-usage.md) | Runnable guide to the Zero-UABEA 3-step workflow, `lom-translate` modes & flags (including `--dry-run`), all 7 console scripts, 11 user `tool/` utilities, and developer guardrail commands. |
| [`troubleshooting.md`](./troubleshooting.md) | Practical Issue / Cause / Fix cookbook for config errors, rate limits, local servers, `.bak` restoration, JSON formats, and tests. |

### Architecture & Code Reference

| Document | Description |
| --- | --- |
| [`architecture.md`](./architecture.md) | System diagrams (Zero-UABEA flow, async producer-consumer pipeline, `TranslationEngine` retries/fallbacks) and data schemas. |
| [`modules.md`](./modules.md) | Repository layout, dependency graph, packaging metadata, and module map covering all 12 `src/` modules and 12 `tool/` scripts (11 utilities + `dev_checks.py`). |
| [`function-reference.md`](./function-reference.md) | Function-by-function technical walkthrough of key classes, algorithms, inputs/outputs, and invariants across `src/` and `tool/`. |

### QA & Domain Rules

| Document | Description |
| --- | --- |
| [`testing.md`](./testing.md) | Test execution inside `.venv`, Ruff/mypy/pre-commit gates, testing patterns (async mocks, synthetic Unity/Lua fixtures), and catalog of all 12 test files (156 tests). |
| [`game-text-integrity.md`](./game-text-integrity.md) | *Legend of Mortal* localization contract: UTF-8/JSON mandates, preserved game markers, wuxia *xưng hô*, anonymous names, and Unity v22 invariants. |

### Contributors & LLM Agents

| Document | Description |
| --- | --- |
| [`contributing.md`](./contributing.md) | Human contributor guide: `uv`/`.venv` setup, Ruff + `mypy` + `pre-commit` standards, adding providers/tools/tests, and PR checklist. |
| [`agent-workflow.md`](./agent-workflow.md) | Authoritative rules, 7-step per-run execution loop, pre-commit/format/lint/type/test gates, commit conventions, and doc-sync matrix for AI coding agents. |
| [`changelog.md`](./changelog.md) | Release and commit history from initial project setup (`0.1.x`) through `0.2.0` and `[Unreleased]` documentation reconstruction & v2 readiness. |

---

## Suggested Reading Paths

- **I want to translate and patch the game right now:**
  [`../README.md`](../README.md) → [`configuration.md`](./configuration.md) → [`cli-usage.md`](./cli-usage.md) → [`troubleshooting.md`](./troubleshooting.md)
- **I want to understand or modify the codebase:**
  [`features.md`](./features.md) → [`v2-refactor-plan.md`](./v2-refactor-plan.md) → [`architecture.md`](./architecture.md) → [`modules.md`](./modules.md) → [`function-reference.md`](./function-reference.md) → [`testing.md`](./testing.md) → [`contributing.md`](./contributing.md)
- **I am an AI / coding agent starting a session:**
  [`../AGENTS.md`](../AGENTS.md) → [`agent-workflow.md`](./agent-workflow.md) → [`game-text-integrity.md`](./game-text-integrity.md) → task-specific docs from the routing table in [`../AGENTS.md`](../AGENTS.md)
- **I am researching better models, prompts, or translation techniques for upcoming phases:**
  [`features.md`](./features.md) → [`../research/README.md`](../research/README.md)

---

## Research Hub

External translation research, model comparisons, and prompt-engineering studies live under [`../research/`](../research/README.md):

- [`../research/README.md`](../research/README.md) — Research Hub index, governance boundary, roadmap mapping, and new-report template.
- [`../research/llm-translation-tools-report.md`](../research/llm-translation-tools-report.md) — Landscape of LLM translation tools, commercial engines, open-weight models, and orchestration techniques (EN, Dec 2026).
- [`../research/prompt-language-guidance.md`](../research/prompt-language-guidance.md) — Prompt language design (VN-first hybrid with EN structural tags) and language-drift guardrails (EN, Dec 2026).
- [`../research/translation-techniques-openweight.md`](../research/translation-techniques-openweight.md) — Open-weight engineering techniques: glossary matching/verification, TM/RAG, context caching, open judges, and serving (EN, Dec 2026).
- [`../research/update-2026-12-newest-models.vi.md`](../research/update-2026-12-newest-models.vi.md) — *Cập nhật Nghiên cứu Dịch thuật bằng LLM — Tháng 12/2026*: Qwen 3.8/4, Gemma 4, Gemini 3.8/4, and Vietnamese benchmarks (VI, Dec 2026).
- [`../research/update-2026-12-newest-models.md`](../research/update-2026-12-newest-models.md) — English edition of the December 2026 newest-models update (EN, Dec 2026).
- [`../research/address-and-names-cn-en-jp-to-vn.md`](../research/address-and-names-cn-en-jp-to-vn.md) — *Character Address (Xưng hô) & Character Names — CN / EN / JP → Vietnamese*: relationship matrices, register rules, and name-locking policies (EN, Dec 2026).
