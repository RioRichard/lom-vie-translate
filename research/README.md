# Research Hub — `lom-vie-translate`

This directory collects external research reports, benchmark syntheses, and candidate localization techniques that inform future improvements to `lom-vie-translate`.

## Boundary & Governance Rule

> **Strict Separation of Research vs. Implemented Code:**
> - [`../docs/`](../docs/README.md) documents **what is currently implemented** in `src/`, `tool/`, `tests/`, and `config.toml.template`.
> - `research/` holds **external studies, model benchmarks, and candidate techniques** for evaluation and future phases.
> - **Never** assume a model, prompt template, or pipeline stage described in `research/` is already implemented in `lom-vie-translate` until it is built, tested, and documented in [`../docs/`](../docs/README.md).

---

## Research Catalog

| Report | Language | Date | Focus & Key Findings |
| --- | --- | --- | --- |
| [`llm-translation-tools-report.md`](./llm-translation-tools-report.md) | English | Dec 2026 | **LLM-Based Translation Tools — Research Report.** Surveys general-purpose LLMs, commercial MT engines, open-weight translation models (NLLB-200, SeamlessM4T, TranslateGemma, Tower, X-ALMA), classic self-hosted engines, and orchestration suites. Key takeaways: no single model wins every language pair; prompt-injected approved terminology reaches 95%+ WMT26 terminology success; document-level context and automated QA matter more than chasing one model brand; reasoning/CoT modes do not improve MT quality; layered model-agnostic pipelines with fallback models are the production standard. |
| [`prompt-language-guidance.md`](./prompt-language-guidance.md) | English | Dec 2026 | **Prompt Language for Translation Instruction — JP / VN / EN / Mixed?** Investigates which language to use across system instructions, story/character context, tone rules, glossaries, and evaluation prompts (JP→VN focus, directly applicable to ZH→VN fiction). Key takeaways: adopt a **Vietnamese-first hybrid** — natively written Vietnamese instructions/context/character sheets paired with English structural XML tags (`<system_role>`, `<glossary>`, `<output_contract>`), quoted source text only as data, explicit output-language pinning + short Vietnamese exemplar to align prompt-language inertia, English evaluation/judge prompts, and mechanical output language validation. |
| [`translation-techniques-openweight.md`](./translation-techniques-openweight.md) | English | Dec 2026 | **LLM Translation Techniques for Open-Weight Models.** Engineering deep dive across six subsystems (terminology, context, RAG/TM, prompt & output control, quality loop, and open-weight serving). Key takeaways: follow **detect → retrieve → place → verify** (never dump full glossaries, which degrades quality); use longest-match-first matching, model-usable glossary schemas (`accepted_forms`, `forbidden`, `applies_when`), and lemma-aware output verification; fuzzy TM/RAG few-shot retrieval yields major gains cheaply; segment-level refinement beats document-level refinement; constrained decoding belongs on structured payloads; compact open-weight judges (≤30B, e.g., Gemma 4 31B) outperform COMET-22 / MetricX-25-QE on QE tasks. |
| [`update-2026-12-newest-models.md`](./update-2026-12-newest-models.md) | English | Dec 2026 | **LLM Translation Update — December 2026 (Qwen 3.8 → Qwen 4 & Gemma 4 vs. Gemini 3.8 / Gemini 4).** English edition of the newest-models refresh (companion to the Vietnamese translation below): open-weight Gemma 4 31B IT beats DeepL locally; Qwen4-35B-A3B has cross-script leakage risk without guardrails; "newest ≠ best" (A/B on Vietnamese); pronoun/register selection remains the hardest Vietnamese failure mode. |
| [`update-2026-12-newest-models.vi.md`](./update-2026-12-newest-models.vi.md) | Vietnamese | Dec 2026 | ***Cập nhật Nghiên cứu Dịch thuật bằng LLM — Tháng 12/2026* (Qwen 3.8 → Qwen 4 & Gemma 4 vs. Gemini 3.8 / Gemini 4).** Model benchmark update with dedicated Vietnamese focus. Key takeaways: open-weight **Gemma 4** (Apache 2.0; 31B IT beats DeepL locally; 26B-A4B reaches 89.19 FLORES+ COMET-22 with minimal INT4/INT8 loss; 12B wins 14/14 ZH↔SEA directions) is the strongest self-hosted all-rounder; **Qwen4-35B-A3B** (Apache 2.0, 1M context) excels generally but exhibits cross-script/Chinese character leakage without guardrails; "newest ≠ best" (always A/B on Vietnamese); pronoun (*xưng hô*) and register selection remain the hardest Vietnamese failure mode for LLMs; reasoning tokens negatively correlate (−0.34) with translation MQM while inflating cost. |
| [`address-and-names-cn-en-jp-to-vn.md`](./address-and-names-cn-en-jp-to-vn.md) | English | Dec 2026 | **Character Address (Xưng hô) & Character Names — CN / EN / JP → Vietnamese.** Deep-dive on the two biggest continuity failure modes: relationship-based Vietnamese address matrices (speaker × listener × situation, gender/role metadata, pronoun-drift alerts, *yobisute* staging) and name policies (CN→VI Hán-Việt readings, JP→VI unified romaji without Hán-Việt conversion, EN→VI keep as-is; lock on first appearance, protect names before translation). |

---

## Mapping Research Findings to the Roadmap

Each report maps directly to planned work in [`../docs/features.md`](../docs/features.md) and [`../docs/v2-refactor-plan.md`](../docs/v2-refactor-plan.md):

| Roadmap Phase (`../docs/features.md`) | Planned Feature / Decision | Relevant Research & Actionable Insights |
| --- | --- | --- |
| **Phase 1 — Translation QA & Reliability** | Automated placeholder, leftover-CJK, and language-ID validator with targeted auto-retry | [`llm-translation-tools-report.md`](./llm-translation-tools-report.md) (hallucination/omission risks, judge-gated revision), [`prompt-language-guidance.md`](./prompt-language-guidance.md) (§5 mechanical language-ID validation & drift guards), [`translation-techniques-openweight.md`](./translation-techniques-openweight.md) (§3.4/§7 output validators & open-model QE judges), [`update-2026-12-newest-models.vi.md`](./update-2026-12-newest-models.vi.md) (Qwen4 cross-script leakage & Gemini reasoning-leakage guardrails). |
| **Phase 2 — Translation Quality & Throughput** | Fast glossary matching (Aho-Corasick / longest-match-first) & richer glossary verification | [`translation-techniques-openweight.md`](./translation-techniques-openweight.md) (§3 greedy longest-match-first matching, `accepted_forms`/`forbidden` fields, lemma-aware verification, per-segment retrieval cap) and [`llm-translation-tools-report.md`](./llm-translation-tools-report.md) (§3.3 WMT26 terminology extraction & 200-pair cap). |
| **Phase 2 — Translation Quality & Throughput** | Multi-entry batching & structured output control | [`translation-techniques-openweight.md`](./translation-techniques-openweight.md) (§6 constrained JSON/grammar decoding on vLLM/llama.cpp, prefix caching) and [`llm-translation-tools-report.md`](./llm-translation-tools-report.md) (§3.4 multi-turn KV cache & chunking). |
| **Phase 2 — Translation Quality & Throughput** | Category-aware task routing & Vietnamese prompt optimization (*xưng hô*, register) | [`prompt-language-guidance.md`](./prompt-language-guidance.md) (§3–§4 Vietnamese-first hybrid prompts with English XML tags, explicit VN output pin, keeping EN for eval judges) and [`update-2026-12-newest-models.vi.md`](./update-2026-12-newest-models.vi.md) (§5 Vietnamese register/pronoun failure modes & model cost/quality tiers: Gemma 4 31B/26B-A4B/12B local, Gemini 4 Carbon, GPT-6.2 Sol). |
| **Phase 2 — Translation Quality & Throughput / Glossary sync** | Character address (*xưng hô*) matrices, name-locking policies, and drift/retrofit workflows | [`address-and-names-cn-en-jp-to-vn.md`](./address-and-names-cn-en-jp-to-vn.md) (§0–§3, §5–§6: speaker × listener × situation matrices, gender/role metadata, CN→VI Hán-Việt vs. JP→VI romaji rules, name protection before translation). |
| **Phase 3 — Workflow & Developer Experience** | Proofreading diffs, A/B model evaluation, and TM/RAG retrieval exploration | [`translation-techniques-openweight.md`](./translation-techniques-openweight.md) (§5 FAISS embedding TM retrieval, §7 Gemma-4-31B open QE judge) and [`prompt-language-guidance.md`](./prompt-language-guidance.md) (§6 A/B evaluation protocol). |

---

## Adding a New Research Report

### Naming & Placement Conventions
- Save reports as UTF-8 Markdown files directly inside `research/` using lowercase kebab-case:
  - English reports: `<topic-slug>.md` (e.g., `wuxia-terminology-retrieval.md`)
  - Vietnamese reports or translations: `<topic-slug>.vi.md` (e.g., `update-2026-12-newest-models.vi.md`)
- Do **not** commit executable scripts, model weights, or raw corpora inside `research/`.
- Update the **Research Catalog** and **Roadmap Mapping** tables in this file in the same commit.

### Recommended Report Template

```markdown
# <Report Title>
## <Optional Subtitle / Focus>

**Topic:** <1–2 sentence scope>
**Date:** <Month YYYY> · **Status:** Research-only (not yet implemented in `src/`)

---

## 0. Executive Summary
1. <Key finding with metric/citation [1]>
2. <Key finding with metric/citation [2]>

## 1. Context & Questions Answered
...

## 2. Evidence & Benchmarks
...

## 3. Applicability to `lom-vie-translate`
- What applies directly to ZH→VN *Legend of Mortal* localization
- Risks, trade-offs, and what needs A/B testing on our own game text

## 4. Sources
1. ...
```
