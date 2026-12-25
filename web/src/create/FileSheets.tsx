import type { Me } from '../api/types'
import s from './Describe.module.css'
import { Paper } from './Paper'
import paper from './Paper.module.css'
import type { useFiles } from './useFiles'

/** The files as felt sheets, and the place to add more. */
export function FileSheets({ files, limits, held, over = false }: { files: ReturnType<typeof useFiles>; limits?: Me['limits']; held?: string; over?: boolean }) {
  return (
    <ul className={s.papers}>
      {files.items.map((i) => <Paper key={i.key} item={i} held={held} onRemove={() => void files.remove(i)} onRetry={() => files.retry(i)} />)}
      <li className={`${paper.add} ${over ? paper.over : ''}`}>
        <label>
          <input type="file" multiple className="sr-only" disabled={!limits} accept={limits?.file_types.map((t) => `.${t}`).join(',')}
            onChange={(e) => { files.add(e.target.files ?? []); e.target.value = '' }} />
          Drop files here or <span>choose files</span>
        </label>
      </li>
    </ul>
  )
}
