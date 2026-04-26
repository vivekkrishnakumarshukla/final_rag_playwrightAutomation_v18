const { expect } = require('@playwright/test');
const { loginPageLocators } = require('../pageObjects/LoginPage');

class LoginPage {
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
      if (item.kind === 'testid') {
        const fallback = item.fallback || `[data-testid="${item.value}"], [data-test="${item.value}"], [data-qa="${item.value}"]`;
        return this.page.locator(fallback);
      }
      return this.page.locator(item.fallback || item.value || 'body');
    };

    if (!definition) return this.page.locator('body');

    if (definition.kind === 'chain' && Array.isArray(definition.candidates)) {
      for (const candidate of definition.candidates) {
        const locator = resolveSingle(candidate);
        if (locator) return locator;
      }
      return this.page.locator('body');
    }

    return resolveSingle(definition);
  }

  _resolveByKey(key) {
    return this._resolveDefinition(loginPageLocators[key]);
  }

  async open(url) {
    await this.page.goto(url);
  }

  async openApplication(url) {
    await this.page.goto(url);
  }

  async enterUsername(value) {
    await this._resolveByKey('usernameInputFieldInput').fill(value);
  }

  async enterPassword(value) {
    await this._resolveByKey('passwordInputFieldInput').fill(value);
  }

  async clickLoginButton() {
    await this._resolveByKey('loginButtonButton').click();
  }
}

module.exports = { LoginPage };
