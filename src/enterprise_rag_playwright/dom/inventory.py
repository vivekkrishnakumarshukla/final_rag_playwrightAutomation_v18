from __future__ import annotations

from typing import List

from enterprise_rag_playwright.models.domain import DOMElement, RouteSnapshot

EXTRACT_SCRIPT = r"""
() => {
  function cssPath(el) {
    if (!(el instanceof Element)) return '';
    const parts = [];
    let depth = 0;
    while (el && el.nodeType === Node.ELEMENT_NODE && depth < 8) {
      let selector = el.nodeName.toLowerCase();
      if (el.id) {
        selector += `#${el.id}`;
        parts.unshift(selector);
        break;
      }
      const dataTest = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa');
      if (dataTest) {
        selector += `[data-testid="${dataTest}"]`;
        parts.unshift(selector);
        break;
      }
      let sibling = el;
      let nth = 1;
      while ((sibling = sibling.previousElementSibling)) {
        if (sibling.nodeName.toLowerCase() === el.nodeName.toLowerCase()) nth++;
      }
      selector += `:nth-of-type(${nth})`;
      parts.unshift(selector);
      el = el.parentElement;
      depth += 1;
    }
    return parts.join(' > ');
  }

  function jsPath(el) {
    if (!(el instanceof Element)) return '';
    if (el.id) return `document.querySelector("#${CSS.escape(el.id)}")`;
    const dataTest = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa');
    if (dataTest) return `document.querySelector('[data-testid="${dataTest}"], [data-test="${dataTest}"], [data-qa="${dataTest}"]')`;
    const path = cssPath(el);
    return path ? `document.querySelector(${JSON.stringify(path)})` : '';
  }

  function xpath(el) {
    if (!(el instanceof Element)) return '';
    const parts = [];
    while (el && el.nodeType === Node.ELEMENT_NODE) {
      let ix = 1;
      let sib = el.previousSibling;
      while (sib) {
        if (sib.nodeType === Node.ELEMENT_NODE && sib.nodeName === el.nodeName) ix++;
        sib = sib.previousSibling;
      }
      parts.unshift(`${el.nodeName.toLowerCase()}[${ix}]`);
      if (el.id) {
        parts.unshift(`*[@id="${el.id}"]`);
        return '//' + parts.join('/');
      }
      el = el.parentNode;
    }
    return '/' + parts.join('/');
  }

  function inferredRole(el) {
    const explicit = el.getAttribute('role');
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    if (tag === 'button') return 'button';
    if (tag === 'a' && el.getAttribute('href')) return 'link';
    if (tag === 'input') {
      const type = (el.getAttribute('type') || 'text').toLowerCase();
      if (['submit', 'button', 'reset'].includes(type)) return 'button';
      if (type === 'checkbox') return 'checkbox';
      if (type === 'radio') return 'radio';
      return 'textbox';
    }
    if (tag === 'select') return 'combobox';
    if (tag === 'textarea') return 'textbox';
    return '';
  }

  function isInteractive(el, role) {
    const tag = el.tagName.toLowerCase();
    if (['button', 'input', 'select', 'textarea'].includes(tag)) return true;
    if (tag === 'a' && !!el.getAttribute('href')) return true;
    if (role && ['button', 'link', 'textbox', 'combobox', 'checkbox', 'radio', 'tab', 'menuitem', 'option'].includes(role)) return true;
    if (el.hasAttribute('contenteditable')) return true;
    if (typeof el.onclick === 'function') return true;
    if (el.getAttribute('tabindex') && el.getAttribute('tabindex') !== '-1') return true;
    return false;
  }

  function directText(el) {
    const chunks = [];
    for (const node of Array.from(el.childNodes)) {
      if (node.nodeType === Node.TEXT_NODE) chunks.push((node.textContent || '').trim());
    }
    return chunks.join(' ').replace(/\s+/g, ' ').trim();
  }

  function visible(el) {
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }

  function labelText(el) {
    if (el.labels && el.labels.length) {
      return Array.from(el.labels).map(x => (x.innerText || x.textContent || '').trim()).join(' ').trim();
    }
    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      return labelledBy.split(/\s+/).map(id => {
        const ref = document.getElementById(id);
        return ref ? ((ref.innerText || ref.textContent || '').trim()) : '';
      }).filter(Boolean).join(' ').trim();
    }
    return '';
  }

  function accessibleName(el, role, label, text, value) {
    return (
      el.getAttribute('aria-label') ||
      label ||
      el.getAttribute('placeholder') ||
      el.getAttribute('title') ||
      text ||
      value ||
      el.getAttribute('name') ||
      el.id ||
      ''
    ).trim();
  }

  function isContainerish(el, interactive, tag) {
    return !interactive && ['div', 'span', 'section', 'article', 'main', 'header', 'footer', 'form', 'ul', 'ol'].includes(tag) &&
      el.querySelector('button, input, select, textarea, a[href], [role="button"], [role="link"], [role="textbox"], [role="combobox"], [role="checkbox"], [role="radio"]');
  }

  const selector = [
    'input', 'textarea', 'select', 'button', 'a[href]', 'label',
    '[role]', '[data-testid]', '[data-test]', '[data-qa]',
    '[aria-label]', '[placeholder]', '[id]', '[name]', '[title]',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6'
  ].join(', ');

  const nodes = Array.from(document.querySelectorAll(selector));
  const output = [];
  for (const el of nodes) {
    const tag = el.tagName.toLowerCase();
    const role = inferredRole(el);
    const interactive = isInteractive(el, role);
    const containerish = isContainerish(el, interactive, tag);
    if (containerish) continue;
    const label = labelText(el);
    const rawText = ((el.innerText || el.textContent || '') || '').trim().replace(/\s+/g, ' ');
    const direct = directText(el);
    const inputValue = (typeof el.value === 'string' ? el.value : '') || '';
    const displayText = rawText || inputValue;
    const accName = accessibleName(el, role, label, direct || rawText, inputValue);
    const testId = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa') || '';
    const options = tag === 'select'
      ? Array.from(el.options).map(o => (o.textContent || '').trim()).filter(Boolean)
      : [];
    if (!visible(el)) continue;
    output.push({
      tag,
      role,
      text: displayText.slice(0, 160),
      label,
      placeholder: el.getAttribute('placeholder') || '',
      input_type: el.getAttribute('type') || '',
      test_id: testId,
      element_id: el.id || '',
      name: el.getAttribute('name') || '',
      css_path: cssPath(el),
      href: el.getAttribute('href') || '',
      value: inputValue,
      options,
      frame_path: 'main',
      visible: true,
      url: window.location.href,
      aria_label: el.getAttribute('aria-label') || '',
      title: el.getAttribute('title') || '',
      xpath: xpath(el),
      accessible_name: accName.slice(0, 160),
      direct_text: direct.slice(0, 160),
      interactive,
      containerish,
      outer_html: (el.outerHTML || '').slice(0, 1200),
      js_path: jsPath(el),
    });
  }
  return output.slice(0, 2000);
}
"""


async def snapshot_page(page, current_url: str, max_elements: int) -> RouteSnapshot:
    title = await page.title()
    raw_elements = await page.evaluate(EXTRACT_SCRIPT)
    elements: List[DOMElement] = [DOMElement(**item) for item in raw_elements[:max_elements]]
    links = [item.href for item in elements if item.href and (item.href.startswith('/') or item.href.startswith('http'))]
    return RouteSnapshot(url=current_url, title=title, discovered_links=links, elements=elements)
