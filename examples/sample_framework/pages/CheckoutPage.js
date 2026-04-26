const { expect } = require('@playwright/test');
const { checkoutPageLocators } = require('../pageObjects/CheckoutPage');

class CheckoutPage {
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
      if (item.kind === 'testid') return this.page.getByTestId(item.value);
      if (item.kind === 'jsPath') return this.page.locator(`xpath=//body`).evaluateHandle(() => null).then(() => this.page.locator(item.value));
      return this.page.locator(item.fallback || item.value || 'body');
    };

    if (!definition) return this.page.locator('body');

    if (definition.kind === 'chain' && Array.isArray(definition.candidates) && definition.candidates.length > 0) {
      return resolveSingle(definition.candidates[0]);
    }

    return resolveSingle(definition);
  }

  _resolveByKey(key) {
    return this._resolveDefinition(checkoutPageLocators[key]);
  }

  async enterFirstName(firstName) {
    await this._resolveByKey('firstNameInput').fill(firstName);
  }

  async enterLastName(lastName) {
    await this._resolveByKey('lastNameInput').fill(lastName);
  }

  async enterZipCode(zipCode) {
    await this._resolveByKey('postalCodeInput').fill(zipCode);
  }

  async clickContinue() {
    await this._resolveByKey('continueButton').click();
  }

  async clickFinish() {
    const finishButton = this._resolveByKey('finishButton');
    await finishButton.click();
  }

  async clickBackHome() {
    await this._resolveByKey('cancelButton').click();
  }
}

module.exports = { CheckoutPage };
