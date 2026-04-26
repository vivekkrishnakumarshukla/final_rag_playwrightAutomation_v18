const { expect } = require('@playwright/test');
const { cartPageLocators } = require('../pageObjects/CartPage');

class CartPage {
  constructor(page) {
    this.page = page;
  }

  _resolveDefinition(definition) {
    const resolveSingle = (item) => {
      if (!item) return this.page.locator('body');
      if (typeof item === 'string') return this.page.locator(item);
      if (item.kind === 'selector') return this.page.locator(item.value || 'body');
      if (item.kind === 'role') return this.page.getByRole(item.role, item.options || {});
      if (item.kind === 'label') return this.page.getByLabel(item.value);
      if (item.kind === 'placeholder') return this.page.getByPlaceholder(item.value);
      if (item.kind === 'text') return this.page.getByText(item.value, item.options || {});
      if (item.kind === 'title') return this.page.getByTitle(item.value, item.options || {});
      if (item.kind === 'testid') return this.page.locator(item.fallback || `[data-testid="${item.value}"], [data-test="${item.value}"], [data-qa="${item.value}"]`);
      if (item.kind === 'jsPath') return this.page.locator(item.value || 'body');
      if (item.kind === 'xpath') return this.page.locator(item.value || 'body');
      return this.page.locator(item.fallback || item.value || 'body');
    };

    if (!definition) return this.page.locator('body');
    if (definition.kind === 'chain' && Array.isArray(definition.candidates) && definition.candidates.length > 0) {
      return resolveSingle(definition.candidates[0]);
    }
    return resolveSingle(definition);
  }

  _resolveByKey(key) {
    return this._resolveDefinition(cartPageLocators[key]);
  }

  async verifyPageTitle(expectedText) {
    const titleLocator = this._resolveByKey('item4TitleLinkLink');
    await expect(titleLocator).toHaveText(expectedText);
  }

  async clickCheckoutButton() {
    const checkoutButton = this._resolveByKey('checkoutButton');
    await checkoutButton.click();
  }

  async clickContinueShoppingButton() {
    const continueShoppingButton = this._resolveByKey('continueShoppingButton');
    await continueShoppingButton.click();
  }

  async clickOutButton() {
    const checkoutButton = this._resolveByKey('checkoutButton');
    await checkoutButton.click();
  }
}

module.exports = { CartPage };
