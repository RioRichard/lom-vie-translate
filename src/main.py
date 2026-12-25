import argparse
import asyncio
import json
import re
import time
from collections import OrderedDict
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import aiofiles
from tqdm.asyncio import tqdm as async_tqdm

from src.config import ROUTING_CATEGORIES, VALID_MODES, ResolvedRoute, load_config
from src.file_processor import (
    CHECKPOINT_FILENAME,
    FAILED_ENTRIES_FILENAME,
    CheckpointManager,
    load_failed_entries_report,
    process_json_file,
    retry_failed_entries,
    write_failed_entries_report,
)
from src.glossary import (
    autocheck_and_sync_glossary,
    load_glossary_async,
    load_old_translations_async,
)
from src.logger import logger
from src.translator import TranslationEngine
from src.utils import (
    async_atomic_write_json,
    async_atomic_write_text,
    postprocess_text,
)


async def file_producer(
    file_paths,
    queue,
    semaphore,
    progress_bar,
    mode,
    translated_dir,
):
    translated_files_map: dict[str, Path] = {}
    if mode == "improve" and translated_dir:
        for t_file_path in Path(translated_dir).glob("*.json"):
            translated_files_map[t_file_path.name] = t_file_path

    async def read_file_and_put_in_queue(original_file_path):
        original_file_path = Path(original_file_path)
        async with semaphore:
            if progress_bar is not None:
                progress_bar.set_description(
                    f"Queuing file: {original_file_path.name} (Queue size: {queue.qsize()})"
                )

            original_content = None
            translated_content = None
            translated_file_path = None

            async with aiofiles.open(original_file_path, encoding="utf-8") as f:
                initial_chunk = await f.read(4096)
                if re.search(r'"Language"\s*:\s*"ChineseSimplified"', initial_chunk):
                    original_content = initial_chunk + await f.read()
                elif re.search(r'"Language"\s*:\s*"([^"]+)"', initial_chunk):
                    if progress_bar is not None:
                        progress_bar.write(
                            f"Skipping file {original_file_path.name}: Not 'ChineseSimplified'."
                        )
                        progress_bar.update(1)
                    return
                else:
                    full_content = initial_chunk + await f.read()
                    try:
                        data = json.loads(full_content)
                    except json.JSONDecodeError as exc:
                        if progress_bar is not None:
                            progress_bar.write(
                                f"Skipping file {original_file_path.name}: Invalid JSON ({exc})."
                            )
                            progress_bar.update(1)
                        return
                    if not isinstance(data, dict) or data.get("Language") != "ChineseSimplified":
                        if progress_bar is not None:
                            progress_bar.write(
                                f"Skipping file {original_file_path.name}: Not 'ChineseSimplified'."
                            )
                            progress_bar.update(1)
                        return
                    original_content = full_content

                async_tqdm.write(f"Queued file: {original_file_path.name}")

            if mode == "improve":
                translated_file_path = translated_files_map.get(original_file_path.name)
                if translated_file_path:
                    async with aiofiles.open(translated_file_path, encoding="utf-8") as f:
                        translated_content = await f.read()
                        async_tqdm.write(f"Queued raw translated file: {translated_file_path.name}")
                elif progress_bar is not None:
                    progress_bar.write(
                        f"Warning: No raw translated file found for {original_file_path.name} in improve mode. Processing original only."
                    )

            await queue.put(
                (
                    original_file_path,
                    original_content,
                    translated_file_path,
                    translated_content,
                )
            )

    tasks = [read_file_and_put_in_queue(file_path) for file_path in file_paths]
    await asyncio.gather(*tasks)


async def file_consumer(
    queue,
    all_data_dict,
    translation_pairs,
    engine,
    mode,
    translated_dir,
    json_output_dir,
    original_to_translated,
    translation_cache,
    progress_bar,
    run_stats,
    max_concurrent=5,
    override_provider=None,
    override_tier=None,
    override_model=None,
    flowchart=None,
    relationship_matrix=None,
    dialogue_window=4,
    failed_entries=None,
    checkpoint=None,
):
    while True:
        original_file_path, original_content, _, translated_content = await queue.get()
        try:
            if progress_bar is not None:
                progress_bar.set_description(f"Processing file: {original_file_path.name}")
            await process_json_file(
                file_path=original_file_path,
                file_content=original_content,
                translated_file_content=translated_content,
                all_data_dict=all_data_dict,
                translation_pairs=translation_pairs,
                engine=engine,
                mode=mode,
                translated_dir=translated_dir,
                json_output_dir=json_output_dir,
                glossary_text=original_to_translated,
                translation_cache=translation_cache,
                run_stats=run_stats,
                max_concurrent=max_concurrent,
                override_provider=override_provider,
                override_tier=override_tier,
                override_model=override_model,
                flowchart=flowchart,
                relationship_matrix=relationship_matrix,
                dialogue_window=dialogue_window,
                failed_entries=failed_entries,
                checkpoint=checkpoint,
            )
            if progress_bar is not None:
                progress_bar.update(1)
        finally:
            queue.task_done()


def _load_existing_details(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("translation details JSON must contain a list of objects")
    return data


def _apply_recovered_pairs(lines: list[str], recovered_pairs: list[tuple[str, str]]) -> None:
    for original, translated in recovered_pairs:
        escaped_original = postprocess_text(original, for_json=False)
        escaped_translated = postprocess_text(translated, for_json=False)
        prefix = f"{escaped_original}="
        for idx, line in enumerate(lines):
            if line.startswith(prefix):
                lines[idx] = prefix + escaped_translated
                break
        else:
            lines.append(prefix + escaped_translated)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Chinese to Vietnamese translation tool",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument(
        "--config-file",
        "-c",
        default=None,
        help="Path to TOML configuration file (defaults to LOM_CONFIG_FILE or config.toml)",
    )
    parser.add_argument(
        "--mode",
        "-m",
        choices=VALID_MODES,
        default=None,
        help="Operation mode (overrides [run].mode in config.toml)",
    )
    parser.add_argument(
        "--input-dir",
        "-id",
        default=None,
        help="Input directory (overrides [run].input_dir)",
    )
    parser.add_argument(
        "--output-dir",
        "-od",
        default=None,
        help="Base output directory (overrides [run].output_dir)",
    )
    parser.add_argument(
        "--raw-dir",
        "-rd",
        default=None,
        help='Directory with raw translations for "improve" mode',
    )
    parser.add_argument(
        "--json-output-dir",
        "-jod",
        default=None,
        help="Directory for translated JSONs (default: output-dir/json)",
    )
    parser.add_argument(
        "--details-output-dir",
        "-dod",
        default=None,
        help="Directory for translation details (default: output-dir/details)",
    )
    parser.add_argument(
        "--pairs-output-dir",
        "-pod",
        default=None,
        help="Directory for translation pairs (default: output-dir/pairs)",
    )
    parser.add_argument(
        "--glossary-file",
        "-gf",
        default=None,
        help="Path to a specific glossary file (optional)",
    )
    parser.add_argument(
        "--no-auto-glossary",
        action="store_true",
        help="Skip automatic pre-flight glossary check and sync before translate/improve runs",
    )
    parser.add_argument(
        "--old-dir",
        "-old",
        default=None,
        help="Directory with old translations for caching (optional)",
    )
    parser.add_argument(
        "--old-file",
        "-olf",
        default=None,
        help="A single file with old translations for caching (optional)",
    )
    parser.add_argument(
        "--flowchart-file",
        "-ff",
        default=None,
        help="Path to story_flowchart.json for story dialogue context (optional)",
    )
    parser.add_argument(
        "--relationship-file",
        "-rf",
        default=None,
        help="Path to relationship_matrix.json for character pronoun rules (optional)",
    )
    parser.add_argument(
        "--dialogue-window",
        "-dw",
        type=int,
        default=None,
        help="Number of preceding dialogue turns in context window (overrides [run].dialogue_window)",
    )
    parser.add_argument(
        "--retry-failed",
        default=None,
        help="Path to a failed_entries.json report; reprocess only failed entries atomically",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        default=None,
        help="Resume from the checkpoint file, skipping already-completed entries/files",
    )
    parser.add_argument(
        "--checkpoint-file",
        default=None,
        help="Path to checkpoint state file (overrides [run].checkpoint_file)",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="Override primary provider for the selected task",
    )
    parser.add_argument(
        "--tier",
        default=None,
        help="Override primary tier for the selected task",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override primary model for the selected task",
    )
    return parser


async def main_async(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config_file)
    except (FileNotFoundError, ValueError) as exc:
        parser.error(str(exc))

    run_cfg = config.run
    mode = args.mode if args.mode is not None else run_cfg.mode
    input_dir = args.input_dir if args.input_dir is not None else run_cfg.input_dir
    output_dir = args.output_dir if args.output_dir is not None else run_cfg.output_dir
    raw_dir_arg = args.raw_dir if args.raw_dir is not None else run_cfg.raw_dir
    json_output_dir_arg = (
        args.json_output_dir if args.json_output_dir is not None else run_cfg.json_output_dir
    )
    details_output_dir_arg = (
        args.details_output_dir
        if args.details_output_dir is not None
        else run_cfg.details_output_dir
    )
    pairs_output_dir_arg = (
        args.pairs_output_dir if args.pairs_output_dir is not None else run_cfg.pairs_output_dir
    )
    glossary_file = args.glossary_file if args.glossary_file is not None else run_cfg.glossary_file
    old_dir = args.old_dir if args.old_dir is not None else run_cfg.old_dir
    old_file = args.old_file if args.old_file is not None else run_cfg.old_file
    flowchart_file_arg = (
        args.flowchart_file if args.flowchart_file is not None else run_cfg.flowchart_file
    )
    relationship_file_arg = (
        args.relationship_file if args.relationship_file is not None else run_cfg.relationship_file
    )
    dialogue_window = (
        args.dialogue_window if args.dialogue_window is not None else run_cfg.dialogue_window
    )
    resume_enabled = args.resume if args.resume is not None else run_cfg.resume
    checkpoint_file_arg = (
        args.checkpoint_file if args.checkpoint_file is not None else run_cfg.checkpoint_file
    )

    # --- Argument & Route Validation ---
    if not mode or mode not in VALID_MODES:
        parser.error("--mode is required. Please specify it via command-line or config.toml.")
    if mode == "improve" and not raw_dir_arg:
        parser.error("--raw-dir is required for --mode=improve")
    if mode == "glossary" and (args.resume is True or args.checkpoint_file is not None):
        parser.error("--resume and --checkpoint-file are not supported in glossary mode.")

    retry_failed_path: Path | None = None
    failed_records: list[dict[str, Any]] = []
    if args.retry_failed:
        if mode == "glossary":
            parser.error("--retry-failed is not supported in glossary mode.")
        retry_failed_path = Path(args.retry_failed)
        if not retry_failed_path.is_file():
            parser.error(f"Failed entries report not found: {retry_failed_path}")
        try:
            failed_records = load_failed_entries_report(retry_failed_path)
        except (OSError, ValueError) as exc:
            parser.error(f"Invalid failed entries report '{retry_failed_path}': {exc}")
    if old_dir and old_file:
        parser.error("Provide either --old-dir or --old-file for caching, not both.")
    if args.resume is True and retry_failed_path is not None:
        parser.error("--resume cannot be combined with --retry-failed.")
    if dialogue_window < 0:
        parser.error("--dialogue-window must be >= 0.")
    if args.flowchart_file is not None and not Path(args.flowchart_file).is_file():
        parser.error(f"Flowchart file not found: {args.flowchart_file}")
    if args.relationship_file is not None and not Path(args.relationship_file).is_file():
        parser.error(f"Relationship matrix file not found: {args.relationship_file}")

    json_dir = Path(input_dir)
    if not json_dir.is_dir() or not any(json_dir.glob("*.json")):
        parser.error(f"Input directory not found or contains no JSON files: {json_dir}")

    raw_dir = Path(raw_dir_arg) if (raw_dir_arg and mode != "glossary") else None
    if raw_dir and not raw_dir.is_dir():
        parser.error(f"Raw translations directory not found: {raw_dir}")

    route_task = (
        ("improve_glossary" if "improve_glossary" in config.tasks else "translate")
        if mode == "glossary"
        else mode
    )
    category_tasks: dict[str, str] = {}
    active_tasks: list[str] = [route_task]
    if mode in ("translate", "improve"):
        for category in ROUTING_CATEGORIES:
            category_task = config.resolve_task_for_category(mode, category)
            category_tasks[category] = category_task
            if category_task not in active_tasks:
                active_tasks.append(category_task)

    resolved_routes_by_task: dict[str, list[ResolvedRoute]] = {}
    for task_name in active_tasks:
        try:
            task_routes, _ = config.resolve_task_routes(
                task_name,
                provider=args.provider,
                tier=args.tier,
                model=args.model,
            )
        except ValueError as exc:
            parser.error(f"Invalid route configuration for task '{task_name}': {exc}")
        if not task_routes:
            parser.error(f"No routes configured for task '{task_name}'.")
        resolved_routes_by_task[task_name] = task_routes

    routes = resolved_routes_by_task[route_task]

    retry_failed_active = retry_failed_path is not None
    auto_sync_active = mode == "glossary" or (
        not retry_failed_active and run_cfg.auto_sync_glossary and not args.no_auto_glossary
    )
    glossary_task = (
        "improve_glossary"
        if "improve_glossary" in config.tasks
        else ("translate" if "translate" in config.tasks else mode)
    )
    glossary_max_concurrent = routes[0].max_concurrent
    if auto_sync_active:
        if glossary_task == route_task:
            glossary_routes = routes
        else:
            try:
                glossary_routes, _ = config.resolve_task_routes(
                    glossary_task,
                    provider=args.provider,
                    tier=args.tier,
                    model=args.model,
                )
            except ValueError:
                glossary_task = route_task
                glossary_routes = routes
        if glossary_routes:
            glossary_max_concurrent = glossary_routes[0].max_concurrent

    # Enable file logging only after CLI parsing and validation succeed
    logger.enable_file_logging()

    # --- Setup Output Directories (skipped in glossary-only mode) ---
    base_output_dir = Path(output_dir)
    json_output_dir = Path(json_output_dir_arg or base_output_dir / "json")
    details_output_dir = Path(details_output_dir_arg or base_output_dir / "details")
    pairs_output_dir = Path(pairs_output_dir_arg or base_output_dir / "pairs")
    if mode != "glossary":
        for dir_path in [json_output_dir, details_output_dir, pairs_output_dir]:
            dir_path.mkdir(parents=True, exist_ok=True)

    # --- Logging ---
    if mode == "glossary":
        logger.info("Starting glossary check and sync in 'glossary' mode.")
        logger.info(
            f"Task '{route_task}' routes: {', '.join(route.route_label for route in routes)}"
        )
        logger.info(f"Input directory: {json_dir}")
    else:
        logger.info(f"Starting translation in '{mode}' mode.")
        logger.info(
            f"Task '{route_task}' routes: {', '.join(route.route_label for route in routes)}"
        )
        if category_tasks:
            logger.info(
                "Category-aware routing: "
                + ", ".join(
                    f"{category} -> '{task_name}'" for category, task_name in category_tasks.items()
                )
            )
        logger.info(f"Input directory: {json_dir}")
        logger.info(f"Output directories: {base_output_dir}/(json, details, pairs)")
        if raw_dir:
            logger.info(f"Improve mode raw translations directory: {raw_dir}")
        if retry_failed_active and retry_failed_path is not None:
            logger.info(
                f"Retrying {len(failed_records)} failed entries from report: {retry_failed_path} "
                "(pre-flight glossary sync skipped)"
            )
    if glossary_file:
        logger.info(f"Using glossary file: {glossary_file}")
    else:
        logger.info(f"Using glossary directory: {run_cfg.glossary_dir}")
    if mode != "glossary":
        if old_dir:
            logger.info(f"Using old translations cache directory: {old_dir}")
        if old_file:
            logger.info(f"Using old translations cache file: {old_file}")

    flowchart = None
    if flowchart_file_arg:
        flowchart_path = Path(flowchart_file_arg)
        if flowchart_path.is_file():
            try:
                from src.story_flowchart import StoryFlowchart

                flowchart = StoryFlowchart.from_json_file(flowchart_path)
                logger.info(
                    f"Loaded story flowchart ({len(getattr(flowchart, 'scripts', {}))} scripts, "
                    f"{len(getattr(flowchart, 'characters', {}))} characters) from: {flowchart_path}"
                )
            except Exception as exc:
                if args.flowchart_file is not None:
                    parser.error(f"Failed to load flowchart file '{flowchart_path}': {exc}")
                logger.warning(
                    f"Failed to load configured flowchart file '{flowchart_path}': {exc}. "
                    "Proceeding without story flowchart."
                )
        else:
            logger.warning(
                f"Configured flowchart file not found: {flowchart_path}. "
                "Proceeding without story flowchart."
            )

    relationship_matrix = None
    if relationship_file_arg:
        relationship_path = Path(relationship_file_arg)
        if relationship_path.is_file():
            try:
                from src.relationship_matrix import RelationshipMatrix

                relationship_matrix = RelationshipMatrix.from_json_file(relationship_path)
                logger.info(
                    f"Loaded relationship matrix ({len(getattr(relationship_matrix, 'pairs', {}))} pairs) "
                    f"from: {relationship_path}"
                )
            except Exception as exc:
                if args.relationship_file is not None:
                    parser.error(
                        f"Failed to load relationship matrix file '{relationship_path}': {exc}"
                    )
                logger.warning(
                    f"Failed to load configured relationship matrix file '{relationship_path}': {exc}. "
                    "Proceeding without relationship matrix."
                )
        else:
            logger.warning(
                f"Configured relationship matrix file not found: {relationship_path}. "
                "Proceeding without relationship matrix."
            )

    run_start = time.time()

    engine = TranslationEngine(config)
    glossary_text: dict[str, str] = {}
    translation_cache: dict[str, str] = {}

    if auto_sync_active:
        logger.info(
            f"Running pre-flight glossary check & sync (task '{glossary_task}', "
            f"max_concurrent={glossary_max_concurrent})..."
        )
        _, synced_orig_to_translated, sync_stats = await autocheck_and_sync_glossary(
            input_dir=json_dir,
            glossary_file_path=glossary_file,
            glossary_dir=run_cfg.glossary_dir,
            engine=engine,
            flowchart=flowchart,
            flowchart_file=flowchart_file_arg,
            relationship_matrix=relationship_matrix,
            relationship_file=relationship_file_arg,
            task_name=glossary_task,
            override_provider=args.provider,
            override_tier=args.tier,
            override_model=args.model,
            max_concurrent=glossary_max_concurrent,
        )
        glossary_text = synced_orig_to_translated
        logger.info(
            "Glossary sync summary: "
            f"candidates={sync_stats['total_candidates']}, "
            f"in_sync={sync_stats['in_sync']}, "
            f"reused={sync_stats['reused']}, "
            f"outdated_updated={sync_stats['outdated_updated']}, "
            f"new_translated={sync_stats['new_translated']}, "
            f"failed={sync_stats['failed']}, "
            f"flowchart_updated={sync_stats['flowchart_updated']}, "
            f"matrix_updated={sync_stats['matrix_updated']}"
        )

        if mode == "glossary":
            run_end = time.time()
            target_glossary = glossary_file or str(Path(run_cfg.glossary_dir) / "glossary.json")
            logger.info(
                f"Glossary mode completed in {run_end - run_start:.2f}s. "
                f"Active glossary terms: {len(glossary_text)} (target: {target_glossary})."
            )
            return

    # --- Asynchronous Data Loading ---
    data_tasks: list[tuple[str, Coroutine[Any, Any, Any]]] = []
    if not auto_sync_active:
        data_tasks.append(
            ("glossary", load_glossary_async(glossary_file, glossary_dir=run_cfg.glossary_dir))
        )
    if old_dir:
        data_tasks.append(("old_dir", load_old_translations_async(input_dir, old_dir)))
    elif old_file:
        data_tasks.append(
            ("old_file", load_glossary_async(old_file, glossary_dir=run_cfg.glossary_dir))
        )

    if data_tasks:
        results = await asyncio.gather(*[coro for _, coro in data_tasks])
        for (key, _), result in zip(data_tasks, results, strict=True):
            if key == "glossary":
                _, glossary_text = result
            elif key == "old_file":
                _, translation_cache = result
            elif key == "old_dir":
                translation_cache = result

    if not auto_sync_active and glossary_text:
        logger.info(f"Loaded {len(glossary_text)} glossary entries.")
    if translation_cache:
        logger.info(f"Loaded {len(translation_cache)} old translation pairs for cache.")

    if retry_failed_active and retry_failed_path is not None:
        details_file = details_output_dir / "translation_details.json"
        pairs_file = pairs_output_dir / "translation_pairs.txt"
        try:
            existing_details = _load_existing_details(details_file)
        except (OSError, ValueError) as exc:
            logger.error(f"Could not safely load existing details file '{details_file}': {exc}")
            return
        existing_pairs_lines: list[str] = []
        if pairs_file.is_file():
            try:
                existing_pairs_lines = pairs_file.read_text(encoding="utf-8").splitlines()
            except OSError as exc:
                logger.error(f"Could not safely load existing pairs file '{pairs_file}': {exc}")
                return

        retry_stats = {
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
            input_dir=json_dir,
            json_output_dir=json_output_dir,
            engine=engine,
            mode=mode,
            raw_dir=raw_dir,
            glossary_text=glossary_text,
            translation_cache=translation_cache,
            all_data_dict=existing_details,
            run_stats=retry_stats,
            max_concurrent=routes[0].max_concurrent,
            override_provider=args.provider,
            override_tier=args.tier,
            override_model=args.model,
            flowchart=flowchart,
            relationship_matrix=relationship_matrix,
            dialogue_window=dialogue_window,
        )
        await async_atomic_write_json(details_file, existing_details, indent=2)
        _apply_recovered_pairs(existing_pairs_lines, recovered_pairs)
        await async_atomic_write_text(pairs_file, "\n".join(existing_pairs_lines))
        report_written = await write_failed_entries_report(retry_failed_path, still_failed, mode)
        recovered_count = max(len(failed_records) - len(still_failed), 0)
        logger.info(
            f"Retry failed entries completed: recovered={recovered_count}, "
            f"still_failed={len(still_failed)}, "
            f"validation_warnings={retry_stats['validation_warnings']}, "
            f"validation_retries={retry_stats['validation_retries']}, "
            f"validation_failures={retry_stats['validation_failures']}"
        )
        if report_written:
            logger.info(
                f"Failed entries report updated: {retry_failed_path} "
                f"({len(still_failed)} remaining)"
            )
        else:
            logger.info(f"Failed entries report cleared: {retry_failed_path}")
        return

    # --- Crash-Safe Checkpoint Setup ---
    checkpoint_path = (
        Path(checkpoint_file_arg)
        if checkpoint_file_arg
        else base_output_dir / "state" / CHECKPOINT_FILENAME
    )
    checkpoint = CheckpointManager(
        checkpoint_path,
        mode=mode,
        resume=resume_enabled,
        flush_interval=run_cfg.checkpoint_interval,
    )
    await checkpoint.flush(force=True)
    logger.info(
        f"Checkpoint file: {checkpoint_path} "
        f"({'resume enabled' if resume_enabled else 'fresh run'}, "
        f"periodic flush interval={run_cfg.checkpoint_interval} entries)"
    )

    # --- File Processing Pipeline ---
    all_data_dict: list[dict[str, Any]] = []
    translation_pairs: OrderedDict[str, str] = OrderedDict()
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
    file_paths = sorted(json_dir.glob("*.json"))
    total_files = len(file_paths)
    logger.info(f"Total files to process: {total_files}")
    failed_entries: list[dict[str, Any]] = []

    queue: asyncio.Queue = asyncio.Queue()
    semaphore = asyncio.Semaphore(run_cfg.max_concurrent_file_opens)

    with async_tqdm(
        total=total_files, desc="Initializing...", mininterval=0, miniters=1
    ) as progress_bar:
        producer_task = asyncio.create_task(
            file_producer(file_paths, queue, semaphore, progress_bar, mode, raw_dir)
        )
        consumer_task = asyncio.create_task(
            file_consumer(
                queue=queue,
                all_data_dict=all_data_dict,
                translation_pairs=translation_pairs,
                engine=engine,
                mode=mode,
                translated_dir=raw_dir,
                json_output_dir=json_output_dir,
                original_to_translated=glossary_text,
                translation_cache=translation_cache,
                progress_bar=progress_bar,
                run_stats=run_stats,
                max_concurrent=routes[0].max_concurrent,
                override_provider=args.provider,
                override_tier=args.tier,
                override_model=args.model,
                flowchart=flowchart,
                relationship_matrix=relationship_matrix,
                dialogue_window=dialogue_window,
                failed_entries=failed_entries,
                checkpoint=checkpoint,
            )
        )

        await producer_task
        await queue.join()
        consumer_task.cancel()
        await asyncio.gather(consumer_task, return_exceptions=True)

    # --- Save Results ---
    details_file = details_output_dir / "translation_details.json"
    await async_atomic_write_json(details_file, all_data_dict, indent=2)

    pairs_file = pairs_output_dir / "translation_pairs.txt"
    await async_atomic_write_text(
        pairs_file,
        "\n".join(
            f"{postprocess_text(original, for_json=False)}={postprocess_text(translated, for_json=False)}"
            for original, translated in translation_pairs.items()
        ),
    )

    failed_report_path = base_output_dir / FAILED_ENTRIES_FILENAME
    try:
        report_written = await write_failed_entries_report(failed_report_path, failed_entries, mode)
    except OSError as exc:
        logger.error(f"Could not write failed entries report '{failed_report_path}': {exc}")
        report_written = False
    else:
        if report_written:
            logger.info(
                f"Failed entries report: {failed_report_path} ({len(failed_entries)} entries)"
            )
        else:
            logger.info("No failed entries; no failed_entries.json report remains.")

    if checkpoint.has_errors:
        logger.warning(
            f"Checkpoint retained for recovery at: {checkpoint_path} "
            "(one or more files did not complete cleanly)."
        )
    else:
        await checkpoint.clear()
        logger.info(f"Checkpoint cleared after clean completion: {checkpoint_path}")

    # --- Final Summary ---
    run_end = time.time()
    logger.run_summary(
        files_processed=len(file_paths),
        total_translations=len(all_data_dict),
        total_time=run_end - run_start,
        from_cache=run_stats["from_cache"],
        from_reuse_translation=run_stats["from_pairs"],
        from_glossary=run_stats["from_glossary"],
        empty_lines=run_stats["empty"],
        special_chars=run_stats["special_chars"],
        failed=run_stats["failed"],
        validation_warnings=run_stats["validation_warnings"],
        validation_retries=run_stats["validation_retries"],
        validation_failures=run_stats["validation_failures"],
    )
    logger.info("Results saved to:")
    logger.info(f"  - Individual JSON files: {json_output_dir}")
    logger.info(f"  - Translation details: {details_file}")
    logger.info(f"  - Translation pairs: {pairs_file}")
    if report_written:
        logger.info(f"  - Failed entries report: {failed_report_path}")
    if run_stats.get("resumed"):
        logger.info(f"  - Resumed entries from checkpoint: {run_stats['resumed']}")


def main(argv: list[str] | None = None) -> None:
    asyncio.run(main_async(argv))


if __name__ == "__main__":
    main()
