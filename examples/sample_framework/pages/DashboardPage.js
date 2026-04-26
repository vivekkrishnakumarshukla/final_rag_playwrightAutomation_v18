const { expect } = require('@playwright/test');
const { dashboardPageLocators } = require('../pageObjects/DashboardPage');

class DashboardPage {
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
      if (item.kind === 'testid') return this.page.locator(item.fallback || `[data-testid="${item.value}"]`);
      return this.page.locator(item.fallback || item.value || 'body');
    };

    if (!definition) return this.page.locator('body');

    if (definition.kind === 'chain' && Array.isArray(definition.candidates) && definition.candidates.length > 0) {
      return resolveSingle(definition.candidates[0]);
    }

    return resolveSingle(definition);
  }

  _resolveByKey(key) {
    return this._resolveDefinition(dashboardPageLocators[key]);
  }

  async verifyPageTitle(expectedText) {
    const dashboardTitle = this._resolveByKey('dashboardTitle');
    await expect(dashboardTitle).toContainText(expectedText);
  }

  async verifyProductsLabel(expectedText) {
    const productsLabel = this._resolveByKey('productsLabel');
    await expect(productsLabel).toContainText(expectedText);
  }

  async clickAddToCartButton() {
    const addToCartButton = this._resolveByKey('addToCartButtonForButton');
    await addToCartButton.click();
  }

  async clickCartIcon() {
    const cartIcon = this._resolveByKey('shoppingCartIconButtonButton');
    await cartIcon.click();
  }

  async verifyDashboardTitleUsingAssertions(expectedText) {
    const dashboardTitle = this._resolveByKey('dashboardTitle');
    await expect(dashboardTitle).toContainText(expectedText);
  }
}

module.exports = { DashboardPage };
