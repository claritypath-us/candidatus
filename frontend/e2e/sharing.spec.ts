import { createServer, type Server } from 'node:http';
import { expect, test, type Page } from '@playwright/test';
import { FAKES, adminLink, fits, join, shot, signInLink } from './helpers';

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
    const url = new URL(request.url ?? '/', `http://127.0.0.1:${FAKES}`);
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
  await new Promise<void>((done) => server.listen(FAKES, '127.0.0.1', done));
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
  await sam.getByRole('combobox', { name: 'Everyone here', exact: true }).selectOption('view');
  await shot(sam, '31-share');
  await sam.getByRole('dialog').getByRole('button', { name: 'Share' }).click();
  await expect(sam.getByRole('combobox', { name: 'Everyone here', exact: true })).toHaveValue('view');
  await page.reload();
  await page.getByRole('link', { name: 'Nora Quill' }).click();
  await expect(page.getByRole('heading', { name: 'Nora Quill' })).toBeVisible();
  await expect(page.getByText('You can look, but not edit.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Edit profile' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Archive', exact: true })).toHaveCount(0);
  await shot(page, '32-view-only');
  await sam.getByRole('combobox', { name: 'Everyone here', exact: true }).selectOption('edit');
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
  await expect(sam.getByRole('combobox', { name: 'Everyone here', exact: true })).toHaveValue('view');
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

  await sam.close();
  expect(problems).toEqual([]);
});

test('groups share a pool, recruiters give candidates away, and leavers leave theirs to administrators', async ({ page, browser }) => {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(error.message));
  await join(page, adminLink('groups@example.com', 'Gina Group'));
  await page.goto('#/settings');
  for (const [name, email] of [['Rita Recruiter', 'rita@example.com'], ['Paul Pool', 'paul@example.com']] as const) {
    await page.getByRole('button', { name: 'Invite someone' }).click();
    await page.getByLabel('Name', { exact: true }).fill(name);
    await page.getByLabel('Gmail or Google Workspace address').fill(email);
    await page.getByRole('button', { name: 'Invite', exact: true }).click();
    await expect(page.getByText(`${email}, has not used Google`)).toBeVisible();
  }

  // An administrator makes a group and says who is in it.
  await page.getByRole('button', { name: 'New group' }).click();
  await page.getByLabel('Name of the group').fill('Common pool');
  await page.getByLabel('Rita Recruiter', { exact: true }).check();
  await page.getByLabel('Paul Pool', { exact: true }).check();
  await shot(page, '40-group');
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Paul Pool, Rita Recruiter')).toBeVisible();

  const [rita, paul] = [await (await browser.newContext()).newPage(), await (await browser.newContext()).newPage()];
  for (const one of [rita, paul]) one.on('pageerror', (error) => problems.push(error.message));
  await join(rita, signInLink('rita@example.com'));
  await join(paul, signInLink('paul@example.com'));

  // Only members of the group see what is in the pool.
  await add(rita, 'Olga', 'Pool One', 'Built plants.');
  await rita.getByRole('combobox', { name: 'Common pool' }).selectOption('view');
  await expect(rita.getByText('Common pool can look at this profile now.')).toBeVisible();
  await shot(rita, '41-share-with-group');
  await add(rita, 'Omar', 'Pool Two', 'Sold plants.');
  await paul.goto('#/candidates');
  await paul.getByLabel('Whose candidates').selectOption({ label: 'In Common pool' });
  await expect(paul.getByRole('link', { name: 'Olga Quill' })).toBeVisible();
  await expect(paul.getByText('1 candidate', { exact: true })).toBeVisible();
  await page.goto('#/candidates?q=olga');
  await expect(page.getByText('Nobody matches.')).toBeVisible();

  // Several at once: into the pool, then to a colleague.
  await rita.goto('#/candidates?q=pool');
  await rita.getByRole('button', { name: 'Select', exact: true }).click();
  await rita.getByLabel('Select Omar Quill').check();
  await expect(rita.getByText('1 selected.')).toBeVisible();
  await rita.getByRole('button', { name: 'Share…' }).click();
  await rita.getByRole('combobox', { name: 'With', exact: true }).selectOption({ label: 'Common pool' });
  await rita.getByRole('dialog').getByRole('button', { name: 'Share', exact: true }).click();
  await expect(rita.getByText('Changed who can open 1 candidate.')).toBeVisible();
  await paul.reload();
  await expect(paul.getByText('2 candidates')).toBeVisible();
  // Tags: any number, with how many candidates already have each.
  await rita.getByRole('button', { name: 'Select', exact: true }).click();
  await rita.getByLabel('All 2 in this search').check();
  await rita.getByRole('button', { name: 'Tag…' }).click();
  await rita.getByRole('combobox', { name: 'Tags' }).fill('python, plants, ohio');
  await rita.getByRole('button', { name: 'Add these tags' }).click();
  await expect(rita.getByText('Changed the tags of 2 candidates.')).toBeVisible();
  await add(rita, 'Otto', 'Elsewhere', 'Private.');
  await rita.getByRole('button', { name: 'Add tags' }).click();
  await rita.getByRole('combobox', { name: 'Tags' }).fill('py');
  await expect(rita.getByRole('option', { name: 'python (2)' })).toBeVisible();
  await shot(rita, '47-tags');
  await rita.getByRole('option', { name: 'python (2)' }).click();
  await expect(rita.getByRole('dialog').getByRole('listitem').filter({ hasText: 'python (2)' })).toBeVisible();
  await rita.getByRole('combobox', { name: 'Tags' }).fill('chemistry');
  await rita.keyboard.press('Enter');
  await rita.getByRole('button', { name: 'Save tags' }).click();
  await expect(rita.getByRole('link', { name: '#chemistry' })).toBeVisible();
  await rita.goto('#/candidates');
  await rita.getByRole('button', { name: /^Filters/ }).click();
  await rita.getByRole('combobox', { name: 'Tags (all of these)' }).fill('py');
  await rita.keyboard.press('ArrowDown');
  await expect(rita.getByRole('option', { name: 'python (3)' })).toHaveAttribute('aria-selected', 'true');
  await rita.keyboard.press('Enter');
  await expect(rita.getByText('3 candidates')).toBeVisible();
  await rita.goto('#/candidates?q=pool');
  await rita.getByRole('button', { name: 'Select', exact: true }).click();
  await rita.getByLabel('All 2 in this search').check();
  await shot(rita, '42-select');
  await rita.setViewportSize({ width: 375, height: 800 });
  await fits(rita);
  await shot(rita, '43-phone-select');
  await rita.getByRole('button', { name: 'Give to…' }).click();
  await rita.getByLabel('New owner').selectOption({ label: 'Paul Pool' });
  await rita.getByRole('button', { name: 'Give', exact: true }).click();
  await expect(rita.getByText('Paul Pool owns 2 candidates more now.')).toBeVisible();
  await expect(rita.getByText('Shared by Paul Pool')).toHaveCount(2);

  // Paul leaves. The pool loses his candidates, and only the administrator can open them.
  await page.goto('#/settings');
  await page.getByRole('listitem').filter({ hasText: 'paul@example.com' }).getByRole('button', { name: 'Turn access off' }).click();
  await shot(page, '44-turn-off');
  await page.getByRole('dialog').getByRole('button', { name: 'Turn access off' }).click();
  await expect(page.getByText('Paul Pool can no longer sign in.')).toBeVisible();
  await paul.reload();
  await expect(paul.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await rita.goto('#/candidates?q=quill');
  await rita.reload();
  await expect(rita.getByRole('link', { name: 'Otto Quill' })).toBeVisible();
  await expect(rita.getByRole('link', { name: 'Olga Quill' })).toHaveCount(0);
  await rita.goto('#/holding');
  await expect(rita.getByRole('alert')).toBeVisible();
  await page.getByRole('link', { name: 'holding area' }).click();
  const left = page.getByRole('region', { name: 'Left by Paul Pool' });
  await expect(left).toContainText('2 candidates');
  await shot(page, '45-holding');

  // One goes back to Rita, and the rest to the administrator.
  await left.getByRole('link', { name: 'Look through candidates' }).click();
  await page.getByRole('link', { name: 'Olga Quill' }).click();
  await expect(page.getByText('In the holding area')).toBeVisible();
  await shot(page, '46-held-profile');
  await page.goBack();
  await page.getByRole('button', { name: 'Select', exact: true }).click();
  await page.getByLabel('Select Olga Quill').check();
  await page.getByRole('button', { name: 'Give to…' }).click();
  await page.getByLabel('New owner').selectOption({ label: 'Rita Recruiter' });
  await page.getByRole('button', { name: 'Give', exact: true }).click();
  await expect(page.getByText('Rita Recruiter owns 1 candidate more now.')).toBeVisible();
  await rita.goto('#/candidates?q=olga');
  await expect(rita.getByRole('link', { name: 'Olga Quill' })).toBeVisible();
  await page.goto('#/holding');
  await left.getByRole('button', { name: 'Give everything to…' }).click();
  await page.getByLabel('New owner').selectOption({ label: 'Gina Group (you)' });
  await page.getByRole('button', { name: 'Give', exact: true }).click();
  await expect(page.getByText('Gina Group has everything Paul Pool left.')).toBeVisible();
  await expect(left).toHaveCount(0);
  await page.goto('#/candidates?scope=mine');
  await expect(page.getByRole('link', { name: 'Omar Quill' })).toBeVisible();
  expect(problems).toEqual([]);
});
