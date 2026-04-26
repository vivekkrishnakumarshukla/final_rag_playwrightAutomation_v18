from __future__ import annotations

from enterprise_rag_playwright.models.domain import DOMElement, LocatorCandidate


def rank_element_to_locators(element: DOMElement) -> list[LocatorCandidate]:
    candidates: list[LocatorCandidate] = []
    summary = element.to_dict()
    name_hint = element.accessible_name or element.text or element.label or element.aria_label or element.placeholder or element.title or element.value

    if element.element_id:
        candidates.append(LocatorCandidate(locator=f"#{element.element_id}", strategy='id', score=0.995 if element.interactive else 0.9, reason='Stable id selector from live DOM', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.test_id:
        selector = f"[data-testid='{element.test_id}'], [data-test='{element.test_id}'], [data-qa='{element.test_id}']"
        candidates.append(LocatorCandidate(locator=selector, strategy='testid', score=0.99 if element.interactive else 0.85, reason='Testing attribute chain from live DOM', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.name and element.interactive:
        candidates.append(LocatorCandidate(locator=f"[name='{element.name}']", strategy='name', score=0.985, reason='Form control name selector', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.label and element.interactive:
        candidates.append(LocatorCandidate(locator=f"label={element.label}", strategy='label', score=0.975, reason='Associated label for interactive control', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.placeholder and element.interactive:
        candidates.append(LocatorCandidate(locator=f"placeholder={element.placeholder}", strategy='placeholder', score=0.97, reason='Placeholder for form control', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.role and name_hint and element.interactive:
        candidates.append(LocatorCandidate(locator=f"role={element.role}[name~={name_hint}]", strategy='role', score=0.965, reason='Interactive control with accessible role and name', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.title and element.interactive:
        candidates.append(LocatorCandidate(locator=f"title={element.title}", strategy='title', score=0.95, reason='Title attribute for interactive control', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.text and element.role in {'button', 'link'}:
        candidates.append(LocatorCandidate(locator=f"text={element.text}", strategy='text', score=0.9, reason='Exact visible text for interactive element', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.css_path and (element.interactive or element.tag in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'label'}):
        candidates.append(LocatorCandidate(locator=element.css_path, strategy='css', score=0.7, reason='Computed CSS fallback', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.js_path:
        candidates.append(LocatorCandidate(locator=element.js_path, strategy='jsPath', score=0.65, reason='JavaScript query selector path fallback', element_text=element.text, page_url=element.url, element_summary=summary))
    if element.xpath and (element.interactive or element.tag in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'label'}):
        candidates.append(LocatorCandidate(locator=element.xpath, strategy='xpath', score=0.45, reason='XPath fallback of last resort', element_text=element.text, page_url=element.url, element_summary=summary))
    return sorted(candidates, key=lambda item: item.score, reverse=True)
