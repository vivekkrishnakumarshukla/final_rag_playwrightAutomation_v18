const { test, expect } = require('../testFixtures/base.fixture');
const { LoginPage } = require('../pages/LoginPage');
const { DashboardPage } = require('../pages/DashboardPage');
const { CartPage } = require('../pages/CartPage');
const { CheckoutPage } = require('../pages/CheckoutPage');

test('login and new button', async ({ app }) => {
  const __page = app.page || app;
  const loginPage = new LoginPage(__page);
  const dashboardPage = new DashboardPage(__page);
  const cartPage = new CartPage(__page);
  const checkoutPage = new CheckoutPage(__page);

  await loginPage.open(process.env.BASE_URL || '/');
  await loginPage.enterUsername('standard_user');
  await loginPage.enterPassword('secret_sauce');
  await loginPage.clickLoginButton();
  //await dashboardPage.verifyProductsLabel();
  await dashboardPage.clickAddToCartButton();
  await dashboardPage.clickCartIcon();
  await cartPage.clickCheckoutButton();
  await checkoutPage.enterFirstName('Raja');
  await checkoutPage.enterLastName('Bhai');
  await checkoutPage.enterZipCode('10001');
  //await checkoutPage.clickContinueButton();
  await checkoutPage.clickContinue();
  await checkoutPage.clickFinish();
  await checkoutPage.clickBackHome();
});
