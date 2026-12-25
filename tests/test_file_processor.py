import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.config import (
    AppConfig,
    BatchingConfig,
    ModelConfig,
    ProviderConfig,
    RouteRef,
    RunConfig,
    TaskConfig,
    TierConfig,
    ValidationConfig,
)
from src.file_processor import (
    CHECKPOINT_FILENAME,
    FAILED_ENTRIES_FILENAME,
    CheckpointManager,
    _process_and_store_results,
    classify_entry_category,
    is_batch_eligible_entry,
    load_checkpoint_state,
    load_failed_entries_report,
    process_entry,
    process_json_file,
    retry_failed_entries,
    write_failed_entries_report,
)
from src.logger import TranslationLogger
from src.main import build_parser, file_producer, main_async
from src.translator import TranslationEngine, TranslationResult
from src.utils import CONTEXT_AWARE_IMPROVE_RULE_PROMPT, IMPROVE_RULE_PROMPT


def _make_local_engine(
    *,
    max_retries: int = 2,
    validation: ValidationConfig | None = None,
    batching: BatchingConfig | None = None,
) -> TranslationEngine:
    cfg = AppConfig(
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
                        quota_cooldown=5.0,
                        max_retries=max_retries,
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
        },
        tasks={
            "translate": TaskConfig(
                primary=RouteRef(provider="local_openai", tier="local", model="qwen3-14b"),
                max_global_retries=0,
            ),
        },
        validation=validation if validation is not None else ValidationConfig(),
        batching=batching if batching is not None else BatchingConfig(),
    )
    return TranslationEngine(cfg)


def _make_response(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _write_cli_test_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "test_config.toml"
    config_path.write_text(
        """[run]
mode = "translate"
input_dir = "unused_input"
output_dir = "unused_output"
glossary_dir = "unused_glossary"
auto_sync_glossary = false
max_concurrent_file_opens = 4

[providers.local]
default_api_key = "test-key"
timeout = 10.0

[providers.local.tiers.t]
max_concurrent = 1
rate_limit_delay = 0.0
quota_cooldown = 0.0
max_retries = 1

[providers.local.models.m]
model_id = "openai/test-model"
temperature = 0.0
max_tokens = 100

[tasks.translate]
primary = { provider = "local", tier = "t", model = "m" }
max_global_retries = 0

[tasks.improve]
primary = { provider = "local", tier = "t", model = "m" }
max_global_retries = 0

[validation]
enabled = true
""",
        encoding="utf-8",
    )
    return config_path


async def test_multiline_cache_hit_preserves_newlines_and_skips_duplicate_llm_call(
    tmp_path: Path,
) -> None:
    multiline_zh = "第一行对话\n第二行对话"
    multiline_vi = "Lời thoại dòng 1\nLời thoại dòng 2"

    source_data = {
        "Language": "ChineseSimplified",
        "entries": {
            "Array": [
                {"Name": "Story/Line1", "Text": multiline_zh},
                {"Name": "Story/Line2", "Text": multiline_zh},
            ]
        },
    }
    source_file = tmp_path / "story.json"
    file_content = json.dumps(source_data, ensure_ascii=False)
    source_file.write_text(file_content, encoding="utf-8")

    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(
            text=multiline_vi,
            succeeded=True,
            route_used="local_openai.local.qwen3-14b",
        )
    )

    json_output_dir = tmp_path / "json_out"
    all_data_dict: list[dict] = []
    translation_pairs: dict[str, str] = {}
    run_stats = {
        "from_cache": 0,
        "from_glossary": 0,
        "special_chars": 0,
        "empty": 0,
        "from_pairs": 0,
        "failed": 0,
    }

    # max_concurrent=1 ensures the first duplicate completes and populates translation_pairs
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=all_data_dict,
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=json_output_dir,
        run_stats=run_stats,
        max_concurrent=1,
    )

    # LLM called only once; second identical multiline entry reused translation_pairs cache
    engine.translate_text.assert_awaited_once()
    assert run_stats["from_pairs"] == 1
    assert run_stats["failed"] == 0
    assert translation_pairs[multiline_zh] == multiline_vi

    output_data = json.loads((json_output_dir / "story.json").read_text(encoding="utf-8"))
    out_entries = output_data["entries"]["Array"]
    assert out_entries[0]["Text"] == multiline_vi
    assert out_entries[1]["Text"] == multiline_vi
    assert "\n" in out_entries[0]["Text"]
    assert "\\n" not in out_entries[0]["Text"]


async def test_failed_translation_increments_failed_stat_and_is_not_cached() -> None:
    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(
            text="无法翻译的句子",
            succeeded=False,
            error="All routes exhausted",
        )
    )

    translate_pairs: dict[str, str] = {}
    run_stats = {"failed": 0, "from_pairs": 0}
    entry = {"Name": "Story/Fail1", "Text": "无法翻译的句子"}

    first_res = await process_entry(
        entry=entry,
        translate_pairs=translate_pairs,
        engine=engine,
        mode="translate",
        run_stats=run_stats,
    )

    assert first_res == {"Name": "Story/Fail1", "Text": "无法翻译的句子"}
    assert run_stats["failed"] == 1
    assert run_stats["from_pairs"] == 0
    assert "无法翻译的句子" not in translate_pairs
    assert translate_pairs == {}

    # A subsequent identical entry must call the engine again rather than hitting a poisoned cache
    await process_entry(
        entry={"Name": "Story/Fail2", "Text": "无法翻译的句子"},
        translate_pairs=translate_pairs,
        engine=engine,
        mode="translate",
        run_stats=run_stats,
    )
    assert engine.translate_text.await_count == 2
    assert run_stats["failed"] == 2
    assert translate_pairs == {}


async def test_process_and_store_results_supports_array_and_direct_list_in_improve_mode() -> None:
    original_entries = [
        {"Name": "Dialogue/1", "Text": "你好"},
        {"Name": "Dialogue/2", "Text": "再见"},
    ]
    translations = [
        {"Name": "Dialogue/1", "Text": "Xin chào"},
        {"Name": "Dialogue/2", "Text": "Tạm biệt"},
    ]

    # 1. entries.Array format for raw translated content
    raw_array_content = json.dumps(
        {
            "Language": "Vietnamese",
            "entries": {
                "Array": [
                    {"Name": "Dialogue/1", "Text": "  Chào thô  "},
                    {"Name": "Dialogue/2", "Text": "Tạm biệt thô"},
                ]
            },
        },
        ensure_ascii=False,
    )
    array_results: list[dict] = []
    await _process_and_store_results(
        file_name="array_test.json",
        translations=translations,
        original_entries=original_entries,
        all_data_dict=array_results,
        mode="improve",
        translated_file_content=raw_array_content,
    )
    assert array_results == [
        {"Name": "Dialogue/1", "Original": "你好", "Raw": "Chào thô", "Translated": "Xin chào"},
        {"Name": "Dialogue/2", "Original": "再见", "Raw": "Tạm biệt thô", "Translated": "Tạm biệt"},
    ]

    # 2. Direct-list entries format for raw translated content
    raw_direct_content = json.dumps(
        {
            "Language": "Vietnamese",
            "entries": [
                {"Name": "Dialogue/1", "Text": "Chào bản list"},
                {"Name": "Dialogue/2", "Text": "Hẹn gặp lại bản list"},
            ],
        },
        ensure_ascii=False,
    )
    direct_results: list[dict] = []
    await _process_and_store_results(
        file_name="direct_test.json",
        translations=translations,
        original_entries=original_entries,
        all_data_dict=direct_results,
        mode="improve",
        translated_file_content=raw_direct_content,
    )
    assert direct_results == [
        {
            "Name": "Dialogue/1",
            "Original": "你好",
            "Raw": "Chào bản list",
            "Translated": "Xin chào",
        },
        {
            "Name": "Dialogue/2",
            "Original": "再见",
            "Raw": "Hẹn gặp lại bản list",
            "Translated": "Tạm biệt",
        },
    ]


async def test_file_producer_skips_english_and_queues_late_language_chinese(
    tmp_path: Path,
) -> None:
    en_file = tmp_path / "en.json"
    en_file.write_text(
        json.dumps({"Language": "English", "entries": [{"Name": "A", "Text": "Hello"}]}),
        encoding="utf-8",
    )

    zh_fast_file = tmp_path / "zh_fast.json"
    zh_fast_file.write_text(
        json.dumps(
            {"Language": "ChineseSimplified", "entries": [{"Name": "B", "Text": "你好"}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # Put >5KB of entries BEFORE "Language" so it lies past the 4096-byte fast-path read
    padded_entries = [
        {"Name": f"Entry/{i:04d}", "Text": f"Padding text block number {i:04d} " + ("x" * 60)}
        for i in range(60)
    ]
    zh_late_payload = {"entries": padded_entries, "Language": "ChineseSimplified"}
    zh_late_str = json.dumps(zh_late_payload, ensure_ascii=False)
    assert zh_late_str.index('"Language"') > 5000

    zh_late_file = tmp_path / "zh_late.json"
    zh_late_file.write_text(zh_late_str, encoding="utf-8")

    # Non-Chinese file with "Language" after byte 4096 must also be skipped
    jp_late_str = json.dumps({"entries": padded_entries, "Language": "Japanese"})
    assert jp_late_str.index('"Language"') > 5000
    jp_late_file = tmp_path / "jp_late.json"
    jp_late_file.write_text(jp_late_str, encoding="utf-8")

    queue: asyncio.Queue = asyncio.Queue()
    semaphore = asyncio.Semaphore(4)

    await file_producer(
        file_paths=[en_file, zh_fast_file, zh_late_file, jp_late_file],
        queue=queue,
        semaphore=semaphore,
        progress_bar=None,
        mode="translate",
        translated_dir=None,
    )

    queued_items = []
    while not queue.empty():
        queued_items.append(await queue.get())

    queued_names = {Path(item[0]).name for item in queued_items}
    assert queued_names == {"zh_fast.json", "zh_late.json"}

    queued_by_name = {Path(item[0]).name: item[1] for item in queued_items}
    parsed_late = json.loads(queued_by_name["zh_late.json"])
    assert parsed_late["Language"] == "ChineseSimplified"
    assert len(parsed_late["entries"]) == 60


def test_logger_run_summary_math_and_no_implicit_logs_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    test_logger = TranslationLogger()
    captured: list[str] = []
    monkeypatch.setattr(test_logger, "info", lambda msg, *args, **kwargs: captured.append(str(msg)))

    # 20 - from_cache(2) - from_glossary(3) - from_reuse_translation(4)
    #    - empty_lines(1) - special_chars(2) - failed(3) = 5
    test_logger.run_summary(
        files_processed=3,
        total_translations=20,
        total_time=1.25,
        from_cache=2,
        from_glossary=3,
        empty_lines=1,
        special_chars=2,
        from_reuse_translation=4,
        failed=3,
    )

    assert len(captured) == 1
    summary_text = captured[0]
    assert "New Translations: 5" in summary_text
    assert "Reuse Translations: 4" in summary_text
    assert "Failed: 3" in summary_text
    assert "Validation Warnings (accepted): 0" in summary_text
    assert "Validation Re-prompts: 0" in summary_text
    assert "Validation Failures: 0" in summary_text

    # Clamped at 0 when deductions exceed total_translations
    test_logger.run_summary(
        files_processed=1,
        total_translations=4,
        total_time=0.5,
        from_reuse_translation=3,
        failed=5,
    )
    assert "New Translations: 0" in captured[1]

    # Without enable_file_logging(), no logs/ directory is created
    assert not (tmp_path / "logs").exists()


async def test_context_safe_caching_prevents_cross_speaker_collision_and_keeps_pairs_clean() -> (
    None
):
    engine = MagicMock()
    engine.translate_text = AsyncMock(
        side_effect=[
            TranslationResult(text="Đi thôi sư huynh!", succeeded=True),
            TranslationResult(text="Đi thôi sư phụ!", succeeded=True),
            TranslationResult(text="Đi thôi!", succeeded=True),
        ]
    )

    translate_pairs: dict[str, str] = {}
    contextual_pairs: dict[str, str] = {}
    run_stats = {"from_pairs": 0, "failed": 0}

    # Two distinct story entries with identical Chinese text must NOT collide via translate_pairs
    res1 = await process_entry(
        entry={"Name": "Story/S1_1", "Text": "走吧。"},
        translate_pairs=translate_pairs,
        engine=engine,
        prompt_data={"story_context_header": "Cảnh: S1\nNgười nói: Triệu Hoạt"},
        run_stats=run_stats,
        contextual_pairs=contextual_pairs,
    )
    res2 = await process_entry(
        entry={"Name": "Story/S1_2", "Text": "走吧。"},
        translate_pairs=translate_pairs,
        engine=engine,
        prompt_data={"story_context_header": "Cảnh: S1\nNgười nói: Đường Bố Y"},
        run_stats=run_stats,
        contextual_pairs=contextual_pairs,
    )
    # Exact same (Name, Original) hits contextual_pairs without an extra LLM call
    res1_repeat = await process_entry(
        entry={"Name": "Story/S1_1", "Text": "走吧。"},
        translate_pairs=translate_pairs,
        engine=engine,
        prompt_data={"story_context_header": "Cảnh: S1\nNgười nói: Triệu Hoạt"},
        run_stats=run_stats,
        contextual_pairs=contextual_pairs,
    )

    assert res1 == {"Name": "Story/S1_1", "Text": "Đi thôi sư huynh!"}
    assert res2 == {"Name": "Story/S1_2", "Text": "Đi thôi sư phụ!"}
    assert res1_repeat == {"Name": "Story/S1_1", "Text": "Đi thôi sư huynh!"}
    assert run_stats["from_pairs"] == 1
    # Clean translate_pairs must have no 'Name::Original' keys and no story-contextual entries
    assert translate_pairs == {}

    # Non-contextual UI entry still populates and reuses clean translate_pairs
    res_ui = await process_entry(
        entry={"Name": "UI/Go", "Text": "走吧。"},
        translate_pairs=translate_pairs,
        engine=engine,
        prompt_data={"story_context_header": None},
        run_stats=run_stats,
        contextual_pairs=contextual_pairs,
    )
    assert res_ui == {"Name": "UI/Go", "Text": "Đi thôi!"}
    assert translate_pairs == {"走吧。": "Đi thôi!"}
    assert engine.translate_text.await_count == 3


async def test_process_json_file_flowchart_execution_order_and_sliding_window(
    tmp_path: Path,
) -> None:
    # Entries in JSON are intentionally NOT in script execution order:
    # Script execution order is L1 -> L2 -> L3, while UI/Confirm is unmapped.
    source_data = {
        "Language": "ChineseSimplified",
        "entries": {
            "Array": [
                {"Name": "Story/S1_L2", "Text": "走吧。"},
                {"Name": "UI/Confirm", "Text": "确认"},
                {"Name": "Story/S1_L1", "Text": "师弟准备好了吗？"},
                {"Name": "Story/S1_L3", "Text": "走吧。"},
            ]
        },
    }
    source_file = tmp_path / "story_mixed.json"
    file_content = json.dumps(source_data, ensure_ascii=False)
    source_file.write_text(file_content, encoding="utf-8")

    line1 = SimpleNamespace(
        key="Story/S1_L1",
        line_type="dialogue",
        speaker_id="brother1",
        speaker_custom_name=None,
        portrait_mood="normal",
        listeners_on_stage=["player"],
        branch_path="main",
    )
    line2 = SimpleNamespace(
        key="Story/S1_L2",
        line_type="dialogue",
        speaker_id="player",
        speaker_custom_name=None,
        portrait_mood="determined",
        listeners_on_stage=["brother1"],
        branch_path="main",
    )
    line3 = SimpleNamespace(
        key="Story/S1_L3",
        line_type="dialogue",
        speaker_id="brother1",
        speaker_custom_name=None,
        portrait_mood="serious",
        listeners_on_stage=["player"],
        branch_path="main",
    )
    script = SimpleNamespace(
        script_id="S1",
        title_zh="下山",
        ending_ids=[],
        lines=[line1, line2, line3],
    )

    class StubFlowchart:
        characters = {
            "player": SimpleNamespace(vi_name="Triệu Hoạt", zh_name="赵活", zh_title=""),
            "brother1": SimpleNamespace(vi_name="Đường Bố Y", zh_name="唐布衣", zh_title=""),
        }
        scripts = {"S1": script}

        def get_line_context(self, key: str, window: int = 4, lookahead: int = 1):
            order = [line1, line2, line3]
            for idx, node in enumerate(order):
                if node.key == key:
                    prev_lines = order[max(0, idx - window) : idx] if window > 0 else []
                    next_lines = order[idx + 1 : idx + 1 + lookahead] if lookahead > 0 else []
                    return SimpleNamespace(
                        script=script,
                        line=node,
                        prev_lines=prev_lines,
                        next_lines=next_lines,
                    )
            return None

    class StubMatrix:
        def resolve_pair(self, speaker_id: str, listener_id: str, script_id=None, branch_path=None):
            if speaker_id == "player":
                return SimpleNamespace(
                    self_pronoun="đệ",
                    target_pronoun="đại sư huynh",
                    third_person="huynh ấy",
                    tone="tôn kính",
                    stage_id="disciple",
                )
            return SimpleNamespace(
                self_pronoun="ta",
                target_pronoun="sư đệ",
                third_person="hắn",
                tone="ôn hòa",
                stage_id="senior",
            )

    call_order: list[str] = []
    prompts_by_name: dict[str, str] = {}
    outputs_by_name = {
        "Story/S1_L1": "Sư đệ chuẩn bị xong chưa?",
        "Story/S1_L2": "Đệ sẵn sàng rồi, đại sư huynh đi thôi!",
        "Story/S1_L3": "Đi thôi, sư đệ!",
        "UI/Confirm": "Xác nhận",
    }

    async def fake_translate_text(**kwargs):
        name = kwargs["name"]
        call_order.append(name)
        prompts_by_name[name] = kwargs["prompt_data"]["prompt"]
        return TranslationResult(text=outputs_by_name[name], succeeded=True)

    engine = MagicMock()
    engine.translate_text = AsyncMock(side_effect=fake_translate_text)

    json_output_dir = tmp_path / "json_out"
    all_data_dict: list[dict] = []
    translation_pairs: dict[str, str] = {}
    run_stats = {
        "from_cache": 0,
        "from_glossary": 0,
        "special_chars": 0,
        "empty": 0,
        "from_pairs": 0,
        "failed": 0,
    }

    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=all_data_dict,
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=json_output_dir,
        run_stats=run_stats,
        max_concurrent=4,
        flowchart=StubFlowchart(),
        relationship_matrix=StubMatrix(),
        dialogue_window=2,
    )

    # Mapped script lines executed in flowchart order L1 -> L2 -> L3
    story_order = [name for name in call_order if name.startswith("Story/")]
    assert story_order == ["Story/S1_L1", "Story/S1_L2", "Story/S1_L3"]
    assert "UI/Confirm" in call_order
    # L2 and L3 have identical text "走吧。" but different speakers; neither collided via cache
    assert engine.translate_text.await_count == 4

    # L1 saw L2 lookahead
    assert "Lời thoại kế tiếp" in prompts_by_name["Story/S1_L1"]
    assert "Triệu Hoạt (赵活): 走吧。" in prompts_by_name["Story/S1_L1"]

    # L2 saw translated L1 in prev_lines and raw L3 in next_lines
    assert "Hội thoại trước đó:" in prompts_by_name["Story/S1_L2"]
    assert (
        "Đường Bố Y (唐布衣): 师弟准备好了吗？ => Sư đệ chuẩn bị xong chưa?"
        in prompts_by_name["Story/S1_L2"]
    )
    assert "Đường Bố Y (唐布衣): 走吧。" in prompts_by_name["Story/S1_L2"]

    # L3 saw BOTH translated L1 and L2 in sliding window (window=2)
    assert (
        "Đường Bố Y (唐布衣): 师弟准备好了吗？ => Sư đệ chuẩn bị xong chưa?"
        in prompts_by_name["Story/S1_L3"]
    )
    assert (
        "Triệu Hoạt (赵活): 走吧。 => Đệ sẵn sàng rồi, đại sư huynh đi thôi!"
        in prompts_by_name["Story/S1_L3"]
    )

    # Final JSON and all_data_dict must preserve exact original entries_list index order
    out_data = json.loads((json_output_dir / "story_mixed.json").read_text(encoding="utf-8"))
    assert out_data["entries"]["Array"] == [
        {"Name": "Story/S1_L2", "Text": "Đệ sẵn sàng rồi, đại sư huynh đi thôi!"},
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "Story/S1_L1", "Text": "Sư đệ chuẩn bị xong chưa?"},
        {"Name": "Story/S1_L3", "Text": "Đi thôi, sư đệ!"},
    ]
    assert [item["Name"] for item in all_data_dict] == [
        "Story/S1_L2",
        "UI/Confirm",
        "Story/S1_L1",
        "Story/S1_L3",
    ]
    # translation_pairs remains clean (no '::' contextual keys)
    assert translation_pairs == {"确认": "Xác nhận"}


async def test_process_json_file_improve_mode_with_flowchart_uses_context_aware_rule(
    tmp_path: Path,
) -> None:
    source_data = {
        "Language": "ChineseSimplified",
        "entries": [{"Name": "Story/S2_L1", "Text": "师兄\n请留步"}],
    }
    raw_data = {
        "Language": "Vietnamese",
        "entries": [{"Name": "Story/S2_L1", "Text": "Anh ơi\r\ndừng bước"}],
    }
    source_file = tmp_path / "improve_story.json"
    file_content = json.dumps(source_data, ensure_ascii=False)
    raw_content = json.dumps(raw_data, ensure_ascii=False)
    source_file.write_text(file_content, encoding="utf-8")

    line = SimpleNamespace(
        key="Story/S2_L1",
        line_type="dialogue",
        speaker_id="player",
        speaker_custom_name=None,
        portrait_mood="urgent",
        listeners_on_stage=["brother1"],
        branch_path="main",
    )
    script = SimpleNamespace(script_id="S2", title_zh="", ending_ids=[], lines=[line])

    class StubFlowchart:
        characters = {
            "player": SimpleNamespace(vi_name="Triệu Hoạt", zh_name="赵活", zh_title=""),
            "brother1": SimpleNamespace(vi_name="Đường Bố Y", zh_name="唐布衣", zh_title=""),
        }
        scripts = {"S2": script}

        def get_line_context(self, key: str, window: int = 4, lookahead: int = 1):
            if key == "Story/S2_L1":
                return SimpleNamespace(script=script, line=line, prev_lines=[], next_lines=[])
            return None

    captured_prompts: list[str] = []

    async def fake_translate_text(**kwargs):
        captured_prompts.append(kwargs["prompt_data"]["prompt"])
        return TranslationResult(text="Sư huynh\nxin dừng bước", succeeded=True)

    engine = MagicMock()
    engine.translate_text = AsyncMock(side_effect=fake_translate_text)

    all_data_dict: list[dict] = []
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=raw_content,
        all_data_dict=all_data_dict,
        translation_pairs={},
        engine=engine,
        mode="improve",
        translated_dir=tmp_path,
        json_output_dir=tmp_path / "out",
        flowchart=StubFlowchart(),
    )

    assert len(captured_prompts) == 1
    assert CONTEXT_AWARE_IMPROVE_RULE_PROMPT in captured_prompts[0]
    assert IMPROVE_RULE_PROMPT not in captured_prompts[0]
    assert "Bản dịch thô để tham khảo:\nAnh ơi[|][||]dừng bước" in captured_prompts[0]
    assert all_data_dict == [
        {
            "Name": "Story/S2_L1",
            "Original": "师兄\n请留步",
            "Raw": "Anh ơi\r\ndừng bước",
            "Translated": "Sư huynh\nxin dừng bước",
        }
    ]


async def test_config_and_main_cli_flowchart_flags_and_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = RunConfig()
    assert cfg.flowchart_file is None
    assert cfg.relationship_file is None
    assert cfg.dialogue_window == 4

    parser = build_parser()
    parsed = parser.parse_args(["-ff", "flow.json", "-rf", "rel.json", "-dw", "6"])
    assert parsed.flowchart_file == "flow.json"
    assert parsed.relationship_file == "rel.json"
    assert parsed.dialogue_window == 6

    # Missing explicit --flowchart-file triggers SystemExit (parser.error) without creating logs/
    monkeypatch.chdir(tmp_path)
    template_cfg = Path(__file__).resolve().parent.parent / "config.toml.template"
    input_dir = tmp_path / "inputs"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps({"Language": "ChineseSimplified", "entries": []}),
        encoding="utf-8",
    )

    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(template_cfg),
                "-id",
                str(input_dir),
                "-ff",
                str(tmp_path / "missing_flowchart.json"),
            ]
        )
    assert not (tmp_path / "logs").exists()


async def test_process_entry_validation_failure_not_cached_and_stats_propagated() -> None:
    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(
            text="无法翻译的原文",
            succeeded=False,
            error="local: hard validation failed: missing_tokens=['{title}']",
            validation_warnings=["Missing required tokens: ['{title}']"],
            validation_outcome="hard_failed",
            validation_retries=2,
        )
    )

    translation_pairs: dict[str, str] = {}
    contextual_pairs: dict[str, str] = {}
    run_stats = {
        "failed": 0,
        "from_pairs": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
    }

    result = await process_entry(
        entry={"Name": "Story/ValFail", "Text": "原文{title}"},
        translate_pairs=translation_pairs,
        contextual_pairs=contextual_pairs,
        engine=engine,
        mode="translate",
        prompt_data={"prompt": "PROMPT", "story_context_header": "Cảnh 1"},
        run_stats=run_stats,
    )

    assert result == {"Name": "Story/ValFail", "Text": "无法翻译的原文"}
    assert run_stats["failed"] == 1
    assert run_stats["validation_failures"] == 1
    assert run_stats["validation_retries"] == 2
    assert run_stats["validation_warnings"] == 0
    assert translation_pairs == {}
    assert contextual_pairs == {}


async def test_process_entry_accepted_validation_warnings_cached_and_counted() -> None:
    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(
            text="Xin chào 世界",
            succeeded=True,
            validation_warnings=["Contains 1 untranslated Chinese characters"],
            validation_outcome="soft_accepted",
            validation_retries=2,
        )
    )

    translation_pairs: dict[str, str] = {}
    run_stats = {
        "failed": 0,
        "from_pairs": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
    }

    result = await process_entry(
        entry={"Name": "UI/Soft", "Text": "你好世界"},
        translate_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        run_stats=run_stats,
    )

    assert result == {"Name": "UI/Soft", "Text": "Xin chào 世界"}
    assert run_stats["failed"] == 0
    assert run_stats["validation_warnings"] == 1
    assert run_stats["validation_retries"] == 2
    assert run_stats["validation_failures"] == 0
    assert translation_pairs == {"你好世界": "Xin chào 世界"}


async def test_process_entry_passes_marker_original_and_glossary_context() -> None:
    captured: list[dict[str, object]] = []

    async def fake_translate_text(**kwargs: object) -> TranslationResult:
        captured.append(kwargs)
        return TranslationResult(text="Bản dịch", succeeded=True)

    engine = MagicMock()
    engine.translate_text = AsyncMock(side_effect=fake_translate_text)

    await process_entry(
        entry={"Name": "Story/Ctx", "Text": "第一行\n第二行"},
        translate_pairs={},
        engine=engine,
        mode="translate",
        prompt_data={
            "prompt": "PROMPT",
            "glossary_matches": [("第一行", "Dòng đầu")],
        },
    )
    sent = captured[0]["prompt_data"]
    assert isinstance(sent, dict)
    assert sent["prompt"] == "PROMPT"
    assert sent["original_text"] == "第一行[||]第二行"
    assert sent["glossary_matches"] == [("第一行", "Dòng đầu")]

    await process_entry(
        entry={"Name": "UI/NoCtx", "Text": "确认\n返回"},
        translate_pairs={},
        engine=engine,
        mode="translate",
        prompt_data={"prompt": "P2"},
    )
    sent2 = captured[1]["prompt_data"]
    assert isinstance(sent2, dict)
    assert sent2["original_text"] == "确认[||]返回"
    assert sent2["glossary_matches"] == []

    await process_entry(
        entry={"Name": "UI/NoneCtx", "Text": "确认\r返回"},
        translate_pairs={},
        engine=engine,
        mode="translate",
        prompt_data=None,
    )
    sent3 = captured[2]["prompt_data"]
    assert isinstance(sent3, dict)
    assert sent3["original_text"] == "确认[|]返回"
    assert sent3["glossary_matches"] == []


async def test_process_entry_real_engine_hard_exhaustion_returns_original_and_never_caches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    engine = _make_local_engine(max_retries=2)
    mock_completion = AsyncMock(return_value=_make_response("Xin chào{title}"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    original = "你好{title}\n再见"
    translation_pairs: dict[str, str] = {}
    contextual_pairs: dict[str, str] = {}
    run_stats = {
        "failed": 0,
        "from_pairs": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
    }
    prompt_data = {
        "prompt": "PROMPT",
        "original_text": "你好{title}[||]再见",
        "glossary_matches": [],
        "story_context_header": "Cảnh 1",
    }

    result = await process_entry(
        entry={"Name": "Story/MarkerFail", "Text": original},
        translate_pairs=translation_pairs,
        contextual_pairs=contextual_pairs,
        engine=engine,
        mode="translate",
        prompt_data=prompt_data,
        run_stats=run_stats,
    )

    assert result == {"Name": "Story/MarkerFail", "Text": original}
    assert mock_completion.await_count == 2
    assert run_stats["failed"] == 1
    assert run_stats["validation_failures"] == 1
    assert run_stats["validation_retries"] == 2
    assert run_stats["validation_warnings"] == 0
    assert translation_pairs == {}
    assert contextual_pairs == {}

    # Failed validation output is never poisoned into caches; retrying calls the LLM again.
    await process_entry(
        entry={"Name": "Story/MarkerFail", "Text": original},
        translate_pairs=translation_pairs,
        contextual_pairs=contextual_pairs,
        engine=engine,
        mode="translate",
        prompt_data=prompt_data,
        run_stats=run_stats,
    )
    assert mock_completion.await_count == 4
    assert run_stats["failed"] == 2
    assert translation_pairs == {}
    assert contextual_pairs == {}


async def test_process_json_file_atomic_write_preserves_existing_output_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_data = {
        "Language": "ChineseSimplified",
        "entries": {"Array": [{"Name": "Story/Atomic1", "Text": "你好"}]},
    }
    source_file = tmp_path / "story.json"
    file_content = json.dumps(source_data, ensure_ascii=False)
    source_file.write_text(file_content, encoding="utf-8")

    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(text="Xin chào", succeeded=True)
    )

    json_output_dir = tmp_path / "json_out"
    json_output_dir.mkdir()
    output_path = json_output_dir / "story.json"
    sentinel = '{"sentinel": "previous output"}'
    output_path.write_text(sentinel, encoding="utf-8")

    def failing_replace(src: object, dst: object) -> None:
        raise OSError("simulated disk full")

    monkeypatch.setattr("src.utils.os.replace", failing_replace)

    all_data_dict: list[dict] = []
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=all_data_dict,
        translation_pairs={},
        engine=engine,
        mode="translate",
        json_output_dir=json_output_dir,
    )

    assert output_path.read_text(encoding="utf-8") == sentinel
    assert all_data_dict == []
    assert [p for p in json_output_dir.iterdir() if p.name.endswith(".tmp")] == []


async def test_process_entry_failure_record_includes_route_mode_task_and_index() -> None:
    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(
            text="原文{title}",
            succeeded=False,
            error="local.t.m: hard validation failed: missing_tokens=['{title}']",
            validation_warnings=["Missing required tokens: ['{title}']"],
            validation_outcome="hard_failed",
            validation_retries=2,
            last_route="local.t.m",
        )
    )
    failed_entries: list[dict] = []

    result = await process_entry(
        entry={"Name": "Story/Fail", "Text": "原文{title}"},
        translate_pairs={},
        engine=engine,
        mode="translate",
        prompt_data={"prompt": "PROMPT"},
        failed_entries=failed_entries,
        file_name="story.json",
        entry_index=3,
    )

    assert result == {"Name": "Story/Fail", "Text": "原文{title}"}
    assert failed_entries == [
        {
            "File": "story.json",
            "Index": 3,
            "Name": "Story/Fail",
            "Original": "原文{title}",
            "Mode": "translate",
            "Task": "translate",
            "Route": "local.t.m",
            "Error": "local.t.m: hard validation failed: missing_tokens=['{title}']",
            "ValidationOutcome": "hard_failed",
            "ValidationRetries": 2,
            "ValidationWarnings": ["Missing required tokens: ['{title}']"],
        }
    ]


async def test_failed_entries_report_round_trip_validation_and_clear(tmp_path: Path) -> None:
    report_path = tmp_path / FAILED_ENTRIES_FILENAME
    records = [
        {
            "File": "sample.json",
            "Index": 1,
            "Name": "UI/Fail",
            "Original": "重试",
            "Mode": "translate",
            "Task": "translate",
            "Route": "local.t.m",
            "Error": "boom",
            "ValidationOutcome": "not_run",
            "ValidationRetries": 0,
            "ValidationWarnings": [],
        }
    ]

    assert await write_failed_entries_report(report_path, records, "translate") is True
    report_data = json.loads(report_path.read_text(encoding="utf-8"))
    assert report_data == {
        "Mode": "translate",
        "FailedCount": 1,
        "Entries": records,
    }
    assert [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []
    assert load_failed_entries_report(report_path) == records

    # Top-level list reports are also accepted.
    report_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    assert load_failed_entries_report(report_path) == records

    # Malformed reports fail validation clearly.
    report_path.write_text(json.dumps([{"Name": "UI/Fail"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="File, Name, and Original"):
        load_failed_entries_report(report_path)

    assert await write_failed_entries_report(report_path, [], "translate") is False
    assert not report_path.exists()


async def test_retry_failed_entries_recovers_only_failed_and_preserves_success(
    tmp_path: Path,
) -> None:
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out" / "json"
    input_dir.mkdir()
    output_dir.mkdir(parents=True)

    input_data = {
        "Language": "ChineseSimplified",
        "entries": {
            "Array": [
                {"Name": "UI/Ok", "Text": "确认"},
                {"Name": "UI/Fail", "Text": "重试"},
                {"Name": "UI/Other", "Text": "取消"},
            ]
        },
    }
    (input_dir / "sample.json").write_text(
        json.dumps(input_data, ensure_ascii=False), encoding="utf-8"
    )
    output_data = {
        "Language": "ChineseSimplified",
        "entries": {
            "Array": [
                {"Name": "UI/Ok", "Text": "Xác nhận (giữ nguyên)"},
                {"Name": "UI/Fail", "Text": "重试"},
                {"Name": "UI/Other", "Text": "Hủy (giữ nguyên)"},
            ]
        },
    }
    output_path = output_dir / "sample.json"
    output_path.write_text(json.dumps(output_data, ensure_ascii=False), encoding="utf-8")

    details = [
        {
            "Name": "UI/Ok",
            "Original": "确认",
            "Raw": None,
            "Translated": "Xác nhận (giữ nguyên)",
        },
        {"Name": "UI/Fail", "Original": "重试", "Raw": None, "Translated": "重试"},
        {
            "Name": "UI/Other",
            "Original": "取消",
            "Raw": None,
            "Translated": "Hủy (giữ nguyên)",
        },
    ]
    failed_records = [
        {
            "File": "sample.json",
            "Index": 1,
            "Name": "UI/Fail",
            "Original": "重试",
            "Mode": "translate",
            "Task": "translate",
            "Route": "old.route",
            "Error": "old error",
            "ValidationOutcome": "not_run",
            "ValidationRetries": 0,
            "ValidationWarnings": [],
        }
    ]
    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(text="Thử lại", succeeded=True, route_used="local.t.m")
    )
    run_stats = {
        "from_cache": 0,
        "from_glossary": 0,
        "special_chars": 0,
        "empty": 0,
        "from_pairs": 0,
        "failed": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
    }

    still_failed, recovered_pairs = await retry_failed_entries(
        failed_records=failed_records,
        input_dir=input_dir,
        json_output_dir=output_dir,
        engine=engine,
        mode="translate",
        all_data_dict=details,
        run_stats=run_stats,
        max_concurrent=1,
    )

    assert still_failed == []
    assert recovered_pairs == [("重试", "Thử lại")]
    engine.translate_text.assert_awaited_once()
    call_kwargs = engine.translate_text.await_args.kwargs
    assert call_kwargs["text"] == "重试"
    assert call_kwargs["name"] == "UI/Fail"
    assert run_stats["failed"] == 0

    updated_output = json.loads(output_path.read_text(encoding="utf-8"))
    assert updated_output["entries"]["Array"] == [
        {"Name": "UI/Ok", "Text": "Xác nhận (giữ nguyên)"},
        {"Name": "UI/Fail", "Text": "Thử lại"},
        {"Name": "UI/Other", "Text": "Hủy (giữ nguyên)"},
    ]
    assert details == [
        {
            "Name": "UI/Ok",
            "Original": "确认",
            "Raw": None,
            "Translated": "Xác nhận (giữ nguyên)",
        },
        {"Name": "UI/Fail", "Original": "重试", "Raw": None, "Translated": "Thử lại"},
        {
            "Name": "UI/Other",
            "Original": "取消",
            "Raw": None,
            "Translated": "Hủy (giữ nguyên)",
        },
    ]
    assert [p for p in output_dir.iterdir() if p.name.endswith(".tmp")] == []


async def test_retry_failed_entries_exhausted_failures_remain_uncached_and_recorded(
    tmp_path: Path,
) -> None:
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out" / "json"
    input_dir.mkdir()
    output_dir.mkdir(parents=True)
    input_data = {
        "Language": "ChineseSimplified",
        "entries": [{"Name": "UI/Fail", "Text": "重试"}],
    }
    (input_dir / "sample.json").write_text(
        json.dumps(input_data, ensure_ascii=False), encoding="utf-8"
    )
    output_path = output_dir / "sample.json"
    output_text = json.dumps(
        {"Language": "ChineseSimplified", "entries": [{"Name": "UI/Fail", "Text": "重试"}]},
        ensure_ascii=False,
        indent=2,
    )
    output_path.write_text(output_text, encoding="utf-8")
    details = [{"Name": "UI/Fail", "Original": "重试", "Raw": None, "Translated": "重试"}]

    engine = MagicMock()
    engine.translate_text = AsyncMock(
        return_value=TranslationResult(
            text="重试",
            succeeded=False,
            error="local.t.m: hard validation failed: lingering_cjk",
            validation_warnings=["Contains 2 untranslated Chinese characters"],
            validation_outcome="hard_failed",
            validation_retries=1,
            last_route="local.t.m",
        )
    )
    run_stats = {
        "from_cache": 0,
        "from_glossary": 0,
        "special_chars": 0,
        "empty": 0,
        "from_pairs": 0,
        "failed": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
    }
    failed_records = [
        {
            "File": "sample.json",
            "Index": 0,
            "Name": "UI/Fail",
            "Original": "重试",
            "Mode": "translate",
            "Task": "translate",
            "Route": "old.route",
            "Error": "old error",
            "ValidationOutcome": "not_run",
            "ValidationRetries": 0,
            "ValidationWarnings": [],
        }
    ]

    still_failed, recovered_pairs = await retry_failed_entries(
        failed_records=failed_records,
        input_dir=input_dir,
        json_output_dir=output_dir,
        engine=engine,
        mode="translate",
        all_data_dict=details,
        run_stats=run_stats,
        max_concurrent=1,
    )

    assert recovered_pairs == []
    assert output_path.read_text(encoding="utf-8") == output_text
    assert details == [{"Name": "UI/Fail", "Original": "重试", "Raw": None, "Translated": "重试"}]
    assert still_failed == [
        {
            "File": "sample.json",
            "Index": 0,
            "Name": "UI/Fail",
            "Original": "重试",
            "Mode": "translate",
            "Task": "translate",
            "Route": "local.t.m",
            "Error": "local.t.m: hard validation failed: lingering_cjk",
            "ValidationOutcome": "hard_failed",
            "ValidationRetries": 1,
            "ValidationWarnings": ["Contains 2 untranslated Chinese characters"],
        }
    ]
    assert run_stats["failed"] == 1
    assert run_stats["validation_failures"] == 1
    assert run_stats["validation_retries"] == 1

    # Failed retry is not cached: a second retry invokes the engine again and stays failed.
    still_failed_again, recovered_again = await retry_failed_entries(
        failed_records=still_failed,
        input_dir=input_dir,
        json_output_dir=output_dir,
        engine=engine,
        mode="translate",
        all_data_dict=details,
        run_stats=run_stats,
        max_concurrent=1,
    )
    assert engine.translate_text.await_count == 2
    assert recovered_again == []
    assert len(still_failed_again) == 1


async def test_main_cli_retry_failed_flag_and_invalid_report_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = build_parser()
    parsed = parser.parse_args(["--retry-failed", "failed_entries.json"])
    assert parsed.retry_failed == "failed_entries.json"

    config_path = _write_cli_test_config(tmp_path)
    input_dir = tmp_path / "inputs"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {"Language": "ChineseSimplified", "entries": [{"Name": "UI/A", "Text": "确认"}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(config_path),
                "-id",
                str(input_dir),
                "--retry-failed",
                str(tmp_path / "missing_failed_entries.json"),
            ]
        )
    assert not (tmp_path / "logs").exists()

    malformed_report = tmp_path / "bad_failed_entries.json"
    malformed_report.write_text(json.dumps([{"Name": "UI/A"}]), encoding="utf-8")
    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(config_path),
                "-id",
                str(input_dir),
                "--retry-failed",
                str(malformed_report),
            ]
        )
    assert not (tmp_path / "logs").exists()


async def test_main_retry_failed_updates_outputs_atomically_and_clears_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = _write_cli_test_config(tmp_path)
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": {
                    "Array": [
                        {"Name": "UI/Ok", "Text": "确认"},
                        {"Name": "UI/Fail", "Text": "重试"},
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    json_dir = output_dir / "json"
    details_dir = output_dir / "details"
    pairs_dir = output_dir / "pairs"
    for directory in (json_dir, details_dir, pairs_dir):
        directory.mkdir(parents=True)
    (json_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": {
                    "Array": [
                        {"Name": "UI/Ok", "Text": "Bản dịch cũ"},
                        {"Name": "UI/Fail", "Text": "重试"},
                    ]
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    details_path = details_dir / "translation_details.json"
    details_path.write_text(
        json.dumps(
            [
                {"Name": "UI/Ok", "Original": "确认", "Raw": None, "Translated": "Bản dịch cũ"},
                {"Name": "UI/Fail", "Original": "重试", "Raw": None, "Translated": "重试"},
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    pairs_path = pairs_dir / "translation_pairs.txt"
    pairs_path.write_text("确认=Bản dịch cũ\n其他=Khác", encoding="utf-8")
    report_path = output_dir / FAILED_ENTRIES_FILENAME
    report_path.write_text(
        json.dumps(
            {
                "Mode": "translate",
                "FailedCount": 1,
                "Entries": [
                    {
                        "File": "sample.json",
                        "Index": 1,
                        "Name": "UI/Fail",
                        "Original": "重试",
                        "Mode": "translate",
                        "Task": "translate",
                        "Route": "old.route",
                        "Error": "old error",
                        "ValidationOutcome": "not_run",
                        "ValidationRetries": 0,
                        "ValidationWarnings": [],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    mock_completion = AsyncMock(return_value=_make_response("Thử lại"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    monkeypatch.chdir(tmp_path)

    await main_async(
        [
            "-c",
            str(config_path),
            "-id",
            str(input_dir),
            "-od",
            str(output_dir),
            "--retry-failed",
            str(report_path),
        ]
    )

    assert mock_completion.await_count == 1
    output_data = json.loads((json_dir / "sample.json").read_text(encoding="utf-8"))
    assert output_data["entries"]["Array"] == [
        {"Name": "UI/Ok", "Text": "Bản dịch cũ"},
        {"Name": "UI/Fail", "Text": "Thử lại"},
    ]
    assert json.loads(details_path.read_text(encoding="utf-8")) == [
        {"Name": "UI/Ok", "Original": "确认", "Raw": None, "Translated": "Bản dịch cũ"},
        {"Name": "UI/Fail", "Original": "重试", "Raw": None, "Translated": "Thử lại"},
    ]
    assert pairs_path.read_text(encoding="utf-8").splitlines() == [
        "确认=Bản dịch cũ",
        "其他=Khác",
        "重试=Thử lại",
    ]
    assert not report_path.exists()
    assert [p for p in json_dir.iterdir() if p.name.endswith(".tmp")] == []


async def test_main_normal_run_writes_failed_report_and_clears_after_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = _write_cli_test_config(tmp_path)
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {"Language": "ChineseSimplified", "entries": [{"Name": "UI/Fail", "Text": "重试"}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output_dir.mkdir()
    report_path = output_dir / FAILED_ENTRIES_FILENAME
    report_path.write_text('{"stale": true}', encoding="utf-8")

    failing_completion = AsyncMock(side_effect=RuntimeError("network down"))
    monkeypatch.setattr("src.translator.litellm.acompletion", failing_completion)
    monkeypatch.chdir(tmp_path)

    await main_async(["-c", str(config_path), "-id", str(input_dir), "-od", str(output_dir)])

    assert failing_completion.await_count == 1
    report_data = json.loads(report_path.read_text(encoding="utf-8"))
    assert report_data["Mode"] == "translate"
    assert report_data["FailedCount"] == 1
    assert len(report_data["Entries"]) == 1
    record = report_data["Entries"][0]
    assert record["File"] == "sample.json"
    assert record["Index"] == 0
    assert record["Name"] == "UI/Fail"
    assert record["Original"] == "重试"
    assert record["Mode"] == "translate"
    assert record["Task"] == "translate"
    assert record["Route"] == "local.t.m"
    assert "network down" in record["Error"]
    assert record["ValidationOutcome"] == "not_run"
    assert record["ValidationRetries"] == 0
    assert record["ValidationWarnings"] == []

    # Failed output keeps original text and is never written into translation_pairs.txt.
    output_data = json.loads((output_dir / "json" / "sample.json").read_text(encoding="utf-8"))
    assert output_data["entries"] == [{"Name": "UI/Fail", "Text": "重试"}]
    assert (output_dir / "pairs" / "translation_pairs.txt").read_text(encoding="utf-8") == ""

    # A subsequent clean run clears the stale failure report.
    success_completion = AsyncMock(return_value=_make_response("Thử lại"))
    monkeypatch.setattr("src.translator.litellm.acompletion", success_completion)
    await main_async(["-c", str(config_path), "-id", str(input_dir), "-od", str(output_dir)])
    assert success_completion.await_count == 1
    assert not report_path.exists()
    output_data = json.loads((output_dir / "json" / "sample.json").read_text(encoding="utf-8"))
    assert output_data["entries"] == [{"Name": "UI/Fail", "Text": "Thử lại"}]


def _make_story_flowchart_stub():
    line1 = SimpleNamespace(
        key="Story/S1_L1",
        line_type="dialogue",
        speaker_id="player",
        speaker_custom_name=None,
        portrait_mood="",
        listeners_on_stage=[],
        branch_path="main",
    )
    line2 = SimpleNamespace(
        key="Story/S1_L2",
        line_type="dialogue",
        speaker_id="player",
        speaker_custom_name=None,
        portrait_mood="",
        listeners_on_stage=[],
        branch_path="main",
    )
    script = SimpleNamespace(
        script_id="S1",
        title_zh="",
        ending_ids=[],
        lines=[line1, line2],
    )

    class StubFlowchart:
        characters = {
            "player": SimpleNamespace(vi_name="Triệu Hoạt", zh_name="赵活", zh_title=""),
        }
        scripts = {"S1": script}

        def get_line_context(self, key: str, window: int = 4, lookahead: int = 1):
            if key == "Story/S1_L1":
                next_lines = [line2][:lookahead] if lookahead > 0 else []
                return SimpleNamespace(
                    script=script, line=line1, prev_lines=[], next_lines=next_lines
                )
            if key == "Story/S1_L2":
                prev_lines = [line1][-window:] if window > 0 else []
                return SimpleNamespace(
                    script=script, line=line2, prev_lines=prev_lines, next_lines=[]
                )
            return None

    return StubFlowchart()


async def test_checkpoint_mid_file_interruption_resume_reuses_completed_entries(
    tmp_path: Path,
) -> None:
    source_data = {
        "Language": "ChineseSimplified",
        "entries": {
            "Array": [
                {"Name": "Story/S1_L1", "Text": "师弟准备好了吗？"},
                {"Name": "Story/S1_L2", "Text": "走吧。"},
            ]
        },
    }
    source_file = tmp_path / "story.json"
    file_content = json.dumps(source_data, ensure_ascii=False)
    source_file.write_text(file_content, encoding="utf-8")
    flowchart = _make_story_flowchart_stub()
    checkpoint_path = tmp_path / "state" / CHECKPOINT_FILENAME

    first_calls: list[str] = []

    async def interrupted_translate(**kwargs):
        first_calls.append(kwargs["name"])
        if len(first_calls) == 1:
            return TranslationResult(text="Sư đệ chuẩn bị xong chưa?", succeeded=True)
        raise asyncio.CancelledError()

    interrupted_engine = MagicMock()
    interrupted_engine.translate_text = AsyncMock(side_effect=interrupted_translate)
    checkpoint = CheckpointManager(checkpoint_path, mode="translate", flush_interval=1)
    run_stats = {
        "from_cache": 0,
        "from_glossary": 0,
        "special_chars": 0,
        "empty": 0,
        "from_pairs": 0,
        "failed": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
        "resumed": 0,
    }

    with pytest.raises(asyncio.CancelledError):
        await process_json_file(
            file_path=source_file,
            file_content=file_content,
            translated_file_content=None,
            all_data_dict=[],
            translation_pairs={},
            engine=interrupted_engine,
            mode="translate",
            json_output_dir=tmp_path / "json_out",
            run_stats=run_stats,
            max_concurrent=1,
            flowchart=flowchart,
            dialogue_window=1,
            checkpoint=checkpoint,
        )

    state = load_checkpoint_state(checkpoint_path, mode="translate")
    assert state["Files"]["story.json"]["Completed"] is False
    assert state["Files"]["story.json"]["Entries"] == {
        "0": {
            "Name": "Story/S1_L1",
            "Original": "师弟准备好了吗？",
            "Translated": "Sư đệ chuẩn bị xong chưa?",
            "Contextual": True,
        }
    }
    assert state["Cache"] == {
        "Shared": {},
        "Contextual": {
            "story.json": {
                "Story/S1_L1::师弟准备好了吗？": "Sư đệ chuẩn bị xong chưa?",
            }
        },
    }
    assert not (tmp_path / "json_out" / "story.json").exists()

    resume_checkpoint = CheckpointManager(
        checkpoint_path, mode="translate", resume=True, flush_interval=1
    )
    resume_calls: list[str] = []

    async def resumed_translate(**kwargs):
        resume_calls.append(kwargs["name"])
        assert "Sư đệ chuẩn bị xong chưa?" in kwargs["prompt_data"]["prompt"]
        return TranslationResult(text="Đi thôi, sư đệ!", succeeded=True)

    resume_engine = MagicMock()
    resume_engine.translate_text = AsyncMock(side_effect=resumed_translate)
    resumed_details: list[dict] = []
    resumed_pairs: dict[str, str] = {}
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=resumed_details,
        translation_pairs=resumed_pairs,
        engine=resume_engine,
        mode="translate",
        json_output_dir=tmp_path / "json_out",
        run_stats=run_stats,
        max_concurrent=1,
        flowchart=flowchart,
        dialogue_window=1,
        checkpoint=resume_checkpoint,
    )

    assert resume_calls == ["Story/S1_L2"]
    assert run_stats["resumed"] == 1
    assert resumed_details == [
        {
            "Name": "Story/S1_L1",
            "Original": "师弟准备好了吗？",
            "Raw": None,
            "Translated": "Sư đệ chuẩn bị xong chưa?",
        },
        {
            "Name": "Story/S1_L2",
            "Original": "走吧。",
            "Raw": None,
            "Translated": "Đi thôi, sư đệ!",
        },
    ]
    assert resumed_pairs == {}
    output_data = json.loads((tmp_path / "json_out" / "story.json").read_text(encoding="utf-8"))
    assert output_data["entries"]["Array"] == [
        {"Name": "Story/S1_L1", "Text": "Sư đệ chuẩn bị xong chưa?"},
        {"Name": "Story/S1_L2", "Text": "Đi thôi, sư đệ!"},
    ]
    final_state = load_checkpoint_state(checkpoint_path, mode="translate")
    assert final_state["Files"]["story.json"]["Completed"] is True
    assert set(final_state["Files"]["story.json"]["Entries"]) == {"0", "1"}

    # An uninterrupted run produces identical output, details, and pairs.
    baseline_engine = MagicMock()
    baseline_engine.translate_text = AsyncMock(
        side_effect=[
            TranslationResult(text="Sư đệ chuẩn bị xong chưa?", succeeded=True),
            TranslationResult(text="Đi thôi, sư đệ!", succeeded=True),
        ]
    )
    baseline_details: list[dict] = []
    baseline_pairs: dict[str, str] = {}
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=baseline_details,
        translation_pairs=baseline_pairs,
        engine=baseline_engine,
        mode="translate",
        json_output_dir=tmp_path / "baseline_json",
        run_stats=run_stats,
        max_concurrent=1,
        flowchart=flowchart,
        dialogue_window=1,
    )
    assert resumed_details == baseline_details
    assert resumed_pairs == baseline_pairs
    assert output_data == json.loads(
        (tmp_path / "baseline_json" / "story.json").read_text(encoding="utf-8")
    )


async def test_checkpoint_failed_entries_never_marked_completed_and_complete_file_skips(
    tmp_path: Path,
) -> None:
    source_data = {
        "Language": "ChineseSimplified",
        "entries": {
            "Array": [
                {"Name": "UI/Ok", "Text": "确认"},
                {"Name": "UI/Fail", "Text": "重试"},
            ]
        },
    }
    source_file = tmp_path / "sample.json"
    file_content = json.dumps(source_data, ensure_ascii=False)
    source_file.write_text(file_content, encoding="utf-8")
    checkpoint_path = tmp_path / "state" / CHECKPOINT_FILENAME
    output_dir = tmp_path / "json_out"

    first_engine = MagicMock()
    first_engine.translate_text = AsyncMock(
        side_effect=[
            TranslationResult(text="Xác nhận", succeeded=True),
            TranslationResult(
                text="重试", succeeded=False, error="route failed", last_route="local.t.m"
            ),
        ]
    )
    checkpoint = CheckpointManager(checkpoint_path, mode="translate", flush_interval=10)
    failed_entries: list[dict] = []
    run_stats = {
        "from_cache": 0,
        "from_glossary": 0,
        "special_chars": 0,
        "empty": 0,
        "from_pairs": 0,
        "failed": 0,
        "validation_warnings": 0,
        "validation_retries": 0,
        "validation_failures": 0,
        "resumed": 0,
    }
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=[],
        translation_pairs={},
        engine=first_engine,
        mode="translate",
        json_output_dir=output_dir,
        run_stats=run_stats,
        max_concurrent=1,
        failed_entries=failed_entries,
        checkpoint=checkpoint,
    )

    state = load_checkpoint_state(checkpoint_path, mode="translate")
    file_state = state["Files"]["sample.json"]
    assert file_state["Completed"] is False
    assert file_state["Entries"] == {
        "0": {
            "Name": "UI/Ok",
            "Original": "确认",
            "Translated": "Xác nhận",
            "Contextual": False,
        }
    }
    assert state["Cache"]["Shared"] == {"确认": "Xác nhận"}
    assert "重试" not in state["Cache"]["Shared"]
    assert len(failed_entries) == 1
    assert failed_entries[0]["Name"] == "UI/Fail"
    assert checkpoint.has_errors is True

    # Resume retries only the failed entry; the completed entry makes no LLM call.
    resume_checkpoint = CheckpointManager(
        checkpoint_path, mode="translate", resume=True, flush_interval=10
    )
    resume_engine = MagicMock()
    resume_engine.translate_text = AsyncMock(
        return_value=TranslationResult(text="Thử lại", succeeded=True)
    )
    resumed_details: list[dict] = []
    resumed_pairs: dict[str, str] = {}
    resumed_failures: list[dict] = []
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=resumed_details,
        translation_pairs=resumed_pairs,
        engine=resume_engine,
        mode="translate",
        json_output_dir=output_dir,
        run_stats=run_stats,
        max_concurrent=1,
        failed_entries=resumed_failures,
        checkpoint=resume_checkpoint,
    )
    assert resume_engine.translate_text.await_count == 1
    assert resume_engine.translate_text.await_args.kwargs["name"] == "UI/Fail"
    assert resumed_failures == []
    assert resumed_pairs == {"确认": "Xác nhận", "重试": "Thử lại"}
    state_after_retry = load_checkpoint_state(checkpoint_path, mode="translate")
    assert state_after_retry["Files"]["sample.json"]["Completed"] is True
    assert state_after_retry["Cache"]["Shared"] == {"确认": "Xác nhận", "重试": "Thử lại"}
    expected_output = json.loads((output_dir / "sample.json").read_text(encoding="utf-8"))
    assert expected_output["entries"]["Array"] == [
        {"Name": "UI/Ok", "Text": "Xác nhận"},
        {"Name": "UI/Fail", "Text": "Thử lại"},
    ]

    # A fully completed file is skipped without any LLM calls.
    skip_checkpoint = CheckpointManager(
        checkpoint_path, mode="translate", resume=True, flush_interval=10
    )
    skip_engine = MagicMock()
    skip_engine.translate_text = AsyncMock()
    skip_details: list[dict] = []
    skip_pairs: dict[str, str] = {}
    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=skip_details,
        translation_pairs=skip_pairs,
        engine=skip_engine,
        mode="translate",
        json_output_dir=output_dir,
        run_stats=run_stats,
        max_concurrent=1,
        checkpoint=skip_checkpoint,
    )
    assert skip_engine.translate_text.await_count == 0
    assert skip_details == resumed_details
    assert skip_pairs == resumed_pairs
    assert json.loads((output_dir / "sample.json").read_text(encoding="utf-8")) == expected_output


async def test_checkpoint_missing_corrupt_and_mode_mismatch_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    warnings: list[str] = []

    def capture_warning(msg: object, *args: object, **kwargs: object) -> None:
        warnings.append(str(msg))

    monkeypatch.setattr("src.file_processor.logger.warning", capture_warning)

    missing_path = tmp_path / "missing_checkpoint.json"
    missing_manager = CheckpointManager(missing_path, mode="translate", resume=True)
    assert missing_manager.completed_entry_count == 0
    assert any("not found" in warning for warning in warnings)

    checkpoint_path = tmp_path / CHECKPOINT_FILENAME
    checkpoint_path.write_text("{not valid json", encoding="utf-8")
    corrupt_manager = CheckpointManager(checkpoint_path, mode="translate", resume=True)
    assert corrupt_manager.completed_entry_count == 0
    assert any("Could not load checkpoint" in warning for warning in warnings)

    wrong_mode_state = {
        "Version": 1,
        "Mode": "improve",
        "Files": {},
        "Cache": {"Shared": {}, "Contextual": {}},
    }
    checkpoint_path.write_text(json.dumps(wrong_mode_state), encoding="utf-8")
    mode_mismatch_manager = CheckpointManager(checkpoint_path, mode="translate", resume=True)
    assert mode_mismatch_manager.completed_entry_count == 0
    assert any("does not match current mode" in warning for warning in warnings)

    fresh_manager = CheckpointManager(checkpoint_path, mode="translate", resume=False)
    assert fresh_manager.completed_entry_count == 0
    await fresh_manager.flush(force=True)
    assert load_checkpoint_state(checkpoint_path, mode="translate") == {
        "Version": 1,
        "Mode": "translate",
        "Files": {},
        "Cache": {"Shared": {}, "Contextual": {}},
    }

    unsupported = tmp_path / "unsupported.json"
    unsupported.write_text(
        json.dumps({"Version": 99, "Mode": "translate", "Files": {}, "Cache": {}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unsupported checkpoint version"):
        load_checkpoint_state(unsupported, mode="translate")


async def test_main_cli_resume_skips_checkpoint_entries_and_clears_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = build_parser()
    parsed = parser.parse_args(["--resume", "--checkpoint-file", "state/checkpoint.json"])
    assert parsed.resume is True
    assert parsed.checkpoint_file == "state/checkpoint.json"

    config_path = _write_cli_test_config(tmp_path)
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": {
                    "Array": [
                        {"Name": "UI/A", "Text": "确认"},
                        {"Name": "UI/B", "Text": "取消"},
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    checkpoint_path = output_dir / "state" / CHECKPOINT_FILENAME
    checkpoint_path.parent.mkdir(parents=True)
    checkpoint_path.write_text(
        json.dumps(
            {
                "Version": 1,
                "Mode": "translate",
                "Files": {
                    "sample.json": {
                        "Completed": False,
                        "Entries": {
                            "0": {
                                "Name": "UI/A",
                                "Original": "确认",
                                "Translated": "Xác nhận cũ",
                                "Contextual": False,
                            }
                        },
                    }
                },
                "Cache": {"Shared": {"确认": "Xác nhận cũ"}, "Contextual": {}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    mock_completion = AsyncMock(return_value=_make_response("Hủy"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(config_path),
                "-m",
                "glossary",
                "-id",
                str(input_dir),
                "--resume",
            ]
        )
    assert not (cwd / "logs").exists()

    await main_async(
        [
            "-c",
            str(config_path),
            "-id",
            str(input_dir),
            "-od",
            str(output_dir),
            "--resume",
        ]
    )

    assert mock_completion.await_count == 1
    assert mock_completion.await_args.kwargs["messages"][-1]["content"].endswith("取消")
    output_data = json.loads((output_dir / "json" / "sample.json").read_text(encoding="utf-8"))
    assert output_data["entries"]["Array"] == [
        {"Name": "UI/A", "Text": "Xác nhận cũ"},
        {"Name": "UI/B", "Text": "Hủy"},
    ]
    assert json.loads(
        (output_dir / "details" / "translation_details.json").read_text(encoding="utf-8")
    ) == [
        {
            "Name": "UI/A",
            "Original": "确认",
            "Raw": None,
            "Translated": "Xác nhận cũ",
        },
        {"Name": "UI/B", "Original": "取消", "Raw": None, "Translated": "Hủy"},
    ]
    assert (output_dir / "pairs" / "translation_pairs.txt").read_text(encoding="utf-8") == (
        "确认=Xác nhận cũ\n取消=Hủy"
    )
    assert not checkpoint_path.exists()
    assert [p for p in (output_dir / "json").iterdir() if p.name.endswith(".tmp")] == []


async def test_main_resume_missing_and_corrupt_checkpoint_recovers_fresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = _write_cli_test_config(tmp_path)
    input_dir = tmp_path / "inputs"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": [{"Name": "UI/Only", "Text": "确认"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    missing_output_dir = tmp_path / "out_missing"
    missing_completion = AsyncMock(return_value=_make_response("Xác nhận"))
    monkeypatch.setattr("src.translator.litellm.acompletion", missing_completion)
    monkeypatch.chdir(tmp_path)
    await main_async(
        [
            "-c",
            str(config_path),
            "-id",
            str(input_dir),
            "-od",
            str(missing_output_dir),
            "--resume",
        ]
    )
    assert missing_completion.await_count == 1
    assert json.loads((missing_output_dir / "json" / "sample.json").read_text(encoding="utf-8"))[
        "entries"
    ] == [{"Name": "UI/Only", "Text": "Xác nhận"}]
    assert not (missing_output_dir / "state" / CHECKPOINT_FILENAME).exists()

    corrupt_output_dir = tmp_path / "out_corrupt"
    custom_checkpoint = corrupt_output_dir / "custom_state" / "checkpoint.json"
    custom_checkpoint.parent.mkdir(parents=True)
    custom_checkpoint.write_text("{broken", encoding="utf-8")
    corrupt_completion = AsyncMock(return_value=_make_response("Xác nhận khôi phục"))
    monkeypatch.setattr("src.translator.litellm.acompletion", corrupt_completion)
    await main_async(
        [
            "-c",
            str(config_path),
            "-id",
            str(input_dir),
            "-od",
            str(corrupt_output_dir),
            "--resume",
            "--checkpoint-file",
            str(custom_checkpoint),
        ]
    )
    assert corrupt_completion.await_count == 1
    assert json.loads((corrupt_output_dir / "json" / "sample.json").read_text(encoding="utf-8"))[
        "entries"
    ] == [{"Name": "UI/Only", "Text": "Xác nhận khôi phục"}]
    assert not custom_checkpoint.exists()


async def test_process_json_file_category_routing_selects_configured_story_and_ui_tasks(
    tmp_path: Path,
) -> None:
    cfg = AppConfig(
        providers={
            "local": ProviderConfig(
                default_api_key="local-key",
                tiers={"t": TierConfig(max_concurrent=4, max_retries=1)},
                models={
                    "fast": ModelConfig(model_id="openai/fast"),
                    "strong": ModelConfig(model_id="openai/strong"),
                },
            )
        },
        tasks={
            "translate": TaskConfig(primary=RouteRef(provider="local", tier="t", model="fast")),
            "translate_story": TaskConfig(
                primary=RouteRef(provider="local", tier="t", model="strong")
            ),
            "translate_ui": TaskConfig(primary=RouteRef(provider="local", tier="t", model="fast")),
        },
    )
    seen_tasks: dict[str, str] = {}

    async def fake_translate_text(**kwargs: object) -> TranslationResult:
        seen_tasks[str(kwargs["name"])] = str(kwargs["task_name"])
        return TranslationResult(text=f"vi:{kwargs['text']}", succeeded=True)

    engine = MagicMock()
    engine.config = cfg
    engine.translate_text = AsyncMock(side_effect=fake_translate_text)

    entries = [
        {"Name": "Story/S1_L1", "Text": "你好"},
        {"Name": "UI/Start", "Text": "开始"},
        {"Name": "LegendInfo/Hero", "Text": "赵活"},
        {"Name": "Item/Short", "Text": "玉佩"},
    ]
    output_dir = tmp_path / "out"
    all_data: list[dict[str, object]] = []
    pairs: dict[str, str] = {}

    await process_json_file(
        file_path=tmp_path / "sample.json",
        file_content=json.dumps({"entries": entries}, ensure_ascii=False),
        translated_file_content=None,
        all_data_dict=all_data,
        translation_pairs=pairs,
        engine=engine,
        mode="translate",
        json_output_dir=output_dir,
        max_concurrent=2,
    )

    assert seen_tasks == {
        "Story/S1_L1": "translate_story",
        "UI/Start": "translate_ui",
        "LegendInfo/Hero": "translate_ui",
        "Item/Short": "translate_ui",
    }
    assert (
        classify_entry_category({"Name": "Mapped/Line"}, {"story_context_header": "Cảnh: S1"})
        == "story"
    )
    assert classify_entry_category({"Name": "UI/Start"}) == "ui"
    output = json.loads((output_dir / "sample.json").read_text(encoding="utf-8"))
    assert [entry["Text"] for entry in output["entries"]] == [
        "vi:你好",
        "vi:开始",
        "vi:赵活",
        "vi:玉佩",
    ]


async def test_process_json_file_category_routing_falls_back_to_default_tasks(
    tmp_path: Path,
) -> None:
    cfg = AppConfig(
        providers={
            "local": ProviderConfig(
                default_api_key="local-key",
                tiers={"t": TierConfig(max_concurrent=4, max_retries=1)},
                models={"m": ModelConfig(model_id="openai/m")},
            )
        },
        tasks={
            "translate": TaskConfig(primary=RouteRef(provider="local", tier="t", model="m")),
            "improve": TaskConfig(primary=RouteRef(provider="local", tier="t", model="m")),
        },
    )
    seen_tasks: list[str] = []

    async def fake_translate_text(**kwargs: object) -> TranslationResult:
        seen_tasks.append(str(kwargs["task_name"]))
        return TranslationResult(text=f"vi:{kwargs['text']}", succeeded=True)

    engine = MagicMock()
    engine.config = cfg
    engine.translate_text = AsyncMock(side_effect=fake_translate_text)
    entries = [
        {"Name": "Story/S1_L1", "Text": "你好"},
        {"Name": "UI/Start", "Text": "确认"},
    ]

    await process_json_file(
        file_path=tmp_path / "translate.json",
        file_content=json.dumps({"entries": entries}, ensure_ascii=False),
        translated_file_content=None,
        all_data_dict=[],
        translation_pairs={},
        engine=engine,
        mode="translate",
        json_output_dir=tmp_path / "out_translate",
        max_concurrent=2,
    )
    assert seen_tasks == ["translate", "translate"]

    seen_tasks.clear()
    raw_entries = [
        {"Name": "Story/S1_L1", "Text": "raw-story"},
        {"Name": "UI/Start", "Text": "raw-ui"},
    ]
    await process_json_file(
        file_path=tmp_path / "improve.json",
        file_content=json.dumps({"entries": entries}, ensure_ascii=False),
        translated_file_content=json.dumps({"entries": raw_entries}, ensure_ascii=False),
        all_data_dict=[],
        translation_pairs={},
        engine=engine,
        mode="improve",
        translated_dir=tmp_path,
        json_output_dir=tmp_path / "out_improve",
        max_concurrent=2,
    )
    assert seen_tasks == ["improve", "improve"]


async def test_main_category_routing_cli_overrides_validate_and_apply_to_category_tasks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = _write_cli_test_config(tmp_path)
    config_text = (
        config_path.read_text(encoding="utf-8")
        + """
[providers.local.models.m2]
model_id = "openai/test-model-2"
temperature = 0.0
max_tokens = 100

[providers.cloud]
timeout = 10.0

[providers.cloud.tiers.c]
api_key_env = "MISSING_CLOUD_KEYS"
max_concurrent = 1
max_retries = 1

[providers.cloud.models.cm]
model_id = "openai/cloud-model"
temperature = 0.0
max_tokens = 100

[tasks.translate_story]
primary = { provider = "cloud", tier = "c", model = "cm" }
max_global_retries = 0

[tasks.translate_ui]
primary = { provider = "cloud", tier = "c", model = "cm" }
max_global_retries = 0
"""
    )
    config_path.write_text(config_text, encoding="utf-8")
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": [
                    {"Name": "Story/S1_L1", "Text": "你好"},
                    {"Name": "UI/Start", "Text": "确认"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    mock_completion = AsyncMock(return_value=_make_response("Bản dịch"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    monkeypatch.chdir(tmp_path)

    await main_async(
        [
            "-c",
            str(config_path),
            "-id",
            str(input_dir),
            "-od",
            str(output_dir),
            "--provider",
            "local",
            "--tier",
            "t",
            "--model",
            "m",
        ]
    )

    assert mock_completion.await_count == 2
    assert all(
        call.kwargs["model"] == "openai/test-model" for call in mock_completion.await_args_list
    )
    output_data = json.loads((output_dir / "json" / "sample.json").read_text(encoding="utf-8"))
    assert output_data["entries"] == [
        {"Name": "Story/S1_L1", "Text": "Bản dịch"},
        {"Name": "UI/Start", "Text": "Bản dịch"},
    ]

    # An override valid for [tasks.translate] but invalid for [tasks.translate_story]
    # fails during startup validation before any logs directory is created.
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(config_path),
                "-id",
                str(input_dir),
                "-od",
                str(tmp_path / "out_invalid"),
                "--model",
                "m2",
            ]
        )
    assert not (cwd / "logs").exists()


_BATCH_MARKER = "Dữ liệu đầu vào (JSON):\n"
_BATCH_SUFFIX = "\n\nTrả về JSON kết quả:"


def _extract_batch_payload(prompt: str) -> list[dict] | None:
    if _BATCH_MARKER not in prompt:
        return None
    raw_payload = prompt.split(_BATCH_MARKER, 1)[1].split(_BATCH_SUFFIX, 1)[0]
    payload = json.loads(raw_payload)
    return list(payload["items"])


async def test_batch_eligibility_excludes_story_long_cached_glossary_and_resumed(
    tmp_path: Path,
) -> None:
    disabled = BatchingConfig(enabled=False)
    enabled = BatchingConfig(enabled=True, batch_size=2, max_entry_chars=10)
    entry = {"Name": "UI/Confirm", "Text": "确认"}
    prompt = {"original_text": "确认", "glossary_matches": []}

    assert is_batch_eligible_entry(entry, prompt, mode="translate", batching_config=enabled)
    assert is_batch_eligible_entry(entry, prompt, mode="improve", batching_config=enabled)
    assert not is_batch_eligible_entry(entry, prompt, mode="glossary", batching_config=enabled)
    assert not is_batch_eligible_entry(entry, prompt, mode="translate", batching_config=disabled)

    # Story names, story prompt context, and script IDs never batch.
    assert not is_batch_eligible_entry(
        {"Name": "Story/S1_L1", "Text": "确认"},
        prompt,
        mode="translate",
        batching_config=enabled,
    )
    assert not is_batch_eligible_entry(
        entry,
        {"original_text": "确认", "story_context_header": "Cảnh: S1"},
        mode="translate",
        batching_config=enabled,
    )
    assert not is_batch_eligible_entry(
        entry,
        {"original_text": "确认", "script_id": "S1"},
        mode="translate",
        batching_config=enabled,
    )

    # Long strings, special characters, malformed entries/prompts are excluded.
    assert not is_batch_eligible_entry(
        {"Name": "UI/Long", "Text": "这是一个超过十个字符长度的界面提示文本"},
        prompt,
        mode="translate",
        batching_config=enabled,
    )
    assert not is_batch_eligible_entry(
        {"Name": "UI/Special", "Text": "……。"},
        prompt,
        mode="translate",
        batching_config=enabled,
    )
    assert not is_batch_eligible_entry(
        {"Name": "UI/MissingText"}, prompt, mode="translate", batching_config=enabled
    )
    assert not is_batch_eligible_entry(
        entry, "not-a-dict", mode="translate", batching_config=enabled
    )

    # Entries already answered by glossary/caches need no batch LLM slot.
    assert not is_batch_eligible_entry(
        entry,
        prompt,
        mode="translate",
        batching_config=enabled,
        glossary_text={"确认": "Xác nhận"},
    )
    assert not is_batch_eligible_entry(
        entry,
        prompt,
        mode="translate",
        batching_config=enabled,
        translation_pairs={"确认": "Xác nhận"},
    )
    assert not is_batch_eligible_entry(
        entry,
        prompt,
        mode="translate",
        batching_config=enabled,
        translation_cache={"确认": "Xác nhận"},
    )

    checkpoint = CheckpointManager(tmp_path / "checkpoint.json", mode="translate")
    checkpoint.ensure_file("sample.json")
    assert is_batch_eligible_entry(
        entry,
        prompt,
        mode="translate",
        batching_config=enabled,
        checkpoint=checkpoint,
        file_name="sample.json",
        entry_index=0,
    )
    await checkpoint.record_entry_completion(
        file_name="sample.json",
        index=0,
        name="UI/Confirm",
        original="确认",
        translated="Xác nhận",
        contextual=False,
        cache_translation=True,
    )
    assert not is_batch_eligible_entry(
        entry,
        prompt,
        mode="translate",
        batching_config=enabled,
        checkpoint=checkpoint,
        file_name="sample.json",
        entry_index=0,
    )


async def test_process_json_file_batches_short_ui_entries_in_one_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    entries = [
        {"Name": "UI/Confirm", "Text": "确认"},
        {"Name": "UI/Cancel", "Text": "取消"},
        {"Name": "UI/Setting", "Text": "设置"},
        {"Name": "UI/Back", "Text": "返回"},
    ]
    translations = {
        "0": "Xác nhận",
        "1": "Hủy bỏ",
        "2": "Cài đặt",
        "3": "Quay lại",
    }
    calls: list[str] = []

    async def fake_acompletion(**kwargs: object) -> SimpleNamespace:
        prompt = str(kwargs["messages"][0]["content"])  # type: ignore[index]
        calls.append(prompt)
        payload = _extract_batch_payload(prompt)
        if payload is None:
            raise AssertionError(f"Unexpected single-entry LLM call: {prompt}")
        assert [item["id"] for item in payload] == ["0", "1", "2", "3"]
        assert [item["name"] for item in payload] == [
            "UI/Confirm",
            "UI/Cancel",
            "UI/Setting",
            "UI/Back",
        ]
        # Return out of order to prove ids restore original order.
        ordered_ids = ["2", "0", "3", "1"]
        return _make_response(
            json.dumps(
                {
                    "translations": [
                        {"id": item_id, "text": translations[item_id]} for item_id in ordered_ids
                    ]
                },
                ensure_ascii=False,
            )
        )

    mock_completion = AsyncMock(side_effect=fake_acompletion)
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    source_file = tmp_path / "batch.json"
    file_content = json.dumps(
        {"Language": "ChineseSimplified", "entries": entries}, ensure_ascii=False
    )
    source_file.write_text(file_content, encoding="utf-8")
    output_dir = tmp_path / "out"
    all_data_dict: list[dict] = []
    translation_pairs: dict[str, str] = {}
    run_stats = {"failed": 0, "validation_warnings": 0}
    checkpoint = CheckpointManager(tmp_path / "checkpoint.json", mode="translate")
    engine = _make_local_engine(
        max_retries=1,
        batching=BatchingConfig(enabled=True, batch_size=4),
    )

    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=all_data_dict,
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=output_dir,
        run_stats=run_stats,
        max_concurrent=4,
        checkpoint=checkpoint,
    )

    assert mock_completion.await_count == 1
    assert len(calls) == 1
    output = json.loads((output_dir / "batch.json").read_text(encoding="utf-8"))
    assert output["entries"] == [
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "UI/Cancel", "Text": "Hủy bỏ"},
        {"Name": "UI/Setting", "Text": "Cài đặt"},
        {"Name": "UI/Back", "Text": "Quay lại"},
    ]
    assert translation_pairs == {
        "确认": "Xác nhận",
        "取消": "Hủy bỏ",
        "设置": "Cài đặt",
        "返回": "Quay lại",
    }
    assert [item["Name"] for item in all_data_dict] == [
        "UI/Confirm",
        "UI/Cancel",
        "UI/Setting",
        "UI/Back",
    ]
    assert run_stats["failed"] == 0
    assert (
        checkpoint.get_completed_entry("batch.json", 1, "UI/Cancel", "取消")["Translated"]
        == "Hủy bỏ"
    )
    persisted = load_checkpoint_state(tmp_path / "checkpoint.json", mode="translate")
    assert persisted["Files"]["batch.json"]["Completed"] is True
    assert len(persisted["Files"]["batch.json"]["Entries"]) == 4


async def test_process_json_file_keeps_story_entries_out_of_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    entries = [
        {"Name": "Story/S1_L1", "Text": "师兄请留步"},
        {"Name": "UI/Confirm", "Text": "确认"},
        {"Name": "Story/S1_L2", "Text": "师弟保重"},
        {"Name": "UI/Cancel", "Text": "取消"},
        {"Name": "UI/Back", "Text": "返回"},
    ]
    ui_translations = {"1": "Xác nhận", "3": "Hủy bỏ", "4": "Quay lại"}
    story_translations = {
        "师兄请留步": "Sư huynh xin dừng bước",
        "师弟保重": "Sư đệ bảo trọng",
    }
    batch_calls: list[str] = []
    single_prompts: list[str] = []

    async def fake_acompletion(**kwargs: object) -> SimpleNamespace:
        prompt = str(kwargs["messages"][0]["content"])  # type: ignore[index]
        payload = _extract_batch_payload(prompt)
        if payload is not None:
            batch_calls.append(prompt)
            assert [item["id"] for item in payload] == ["1", "3", "4"]
            assert "Story/" not in json.dumps(payload, ensure_ascii=False)
            assert "师兄请留步" not in prompt
            assert "师弟保重" not in prompt
            return _make_response(
                json.dumps(
                    {
                        "translations": [
                            {"id": item["id"], "text": ui_translations[item["id"]]}
                            for item in payload
                        ]
                    },
                    ensure_ascii=False,
                )
            )
        single_prompts.append(prompt)
        for original, translated in story_translations.items():
            if original in prompt:
                return _make_response(translated)
        raise AssertionError(f"Unexpected single-entry call: {prompt}")

    mock_completion = AsyncMock(side_effect=fake_acompletion)
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    source_file = tmp_path / "mixed.json"
    file_content = json.dumps(
        {"Language": "ChineseSimplified", "entries": entries}, ensure_ascii=False
    )
    source_file.write_text(file_content, encoding="utf-8")
    output_dir = tmp_path / "out"
    translation_pairs: dict[str, str] = {}
    engine = _make_local_engine(
        max_retries=1,
        batching=BatchingConfig(enabled=True, batch_size=4),
    )

    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=[],
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=output_dir,
        max_concurrent=4,
    )

    assert len(batch_calls) == 1
    assert len(single_prompts) == 2
    assert mock_completion.await_count == 3
    output = json.loads((output_dir / "mixed.json").read_text(encoding="utf-8"))
    assert output["entries"] == [
        {"Name": "Story/S1_L1", "Text": "Sư huynh xin dừng bước"},
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "Story/S1_L2", "Text": "Sư đệ bảo trọng"},
        {"Name": "UI/Cancel", "Text": "Hủy bỏ"},
        {"Name": "UI/Back", "Text": "Quay lại"},
    ]
    assert translation_pairs["确认"] == "Xác nhận"
    assert translation_pairs["取消"] == "Hủy bỏ"
    assert translation_pairs["返回"] == "Quay lại"


async def test_process_json_file_partial_batch_response_falls_back_to_single_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    entries = [
        {"Name": "UI/Confirm", "Text": "确认"},
        {"Name": "UI/Cancel", "Text": "取消"},
    ]
    single_translations = {"确认": "Xác nhận", "取消": "Hủy bỏ"}
    batch_calls = 0
    single_prompts: list[str] = []

    async def fake_acompletion(**kwargs: object) -> SimpleNamespace:
        nonlocal batch_calls
        prompt = str(kwargs["messages"][0]["content"])  # type: ignore[index]
        if _extract_batch_payload(prompt) is not None:
            batch_calls += 1
            # Partial response: id "1" is omitted and must trigger fallback.
            return _make_response(
                json.dumps(
                    {"translations": [{"id": "0", "text": "Xác nhận"}]},
                    ensure_ascii=False,
                )
            )
        single_prompts.append(prompt)
        for original, translated in single_translations.items():
            if original in prompt:
                return _make_response(translated)
        raise AssertionError(f"Unexpected single-entry call: {prompt}")

    mock_completion = AsyncMock(side_effect=fake_acompletion)
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    source_file = tmp_path / "partial.json"
    file_content = json.dumps(
        {"Language": "ChineseSimplified", "entries": entries}, ensure_ascii=False
    )
    source_file.write_text(file_content, encoding="utf-8")
    output_dir = tmp_path / "out"
    translation_pairs: dict[str, str] = {}
    engine = _make_local_engine(
        max_retries=1,
        batching=BatchingConfig(enabled=True, batch_size=2),
    )

    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=[],
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=output_dir,
        max_concurrent=2,
    )

    assert batch_calls == 1
    assert len(single_prompts) == 2
    assert mock_completion.await_count == 3
    output = json.loads((output_dir / "partial.json").read_text(encoding="utf-8"))
    assert output["entries"] == [
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "UI/Cancel", "Text": "Hủy bỏ"},
    ]
    assert translation_pairs == {"确认": "Xác nhận", "取消": "Hủy bỏ"}


async def test_process_json_file_hard_invalid_batch_item_falls_back_without_poisoning_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    entries = [
        {"Name": "UI/Confirm", "Text": "确认"},
        {"Name": "UI/Setting", "Text": "设置{{0:N0}}"},
    ]
    bad_batch_translation = "Cài đặt"
    single_translations = {"确认": "Xác nhận", "设置{{0:N0}}": "Cài đặt {{0:N0}}"}
    batch_calls = 0
    single_prompts: list[str] = []

    async def fake_acompletion(**kwargs: object) -> SimpleNamespace:
        nonlocal batch_calls
        prompt = str(kwargs["messages"][0]["content"])  # type: ignore[index]
        if _extract_batch_payload(prompt) is not None:
            batch_calls += 1
            return _make_response(
                json.dumps(
                    {
                        "translations": [
                            {"id": "0", "text": "Xác nhận"},
                            {"id": "1", "text": bad_batch_translation},
                        ]
                    },
                    ensure_ascii=False,
                )
            )
        single_prompts.append(prompt)
        for original, translated in single_translations.items():
            if original in prompt:
                return _make_response(translated)
        raise AssertionError(f"Unexpected single-entry call: {prompt}")

    mock_completion = AsyncMock(side_effect=fake_acompletion)
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    source_file = tmp_path / "hard_invalid.json"
    file_content = json.dumps(
        {"Language": "ChineseSimplified", "entries": entries}, ensure_ascii=False
    )
    source_file.write_text(file_content, encoding="utf-8")
    output_dir = tmp_path / "out"
    translation_pairs: dict[str, str] = {}
    engine = _make_local_engine(
        max_retries=1,
        batching=BatchingConfig(enabled=True, batch_size=2),
    )

    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=[],
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=output_dir,
        max_concurrent=2,
    )

    assert batch_calls == 1
    assert len(single_prompts) == 2
    assert mock_completion.await_count == 3
    output = json.loads((output_dir / "hard_invalid.json").read_text(encoding="utf-8"))
    assert output["entries"] == [
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "UI/Setting", "Text": "Cài đặt {{0:N0}}"},
    ]
    assert translation_pairs == {
        "确认": "Xác nhận",
        "设置{{0:N0}}": "Cài đặt {{0:N0}}",
    }
    assert bad_batch_translation not in translation_pairs.values()


async def test_process_json_file_batch_fallback_failure_is_not_cached_and_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    entries = [
        {"Name": "UI/Confirm", "Text": "确认"},
        {"Name": "UI/Cancel", "Text": "取消"},
    ]
    batch_calls = 0
    single_prompts: list[str] = []

    async def fake_acompletion(**kwargs: object) -> SimpleNamespace:
        nonlocal batch_calls
        prompt = str(kwargs["messages"][0]["content"])  # type: ignore[index]
        if _extract_batch_payload(prompt) is not None:
            batch_calls += 1
            return _make_response("not valid json")
        single_prompts.append(prompt)
        if "确认" in prompt:
            return _make_response("Xác nhận")
        if "取消" in prompt:
            return _make_response("")
        raise AssertionError(f"Unexpected single-entry call: {prompt}")

    mock_completion = AsyncMock(side_effect=fake_acompletion)
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)

    source_file = tmp_path / "fallback_fail.json"
    file_content = json.dumps(
        {"Language": "ChineseSimplified", "entries": entries}, ensure_ascii=False
    )
    source_file.write_text(file_content, encoding="utf-8")
    output_dir = tmp_path / "out"
    translation_pairs: dict[str, str] = {}
    failed_entries: list[dict] = []
    checkpoint = CheckpointManager(tmp_path / "checkpoint.json", mode="translate")
    engine = _make_local_engine(
        max_retries=1,
        batching=BatchingConfig(enabled=True, batch_size=2),
    )

    await process_json_file(
        file_path=source_file,
        file_content=file_content,
        translated_file_content=None,
        all_data_dict=[],
        translation_pairs=translation_pairs,
        engine=engine,
        mode="translate",
        json_output_dir=output_dir,
        max_concurrent=2,
        failed_entries=failed_entries,
        checkpoint=checkpoint,
    )

    assert batch_calls == 1
    assert len(single_prompts) == 2
    assert mock_completion.await_count == 3
    output = json.loads((output_dir / "fallback_fail.json").read_text(encoding="utf-8"))
    assert output["entries"] == [
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "UI/Cancel", "Text": "取消"},
    ]
    assert translation_pairs == {"确认": "Xác nhận"}
    assert len(failed_entries) == 1
    failed = failed_entries[0]
    assert failed["File"] == "fallback_fail.json"
    assert failed["Index"] == 1
    assert failed["Name"] == "UI/Cancel"
    assert failed["Original"] == "取消"
    assert failed["Mode"] == "translate"
    assert failed["Task"] == "translate"
    assert failed["ValidationOutcome"] == "hard_failed"
    assert "Empty response" in failed["Error"]
    assert checkpoint.get_completed_entry("fallback_fail.json", 0, "UI/Confirm", "确认")
    assert checkpoint.get_completed_entry("fallback_fail.json", 1, "UI/Cancel", "取消") is None
    persisted = load_checkpoint_state(tmp_path / "checkpoint.json", mode="translate")
    assert persisted["Files"]["fallback_fail.json"]["Completed"] is False
    assert list(persisted["Files"]["fallback_fail.json"]["Entries"]) == ["0"]


async def test_retry_failed_entries_batches_short_ui_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_OPENAI_API_KEYS", raising=False)
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out" / "json"
    input_dir.mkdir()
    output_dir.mkdir(parents=True)
    input_entries = [
        {"Name": "UI/Confirm", "Text": "确认"},
        {"Name": "UI/Cancel", "Text": "取消"},
        {"Name": "UI/Keep", "Text": "保留"},
    ]
    input_data = {"Language": "ChineseSimplified", "entries": input_entries}
    (input_dir / "sample.json").write_text(
        json.dumps(input_data, ensure_ascii=False), encoding="utf-8"
    )
    output_path = output_dir / "sample.json"
    output_path.write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": [
                    {"Name": "UI/Confirm", "Text": "cũ"},
                    {"Name": "UI/Cancel", "Text": "cũ"},
                    {"Name": "UI/Keep", "Text": "Giữ nguyên"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    failed_records = [
        {
            "File": "sample.json",
            "Index": 0,
            "Name": "UI/Confirm",
            "Original": "确认",
            "Mode": "translate",
            "Task": "translate",
            "Route": "old",
            "Error": "old",
            "ValidationOutcome": "not_run",
            "ValidationRetries": 0,
            "ValidationWarnings": [],
        },
        {
            "File": "sample.json",
            "Index": 1,
            "Name": "UI/Cancel",
            "Original": "取消",
            "Mode": "translate",
            "Task": "translate",
            "Route": "old",
            "Error": "old",
            "ValidationOutcome": "not_run",
            "ValidationRetries": 0,
            "ValidationWarnings": [],
        },
    ]
    translations = {"0": "Xác nhận", "1": "Hủy bỏ"}

    async def fake_acompletion(**kwargs: object) -> SimpleNamespace:
        prompt = str(kwargs["messages"][0]["content"])  # type: ignore[index]
        payload = _extract_batch_payload(prompt)
        if payload is None:
            raise AssertionError(f"Unexpected single-entry retry call: {prompt}")
        assert [item["id"] for item in payload] == ["0", "1"]
        return _make_response(
            json.dumps(
                {
                    "translations": [
                        {"id": "1", "text": translations["1"]},
                        {"id": "0", "text": translations["0"]},
                    ]
                },
                ensure_ascii=False,
            )
        )

    mock_completion = AsyncMock(side_effect=fake_acompletion)
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    engine = _make_local_engine(
        max_retries=1,
        batching=BatchingConfig(enabled=True, batch_size=4),
    )
    details: list[dict] = []
    run_stats = {"failed": 0, "validation_warnings": 0}

    still_failed, recovered_pairs = await retry_failed_entries(
        failed_records=failed_records,
        input_dir=input_dir,
        json_output_dir=output_dir,
        engine=engine,
        mode="translate",
        all_data_dict=details,
        run_stats=run_stats,
        max_concurrent=2,
    )

    assert mock_completion.await_count == 1
    assert still_failed == []
    assert recovered_pairs == [("确认", "Xác nhận"), ("取消", "Hủy bỏ")]
    assert run_stats["failed"] == 0
    updated_output = json.loads(output_path.read_text(encoding="utf-8"))
    assert updated_output["entries"] == [
        {"Name": "UI/Confirm", "Text": "Xác nhận"},
        {"Name": "UI/Cancel", "Text": "Hủy bỏ"},
        {"Name": "UI/Keep", "Text": "Giữ nguyên"},
    ]
    assert details == [
        {"Name": "UI/Confirm", "Original": "确认", "Raw": None, "Translated": "Xác nhận"},
        {"Name": "UI/Cancel", "Original": "取消", "Raw": None, "Translated": "Hủy bỏ"},
    ]


async def test_main_cli_dry_run_flag_and_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = build_parser()
    assert parser.parse_args(["--dry-run"]).dry_run is True

    config_path = _write_cli_test_config(tmp_path)
    input_dir = tmp_path / "inputs"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": [{"Name": "UI/Only", "Text": "确认"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(config_path),
                "-m",
                "glossary",
                "-id",
                str(input_dir),
                "--dry-run",
            ]
        )
    with pytest.raises(SystemExit):
        await main_async(
            [
                "-c",
                str(config_path),
                "-id",
                str(input_dir),
                "--dry-run",
                "--retry-failed",
                str(tmp_path / "missing_failed_entries.json"),
            ]
        )
    assert not (cwd / "logs").exists()


async def test_main_dry_run_previews_cache_categories_volume_and_routes_without_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_path = _write_cli_test_config(tmp_path)
    config_text = (
        config_path.read_text(encoding="utf-8").replace(
            "auto_sync_glossary = false", "auto_sync_glossary = true"
        )
        + """
[tasks.translate_story]
primary = { provider = "local", tier = "t", model = "m" }
max_global_retries = 0

[tasks.translate_ui]
primary = { provider = "local", tier = "t", model = "m" }
max_global_retries = 0
"""
    )
    config_path.write_text(config_text, encoding="utf-8")

    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "out"
    input_dir.mkdir()
    (input_dir / "sample.json").write_text(
        json.dumps(
            {
                "Language": "ChineseSimplified",
                "entries": {
                    "Array": [
                        {"Name": "Story/S1_L1", "Text": "师兄请留步"},
                        {"Name": "UI/Confirm", "Text": "确认"},
                        {"Name": "UI/Setting", "Text": "设置"},
                        {"Name": "UI/Back", "Text": "返回"},
                        {"Name": "UI/BackAgain", "Text": "返回"},
                        {"Name": "UI/Special", "Text": "？？？"},
                        {"Name": "UI/Empty", "Text": "   "},
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (input_dir / "english.json").write_text(
        json.dumps(
            {
                "Language": "English",
                "entries": [{"Name": "UI/English", "Text": "Confirm"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    glossary_path = tmp_path / "glossary.json"
    glossary_path.write_text(
        json.dumps(
            [
                {
                    "Name": "UI/Confirm",
                    "Original": "确认",
                    "Translated": "Xác nhận",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    old_file = tmp_path / "old_pairs.txt"
    old_file.write_text("设置=Cài đặt\n", encoding="utf-8")

    mock_completion = AsyncMock(return_value=_make_response("Không được gọi"))
    monkeypatch.setattr("src.translator.litellm.acompletion", mock_completion)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    await main_async(
        [
            "-c",
            str(config_path),
            "-id",
            str(input_dir),
            "-od",
            str(output_dir),
            "-gf",
            str(glossary_path),
            "-olf",
            str(old_file),
            "--dry-run",
        ]
    )

    assert mock_completion.await_count == 0
    assert not output_dir.exists()
    assert not (cwd / "logs").exists()
    report_output = capsys.readouterr().out
    assert "Dry-run preview" in report_output
    assert "Files scanned: 1 (ChineseSimplified of 2 input JSON files)" in report_output
    assert "Entries scanned: 7 (story=1, ui=6)" in report_output
    assert "Estimated cache hits: glossary=1, pairs=1, old_cache=1 (total=3)" in report_output
    assert "Skipped without LLM: empty=1, special_chars=1" in report_output
    assert "Entries needing translation: 2 (story=1, ui=1)" in report_output
    assert "Estimated volume: 7 characters (~2 tokens)" in report_output
    assert "Category tasks: story -> 'translate_story', ui -> 'translate_ui'" in report_output
    assert "Active route chain for task 'translate_story': local.t.m" in report_output
    assert "Active route chain for task 'translate_ui': local.t.m" in report_output
