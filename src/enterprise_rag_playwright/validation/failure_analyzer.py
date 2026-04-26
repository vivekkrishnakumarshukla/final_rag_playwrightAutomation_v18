from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

from enterprise_rag_playwright.generation.prompt_library import FAILURE_ANALYZER_SYSTEM, FAILURE_ANALYZER_USER_TEMPLATE
from enterprise_rag_playwright.providers.base import LLMProvider


@dataclass(slots=True)
class FailureSummary:
    category: str = 'unknown'
    summary: str = ''
    failing_file: str = ''
    failing_line: int = 0
    method_name: str = ''
    locator_key: str = ''
    suggested_target_text: str = ''
    likely_page_class: str = ''
    should_retry_dom_lookup: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _basic_regex_analysis(validation_error: str, runtime_files: list[Path]) -> FailureSummary:
    text = validation_error or ''
    summary = FailureSummary(summary=text[:400])
    lowered = text.lower()
    if 'cannot read properties of undefined' in lowered and 'goto' in lowered:
        summary.category = 'page_binding'
    elif 'strict mode violation' in lowered or 'waiting for getby' in lowered or 'locator.fill' in lowered or 'locator.click' in lowered:
        summary.category = 'locator_not_found'
        summary.should_retry_dom_lookup = True
    elif 'timeout' in lowered:
        summary.category = 'timeout'
        summary.should_retry_dom_lookup = True
    elif 'expect(' in lowered or 'tohave' in lowered or 'assert' in lowered:
        summary.category = 'assertion'
    elif 'navigation' in lowered or 'net::' in lowered or 'goto' in lowered:
        summary.category = 'navigation'
    elif '401' in lowered or '403' in lowered or 'storage state' in lowered or 'not logged in' in lowered:
        summary.category = 'auth'
    elif 'syntaxerror' in lowered or 'unexpected token' in lowered:
        summary.category = 'syntax'

    file_line = re.search(r"at .*?\((?P<file>[A-Za-z]:[^:]+|/[^:]+):(?P<line>\d+)", text)
    if file_line:
        summary.failing_file = file_line.group('file')
        summary.failing_line = int(file_line.group('line'))
    else:
        for path in runtime_files:
            if str(path) in text:
                summary.failing_file = str(path)
                break

    method = re.search(r"at\s+(?P<method>[A-Za-z_][A-Za-z0-9_]*)\s*\(", text)
    if method:
        summary.method_name = method.group('method')

    locator_key = re.search(r"_resolveByKey\('(?P<key>[A-Za-z_][A-Za-z0-9_]*)'\)", text)
    if locator_key:
        summary.locator_key = locator_key.group('key')

    wait_for = re.search(r"waiting for .*?(?P<target>(getBy\w+\([^\n\r]+|locator\([^\n\r]+|page\.locator\([^\n\r]+))", text, flags=re.IGNORECASE)
    if wait_for:
        summary.suggested_target_text = wait_for.group('target')[:120]

    if summary.failing_file:
        stem = Path(summary.failing_file).stem
        if stem:
            summary.likely_page_class = stem
    return summary


def analyze_runtime_failure(provider: LLMProvider, validation_error: str, runtime_files: list[Path]) -> FailureSummary:
    baseline = _basic_regex_analysis(validation_error, runtime_files)
    try:
        payload = provider.complete_json(
            FAILURE_ANALYZER_SYSTEM,
            FAILURE_ANALYZER_USER_TEMPLATE.format(
                validation_error=validation_error[:12000],
                runtime_files='\n'.join(str(path) for path in runtime_files[:20]),
            ),
        )
        if isinstance(payload, dict):
            for key in baseline.to_dict().keys():
                value = payload.get(key)
                if value not in (None, '', 0, False):
                    setattr(baseline, key, value)
    except Exception:
        pass
    return baseline
