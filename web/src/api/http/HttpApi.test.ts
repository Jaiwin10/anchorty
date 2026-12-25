import { afterEach, expect, test, vi } from 'vitest'
import { HttpApi } from './HttpApi'

const reply = (status: number, body?: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status })
const fetches = (r: Response | Error) => {
  const f = vi.fn<typeof fetch>(() => (r instanceof Error ? Promise.reject(r) : Promise.resolve(r)))
  vi.stubGlobal('fetch', f)
  return f
}

class FakeStream extends EventTarget {
  static last: FakeStream
  static CLOSED = 2
  readyState = 1
  closed = false
  constructor(readonly url: string) {
    super()
    FakeStream.last = this
  }
  close() { this.closed = true }
  message(data: unknown) { this.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(data) })) }
}

afterEach(() => vi.unstubAllGlobals())

test('a refused request becomes an error carrying the server’s code and details', async () => {
  fetches(reply(409, { error: { code: 'wrong_stage', message: 'x', details: { stage: 'review' } } }))
  await expect(new HttpApi().start('a')).rejects.toMatchObject({ code: 'wrong_stage', details: { stage: 'review' } })
})

test('no connection becomes the code offline', async () => {
  fetches(new TypeError('Failed to fetch'))
  await expect(new HttpApi().me()).rejects.toMatchObject({ code: 'offline' })
})

test('an answer that is not from the API, such as a proxy page, becomes server_unreachable', async () => {
  fetches(new Response('<html>Bad gateway</html>', { status: 502 }))
  await expect(new HttpApi().me()).rejects.toMatchObject({ code: 'server_unreachable' })
})

test('file names with special characters are escaped in the address', async () => {
  const f = fetches(reply(204))
  await new HttpApi().removeFile('a1', 'Q&A #1 50%/x.pdf')
  expect(f.mock.calls[0]?.[0]).toBe('/api/v1/agents/a1/files/Q%26A%20%231%2050%25%2Fx.pdf')
})

test('creating an agent sends the names the server expects', async () => {
  const f = fetches(reply(201, { id: 'a1' }))
  await new HttpApi().create('A helpful brief', 'groq', true)
  expect(JSON.parse(String(f.mock.calls[0]?.[1]?.body))).toEqual({ brief: 'A helpful brief', pay_with: 'groq', unattended: true })
})

test('following starts after the given event and stops when asked', () => {
  vi.stubGlobal('EventSource', FakeStream)
  const on = { event: vi.fn(), online: vi.fn(), gone: vi.fn() }
  const stop = new HttpApi().follow('a1', 12, on)
  const s = FakeStream.last
  expect(s.url).toBe('/api/v1/agents/a1/events?after=12')
  s.message({ id: 13, type: 'draft_ready' })
  expect(on.event).toHaveBeenCalledWith({ id: 13, type: 'draft_ready' })
  s.dispatchEvent(new Event('gone'))
  expect(on.gone).toHaveBeenCalledOnce()
  expect(s.closed).toBe(true)
  stop()
})

test('a short break is not reported, a long one is, and so is its end', () => {
  vi.useFakeTimers()
  vi.stubGlobal('EventSource', FakeStream)
  const online = vi.fn(), stop = new HttpApi().follow('a1', 0, { event: vi.fn(), online, gone: vi.fn() }), s = FakeStream.last
  s.dispatchEvent(new Event('open'))
  s.dispatchEvent(new Event('error')) // the server ends every stream after a while, and the browser opens the next one
  vi.advanceTimersByTime(3000)
  s.dispatchEvent(new Event('open'))
  vi.advanceTimersByTime(20000)
  expect(online).not.toHaveBeenCalledWith(false)
  s.dispatchEvent(new Event('error'))
  s.dispatchEvent(new Event('error'))
  vi.advanceTimersByTime(7000)
  expect(online).toHaveBeenLastCalledWith(false)
  s.dispatchEvent(new Event('open'))
  expect(online).toHaveBeenLastCalledWith(true)
  stop()
  vi.useRealTimers()
})

test('a stream the browser gives up on is opened again after the last event received', () => {
  vi.useFakeTimers()
  vi.stubGlobal('EventSource', FakeStream)
  const stop = new HttpApi().follow('a1', 5, { event: vi.fn(), online: vi.fn(), gone: vi.fn() })
  const first = FakeStream.last
  first.message({ id: 9, type: 'draft_ready' })
  first.readyState = FakeStream.CLOSED
  first.dispatchEvent(new Event('error'))
  vi.advanceTimersByTime(5000)
  expect(FakeStream.last).not.toBe(first)
  expect(FakeStream.last.url).toBe('/api/v1/agents/a1/events?after=9')
  stop()
  vi.useRealTimers()
})

test('a stream that closes because the agent was deleted says so, instead of trying forever', async () => {
  vi.stubGlobal('EventSource', FakeStream)
  fetches(reply(404, { error: { code: 'not_found', message: 'x' } }))
  const gone = vi.fn()
  new HttpApi().follow('a1', 0, { event: vi.fn(), online: vi.fn(), gone })
  FakeStream.last.readyState = FakeStream.CLOSED
  FakeStream.last.dispatchEvent(new Event('error'))
  await vi.waitFor(() => expect(gone).toHaveBeenCalledOnce())
})

test('a first message has no conversation yet, later ones name theirs', async () => {
  const f = fetches(reply(200, { chat_id: 'c1', message: {} }))
  await new HttpApi().say('a1', 'Hello there')
  expect(JSON.parse(String(f.mock.calls[0]?.[1]?.body))).toEqual({ text: 'Hello there' })
  f.mockResolvedValue(reply(200, {}))
  await new HttpApi().say('a1', 'And now?', 'c1')
  expect(JSON.parse(String(f.mock.calls[1]?.[1]?.body))).toEqual({ text: 'And now?', chat_id: 'c1' })
})

test('names and keys in addresses are escaped', async () => {
  const f = fetches(reply(201, {}))
  f.mockImplementation(async () => reply(200, {}))
  await new HttpApi().addFile('a1', new File(['x'], 'new.txt'), 'old & worn.txt')
  expect(f.mock.calls[0]?.[0]).toBe('/api/v1/agents/a1/files?replaces=old%20%26%20worn.txt')
  await new HttpApi().rule('a1', 'leave/days', { choice: 'both' })
  expect(f.mock.calls[1]?.[0]).toBe('/api/v1/agents/a1/conflicts/leave%2Fdays')
  await new HttpApi().changes('a1', 3)
  await new HttpApi().changes('a1', 3, 1)
  expect([f.mock.calls[2]?.[0], f.mock.calls[3]?.[0]]).toEqual(['/api/v1/agents/a1/versions/3/changes', '/api/v1/agents/a1/versions/3/changes?since=1'])
})
