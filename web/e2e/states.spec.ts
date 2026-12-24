import { expect, test, type Page } from '@playwright/test'
import { serve } from './fake'

// With reduced motion every state is drawn once and holds still, so it can be looked at.
test.use({ reducedMotion: 'reduce' } as object)

const SIZES = { desktop: { width: 1100, height: 700 }, phone: { width: 390, height: 800 } }
const STATES: Record<string, { state: Parameters<typeof serve>[1]; text: string | RegExp }> = {
  start: { state: { asked: 0, agent: { progress: { phase: 'reading', draft_ready: false, questions: null, scores: [], last_event_id: 3 } } }, text: 'Pulling in your files' },
  line: { state: { asked: 0, agent: { waiting_behind: 2, progress: { phase: 'checking', draft_ready: false, questions: null, scores: [], last_event_id: 9 } } }, text: /2 builds are ahead/ },
  testing: { state: { total: 20, asked: 11 }, text: /of 11 passed so far, out of 20/ },
  eighty: { state: { total: 80, asked: 60 }, text: /of 60 passed so far, out of 80/ },
  paused: { state: { asked: 13, agent: { stage: 'paused', reason: { code: 'allowance_used_up', retry_at: '2030-01-02T15:00:00Z' } } }, text: /13 answers so far are saved/ },
  key: { state: { asked: 13, agent: { stage: 'paused', reason: { code: 'key_refused' } } }, text: 'Your key was refused' },
  thin: { state: { asked: 0, agent: { stage: 'failed', reason: { code: 'too_little_material' } } }, text: 'Not enough to test it on' },
  ready: { state: { agent: { stage: 'ready', verdict: 'ready' } }, text: 'It’s ready' },
  notready: { state: { agent: { stage: 'ready', verdict: 'not_ready' } }, text: 'Not ready yet' },
}
async function check(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 'sideways scrolling').toBeLessThanOrEqual(0)
  await page.screenshot({ path: `test-results/look/${name}.png` })
}

for (const [size, viewport] of Object.entries(SIZES))
  test.describe(size, () => {
    test.use({ viewport })
    for (const [name, { state, text }] of Object.entries(STATES))
      test(name, async ({ page }) => {
        const errors: string[] = []
        page.on('pageerror', (e) => errors.push(e.message))
        await page.goto(await serve(page, state))
        await expect(page.getByText(text).first()).toBeVisible()
        await expect(page.locator('canvas').first()).toHaveClass(/ready/, { timeout: 40_000 })
        await page.waitForTimeout(300)
        await check(page, `${name}-${size}`)
        expect(errors).toEqual([])
      })
  })

test('very long names and questions wrap on a small phone', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  await page.goto(await serve(page, { long: true, name: 'A'.repeat(80), agent: { stage: 'ready', verdict: 'not_ready' } }))
  await page.getByRole('list', { name: 'Test questions' }).getByRole('button').first().click()
  const card = page.getByRole('dialog')
  await expect(card).toBeVisible()
  const box = (await card.boundingBox())!
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(360)
  expect(box.y).toBeGreaterThanOrEqual(0)
  await check(page, 'long-phone')
})
