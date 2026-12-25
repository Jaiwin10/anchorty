import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { Quotes } from '../agent/Quotes'
import { anAgent, pretend } from '../agent/testing'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError, type SourceFile, type Watch } from '../api/types'
import { open } from '../test-app'

const LATER = { timeout: 3000 }
const describe_ = async () => {
  const api = await DemoApi.load('hr', 800), u = userEvent.setup({ applyAccept: false }), app = open('/new', api)
  await screen.findByText(/You’re not signed in/)
  return { api, u, app }
}
const address = () => screen.getByLabelText('Or add a web page')

test('a web page is added beside the files, once there is a description', async () => {
  const { api, u } = await describe_()
  const add = vi.spyOn(api, 'addPage')
  await u.type(address(), 'shop.example/returns{Enter}')
  expect(add).not.toHaveBeenCalled()
  expect(await screen.findByText('Waiting for your description')).toBeVisible()
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await waitFor(() => expect(add).toHaveBeenCalledWith(expect.any(String), 'shop.example/returns'), LATER)
  expect(await screen.findByRole('link', { name: /shop\.example/ }, LATER)).toHaveAttribute('href', 'https://shop.example/returns')
  expect(address()).toHaveValue('')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Read my files' })).toBeEnabled(), LATER)
})

test.each([['page_gone', /no page at this address/], ['page_unreachable', /couldn’t be opened/], ['page_refused', /didn’t let us/], ['bad_address', /address of a public web page/]])('a page that can’t be used says why: %s', async (code, text) => {
  const { api, u } = await describe_()
  api.addPage = async () => { throw new ApiError(code) }
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await u.type(address(), 'https://shop.example/returns{Enter}')
  expect(await screen.findByText(text, {}, LATER)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Remove https://shop.example/returns' }))
  expect(screen.queryByText(text)).toBeNull()
})

test('the same address isn’t added twice', async () => {
  const { api, u } = await describe_(), add = vi.spyOn(api, 'addPage')
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await u.type(address(), 'https://shop.example/returns{Enter}')
  await screen.findByRole('link', { name: /shop\.example/ }, LATER)
  await u.type(address(), 'https://shop.example/returns/{Enter}')
  expect(screen.getByText('This page is already here.')).toBeVisible()
  expect(add).toHaveBeenCalledTimes(1)
})

test('scanned pages are announced, not counted as empty', async () => {
  const { api, u } = await describe_()
  const real = api.addFile
  api.addFile = async (...a) => ({ ...(await real(...a)), characters: 0, scanned_pages: 3 })
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await u.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, new File(['x'], 'photo.png'))
  expect(await screen.findByText('3 scanned pages, read when it’s built', {}, LATER)).toBeVisible()
  expect(screen.getByText(/photos and scans/)).toBeVisible()
})

const PAGE: SourceFile = { name: 'returns.html', size: 9, status: 'ok', characters: 900, kept: true, url: 'https://shop.example/returns' }
const withPage = async (change = {}, pages: SourceFile[] = [PAGE]) => {
  const made = await anAgent(), real = made.api.files
  made.api.files = async (id) => [...(await real(id)), ...pages]
  pretend(made.api, change)
  made.show('files')
  await screen.findAllByRole('link', { name: /shop\.example/ })
  return made
}
test('pages can be looked at every day', async () => {
  const { api, id, u } = await withPage(), watch = vi.spyOn(api, 'watch')
  expect(screen.getByRole('radio', { name: /^Don’t check/ })).toBeChecked()
  await u.click(screen.getByRole('radio', { name: /^Tell me/ }))
  expect(watch).toHaveBeenCalledWith(id, 'notify')
  await waitFor(() => expect(screen.getByRole('radio', { name: /^Tell me/ })).toBeChecked())
})

test('looking now says what was found', async () => {
  const { api, u } = await withPage()
  api.checkPages = async () => ({ changed: ['returns.html'], gone: [], failed: [] })
  await u.click(screen.getByRole('button', { name: 'Check now' }))
  expect(await screen.findByText(/One page has changed/)).toBeVisible()
  api.checkPages = async () => ({ changed: [], gone: ['returns.html'], failed: [] })
  await u.click(screen.getByRole('button', { name: 'Check now' }))
  expect(await screen.findByText(/shop\.example\/returns is gone/)).toBeVisible()
  api.checkPages = async () => ({ changed: [], gone: [], failed: [] })
  await u.click(screen.getByRole('button', { name: 'Check now' }))
  expect(await screen.findByText('Nothing has changed.')).toBeVisible()
})

test('testing by itself needs an own key', async () => {
  await withPage({ pays: 'pool' })
  expect(screen.getByRole('radio', { name: /^Test the changes too/ })).toBeDisabled()
})

test('without web pages there is nothing to check', async () => {
  const { show } = await anAgent()
  show('files')
  await screen.findByText('leave_policy.pdf')
  expect(screen.queryByRole('radio')).toBeNull()
  expect(address()).toBeVisible()
})

test('text read from a scan is worth a second look', async () => {
  const { api, show } = await anAgent()
  api.files = async () => [{ ...PAGE, url: null, name: 'scan.pdf', warnings: ['page 1 was read from a scan; check important numbers'] }]
  show('files')
  expect(await screen.findByText(/Read from a scan, so check its numbers/)).toBeVisible()
})

test('a version that did worse on its own is held back until the owner decides', async () => {
  const { api, id, show, u } = await anAgent()
  pretend(api, { reason: { code: 'new_version_held_back', version: 2 }, needs_retest: true })
  const restore = vi.spyOn(api, 'restore').mockResolvedValue({} as never)
  show('chat')
  expect(await screen.findByText(/version 2 was tested.*did worse/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Test the changes' })).toBeNull()
  await u.click(screen.getByRole('button', { name: 'Use version 2 anyway' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Use it' }))
  expect(restore).toHaveBeenCalledWith(id, 2)
})

test('a web page looks like one: where it is first, then which page', async () => {
  await withPage()
  const link = screen.getByRole('link', { name: 'shop.example/returns' })
  expect(within(link).getByText('shop.example')).toBeVisible()
  expect(within(link).getByText('/returns')).toBeVisible()
})

test('a photo that was just added can be seen', async () => {
  const { api, u } = await describe_()
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:photo'), revokeObjectURL: vi.fn() }))
  const real = api.addFile
  api.addFile = async (...a) => ({ ...(await real(...a)), characters: 0, scanned_pages: 1 })
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await u.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, new File(['x'], 'photo.png', { type: 'image/png' }))
  await screen.findByText('1 scanned page, read when it’s built', {}, LATER)
  expect(document.querySelector('img[src="blob:photo"]')).toBeInTheDocument()
  await u.click(screen.getByRole('button', { name: 'Remove photo.png' }))
  await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:photo'))
  vi.unstubAllGlobals()
})

test('replacing a photo with another of the same name shows the new one', async () => {
  const api = await DemoApi.load('showcase', 200), u = userEvent.setup()
  const shown: string[] = [], files: File[] = []
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn((f: File) => { files.push(f); shown.push(`blob:${files.length}`); return shown.at(-1)! }), revokeObjectURL: vi.fn() }))
  open('/agents/show-hr/files', api)
  await screen.findByRole('link', { name: /intranet\.example/ })
  await u.upload(document.querySelector<HTMLInputElement>('input[multiple]')!, new File(['old'], 'photo.png', { type: 'image/png' }))
  const replace = await screen.findByLabelText('Replace photo.png', {}, LATER), fresh = new File(['new!'], 'photo.png', { type: 'image/png' })
  await u.upload(replace, fresh)
  await waitFor(() => expect(files.at(-1)).toBe(fresh))
  await waitFor(() => expect(document.querySelector(`img[src="${shown.at(-1)}"]`)).toBeInTheDocument())
  vi.unstubAllGlobals()
})

test('a choice about the daily look follows the server', async () => {
  const api = await DemoApi.load('showcase', 200), u = userEvent.setup()
  open('/agents/show-hr/files', api)
  await screen.findByRole('radio', { name: /^Tell me when one changes/ })
  // two quick choices: the last one stays, whichever answer comes first
  const real = api.watch.bind(api), slow = vi.fn(async (id: string, mode: Watch) => { const a = await real(id, mode); await new Promise((r) => setTimeout(r, mode === 'off' ? 120 : 10)); return a })
  api.watch = slow
  await u.click(screen.getByRole('radio', { name: /^Don’t check them/ }))
  await u.click(screen.getByRole('radio', { name: /^Test the changes too/ }))
  await new Promise((r) => setTimeout(r, 250))
  expect(slow).toHaveBeenCalledTimes(2)
  expect(screen.getByRole('radio', { name: /^Test the changes too/ })).toBeChecked()
  // the server gave it up by itself, as when the key is gone
  await real('show-hr', 'off')
  await u.click(screen.getByRole('button', { name: 'Check now' }))
  await waitFor(() => expect(screen.getByRole('radio', { name: /^Don’t check them/ })).toBeChecked())
})

test('a quote from a web page leads there, one from a file only names it', () => {
  render(<Quotes quotes={[{ source: 'shop-example-returns.html', quote: 'Within 30 days.', url: 'https://www.shop.example/returns' }, { source: 'policy.pdf', quote: 'Within a month.', url: null }]} />)
  expect(screen.getByRole('link')).toHaveAttribute('href', 'https://www.shop.example/returns')
  expect(screen.getByRole('link')).toHaveTextContent('shop.example/returns')
  expect(screen.queryByText('shop-example-returns.html')).toBeNull()
  expect(screen.getByText('policy.pdf')).toBeVisible()
})

test('a web page that is gone, or can’t be read any more, says so on its sheet', async () => {
  const since = Date.UTC(2026, 11, 21, 12) / 1000
  await withPage({}, [
    { name: 'a.html', size: 1, status: 'ok', characters: 2840, kept: true, url: 'https://shop.example/old', gone: true },
    { name: 'b.html', size: 1, status: 'ok', characters: 90, kept: true, url: 'https://shop.example/slow', unread_since: since },
  ])
  expect(await screen.findByText('It’s gone from the web. The agent keeps the text it had.')).toBeVisible()
  expect(screen.getByText('It couldn’t be read since December 21. The agent keeps the text it had.')).toBeVisible()
  expect(screen.queryByText('2,840 characters')).toBeNull()
})

test('two addresses that lead to the same page are one page', async () => {
  const { api, u } = await describe_()
  let n = 0
  api.addPage = async () => ({ ...PAGE, name: `p${++n}.html`, url: 'https://www.shop.example/returns' })
  const gone = vi.spyOn(api, 'removeFile').mockResolvedValue(undefined)
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await u.type(address(), 'shop.example/returns{Enter}')
  await screen.findByRole('link', { name: /shop\.example/ }, LATER)
  await u.type(address(), 'shop.example/returns{Enter}')
  expect(screen.getByText('This page is already here.')).toBeVisible()
  await u.clear(address())
  await u.type(address(), 'shop.example/r{Enter}')
  expect(await screen.findByText('This page is already here.', {}, LATER)).toBeVisible()
  expect(gone).toHaveBeenCalledWith(expect.any(String), 'p2.html')
  expect(screen.getAllByRole('link', { name: /shop\.example/ })).toHaveLength(1)
})

test('capital letters matter after the site’s name', async () => {
  const { api, u } = await describe_(), add = vi.spyOn(api, 'addPage')
  await u.type(screen.getByLabelText('In a sentence or two'), 'Helps customers with returns')
  await u.type(address(), 'shop.example/Sizes{Enter}')
  await u.type(address(), 'SHOP.example/sizes{Enter}')
  await waitFor(() => expect(add).toHaveBeenCalledTimes(2), LATER)
})

test('pages left unread by the last test say when they will be read', async () => {
  const { api, show } = await anAgent()
  api.files = async () => [{ name: 'big.pdf', size: 1, status: 'ok', characters: 900, kept: true, scanned_pages: 40 }]
  show('files')
  expect(await screen.findByText('40 scanned pages not read yet. The next test reads up to 60.')).toBeVisible()
})

test('scanned pages that couldn’t be read are counted', async () => {
  const { api, show } = await anAgent()
  api.files = async () => [{ name: 'big.pdf', size: 1, status: 'ok', characters: 900, kept: true, scanned_pages: 0, failed_pages: 2 }]
  show('files')
  expect(await screen.findByText('900 characters. 2 scanned pages couldn’t be read. The next test tries again.')).toBeVisible()
})
