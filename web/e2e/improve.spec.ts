import { expect, test, type Page } from '@playwright/test'
import { fine as reachable, pressable } from './fine'

test.use({ reducedMotion: 'reduce' } as object)
const go = (page: Page, name: string) => page.getByRole('navigation', { name: 'This agent' }).getByRole('link', { name }).click()
const at = (page: Page, path: string) => page.goto(`${path}?scenario=showcase&speed=20`)
async function fine(page: Page, name: string) {
  await reachable(page, name)
  await pressable(page, name)
}

for (const [size, viewport] of Object.entries({ computer: { width: 1280, height: 800 }, phone: { width: 360, height: 740 } }))
  test.describe(size, () => {
    test.use({ viewport })
    test.setTimeout(30_000)
    let errors: string[]
    test.beforeEach(({ page }) => {
      errors = []
      page.on('pageerror', (e) => errors.push(e.message))
    })
    test.afterEach(() => expect(errors).toEqual([]))

    test('what visitors needed, and putting it right', async ({ page }) => {
      await at(page, '/agents/show-hr/visitors')
      await expect(page.getByRole('region', { name: 'Message from kim@example.com' })).toBeVisible()
      await page.getByRole('button', { name: /^sam\.rivera@example\.com/ }).click()
      const letter = page.getByRole('region', { name: 'Message from sam.rivera@example.com' })
      await letter.getByText('Their conversation').click()
      await expect(letter.getByText('How do I claim back travel costs?')).toBeVisible()
      await page.getByRole('button', { name: 'Who do I tell when I’m running late? Asked once' }).click()
      const question = page.getByRole('region', { name: 'The question' })
      await expect(question.getByRole('heading', { name: 'Who do I tell when I’m running late?' })).toBeInViewport()
      await question.getByRole('button', { name: 'Put this right' }).click()
      await fine(page, 'visitors')
      await letter.getByRole('button', { name: /^Delete/ }).click()
      await fine(page, 'delete a message')
      await page.getByRole('button', { name: 'Delete it' }).click()
      await expect(page.getByRole('list', { name: 'Messages for you' }).getByRole('button')).toHaveCount(2)
    })

    test('trying another AI model', async ({ page }) => {
      await at(page, '/agents/show-hr/results')
      await page.getByRole('link', { name: 'Try another AI model' }).click()
      await expect(page.getByRole('region', { name: /^qwen\/qwen3-32b next to/ })).toBeVisible()
      await page.getByRole('listitem', { name: 'openai/gpt-oss-20b' }).getByRole('button').click()
      await expect(page.getByRole('region', { name: /^openai\/gpt-oss-20b next to/ })).toBeVisible()
      await fine(page, 'models')
      await page.getByLabel('AI model', { exact: true }).selectOption({ index: 1 })
      await page.getByRole('button', { name: 'Try it' }).click()
      await expect(page.getByRole('button', { name: 'Stop it' })).toBeVisible()
      await fine(page, 'models going')
      await expect(page.getByRole('button', { name: 'Stop it' })).toBeHidden({ timeout: 30_000 })
      await page.getByRole('button', { name: /^Switch to / }).click()
      await fine(page, 'switch')
      await page.getByRole('button', { name: 'Switch', exact: true }).click()
      await expect(page.getByText('Chosen for the next test')).toBeVisible()
    })

    test('web pages, photos and the daily look', async ({ page }) => {
      await at(page, '/agents/show-hr/files')
      await page.locator('input[multiple]').setInputFiles([{ name: 'receipt.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64') }])
      await expect(page.getByText('1 scanned page not read yet. The next test reads up to 60.')).toBeVisible()
      await page.getByLabel('Or add a web page').fill('shop.example/returns')
      await page.keyboard.press('Enter')
      await expect(page.getByRole('link', { name: /^shop\.example ?\/returns$/ })).toBeVisible()
      await page.getByRole('radio', { name: /^Test the changes too/ }).click()
      await page.getByRole('button', { name: 'Check now' }).click()
      await expect(page.getByRole('region', { name: 'Your web pages' }).getByRole('status')).not.toBeEmpty()
      await fine(page, 'files')
    })

    test('sharing it with people and with other AI apps', async ({ page }) => {
      await at(page, '/agents/show-hr/share')
      await expect(page.locator('[data-copy]')).toContainText('Tested: 19 of 24 passed')
      await page.getByLabel('What is it for?').fill('Claude')
      await page.getByRole('button', { name: 'Make a key' }).click()
      await fine(page, 'share')
      await page.getByRole('tab', { name: 'Claude Code' }).focus()
      await page.keyboard.press('ArrowRight')
      await expect(page.getByLabel('Settings for the app')).toBeVisible()
      await fine(page, 'share other apps')
      await go(page, 'Visitors')
      await expect(page.getByRole('heading', { name: 'What visitors needed' })).toBeVisible()
    })

    test('a visitor marks an answer and leaves a message', async ({ page }) => {
      await at(page, '/a/demo-show')
      await page.getByRole('list', { name: 'Try asking' }).getByRole('button').first().click()
      await page.getByRole('button', { name: 'Not helpful' }).click()
      await expect(page.getByRole('button', { name: 'Not helpful' })).toHaveAttribute('aria-pressed', 'true')
      await page.getByRole('button', { name: 'Leave a message for its owner' }).click()
      await fine(page, 'visitor writing')
      await page.getByLabel('How can they reach you?').fill('kim@example.com')
      await page.getByRole('button', { name: 'Send message' }).click()
      await expect(page.getByText(/^Sent\./)).toBeVisible()
      await fine(page, 'visitor sent')
    })

    test('reading scanned pages', async ({ page }) => {
      await page.goto('/new?scenario=showcase&speed=0.4')
      await page.getByLabel('In a sentence or two').fill('Helps staff with travel')
      await page.locator('input[type=file]').setInputFiles([{ name: 'receipt.png', mimeType: 'image/png', buffer: Buffer.from('x') }])
      await fine(page, 'describe with a photo')
      await page.getByRole('button', { name: 'Read my files' }).click()
      await expect(page.getByRole('heading', { name: 'Reading scanned pages' })).toBeVisible()
      await expect(page.getByText('Page 1 of 1, now receipt.png.')).toBeVisible()
      await fine(page, 'reading a scan')
    })
  })
