import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useMe } from '../api/useMe'
import { Page } from '../ui/Page'
import { Sheet } from '../ui/Sheet'
import s from './Legal.module.css'

const UPDATED = '25 December 2026'

/** Google asks for the privacy page on the home page, and people look for it down there. */
export function LegalLinks({ className = '', newTab = false }: { className?: string; newTab?: boolean }) {
  const away = newTab ? { target: '_blank', rel: 'noreferrer' } : {}
  return <span className={`${s.links} ${className}`}><Link to="/privacy" {...away}>Privacy</Link> <Link to="/terms" {...away}>Terms</Link></span>
}

function Paper({ title, lead, children }: { title: string; lead: string; children: ReactNode }) {
  return (
    <Page water="deep" title={title}>
      <h1 className={s.title}>{title}</h1>
      <Sheet as="section" stitched className={s.paper}>
        <p className={s.lead}>{lead}</p>
        {children}
        <p className={s.date}>Last updated {UPDATED}</p>
      </Sheet>
    </Page>
  )
}

function Operator() {
  const { me } = useMe(), o = me?.operator
  if (!me) return null
  if (!o?.name && !o?.contact) return <p>Whoever runs this copy of Anchorty hasn’t added their name or contact details yet.</p>
  return <p>This site is run by {o.name || 'the person at the address below'}.{o.contact && <> Write to <a href={`mailto:${o.contact}`}>{o.contact}</a> about anything on this page, including to see, correct or delete what is kept about you.</>}</p>
}

export function Privacy() {
  const { me } = useMe(), hours = me?.limits.guest_hours ?? 24
  return (
    <Paper title="Privacy" lead="What Anchorty keeps, who sees it, and how to get rid of it.">
      <h2>What is kept</h2>
      <ul>
        <li><b>Your work:</b> what you describe, the files and web pages you add, your agents, their tests, and your chats with them.</li>
        <li><b>Your account:</b> if you sign in with Google, your name, your email address and the number Google uses for your account. As a guest you give none of these.</li>
        <li><b>Your AI keys:</b> encrypted, and never shown again. Only the last four characters stay readable.</li>
        <li><b>Messages to shared agents:</b> the questions, the answers, whether someone found an answer helpful, and any contact details a visitor chooses to leave.</li>
      </ul>
      <p>Your internet address is used to stop abuse and isn’t saved with your work. There are no adverts and no visitor tracking.</p>
      <h2>Who else gets it</h2>
      <ul>
        <li><b>The AI company you pick</b> (Groq, Google Gemini, OpenAI or OpenRouter) gets the parts of your files and the questions it needs to answer. Its own privacy rules apply to those.</li>
        <li><b>Google</b> knows that you signed in here, if you do.</li>
        <li><b>The company whose servers this site runs on</b> stores everything for us, and may keep internet addresses in its logs for a while.</li>
        <li><b>Anyone with the link</b> to an agent you share can ask it questions and read word-for-word quotes from its files.</li>
        <li><b>The owner of a shared agent</b> can read questions its visitors asked if the agent couldn’t answer them or the answer wasn’t helpful, one by one without the rest of the conversation. They also get messages left for them.</li>
      </ul>
      <p>Your work isn’t sold. The people who run this site could technically reach what is stored on it.</p>
      <h2>How long it’s kept</h2>
      <ul>
        <li>Guest work: {hours} hours.</li>
        <li>Work in an account: until you delete it.</li>
        <li>Conversations on shared links: 30 days.</li>
        <li>Messages left for an owner: 90 days.</li>
      </ul>
      <p>You can delete a single agent, or everything at once on the <Link to="/account">Account</Link> page. If you used a free build, the number of your Google account is kept afterwards so that it can’t be used twice. Backups may hold deleted data a little longer.</p>
      <h2>In your browser</h2>
      <p>One cookie keeps you signed in, for up to 30 days, and another exists for the minutes that signing in takes. What you’ve typed, and your chats with shared agents, are kept in the open tab until you close it. Nothing else is stored.</p>
      <h2>Who runs this site</h2>
      <Operator />
    </Paper>
  )
}

export function Terms() {
  return (
    <Paper title="Terms" lead="The rules for using this site. By using it, you agree to them.">
      <h2>Your files stay yours</h2>
      <p>Only add files and web pages you’re allowed to use. You let this site store them, read them and send parts of them to the AI company you picked, only to build, test and run your agents.</p>
      <h2>Answers can be wrong</h2>
      <p>Agents are tested, but no test catches everything. Check anything important against the source. Don’t rely on an agent alone for medical, legal, financial or safety decisions.</p>
      <h2>What you share is up to you</h2>
      <p>A shared agent quotes your files to anyone with the link. You’re responsible for what you share, and for telling your visitors anything the law asks you to.</p>
      <h2>Your AI key, your bill</h2>
      <p>Building, testing and chatting use your own AI key, and that company charges you. People who use your shared agents spend from it too, up to the daily limit you set.</p>
      <h2>Please don’t</h2>
      <ul>
        <li>break the law, or harm, deceive or harass people</li>
        <li>add other people’s private information without a right to</li>
        <li>attack the site, get around its limits, or try to reach other people’s work</li>
      </ul>
      <p>Agents, links or accounts that do this can be removed.</p>
      <h2>No promises</h2>
      <p>The site is offered as it is. It can change, break or close, so keep your own copies of your files. As far as the law allows, whoever runs it isn’t liable for losses from using it. Rights that the law gives you and that can’t be signed away stay yours.</p>
      <h2>Changes</h2>
      <p>If these terms change, the date below changes with them.</p>
      <h2>Who runs this site</h2>
      <Operator />
      <p>See also <Link to="/privacy">Privacy</Link>. The software itself is open source under the MIT licence.</p>
    </Paper>
  )
}
