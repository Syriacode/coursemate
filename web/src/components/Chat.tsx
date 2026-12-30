import { useEffect, useRef, useState } from 'react'
import { useChat } from '../useChat.ts'
import Composer from './Composer.tsx'
import Conversations from './Conversations.tsx'
import Sources from './Sources.tsx'
import TurnView from './TurnView.tsx'

type Citation = { turn: number; n: number }

export default function Chat() {
  const { state, conversations, busy, notice, send, startNew, open } = useChat()
  const [picked, setPicked] = useState<Citation | null>(null) // the clicked [n]
  const list = useRef<HTMLDivElement>(null)
  const follow = useRef(true) // false while the reader has scrolled up

  useEffect(() => {
    const element = list.current
    if (element && follow.current) element.scrollTop = element.scrollHeight
  }, [state.turns])

  // a new question or another conversation: forget the click and go to the bottom
  function reset() {
    setPicked(null)
    follow.current = true
  }

  // the panel shows the clicked answer's sources, or else the newest answer's
  const shown = picked ? state.turns[picked.turn] : state.turns.at(-1)

  return (
    <div className="layout">
      <Conversations
        conversations={conversations}
        currentId={state.sessionId}
        onNew={() => {
          reset()
          startNew()
        }}
        onOpen={(sessionId) => {
          reset()
          open(sessionId)
        }}
      />
      <main className="chat">
        <div
          className="turns"
          ref={list}
          onScroll={(event) => {
            const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
            follow.current = scrollHeight - scrollTop - clientHeight < 40
          }}
        >
          {state.turns.map((turn, i) => (
            <TurnView
              key={i}
              turn={turn}
              picked={picked?.turn === i ? picked.n : null}
              onCite={(n) => setPicked({ turn: i, n })}
            />
          ))}
        </div>
        {notice && (
          <p className="error" role="alert">
            {notice}
          </p>
        )}
        <Composer
          busy={busy}
          onSend={(question) => {
            reset()
            send(question)
          }}
        />
      </main>
      <Sources sources={shown?.sources ?? []} picked={picked?.n ?? null} />
    </div>
  )
}
