# Prompt Language for Translation Instruction — JP / VN / EN / Mixed?
## Which language to write the system prompt, story/character summary, glossary, tone rules and output spec in — research report (JP→VN focus)

**Question answered.** When instructing an LLM to translate JP→VN (fiction/general), should the prompt components — system prompt, story/character summaries, tone/style instructions, glossary — be written in **Japanese, Vietnamese, English, or a mix**?

**Method.** Survey of (a) the direct research literature on prompt language for translation, (b) multilingual system-prompt studies, (c) drift/inertia/leakage research, (d) practitioner evidence from JP, VN, EN toolchains — including what real JP→VN pipelines actually do. All sources in §8. Builds on `translation-techniques-openweight.md` and `address-and-names-cn-en-jp-to-vn.md`. Research-only; no code.

**Data date:** December 2026.

---

## 0. The short answer

**Use a "Vietnamese-first hybrid":**

1. **Instruction layer (system prompt, task rules, tone, output spec): Vietnamese — natively written, not machine-translated.** English is an acceptable fallback; **never make Japanese the instruction language.**
2. **Structural XML tag names stay English** (`<system_role>`, `<task>`, `<glossary>`, `<output_contract>`) — the one part where English reliably helps compliance.
3. **Japanese appears only as quoted data**: source text, glossary left-hand sides, name forms. Never as the language of meta-instructions.
4. **Story/character summary: Vietnamese** (JP only in brackets/quotes for names/terms). Avoid long English context blocks; if EN must be reused, delimit and label it.
5. **Pin the output language explicitly** ("Đầu ra: tiếng Việt (Vietnamese, vi)") **+ give one short Vietnamese exemplar** — this beats any amount of instruction text for keeping output in VN.
6. **Evaluation prompts: English.** Keep translation prompts and evaluation prompts in separate languages.
7. **Validate output language mechanically** (language-ID per segment) — instructions reduce drift, they don't eliminate it.

Why VN over EN for the instruction layer: the only direct translation study on this question found **target-language prompts produce translations that human experts prefer** (P(TARGET)=0.646, p=0.014 [1]); the effect **grows with prompt complexity** — and translation-brief-style prompts (what we need) are exactly the complex kind [1]. Meanwhile the old "English is best" findings have eroded: after removing translationese bias, "the advantage of adopting English instructions is not overwhelming" [3], and one 2026 study found **prompt language had negligible impact** while prompt *content* dominated [2]. The decisive argument for VN is **alignment**: models exhibit strong **prompt-language inertia** — when they fail, they stay trapped in the prompt's language (>60% of failures) [7] — so instructions in VN + output in VN makes inertia work *for* us; instructions in EN + output VN fights it. VN is also mid-to-high resource for the models we care about (Gemma 4 31B/26B, Qwen 4), and VN must appear in the prompt anyway (address rules, tone examples). English remains fine if cost-driven (30–40% token savings on a repeated system prompt [32]) — but add the drift guards in §5.

---

## 1. Separate four (five) languages — the core mental model

Every translation setup juggles separate choices [12][16][18]:

| Layer | What it is | JP→VN recommendation |
|---|---|---|
| **Instruction language** | system prompt, rules, tone, output spec | **VN** (hybrid with EN tags) |
| **Data/context language** | story summary, character sheets, TM examples | **VN**, JP only quoted; avoid long EN |
| **Source language** | the text being translated | **JP**, clearly delimited (`<source>`) |
| **Output language** | the translation | **VN** — stated explicitly, validated |
| **Evaluation language** | judge/QA prompts | **EN** (practitioner standard [28]) |

Two rules of thumb from the literature:
- **Unplanned code-switching inside the instruction layer hurts** (grammaticality, factuality, safety degrade when foreign tokens are inserted into an instruction matrix [22]); **structured, delimited mixing is fine and often best** (labeled examples, glossary lines, quoted source [23][31]).
- **Keep one instruction language per prompt** and don't mix instruction languages mid-prompt [18][19]; mixing belongs to *content blocks*, not *rules*.

---

## 2. The evidence

### 2.1 Direct studies on prompt language in translation

| Study | Pair | Model | Finding |
|---|---|---|---|
| **EAMT 2026** [1] | ES↔IT, advertising + biomedical | GPT-5.1 | Target-language prompts → translations **preferred for post-editing** (intercept P(TARGET)=0.646, p=0.014, OR=1.82 [1.13–2.94]). Majority-preferred 7/10 texts (ES>IT advertising), 7/10 (biomedical), 6/10 + 5/10 (IT>ES). **Effect grows with prompt complexity**: output divergence (Levenshtein) 30.4 (basic) → 33.9 (persona) → 82.5 (functional brief). "The language in which a prompt is formulated can be as consequential as the prompt's content." |
| **Lai & Li 2026** [2] | ES→ZH journalistic | GPT-5.2 | 48 conditions (4 prompt types × 3 languages × 4 articles): **"Prompt language had a negligible impact"** under BLEU/BERTScore and MQM human eval. Prompt *type* dominated: theory-driven BRIEF prompt best on MQM (8.66 vs 7.84). |
| **NAACL 2025** [3] | multilingual | several | After removing translationese bias from test sets: **English instruction advantage "not overwhelming"**; per-task differences (e.g., reading comprehension favors EN, lexical simplification favors target language). Semantically equivalent prompts in different languages yield divergent generations — **>half of outputs differ** [1 citing 3]. |
| **Zhang et al. 2023** [4] | multi (incl. into-Chinese) | GLM-130B | English template best **on average**, but the **target-language template improved translation INTO that language**; a template in a language the model handles poorly (German for GLM) **degenerated** output. |
| **ELTLS 2026** [5] | ZH→EN, literary | GPT-3.5 | English prompt beat Chinese prompt by **+4.2 BLEU avg / −3.8 TER** (p<0.05). Caveats: 3 sentences, 2023-era model. |
| **ETH Zurich 2025** [6] | multi | various | Errors in prompts mainly hurt **instruction-following** (extra text, wrong language), not core translation; **variance from prompt choice > variance from prompt errors**. Imperfect VN/JP grammar in a prompt is far less costly than a badly designed prompt. |

**Reading:** modern evidence does not support "always English." The newest direct study favors **target-language** prompts; a 2026 study finds language ≈ negligible and content dominant; both agree the *design* matters most. Where effects exist, they point VN's way for VN output.

### 2.2 System-prompt language studies (general, incl. Vietnamese)

- **Cross-lingual prompt steerability (2025)** [13]: English system prompts performed **slightly worse** than same-language prompts across 5 languages / 3 models / 3 benchmarks, with **significantly higher variance** across languages; the drop is "marginal" and English saves maintenance. Also: CoT/scenario/emotion components help; role/style/behavioral components can *hurt* task metrics (translation caveat: for us style **is** the task, so style rules are necessary content — keep them concrete, not decorative).
- **MGSM / cross-lingual reasoning** [21][11]: English-mediated prompting competitive or better, **largest differences on the least-represented languages** — i.e., language choice matters more for low-resource languages. Vietnamese sits in the middle; for our strong models the gap is small.
- **Arabic 11-task study (198 experiments)** [20]: non-native (EN) prompts best on average, then mixed, then native — evidence that for **mid/low-resource languages on weak models**, EN instructions can still win. Model capability is a moderator: Zhang's German-template collapse [4] shows instruction language must be one the model handles well.
- **Enterprise platform guidance (Appian)** [17]: write core instructions in English, always state the output language explicitly, and for high-accuracy reasoning tasks use a translate→reason-in-English→translate-back pattern. Note the tension: for **translation itself**, the extra translation hops lose nuance (the VN practitioner warning [32]); keep the pattern for non-translation analysis, not for the translation call.
- **VN-specific hybrid experiment (MindVerse Lab, 14,500 API calls)** [31]: highest quality came from **"Hybrid Prompting": Vietnamese context & examples + English XML tag names** — EN tags exploit the models' instruction-following training; VN content captures native nuance and avoids stiff "translationese." Model-specific notes: Claude → nested XML; GPT → Markdown/JSON; Qwen → clear reasoning tags.
- **Translation-based vs native prompting (ACL 2026)** [25]: no single strategy is universally optimal — translating the input into English before inference strongly benefits **low-resource** languages while high-resource languages gain little; a learned router beats fixed strategies. For VN (mid-resource) the expected gain from an EN-pivot is small — and the double-translation cost is real [32].
- **Long-CoT pivot languages** [24]: English-as-pivot reasoning helped Japanese and Latvian, not French, insufficient for Swahili — the pivot trick is **language-specific; test, don't assume**.

### 2.3 Drift, inertia and leakage (why alignment wins for long-form)

- **WMT26 MIST findings** [7]: cross-lingual prompts → **strong prompt-language inertia** — failures stay trapped in the prompt's language (>60% across systems) rather than defaulting to English (≤2%). Multi-stage pipelines lost the language constraint entirely (two-stage pivot: 94.7% inertia, 0.0% on-target); cross-lingual summarization shows severe **English leakage unless language-gated**.
- **Multilingual RAG drift** [8]: when context language ≠ target language, models drift; **English is the strongest interference source** ("semantic attractor") for non-English targets; drift is decoder-level, not comprehension.
- **Code-switched interactions (OLA, ACL 2026)** [9]: models **systematically fail to infer output language** from mixed-language prompts — even frontier models. Never leave the output language implicit.
- **Language confusion (2024)** [14]: aggravated by complex prompts and high temperature; **mitigated by few-shot prompting**.
- **Vietnamese reasoning study (SIGUL 2026)** [42]: VN-adapted models **performed better when instruction language aligned with response language**; one model collapsed entirely under cross-lingual (code-switched) instructions. Direct VN evidence for alignment.
- **Practitioner drift guide (Multigrid)** [10]: pin the target language explicitly by name; **one short exemplar in the target language shifts the distribution more reliably than any amount of instruction text**; tag foreign-language context with delimiters; **re-anchor the language instruction at the end**; separate reasoning language from answer language.

### 2.4 Practitioner evidence — what real teams do

**Japanese teams:**
- classmethod (AWS JP blog) [28]: JP→EN translation pipeline — the **translation system prompt is written with English rules** (Markdown preservation, URL non-translation, etc.), and **evaluation prompts are in English** deliberately ("evaluation models are more proficient in English; prioritize evaluation accuracy/stability").
- seeknetusa (JP marketing firm) [26]: synthesis — English prompts tend to give more detail and stronger instruction-following; **the real problem with Japanese prompts is ambiguity** (omitted subjects/constraints), fixed by explicitly writing 主語 (who), 目的 (goal), 制約条件 (constraints). Cites a JP reading-estimation verification [27] where English prompts followed fine-grained conditions better, and NAACL 2025 [3] for task-dependence. Recommended workflow: JP requirements → AI converts to EN prompt → human review (HITL).
- ILU (JP localization vendor) [29]: ran JP vs EN prompt versions for JP→EN news translation — treating prompt language as a testable variable, both viable.
- future-prompt (JP) [30]: five controlled tests of JP business-email translation into EN/ZH/KO/**VI** with Claude Opus 5.5 / Haiku 4.5, "just ask" vs "rules prompt" — no clear overall difference, but the rules prompt preserved implication/strength nuances in all 10 conditions. Small sample; directionally: well-written rules help subtle register, and VI was explicitly in scope.

**Vietnamese teams:**
- MindVerse Lab [31]: hybrid VN + EN-tags won (see 2.2).
- "Vietnamese Token Tax" (DEV) [32]: **write the system prompt in English, keep output in Vietnamese** — saves 30–40% tokens on the repeated system prompt; one line "Always respond in Vietnamese" works well on modern models; **do not** translate input→EN→back (two extra calls, lost nuance).
- tinhte (VN community experiment) [33]: for complex tasks (reading a whole book), the English prompt produced richer output; simple tasks identical; the effect was smaller than other factors. Anecdotal, GPT-4-era.
- diyai.vn [34]: vendors don't mandate prompt language; if your examples/customers are VN, **writing in VN makes review and maintenance easier**.
- VN prompt templates for translation are widespread and VN-written: gemini.vn [40] (VN prompt template with role/context/output-format/"keep placeholders" rules), docbabel [41] (VN guide: state target language, keep names, glossary, tone; prompt components table).
- JP→VN toolchains: **LN-VN-Translator** (thangdam97) [35] — architecture is **Vietnamese-centric**: 34 KB Vietnamese pronoun system, genre vocabulary, VN expression mapping, Hán-Việt ratio by genre; output structure `METADATA_THOUGHT_PROCESS` + `VIETNAMESE_TRANSLATION`; XML-tag prompt architecture; documents that a heavy-handed "deterministic processor" system override **collapsed quality (15/100 → 92/100 when working with the model's instincts)**. `vietnovel-ai-translator` [36] takes a **story-context description** to keep gender/world/style consistent ("Tiếng Nhật khó hơn tiếng Anh" — JP harder than EN); the EN→VI fiction fork [37] ships a **literary system prompt** (`novel_style_prompt.txt`).
- VN long-form guides [38][39] converge on the same package: glossary + voice note + previous-chapter tail **in VN**, character sheets in VN with relationships/register/address recorded as rules (ties directly into our xưng-hô matrix report).

**What this shows:** nobody runs JP-only instruction layers for JP→VN. The working practice splits into (a) VN instruction layer + VN content (VN toolchains), (b) EN instruction layer + VN output pin (cost-conscious engineering), and (c) hybrid VN content + EN structural tags (the VN lab winner; also what the LN-VN XML architecture resembles). All three are defensible; (a)/(c) match the research best for quality-critical fiction.

---

## 3. Recommended design, field by field (JP→VN)

| Prompt field | Recommendation | Confidence | Key evidence |
|---|---|---|---|
| **System role + task rules** | **VN**, natively written | Med-High | EAMT target-lang preference [1]; NAACL not-overwhelming [3]; negligible-impact [2]; alignment/inertia [7][42] |
| **Structural tags** | **EN tag names** (`<system_role>`, `<glossary>`) | Med (practitioner) | VN lab hybrid winner [31]; Claude/XML practice [18][28] |
| **Output-language pin** | Explicit, by name + tag: "Đầu ra: tiếng Việt (Vietnamese, vi)" + re-anchor at end | **High** | Drift/inference failures [9][10]; inertia [7]; leakage [7][8] |
| **Story summary** | **VN**; JP only in quotes/brackets; no long EN blocks (if unavoidable, delimit + label) | Med-High | EN = strongest drift attractor [8]; register transfer [11]; VN toolchain practice [35][36][38] |
| **Character sheets / address rules** | **VN** (they describe VN output forms; must contain VN tokens like ta/ngươi, anh/em, ạ/dạ) | **High** | Companion address report; [39] |
| **Glossary / name table** | **Bilingual by nature**: `JP form -> VN rendering` (+ optional EN category tag) | **High** | Every toolchain; [31][35] |
| **Tone / style rules** | **VN with VN examples** (encode specifics: register, particles, sentence rhythm); EN tag names fine | Med-High | Tone/formality best in target language [15]; register transfers from prompt [11]; translationese-avoidance [31] |
| **Few-shot examples** | **JP→VN aligned pairs**; VN side natively written; never EN-side examples for VN output | Med-High | Cross-language few-shot hurts [15][16]; few-shot mitigates language confusion [14]; exemplar > instruction for language [10] |
| **Reasoning/analysis** | Keep minimal (reasoning doesn't help translation); if enabled, allow model default or EN, **gate final output to VN** | Med | [24] pivot language-specific; prior report's reasoning finding; [10] separate reasoning/answer language |
| **Evaluation / judge prompts** | **EN** | Med (practitioner) | [28]; judge calibration advice [19] |
| **Validators / QA scripts** | Either EN or VN — **one language**, machine-checkable labels | Low stakes | [12] language-agnostic rules; [19] validate language-match |

---

## 4. Concrete JP→VN prompt architecture (recommended)

Recommended shape: **VN instructions + EN tag names + JP only inside `<source>`/glossary.** (Adapt tag names to model family; Claude/Qwen like XML [31][28].)

```text
<system_role>
Bạn là dịch giả chuyên nghiệp Nhật → Việt, dịch tiểu thuyết sang tiếng Việt tự nhiên,
giữ đúng giọng nhân vật và mạch truyện. Không thêm chú thích, không tóm tắt.
</system_role>

<task>
Dịch toàn bộ văn bản trong thẻ <source> sang tiếng Việt.
</task>

<story_context>
[Tóm tắt cốt truyện NGẮN — viết bằng tiếng Việt: bối cảnh, nhân vật chính, quan hệ,
giai đoạn hiện tại. Tên riêng kèm dạng gốc tiếng Nhật trong ngoặc: Takahashi Aoi (高橋蒼).]
</story_context>

<character_sheet>
- Takahashi Aoi (高橋蒼) — nam, 17 tuổi. Tự xưng: "tớ" (thân mật) / "tôi" (trang trọng).
  Gọi người khác: "cậu" với bạn cùng lớp; "chị" với senpai nữ.
- [Các nhân vật khác tương tự: tuổi, vai trò, tự xưng, cách gọi, đặc điểm giọng nói]
</character_sheet>

<address_rules>
[Quy tắc xưng hô theo cặp — từ ma trận xưng hô, viết bằng tiếng Việt]
- Aoi → Mio (bạn thân, hằng ngày): xưng "tớ", gọi "Mio" (không dùng kính ngữ).
- Mio → Aoi (hằng ngày): xưng "mình", gọi "Aoi".
- Aoi → cô giáo (trang trọng): xưng "em", gọi "cô".
</address_rules>

<glossary>
BẮT BUỘC dùng đúng các dạng sau khi từ gốc xuất hiện:
- 王都 -> vương đô
- 聖剣 -> thánh kiếm
- 幼馴染 -> thanh mai trúc mã
[Tên riêng theo quy tắc đã chốt — romaji, họ trước: Takahashi Aoi]
</glossary>

<style_and_tone>
- Kể chuyện nhẹ nhàng, nhịp câu ngắn trong cảnh hành động; đối thoại tự nhiên
  như người Việt nói, không dịch sát từng chữ.
- Giữ trợ từ cuối câu đặc trưng của nhân vật ("…nhỉ", "…đấy", "…cơ mà").
</style_and_tone>

<output_contract>
- Đầu ra: tiếng Việt (Vietnamese, vi). Không giữ câu tiếng Nhật nào trong bản dịch
  (trừ tên riêng giữ romaji theo quy định).
- Giữ nguyên ranh giới đoạn văn; 「」 đổi thành "…" theo quy ước của dự án.
- Nhắc lại: bản dịch PHẢI bằng tiếng Việt.
</output_contract>

<source>
[Văn bản tiếng Nhật — chỉ phần cần dịch]
</source>
```

Notes on the template:
- **Language re-anchor at the end** ("Nhắc lại: bản dịch PHẢI bằng tiếng Việt") — position effects are real; a trailing reminder is the highest-leverage fix for drift [10].
- One **short VN exemplar** (2–4 sentences of the target style) inside `<style_and_tone>` or as one `<example>` pair outperforms more prose [10][14].
- The summary/character/address blocks are exactly the pieces our tooling already generates (see address/name report §5) — write them in VN, keep JP as quoted identifiers.
- If a chunk contains no character info, inject only the relevant subset (token efficiency + reliability — prior report).

---

## 5. Guardrails and failure modes

1. **Prompt-language inertia** [7]: a VN prompt keeps output VN; an EN prompt can leak EN, especially in multi-stage pipelines (two-stage pivot lost the constraint 94.7% of the time — the rewrite stage "targeted the document's language metadata rather than the constraint within the prompt"). → enforce the target language **in every stage's prompt** and validate each stage's output [19].
2. **English leakage from context** [7][8]: long EN blocks (summaries, TM examples, RAG docs) are the strongest drift attractor for non-EN targets. → prefer VN context; **delimit + label** any foreign-language block; consider translating EN reference material into VN before injection.
3. **Implicit output language** [9]: models fail to infer language from code-switched/mixed prompts (frontier models included). → always explicit; never rely on "it will figure out from the Vietnamese glossary."
4. **Unplanned mid-sentence code-switching in rules** [22] degrades parsing. → structured mixing only (labeled blocks, glossary lines, quoted JP).
5. **Machine-translated instruction prompts** [11]: a *translated* native system prompt is the worst of the three options (drawbacks of both, benefits of neither). → write the VN prompt natively; if starting from EN, rewrite, don't translate.
6. **Model-language mismatch** [4]: instruction language must be one the model handles well (German template collapsed for GLM-130B). → VN is safe for Gemma 4 31B/26B and Qwen 4-class; for small/weak models, EN instructions + VN pin is the safer default.
7. **Language confusion** [14]: complex prompts + high temperature aggravate; few-shot mitigates. → keep temp low (0.1–0.2 for translation — prior report), use one VN exemplar.
8. **Token tax** [32]: VN text costs ~30–40% more tokens than EN; the system prompt repeats every call. → if cost-critical: EN system prompt + explicit VN pin + VN examples; enable prompt caching; measure both variants (§6).
9. **Eval contamination**: if evaluators/judges see VN-prompt outputs in VN and EN-prompt outputs in EN, native-language bias can inflate preferences (EAMT noted evaluator-profile effects [1]). → same conditions for both arms in our A/B test.

---

## 6. How to test this on our own models (protocol)

The literature is directionally clear but not settled for JP→VN fiction on Gemma 4. A one-day experiment settles it for our stack:

**Conditions** (same chapters, same model snapshot, temp 0.1, fixed everything else):
- **A: VN instruction layer** (VN content + EN tags) — recommended default.
- **B: EN instruction layer** + explicit VN output pin + VN exemplar.
- **C: JP instruction layer** — include to demonstrate/quantify the failure mode (expected worst; also tests JP leakage).

**Models:** Gemma 4 31B-IT and Gemma 4 26B-A4B-IT (our baselines).
**Material:** 3–5 chapters across genres (school LN, fantasy/cổ trang-style, dialogue-heavy scene); use the **complex** prompt template — the language effect grows with prompt complexity [1].

**Metrics** (per EAMT/MIST methodology adapted):
1. **Language-match rate** per segment (fastText lid.176 or equivalent) — drift/leakage count [19].
2. **Glossary/name fidelity** — exact-match check for locked terms.
3. **Address fidelity** — spot-check the xưng-hô matrix; role-reversal test for relationship fit (companion report).
4. **Human preference** — pairwise, native VN judges, **blind to condition**, + one LLM judge (Gemma 4 31B-class, calibrated against natives) [1][19].
5. **Token cost & latency** — quantify the VN token tax vs quality delta.

**Decision rule:** if A beats B on 1–4 beyond noise → ship VN-first hybrid. If within noise → ship B (cheaper, easier maintenance) + guards. If C shows JP leakage at any rate → JP instruction layer is ruled out permanently.

---

## 7. Open questions

- No published study isolates *system-prompt-only* language variation for translation (all vary the whole prompt) [11]; our A/B test above would be one of the cleaner data points.
- The VN hybrid (VN content + EN tags) rests on one strong practitioner lab [31], not peer review — treat as hypothesis until our test.
- Interaction with RAG/TM: whether VN-language TM examples beat bilingual JP→VN TM examples for retrieval-augmented translation is untested (our techniques report assumes bilingual pairs).

---

## 8. Sources

1. Bove, Di Cataldo, Maestroni — Evaluating the Effect of Prompt Language on LLM-based Translation: Evidence from Spanish<>Italian Translation (EAMT 2026) — https://aclanthology.org/2026.eamt-1.51.pdf
2. Lai & Li — The Role of Prompt Language and Translation-Theory-Driven Prompts in LLMs: Spanish-Chinese Journalistic Translation (arXiv 2607.03160; EAMT 2026) — https://arxiv.org/abs/2607.03160
3. Enomoto et al. — A Fair Comparison without Translationese: English vs. Target-language Instructions for Multilingual LLMs (NAACL 2025) — https://aclanthology.org/2025.naacl-short.55/
4. Zhang, Haddow, Birch — Prompting Large Language Model for Machine Translation: A Case Study (ICML 2023) — https://proceedings.mlr.press/v202/zhang23m/zhang23m.pdf
5. An Empirical Study on the Quality of Chinese-English Translation under Bilingual Prompts (ELTLS 2026) — https://doi.org/10.22158/eltls.v7n5p122
6. How Important is 'Perfect' English for Machine Translation Prompts? (ETH Zurich; arXiv 2507.09509) — https://arxiv.org/html/2507.09509v2
7. Schmidtová et al. — Findings of the WMT26 Multilingual Instruction Shared Task: Small Models Are Not Yet Polyglots (prompt-language inertia; English leakage) — https://aclanthology.org/2026.wmt-main.50.pdf
8. Li, Xu, Xie — Language Drift in Multilingual Retrieval-Augmented Generation (arXiv 2511.09984) — https://arxiv.org/html/2511.09984
9. OLA: Output Language Alignment in Code-Switched LLM Interactions (ACL 2026) — https://aclanthology.org/2026.acl-long.2162.pdf
10. Multigrid — Language Drift in Multilingual Conversations (pin, exemplar, tagging, re-anchor) — https://multigrid.ai/learn/language-drift
11. Multigrid — Does System Prompt Language Change Output Quality? (three mechanisms; translated-native worst) — https://multigrid.ai/learn/system-prompt-language-output-quality
12. Multigrid — Writing System Prompts for a Product Used in Many Languages (agnostic vs language-specific rules) — https://multigrid.ai/learn/system-prompts-multilingual-product
13. Cross-Lingual Prompt Steerability: Towards Accurate and Robust LLM Behavior across Languages (arXiv 2512.02841) — https://arxiv.org/html/2512.02841
14. Understanding and Mitigating Language Confusion in LLMs (arXiv 2406.20052) — https://arxiv.org/html/2406.20052
15. PromptQuorum — Multilingual Prompting 2026: Get Consistent Results (tier framework; structure=EN, tone=target) — https://promptquorum.com/prompt-engineering/prompting-across-languages
16. Prompt Architects — Prompting AI in Languages Other Than English — https://prompt-architects.com/blog/104-non-english-prompting
17. Appian — Prompting in English for Multilingual AI Applications — https://docs.appian.com/suite/help/26.3/multiple-languages.html
18. claude3p — Multilingual Prompting: Getting Consistent Quality Across Languages (three corners; XML wrapping) — https://claude3p.com/articles/prompt-multilingual.html
19. Belgavi.AI Lab — Multilingual Prompting, in depth: pinning the output language, glossaries, per-language evaluation — http://www.aicassindra.com/blogs/prompt_engineering/prompt_multilingual.html
20. Native vs Non-Native Language Prompting: A Comparative Analysis (arXiv 2409.07054) — https://arxiv.org/pdf/2409.07054
21. Shi et al. — Language Models are Multilingual Chain-of-Thought Reasoners / MGSM (arXiv 2210.03057) — https://arxiv.org/abs/2210.03057
22. Lost in the Mix: Evaluating LLM Understanding of Code-Switched Text (arXiv 2506.14012) — https://arxiv.org/abs/2506.14012
23. Code-Mixer Ya Nahi: Novel Approaches to Measuring Multilingual LLM Capabilities (arXiv 2410.11079) — https://arxiv.org/abs/2410.11079
24. Long Chain-of-Thought Reasoning Across Languages (arXiv 2508.14828; ICLR 2026) — https://arxiv.org/abs/2508.14828
25. Translation-based vs Native Prompting across ten languages (Findings of ACL 2026) — https://aclanthology.org/2026.findings-acl.1864.pdf
26. Seeknet USA — 生成AIは英語と日本語で品質が変わる？日系企業のための使い分けガイド — https://www.seeknetusa.com/blog/web-marketing/english-japanese-ai-prompt
27. 0x9d28 — 日本語NLPタスクでも英語プロンプトが良いか？：読み推定を例に (Zenn) — https://zenn.dev/0x9d28/articles/42794976c41982
28. Classmethod DevelopersIO — 3つのLLMでブラインド多数決！Claude Sonnet 4.6 翻訳パイプラインを検証 (EN system prompt; EN evaluation prompts) — https://dev.classmethod.jp/articles/claude-sonnet-4-6-translation
29. ILU Japan — 連載企画 Web翻訳 VS 生成AI翻訳 vol.2 プロンプト検証編 — https://note.com/ilujapan/n/n25224087d475
30. Future Prompt — ビジネスメールのAI翻訳5本の比較（英・中・韓・ベトナム語） — https://future-prompt.com/columns/translation-ai-comparison.html
31. Thủ Thuật AI (MindVerse Lab) — Giáo trình Prompt Engineering Toàn diện: Hybrid Prompting (VN content + EN XML tags) — https://thuthuatai.net/giao-trinh-ky-thuat-prompt-engineering-toan-dien/
32. DEV — The Vietnamese Token Tax: Measuring and Cutting LLM Costs for Non-English Text (EN system prompt + VN output; 30–40% savings) — https://dev.to/eme_gug_0821b41b948be6516/the-vietnamese-token-tax-measuring-and-cutting-llm-costs-for-non-english-text-2k5m
33. Tinhte — "Xài ChatGPT tiếng Việt, mắc gì gõ prompt tiếng Anh" (VN community experiment) — https://tinhte.vn/thread/xai-chatgpt-tieng-viet-mac-gi-go-prompt-tieng-anh.4050883/
34. DIYAI.vn — System prompt viết thế nào: khung chung dùng được cho mọi hãng — https://diyai.vn/system-prompt-viet-the-nao
35. thangdam97 — LN-VN-Translator: Japanese-to-Vietnamese Light Novel Translation Engine (VN-centric prompt architecture; MEGA files; SYSTEM_OVERRIDE failure) — https://github.com/thangdam97/LN-VN-Translator
36. chqng14 — vietnovel-ai-translator (story-context description; JP harder than EN) — https://github.com/chqng14/vietnovel-ai-translator
37. duyducpm0120 — ebook-GPT-translator (Vietnamese Edition; novel_style_prompt.txt) — https://github.com/duyducpm0120/ebook-GPT-translator
38. BookTranslator — Cách Dịch Tiểu Thuyết Bằng AI (VN long-form guide: character sheets, style tests, context injection) — https://www.booktranslator.app/vi/blog/translate-novel-with-ai
39. EntangledText — How to Translate a Book With AI Without Losing Its Voice (glossary + voice note + chapter tail package) — https://www.entangledtext.com/guides/translate-a-book-with-ai-keep-voice
40. Gemini.vn — Prompt dịch thuật chính xác & mượt như dịch giả (VN prompt template) — https://gemini.vn/prompt-dich-thuat/
41. DocBabel — Dịch một cuốn sách với ChatGPT (VN guide; prompt components) — https://docbabel.com/vi/translate-book-chatgpt/
42. Do & Bloem — How Well Do Large Language Models Reason in Under-Resourced Languages? Evidence from Vietnamese (SIGUL 2026): instruction–response language alignment improves accuracy; cross-lingual collapse — https://aclanthology.org/2026.sigul-1.1.pdf
*End of report. Companion files: `llm-translation-tools-report.md`, `update-2026-12-newest-models.md` (+ `.vi.md`), `translation-techniques-openweight.md`, `address-and-names-cn-en-jp-to-vn.md`.*
