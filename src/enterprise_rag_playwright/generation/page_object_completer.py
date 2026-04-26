from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List

from enterprise_rag_playwright.framework.parser import PageMethod, parse_locator_definitions
from enterprise_rag_playwright.framework.patcher import append_method, ensure_expect_import, ensure_locator_import, ensure_page_file, replace_method_body, upsert_locator
from enterprise_rag_playwright.generation.prompt_library import METHOD_COMPLETION_SYSTEM, METHOD_COMPLETION_USER_TEMPLATE
from enterprise_rag_playwright.models.domain import LocatorCandidate, StepAction
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.files import read_text


def _keywords(text: str) -> set[str]:
    expanded = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', text or '')
    return {token.lower() for token in re.findall(r'[A-Za-z0-9]+', expanded) if len(token) > 2}


def _default_method_name(step: StepAction) -> str:
    target = step.target or step.expected or step.raw_text
    tokens = re.findall(r'[A-Za-z0-9]+', target)
    if not tokens:
        return 'performStep'
    if step.action == 'navigate':
        return 'open'
    prefix_map = {
        'click': 'click',
        'fill': 'enter',
        'select': 'select',
        'assert_title': 'verifyTitle',
        'assert_text': 'verify',
        'wait': 'waitFor',
        'check': 'check',
        'uncheck': 'uncheck',
    }
    prefix = prefix_map.get(step.action, 'perform')
    normalized: list[str] = []
    for token in tokens[:6]:
        lower = token.lower()
        if lower in {'button', 'field', 'input', 'text', 'textbox'}:
            continue
        normalized.append(token[:1].upper() + token[1:])
    if not normalized:
        normalized = [tokens[0][:1].upper() + tokens[0][1:]]
    return prefix + ''.join(normalized)


def _locator_suffix_from_text(text: str, step: StepAction) -> str:
    lower = (text or '').lower()
    if step.action in {'click'} or 'button' in lower or 'submit' in lower or 'review' in lower:
        return 'Button'
    if step.action in {'fill'} or any(token in lower for token in ['input', 'textbox', 'field', 'username', 'password', 'name']):
        return 'Input'
    if step.action == 'select' or 'dropdown' in lower or 'select' in lower:
        return 'Select'
    if 'checkbox' in lower:
        return 'Checkbox'
    if 'link' in lower:
        return 'Link'
    return 'Locator'


def _locator_key_for_step(step: StepAction, method_name: str) -> str:
    if step.action == 'navigate':
        return 'pageRootLocator'
    basis = step.target or step.expected or step.raw_text or method_name
    tokens = re.findall(r'[A-Za-z0-9]+', basis)
    if not tokens:
        tokens = re.findall(r'[A-Za-z0-9]+', method_name) or ['generated']
    lowered = [token.lower() for token in tokens[:6] if token.lower() not in {'the', 'a', 'an', 'to', 'on', 'of'}]
    if not lowered:
        lowered = ['generated']
    head = lowered[0]
    tail = ''.join(token[:1].upper() + token[1:] for token in lowered[1:])
    return head + tail + _locator_suffix_from_text(basis, step)


def _build_chain_from_summary(summary: dict, step: StepAction) -> dict:
    candidates: list[dict] = []
    label = summary.get('label') or summary.get('aria_label') or ''
    role = summary.get('role') or ''
    text = summary.get('text') or ''
    placeholder = summary.get('placeholder') or ''
    title = summary.get('title') or ''
    test_id = summary.get('test_id') or ''
    element_id = summary.get('element_id') or ''
    name = summary.get('name') or ''
    css_path = summary.get('css_path') or ''
    xpath = summary.get('xpath') or ''
    accessible_name = summary.get('accessible_name') or text or label or placeholder or title or ''
    interactive = bool(summary.get('interactive'))

    if role and accessible_name and interactive:
        candidates.append({'kind': 'role', 'role': role, 'options': {'name': accessible_name}})
    if label and interactive:
        candidates.append({'kind': 'label', 'value': label})
    if placeholder and interactive:
        candidates.append({'kind': 'placeholder', 'value': placeholder})
    if title and interactive:
        candidates.append({'kind': 'title', 'value': title})
    if element_id:
        candidates.append({'kind': 'selector', 'value': f"#{element_id}"})
    if name and interactive:
        candidates.append({'kind': 'selector', 'value': f"[name='{name}']"})
    if test_id:
        selector = f"[data-testid='{test_id}'], [data-test='{test_id}'], [data-qa='{test_id}']"
        candidates.append({'kind': 'testid', 'value': test_id, 'fallback': selector})
        candidates.append({'kind': 'selector', 'value': selector})
    if text and role in {'button', 'link'}:
        candidates.append({'kind': 'text', 'value': text, 'options': {'exact': True}})
    if css_path:
        candidates.append({'kind': 'selector', 'value': css_path})
    if xpath:
        candidates.append({'kind': 'selector', 'value': f"xpath={xpath}"})
    if not candidates:
        candidates.append({'kind': 'selector', 'value': 'body'})
    return {'kind': 'chain', 'candidates': candidates}


def _descriptor_from_candidate(candidate: LocatorCandidate, step: StepAction) -> dict:
    summary = candidate.element_summary or {}
    return _build_chain_from_summary(summary, step)


def _heuristic_locator_definition(step: StepAction) -> dict:
    phrase = re.sub(r'^(click|tap|press|enter|type|fill|select|choose|verify|assert|check|uncheck|wait for)\s+', '', step.target or step.expected or step.raw_text, flags=re.IGNORECASE).strip()
    phrase = re.sub(r'\s+', ' ', phrase)
    candidates: list[dict] = []
    if step.action in {'click', 'check', 'uncheck'}:
        role = 'checkbox' if any(token in phrase.lower() for token in ['checkbox', 'remember', 'accept', 'agree']) else 'button'
        candidates.append({'kind': 'role', 'role': role, 'options': {'name': phrase or step.raw_text}})
        candidates.append({'kind': 'text', 'value': phrase or step.raw_text, 'options': {'exact': False}})
    elif step.action == 'fill':
        candidates.append({'kind': 'label', 'value': phrase or step.raw_text})
        candidates.append({'kind': 'placeholder', 'value': phrase or step.raw_text})
        candidates.append({'kind': 'role', 'role': 'textbox', 'options': {'name': phrase or step.raw_text}})
    elif step.action == 'select':
        candidates.append({'kind': 'label', 'value': phrase or step.raw_text})
        candidates.append({'kind': 'role', 'role': 'combobox', 'options': {'name': phrase or step.raw_text}})
    elif step.action == 'assert_text':
        candidates.append({'kind': 'text', 'value': step.expected or phrase or step.raw_text, 'options': {'exact': False}})
    else:
        candidates.append({'kind': 'selector', 'value': 'body'})
    return {'kind': 'chain', 'candidates': candidates}


def _best_existing_locator_key(step: StepAction, locator_file: Path, existing_method: PageMethod | None = None) -> str | None:
    locators = parse_locator_definitions(locator_file)
    if not locators:
        return None
    step_terms = _keywords(' '.join([step.target, step.expected, step.raw_text]))
    if existing_method:
        step_terms |= _keywords(existing_method.method_name)
    best_score = 0
    best_key = None
    for locator in locators:
        key_terms = _keywords(locator.key) | _keywords(locator.comment) | _keywords(locator.value)
        score = len(step_terms & key_terms)
        if locator.key.lower() in (step.target or '').lower():
            score += 2
        if score > best_score:
            best_score = score
            best_key = locator.key
    return best_key if best_score > 0 else None


def _build_method_body(step: StepAction, locator_key: str) -> str:
    if step.action == 'navigate':
        body_lines = ['{', "    await this.page.goto(url);", "    await this.page.waitForLoadState('domcontentloaded');"]
        if step.expected:
            body_lines.append(f"    await expect(this.page).toHaveTitle(new RegExp({json.dumps(step.expected)}, 'i'));")
        body_lines.append('  }')
        return "\n".join(body_lines)
    if step.action == 'assert_title':
        expected = step.expected or step.raw_text
        return "\n".join(['{', f"    await expect(this.page).toHaveTitle(new RegExp({json.dumps(expected)}, 'i'));", '  }'])
    if step.action == 'assert_text':
        expected = step.expected or step.raw_text
        return "\n".join(['{', f"    await expect(this._resolveByKey('{locator_key}')).toContainText(expectedText || {json.dumps(expected)});", '  }'])
    if step.action == 'fill':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').fill(value);", '  }'])
    if step.action == 'select':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').selectOption({{ label: value }});", '  }'])
    if step.action == 'wait':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').waitFor();", '  }'])
    if step.action == 'check':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').check();", '  }'])
    if step.action == 'uncheck':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').uncheck();", '  }'])
    return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').click();", '  }'])


def complete_or_create_method(
    provider: LLMProvider,
    step: StepAction,
    class_name: str,
    page_file: Path,
    locator_file: Path,
    existing_method: PageMethod | None,
    locator_candidates: List[LocatorCandidate],
) -> dict:
    ensure_page_file(page_file, locator_file)
    locator_export_name = ensure_locator_import(page_file, locator_file)
    style_context = read_text(page_file)[:4000]
    method_name = existing_method.method_name if existing_method else _default_method_name(step)
    method_signature = f"async {method_name}({', '.join(existing_method.parameters)})" if existing_method else f"async {method_name}(value)"
    comments = existing_method.comments if existing_method else []
    locator_text = read_text(locator_file) if locator_file.exists() else ''
    existing_locator_keys = re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:", locator_text)
    existing_locator_key = _best_existing_locator_key(step, locator_file, existing_method=existing_method)
    default_locator_key = existing_locator_key or _locator_key_for_step(step, method_name)

    payload = None
    if locator_candidates:
        for _ in range(2):
            try:
                payload = provider.complete_json(
                    METHOD_COMPLETION_SYSTEM,
                    METHOD_COMPLETION_USER_TEMPLATE.format(
                        class_name=class_name,
                        method_signature=method_signature,
                        style_context=style_context,
                        step_json=json.dumps(step.to_dict(), indent=2),
                        locator_json=json.dumps([item.to_dict() for item in locator_candidates], indent=2),
                        existing_locator_keys=', '.join(existing_locator_keys),
                        comments='\n'.join(comments),
                    ),
                )
                if payload:
                    break
            except Exception:
                payload = None

    if payload and isinstance(payload, dict):
        locator_key = existing_locator_key or payload.get('locator_key') or default_locator_key
        locator_definition = payload.get('locator_definition') or (_descriptor_from_candidate(locator_candidates[0], step) if locator_candidates else _heuristic_locator_definition(step))
        method_body = payload.get('method_body') or _build_method_body(step, locator_key)
        explanation = payload.get('explanation', 'LLM completed page method using existing locator catalog and live DOM candidates.')
    else:
        locator_key = default_locator_key
        locator_definition = _descriptor_from_candidate(locator_candidates[0], step) if locator_candidates else _heuristic_locator_definition(step)
        method_body = _build_method_body(step, locator_key)
        explanation = 'Deterministic page method generated and locator stored in pageObjects.'

    if not existing_locator_key:
        upsert_locator(locator_file, locator_key, locator_definition, comment=f'Generated for step: {step.raw_text}')
    if 'expect(' in method_body:
        ensure_expect_import(page_file)
    if existing_method:
        replace_method_body(page_file, existing_method.method_name, method_body)
        method_name = existing_method.method_name
    else:
        if step.action in {'fill', 'select'}:
            params = ['value']
        elif step.action == 'assert_text':
            params = ['expectedText']
        elif step.action == 'navigate':
            params = ['url']
        else:
            params = []
        append_method(page_file, method_name, params, method_body)
    return {
        'locator_key': existing_locator_key or locator_key,
        'locator_definition': locator_definition,
        'method_name': method_name,
        'method_body': method_body,
        'explanation': explanation,
        'locator_export_name': locator_export_name,
    }
