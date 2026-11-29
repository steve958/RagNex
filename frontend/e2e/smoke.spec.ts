import { expect, test } from '@playwright/test';

// The smoke test of docs/manual-testing.md, in a real browser against the real API,
// worker and data stores: register, create a knowledge base, upload, wait until it's
// indexed, ask in a chat, open a citation. In CI the models are loadtest/fake_llm.py: a
// fixed answer, and embeddings from word counts (so search still finds matching text).

const DOC = `# Kestrel Ridge

The Zephyr solar array at Kestrel Ridge produces 42 megawatts at peak.
It was commissioned in 2021 and is maintained by the Kestrel Ridge cooperative.
`;

test('register, upload, ask, open a citation', async ({ page }) => {
  // Errors the app logs (e.g. a render error caught by the error boundary) fail the test.
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
  const password = 'browser-test-password';
  const kbName = `Browser test ${Date.now()}`;

  await page.goto('/register');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByLabel('Confirm password').fill(password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('heading', { name: 'RagNex Dashboard' })).toBeVisible();

  await page.getByRole('button', { name: 'New knowledge base' }).click();
  await page.getByLabel('Name').fill(kbName);
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  await page.getByRole('link', { name: new RegExp(kbName) }).click();

  await page.getByLabel('Document file').setInputFiles({
    name: 'kestrel.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(DOC),
  });
  await page.getByRole('button', { name: 'Upload document' }).click();
  await expect(page.getByText('kestrel.md')).toBeVisible();
  // The list refreshes by itself while the document is processed.
  await expect(page.getByText('Status: indexed')).toBeVisible({ timeout: 150_000 });

  await page.goto('/chat');
  await page.getByLabel(kbName).check();
  await page.getByRole('button', { name: 'New', exact: true }).click();
  await page.getByPlaceholder(/Ask a question about your documents/).fill('How much power does the Zephyr solar array produce?');
  await page.getByRole('button', { name: 'Send' }).click();

  await expect(page.getByText('According to the documentation').first()).toBeVisible({ timeout: 60_000 });
  const citations = page.getByRole('button', { name: /^\d+ citations?$/ });
  await expect(citations).toBeVisible();
  await citations.click();
  await expect(page.getByRole('heading', { name: /^Chunk #/ })).toBeVisible();
  await expect(page.getByText(/Zephyr solar array/).last()).toBeVisible();

  await expect(page.getByText('Something went wrong')).toHaveCount(0);
  expect(errors).toEqual([]);
});
