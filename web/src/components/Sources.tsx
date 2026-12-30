import { useEffect, useRef } from 'react'
import type { Source } from '../types.ts'

type Props = { sources: Source[]; picked: number | null }

export default function Sources({ sources, picked }: Props) {
  const chosen = useRef<HTMLLIElement>(null)

  useEffect(() => {
    // jsdom has no layout and no scrollIntoView, hence the second ?.
    chosen.current?.scrollIntoView?.({ block: 'nearest' })
  }, [picked, sources])

  return (
    <aside className="sources" aria-label="Sources">
      <h2>Sources</h2>
      {sources.length === 0 && <p className="hint">The notes an answer cites appear here.</p>}
      <ol>
        {sources.map((source) => (
          <li
            key={source.n}
            ref={source.n === picked ? chosen : undefined}
            aria-current={source.n === picked ? 'true' : undefined}
          >
            <strong>
              [{source.n}] {source.source}
            </strong>
            <div className="heading">{source.heading}</div>
            <p>{source.text}</p>
          </li>
        ))}
      </ol>
    </aside>
  )
}
