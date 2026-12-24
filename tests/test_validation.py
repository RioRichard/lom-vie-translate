"""Tests for dual-tier validation, auto-healing, and token integrity."""

from __future__ import annotations

import os
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from src.config import ValidationConfig
from src.utils import (
    build_corrective_prompt,
    format_diagnostic_feedback,
    preprocess_text,
)
from src.validation import (
    ValidationResult,
    auto_heal_tokens,
    extract_all_tokens,
    soft_validate_translation,
    validate_translation,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


# =====================================================================
# 1. Auto-Healing Unit Tests
# =====================================================================


def test_auto_heal_spaced_injected_breaks() -> None:
    raw = "Câu 1[ || ]Câu 2[ | | ]Câu 3[ | ]Câu 4"
    assert auto_heal_tokens(raw) == "Câu 1[||]Câu 2[||]Câu 3[|]Câu 4"


def test_auto_heal_single_and_double_brace_tokens() -> None:
    raw = "Đâm người +{ 0 : N0 } với { title }, cộng {{ 0 : N0 }} và {{ title }}"
    assert auto_heal_tokens(raw) == ("Đâm người +{0:N0} với {title}, cộng {{0:N0}} và {{title}}")


def test_auto_heal_bracketed_params_and_digits() -> None:
    raw = "Trang bị [ {{ 0 }} ], [ { 0 } ], [ { title } ], [ 0 ]"
    assert auto_heal_tokens(raw) == "Trang bị [{{0}}], [{0}], [{title}], [0]"


def test_auto_heal_rich_text_tags() -> None:
    raw = (
        "< color = #FF0000 >Đỏ</ color > "
        "< b >Đậm</ b > "
        "< size = 20 >To</ size > "
        "< sprite name = gold >"
    )
    assert auto_heal_tokens(raw) == (
        "<color=#FF0000>Đỏ</color> <b>Đậm</b> <size=20>To</size> <sprite name=gold>"
    )


def test_auto_heal_combined_sentence_and_preserves_plain_vietnamese() -> None:
    raw = "Sát thương +{ 0 : N0 }[ || ]Nhận < color = #00FF00 >[ {{ 1 }} ]</ color >[ | ]Hết"
    assert auto_heal_tokens(raw) == (
        "Sát thương +{0:N0}[||]Nhận <color=#00FF00>[{{1}}]</color>[|]Hết"
    )

    plain = "Xin chào, Triệu Hoạt! Đường Môn đang chờ."
    assert auto_heal_tokens(plain) == plain
    assert auto_heal_tokens("") == ""
    assert auto_heal_tokens(None) == ""  # type: ignore[arg-type]


# =====================================================================
# 2. Marker-Space, Hard Validators & Clean Baselines
# =====================================================================


def test_preprocess_marker_space_validation_and_missing_breaks() -> None:
    orig = preprocess_text("第一行\r\n第二行\n第三行")
    assert orig == "第一行[|][||]第二行[||]第三行"

    trans = "Dòng một[ | ][ || ]Dòng hai[ || ]Dòng ba"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is True
    assert res.is_clean is True
    assert res.healed_text == "Dòng một[|][||]Dòng hai[||]Dòng ba"

    missing = validate_translation(orig, "Dòng một Dòng hai Dòng ba")
    assert missing.is_hard_valid is False
    assert "[|]" in missing.missing_tokens
    assert "[||]" in missing.missing_tokens


def test_token_integrity_preserves_full_marker_inventory() -> None:
    orig = "伤害+{{0:N0}}，[{0}]，[{{0}}]，{0:N0}，{title}，{{title}}，[|]，[||]"
    assert extract_all_tokens(orig) == [
        "{{0:N0}}",
        "[{0}]",
        "[{{0}}]",
        "{0:N0}",
        "{title}",
        "{{title}}",
        "[|]",
        "[||]",
    ]

    trans = "Sát thương+{{0:N0}}, [{0}], [{{0}}], {0:N0}, {title}, {{title}}, [|], [||]"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is True
    assert res.is_clean is True
    assert res.missing_tokens == []
    assert res.extra_tokens == []


def test_token_integrity_reports_missing_and_extra_tokens() -> None:
    orig = "你{0:N0}[|]好[||]"
    trans = "Bạn[|]{1:N0} tốt[|]"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is False
    assert "{0:N0}" in res.missing_tokens
    assert "[||]" in res.missing_tokens
    assert "{1:N0}" in res.extra_tokens
    assert "[|]" in res.extra_tokens
    assert any(i.category == "token_integrity" for i in res.issues)
    assert any("Missing required tokens" in msg for msg in res.warning_messages)
    assert any("Unexpected extra tokens" in msg for msg in res.warning_messages)


def test_token_integrity_bracketed_placeholder_does_not_collide() -> None:
    orig = "造成伤害[{0}]，附加{0}点"
    valid = "Gây sát thương [{0}], cộng {0} điểm"
    res_valid = validate_translation(orig, valid)
    assert res_valid.is_hard_valid is True
    assert res_valid.missing_tokens == []
    assert res_valid.extra_tokens == []

    bracket_dropped = "Gây sát thương {0}, cộng {0} điểm"
    res_invalid = validate_translation(orig, bracket_dropped)
    assert res_invalid.is_hard_valid is False
    assert "[{0}]" in res_invalid.missing_tokens
    assert "{0}" not in res_invalid.missing_tokens


def test_auto_heal_prevents_false_hard_failure() -> None:
    orig = "<b>你好</b>+{0:N0}[|]"
    trans = "< b >Xin chào</ b >+{ 0 : N0 }[ | ]"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is True
    assert res.is_clean is True
    assert res.healed_text == "<b>Xin chào</b>+{0:N0}[|]"


def test_output_existence_empty_none_and_whitespace() -> None:
    for raw in (None, "", "   \n\t  "):
        res = validate_translation("你好", raw)
        assert res.is_hard_valid is False
        assert res.is_clean is False
        assert any(i.category == "output_existence" for i in res.issues)


@pytest.mark.parametrize(
    "placeholder",
    ["null", "None", " nil ", "undefined", "(null)", "[empty]", "TODO", "(trống)", "N/A"],
)
def test_output_existence_rejects_placeholders(placeholder: str) -> None:
    res = validate_translation("你好", placeholder)
    assert res.is_hard_valid is False
    assert any(i.category == "output_existence" for i in res.issues)


# =====================================================================
# 3. Rich-Text Tag Integrities
# =====================================================================


def test_rich_text_balanced_and_void_tags_valid() -> None:
    orig = "<color=#FF0000><b>你好</b></color> <sprite name=gold> <quad material=mat>"
    trans = "<color=#FF0000><b>Xin chào</b></color> <sprite name=gold> <quad material=mat>"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is True
    assert res.is_clean is True
    assert res.corrupted_tags == []


def test_rich_text_unclosed_and_unmatched_closing_tags() -> None:
    unclosed = validate_translation("<b>Văn bản gốc</b>", "<b>Văn bản dịch")
    assert unclosed.is_hard_valid is False
    assert any(i.category == "rich_text_tag_integrity" for i in unclosed.issues)
    assert any("chưa được đóng" in tag for tag in unclosed.corrupted_tags)

    unmatched = validate_translation("Văn bản gốc", "Văn bản dịch</b>")
    assert unmatched.is_hard_valid is False
    assert any("không có thẻ mở tương ứng" in tag for tag in unmatched.corrupted_tags)


def test_rich_text_mismatched_nesting() -> None:
    orig = "<b><color=#FF0000>Văn bản gốc</color></b>"
    trans = "<b><color=#FF0000>Văn bản dịch</b></color>"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is False
    assert any("không khớp thứ tự lồng" in tag for tag in res.corrupted_tags)


def test_rich_text_missing_and_extra_attribute_tags() -> None:
    orig = "<color=#FF0000>Cảnh báo</color>"
    altered = validate_translation(orig, "<color>Cảnh báo</color>")
    assert altered.is_hard_valid is False
    assert any("Thiếu hoặc sai thuộc tính" in tag for tag in altered.corrupted_tags)

    extra = validate_translation(
        "<b>Nội dung</b>",
        "<b><color=#FF0000>Nội dung</color></b>",
    )
    assert extra.is_hard_valid is False
    assert any("xuất hiện thừa" in tag for tag in extra.corrupted_tags)


# =====================================================================
# 4. Soft Validators
# =====================================================================


def test_lingering_cjk_detects_standard_extended_a_and_compatibility() -> None:
    orig = "Kiểm tra chữ hiếm"
    trans = "Kiểm tra chữ hiếm: 世界 \u3400 \uf90e"
    res = validate_translation(orig, trans)
    assert res.is_hard_valid is True
    assert res.is_soft_valid is False
    assert res.has_untranslated_cjk is True
    assert {"世", "界", "\u3400", "\uf90e"}.issubset(set(res.untranslated_cjk))
    assert any("untranslated Chinese characters" in msg for msg in res.warning_messages)


def test_verbatim_identity_and_numeric_ascii_exemption() -> None:
    orig = "唐门弟子听令，准备迎敌！"
    res = validate_translation(orig, orig)
    assert res.is_soft_valid is False
    assert any(i.category == "verbatim_identity" for i in res.issues)

    numeric = validate_translation("100", "100")
    assert numeric.is_clean is True
    assert not any(i.category == "verbatim_identity" for i in numeric.issues)


def test_glossary_compliance_variants() -> None:
    orig = "赵活来到了唐门"
    glossary = [("赵活", "Triệu Hoạt"), ("唐门", "Đường Môn")]

    valid = validate_translation(
        orig,
        "Triệu Hoạt đã đến Đường Môn",
        glossary_matches=glossary,
    )
    assert valid.is_soft_valid is True
    assert valid.missing_glossary == []

    lowercase = validate_translation(
        orig,
        "triệu hoạt đã đến đường môn",
        glossary_matches=glossary,
    )
    assert lowercase.is_soft_valid is True

    nfd_text = unicodedata.normalize("NFD", "Triệu Hoạt đã đến Đường Môn")
    nfd = validate_translation(orig, nfd_text, glossary_matches=glossary)
    assert nfd.is_soft_valid is True

    dict_format = validate_translation(
        "南宫伯伯",
        "Nam Cung bá bá",
        glossary_matches=[{"source": "南宫伯伯", "target": "Nam Cung bá bá"}],
    )
    assert dict_format.is_soft_valid is True

    missing = validate_translation(
        orig,
        "Tiểu Hoạt đã đến phái họ Đường",
        glossary_matches=glossary,
    )
    assert missing.is_soft_valid is False
    assert "赵活=Triệu Hoạt" in missing.missing_glossary
    assert "唐门=Đường Môn" in missing.missing_glossary


def test_length_ratio_extremes_and_boundaries() -> None:
    long_orig = "你好你好你好"  # 6 chars
    max_valid = validate_translation(long_orig, "a" * 36)  # ratio 6.0
    assert max_valid.is_soft_valid is True
    max_invalid = validate_translation(long_orig, "a" * 37)  # ratio > 6.0
    assert max_invalid.is_soft_valid is False
    assert any(i.category == "length_ratio" for i in max_invalid.issues)

    ten_orig = "你好" * 5  # 10 chars
    min_valid = validate_translation(ten_orig, "abc")  # ratio 0.3
    assert min_valid.is_soft_valid is True
    min_invalid = validate_translation(ten_orig, "ab")  # ratio < 0.3
    assert min_invalid.is_soft_valid is False
    assert any(i.category == "length_ratio" for i in min_invalid.issues)

    short_valid = validate_translation("走", "a" * 60)
    assert short_valid.is_soft_valid is True
    short_invalid = validate_translation("走", "a" * 61)
    assert short_invalid.is_soft_valid is False
    assert any(i.category == "length_ratio" for i in short_invalid.issues)


# =====================================================================
# 5. Orchestration, Diagnostics & Import Hygiene
# =====================================================================


def test_diagnostic_feedback_formatting() -> None:
    orig = "获得技能+{0:N0}，前往唐门"
    trans = "Nhận kỹ năng, đi đến 唐门"
    res = validate_translation(
        orig,
        trans,
        glossary_matches=[("唐门", "Đường Môn")],
    )
    feedback = res.diagnostic_feedback

    assert "[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:" in feedback
    assert "❌ [LỖI KÝ HIỆU HỆ THỐNG]" in feedback
    assert "{0:N0}" in feedback
    assert "⚠️ [CẢNH BÁO SÓT CHỮ HÁN]" in feedback
    assert "⚠️ [CẢNH BÁO THUẬT NGỮ BẮT BUỘC]" in feedback
    assert "唐门=Đường Môn" in feedback
    assert "Vui lòng dịch lại câu thoại trên" in feedback


def test_validation_result_defaults_alias_and_feedback_empty() -> None:
    default = ValidationResult(healed_text="Văn bản dịch")
    assert default.is_hard_valid is True
    assert default.is_soft_valid is True
    assert default.is_clean is True
    assert default.missing_tokens == []
    assert default.warning_messages == []
    assert default.diagnostic_feedback == ""

    via_validate = validate_translation("你好", "Xin chào")
    via_soft = soft_validate_translation("你好", "Xin chào")
    assert via_validate == via_soft
    assert via_validate.is_clean is True


def test_import_src_validation_has_zero_side_effects(tmp_path: Path) -> None:
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{REPO_ROOT}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else str(REPO_ROOT)
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import src.validation; print(len(src.validation.DEFAULT_HARD_VALIDATORS))",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert result.stdout.strip() == "3"
    assert list(tmp_path.iterdir()) == []


def test_validate_translation_auto_heal_flag_and_config_toggle() -> None:
    orig = preprocess_text("你好\n世界")
    raw = "Xin chào [ | | ] thế giới"

    healed = validate_translation(orig, raw)
    assert healed.is_clean is True
    assert healed.healed_text == "Xin chào [||] thế giới"

    not_healed = validate_translation(orig, raw, auto_heal=False)
    assert not_healed.is_hard_valid is False
    assert "[||]" in not_healed.missing_tokens

    via_config = validate_translation(
        orig,
        raw,
        validation_config=ValidationConfig(auto_heal=False),
    )
    assert via_config.is_hard_valid is False

    override = validate_translation(
        orig,
        raw,
        auto_heal=True,
        validation_config=ValidationConfig(auto_heal=False),
    )
    assert override.is_clean is True


def test_validation_config_validator_toggles_and_thresholds() -> None:
    orig = "测试[|]文本"
    raw = "Bản dịch thiếu mã"
    default_res = validate_translation(orig, raw)
    assert default_res.is_hard_valid is False

    toggled = validate_translation(
        orig,
        raw,
        validation_config=ValidationConfig(token_integrity=False),
    )
    assert toggled.is_hard_valid is True
    assert toggled.is_clean is True
    assert toggled.missing_tokens == []

    lingering_disabled = validate_translation(
        "你好世界",
        "Xin chào 世界",
        validation_config=ValidationConfig(lingering_cjk=False),
    )
    assert lingering_disabled.is_clean is True
    assert lingering_disabled.has_untranslated_cjk is False

    custom = ValidationConfig(
        length_ratio_min=0.5,
        length_ratio_max=2.0,
        length_ratio_min_chars=4,
        short_phrase_max_chars=10,
    )
    too_short = validate_translation("abcd", "a", validation_config=custom)
    assert too_short.is_soft_valid is False
    assert any(issue.category == "length_ratio" for issue in too_short.issues)

    too_long = validate_translation("abcd", "a" * 9, validation_config=custom)
    assert too_long.is_soft_valid is False
    assert any(issue.category == "length_ratio" for issue in too_long.issues)

    # Default min_chars=6 intentionally ignores this short 4-char source.
    assert validate_translation("abcd", "a").is_clean is True


def test_diagnostic_feedback_and_corrective_prompt_helpers() -> None:
    orig = "你好{title}"
    bad = "Xin chào"
    glossary = [("你好", "Xin chào")]
    res = validate_translation(orig, bad, glossary_matches=glossary)

    feedback = format_diagnostic_feedback(
        res,
        glossary_matches=glossary,
        original_text=orig,
    )
    assert "❌ [LỖI KÝ HIỆU HỆ THỐNG]" in feedback
    assert "{title}" in feedback

    prompt = build_corrective_prompt(
        original_text=orig,
        failed_translation=bad,
        val_result=res,
        base_prompt="BASE_PROMPT",
        glossary_matches=glossary,
        raw_translation="Bản dịch thô",
    )
    assert "BASE_PROMPT" in prompt
    assert "--- BẢN DỊCH HIỆN TẠI CỦA BẠN (CẦN SỬA) ---\nXin chào" in prompt
    assert "--- DANH SÁCH LỖI CẦN SỬA ---" in prompt
    assert "[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:" in prompt
    assert "--- HƯỚNG DẪN ĐIỀU CHỈNH (ANCHOR-AND-PATCH) ---" in prompt
    assert "你好 => Xin chào" in prompt
    assert "Bản dịch thô" in prompt

    empty_res = validate_translation("你好", "")
    empty_prompt = build_corrective_prompt(
        original_text="你好",
        failed_translation="",
        val_result=empty_res,
    )
    assert "(Không có phản hồi / nội dung rỗng)" in empty_prompt
    assert "LỖI NỘI DUNG TRỐNG" in empty_prompt

    assert format_diagnostic_feedback(None) == ""
    assert format_diagnostic_feedback(ValidationResult(healed_text="ổn định")) == ""
