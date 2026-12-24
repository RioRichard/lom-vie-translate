"""Dual-tier validation and auto-healing for translated Legend of Mortal text.

This module stays free of import-time side effects: it never reads environment
variables, opens files, or configures logging. Stage 2 (M1.2) wires these
validators into `src/translator.py` and `src/file_processor.py` through
`ValidationConfig` (`[validation]` in `config.toml`).
"""

from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

# =====================================================================
# Regular Expression Definitions
# =====================================================================

# Unified non-overlapping game-token scanner. Longer / more specific forms are
# matched before their inner single-brace components (e.g. {{0}} before {0},
# [{{0}}] before [{0}], and [{0}] before {0}).
TOKEN_PATTERN = re.compile(
    r"(?P<bracketed_double>\[\{\{[^{}\[\]]+\}\}\])"
    r"|(?P<bracketed_param>\[\{[^{}\[\]]+\}\]|\[\d+\])"
    r"|(?P<injected_break>\[\|+\])"
    r"|(?P<double_interpolation>\{\{[^{}\[\]]+\}\})"
    r"|(?P<interpolation>\{[^{}\[\]]+\})"
    r"|(?P<rich_text></?[A-Za-z][A-Za-z0-9_-]*(?:\s*=\s*[^>]+|\s+[A-Za-z_:][^>]*)?\s*>)"
)

# Dedicated Unity rich-text tag scanner (opening, closing, attributes, voids).
RICH_TEXT_SCANNER = re.compile(
    r"<\s*(?P<closing>/)?\s*(?P<name>[A-Za-z][A-Za-z0-9_-]*)"
    r"(?P<attrs>\s*=\s*[^>]*|\s+[A-Za-z_:][^>]*)?\s*>"
)

# CJK blocks checked by the lingering-CJK soft validator.
CJK_EXTENDED_PATTERN = re.compile(
    r"[\u4e00-\u9fff"  # CJK Unified Ideographs
    r"\u3400-\u4dbf"  # CJK Unified Ideographs Extension A
    r"\uf900-\ufaff]"  # CJK Compatibility Ideographs
)

# Auto-healing patterns (LLM whitespace-insertion artifacts).
HEAL_INJECTED_DOUBLE = re.compile(r"\[\s*\|\s*\|\s*\]")
HEAL_INJECTED_SINGLE = re.compile(r"\[\s*\|\s*\]")
HEAL_BRACKETED_DOUBLE = re.compile(r"\[\s*\{\s*\{\s*([^{}\[\]]+?)\s*\}\s*\}\s*\]")
HEAL_BRACKETED_SPACES = re.compile(r"\[\s*\{\s*([^{}\[\]]+?)\s*\}\s*\]")
HEAL_BRACKETED_DIGITS = re.compile(r"\[\s*(\d+)\s*\]")
HEAL_FORMATTED_SPACES = re.compile(r"\{\s*([A-Za-z0-9_]+)\s*:\s*([^{}]+?)\s*\}")
HEAL_BRACKET_SPACES = re.compile(r"\{\s*([A-Za-z0-9_]+)\s*\}")
HEAL_TAG_CLOSING = re.compile(r"<\s*/\s*([A-Za-z][A-Za-z0-9_-]*)\s*>")
HEAL_TAG_OPENING_ATTR = re.compile(r"<\s*([A-Za-z][A-Za-z0-9_-]*)\s*=\s*([^>]+?)\s*>")
HEAL_TAG_OPENING_NAMED_ATTR = re.compile(
    r"<\s*([A-Za-z][A-Za-z0-9_-]*)\s+([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*([^>]+?)\s*>"
)
HEAL_TAG_OPENING_SIMPLE = re.compile(r"<\s*([A-Za-z][A-Za-z0-9_-]*)\s*>")

# Legacy pattern aliases retained for compatibility with reference callers.
TOKEN_INTERPOLATION = re.compile(r"\{[^{}]*\}")
TOKEN_INJECTED_BREAKS = re.compile(r"\[\|+\]")
TOKEN_BRACKETED_PARAMS = re.compile(r"\[\{*\d+\}*\]")
RICH_TEXT_TAGS = re.compile(r"</?[A-Za-z][A-Za-z0-9_-]*(?:=[^>]+)?>")
CJK_CHAR_PATTERN = CJK_EXTENDED_PATTERN
HEAL_TAG_SPACES = HEAL_TAG_CLOSING

# Outputs rejected by the hard output-existence validator.
REJECTED_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "null",
        "none",
        "nil",
        "undefined",
        "(null)",
        "[empty]",
        "todo",
        "(trống)",
        "n/a",
    }
)

# Void / self-contained rich-text tags in Unity TextMeshPro.
VOID_RICH_TEXT_TAGS: frozenset[str] = frozenset({"sprite", "quad"})

# Length-ratio soft-validator thresholds.
LENGTH_RATIO_MIN = 0.3
LENGTH_RATIO_MAX = 6.0
SHORT_PHRASE_MAX_CHARS = 60


# =====================================================================
# Data Models
# =====================================================================


class ValidationSeverity(StrEnum):
    """Validation severity classification."""

    HARD = "hard"
    SOFT = "soft"


@dataclass
class ValidationIssue:
    """Individual issue detected during validation."""

    severity: ValidationSeverity
    category: str
    message: str
    diagnostic: str = ""
    details: list[str] = field(default_factory=list)


@dataclass
class ValidationContext:
    """Evaluation context passed to every validator instance."""

    original_text: str
    raw_translation: str | None
    healed_text: str
    glossary_matches: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class ValidationResult:
    """Outcome of dual-tier validation on a candidate translation."""

    healed_text: str
    is_hard_valid: bool = True
    is_soft_valid: bool = True
    is_clean: bool = True
    issues: list[ValidationIssue] = field(default_factory=list)
    missing_tokens: list[str] = field(default_factory=list)
    extra_tokens: list[str] = field(default_factory=list)
    corrupted_tags: list[str] = field(default_factory=list)
    untranslated_cjk: list[str] = field(default_factory=list)
    missing_glossary: list[str] = field(default_factory=list)
    has_untranslated_cjk: bool = False
    warning_messages: list[str] = field(default_factory=list)

    @property
    def hard_issues(self) -> list[ValidationIssue]:
        """Hard-tier validation issues only."""
        return [issue for issue in self.issues if issue.severity == ValidationSeverity.HARD]

    @property
    def soft_issues(self) -> list[ValidationIssue]:
        """Soft-tier validation issues only."""
        return [issue for issue in self.issues if issue.severity == ValidationSeverity.SOFT]

    @property
    def diagnostic_feedback(self) -> str:
        """Formatted Vietnamese corrective feedback for re-prompting the LLM."""
        if not self.issues:
            return ""
        lines = ["[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:"]
        for issue in self.issues:
            lines.append(f"- {issue.diagnostic or issue.message}")
        lines.append(
            "Vui lòng dịch lại câu thoại trên và khắc phục triệt để các lỗi này. "
            "Chỉ trả về bản dịch hoàn chỉnh, không thêm lời giải thích ngoài lề."
        )
        return "\n".join(lines)


# =====================================================================
# Stage 1: Auto-Healing
# =====================================================================


def auto_heal_tokens(text: str) -> str:
    """Normalize benign LLM whitespace artifacts inside game tokens and tags.

    The normalization only touches recognized token/tag shapes, so ordinary
    Vietnamese prose is left untouched.
    """
    if not isinstance(text, str) or not text:
        return ""

    # 1. Injected line-break markers: [ | | ] -> [||], [ | ] -> [|]
    text = HEAL_INJECTED_DOUBLE.sub("[||]", text)
    text = HEAL_INJECTED_SINGLE.sub("[|]", text)

    # 2. Interpolation tokens: { 0 : N0 } -> {0:N0}, { title } -> {title}.
    #    Inner matches also normalize double-brace forms {{ ... }}.
    text = HEAL_FORMATTED_SPACES.sub(r"{\1:\2}", text)
    text = HEAL_BRACKET_SPACES.sub(r"{\1}", text)

    # 3. Bracketed placeholders: [ {{ 0 }} ] -> [{{0}}], [ {0} ] -> [{0}], [ 0 ] -> [0]
    text = HEAL_BRACKETED_DOUBLE.sub(r"[{{\1}}]", text)
    text = HEAL_BRACKETED_SPACES.sub(r"[{\1}]", text)
    text = HEAL_BRACKETED_DIGITS.sub(r"[\1]", text)

    # 4. Rich-text closing tags: </ color > -> </color>
    text = HEAL_TAG_CLOSING.sub(r"</\1>", text)

    # 5. Rich-text opening tags:
    #    < color = #FF0000 > -> <color=#FF0000>
    #    < sprite name = gold > -> <sprite name=gold>
    #    < b > -> <b>
    text = HEAL_TAG_OPENING_ATTR.sub(r"<\1=\2>", text)
    text = HEAL_TAG_OPENING_NAMED_ATTR.sub(r"<\1 \2=\3>", text)
    text = HEAL_TAG_OPENING_SIMPLE.sub(r"<\1>", text)

    return text


def extract_all_tokens(text: str) -> list[str]:
    """Extract all non-overlapping game tokens/tags in source order."""
    if not isinstance(text, str) or not text:
        return []
    return [match.group(0) for match in TOKEN_PATTERN.finditer(text)]


def _token_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for token in extract_all_tokens(text):
        counts[token] = counts.get(token, 0) + 1
    return counts


def _diff_token_counts(
    expected_text: str,
    actual_text: str,
) -> tuple[dict[str, int], list[str], list[str]]:
    expected_counts = _token_counts(expected_text)
    actual_counts = _token_counts(actual_text)

    missing: list[str] = []
    for token, count in expected_counts.items():
        deficit = count - actual_counts.get(token, 0)
        if deficit > 0:
            missing.extend([token] * deficit)

    extra: list[str] = []
    for token, count in actual_counts.items():
        surplus = count - expected_counts.get(token, 0)
        if surplus > 0:
            extra.extend([token] * surplus)

    return expected_counts, missing, extra


# =====================================================================
# Validator Interfaces
# =====================================================================


class BaseValidator(ABC):
    """Abstract base class for hard and soft validators."""

    @property
    @abstractmethod
    def severity(self) -> ValidationSeverity:
        """Validator severity tier (`HARD` or `SOFT`)."""
        ...

    @property
    @abstractmethod
    def category(self) -> str:
        """Stable category identifier reported in `ValidationIssue`."""
        ...

    @abstractmethod
    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        """Validate the candidate translation held in `context`."""
        ...


# =====================================================================
# Stage 2: Hard Validators
# =====================================================================


class OutputExistenceValidator(BaseValidator):
    """Hard validator rejecting empty, whitespace-only, or placeholder outputs."""

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.HARD

    @property
    def category(self) -> str:
        return "output_existence"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        raw = context.raw_translation
        healed = context.healed_text

        if not isinstance(raw, str) or not raw or not healed or not healed.strip():
            return [
                ValidationIssue(
                    severity=self.severity,
                    category=self.category,
                    message="Bản dịch trống hoặc chỉ chứa khoảng trắng.",
                    diagnostic=(
                        "❌ [LỖI NỘI DUNG TRỐNG]: Bản dịch không được để trống hoặc trả về "
                        "giá trị null. Vui lòng cung cấp bản dịch Tiếng Việt đầy đủ cho câu thoại."
                    ),
                    details=["empty_or_whitespace"],
                )
            ]

        stripped = healed.strip()
        if stripped.lower() in REJECTED_PLACEHOLDERS:
            return [
                ValidationIssue(
                    severity=self.severity,
                    category=self.category,
                    message=f"Bản dịch trả về placeholder không hợp lệ: '{stripped}'.",
                    diagnostic=(
                        f"❌ [LỖI GIÁ TRỊ TẠM THỜI]: Bản dịch không được là '{stripped}'. "
                        "Vui lòng dịch trọn vẹn câu thoại sang Tiếng Việt."
                    ),
                    details=[stripped],
                )
            ]

        return []


class TokenIntegrityValidator(BaseValidator):
    """Hard validator checking exact preservation of game tokens and markers."""

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.HARD

    @property
    def category(self) -> str:
        return "token_integrity"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        _, missing, extra = _diff_token_counts(context.original_text, context.healed_text)
        issues: list[ValidationIssue] = []

        if missing:
            unique_missing = sorted(set(missing))
            issues.append(
                ValidationIssue(
                    severity=self.severity,
                    category=self.category,
                    message=f"Missing required tokens: {unique_missing}",
                    diagnostic=(
                        f"❌ [LỖI KÝ HIỆU HỆ THỐNG]: Bản dịch bị thiếu các ký hiệu kỹ thuật "
                        f"bắt buộc: {unique_missing}. Bạn BẮT BUỘC phải giữ nguyên chính xác "
                        "100% các ký hiệu này, không được dịch nghĩa và không được xóa bỏ."
                    ),
                    details=missing,
                )
            )

        if extra:
            unique_extra = sorted(set(extra))
            issues.append(
                ValidationIssue(
                    severity=self.severity,
                    category=self.category,
                    message=f"Unexpected extra tokens: {unique_extra}",
                    diagnostic=(
                        f"❌ [LỖI KÝ HIỆU THỪA]: Bản dịch chứa các ký hiệu kỹ thuật không có "
                        f"trong bản gốc: {unique_extra}. Vui lòng loại bỏ hoàn toàn các ký hiệu "
                        "thừa này và chỉ giữ lại đúng các ký hiệu của văn bản gốc."
                    ),
                    details=extra,
                )
            )

        return issues


class RichTextTagIntegrityValidator(BaseValidator):
    """Hard validator enforcing balanced Unity rich-text tags and attributes."""

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.HARD

    @property
    def category(self) -> str:
        return "rich_text_tag_integrity"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        corrupted: list[str] = []
        stack: list[tuple[str, str]] = []

        for match in RICH_TEXT_SCANNER.finditer(context.healed_text):
            is_closing = bool(match.group("closing"))
            tag_name = match.group("name").lower()
            raw_tag = match.group(0)

            if tag_name in VOID_RICH_TEXT_TAGS:
                if is_closing:
                    corrupted.append(f"Thẻ đóng '{raw_tag}' cho thẻ rỗng không hợp lệ")
                continue

            if not is_closing:
                stack.append((tag_name, raw_tag))
                continue

            if not stack:
                corrupted.append(f"Thẻ đóng '{raw_tag}' không có thẻ mở tương ứng")
                continue

            last_open_name, _ = stack.pop()
            if last_open_name != tag_name:
                corrupted.append(
                    f"Thẻ đóng '{raw_tag}' không khớp thứ tự lồng với thẻ mở '<{last_open_name}>'"
                )

        while stack:
            _, unclosed_tag = stack.pop()
            corrupted.append(f"Thẻ mở '{unclosed_tag}' chưa được đóng")

        orig_attr_tags = self._attributed_open_tags(context.original_text)
        trans_attr_tags = self._attributed_open_tags(context.healed_text)
        for tag_str, count in orig_attr_tags.items():
            if trans_attr_tags.get(tag_str, 0) < count:
                corrupted.append(f"Thiếu hoặc sai thuộc tính của thẻ định dạng: '{tag_str}'")
        for tag_str, count in trans_attr_tags.items():
            if orig_attr_tags.get(tag_str, 0) < count:
                corrupted.append(f"Thẻ định dạng có thuộc tính xuất hiện thừa: '{tag_str}'")

        if not corrupted:
            return []

        return [
            ValidationIssue(
                severity=self.severity,
                category=self.category,
                message=f"Corrupted or unbalanced rich-text tags: {corrupted}",
                diagnostic=(
                    "❌ [LỖI THẺ ĐỊNH DẠNG]: Thẻ định dạng Unity Rich Text không hợp lệ: "
                    f"{'; '.join(corrupted)}. Vui lòng đảm bảo các thẻ mở (<color=...>, <b>) "
                    "phải có thẻ đóng tương ứng và giữ nguyên mã màu/thuộc tính."
                ),
                details=corrupted,
            )
        ]

    @staticmethod
    def _attributed_open_tags(text: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for match in RICH_TEXT_SCANNER.finditer(text):
            if match.group("closing"):
                continue
            if not (match.group("attrs") or "").strip():
                continue
            raw_tag = match.group(0)
            counts[raw_tag] = counts.get(raw_tag, 0) + 1
        return counts


# =====================================================================
# Stage 3: Soft Validators
# =====================================================================


class LingeringCJKValidator(BaseValidator):
    """Soft validator detecting untranslated Chinese/CJK characters."""

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.SOFT

    @property
    def category(self) -> str:
        return "lingering_cjk"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        matches = CJK_EXTENDED_PATTERN.findall(context.healed_text)
        if not matches:
            return []

        unique_cjk = sorted(set(matches))
        return [
            ValidationIssue(
                severity=self.severity,
                category=self.category,
                message=f"Contains {len(matches)} untranslated Chinese characters",
                diagnostic=(
                    f"⚠️ [CẢNH BÁO SÓT CHỮ HÁN]: Bản dịch vẫn còn chứa {len(matches)} ký tự "
                    f"tiếng Trung chưa được dịch: {unique_cjk[:10]}. Vui lòng dịch toàn bộ "
                    "các chữ Hán này sang Tiếng Việt (hoặc âm Hán Việt phù hợp), tuyệt đối "
                    "không để sót chữ Trung Quốc."
                ),
                details=matches,
            )
        ]


class VerbatimIdentityValidator(BaseValidator):
    """Soft validator detecting verbatim echoes of Chinese source text."""

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.SOFT

    @property
    def category(self) -> str:
        return "verbatim_identity"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        orig_clean = context.original_text.strip()
        trans_clean = context.healed_text.strip()

        # Only meaningful for source strings containing Chinese; numeric or ASCII
        # identical outputs (e.g. "100") are intentionally exempt.
        if not orig_clean or not CJK_EXTENDED_PATTERN.search(orig_clean):
            return []
        if orig_clean != trans_clean:
            return []

        return [
            ValidationIssue(
                severity=self.severity,
                category=self.category,
                message="Translation is identical to source text without translation.",
                diagnostic=(
                    "⚠️ [CẢNH BÁO NGUYÊN VĂN]: Bản dịch bị trùng khớp hoàn toàn với văn bản "
                    "gốc tiếng Trung. Vui lòng dịch nội dung sang Tiếng Việt thay vì sao "
                    "chép lại nguyên văn."
                ),
                details=[orig_clean],
            )
        ]


class GlossaryComplianceValidator(BaseValidator):
    """Soft validator verifying that injected glossary terms appear in output."""

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.SOFT

    @property
    def category(self) -> str:
        return "glossary_compliance"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        if not context.glossary_matches:
            return []

        healed_normalized = self._normalize_for_match(context.healed_text)
        missing_terms: list[str] = []

        for orig, trans in context.glossary_matches:
            orig_clean = orig.strip()
            trans_clean = trans.strip()
            if not orig_clean or not trans_clean:
                continue
            if self._normalize_for_match(trans_clean) in healed_normalized:
                continue
            term = f"{orig_clean}={trans_clean}"
            if term not in missing_terms:
                missing_terms.append(term)

        if not missing_terms:
            return []

        return [
            ValidationIssue(
                severity=self.severity,
                category=self.category,
                message=f"Missing required glossary terms: {missing_terms}",
                diagnostic=(
                    "⚠️ [CẢNH BÁO THUẬT NGỮ BẮT BUỘC]: Bản dịch chưa tuân thủ thuật ngữ "
                    f"game đã quy định: {missing_terms[:5]}. Vui lòng dịch chính xác theo "
                    "các thuật ngữ này."
                ),
                details=missing_terms,
            )
        ]

    @staticmethod
    def _normalize_for_match(text: str) -> str:
        return " ".join(unicodedata.normalize("NFC", text).casefold().split())

    @staticmethod
    def _extract_pair(item: Any) -> tuple[str, str]:
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            return str(item[0]).strip(), str(item[1]).strip()
        if isinstance(item, dict):
            orig = (
                item.get("Original")
                or item.get("original")
                or item.get("orig")
                or item.get("source")
                or item.get("name")
                or ""
            )
            trans = (
                item.get("Translated")
                or item.get("translated")
                or item.get("trans")
                or item.get("target")
                or item.get("translation")
                or ""
            )
            return str(orig).strip(), str(trans).strip()
        return "", ""


class LengthRatioValidator(BaseValidator):
    """Soft validator detecting extreme truncation or hallucinated bloat."""

    def __init__(
        self,
        *,
        min_ratio: float = LENGTH_RATIO_MIN,
        max_ratio: float = LENGTH_RATIO_MAX,
        min_chars: int = 6,
        short_phrase_max_chars: int = SHORT_PHRASE_MAX_CHARS,
    ) -> None:
        self.min_ratio = min_ratio
        self.max_ratio = max_ratio
        self.min_chars = min_chars
        self.short_phrase_max_chars = short_phrase_max_chars

    @property
    def severity(self) -> ValidationSeverity:
        return ValidationSeverity.SOFT

    @property
    def category(self) -> str:
        return "length_ratio"

    def validate(self, context: ValidationContext) -> list[ValidationIssue]:
        clean_orig = TOKEN_PATTERN.sub("", context.original_text).strip()
        clean_trans = TOKEN_PATTERN.sub("", context.healed_text).strip()

        len_orig = len(clean_orig)
        len_trans = len(clean_trans)
        if len_orig == 0:
            return []

        if len_orig >= self.min_chars:
            ratio = len_trans / len_orig
            if ratio < self.min_ratio:
                return [
                    ValidationIssue(
                        severity=self.severity,
                        category=self.category,
                        message=(
                            f"Translation is unusually short "
                            f"(ratio {ratio:.2f} < {self.min_ratio:.2f})"
                        ),
                        diagnostic=(
                            "⚠️ [CẢNH BÁO ĐỘ DÀI QUÁ NGẮN]: Bản dịch quá ngắn bất thường so "
                            f"với câu gốc (gốc: {len_orig} ký tự, dịch: {len_trans} ký tự). "
                            "Vui lòng đảm bảo dịch trọn vẹn toàn bộ ý và không lược bỏ câu thoại."
                        ),
                        details=[
                            f"len_orig={len_orig}",
                            f"len_trans={len_trans}",
                            f"ratio={ratio:.2f}",
                        ],
                    )
                ]
            if ratio > self.max_ratio:
                return [
                    ValidationIssue(
                        severity=self.severity,
                        category=self.category,
                        message=(
                            f"Translation is unusually long "
                            f"(ratio {ratio:.2f} > {self.max_ratio:.2f})"
                        ),
                        diagnostic=(
                            "⚠️ [CẢNH BÁO ĐỘ DÀI QUÁ DÀI]: Bản dịch quá dài bất thường so "
                            f"với câu gốc (gốc: {len_orig} ký tự, dịch: {len_trans} ký tự). "
                            "Vui lòng chỉ dịch trực tiếp câu thoại, không thêm lời giải thích "
                            "hay bình luận ngoài lề."
                        ),
                        details=[
                            f"len_orig={len_orig}",
                            f"len_trans={len_trans}",
                            f"ratio={ratio:.2f}",
                        ],
                    )
                ]
        elif len_trans > self.short_phrase_max_chars:
            return [
                ValidationIssue(
                    severity=self.severity,
                    category=self.category,
                    message=(
                        f"Short phrase translation bloated "
                        f"({len_trans} chars > {self.short_phrase_max_chars})"
                    ),
                    diagnostic=(
                        "⚠️ [CẢNH BÁO ĐỘ DÀI]: Câu gốc rất ngắn nhưng bản dịch lại quá dài "
                        f"({len_trans} ký tự). Vui lòng dịch súc tích đúng với câu gốc, "
                        "không thêm giải thích."
                    ),
                    details=[f"len_orig={len_orig}", f"len_trans={len_trans}"],
                )
            ]

        return []


# =====================================================================
# Validation Orchestration
# =====================================================================

DEFAULT_HARD_VALIDATORS: tuple[BaseValidator, ...] = (
    OutputExistenceValidator(),
    TokenIntegrityValidator(),
    RichTextTagIntegrityValidator(),
)

DEFAULT_SOFT_VALIDATORS: tuple[BaseValidator, ...] = (
    LingeringCJKValidator(),
    VerbatimIdentityValidator(),
    GlossaryComplianceValidator(),
    LengthRatioValidator(),
)

GlossaryInputItem = tuple[str, str] | list[str] | dict[str, Any]


def _normalize_glossary_matches(
    glossary_matches: Sequence[GlossaryInputItem] | None,
) -> list[tuple[str, str]]:
    if not glossary_matches:
        return []
    normalized: list[tuple[str, str]] = []
    for item in glossary_matches:
        orig, trans = GlossaryComplianceValidator._extract_pair(item)
        if orig and trans:
            normalized.append((orig, trans))
    return normalized


def build_validators_from_config(
    validation_config: Any | None = None,
) -> tuple[list[BaseValidator], list[BaseValidator]]:
    """Instantiate enabled validator sequences from a ValidationConfig-like object.

    Accepts any object exposing the `ValidationConfig` attribute names (duck
    typed to keep `src.validation` import-free from project modules). Missing
    attributes fall back to the Stage 1 defaults.
    """
    cfg = validation_config

    def flag(name: str) -> bool:
        return bool(getattr(cfg, name, True))

    def value(name: str, default: Any) -> Any:
        attr = getattr(cfg, name, default)
        return default if attr is None else attr

    hard: list[BaseValidator] = []
    if flag("output_existence"):
        hard.append(OutputExistenceValidator())
    if flag("token_integrity"):
        hard.append(TokenIntegrityValidator())
    if flag("rich_text_tag_integrity"):
        hard.append(RichTextTagIntegrityValidator())

    soft: list[BaseValidator] = []
    if flag("lingering_cjk"):
        soft.append(LingeringCJKValidator())
    if flag("verbatim_identity"):
        soft.append(VerbatimIdentityValidator())
    if flag("glossary_compliance"):
        soft.append(GlossaryComplianceValidator())
    if flag("length_ratio"):
        soft.append(
            LengthRatioValidator(
                min_ratio=float(value("length_ratio_min", LENGTH_RATIO_MIN)),
                max_ratio=float(value("length_ratio_max", LENGTH_RATIO_MAX)),
                min_chars=int(value("length_ratio_min_chars", 6)),
                short_phrase_max_chars=int(value("short_phrase_max_chars", SHORT_PHRASE_MAX_CHARS)),
            )
        )

    return hard, soft


def validate_translation(
    original_text: str,
    raw_translation: str | None,
    glossary_matches: Sequence[GlossaryInputItem] | None = None,
    *,
    hard_validators: Sequence[BaseValidator] | None = None,
    soft_validators: Sequence[BaseValidator] | None = None,
    auto_heal: bool | None = None,
    validation_config: Any | None = None,
) -> ValidationResult:
    """Auto-heal a candidate translation and run dual-tier validation.

    Args:
        original_text: Source game text in marker space (e.g. `[|]` / `[||]`).
        raw_translation: Raw LLM candidate translation (may be `None` or empty).
        glossary_matches: Matched glossary pairs as tuples/lists or dicts with
            `Original`/`translated` style keys.
        hard_validators: Optional override sequence for hard-tier validators.
        soft_validators: Optional override sequence for soft-tier validators.
        auto_heal: Override auto-healing; defaults to config `auto_heal` or `True`.
        validation_config: Optional `ValidationConfig`-like object used for
            validator toggles/thresholds and auto-heal when explicit overrides
            are not supplied.

    Returns:
        `ValidationResult` containing healed text, severity flags, structured
        issues, per-category diagnostics, and concise Vietnamese feedback.
    """
    original = original_text if isinstance(original_text, str) else ""
    raw = raw_translation if isinstance(raw_translation, str) else ""

    if auto_heal is None:
        auto_heal = bool(getattr(validation_config, "auto_heal", True))
    healed = auto_heal_tokens(raw) if auto_heal else raw
    normalized_glossary = _normalize_glossary_matches(glossary_matches)

    context = ValidationContext(
        original_text=original,
        raw_translation=raw_translation if isinstance(raw_translation, str) else None,
        healed_text=healed,
        glossary_matches=normalized_glossary,
    )

    if validation_config is not None:
        configured_hard, configured_soft = build_validators_from_config(validation_config)
        hard_list: Sequence[BaseValidator] = (
            configured_hard if hard_validators is None else hard_validators
        )
        soft_list: Sequence[BaseValidator] = (
            configured_soft if soft_validators is None else soft_validators
        )
    else:
        hard_list = DEFAULT_HARD_VALIDATORS if hard_validators is None else hard_validators
        soft_list = DEFAULT_SOFT_VALIDATORS if soft_validators is None else soft_validators

    all_issues: list[ValidationIssue] = []
    for validator in (*hard_list, *soft_list):
        all_issues.extend(validator.validate(context))

    token_integrity_enabled = any(
        getattr(validator, "category", "") == "token_integrity" for validator in hard_list
    )
    if token_integrity_enabled:
        _, missing_tokens, extra_tokens = _diff_token_counts(original, healed)
    else:
        missing_tokens, extra_tokens = [], []

    corrupted_tags: list[str] = []
    untranslated_cjk: list[str] = []
    missing_glossary: list[str] = []
    for issue in all_issues:
        if issue.category == "rich_text_tag_integrity":
            corrupted_tags.extend(issue.details)
        elif issue.category == "lingering_cjk":
            untranslated_cjk.extend(issue.details)
        elif issue.category == "glossary_compliance":
            missing_glossary.extend(issue.details)

    is_hard_valid = not any(issue.severity == ValidationSeverity.HARD for issue in all_issues)
    is_soft_valid = not any(issue.severity == ValidationSeverity.SOFT for issue in all_issues)
    is_clean = is_hard_valid and is_soft_valid

    warning_messages: list[str] = []
    if missing_tokens:
        warning_messages.append(f"Missing required tokens: {sorted(set(missing_tokens))}")
    if extra_tokens:
        warning_messages.append(f"Unexpected extra tokens: {sorted(set(extra_tokens))}")
    if untranslated_cjk:
        warning_messages.append(f"Contains {len(untranslated_cjk)} untranslated Chinese characters")
    if corrupted_tags:
        warning_messages.append(f"Corrupted or unbalanced rich-text tags: {corrupted_tags}")
    if missing_glossary:
        warning_messages.append(f"Missing required glossary terms: {missing_glossary}")
    structured_categories = {
        "token_integrity",
        "rich_text_tag_integrity",
        "lingering_cjk",
        "glossary_compliance",
    }
    for issue in all_issues:
        if issue.category not in structured_categories:
            warning_messages.append(issue.message)

    return ValidationResult(
        healed_text=healed,
        is_hard_valid=is_hard_valid,
        is_soft_valid=is_soft_valid,
        is_clean=is_clean,
        issues=all_issues,
        missing_tokens=missing_tokens,
        extra_tokens=extra_tokens,
        corrupted_tags=corrupted_tags,
        untranslated_cjk=untranslated_cjk,
        missing_glossary=missing_glossary,
        has_untranslated_cjk=bool(untranslated_cjk),
        warning_messages=warning_messages,
    )


def soft_validate_translation(
    original_text: str,
    raw_translation: str | None,
    glossary_matches: Sequence[GlossaryInputItem] | None = None,
) -> ValidationResult:
    """Backward-compatible alias for `validate_translation()`."""
    return validate_translation(
        original_text=original_text,
        raw_translation=raw_translation,
        glossary_matches=glossary_matches,
    )
