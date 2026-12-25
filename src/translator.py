from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING, Any

import litellm

from src.logger import logger
from src.utils import (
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
                        kwargs: dict[str, Any] = {
                            "model": route.litellm_model,
                            "messages": [{"role": "user", "content": current_prompt}],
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
