import { expect, test } from '@playwright/test'
import { fine } from './fine'

test.skip(!process.env.REAL_SERVER, 'needs the real server: see playwright.config.ts')
test.use({ baseURL: 'http://localhost:8123', reducedMotion: 'reduce', viewport: { width: 1000, height: 640 } } as object)

const file = (name: string, text: string) => ({ name, mimeType: 'text/plain', buffer: Buffer.from(text) })
const FILES = [
  file('leave_policy.txt', 'ANNUAL LEAVE POLICY\n\n1. Entitlement\nAll shore staff receive 24 days of paid annual leave per calendar year. Leave accrues at 2 days per completed month of service.\n\n2. Carry forward\nEmployees may carry forward up to 5 unused days into the next year. Carried days expire on 31 March.\n\n3. Sick leave\nShore staff are entitled to 10 days of paid sick leave per year. A medical certificate is required for absences longer than 2 consecutive days.\n'),
  file('employee_handbook.md', 'EMPLOYEE HANDBOOK - BENEFITS AND PAY\n\nPayroll\nSalaries are paid on the 25th day of each month by bank transfer. If the 25th falls on a weekend, payment is made on the preceding Friday.\n\nAnnual leave summary\nThe handbook states that shore staff receive 22 days of annual leave per year, subject to the leave policy.\n\nParental leave\nPrimary caregivers receive 16 weeks of paid parental leave after 12 months of continuous service.\n'),
  file('allowances.csv', 'allowance,amount_usd,frequency\nMeal allowance,12,daily\nTravel allowance,350,monthly\nRemote work stipend,60,monthly\n'),
]
const RESULT = /^(It’s ready|Ready, with caveats|Not ready yet)$/

test('a guest with a key goes from a description to a tested agent, reloading halfway', async ({ page }) => {
  test.setTimeout(110_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByLabel('What should it do?').fill('I need an assistant that answers HR questions.')
  await page.getByRole('button', { name: 'Build this agent' }).click()
  await expect(page.getByLabel('In a sentence or two')).toHaveValue('I need an assistant that answers HR questions.')
  await page.getByLabel('Your key').fill('gsk_test_key_12345678')
  await page.getByRole('button', { name: 'Save key' }).click()
  await expect(page.getByText(/Groq key ending 5678/)).toBeVisible()
  await page.locator('input[type=file]').setInputFiles([...FILES, file('empty.txt', '')])
  await expect(page.getByRole('button', { name: 'Read my files' })).toBeEnabled()
  await expect(page.getByText('No text in it, only pictures. Skipped.')).toBeVisible()
  // The description changes after the agent exists, and the page is reloaded.
  await page.getByLabel('In a sentence or two').fill('I need an assistant that answers HR policy questions for shore staff.')
  await page.reload()
  await expect(page.getByText('allowances.csv')).toBeVisible()
  await page.getByRole('button', { name: 'Read my files' }).click()

  await page.getByLabel('Your answer').fill('Shore staff only')
  await page.getByRole('button', { name: /Save answer/ }).click()
  await expect(page.getByText('Question 2 of 2')).toBeVisible()
  await page.getByRole('button', { name: 'Skip this one' }).click()

  const can = page.getByRole('region', { name: 'It can answer' })
  await expect(can).toBeVisible({ timeout: 20_000 })
  await expect(can.getByText('annual leave entitlement')).toBeVisible()
  const agent = await page.evaluate(async (id) => (await fetch(`/api/v1/agents/${id}`)).json(), page.url().split('/').at(-2))
  expect(agent.brief).toBe('I need an assistant that answers HR policy questions for shore staff.')
  await page.getByRole('button', { name: 'Build this agent' }).click()

  await expect(page.getByText(/passed so far, out of/)).toBeVisible({ timeout: 40_000 })
  // a fast build can be over at any moment, and the bar with it
  const progress = (without: number) => page.evaluate((n) => Number(document.querySelector('[role=progressbar]')?.getAttribute('aria-valuenow') ?? n), without)
  const at = await progress(0)
  await page.reload()
  await expect(page.getByRole('progressbar').or(page.getByRole('heading', { name: RESULT }))).toBeVisible()
  expect(await progress(100)).toBeGreaterThanOrEqual(at)

  await expect(page.getByRole('heading', { name: RESULT })).toBeVisible({ timeout: 60_000 })
  const { questions } = await page.evaluate(async (id) => (await fetch(`/api/v1/agents/${id}/results`)).json(), agent.id)
  const right = questions.filter((q: { passed: boolean }) => q.passed).length
  await expect(page.getByText(`It passed ${right} of ${questions.length} questions.`, { exact: false })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Test questions' }).getByRole('button')).toHaveCount(questions.length)
  expect(errors).toEqual([])
})

test('an agent is talked to, put right, given a new file, tested again and taken back', async ({ page }) => {
  test.setTimeout(118_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const nav = (name: string) => page.getByRole('navigation', { name: 'This agent' }).getByRole('link', { name }).click()
  const ask = async (text: string) => {
    const answers = page.getByRole('log').locator('blockquote, [class*=declined]'), before = await answers.count()
    await page.getByLabel('Your question').fill(text)
    await page.keyboard.press('Enter')
    await expect.poll(() => answers.count(), { timeout: 20_000 }).toBeGreaterThan(before)
  }
  await page.goto('/new')
  await page.getByLabel('In a sentence or two').fill('I need an assistant that answers HR policy questions for shore staff.')
  await page.getByLabel('Your key').fill('gsk_test_key_12345678')
  await page.getByRole('button', { name: 'Save key' }).click()
  await page.locator('input[type=file]').setInputFiles(FILES)
  await page.getByRole('button', { name: 'Build it without asking me anything' }).click()

  // the draft can be talked to while it is being tested
  await page.getByRole('link', { name: 'Chat with the draft' }).click({ timeout: 40_000 })
  await expect(page.getByText('Untested draft.')).toBeVisible()
  await ask('How many days of annual leave do shore staff get?')
  const watch = page.getByRole('link', { name: 'Watch the test' })
  if (await watch.isVisible()) await watch.click()
  else await page.goto(page.url().replace('/chat', '/build'))
  await page.getByRole('link', { name: 'Chat with it' }).click({ timeout: 60_000 })
  await expect(page.getByText('Untested draft.')).toBeHidden()

  // settle a disagreement, straight from the server's list of them
  const id = page.url().split('/').at(-2)!
  const conflicts = await page.evaluate(async (a) => (await fetch(`/api/v1/agents/${a}/conflicts`)).json(), id)
  if (conflicts.length) {
    await page.goto(`/agents/${id}/conflicts/${encodeURIComponent(conflicts[0].key)}`)
    await page.locator('label', { hasText: conflicts[0].statements[0].source }).first().click()
    await expect(page.getByText(/It will answer/)).toBeVisible()
  }
  await nav('Files')
  await page.getByLabel('Replace allowances.csv').setInputFiles(file('allowances_2027.csv', 'allowance,amount_usd,frequency\nMeal allowance,15,daily\nTravel allowance,350,monthly\nRemote work stipend,60,monthly\n'))
  await expect(page.getByText('allowances_2027.csv').or(page.getByText('2027')).first()).toBeVisible()
  await page.getByRole('button', { name: 'Test the changes' }).click()
  // the retest shows its own progress, never the finished build before it
  const bar = page.getByRole('progressbar')
  await expect(bar).toBeVisible()
  expect(Number(await bar.getAttribute('aria-valuenow'))).toBeLessThan(50)
  await expect(page.getByText('Writing the report')).toBeHidden()
  await page.waitForTimeout(1500)
  if (await bar.isVisible()) expect(Number(await bar.getAttribute('aria-valuenow'))).toBeLessThan(75)
  await page.getByRole('link', { name: 'See what changed' }).click({ timeout: 60_000 })
  await expect(page.getByRole('region', { name: 'What the last change did' })).toBeVisible()
  await nav('Results')
  await expect(page.getByRole('group').first()).toBeVisible()
  await nav('Versions')
  await page.getByRole('button', { name: 'Go back to version 1' }).click()
  await page.getByRole('button', { name: 'Go back', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Go back to version 2' })).toBeVisible()
  await nav('Files')
  await expect(page.getByLabel('Replace allowances.csv')).toBeAttached()
  await page.getByRole('button', { name: 'Remove allowances.csv' }).click()
  await page.getByRole('button', { name: 'Remove it' }).click()
  await expect(page.getByLabel('Replace allowances.csv')).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo file changes' }).click()
  await page.getByRole('button', { name: 'Undo them' }).click()
  await expect(page.getByLabel('Replace allowances.csv')).toBeAttached()
  console.log(`conflicts found: ${conflicts.length}`)
  expect(errors).toEqual([])
})

test('a guest signs in and keeps the work, shares it, and a stranger chats with it', async ({ page, browser }) => {
  test.setTimeout(110_000)
  // Google's own page: the person picks an account, or changes their mind.
  let answer = 'error=access_denied'
  const ada = `ada${Date.now()}` // the server may still know the last one
  await page.route('**/api/v1/auth/google/start*', async (route) => {
    const sent = await route.fetch({ maxRedirects: 0 }), there = new URL(sent.headers().location!)
    expect(there.origin).toBe('https://accounts.google.com')
    const asked = there.searchParams
    await route.fulfill({ response: sent, headers: { ...sent.headers(), location: `${asked.get('redirect_uri')}?${answer}&state=${asked.get('state')}` } })
  })
  const signIn = async (who: string) => {
    answer = who
    await page.getByRole('button', { name: 'Sign in with Google' }).click()
  }
  await page.goto('/new')
  await page.getByLabel('In a sentence or two').fill('I need an assistant that answers HR questions.')
  await page.getByLabel('Your key').fill('gsk_test_key_12345678')
  await page.getByRole('button', { name: 'Save key' }).click()
  await page.locator('input[type=file]').setInputFiles(FILES)
  await expect(page.getByRole('button', { name: 'Read my files' })).toBeEnabled()

  // half-way through describing it: changes their mind, then does sign in
  await page.getByRole('banner').getByRole('button', { name: 'Sign in' }).click()
  await signIn('error=access_denied')
  await expect(page.getByText('You didn’t sign in, so nothing has changed.')).toBeVisible()
  await page.getByRole('button', { name: 'Close this message' }).click()
  await page.getByRole('banner').getByRole('button', { name: 'Sign in' }).click()
  await signIn(`code=${ada}`)
  await expect(page.getByRole('banner').getByRole('link', { name: 'Account' })).toBeVisible()
  await expect(page.getByText('allowances.csv')).toBeVisible()
  await expect(page.getByText(/You’re not signed in/)).toHaveCount(0)
  await page.getByRole('button', { name: 'Build it without asking me anything' }).click()

  await page.waitForURL(/\/agents\/.+\/build/)
  const id = page.url().split('/')[4]
  await page.goto('/agents')
  await expect(page.getByText(/^(Reading your files|Checking what it can answer|Being built and tested)$/)).toBeVisible()
  await expect(page.getByText(/Scored \d+ out of 100/)).toBeVisible({ timeout: 60_000 }) // it's followed without reloading

  await page.goto(`/agents/${id}/share`)
  await page.getByRole('switch', { name: 'Public link' }).click()
  await page.getByRole('button', { name: 'Turn on the link' }).click()
  const url = await page.getByLabel('Link to chat with it').inputValue()
  expect(url).toMatch(/^http:\/\/localhost:8123\/a\//)
  await page.getByRole('switch', { name: 'On your website' }).click()
  await expect(page.getByLabel('Code for your website')).toHaveValue(/embed=1/)
  await page.getByLabel('What is it for?').fill('Intranet')
  await page.getByRole('button', { name: 'Make a key' }).click()
  const key = await page.getByLabel('Your new key').inputValue()
  const told = await page.request.post('/api/v1/ask', { headers: { Authorization: `Bearer ${key}` }, data: { text: 'How many days of annual leave do shore staff receive?' } })
  expect(told.ok()).toBe(true)

  const stranger = await (await browser.newContext({ viewport: { width: 390, height: 800 }, reducedMotion: 'reduce' })).newPage()
  await stranger.goto(url)
  await stranger.getByLabel('Your question').fill('How many days of annual leave do shore staff receive?')
  await stranger.keyboard.press('Enter')
  await expect(stranger.getByRole('log').locator('li').nth(1)).toContainText(/\w/)
  await expect(stranger.getByText('leave_policy.txt')).toHaveCount(0)
  await stranger.getByRole('link', { name: /^Tested: \d+ of \d+ passed/ }).click()
  await expect(stranger.getByText('Known weak spots.')).toBeVisible()
  // inside another website
  await stranger.setContent(`<iframe src="${url}?embed=1" style="width:360px;height:600px"></iframe>`)
  await expect(stranger.frameLocator('iframe').getByLabel('Your question')).toBeVisible()

  // the reply gets lost on the way: sending again finds the same answer, stored and counted once
  let lost = 0
  await page.route('**/chat', async (route) => {
    if (route.request().method() !== 'POST' || lost++) return route.continue()
    await route.fetch()
    await route.abort()
  })
  await page.goto(`/agents/${id}/chat`)
  await page.getByLabel('Your question').fill('When are salaries paid?')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Send again' }).click()
  await expect(page.getByText('Not sent.')).toHaveCount(0)
  await expect(page.getByRole('log').locator('li')).toHaveCount(2)
  const chats = await page.evaluate(async (a) => (await fetch(`/api/v1/agents/${a}/chats`)).json(), id)
  expect(chats).toHaveLength(1)
  expect((await page.evaluate(async ([a, c]) => (await fetch(`/api/v1/agents/${a}/chats/${c}`)).json(), [id, chats[0].id])).messages).toHaveLength(2)
  await page.goto(`/agents/${id}/share`)

  await page.getByRole('switch', { name: 'Public link' }).click()
  await expect(page.getByText(/Nobody can reach it by link/)).toBeVisible()
  await stranger.goto(url)
  await expect(stranger.getByRole('heading', { name: 'This link is switched off' })).toBeVisible()

  // someone else on this computer finds nothing, and the first person finds everything again
  await page.goto('/account')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/8123\/$/)
  await page.goto('/agents')
  await expect(page.getByRole('heading', { name: 'No helpers yet' })).toBeVisible()
  await page.getByRole('banner').getByRole('button', { name: 'Sign in' }).click()
  await signIn(`code=${ada}`)
  await expect(page.getByRole('list', { name: 'Your helpers' }).getByRole('listitem')).toHaveCount(1)
})

test('signing out while files are uploading leaves nothing for the next person', async ({ page }) => {
  await page.goto('/new')
  await page.getByLabel('In a sentence or two').fill('Private plans of the first person.')
  await page.getByLabel('Your key').fill('gsk_test_key_12345678')
  await page.getByRole('button', { name: 'Save key' }).click()
  await page.route('**/api/v1/auth/google/start*', async (route) => {
    const sent = await route.fetch({ maxRedirects: 0 }), asked = new URL(sent.headers().location!).searchParams
    await route.fulfill({ response: sent, headers: { ...sent.headers(), location: `${asked.get('redirect_uri')}?code=bob${Date.now()}&state=${asked.get('state')}` } })
  })
  await page.getByRole('banner').getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('button', { name: 'Sign in with Google' }).click()
  await page.getByRole('banner').getByRole('link', { name: 'Account' }).waitFor()
  let sent = 0
  await page.route('**/files', async (route) => {
    if (route.request().method() === 'POST') { sent++; await new Promise((r) => setTimeout(r, 2500)) }
    await route.continue().catch(() => {})
  })
  await page.locator('input[type=file]').setInputFiles(FILES)
  await expect.poll(() => sent).toBe(1)
  await page.getByRole('banner').getByRole('link', { name: 'Account' }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/8123\/$/)
  await page.waitForTimeout(3500)
  expect(sent).toBe(1)
  expect(await page.evaluate(async () => (await fetch('/api/v1/agents')).json())).toEqual([])
  expect(await page.evaluate(() => sessionStorage.getItem('anchorty-draft'))).toBeNull()
})

test('an agent learns from a web page and its visitors, tries another model and serves another AI app', async ({ page, browser }) => {
  test.setTimeout(115_000)
  await page.route('**/api/v1/auth/google/start*', async (route) => {
    const sent = await route.fetch({ maxRedirects: 0 }), asked = new URL(sent.headers().location!).searchParams
    await route.fulfill({ response: sent, headers: { ...sent.headers(), location: `${asked.get('redirect_uri')}?code=eve${Date.now()}&state=${asked.get('state')}` } })
  })
  await page.goto('/new')
  await page.getByRole('banner').getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('button', { name: 'Sign in with Google' }).click()
  await page.getByRole('banner').getByRole('link', { name: 'Account' }).waitFor()
  await page.getByLabel('In a sentence or two').fill('I need an assistant that answers HR questions.')
  await page.getByLabel('Your key').fill('gsk_test_key_12345678')
  await page.getByRole('button', { name: 'Save key' }).click()
  await page.getByLabel('Or add a web page').fill('https://shop.example/missing')
  await page.keyboard.press('Enter')
  await expect(page.getByText('There’s no page at this address.')).toBeVisible()
  await page.getByRole('button', { name: 'Remove https://shop.example/missing' }).click()
  await page.getByLabel('Or add a web page').fill('shop.example/returns')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: /^shop\.example ?\/returns$/ })).toBeVisible()
  await page.locator('input[type=file]').setInputFiles(FILES)
  await expect(page.getByRole('button', { name: 'Read my files' })).toBeEnabled()
  await fine(page, 'describe')
  await page.getByRole('button', { name: 'Build it without asking me anything' }).click()
  await page.getByRole('link', { name: 'Chat with it' }).click({ timeout: 60_000 })
  const nav = (name: string) => page.getByRole('navigation', { name: 'This agent' }).getByRole('link', { name }).click()

  await nav('Share')
  await page.getByRole('switch', { name: 'Public link' }).click()
  await page.getByRole('button', { name: 'Turn on the link' }).click()
  await page.getByRole('switch', { name: 'Let people leave you a message' }).click()
  await page.getByLabel('Or write one').fill('When are salaries paid?')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('list', { name: 'Questions you offer' })).toContainText('When are salaries paid?')
  const url = await page.getByLabel('Link to chat with it').inputValue()
  await page.getByLabel('What is it for?').fill('Claude')
  await page.getByRole('button', { name: 'Make a key' }).click()
  await page.getByRole('tab', { name: 'Other AI apps' }).click()
  const app = JSON.parse(await page.getByLabel('Settings for the app').inputValue()).mcpServers
  await fine(page, 'share')
  const [settings] = Object.values(app) as { url: string; headers: Record<string, string> }[]
  const rpc = async (method: string, params = {}) => (await page.request.post(settings!.url, { headers: settings!.headers, data: { jsonrpc: '2.0', id: 1, method, params } })).json()
  expect((await rpc('tools/list')).result.tools[0].name).toBe('ask')
  expect((await rpc('tools/call', { name: 'ask', arguments: { question: 'When are salaries paid?' } })).result.isError).toBe(false)

  const stranger = await (await browser.newContext({ viewport: { width: 360, height: 740 }, reducedMotion: 'reduce' })).newPage()
  await stranger.goto(url)
  await stranger.getByRole('list', { name: 'Try asking' }).getByRole('button', { name: 'When are salaries paid?' }).click()
  await stranger.getByRole('button', { name: 'Not helpful' }).click()
  await stranger.getByRole('button', { name: 'Leave a message for its owner' }).click()
  await stranger.getByLabel('How can they reach you?').fill('kim@example.com')
  await fine(stranger, 'public chat')
  await stranger.getByRole('button', { name: 'Send message' }).click()
  await expect(stranger.getByText(/^Sent\./)).toBeVisible()
  // what they ask from now on is nobody's business
  await stranger.getByLabel('Your question').fill('Can I sue my manager in court?')
  await stranger.keyboard.press('Enter')
  await expect(stranger.getByRole('button', { name: 'Not helpful' })).toHaveCount(2)

  await nav('Visitors')
  await page.getByRole('list', { name: 'What it couldn’t answer' }).getByRole('button', { name: 'When are salaries paid? Asked once' }).click()
  await expect(page.getByRole('region', { name: 'The question' })).toContainText('Its answer was marked as not helpful.')
  await page.getByText('Their conversation').click()
  await expect(page.getByRole('region', { name: 'Message from kim@example.com' })).toContainText('When are salaries paid?')
  await expect(page.getByRole('region', { name: 'Message from kim@example.com' })).not.toContainText('sue my manager')
  await fine(page, 'visitors')
  await page.getByRole('button', { name: 'Delete the message from kim@example.com' }).click()
  await page.getByRole('button', { name: 'Delete it' }).click()
  await expect(page.getByText('kim@example.com')).toHaveCount(0)

  await nav('Results')
  await page.getByRole('link', { name: 'Try another AI model' }).click()
  await page.getByLabel('AI model', { exact: true }).selectOption('small-model')
  await page.getByRole('button', { name: 'Try it' }).click()
  const tried = page.getByRole('listitem', { name: 'small-model' })
  await expect(tried.getByText(/(more|fewer) than now|As many as now/)).toBeVisible({ timeout: 40_000 })
  await fine(page, 'models')
  await page.getByRole('region', { name: /^small-model next to/ }).getByRole('button', { name: 'Switch to small-model' }).click()
  await page.getByRole('button', { name: 'Switch', exact: true }).click()
  await expect(tried.getByText('Chosen for the next test')).toBeVisible()
  await expect(page.getByText('You’ve made changes it hasn’t been tested with.')).toBeVisible()

  await nav('Files')
  await page.getByRole('radio', { name: /^Tell me when one changes/ }).click()
  await page.getByRole('button', { name: 'Check now' }).click()
  await expect(page.getByText(/One page has changed: shop\.example\/returns/)).toBeVisible()
  await fine(page, 'files')
  await page.reload()
  await expect(page.getByRole('radio', { name: /^Tell me when one changes/ })).toBeChecked()
})
