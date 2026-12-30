import type { Action, ChatState, Turn } from './types.ts'

export const emptyChat: ChatState = { sessionId: null, turns: [] }

/** A copy of the state where only the last turn is changed. The input stays as it was. */
export function changeLast(state: ChatState, change: Partial<Turn>): ChatState {
  const last = state.turns.at(-1)
  if (!last) return state
  return { ...state, turns: [...state.turns.slice(0, -1), { ...last, ...change }] }
}

// The state and what happened give the new state. Never change `state`: return a new one.
export function chatReducer(state: ChatState, action: Action): ChatState {
  switch (action.type) {
    case 'asked': {
      const turn: Turn = { question: action.question, answer: '', sources: [], status: 'streaming' }
      return { ...state, turns: [...state.turns, turn] }
    }
    case 'session':
      return { ...state, sessionId: action.session_id }
    case 'token': {
      const soFar = state.turns.at(-1)?.answer ?? ''
      return changeLast(state, { answer: soFar + action.text })
    }
    case 'done': // the checked answer REPLACES the streamed words
      return changeLast(state, {
        answer: action.answer,
        sources: action.sources,
        status: action.found ? 'answered' : 'unknown',
      })
    case 'error':
      return changeLast(state, { status: 'failed', error: action.message })
    case 'opened':
      return { sessionId: action.sessionId, turns: action.turns }
  }
}
