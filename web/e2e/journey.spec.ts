import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const FILES = [{ name: 'ship_spares_catalogue.csv', mimeType: 'text/csv', buffer: Buffer.from('a,b') }, { name: 'org chart scan.pdf', mimeType: 'application/pdf', buffer: Buffer.from('x') }]
const BRIEF = 'I need an assistant that helps procurement staff find ship spare parts.'
const START = '/new?scenario=procurement&speed=12'
const LONG = { timeout: 45_000 }

async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page: page as never }) // axe brings its own copy of the Playwright types
    .analyze()
  expect(violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(' | ')}`)).toEqual([])
}
async function finished(page: Page) {
  await expect(page.getByRole('heading', { name: 'Ready, with caveats' })).toBeVisible(LONG)
  await expect(page.getByText(/It passed 23 of 24 questions/)).toBeVisible()
}

test.describe('with reduced motion', () => {
  test.use({ reducedMotion: 'reduce' } as object)
  for (const [size, viewport] of Object.entries({ desktop: { width: 1100, height: 700 }, phone: { width: 390, height: 800 } }))
    test(`from a description to a result, on a ${size}`, async ({ page }) => {
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      await page.setViewportSize(viewport)
      await page.goto(START)
      await page.getByLabel('In a sentence or two').fill(BRIEF)
      await page.locator('input[type=file]').setInputFiles(FILES)
      await expect(page.getByText('No text in it, only pictures. Skipped.')).toBeVisible()
      await accessible(page)
      await page.getByRole('button', { name: 'Read my files' }).click()

      await page.getByLabel('Your answer').fill('Only the raw values')
      await accessible(page)
      await page.getByRole('button', { name: 'Save answer' }).click()
      await page.getByRole('button', { name: 'Skip this one' }).click()
      await page.getByRole('button', { name: 'Skip this one' }).click()

      await expect(page.getByRole('region', { name: 'It can answer' })).toBeVisible()
      await accessible(page)
      await page.getByRole('button', { name: 'Build this agent' }).click()
      await finished(page)
      await accessible(page)
      await page.reload()
      await finished(page)
      expect(errors).toEqual([])
    })

  test('by keyboard alone', async ({ page }) => {
    await page.setViewportSize({ width: 1100, height: 700 })
    await page.goto(START)
    await page.getByLabel('In a sentence or two').waitFor()
    const tabTo = async (name: string | RegExp) => {
      for (let i = 0; i < 80; i++) {
        await page.keyboard.press('Tab')
        const label = await page.evaluate(() => {
          const e = document.activeElement as HTMLInputElement | null
          return e ? e.getAttribute('aria-label') ?? (e.labels?.[0]?.textContent || e.textContent || '') : ''
        })
        if (typeof name === 'string' ? label.trim() === name : name.test(label)) return
      }
      throw new Error(`Tab never reached ${name}`)
    }
    await tabTo('In a sentence or two')
    await page.keyboard.type(BRIEF)
    await tabTo(/choose files/)
    await page.locator('input[type=file]').setInputFiles(FILES[0]!) // the file window itself belongs to the system
    await expect(page.getByRole('button', { name: 'Read my files' })).toBeEnabled()
    await page.getByLabel('In a sentence or two').focus()
    await tabTo('Read my files')
    await page.keyboard.press('Enter')
    for (let i = 1; i <= 3; i++) {
      await expect(page.getByText(`Question ${i} of 3`)).toBeVisible()
      await tabTo('Skip this one')
      await page.keyboard.press('Enter')
    }
    await expect(page.getByRole('button', { name: 'Build this agent' })).toBeVisible()
    await tabTo('Build this agent')
    await page.keyboard.press('Enter')
    await finished(page)
    await tabTo(/^Failed: /)
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toBeHidden()
  })
})

test('with full motion, closing halfway and coming back shows where the build is', async ({ page }) => {
  await page.setViewportSize({ width: 640, height: 420 })
  await page.goto('/new?scenario=hr&speed=2')
  await page.getByLabel('In a sentence or two').fill(BRIEF)
  await page.locator('input[type=file]').setInputFiles(FILES[0]!)
  await page.getByRole('button', { name: 'Build it without asking me anything' }).click()
  await expect(page.getByText(/passed so far, out of 24/)).toBeVisible(LONG)
  const before = Number(await page.getByRole('progressbar').getAttribute('aria-valuenow'))
  await page.reload()
  await expect(page.getByRole('progressbar')).toBeVisible()
  expect(Number(await page.getByRole('progressbar').getAttribute('aria-valuenow'))).toBeGreaterThanOrEqual(before)
})

test('text fields keep the normal cursor', async ({ page }) => {
  await page.goto(START)
  const box = page.getByLabel('In a sentence or two')
  await box.hover()
  await page.mouse.move(300, 300, { steps: 3 })
  await box.hover()
  await expect(page.locator('html')).toHaveClass(/anchor-cursor/)
  expect(await box.evaluate((e) => getComputedStyle(e).cursor)).not.toBe('none')
  expect(await page.locator('h1').evaluate((e) => getComputedStyle(e).cursor)).toBe('none')
})
