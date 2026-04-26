from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

import orjson

from enterprise_rag_playwright.framework.page_catalog import existing_page_classes, group_snapshots_by_page_class, page_object_file_for_class
from enterprise_rag_playwright.framework.parser import parse_locator_definitions
from enterprise_rag_playwright.framework.patcher import append_locator, ensure_locator_file
from enterprise_rag_playwright.models.domain import DOMElement, FrameworkManifest, RouteSnapshot


def _clean_text(text: str, limit: int = 80) -> str:
    value = re.sub(r'\s+', ' ', text or '').strip()
    return value[:limit]


def _actionable(element: DOMElement) -> bool:
    return element.visible and (element.interactive or element.tag in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'label'}) and not element.containerish


def _element_base_name(element: DOMElement) -> str:
    for candidate in [element.element_id, element.test_id, element.name, element.accessible_name, element.label, element.aria_label, element.placeholder, element.title, element.direct_text, element.text]:
        value = _clean_text(candidate)
        if value:
            return value
    return f"{element.tag}_{element.role or 'element'}"


def _to_camel(text: str) -> str:
    tokens = re.findall(r'[A-Za-z0-9]+', text)
    if not tokens:
        return 'generatedLocator'
    head, *tail = tokens[:6]
    return head[:1].lower() + head[1:] + ''.join(token[:1].upper() + token[1:] for token in tail)


def _locator_suffix(element: DOMElement) -> str:
    if element.tag == 'button' or element.role == 'button':
        return 'Button'
    if element.tag == 'a' or element.role == 'link':
        return 'Link'
    if element.tag == 'select' or element.role == 'combobox':
        return 'Select'
    if element.input_type == 'checkbox' or element.role == 'checkbox':
        return 'Checkbox'
    if element.tag == 'textarea':
        return 'Textarea'
    if element.tag == 'input':
        return 'Input'
    if element.tag in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}:
        return 'Heading'
    return 'Locator'


def _build_chain(element: DOMElement) -> dict:
    candidates: list[dict] = []
    name_hint = element.accessible_name or element.label or element.aria_label or element.placeholder or element.title or element.text or element.value
    if element.element_id:
        candidates.append({'kind': 'selector', 'value': f"#{element.element_id}"})
    if element.test_id:
        selector = f"[data-testid='{element.test_id}'], [data-test='{element.test_id}'], [data-qa='{element.test_id}']"
        candidates.append({'kind': 'selector', 'value': selector})
        candidates.append({'kind': 'testid', 'value': element.test_id, 'fallback': selector})
    if element.name and element.interactive:
        candidates.append({'kind': 'selector', 'value': f"[name='{element.name}']"})
    if element.label and element.interactive:
        candidates.append({'kind': 'label', 'value': element.label})
    if element.placeholder and element.interactive:
        candidates.append({'kind': 'placeholder', 'value': element.placeholder})
    if element.title and element.interactive:
        candidates.append({'kind': 'title', 'value': element.title})
    if element.role and name_hint and element.interactive:
        candidates.append({'kind': 'role', 'role': element.role, 'options': {'name': name_hint}})
    if element.text and element.role in {'button', 'link'}:
        candidates.append({'kind': 'text', 'value': element.text, 'options': {'exact': True}})
    if element.css_path:
        candidates.append({'kind': 'selector', 'value': element.css_path})
    if element.js_path:
        candidates.append({'kind': 'jsPath', 'value': element.js_path})
    if element.xpath:
        candidates.append({'kind': 'selector', 'value': f"xpath={element.xpath}"})
    if not candidates:
        candidates.append({'kind': 'selector', 'value': 'body'})
    return {'kind': 'chain', 'candidates': candidates}


def _primary_strategy(element: DOMElement) -> str:
    if element.element_id:
        return 'id'
    if element.test_id:
        return 'testid'
    if element.name and element.interactive:
        return 'name'
    if element.label and element.interactive:
        return 'label'
    if element.placeholder and element.interactive:
        return 'placeholder'
    if element.role and element.interactive:
        return 'role'
    if element.css_path:
        return 'css'
    if element.xpath:
        return 'xpath'
    return 'none'


def _route_weight(snapshot: RouteSnapshot) -> int:
    path_depth = len([part for part in snapshot.url.split('/') if part])
    return path_depth + len(snapshot.elements)


def _dedupe_elements(elements: Iterable[tuple[RouteSnapshot, DOMElement]]) -> list[tuple[RouteSnapshot, DOMElement]]:
    seen: set[tuple[str, str, str, str]] = set()
    result: list[tuple[RouteSnapshot, DOMElement]] = []
    for snapshot, element in sorted(elements, key=lambda item: _route_weight(item[0]), reverse=True):
        fingerprint = (
            _clean_text(element.element_id or element.name or element.test_id),
            _clean_text(element.accessible_name or element.text),
            _clean_text(element.label or element.aria_label),
            _clean_text(element.placeholder),
        )
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        result.append((snapshot, element))
    return result


def materialize_page_catalogs(framework_dir: Path, manifest: FrameworkManifest, snapshots: list[RouteSnapshot], report_dir: Path | None = None) -> list[dict]:
    grouped = group_snapshots_by_page_class(snapshots, manifest=manifest, existing_only=True)
    decisions: list[dict] = []
    existing_classes = set(existing_page_classes(manifest))
    for class_name, page_snapshots in grouped.items():
        if class_name not in existing_classes:
            decisions.append({'page_class': class_name, 'status': 'skipped_unmapped_existing_page'})
            continue
        locator_file = page_object_file_for_class(framework_dir, manifest, class_name)
        if not locator_file.exists():
            decisions.append({'page_class': class_name, 'locator_file': str(locator_file), 'status': 'skipped_missing_locator_file'})
            continue
        ensure_locator_file(locator_file)
        existing_keys = {item.key for item in parse_locator_definitions(locator_file)}
        used_keys = set(existing_keys)
        flattened = [(snapshot, element) for snapshot in page_snapshots for element in snapshot.elements if _actionable(element)]
        for snapshot, element in _dedupe_elements(flattened):
            definition = _build_chain(element)
            strategy = _primary_strategy(element)
            key = _to_camel(_element_base_name(element)) + _locator_suffix(element)
            original_key = key
            counter = 2
            while key in used_keys:
                key = f'{original_key}{counter}'
                counter += 1
            used_keys.add(key)
            comment = ' | '.join(item for item in [snapshot.title or class_name, snapshot.url, f'strategy={strategy}', _clean_text(element.accessible_name or element.text or element.label or element.aria_label or element.placeholder or element.name), _clean_text(element.outer_html, 200)] if item)
            append_locator(locator_file, key, definition, comment=comment)
            decisions.append({
                'page_class': class_name,
                'locator_file': str(locator_file),
                'locator_key': key,
                'locator_definition': definition,
                'strategy': strategy,
                'url': snapshot.url,
                'tag': element.tag,
                'role': element.role,
                'status': 'materialized',
            })
    if report_dir:
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / 'page_catalog_report.json').write_bytes(orjson.dumps(decisions, option=orjson.OPT_INDENT_2))
    return decisions
