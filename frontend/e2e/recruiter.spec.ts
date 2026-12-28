import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { adminLink, fits, join, shot, signInLink } from './helpers';

test('a recruiter builds and searches the database', async ({ page, browser }) => {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(error.message));
  page.on('console', (entry) => { if (entry.type() === 'error' && !entry.text().includes('401')) problems.push(entry.text()); });

  await page.goto('./');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await shot(page, '1-sign-in');
  for (const [name, file] of [['Privacy Policy', 'privacy'], ['Terms of Service', 'terms']] as const) {
    await page.getByRole('link', { name }).click();
    await expect(page).toHaveURL(new RegExp(`/${file}\\.html$`));
    await expect(page.getByRole('heading', { name, level: 1 })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Contact' })).toBeVisible();
    await fits(page);
    await shot(page, `1-${file}`);
    await page.getByRole('link', { name: 'CANDIDATUS, Executive Talent Vault' }).click();
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  }
  await join(page, adminLink('alex@example.com'));
  await expect(page.getByText('No candidates yet')).toBeVisible();

  // Add someone without a resume.
  await page.getByRole('link', { name: 'Add candidates' }).click();
  await page.getByRole('link', { name: 'Enter a candidate by hand' }).click();
  await page.getByLabel('First name').fill('María');
  await page.getByLabel('Last name').fill('Santos');
  await page.getByLabel('Email', { exact: true }).fill('maria@example.com');
  await page.getByRole('textbox', { name: 'LinkedIn' }).fill('linkedin.com/in/maria');
  await page.getByLabel('City').fill('Atlanta');
  await page.getByLabel('Industries').selectOption({ label: '– Biotechnology' });
  await page.getByRole('combobox', { name: 'Skills' }).fill('Treasury, M&A,');
  await page.getByRole('combobox', { name: 'Tags' }).fill('Board ready');
  await page.getByLabel('First note').fill('Met at the Atlanta finance dinner');
  await shot(page, '2-add');
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByRole('heading', { name: 'María Santos' })).toBeVisible();

  // Career, where a mistake keeps what was typed.
  await page.getByRole('button', { name: 'Add to career history' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Title').fill('Chief Financial Officer');
  await dialog.getByLabel('Employer').fill('MedCo');
  await dialog.getByLabel('Started').fill('2015-03');
  await dialog.getByLabel('Ended').fill('2014');
  await dialog.getByLabel('Achievements').fill('Led a $500M private equity exit');
  await dialog.getByRole('button', { name: 'Save job' }).click();
  await expect(dialog.getByRole('alert')).toContainText('The end date is before the start date.');
  await dialog.getByLabel('Ended').fill('');
  await dialog.getByLabel('This is their current job').check();
  await dialog.getByLabel('Company revenue').selectOption({ label: '$100M to $500M' });
  await dialog.getByRole('button', { name: 'Save job' }).click();
  await expect(page.getByText('Chief Financial Officer at MedCo').first()).toBeVisible();
  await page.getByRole('button', { name: 'Add to education and certifications' }).click();
  await page.getByLabel('Degree', { exact: true }).fill('MBA');
  await page.getByLabel('School').fill('Emory');
  await page.getByRole('button', { name: 'Save education' }).click();
  await expect(page.getByRole('heading', { name: 'MBA' })).toBeVisible();
  await page.getByLabel('Relationship').selectOption('active');
  await expect(page.getByText('Status saved.')).toBeVisible();
  await shot(page, '3-profile');

  // Edit: only the change is logged.
  await page.getByRole('link', { name: 'Edit profile' }).click();
  await page.getByLabel('Country').fill('United States');
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByText('Atlanta, United States')).toBeVisible();

  // Notes and contact.
  await page.getByRole('link', { name: 'Notes, calls and files' }).click();
  await page.getByLabel('Note', { exact: true }).fill('Would move for a CEO seat');
  await page.getByLabel('About').selectOption('confidential');
  await page.getByRole('button', { name: 'Save note' }).click();
  await expect(page.getByText('Would move for a CEO seat')).toBeVisible();
  await page.getByRole('button', { name: 'Phone call' }).click();
  await page.getByLabel('Summary').fill('Talked about timing');
  await page.getByRole('button', { name: 'Log contact' }).click();
  await expect(page.getByText('Talked about timing')).toBeVisible();
  await expect(page.locator('summary', { hasText: 'Location country' })).toBeVisible();
  await shot(page, '4-history');

  // Search by words and filters, share the address, and export.
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Candidates' }).click();
  await expect(page.getByRole('heading', { name: 'Candidates' })).toBeVisible();
  const box = page.getByRole('searchbox');
  await box.fill('"private equity" atlanta');
  await expect(page.getByText('1 candidate', { exact: true })).toBeVisible();
  await box.fill('santos -emory');
  await expect(page.getByText('Nobody matches.')).toBeVisible();
  await box.fill('M&A');
  await page.getByRole('button', { name: 'Filters' }).click();
  await page.getByLabel('Industry (any of these)').selectOption({ label: 'Life Sciences' });
  await page.getByRole('combobox', { name: 'Tags (all of these)' }).fill('board');
  await page.getByRole('option', { name: 'Board ready (1)' }).click();
  await expect(page.getByText('1 candidate', { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/term=/);
  await shot(page, '5-search');
  await page.reload();
  await expect(page.getByRole('button', { name: 'Filters (2)' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'María Santos' })).toBeVisible();
  await page.getByRole('button', { name: 'Export' }).click();
  await page.getByLabel('File type').selectOption('csv');
  const saving = page.waitForEvent('download');
  await page.getByRole('dialog').getByRole('button', { name: 'Export' }).click();
  const file = readFileSync(await (await saving).path(), 'utf8');
  expect(file).toContain('María Santos,Chief Financial Officer,MedCo,Atlanta');

  // A phone-sized screen shows everything without sideways scrolling.
  await page.setViewportSize({ width: 375, height: 800 });
  for (const [name, path] of [['dashboard', '#/'], ['projects', '#/projects'], ['candidates', '#/candidates'], ['settings', '#/settings'], ['new', '#/new'], ['by hand', '#/new/by-hand']] as const) {
    await page.goto(path);
    await page.waitForTimeout(300);
    await fits(page);
    if (name === 'dashboard') await shot(page, '6-phone-dashboard');
  }
  await page.goto('#/');
  await page.getByRole('link', { name: /María Santos/ }).first().click();
  await expect(page.getByRole('heading', { name: 'Career history' })).toBeVisible();
  await fits(page);
  await shot(page, '7-phone-profile');
  await page.setViewportSize({ width: 1280, height: 800 });

  // A researcher is invited, sees nobody until María is shared, and never the confidential note.
  await page.getByRole('link', { name: 'Settings' }).click();
  await page.getByRole('button', { name: 'Invite someone' }).click();
  await page.getByLabel('Name', { exact: true }).fill('Rae Researcher');
  await page.getByLabel('Gmail or Google Workspace address').fill('rae@example.com');
  await page.getByRole('dialog').getByRole('combobox').selectOption('researcher');
  await page.getByRole('button', { name: 'Invite', exact: true }).click();
  await expect(page.getByText('Rae Researcher', { exact: true })).toBeVisible();
  await shot(page, '8-settings');
  const other = await (await browser.newContext()).newPage();
  await join(other, signInLink('rae@example.com'));
  await expect(other.getByText('No candidates yet')).toBeVisible();
  await page.goto('#/');
  await page.getByRole('link', { name: /María Santos/ }).first().click();
  await page.getByRole('combobox', { name: 'Everyone here', exact: true }).selectOption('view');
  await page.getByRole('dialog').getByRole('button', { name: 'Share' }).click();
  await expect(page.getByText('Everyone here can look at this profile now.')).toBeVisible();
  await other.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Candidates' }).click();
  await expect(other.getByRole('heading', { name: 'Candidates' })).toBeVisible();
  await expect(other.getByRole('button', { name: 'Export' })).toHaveCount(0);
  await other.getByRole('link', { name: 'María Santos' }).click();
  await expect(other.getByRole('heading', { name: 'María Santos' })).toBeVisible();
  await expect(other.getByText('You can look, but not edit.')).toBeVisible();
  await expect(other.getByRole('link', { name: 'Edit profile' })).toHaveCount(0);
  await other.getByRole('link', { name: 'Notes, calls and files' }).click();
  await expect(other.getByText('Met at the Atlanta finance dinner')).toBeVisible();
  await expect(other.getByText('Would move for a CEO seat')).toHaveCount(0);

  // Archive, restore, and permanent deletion, which needs the name typed.
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Candidates' }).click();
  await expect(page.getByRole('heading', { name: 'Candidates' })).toBeVisible();
  await page.getByRole('link', { name: 'María Santos' }).click();
  await page.getByText('Archive, merge or delete').click();
  await page.getByRole('button', { name: 'Archive', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Archive' }).click();
  await page.getByRole('button', { name: 'Restore from archive' }).click();
  await expect(page.getByRole('button', { name: 'Archive', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  const confirm = page.getByRole('dialog').getByRole('button', { name: 'Delete permanently' });
  await expect(confirm).toBeDisabled();
  await page.getByLabel(/Type/).fill('María Santos');
  await confirm.click();
  await expect(page.getByText('No candidates yet.')).toBeVisible();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  // 422 is the job with a wrong date; 400 is Settings asking for AI models while none is running.
  expect(problems.filter((text) => !/422|400/.test(text))).toEqual([]);
});
