# Game-Text Integrity & Localization Domain Contract

This document defines the non-negotiable domain invariants for localizing ***Legend of Mortal*** (*Hoạt Hiệp Truyện*) from **Chinese (Simplified)** (`ChineseSimplified`) to **Vietnamese**. Every code change in `src/` and `tool/` must preserve these contracts.

---

## 1. UTF-8 & JSON Serialization Mandate

Vietnamese diacritics (e.g., `Triệu Hoạt`, `Đường Mặc Linh`, `Ngụy Cúc`) and Simplified Chinese source strings (e.g., `赵活`, `唐默铃`) are corrupted or rendered unreadable if serialized with platform-default encodings or ASCII-escaped JSON (`\uXXXX`).

- **File I/O:** Always pass `encoding="utf-8"` explicitly to `open()`, `aiofiles.open()`, `Path.read_text()`, `Path.write_text()`, and `logging.FileHandler()`. Never rely on the OS locale default.
- **Atomic Persistence:** All JSON/TXT outputs (per-file translations, `translation_details.json`, `translation_pairs.txt`, `failed_entries.json`, incremental `checkpoint.json`, glossaries, `story_flowchart.json`, `relationship_matrix.json`, Unity extraction JSON/patch scripts, and tool outputs) are written through `src/utils.py` atomic helpers (`atomic_write_text` / `atomic_write_json` / async variants) using a sibling temp file, `fsync`, `os.replace`, permission preservation, and error cleanup so a crash or failed write never leaves a truncated target or stray `.tmp` file. Targeted `--retry-failed` updates preserve successful translations/pairs and keep failed retries uncached and recorded; checkpoints record only successful entries and retain incomplete/failed files for `--resume` recovery.
- **JSON Serialization:** Always pass `ensure_ascii=False` to `json.dump()` and `json.dumps()`. Tests explicitly assert `"\\u" not in raw_json` for `story_flowchart.json` and `relationship_matrix.json`.
- **Line-Break Encoding Contract:**
  - Inside per-file JSON outputs (`<output_dir>/json/*.json`) and in-memory `translation_pairs`, store **real** `\r` and `\n` characters (`postprocess_text(..., for_json=True)`).
  - Inside plain-text pair files (`translation_pairs.txt`, `glossary.txt`), escape `\r` and `\n` to literal `\r` and `\n` (`postprocess_text(..., for_json=False)` / `_escape_txt_field`) so every `original=translated` record occupies a single line.

---

## 2. Preserved Game Markup, Placeholders & `SPECIAL_CHARS`

*Legend of Mortal* embeds Unity/LeanLocalization format tokens, line-break markers, and punctuation-only lines directly inside dialogue and UI strings. Corrupting or translating any token can break in-game string formatting or crash UI panels.

### 2.1 `SPECIAL_CHARS` Short-Circuit List (`src/utils.py`)

When an entry's stripped text matches any exact item in `SPECIAL_CHARS`, `process_entry` returns it **verbatim** (incrementing `run_stats["special_chars"]`), never calls the LLM, and glossary extraction (`_should_skip_candidate` in `src/glossary.py`) excludes it:

| Token | Meaning / Role in Game | Handling |
| --- | --- | --- |
| `？？？` | Full-width unknown speaker / mystery text | Short-circuited verbatim; excluded from glossary |
| `???` | Half-width unknown speaker / mystery text | Short-circuited verbatim; excluded from glossary |
| `{{title}}` | Double-brace dynamic title placeholder | Short-circuited verbatim; excluded from glossary |
| `[{{0}}]` | Bracketed double-brace format placeholder | Short-circuited verbatim; excluded from glossary |
| `[{0}]` | Bracketed single-brace format placeholder | Short-circuited verbatim; excluded from glossary |
| `[|]` | Encoded carriage return (`\r`) marker | Short-circuited verbatim; decoded back to `\r` in postprocess |
| `[||]` | Encoded line feed (`\n`) marker | Short-circuited verbatim; decoded back to `\n` in postprocess |
| `……。` | CJK ellipsis + full stop (silent beat) | Short-circuited verbatim; excluded from glossary |
| `……！` | CJK ellipsis + exclamation (silent shock) | Short-circuited verbatim; excluded from glossary |

### 2.2 Inline Markup & Placeholder Preservation Rules

Strings containing inline game tokens **must** retain every token verbatim in the translated Vietnamese output:

| Token / Pattern | Example in Game Text | Preservation Rule |
| --- | --- | --- |
| `\r`, `\n`, `\r\n` | `师兄\n请留步` | Converted to `[|]` / `[||]` by `preprocess_text()` before prompting, then restored to `\r` / `\n` by `postprocess_text(for_json=True)`. |
| `[|]`, `[||]` | `你好，少侠！[|]请留步。` | Passed through untouched by `preprocess_text()`; decoded to `\r`/`\n` by `postprocess_text()`. Must never be dropped or altered by prompts. |
| `{{0:N0}}`, `{{1:N0}}` | `捅人伤害+{{0:N0}}  骰子+{{1:N0}}` | Numeric format specifiers; preserve exact double braces, index, and format code (`Đâm người gây thương tích +{{0:N0}}  Xúc xắc +{{1:N0}}`). |
| `{0:N0}`, `{0:0}` | `+{0:N0}` / `{0:0}` | Single-brace numeric format specifiers; preserve exact braces and specifier. |
| `{title}`, `{{title}}` | `{title}` / `{{title}}` | Dynamic character/item title injection tokens; preserve verbatim. Any glossary candidate containing `{title}` or `{{title}}` is skipped by `_should_skip_candidate()`. |
| `[{0}]`, `[{{0}}]` | `[{0}]` / `[{{0}}]` | Dynamic indexed bracket placeholders; preserve verbatim. |
| Pure numbers / punctuation | `12345`, `……。` | `_should_skip_candidate()` strips `{+...+}` placeholders and skips any glossary candidate containing no Unicode letters (`unicodedata.category(ch).startswith("L")`). |

### 2.3 Post-Processing Cleanup (`postprocess_text` in `src/utils.py`)

`postprocess_text()` cleans common LLM formatting artifacts without touching game placeholders:
- Strips leading/trailing whitespace.
- Removes Markdown bold markers (`**`) and accidental Vietnamese preamble (`"Đây là bản dịch:\n"`).
- Collapses double newlines (`\n\n` -> `\n` and `\\n\\n` -> `\\n`).
- Restores `[|]` -> `\r` and `[||]` -> `\n` (or escapes `\r`/`\n` to literal `\\r`/`\\n` when `for_json=False`).

---

## 3. Vietnamese Wuxia Tone & *Xưng Hô* (Pronoun) Principles

### 3.1 Historical Wuxia Register (`src/utils.py`)

Prompts (`START_PROMPT`, `STORY_CONTEXT_PROMPT`, `RULES_PROMPT`, `build_glossary_term_prompt`) enforce the localization style for *Legend of Mortal*:

- **Setting:** Late Song Dynasty wuxia/historical China (*kiếm hiệp cổ trang triều Tống*). Protagonist is **Triệu Hoạt** (`赵活`), an outer-sect disciple of **Đường Môn** (`唐门`).
- **Proper Nouns & Hán-Việt:** Character names, titles, sects, martial arts, and locations use consistent Hán-Việt capitalization (e.g., `Đường Môn`, `Đường Bố Y`, `Hạ Hầu Lan`, `Huyền Thiết Kiếm Phổ`, `Không Động`).
- **Natural Literary Style:** Prefer idiomatic Vietnamese expressions and poetic phrasing over literal word-for-word calques (e.g., `天下寂寥事，与君阔别时` -> `Nhân gian buồn hiu quạnh, khi xa cách cố nhân`).
- **Short UI / Combat Verbs (1–2 chars):** Translate short labels as actions/states rather than nouns when appropriate (e.g., `整装` -> `chuẩn bị`, not `toàn bộ vũ khí`).
- **Clean Output Contract:** Plain text only, zero explanations, zero residual Chinese characters.

### 3.2 Dynamic *Xưng Hô* via `RelationshipMatrix` (`src/relationship_matrix.py`)

Vietnamese pronouns shift dramatically based on seniority, sect hierarchy, affection, and betrayal. `src/relationship_matrix.py` encodes these rules as structured `PronounRule` objects (`stage_id`, `self_pronoun`, `target_pronoun`, `third_person`, `tone`, `notes`):

- **7 Built-in Archetypes (`DEFAULT_ARCHETYPES`):** `default`, `disciple`, `master`, `friend`, `lover`, `enemy`, `betrayed`.
- **Curated Key Pairs (`_curated_pair_specs`):** Covers major relationships (e.g., `player <-> master`, `player <-> brother1..4`, `player <-> sister/sister1`, `player <-> girl1/girl2/girl4/girl5/girl6/girl7/girl8/girl9`, `player <-> special3/special999/special102/special103`, plus key Đường Môn and Diệp family inter-character pairs). Notably, `girl6` (Hạ Hầu Lan) is Triệu Hoạt's master at Không Động (`đệ tử` / `sư phụ` by default, shifting through `lover`, `betrayed`, `enemy` stages).
- **Stage Resolution Precedence (`RelationshipMatrix.resolve_pair`):**
  1. Exact `script_id#branch_path` entry in `pair.script_stage_map` (when `branch_path != "main"`)
  2. `script_id` entry in `pair.script_stage_map`
  3. Case-insensitive stage keyword match inside `branch_path` (e.g., `"enemy"` in `"route_enemy/Ch_Fight#1"`)
  4. Fallback to `pair.default` (and variant ID lookup such as `girl6_2 -> girl6` when exact pair IDs are absent)
- **Context-Aware Improve Rule (`CONTEXT_AWARE_IMPROVE_RULE_PROMPT`):** In `improve` mode, whenever `story_context` is non-empty, Rule 9 instructs the LLM to **strictly prioritize** the injected Story Flowchart & Relationship Matrix over the raw translation's pronouns and actively fix wrong *xưng hô* from the raw draft.
- **Context-Safe Caching (`src/file_processor.py`):** Story-contextual lines cache under per-file `{Name}::{Original}` keys (`contextual_pairs`) and never share bare `original_text` cache hits across speakers/scenes, preventing a line like `"走吧。"` from reusing the wrong pronoun across characters. Incremental checkpoints preserve this isolation by storing shared caches separately from per-file `Cache.Contextual` `{Name}::{Original}` maps, and never record failed entries as completed or cached during `--resume` recovery.

> **Research Note:** For external literature on target-language vs. English prompt framing, prompt-language inertia, and Vietnamese localization instruction design (candidate ideas for future prompt iterations, not yet implemented verbatim), see [Prompt Language Guidance](../research/prompt-language-guidance.md).

---

## 4. Anonymous Character & Curated Identity Safeguards

Many story scripts use temporary masked/unnamed placeholders (`？？？`, `蒙面人`) before a character's identity is revealed, or reuse base character IDs with variant suffixes (`player_xxx`, `girl6_2`). Three coordinated safeguards prevent identity corruption across `src/story_flowchart.py`, `src/glossary.py`, and `src/relationship_matrix.py`:

### 4.1 `ANONYMOUS_CHARACTER_NAMES` (`src/story_flowchart.py`)

```python
ANONYMOUS_CHARACTER_NAMES: frozenset[str] = frozenset(
    {"？？？", "???", "蒙面人", "少女", "玄衣少年", "斗笠人", "商人", ""}
)
```

- **Glossary Candidate Extraction (`_should_skip_candidate`):** Any candidate whose stripped Chinese text is in `ANONYMOUS_CHARACTER_NAMES` is skipped so generic labels never pollute `glossary.json`.
- **Flowchart & Matrix Character Sync (`resolve_character_vi_name`):** When syncing `vi_name` into `story_flowchart.json` and `relationship_matrix.json`:
  - First checks exact key matches (`Character/{char_id}`, `CombatCharacter/Name/{char_id}`).
  - Falls back to `original_to_translated.get(zh_name)` **only if** `zh_name not in ANONYMOUS_CHARACTER_NAMES`.
  - Rejects any resolved value that is empty, equal to `zh_name`, or itself in `ANONYMOUS_CHARACTER_NAMES`.
  - This guarantees that even if a user-provided glossary contains a bogus `"？？？": "..."` mapping, anonymous character records remain clean (`vi_name == ""`).

### 4.2 `CURATED_CHARACTERS` & Variant ID Guards

`CURATED_CHARACTERS` in `src/story_flowchart.py` defines canonical Vietnamese names, genders, and traits for 39 core characters (including `player`, `master`, `brother1..4`, `sister`/`sister1`, `girl1..9` except `girl3`, `special*` major NPCs, and `narrative`).

- **During Flowchart Extraction (`_resolve_curated_base`):**
  - Exact `char_id` matches return the curated record.
  - If `zh_name in ANONYMOUS_CHARACTER_NAMES`, variant fallback is blocked (`return None`).
  - Variant IDs (`<base_id>_<suffix>`) inherit `CURATED_CHARACTERS[base_id]` (excluding `narrative`; `player_*` maps to `player`).
- **During Glossary Auto-Sync (`_match_curated_character` in `src/glossary.py`):**
  - Immediately returns `None` if `curr_orig in ANONYMOUS_CHARACTER_NAMES` or `cid == "narrative"`.
  - Checks `curated_base_zh` so an exact or variant ID (`<base_id>_<suffix>`) only reuses the curated Vietnamese name when its Simplified Chinese `Original` text matches the base character's canonical Chinese name (`curr_orig == base_zh`). This prevents a distinct NPC sharing a variant prefix from silently inheriting the wrong curated name.

---

## 5. Unity 2020.3.49f1 (SerializedFile v22) Binary Invariants

`src/unity_assets.py` reads and repacks *Legend of Mortal*'s Unity 2020.3.49f1 asset files directly without UABEA. Any bug in binary alignment or offset accounting can crash the Unity runtime, so the parser and repacker enforce strict invariants:

| Invariant | Implementation (`src/unity_assets.py`) | Failure Mode Guarded |
| --- | --- | --- |
| **Header & Format Validation** | `parse_serialized_file()` requires `len(raw) >= 48`, `version == 22`, `endian == 0` (little-endian data), `has_type_tree == 0`, valid NUL-terminated `unity_version`, and bounds-checked `data_offset`, `file_size`, `table_end <= data_offset`, and object `[abs_start, abs_end) <= len(raw)`. | Prevents parsing corrupted, truncated, or incompatible Unity versions. |
| **4-Byte Alignment (Strings & Table)** | `_align4(n) = (n + 3) & ~3`. Every serialized string is packed as `<I` UTF-8 byte length + UTF-8 bytes + `0..3` zero padding bytes (`_pack_aligned_string`). The object table starts at `_align4(p)`. | Unity's `BinaryReader` aligns every string field and table start to 4-byte boundaries; misaligned bytes corrupt every subsequent field. |
| **8-Byte Object Payload Alignment** | `_rebuild_serialized_file()` pads `data_buf` to 8-byte boundaries (`(8 - len(data_buf) % 8) % 8`) before each object (`i > 0`) and updates `new_byte_start`, `byte_size`, and `new_file_size` in the header and object table. | Maintains Unity v22 object data alignment when translated Vietnamese strings differ in byte length from Chinese originals. |
| **`LEAN_CSV_SIG` & Preceding Language** | Locates the 28-byte `LEAN_CSV_SIG` (`" = "`, `"\\n"`, `" // "`, flags) and scans backward in 4-byte words (`_extract_preceding_language`) verifying NUL pad bytes and printable UTF-8 language string. | Prevents false-positive signature matches inside arbitrary MonoBehaviour payloads. |
| **Strict Trailing-Byte Rejection** | After reading `entry_count` `(Name, Text)` pairs, `parse_lean_language_csv()` asserts `p == len(obj_bytes)`; any unconsumed trailing bytes raise `ValueError`. | Catches schema drift or extra Unity MonoBehaviour fields before repacking can corrupt an object. |
| **Post-Rebuild Self-Verification** | Before returning patched bytes, `_rebuild_serialized_file()` re-parses the rebuilt binary via `parse_serialized_file()`, checks `file_size` and object count, and re-parses every patched `LeanLanguageCSV` object to verify `v_csv.entries == expected`. | Guarantees no malformed asset file is ever written to disk. |
| **`.bak` Backup & Clean-Source Protection** | `_resolve_clean_asset_path()` prefers `<asset>.bak` over `<asset>` when building patches; `install_patch(..., backup=True)` creates `<asset>.bak` only if it does not already exist (never clobbering a clean original on re-install); `restore_backup()` restores byte-identical originals and removes `.bak`. `_SKIP_ASSET_SUFFIXES` ignores `.resS`, `.bak`, `.resource`, `.meta`, `.txt`, `.json`. | Prevents compounding patches on already-modified assets and guarantees lossless uninstallation. |

---

## Related Documentation

- [Documentation Index](./README.md)
- [Architecture & Data Flow](./architecture.md)
- [Modules Overview](./modules.md)
- [Testing & QA Guide](./testing.md)
- [Agent Workflow & Playbook](./agent-workflow.md)
- [Research: Prompt Language Guidance](../research/prompt-language-guidance.md)
