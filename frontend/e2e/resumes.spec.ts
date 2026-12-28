import { createServer, type Server } from 'node:http';
import { expect, test, type Page } from '@playwright/test';
import { FAKES, adminLink, fits, join, shot } from './helpers';

const MODEL = 'gemma-4-26B-A4B-it-qat-UD-Q4_K_XL';
const LINES = [
  'JANE Q. ROE', 'Atlanta, GA | jane.roe@example.com | (404) 555-0142', 'EXPERIENCE',
  'MedCo Holdings, Atlanta, GA', 'Chief Financial Officer, March 2019 - Present', '- Led the $500M sale of the diagnostics division',
  'EDUCATION', 'MBA, Emory University, 2006', 'Independent Director, Pinecrest Hospice, 2020 - Present',
];
const ANSWER = {
  first_name: 'Jane', middle_name: 'Q.', last_name: 'Roe', emails: ['jane.roe@example.com'], phones: ['(404) 555-0142'], linkedin: null,
  city: 'Atlanta', state: 'GA', country: 'USA', summary_lines: [],
  jobs: [{ line: 5, employer: 'MedCo Holdings', title: 'Chief Financial Officer', location: 'Atlanta, GA', start_date: '2019-03', end_date: null, is_current: true, responsibility_lines: [], achievement_lines: [6], function: 'Finance / CFO', ma_experience: true }],
  education: [{ line: 8, is_certification: false, institution: 'Emory University', degree: 'MBA', graduation_year: 2006 }],
  skills: [], industries: ['Medical Devices'], functions: ['Finance / CFO'], executive_levels: ['CFO'], leadership: [],
};

/** A stand-in for llama.cpp on the address set in server.zsh. */
let server: Server;
let working = true;
test.beforeAll(async () => {
  server = createServer((request, reply) => {
    reply.setHeader('Content-Type', 'application/json');
    if (request.url?.endsWith('/models')) { reply.end(JSON.stringify({ data: [{ id: MODEL }, { id: 'another-model' }] })); return; }
    request.resume().on('end', () => {
      if (!working) { reply.statusCode = 400; reply.end('{"error":{"message":"off"}}'); return; }
      reply.end(JSON.stringify({
        id: 'x', object: 'chat.completion', created: 1, model: MODEL, usage: { prompt_tokens: 9, completion_tokens: 9, total_tokens: 18 },
        choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: JSON.stringify(ANSWER) } }],
      }));
    });
  });
  await new Promise<void>((done) => server.listen(FAKES, '127.0.0.1', done));
});
test.afterAll(() => { server.close(); });

/** Prints lines to a real PDF. */
async function pdf(page: Page, lines: string[]): Promise<Buffer> {
  const paper = await page.context().newPage();
  await paper.setContent(lines.map((line) => `<div>${line}</div>`).join(''));
  const file = await paper.pdf();
  await paper.close();
  return file;
}

test('a resume becomes a candidate', async ({ page }) => {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(error.message));
  await join(page, adminLink('resumes@example.com', 'Robin Recruiter'));
  await expect(page.getByRole('link', { name: 'ClarityPath website' })).toHaveAttribute('href', 'https://claritypath.us');

  // Upload is the way in; the review opens by itself.
  await page.getByRole('link', { name: 'Add candidates' }).first().click();
  await expect(page.getByText('Nothing is sent anywhere else')).toBeVisible();
  await shot(page, '10-upload');
  await page.getByLabel('Choose files').setInputFiles({ name: 'Jane Roe.pdf', mimeType: 'application/pdf', buffer: await pdf(page, LINES) });
  await expect(page.getByRole('heading', { name: 'Check what was found' })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByLabel('First name')).toHaveValue('Jane');
  await expect(page.getByLabel('Current title')).toHaveValue('Chief Financial Officer');
  await expect(page.getByRole('textbox', { name: 'Email' })).toHaveValue('jane.roe@example.com');
  await expect(page.getByText('Not in the resume word for word')).toHaveCount(1); // The country.
  await expect(page.getByRole('listitem').filter({ hasText: 'Pinecrest Hospice' })).toBeVisible();
  // The first page of the original is really drawn.
  await expect.poll(() => page.getByAltText('Page 1 of the original').evaluate((image) => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(500);
  await shot(page, '11-review');
  await page.setViewportSize({ width: 375, height: 800 });
  await fits(page);
  await shot(page, '12-phone-review');
  await page.setViewportSize({ width: 1440, height: 900 });

  // Correct a value, edit a job, add the one that was missed, and save.
  await page.getByLabel('Country').fill('United States');
  await page.getByRole('button', { name: 'Edit Chief Financial Officer at MedCo Holdings' }).click();
  await page.getByRole('dialog').getByLabel('Employer').fill('MedCo');
  await page.getByRole('dialog').getByRole('button', { name: 'Save job' }).click();
  await page.getByRole('button', { name: 'Add a job' }).click();
  await page.getByRole('dialog').getByLabel('Title').fill('Independent Director');
  await page.getByRole('dialog').getByLabel('Employer').fill('Pinecrest Hospice');
  await page.getByRole('dialog').getByRole('button', { name: 'Save job' }).click();
  await page.getByLabel('Date of this resume').fill('2024-05');
  await page.getByRole('button', { name: 'Save candidate' }).click();
  await expect(page.getByRole('heading', { name: 'Jane Roe' })).toBeVisible();
  await expect(page.getByText('Chief Financial Officer at MedCo Holdings')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Independent Director' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Jane Roe.pdf' })).toBeVisible();
  await shot(page, '13-from-resume');

  // A newer resume: the app notices the same person and adds only what is new.
  await page.goto('#/new');
  await page.getByLabel('Choose files').setInputFiles({ name: 'Jane 2025.pdf', mimeType: 'application/pdf', buffer: await pdf(page, [...LINES, 'Updated 2025']) });
  await expect(page.getByText('Same email')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByLabel('First name')).toHaveCount(0);
  await page.getByRole('radio', { name: /Jane Roe/ }).check();
  await expect(page.getByLabel('Country')).toHaveValue('United States');
  await page.getByLabel('Save this job').uncheck();
  await expect(page.getByText('Already on the profile')).toHaveCount(1);
  await shot(page, '14-same-person');
  await page.getByRole('button', { name: 'Save to Jane Roe' }).click();
  await expect(page.getByRole('link', { name: 'Jane 2025.pdf' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'MBA' })).toHaveCount(1);
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Candidates' }).click();
  await expect(page.getByText('1 candidate', { exact: true })).toBeVisible();

  // When the AI is off, the resume can be tried again or filled in by hand.
  working = false;
  await page.goto('#/new');
  await page.getByLabel('Choose files').setInputFiles({ name: 'note.txt', mimeType: 'text/plain', buffer: Buffer.from('Sam Poe, COO at Acme') });
  await expect(page.getByRole('heading', { name: 'This resume could not be read' })).toBeVisible({ timeout: 30_000 });
  await page.getByRole('button', { name: 'Fill it in by hand' }).click();
  await expect(page.getByText('Sam Poe, COO at Acme')).toBeVisible();
  await expect(page.getByLabel('First name')).toHaveValue('');
  await page.goto('#/new');
  await expect(page.getByText('Could not be read')).toBeVisible();
  await page.getByRole('button', { name: 'Remove note.txt' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove' }).click();
  await expect(page.getByText('Waiting for you')).toHaveCount(0);

  // The model is chosen in Settings.
  await page.goto('#/settings');
  await page.getByLabel('Model').selectOption('another-model');
  await page.getByRole('button', { name: 'Use this model' }).click();
  await expect(page.getByText('New resumes will be read by this model.')).toBeVisible();
  await page.getByLabel('Provider').selectOption({ label: 'Groq – cloud' });
  await expect(page.getByText(/key vault/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Use this model' })).toBeDisabled();
  await shot(page, '15-settings');
  expect(problems).toEqual([]);
});
