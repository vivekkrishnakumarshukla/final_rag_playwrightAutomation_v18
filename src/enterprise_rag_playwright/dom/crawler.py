from __future__ import annotations

from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse
import re

import orjson
from playwright.async_api import async_playwright

from enterprise_rag_playwright.logging_utils import get_logger
from enterprise_rag_playwright.models.domain import DOMElement, RouteSnapshot
from enterprise_rag_playwright.dom.inventory import snapshot_page

logger = get_logger(__name__)
NAVIGATION_PATTERNS = re.compile(r"cart|checkout|review|finish|continue|next|submit|menu|details|backpack|inventory|products?", re.I)


async def _safe_wait(page, timeout_ms: int) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 8000))
    except Exception:
        return


async def _execute_click_plan(page, current_url: str, click_plan: list[dict] | None, timeout_ms: int) -> None:
    if not click_plan:
        return
    for plan in click_plan:
        url_pattern = str(plan.get("url_pattern", "")).strip()
        if url_pattern and url_pattern not in current_url:
            continue
        for action in plan.get("actions", []):
            kind = action.get("type", "click")
            locator = action.get("locator", "")
            value = action.get("value", "")
            timeout = int(action.get("timeout_ms", timeout_ms))
            try:
                if kind == "click" and locator:
                    await page.locator(locator).first.click(timeout=timeout)
                elif kind == "fill" and locator:
                    await page.locator(locator).first.fill(str(value), timeout=timeout)
                elif kind == "hover" and locator:
                    await page.locator(locator).first.hover(timeout=timeout)
                elif kind == "press" and locator:
                    await page.locator(locator).first.press(str(value), timeout=timeout)
                elif kind == "wait_for" and locator:
                    await page.locator(locator).first.wait_for(timeout=timeout)
                elif kind == "sleep":
                    await page.wait_for_timeout(int(value or 1000))
                await _safe_wait(page, timeout)
            except Exception as exc:
                logger.warning("Click plan action failed on %s: %s", current_url, exc)


def _nav_label(element: DOMElement) -> str:
    return " ".join(filter(None, [element.accessible_name, element.label, element.aria_label, element.text, element.title, element.element_id, element.name, element.test_id]))


def _explorable_controls(snapshot: RouteSnapshot) -> list[DOMElement]:
    controls: list[DOMElement] = []
    for element in snapshot.elements:
        if not element.visible or not element.interactive:
            continue
        if element.href:
            continue
        label = _nav_label(element)
        if not label:
            continue
        if NAVIGATION_PATTERNS.search(label):
            controls.append(element)
    return controls[:12]


def _selector_for_element(element: DOMElement) -> str:
    if element.element_id:
        return f"#{element.element_id}"
    if element.test_id:
        return f"[data-testid='{element.test_id}'], [data-test='{element.test_id}'], [data-qa='{element.test_id}']"
    if element.name:
        return f"[name='{element.name}']"
    if element.css_path:
        return element.css_path
    if element.xpath:
        return f"xpath={element.xpath}"
    return ''


async def crawl_same_origin(
    base_url: str,
    storage_state: str | None,
    max_pages: int,
    max_elements_per_page: int,
    timeout_ms: int,
    seed_urls: list[str] | None = None,
    click_plan: list[dict] | None = None,
) -> list[RouteSnapshot]:
    parsed = urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    queue = deque([base_url, *(seed_urls or [])])
    visited: set[str] = set()
    explored_actions: set[tuple[str, str]] = set()
    snapshots: list[RouteSnapshot] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context_kwargs = {}
        if storage_state:
            context_kwargs["storage_state"] = storage_state
        context = await browser.new_context(**context_kwargs)
        page = await context.new_page()
        page.set_default_timeout(timeout_ms)

        while queue and len(visited) < max_pages:
            url = queue.popleft()
            if url in visited:
                continue
            visited.add(url)
            try:
                logger.info("Scanning route: %s", url)
                await page.goto(url, wait_until="domcontentloaded")
                await _safe_wait(page, timeout_ms)
                await _execute_click_plan(page, page.url, click_plan, timeout_ms)
                snap = await snapshot_page(page, page.url, max_elements_per_page)
                snapshots.append(snap)

                for href in snap.discovered_links:
                    next_url = urljoin(origin, href)
                    if next_url.startswith(origin) and next_url not in visited:
                        queue.append(next_url)

                for element in _explorable_controls(snap):
                    selector = _selector_for_element(element)
                    if not selector:
                        continue
                    action_key = (snap.url, selector)
                    if action_key in explored_actions:
                        continue
                    explored_actions.add(action_key)
                    try:
                        await page.goto(snap.url, wait_until="domcontentloaded")
                        await _safe_wait(page, timeout_ms)
                        await page.locator(selector).first.click(timeout=min(timeout_ms, 7000))
                        await _safe_wait(page, timeout_ms)
                        if page.url.startswith(origin) and page.url not in visited:
                            queue.append(page.url)
                    except Exception as exc:
                        logger.debug("Exploration click failed on %s via %s: %s", snap.url, selector, exc)
            except Exception as exc:
                logger.warning("Failed to scan route %s: %s", url, exc)

        await context.close()
        await browser.close()
    return snapshots


def save_dom_inventory(snapshots, workspace_dir: Path) -> Path:
    target = workspace_dir / "dom" / "dom_inventory.json"
    target.write_bytes(orjson.dumps([s.to_dict() for s in snapshots], option=orjson.OPT_INDENT_2))
    return target


def load_dom_inventory(workspace_dir: Path) -> list[RouteSnapshot]:
    path = workspace_dir / "dom" / "dom_inventory.json"
    if not path.exists():
        return []
    payload = orjson.loads(path.read_bytes())
    snapshots: list[RouteSnapshot] = []
    for snap in payload:
        elements = [DOMElement(**element) for element in snap.get("elements", [])]
        snapshots.append(RouteSnapshot(url=snap["url"], title=snap.get("title", ""), discovered_links=snap.get("discovered_links", []), elements=elements))
    return snapshots
