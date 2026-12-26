import { execFileSync } from 'node:child_process';
import { expect, type Page } from '@playwright/test';

export const PASSWORD = 'correct horse battery';

/** Runs the real command line to get an administrator's first password link. */
export function adminLink(email: string, name = 'Alex Admin'): string {
  const output = execFileSync('uv', ['run', 'candidatus', 'create-admin', email, name], {
    cwd: '../backend', env: { ...process.env, CANDIDATUS_ENV: 'test' }, encoding: 'utf8',
  });
  return /http\S+/.exec(output)?.[0] ?? '';
}

/** Chooses a password with a link, and checks it signs in. */
export async function join(page: Page, link: string): Promise<void> {
  await page.goto(link);
  await page.getByLabel('New password').fill(PASSWORD);
  await page.getByLabel('Repeat it').fill(PASSWORD);
  await page.getByRole('button', { name: 'Save and sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
}

/** Fails if the page is wider than the screen. */
export async function fits(page: Page): Promise<void> {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(extra).toBeLessThanOrEqual(0);
}

export const shot = (page: Page, name: string) => page.screenshot({ path: `test-results/screens/${name}.png`, fullPage: true });
