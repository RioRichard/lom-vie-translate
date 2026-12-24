# LLM Translation Update — December 2026
## The newest generations: Qwen 3.8 → Qwen 4 and Gemma 4 (open-weight) vs Gemini 3.8 / Gemini 4 (closed)

**What this is.** An update to the December 2026 report *"LLM-Based Translation Tools"* (same directory). It refreshes the parts that aged fastest — the model generations — and adds a Vietnamese-language focus. It covers the newest open-weight families (Qwen 3.8, Qwen 4, Gemma 4) and closed families (Gemini 3.8 Flash, Gemini 4 Argon/Carbon/Neon/Hydrogen), their translation quality, cost and speed, and what it changes for anyone choosing a translation stack. All claims are cited to §8.
**Data date:** December 15, 2026.

---

## 0. Executive summary

1. **Open-weight models are now genuinely competitive translators.** In a 40-system benchmark (27 local, 13 cloud), Gemma 4 31B IT was the highest-scoring local model and **beat DeepL**; on FLORES+, Gemma 4 26B-A4B reaches COMET-22 ≈ 89.2 and Qwen4-35B-A3B ≈ 88.8 — within ~1–2 points of cloud leaders, at zero per-character cost.[13][14]
2. **Qwen4-35B-A3B (Dec 3, 2026; Apache 2.0; 35B total / 3B active; native 1M context) beats its predecessor Qwen3.8-27B on 10 of 12 benchmarks — but it has a multilingual weakness:** roughly 1 in 7 answers in European languages contained a stray Chinese character or wrong-script word in one independent test; a community LoRA (last-layer fix) reportedly eliminates most of it.[7][8][9][11][12]
3. **Gemini 4 is Google's best translating family ever — and still not the overall leader.** MQM means (22 languages): Gemini 4 Carbon 95.89, Neon 95.60, Argon 95.43, Hydrogen 93.87 — versus GPT-6.2 Astra 98.42 and Claude Fable 5.2 at 97.62. Gemini 4's strength is price-performance and context: Carbon records ≈ $2.66 per 100 translations vs Astra's $11.85.[1]
4. **"Newest" ≠ "best" — check the specific version on your languages.** Gemini 4 Hydrogen scores *below* the older Gemini 4 Argon; GPT-6.2 Sol trails GPT-6.1 Sol in 7 of 25 languages; Qwen4 has the script-slip issue. Version upgrades help usually, not always.[1][8]
5. **Vietnamese quality is mid-pack and improvable.** Across 22 models, Vietnamese's median MQM is 96.06 (better than Thai/Japanese; below German/Spanish). Best: GPT-6.2 Astra 98.50; best value: GPT-6.2 Sol 98.38 at ~1/4 the cost. For full compliance (tone, tags, formatting, gender neutrality) in En→Vi, Intento found only two qualifying one-step solutions — Claude Opus 4.8 ($16.82/M chars) and Fable 5.[1][21]
6. **Register/politeness is Vietnamese's hardest problem for LLMs** — naturalness tests show models slipping into wrong pronouns and rude tone; AI judges and human judges disagree on which model sounds most Vietnamese.[22]

---

## 1. Open-weight: the Qwen 3.8 → Qwen 4 line

**Qwen3.8-27B** (Hugging Face, Aug 5, 2026). Dense 27B, Apache 2.0, 262K-token context extensible to 1M, text+image+video. Qwen's main open workhorse of the 3.8 generation.[7]

**Qwen3.8-Flash-Next** (Aug 24, 2026). MoE, 125B total / 6B active (+51B n-gram embeddings), under the Qwen Community License. It previews the Qwen4 architecture: Gated DeltaNet + Qwen Sparse Attention hybrid, Gated Residual, n-gram embedding table, Muon optimizer. Multilingual benchmarks: MGSM 89.33, MMMLU 84.86, INCLUDE 78.40.[7][27]

**Qwen4-35B-A3B** (Dec 3, 2026) — the first open Qwen 4. Apache 2.0. MoE: 35B total, 3B active per token, plus 20B n-gram embedding and 2B MTP; 40 layers, 256 experts; **native 1,048,576-token context**; text, images, video; full-precision weights 113.6 GB / FP8 60.2 GB. Beats Qwen3.8-27B on 10 of 12 benchmarks (biggest gains in agentic/coding), splits 6–6 with the much larger Flash-Next, and writes answers twice as fast at 75% lower cost per task in one test.[7][8][9]

**Qwen4-Max** (Nov 16, 2026) — the closed API flagship: 2.4T total / ~71B active, 1M context, $1.50/M input + $4.50/M output (25% cheaper than Qwen3.8-Max); independent indices put it ahead of its predecessor (Vals 63.20 vs 59.05; Artificial Analysis Intelligence 43 vs 34 at a third of the cost per task).[10]

**Translation evidence for Qwen4-35B-A3B:**
- **FLORES+ (1,012 sentences × 76 directions):** COMET-22 88.76 overall (88.81 En→X, 88.70 X→En), chrF++ ≈ 58–60. It trails Gemma 4 26B-A4B slightly overall (89.19) but *beats* it clearly on English→Baltic languages (89.12 vs 85.60). W4A16 quantization costs only 0.4–0.6 COMET.[13]
- **Multilingual failure modes:** independent testing across 20 languages / 10 scripts (including Vietnamese) documented script slips and quality drops; a small drop-in adapter (~16–97 MB, last-layer only) lifted Euro-MT chrF++ from 60.76 to ≈62.5 and beat Qwen3.8-27B-FP8, Hy-MT3-7B and Tower-Plus-9B on European translation in that study. A second test found ~1 in 7 European-language answers contained a foreign-script slip before the fix.[8][11][12]
- **Reading:** Qwen4-35B-A3B is a strong generalist translator for English-centric and long-context work, and a decent European translator *with* a multilingual adapter; without guardrails it is not yet a drop-in replacement for a dedicated translation model in non-Chinese/English scripts.[8][11]

## 2. Open-weight: Gemma 4

**Release.** April 2, 2026 — Google's most capable open family, and the first Gemma under a fully permissive **Apache 2.0 license**. Five sizes: E2B, E4B, 12B, 26B-A4B (MoE), 31B (dense). Context: 128K (E2B/E4B) to 256K (12B/26B/31B). Multimodal: text, image, video; audio input on E2B/E4B/12B. Trained on 140+ languages, 35+ out of the box. Built from the same research as Gemini 3; the 31B ranks #3 among open models on the Arena text leaderboard and the 26B #6. Thinking mode, function calling, JSON output included.[4][5][6]

**Translation performance (the strongest open evidence yet):**
- **40-system benchmark (Dec 2026):** Gemma 4 31B IT was the best local model overall and beat DeepL; best local choice for Spanish, Brazilian Portuguese and Chinese→English. Cost: ~20 GiB RAM, ~5.5 s/sentence on an M6 MacBook Pro — too slow for some daily use, hence the author's practical shortlist: MoE models (Index-Translate 35B-A3B / Hy-MT2 30B-A3B) for speed, PLaMo 3 Translate 8B or Hy-MT2 7B under 8 GiB, PLaMo 2B / Index-Translate 2B under 4 GiB.[14]
- **FLORES+:** Gemma 4 26B-A4B (BF16) scores COMET-22 89.19 overall (89.57 En→X; 88.80 X→En), chrF++ 60.3 — the best open-weight numbers in that harness. Quantization is kind to it: a mixed INT4/INT8 build loses only 0.06 COMET, while a plain AWQ INT4 build loses 0.41 (significant in 26 of 38 languages).[13]
- **Chinese ↔ Southeast Asia:** in a Kunming University test, Gemma 4 12B beat Qwen3.5-9B on 14 of 14 Chinese↔Southeast-Asian directions on both BLEU and COMET (e.g., Burmese→Chinese 30.88 vs 13.16); the Vietnamese→Chinese gap was under 1 BLEU point (41.56 vs 40.74). Gemma 4 became the base model of Xiaoyu-MT.[20]
- **WMT26:** Gemma 4 31B IT was a *competitive quality evaluator* (top-cluster in the QE task; open-weight Gemma 4 systems were "largely competitive with the strongest proprietary evaluators"); Gemma 4 4B appeared as a translation system in the English→Traditional-Chinese document task; the ReopenAI subtitle system (Hy-MT2-7B + Gemma-4-12B-it) led all five Chinese-source subtitle directions.[20][24][25]
- **Intento (En→Vi):** Google Gemma 4 shortlisted "Top 8 by MetricX" (MetricX 1.16, rank 7 of 42 with auto metrics) — the highest-placed open model for English→Vietnamese.[21]

**Reading:** Gemma 4 is the best open-weight all-rounder for translation as of December 2026, especially on-device; for production, 31B (quality) or 26B-A4B / 12B (balance).

## 3. Closed-weight: Gemini 3.8 Flash and the Gemini 4 family

**The Gemini 4 lineup** (all 1M-token context, text/image/audio/video/PDF input, thinking levels; no open weights):[15][16][17][18]

| Model | Released | Positioning | Price /1M tokens (in/out) | Translation MQM (22 langs)[1] | Recorded $ /100 translations[1] |
|---|---|---|---|---|---|
| Gemini 4 Argon | Oct 13, 2026 | Efficient reasoning | $2→$4 / $10→$20 (Dec 1) | 95.43 (rank 12) | $2.68 |
| Gemini 4 Carbon | Nov 10, 2026 | Strongest reasoning | $2→$4 / $10→$20 (Dec 1) | **95.89** (rank 9) | $2.66 |
| Gemini 4 Hydrogen | Nov 12, 2026 | Fast everyday; only one with free tier | $1.50 / $7.50 | 93.87 (rank 16) | $2.90 |
| Gemini 4 Neon | Nov 18, 2026 | Balanced frontier | $3 / $15 | 95.60 (rank 10) | $7.42 |

Batch/Flex pricing is half; caching is implicit only. Google maps its tiers as Carbon ≈ Claude Fable 5.2 / GPT-6.2 Astra class, Neon ≈ Opus 5.5 / GPT-6.2 Sol, Hydrogen ≈ Sonnet 5.5 / GPT-6.1 Terra. Notably, Google has **no Gemini 4 model at cheap-tier prices** (Hydrogen is ~15× the list price of Haiku/Luna-class models), and Hydrogen is the only one on the free tier.[15][17][18]

**Translation evidence:**
- **Gemini 4 Argon beats Gemini 3.8 Flash and human production on real books.** A 365-page study across 14 source languages (Latin, Greek, Hebrew/Aramaic/Arabic/Persian, Sanskrit/Pali/Chinese, European languages), blind-judged, found Gemini 4 Argon CLI scored 4.57/5 fidelity vs 4.34 for Gemini 3.8 Flash CLI and 4.05 for the published human translations — and reversed the sense of a statement on 11 pages vs 32 (3.8 Flash) and 46 (production). No stratum where it was worse.[19]
- **WMT26:** Gemini 3.1 Pro (the previous generation) was the top-scoring system in English→Korean (83.5), English→Thai (86.2) and tied top in English→Indonesian (83.5); Gemini-based evaluators were the strongest for error-span detection in the QE task. Caution flag: in one Korean localization study, Gemini 3.1 Pro included its reasoning in the translations, making them ~16× the reference length — watch for reasoning leakage in production.[20][24]
- **Gemini 3.8 Flash** is the budget Google option (MQM 92.82, rank 17 of 22; $1.75/100 translations — the cheapest Google model recorded) and was widely used as a production baseline in 2026 studies.[1][19]

**Reading:** Gemini 4 Carbon is the best Google translator for quality-sensitive work at near-budget recorded cost; Neon when reasoning quality matters; Hydrogen for cheap/fast bulk; Argon remains a solid, cheaper efficient-reasoning option. None of them tops the overall translation leaderboard — that is OpenAI/Anthropic territory right now (GPT-6.2 Astra 98.42; Fable 5.2 97.62; GPT-6.2 Sol 97.95 at 1/4 the cost).[1]

## 4. Head-to-head summary table (translation, Nov–Dec 2026 data)

| Model | Weights | Mean MQM (22 langs)[1] | $ /100 translations[1] | Notable translation facts |
|---|---|---|---|---|
| GPT-6.2 Astra | closed | **98.42** | $11.85 | Leader in 18/25 languages; best overall.[1] |
| GPT-6.1 Sol Pro | closed | 98.17 | $10.21 | Leads Spanish, Japanese, Swedish, Hindi.[1] |
| GPT-6.2 Sol | closed | 97.95 | **$2.96** | Best value in top 5; fastest top-7 median (13.3 s).[1] |
| Fable 5.2 (Anthropic) | closed | 97.62 | $20.23 | Best Claude; 1M context; +2.03 over 5.1; best doc floor.[1][2] |
| Gemini 4 Carbon | closed | 95.89 | $2.66 | Best Google; +2.53 below Astra.[1] |
| Gemini 4 Neon | closed | 95.60 | $7.42 | 51.7% output tokens are reasoning; pricey per doc.[1] |
| Gemini 4 Hydrogen | closed | 93.87 | $2.90 | Below older Argon; free tier; reasoning 30.6%.[1] |
| Gemini 3.8 Flash | closed | 92.82 | $1.75 | Budget Google baseline.[1][19] |
| Qwen4-35B-A3B | **open (Apache 2.0)** | n/a (no MQM row) | $0 (self-host) | FLORES+ COMET 88.8; beats Qwen3.8-27B 10/12; script-slip risk.[7][13] |
| Gemma 4 31B IT | **open (Apache 2.0)** | n/a | $0 (self-host) | Best local in 40-system test; > DeepL; ~20 GiB RAM.[14] |
| Gemma 4 26B-A4B | **open (Apache 2.0)** | n/a | $0 | Best open FLORES+ score (89.19); quant-robust.[13] |
| Qwen3.8-27B | open (Apache 2.0) | n/a | $0 | Dense 27B; superseded by Qwen4 but cheaper to run.[7] |

Note: Lingo.dev's MQM rows are AI-judged (22-model judge panel, self-reviews included, ~+2 pt self-bias, top-4 unaffected) — treat as strong signal, not human truth.[1]

## 5. Vietnamese focus (tiếng Việt)

**Where Vietnamese sits (Lingo.dev, Nov 2026; 25 languages):** Vietnamese median across models is **96.06** — mid-table: above Thai (95.91), Japanese (95.88) and Korean (95.35), below German (96.19), French (96.77) and Spanish (97.20). The spread between the best and worst model is moderate (much smaller than Swahili's 48-point gap). For Vietnamese specifically: **GPT-6.2 Astra 98.50** (best; $109 per million source words) vs **GPT-6.2 Sol 98.38 at $27 — a 0.12-point gap for 1/4 the cost**. Muse Ember (Meta) scores 85.06 in Vietnamese, near the bottom of the table. Fable 5.2 improved +1.97 over Fable 5.1 in Vietnamese.[1]

**Full-compliance English→Vietnamese (Intento, Oct 2026).** Intento's benchmark (57 models/engines; Vietnamese offered by 38 of 62 systems; classified high-resource) tested 10 requirements — MQM quality, tone of voice (formal register "quý vị"), HTML tags, Unicode integrity, locale conventions, JSON validity, spacing, gender neutrality. Findings:[21]
- Only **two one-step solutions meet every Basic, Standard and Advanced requirement**: Claude **Opus 4.8** ($16.82/M chars; 13.8 weighted errors/1,000 words; 67 s/1,000 words) and Claude **Fable 5** ($33.56/M; same error rate; 68 s). Both reach 100% gender-neutrality on person-referring sentences without an extra agent.[21]
- **Near-miss but quality-failing:** Gemini 3.5 Flash and Gemini 3.1 Pro Preview meet tone/tags/formatting but average 22.1 weighted errors/1,000 words (limit: 20).[21]
- **Best automatic metrics ≠ compliant:** DeepL Next Gen ranks #1 on COMET-Kiwi and MetricX for Vietnamese but fails general quality, tone of voice, tags and formatting.[21]
- **Real-time solutions all fail quality** (23.4–69.9 weighted errors/1,000 words). If you need sub-2-second En→Vi, you currently trade away the quality bar.[21]

**Naturalness/register (ByLiem, Nov 2026; open-weight models).** For "what would a Vietnamese person actually say" in a situation (60 everyday prompts, 3 criteria: meaning, attitude, naturalness): AI judges ranked **Nemotron 3 Ultra #1** (3.61/5) with gpt-oss-120b and Qwen3.8-27B behind; blind human raters chose **gpt-oss-120b #1** (56.4% win rate) and ranked Nemotron 3 Ultra last (39.1%). AI-human agreement was 61.5% overall (80.6% on clear-cut gaps). Qwen3.8-27B showed register failures in Vietnamese (e.g., a response rated 1.17/5 for using rude pronouns "mày/tao" in a friendly context). Gemma 4 31B could not be tested (provider overload). Takeaway: **pronoun choice and politeness register are where LLMs most often fail in Vietnamese** — include tone guidance and review in any VI workflow.[22]

**Other Vietnamese data points:** WMT26 included Czech→Vietnamese among its 23 directions — GPT-5.5 scored 89.5 cESA, and human post-editing scored 90.6 (vs 87.4 translating from scratch); i.e., for Czech→Vi, post-editing machine output was the strongest approach. The VIVID benchmark (LREC 2026) documents a Vietnamese figurative-language gap (idioms, cultural expressions) in current models. In the Chinese↔Southeast-Asia test, Vietnamese→Chinese was near-parity between Gemma 4 12B and Qwen3.5-9B (41.56 vs 40.74 BLEU).[20][23]

**Practical Vietnamese shortlist (Dec 2026):**
- Max quality: **GPT-6.2 Astra** (98.50 VI) — expensive; use for high-stakes only.
- Best value: **GPT-6.2 Sol** (98.38 VI at ~$27/M words) — the default recommendation for volume work.
- Google ecosystem: **Gemini 4 Carbon** (best Google MQM; ~$2.66/100 translations).
- Full-compliance workflows: **Claude Opus 4.8** (only solution family meeting all En→Vi requirements in Intento's test).
- Self-hosted: **Gemma 4 31B IT** (best open local) or **Gemma 4 12B/26B-A4B**; add a Vietnamese glossary and register instructions; watch Qwen4's script slips if you use it for VI.

## 6. Efficiency updates (cost & speed)

- **Cost per quality point is collapsing.** In 20 of 25 languages, a model within 0.5 MQM points of the top scorer costs a third or less; Vietnamese: Astra $109 vs Sol $27 per million source words for 0.12 points.[1]
- **WMT26 test-set costs (July 2026 prices):** Gemini 3.1 Pro $251.70; GPT-5.5 $133.50; DeepSeek V4 Pro $41.50; Tiny Aya Global $3.90 — the same ~60× spread seen in the main report persists.[20]
- **Gemini 4 price change:** Carbon and Argon doubled to $4/$20 per 1M tokens on Dec 1, 2026; Hydrogen keeps a free tier; batch = half price.[15][17]
- **Local speed/memory (M6 MacBook, 32 GiB):** Hy-MT2 7B: 1.54 s/sentence, 6.55 GiB; Hy-MT2 30B-A3B (MoE): 0.83 s, 18.49 GiB; Index-Translate 9B: 1.56 s, 11.62 GiB; Index-Translate 35B-A3B preview: 0.96 s, 18.37 GiB. A translation-specialist 7B matches a general 31B on COMET at 1/3 the memory and 3.5× the speed — small specialists saturate around 2–8B parameters.[14]
- **Quantization:** Gemma 4 handles INT4 well (mixed build: −0.06 COMET); Qwen4 W4A16 loses 0.4–0.6.[13]
- **Reasoning doesn't help translation** (Lingo: correlation −0.34 between reasoning-token share and score); several new models (Gemini 4 Neon 51.7%, Hydrogen 30.6%) burn large output budgets on reasoning even when asked for minimal — cost you pay without quality return.[1]

## 7. What changes in our recommendations (delta to the main report)

1. **Upgrade the open-weight tier:** Gemma 4 (31B/26B-A4B/12B) and the Qwen4 generation are now credible self-hosted translators, not just privacy fallbacks — Gemma 4 31B beats DeepL in independent testing. For laptops: Gemma 4 31B for quality; Hy-MT2/PLaMo/Index-Translate small specialists for speed/memory.[13][14]
2. **Keep "newest ≠ best" as a rule:** A/B the exact new version on your languages (GPT-6.2 Sol regressed in 7 languages; Gemini 4 Hydrogen below Argon; Qwen4 multilingual slips). Never adopt a version bump without a matched test.[1][8]
3. **For Vietnamese:** default to GPT-6.2 Sol (value) / GPT-6.2 Astra (max quality) / Gemini 4 Carbon (Google); use Claude Opus 4.8-class for full-compliance pipelines; invest in a Vietnamese glossary + register guide (đại từ nhân xưng) because politeness/pronoun failures are the top LLM weakness in VI; self-host Gemma 4 for privacy.[1][21][22]
4. **Pipeline advice unchanged, now cheaper:** context assembly → best-fit model → automated QA → targeted human review. The new generation makes step 2 (model choice) cheaper and more local, but steps 1 and 3 still decide outcomes — accuracy errors remain 41% of all flagged errors even in the best models.[1][5]
5. **Watch the specialists:** Hy-MT3 (Tencent, Nov 2026) expanded to 102 languages with large self-reported error reductions; PLaMo 3 and Index-Translate are strong on Asian pairs. Re-test them each quarter.[14][20]

---

## 8. Sources

1. Lingo.dev — LLM Translation Benchmark, Edition 2 (22 models, 25 languages incl. Vietnamese; Nov 2026 data) — https://lingo.dev/en/benchmarks/llm-translation-quality-edition-2
2. Slator — Lingo.dev Benchmark: Pricier LLMs Not Always Best Translators — https://slator.com/lingo-dev-llm-translation-benchmark
3. Lingo.dev — LLM Translation Benchmark, Edition 1 (Oct 2026) — https://lingo.dev/en/benchmarks/llm-translation-edition-1
4. Google — Gemma 4: Our most capable open models to date (Apr 2, 2026) — https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/
5. Google — Gemma 4 model card (sizes, context, languages, audio) — https://gemma.ai/models/gemma-4/model-card/
6. Hugging Face — Welcome Gemma 4: Frontier multimodal intelligence on device — https://huggingface.co/blog/gemma4
7. ClaudeGPT.si — Qwen 4 vs 3.8: specs, benchmarks and license compared — https://claudegpt.si/news/qwen-4-vs-qwen-3-8
8. Entrim — Qwen 4 35B-A3B vs Qwen 3.8 27B: 75% cheaper per task, one catch — https://entrim.ai/blog/qwen-4-35b-a3b-vs-qwen-3-8-27b
9. GLM5.app — Qwen 4 vs Qwen 3.8: Replace 27B or Flash-Next? — https://glm5.app/blog/qwen-4-vs-qwen-3-8
10. DataStudios — Qwen4-Max vs Qwen3.8-Max: Pricing, Benchmarks and Cost per Task — https://datastudios.org/post/qwen4-max-vs-qwen3-8-max-comparison
11. Rhein Industries — Qwen4-35B-A3B Global Multilingual Policy study (20 languages, 10 scripts) — https://github.com/Rhein-Industries/qwen4-multilingual-policy-study
12. Rhein Industries — Qwen4-35B-A3B-EuroPolyglot adapter card — https://huggingface.co/RheinIndustries/Qwen4-35B-A3B-EuroPolyglot-QSA-Shared-PLE
13. darkaIO — FLORES+ translation results for Gemma 4 quantizations and Qwen4 — https://huggingface.co/datasets/darkaIO/flores-plus-translation-eval
14. Towards Data Science — I Tested 40 Translation Systems. Local LLMs Kept Up Until the Hard Cases (Dec 11, 2026) — https://towardsdatascience.com/i-tested-40-translation-systems-local-llms-kept-up-until-the-hard-cases/
15. HoneyHive — Gemini 4 models (Carbon/Neon/Hydrogen/Argon specs, prices, free tier) — https://www.honeyhive.ai/learn/gemini-4
16. Google — Introducing Gemini 4 Neon — https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/
17. Abuango — Choosing Between Gemini 4 Hydrogen, Neon, Carbon and Argon — https://abuango.me/blog/choosing-between-gemini-4-models/
18. Plotly — Gemini 4 Neon vs Carbon vs Hydrogen vs Claude and GPT Tiers (2026) — https://plotly.com/blog/gemini-4-neon-vs-carbon-vs-hydrogen/
19. SourceLibrary — Gemini 4 Argon as a translator: 365-page set vs 3.8 Flash CLI and production (Oct 15, 2026) — https://github.com/Embassy-of-the-Free-Mind/sourcelibrary-v2/issues/6750
20. 1-StopAsia — AI Translation for Asian Languages: 2026 research brief (WMT26 directions, Kunming test, Hy-MT3, costs) — https://www.1stopasia.com/blog/wp-content/uploads/articles-download/1-StopAsia-Research-Asian-languages-and-AI-Translation.pdf
21. Intento — English to Vietnamese AI translation quality, cost and speed (2026) — https://inten.to/state-of-translation-automation/languages/english-to-vietnamese-translation.html
22. ByLiem — Model AI nào nói tiếng Việt tự nhiên nhất: Vietnamese AI Benchmark (Nov 19, 2026) — https://byliem.com/ai-models/vietnamese
23. LREC 2026 — VIVID: A Culturally Grounded Benchmark Exposing the Figurative Language Gap in Vietnamese NLP — https://aclanthology.org/2026.lrec-1.422.pdf
24. WMT26 — Findings of the Shared Task on Automated Translation Quality Evaluation Systems — https://aclanthology.org/2026.wmt-main.49.pdf
25. WMT26 — Findings of the General Machine Translation Shared Task — https://aclanthology.org/2026.wmt-main.48.pdf
26. Zenodo — MQM Quality Evaluation of TranslateGemma (Feb 2026) — https://doi.org/10.5281/zenodo.19046448
27. DataCamp — Qwen3.8-Flash-Next: Features, Benchmarks, and Pricing — https://datacamp.com/blog/qwen3-8-flash-next

*End of update. Companion files: main report `llm-translation-tools-report.md`; Vietnamese version of this update: `update-2026-12-newest-models.vi.md`.*
