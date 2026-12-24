import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

test.use({ reducedMotion: 'reduce' } as object)
const pdf = (name: string) => ({ name, mimeType: 'application/pdf', buffer: Buffer.from('x') })
const LONG = { timeout: 40_000 }
const OVERTIME = 'What is the maximum number of overtime hours I can work in a month?'

async function fine(page: Page, name: string) {
  const { violations } = await new AxeBuilder({ page: page as never }).analyze()
  expect(violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${name} ${v.id}: ${v.nodes.map((n) => n.target).join(' | ')}`)).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${name} scrolls sideways`).toBeLessThanOrEqual(0)
  await page.screenshot({ path: `test-results/look/agent-${name}-${page.viewportSize()!.width}.png` })
}
/** A finished agent, on its chat. */
async function finished(page: Page) {
  await page.goto('/new?scenario=hr&speed=60')
  await page.getByLabel('In a sentence or two').fill('I need an assistant that answers HR questions.')
  await page.locator('input[type=file]').setInputFiles([pdf('leave_policy.pdf'), pdf('employee_benefits_handbook.pdf')])
  await page.getByRole('button', { name: 'Build it without asking me anything' }).click()
  await page.getByRole('link', { name: 'Chat with it' }).click(LONG)
}
const go = (page: Page, name: string) => page.getByRole('navigation', { name: 'This agent' }).getByRole('link', { name }).click()

for (const [size, viewport] of Object.entries({ computer: { width: 1100, height: 700 }, phone: { width: 390, height: 800 } }))
  test(`living with an agent, on a ${size}`, async ({ page }) => {
    test.setTimeout(110_000)
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.setViewportSize(viewport)
    await finished(page)

    await page.getByLabel('Your question').fill(OVERTIME)
    await page.keyboard.press('Enter')
    await expect(page.getByText('salary_and_payroll_procedures.docx')).toBeVisible()
    await page.getByRole('button', { name: 'This is wrong' }).click()
    await page.getByLabel('The right answer').fill('40 hours, approved in advance')
    await fine(page, 'chat')
    await page.getByRole('button', { name: 'Save the right answer' }).click()
    await expect(page.getByText(/next time the agent is tested/)).toBeVisible()

    await page.getByLabel('Your question').fill('How many days of annual leave do shore staff get compared to the general handbook?')
    await page.getByRole('button', { name: 'Ask' }).click()
    await page.getByRole('link', { name: 'Pick the right one' }).click()
    await page.getByText('24 working days per calendar year', { exact: true }).click()
    await expect(page.getByText(/It will answer “24 working days/)).toBeVisible()
    await fine(page, 'conflict')

    await go(page, 'Results')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('It answers things it should leave alone')
    await fine(page, 'results')

    await go(page, 'Files')
    await page.locator('input[multiple]').setInputFiles(pdf('mobile_phones.pdf'))
    await expect(page.getByText('Waiting for a test')).toBeVisible()
    await fine(page, 'files')
    await page.getByRole('button', { name: 'Test the changes' }).click()
    await page.getByRole('link', { name: 'See what changed' }).click(LONG)
    await expect(page.getByRole('heading', { name: /Now passes/ })).toBeVisible()
    await fine(page, 'changes')

    await go(page, 'Versions')
    await fine(page, 'versions')
    await page.getByRole('button', { name: 'Go back to version 1' }).click()
    await fine(page, 'confirm')
    await page.getByRole('button', { name: 'Go back', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Go back to version 2' })).toBeVisible()
    await expect(page.getByText('Not ready').first()).toBeVisible()
    expect(errors).toEqual([])
  })

test('the same by keyboard alone', async ({ page }) => {
  test.setTimeout(110_000)
  await page.setViewportSize({ width: 1100, height: 700 })
  await finished(page)
  const tabTo = async (name: string | RegExp) => {
    for (let i = 0; i < 120; i++) {
      await page.keyboard.press('Tab')
      const label = await page.evaluate(() => {
        const e = document.activeElement as HTMLInputElement | null
        return e ? e.getAttribute('aria-label') ?? (e.labels?.[0]?.textContent || e.textContent || '') : ''
      })
      if (typeof name === 'string' ? label.trim() === name : name.test(label)) return
    }
    throw new Error(`Tab never reached ${name}`)
  }
  await tabTo('Your question')
  await page.keyboard.type('How many days of annual leave do shore staff get compared to the general handbook?')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: 'Pick the right one' })).toBeVisible()
  await page.keyboard.press('Shift+Tab')
  await tabTo('Results')
  await page.keyboard.press('Enter')
  await tabTo(/^Failed: /)
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Enter')
  await expect(page.locator('[aria-pressed=true]')).toBeFocused()
  await page.goto(page.url().replace('/results', '/conflicts/k0'))
  await tabTo(/22 working days/)
  await page.keyboard.press('ArrowDown')
  await expect(page.getByText(/It will answer “24 working days/)).toBeVisible()
  await tabTo('Files')
  await page.keyboard.press('Enter')
  await tabTo('Test the changes')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: 'See what changed' })).toBeVisible(LONG)
  await tabTo('See everything')
  await page.keyboard.press('Enter')
  await tabTo('Versions')
  await page.keyboard.press('Enter')
  await tabTo('Go back to version 1')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Go back to version 2' })).toBeVisible()
})
