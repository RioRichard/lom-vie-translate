from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING, Any

import litellm

from src.logger import logger
from src.utils import (
    IMPROVE_RULE_PROMPT,
    RULES_PROMPT,
    START_PROMPT,
    STORY_CONTEXT_PROMPT,
    build_corrective_prompt,
    build_translation_prompt,
    postprocess_text,
    preprocess_text,
)
from src.validation import ValidationResult, validate_translation

if TYPE_CHECKING:
    from src.config import AppConfig, ResolvedRoute

litellm.suppress_debug_info = True


@dataclass
class TranslationResult:
    text: str
    succeeded: bool
    route_used: str | None = None
    error: str | None = None
    validation_warnings: list[str] = field(default_factory=list)
    validation_result: ValidationResult | None = None
    validation_retries: int = 0
    validation_outcome: str = "not_run"
    last_route: str | None = None


@dataclass
class BatchTranslationItem:
    """One short non-story entry submitted in a structured batch prompt."""

    item_id: str
    name: str
    original_text: str
    raw_translation: str | None = None
    glossary_matches: list[Any] = field(default_factory=list)


@dataclass
class BatchTranslationResult:
    """Outcome of a batch LLM call with per-item validated translations."""

    succeeded: bool
    items: dict[str, TranslationResult] = field(default_factory=dict)
    error: str | None = None
    route_used: str | None = None
    last_route: str | None = None
    validation_outcome: str = "not_run"


def _normalize_batch_glossary_pairs(glossary_matches: Any) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    if not isinstance(glossary_matches, (list, tuple)):
        return pairs
    for item in glossary_matches:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            orig = str(item[0]).strip()
            trans = str(item[1]).strip()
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
            pairs.append((orig, trans))
    return pairs


def build_batch_translation_prompt(
    items: Sequence[BatchTranslationItem],
    *,
    mode: str = "translate",
) -> str:
    """Build a structured JSON-output prompt for short non-story entries."""
    header = f"{START_PROMPT}\n{STORY_CONTEXT_PROMPT}\n{RULES_PROMPT.rstrip()}"
    if mode == "improve":
        header = f"{header}\n{IMPROVE_RULE_PROMPT}"

    batch_rules = """
Nhiệm vụ dịch theo lô (bắt buộc tuân thủ):
- Quy tắc 6 ở trên được thay thế cho nhiệm vụ theo lô này: chỉ trả về JSON, không trả plain text.
- Dịch từng mục trong danh sách JSON bên dưới sang Tiếng Việt; giữ nguyên mã "id" và thứ tự mục.
- Chỉ trả về MỘT JSON object hợp lệ, không bọc markdown/code fence, không thêm giải thích hay văn bản ngoài JSON, theo đúng cấu trúc:
{"translations": [{"id": "<mã id>", "text": "<bản dịch>"}]}
- Mỗi "id" trong đầu vào phải xuất hiện đúng một lần; không gộp mục, không bỏ sót mục, không thêm id lạ.
- Trường "text" chỉ chứa bản dịch; giữ nguyên 100% ký hiệu game như [|], [||], {{0:N0}}, {0:N0}, {title}, {{title}}, [{0}], [{{0}}] và thẻ rich-text.
- Trường "name" chỉ là khóa định danh/ngữ cảnh ngắn của mục; không thêm nó vào bản dịch và không dùng nó thay cho "id".
- Nếu mục có "raw_translation", chỉ dùng làm tham khảo và ưu tiên sửa lại xưng hô/ngữ nghĩa đúng theo văn bản gốc.
- Nếu mục có "glossary_matches", ưu tiên dùng đúng thuật ngữ đã cho.
""".strip()

    payload_items: list[dict[str, Any]] = []
    for item in items:
        payload: dict[str, Any] = {
            "id": str(item.item_id),
            "name": item.name,
            "text": item.original_text,
        }
        if item.raw_translation:
            payload["raw_translation"] = item.raw_translation
        glossary_pairs = _normalize_batch_glossary_pairs(item.glossary_matches)
        if glossary_pairs:
            payload["glossary_matches"] = [
                {"original": orig, "translated": trans} for orig, trans in glossary_pairs
            ]
        payload_items.append(payload)

    payload_json = json.dumps({"items": payload_items}, ensure_ascii=False, indent=2)
    return "\n\n".join(
        [
            header,
            batch_rules,
            f"Dữ liệu đầu vào (JSON):\n{payload_json}",
            "Trả về JSON kết quả:",
        ]
    )


def _strip_json_code_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def parse_batch_translation_response(
    content: str,
    expected_ids: Sequence[str],
) -> dict[str, str]:
    """Parse and strictly validate a structured batch JSON response.

    Accepts ``{"translations": [{"id": ..., "text": ...}, ...]}`` (with optional
    markdown code fences), ``{"translations": {"id": "text"}}``, or a top-level
    list of ``{"id", "text"}`` objects. Every expected ID must appear exactly
    once with non-empty text and no unexpected IDs.
    """
    expected = [str(item_id) for item_id in expected_ids]
    expected_set = set(expected)
    if len(expected_set) != len(expected):
        raise ValueError("Batch expected ids must be unique.")

    raw_content = content if isinstance(content, str) else ""
    try:
        data = json.loads(_strip_json_code_fence(raw_content))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Batch response is not valid JSON: {exc.msg}") from exc

    raw_translations: Any
    if isinstance(data, dict):
        raw_translations = data.get("translations")
        if raw_translations is None:
            raw_translations = data.get("items")
    elif isinstance(data, list):
        raw_translations = data
    else:
        raw_translations = None

    parsed: dict[str, str] = {}

    def _add_item(raw_id: Any, raw_text: Any) -> None:
        if isinstance(raw_id, bool) or not isinstance(raw_id, (str, int)):
            raise ValueError("Batch item 'id' must be a string or integer.")
        item_id = str(raw_id)
        if not item_id:
            raise ValueError("Batch item 'id' must not be empty.")
        if item_id in parsed:
            raise ValueError(f"Batch response contains duplicate id '{item_id}'.")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValueError(f"Batch item '{item_id}' is missing non-empty text.")
        parsed[item_id] = raw_text

    if isinstance(raw_translations, list):
        for pos, raw_item in enumerate(raw_translations):
            if not isinstance(raw_item, dict):
                raise ValueError(f"Batch item at position {pos} must be a JSON object.")
            _add_item(raw_item.get("id"), raw_item.get("text"))
    elif isinstance(raw_translations, dict):
        for raw_id, raw_text in raw_translations.items():
            if isinstance(raw_text, dict):
                raw_text = raw_text.get("text")
            _add_item(raw_id, raw_text)
    else:
        raise ValueError("Batch response must contain a 'translations' list.")

    missing = [item_id for item_id in expected if item_id not in parsed]
    if missing:
        raise ValueError(f"Batch response is missing ids: {missing}")
    extra = sorted(item_id for item_id in parsed if item_id not in expected_set)
    if extra:
        raise ValueError(f"Batch response contains unexpected ids: {extra}")
    return {item_id: parsed[item_id] for item_id in expected}


class KeyPool:
    """Universal round-robin API key rotator."""

    def __init__(self, keys: Sequence[str | None]) -> None:
        self._keys: list[str | None] = list(keys) if keys else [None]
        self._index = 0
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._keys)

    def next_key(self) -> tuple[int, str | None]:
        with self._lock:
            idx = self._index
            key = self._keys[idx]
            self._index = (self._index + 1) % len(self._keys)
            return idx, key


class _TierLimiter:
    """Per-(provider, tier) concurrency semaphore and minimum-delay rate limiter."""

    def __init__(self, max_concurrent: int, rate_limit_delay: float) -> None:
        self.semaphore = asyncio.Semaphore(max(1, max_concurrent))
        self.rate_limit_delay = max(0.0, rate_limit_delay)
        self._lock = asyncio.Lock()
        self._next_allowed: float = 0.0

    async def acquire_slot(self) -> None:
        if self.rate_limit_delay <= 0.0:
            return
        async with self._lock:
            now = time.monotonic()
            wait_time = self._next_allowed - now
            if wait_time > 0.0:
                await asyncio.sleep(wait_time)
                now = time.monotonic()
            self._next_allowed = now + self.rate_limit_delay


def _extract_response_content(response: Any) -> str | None:
    """Safely extract message content from a LiteLLM completion response."""
    if response is None:
        return None
    choices = getattr(response, "choices", None)
    if choices is None and isinstance(response, dict):
        choices = response.get("choices")
    if not choices:
        return None
    first_choice = choices[0]
    message = getattr(first_choice, "message", None)
    if message is None and isinstance(first_choice, dict):
        message = first_choice.get("message")
    if message is None:
        return None
    content = getattr(message, "content", None)
    if content is None and isinstance(message, dict):
        content = message.get("content")
    if not isinstance(content, str):
        return None
    return content


def _sanitize_error(error: Exception, api_key: str | None) -> str:
    """Ensure raw API key material never appears in logged or returned error strings."""
    message = str(error)
    if api_key and api_key in message:
        message = message.replace(api_key, logger.mask_api_key(api_key))
    return message


def _validation_error_summary(val_result: ValidationResult) -> str:
    """Concise, secret-free error summary for hard validation failures."""
    parts: list[str] = []
    if val_result.missing_tokens:
        parts.append(f"missing_tokens={sorted(set(val_result.missing_tokens))}")
    if val_result.extra_tokens:
        parts.append(f"extra_tokens={sorted(set(val_result.extra_tokens))}")
    if val_result.corrupted_tags:
        parts.append(f"corrupted_tags={sorted(set(val_result.corrupted_tags))}")
    if not parts:
        messages = [issue.message for issue in val_result.hard_issues if issue.message]
        if not messages:
            messages = [issue.message for issue in val_result.issues if issue.message]
        parts.extend(messages[:3])
    return "; ".join(parts) or "hard validation failed"


class TranslationEngine:
    """Multi-provider, multi-tier async translation engine built on LiteLLM."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._key_pools: dict[tuple[str, str], KeyPool] = {}
        self._limiters: dict[tuple[str, str], _TierLimiter] = {}

    def _get_key_pool(self, route: ResolvedRoute) -> KeyPool:
        tier_key = (route.provider_name, route.tier_name)
        pool = self._key_pools.get(tier_key)
        if pool is None:
            pool = KeyPool(route.api_keys)
            self._key_pools[tier_key] = pool
        return pool

    def _get_limiter(self, route: ResolvedRoute) -> _TierLimiter:
        tier_key = (route.provider_name, route.tier_name)
        limiter = self._limiters.get(tier_key)
        if limiter is None:
            limiter = _TierLimiter(
                max_concurrent=route.max_concurrent,
                rate_limit_delay=route.rate_limit_delay,
            )
            self._limiters[tier_key] = limiter
        return limiter

    def _build_completion_kwargs(
        self,
        route: ResolvedRoute,
        api_key: str | None,
        prompt: str,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": route.litellm_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": route.temperature,
            "max_tokens": route.max_tokens,
            "timeout": route.timeout,
            "num_retries": 0,
        }
        if api_key is not None:
            kwargs["api_key"] = api_key
        if route.api_base is not None:
            kwargs["api_base"] = route.api_base
        if route.extra_headers:
            kwargs["extra_headers"] = dict(route.extra_headers)
        if route.extra_params:
            kwargs.update(route.extra_params)
        return kwargs

    async def translate_text(
        self,
        text: str,
        task_name: str = "translate",
        name: str | None = None,
        prompt_data: dict[str, Any] | str | None = None,
        override_provider: str | None = None,
        override_tier: str | None = None,
        override_model: str | None = None,
        validate_output: bool = True,
    ) -> TranslationResult:
        """Translate text using resolved task routes with validation and bounded retries.

        Set ``validate_output=False`` for non-game-text auxiliary calls (such as
        JSON relationship enrichment) that must not be checked with game-text
        token/length validators.
        """
        if isinstance(prompt_data, dict) and prompt_data.get("prompt"):
            prompt = str(prompt_data["prompt"])
        elif isinstance(prompt_data, str) and prompt_data.strip():
            prompt = prompt_data
        else:
            prompt = build_translation_prompt(text)

        logger.debug(f"Using prompt:\n{prompt}")

        validation_cfg = self.config.validation
        validation_enabled = bool(getattr(validation_cfg, "enabled", True))
        glossary_matches: Any = None
        reference_raw_translation: str | None = None

        if isinstance(prompt_data, dict):
            prompt_original = prompt_data.get("original_text")
            validation_original = preprocess_text(
                prompt_original if isinstance(prompt_original, str) and prompt_original else text
            )
            glossary_matches = prompt_data.get("glossary_matches")
            raw_reference = prompt_data.get("raw_translation")
            if isinstance(raw_reference, str) and raw_reference.strip():
                reference_raw_translation = raw_reference
        else:
            validation_original = preprocess_text(text)

        validation_active = validation_enabled and validate_output

        routes, max_global_retries = self.config.resolve_task_routes(
            task_name,
            provider=override_provider,
            tier=override_tier,
            model=override_model,
        )
        if not routes:
            error_msg = f"No routes resolved for task '{task_name}'"
            logger.critical(error_msg)
            return TranslationResult(
                text=text,
                succeeded=False,
                error=error_msg,
                validation_outcome="disabled" if not validation_enabled else "not_run",
            )

        last_error: str | None = None
        last_validation_result: ValidationResult | None = None
        last_validation_warnings: list[str] = []
        last_attempted_route: str | None = None
        soft_retries_remaining = max(0, int(getattr(validation_cfg, "soft_max_retries", 2)))
        validation_retries = 0
        saw_hard_validation_failure = False
        current_prompt = prompt
        target_label = name or text[:30]

        for global_attempt in range(max_global_retries + 1):
            attempted_any_route = False

            for route in routes:
                if route.requires_api_key and not route.api_keys:
                    logger.warning(
                        f"Skipping unconfigured route '{route.route_label}': "
                        f"no API keys found in env var '{route.api_key_env}'."
                    )
                    if last_error is None:
                        last_error = (
                            f"Route '{route.route_label}' requires API keys in "
                            f"'{route.api_key_env}'."
                        )
                    continue

                attempted_any_route = True
                last_attempted_route = route.route_label
                pool = self._get_key_pool(route)
                limiter = self._get_limiter(route)
                attempts = (
                    route.max_retries
                    if route.max_retries is not None
                    else max(len(route.api_keys), 1)
                )

                for attempt in range(attempts):
                    while True:
                        key_idx, api_key = pool.next_key()
                        kwargs = self._build_completion_kwargs(route, api_key, current_prompt)

                        try:
                            async with limiter.semaphore:
                                await limiter.acquire_slot()
                                logger.api_call(key_idx, api_key, route.route_label)
                                logger.translation_start(name, text, route.route_label)
                                call_start = time.monotonic()
                                response = await litellm.acompletion(**kwargs)
                                duration = time.monotonic() - call_start
                        except Exception as exc:
                            sanitized = _sanitize_error(exc, api_key)
                            last_error = f"{route.route_label}: {sanitized}"
                            logger.error(
                                f"Translation error on route {route.route_label} "
                                f"(API key {key_idx}, attempt {attempt + 1}/{attempts}): "
                                f"{sanitized}"
                            )
                            break

                        content = _extract_response_content(response)
                        if not content or not content.strip():
                            last_error = f"Empty response received from route {route.route_label}"
                            logger.error(
                                f"Empty response on route {route.route_label} "
                                f"(API key {key_idx}, attempt {attempt + 1}/{attempts})"
                            )
                            if validation_active:
                                saw_hard_validation_failure = True
                                empty_result = validate_translation(
                                    validation_original,
                                    content or "",
                                    glossary_matches=glossary_matches,
                                    validation_config=validation_cfg,
                                )
                                last_validation_result = empty_result
                                last_validation_warnings = list(empty_result.warning_messages)
                                validation_retries += 1
                                current_prompt = build_corrective_prompt(
                                    original_text=validation_original,
                                    failed_translation="",
                                    val_result=empty_result,
                                    base_prompt=prompt,
                                    glossary_matches=glossary_matches,
                                    raw_translation=reference_raw_translation,
                                )
                            logger.translation_output("", duration, route.route_label)
                            break

                        if not validation_active:
                            translated = postprocess_text(content)
                            logger.translation_output(translated, duration, route.route_label)
                            return TranslationResult(
                                text=translated,
                                succeeded=True,
                                route_used=route.route_label,
                                validation_outcome="disabled"
                                if not validation_enabled
                                else "not_run",
                            )

                        val_result = validate_translation(
                            validation_original,
                            content,
                            glossary_matches=glossary_matches,
                            validation_config=validation_cfg,
                        )
                        last_validation_result = val_result
                        healed = val_result.healed_text
                        translated = postprocess_text(healed)

                        if not val_result.is_hard_valid:
                            saw_hard_validation_failure = True
                            last_validation_warnings = list(val_result.warning_messages)
                            summary = _validation_error_summary(val_result)
                            last_error = f"{route.route_label}: hard validation failed: {summary}"
                            logger.warning(
                                f"[{target_label}] Hard validation failed via "
                                f"[{route.route_label}] (attempt {attempt + 1}/{attempts}): "
                                f"{summary}"
                            )
                            validation_retries += 1
                            current_prompt = build_corrective_prompt(
                                original_text=validation_original,
                                failed_translation=healed,
                                val_result=val_result,
                                base_prompt=prompt,
                                glossary_matches=glossary_matches,
                                raw_translation=reference_raw_translation,
                            )
                            break

                        if val_result.is_clean or val_result.is_soft_valid:
                            logger.translation_output(translated, duration, route.route_label)
                            return TranslationResult(
                                text=translated,
                                succeeded=True,
                                route_used=route.route_label,
                                validation_warnings=list(val_result.warning_messages),
                                validation_result=val_result,
                                validation_retries=validation_retries,
                                validation_outcome="clean",
                            )

                        last_validation_warnings = list(val_result.warning_messages)
                        if soft_retries_remaining > 0:
                            soft_retries_remaining -= 1
                            validation_retries += 1
                            logger.warning(
                                f"[{target_label}] Soft validation warning via "
                                f"[{route.route_label}]: {val_result.warning_messages}. "
                                f"Re-prompting ({soft_retries_remaining} soft retries left)..."
                            )
                            current_prompt = build_corrective_prompt(
                                original_text=validation_original,
                                failed_translation=healed,
                                val_result=val_result,
                                base_prompt=prompt,
                                glossary_matches=glossary_matches,
                                raw_translation=reference_raw_translation,
                            )
                            continue

                        for warning in val_result.warning_messages:
                            logger.warning(
                                f"[{target_label}] Soft validation accepted after retries "
                                f"via [{route.route_label}]: {warning}"
                            )
                        logger.translation_output(translated, duration, route.route_label)
                        return TranslationResult(
                            text=translated,
                            succeeded=True,
                            route_used=route.route_label,
                            validation_warnings=last_validation_warnings,
                            validation_result=val_result,
                            validation_retries=validation_retries,
                            validation_outcome="soft_accepted",
                        )

                    if attempt + 1 < attempts and route.rate_limit_delay > 0:
                        await asyncio.sleep(route.rate_limit_delay)

            if not attempted_any_route:
                break

            if global_attempt < max_global_retries:
                cooldown = routes[0].quota_cooldown
                logger.info(
                    f"All routes exhausted for task '{task_name}'. "
                    f"Initiating global retry {global_attempt + 1}/{max_global_retries} "
                    f"after {cooldown:.1f}s cooldown."
                )
                await asyncio.sleep(cooldown)

        logger.critical(
            f"All routes failed for task '{task_name}' after retries. "
            f"Last error: {last_error}. Returning original text."
        )
        if not validation_enabled:
            outcome = "disabled"
        elif not validation_active:
            outcome = "not_run"
        elif saw_hard_validation_failure:
            outcome = "hard_failed"
        else:
            outcome = "not_run"
        return TranslationResult(
            text=text,
            succeeded=False,
            error=last_error,
            validation_warnings=last_validation_warnings,
            validation_result=last_validation_result,
            validation_retries=validation_retries,
            validation_outcome=outcome,
            last_route=last_attempted_route,
        )

    async def _request_batch_content(
        self,
        prompt: str,
        task_name: str,
        *,
        name: str,
        override_provider: str | None = None,
        override_tier: str | None = None,
        override_model: str | None = None,
    ) -> tuple[str | None, str | None, str | None, str | None]:
        """Call active routes for one batch prompt, returning raw content and metadata."""
        routes, max_global_retries = self.config.resolve_task_routes(
            task_name,
            provider=override_provider,
            tier=override_tier,
            model=override_model,
        )
        if not routes:
            error_msg = f"No routes resolved for task '{task_name}'"
            logger.critical(error_msg)
            return None, None, error_msg, None

        last_error: str | None = None
        last_attempted_route: str | None = None
        for global_attempt in range(max_global_retries + 1):
            attempted_any_route = False
            for route in routes:
                if route.requires_api_key and not route.api_keys:
                    logger.warning(
                        f"Skipping unconfigured route '{route.route_label}': "
                        f"no API keys found in env var '{route.api_key_env}'."
                    )
                    if last_error is None:
                        last_error = (
                            f"Route '{route.route_label}' requires API keys in "
                            f"'{route.api_key_env}'."
                        )
                    continue

                attempted_any_route = True
                last_attempted_route = route.route_label
                pool = self._get_key_pool(route)
                limiter = self._get_limiter(route)
                attempts = (
                    route.max_retries
                    if route.max_retries is not None
                    else max(len(route.api_keys), 1)
                )

                for attempt in range(attempts):
                    key_idx, api_key = pool.next_key()
                    kwargs = self._build_completion_kwargs(route, api_key, prompt)
                    try:
                        async with limiter.semaphore:
                            await limiter.acquire_slot()
                            logger.api_call(key_idx, api_key, route.route_label)
                            logger.translation_start(name, prompt, route.route_label)
                            call_start = time.monotonic()
                            response = await litellm.acompletion(**kwargs)
                            duration = time.monotonic() - call_start
                    except Exception as exc:
                        sanitized = _sanitize_error(exc, api_key)
                        last_error = f"{route.route_label}: {sanitized}"
                        logger.error(
                            f"Batch translation error on route {route.route_label} "
                            f"(API key {key_idx}, attempt {attempt + 1}/{attempts}): "
                            f"{sanitized}"
                        )
                        if attempt + 1 < attempts and route.rate_limit_delay > 0:
                            await asyncio.sleep(route.rate_limit_delay)
                        continue

                    content = _extract_response_content(response)
                    if not content or not content.strip():
                        last_error = f"Empty response received from route {route.route_label}"
                        logger.error(
                            f"Empty batch response on route {route.route_label} "
                            f"(API key {key_idx}, attempt {attempt + 1}/{attempts})"
                        )
                        if attempt + 1 < attempts and route.rate_limit_delay > 0:
                            await asyncio.sleep(route.rate_limit_delay)
                        continue

                    logger.translation_output(content, duration, route.route_label)
                    return content, route.route_label, None, last_attempted_route

            if not attempted_any_route:
                break

            if global_attempt < max_global_retries:
                cooldown = routes[0].quota_cooldown
                logger.info(
                    f"All routes exhausted for task '{task_name}'. "
                    f"Initiating global retry {global_attempt + 1}/{max_global_retries} "
                    f"after {cooldown:.1f}s cooldown."
                )
                await asyncio.sleep(cooldown)

        logger.critical(
            f"All routes failed for batch task '{task_name}' after retries. "
            f"Last error: {last_error}."
        )
        return (
            None,
            None,
            last_error or "Batch translation failed",
            last_attempted_route,
        )

    async def translate_batch(
        self,
        items: Sequence[BatchTranslationItem],
        task_name: str = "translate",
        *,
        mode: str = "translate",
        override_provider: str | None = None,
        override_tier: str | None = None,
        override_model: str | None = None,
    ) -> BatchTranslationResult:
        """Translate short non-story entries in one structured JSON call.

        The response must contain every expected item id exactly once. Each item
        is validated with the Stage 1/2 validators (auto-heal + hard/soft tiers).
        Malformed/partial responses or any hard-invalid item fail the whole batch
        so the caller can fall back to individual single-entry calls.
        """
        item_list = list(items)
        if not item_list:
            return BatchTranslationResult(
                succeeded=False, error="No items supplied for batch translation."
            )
        item_ids = [str(item.item_id) for item in item_list]
        if len(set(item_ids)) != len(item_ids):
            return BatchTranslationResult(succeeded=False, error="Batch item ids must be unique.")

        prompt = build_batch_translation_prompt(item_list, mode=mode)
        batch_name = f"batch[{len(item_list)} items: {item_list[0].name}]"
        content, route_label, request_error, last_route = await self._request_batch_content(
            prompt,
            task_name,
            name=batch_name,
            override_provider=override_provider,
            override_tier=override_tier,
            override_model=override_model,
        )
        if content is None:
            return BatchTranslationResult(
                succeeded=False,
                error=request_error or "Batch translation failed",
                route_used=route_label,
                last_route=last_route,
                validation_outcome="not_run",
            )

        try:
            parsed = parse_batch_translation_response(content, item_ids)
        except ValueError as exc:
            logger.warning(
                f"Batch response rejected for task '{task_name}' via "
                f"{route_label}: {exc}. Falling back to single-entry calls."
            )
            return BatchTranslationResult(
                succeeded=False,
                error=f"Malformed or incomplete batch response: {exc}",
                route_used=route_label,
                last_route=last_route or route_label,
                validation_outcome="not_run",
            )

        validation_cfg = self.config.validation
        validation_enabled = bool(getattr(validation_cfg, "enabled", True))
        results: dict[str, TranslationResult] = {}
        for item in item_list:
            candidate = parsed[str(item.item_id)]
            if not validation_enabled:
                translated = postprocess_text(candidate)
                if not translated.strip():
                    return BatchTranslationResult(
                        succeeded=False,
                        error=f"Batch item '{item.item_id}' produced an empty translation.",
                        route_used=route_label,
                        last_route=last_route or route_label,
                        validation_outcome="disabled",
                    )
                results[str(item.item_id)] = TranslationResult(
                    text=translated,
                    succeeded=True,
                    route_used=route_label,
                    validation_outcome="disabled",
                )
                continue

            val_result = validate_translation(
                item.original_text,
                candidate,
                glossary_matches=item.glossary_matches,
                validation_config=validation_cfg,
            )
            if not val_result.is_hard_valid:
                summary = _validation_error_summary(val_result)
                error_msg = (
                    f"Batch item '{item.item_id}' ('{item.name}') failed hard validation: {summary}"
                )
                logger.warning(
                    f"{error_msg} via {route_label}. Falling back to single-entry calls."
                )
                return BatchTranslationResult(
                    succeeded=False,
                    error=error_msg,
                    route_used=route_label,
                    last_route=last_route or route_label,
                    validation_outcome="hard_failed",
                )

            translated = postprocess_text(val_result.healed_text)
            if not translated.strip():
                return BatchTranslationResult(
                    succeeded=False,
                    error=(
                        f"Batch item '{item.item_id}' ('{item.name}') produced an empty "
                        "postprocessed translation."
                    ),
                    route_used=route_label,
                    last_route=last_route or route_label,
                    validation_outcome="hard_failed",
                )
            results[str(item.item_id)] = TranslationResult(
                text=translated,
                succeeded=True,
                route_used=route_label,
                validation_warnings=list(val_result.warning_messages),
                validation_result=val_result,
                validation_retries=0,
                validation_outcome="clean" if val_result.is_clean else "soft_accepted",
            )

        if not validation_enabled:
            top_outcome = "disabled"
        elif all(result.validation_outcome == "clean" for result in results.values()):
            top_outcome = "clean"
        else:
            top_outcome = "soft_accepted"
        return BatchTranslationResult(
            succeeded=True,
            items=results,
            route_used=route_label,
            last_route=last_route or route_label,
            validation_outcome=top_outcome,
        )
