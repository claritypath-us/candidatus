import { execFileSync } from 'node:child_process';
import { expect, type Page } from '@playwright/test';

/** Where the tests put their stand-ins for the AI model and Google; also in config/test.yml. */
export const FAKES = Number(process.env.CANDIDATUS_E2E_FAKES_PORT ?? 8023);

/** Runs the app's real command line and returns the sign-in link it prints. */
function command(...words: string[]): string {
  const output = execFileSync('uv', ['run', 'candidatus', ...words], {
    cwd: '../backend', env: { ...process.env, CANDIDATUS_ENV: 'test' }, encoding: 'utf8',
  });
  return /http\S+/.exec(output)?.[0] ?? '';
}

/** Makes an administrator and their first sign-in link. */
export const adminLink = (email: string, name = 'Alex Admin'): string => command('create-admin', email, name);

/** Makes a sign-in link for someone who was invited. */
export const signInLink = (email: string): string => command('sign-in-link', email);

/** Signs in with a link, and checks that it works. */
export async function join(page: Page, link: string): Promise<void> {
  await page.goto(link);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
}

/** Fails if the page is wider than the screen. */
export async function fits(page: Page): Promise<void> {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(extra).toBeLessThanOrEqual(0);
}

export const shot = (page: Page, name: string) => page.screenshot({ path: `test-results/screens/${name}.png`, fullPage: true });
