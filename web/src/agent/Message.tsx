import type { Reply } from '../api/types'
import { ButtonLink } from '../ui/Button'
import { Sheet } from '../ui/Sheet'
import s from './Chat.module.css'
import { Correct } from './Correct'
import { Quotes } from './Quotes'

export function Answer({ reply, question, agentId, canCorrect }: { reply: Reply; question: string; agentId: string; canCorrect: boolean }) {
  return (
    <Sheet as="li" className={s.answer}>
      <p className={s.text}>{reply.text}</p>
      <Quotes quotes={reply.citations} />
      {reply.declined && <p className={s.declined}>Declined: outside its files</p>}
      {reply.conflicts[0] && <p className={s.disagree}>Your files disagree about this. <ButtonLink kind="quiet" to={`/agents/${agentId}/conflicts/${encodeURIComponent(reply.conflicts[0])}`}>Pick the right one</ButtonLink></p>}
      {canCorrect && reply.tested && <Correct question={question} />}
    </Sheet>
  )
}
