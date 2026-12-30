import type { Turn } from '../types.ts'

type Props = {
  turn: Turn
  picked: number | null // the source that is highlighted, if it belongs to this turn
  onCite: (n: number) => void
}

export default function TurnView({ turn, picked, onCite }: Props) {
  // split() with a group in brackets keeps the numbers: every second part is one
  const parts = turn.answer.split(/\[(\d+)\]/)

  return (
    // the class is the status: index.css gives each one its look
    <article className={`turn ${turn.status}`}>
      <p className="question">{turn.question}</p>
      <p className="answer">
        {parts.map((part, i) => {
          if (i % 2 === 0) return part
          const n = Number(part)
          // only a checked answer has sources, so only it gets buttons
          if (!turn.sources.some((source) => source.n === n)) return `[${part}]`
          return (
            <button
              key={i}
              type="button"
              className="cite"
              aria-label={`Source ${n}`}
              aria-pressed={picked === n}
              onClick={() => onCite(n)}
            >
              {n}
            </button>
          )
        })}
      </p>
      {turn.error && (
        <p className="error" role="alert">
          {turn.error}
        </p>
      )}
    </article>
  )
}
