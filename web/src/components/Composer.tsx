import { useState, type KeyboardEvent } from 'react'

type Props = { busy: boolean; onSend: (question: string) => void }

export default function Composer({ busy, onSend }: Props) {
  const [draft, setDraft] = useState('')
  const question = draft.trim()

  function submit() {
    if (busy || !question) return
    onSend(question)
    setDraft('')
  }

  function onKeyDown(event: KeyboardEvent) {
    // Enter sends; Shift+Enter keeps the normal new line
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    submit()
  }

  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault() // don't reload the page
        submit()
      }}
    >
      <textarea
        aria-label="Question"
        placeholder="Ask about the course notes"
        rows={2}
        maxLength={2000} // the server's limit
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <button type="submit" disabled={busy || !question}>
        Send
      </button>
    </form>
  )
}
