from __future__ import annotations

import asyncio
import json
import os
import unicodedata
import uuid
from pathlib import Path
from typing import Any


def atomic_write_text(path: str | Path, content: str) -> Path:
    """Write UTF-8 text atomically via a sibling temp file and ``os.replace``.

    The temp file is created in the destination directory so the final replace
    is atomic on the same filesystem. Existing target permissions are preserved;
    on any error the previous target is untouched and the temp file is removed.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    previous_mode: int | None = None
    if target.exists():
        previous_mode = target.stat().st_mode & 0o7777

    tmp_path: Path | None = None
    try:
        for _ in range(100):
            candidate = target.parent / f".{target.name}.{uuid.uuid4().hex}.tmp"
            try:
                tmp_file = open(candidate, "x", encoding="utf-8", newline="")
            except FileExistsError:
                continue
            tmp_path = candidate
            break
        else:
            raise FileExistsError(f"Could not create temporary file for {target}")

        with tmp_file:
            tmp_file.write(content)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())

        if previous_mode is not None:
            os.chmod(tmp_path, previous_mode)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return target


def atomic_write_json(path: str | Path, data: Any, *, indent: int | None = 2) -> Path:
    """Serialize JSON with ``ensure_ascii=False`` and write it atomically as UTF-8."""
    payload = json.dumps(data, ensure_ascii=False, indent=indent)
    return atomic_write_text(path, payload)


async def async_atomic_write_text(path: str | Path, content: str) -> Path:
    """Async wrapper around :func:`atomic_write_text` using a worker thread."""
    return await asyncio.to_thread(atomic_write_text, path, content)


async def async_atomic_write_json(
    path: str | Path,
    data: Any,
    *,
    indent: int | None = 2,
) -> Path:
    """Async wrapper around :func:`atomic_write_json` using a worker thread."""
    return await asyncio.to_thread(atomic_write_json, path, data, indent=indent)


def preprocess_text(text: str) -> str:
    return text.strip().replace("\r", "[|]").replace("\n", "[||]")


def postprocess_text(text: str, for_json: bool = True) -> str:
    text = (
        text.strip()
        .replace("[|]", "\r")
        .replace("[||]", "\n")
        .replace("**", "")
        .replace("\n\n", "\n")
        .replace("\\n\\n", "\\n")
        .replace("Đây là bản dịch:\n", "")
    )
    if for_json:
        # Keep real \r and \n characters
        return text.replace("\\r", "\r").replace("\\n", "\n")
    # Store as literal \\r and \\n for txt
    return text.replace("\r", "\\r").replace("\n", "\\n")


def parse_json_entries(data: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    """Extract entry list and format flag from supported JSON schemas.

    Supports both ``{"entries": {"Array": [...]}}`` (``is_array_format=True``)
    and ``{"entries": [...]}`` (``is_array_format=False``). Returns ``([], False)``
    when ``entries`` is missing or invalid.
    """
    if not isinstance(data, dict):
        return [], False
    entries = data.get("entries")
    if isinstance(entries, dict):
        array = entries.get("Array")
        if isinstance(array, list):
            return array, True
        return [], False
    if isinstance(entries, list):
        return entries, False
    return [], False


SPECIAL_CHARS: list[str] = [
    "？？？",
    "{{title}}",
    "???",
    "[{{0}}]",
    "[{0}]",
    "[|]",
    "[||]",
    "……。",
    "……！",
]

START_PROMPT = "Bạn là một chuyên gia dịch thuật từ Tiếng Trung (Giản thể) sang Tiếng Việt và đã có kinh nghiệm bản địa hóa các tựa game từ các thứ tiếng sang Tiếng Việt."

RULES_PROMPT = """
Nhiệm vụ của bạn là:
1. Dịch văn bản trên từ Tiếng Trung (Giản thể) sang Tiếng Việt, đảm bảo câu văn giữ ý nghĩa của văn bản gốc, đồng thời câu văn phải tự nhiên, mượt mà, phù hợp với bối cảnh Kiếm hiệp cổ trang Trung Quốc của game Legend of Mortal
2. Tự động phát hiện và viết hoa đúng các danh từ riêng (tên người, địa danh, tổ chức, v.v.).
3. Trong một số trường hợp, có thể ưu tiên sử dụng thành ngữ, tục ngữ phổ biến của người Việt để dịch, hoặc dịch sao đảm bảo chất thơ của câu.
Ví dụ: (Format: Gốc / Bản dịch Thô / Bản dịch cuối)
    天下寂寥事，与君阔别时 / Thiên hạ bao chuyện u buồn, chính khi cùng người chia ly / Nhân gian buồn hiu quạnh, khi xa cách cố nhân
4. Giữ nguyên các kí hiệu đánh dấu đặc biệt như [|], [||], ???, ???, {title}, [{0}], ... và các ký hiệu khác. Đây là các ký hiệu cho code trong game Legend of Mortal.
Ví dụ:
    捅人伤害+{{0:N0}}  骰子+{{1:N0}} -> Đâm người gây thương tích +{{0:N0}}  Xúc xắc +{{1:N0}}
5. Đối với cụm từ ngắn (1-2 chữ), cần xem xét bối cảnh game và ưu tiên dịch theo nghĩa hành động/trạng thái thay vì nghĩa sự vật.
Ví dụ:
    "整装" nên dịch là "chuẩn bị" thay vì "toàn bộ vũ khí"
6. Chỉ trả về phần văn bản đã được dịch dưới định dạng plain text.
7. Đảm bảo bản dịch không còn chứa văn bản tiếng Trung nào.
8. Khi phân vân không biết dịch sao, bạn cứ trả về văn bản mà bạn cho đúng nhất.
"""

IMPROVE_RULE_PROMPT = (
    "9. Sử dụng bản dịch thô để THAM KHẢO về xưng hô cũng như mối quan hệ giữa các nhân vật."
)

CONTEXT_AWARE_IMPROVE_RULE_PROMPT = "9. Ưu tiên tuyệt đối Ngữ cảnh cốt truyện và Quy tắc xưng hô (Relationship Matrix) được cung cấp ở trên để dịch đúng xưng hô, vai vế và cảm xúc nhân vật; chỉ dùng bản dịch thô để tham khảo ý nghĩa và PHẢI sửa lại xưng hô nếu bản dịch thô bị sai."

STORY_CONTEXT_PROMPT = """
Bối cảnh câu chuyện: Legend of Mortal là câu chuyện bối cảnh kiếm hiệp cổ trang diễn ra vào triều Tống tại Trung Quốc đang dần suy yếu.
Nhân vật chính là Triệu Hoạt - Đệ tử ngoại thất của Đường Môn. Triệu Hoạt là một con người không có gì - xuất thân mơ hồ, nhan sắc xấu xí, võ công yếu kém
Nhưng đến cuối cùng, số mệnh Đường Môn, hoặc cả võ lâm giang hồ cùng nhà Tống nằm trong tay Triệu Hoạt.
"""


def build_translation_prompt(
    original_text: str,
    raw_translation: str | None = None,
    glossary_matches: list[tuple[str, str]] | None = None,
    story_context: str | None = None,
) -> str:
    """Build a translation or improvement prompt for Legend of Mortal game text."""
    normalized_context = story_context.strip() if isinstance(story_context, str) else ""
    header = f"{START_PROMPT}\n{STORY_CONTEXT_PROMPT}\n{RULES_PROMPT.rstrip()}"
    if raw_translation:
        improve_rule = (
            CONTEXT_AWARE_IMPROVE_RULE_PROMPT if normalized_context else IMPROVE_RULE_PROMPT
        )
        header = f"{header}\n{improve_rule}"

    sections: list[str] = [header]

    if normalized_context:
        sections.append(f"Thông tin ngữ cảnh & xưng hô trong cảnh hiện tại:\n{normalized_context}")

    if glossary_matches:
        glossary_lines = ["Một số thuật ngữ/cụm từ cần giữ nguyên:"]
        for orig, trans in glossary_matches:
            glossary_lines.append(f"- {orig}={trans}")
        sections.append("\n".join(glossary_lines))

    sections.append(f"Văn bản cần được dịch:\n{original_text}")

    if raw_translation:
        sections.append(f"Bản dịch thô để tham khảo:\n{raw_translation}")

    return "\n\n".join(sections)


def _normalize_glossary_pairs(glossary_matches: Any) -> list[tuple[str, str]]:
    if not glossary_matches:
        return []
    normalized: list[tuple[str, str]] = []
    for item in glossary_matches:
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            orig, trans = str(item[0]).strip(), str(item[1]).strip()
        elif isinstance(item, dict):
            orig = str(
                item.get("Original")
                or item.get("original")
                or item.get("orig")
                or item.get("source")
                or item.get("name")
                or ""
            ).strip()
            trans = str(
                item.get("Translated")
                or item.get("translated")
                or item.get("trans")
                or item.get("target")
                or item.get("translation")
                or ""
            ).strip()
        else:
            continue
        if orig and trans:
            normalized.append((orig, trans))
    return normalized


def _normalize_for_match(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def format_diagnostic_feedback(
    val_result: Any,
    glossary_matches: Any = None,
    original_text: str = "",
) -> str:
    """Format validation issues into structured Vietnamese corrective feedback.

    Works with Stage 1 `ValidationResult` objects (duck typed to avoid tight
    coupling) and never includes credentials or environment secrets.
    """
    if val_result is None:
        return ""

    issues = list(getattr(val_result, "issues", []) or [])
    by_category: dict[str, list[Any]] = {}
    for issue in issues:
        category = str(getattr(issue, "category", "") or "")
        by_category.setdefault(category, []).append(issue)

    blocks: list[str] = []

    def issue_blocks(category: str) -> None:
        for issue in by_category.get(category, []):
            detail = str(
                getattr(issue, "diagnostic", "") or getattr(issue, "message", "") or ""
            ).strip()
            if detail:
                blocks.append(detail)

    missing_tokens = sorted(
        {str(token) for token in (getattr(val_result, "missing_tokens", []) or [])}
    )
    extra_tokens = sorted({str(token) for token in (getattr(val_result, "extra_tokens", []) or [])})
    if missing_tokens or extra_tokens or by_category.get("token_integrity"):
        lines = ["❌ [LỖI KÝ HIỆU HỆ THỐNG]:"]
        if missing_tokens:
            lines.append(f"- Thiếu các ký hiệu điều khiển game engine bắt buộc: {missing_tokens}")
        if extra_tokens:
            lines.append(f"- Ký hiệu xuất hiện thừa không có trong bản gốc: {extra_tokens}")
        for issue in by_category.get("token_integrity", []):
            detail = str(
                getattr(issue, "diagnostic", "") or getattr(issue, "message", "") or ""
            ).strip()
            if detail and detail not in lines:
                lines.append(f"- {detail}")
        lines.append(
            "- Quy tắc: Các ký hiệu [|], [||], {0}, {{0:N0}}, {title}, {{title}}, "
            "[{0}], [{{0}}] là mã điều khiển của game engine. BẮT BUỘC giữ nguyên 100%, "
            "đúng vị trí logic, không được xóa, không dịch nghĩa, không thêm khoảng trắng "
            "bên trong."
        )
        blocks.append("\n".join(lines))

    corrupted_tags = sorted({str(tag) for tag in (getattr(val_result, "corrupted_tags", []) or [])})
    if corrupted_tags or by_category.get("rich_text_tag_integrity"):
        lines = ["❌ [LỖI THẺ ĐỊNH DẠNG]:"]
        if corrupted_tags:
            lines.append(f"- Chi tiết: {'; '.join(corrupted_tags)}")
        for issue in by_category.get("rich_text_tag_integrity", []):
            detail = str(
                getattr(issue, "diagnostic", "") or getattr(issue, "message", "") or ""
            ).strip()
            if detail and detail not in lines:
                lines.append(f"- {detail}")
        lines.append(
            "- Quy tắc: Mọi thẻ mở (<color=#...>, <b>, <i>, <size=...>) BẮT BUỘC phải "
            "có thẻ đóng tương ứng (</color>, </b>, </i>, </size>). Giữ nguyên chính xác "
            "mã màu và cấu trúc thẻ của Unity."
        )
        blocks.append("\n".join(lines))

    issue_blocks("output_existence")

    untranslated_cjk = sorted(
        {str(ch) for ch in (getattr(val_result, "untranslated_cjk", []) or [])}
    )
    if (
        by_category.get("lingering_cjk")
        or untranslated_cjk
        or getattr(val_result, "has_untranslated_cjk", False)
    ):
        if by_category.get("lingering_cjk"):
            issue_blocks("lingering_cjk")
        else:
            sample = ", ".join(repr(ch) for ch in untranslated_cjk[:10])
            blocks.append(
                "⚠️ [CẢNH BÁO SÓT CHỮ HÁN]:\n"
                f"- Bản dịch vẫn còn chứa ký tự chữ Hán chưa được dịch: {sample}\n"
                "- Quy tắc: Dịch toàn bộ câu thoại sang Tiếng Việt, không để sót chữ Hán."
            )

    issue_blocks("verbatim_identity")

    missing_glossary = [str(item) for item in (getattr(val_result, "missing_glossary", []) or [])]
    norm_matches = _normalize_glossary_pairs(glossary_matches)
    healed = str(getattr(val_result, "healed_text", "") or "")
    computed_missing: list[str] = []
    if norm_matches and healed:
        healed_normalized = _normalize_for_match(healed)
        for orig, trans in norm_matches:
            if _normalize_for_match(trans) not in healed_normalized:
                computed_missing.append(f"'{orig}' bắt buộc dịch là '{trans}'")

    if by_category.get("glossary_compliance"):
        issue_blocks("glossary_compliance")
        if computed_missing:
            blocks.append(
                "⚠️ [CẢNH BÁO THUẬT NGỮ BẮT BUỘC]:\n"
                + "\n".join(f"  * {item}" for item in computed_missing)
            )
    elif missing_glossary or computed_missing:
        items = computed_missing or missing_glossary
        blocks.append(
            "⚠️ [CẢNH BÁO THUẬT NGỮ BẮT BUỘC]:\n"
            f"- Thuật ngữ chưa tuân thủ đúng bảng từ điển bắt buộc: {items}\n"
            "- Quy tắc: BẮT BUỘC sử dụng chính xác từ dịch quy định cho các danh xưng, "
            "môn phái, địa danh và thuật ngữ game."
        )

    issue_blocks("length_ratio")

    handled = {
        "token_integrity",
        "rich_text_tag_integrity",
        "output_existence",
        "lingering_cjk",
        "verbatim_identity",
        "glossary_compliance",
        "length_ratio",
    }
    for issue in issues:
        category = str(getattr(issue, "category", "") or "")
        if category in handled:
            continue
        detail = str(
            getattr(issue, "diagnostic", "") or getattr(issue, "message", "") or ""
        ).strip()
        if detail:
            blocks.append(f"⚠️ [CẢNH BÁO]:\n- {detail}")

    if not blocks:
        warnings = [
            str(w).strip()
            for w in (getattr(val_result, "warning_messages", []) or [])
            if str(w).strip()
        ]
        if warnings:
            blocks.append("⚠️ [CẢNH BÁO]:\n" + "\n".join(f"- {w}" for w in warnings))

    return "\n\n".join(blocks)


def build_corrective_prompt(
    original_text: str,
    failed_translation: str,
    val_result: Any = None,
    diagnostic_messages: list[str] | None = None,
    glossary_matches: Any = None,
    raw_translation: str | None = None,
    base_prompt: str | None = None,
) -> str:
    """Build an Anchor-and-Patch corrective re-prompt for validation failures."""
    diag_feedback = format_diagnostic_feedback(
        val_result=val_result,
        glossary_matches=glossary_matches,
        original_text=original_text,
    )
    if not diag_feedback and val_result is not None:
        diag_feedback = str(getattr(val_result, "diagnostic_feedback", "") or "").strip()
    if not diag_feedback and diagnostic_messages:
        diag_feedback = "\n".join(f"- {msg}" for msg in diagnostic_messages)
    if not diag_feedback:
        diag_feedback = (
            "- Bản dịch trước đó chưa đạt yêu cầu kỹ thuật. Vui lòng kiểm tra và sửa lại "
            "theo đúng quy tắc dịch."
        )

    candidate_display = (
        failed_translation.strip()
        if failed_translation and failed_translation.strip()
        else "(Không có phản hồi / nội dung rỗng)"
    )

    prompt_parts: list[str] = []
    if base_prompt and base_prompt.strip():
        prompt_parts.append(f"--- HƯỚNG DẪN DỊCH GỐC ---\n{base_prompt.strip()}")

    prompt_parts.extend(
        [
            (
                "Bạn đã dịch câu văn sau nhưng kết quả chưa đạt yêu cầu kỹ thuật. "
                "Hãy điều chỉnh theo hướng dẫn bên dưới."
            ),
            f"--- VĂN BẢN GỐC (TIẾNG TRUNG) ---\n{original_text}",
        ]
    )

    if raw_translation:
        prompt_parts.append(f"--- BẢN DỊCH THÔ THAM KHẢO ---\n{raw_translation}")

    norm_matches = _normalize_glossary_pairs(glossary_matches)
    if norm_matches:
        gloss_lines = ["--- BẢNG THUẬT NGỮ BẮT BUỘC ---"]
        for orig, trans in norm_matches:
            gloss_lines.append(f"- {orig} => {trans}")
        prompt_parts.append("\n".join(gloss_lines))

    prompt_parts.extend(
        [
            f"--- BẢN DỊCH HIỆN TẠI CỦA BẠN (CẦN SỬA) ---\n{candidate_display}",
            (
                "--- DANH SÁCH LỖI CẦN SỬA ---\n"
                "[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:\n"
                f"{diag_feedback}"
            ),
            (
                "--- HƯỚNG DẪN ĐIỀU CHỈNH (ANCHOR-AND-PATCH) ---\n"
                "1. Giữ nguyên văn phong, cấu trúc câu và các phần đã dịch tốt của bản dịch hiện tại.\n"
                "2. CHỈ điều chỉnh chính xác các vị trí bị báo lỗi ở trên:\n"
                "   - Khôi phục đúng 100% các ký hiệu hệ thống [|], [||], {0}, {title}, "
                "{0:N0}, {{0:N0}}, [{0}], [{{0}}].\n"
                "   - Đảm bảo thẻ định dạng Unity Rich Text (<color>...</color>, <b>...</b>, v.v.) "
                "được mở và đóng chính xác.\n"
                "   - Sửa đúng thuật ngữ quy định theo bảng đối chiếu.\n"
                "   - Dịch nốt các ký tự chữ Hán còn sót sang Tiếng Việt.\n"
                "3. Tuyệt đối KHÔNG thêm lời giải thích, xin lỗi, ghi chú ngoài lề hay định dạng "
                "markdown (như ``` hoặc **).\n"
                "4. Chỉ trả về DUY NHẤT câu dịch Tiếng Việt hoàn chỉnh sau khi đã sửa."
            ),
        ]
    )

    return "\n\n".join(prompt_parts)
