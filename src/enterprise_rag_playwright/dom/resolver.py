from __future__ import annotations

import re

from enterprise_rag_playwright.dom.locator_ranker import rank_element_to_locators
from enterprise_rag_playwright.models.domain import LocatorCandidate, RouteSnapshot, StepAction


def _terms(text: str) -> set[str]:
    return {token for token in re.findall(r"[A-Za-z0-9]+", (text or '').lower()) if len(token) > 1}


def _score_overlap(step_terms: set[str], haystack: str) -> int:
    hay_terms = _terms(haystack)
    return len(step_terms & hay_terms)


def _page_hint_boost(step: StepAction, snapshot: RouteSnapshot) -> int:
    hint = (step.page_hint or '').strip().lower()
    if not hint:
        return 0
    return 3 if hint in snapshot.url.lower() or hint in snapshot.title.lower() else 0


def _action_allows(step: StepAction, element) -> bool:
    action = (step.action or '').lower()
    if action == 'fill':
        return element.tag in {'input', 'textarea'} or element.role == 'textbox'
    if action == 'select':
        return element.tag == 'select' or element.role == 'combobox'
    if action == 'click':
        return element.interactive
    return True


def resolve_locator_candidates(step: StepAction, snapshots: list[RouteSnapshot], top_k: int = 5) -> list[LocatorCandidate]:
    step_terms = _terms(' '.join(filter(None, [step.raw_text, step.target, step.expected, step.page_hint])))
    ranked: list[LocatorCandidate] = []

    for snap in snapshots:
        page_boost = _page_hint_boost(step, snap)
        for element in snap.elements:
            if not element.visible or not _action_allows(step, element):
                continue
            haystack = ' '.join([
                element.accessible_name,
                element.label,
                element.aria_label,
                element.placeholder,
                element.title,
                element.text,
                element.direct_text,
                element.element_id,
                element.name,
                element.test_id,
                ' '.join(element.options),
                snap.title,
                snap.url,
                element.outer_html,
            ]).lower()
            overlap = _score_overlap(step_terms, haystack)
            if overlap == 0:
                continue
            exact_target = (step.target or '').strip().lower()
            exact_name_match = exact_target and exact_target in {
                (element.accessible_name or '').lower(),
                (element.label or '').lower(),
                (element.aria_label or '').lower(),
                (element.placeholder or '').lower(),
                (element.text or '').lower(),
                (element.element_id or '').lower(),
                (element.name or '').lower(),
                (element.test_id or '').lower(),
            }
            for candidate in rank_element_to_locators(element):
                bonus = min(0.45, overlap * 0.05) + (page_boost * 0.05)
                if element.interactive:
                    bonus += 0.1
                if exact_name_match:
                    bonus += 0.25
                if candidate.strategy in {'id', 'testid', 'name'}:
                    bonus += 0.15
                if step.action == 'click' and element.role == 'button':
                    bonus += 0.08
                if step.action == 'fill' and (element.input_type in {'text', 'password', 'email', 'search'} or element.role == 'textbox'):
                    bonus += 0.1
                if element.containerish:
                    bonus -= 0.3
                candidate.score = round(candidate.score + bonus, 4)
                candidate.reason = f"{candidate.reason}; semantic_overlap={overlap}; page_boost={page_boost}; exact_name_match={bool(exact_name_match)}"
                ranked.append(candidate)

    ranked.sort(key=lambda item: item.score, reverse=True)
    deduped: list[LocatorCandidate] = []
    seen = set()
    for item in ranked:
        fingerprint = (item.strategy, item.locator, item.page_url)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        deduped.append(item)
        if len(deduped) >= top_k:
            break
    return deduped
