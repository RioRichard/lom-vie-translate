# LLM-Based Translation Tools — Research Report

**Topic:** translating from any language to any language with large language models (LLMs) — the tools, the techniques they use, their efficiency, their pros and cons, and what a practitioner should actually do.
**Date:** December 2026 · **Method:** web research across vendor documentation, peer-reviewed papers (WMT25/WMT26, ACL/EMNLP/EACL, Nature, TACL), pricing pages and independent benchmarks. Every factual claim carries a numbered citation to the source list in §7.

---

## 0. Executive summary

1. **LLMs are now the strongest general translators in independent human evaluations — but no single system wins everywhere.** Gemini 2.5 Pro topped the WMT25 general task, placing in the top cluster for 14 of 16 evaluated language pairs and matching or surpassing the human reference in 10 of them.[7][8] In WMT26, Gemini 3.1 Pro was the strongest standalone LLM (top group in 15 of 23 pairs, average rank 4.8), while the best overall system, Wayfinder, combined several models — no system led every pair.[5]
2. **Two tool families coexist, and they are converging:** general-purpose LLMs (Gemini, GPT, Claude, DeepSeek, Mistral) and purpose-built translation systems — commercial engines (Google Translate, now Gemini-powered, DeepL, Azure, Amazon) and open-weight translation models (NLLB-200, SeamlessM4T, TranslateGemma, Tower, X-ALMA).[2][10][13][17][19][29]
3. **The techniques that matter most are not exotic:** injecting approved terminology into the prompt gets top WMT26 systems to 95%+ terminology success[32], document-level context strategies (chunking, multi-turn KV cache, discourse graphs, agent memory) fix cross-sentence coherence[44][45][46], and specialized fine-tuning/distillation (e.g. TranslateGemma's SFT + RL pipeline) pushes small models past larger baselines.[13][14][15]
4. **Efficiency favors LLMs on cost, engines on speed.** LLM translation costs roughly $0.10–$4 per million characters versus $10–$27.50 for dedicated character-priced APIs[24][26][28], but LLMs are 12–18× slower than traditional MT engines.[23] Quality review, not translation, is the dominant cost in production.[1][5]
5. **Quality risks remain real:** hallucination, omission, overgeneration and refusal errors persist and are worst in low-resource languages and when translating out of English[41][42][43]; long-tail language quality drops sharply for most tools.[2][5]
6. **Recommendation (detail in §6):** don't shop for one magic tool — build a layered, model-agnostic pipeline (context assembly → best-fit model → automated QA → targeted human review), test candidates on your own content with your own glossary, and keep a fallback model for pathological outputs.[5][9][23][41]

---

## 1. The landscape: what "LLM translation tool" covers

The market splits into five practical categories, which differ in what they optimize (quality vs speed vs privacy vs cost) and in how you consume them:

| Category | Examples | What you get |
|---|---|---|
| **General-purpose LLMs** | Gemini, ChatGPT/GPT, Claude, DeepSeek, Mistral (chat apps + APIs) | Best-in-class naturalness and context handling, style control via prompts; no translation-specific guarantees.[1][2][3] |
| **Dedicated commercial engines** | Google Translate / Cloud Translation, DeepL, Microsoft Azure Translator, Amazon Translate | Translation-first products: high speed, predictable per-character pricing, terminology features, wide language coverage.[2][3][25] |
| **Open-weight translation models** | NLLB-200, SeamlessM4T, TranslateGemma, Tower, X-ALMA | Self-hostable models you can fine-tune; coverage from 10 to 200 languages; some licenses restrict commercial use.[10][11][13][17][18][19] |
| **Self-hosted classic engines** | LibreTranslate / Argos Translate, OPUS-MT, Firefox Translations, TranslateLocally | Free, offline, CPU-friendly neural MT; simpler quality profile (literal, sentence-by-sentence).[20][21][22] |
| **Orchestration platforms** | Lokalise, Phrase, Lingohub, Unbabel and similar TMS/localization suites | Model-agnostic routing: glossaries, translation memory, QA gates, human review workflows around whichever engine you pick.[1][5][9] |

The historical arc matters for understanding *why* techniques differ: statistical MT → neural MT (NMT) → massively multilingual NMT (NLLB-200's 200 languages, SeamlessM4T's speech+text unification)[10][11] → general LLMs that translate "for free" as part of language modeling[2][23] → and now a convergence phase: Google rebuilt Google Translate's text engine on Gemini in December 2025[29], DeepL integrated its own LLM technology ("Next Gen")[23][26], and Google distilled Gemini into open translation models (TranslateGemma).[13][15]

---

## 2. The tools — what they do

### 2.1 General-purpose LLMs as translators

**Google Gemini (2.5 Pro → 3.1 Pro lineage).** The strongest standalone LLM translator in two consecutive WMT human evaluations: WMT25 winner (top cluster in 14/16 pairs, on par with or better than human translation in 10)[7][8][9] and WMT26's best standalone LLM (top group in 15/23 pairs, average rank 4.8).[5] Practical differentiators: a very large context window (up to 1–2 million tokens, letting it hold whole books for consistency), native multimodality (text inside images, PDFs, audio, video), and generally the cheapest flagship pricing per token.[3] Google also reported one Gemini model posting one of the lowest hallucination rates of any LLM — relevant because invented content is the cardinal sin in translation.[3]

**OpenAI GPT (GPT-5.5 / GPT-6 class).** Strong for technical documentation and code localization, reliably preserving variables, placeholders and structured formats; averaged rank 8.6 across WMT26 language pairs — behind Gemini 3.1 Pro but comfortably in the upper field.[1][5] The GPT family also has the largest third-party tooling ecosystem (e.g. batch APIs that halve cost).[26]

**Anthropic Claude (Sonnet class).** The stylistic-fluency favorite: benchmarked as the strongest for high-nuance marketing content and brand voice, and it posted the highest "publishability" score in an academic-translation comparison (while Gemini 3 Pro won long-context coherence and DeepL won citation preservation).[1][4] Claude was not entered as a standalone system in WMT26, only inside combined systems.[5]

**Cost-efficient models (DeepSeek, Mistral, and small "flash/luna/haiku" tiers).** Positioned for high-volume, lower-risk bulk translation; Mistral Medium 3.5 averaged rank 29.3 in WMT26, and cheap small models (e.g. Haiku 5.5-class, Gemini Flash-class, DeepSeek-class) run bulk translation at roughly $0.10–$0.21 per million source characters — two orders of magnitude below dedicated engine pricing.[1][5][24][26]

**What they do in practice:** translate text (and increasingly speech and images), follow style guides and register instructions, apply glossaries from the prompt, and translate long documents in one context. What they *don't* guarantee: determinism (output varies between runs), terminology stability at scale without glossaries/retrieval, and completeness (they can omit or add content — automated checks are advised).[2]

### 2.2 Dedicated commercial engines (now LLM-infused)

**Google Translate / Google Cloud Translation.** The widest coverage in the consumer market (~250 languages) and now powered by Gemini models.[2][3] The December 2025 upgrade improved idiom/slang handling (e.g. "stealing my thunder" now yields the idiomatic target instead of a literal one) in the app and Search, and added a live speech-to-speech beta (70+ languages, 2,000 language pairs, with intonation/style preservation and noise robustness) built on Gemini's native audio capabilities.[29][30] On the cloud side, four modes: classic NMT ($20/M chars), Translation LLM ($10/M in + $10/M out, described by Google as cost-equivalent to NMT), Adaptive Translation ($25+$25/M, adapts to your example translations), and custom models ($30–$80/M plus training).[25][27]

**DeepL.** The premium specialist: 100+ listed languages (full features on ~33), terminology forcing, formal/informal tone, document translation; it lacks a standalone translation memory, and its marketing claims (2× fewer edits than Google Translate, 3× fewer than GPT-4) are commissioned studies best treated with skepticism — though independent tests broadly agree DeepL sits near the top for European pairs.[2][3] DeepL's "Next Gen" line adds its own LLM technology; its API is the most expensive per character ($27.50/M marginal after a $26/month annual plan) and requires a subscription floor.[23][24][26]

**Microsoft Azure Translator.** The price leader among big clouds at $10/M characters (2M/month free on the F0 tier), with custom translation at $40/M; best fit for organizations already inside the Microsoft ecosystem.[2][25][26]

**Amazon Translate.** $15/M characters, 2M/month free for the first 12 months, custom terminology and Active Custom Translation ($60/M).[25]

### 2.3 Purpose-built open-weight translation models

**Meta NLLB-200 ("No Language Left Behind").** A single massively multilingual model covering 200 languages and ~40,000 translation directions, trained with new low-resource data-mining techniques (LASER3) and sparse mixture-of-experts layers; it achieved an average +44% BLEU improvement over the previous state of the art and shipped with the FLORES-200 benchmark, a human evaluation protocol (XSTS) and a toxicity detector (ETOX).[10] Sizes: 54.5B (MoE), 3.3B, 1.3B, and 600M distilled — the small variants are what fit on ordinary hardware.[10] License: CC-BY-NC (non-commercial), a critical constraint for business use.[18][21]

**Meta SeamlessM4T.** The speech-first sibling: one model doing speech-to-speech (101→36 languages), speech-to-text (101→96), text-to-speech (96→36), text-to-text (96) and ASR (96), outperforming cascaded systems by up to 8% BLEU (speech-to-text) and 23% BLEU (speech-to-speech) while being ~50% more robust to background noise and speaker variation.[11] Large 2.3B / medium 1.2B parameter versions; the medium text model inherits NLLB-200's 200-language text coverage.[12]

**Google TranslateGemma.** Open translation models built on Gemma 3 in 4B, 12B and 27B sizes covering 55 languages, released January 2026, with image-text translation retained from Gemma 3.[13][14][16] Trained by distilling Google's larger models: supervised fine-tuning on a mixture of large-scale synthetic parallel data and human-translated data, followed by a reinforcement-learning phase using an ensemble of reward models (MetricX-QE, AutoMQM).[15] The efficiency result is the headline: the 12B model beats the Gemma 3 27B baseline on WMT24++ MetricX while using less than half the parameters; the 4B model rivals the 12B baseline and is positioned for phones/edge (Q4 quantization ~3 GB), 12B for consumer laptops, 27B for a single H100/TPU.[13][14][16] Trade-off: a 2K-token input context (documents must be split) and a gated Gemma license.[16]

**Unbabel Tower / Tower+.** Open multilingual LLMs (7B/13B on LLaMA-2, later 22 languages in the commercial platform) optimized for translation-related tasks; at release it was the strongest open-weight translation model, outperforming NLLB-54B, ALMA-R and LLaMA-2 70B, and competitive with GPT-3.5/GPT-4.[17] License: CC-BY-NC 4.0 — non-commercial.[18]

**ALMA / X-ALMA.** X-ALMA extends the ALMA family to 50 languages with plug-and-play modules and an adaptive rejection mechanism, claiming top-tier performance across resource levels and outperforming open-source multilingual LLMs in every direction.[19]

### 2.4 Self-hosted classic engines (the free tier of "any language")

**LibreTranslate / Argos Translate.** An offline-capable REST API (AGPL-3.0) built on Argos Translate's small per-language-pair models (OpenNMT/CTranslate2); ~46+ languages, with more ported over time.[21][22] A 2024 academic comparison benchmarked it against OPUS-MT, NLLB-200 and mBART50 across 26 languages, confirming its role as a pragmatic open-source baseline.[49] In a measured head-to-head against local LLMs on WMT test data: within 1–4 chrF points of a 27B Qwen model (e.g. En→De 60.5 vs 64.0; En→Fr 62.0 vs 63.1) while running ~12× faster than a 3B LLM on the same CPU — and even beating a 27B model's wall-clock time on 100 sentences (34–47 s on 4 CPU cores vs 97–121 s on a GPU).[20] Its weaknesses: sentence-by-sentence literalness (no document context) and structural breakage (it mangled Markdown code blocks, tables and links that LLMs preserved).[20]

**OPUS-MT (University of Helsinki).** 1,000+ pretrained Marian NMT models, MIT-licensed code with CC-BY 4.0 models — the most commercially permissive large collection; CPU decoding is cost-efficient for plain-text bulk jobs.[21][22]

**Browser/desktop tier.** Firefox Translations (Bergamot, MPL-2.0, runs client-side) and TranslateLocally (MIT, local desktop) push translation fully onto user devices.[21][22]

### 2.5 Where production translation actually happens: orchestration platforms

Localization suites (Lokalise, Phrase, Lingohub, Unbabel, and others) increasingly position themselves as model-agnostic orchestration layers: they route content to whichever engine performs best per language pair, and wrap it with glossaries, translation memory, style guides, automated quality checks and human review.[1][5][9] Lokalise's own framing after testing LLMs against DeepL/Google/Microsoft: "orchestration matters more than model brand."[1] Lingohub similarly recommends running the same sample of your content through several engines with identical context (glossary, TM, style guide) and choosing per pair and content type.[5]

---

## 3. Techniques — how modern LLM translation systems actually work

### 3.1 Model-level techniques (architecture & training)

**Multilingual NMT backbones.** Classic neural MT is a transformer encoder–decoder conditioned on source and target language. NLLB-200 scaled this to 200 languages by replacing some feed-forward layers with sparse mixture-of-experts (MoE) layers so unrelated languages interfere less; it added Expert Output Masking and curriculum learning to stop low-resource pairs from overfitting, mined new parallel data with LASER3 sentence embeddings (1.1B new sentence pairs for 148 languages), and used back-translation, which alone added +12.5 chrF++ for very-low-resource→English directions.[10]

**Unified speech + text models.** SeamlessM4T trains one multitask model (UnitY2 architecture) over automatically aligned speech data — 470,000 hours via the SEAMLESSALIGN pipeline and SONAR language-agnostic embeddings — so speech-to-speech, speech-to-text, text-to-speech and text-to-text share representations instead of a pipeline of separate systems.[11][12]

**Distillation and fine-tuning of LLMs.** TranslateGemma's recipe is the current template for making a small model punch above its weight: stage 1 supervised fine-tuning on a rich mixture of large-scale synthetic parallel data (generated by state-of-the-art models) plus human-translated data; stage 2 reinforcement learning optimizing translation quality with an ensemble of reward models (MetricX-QE and AutoMQM).[15] The result: the 12B model outperforms the Gemma 3 27B baseline on WMT24++ MetricX with less than half the parameters, and the 4B model rivals the 12B baseline.[13] Unbabel's Tower instead continued-pretrained and instruction-tuned LLaMA-2 on translation tasks.[17] Domain-specific fine-tuning on small amounts of high-quality bitext also transfers multilingual NMT models to new domains.[10]

**Document-level fine-tuning.** The DocBlocks approach curates high-quality document-level data and fine-tunes LLMs to support multiple translation paradigms (direct document-to-document and chunk-level, with and without surrounding context); the resulting DocMT models beat sentence-level models on document metrics (d-BLEU, d-COMET) and outperform prompting- and agent-based methods at higher inference speed.[44]

**A reality check on "reasoning" for translation.** Training LLMs to "think" (chain-of-thought traces) before translating does *not* outperform standard input–output fine-tuning; analysis attributes the apparent gains to the teacher model's translation attempts embedded in the traces, not the surrounding reasoning. Reasoning-mode large models also do not produce better MT outputs than standard decoding.[38]

### 3.2 Prompting strategies (from zero-shot to structured workflows)

**Zero-shot.** Asking the model to translate directly works surprisingly well for high-resource pairs but falters on idiomatic expressions, rare vocabulary and specialized terminology — effectiveness depends on how well the pair is represented in pretraining.[40]

**Few-shot / in-context learning (ICL).** Adding source–target examples improves accuracy and fluency; effectiveness depends critically on the quality, diversity and domain-relevance of the examples, and on their design, order and number.[38][40]

**Structured "translation chain-of-thought" prompting.** Translation-CoT breaks translation into stages mirroring professional practice — lexical retrieval, grammatical analysis, topic identification, then a refinement step for fluency, tone and idiom handling — and outperformed zero-shot, plain ICL, Tree-of-Thought and Learning-Oriented prompting across BLEU, chrF and METEOR on 14 languages, with the strongest gains in the harder English→non-English setting and in low-resource languages; human evaluation showed fewer mistranslations, omissions, awkward phrasing and hallucinations (lower MQM penalties).[37] Related modular strategies in the literature: MAPS (extract keywords/topics + demonstrations, then translate), SBYS/"Translate Step-by-Step" (pre-draft research → draft → refine → proofread), TEaR (translate → estimate errors → refine), Self-Refine (iterative self-improvement), and CompTra (decompose → translate pieces → recombine).[38] Tree-of-Thought multi-candidate exploration reported gains up to +6.4 BLEU in a prompting comparison study.[40] For low-resource languages, grammar-informed prompting with interlinear glosses (GrammaMT) is training-free and needs only a few annotated examples.[39] Caveat: naive chain-of-thought can produce overly literal word-by-word translations — the benefit comes from translation-specific structuring, not generic "think step by step."[37]

**Production prompt composition.** WMT26 systems converged on a simple recipe: a role/domain instruction, hard rules (translate faithfully and fluently; keep brand names/product codes; don't add commentary; preserve paragraph counts; output only the translation), an optional glossary block, and surrounding context.[33][35] Notably, minimal prompting is enough when terminology is injected — the first-ranked WMT25 terminology system was simply a strong model with terminology constraints in the prompt.[35]

### 3.3 Terminology and constraint techniques (the WMT26 evidence base)

WMT26 ran a dedicated Terminology Translation Task at the document level, with Track 1 providing explicit dictionaries (400–1100 terms per domain) and Track 2 providing only ~10% seed bitexts from which systems must recover terminology themselves.[31]

- **With an explicit dictionary, this problem is close to saturated.** The best systems nearly reach the human references; the organizers' headline finding is that "the hard part is finding the terms, not using them" — term extraction, not term injection, is the remaining difficulty.[31]
- **Injection into the prompt is the dominant technique.** Adding approved source–target term pairs to the prompt substantially increases the share of terms that appear correctly in output; no fine-tuning required.[35] The refinements that add value: filtering the dictionary down to terms actually present in the current document (improves judged coverage and slightly improves quality), and inline annotation of matched spans in the source (small coverage gain, some fluency cost).[33]
- **Agentic, locked-term pipelines.** TARL chains four role-specialized LLM agents (translate → verify → review → post-edit) in which a required target term, once inserted, is *locked* so later agents improve everything around it; its prompts are automatically optimized (GEPA). It achieved the highest lemmatized terminology success rate of any WMT26 submission — 95.7% averaged over English→Polish and Spanish→Basque — while staying competitive on quality (COMET-22 88.3), and added "Inflection-Aware Term Anchoring" for morphologically rich targets (glossary entries treated as lexical constraints to be inflected, not exact surface strings).[32]
- **Deterministic control with small models.** STRA-MT uses small open-weight models with a terminology ledger, reuses translations of repeated paragraphs, verifies every required term after each paragraph and regenerates once with missing terms named; terminology success rose from 87.3 (plain glossary prompting) to 92.4 while keeping BLEU/chrF++/COMET competitive.[34]
- **Glossary induction (Track 2).** HW-TSC induced a bilingual glossary from the seed bitexts before translating; on held-out documents this lifted terminology success from 0.52 (no glossary) to 0.79–0.80 (with optimized extraction prompts), versus 0.90 when the official glossary is given — confirming that extraction quality is the bottleneck.[36] They also cap the injected glossary at 200 pairs per chunk to control prompt length and interference.[36]
- **Judge-gated revision.** A pipeline can combine deterministic surface/lemma matchers with an LLM judge that reviews only the terms the matchers missed, classifying each as correct-inflected, wrong-sense, or genuinely missing, and revising accordingly.[33]

### 3.4 Document-level translation techniques

Sentence-level benchmarks are approaching saturation; the remaining quality headroom lives at the document level, where WMT moved its evaluation.[6][31] The core problems: limited context windows hurt global cohesion, while dumping redundant context in actually *degrades* quality.[45]

- **Doc2Doc vs chunking.** Translating the entire document in one pass yields the most coherent output when it fits the context window; otherwise, chunking (by sentences, paragraphs or token budgets) is standard.[44]
- **Contextual chunking.** Conditioning each chunk's translation on previously translated source–target chunk pairs improves coherence; context-aware prompt tuning helps models actually use that context.[44]
- **Quality-aware chunking.** Sample multiple candidate translations per chunk and select via Minimum Bayes Risk using quality-estimation metrics (COMET / ContextCOMET).[44]
- **Efficiency ordering.** Plain chunking is the most efficient (fully parallelizable); contextual and quality-aware chunking require sequential decoding and candidate reranking, so they are slower.[44]
- **Multi-turn with KV-cache reuse.** Decomposing a document into segments and translating them in a continuing multi-turn conversation — keeping previous turns, whose KV cache is reused — beats both single-turn whole-document translation and independent segment-by-segment translation, with minimal computational overhead; "source-priming" (providing the full source document first) helps further.[46]
- **Discourse-structure conditioning.** TransGraph splits a document into coherent chunks, builds a directed graph of discourse relations between chunks (entity coreference, motivation→method, evaluation, etc.), and conditions each chunk's translation on its graph neighbors — mitigating boundary artifacts without expensive global decoding constraints.[47]
- **Agentic memory for long documents.** LOONG maintains a three-part memory — summaries (Essence), previous sentence pairs (Exemplars) and entity/terminology records (Entities) — and learns, via reinforcement learning on its own observe-and-act traces, *which* stored context to select for each segment; it reports average gains up to +13 points across three metrics (English⇄Chinese, German, French), robustness to noisy context, and stability on ultra-long documents.[45]
- **Context-aware prompting (CAP).** A dynamic context window plus summary-retrieved in-context demonstrations improves cohesion and disambiguation for document translation.[50]

### 3.5 Evaluation and quality-assurance techniques

- **Metric families.** String-based metrics compare output to references (BLEU, chrF/chrF++, METEOR, TER); learned metrics use embeddings/models (COMET, MetricX, BERTScore, YiSi); human protocols use error typologies and ratings (MQM, SQM, Error Span Annotation).[48] WMT26 upgraded its human evaluation with the Pearmut platform, contrastive Error Span Annotation and dynamic evaluation that samples higher-performing systems more often.[6]
- **Reference-free quality estimation (QE)** gates production: COMETKiwi-style metrics score output without a reference, and MBR selection uses quality metrics to pick among candidates.[31][44]
- **LLM-as-judge.** GEMBA-MQM-line judges return error spans tagged with MQM categories and severities (minor/major/critical); "focus sentence prompting" gives the judge the full document as context but asks for errors one segment at a time with the relevant dictionary repeated alongside.[31]
- **Deterministic checks** run alongside neural QA: surface and lemma matchers verify required terms; placeholder/format validators catch broken variables and markup.[33][5]
- **Challenge sets** now explicitly probe refusal-to-translate, overgeneration and hallucination behaviors.[42]

### 3.6 Systems-engineering patterns that show up repeatedly

- **Model cascades and fallbacks.** Combining diverse models as fallback systems improves translation quality and "virtually eliminates certain pathologies" (certain hallucination classes); the best WMT26 system overall (Wayfinder) was itself a multi-model ensemble.[41][5]
- **Routing by difficulty and stakes.** Cheap small models handle high-volume, lower-risk bulk translation; premium models are reserved for high-nuance or high-stakes content.[1][26]
- **Format preservation.** Prompt-level rules protect HTML/JSON structure, placeholders and product codes; in one measured test, LLMs preserved every structural element (code blocks, tables, links) that LibreTranslate mangled.[20] WMT26 added software strings (JSON keys and `{{count}}`-style placeholders) as a content domain — the easiest one for the best systems (scores 72–100 vs 43–92 on social media posts) — but a model can still silently change a product term or break a placeholder, so checks remain necessary.[5]
- **Reuse and caching.** Translation memory plus in-document repetition reuse (exact repeats served from earlier translations, near-duplicates guided by them) cuts cost and improves consistency; multi-turn decoding reuses the KV cache.[34][46]
- **Edge and offline deployment.** TranslateGemma 4B targets phones (Q4 weights ~3 GB); LibreTranslate/OPUS-MT run on ordinary CPUs; Firefox Translations runs client-side — all relevant where cloud APIs are barred or connectivity is poor.[16][20][21]
- **Privacy tiers.** Consumer chat, API, and self-hosted deployment have materially different data-handling terms; check the exact product, region and settings (e.g. commercial API inputs are typically not used for training by default, but consumer products differ).[2][21]

---

## 4. Efficiency: quality, cost, speed, compute

### 4.1 Quality on benchmarks (what "efficiency of quality" looks like)

- **WMT25 (human evaluation).** Best system overall: Gemini 2.5 Pro — top cluster in 14 of 16 evaluated language pairs, on par with or surpassing the professional human reference in 10 of those. Human reference translations themselves landed in the top cluster in only 6 of 15 evaluated directions — a signal that "human quality" is not an automatic ceiling anymore. The best *constrained* system (Shy-hunyuan-MT) reached the winning cluster in 11 pairs, showing constrained models can compete with unrestricted ones.[7][8][9]
- **WMT26 (human evaluation, document-level).** 46 systems (30 submitted + 16 LLM/industry) over 23 language pairs, with fully document-level test sets and new contextual instructions (formality, structural style). Gemini 3.1 Pro: strongest standalone LLM — top group in 15 of 23 pairs, average rank 4.8; GPT 5.5 average rank 8.6; Mistral Medium 3.5 average rank 29.3. Best overall system (Wayfinder) combined multiple models and was top-group in 17 of 23 pairs. Human translations were top-group in 8 of 12 pairs that had them. Software strings (JSON keys, `{{count}}` placeholders) were the easiest content type for the best systems (scores 72–100), social media posts the hardest (43–92). Targeted probes still exposed failures on idioms, wordplay, legal and game texts, and gender stereotypes that overall rankings hid.[5][6]
- **Historical context (WMT24).** LLMs trailed dedicated NMT in English→German, were competitive in English→Russian, and showed characteristic error classes: people/organization/place names, specialized terms, who-did-what-to-whom relations, unnecessarily long responses, and responses with no translation at all.[5]
- **Open models.** NLLB-200 improved over the previous state of the art by ~44% BLEU on average across 40,000+ directions.[10] TranslateGemma's published numbers (WMT24++, 55 languages): MetricX↓ / COMET↑ = 5.32 / 81.6 (4B), 3.60 / 83.5 (12B), 3.09 / 84.4 (27B); on WMT25 (10 languages) MQM↓ = 7.94 (12B) and 5.86 (27B).[14]
- **Small vs large local models.** In an independent measured test, LibreTranslate's tiny per-pair models came within 1–4 chrF points of a 27B local LLM (En→De: 60.5 vs 64.0; En→Fr: 62.0 vs 63.1), while a 3B LLM was clearly worse (53.2 / 57.5) — model *size* is not linear in quality; purpose-built beats undersized general models.[20]
- **LLM vs traditional engines head-to-head.** Lokalise's blind-ish test (Claude Sonnet 3.5 + GPT-4o vs DeepL, Google Translate, Microsoft Translator): LLM output was rated "good" 55.7–80% of the time across pairs even with zero contextual information; the best LLM hit 78% consistency; LLMs won across all tested pairs.[1] An academic-translation comparison found DeepL best at preserving citations (4.6/5), Gemini 3 Pro best at long-context coherence (4.6) and terminology consistency across a 90-page document, and Claude posting the highest publishability score — while GPT-5-class models degraded on documents beyond ~20,000 words.[4]
- **Caveats.** Quality varies by language pair and version ("no system came first everywhere"), resource level does not always predict quality (Russian, a high-resource language, scored below German/Polish in one test), and vendor-commissioned claims (e.g. DeepL's "2× fewer edits") should be discounted accordingly.[1][3][5]

### 4.2 Cost (per character / per token, checked December 2026)

| Option | List price | Effective cost per 1M source characters | Notes |
|---|---|---|---|
| Azure Translator (S1) | $10/M chars | $10 (first 2M/month free on F0) | Cheapest big-cloud engine.[25][26] |
| Amazon Translate | $15/M chars | $15 (2M/month free for 12 months) | Custom terminology available.[25] |
| Google Cloud NMT | $20/M chars | $20 (500k/month free as a $10 credit) | Classic neural MT.[25][27] |
| Google Translation LLM | $10/M in + $10/M out | ≈$20 | Google calls it cost-equivalent to NMT.[25][27] |
| DeepL API Growth | $26/mo annual, 12M chars/yr included, then $27.50/M | ≈$26 at full allowance; $27.50 marginal | Most expensive per character; subscription floor; $32.50 monthly billing.[24][25][26] |
| Lara Translate (Standard) | $24.99/M chars | $24.99 | Requires active subscription.[24] |
| GPT-6.2 Sol (frontier) | $2/M in + $10/M out | ≈$3.95 (≈half on Batch) | Token-priced LLM.[26] |
| Claude Sonnet 5.5 | $2/M in + $10/M out | ≈$6.90–$7.20 depending on script | Token-priced LLM.[26] |
| Small LLM tiers (GPT-6 Luna, Claude Haiku 5.5) | $0.10/M in + $0.50/M out | ≈$0.20 | The bulk-workhorse tier.[26] |
| Self-hosted (TranslateGemma 12B, LibreTranslate, OPUS-MT) | — | Infrastructure only (GPU/CPU + ops) | No per-character fee; privacy benefits.[16][20][21] |

- **Independent benchmark (FLORES-200, 700 sentences, 20 language pairs, same run for all systems):** DeepSeek V4.1 Flash ≈ $0.10/M chars, Gemini 2.5 Flash-Lite ≈ $0.18, GPT-6 Luna ≈ $0.21, Gemma 4 31B ≈ $0.21 — versus Google Cloud NMT $20/M and DeepL $27.50/M on the identical workload. That is a ~100–275× cost gap for comparable input/output volume.[24]
- **Intento's aggregate numbers** (median cost per million source characters): one-step LLM solutions ≈ $4.87, traditional MT engines ≈ $10, LLM-based MT engines such as DeepL Next Gen ≈ $25.[26]
- **WMT26 whole-test-set costs** (July 2026 API prices): ≈$252 with Gemini 3.1 Pro, $134 with GPT 5.5, $83 with Google Translate, $4 with Tiny Aya Global — i.e. even within LLMs, a ~63× spread between the strongest and the cheapest system.[5]
- **Worked example — 100,000 words (≈2.5–3M characters):** Google NMT ≈ $50; Google Translation LLM ≈ $60; Google Adaptive Translation ≈ $150; Google custom NMT ≈ $240 + training; DeepL ≈ $82.50 at overage rate (or $312/yr plan, usable for ~4 such jobs); frontier LLMs: GPT-6 Astra ≈ $58, Claude Opus 5.5 ≈ $30, Sonnet 5.5 ≈ $15, GPT-6.1 Sol ≈ $11.60; cheap tiers: Gemini 3.8 Flash ≈ $4.35, Claude Haiku 5.5 ≈ $0.75.[28]
- **The crossover rule.** On list prices, there is almost no volume at which character-priced APIs beat token-priced LLMs; the real crossover is in free allowances — below 2M chars/month Azure F0 is the floor; above it, a small LLM is. DeepL's $26/month buys roughly 6.6M characters of a frontier small LLM (GPT-6.2 Sol-class) or ~130M characters of a Haiku-class model.[26]
- **Cost is not just translation:** output tokens, retries, reasoning tokens (if enabled), validation and human review are all real cost drivers; batch APIs roughly halve token cost.[25][26]

### 4.3 Speed and latency

- **LLMs are 12–18× slower than traditional MT engines** in benchmark comparisons, roughly 15–20× slower than DeepL measured in seconds per segment, with per-request latency of several seconds for a few hundred words and stricter rate limits on parallel requests.[23]
- **Measured local comparison (100 sentences):** LibreTranslate 34 s (En→De) / 47 s (En→Fr) on 4 CPU cores; a 3B LLM took 403 s / 544 s on comparable CPU; a 27B LLM on GPU took 97 s / 121 s. The CPU translation server was ~12× faster than the small LLM and still faster end-to-end than the big GPU model.[20]
- **Decoding architecture decides throughput.** Plain chunked decoding is fully parallelizable; contextual and quality-aware chunking are sequential (slower) because each chunk waits for the previous one or for candidate reranking.[44] Multi-turn translation with KV-cache reuse minimizes the overhead of carrying context.[46]
- **Real-time speech** exists but is the hardest case: Gemini's live speech-to-speech translation handles 70+ languages and ~2,000 language pairs with continuous listening and two-way conversation modes, with noise robustness — still in beta as of December 2025.[30]

### 4.4 Compute footprint (what it takes to run each class)

| System | Sizes | Practical hardware |
|---|---|---|
| NLLB-200 | 54.5B (MoE), 3.3B, 1.3B, 600M distilled | 600M–1.3B run on modest GPUs; 54.5B is research-scale.[10] |
| SeamlessM4T | 2.3B large, 1.2B medium | Single modern GPU for the large model.[11][12] |
| TranslateGemma | 4B / 12B / 27B (Q4: ~3 GB / ~8.4 GB / ~19 GB) | 4B on phones/edge, 12B on consumer laptops, 27B on one H100/TPU; 2K-token input context.[16] |
| Tower | 7B / 13B | Consumer/enterprise GPUs.[17] |
| LibreTranslate / Argos / OPUS-MT | Tiny per-pair models (CTranslate2/Marian) | Ordinary CPUs, even offline.[20][21] |

### 4.5 Review load — the efficiency metric that actually dominates budgets

- If LLM output is "good" 55.7–80% of the time, the economic win is using it as a first pass and reserving human review for exceptions rather than defaults — a structural reduction in review load.[1]
- On terminology-constrained document tasks with explicit dictionaries, top WMT26 systems nearly reach the references — approaching "review only the exceptions" in that setting.[31] On software strings, the best systems scored 72–100 depending on language.[5]
- Vendor claims of edit reduction exist (DeepL: 2× fewer edits than Google, 3× fewer than GPT-4) but are commissioned; independent tests agree only directionally (DeepL near the top for European pairs).[3]
- Error-mix evidence from a literary MQM study (GPT-4, GPT-4o, Gemini, a Chinese LLM): mistranslation was the most frequent error type for all models; Gemini produced the most omissions; GPT-4 the most over-translation; GPT-4o the best overall balance. This is what review must catch: fluent output with content-level errors.[43]
- Hallucinations are the expensive tail risk: worst in low-resource directions and when translating out of English, qualitatively different from NMT errors (off-target translations, overgeneration, refusal-style failures), hard to fix by scaling, but often reversible by resampling — and diverse fallback models can eliminate certain pathologies entirely.[41][42]

---

## 5. Pros and cons by approach

### 5.1 General-purpose LLMs (Gemini / GPT / Claude / DeepSeek / Mistral)

**Pros**
- Best naturalness and idiomaticity; context-aware, not literal.[1][9]
- Unprecedented stylistic control: tone, formality, brand voice, genre and audience can be specified in the prompt; minimal post-editing when done well.[23]
- Document-level and multimodal capability: long context windows (up to 1–2M tokens), images, speech; strong terminology handling when glossaries are injected.[3][29][35]
- Cost per character typically 1–2 orders of magnitude below dedicated engines at low-to-mid volume.[24][26]
- No fine-tuning or infrastructure required; available immediately via API/chat; easy to swap models.[1][2]

**Cons**
- Hallucination, omission, overgeneration and refusal failure modes; worst in low-resource and out-of-English directions.[41][42][43]
- Non-deterministic output between runs; consistency needs glossaries, retrieval and checks.[2]
- 12–18× slower than MT engines; rate limits complicate high-throughput use.[23]
- Long-tail language quality drops sharply; "high-resource" does not guarantee quality for every pair.[2][1]
- Consumer tiers have data-handling terms unsuitable for confidential material; API terms differ by product and region.[2][21]
- Benchmarks flatter them on easy content; targeted tests surface idiom/wordplay/legal failures overall rankings hide.[5]

### 5.2 Dedicated commercial engines (Google Translate, DeepL, Azure, Amazon)

**Pros**
- Speed and reliability: 12–18× faster than LLMs; built for production throughput.[23]
- Predictable per-character pricing and enterprise SLAs; free tiers cover small workloads entirely.[25][26]
- Terminology features (DeepL term forcing, Amazon custom terminology), document formats, CAT-tool integrations.[2][25]
- Widest language coverage in consumer products (~250 languages for Google Translate).[2]
- Newest engines are themselves LLM-powered (Google Translate on Gemini; DeepL Next Gen), narrowing the naturalness gap.[23][26][29]

**Cons**
- Historically more literal and less style-adaptable than LLMs; weaker on nuance unless instructed via CAT layers.[2][23]
- DeepL is the premium-priced option with a subscription floor and no standalone translation memory.[3][24][26]
- Long-tail language quality falls off sharply.[2]
- Fluent-but-wrong output still occurs; "no tool is error-free."[3]
- Per-character pricing becomes expensive at scale relative to token-priced LLMs.[24][26]

### 5.3 Open-weight translation models (NLLB, SeamlessM4T, TranslateGemma, Tower, X-ALMA)

**Pros**
- Self-hosting: data never leaves your infrastructure; works offline; no per-character fees.[16][20][21]
- Fine-tunable to your domain and terminology; distillation pipelines make small models highly competitive (TranslateGemma 12B > 27B baseline).[10][13][15]
- Deployment flexibility: phone (4B Q4), laptop (12B), single H100 (27B); speech+text unification (SeamlessM4T).[12][16]
- Can serve as fallback models in a multi-model ensemble to kill specific hallucination classes.[41]
- Public benchmarks and tooling (FLORES-200, transformers support) reduce evaluation cost.[10][12]

**Cons**
- Licenses: NLLB-200 and Tower are CC-BY-NC (non-commercial); TranslateGemma is under gated Gemma terms — commercial use needs legal review.[16][18][21]
- Quality below frontier LLMs on many pairs; coverage ranges from 10 (Tower) to 50 (X-ALMA) to 55 (TranslateGemma) to 200 (NLLB) languages — pick per need.[10][13][16][17][19]
- Operational burden: serving stack, GPUs, monitoring, model updates — the hidden cost of "free" models.[16][21]
- Context limits (TranslateGemma 2K tokens) force document splitting.[16]

### 5.4 Self-hosted classic engines (LibreTranslate/Argos, OPUS-MT, Bergamot)

**Pros**
- Free, offline, CPU-friendly; ~12× faster than a 3B LLM on the same hardware; occasionally faster than a 27B GPU model end-to-end.[20]
- Surprisingly competitive on plain text: within 1–4 chrF of a 27B local model in measured tests.[20]
- Permissive licensing (OPUS-MT: MIT code / CC-BY 4.0 models) and browser/desktop deployment options.[21][22]
- No data leaves the machine; no rate limits; trivially auditable.[21]

**Cons**
- Literal, sentence-by-sentence output with no document context; idioms and discourse suffer.[20]
- Breaks structured content (Markdown code blocks, tables, links) in plain-text mode.[20]
- Clear quality gap to frontier systems; not suitable for regulated or brand-critical text without additional governance (access control, audit trail, terminology management, human review).[20][21]
- Smaller language catalogs (~46+ for LibreTranslate) with per-pair model quality that varies.[20][21]

### 5.5 Cross-cutting pitfalls to watch in any deployment

- **Benchmark illusion:** sentence-level sets are saturated; document-level and targeted challenge sets reveal the real gap; "no system came first everywhere."[5][7][31]
- **Language-pair dependence:** performance is not a single number; test your pairs.[1][5]
- **Terminology drift at scale** without glossaries/TM; LLM outputs vary between runs.[2][31]
- **License traps** when reaching for open weights in commercial products.[16][18][21]
- **Cost math traps:** token vs character pricing, output length, retries, batch vs real-time.[25][26]
- **Privacy tier confusion:** consumer chat ≠ API ≠ self-host; verify per product and region.[2][21]
- **Reproducibility:** outputs and even evaluation protocols evolve (WMT26 changed its human-evaluation protocol wholesale); pin versions and re-evaluate.[2][6]

---

## 6. Conclusion and recommendations — what we should do instead

### 6.1 The core conclusion

The evidence converges on one meta-finding: **there is no single best translation tool, and the winning move is not picking a tool — it is building a pipeline around whichever models fit each job.** No system came first everywhere in WMT26, and the best overall system was itself a multi-model ensemble; the strongest standalone LLM was top-group in only 15 of 23 pairs.[5] Two independent analyses of the 2026 state of play say the same thing in one line each: "orchestration matters more than model brand"[1] and "context beats model choice."[9] Practically, that means investing in context (glossary, translation memory, style guide, document context), automated QA, and model routing — not hunting for the one perfect engine.

### 6.2 Recommended architecture: a layered, model-agnostic pipeline

1. **Context assembly first.** Collect the glossary/termbase, translation memory, style guide and surrounding document context *before* translation. Terminology injection is the single highest-leverage technique documented in 2026: with explicit dictionaries, top systems reached 95%+ terminology success and document-level terminology tasks are near saturation; without them, extraction becomes the bottleneck.[31][32][35]
2. **Route by content type, risk and language pair.** One model per *use case*, not per company: cheap small LLMs for high-volume lower-risk bulk (~$0.20/M characters); Claude-class for brand/marketing nuance; GPT-class for technical/structured content with placeholders; self-hosted models (TranslateGemma 12B/27B, OPUS-MT/LibreTranslate, Tower where its license fits) for privacy-constrained or offline work; the strongest LLM for low-resource pairs, with human-in-the-loop because that is where hallucinations concentrate; SeamlessM4T/Gemini live translation for speech.[1][5][12][16][20][26][30][41]
3. **Translate with document-level awareness.** Whole-document pass when it fits the context window; otherwise chunking with previous-chunk context, or multi-turn decoding with KV-cache reuse; a term ledger plus verify-and-regenerate for terminology-critical documents; agentic repair loops (translate → verify → review → post-edit with locked terms) where quality bar is highest.[32][34][44][46]
4. **Automate QA before humans see anything.** Deterministic checks (placeholders, product terms, numbers, format structure) plus reference-free quality estimation (COMETKiwi-class), optional LLM-as-judge review (GEMBA-MQM style), and MBR candidate selection on high-value content.[31][33][44][48]
5. **Target human review at exceptions and high-stakes content** — legal, medical, financial, brand-critical, and flagged segments — instead of reviewing everything or nothing.[1][21][41]
6. **Feed corrections back** into glossaries and translation memory so the system improves per pair; re-evaluate when models update, because rankings shift between versions.[2][5][34]

### 6.3 Concrete playbooks

**Cost playbook.** Below ~2M characters/month, stay on free tiers (Azure F0; Google's 500k/month credit).[25][26] Above it, run bulk through a small LLM tier (~$0.10–$0.21 per million characters) or self-host; reserve frontier models for the hard 10–20% of content; use batch APIs (~50% off) and caching/translation memory aggressively; revisit self-hosting when volume or privacy makes infrastructure cheaper than per-character fees.[16][20][24][26][34][46]

**Quality playbook.** Test 2–4 candidate engines on a sample of *your own* content with identical context (glossary, TM, style guide, output rules), record the corrections each one needs per language pair, and select per pair and content type — not globally. Probe known weaknesses deliberately: idioms, wordplay, legal and game texts, gender agreement, placeholders, and long-document consistency.[5][9]

**Safety playbook.** Never rely on a single model without a fallback for anomalous output — diverse fallback models can eliminate certain hallucination pathologies, and resampling reverses many; keep humans on any content whose failure has legal, financial, medical or brand consequences.[21][41][42][43]

**Build vs buy.** Buy API access for speed and low ops overhead; self-host open weights for privacy, offline use, or very high volume; and regardless of engine, put your leverage in the orchestration layer (glossary + TM + QA + review), which survives every model swap.[1][5][16][21]

### 6.4 What NOT to do

- **Don't chase a universal "best tool" ranking.** They do not exist; WMT26's own guidance is to test candidates on your content and choose by task, pair, security and cost.[5][9]
- **Don't use naive prompt-only translation for high-stakes content.** Hallucination, omission, overgeneration and refusal failures persist in all models, worst in low-resource and out-of-English directions.[41][42][43]
- **Don't skip terminology and format governance.** That is exactly where the residual errors concentrate (product terms, placeholders, names).[5][31]
- **Don't evaluate on easy benchmarks or commissioned studies.** Sentence-level sets are saturated and vendor claims (e.g. "2× fewer edits") are marketing; use document-level, targeted, and your-own-content tests.[3][7][31]
- **Don't assume human translation is always the gold standard** — in WMT25 the human references themselves were top-cluster in only 6 of 15 evaluated directions; the goal is risk-appropriate quality, not dogma.[7][8]
- **Don't overlook open-weight licenses** (CC-BY-NC for NLLB-200 and Tower; gated Gemma terms for TranslateGemma) before shipping commercially.[16][18][21]

### 6.5 Final word

As of December 2026: general LLMs (Gemini-class and GPT-class) are the strongest general translators in human evaluation and the cheapest per character; small LLMs dominate bulk cost; dedicated engines still dominate speed, predictability and language breadth; open-weight models are the privacy/control/edge option and are getting stronger through distillation (a 12B open model now beats a 27B baseline). The difference between a mediocre and an excellent translation deployment is context, terminology, QA and review design — not the logo on the API. Build the pipeline, measure on your own content, keep a fallback model, and re-test every model generation.[5][13][23][26][41]

---

## 7. Sources

1. Lokalise — What is the best LLM for translation? A comparison of top AI translation models — https://lokalise.com/blog/what-is-the-best-llm-for-translation/
2. Phrase — Best AI Translation Tools in 2026: Tested and Compared — https://phrase.com/blog/posts/machine-translation-tools/
3. Verbi — Best AI Translation Tools in 2026 — https://verbi.io/blog/best-ai-translation-tools
4. ProofreaderPro — DeepL vs GPT-5 vs Gemini 3 vs Claude (Academic Test 2026) — https://proofreaderpro.ai/blog/deepl-vs-gpt4-vs-gemini-academic-translation
5. Lingohub — Best LLM for translation: a comparison of leading models (WMT26 findings, costs) — https://lingohub.com/blog/best-llm-for-translation-a-comparison-of-leading-models
6. Kocmi et al. — Findings of the WMT26 General Machine Translation Shared Task — https://aclanthology.org/2026.wmt-main.48/
7. Kocmi et al. — Findings of the WMT25 General Machine Translation Shared Task: Time to Stop Evaluating on Easy Test Sets — https://aclanthology.org/2025.wmt-1.22.pdf
8. WMT25 findings (full PDF, INRIA HAL mirror) — https://inria.hal.science/hal-05406602v1/file/Findings_of_the_2025_Conference_on_Machine_Translation__WMT25_-2.pdf
9. Localazy — The great LLM translation war, pt. 2: Context beats model choice in 2026 — https://localazy.com/blog/the-great-llm-translation-war-pt-2-2026
10. NLLB Team — Scaling neural machine translation to 200 languages (Nature) — https://www.nature.com/articles/s41586-024-07335-x
11. SEAMLESS Communication Team — Joint speech and text machine translation for up to 100 languages (Nature) — https://www.nature.com/articles/s41586-024-08359-z
12. Meta — SeamlessM4T README (model sizes, language coverage) — https://github.com/facebookresearch/seamless_communication/blob/main/docs/m4t/README.md
13. Google — TranslateGemma: A new family of open translation models (blog) — https://blog.google/innovation-and-ai/technology/developers-tools/translategemma
14. Google — TranslateGemma-12B-IT model card (benchmarks) — https://huggingface.co/google/translategemma-12b-it
15. TranslateGemma Technical Report (arXiv:2601.09012) — https://arxiv.org/abs/2601.09012
16. AI Open Source — TranslateGemma: parameters, license and hardware needs — https://ai-opensource.com/models/translategemma
17. Unbabel — Announcing Tower: An Open Multilingual LLM for Translation-Related Tasks — https://unbabel.com/announcing-tower-an-open-multilingual-llm-for-translation-related-tasks/
18. Smartling — Open-Source Translation LLMs: Models, Licenses, and Fit — https://www.smartling.com/questions/open-source-translation-llms
19. Xu et al. — X-ALMA: Plug & Play Modules and Adaptive Rejection for Quality Translation (arXiv:2410.03115) — https://arxiv.org/abs/2410.03115
20. LibreTranslate community — Translate Documents Locally: LLMs vs LibreTranslate, Measured — https://community.libretranslate.com/t/translate-documents-locally-llms-vs-libretranslate-measured/2418
21. AD VERBUM — Which Self-Hosted MT Fits Regulated US Documents? — https://adverbum.com/post/best-self-hosted-mt
22. WXRKS — 20 Open Source Translation Tools Worth Using in 2026 — https://wxrks.com/blog/open-source-translation-tools
23. Vincent Schmalbach — DeepL vs LLMs for Translation — https://www.vincentschmalbach.com/deepl-vs-llms-for-translation/
24. Verli — Translation APIs in 2026: Pricing and Features (FLORES-200 benchmark) — https://verli.app/blog/choosing-a-translation-api
25. Badilhost — Cloud Translation APIs Compared on Cost (2026) — https://badilhost.com/cloud-translation-apis-for-startups-compared-on-cost/
26. Startupik — App Localization Cost per Language in 2026 (DeepL vs Google vs GPT; Intento figures) — https://startupik.com/app-localization-cost-per-language/
27. Google Cloud — Cloud Translation pricing — https://cloud.google.com/translate/pricing
28. Zandigital — DeepL vs Google Translate vs LLMs: Cost per 100K Words — https://zandigital.in/deepl-google-llm-translation-cost
29. Google — Bringing state-of-the-art Gemini translation capabilities to Google Translate (Dec 2025) — https://blog.google/products-and-platforms/products/search/gemini-capabilities-translation-upgrades/
30. Google — Gemini 2.5 Native Audio upgrade, plus text-to-speech model updates (live speech translation) — https://blog.google/products-and-platforms/products/gemini/gemini-audio-model-updates/
31. WMT26 — Findings of the Terminology Translation Task: The Hard Part is Finding the Terms, Not Using Them — https://aclanthology.org/2026.wmt-main.51.pdf
32. WMT26 — TARL: Terminology-Aware Agentic Repair Loop — https://aclanthology.org/2026.wmt-main.119.pdf
33. WMT26 — CUNI-ÚFAL submission to the Terminology Translation Task — https://aclanthology.org/2026.wmt-main.120.pdf
34. WMT26 — STRA-MT: Deterministic Terminology Control for Document-Level MT — https://aclanthology.org/2026.wmt-main.123.pdf
35. WMT26 — RWS TQM: Translation-Queries-Memory terminology injection — https://aclanthology.org/2026.wmt-main.112.pdf
36. WMT26 — HW-TSC's submissions to the Terminology Translation Shared Task — https://aclanthology.org/2026.wmt-main.115.pdf
37. AMTA 2026 — Translation-CoT: A Human-Inspired Chain-of-Thought Framework for Multilingual LLM Translation — https://aclanthology.org/2026.amta-research.2.pdf
38. EMNLP 2026 — On the value of intermediate reasoning for LLM machine translation (CoT fine-tuning analysis) — https://aclanthology.org/2026.emnlp-main.1302.pdf
39. ACL 2025 — GrammaMT: grammatically-aware prompting for MT (Interlinear Glossed Text) — https://aclanthology.org/2025.acl-long.1447.pdf
40. ACL SRW 2025 — Evaluating prompting strategies for LLM translation — https://aclanthology.org/2025.acl-srw.17.pdf
41. Guerreiro et al. — Hallucinations in Large Multilingual Translation Models (TACL) — https://direct.mit.edu/tacl/article/doi/10.1162/tacl_a_00615/118716/Hallucinations-in-Large-Multilingual-Translation
42. WMT26 — "I'm Sorry, I Can't Translate That": challenge set for refusal, overgeneration and hallucination — https://aclanthology.org/2026.wmt-main.92/
43. Nature HSSC — Evaluating literary translation by LLMs: a multidimensional quality assessment — https://www.nature.com/articles/s41599-026-06868-y
44. Multilingual Contextualization of LLMs for Document-Level MT (DocBlocks; arXiv:2504.12140) — https://arxiv.org/html/2504.12140v2
45. EMNLP 2026 — LOONG: A Human-Like Long Document Translation Agent — https://aclanthology.org/2026.emnlp-main.329.pdf
46. EMNLP 2025 Findings — Source-primed Multi-turn Conversation Helps LLMs Translate Documents — https://aclanthology.org/2025.findings-emnlp.1289/
47. EACL 2026 — Discourse Graph Guided Document Translation with LLMs (TransGraph) — https://aclanthology.org/2026.eacl-long.75.pdf
48. Machine Translate — Metrics (BLEU, COMET, MQM, etc.) — https://machinetranslate.org/metrics
49. LoResMT 2024 — Comparison of open-source NMT systems: LibreTranslate, OPUS-MT, NLLB, mBART50 — https://aclanthology.org/2024.loresmt-1.18.pdf
50. Wu et al. — Efficiently Exploring LLMs for Document-Level MT with In-context Learning (CAP; arXiv:2406.07081) — https://arxiv.org/html/2406.07081

*End of report.*

