import { execFileSync } from 'node:child_process';
import { createServer, type Server } from 'node:http';
import { tmpdir } from 'node:os';
import { mkdtempSync } from 'node:fs';
import { join as path } from 'node:path';
import { expect, test } from '@playwright/test';
import { FAKES, adminLink, fits, join, shot } from './helpers';

/** A stand-in for llama.cpp that answers with the "Person N" it finds, and fails on "Broken". */
let server: Server;
let working = false;
test.beforeAll(async () => {
  server = createServer((request, reply) => {
    const parts: Buffer[] = [];
    request.on('data', (part: Buffer) => parts.push(part)).on('end', () => {
      const asked = Buffer.concat(parts).toString();
      reply.setHeader('Content-Type', 'application/json');
      if (asked.includes('Broken') && !working) { reply.statusCode = 400; reply.end('{"error":{"message":"off"}}'); return; }
      const name = /Person (\w+)/.exec(asked)?.[1] ?? 'Unknown';
      const answer = {
        first_name: 'Person', middle_name: null, last_name: name, emails: [`${name.toLowerCase()}@example.com`], phones: [], linkedin: null, city: null, state: null, country: null, summary_lines: [],
        jobs: [], education: [], skills: [], industries: [], functions: [], executive_levels: [], leadership: [],
      };
      reply.end(JSON.stringify({
        id: 'x', object: 'chat.completion', created: 1, model: 'x', usage: { prompt_tokens: 9, completion_tokens: 9, total_tokens: 18 },
        choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: JSON.stringify(answer) } }],
      }));
    });
  });
  await new Promise<void>((done) => server.listen(FAKES, '127.0.0.1', done));
});
test.afterAll(() => { server.close(); });

/** Makes a ZIP file with Python, which the back end needs anyway. */
function zip(files: Record<string, string>): string {
  const file = path(mkdtempSync(path(tmpdir(), 'candidatus-')), 'Old resumes.zip');
  execFileSync('python3', ['-c', 'import json,sys,zipfile\nwith zipfile.ZipFile(sys.argv[1],"w") as z:\n  [z.writestr(k,v) for k,v in json.loads(sys.argv[2]).items()]', file, JSON.stringify(files)]);
  return file;
}

test('old records come in without duplicates', async ({ page }) => {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(error.message));
  await join(page, adminLink('bulk@example.com', 'Bea Bulk'));

  // A ZIP with an exact copy, a file of the wrong kind, and one that fails at first.
  await page.goto('#/new');
  await page.getByLabel('Choose files').setInputFiles(zip({
    '2015/Alpha.txt': 'Person Alpha\nalpha@example.com', '2015/Alpha copy.txt': 'Person Alpha\nalpha@example.com',
    '2016/Beta.txt': 'Person Beta\nbeta@example.com', '2016/Beta newer.txt': 'Person Beta\nbeta@example.com\nPromoted', '2016/Gamma.txt': 'Person Gamma\nBroken', 'photo.gif': 'GIF89a',
  }));
  await expect(page.getByRole('heading', { name: 'Old resumes' })).toBeVisible();
  await expect(page.getByText('Finished: 6 files')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole('button', { name: 'To check 3' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Exact copy 1' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Not accepted 1' })).toBeVisible();
  await shot(page, '20-import');
  await page.setViewportSize({ width: 375, height: 800 });
  await fits(page);
  await shot(page, '21-phone-import');
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole('button', { name: 'Maybe already here 2' }).click();
  await expect(page.getByText('2016/Beta newer.txt', { exact: true })).toBeVisible();
  await expect(page.getByText('2015/Alpha.txt')).toHaveCount(0);
  working = true;
  await page.getByRole('button', { name: 'Try failed ones again' }).click();
  await expect(page.getByRole('button', { name: 'To check 4' })).toBeVisible({ timeout: 30_000 });

  // Checking goes from one to the next, and the second Beta is offered the first.
  await page.getByRole('button', { name: 'Check them one by one' }).click();
  await expect(page.getByLabel('Last name')).toHaveValue('Alpha');
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByLabel('Last name')).toHaveValue('Beta');
  await expect(page.getByRole('heading', { name: 'Another resume like this is waiting' })).toBeVisible();
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByText('Same email')).toBeVisible();
  await page.getByRole('radio', { name: /Person Beta/ }).check();
  await page.getByRole('button', { name: 'Save to Person Beta' }).click();
  await expect(page.getByLabel('Last name')).toHaveValue('Gamma');
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByRole('heading', { name: 'Old resumes' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Saved 4' })).toBeVisible();

  // A spreadsheet: new people are added, someone known waits for a decision.
  await page.goto('#/new');
  await expect(page.getByRole('link', { name: 'Old resumes' })).toBeVisible();
  await page.getByRole('link', { name: 'Import a spreadsheet' }).click();
  const sheet = 'Full Name,Email,Company,Home town\nPerson Alpha,alpha@example.com,Acme,Macon\nPerson Delta,delta@example.com,Borealis,Athens\nPerson Delta,,Cobalt,Rome\n';
  await page.getByLabel('Choose a CSV or Excel file').setInputFiles({ name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from(sheet) });
  await expect(page.getByLabel('Where Company goes')).toHaveValue('current_employer');
  await expect(page.getByLabel('Where Home town goes')).toHaveValue('note');
  await page.getByLabel('Where Home town goes').selectOption('location_city');
  await shot(page, '22-spreadsheet');
  await page.getByRole('button', { name: 'Add 3 people' }).click();
  await expect(page.getByText('2 people may already be in your database.')).toBeVisible({ timeout: 15_000 });
  await shot(page, '23-rows-to-check');
  await page.getByRole('button', { name: 'Same person: fill gaps on Person Alpha' }).click();
  await expect(page.getByText('Gaps filled on Person Alpha.')).toBeVisible();
  await page.getByRole('button', { name: 'Add Person Delta as someone new' }).click();
  await expect(page.getByRole('button', { name: 'Saved 3' })).toBeVisible();

  // The two Deltas turn up as possible duplicates and are merged, then separated again.
  await page.goto('#/candidates');
  await page.getByRole('link', { name: 'Find duplicates' }).click();
  await expect(page.getByText('Same name')).toBeVisible();
  await shot(page, '24-duplicates');
  await page.getByRole('link', { name: 'Compare Person Delta and Person Delta' }).click();
  await expect(page.getByRole('heading', { name: 'Is this the same person?' })).toBeVisible();
  await page.getByRole('radio', { name: 'Cobalt' }).check();
  await page.getByRole('radio', { name: 'Athens' }).check();
  await shot(page, '25-merge');
  await page.setViewportSize({ width: 375, height: 800 });
  await fits(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole('button', { name: 'Merge the profiles' }).click();
  await expect(page.getByRole('heading', { name: 'Merged into this profile' })).toBeVisible();
  await expect(page.getByText('Cobalt').first()).toBeVisible();
  await expect(page.getByText('Athens').first()).toBeVisible();
  await expect(page.getByText('delta@example.com')).toBeVisible();
  await shot(page, '26-merged');
  await page.getByRole('button', { name: 'Undo merging Person Delta' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Undo merge' }).click();
  await expect(page.getByRole('heading', { name: 'Merged into this profile' })).toHaveCount(0);
  await page.goto('#/duplicates');
  await page.getByRole('button', { name: 'Different people' }).click();
  await expect(page.getByText('No duplicates found.')).toBeVisible();

  // Merging can also start from a profile.
  await page.goto('#/candidates');
  await page.getByRole('link', { name: 'Person Gamma' }).click();
  await page.getByText('Archive, merge or delete').click();
  await page.getByRole('link', { name: 'Merge with another profile' }).click();
  await page.getByLabel('Find the other profile').fill('Alpha');
  await page.getByRole('link', { name: 'Person Alpha' }).click();
  await expect(page.getByRole('heading', { name: 'Which is right?' })).toBeVisible();
  expect(problems).toEqual([]);
});
