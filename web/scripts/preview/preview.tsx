import { StrictMode, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { ApiProvider } from '../../src/api/context'
import { DemoApi } from '../../src/api/demo/DemoApi'
import { installFelt } from '../../src/look/felt'
import '../../src/look/index.css'
import { routes } from '../../src/routes'
import { withWaterline } from '../../src/ui/passage'
import s from './preview.module.css'

installFelt()
const api = await DemoApi.load('showcase', 1)
const router = withWaterline(createMemoryRouter(routes, { initialEntries: ['/agents/show-hr/visitors'] }))
const go = (to: string) => void router.navigate(to)

// Links that would leave for the real site show the screen here.
addEventListener('click', (e) => {
  const a = (e.target as Element).closest?.<HTMLAnchorElement>('a[target=_blank]'), to = a?.getAttribute('href') ?? ''
  if (!to.startsWith('/') && !to.startsWith('https://your-site.example/')) return
  e.preventDefault()
  go(new URL(to, 'https://your-site.example').pathname)
}, true)

/** Three photos handed over, and off it goes. */
async function readScans() {
  const { id } = await api.create('Helps staff with travel and expenses', 'groq', true)
  for (const name of ['train ticket.jpg', 'hotel bill.jpg', 'signed form.png']) await api.addFile(id, new File(['x'], name, { type: 'image/png' }))
  await api.start(id)
  go(`/agents/${id}/build`)
}
const SCREENS: { name: string; what: string; art: string; show(): void }[] = [
  { name: 'What visitors needed', what: 'Messages in bottles, open questions as bubbles', art: 'bottle', show: () => go('/agents/show-hr/visitors') },
  { name: 'Try another AI model', what: 'The better it does, the deeper it dives', art: 'diver-lilac', show: () => go('/agents/show-hr/models') },
  { name: 'Web pages and photos', what: 'The crab looks after your web pages', art: 'crab', show: () => go('/agents/show-hr/files') },
  { name: 'Sharing and AI apps', what: 'A lighthouse for the link, an eel for the plug', art: 'lighthouse', show: () => go('/agents/show-hr/share') },
  { name: 'What a visitor sees', what: 'Ask, mark the answer, leave a message', art: 'fish-pass', show: () => go('/a/demo-show') },
  { name: 'Reading scanned pages', what: 'The anglerfish brings a lamp', art: 'angler', show: () => void readScans() },
  { name: 'From the very beginning', what: 'The opening scene and the home page', art: 'anchor', show: () => go('/') },
]

function Guide() {
  const [open, setOpen] = useState(true), first = useRef<HTMLButtonElement>(null), again = useRef<HTMLButtonElement>(null), speed = sessionStorage.getItem('preview-speed') === '1'
  useEffect(() => { if (open) first.current?.focus({ preventScroll: true }) }, [open])
  const close = () => { setOpen(false); requestAnimationFrame(() => again.current?.focus({ preventScroll: true })) }
  if (!open) return <button ref={again} type="button" className={s.again} onClick={() => setOpen(true)}>Screens</button>
  return (
    <div className={s.over} onKeyDown={(e) => { if (e.key === 'Escape') close() }} onClick={(e) => { if (e.target === e.currentTarget) close() }}>
      <section role="dialog" aria-modal="true" aria-label="Screens to look at" className={`${s.guide} felt`}>
        <h2>Pick a screen</h2>
        <p>Everything here is made up, and nothing you type leaves this page. Press, drag and hover: it’s the real interface.</p>
        <ul>
          {SCREENS.map((x, i) => (
            <li key={x.name}><button ref={i ? undefined : first} type="button" onClick={() => { close(); x.show() }}><span><img src={`./art/${x.art}.webp`} alt="" /></span><b>{x.name}<small>{x.what}</small></b></button></li>
          ))}
        </ul>
        <label><input type="checkbox" checked={speed} onChange={(e) => { sessionStorage.setItem('preview-speed', e.target.checked ? '1' : '0'); location.reload() }} /> Show how smoothly it runs on this device</label>
      </section>
    </div>
  )
}

let app = createRoot(document.getElementById('root')!)
const show = () => app.render(<StrictMode><ApiProvider api={api}><RouterProvider router={router} /></ApiProvider></StrictMode>)
// After signing in, the real site loads the page again.
addEventListener('preview-go', (e) => {
  app.unmount()
  app = createRoot(document.getElementById('root')!)
  go((e as CustomEvent<string>).detail)
  show()
})
show()
createRoot(document.getElementById('guide')!).render(<Guide />)
