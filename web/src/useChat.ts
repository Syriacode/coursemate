import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { ask, listConversations, openConversation } from './api.ts'
import { chatReducer, emptyChat } from './chat.ts'
import type { Conversation } from './types.ts'

/** Connects the server calls to the reducer. */
export function useChat() {
  const [state, dispatch] = useReducer(chatReducer, emptyChat)
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  // useRef: values we need at once, which don't change what the page looks like
  const current = useRef<AbortController | null>(null) // cancels the newest request
  const sending = useRef(false) // `busy` updates too late to stop a double click

  const refresh = useCallback(() => {
    listConversations()
      .then(setConversations)
      .catch(() => setNotice('Could not load the conversations.'))
  }, [])

  useEffect(() => {
    refresh()
    return () => current.current?.abort()
  }, [refresh])

  function setSending(value: boolean) {
    sending.current = value
    setBusy(value)
  }

  // Cancel whatever is running and give the new request its own cancel switch
  function takeOver(): AbortController {
    current.current?.abort()
    current.current = new AbortController()
    setNotice('')
    return current.current
  }

  async function send(question: string) {
    if (sending.current) return
    setSending(true)
    const { signal } = takeOver()
    dispatch({ type: 'asked', question })
    for await (const action of ask(question, state.sessionId, signal)) {
      // a cancelled answer must never write into another conversation
      if (signal.aborted) return
      dispatch(action)
    }
    if (signal.aborted) return
    setSending(false)
    refresh()
  }

  function startNew() {
    takeOver()
    setSending(false)
    dispatch({ type: 'opened', sessionId: null, turns: [] })
    refresh()
  }

  async function open(sessionId: string) {
    if (sessionId === state.sessionId) return
    const interrupted = sending.current
    const { signal } = takeOver()
    setSending(false)
    try {
      const turns = await openConversation(sessionId, signal)
      if (!signal.aborted) dispatch({ type: 'opened', sessionId, turns })
    } catch {
      if (signal.aborted) return
      if (interrupted) dispatch({ type: 'error', message: 'The answer was cancelled.' })
      setNotice('Could not open that conversation. The server may have restarted.')
      refresh()
    }
  }

  return { state, conversations, busy, notice, send, startNew, open }
}
