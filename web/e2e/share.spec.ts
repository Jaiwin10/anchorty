import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

test.use({ reducedMotion: 'reduce' } as object)
const pdf = (name: string) => ({ name, mimeType: 'application/pdf', buffer: Buffer.from('x') })
async function fine(page: Page, name: string) {
  const { violations } = await new AxeBuilder({ page: page as never }).analyze()
  expect(violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${name} ${v.id}: ${v.nodes.map((n) => n.target).join(' | ')}`)).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${name} scrolls sideways`).toBeLessThanOrEqual(0)
}

for (const [size, viewport] of Object.entries({ computer: { width: 1100, height: 700 }, phone: { width: 360, height: 740 } }))
  test(`signing in, helpers and sharing, on a ${size}`, async ({ page }) => {
    test.setTimeout(90_000)
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.setViewportSize(viewport)
    await page.goto('/new?scenario=hr&speed=200')
    await page.getByLabel('In a sentence or two').fill('I need an assistant that answers HR questions.')
    await page.locator('input[type=file]').setInputFiles([pdf('leave_policy.pdf')])
    await page.getByRole('button', { name: 'Build it without asking me anything' }).click()
    await page.getByRole('link', { name: 'Chat with it' }).click({ timeout: 40_000 })

    await page.getByRole('navigation', { name: 'This agent' }).getByRole('link', { name: 'Share' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in to share it' })).toBeVisible()
    await page.getByRole('banner').getByRole('button', { name: 'Sign in' }).click()
    await fine(page, 'sign in')
    await page.getByRole('dialog').getByRole('button', { name: 'Sign in with Google' }).click()

    const link = page.getByRole('switch', { name: 'Public link' })
    await link.focus()
    await page.keyboard.press('Space')
    await fine(page, 'warning')
    await page.getByRole('button', { name: 'Turn on the link' }).click()
    const url = await page.getByLabel('Link to chat with it').inputValue()
    await page.getByRole('switch', { name: 'On your website' }).click()
    await page.getByRole('switch', { name: 'Show the questions and file names' }).click()
    await page.getByLabel('What is it for?').fill('Intranet')
    await page.getByRole('button', { name: 'Make a key' }).click()
    await expect(page.getByLabel('Your new key')).toBeVisible()
    await fine(page, 'share')

    await page.getByRole('banner').getByRole('link', { name: 'Your helpers' }).click()
    await expect(page.getByText('Scored 83 out of 100')).toBeVisible()
    await fine(page, 'helpers')
    expect(await page.getByText('Scored 83 out of 100').evaluate((p) => getComputedStyle(p).color)).toBe('rgb(16, 31, 92)') // axe can't see the drawn sand behind it
    const picture = (await page.getByRole('list', { name: 'Your helpers' }).locator('img').boundingBox())!
    expect(await page.evaluate(([x, y]) => document.elementFromPoint(x!, y!)?.tagName, [picture.x + picture.width / 2, picture.y + picture.height / 2])).toBe('A')
    await page.getByRole('button', { name: /^Delete/ }).click()
    await fine(page, 'delete')
    await page.getByRole('button', { name: 'Keep it' }).click()
    await page.getByRole('banner').getByRole('link', { name: 'Account' }).click()
    await expect(page.getByRole('heading', { name: 'Signed in with Google' })).toBeVisible()
    await fine(page, 'account')

    await page.goto(url)
    await page.getByRole('list', { name: 'Try asking' }).getByRole('button').first().click()
    await expect(page.getByText(/paid study leave days per calendar year/)).toBeVisible()
    await fine(page, 'public chat')
    await page.getByRole('link', { name: 'Tested: 19 of 24 passed' }).click()
    await expect(page.getByRole('heading', { name: 'Every question it was asked' })).toBeVisible()
    await page.locator('summary').first().click()
    await fine(page, 'proof')
    expect(errors).toEqual([])
  })
