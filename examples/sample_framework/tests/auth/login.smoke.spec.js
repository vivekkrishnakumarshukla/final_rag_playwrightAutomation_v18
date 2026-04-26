const { test } = require('../../testFixtures/base.fixture');
const { LoginPage } = require('../../pages/LoginPage');
const { DashboardPage } = require('../../pages/DashboardPage');

test('manual smoke login', async ({ app }) => {
  const loginPage = new LoginPage(app.page);
  const dashboardPage = new DashboardPage(app.page);
  await loginPage.open(process.env.BASE_URL);
  await loginPage.enterUsername('standard_user');
  await loginPage.enterPassword('secret_sauce');
  await loginPage.clickLoginButton();
  await dashboardPage.verifyPageTitle('Products');
});
