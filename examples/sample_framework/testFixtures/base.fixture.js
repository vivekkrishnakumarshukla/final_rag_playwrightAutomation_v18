const { test: base, expect } = require('@playwright/test');

const test = base.extend({
  app: async ({ page, context }, use) => {
    await use({ page, context });
  },
});

module.exports = { test, expect };

//const base = require('@playwright/test');

//exports.test = base.test.extend({
//  app: async ({ page }, use) => {
//    await use(page);
//  }
//});

//exports.expect = base.expect;
