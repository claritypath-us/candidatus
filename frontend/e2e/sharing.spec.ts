import { createServer, type Server } from 'node:http';
import { expect, test, type Page } from '@playwright/test';
import { adminLink, fits, join, shot } from './helpers';

/** What the AI answers to the question in this test. */
const ANSWER = {
  title: 'CFO', employer: null, location: null, education: null, min_years: null, board: false, ma: false,
  industries: [], functions: [], leadership: [], executive_levels: [], about: 'took a company public',
};

/** Stands in for Google and for the AI, on the addresses set in config/test.yml and server.zsh. */
let server: Server;
let account = 'stranger@gmail.com';
test.beforeAll(async () => {
  let nonce = '';
  server = createServer((request, reply) => {
    const url = new URL(request.url ?? '/', 'http://127.0.0.1:8023');
    if (url.pathname === '/google/authorize') {
      nonce = url.searchParams.get('nonce') ?? '';
      const back = new URL(url.searchParams.get('redirect_uri') ?? '');
      back.search = new URLSearchParams({ code: 'once', state: url.searchParams.get('state') ?? '' }).toString();
      reply.writeHead(302, { Location: back.toString() }).end();
      return;
    }
    request.resume().on('end', () => {
      reply.setHeader('Content-Type', 'application/json');
      if (url.pathname.endsWith('/models')) { reply.end(JSON.stringify({ data: [{ id: 'x' }] })); return; }
      if (url.pathname === '/google/token') {
        const claims = { iss: 'https://accounts.google.com', aud: 'e2e', exp: Date.now() / 1000 + 600, sub: account, email: account, email_verified: true, nonce };
        reply.end(JSON.stringify({ id_token: `x.${Buffer.from(JSON.stringify(claims)).toString('base64url')}.x` }));
        return;
      }
      reply.end(JSON.stringify({
        id: 'x', object: 'chat.completion', created: 1, model: 'x', usage: { prompt_tokens: 9, completion_tokens: 9, total_tokens: 18 },
        choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: JSON.stringify(ANSWER) } }],
      }));
    });
  });
  await new Promise<void>((done) => server.listen(8023, '127.0.0.1', done));
});
test.afterAll(() => { server.close(); });

/** Adds a candidate by hand. */
async function add(page: Page, first: string, employer: string, summary: string): Promise<void> {
  await page.goto('#/new/by-hand');
  await page.getByLabel('First name').fill(first);
  await page.getByLabel('Last name').fill('Quill');
  await page.getByLabel('Current title').fill('Chief Financial Officer');
  await page.getByLabel('Current employer').fill(employer);
  await page.getByLabel('Summary').fill(summary);
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByRole('heading', { name: `${first} Quill` })).toBeVisible();
}

test('people sign in with Google, share candidates and find them', async ({ page, browser }) => {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(error.message));
  await join(page, adminLink('owner@example.com', 'Ada Admin'));

  // Only an invited Google account gets in.
  const sam = await (await browser.newContext()).newPage();
  sam.on('pageerror', (error) => problems.push(error.message));
  await sam.goto('./');
  await sam.getByRole('link', { name: 'Sign in with Google' }).click();
  await expect(sam.getByRole('alert')).toContainText('has not been invited');
  await shot(sam, '30-not-invited');
  await page.goto('#/settings');
  await page.getByRole('button', { name: 'Invite someone' }).click();
  await page.getByLabel('Name', { exact: true }).fill('Sam Sharer');
  await page.getByLabel('Gmail or Google Workspace address').fill('Sam.Sharer@gmail.com');
  await page.getByRole('button', { name: 'Invite', exact: true }).click();
  await expect(page.getByText('sam.sharer@gmail.com, has not used Google')).toBeVisible();
  account = 'sam.sharer@gmail.com';
  await sam.getByRole('link', { name: 'Sign in with Google' }).click();
  await expect(sam.getByRole('heading', { name: 'Dashboard' })).toBeVisible();

  // Private until shared: first to look at, then to edit.
  await add(sam, 'Nora', 'Quill Labs', 'Took a biotech company public in 2019.');
  await page.goto('#/candidates?q=quill');
  await expect(page.getByText('Nobody matches.')).toBeVisible();
  await sam.getByLabel('Who can open this').selectOption('view');
  await shot(sam, '31-share');
  await sam.getByRole('dialog').getByRole('button', { name: 'Share' }).click();
  await expect(sam.getByLabel('Who can open this')).toHaveValue('view');
  await page.reload();
  await page.getByRole('link', { name: 'Nora Quill' }).click();
  await expect(page.getByRole('heading', { name: 'Nora Quill' })).toBeVisible();
  await expect(page.getByText('You can look, but not edit.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Edit profile' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Archive', exact: true })).toHaveCount(0);
  await shot(page, '32-view-only');
  await sam.getByLabel('Who can open this').selectOption('edit');
  await expect(sam.getByText('look at and edit this profile now')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('link', { name: 'Edit profile' })).toBeVisible();

  // Search shows why someone was found, explains mistakes, and can be saved.
  await page.goto('#/candidates');
  const box = page.getByRole('searchbox');
  await box.fill('(biotech OR zebra) AND public');
  await expect(page.locator('mark', { hasText: 'biotech' })).toBeVisible();
  await box.fill('(biotech');
  await expect(page.getByRole('alert')).toContainText('There is a ( without a )');
  await box.fill('quill');
  await page.getByRole('button', { name: 'Save this search' }).click();
  await page.getByRole('dialog').getByLabel('Name').fill('Quills');
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('button', { name: 'Quills', exact: true })).toBeVisible();
  await sam.goto('#/settings');
  await sam.getByLabel('Who can open them').selectOption('view');
  await expect(sam.getByText('Saved.')).toBeVisible();
  await add(sam, 'Ned', 'Quill Laboratories', 'Runs a plant.');
  await expect(sam.getByLabel('Who can open this')).toHaveValue('view');
  await page.goto('#/candidates?q=zebra');
  await page.reload();
  await page.getByRole('button', { name: 'Quills 1 new' }).click();
  await expect(page.getByText('2 candidates')).toBeVisible();
  await expect(box).toHaveValue('quill');
  await expect(page.getByRole('button', { name: 'Quills', exact: true })).toBeVisible();
  await page.getByLabel('Whose candidates').selectOption('mine');
  await expect(page.getByText('Nobody matches.')).toBeVisible();

  // A question becomes filters. Search by meaning is off while the AI is local, and it says so.
  await page.goto('#/candidates');
  await page.getByRole('button', { name: 'Ask a question' }).click();
  await expect(page.getByText('It is read on your own server.')).toBeVisible();
  await page.getByLabel('Your question').fill('Which CFO took a company public?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByRole('list', { name: 'Filters in use' })).toContainText('Title: CFO');
  await expect(page.getByText('Not used from your question')).toContainText('took a company public');
  await expect(page.getByRole('link', { name: 'Nora Quill' })).toBeVisible();
  await shot(page, '33-question');
  await page.getByRole('button', { name: 'Remove Title: CFO' }).click();
  await expect(page.getByRole('list', { name: 'Filters in use' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByRole('list', { name: 'Filters in use' })).toBeVisible();
  await page.setViewportSize({ width: 375, height: 800 });
  await fits(page);
  await shot(page, '34-phone-question');

  // With a cloud provider the box for searching by meaning appears and says where words go.
  await page.route('**/api/v1/search/meaning', (route) => route.fulfill({ json: { on: true, provider: 'DeepInfra', model: 'x', waiting: 1, reader: { provider: 'DeepInfra', model: 'x', cloud: true } } }));
  await page.reload();
  await page.getByRole('button', { name: /^Filters/ }).click();
  await expect(page.getByLabel('What they have done, in your own words')).toBeVisible();
  await expect(page.getByText('These words are sent to DeepInfra. 1 candidate is still being prepared.')).toBeVisible();
  await page.unroute('**/api/v1/search/meaning');

  // Two names of one company are joined, so either finds both people.
  await page.goto('#/settings');
  await expect(page.getByLabel('Find a name')).toBeVisible();
  await fits(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByLabel('Find a name').fill('quill');
  await page.getByRole('button', { name: 'Join Quill Labs with another name' }).click();
  await page.getByRole('button', { name: 'Quill Laboratories is the same as Quill Labs' }).click();
  await expect(page.getByText('Searches treat them as one now.')).toBeVisible();
  await shot(page, '35-settings');
  await page.goto('#/candidates?employer=Quill+Labs');
  await expect(page.getByText('2 candidates')).toBeVisible();

  // Someone leaves: access goes off, then their candidates get a new owner.
  await page.goto('#/settings');
  await page.getByRole('listitem').filter({ hasText: 'Sam Sharer' }).getByRole('button', { name: 'Turn access off' }).click();
  await page.getByRole('button', { name: 'Hand over candidates' }).click();
  await page.getByLabel('New owner').selectOption({ label: 'Ada Admin' });
  await page.getByRole('button', { name: 'Hand over', exact: true }).click();
  await expect(page.getByText('Handed over.')).toBeVisible();
  await page.goto('#/candidates?scope=mine');
  await expect(page.getByRole('link', { name: 'Ned Quill' })).toBeVisible();
  await sam.reload();
  await expect(sam.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  expect(problems).toEqual([]);
});
