import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const START = '/?scenario=hr&speed=8'
const loader = (page: Page) => page.getByRole('progressbar', { name: 'Loading' })
const crossings = (page: Page) => page.evaluate(() => (window as unknown as { crossings: number }).crossings)
const y = (page: Page) => page.evaluate(() => Math.round(scrollY))
const serious = async (page: Page) => (await new AxeBuilder({ page: page as never }).analyze()).violations.filter((v) => ['serious', 'critical'].includes(v.impact ?? '')).map((v) => `${v.id}: ${v.nodes[0]?.target}`)

for (const [name, viewport, touch] of [['a computer', { width: 1000, height: 660 }, false], ['a phone', { width: 390, height: 800 }, true]] as const)
  test.describe(name, () => {
    test.use({ viewport, hasTouch: touch })
    test.setTimeout(90_000) // every frame is drawn without a graphics card here
    test(`the way in, on ${name}`, async ({ page }) => {
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      await page.addInitScript(() => {
        const w = window as unknown as { crossings: number }, real = document.startViewTransition.bind(document)
        w.crossings = 0
        document.startViewTransition = ((...a: Parameters<typeof real>) => { w.crossings++; return real(...a) }) as typeof document.startViewTransition
      })
      await page.goto(START)
      await expect(loader(page)).toBeVisible()
      await expect(loader(page)).toBeHidden({ timeout: 6000 })
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
      expect(await serious(page)).toEqual([])

      const box = page.getByRole('textbox', { name: 'What should it do?' })
      await box.fill('An assistant for HR questions')
      await page.getByRole('button', { name: 'Build this agent' }).click()
      await expect(page).toHaveURL(/\/new/)
      expect(await page.evaluate(() => document.documentElement.dataset.way)).toBe('down')
      await expect(page.getByLabel('In a sentence or two')).toHaveValue('An assistant for HR questions')

      await page.goBack()
      await expect(page.getByRole('heading', { level: 1, name: 'Build an agent that holds.' })).toBeAttached()
      expect(await page.evaluate(() => document.documentElement.dataset.way)).toBe('up')
      await expect(loader(page)).toHaveCount(0)
      await expect(page.getByRole('link', { name: 'Carry on where you left off' })).toBeVisible()

      const cards = page.getByRole('list', { name: 'Tested questions' })
      await cards.scrollIntoViewIfNeeded()
      await page.getByRole('button', { name: 'Next' }).click()
      await expect(cards.locator('[data-front]')).toHaveCount(1)
      await expect.poll(() => cards.evaluate((l) => [...l.children].findIndex((c) => (c as HTMLElement).dataset.front))).toBe(3)
      await expect.poll(() => cards.evaluate((l) => { const c = l.children[3]!.getBoundingClientRect(); return Math.abs(c.left + c.width / 2 - innerWidth / 2) })).toBeLessThan(6)

      const ready = page.getByRole('article', { name: 'Meridian Spares Assistant' })
      await ready.getByRole('button', { name: 'See the proof' }).click()
      await expect(ready.getByRole('button', { name: 'Turn it back' })).toBeFocused()
      await expect(ready.getByText('23 of 24')).toBeVisible()
      await page.waitForTimeout(1000)
      expect(await serious(page)).toEqual([])

      const last = page.getByRole('link', { name: 'Build an agent' }).last()
      await last.scrollIntoViewIfNeeded()
      const before = await y(page), crossed = await crossings(page)
      await last.click()
      await expect(page.getByRole('heading', { level: 1, name: 'What should it do?' })).toBeFocused()
      expect(await crossings(page)).toBe(crossed + 1)
      await expect.poll(() => y(page)).toBe(0)
      await page.goBack()
      await expect.poll(async () => Math.abs((await y(page)) - before)).toBeLessThan(5)
      expect(errors).toEqual([])
    })
  })

test('without 3D a picture takes its place and nothing is missing', async ({ page }) => {
  await page.route(/\/Scene(\.ts|-)/, (r) => r.abort())
  await page.goto(START)
  await expect(loader(page)).toBeHidden({ timeout: 5000 })
  const title = page.getByRole('heading', { level: 1, name: 'Build an agent that holds.' })
  expect(await title.evaluate((h) => getComputedStyle(h).color)).toBe('rgb(16, 31, 92)')
  await page.getByRole('textbox', { name: 'What should it do?' }).fill('Something')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/new/)
})

test('with less motion there is no loader and pages change at once', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto(START)
  await expect(page.getByRole('textbox', { name: 'What should it do?' })).toBeVisible()
  await expect(loader(page)).toHaveCount(0)
  await page.getByRole('link', { name: 'Build an agent' }).first().click()
  await expect(page.getByRole('heading', { level: 1, name: 'What should it do?' })).toBeFocused()
  expect(await page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running').length)).toBe(0)
})

test('the home page by keyboard alone', async ({ page }) => {
  await page.goto(START)
  await page.keyboard.press('Tab') // ends the loader too
  await expect(loader(page)).toHaveCount(0)
  const reach = async (name: string) => {
    for (let i = 0; i < 25; i++) {
      if (await page.evaluate((n) => (document.activeElement?.getAttribute('aria-label') ?? document.activeElement?.textContent) === n, name)) return
      await page.keyboard.press('Tab')
    }
    throw new Error(`Never reached ${name}`)
  }
  await reach('Tested questions')
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => page.getByRole('list', { name: 'Tested questions' }).evaluate((l) => [...l.children].findIndex((c) => (c as HTMLElement).dataset.front))).toBe(3)
  await reach('See the proof')
  await page.keyboard.press('Space')
  await expect(page.getByRole('button', { name: 'Turn it back' })).toBeFocused()
  await reach('Build an agent')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/new/)
})

test('words over the halftone are easy enough to read, and nothing falls off a card at 320 px', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto(START)
  for (const width of [1000, 390]) {
    await page.setViewportSize({ width, height: 700 })
    const words = page.getByText('These are real questions two example agents were asked.')
    await words.scrollIntoViewIfNeeded()
    await page.waitForTimeout(600)
    await words.evaluate((p) => { p.style.color = 'transparent' })
    const shot = (await words.screenshot()).toString('base64')
    await words.evaluate((p) => { p.style.color = '' })
    const worst = await page.evaluate(async (data) => {
      const img = new Image()
      img.src = `data:image/png;base64,${data}`
      await img.decode()
      const c = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height }), g = c.getContext('2d')!
      g.drawImage(img, 0, 0)
      const d = g.getImageData(0, 0, c.width, c.height).data, part = (v: number) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)
      const light = (r: number, gr: number, b: number) => 0.2126 * part(r) + 0.7152 * part(gr) + 0.0722 * part(b)
      let most = 0
      for (let i = 0; i < d.length; i += 4) most = Math.max(most, light(d[i]!, d[i + 1]!, d[i + 2]!))
      return (light(247, 233, 198) + 0.05) / (most + 0.05)
    }, shot)
    expect(worst).toBeGreaterThanOrEqual(4.5)
  }
  await page.setViewportSize({ width: 320, height: 640 })
  const card = page.getByRole('article', { name: 'HR Policy Assistant' })
  await card.getByRole('button', { name: 'See the proof' }).click()
  const back = (await card.locator('[data-side=back]').boundingBox())!, button = (await card.getByRole('button', { name: 'Turn it back' }).boundingBox())!
  expect(button.y + button.height).toBeLessThanOrEqual(back.y + back.height - 10)
})
