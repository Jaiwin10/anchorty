import AxeBuilder from '@axe-core/playwright'
import { expect, type Page } from '@playwright/test'

/** Nobody is shut out and nothing scrolls sideways. Leaves a picture to look at. */
export async function fine(page: Page, name: string) {
  const { violations } = await new AxeBuilder({ page: page as never }).analyze() // axe brings its own copy of the Playwright types
  expect(violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${name} ${v.id}: ${v.nodes.map((n) => n.target).join(' | ')}`)).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${name} scrolls sideways`).toBeLessThanOrEqual(0)
  await page.screenshot({ path: `test-results/look/${name.replaceAll(' ', '-')}-${page.viewportSize()!.width}.png`, fullPage: true })
}

/** Everything to press is big enough for a thumb, except links inside a sentence. */
export async function pressable(page: Page, name: string) {
  const small = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>('main button, main a, main summary, main select, main input:not([type=file]), main textarea, main [role=tab]')].flatMap((el) => {
      const own = (el.matches('[type=radio], [type=checkbox]') ? el.closest('label')! : el).getBoundingClientRect(), after = getComputedStyle(el, '::after')
      // Some have a larger area laid over what's around them.
      let height = own.height, around: Element | null = el
      if (after.content !== 'none' && after.position === 'absolute' && after.pointerEvents !== 'none') {
        while (around && getComputedStyle(around).position === 'static') around = around.parentElement
        height = Math.max(height, around!.getBoundingClientRect().height - parseFloat(after.top) - parseFloat(after.bottom))
      }
      const words = el.tagName === 'A' && /^(P|SMALL|B|SPAN)$/.test(el.parentElement!.tagName) && el.parentElement!.textContent!.trim() !== el.textContent!.trim()
      return !own.width || words || el.closest('[aria-hidden=true]') || height >= 44 ? [] : [`${el.tagName} “${(el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 40)}” ${Math.round(own.width)}×${Math.round(height)}`]
    }))
  expect(small, `${name}: too small to press`).toEqual([])
}
