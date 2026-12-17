# LLM Translation Techniques for Open-Weight Models
## Research report: glossary injection, RAG / translation memory, context, decoding control — and the path to implement our own tooling

**What this is.** A technique-focused research report for teams building translation systems on **open-weight models** (Gemma 4, Qwen 3.5/4, TranslateGemma, Hy-MT3, Tower-class, etc.) served locally (vLLM / llama.cpp / Ollama). It replaces the model-comparison lens with the engineering lens: *how do you actually make an open model translate with your terminology, your context, and your quality bar?* It is **research only — no code is shipped** — but it is written so an engineering team can implement directly from it: every technique has its mechanics, its prompt templates, its measured effect where available, and its pitfalls.

**Companion files** (same directory): `llm-translation-tools-report.md` (main report), `update-2026-12-newest-models.md` / `.vi.md` (model baseline, Dec 2026). Model *scores* live there; this report is about *techniques*.

**Data date:** December 2026. All claims cited to §11.

---

## 0. Executive summary

1. **Terminology injection works, and its benefit is large — but only if the right entries reach the model.** In WMT25's terminology task the best sentence-level system rose from 63.6 to 71.0 chrF++ when given the correct glossary (random glossary: 68.1), and used the correct term 99.1% of the time. On whole documents, correct-term use fell to 70–80%.[2] RWS won WMT26 tracks by injecting *detected* term pairs and retrieved TM examples into open models (TranslateGemma-27B GGML-4bit, Qwen3.5-35B-A3B GGML-8bit) with **no fine-tuning** — and showed that dumping *irrelevant* terms degrades quality for every system tested.[1]
2. **The injection pipeline is: detect → retrieve → place → verify.** Glossary entries are only effective when a matcher finds them in the source segment (longest-match-first over inflected forms[1]) and a validator checks them in the output (lemma-aware matching finds 82–87% of actually-used terms, vs ~62% for exact matching[2]).
3. **Per-segment retrieval beats full-termbase dumps.** Matching each source string and injecting only the terms that appear keeps context clean and is what production systems do (Lokalise: ~80% of outputs publish-ready; Smartling and Intento use RAG for the same reason).[3][4][5] Watch two failure modes: inflected forms missed, and polysemous terms fired on idioms ("account" in "take into account").[2]
4. **For guaranteed terms, the strongest lever is not the prompt — it is term substitution / pinning.** WMT26 EN–RU: baseline term success 0.58 → retrieval+classifier 0.83 → +SFT/CPO 0.84; but plain **term substitution hit 0.905** and oracle retrieval 0.95.[7] Prompt injection lets the model fit the term naturally; forced substitution guarantees the term but can break morphology — use it only where a wrong term is a legal/safety problem, and prefer prompt+verify elsewhere.[2]
5. **RAG over translation memory is the cheapest quality upgrade.** Fuzzy TM matches as few-shot examples raised EN→AR spBLEU from 27.6 to 38.41 (random examples: 28.94); T-Ragx (QLoRA + in-task TM + glossary) reports ~45% gains on WMT23; a 2026 legal-domain study found small models + retrieval approximating frontier models without context.[2][25][27] Embedding retrieval is cheap: ~83 ms embed + ~15 ms FAISS search over 1M pairs in a production Igbo↔English system.[24]
6. **Context: document-level MT followed by segment-level refinement is the robust recipe; document-level refinement is not.** Segment-level refinement gains come mainly from fluency, style and terminology; a simple general refinement prompt beats elaborate error-specific schemes; and self-diagnosis is unreliable.[53] Multi-turn source-primed translation with KV-cache reuse is the cheapest way to give an open model document context.[18]
7. **Constrained decoding is for structure, not for free-text terms.** vLLM's `structured_outputs` (xgrammar/guidance backends) guarantees valid JSON/regex/grammar — use it for string tables and structured payloads; for terminology in free text, prompt injection + validation + (rarely) substitution is the practical path.[11][12]
8. **Open models can now grade translation too.** In WMT26's QE task, unsupervised LLM judges led all metrics, with compact open models "largely competitive"; a single-pass open-model judge (≤30B) scores 0.82–0.83 SPA, beating COMET-22 (0.73) and MetricX-25-QE (0.71); Gemma-4-31B is the only judge that reliably prefers idiomatic renderings of idioms.[35][36][37]

---

## 1. Scope, baseline, and the six subsystems

**Scope.** Open-weight models only: the technique layer is designed for self-hosted stacks (vLLM, llama.cpp, Ollama, SGLang) where you control the prompt, the retrieval index, and the decoder. Closed APIs can use the same techniques, but everything here assumes you *can* set sampling parameters, run guided decoding, add prefix caching, and fine-tune.

**Model baseline (Dec 2026, see companion update for scores).** Gemma 4 (Apache 2.0; 12B/26B-A4B/31B; 128–256K context; strong translator, quantization-robust) and Qwen4-35B-A3B (Apache 2.0; 1M context) are the generalist open workhorses; TranslateGemma (translation-specialized Gemma fine-tune) and Hy-MT3 (Tencent, Apache 2.0, 102 languages) are the specialist options; smaller specialists (Hy-MT2 7B, PLaMo 3, Index-Translate) fit small GPUs. Techniques below apply to all; where a technique is model-specific it is flagged.

**The six subsystems of a translation system** (this is also the report structure):

1. **Terminology** — glossary storage, matching, injection, verification (§3)
2. **Context** — how much source/translation history goes into each request (§4)
3. **Retrieval (RAG/TM)** — translation memory, example selection, grounding (§5)
4. **Prompt & output engineering** — templates, placeholders, structured output, sampling (§6)
5. **Quality loop** — metrics, open-model judges, refinement, routing (§7)
6. **Serving** — engines, caching, batching, sizing (§8)

Then §9 turns all of it into an implementation plan (architecture, schemas, pseudo-code, roadmap).

---

## 2. End-to-end pipeline

```
 source docs ──▶ ingest & segment ──▶ term matcher (glossary) ──▶ TM retriever (embeddings)
                       │                       │                          │
                       ▼                       ▼                          ▼
              context window ─────────▶ prompt assembler ─────────▶ open model (vLLM / llama.cpp)
              (prev segments,                 │        ▲                    │
               source-primed)                 │        │ glossary + examples │
                                              ▼        │ + style rules       ▼
                                    prefix cache ◀────┘              validators: placeholders,
                                    (immutable system+glossary)      JSON, lemma-aware term check
                                                                              │
                          corrections store ◀── human review ◀── QA scorer (xCOMET / open judge)
                                  │                                        │
                                  └── nightly re-ingest into TM/glossary ──┘        retry / fix ──▶
```

The design principle that recurs in every source: **detect → retrieve the minimum relevant context → place it in the prompt → verify the output** — and never dump the whole termbase or TM into every request.[1][2][3][5]

---

## 3. Terminology & glossary techniques (the core)

### 3.1 How glossary information actually reaches the model

An LLM does not "learn" your glossary; an entry affects output **only if a retrieval step places it in the prompt for that segment**.[2] Two problems dominate, both caused by naive source-term matching:

- **Missed inflections**: entry "account" is not found in "accounts" → approved term never injected. Fix: index *inflected forms* per entry. RWS expands each dictionary term into its inflected surface forms at load time and matches over tokens with **greedy longest-match-first** n-grams (multi-word terms take precedence; overlaps resolved by priority score).[1] Lokalise does stemming across 14+ languages ("payment method" matches "payment modes").[3]
- **False fires on polysemy**: "account" fires inside "take into account" → wrong term forced. Fix: model-usable entries carry `applies_when` / `does_not_apply` conditions (see 3.2), and the matcher supports exclusion patterns.[2]

### 3.2 Model-usable glossary entry design

Human glossaries ("account → Konto — use correct term") are too thin for a model. XTM's recommended model-usable entry adds accepted forms, forbidden forms, and applicability conditions:[2]

```
source: account (en)
target: Konto (de-DE)
pos: noun, neuter
accepted_forms: Konto, Kontos, Konten
forbidden: Account, Benutzerkonto, Nutzerkonto
scope: billing and subscription UI
applies_when: refers to the customer's billing profile
does_not_apply: "account for", "on account of"
```

Lokalise's machine-actionable field set adds governance flags that work as hard constraints in their orchestration layer: **non-translatable** (brand names, IDs, acronyms that pass through unchanged), **forbidden** (deprecated names, legally restricted phrases, competitor trademarks), **case-sensitive matching**, **tags** (product line / risk level), **stemming**.[3] Our schema should carry all of the above (§9.2). The accepted-forms field doubles as the *verification* dictionary: without it, validators flag correct output as a miss.[2]

### 3.3 Building the glossary (auto-extraction)

Current best practice is hybrid: **statistical recall + LLM precision + human sign-off**.[47][59]

- **Extraction**: LLMs are competent term extractors — systematic evaluation (ACTER corpus, 4 domains, 3 languages) reports F1 .36–.72, near the human inter-annotator ceiling of 0.59, with models emitting labels, confidence scores and terminology remarks; reasoning variants add only modest gains.[49] A common pipeline: LLM multi-agent extraction from parallel texts with quality-control filters, normalization (plural/tense unification), dedup, and a confidence-weighted score (e.g. confidence 0.4 / quality 0.6), exporting TBX/CSV for Trados/memoQ.[46][47]
- **Verification via back-translation**: LLM-BT validates term candidates with round-trips (EN→intermediate→EN; serial and parallel routes), reporting >90% exact/semantic match and a "Retrieve–Generate–Verify–Optimize" workflow.[50]
- **Synthetic context**: UniVie's WMT26 system prompts an LLM to generate *contextual sentences* for each term from the termbase, then uses those sentences as queries to retrieve and filter relevant parallel segments from large corpora — which both builds the glossary and produces domain fine-tuning data.[6]
- **Caveat**: an evaluation of ChatGPT-5.2 / Gemini 3 Pro / Claude Sonnet 4.5 extracting terms from a technical standard found inconsistent performance; the authors still recommend hybrid workflows with expert validation.[59] Expect to review; use confidence tiers to cut review load.[47]

### 3.4 Injection mechanics — the five methods

#### (a) Inline term pairs in the prompt (default method)

The workhorse. RWS's WMT26 prompt (used with open models, no fine-tuning):[1]

```
You are a professional {source_lang} to {target_lang} translator.
Your goal is to accurately convey the meaning and nuances of the
original {source_lang} text while adhering to {target_lang} grammar,
vocabulary, and cultural sensitivities. Produce only the {target_lang}
translation, without any additional explanations or commentary.
Please translate the following {source_lang} text into {target_lang}
where '{source_term_1}' translates into '{target_term_1}',
'{source_term_2}' translates into '{target_term_2}', ...,
'{source_term_n}' translates into '{target_term_n}':

{source_segment}
```

Key mechanics: inject **only the terms detected in this segment** (per-segment subsetting); format as `'X' translates into 'Y'` lines; keep the "output translation only" instruction; place the segment last. Hy-MT3's authors ship the same pattern as a named template (`TERMS`: "Reference the following translations:\n{terms}\n\nTranslate the following text into {lang}...").[1][28][29]

Evidence for subsetting: RWS ran proper/random/no-glossary modes — *random* (large amounts of irrelevant terms) **degraded translation quality for all systems**; proper detection improved both quality and term accuracy.[1] A parallel LREC 2026 study integrates a concept-oriented Italian–Spanish terminological resource into a controlled LLM translation framework — terminological resources as first-class inputs, same direction.[45] Lokalise states the reason: a model handed 400 entries for a string containing two terms "is more likely to produce noise".[3]

#### (b) Term pinning, placeholders, and pre-substitution (hard constraint)

Three escalating variants:

1. **Instructed pinning** — "Translate `[brand_name]` as `BrandName` verbatim"; one production write-up reports term-fidelity rising from 88% to 99% with explicit pin instructions vs inline lookup.[31]
2. **Placeholder masking** — replace protected terms/placeholders with sentinels before translation, restore after (MULTITAN used placeholders for lexically-constrained decoding of an NMT baseline; game-localization pipelines diff placeholder sets and retry on mismatch).[8][30]
3. **Post-hoc substitution** — translate freely, then swap in the glossary term wherever the model used something else. On term accuracy alone this is the strongest simple method: 100% (JA→EN) and 98.28% (EN→RU) vs 27.62%/68.95% with no glossary. **But** human evaluation in EN→RU preferred the no-glossary version because swapped-in dictionary forms broke case endings and agreement.[2] WMT26 EN–RU measured the same hierarchy: term substitution 0.905–0.920 vs retrieval+classifier+SFT/CPO 0.840–0.845 (oracle retrieval 0.950–0.975).[7]

Rule of thumb from the evidence: **prompt-inject by default; substitute only for terms where a wrong word causes legal/safety problems; never substitute without morphology-aware forms** (accepted_forms with inflections).[2][7]

#### (c) Constrained / guided decoding (structure guarantee)

Use when output must parse — JSON string tables, subtitle files, config files. vLLM's `structured_outputs` supports `choice`, `regex`, `json`, `grammar`, `structural_tag`, backed by xgrammar (default) / guidance / llguidance; the older `guided_json`/`guided_regex`/`guided_choice`/`guided_grammar` request fields were deprecated and removed in vLLM v0.12.0.[12] Offline pattern:[12]

```python
from vllm import LLM, SamplingParams
from vllm.sampling_params import GuidedDecodingParams
llm = LLM(model="<open-model>")
sp = SamplingParams(guided_decoding=GuidedDecodingParams(json=my_schema))
out = llm.generate(prompts, sp)
```

llguidance powers the same feature in llama.cpp, SGLang, mistral.rs and onnxruntime-genai, so the technique is portable across self-hosted stacks.[13] What it **cannot** do cheaply is force free-text terminology: token-level grammars over open text are impractical for whole sentences (classic NMT systems solved this with FSM/multi-stack decoding over target-side constraints[15]); the practical LLM analogue is **translate-then-refine** — detect a violated term, re-decode with the violating word *negatively constrained*, or ask the LLM to refine with constraints restated; the WMT23 study showed the refinement step sharply raises term recall at roughly constant COMET.[14]

#### (d) Retrieval over the glossary itself (RAG for terms)

For large termbases, or when surface matching misses (paraphrases, morphology), retrieve glossary entries by embedding similarity between the source segment and entry examples — the same mechanics as TM retrieval (§5). Intento describes exactly this: "if glossary terms are found in the input, take only the relevant part of the glossary (to avoid distracting the LLM) and add it to the prompt".[5] Practical stack: lexical matcher first (fast, precise), embedding fallback for misses; both feed the same `{terms}` block.

#### (e) Fine-tuning for terminology (last resort, per-domain)

When a domain's terminology is large and stable, fine-tune — but keep the glossary in the training prompt **exactly as at inference**, so the model learns to *use* injected terms rather than memorizing them:[7][8]

- **Recipes that worked**: QLoRA on Gemma-3-4B / Tiny-Aya-Global with a mix of 0-shot and semantically retrieved 5-shot instances (en→pl medical: BLEU 53.1 / chrF 72.7 / COMET 0.9106 vs 34.8/61.2/0.8853 base, 5-shot); LoRA r=64 α=128 + 2 epochs SFT + 1 epoch CPO on Hy-MT/Qwen3-4B (term success 0.83→0.84–0.845); MULTITAN LoRA r=16 α=32 dropout 0.1 with glossary-in-prompt; oil&gas EN–NO LoRA: +24.62 BLEU over base, 0.9298 COMET, <0.4% of parameters updated.[6][7][8][9]
- **Warnings**: DPO collapsed in the EN–RU study (ALMA-R-style reward-margin collapse) — CPO with an NLL anchor stabilized it; fine-tuning can **over-weight** a term's wrong sense ("breakout" → an acne remedy); SemiAdapt's answer to multi-domain is one shared base + dynamically routed LoRA adapters (1.39% of parameters).[7][10]
- **Data-centric pipeline**: BTG mines term alignments from domain documents, synthesizes terminology-rich parallel corpora, filters with heuristics + XCOMET, then does SFT + RL — reporting gains in term accuracy and instruction following, deployed in production.[48]

### 3.5 Comparison & decision guide

| Method | Effort | Term accuracy effect | Quality risk | When to use |
|---|---|---|---|---|
| Per-segment prompt injection (a) | Low | Large (63.6→71.0 chrF++; 99.1% terms on sentences)[2] | Low; random/irrelevant terms degrade[1] | **Default for everything** |
| Pinning / placeholders (b) | Low–Med | Very high (88→99% pin; 0.905 substitution)[31][7] | Morphology breakage if forced blindly[2] | Legal/safety terms; placeholders/tags; structured strings |
| Constrained decoding (c) | Med | N/A for terms; guarantees structure | Format-only | JSON/string tables; payloads that must parse[12] |
| Glossary RAG (d) | Med | Recovers missed matches | Low if thresholds tuned | Large termbases; morphological/paraphrase misses[5] |
| Fine-tuning (e) | High | High for stable domains | Over-weighting; DPO collapse; ICL degradation[6][7] | Mature domains with data; after (a)+(d) plateau |

### 3.6 Verification (the step teams skip)

Run a term check on every output. Use **lemma-aware matching** against accepted forms: exact-form matching found only 61.9%/62.7% of terms that were actually used, lemma matching found 82.2%/86.6%.[2] Failed segments go back to the model with the rule restated, or to a human. Lokalise ties the matched terms through to LQA so checks evaluate against the same constraints the model saw.[3] XTM's process: add matching entries → translate → lemma-aware verification → re-queue or force-replace.[2]

### 3.7 Vietnamese notes (terminology + register)

- **Register is part of terminology for Vietnamese.** Pronoun/kin-term choice (quý khách / quý vị / anh–chị / bạn / khách hàng) signals formality; wrong choices read as amateur immediately, and models slip into wrong pronouns (e.g., "mày/tao" in friendly contexts).[43][44] Encode register as style rules, not just glossary: e.g. "address the reader as 'bạn' (SaaS) / 'quý khách' (finance, real estate)".
- **Pragmatic appropriateness is relationship-dependent**: WMT26 evaluated EN→VI with *dyadic profiles* precisely because address forms depend on age, status, closeness; output can be grammatical yet pragmatically wrong. If you translate dialogs, pass a relationship hint in the prompt ("speaker is a younger colleague addressing an older manager").[41]
- **Microsoft's VI style guide rules** are directly injectable: don't use gendered pronouns (ông/bà/cô/anh/chị) in generic references — rewrite with 'bạn', a role noun (khách hàng, người dùng), or 'người đó'; be careful with họ vs chúng nó.[42]
- **Build a banned-phrase list + validators** (translationese calques, literal CTAs like "Tìm hiểu thêm" vs word-for-word calques, locale formats for VND/dates/phones) — this is the single highest-leverage fix reported for VI quality.[43]

---

## 4. Context techniques

### 4.1 How much context, and how to carry it

A 2026 survey of context-aware MT with LLMs maps the design space (zero-shot, in-context, context-aware prompting) that this section condenses into practice.[17]

- **Previous segments (cheap, effective)**: context-aware prompting with up to the **previous 3 segments** (CAPT) during both training and inference improves document-level quality; DocBlocks showed multi-paradigm training (doc→doc + chunk-level with/without context) beats prompting-only and agent-based methods at inference.[16]
- **Sliding window**: track dependencies across segments with a bounded window; window size matters; multilingual fine-tuning > bilingual in the SheffieldGATE WMT24 study.[22]
- **Source-primed multi-turn**: give the model the **whole source document first**, then translate segment by segment in a multi-turn conversation, reusing the KV cache of previous turns. Beats both single-turn whole-document translation and isolated segments, with minimal compute overhead.[18]
- **Fixed-range chunking**: doc→doc LLM translation is prone to n-gram repetition and progressive degradation; chunking into a fixed length range (dynamic programming) and training/inference with the same chunk distribution substantially improves 7B models and out-of-distribution documents.[19]
- **Agentic memory (advanced)**: Loong maintains a 3E memory — Essence (segment summaries), Exemplars (past sentence pairs), Entities (bilingual names + attributes) — retrieves top-K candidates and *learns* a context-selection policy (RL), +13 points average across metrics; AdaDPI goes further, compiling retrieved constraints into a lightweight online adapter when an uncertainty monitor detects discourse discontinuities (+5 consistency).[20][21]
- **Reality check**: a 2026 study of test-time scaling found much of what looks like "self-reflection" benefit in multi-turn translation is simply the model having the **target-side context in its input history** — useful to know when designing loops (put previous translations in the context; don't expect magic from critique prompts alone).[23]

### 4.2 Practical defaults for open models

- Short strings/UI: previous 2–3 segments of context; skip for standalone strings.
- Documents: source-primed multi-turn (KV-cache reuse) or fixed-range chunking; re-anchor glossary/TM per chunk.
- Consistency (names, pronouns, entities): maintain a running **entity table** (source↔target names as they appear) and inject it like glossary entries as the document progresses — the Loong "Entities" idea in cheap form.[20]

---

## 5. RAG & translation memory

### 5.1 TM pipeline

Collect (previous translations, public corpora) → clean/filter → index → retrieve → inject. Quality gating matters: multilingual QE studies use bicleaner-ai and LaBSE embedding similarity to flag noisy pairs; an Igbo production system keeps a curated 1M-pair index rather than everything.[39][24]

### 5.2 Retrieval design

| Choice | Options | Notes / evidence |
|---|---|---|
| Lexical | TF-IDF cosine (SQLite+FastAPI reference impl[26]); n-gram fuzzy matching | Zero-dependency baseline; good for exact/near TM hits |
| Dense | sentence-transformers `paraphrase-multilingual-MiniLM-L12-v2` (used by RWS[1]); `nomic-embed-text` (768-dim, igbo-rag[24]); BGE-M3, LaBSE | Encode TM source side **offline**, store vectors; at inference embed the segment and take cosine top-k[1] |
| Index | FAISS `IndexFlatIP` (1M pairs: ~15 ms search[24]); Qdrant/pgvector for filtering by domain/language | Filter by domain before/after search |
| Thresholds | igbo-rag quality tiers: similarity >0.92 = HIGH, >0.90 = MEDIUM, else LOW, with quality-aware routing (grounded prompt vs fallback)[24] | Also useful as a retrieval-confidence label returned to the caller |
| Query shaping | Self-reflection can pick *error-prone* segments and use them as retrieval queries (SR-ICES)[54] | Advanced; start with plain segment similarity |

### 5.3 Injection format and how many examples

- RWS Track 2 injects the k most similar source sentences as "'source' translates into 'target'" pairs — same template family as terminology injection.[1]
- Example counts: 2 fuzzy matches were far better than 2 random pairs (38.41 vs 28.94 spBLEU EN→AR); more kept helping with diminishing returns; glossary gains shrink when fuzzy matches are already present — **budget your prompt: examples and terms compete**.[2]
- WMT25: XGLM-7.5B with the 12 most similar retrieved examples ranked 4th in the terminology task — retrieval quality substitutes for model size.[1]
- A 2026 EN–UK legal/military study concluded smaller models augmented with retrieval can approximate or surpass frontier models *without context* — the economics of RAG-MT are the point.[27]

### 5.4 Grounding, fallback, and the correction loop

Production pattern from igbo-rag (Qwen2.5:7B via Ollama; zero API cost):[24]

1. Correction lookup (instant, from a corrections dict) → 2. embed (~83 ms) → 3. FAISS search (~15 ms) → 4. quality assessment → 5. **quality-aware prompt routing** (grounded vs fallback prompt) → 6. generate (temperature 0.1) → 7. return `{translation, retrieval_quality, citations, latency_ms}`.
User corrections are saved (MongoDB), served instantly on repeat, and **re-ingested into FAISS nightly** — a translation memory that learns from review. Routing is kept *out* of the LLM (deterministic code) to avoid model-inference overhead and hallucinated routing.[24]

### 5.5 What to expect

- T-Ragx (open framework; Mistral-7B QLoRA + in-task TM + glossary + preceding-text context; GGUF/Ollama/llama.cpp backends): ~45% increase in aggregated WMT23 scores, surpasses the dedicated TowerInstruct-7B on 3/4 directions.[25]
- The pattern generalizes: dictionary+retrieval-augmented fine-tuning (Dragft) and the WMT26 RWS results both show retrieval of terms *and* examples improving domain translation.[1]

---

## 6. Prompt & output engineering

### 6.1 Templates that ship in open-model projects

- **Hy-MT3 (Tencent) ships three official templates** (no system prompt; all in the user message):[28][29]
  - `DEFAULT`: "Translate the following text into {lang}. Note that you should only output the translated result without any additional explanation:\n\n{src}"
  - `TERMS`: "Reference the following translations:\n{terms}\n\nTranslate the following text into {lang}. Note that you must ONLY output the translated result..."
  - `STRUCTURED` (for JSON string tables): "Translate the user-facing text within the following JSON data into {lang}... preserve the original JSON structure, nesting, hierarchy and indentation exactly... translate ONLY the visible, user-facing text content/values... NEVER translate or alter code tags, keys, properties, object names, or variable placeholders."
- **TranslateGemma** encodes language metadata with delimiters: `<< >>{src_lang}<< >>{tgt_lang}<< >>{text}` (ISO 639-1 codes; vLLM recipe suggests `--max-num-batched-tokens 8192`, `--max-num-seqs 256`).[34]
- **General-purpose open models**: system prompt fixes target language, register and glossary; source goes in the user turn.[31] Clear-cut style rules as instructions; tone/rhythm as 2–3 concrete examples; a short style summary (Lokalise condenses style guides into a short AI summary) beats a long brand document.[2][3] TMS platforms ship prompt tooling to automate these injections: Smartling references style guides, terminology and string context into prompts via RAG, and Smartcat gates custom prompts to LLM engines.[4][56]

### 6.2 Placeholders & tags (where production breaks)

- A working placeholder regex from the Hy-MT3 example covers the common families:[29]
  `\{[a-z_]+\}|\$\{[a-z_]+\}|%[ds]|\[[A-Za-z_:]+\]|</?[a-z]+(?:=[^>]*)?>`
- Measured: 214 of 216 strings kept every placeholder across languages; the two slips were in newly added languages (Icelandic lost a `>` from a tag; Basque turned `{item_name}` into `{Eitema_name}`). **JSON stayed valid — the output was well-formed and simply wrong.**[30]
- Therefore: pull placeholders from source and translation, **diff the sets, and retry any string that differs** — the check belongs in the pipeline, not the test suite.[30]
- If an engine ignores `translate="no"` semantics (e.g., Amazon Translate inconsistencies), replace protected spans with XML-style custom tags before translation to survive segmentation.[57]
- Crowdin's linguist advice: name your placeholders in the rules **with examples** (`{name}`, `%s`) and instruct "keep them unchanged".[55]

### 6.3 Structured output

Use guided decoding (§3.4c) for anything that must parse (game string tables, subtitle JSON, config). The STRUCTURED template above + `json` guided decoding is the belt-and-braces combo; note that guided decoding guarantees *syntax*, and the placeholder/term validators still enforce *content*.[12][29]

### 6.4 Sampling & determinism

- Hy-MT3 authors' sampling: temperature 0.7, top_p 1.0 for the 30B; top_p 0.6, top_k 20, repetition penalty 1.05 for 1.8B/7B — one shared config leaves some sizes off the authors' values.[28]
- For production consistency prefer low temperature (igbo-rag runs 0.1[24]; translation benchmarks commonly use temperature 0) and validate; keep per-model sampling in config, not code.
- Quantization is kind to the current generation (e.g., Gemma 4 mixed INT4/INT8 lost ~0.06 COMET in the FLORES+ harness; see companion update) — GGML 4-bit TranslateGemma was competitive enough to lead a WMT26 track.[1]

---

## 7. Quality loop

### 7.1 Metrics stack (open, self-hostable)

- **Reference-based**: COMET-22, xCOMET (sentence score + MQM-style error spans with minor/major/critical severities), MetricX-24. xCOMET-XXL is reported as most robust to hallucinations and critical errors; MetricX-XXL closest to the human-agreement ceiling in a 2026 audit; combining metrics adds a small reliable margin.[35][40]
- **Reference-free (QE)**: CometKiwi, MetricX-QE — for production gating when no reference exists.[35][40]
- **Candidate selection**: COMET's `MBR` command can rank candidate translations by metric score — use it to pick among retries/samples.[38]
- **Thresholds are yours to calibrate**: no single metric reaches the human ceiling; the AQI audit excluded LLM judges from their composite for cost, non-determinism and version-drift reasons — a fair argument for keeping your *routing* on a deterministic metric and your *diagnosis* on an LLM judge.[40]

### 7.2 LLM-as-judge with open models

- WMT26's evaluation task: **unsupervised LLM-as-judge systems led all three primary tasks**; open-weight Gemma 4 evaluators were "largely competitive with the strongest proprietary evaluators". Protocol to copy: **GEMBA-ESA** — stage 1 enumerate error spans with severities; stage 2 produce a 0–100 score conditioned on stage 1.[35]
- CompactQE (single-pass, open models <30B): one inference produces score + MQM error annotations + suggested corrections + a full post-edit; system-level SPA 0.82–0.83 for Gemma-3-27B/Qwen3-30B-A3B vs 0.87 proprietary Gemini-2.5-Pro, 0.84 GEMBA-MQM V2 — and well above COMET-22 (0.73) and MetricX-25-QE (0.71). JSON in/out structured prompting.[36]
- **Judge choice matters**: in an idiom-QE study only MetricX-24-Hybrid and **Gemma-4-31B** consistently rated idiomatic translations above literal ones, and only Gemma-4-31B ranked intermediate degrees — a literality bias otherwise rewards bad literal renderings.[37] In a 2026 domain study, Gemma-3-27B judge correlated r=0.72 vs 0.81–0.82 for frontier models — usable but weaker; ensemble or use a larger open model when the stakes justify it.[39]
- Determinism: aggregate multiple runs for stability (GEMBA-MQM V2 uses 10 runs) if you can afford it; otherwise restrict judge output to error spans and map severities to scores mechanically.[36][40]

### 7.3 Refinement loops (what actually helps)

- **TEaR** (Translate-Estimate-Refine): self-feedback with MQM typology; +0.38 COMET-K / +0.42 XCOMET on XX→En; refinement is *selective* (only flagged segments) and iterative refinement keeps reducing errors; outperformed both internal refine-only and XCOMET-as-feedback baselines. Code public.[51]
- **Document recipe** (ACL 2026): document-level MT **followed by segment-level refinement** is the strong, stable pipeline; document-level refinement edits less and gains less. A simple general refinement prompt beats error-specific and evaluate-then-refine schemes. Gains concentrate in **fluency, style, terminology**; adequacy improves little; refinement pulls output toward the refiner model's distribution — so refine with the *same or a stronger* model, and stop when the metric stops moving.[53]
- **Low-resource variant**: structured self-reflection (error identification → high-level fixes → critical content) gave large, statistically significant COMET gains (median +0.175, effect size 0.96) with masking (RAKE) to prevent the critique being copied into the output.[52]

### 7.4 Routing policy

Suggested production loop (numbers are starting points to calibrate):[24][35][40][53]

```
score ≥ accept_threshold      → publish
review ≤ score < accept       → refine once (segment-level, simple prompt) → re-score
score < review_threshold      → human review queue
term check failed             → restate constraint → retranslate that segment (max 2 retries)
placeholder mismatch          → auto-retry (deterministic)
```

---

## 8. Serving & performance (open-weight specifics)

### 8.1 Engines and formats

- **vLLM** is the default for GPU serving (OpenAI-compatible server; offline `LLM` class; `vllm run-batch -i requests.jsonl -o results.jsonl` for file jobs; structured outputs; prefix caching).[32][33]
- **llama.cpp / Ollama** for CPU/edge/GGUF (T-Ragx ships GGUF; Hy-MT3 GGUF not needed but GGML 4-bit TranslateGemma ran a WMT26 track).[1][25]
- FP8/INT4 quantized builds are standard for self-hosting (Hy-MT3-30B-A3B FP8 ≈ 31 GB weights; runs full speed on 48 GB, needs `--cpu-offload-gb` on 32 GB, 7B-FP8 fits under 16 GB).[28][30]

### 8.2 Prefix caching: the single biggest latency trick for glossary systems

- Glossary + system prompt = an **immutable prefix per domain/language**; with vLLM `--enable-prefix-caching` the prefix is computed once and later requests pay ~5 ms instead of ~200 ms for it. 50–200 term pairs cost ~1–3k tokens of prefix.[31]
- Group/sort requests so those sharing a prefix run contiguously; hit rates of 80–90% are realistic for repetitive workloads, and near-zero for unique prompts — measure before assuming.[32]
- Pitfall: editing one glossary term invalidates the cache — **batch glossary updates and reload off-peak**.[31]

### 8.3 Batching and throughput knobs

| Knob | Guidance |
|---|---|
| `gpu_memory_utilization` | 0.95 on dedicated hardware |
| `max_num_batched_tokens` | 8192–16384 for throughput; diminishing past ~32k |
| `max_num_seqs` | 256–512 to start; sweep |
| chunked prefill | on; balances compute-bound prefill vs memory-bound decode |
| prefix caching | on; sort requests for reuse |[32]

Measured points of reference: Hy-MT3-30B-A3B FP8 on A6000 — 116–117 tok/s single request, 12 strings/s batched (96 strings in 8 s, 16 in flight), first token 0.13–0.26 s; 7B-FP8 under a 16 GB cap: 78 tok/s, 25 strings/s.[28][30] Qwen3-8B on an L4: output plateaus at ~32 concurrent users (273.9 tok/s at 32 vs 13.5 at 1) — sweep concurrency on your own hardware; watch `kv_cache_usage_perc` and preemption counters.[33][32]

### 8.4 Sizing

KV-cache math example (Hy-MT3 30B, 8k context): util 0.92 on a 48 GB card left 14.45 GiB = 153,600 tokens = 18.75 concurrent full-length requests. The card must be sized for **KV cache, not just weights** (30B MoE still needs all 30B resident). On smaller cards, prefer smaller specialists (7B class) over offloading big ones (7.2 tok/s with CPU offload — 16× slower).[30]

---

## 9. The implementation path (research → buildable design)

> Reminder: this section is *design*, not delivered code. It is the blueprint our engineering effort should follow.

### 9.1 Reference architecture

Components (each independently testable):

1. **Ingestor/segmenter** — format-aware splitting (paragraphs for prose, key-value for UI strings, JSON for tables); preserves placeholders.
2. **Term matcher** — loads glossary; inflected-form index; greedy longest-match-first; exclusion rules; emits `(span, entry)` pairs per segment.
3. **TM retriever** — FAISS/pgvector over embedded TM source side; domain filter; top-k with thresholds; returns pairs + similarity.
4. **Prompt assembler** — builds system (register + style rules) and user message (terms, examples, context, segment); enforces token budget; stable ordering for prefix-cache hits.
5. **Inference layer** — vLLM (server or offline batch); per-language/domain model routing; sampling config per model; guided decoding for structured payloads.
6. **Validators** — placeholder set-diff; JSON validity; lemma-aware term check; banned-phrase list (VI); length/format rules.
7. **QA scorer** — xCOMET/CometKiwi + optional open-model judge (GEMBA-ESA style); scores logged per segment.
8. **Router** — accept / refine / retry / human-review (thresholds from §7.4).
9. **Feedback store** — corrections DB; nightly re-ingestion into TM index and glossary candidates.

### 9.2 Data schemas (proposed v1)

**Glossary entry (`glossary.jsonl`)**
```json
{"term_id": "gl-0001", "source": {"text": "account", "lang": "en", "pos": "noun"},
 "target": {"text": "Konto", "lang": "de-DE"},
 "accepted_forms": ["Konto", "Kontos", "Konten"],
 "forbidden_forms": ["Account", "Benutzerkonto"],
 "match": {"case_sensitive": false, "inflect": true, "exclude": ["account for", "on account of"]},
 "scope": "billing UI", "applies_when": "customer billing profile",
 "flags": {"non_translatable": false, "force_substitute": false},
 "priority": 10, "domain": "product-ui"}
```

**TM record (`tm.jsonl`)**
```json
{"id": "tm-88121", "source_lang": "en", "target_lang": "vi",
 "source": "Bring the Ember Shard to Captain Ilsa before nightfall.",
 "target": "Hãy mang Mảnh Tro Tàn đến chỗ Thuyền trưởng Ilsa trước khi trời tối.",
 "domain": "game", "quality": 0.94, "origin": "human", "updated": "2026-11-02"}
```

**Run config (`config.yaml`)**
```yaml
model: gemma-4-26b-a4b-it            # served by vLLM
server: http://localhost:8000/v1
glossary: {mode: matched_subset, max_terms_per_segment: 30, inflect: true}
tm: {index: data/tm.faiss, embed_model: paraphrase-multilingual-MiniLM-L12-v2,
     top_k: 3, min_similarity: 0.55}
context: {mode: prev_segments, window: 3}
validate: {placeholders: true, json: auto, term_check: lemma_aware}
qa: {metric: xcomet, accept: 0.85, review: 0.65}
sampling: {temperature: 0.1, top_p: 0.9}
```

### 9.3 Core algorithms (pseudo-code)

**Term matching (longest-match-first with exclusions):**
```python
def match_terms(segment, glossary_index):
    tokens = tokenize(segment)
    matches, used = [], set()
    for i in range(len(tokens)):
        for j in range(min(i + MAX_TERM_LEN, len(tokens)), i, -1):
            entry = glossary_index.lookup(tokens[i:j])          # inflected-form index
            if entry and not overlaps(used, i, j) and not excluded(tokens, i, j, entry):
                matches.append((i, j, entry)); used |= set(range(i, j)); break
    return resolve_by_priority(matches)   # multi-word wins; priority breaks ties
```

**Prompt assembly (budget-aware, cache-friendly):**
```python
def build_messages(seg, ctx, terms, examples, style_rules):
    system = SYSTEM_TMPL.format(target_lang=LANG, register=REGISTER, style=style_rules)
    glossary_block = "\n".join(f"'{t.source}' translates into '{t.target}'" for t in terms)
    examples_block = "\n".join(f"{e.source}\n→ {e.target}" for e in examples)
    user = USER_TMPL.format(context=ctx, terms=glossary_block, examples=examples_block, segment=seg)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
```

**Validation + routing:**
```python
def validate(src, out, terms, expect_json=False):
    problems = []
    if placeholder_set(src) != placeholder_set(out): problems.append("placeholder_mismatch")
    if expect_json and not is_valid_json(out):          problems.append("json_invalid")
    for t in terms:
        if not used_any_form(out, t.accepted_forms):    problems.append(f"term_missing:{t.term_id}")
    return problems

route = "publish" if score >= ACCEPT else "refine" if score >= REVIEW else "human"
if "placeholder_mismatch" in problems: route = "retry"      # deterministic
if any(p.startswith("term_missing") for p in problems): route = "retry_with_terms"
```

### 9.4 Roadmap (each phase independently valuable)

| Phase | Deliverable | Effort | Success metric |
|---|---|---|---|
| 0 — Eval harness | 200-segment domain test set + FLORES+ subset; COMET-22/xCOMET scoring; serving smoke test on vLLM | ~1 week | Baseline scores for 2 candidate models |
| 1 — Prompt + glossary | Entry schema v1; matcher; per-segment injection; placeholder/term validators + retry | 1–2 weeks | Term accuracy ≥95% (lemma-aware); quality ≥ baseline +5 COMET pts |
| 2 — RAG/TM + caching | TM index; retrieval; context window; prefix caching; token-budget control | 2–3 weeks | Fuzzy-match coverage; ≥80% prefix-cache hit rate; quality uplift on repetitive content |
| 3 — QA loop | xCOMET + open judge; routing thresholds; corrections store + nightly re-ingest | 2–3 weeks | ≥70% auto-publish rate; review load measured and falling |
| 4 — Fine-tune / structured | QLoRA on accumulated (src, draft, critique, revision) tuples; guided decoding for tables | 3–6 weeks | Domain term accuracy ≥98% documents; structured outputs 100% parse |

Phase 4 data comes free from phases 1–3: TEaR-style `(source, draft, critique, revision)` tuples and user corrections are exactly the fine-tuning set the literature uses.[51][24]

### 9.5 Pitfalls checklist (from the research)

1. Dumping the whole termbase → quality degradation; always subset per segment.[1][3]
2. Exact-form term matching → misses inflections; use inflected forms + lemma-aware verification.[1][2]
3. Post-hoc substitution without morphology → broken agreement; restrict to legal/safety terms.[2][7]
4. Forgetting the *retrieval* step — an entry not retrieved is never seen.[2]
5. Placeholder slips in "newly added languages"; JSON can be valid yet wrong → always set-diff + retry.[30]
6. Reasoning/thinking leakage into output (watch for ~16× length blowups); instruct output-only, validate length.[35]
7. DPO collapse when preference-tuning with human references; use CPO with an NLL anchor, or skip preference tuning.[7]
8. Fine-tuning over-weights one sense of a polysemous term — keep the glossary in training prompts exactly as at inference.[7][8]
9. Prefix-cache invalidation on every glossary edit — batch updates off-peak.[31]
10. Judging with small models on figurative language → literality bias; prefer Gemma-4-31B-class judges or MetricX-24-Hybrid.[37]
11. Document-level refinement instead of segment-level — fewer edits, smaller gains; and refine with the same/stronger model to avoid distribution drift.[53]
12. No calibration: thresholds, window sizes, k, and example counts are workload-specific — sweep them (the vLLM concurrency sweep is the same principle).[32][33]

---

## 10. Conclusions & recommended defaults

1. **Adopt the four-step loop everywhere: detect → retrieve (minimum relevant context) → inject → verify.** It is the common skeleton of every system that measurably improved terminology (RWS TQM, Lokalise, Smartling, Intento, T-Ragx).[1][3][5][25]
2. **Start with per-segment glossary injection + TM few-shot examples on an open model (Gemma 4 26B-A4B/31B or Qwen4-35B-A3B on vLLM), with placeholder and lemma-aware term validators.** This is phases 0–1 and captures most of the measured gains (63.6→71.0 chrF++ territory on terminology tasks; ~+10 spBLEU from fuzzy-match examples).[1][2]
3. **Add RAG/TM + prefix caching (phase 2)** — cheap retrieval (~100 ms budget) plus immutable glossary prefixes (~5 ms) make this the best cost/benefit layer in the stack.[24][31]
4. **Close the loop with an open-model QA judge (phase 3)** — single-pass CompactQE-style scoring plus deterministic routing; keep routing thresholds on a deterministic metric, use the judge for diagnosis.[36][40]
5. **Fine-tune only after the above plateaus (phase 4)**, with glossary-in-prompt training data and CPO (not DPO); route per-domain adapters if you serve multiple domains.[6][7][10]
6. **For Vietnamese specifically**: treat register/pronouns as first-class terminology (style rules + relationship hints for dialogs), maintain a banned-calque list, and validate locale formats — the pragmatic layer is where VI quality is won or lost.[41][42][43]

---

## 11. Sources

1. RWS at WMT26 Terminology Translation Task — TQM: terminology and sample-sentence injection for LLMs — https://aclanthology.org/2026.wmt-main.112.pdf
2. XTM — How do style guides and glossaries improve LLM translation output? — https://xtm.ai/blog/how-do-style-guides-and-glossaries-improve-llm-translation-output
3. Lokalise — AI translation with glossary support: deterministic terminology for LLMs — https://lokalise.com/blog/ai-translation-glossary/
4. Smartling — Best practices for writing LLM translation prompts — https://help.smartling.com/en-us/articles/16965866-best-practices-for-writing-llm-translation-prompts
5. Intento — Improving glossary support with retrieval augmented generation — https://inten.to/blog/improving-glossary-support-with-retrieval-augmented-generation/
6. UniVie-HAITrans at WMT26 — terminology-guided data filtering and few-shot fine-tuning for lightweight LLMs — https://aclanthology.org/2026.wmt-main.122.pdf
7. WMT26 — Retrieval-augmented terminology translation for English–Russian: a multi-domain study — https://aclanthology.org/2026.wmt-main.40.pdf
8. MULTITAN at WMT25 Terminology Task — fine-tuning NMT and LLMs with aligned corpora, glossaries, synthetic data — https://aclanthology.org/2025.wmt-1.108.pdf
9. EAMT 2026 — LoRA fine-tuning of English–Norwegian NMT for the oil & gas industry — https://aclanthology.org/2026.eamt-1.25
10. LREC 2026 — SemiAdapt: semi-supervised LoRA-based domain adaptation — https://aclanthology.org/2026.lrec-1.801
11. vLLM blog — Structured decoding: a gentle introduction — https://vllm.ai/blog/struct-decode-intro
12. Constrained decoding for LLMs (2026): xgrammar, outlines, llguidance; vLLM structured_outputs — https://iotdigitaltwinplm.com/constrained-decoding-structured-generation-xgrammar-outlines-llguidance-grammar-guided-llm-2026
13. Microsoft — LLGuidance: making structured outputs go brrr — https://guidance-ai.github.io/llguidance/llg-go-brrr
14. WMT23 — Terminology-aware translation with constrained decoding and LLM prompting — https://aclanthology.org/2023.wmt-1.80
15. NMT decoding with terminology constraints (FSM, multi-stack) — https://aclanthology.org/N18-2081
16. DocBlocks — Multilingual contextualization of LLMs for document-level MT — https://arxiv.org/html/2504.12140v2
17. Beyond the sentence: a survey on context-aware MT with LLMs — https://arxiv.org/html/2506.07583
18. Source-primed multi-turn conversation helps LLMs translate documents — https://aclanthology.org/2025.findings-emnlp.1289/
19. DOC2FRC — Length-consistent document-level MT via fixed-range chunking (WMT26) — https://aclanthology.org/2026.wmt-main.44.pdf
20. Loong — A human-like long document translation agent with observe-and-act adaptive context selection (EMNLP 2026) — https://doi.org/10.18653/2026.emnlp-main.329
21. AdaDPI — Document-level translation adaptive agent via dynamic parametric internalization (ACL 2026) — https://doi.org/10.18653/v1/2026.acl-long.1758
22. SheffieldGATE — Optimising LLM-driven MT with context-aware sliding windows (WMT24) — https://aclanthology.org/2024.wmt-1.101/
23. Ladders in Chaos: when, how (and perhaps why) test-time scaling improves LLM MT — https://www.alphaxiv.org/abs/2608.28496
24. igbo-rag — Production RAG translation system (Ollama + FAISS + correction loop) — https://github.com/kere-sifon/igbo-rag
25. T-Ragx — RAG-powered open translation framework (QLoRA + in-task TM + glossary) — https://pypi.org/project/t-ragx/0.1.2
26. Translation RAG Service — FastAPI + SQLite + TF-IDF retrieval reference implementation — https://r4stin.github.io/project/_translation_rag
27. UNLP 2026 — Retrieval-augmented EN–UK machine translation in a narrow domain — https://aclanthology.org/2026.unlp-1.1.pdf
28. InferenceKey — How to deploy Hy-MT3 (vLLM, FP8, templates, measurements) — https://docs.inferencekey.com/en/deploy/hy-mt3/
29. InferenceKey SDK example — Hy-MT3 translation with glossary/structured templates (main.py) — https://github.com/inferencekey/inferencekey-sdk/blob/main/examples/hy-mt3-30b-a3b-fp8-translation-vllm-private-nvidia/main.py
30. DEV — Self-hosting Hy-MT3 for game strings: size for the KV cache, then check every placeholder — https://dev.to/inferencekey/self-hosting-hy-mt3-for-game-strings-size-for-the-kv-cache-then-check-every-placeholder-1m1k
31. GigaGPU — RTX 4090 24GB for self-hosted translation: throughput, glossary patterns, prefix caching — https://gigagpu.com/rtx-4090-24gb-for-translation/
32. Parasail — Optimize offline LLM batching and throughput in 2026 — https://www.parasail.io/blog/offline-llm-inference-batching-throughput
33. ATOMSH — Run batch and offline jobs (vLLM) — https://atomsh.net/en/atelier/ai-engineering/read/manuals/vllm-101/sections/3-6-run-batch-and-offline-jobs.md/
34. vLLM Recipes — TranslateGemma usage guide — https://recipes.vllm.ai/Google/translategemma-27b-it
35. WMT26 — Findings of the shared task on automated translation quality evaluation systems: compact open models are competitive quality evaluators — https://statmt.org/wmt26/pdf/2026.wmt-1.49.pdf
36. CompactQE — Interpretable translation quality estimation via small open-weight LLMs — https://arxiv.org/pdf/2605.15763
37. The lay of the land in idiom-translation quality estimation — https://arxiv.org/abs/2610.35261
38. faslocalize — LLM judge vs COMET for translation: what WMT25 found — https://faslocalize.com/blog/llm-judge-vs-comet-translation
39. UNLP 2026 — QE judges and metrics for EN–UK (bicleaner-ai, LaBSE, Gemma judge) — https://aclanthology.org/2026.unlp-1.10.pdf
40. AQI — A composite human-calibrated metric for MT quality assessment (WMT26) — https://statmt.org/wmt26/pdf/2026.wmt-1.37.pdf
41. WMT26 — Evaluating pragmatic appropriateness in English–Vietnamese MT with dyadic profiles — https://aclanthology.org/2026.wmt-main.16.pdf
42. Microsoft — Vietnamese localization style guide (pronoun rules) — https://download.microsoft.com/download/b/f/e/bfecb1b4-21ab-48fd-a48c-c2471b026f8f/vie-vnm-StyleGuide.pdf
43. trussary/vietnamese-language-skill — Research: why Claude writes bad Vietnamese and how to fix it — https://github.com/trussary/vietnamese-language-skill/blob/main/research/research.md
44. Wikipedia — Pronouns in Vietnamese — https://en.wikipedia.org/wiki/Pronouns_in_Vietnamese
45. LREC 2026 (DeTermit) — A controlled LLM-based translation framework with terminological resources — https://lrec.elra.info/lrec2026-ws-determit-08
46. wang-h/bilingual_term_extractor — LLM multi-agent bilingual term extraction — https://github.com/wang-h/bilingual_term_extractor
47. tanyaqiongcode/Bilingual-Term-Extract — statistical recall + LLM refinement, TBX export — https://github.com/tanyaqiongcode/Bilingual-Term-Extract
48. BTG — Bridging the terminology gap: a data-centric alignment framework — https://arxiv.org/abs/2611.19858v1
49. LREC 2026 — Large language models are good term extractors: a systematic evaluation — https://aclanthology.org/2026.lrec-1.605.pdf
50. LLM-BT-Terms — Back-translation as a framework for terminology standardization — https://arxiv.org/html/2506.08174v2
51. TEaR — Improving LLM-based MT with systematic self-refinement (NAACL 2025) — https://aclanthology.org/2025.findings-naacl.218.pdf
52. Reflective Translation — Improving low-resource MT via structured self-reflection — https://arxiv.org/abs/2601.19871
53. What does LLM refinement actually improve? A systematic study on document-level literary translation (ACL 2026) — https://doi.org/10.18653/v1/2026.acl-long.268
54. SR-ICES — Self-reflection augmented in-context learning for MT — https://doi.org/10.1587/transinf.2025edl8075
55. Crowdin — AI prompts for translation: tips from a linguist — https://crowdin.com/blog/ai-prompts-for-quality-translation
56. Smartcat — Customizing AI translation with custom prompts — https://help.smartcat.com/customizing-ai-translation-with-custom-prompts/
57. Ollang — Preserving formats and placeholders in translation API payloads — https://ollang.com/partners/preserving-formats-and-placeholders-in-translation-api-payloads
58. WMT26 MIST — Task-preserving multilingual instruction tuning (Qwen3-8B LoRA recipe) — https://aclanthology.org/2026.wmt-main.132.pdf
59. CEUR-WS Vol-4219 — LLM-based terminology extraction from technical standards (hybrid workflows) — https://ceur-ws.org/Vol-4219/paper10.pdf

*End of report. Companion files: main report `llm-translation-tools-report.md`; model update `update-2026-12-newest-models.md` (+ Vietnamese `.vi.md`).*
