import { expect, test } from '@playwright/test';
import { adminLink, fits, join, shot, signInLink } from './helpers';

test('a recruiter fills positions with projects and slates', async ({ page, browser }) => {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(error.message));
  await join(page, adminLink('petra@example.com', 'Petra Partner'));
  const main = page.getByRole('navigation', { name: 'Main' });
  const dialog = page.getByRole('dialog');

  for (const [first, last] of [['Nora', 'Slatewell'], ['Omar', 'Slatewell']] as const) {
    await page.goto('#/new/by-hand');
    await page.getByLabel('First name').fill(first);
    await page.getByLabel('Last name').fill(last);
    await page.getByRole('button', { name: 'Save candidate' }).click();
    await expect(page.getByRole('heading', { name: `${first} ${last}` })).toBeVisible();
  }

  // A project needs only a name; dates are optional.
  await main.getByRole('link', { name: 'Projects' }).click();
  await expect(page.getByText('No projects yet')).toBeVisible();
  await page.getByRole('button', { name: 'New project' }).click();
  await dialog.getByLabel('Project name').fill('Acme leadership');
  await dialog.getByLabel('Start date (optional)').fill('2027-01-10');
  await dialog.getByRole('button', { name: 'Save project' }).click();
  await expect(page.getByRole('heading', { name: 'Acme leadership' })).toBeVisible();
  await expect(page.getByText('From Jan 10, 2027')).toBeVisible();

  // Two slates. The first has its job description as a file too.
  await page.getByRole('button', { name: 'Add slate' }).click();
  await dialog.getByLabel('Job title').fill('Chief Financial Officer');
  await dialog.getByLabel('Role (optional)').fill('Reports to the CEO');
  await dialog.getByLabel('Job description (optional)').fill('Lead finance through a sale.');
  await dialog.getByLabel('Attach files').setInputFiles({ name: 'cfo-brief.txt', mimeType: 'text/plain', buffer: Buffer.from('The brief') });
  await dialog.getByRole('button', { name: 'Save slate' }).click();
  await expect(page.getByRole('heading', { name: 'Chief Financial Officer' })).toBeVisible();
  await page.reload(); // The file is sent after the slate is saved.
  await expect(page.getByRole('link', { name: 'cfo-brief.txt' })).toBeVisible();
  await page.getByRole('button', { name: 'Add candidates' }).click();
  await dialog.getByLabel('Find candidates').fill('slatewell');
  await dialog.getByRole('checkbox', { name: /Nora/ }).check();
  await dialog.getByRole('checkbox', { name: /Omar/ }).check();
  await dialog.getByRole('button', { name: 'Add 2 to slate' }).click();
  await expect(page.getByRole('heading', { name: 'Candidates (2)' })).toBeVisible();
  const nora = page.getByRole('listitem', { name: 'Nora Slatewell' });

  await page.getByRole('link', { name: 'Acme leadership' }).click();
  await page.getByRole('button', { name: 'Add slate' }).click();
  await dialog.getByLabel('Job title').fill('Chief Operating Officer');
  await dialog.getByRole('button', { name: 'Save slate' }).click();
  await expect(page.getByRole('heading', { name: 'Chief Operating Officer' })).toBeVisible();

  // From the profile onto the second slate; the number after the name says where else.
  await page.goto('#/candidates?q=nora');
  await page.getByRole('link', { name: 'Nora Slatewell' }).click();
  await page.getByRole('button', { name: 'Add to a slate' }).click();
  await dialog.getByLabel('Slate').selectOption({ label: 'Chief Operating Officer' });
  await dialog.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Nora Slatewell is on 2 slates' })).toHaveText('(2)');
  await shot(page, '50-profile-slates');
  await page.goto('#/candidates?q=nora');
  await expect(page.getByRole('button', { name: 'Nora Slatewell is on 2 slates' })).toBeVisible();
  await main.getByRole('link', { name: 'Projects' }).click();
  await page.getByRole('link', { name: /Chief Financial Officer/ }).click();
  const others = nora.getByRole('button', { name: 'Nora Slatewell is on 1 other slate' });
  await expect(others).toHaveText('(1)');
  await others.click();
  await expect(nora.getByRole('link', { name: 'Chief Operating Officer' })).toBeVisible();

  // A stage, and a note with a file, that belong to this slate only.
  await nora.getByLabel('Stage of Nora Slatewell').selectOption('interviewing');
  await expect(page.getByText('Stage saved.')).toBeVisible();
  await nora.getByText('Notes and files for this slate').click();
  await nora.getByRole('button', { name: 'Add a note about Nora Slatewell' }).click();
  await nora.getByLabel('Note about Nora Slatewell').fill('Strong first interview');
  await nora.getByLabel('Attach files').setInputFiles({ name: 'scorecard.txt', mimeType: 'text/plain', buffer: Buffer.from('9/10') });
  await nora.getByRole('button', { name: 'Save note' }).click();
  await expect(nora.getByText('Strong first interview')).toBeVisible();
  await expect(nora.getByRole('link', { name: 'scorecard.txt' })).toBeVisible();
  await page.getByRole('button', { name: 'Add a note about this slate' }).click();
  await page.getByLabel('Note about this slate').fill('Client wants three names');
  await page.getByRole('button', { name: 'Save note' }).click();
  await expect(page.getByText('Client wants three names')).toBeVisible();

  // Once the project is shared, private candidates stay hidden until their owner shares them.
  await page.goto('#/settings');
  await page.getByRole('button', { name: 'Invite someone' }).click();
  await page.getByLabel('Name', { exact: true }).fill('Quinn Colleague');
  await page.getByLabel('Gmail or Google Workspace address').fill('quinn@example.com');
  await dialog.getByRole('combobox').selectOption('recruiter');
  await page.getByRole('button', { name: 'Invite', exact: true }).click();
  await expect(page.getByText('Quinn Colleague', { exact: true })).toBeVisible();
  await main.getByRole('link', { name: 'Projects' }).click();
  await page.getByRole('link', { name: 'Acme leadership' }).click();
  await page.getByRole('combobox', { name: 'Everyone here' }).selectOption('view');
  await expect(page.getByText('Saved. Private candidates')).toBeVisible();
  await shot(page, '51-project');
  await page.getByRole('link', { name: /Chief Financial Officer/ }).click();
  await nora.getByRole('button', { name: 'Let them look at Nora Slatewell' }).click();
  await expect(nora.getByText(/cannot see this candidate/)).toHaveCount(0);
  await expect(page.getByRole('listitem', { name: 'Omar Slatewell' }).getByText(/cannot see this candidate/)).toBeVisible();
  await shot(page, '52-slate');
  const other = await (await browser.newContext()).newPage();
  await join(other, signInLink('quinn@example.com'));
  await other.goto('#/projects');
  await other.getByRole('link', { name: /Chief Financial Officer/ }).click();
  await expect(other.getByRole('heading', { name: 'Candidates (1)' })).toBeVisible();
  await expect(other.getByText('Strong first interview')).toBeVisible();
  await expect(other.getByText('Omar')).toHaveCount(0);
  await expect(other.getByRole('button', { name: 'Add candidates' })).toHaveCount(0);
  await other.close();

  // References, case studies and calls on the profile, with files.
  await nora.getByRole('link', { name: 'Nora Slatewell' }).click();
  await page.getByRole('link', { name: 'Notes, calls and files' }).click();
  await page.getByRole('button', { name: 'Reference', exact: true }).click();
  await page.getByLabel('Note', { exact: true }).fill('Her former CEO would hire her again');
  await page.getByLabel('Attach files').setInputFiles({ name: 'reference.txt', mimeType: 'text/plain', buffer: Buffer.from('Yes') });
  await page.getByRole('button', { name: 'Save note' }).click();
  await expect(page.getByText('Reference note')).toBeVisible();
  await expect(page.getByRole('link', { name: 'reference.txt' })).toBeVisible();
  await page.getByRole('button', { name: 'Phone call' }).click();
  await page.getByLabel('Summary').fill('Talked about equity');
  await page.getByRole('button', { name: 'Log contact' }).click();
  await expect(page.getByText('Talked about equity')).toBeVisible();
  await page.getByLabel('Show').selectOption('files');
  await expect(page.getByText('Talked about equity')).toHaveCount(0);
  await expect(page.getByText('Her former CEO would hire her again')).toBeVisible();
  await expect(page.getByText('Strong first interview')).toHaveCount(0);
  await shot(page, '53-files');

  // A phone, then taking someone off, and deleting everything.
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto('#/projects');
  await expect(page.getByRole('heading', { name: 'Acme leadership' })).toBeVisible();
  await fits(page);
  await page.getByRole('link', { name: /Chief Financial Officer/ }).click();
  await expect(page.getByRole('heading', { name: 'Candidates (2)' })).toBeVisible();
  await fits(page);
  await shot(page, '54-phone-slate');
  await page.setViewportSize({ width: 1280, height: 800 });
  await nora.getByRole('button', { name: 'Take Nora Slatewell off this slate' }).click();
  await dialog.getByRole('button', { name: 'Remove' }).click();
  await expect(page.getByRole('heading', { name: 'Candidates (1)' })).toBeVisible();
  await page.getByRole('link', { name: 'Acme leadership' }).click();
  await page.getByRole('button', { name: 'Close project' }).click();
  await expect(page.getByRole('button', { name: 'Open again' })).toBeVisible();
  await page.getByRole('button', { name: 'Delete project' }).click();
  await dialog.getByLabel(/Type/).fill('Acme leadership');
  await dialog.getByRole('button', { name: 'Delete project' }).click();
  await expect(page.getByText('No projects yet')).toBeVisible();
  expect(problems).toEqual([]);
});
