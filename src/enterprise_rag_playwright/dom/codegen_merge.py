from __future__ import annotations

import re
from pathlib import Path

from enterprise_rag_playwright.framework.patcher import append_locator, append_method, ensure_locator_file, ensure_page_file
from enterprise_rag_playwright.utils.files import read_text

ACTION_PATTERN = re.compile(r"await\s+page\.(?P<expr>.*?);")
STRING_PATTERN = re.compile(r"['\"]([^'\"]+)['\"]")


def _slug_key(text: str, suffix: str = 'Locator') -> str:
    tokens = re.findall(r'[A-Za-z0-9]+', text)
    if not tokens:
        return 'generatedLocator'
    head, *tail = tokens[:6]
    return head[:1].lower() + head[1:] + ''.join(token[:1].upper() + token[1:] for token in tail) + suffix


def _definition_from_expr(expr: str) -> tuple[dict | None, str]:
    if 'getByRole' in expr:
        role_match = re.search(r"getByRole\(\s*['\"]([^'\"]+)['\"]\s*,\s*(\{.*\})\s*\)", expr)
        if role_match:
            return {'kind': 'role', 'role': role_match.group(1), 'options': {'name': STRING_PATTERN.findall(role_match.group(2))[0] if STRING_PATTERN.findall(role_match.group(2)) else ''}, 'fallback': ''}, _slug_key(role_match.group(1), 'Target')
    if 'getByLabel' in expr:
        match = STRING_PATTERN.search(expr)
        if match:
            return {'kind': 'label', 'value': match.group(1), 'fallback': ''}, _slug_key(match.group(1), 'Field')
    if 'getByPlaceholder' in expr:
        match = STRING_PATTERN.search(expr)
        if match:
            return {'kind': 'placeholder', 'value': match.group(1), 'fallback': ''}, _slug_key(match.group(1), 'Field')
    if 'getByText' in expr:
        match = STRING_PATTERN.search(expr)
        if match:
            return {'kind': 'text', 'value': match.group(1), 'options': {'exact': False}, 'fallback': ''}, _slug_key(match.group(1), 'Text')
    if 'locator(' in expr:
        match = STRING_PATTERN.search(expr)
        if match:
            return {'kind': 'selector', 'value': match.group(1)}, _slug_key(match.group(1), 'Locator')
    return None, 'generatedLocator'


def merge_codegen_file(recorded_file: Path, page_file: Path, locator_file: Path, method_name: str = 'playwrightCodegenFlow') -> None:
    text = read_text(recorded_file)
    ensure_locator_file(locator_file)
    ensure_page_file(page_file, locator_file)

    body_lines: list[str] = ['{']
    locator_cache: dict[str, str] = {}
    for line in text.splitlines():
        match = ACTION_PATTERN.search(line)
        if not match:
            continue
        expr = match.group('expr').strip()
        definition, key = _definition_from_expr(expr)
        action = None
        if expr.endswith('.click()'):
            action = 'click'
        elif '.fill(' in expr:
            action = 'fill'
        elif '.check()' in expr:
            action = 'check'
        elif '.uncheck()' in expr:
            action = 'uncheck'
        elif '.selectOption(' in expr:
            action = 'select'

        if definition and action:
            append_locator(locator_file, key, definition, comment='Merged from Playwright codegen walkthrough')
            locator_cache[key] = key
            if action == 'click':
                body_lines.append(f"    await this._resolveByKey('{key}').click();")
            elif action == 'fill':
                body_lines.append(f"    await this._resolveByKey('{key}').fill(value);")
            elif action == 'check':
                body_lines.append(f"    await this._resolveByKey('{key}').check();")
            elif action == 'uncheck':
                body_lines.append(f"    await this._resolveByKey('{key}').uncheck();")
            elif action == 'select':
                body_lines.append(f"    await this._resolveByKey('{key}').selectOption({{ label: value }});")
        else:
            body_lines.append(f"    await this.page.{expr};")
    body_lines.append('  }')
    append_method(page_file, method_name, ['value'], '\n'.join(body_lines))
