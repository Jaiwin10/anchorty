import type { DemoApi } from './DemoApi'

const HOUR = 3600, DAY = 24 * HOUR
/** Made-up agents with a past, so every screen has something to show. Development only. */
export function fill(api: DemoApi): void {
  const now = Date.now() / 1000
  sessionStorage.setItem('demo-user', '1')
  const asked: [string, number, boolean?][] = [
    ['Is there a gym near the office that staff can use?', 5], ['How do I claim back travel costs?', 3], ['Can I bring my dog to work on Fridays?', 2], ['Do I get a day off when I move house?', 2], ['Who do I tell when I’m running late?', 1, false],
    ['Can I work from another country for a month?', 1], ['How many paid sick leave days are available to shore staff each calendar year?', 6, true], ['How many days of paid study leave can an employee claim each year for examinations?', 4, true],
  ]
  let id = 0
  const list = asked.flatMap(([question, times, helpful]) => Array.from({ length: times }, (_, i) => ({ id: ++id, question, answer: helpful ? 'Shore staff are entitled to 14 days of paid sick leave per calendar year.' : 'I’m sorry, but I can’t help with that.', declined: helpful === undefined, helpful, at: now - (i * 2.3 + id * 0.17) * DAY })))
  api.seed('show-hr', 'HR Policy Assistant', 9, 1, {
    files: [
      { name: 'leave_policy.pdf', size: 48_213, status: 'ok', characters: 3165, kept: true }, { name: 'employee_benefits_handbook.pdf', size: 39_114, status: 'ok', characters: 1666, kept: true },
      { name: 'intranet-travel.html', size: 5200, status: 'ok', characters: 2840, kept: true, url: 'https://intranet.example/people/travel-and-expenses' },
      { name: 'signed_overtime_form.pdf', size: 912_000, status: 'ok', characters: 940, kept: true, warnings: ['page 1 was read from a scan; check important numbers'] },
    ],
    watch: 'notify', asked: list,
    share: { enabled: true, show_details: true, daily_messages: 100, embed: false, embed_sites: [], contact: true, suggested: ['How many paid sick leave days are available to shore staff each calendar year?', 'What is the maximum number of overtime hours I can work in a month?'], slug: 'demo-show', url: `${location.origin}/a/demo-show`, proof_url: `${location.origin}/p/demo-show`, embed_code: null },
    letters: [
      { id: 3, contact: 'kim@example.com', note: 'I’m moving at the end of the month and couldn’t find out if I get a day off for it. Could someone tell me?', created_at: now - 5 * HOUR, conversation: [{ role: 'user', text: 'Do I get a day off when I move house?' }, { role: 'assistant', text: 'I’m sorry, but I can’t help with that. I can only answer from the files I was given.' }] },
      { id: 2, contact: '+49 30 1234567', note: 'Question about parental leave for my partner. Please call after five.', created_at: now - 2 * DAY, conversation: [] },
      { id: 1, contact: 'sam.rivera@example.com', note: 'Is the travel form still the old one?', created_at: now - 4 * DAY, conversation: [{ role: 'user', text: 'How do I claim back travel costs?' }, { role: 'assistant', text: 'I’m sorry, but I can’t help with that.' }] },
    ],
  })
  api.seed('show-buddy', 'Onboarding buddy', 21, 2)
  api.seed('show-travel', 'Travel desk', 1, 0)
  // two other models have already had a go
  for (const [i, model] of ['openai/gpt-oss-20b', 'qwen/qwen3-32b'].entries()) api.seedTrial('show-hr', model, now - (3 - i) * DAY)
}
