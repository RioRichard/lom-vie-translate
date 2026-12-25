import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.config import (
    AppConfig,
    ModelConfig,
    ProviderConfig,
    RouteRef,
    TaskConfig,
    TierConfig,
    ValidationConfig,
)
from src.translator import (
    BatchTranslationItem,
    TranslationEngine,
    build_batch_translation_prompt,
    parse_batch_translation_response,
)
from src.utils import build_translation_prompt, preprocess_text


def _make_response(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _build_engine_config(
    *,
    primary: RouteRef,
    fallbacks: list[RouteRef] | None = None,
    max_global_retries: int = 0,
    local_max_retries: int | None = 2,
    local_cooldown: float = 5.0,
    gemini_max_retries: int | None = None,
    gemini_cooldown: float = 12.0,
    openrouter_cooldown: float = 15.0,
    validation: ValidationConfig | None = None,
) -> AppConfig:
    return AppConfig(
        providers={
            "local_openai": ProviderConfig(
                api_base="http://localhost:1234/v1",
                timeout=180.0,
                default_api_key="local-no-key",
                tiers={
                    "local": TierConfig(
                        api_key_env="LOCAL_OPENAI_API_KEYS",
                        max_concurrent=2,
                        rate_limit_delay=0.0,
                        quota_cooldown=local_cooldown,
                        max_retries=local_max_retries,
                    ),
                },
                models={
                    "qwen3-14b": ModelConfig(
                        model_id="openai/qwen3-14b",
                        temperature=0.1,
                        max_tokens=1500,
                    ),
                },
            ),
            "gemini": ProviderConfig(
                timeout=60.0,
                tiers={
                    "free": TierConfig(
                        api_key_env="GEMINI_FREE_API_KEYS",
                        max_concurrent=5,
                        rate_limit_delay=0.0,
                        quota_cooldown=gemini_cooldown,
                        max_retries=gemini_max_retries,
                    ),
                },
                models={
                    "gemma-3-27b": ModelConfig(
                        model_id="gemini/gemma-3-27b-it",
                    ),
                },
            ),
            "openrouter": ProviderConfig(
                timeout=90.0,
                tiers={
                    "free": TierConfig(
                        api_key_env="OPENROUTER_FREE_API_KEYS",
                        max_concurrent=3,
                        rate_limit_delay=0.0,
                        quota_cooldown=openrouter_cooldown,
                        model_suffix=":free",
                    ),
                },
                models={
                    "deepseek-v3": ModelConfig(
                        model_id="openrouter/deepseek/deepseek-chat-v3-0324",
                    ),
                },
            ),
        },
        tasks={
            "translate": TaskConfig(
                primary=primary,
                fallbacks=fallbacks or [],
                max_global_retries=max_global_retries,
            ),
        },
        validation=validation if validation is not None else ValidationConfig(),
    )


async def test_universal_multi_key_rotation_local_and_gemini(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Local OpenAI-compatible provider with multiple keys rotates round-robin
    monkeypatch.setenv("LOCAL_OPENAI_API_KEYS", "local-key-1, local-key-2, local-key-3")
    local_cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b")
    )
    local_engine = TranslationEngine(local_cfg)

    local_mock = AsyncMock(return_value=_make_response("Xin chào"))
    monkeypatch.setattr("src.translator.litellm.acompletion", local_mock)

    for _ in range(4):
        res = await local_engine.translate_text("你好", task_name="translate")
        assert res.succeeded is True
        assert res.text == "Xin chào"

    local_keys_used = [call.kwargs["api_key"] for call in local_mock.call_args_list]
    assert local_keys_used == ["local-key-1", "local-key-2", "local-key-3", "local-key-1"]

    # 2. Gemini free tier with multiple keys also rotates round-robin
    monkeypatch.setenv("GEMINI_FREE_API_KEYS", "gem-key-a, gem-key-b")
    gemini_cfg = _build_engine_config(
        primary=RouteRef(provider="gemini", tier="free", model="gemma-3-27b")
    )
    gemini_engine = TranslationEngine(gemini_cfg)

    gemini_mock = AsyncMock(return_value=_make_response("Đường Môn"))
    monkeypatch.setattr("src.translator.litellm.acompletion", gemini_mock)

    for _ in range(3):
        res = await gemini_engine.translate_text("唐门", task_name="translate")
        assert res.succeeded is True
        assert res.text == "Đường Môn"

    gemini_keys_used = [call.kwargs["api_key"] for call in gemini_mock.call_args_list]
    assert gemini_keys_used == ["gem-key-a", "gem-key-b", "gem-key-a"]


async def test_keyless_local_provider_uses_api_base_and_default_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b")
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(return_value=_make_response("Triệu Hoạt"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("赵活", task_name="translate", name="Hero/Name")

    assert result.succeeded is True
    assert result.text == "Triệu Hoạt"
    assert result.route_used == "local_openai.local.qwen3-14b"

    mock_completion.assert_awaited_once()
    call_kwargs = mock_completion.call_args.kwargs
    assert call_kwargs["api_base"] == "http://localhost:1234/v1"
    assert call_kwargs["api_key"] == "local-no-key"
    assert call_kwargs["model"] == "openai/qwen3-14b"
    assert call_kwargs["num_retries"] == 0


async def test_fallback_chain_recovers_on_second_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    monkeypatch.setenv("GEMINI_FREE_API_KEYS", "gemini-fallback-key")
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        fallbacks=[RouteRef(provider="gemini", tier="free", model="gemma-3-27b")],
        local_max_retries=2,
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        side_effect=[
            RuntimeError("local connection refused 1"),
            RuntimeError("local connection refused 2"),
            _make_response("Bản dịch từ Gemini"),
        ]
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("测试文本", task_name="translate")

    assert result.succeeded is True
    assert result.text == "Bản dịch từ Gemini"
    assert result.route_used == "gemini.free.gemma-3-27b"
    assert result.error is None
    assert mock_completion.await_count == 3
    assert [c.kwargs["model"] for c in mock_completion.call_args_list] == [
        "openai/qwen3-14b",
        "openai/qwen3-14b",
        "gemini/gemma-3-27b-it",
    ]


async def test_unconfigured_cloud_route_skipped_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_FREE_API_KEYS", raising=False)
    monkeypatch.setenv("OPENROUTER_FREE_API_KEYS", "or-live-key")
    cfg = _build_engine_config(
        primary=RouteRef(provider="gemini", tier="free", model="gemma-3-27b"),
        fallbacks=[RouteRef(provider="openrouter", tier="free", model="deepseek-v3")],
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(return_value=_make_response("Dịch qua OpenRouter"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("江湖", task_name="translate")

    assert result.succeeded is True
    assert result.text == "Dịch qua OpenRouter"
    assert result.route_used == "openrouter.free.deepseek-v3"
    mock_completion.assert_awaited_once()
    assert (
        mock_completion.call_args.kwargs["model"]
        == "openrouter/deepseek/deepseek-chat-v3-0324:free"
    )
    assert mock_completion.call_args.kwargs["api_key"] == "or-live-key"

    # When NO routes have credentials, litellm.acompletion is never called at all
    monkeypatch.delenv("OPENROUTER_FREE_API_KEYS", raising=False)
    mock_none = AsyncMock()
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_none)
    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.translator.asyncio.sleep", sleep_mock)

    failed_result = await engine.translate_text("江湖", task_name="translate")
    assert failed_result.succeeded is False
    assert failed_result.text == "江湖"
    assert failed_result.error is not None
    mock_none.assert_not_awaited()
    sleep_mock.assert_not_awaited()


async def test_global_retry_cycle_recovers_after_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_FREE_API_KEYS", "gem-key-1")
    cfg = _build_engine_config(
        primary=RouteRef(provider="gemini", tier="free", model="gemma-3-27b"),
        gemini_max_retries=1,
        gemini_cooldown=17.5,
        max_global_retries=2,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        side_effect=[
            RuntimeError("429 quota exceeded"),
            _make_response("Thành công ở chu kỳ 2"),
        ]
    )
    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    monkeypatch.setattr("src.translator.asyncio.sleep", sleep_mock)

    result = await engine.translate_text("重试测试", task_name="translate")

    assert result.succeeded is True
    assert result.text == "Thành công ở chu kỳ 2"
    assert result.route_used == "gemini.free.gemma-3-27b"
    assert mock_completion.await_count == 2
    sleep_mock.assert_awaited_once_with(17.5)


async def test_exhausting_all_global_retries_returns_failed_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_FREE_API_KEYS", "secret-gemini-key-1234567890")
    cfg = _build_engine_config(
        primary=RouteRef(provider="gemini", tier="free", model="gemma-3-27b"),
        gemini_max_retries=1,
        gemini_cooldown=9.0,
        max_global_retries=2,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        side_effect=RuntimeError("API error with key secret-gemini-key-1234567890")
    )
    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    monkeypatch.setattr("src.translator.asyncio.sleep", sleep_mock)

    original = "无法翻译的原文"
    result = await engine.translate_text(original, task_name="translate")

    assert result.succeeded is False
    assert result.text == original
    assert result.route_used is None
    assert result.error is not None
    # Verify raw key material was sanitized out of error string
    assert "secret-gemini-key-1234567890" not in result.error
    # 1 initial cycle + 2 global retries = 3 calls, 2 cooldown sleeps
    assert mock_completion.await_count == 3
    assert sleep_mock.await_count == 2
    assert all(call.args == (9.0,) for call in sleep_mock.call_args_list)


async def test_prompt_data_dict_string_default_and_num_retries_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b")
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(return_value=_make_response("Kết quả"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    # 1. Dict prompt_data
    res_dict = await engine.translate_text(
        "原文1",
        task_name="translate",
        prompt_data={"prompt": "DICT_CUSTOM_PROMPT"},
    )
    assert res_dict.succeeded is True
    assert mock_completion.call_args.kwargs["messages"] == [
        {"role": "user", "content": "DICT_CUSTOM_PROMPT"}
    ]
    assert mock_completion.call_args.kwargs["num_retries"] == 0

    # 2. String prompt_data
    res_str = await engine.translate_text(
        "原文2",
        task_name="translate",
        prompt_data="STRING_CUSTOM_PROMPT",
    )
    assert res_str.succeeded is True
    assert mock_completion.call_args.kwargs["messages"] == [
        {"role": "user", "content": "STRING_CUSTOM_PROMPT"}
    ]
    assert mock_completion.call_args.kwargs["num_retries"] == 0

    # 3. No prompt_data falls back to build_translation_prompt
    res_default = await engine.translate_text("原文3", task_name="translate")
    assert res_default.succeeded is True
    assert mock_completion.call_args.kwargs["messages"] == [
        {"role": "user", "content": build_translation_prompt("原文3")}
    ]
    assert mock_completion.call_args.kwargs["num_retries"] == 0


async def test_hard_validation_failure_reprompts_with_feedback_and_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=2,
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        side_effect=[
            _make_response("Xin chào"),  # Missing required {title} token
            _make_response("Xin chào{title}"),
        ]
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("你好{title}", task_name="translate")

    assert result.succeeded is True
    assert result.text == "Xin chào{title}"
    assert result.validation_outcome == "clean"
    assert result.validation_retries == 1
    assert result.validation_warnings == []
    assert result.validation_result is not None
    assert result.validation_result.is_clean is True
    assert mock_completion.await_count == 2

    first_prompt = mock_completion.call_args_list[0].kwargs["messages"][0]["content"]
    second_prompt = mock_completion.call_args_list[1].kwargs["messages"][0]["content"]
    assert "[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:" not in first_prompt
    assert "[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:" in second_prompt
    assert first_prompt in second_prompt
    assert "{title}" in second_prompt


async def test_hard_validation_exhaustion_returns_original_failed_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=2,
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        return_value=_make_response("Xin chào"),  # Always misses {title}
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    original = "你好{title}"
    result = await engine.translate_text(original, task_name="translate")

    assert result.succeeded is False
    assert result.text == original
    assert result.route_used is None
    assert result.validation_outcome == "hard_failed"
    assert result.validation_retries == 2
    assert result.error is not None
    assert "hard validation failed" in result.error
    assert result.validation_result is not None
    assert result.validation_result.is_hard_valid is False
    assert mock_completion.await_count == 2


async def test_soft_validation_reprompts_then_accepts_with_warnings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        max_global_retries=0,
        validation=ValidationConfig(soft_max_retries=2),
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        side_effect=[
            _make_response("Xin chào 世界"),
            _make_response("Xin chào 世界"),
            _make_response("Xin chào 世界"),
        ]
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("你好世界", task_name="translate")

    assert result.succeeded is True
    assert result.text == "Xin chào 世界"
    assert result.validation_outcome == "soft_accepted"
    assert result.validation_retries == 2
    assert result.validation_warnings
    assert any("untranslated Chinese characters" in w for w in result.validation_warnings)
    assert mock_completion.await_count == 3
    second_prompt = mock_completion.call_args_list[1].kwargs["messages"][0]["content"]
    assert "[LƯU Ý LỖI BẢN DỊCH TRƯỚC VÀ YÊU CẦU SỬA ĐỔI]:" in second_prompt


async def test_soft_validation_retry_can_converge_to_clean_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        max_global_retries=0,
        validation=ValidationConfig(soft_max_retries=2),
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        side_effect=[
            _make_response("Xin chào 世界"),
            _make_response("Xin chào thế giới"),
        ]
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("你好世界", task_name="translate")

    assert result.succeeded is True
    assert result.text == "Xin chào thế giới"
    assert result.validation_outcome == "clean"
    assert result.validation_retries == 1
    assert result.validation_warnings == []
    assert mock_completion.await_count == 2


async def test_disabled_validation_and_auxiliary_opt_out_skip_validators(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    disabled_cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        validation=ValidationConfig(enabled=False),
    )
    disabled_engine = TranslationEngine(disabled_cfg)

    mock_disabled = AsyncMock(return_value=_make_response("Xin chào"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_disabled)

    disabled_result = await disabled_engine.translate_text("你好{title}", task_name="translate")
    assert disabled_result.succeeded is True
    assert disabled_result.text == "Xin chào"
    assert disabled_result.validation_outcome == "disabled"
    assert disabled_result.validation_retries == 0
    assert mock_disabled.await_count == 1

    enabled_cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
    )
    enabled_engine = TranslationEngine(enabled_cfg)
    mock_aux = AsyncMock(return_value=_make_response('{"self_pronoun": "đệ"}'))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_aux)

    aux_result = await enabled_engine.translate_text(
        "player->npc_elder",
        task_name="translate",
        prompt_data={"prompt": "Return JSON"},
        validate_output=False,
    )
    assert aux_result.succeeded is True
    assert aux_result.text == '{"self_pronoun": "đệ"}'
    assert aux_result.validation_outcome == "not_run"
    assert aux_result.validation_retries == 0
    assert mock_aux.await_count == 1


async def test_auto_heal_integration_heals_spacing_and_preserves_markers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        return_value=_make_response("Xin chào { 0 : N0 } [ | | ] thế giới"),
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    original = "你好{0:N0}\n世界"
    result = await engine.translate_text(original, task_name="translate")

    assert result.succeeded is True
    assert result.validation_outcome == "clean"
    assert result.validation_retries == 0
    assert result.validation_result is not None
    assert result.validation_result.healed_text == "Xin chào {0:N0} [||] thế giới"
    assert result.text == "Xin chào {0:N0} \n thế giới"
    assert mock_completion.await_count == 1
    # Source markers are validated in marker space (newline encoded as [||]).
    assert preprocess_text(original) == "你好{0:N0}[||]世界"


async def test_auto_heal_disabled_fails_spaced_marker_artifacts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        max_global_retries=0,
        validation=ValidationConfig(auto_heal=False),
    )
    engine = TranslationEngine(cfg)

    mock_completion = AsyncMock(
        return_value=_make_response("Xin chào { 0 : N0 } [ | | ] thế giới"),
    )
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    result = await engine.translate_text("你好{0:N0}\n世界", task_name="translate")

    assert result.succeeded is False
    assert result.validation_outcome == "hard_failed"
    assert result.validation_retries == 1
    assert result.validation_result is not None
    assert result.validation_result.is_hard_valid is False
    assert mock_completion.await_count == 1


def test_batch_prompt_and_response_parser_preserve_ids_order_and_glossary() -> None:
    items = [
        BatchTranslationItem(
            item_id="2",
            name="UI/Back",
            original_text="返回",
            raw_translation="Trở về",
            glossary_matches=[("返回", "Quay lại")],
        ),
        BatchTranslationItem(
            item_id="0",
            name="UI/Confirm",
            original_text="确认",
        ),
    ]

    prompt = build_batch_translation_prompt(items)
    assert '"id": "2"' in prompt
    assert '"id": "0"' in prompt
    assert '"name": "UI/Back"' in prompt
    assert '"raw_translation": "Trở về"' in prompt
    assert '"glossary_matches"' in prompt
    assert '"original": "返回"' in prompt
    assert '"translated": "Quay lại"' in prompt
    assert '"translations": [{"id": "<mã id>", "text": "<bản dịch>"}]' in prompt

    improve_prompt = build_batch_translation_prompt(items, mode="improve")
    assert "9. Sử dụng bản dịch thô" in improve_prompt

    fenced = (
        "```json\n"
        '{"translations": [{"id": "0", "text": "Xác nhận"}, '
        '{"id": "2", "text": "Quay lại"}]}\n'
        "```"
    )
    parsed = parse_batch_translation_response(fenced, ["2", "0"])
    assert list(parsed) == ["2", "0"]
    assert parsed == {"2": "Quay lại", "0": "Xác nhận"}

    dict_form = json.dumps({"translations": {"0": "Xác nhận", "2": "Quay lại"}}, ensure_ascii=False)
    assert parse_batch_translation_response(dict_form, ["2", "0"]) == {
        "2": "Quay lại",
        "0": "Xác nhận",
    }

    list_form = json.dumps(
        [{"id": 0, "text": "Xác nhận"}, {"id": "2", "text": "Quay lại"}],
        ensure_ascii=False,
    )
    assert parse_batch_translation_response(list_form, ["0", "2"]) == {
        "0": "Xác nhận",
        "2": "Quay lại",
    }

    invalid_payloads = [
        "not json",
        json.dumps({"translations": [{"id": "0", "text": "Xác nhận"}]}),
        json.dumps(
            {
                "translations": [
                    {"id": "0", "text": "Xác nhận"},
                    {"id": "0", "text": "Xác nhận"},
                    {"id": "2", "text": "Quay lại"},
                ]
            }
        ),
        json.dumps(
            {
                "translations": [
                    {"id": "0", "text": "Xác nhận"},
                    {"id": "2", "text": "Quay lại"},
                    {"id": "3", "text": "Thừa"},
                ]
            }
        ),
        json.dumps({"translations": [{"id": "0", "text": "   "}]}),
        json.dumps({"translations": "invalid"}),
    ]
    for payload in invalid_payloads:
        with pytest.raises(ValueError):
            parse_batch_translation_response(payload, ["0", "2"])


async def test_translate_batch_validates_each_item_in_one_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)
    response_content = json.dumps(
        {
            "translations": [
                {"id": "1", "text": "Xác nhận"},
                {"id": "0", "text": "Xin chào { 0 : N0 }"},
            ]
        },
        ensure_ascii=False,
    )
    mock_completion = AsyncMock(return_value=_make_response(response_content))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    items = [
        BatchTranslationItem("0", "UI/Greet", "你好{0:N0}"),
        BatchTranslationItem("1", "UI/Confirm", "确认"),
    ]
    result = await engine.translate_batch(items, "translate")

    assert result.succeeded is True
    assert mock_completion.await_count == 1
    assert result.route_used == "local_openai.local.qwen3-14b"
    assert result.validation_outcome == "clean"
    assert list(result.items) == ["0", "1"]
    item0 = result.items["0"]
    assert item0.succeeded is True
    assert item0.validation_outcome == "clean"
    assert item0.validation_result is not None
    assert item0.validation_result.healed_text == "Xin chào {0:N0}"
    assert item0.text == "Xin chào {0:N0}"
    assert result.items["1"].text == "Xác nhận"
    sent_prompt = mock_completion.await_args.kwargs["messages"][0]["content"]
    assert '"id": "0"' in sent_prompt
    assert '"id": "1"' in sent_prompt


async def test_translate_batch_hard_invalid_item_fails_entire_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    cfg = _build_engine_config(
        primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
        local_max_retries=1,
        max_global_retries=0,
    )
    engine = TranslationEngine(cfg)
    response_content = json.dumps(
        {
            "translations": [
                {"id": "0", "text": "Xác nhận"},
                {"id": "1", "text": "Cài đặt"},
            ]
        },
        ensure_ascii=False,
    )
    mock_completion = AsyncMock(return_value=_make_response(response_content))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    items = [
        BatchTranslationItem("0", "UI/Confirm", "确认"),
        BatchTranslationItem("1", "UI/Setting", "设置{{0:N0}}"),
    ]
    result = await engine.translate_batch(items, "translate")

    assert result.succeeded is False
    assert result.items == {}
    assert result.validation_outcome == "hard_failed"
    assert result.error is not None
    assert "missing_tokens" in result.error
    assert mock_completion.await_count == 1
