from __future__ import annotations

from pathlib import Path
from typing import Iterable

from enterprise_rag_playwright.dom.crawler import load_dom_inventory
from enterprise_rag_playwright.dom.resolver import resolve_locator_candidates
from enterprise_rag_playwright.framework.patcher import ensure_locator_file, ensure_page_file, upsert_locator
from enterprise_rag_playwright.generation.page_object_completer import _descriptor_from_candidate
from enterprise_rag_playwright.generation.prompt_library import (
    AUTOFIX_RUNTIME_SYSTEM,
    AUTOFIX_RUNTIME_USER_TEMPLATE,
    AUTOFIX_SPEC_SYSTEM,
    AUTOFIX_SPEC_USER_TEMPLATE,
)
from enterprise_rag_playwright.models.domain import StepAction
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.files import read_text, write_text
from enterprise_rag_playwright.validation.failure_analyzer import FailureSummary


def _paired_context(file_path: Path) -> str:
    paired = None
    if 'pages' in file_path.parts:
        paired = file_path.parent.parent / 'pageObjects' / file_path.name
    elif 'pageObjects' in file_path.parts:
        paired = file_path.parent.parent / 'pages' / file_path.name
    if paired and paired.exists():
        return read_text(paired)[:12000]
    return ''


def _build_step(summary: FailureSummary) -> StepAction:
    raw = summary.suggested_target_text or summary.summary or summary.method_name or 'repair failing locator'
    action = 'click'
    lower = raw.lower()
    if 'fill' in lower or 'textbox' in lower or 'input' in lower:
        action = 'fill'
    elif 'select' in lower or 'dropdown' in lower:
        action = 'select'
    elif 'title' in lower:
        action = 'assert_title'
    elif 'text' in lower or 'visible' in lower:
        action = 'assert_text'
    return StepAction(
        index=0,
        raw_text=raw,
        action=action,
        target=summary.suggested_target_text or summary.method_name or raw,
        page_hint=summary.likely_page_class,
    )


def _dom_context(workspace_dir: Path, summary: FailureSummary) -> tuple[str, dict | None]:
    snapshots = load_dom_inventory(workspace_dir)
    if not snapshots:
        return '', None
    step = _build_step(summary)
    scoped = snapshots
    if summary.likely_page_class:
        token = summary.likely_page_class.replace('Page', '').lower()
        page_specific = [snap for snap in snapshots if token in f"{snap.title} {snap.url}".lower()]
        if page_specific:
            scoped = page_specific
    candidates = resolve_locator_candidates(step, scoped, top_k=6)
    if not candidates:
        return '', None
    lines = [
        f"{idx}. strategy={cand.strategy} locator={cand.locator} score={cand.score:.2f} reason={cand.reason}"
        for idx, cand in enumerate(candidates[:6], start=1)
    ]
    descriptor = _descriptor_from_candidate(candidates[0], step)
    return '\n'.join(lines), descriptor


def _repair_locator_file(file_path: Path, provider: LLMProvider, summary: FailureSummary, validation_error: str, workspace_dir: Path) -> bool:
    before = read_text(file_path)
    ensure_locator_file(file_path)
    dom_context, descriptor = _dom_context(workspace_dir, summary)
    changed = False
    locator_key = summary.locator_key
    if locator_key and descriptor:
        upsert_locator(file_path, locator_key, descriptor, comment=f"Autofixed after runtime failure: {summary.summary[:120]}")
        changed = read_text(file_path) != before
        before = read_text(file_path)
    repaired = provider.complete_text(
        AUTOFIX_RUNTIME_SYSTEM,
        AUTOFIX_RUNTIME_USER_TEMPLATE.format(
            failure_summary=summary.to_dict(),
            validation_error=validation_error[:12000],
            dom_context=dom_context or 'No live DOM candidates available.',
            paired_context=_paired_context(file_path),
            content=before[:24000],
        ),
    ).strip()
    if repaired and repaired != before.strip():
        write_text(file_path, repaired if repaired.endswith('\n') else repaired + '\n')
        return True
    return changed


def _repair_page_file(file_path: Path, provider: LLMProvider, summary: FailureSummary, validation_error: str, workspace_dir: Path) -> bool:
    before = read_text(file_path)
    locator_file = file_path.parent.parent / 'pageObjects' / file_path.name
    if locator_file.exists():
        ensure_page_file(file_path, locator_file)
    normalized = read_text(file_path)
    dom_context, _ = _dom_context(workspace_dir, summary)
    repaired = provider.complete_text(
        AUTOFIX_RUNTIME_SYSTEM,
        AUTOFIX_RUNTIME_USER_TEMPLATE.format(
            failure_summary=summary.to_dict(),
            validation_error=validation_error[:12000],
            dom_context=dom_context or 'No live DOM candidates available.',
            paired_context=_paired_context(file_path),
            content=normalized[:24000],
        ),
    ).strip()
    if repaired and repaired != normalized.strip():
        write_text(file_path, repaired if repaired.endswith('\n') else repaired + '\n')
    return read_text(file_path) != before


def _repair_spec_file(file_path: Path, provider: LLMProvider, summary: FailureSummary, validation_error: str) -> bool:
    before = read_text(file_path)
    repaired = provider.complete_text(
        AUTOFIX_SPEC_SYSTEM,
        AUTOFIX_SPEC_USER_TEMPLATE.format(
            failure_summary=summary.to_dict(),
            validation_error=validation_error[:12000],
            content=before[:24000],
        ),
    ).strip()
    if repaired and repaired != before.strip():
        write_text(file_path, repaired if repaired.endswith('\n') else repaired + '\n')
        return True
    return False


def run_runtime_autofix(
    provider: LLMProvider,
    framework_dir: Path,
    workspace_dir: Path,
    spec_path: Path,
    validation_error: str,
    summary: FailureSummary,
    runtime_files: Iterable[Path],
    budget: int = 6,
) -> list[str]:
    changed: list[str] = []
    files = list(runtime_files)[:budget]
    if spec_path not in files:
        files.append(spec_path)
    for file_path in files:
        try:
            if not file_path.exists():
                continue
            if file_path == spec_path:
                if _repair_spec_file(file_path, provider, summary, validation_error):
                    changed.append(str(file_path))
            elif 'pageObjects' in file_path.parts:
                if _repair_locator_file(file_path, provider, summary, validation_error, workspace_dir):
                    changed.append(str(file_path))
            elif 'pages' in file_path.parts:
                if _repair_page_file(file_path, provider, summary, validation_error, workspace_dir):
                    changed.append(str(file_path))
        except Exception:
            continue
    return changed
