from __future__ import annotations

import asyncio
import copy
import heapq
import json
import time
from collections.abc import Coroutine
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tqdm.asyncio import tqdm as async_tqdm

from src.config import BatchingConfig
from src.logger import logger
from src.prompt_preparer import prepare_prompt_data
from src.utils import (
    SPECIAL_CHARS,
    async_atomic_write_json,
    build_translation_prompt,
    parse_json_entries,
    preprocess_text,
)

if TYPE_CHECKING:
    from src.translator import TranslationEngine


CHECKPOINT_FILENAME = "checkpoint.json"
CHECKPOINT_VERSION = 1


def _empty_checkpoint_state(mode: str) -> dict[str, Any]:
    return {
        "Version": CHECKPOINT_VERSION,
        "Mode": mode,
        "Files": {},
        "Cache": {"Shared": {}, "Contextual": {}},
    }


def _normalize_string_mapping(value: Any, *, field: str) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Checkpoint field '{field}' must be an object.")
    normalized: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not isinstance(item, str):
            raise ValueError(
                f"Checkpoint field '{field}' must contain string keys and string values."
            )
        normalized[key] = item
    return normalized


def load_checkpoint_state(path: str | Path, *, mode: str) -> dict[str, Any]:
    """Load and validate a checkpoint JSON file for the requested mode."""
    checkpoint_path = Path(path)
    raw = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Checkpoint root must be a JSON object.")
    if raw.get("Version") != CHECKPOINT_VERSION:
        raise ValueError(f"Unsupported checkpoint version: {raw.get('Version')!r}")
    checkpoint_mode = raw.get("Mode")
    if checkpoint_mode != mode:
        raise ValueError(
            f"Checkpoint mode '{checkpoint_mode}' does not match current mode '{mode}'."
        )

    files_raw = raw.get("Files")
    if not isinstance(files_raw, dict):
        raise ValueError("Checkpoint field 'Files' must be an object.")
    files: dict[str, dict[str, Any]] = {}
    for file_name, file_raw in files_raw.items():
        if not isinstance(file_name, str) or not isinstance(file_raw, dict):
            raise ValueError("Checkpoint 'Files' entries must be objects keyed by file name.")
        entries_raw = file_raw.get("Entries", {})
        if not isinstance(entries_raw, dict):
            raise ValueError(f"Checkpoint file '{file_name}' Entries must be an object.")
        entries: dict[str, dict[str, Any]] = {}
        for index_key, entry_raw in entries_raw.items():
            if not isinstance(index_key, str) or not isinstance(entry_raw, dict):
                raise ValueError(
                    f"Checkpoint entry in '{file_name}' must be an object keyed by entry index."
                )
            name = entry_raw.get("Name")
            original = entry_raw.get("Original")
            translated = entry_raw.get("Translated")
            if (
                not isinstance(name, str)
                or not isinstance(original, str)
                or not isinstance(translated, str)
            ):
                raise ValueError(
                    f"Checkpoint entry '{index_key}' in '{file_name}' must contain string "
                    "Name, Original, and Translated values."
                )
            contextual_flag = entry_raw.get("Contextual", False)
            if not isinstance(contextual_flag, bool):
                raise ValueError(
                    f"Checkpoint entry '{index_key}' in '{file_name}' Contextual must be boolean."
                )
            try:
                normalized_index = int(index_key)
            except ValueError as exc:
                raise ValueError(
                    f"Checkpoint entry index '{index_key}' in '{file_name}' must be an integer."
                ) from exc
            if normalized_index < 0 or str(normalized_index) != index_key:
                raise ValueError(
                    f"Checkpoint entry index '{index_key}' in '{file_name}' is invalid."
                )
            entries[str(normalized_index)] = {
                "Name": name,
                "Original": original,
                "Translated": translated,
                "Contextual": contextual_flag,
            }
        completed = file_raw.get("Completed", False)
        if not isinstance(completed, bool):
            raise ValueError(f"Checkpoint file '{file_name}' Completed must be boolean.")
        files[file_name] = {"Completed": completed, "Entries": entries}

    cache_raw = raw.get("Cache", {})
    if not isinstance(cache_raw, dict):
        raise ValueError("Checkpoint field 'Cache' must be an object.")
    shared = _normalize_string_mapping(cache_raw.get("Shared", {}), field="Cache.Shared")
    contextual_raw = cache_raw.get("Contextual", {})
    if not isinstance(contextual_raw, dict):
        raise ValueError("Checkpoint field 'Cache.Contextual' must be an object.")
    contextual: dict[str, dict[str, str]] = {}
    for context_file_name, mapping in contextual_raw.items():
        if not isinstance(context_file_name, str):
            raise ValueError("Checkpoint Cache.Contextual keys must be file names.")
        contextual[context_file_name] = _normalize_string_mapping(
            mapping, field=f"Cache.Contextual.{context_file_name}"
        )

    return {
        "Version": CHECKPOINT_VERSION,
        "Mode": mode,
        "Files": files,
        "Cache": {"Shared": shared, "Contextual": contextual},
    }


class CheckpointManager:
    """Manage crash-safe incremental state and caches with atomic JSON flushes."""

    def __init__(
        self,
        path: str | Path,
        *,
        mode: str,
        resume: bool = False,
        flush_interval: int = 10,
    ) -> None:
        self.path = Path(path)
        self.mode = mode
        self.flush_interval = max(int(flush_interval), 1)
        self._lock = asyncio.Lock()
        self._state = _empty_checkpoint_state(mode)
        self._updates_since_flush = 0
        self.has_errors = False

        if resume:
            try:
                self._state = load_checkpoint_state(self.path, mode=mode)
            except FileNotFoundError:
                logger.warning(
                    f"Checkpoint file not found for --resume: {self.path}. Starting a fresh run."
                )
            except (OSError, ValueError, TypeError) as exc:
                logger.warning(
                    f"Could not load checkpoint '{self.path}' ({exc}). Starting a fresh run."
                )
            else:
                logger.info(
                    f"Resumed checkpoint '{self.path}': {self.completed_entry_count} completed "
                    f"entries across {self.completed_file_count} completed files, "
                    f"{len(self._state['Cache']['Shared'])} shared cache entries."
                )
        elif self.path.exists():
            logger.info(
                f"Ignoring existing checkpoint '{self.path}' because --resume was not set; "
                "starting fresh."
            )

    @property
    def completed_entry_count(self) -> int:
        return sum(len(item["Entries"]) for item in self._state["Files"].values())

    @property
    def completed_file_count(self) -> int:
        return sum(1 for item in self._state["Files"].values() if item.get("Completed"))

    def ensure_file(self, file_name: str) -> None:
        self._state["Files"].setdefault(file_name, {"Completed": False, "Entries": {}})

    def seed_shared_cache(self, translation_pairs: dict[str, str]) -> None:
        for original, translated in self._state["Cache"]["Shared"].items():
            translation_pairs.setdefault(original, translated)

    def contextual_cache_for_file(self, file_name: str) -> dict[str, str]:
        return dict(self._state["Cache"]["Contextual"].get(file_name, {}))

    def get_completed_entry(
        self,
        file_name: str,
        index: int,
        entry_name: str,
        original_text: str,
    ) -> dict[str, Any] | None:
        file_state = self._state["Files"].get(file_name)
        if not file_state:
            return None
        record = file_state["Entries"].get(str(index))
        if not record:
            return None
        if record.get("Name") != entry_name or record.get("Original") != original_text:
            return None
        return dict(record)

    async def record_entry_completion(
        self,
        *,
        file_name: str,
        index: int,
        name: str,
        original: str,
        translated: str,
        contextual: bool,
        cache_translation: bool,
    ) -> None:
        file_state = self._state["Files"].setdefault(file_name, {"Completed": False, "Entries": {}})
        file_state["Entries"][str(index)] = {
            "Name": name,
            "Original": original,
            "Translated": translated,
            "Contextual": bool(contextual),
        }
        if cache_translation and translated:
            if contextual:
                cache_key = f"{name}::{original}"
                self._state["Cache"]["Contextual"].setdefault(file_name, {}).setdefault(
                    cache_key, translated
                )
            else:
                self._state["Cache"]["Shared"].setdefault(original, translated)
        self._updates_since_flush += 1
        if self._updates_since_flush >= self.flush_interval:
            await self.flush()

    async def mark_file_completed(self, file_name: str, *, all_succeeded: bool = True) -> None:
        file_state = self._state["Files"].setdefault(file_name, {"Completed": False, "Entries": {}})
        file_state["Completed"] = bool(all_succeeded)
        if not all_succeeded:
            self.has_errors = True
        await self.flush(force=True)

    async def flush(self, *, force: bool = False) -> None:
        if not force and self._updates_since_flush < self.flush_interval:
            return
        async with self._lock:
            if not force and self._updates_since_flush < self.flush_interval:
                return
            pending = self._updates_since_flush
            self._updates_since_flush = 0
            snapshot = copy.deepcopy(self._state)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                await async_atomic_write_json(self.path, snapshot, indent=2)
            except OSError as exc:
                self._updates_since_flush += pending
                logger.warning(f"Could not write checkpoint '{self.path}': {exc}")

    async def clear(self) -> None:
        async with self._lock:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                logger.warning(f"Could not remove checkpoint '{self.path}': {exc}")
                return
            self._state = _empty_checkpoint_state(self.mode)
            self._updates_since_flush = 0

    def record_error(self) -> None:
        self.has_errors = True


def _entry_has_failure_record(
    failed_entries: list[dict[str, Any]],
    file_name: str,
    entry_index: int,
) -> bool:
    return any(
        isinstance(record, dict)
        and record.get("File") == file_name
        and record.get("Index") == entry_index
        for record in failed_entries
    )


def _key_variants(key: str) -> tuple[str, ...]:
    if key.startswith("Story/"):
        return (key, key.removeprefix("Story/"))
    return (key, f"Story/{key}")


def _lookup_by_key(mapping: dict[str, str], key: str) -> str | None:
    for variant in _key_variants(key):
        val = mapping.get(variant)
        if val is not None:
            return val
    return None


def _store_by_key(mapping: dict[str, str], key: str, value: str) -> None:
    for variant in _key_variants(key):
        mapping[variant] = value


def classify_entry_category(entry: Any, prompt_data: Any = None) -> str:
    """Classify an entry for category-aware routing as ``story`` or ``ui``.

    ``Story/`` entries and flowchart-mapped dialogue (carrying story context or
    a script ID) route as ``story``; UI, LegendInfo, and short non-story
    strings route as ``ui``.
    """
    entry_name = ""
    if isinstance(entry, dict):
        entry_name = str(entry.get("Name") or entry.get("key") or "")
    if entry_name.startswith("Story/"):
        return "story"
    if isinstance(prompt_data, dict) and (
        prompt_data.get("story_context_header") or prompt_data.get("script_id")
    ):
        return "story"
    return "ui"


def resolve_entry_task_name(
    engine: Any,
    mode: str,
    entry: Any,
    prompt_data: Any = None,
) -> str:
    """Resolve the task name for an entry using optional category task routing."""
    category = classify_entry_category(entry, prompt_data)
    config_obj = getattr(engine, "config", None)
    resolver = getattr(config_obj, "resolve_task_for_category", None)
    if callable(resolver):
        resolved = resolver(mode, category)
        if isinstance(resolved, str) and resolved:
            return resolved
    return mode


def _get_batching_config(engine: Any) -> Any | None:
    """Return an enabled batching config, ignoring MagicMock/fake attributes."""
    config_obj = getattr(engine, "config", None)
    batching_cfg = getattr(config_obj, "batching", None)
    if batching_cfg is None:
        return None
    if isinstance(batching_cfg, BatchingConfig):
        return batching_cfg if batching_cfg.enabled else None
    enabled = getattr(batching_cfg, "enabled", None)
    if isinstance(enabled, bool) and enabled:
        return batching_cfg
    return None


def is_batch_eligible_entry(
    entry: Any,
    prompt_data: Any,
    *,
    mode: str,
    batching_config: Any,
    glossary_text: dict[str, str] | None = None,
    translation_pairs: dict[str, str] | None = None,
    translation_cache: dict[str, str] | None = None,
    checkpoint: CheckpointManager | None = None,
    file_name: str | None = None,
    entry_index: int | None = None,
) -> bool:
    """Check whether an entry can join a short non-story batch LLM call.

    Story entries (``Story/`` names, flowchart dialogue with story context or
    script ID) are always excluded so dialogue windows/contextual caching stay
    untouched. Entries already resolvable by glossary/cache/checkpoint are also
    excluded because they require no LLM call.
    """
    if mode not in ("translate", "improve"):
        return False
    if not bool(getattr(batching_config, "enabled", False)):
        return False
    if not isinstance(entry, dict) or "Name" not in entry or "Text" not in entry:
        return False
    if not isinstance(prompt_data, dict):
        return False
    if prompt_data.get("story_context_header") or prompt_data.get("script_id"):
        return False

    category = classify_entry_category(entry, prompt_data)
    if category == "story":
        return False
    eligible_categories = getattr(batching_config, "eligible_categories", None) or []
    if category not in eligible_categories:
        return False

    name = str(entry.get("Name") or "")
    original_text = (entry.get("Text") or "").strip()
    if not name or not original_text or original_text in SPECIAL_CHARS:
        return False

    max_entry_chars = int(getattr(batching_config, "max_entry_chars", 0) or 0)
    if max_entry_chars <= 0 or len(original_text) > max_entry_chars:
        return False

    if glossary_text and glossary_text.get(original_text):
        return False
    if translation_pairs is not None and original_text in translation_pairs:
        return False
    if translation_cache and translation_cache.get(original_text):
        return False
    if (
        checkpoint is not None
        and file_name is not None
        and entry_index is not None
        and checkpoint.get_completed_entry(file_name, entry_index, name, original_text) is not None
    ):
        return False
    return True


def _make_batch_item(
    entry_index: int,
    entry: dict[str, Any],
    prompt_data: dict[str, Any],
) -> Any:
    """Build a ``BatchTranslationItem`` payload from an entry and prepared prompt."""
    from src.translator import BatchTranslationItem

    raw_original = (entry.get("Text") or "").strip()
    marker_original = prompt_data.get("original_text")
    if not isinstance(marker_original, str) or not marker_original:
        marker_original = preprocess_text(raw_original)
    raw_translation = prompt_data.get("raw_translation")
    glossary_matches = prompt_data.get("glossary_matches")
    return BatchTranslationItem(
        item_id=str(entry_index),
        name=str(entry.get("Name") or entry.get("key") or ""),
        original_text=marker_original,
        raw_translation=raw_translation
        if isinstance(raw_translation, str) and raw_translation
        else None,
        glossary_matches=list(glossary_matches)
        if isinstance(glossary_matches, (list, tuple))
        else [],
    )


async def _run_validated_batch(
    engine: Any,
    batch_items: list[Any],
    entry_indices: list[int],
    task_name: str,
    *,
    mode: str,
    override_provider: str | None,
    override_tier: str | None,
    override_model: str | None,
    semaphore: asyncio.Semaphore,
) -> tuple[dict[int, Any] | None, float, str | None]:
    """Call ``engine.translate_batch`` and require a complete valid result per entry."""
    batch_start = time.time()
    batch_result: Any = None
    translate_batch = getattr(engine, "translate_batch", None)
    try:
        if callable(translate_batch):
            async with semaphore:
                batch_result = await translate_batch(
                    batch_items,
                    task_name,
                    mode=mode,
                    override_provider=override_provider,
                    override_tier=override_tier,
                    override_model=override_model,
                )
    except Exception as exc:
        return None, time.time() - batch_start, f"Batch translation call failed: {exc}"
    duration = time.time() - batch_start
    if batch_result is None:
        return None, duration, "Batch engine returned no result."

    batch_ok = bool(getattr(batch_result, "succeeded", False)) and isinstance(
        getattr(batch_result, "items", None), dict
    )
    item_results: dict[int, Any] = {}
    if batch_ok:
        for idx in entry_indices:
            item_result = batch_result.items.get(str(idx))
            if (
                item_result is None
                or not bool(getattr(item_result, "succeeded", True))
                or not str(getattr(item_result, "text", "") or "").strip()
            ):
                batch_ok = False
                break
            item_results[idx] = item_result
    if not batch_ok:
        error = getattr(batch_result, "error", None) or "Batch translation returned invalid items."
        return None, duration, str(error)
    return item_results, duration, None


def _record_batch_validation_warnings(
    run_stats: dict[str, int] | None,
    entry_name: str,
    item_result: Any,
) -> None:
    """Count/log per-item validation warnings accepted from a batch response."""
    validation_warnings = list(getattr(item_result, "validation_warnings", []) or [])
    validation_outcome = str(getattr(item_result, "validation_outcome", "not_run") or "not_run")
    if validation_warnings or validation_outcome == "soft_accepted":
        if run_stats is not None:
            run_stats["validation_warnings"] = run_stats.get("validation_warnings", 0) + 1
        for warning in validation_warnings:
            logger.warning(
                f"Accepted batched translation with validation warning for "
                f"'{entry_name}': {warning}"
            )


def _order_script_items(
    items: list[tuple[int, dict[str, Any], dict[str, Any]]],
    script_id: str,
    flowchart: Any | None,
) -> list[tuple[int, dict[str, Any], dict[str, Any]]]:
    """Sort a script's mapped entries into flowchart execution order."""
    if len(items) <= 1:
        return items

    scripts_map = getattr(flowchart, "scripts", None) if flowchart is not None else None
    if isinstance(scripts_map, dict) and script_id in scripts_map:
        script_obj = scripts_map[script_id]
        script_lines = getattr(script_obj, "lines", None) or []
        order_by_key: dict[str, int] = {}
        for pos, line_obj in enumerate(script_lines):
            line_key = str(getattr(line_obj, "key", "") or "")
            if line_key:
                for variant in _key_variants(line_key):
                    order_by_key.setdefault(variant, pos)
        fallback_base = len(script_lines)
        return sorted(
            items,
            key=lambda item: (
                next(
                    (
                        order_by_key[v]
                        for v in _key_variants(str(item[1].get("Name") or item[1].get("key") or ""))
                        if v in order_by_key
                    ),
                    fallback_base + item[0],
                ),
                item[0],
            ),
        )

    # Fallback topological sort using prev_keys / next_keys when flowchart.scripts isn't populated
    idx_by_key: dict[str, int] = {}
    items_by_orig_idx: dict[int, tuple[int, dict[str, Any], dict[str, Any]]] = {}
    for item in items:
        orig_idx, entry, _ = item
        items_by_orig_idx[orig_idx] = item
        entry_name = str(entry.get("Name") or entry.get("key") or "")
        if entry_name:
            for variant in _key_variants(entry_name):
                idx_by_key.setdefault(variant, orig_idx)

    adj: dict[int, set[int]] = {orig_idx: set() for orig_idx in items_by_orig_idx}
    in_degree: dict[int, int] = {orig_idx: 0 for orig_idx in items_by_orig_idx}

    for orig_idx, _, p_data in items:
        for pk in p_data.get("prev_keys") or []:
            pred_idx = next((idx_by_key[v] for v in _key_variants(pk) if v in idx_by_key), None)
            if pred_idx is not None and pred_idx != orig_idx and orig_idx not in adj[pred_idx]:
                adj[pred_idx].add(orig_idx)
                in_degree[orig_idx] += 1
        for nk in p_data.get("next_keys") or []:
            succ_idx = next((idx_by_key[v] for v in _key_variants(nk) if v in idx_by_key), None)
            if succ_idx is not None and succ_idx != orig_idx and succ_idx not in adj[orig_idx]:
                adj[orig_idx].add(succ_idx)
                in_degree[succ_idx] += 1

    heap: list[int] = [orig_idx for orig_idx, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    ordered_indices: list[int] = []
    seen: set[int] = set()

    while heap:
        curr = heapq.heappop(heap)
        if curr in seen:
            continue
        seen.add(curr)
        ordered_indices.append(curr)
        for nxt in adj[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0 and nxt not in seen:
                heapq.heappush(heap, nxt)

    if len(ordered_indices) < len(items):
        for orig_idx, _, _ in sorted(items, key=lambda it: it[0]):
            if orig_idx not in seen:
                ordered_indices.append(orig_idx)

    return [items_by_orig_idx[orig_idx] for orig_idx in ordered_indices]


def _inject_dialogue_window(
    prompt_data: dict[str, Any],
    orig_by_key: dict[str, str],
    translated_by_key: dict[str, str],
    speaker_by_key: dict[str, str],
) -> None:
    """Rebuild prompt_data['prompt'] with the live sliding dialogue window."""
    story_header = prompt_data.get("story_context_header")
    if not story_header:
        return

    prev_speakers = prompt_data.get("prev_speakers") or {}
    next_speakers = prompt_data.get("next_speakers") or {}

    prev_lines_text: list[str] = []
    for pk in prompt_data.get("prev_keys") or []:
        orig_p = _lookup_by_key(orig_by_key, pk)
        trans_p = _lookup_by_key(translated_by_key, pk)
        if not orig_p and not trans_p:
            continue
        spk_p = prev_speakers.get(pk) or _lookup_by_key(speaker_by_key, pk) or "Nhân vật"
        if orig_p and trans_p:
            prev_lines_text.append(f"- {spk_p}: {orig_p} => {preprocess_text(trans_p)}")
        elif orig_p:
            prev_lines_text.append(f"- {spk_p}: {orig_p}")

    next_lines_text: list[str] = []
    for nk in prompt_data.get("next_keys") or []:
        orig_n = _lookup_by_key(orig_by_key, nk)
        if not orig_n:
            continue
        spk_n = next_speakers.get(nk) or _lookup_by_key(speaker_by_key, nk) or "Nhân vật"
        next_lines_text.append(f"- {spk_n}: {orig_n}")

    context_parts = [str(story_header)]
    if prev_lines_text:
        context_parts.append("Hội thoại trước đó:\n" + "\n".join(prev_lines_text))
    if next_lines_text:
        context_parts.append(
            "Lời thoại kế tiếp (để tham khảo ngữ cảnh):\n" + "\n".join(next_lines_text)
        )

    prompt_data["prompt"] = build_translation_prompt(
        original_text=prompt_data["original_text"],
        raw_translation=prompt_data.get("raw_translation"),
        glossary_matches=prompt_data.get("glossary_matches"),
        story_context="\n".join(context_parts),
    )


async def process_entry(
    entry: dict[str, Any],
    translate_pairs: dict[str, str],
    engine: TranslationEngine,
    mode: str = "translate",
    task_name: str | None = None,
    prompt_data: dict[str, Any] | None = None,
    glossary_text: dict[str, str] | None = None,
    translation_cache: dict[str, str] | None = None,
    run_stats: dict[str, int] | None = None,
    override_provider: str | None = None,
    override_tier: str | None = None,
    override_model: str | None = None,
    contextual_pairs: dict[str, str] | None = None,
    failed_entries: list[dict[str, Any]] | None = None,
    file_name: str | None = None,
    entry_index: int | None = None,
) -> dict[str, Any]:
    """Process a single entry for translation or improvement.

    Args:
        entry: The entry to process (dict with 'Name' and 'Text' keys).
        translate_pairs: In-run cache mapping raw original text to raw translated text.
        engine: TranslationEngine instance used for LLM calls.
        mode: 'translate' for fresh translation or 'improve' for improving existing translations.
        task_name: Explicit task name override in config.toml; when omitted, category-aware routing selects ``<mode>_story`` / ``<mode>_ui`` if configured, falling back to the mode task.
        prompt_data: Pre-prepared prompt data containing context, templates, and optional raw_translation.
        glossary_text: Glossary map from original text to translated text.
        translation_cache: Cache of previously translated text.
        run_stats: Dictionary to record run statistics.
        override_provider: Optional provider override for routing.
        override_tier: Optional tier override for routing.
        override_model: Optional model override for routing.
        contextual_pairs: Optional context-safe cache keyed by '{Name}::{original_text}' for story lines.
        failed_entries: Optional list collecting structured failure records for report export.
        file_name: Optional source file name recorded in failure reports.
        entry_index: Optional source entry index recorded in failure reports for targeted retry.

    Returns:
        dict: The processed entry with translated text.
    """
    if "Name" not in entry or "Text" not in entry:
        logger.warning(f"Entry missing required fields: {entry}")
        return entry

    name = entry["Name"]
    original_text = (entry["Text"] or "").strip()

    # Skip empty text
    if not original_text:
        logger.debug(f"Skipping empty text for entry: {name}")
        if run_stats is not None:
            run_stats["empty"] = run_stats.get("empty", 0) + 1
        return entry

    # Skip special characters
    if original_text in SPECIAL_CHARS:
        logger.debug(f"Skipping special character: {original_text}")
        if run_stats is not None:
            run_stats["special_chars"] = run_stats.get("special_chars", 0) + 1
        return {"Name": name, "Text": original_text}

    # 1. Check for exact match in glossary
    if glossary_text:
        existing_translation = glossary_text.get(original_text)
        if existing_translation:
            logger.info(
                f"Reusing glossary for original text: '{original_text}' -> '{existing_translation}'"
            )
            if run_stats is not None:
                run_stats["from_glossary"] = run_stats.get("from_glossary", 0) + 1
            return {"Name": name, "Text": existing_translation}

    has_story_context = isinstance(prompt_data, dict) and bool(
        prompt_data.get("story_context_header")
    )
    context_cache_key = f"{name}::{original_text}"

    # 2. Check in-run cache (context-keyed for story-contextual entries to prevent cross-speaker collisions)
    if has_story_context:
        if contextual_pairs is not None and context_cache_key in contextual_pairs:
            cached_pair = contextual_pairs[context_cache_key]
            logger.info(
                f"Reusing context-matched translation for '{name}': '{original_text}' -> '{cached_pair}'"
            )
            if run_stats is not None:
                run_stats["from_pairs"] = run_stats.get("from_pairs", 0) + 1
            return {"Name": name, "Text": cached_pair}
    elif translate_pairs is not None and original_text in translate_pairs:
        cached_pair = translate_pairs[original_text]
        logger.info(
            f"Reusing existing translation for original text: '{original_text}' -> '{cached_pair}'"
        )
        if run_stats is not None:
            run_stats["from_pairs"] = run_stats.get("from_pairs", 0) + 1
        return {"Name": name, "Text": cached_pair}

    # 3. Check old translation cache
    if translation_cache:
        cached_translation = translation_cache.get(original_text)
        if cached_translation:
            logger.info(
                f"Reusing old translation for original text: '{original_text}' -> '{cached_translation}'"
            )
            if run_stats is not None:
                run_stats["from_cache"] = run_stats.get("from_cache", 0) + 1
            return {"Name": name, "Text": cached_translation}

    # 4. Translate via TranslationEngine
    line_start = time.time()
    resolved_task = task_name or resolve_entry_task_name(engine, mode, entry, prompt_data)
    if task_name is None:
        logger.debug(
            f"Routing entry '{name}' ({classify_entry_category(entry, prompt_data)}) "
            f"to task '{resolved_task}' in mode '{mode}'."
        )

    engine_prompt_data: dict[str, Any] | str | None
    if isinstance(prompt_data, dict):
        engine_prompt_data = dict(prompt_data)
        marker_original = engine_prompt_data.get("original_text")
        if not isinstance(marker_original, str) or not marker_original:
            marker_original = preprocess_text(original_text)
        engine_prompt_data["original_text"] = marker_original
        if "glossary_matches" not in engine_prompt_data:
            engine_prompt_data["glossary_matches"] = []
    elif prompt_data is None:
        engine_prompt_data = {
            "original_text": preprocess_text(original_text),
            "glossary_matches": [],
        }
    else:
        engine_prompt_data = prompt_data

    result = await engine.translate_text(
        text=original_text,
        task_name=resolved_task,
        name=name,
        prompt_data=engine_prompt_data,
        override_provider=override_provider,
        override_tier=override_tier,
        override_model=override_model,
    )

    line_end = time.time()
    raw_translation = prompt_data.get("raw_translation") if isinstance(prompt_data, dict) else None
    validation_warnings = list(getattr(result, "validation_warnings", []) or [])
    validation_retries = int(getattr(result, "validation_retries", 0) or 0)
    validation_outcome = str(getattr(result, "validation_outcome", "not_run") or "not_run")

    if run_stats is not None:
        if validation_retries:
            run_stats["validation_retries"] = (
                run_stats.get("validation_retries", 0) + validation_retries
            )
        if not result.succeeded and validation_outcome == "hard_failed":
            run_stats["validation_failures"] = run_stats.get("validation_failures", 0) + 1

    if not result.succeeded:
        if run_stats is not None:
            run_stats["failed"] = run_stats.get("failed", 0) + 1
        logger.warning(
            f"Translation failed for '{name}' (not cached): {result.error or 'unknown error'}"
        )
        for warning in validation_warnings:
            logger.warning(f"Validation warning for failed entry '{name}': {warning}")
        if failed_entries is not None:
            failure_record: dict[str, Any] = {
                "File": file_name or "",
                "Name": name,
                "Original": original_text,
                "Mode": mode,
                "Task": resolved_task,
                "Route": getattr(result, "route_used", None)
                or getattr(result, "last_route", None)
                or "",
                "Error": result.error or "unknown error",
                "ValidationOutcome": validation_outcome,
                "ValidationRetries": validation_retries,
                "ValidationWarnings": validation_warnings,
            }
            if entry_index is not None:
                failure_record["Index"] = entry_index
            failed_entries.append(failure_record)
        return {"Name": name, "Text": result.text}

    if validation_warnings or validation_outcome == "soft_accepted":
        if run_stats is not None:
            run_stats["validation_warnings"] = run_stats.get("validation_warnings", 0) + 1
        for warning in validation_warnings:
            logger.warning(f"Accepted translation with validation warning for '{name}': {warning}")

    if has_story_context:
        if contextual_pairs is not None and context_cache_key not in contextual_pairs:
            contextual_pairs[context_cache_key] = result.text
    elif translate_pairs is not None and original_text not in translate_pairs:
        translate_pairs[original_text] = result.text

    logger.translation_detail(
        name=name,
        original=original_text,
        translated=result.text,
        duration=line_end - line_start,
        raw_translation=raw_translation,
        mode=mode,
    )
    return {"Name": name, "Text": result.text}


async def process_json_file(
    file_path: str | Path,
    file_content: str,
    translated_file_content: str | None,
    all_data_dict: list[dict[str, Any]],
    translation_pairs: dict[str, str],
    engine: TranslationEngine,
    mode: str = "translate",
    translated_dir: str | Path | None = None,
    json_output_dir: str | Path | None = None,
    glossary_text: dict[str, str] | None = None,
    translation_cache: dict[str, str] | None = None,
    run_stats: dict[str, int] | None = None,
    max_concurrent: int = 5,
    override_provider: str | None = None,
    override_tier: str | None = None,
    override_model: str | None = None,
    flowchart: Any | None = None,
    relationship_matrix: Any | None = None,
    dialogue_window: int = 4,
    failed_entries: list[dict[str, Any]] | None = None,
    checkpoint: CheckpointManager | None = None,
) -> None:
    """Process a JSON file for translation or improvement."""
    if mode == "improve" and not translated_dir:
        raise ValueError("translated_dir is required when using improve mode")

    file_path = Path(file_path)
    file_name = file_path.name
    output_dir = Path(json_output_dir) if json_output_dir else Path("translated_output") / "json"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / file_name

    try:
        file_start = time.time()

        data = json.loads(file_content)
        entries_list, is_array_format = parse_json_entries(data)

        if checkpoint is not None:
            checkpoint.ensure_file(file_name)
            checkpoint.seed_shared_cache(translation_pairs)
            completed_records = [
                checkpoint.get_completed_entry(
                    file_name,
                    idx,
                    _entry_name(entry),
                    _entry_text(entry),
                )
                for idx, entry in enumerate(entries_list)
            ]
            if all(record is not None for record in completed_records):
                final_translations = [
                    {"Name": _entry_name(entry), "Text": str(record.get("Translated", ""))}
                    for entry, record in zip(entries_list, completed_records, strict=True)
                    if isinstance(record, dict)
                ]
                if is_array_format:
                    data["entries"]["Array"] = final_translations
                else:
                    data["entries"] = final_translations
                await async_atomic_write_json(output_path, data, indent=2)
                await _process_and_store_results(
                    file_name=file_name,
                    translations=final_translations,
                    original_entries=entries_list,
                    all_data_dict=all_data_dict,
                    mode=mode,
                    translated_file_content=translated_file_content,
                )
                if run_stats is not None:
                    run_stats["resumed"] = run_stats.get("resumed", 0) + len(final_translations)
                await checkpoint.mark_file_completed(file_name)
                file_end = time.time()
                logger.info(
                    f"Resumed completed file {file_name} - {len(final_translations)} entries "
                    f"from checkpoint in {file_end - file_start:.2f}s (no LLM calls)"
                )
                return

        prompt_data_list, _ = await prepare_prompt_data(
            original_file_path=file_path,
            original_data=data,
            translated_file_content=translated_file_content if mode == "improve" else None,
            original_to_translated=glossary_text,
            flowchart=flowchart,
            relationship_matrix=relationship_matrix,
            dialogue_window=dialogue_window,
        )

        concurrency = max(max_concurrent, 1)
        logger.concurrent_info(len(entries_list), concurrency)

        tasks = _create_translation_tasks(entries_list, prompt_data_list)
        semaphore = asyncio.Semaphore(concurrency)
        contextual_pairs: dict[str, str] = (
            checkpoint.contextual_cache_for_file(file_name) if checkpoint is not None else {}
        )
        failure_sink = failed_entries if failed_entries is not None else []
        pbar = async_tqdm(
            total=len(tasks),
            desc=f"Entries in {file_name}",
            leave=False,
            mininterval=0.1,
        )

        orig_by_key: dict[str, str] = {}
        speaker_by_key: dict[str, str] = {}
        translated_by_key: dict[str, str] = {}

        script_groups: dict[str, list[tuple[int, dict[str, Any], dict[str, Any]]]] = {}
        unmapped_items: list[tuple[int, dict[str, Any], dict[str, Any]]] = []

        for idx, (entry, prompt) in enumerate(tasks):
            entry_name = str(entry.get("Name") or entry.get("key") or "")
            orig_text = str(prompt.get("original_text") or "")
            if entry_name and orig_text:
                _store_by_key(orig_by_key, entry_name, orig_text)
            speaker_label = prompt.get("speaker_label")
            if entry_name and speaker_label:
                _store_by_key(speaker_by_key, entry_name, str(speaker_label))

            script_id = prompt.get("script_id")
            if flowchart is not None and (script_id or prompt.get("story_context_header")):
                group_id = str(script_id or "__story__")
                script_groups.setdefault(group_id, []).append((idx, entry, prompt))
            else:
                unmapped_items.append((idx, entry, prompt))

        translations: list[dict[str, Any] | None] = [None] * len(tasks)

        batch_cfg = _get_batching_config(engine)
        single_unmapped_items: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
        batch_chunks: list[tuple[str, list[tuple[int, dict[str, Any], dict[str, Any]]]]] = []
        if batch_cfg is not None:
            eligible_by_task: dict[str, list[tuple[int, dict[str, Any], dict[str, Any]]]] = {}
            for item in unmapped_items:
                idx, entry, prompt = item
                if not is_batch_eligible_entry(
                    entry,
                    prompt,
                    mode=mode,
                    batching_config=batch_cfg,
                    glossary_text=glossary_text,
                    translation_pairs=translation_pairs,
                    translation_cache=translation_cache,
                    checkpoint=checkpoint,
                    file_name=file_name,
                    entry_index=idx,
                ):
                    single_unmapped_items.append(item)
                    continue
                task_name = resolve_entry_task_name(engine, mode, entry, prompt)
                eligible_by_task.setdefault(task_name, []).append(item)
            max_batch_size = max(int(getattr(batch_cfg, "batch_size", 2) or 2), 2)
            for task_name, items in eligible_by_task.items():
                for start in range(0, len(items), max_batch_size):
                    chunk = items[start : start + max_batch_size]
                    if len(chunk) < 2:
                        single_unmapped_items.extend(chunk)
                    else:
                        batch_chunks.append((task_name, chunk))
        else:
            single_unmapped_items = list(unmapped_items)

        async def run_single_entry(
            idx: int, entry: dict[str, Any], prompt: dict[str, Any]
        ) -> dict[str, Any]:
            entry_name = _entry_name(entry)
            original_text = _entry_text(entry)
            has_identity = "Name" in entry and "Text" in entry
            if checkpoint is not None and has_identity:
                completed = checkpoint.get_completed_entry(
                    file_name, idx, entry_name, original_text
                )
                if completed is not None:
                    pbar.update(1)
                    if run_stats is not None:
                        run_stats["resumed"] = run_stats.get("resumed", 0) + 1
                    result = {"Name": entry_name, "Text": str(completed["Translated"])}
                    translations[idx] = result
                    logger.info(
                        f"Resumed completed entry '{entry_name}' in {file_name} "
                        "from checkpoint (no LLM call)."
                    )
                    return result
            async with semaphore:
                contextual = isinstance(prompt, dict) and bool(prompt.get("story_context_header"))
                context_key = f"{entry_name}::{original_text}"
                had_shared = original_text in translation_pairs
                had_contextual = context_key in contextual_pairs
                result = await process_entry(
                    entry=entry,
                    translate_pairs=translation_pairs,
                    engine=engine,
                    mode=mode,
                    prompt_data=prompt,
                    glossary_text=glossary_text,
                    translation_cache=translation_cache,
                    run_stats=run_stats,
                    override_provider=override_provider,
                    override_tier=override_tier,
                    override_model=override_model,
                    contextual_pairs=contextual_pairs,
                    failed_entries=failure_sink,
                    file_name=file_name,
                    entry_index=idx,
                )
                pbar.update(1)
                translations[idx] = result
                failed = _entry_has_failure_record(failure_sink, file_name, idx)
                if checkpoint is not None and has_identity and not failed:
                    translated_text = str(result.get("Text") or "")
                    newly_cached = (
                        contextual and not had_contextual and context_key in contextual_pairs
                    ) or (not contextual and not had_shared and original_text in translation_pairs)
                    await checkpoint.record_entry_completion(
                        file_name=file_name,
                        index=idx,
                        name=entry_name,
                        original=original_text,
                        translated=translated_text,
                        contextual=contextual,
                        cache_translation=newly_cached,
                    )
                return result

        async def run_batch_chunk(
            task_name: str,
            chunk: list[tuple[int, dict[str, Any], dict[str, Any]]],
        ) -> None:
            batch_items = [_make_batch_item(idx, entry, prompt) for idx, entry, prompt in chunk]
            entry_indices = [idx for idx, _, _ in chunk]
            item_results, batch_duration, batch_error = await _run_validated_batch(
                engine,
                batch_items,
                entry_indices,
                task_name,
                mode=mode,
                override_provider=override_provider,
                override_tier=override_tier,
                override_model=override_model,
                semaphore=semaphore,
            )

            if item_results is None:
                logger.warning(
                    f"Batch translation failed for {file_name} ({batch_error}); "
                    f"falling back to {len(chunk)} individual entry calls."
                )
                await asyncio.gather(
                    *(run_single_entry(idx, entry, prompt) for idx, entry, prompt in chunk)
                )
                return

            for idx, entry, prompt in chunk:
                item_result = item_results[idx]
                entry_name = _entry_name(entry)
                original_text = _entry_text(entry)
                translated_text = str(item_result.text or "")
                _record_batch_validation_warnings(run_stats, entry_name, item_result)

                newly_cached = False
                if translation_pairs is not None and original_text not in translation_pairs:
                    translation_pairs[original_text] = translated_text
                    newly_cached = True
                result = {"Name": entry_name, "Text": translated_text}
                translations[idx] = result
                pbar.update(1)
                logger.translation_detail(
                    name=entry_name,
                    original=original_text,
                    translated=translated_text,
                    duration=batch_duration,
                    raw_translation=prompt.get("raw_translation")
                    if isinstance(prompt, dict)
                    else None,
                    mode=mode,
                )
                has_identity = "Name" in entry and "Text" in entry
                if checkpoint is not None and has_identity:
                    await checkpoint.record_entry_completion(
                        file_name=file_name,
                        index=idx,
                        name=entry_name,
                        original=original_text,
                        translated=translated_text,
                        contextual=False,
                        cache_translation=newly_cached,
                    )

        async def run_script_group(
            script_id: str, items: list[tuple[int, dict[str, Any], dict[str, Any]]]
        ) -> None:
            ordered = _order_script_items(items, script_id=script_id, flowchart=flowchart)
            for idx, entry, prompt in ordered:
                _inject_dialogue_window(
                    prompt_data=prompt,
                    orig_by_key=orig_by_key,
                    translated_by_key=translated_by_key,
                    speaker_by_key=speaker_by_key,
                )
                result = await run_single_entry(idx, entry, prompt)
                entry_name = str(result.get("Name") or _entry_name(entry))
                result_text = str(result.get("Text") or "").strip()
                if (
                    entry_name
                    and result_text
                    and not _entry_has_failure_record(failure_sink, file_name, idx)
                ):
                    _store_by_key(translated_by_key, entry_name, result_text)

        try:
            coros: list[Coroutine[Any, Any, Any]] = [
                run_script_group(script_id, items) for script_id, items in script_groups.items()
            ]
            coros.extend(
                run_single_entry(idx, entry, prompt) for idx, entry, prompt in single_unmapped_items
            )
            coros.extend(run_batch_chunk(task_name, chunk) for task_name, chunk in batch_chunks)
            if coros:
                await asyncio.gather(*coros)
        finally:
            pbar.close()

        final_translations = [
            item if item is not None else entries_list[idx] for idx, item in enumerate(translations)
        ]

        if is_array_format:
            data["entries"]["Array"] = final_translations
        else:
            data["entries"] = final_translations

        await async_atomic_write_json(output_path, data, indent=2)

        await _process_and_store_results(
            file_name=file_name,
            translations=final_translations,
            original_entries=entries_list,
            all_data_dict=all_data_dict,
            mode=mode,
            translated_file_content=translated_file_content,
        )

        if checkpoint is not None:
            file_failed = any(
                isinstance(record, dict) and record.get("File") == file_name
                for record in failure_sink
            )
            await checkpoint.mark_file_completed(file_name, all_succeeded=not file_failed)

        file_end = time.time()
        logger.info(
            f"Completed {file_name} - {len(final_translations)} translations in {file_end - file_start:.2f}s"
        )
    except Exception as e:
        if checkpoint is not None:
            checkpoint.record_error()
        logger.error(f"Error processing {file_name}: {str(e)}")


def _create_translation_tasks(
    entries_list: list[dict[str, Any]],
    prompt_data_list: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    if len(prompt_data_list) != len(entries_list):
        logger.warning(
            f"Number of prompts ({len(prompt_data_list)}) doesn't match number of entries ({len(entries_list)})"
        )
        logger.debug(f"Entries list: {entries_list}")
        logger.debug(f"Prompt data list: {prompt_data_list}")

    tasks: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for idx, entry in enumerate(entries_list):
        prompt = (
            prompt_data_list[idx]
            if idx < len(prompt_data_list)
            else {
                "idx": idx,
                "name": entry.get("key", "") or entry.get("Name", ""),
                "original_text": entry.get("value", "") or (entry.get("Text") or "").strip(),
                "glossary_matches": [],
                "raw_translation": None,
                "prompt": None,
            }
        )
        tasks.append((entry, prompt))
    return tasks


async def _process_and_store_results(
    file_name: str,
    translations: list[dict[str, Any]],
    original_entries: list[dict[str, Any]],
    all_data_dict: list[dict[str, Any]],
    mode: str,
    translated_file_content: str | None,
) -> None:
    raw_by_name: dict[str, str] = {}
    if mode == "improve" and translated_file_content:
        try:
            raw_translation_data = json.loads(translated_file_content)
        except json.JSONDecodeError:
            logger.error(f"Could not parse raw translated file content for {file_name}")
        else:
            if isinstance(raw_translation_data, dict):
                raw_entries, _ = parse_json_entries(raw_translation_data)
                for trans_entry in raw_entries:
                    trans_name = trans_entry.get("Name") or trans_entry.get("key")
                    if trans_name and trans_name not in raw_by_name:
                        raw_text = trans_entry.get("Text") or trans_entry.get("value") or ""
                        raw_by_name[trans_name] = raw_text.strip()

    for entry, original_entry in zip(translations, original_entries, strict=False):
        name = entry.get("Name")
        original_text = (original_entry.get("Text") or "").strip()
        final_text = (entry.get("Text") or "").strip()

        if name and original_text and final_text:
            entry_details = {
                "Name": name,
                "Original": original_text,
                "Raw": raw_by_name.get(name) if mode == "improve" else None,
                "Translated": final_text,
            }
            all_data_dict.append(entry_details)


FAILED_ENTRIES_FILENAME = "failed_entries.json"


def _entry_name(entry: Any) -> str:
    if not isinstance(entry, dict):
        return ""
    return str(entry.get("Name") or entry.get("key") or "")


def _entry_text(entry: Any) -> str:
    if not isinstance(entry, dict):
        return ""
    return str(entry.get("Text") or entry.get("value") or "").strip()


def load_failed_entries_report(path: str | Path) -> list[dict[str, Any]]:
    """Load and validate a failed-entries report for targeted retry."""
    report_path = Path(path)
    raw_text = report_path.read_text(encoding="utf-8")
    data = json.loads(raw_text)

    if isinstance(data, dict):
        entries = data.get("Entries")
        if entries is None:
            entries = data.get("entries")
        if entries is None:
            entries = data.get("FailedEntries")
    elif isinstance(data, list):
        entries = data
    else:
        entries = None

    if not isinstance(entries, list):
        raise ValueError(
            "Failed entries report must be a JSON list or an object containing an 'Entries' list."
        )

    records: list[dict[str, Any]] = []
    for idx, raw_record in enumerate(entries):
        if not isinstance(raw_record, dict):
            raise ValueError(f"Failed entry at position {idx} must be a JSON object.")
        file_name = raw_record.get("File")
        name = raw_record.get("Name")
        original = raw_record.get("Original")
        if not file_name or name in (None, "") or original is None:
            raise ValueError(
                f"Failed entry at position {idx} must include File, Name, and Original."
            )
        record = dict(raw_record)
        record["File"] = str(file_name)
        record["Name"] = str(name)
        record["Original"] = str(original)
        index = record.get("Index")
        if index is not None and not isinstance(index, int):
            record.pop("Index", None)
        records.append(record)
    return records


async def write_failed_entries_report(
    path: str | Path,
    failed_entries: list[dict[str, Any]],
    mode: str,
) -> bool:
    """Atomically write the failed-entries report, or remove it when no failures remain."""
    report_path = Path(path)
    if not failed_entries:
        try:
            report_path.unlink()
        except FileNotFoundError:
            pass
        return False

    report = {
        "Mode": mode,
        "FailedCount": len(failed_entries),
        "Entries": [dict(entry) for entry in failed_entries],
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    await async_atomic_write_json(report_path, report, indent=2)
    return True


def _record_still_failed(record: dict[str, Any], error: str) -> dict[str, Any]:
    updated = dict(record)
    updated["Route"] = ""
    updated["Error"] = error
    updated["ValidationOutcome"] = "not_run"
    updated["ValidationRetries"] = 0
    updated["ValidationWarnings"] = []
    return updated


def _match_failed_record(
    record: dict[str, Any],
    entries: list[dict[str, Any]],
    claimed_indices: set[int],
) -> int | None:
    name = str(record.get("Name") or "")
    original = str(record.get("Original") or "").strip()
    index = record.get("Index")
    if isinstance(index, int) and 0 <= index < len(entries):
        candidate = entries[index]
        if _entry_name(candidate) == name and _entry_text(candidate) == original:
            return index

    candidates = [
        idx
        for idx, entry in enumerate(entries)
        if _entry_name(entry) == name and _entry_text(entry) == original
    ]
    if not candidates:
        return None
    for idx in candidates:
        if idx not in claimed_indices:
            return idx
    return candidates[0]


def _raw_by_name_from_content(translated_file_content: str | None) -> dict[str, str]:
    raw_by_name: dict[str, str] = {}
    if not translated_file_content:
        return raw_by_name
    try:
        raw_translation_data = json.loads(translated_file_content)
    except json.JSONDecodeError:
        return raw_by_name
    if not isinstance(raw_translation_data, dict):
        return raw_by_name
    raw_entries, _ = parse_json_entries(raw_translation_data)
    for trans_entry in raw_entries:
        trans_name = trans_entry.get("Name") or trans_entry.get("key")
        if trans_name and trans_name not in raw_by_name:
            raw_text = trans_entry.get("Text") or trans_entry.get("value") or ""
            raw_by_name[str(trans_name)] = str(raw_text).strip()
    return raw_by_name


def _upsert_translation_detail(
    all_data_dict: list[dict[str, Any]],
    name: str,
    original: str,
    translated: str,
    raw: str | None,
    touched_indices: set[int],
) -> None:
    if not name or not original or not translated:
        return
    for idx, item in enumerate(all_data_dict):
        if idx in touched_indices or not isinstance(item, dict):
            continue
        if item.get("Name") == name and str(item.get("Original") or "").strip() == original:
            item["Translated"] = translated
            item["Raw"] = raw
            touched_indices.add(idx)
            return
    all_data_dict.append(
        {
            "Name": name,
            "Original": original,
            "Raw": raw,
            "Translated": translated,
        }
    )
    touched_indices.add(len(all_data_dict) - 1)


async def _retry_file_entries(
    file_name: str,
    file_records: list[dict[str, Any]],
    *,
    input_root: Path,
    output_root: Path,
    engine: TranslationEngine,
    mode: str,
    raw_dir: str | Path | None,
    glossary_text: dict[str, str] | None,
    translation_cache: dict[str, str] | None,
    details: list[dict[str, Any]],
    details_touched: set[int],
    shared_translate_pairs: dict[str, str],
    run_stats: dict[str, int] | None,
    semaphore: asyncio.Semaphore,
    override_provider: str | None,
    override_tier: str | None,
    override_model: str | None,
    flowchart: Any | None,
    relationship_matrix: Any | None,
    dialogue_window: int,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    file_still_failed: list[dict[str, Any]] = []
    file_recovered_pairs: list[tuple[str, str]] = []
    input_path = input_root / file_name
    if not input_path.is_file():
        error = f"Source file not found: {input_path}"
        logger.error(error)
        file_still_failed.extend(_record_still_failed(rec, error) for rec in file_records)
        return file_still_failed, file_recovered_pairs

    try:
        input_data = json.loads(input_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        error = f"Could not read source file '{file_name}': {exc}"
        logger.error(error)
        file_still_failed.extend(_record_still_failed(rec, error) for rec in file_records)
        return file_still_failed, file_recovered_pairs

    if not isinstance(input_data, dict):
        error = f"Source file '{file_name}' does not contain a JSON object."
        logger.error(error)
        file_still_failed.extend(_record_still_failed(rec, error) for rec in file_records)
        return file_still_failed, file_recovered_pairs

    input_entries, is_array_format = parse_json_entries(input_data)

    raw_content: str | None = None
    if mode == "improve" and raw_dir:
        raw_path = Path(raw_dir) / file_name
        if raw_path.is_file():
            try:
                raw_content = raw_path.read_text(encoding="utf-8")
            except OSError as exc:
                logger.warning(f"Could not read raw translated file '{raw_path}': {exc}")
        else:
            logger.warning(
                f"No raw translated file found for {file_name} in improve mode. "
                "Retrying with original prompt context only."
            )

    output_path = output_root / file_name
    if output_path.is_file():
        try:
            output_data = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            error = f"Existing output file '{file_name}' could not be read safely: {exc}"
            logger.error(error)
            file_still_failed.extend(_record_still_failed(rec, error) for rec in file_records)
            return file_still_failed, file_recovered_pairs
        output_entries, output_is_array = parse_json_entries(output_data)
        if isinstance(output_data, dict) and (
            output_is_array != is_array_format or len(output_entries) != len(input_entries)
        ):
            error = (
                f"Existing output file '{file_name}' does not match the input entry "
                "layout; preserving it unchanged."
            )
            logger.error(error)
            file_still_failed.extend(_record_still_failed(rec, error) for rec in file_records)
            return file_still_failed, file_recovered_pairs
    else:
        output_data = copy.deepcopy(input_data)
        output_entries, output_is_array = parse_json_entries(output_data)

    try:
        prompt_data_list, _ = await prepare_prompt_data(
            original_file_path=input_path,
            original_data=input_data,
            translated_file_content=raw_content,
            original_to_translated=glossary_text,
            flowchart=flowchart,
            relationship_matrix=relationship_matrix,
            dialogue_window=dialogue_window,
        )
    except Exception as exc:
        error = f"Failed to prepare prompts for '{file_name}': {exc}"
        logger.error(error)
        file_still_failed.extend(_record_still_failed(rec, error) for rec in file_records)
        return file_still_failed, file_recovered_pairs

    matched_records: dict[int, list[dict[str, Any]]] = {}
    claimed_indices: set[int] = set()
    for record in file_records:
        matched_idx = _match_failed_record(record, input_entries, claimed_indices)
        if matched_idx is None:
            file_still_failed.append(
                _record_still_failed(
                    record,
                    f"Original entry not found in source file '{file_name}': "
                    f"Name='{record.get('Name')}', Original='{record.get('Original')}'",
                )
            )
            continue
        matched_records.setdefault(matched_idx, []).append(record)
        claimed_indices.add(matched_idx)

    if not matched_records:
        return file_still_failed, file_recovered_pairs

    tasks = _create_translation_tasks(input_entries, prompt_data_list)
    orig_by_key: dict[str, str] = {}
    speaker_by_key: dict[str, str] = {}
    translated_by_key: dict[str, str] = {}
    for idx, (entry, prompt) in enumerate(tasks):
        name = _entry_name(entry)
        orig_text = str(prompt.get("original_text") or "")
        if name and orig_text:
            _store_by_key(orig_by_key, name, orig_text)
        speaker_label = prompt.get("speaker_label")
        if name and speaker_label:
            _store_by_key(speaker_by_key, name, str(speaker_label))
        if idx not in matched_records and idx < len(output_entries):
            output_text = _entry_text(output_entries[idx])
            if name and output_text:
                _store_by_key(translated_by_key, name, output_text)

    script_groups: dict[str, list[tuple[int, dict[str, Any], dict[str, Any]]]] = {}
    unmapped_items: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    for idx in sorted(matched_records):
        if idx >= len(tasks):
            error = f"Source entry index {idx} could not be prepared for retry."
            for record in matched_records[idx]:
                file_still_failed.append(_record_still_failed(record, error))
            continue
        entry, prompt = tasks[idx]
        script_id = prompt.get("script_id")
        if flowchart is not None and (script_id or prompt.get("story_context_header")):
            group_id = str(script_id or "__story__")
            script_groups.setdefault(group_id, []).append((idx, entry, prompt))
        else:
            unmapped_items.append((idx, entry, prompt))

    batch_cfg = _get_batching_config(engine)
    single_unmapped_items: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    batch_chunks: list[tuple[str, list[tuple[int, dict[str, Any], dict[str, Any]]]]] = []
    if batch_cfg is not None:
        eligible_by_task: dict[str, list[tuple[int, dict[str, Any], dict[str, Any]]]] = {}
        for item in unmapped_items:
            idx, entry, prompt = item
            if not is_batch_eligible_entry(
                entry,
                prompt,
                mode=mode,
                batching_config=batch_cfg,
                glossary_text=glossary_text,
                translation_pairs=shared_translate_pairs,
                translation_cache=translation_cache,
            ):
                single_unmapped_items.append(item)
                continue
            task_name = resolve_entry_task_name(engine, mode, entry, prompt)
            eligible_by_task.setdefault(task_name, []).append(item)
        max_batch_size = max(int(getattr(batch_cfg, "batch_size", 2) or 2), 2)
        for task_name, items in eligible_by_task.items():
            for start in range(0, len(items), max_batch_size):
                chunk = items[start : start + max_batch_size]
                if len(chunk) < 2:
                    single_unmapped_items.extend(chunk)
                else:
                    batch_chunks.append((task_name, chunk))
    else:
        single_unmapped_items = list(unmapped_items)

    contextual_pairs: dict[str, str] = {}
    retry_failures: list[dict[str, Any]] = []
    raw_by_name = _raw_by_name_from_content(raw_content) if mode == "improve" else {}
    file_changed = False

    def apply_retry_success(
        idx: int,
        entry: dict[str, Any],
        prompt: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        nonlocal file_changed
        entry_name = str(result.get("Name") or _entry_name(entry))
        translated_text = str(result.get("Text") or "").strip()
        original_text = _entry_text(entry)
        existing_output_entry = output_entries[idx] if isinstance(output_entries[idx], dict) else {}
        updated_output_entry = dict(existing_output_entry)
        updated_output_entry["Name"] = entry_name
        updated_output_entry["Text"] = result.get("Text")
        output_entries[idx] = updated_output_entry
        file_changed = True

        raw_text = raw_by_name.get(entry_name) if mode == "improve" else None
        _upsert_translation_detail(
            details,
            entry_name,
            original_text,
            translated_text,
            raw_text,
            details_touched,
        )
        if not prompt.get("story_context_header"):
            file_recovered_pairs.append((original_text, str(result.get("Text") or "")))

    async def run_retry_entry(
        idx: int, entry: dict[str, Any], prompt: dict[str, Any]
    ) -> dict[str, Any]:
        async with semaphore:
            failure_count_before = len(retry_failures)
            result = await process_entry(
                entry=entry,
                translate_pairs=shared_translate_pairs,
                engine=engine,
                mode=mode,
                prompt_data=prompt,
                glossary_text=glossary_text,
                translation_cache=translation_cache,
                run_stats=run_stats,
                override_provider=override_provider,
                override_tier=override_tier,
                override_model=override_model,
                contextual_pairs=contextual_pairs,
                failed_entries=retry_failures,
                file_name=file_name,
                entry_index=idx,
            )
            if len(retry_failures) > failure_count_before:
                return result
            apply_retry_success(idx, entry, prompt, result)
            return result

    async def run_retry_batch_chunk(
        task_name: str,
        chunk: list[tuple[int, dict[str, Any], dict[str, Any]]],
    ) -> None:
        batch_items = [_make_batch_item(idx, entry, prompt) for idx, entry, prompt in chunk]
        entry_indices = [idx for idx, _, _ in chunk]
        item_results, batch_duration, batch_error = await _run_validated_batch(
            engine,
            batch_items,
            entry_indices,
            task_name,
            mode=mode,
            override_provider=override_provider,
            override_tier=override_tier,
            override_model=override_model,
            semaphore=semaphore,
        )
        if item_results is None:
            logger.warning(
                f"Batch retry failed for {file_name} ({batch_error}); "
                f"falling back to {len(chunk)} individual entry calls."
            )
            await asyncio.gather(
                *(run_retry_entry(idx, entry, prompt) for idx, entry, prompt in chunk)
            )
            return

        for idx, entry, prompt in chunk:
            item_result = item_results[idx]
            entry_name = _entry_name(entry)
            original_text = _entry_text(entry)
            translated_text = str(item_result.text or "")
            _record_batch_validation_warnings(run_stats, entry_name, item_result)
            if original_text and original_text not in shared_translate_pairs:
                shared_translate_pairs[original_text] = translated_text
            result = {"Name": entry_name, "Text": translated_text}
            logger.translation_detail(
                name=entry_name,
                original=original_text,
                translated=translated_text,
                duration=batch_duration,
                raw_translation=prompt.get("raw_translation") if isinstance(prompt, dict) else None,
                mode=mode,
            )
            apply_retry_success(idx, entry, prompt, result)

    async def run_script_group(
        script_id: str, items: list[tuple[int, dict[str, Any], dict[str, Any]]]
    ) -> None:
        ordered = _order_script_items(items, script_id=script_id, flowchart=flowchart)
        for idx, entry, prompt in ordered:
            _inject_dialogue_window(
                prompt_data=prompt,
                orig_by_key=orig_by_key,
                translated_by_key=translated_by_key,
                speaker_by_key=speaker_by_key,
            )
            failure_count_before = len(retry_failures)
            result = await run_retry_entry(idx, entry, prompt)
            if len(retry_failures) == failure_count_before:
                entry_name = str(result.get("Name") or _entry_name(entry))
                result_text = str(result.get("Text") or "").strip()
                if entry_name and result_text:
                    _store_by_key(translated_by_key, entry_name, result_text)

    coros: list[Coroutine[Any, Any, Any]] = [
        run_script_group(script_id, items) for script_id, items in script_groups.items()
    ]
    coros.extend(
        run_retry_entry(idx, entry, prompt) for idx, entry, prompt in single_unmapped_items
    )
    coros.extend(run_retry_batch_chunk(task_name, chunk) for task_name, chunk in batch_chunks)
    if coros:
        await asyncio.gather(*coros)

    if file_changed:
        await async_atomic_write_json(output_path, output_data, indent=2)
    file_still_failed.extend(retry_failures)
    return file_still_failed, file_recovered_pairs


async def retry_failed_entries(
    failed_records: list[dict[str, Any]],
    input_dir: str | Path,
    json_output_dir: str | Path,
    engine: TranslationEngine,
    *,
    mode: str = "translate",
    raw_dir: str | Path | None = None,
    glossary_text: dict[str, str] | None = None,
    translation_cache: dict[str, str] | None = None,
    all_data_dict: list[dict[str, Any]] | None = None,
    run_stats: dict[str, int] | None = None,
    max_concurrent: int = 5,
    override_provider: str | None = None,
    override_tier: str | None = None,
    override_model: str | None = None,
    flowchart: Any | None = None,
    relationship_matrix: Any | None = None,
    dialogue_window: int = 4,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Reprocess only reported failed entries, preserving successful outputs.

    Per-file JSONs are atomically updated only when at least one entry recovers.
    Existing details are updated in ``all_data_dict`` for recovered entries, and
    non-contextual recovered pairs are returned for atomic ``translation_pairs.txt``
    updates without rewriting successful lines.

    Returns:
        ``(still_failed_records, recovered_pairs)`` where ``recovered_pairs`` maps
        raw original text to raw translated text for non-contextual recovered entries.
    """
    input_root = Path(input_dir)
    output_root = Path(json_output_dir)
    output_root.mkdir(parents=True, exist_ok=True)

    still_failed: list[dict[str, Any]] = []
    recovered_pairs: list[tuple[str, str]] = []
    details = all_data_dict if all_data_dict is not None else []
    details_touched: set[int] = set()
    shared_translate_pairs: dict[str, str] = {}

    records_by_file: dict[str, list[dict[str, Any]]] = {}
    file_order: list[str] = []
    for record in failed_records:
        file_name = str(record.get("File") or "")
        if not file_name:
            still_failed.append(
                _record_still_failed(record, "Cannot retry failed entry without source File.")
            )
            continue
        if file_name not in records_by_file:
            records_by_file[file_name] = []
            file_order.append(file_name)
        records_by_file[file_name].append(record)

    concurrency = max(max_concurrent, 1)
    semaphore = asyncio.Semaphore(concurrency)

    for file_name in file_order:
        file_failed, file_pairs = await _retry_file_entries(
            file_name,
            records_by_file[file_name],
            input_root=input_root,
            output_root=output_root,
            engine=engine,
            mode=mode,
            raw_dir=raw_dir,
            glossary_text=glossary_text,
            translation_cache=translation_cache,
            details=details,
            details_touched=details_touched,
            shared_translate_pairs=shared_translate_pairs,
            run_stats=run_stats,
            semaphore=semaphore,
            override_provider=override_provider,
            override_tier=override_tier,
            override_model=override_model,
            flowchart=flowchart,
            relationship_matrix=relationship_matrix,
            dialogue_window=dialogue_window,
        )
        still_failed.extend(file_failed)
        recovered_pairs.extend(file_pairs)

    return still_failed, recovered_pairs
