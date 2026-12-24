# Character Address (Xưng hô) & Character Names — CN / EN / JP → Vietnamese
## Deep-dive techniques report: how practitioners and researchers solve relationship-based address and name translation for long-form content

**What this is.** A third report in this container, building on `translation-techniques-openweight.md`. It zooms into the two continuity problems that break CN/EN/JP→VN translations more than anything else: **(1) how each character addresses every other character depending on their relationship**, and **(2) how character names are translated and kept stable**. It is technique-focused (no model comparisons — Gemma 4 / Qwen-class serving is assumed from the companion reports), research-only, and written so our tools can be built from it. All claims cited to §8.

**Scope note.** "People" here = the practitioner toolchains (novel-translation pipelines, manga/scanlation teams, game localization) *and* the research literature (WMT26, yakuwarigo studies, Hán-Nôm scholarship). Evidence is strongest for CN→VI and JP→VI; EN→VI is covered by the WMT26 dyadic-profiles work.

**Data date:** December 2026.

---

## 0. Executive summary

1. **Address is the single hardest layer in VI translation because the source underspecifies it and Vietnamese cannot leave it unspecified.** English has one "you"; Japanese *drops* subjects and pronouns; modern Chinese uses neutral 我/你/他. Vietnamese requires choosing a kinship/status pair for every utterance. The research quantifies the gap: on targeted EN→VI pronoun translation, even coreference-aware models scored **18.50% accuracy** (baseline 12.71%) — "even with context, most targeted pronouns were translated incorrectly".[7]
2. **The standard practitioner solution is a xưng-hô matrix: speaker × listener × situation, built once and enforced across the whole work.** Every serious toolchain uses a variant: `XungHo.md` (rows = speaker, cols = listener, cell = `Xưng\Hô`),[3] `xung-ho.md` with per-situation columns (daily / intimate / tense / in front of outsiders),[4] or per-character-pair learning with **pronoun-drift alerts** when the same pair drifts between chapters.[6]
3. **Relationship metadata measurably changes appropriateness judgments.** In WMT26's EN→VI experiment, all 20 Gemini translations generated with sender–recipient profiles were judged appropriate under the intended relationship vs only 4 after role reversal (p ≈ 6×10⁻⁵); side-by-side comparisons favored profile-generated translations 41/44. Without profiles, translations were *acceptable* but not *relationship-fitted*.[7]
4. **For Japanese, first-person pronouns are character identity (yakuwarigo).** 俺 ore / 僕 boku / 私 watashi / わたくし watakushi / わし washi mark character types; flattening them all to "tôi" erases who is speaking.[1][2][10][11] Character voice must be mapped to a Vietnamese self-reference set, and honorific milestones — especially **yobisute** (dropping `-san` to call by given name) — must be staged so later scenes land.[2]
5. **For Chinese, address has genre layers**: 为师/你(您) for master–disciple (为师→"tôi" is the classic failure),[1] kinship extension 叔叔/阿姨/哥哥/姐姐 used for non-relatives,[29][30] 师兄/师姐→sư huynh/sư tỷ,[29] and the cổ trang register ta/ngươi vs modern anh/em — plus a Vietnamese scholarly tradition for rendering 尔/汝→ngươi/con and 子→tiên sinh/thầy/ông.[27][31][32]
6. **Keigo → VI strategy: drop the forms, keep the politeness level** — express it through pronoun choice + particles (ạ, dạ, thưa, vâng) + formal lexicon, tracking who speaks to whom *about* whom (uchi/soto).[34][35] Prompts should carry explicit role context (e.g., "junior employee → senior manager; humble for own actions, honorific for boss's").[34]
7. **Names: three different conventions, one rule — lock on first appearance, never change.** CN→VI: **Hán-Việt readings are the standard** for Chinese fiction/history (林风→Lâm Phong, 李小龙→Lý Tiểu Long, 赵云→Triệu Vân).[24][25][26] JP→VI: **keep romaji** — family-name-first, no diacritics, one romanization style chosen once (Sato *or* Satou, never both); converting Japanese kanji names to Hán-Việt is the most common mistake (田中→"Điền Trung" ✗).[22][23] EN→VI: keep as-is.[3]
8. **Engineering patterns that make both problems tractable**: name/term tables with per-entry policies (locked / preferred / contextual),[39][41] relevant-subset injection per chunk,[40][41] placeholder protection of names before translation,[42] character-gender metadata injected everywhere so pronouns stay correct where the source omits the subject,[41] drift scans + versioned retrofits for relationship changes,[6][39] and style/register profiles per character (narratorVoice, dialogue, register weights).[39]

---

## 1. The two problems, precisely

### 1.1 Why address is harder than vocabulary

Vietnamese person reference is an integrated relational system of pronouns, kin terms, names, titles and zero reference; choices depend on age, status, closeness, stance and activity — and the two directions of a pair need not mirror each other.[7] Consequences:

- **Every utterance needs a choice** that the source language may not encode. English "you" hides it; Japanese hides the subject; Chinese 你/您 is only two levels.
- **The choice is relational, not lexical.** The same English "I" is "tôi", "anh", "em", "con", "ta", "tớ", "tao"… depending on who speaks to whom.[9]
- **It evolves.** Early-cold relationships become intimate; a yobisute moment changes address permanently.[2][4]
- **It is the thing readers notice.** A master who calls his disciple "bạn" for 400 chapters "kills the relationship from chapter one" — the remembered scene (the master passing on his sword art) lands wrong even if every sentence is fluent.[1]

### 1.2 Why names break

- **CN names are readable two ways** (Hán-Việt vs pinyin) and each character of a name can map to several Hán characters with different meanings; a choice made in ch.1 must hold for ch.400.[25][26]
- **JP names have multiple readings** (same kanji read several ways), romanization varies (Shō / Sho / Shou / Shoh all "correct"), and furigana may be the only source of the true reading.[22][40]
- **CJK names look like ordinary words** — a name meaning "forest" + "wind" can get translated literally instead of transliterated.[40]
- **Name forms are also address forms** — nicknames, surname+honorific, title+name, bare given name. Flattening them flattens relationships ("A Nghiễn" only from one childhood friend; "Cố Lão" from villagers vs "Cố sư phụ" from his disciple).[2][24][40]

### 1.3 What "solved" looks like

A translation is address-correct when (a) each utterance's address fits the intended relationship (verified by role-reversal or native judgment),[7] (b) the same pair keeps the same addressing rules unless the story changes them, (c) milestone shifts (yobisute, "let's drop the formalities", status changes) are staged and preserved,[2] and (d) names use one approved form each, with context-appropriate variants (nickname/title) allowed only where the source uses them.[3][39]

---

## 2. Character address: how practitioners actually do it

### 2.1 The xưng-hô matrix (the workhorse technique)

The pattern, standardized across toolchains: a **two-dimensional table, rows = speaker, columns = listener, cell = `Xưng\Hô`** (self-reference \ how they address the other), with explicit rules:[3]

- Determine the relationship type first (family, friends, enemies, strangers, superior/subordinate).[3]
- Enforce **reciprocity logic**: if A calls B "chị", B calls A "em"; check symmetry explicitly.[3]
- **Update the matrix the moment a new character appears**; never let a pair run un-decided.[3]
- Map the source's neutral pronouns (I/you/he/she/they) to *specific* address per character pair — that mapping is the matrix.[3]

Chatbot design uses the same enforcement logic in miniature: explicit switch rules, and address never changes mid-conversation unless the other side changes first.[8]

Example (adapted from the toolchain's own format):[3]

| Speaker \ Listener | An | Stepmother |
|---|---|---|
| An | – | Con / Dì |
| Stepmother | Mẹ / Con | – |

| Speaker \ Listener | Chị A | Em B |
|---|---|---|
| Chị A | – | Chị / Em |
| Em B | Em / Chị | – |

### 2.2 Situational variants (one pair, several registers)

A pair is not one cell — it is a small set of situation-specific cells. The book-translation guide builds `xung-ho.md` with **per-situation columns**: thường ngày (daily), thân mật (intimate), lúc căng thẳng (tense), trước mặt người ngoài (in front of outsiders), with rows like:[4]

| Người nói | Người nghe | Tình huống | Xưng, gọi |
|---|---|---|---|
| Elizabeth | Darcy | đầu truyện, lạnh nhạt | tôi, ngài |
| Elizabeth | Jane | chị em thân thiết | em, chị |
| Mrs. Bennet | các con | thường ngày | mẹ, các con |

This handles the fact that even a fixed relationship varies by mood/audience — and matches the Vietnamese reality that choices express closeness, distance or respect and can temporarily downplay hierarchy.[7]

### 2.3 Character sheets feed the matrix

Toolchains keep a character file alongside the matrix: who is who, relationships, and voice notes (personality, verbal tics 口癖, preferred self-reference).[4][17] In manga pipelines this is a Character Profile (tên, xưng hô, tính cách, khẩu ngữ) + a Style Guide (how honorifics/units are handled series-wide).[17][18] The matrix is the enforcement view; the character sheet is the source of truth.

### 2.4 Japanese: yakuwarigo → Vietnamese voice mapping

Japanese writes the relationship *into the speech*: first-person pronoun, second-person choice, sentence-final particles, keigo level all index age/gender/class/personality (Kinsui's *yakuwarigo*, "role language", the recognizable speech patterns audiences associate with character types).[10][11][16] Practical mapping for JP→VI:

| JP self-ref | Character signal | VI voice direction (choose a consistent set) |
|---|---|---|
| 俺 ore | rough/casual male | "tao/tớ" with peers, "anh" to juniors; NEVER "tôi" in casual scenes |
| 僕 boku | mild/young male | "tớ/mình", softer than ore; "em" to seniors |
| 私 watashi | neutral/polite, adult | "tôi/em" per relationship; default formal |
| わたくし watakushi | high-class lady, very formal | "tôi" + deferential address (ngài, quý…) |
| わし washi | elderly/scholar | "lão/ta" or "tôi" + elder particles |
| あたし atashi | casual female | "tớ/mình" |
| 自分/我輩 etc. | stylized | map to genre register (ta/ngươi, bổn…) |

Notes from the sources: the same character may switch pronouns by scene (a commander uses watashi officially, ore among friends; another character switches watashi/ore/kimi by goal) — the mapping must be per-character, not per-pronoun, and the *switches* are characterization.[13][14] Failure mode: translating both わたくし and 俺 as "tôi" and both あなた and お前 as "bạn" flattens a Duke's daughter and a mercenary into the same voice — "cover the names and you can't tell who's speaking".[2]

**Honorifics and milestones.** -san/-kun/-chan/-sama/-senpai encode distance; the craft decision is *series-wide*: keep Japanese suffixes (school settings), convert to Vietnamese address (anh/chị/em/cô/chú/bác), or keep -sama only for extreme formality/fantasy.[2][17][19][20] Whatever you choose must preserve the **yobisute turning point** — if the translation drops "-san" from chapter 1, the chapter-80 scene where the heroine asks to drop the suffix and be called by given name has no meaning left.[2] Community debate exists (thuần Việt vs keeping -san); the decision itself matters less than applying it consistently and keeping milestones.[19]

### 2.5 Chinese: address layers and genre register

- **Master–disciple layer**: 为师 ("this master") is a self-reference; translating it as generic "tôi" and 你 as "bạn" flattens the hierarchy — the translation should use a teacher-appropriate self-reference (e.g., "vi sư"/"ta" in cổ trang register) and address the disciple appropriately ("đồ nhi", "ngươi" in contexts where superior→subordinate 你 is "ngươi").[1]
- **Kinship extension**: Chinese uses kinship terms for non-relatives (叔叔/阿姨 for any parent-aged person, 哥哥/姐姐 for slightly older) — mirroring Vietnamese chú/cô/anh/chị usage; but the boundaries don't align 1:1 (Chinese splits 伯伯 vs 叔叔 by father's age and 舅舅/阿姨 by maternal side; Vietnamese "bác" spans more).[28][29][30] Include a mapping table in the glossary: 叔叔→chú, 伯伯→bác, 姑姑→cô, 舅舅→cậu, 阿姨→dì, with usage notes for strangers.[29][30]
- **Sect/school terms**: 师兄/师姐→sư huynh/sư tỷ (with reciprocal xưng), 师叔/师伯/师父→sư thúc/sư bá/sư phụ — locked terms, not translated ad hoc.[24][29]
- **Genre register is a global switch**: cổ trang/tiên hiệp/kiếm hiệp use ta–ngươi, huynh–đệ, tỷ–muội (with the famous "quirky" rule: don't mix a Western-style name with huynh/đệ address unless the story is deliberately cross-cultural);[31][32] modern/đô thị uses anh–em/tôi–bạn; huyền huyễn/linh dị sometimes use ta–ngươi for the supernatural layer specifically.[32]
- **Scholarly tradition**: Hán-Nôm scholarship on translating second-person pronouns documents the direction of travel — from Chinese's abstract 我/你/他 to Vietnamese's detailed, expressive system; classical 尔/汝→ngươi/con/nhà ngươi, 子→tiên sinh/thầy/ông; surname+title (张老师→thầy Trương, 王先生→ông Vương) is a stable, easy pattern.[27]

### 2.6 English: inference and explicit profiles

English "you" is underspecified; the translator must infer from context, and English wording *does* carry cues (titles, register, request form) — "missing explicit roles should not be treated as an absence of relationship cues".[7] The research-grade technique: **dyadic profiles** — state sender, recipient and relationship in the prompt/record. In the WMT26 experiment (30 workplace requests; junior→manager / manager→junior / peer):[7]

- Profiles didn't improve plain *acceptability* (translations were already acceptable) — but role-reversal judging showed profile-generated translations fit the *intended* relationship (20/20 vs 4/20 when relationships were swapped) and side-by-side preference was 41/44.
- Vietnamese role-play research (cited in that paper): equal-power speakers use imperatives more; lower→higher requests use query-preparatory forms; address terms and modal particles (ạ, dạ) are common — all things the translation should mirror.[7]

Practical implication: capture relationship metadata wherever the work allows (character sheets for fiction; sender/recipient fields for business text), and when it's absent, infer and *write down* the inferred dyad (it becomes part of the matrix).

### 2.7 Keigo → Vietnamese: keep the level, drop the forms

Documented strategy for JP→VI:[34][36]

1. Determine who speaks to whom *about* whom (speaker/subject/listener); keigo depends on all three (uchi/soto: don't use honorifics for your own boss when speaking to an outsider).[34][35][37]
2. Drop the morphology; **keep the politeness level** — express via: pronoun pair (tôi/em/cháu ↔ anh/chị/bác/ông/bà), particles (thưa, ạ, vâng, dạ), and formal lexicon (xin, được, mong, kính mời).[34][38]
3. Watch baito/manual keigo errors (e.g., お待ちどおさま → "để anh/chị đợi lâu rồi ạ" without apology is wrong; the apology is the point).[34]
4. Prompt pattern used in practice: state the scenario and the level explicitly — e.g., "Email from junior employee to senior manager: use humble forms for own actions, honorific for boss's".[34] For our tools, this becomes a per-pair keigo field in the address matrix.

### 2.8 Consistency engineering (what separates tools from chat)

- **Drift detection**: scan translated chapters for the same character pair using different address forms; flag for review ("pronoun drift alert").[6]
- **Anchor freezing**: freeze terminology/address anchors per translation wave so parallel chunks can't diverge; record entity aliases and candidate relationships with evidence.[39]
- **Versioned retrofits**: when a relationship changes (or a decision was wrong), apply an audited, rollback-capable change across the affected blocks rather than re-translating everything; allow one entity to have *different renderings over different block ranges* with explicit overlap rules (this is how "Cố Lão" for villagers and "Cố sư phụ" for the disciple coexist).[39]
- **Late-relationship corrections**: the book guide's step — every few chapters, re-scan the translated directory to unify divergent choices — is the manual version of the same idea.[4]

---

## 3. Character names: how practitioners actually do it

### 3.1 The name table (every toolchain has one)

The `TenRieng.md` pattern: a table of **every proper noun** — characters, places, organizations, special items, techniques — with `source | target | note`; decisions are made at first appearance and "tuyệt đối không đổi giữa chừng" (never change mid-way).[3][5] The richer schemas add: kind (name/place/technique/title), aliases, do-not-translate flags, character gender, and a **policy** field:[39][40][41]

- `locked` — validator requires this exact rendering in every block containing the source form (use for confirmed proper names).[39][41]
- `preferred` — default; guides the model without freezing every context.[39]
- `contextual` — supplies a rendering + note without a literal lock (use for **titles, honorifics, and forms of address that must change with syntax**).[39]

Example note text that carries the intent: "Use 执政官 as an official title; direct address may become 阁下 when Chinese context requires it."[39] The note field "matters more than it looks" — "do not translate the meaning", "keep family-name-first" teach the model *why*, so it handles unseen variants.[40]

### 3.2 Reading conventions by source language

**CN → VI: Hán-Việt readings (the standard).** Chinese fiction and history are conventionally rendered with Sino-Vietnamese readings: 李小龙→Lý Tiểu Long, 毛泽东→Mao Trạch Đông, 赵云→Triệu Vân, 诸葛亮→Gia Cát Lượng, 曹操→Tào Tháo.[25][26] Novel pipelines follow the same rule per-book (林风→Lâm Phong; 林砚→Lâm Nghiễn noted as "giữ âm Hán Việt" — keep the Sino-Vietnamese reading).[24][31] Practical notes:

- One name often has **several Hán characters with different meanings**; choose once, lock it, note the reasoning.[25][26]
- Homophone caution: prefer characters with positive/neutral meanings; avoid accidentally negative readings.[25]
- The alternative (pinyin, e.g., Li Yunlong) is used for modern/international contexts but is *not* the fiction convention in Vietnamese.[25]
- Mixed layers are normal and expected: name (Hán-Việt) + address form (sư huynh/sư phụ) + genre terms (山门→sơn môn, 炼气期→Luyện Khí kỳ).[24][31][49]

**JP → VI: keep romaji, decide the style once.** The convention for Japanese names in Vietnamese texts: romaji **without diacritics**, **family-name-first** ("Umezawa Heikichi"), consistent across the whole book; the character profile may record the kanji for identification, but the translation uses the romanized form.[21][22] The five romanization rules Vietnamese references converge on:[22][23]

1. Capitalize each part, keep family–given order for Vietnamese texts (Tanaka Tarou; *not* Tarou Tanaka).[22][23]
2. Long vowels: don't invent diacritics; pick one of — keep ou/oo (Satou), shorten to o (Sato), or macron (Satō) — and **note the choice**.[22][23]
3. ん before b/m/p → m (Hepburn: Namba, Shimbun).[23]
4. Sokuon っ → double the next consonant (Hokkaido, Sapporo).[23]
5. Furigana in the source is authoritative for the reading; OCR must capture it.[21][40]

**The classic mistake**: translating Japanese names into Hán-Việt instead of romanizing — 田中 as "Điền Trung" ✗, 佐藤 as "Trợ Đằng" ✗, 鈴木 as "Linh Mộc" ✗; correct: Tanaka, Sato, Suzuki.[22] (This is the *opposite* of the CN convention — the two rules must not bleed into each other.) Katakana names for foreign characters romanize as written; keep them as one form.

**EN → VI: keep as-is.** English names pass through unchanged (Alice, Bob); famous place names may be translated when a conventional Vietnamese form exists (Wonderland→Xứ sở thần tiên).[3]

### 3.3 The pipeline mechanics that keep names stable

1. **Extraction pass** (before translation): scan the chapter/book for proper nouns; optionally LLM-assisted ("use model to read names" runs slower but better); output goes to a **review queue** — not straight into the glossary.[6][40]
2. **Human decides**: reading scheme (Hán-Việt form, romaji style), capitalization, order, title handling; approve once.[3][4][24]
3. **Promotion on repetition**: a name appearing in 3+ chapters gets locked; one-off readings stay contextual (they may be OCR errors).[40]
4. **Injection per chunk**: only the terms actually present in the current chunk enter the prompt (token-efficient; long irrelevant lists reduce reliability); longest-first matching avoids false hits inside longer words.[40][41][43] Format as a mandatory block:
   ```text
   # GLOSSARY — REQUIRED TRANSLATIONS
   MANDATORY: use these EXACT translations whenever the source term appears.
   - 李凡青 -> Li Fanqing  [character]
   - 铁宗 -> Iron Sect  [organization]
   ```
   [41]
5. **Placeholder protection**: replace extracted names with placeholder tokens (e.g., `__ENT_001__`), translate the text, translate the name list separately against the glossary, restore — prevents "John" becoming "Jon" mid-book.[42]
6. **Post-check**: diff source terms vs translated terms; retry/flag mismatches (mind false positives: a legitimately-used pronoun instead of the name is not a miss).[40]
7. **Drift scan + retrofit**: cross-chapter scan for name variants (Li Fanqing / Li Fan Qing / Lee Fanqing / Li Fan-qing — the documented drift set); fix retroactively with versioned edits.[6][39][41]

### 3.4 Name forms as address (nicknames, titles, honorifics)

Names and address are one system. Documented patterns:

- **Nickname restriction**: 阿砚→"A Nghiễn" is used *only* by the childhood friend — the note must say so, and the validator should flag it appearing elsewhere.[24]
- **Title vs name+title**: 顾师父→"Cố sư phụ" (title+name kept), *not* "thầy Cố"; and the same person is "Cố Lão" to villagers — same entity, two renderings by block/context (the `contextual` policy + per-range renderings).[24][39]
- **Surname+honorific milestones**: "Takahashi-san" → later "Aoi" (yobisute) is a plot beat; the glossary should record both forms with a chapter/stage condition.[2]
- **Name-as-pronoun**: Vietnamese (like Japanese) allows self-reference by name; keep it where the source does, because it signals character (children, artists, certain personalities).[24]
- **Kinship+name**: "chú Lý", "dì Vương" mirror 李叔叔/王阿姨 — a natural mapping for CN→VI.[30]

### 3.5 Genre and register profiles (a series-wide decision)

Register is decided per series/genre and encoded as a **style profile**, not per-chunk improvisation: fields like `register`, `narratorVoice`, `dialogue` (plus typography) exist exactly for this.[39] Vietnamese toolchains expose genre presets (tiên hiệp, ngôn tình, light novel, trinh thám) because each has a conventional voice.[24][33] A notable open-model example: **HachimiMT-60-QT** is a CN→VI translation model specialized for the **"cổ trang" convert-novel register** (ta, ngươi, hắn, nàng, tỷ tỷ, ca ca…) that "keeps one voice from start to end of the chapter", trained on 3,143 sentences covering 861 terminology cells (internet slang, idioms, kinship terms like 姨父/妯娌) with independent QC (3.6% error).[31] Two lessons: (a) register is trainable and worth baking into a specialist if we translate one genre at volume; (b) even then, the term/name tables remain the enforcement layer.

---

## 4. What the research adds (evidence review)

1. **Dyadic profiles (WMT26, EN→VI)** — the only controlled experiment we found on relationship metadata: 30 workplace requests × 2 models (Gemini 3.5 Flash; SEA-LION, an open model) × Base/Dyad/Swapped conditions, two native annotators + adjudicator. Results: role-reversal test 20/20 vs 4/20; side-by-side 41/44 favored Dyad; RQ1 (acceptability) no significant difference. **Takeaway for tools**: relationship metadata's value shows up in *fit* testing, so our QA must include role-reversal or fit-specific judgment, not just fluency/adequacy.[7]
2. **Pronoun accuracy research (cited in the same paper)**: 18.50% vs 12.71% on targeted EN→VI pronouns — evidence that implicit coreference is not enough; explicit rules/profiles are required.[7]
3. **Yakuwarigo scholarship**: Kinsui's framework; analyses showing characters switch pronouns by scene and goal; gender/age/occupation indexicality; the EN→JP direction shows how role language gets *assigned* to characters — for VI we are assigning an equivalent voice system.[10][11][12][13][14][15]
4. **Hán-Nôm scholarship (2009)**: the systematic description of translating second-person pronouns from Chinese to Vietnamese (ngươi/con/nhà ngươi; tiên sinh/thầy/ông) — a reminder that this problem has a centuries-old craft layer our rules should imitate.[27]
5. **Gender ambiguity**: written Chinese distinguishes 他/她/它 but all are pronounced tā; challenge sets exist to measure bias when translating genderless→gendered forms; MT tends to default to the most frequent gendered form when context is absent; gender-inclusive MT work says preserve ambiguity where the source is ambiguous.[46][47][48] For fiction: carry character gender in metadata (inject everywhere, like the gender field that "stays correct even where the source omits the subject"[41]); for ambiguous/unknown, choose the least-marked option and flag.
6. **Toolchain convergence**: independent projects (FolioLoom, Wenyi, Qwen Novel Studio, TranslateBooksWithLLMs, noveltrans, peterslab's glossary layer, the Vietnamese Claude-Code guide) independently arrived at the same architecture: extraction pass → review/lock → per-chunk relevant-subset injection → validators → drift scans → retrofits.[4][6][39][40][41][42][45]

---

## 5. Implementation blueprint (for our tools)

> Design only — research output. This is the layer our translation tool should add on top of the techniques report's pipeline.

### 5.1 Data model

**Character card (`characters.jsonl`)**
```json
{"id": "ch-003", "source_names": ["林砚"], "target_name": "Lâm Nghiễn",
 "name_policy": "locked", "reading": "han_viet", "gender": "male",
 "aliases": [{"source": "阿砚", "target": "A Nghiễn", "policy": "contextual",
              "note": "only used by Tô Thanh La (ch-004); never by others"}],
 "voice": {"self_ref_default": "ta", "register": "cổ trang",
           "notes": "calm; formal with elders"}}
```

**Address rule (`address_matrix.jsonl`)** — one record per (pair × stage × situation):
```json
{"speaker": "ch-003", "listener": "ch-010", "stage": "early", "situation": "daily",
 "self_ref": "tôi", "address": "ngài", "particles": [],
 "note": "cold; Elizabeth→Darcy at the start"}
```

**Relationship milestone (`events.jsonl`)** — makes yobisute-style shifts explicit:
```json
{"chapter": 80, "type": "address_shift", "pair": ["ch-001", "ch-002"],
 "from": {"self": "tớ", "addr": "Takahashi-san"},
 "to": {"self": "tớ", "addr": "Aoi"},
 "note": "yobisute moment — preserve the switch; earlier chapters must NOT use 'Aoi'"}
```

### 5.2 Pipeline integration (delta to the techniques-report pipeline)

1. **Pass-1 (analysis)**: extract characters, names/terms, honorific usage, first-person pronoun cues (JP), relationship hints; record with evidence; send to review queue.[6][40][44]
2. **Human review**: approve name readings + romanization style; build/fix the address matrix (start from genre defaults); approve milestones.
3. **Freeze**: lock anchors per wave (names, key address pairs) so parallel chunks cannot diverge.[39]
4. **Per-segment translation**: detect which characters speak/appear (speaker attribution — yakuwarigo cues and context), inject: relevant name/term subset + address rules for the detected pairs + voice notes + the previous dialogue context window (settled dialogue context carried between windows).[39][40][41]
5. **Validate**: run the address/name validators (§5.4) + drift scan per batch.[6][39]
6. **Retrofit**: on relationship change or decision fix, versioned edit over affected ranges, rollback-capable.[39]

### 5.3 Prompt patterns (concrete)

**Address block** (format; content comes from the matrix):
```text
# XƯNG HÔ — ADDRESS RULES (follow exactly)
Format: [speaker → listener | situation]: self-reference / how they address
- Lâm Nghiễn → Tô Thanh La (daily, close): "ta" / "A Nghiễn"   (nickname only from her)
- Tô Thanh La → Lâm Nghiễn (daily, close): "muội" / "A Nghiễn"
- Cố sư phụ → Lâm Nghiễn (teaching): self "vi sư" / "đồ nhi"    (never generic "tôi"/"bạn")
- Elizabeth → Darcy (early, cold): "tôi" / "ngài"
- Elizabeth → Jane (sisters): "em" / "chị"
- Conan → Akai (formal, respectful): "cháu" / "chú"             (inferred from context)
```

**Role/level instruction for keigo-style content** (documented pattern):[34]
```text
Context: email from a junior employee to a senior manager.
Use humble forms for the writer's own actions; honorific forms for the manager's.
Vietnamese: express politeness through pronouns (em/anh), particles (ạ, dạ, vâng),
and formal lexicon (kính, mong, xin phép) — not literal calques.
```

**Mandatory name block** (per chunk, relevant subset only):[41]
```text
# GLOSSARY — REQUIRED TRANSLATIONS
MANDATORY: use these EXACT forms. Do NOT paraphrase or invent alternatives.
- 林砚 -> Lâm Nghiễn  [character]  (Sino-Vietnamese reading; never "Lin Yan")
- 阿砚 -> A Nghiễn    [alias, contextual] (only Tô Thanh La uses this)
- 师兄 -> sư huynh    [address]   (xưng: đệ when the junior speaks)
- 炼气期 -> Luyện Khí kỳ [term]
```

### 5.4 Validators (the checks that make it hold)

| Check | Rule | Source pattern |
|---|---|---|
| Reciprocity | A→B "chị/em" ⇒ B→A "em/chị"; ta↔ngươi; tôi↔ngài; con↔cha/mẹ; sư huynh↔(xưng) đệ | matrix symmetry[3] |
| Stage/milestone | No post-milestone address before its chapter ("Aoi" forbidden before ch.80; "-san" must exist before it's dropped) | yobisute staging[2][4] |
| Nickname scope | Restricted aliases ("A Nghiễn") only from approved speakers | alias notes[24][39] |
| Name form | Locked names appear exactly; drift variants (Lee Fanqing etc.) flagged | glossary checks[40][41] |
| Gender agreement | 3rd-person pronouns match character gender (anh ấy/cô ấy) even where source omits | gender injection[41][46] |
| Particles | Respectful registers carry ạ/dạ/thưa where the style guide requires | VI politeness marking[7][34][50] |
| Register purity | No ta/ngươi bleeding into modern dialogue (and vice versa) unless flagged | genre profiles[31][32][39] |
| Placeholder integrity | Name tokens restored exactly (set diff) | placeholder protection[42] |

### 5.5 Evaluation

- **Role-reversal test** (from the WMT26 protocol): judge the same translated dialogue under the intended relationship and under a reversed one; the gap measures relationship fit.[7]
- **Milestone preservation check**: confirm the yobisute/address-shift scenes read as turning points (native review on those chapters specifically).[2]
- **Drift metrics**: % of character pairs with >1 address form per stage; % of name variants per locked name.[6][40]
- **Native-speaker appropriateness rating** on a sampled dialogue set (the WMT26 method: acceptability vs appropriateness, two annotators + adjudicator).[7]

---

## 6. Pitfalls checklist

1. Flattening every self-reference to "tôi" and every address to "bạn" — the 400-chapter master/disciple failure.[1][2]
2. Dropping honorifics/suffixes at chapter 1 → later yobisute scenes lose their payoff.[2]
3. Mixing address systems: Western given name + huynh/đệ without in-story reason; "thầy Cố" where convention keeps "Cố sư phụ".[24][32]
4. Converting Japanese names to Hán-Việt (Điền Trung for 田中) — the most common JP→VI name error.[22]
5. Romanization drift (Sho/Shou/Shō; Satou/Sato mixed) — pick one and note it.[22][23][40]
6. Name drift across chunks (Li Fanqing variants; Lâm Nghiễn vs Lin Yan) — prevented by locked glossary + per-chunk injection + post-checks.[40][41]
7. Flat glossary flattening nickname/full-name distinctions — needs contextual policy + block ranges.[39][40]
8. Forgetting the retrieval step: a name/rule not injected is never applied; keep per-chunk subsetting *plus* completeness checks.[40][41]
9. Gender defaults: translating genderless pronouns (他/她 tā, English "they") to the most frequent gendered form; carry character gender and flag ambiguity.[46][47][48]
10. Matrix rot: new characters added mid-book without matrix updates; stale rules applied after relationships change (fix: milestones + retrofits).[3][4][39]
11. False-positive validators: a legitimately-used pronoun instead of a repeated name is not a miss.[40]
12. Register bleed: ta/ngươi in modern scenes, or anh/em in cổ trang narration.[31][32]

---

## 7. Open questions

- **Speaker attribution** for JP→VI remains the weakest link (zero subjects + VN needing explicit address): yakuwarigo cues help, but a dedicated attribution pass with human fallback is likely needed for dense dialogue.[9][13]
- **Automated appropriateness scoring** for address: current metrics (COMET/xCOMET) don't measure relationship fit; the role-reversal protocol is the best available proxy and is expensive.[7]
- **How much to keep vs convert** honorifics remains a community-norm decision per series; tooling should make it a one-time setting with milestone awareness, not a per-chapter choice.[2][19]

---

## 8. Sources

1. NovelVerba — Chọn cách xưng hô theo quan hệ nhân vật khi dịch truyện Trung (为师/你 failures; master–disciple) — https://novelverba.com/vi/xung-ho-khi-dich-truyen
2. NovelVerba — Kính ngữ và đại từ tiếng Nhật khi dịch Light Novel: -san, senpai, Ore, Boku (voice flattening; yobisute milestone) — https://novelverba.com/vi/kinh-ngu-va-dai-tu-tieng-nhat-khi-dich-light-novel
3. ClawHub — vn-translate "Dịch Truyện": TenRieng.md + XungHo.md matrix workflow — https://clawhub.ai/kaibazax-dev/vn-translate
4. Tour du Monde — [hướng dẫn] Dịch sách bằng AI: nhan-vat.md, xung-ho.md with situation columns; cross-chapter consistency pass — https://www.tourdumonde5continents.com/huong-dan-dich-sach-bang-ai-claude-code-thay-vi-chatgpt-de-ban-dich-hay-mach-lac-tu-dau-den-cuoi
5. 4vn — Dịch truyện & sách sang tiếng Việt bằng AI (term locking; genre xưng hô; one-time confirmation) — https://4vn.eu/
6. Qurm18/qwen — Qwen Novel Studio (xưng hô per character pair; pronoun drift alert; inconsistency scan; glossary CSV) — https://github.com/Qurm18/qwen
7. WMT26 — Evaluating Pragmatic Appropriateness in English–Vietnamese MT with Dyadic Profiles (Huang & Tsai) — https://aclanthology.org/2026.wmt-main.16.pdf
8. claude.vn — System Prompt tiếng Việt cho Chatbot: xưng hô rules, switching logic — https://claude.vn/articles/system-prompt-ti%E1%BA%BFng-vi%E1%BB%87t-cho-chatbot-x%E1%BB%AD-ly-x%C6%B0ng-ho-gi%E1%BB%8Dng-di%E1%BB%87u-va-van-hoa
9. Reddit r/LightNovels — How do you identify who is speaking? (VI pronoun inventory; yakuwarigo as speaker ID) — https://reddit.com/r/LightNovels/comments/jsx2sn/how_do_you_identify_who_is_speaking
10. Andrej Zone — When 'I' Isn't Just 'I' (watashi/boku/ore; yakuwarigo) — https://andrej-zone.com/blog/translating-japanese-pronouns
11. Wikipedia — Yakuwarigo (role language; translation problems) — https://en.wikipedia.org/wiki/Yakuwarigo
12. Unihongo — Yakuwarigo: Why Characters in Fiction Speak Strangely (costume table) — https://unihongo.com/japanese-role-language-yakuwarigo
13. Lund University — Who Did You Say You Were (yakuwarigo analysis; character pronoun switching; gendered features) — https://lup.lub.lu.se/luur/download?fileOId=8891361&func=downloadFile&recordOId=8891360
14. Dalarna University — Yakuwarigo in translation: Howl's Moving Castle (EN→JP) — https://du.diva-portal.org/smash/get/diva2:1638738/FULLTEXT01.pdf
15. Japanese with Anime — First Person Pronouns (ore/boku/watashi/watakushi/atashi/oira/ora) — https://japanesewithanime.com/2016/08/first-person-pronouns.html
16. LingoSive — Học tiếng Nhật qua anime: yakuwarigo in Vietnamese — https://lingosive.com/vi/blog/hoc-tieng-nhat-qua-anime
17. SachTiengNhat100 — Cách dịch truyện tranh tiếng Nhật (Character Profile + Style Guide; san/kun/chan/sama policy) — https://sachtiengnhat100.com/blogs/tin-khuyen-mai/cach-dich-truyen-tranh-tieng-nhat
18. idichthuat — Lưu ý khi dịch thuật truyện Manga (xưng hô/kính ngữ conversion; 3 content layers) — https://idichthuat.com/kinh-nghiem-dich-thuat-truyen-manga
19. kenhsinhvien — Rocketeam thread (Conan: kun/san → anh/chị/cô/chú; community debate; inference examples) — https://kenhsinhvien.vn/rocketeam/page-3
20. Văn VN — Senpai là gì (senpai/sensei/sama meanings) — https://vanvn.net/senpai-la-gi
21. LemonFM — Dịch truyện tiếng Nhật bằng AI (romaji no diacritics; family-first; kanji in profiles; xưng hô per relationship stage; furigana) — https://lemonfm.vn/dich-truyen-tieng-nhat
22. SachTiengNhat100 — Chuyển tên tiếng Nhật sang tiếng Việt (5 rules; Sato/Satou; "Điền Trung" mistakes) — https://www.sachtiengnhat100.com/blogs/tin-khuyen-mai/chuyen-ten-tieng-nhat-sang-tieng-viet/
23. SachTiengNhat100 — Cách phiên âm tên tiếng Nhật (Hepburn; chōon options; family-name-first for VN texts) — https://www.sachtiengnhat100.com/blogs/tin-khuyen-mai/cach-phien-am-ten-tieng-nhat/
24. NovelVerba — Dịch web novel sang tiếng Việt (name table: Lâm Nghiễn, Cố sư phụ, Vụ Thê Thôn; "Cố Lão" vs "Cố sư phụ"; genre presets) — https://novelverba.com/vi
25. Tiếng Trung Bí Đỏ — Dịch tên sang tiếng Trung (methods; Hán-Việt for Chinese names; pinyin alternative) — https://tiengtrungbido.vn/dich-ten-sang-tieng-trung
26. PREP EDU — 100 nhân vật nổi tiếng Trung Quốc (Hán-Việt name table: Tào Tháo, Gia Cát Lượng, Quan Vũ…) — https://prepedu.com/vi/blog/100-nhan-vat-noi-tieng-trung-quoc-va-viet-nam-tieng-trung
27. Tạp chí Hán Nôm (2009) — Chuyển dịch đại từ nhân xưng ngôi thứ hai Hán-Việt (ngươi/con/nhà ngươi; tiên sinh/thầy/ông; surname+title) — https://hannom.vass.gov.vn/nghien-cuu-van-ban/chuyen-dich-dai-tu-nhan-xung-ngoi-thu-hai-han-viet-tap-chi-han-nom-so-1-92-2009-tr-52-58-506347
28. VietLingo — Xưng hô tiếng Việt và tiếng Trung: hướng dẫn đối chiếu hai chiều — https://vietlingo.com/blog/vi/vietnamese-vs-chinese-address-forms
29. Tự Học Tiếng Trung — Xưng hô trong gia đình (叔叔/伯伯/姑姑/舅舅/阿姨; 师兄→sư huynh; 师叔/师伯) — https://tuhoctiengtrung.vn/tu-vung-tieng-trung-chu-de-xung-ho-trong-gia-dinh
30. Nomto — Gia đình tiếng Trung (bác/chú/cô/cậu/dì mapping; kinship for strangers) — https://nomto.app/vi/hsk/articles/gia-dinh-tieng-trung
31. HachimiMT-60-QT — cổ trang CN→VI translation model (ta/ngươi register; 861 terminology cells; QC) — https://huggingface.co/ngocdang83/HachimiMT-60-QT/blob/main/README_vi.md
32. Facebook — Truyện Dịch Confession: address rules for ancient/huyền huyễn fiction (con/cha; ta–ngươi by rule lists) — https://www.facebook.com/truyendichconfession/posts/1502352505269384/
33. Fandom — Thuật Ngữ Võ Hiệp (wuxia term glossary: Cửu Thiên, Thái Hư, Bách Hội…) — https://tan-tac-long-ho-mon.fandom.com/vi/wiki/Thu%E1%BA%ADt_Ng%E1%BB%AF_V%C3%B5_Hi%E1%BB%87p
34. SachTiengNhat100 — Bản dịch và giải thích ngữ pháp tiếng Nhật: keigo translation strategy + prompt example — https://www.sachtiengnhat100.com/blogs/tin-khuyen-mai/ban-dich-va-giai-thich-ngu-phap-tieng-nhat/
35. Corodomo — Giao tiếp tiếng Nhật công sở: keigo, uchi/soto rules — https://corodomo.com/blogs/giao-tiep-tieng-nhat-cong-so-keigo-horenso-va-mau-cau-CLYpxlKq
36. Sevenam — Dịch tiếng Nhật sang tiếng Việt (hidden subjects; keigo tone; MTPE) — https://sevenam.vn/dich-tieng-nhat-sang-tieng-viet
37. STI Vietnam — Kính ngữ biểu hiện lịch sự của tiếng Nhật và tương đương trong tiếng Việt (academic) — https://sti.vista.gov.vn/publication/kinh-ngu-bieu-hien-lich-su-cua-tieng-nhat-va-tuong-duong-trong-tieng-viet-MzQwOTA3
38. Manfenyufa — Keigo converter (5 types per 敬語の指針 2007) — https://ja.manfenyufa.com/vi/tools/keigo-converter
39. FolioLoom — Continuity-aware long-form translation engine (locked/preferred/contextual policies; per-block-range renderings; freeze anchors; style profiles; versioned retrofits) — https://github.com/daanaagua/FolioLoom
40. Peterslab (DEV) — Keeping Character Names Consistent Across 200 Chapters: a glossary layer (problems; notes; growth; limits) — https://dev.to/peterslab/keeping-character-names-consistent-across-200-chapters-a-glossary-layer-for-llm-translation-o4k
41. hydropix/TranslateBooksWithLLMs — GLOSSARY.md (per-chunk injection; character gender; mandatory block format) — https://github.com/hydropix/TranslateBooksWithLLMs/blob/main/docs/GLOSSARY.md
42. YuBing-link/noveltrans — Entity consistency pipeline (SHA-256 placeholders; separate entity translation) — https://github.com/YuBing-link/noveltrans
43. Jacob Gong (DEV) — Translating Full Books with LLMs: chunking strategy (running glossary; summaries; caps) — https://dev.to/jacob_gong/translating-full-books-with-llms-our-chunking-strategy-for-long-form-context-2o5h
44. darkautism/ai-novel-translation — Pass 1 analysis + cumulative glossary pipeline — https://github.com/darkautism/ai-novel-translation
45. Wenyi — Translation workflow (glossary authoritative for names; reviewer requests; prescan digests) — https://bigdawnghost.github.io/wenyi/guide/pipeline.html
46. GITT 2026 — A Chinese Challenge Set to Assess Gender Bias in Automated Translation (他/她/它 tā) — https://aclanthology.org/2026.gitt-1.8.pdf
47. Apple ML Research — Improving How Machine Translations Handle Grammatical Gender Ambiguity — https://machinelearning.apple.com/research/gender-alternatives
48. arXiv 2506.15676 — Gender-Neutral Machine Translation Strategies in Practice — https://arxiv.org/html/2506.15676v1
49. Sourman-dev (GitHub Gist) — Prompt dịch truyện bằng AI (VN style rules; name consistency) — https://gist.github.com/sourman-dev/1f8bc4876a5a300105ec657231fbfb30
50. Microsoft — Vietnamese Localization Style Guide (pronoun rules; avoid gendered pronouns in generic references) — https://download.microsoft.com/download/b/f/e/bfecb1b4-21ab-48fd-a48c-c2471b026f8f/vie-vnm-StyleGuide.pdf

*End of report. Companion files: `llm-translation-tools-report.md`, `update-2026-12-newest-models.md` (+ `.vi.md`), `translation-techniques-openweight.md`.*
