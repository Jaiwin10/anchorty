import { useEffect, useState } from 'react'
import { useApi } from '../api/context'
import type { Proof, Share } from '../api/types'
import { octopusOf } from '../helpers/octopus'
import { VerdictTag } from '../ui/VerdictTag'
import s from './Copy.module.css'
import { offered, tally } from './useProof'

/** The public chat in small, next to the settings that change it. The real one is a link away, so this is only for the eye. */
export function Copy({ share }: { share: Share }) {
  const api = useApi(), [proof, setProof] = useState<Proof>(), { slug } = share
  // Asked again after every change: what it shows is what the server tells visitors.
  useEffect(() => {
    if (!slug) return
    let left = false
    api.proof(slug).then((p) => { if (!left) setProof(p) }, () => {})
    return () => { left = true }
  }, [api, slug, share])
  if (!proof || !slug) return <div className={s.phone} data-copy aria-hidden="true"><div className={s.screen} /></div>
  const { passed, total } = tally(proof), ideas = offered(proof)
  return (
    <div className={s.phone} data-copy aria-hidden="true">
      <div className={s.screen}>
        <div className={s.who}><img src={octopusOf(proof.name, slug)} alt="" width="58" /><b>{proof.name}</b></div>
        <p className={s.what}>{proof.purpose}</p>
        <p className={s.tested}><VerdictTag verdict={proof.verdict} /> <u>Tested: {passed} of {total} passed</u></p>
        <div className={s.ideas}>{ideas.map((q) => <span key={q}>{q}</span>)}</div>
        {proof.takes_messages && <p className={s.leave}>Leave a message for its owner</p>}
        <div className={s.ask}><span>Ask it a question</span><i>Ask</i></div>
      </div>
    </div>
  )
}
