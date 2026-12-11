import { expect, test } from '@playwright/test';

const ADMIN = { username: 'e2e-admin', password: 'E2ePassword123' };

const PAGES = [
  { path: '/', heading: 'Dashboard' },
  { path: '/system', heading: 'System' },
  { path: '/network', heading: 'Network' },
  { path: '/dhcp', heading: 'DHCP management' },
  { path: '/dns', heading: 'DNS management' },
  { path: '/operations', heading: 'Operations & history' },
  { path: '/administration', heading: 'Administration' },
  { path: '/servers', heading: 'Servers' },
  { path: '/sessions', heading: 'Login History' },
  { path: '/wirerouter/dashboard', heading: 'WireRouter Overview' },
];

test.describe('smoke', () => {
  test('login, click through every page, no console errors', async ({ page }) => {
    const errors: string[] = [];
    page.on('console', (message) => {
      // Network log lines (401/502 from the missing agent) are expected here;
      // JavaScript errors and uncaught exceptions are not.
      if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) {
        errors.push(message.text());
      }
    });
    page.on('pageerror', (error) => errors.push(String(error)));

    await page.goto('/login');
    await page.getByLabel('Username').fill(ADMIN.username);
    await page.getByLabel('Password').fill(ADMIN.password);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();

    for (const { path, heading } of PAGES) {
      await page.goto(path);
      // Pages backed by the agent may show a graceful error instead of the
      // heading when no agent runs in this environment; both are acceptable,
      // a blank page or a crash is not.
      await expect(
        page.getByRole('heading', { name: heading }).first().or(page.locator('main').getByText(/did not respond|Failed to fetch|502|unavailable/i).first()),
      ).toBeVisible({ timeout: 15_000 });
    }

    // A 404 route keeps the SPA shell and shows the not-found page.
    await page.goto('/does-not-exist');
    await expect(page.getByRole('heading', { name: '404' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Back to dashboard' })).toBeVisible();

    expect(errors, `console errors: ${errors.join('\n')}`).toEqual([]);
  });

  test('wrong password shows an error and stays on the login page', async ({ page }) => {
    await page.goto('/login');
    await page.getByLabel('Username').fill(ADMIN.username);
    await page.getByLabel('Password').fill('wrong-password');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
  });
});
