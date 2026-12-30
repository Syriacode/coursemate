// The shapes everything shares. TypeScript checks our code against them, not the data that arrives.

export type Source = {
  n: number // the [n] in the answer
  source: string
  heading: string
  score: number
  text: string
}

export type Turn = {
  question: string
  answer: string
  sources: Source[]
  status: 'streaming' | 'answered' | 'unknown' | 'failed'
  error?: string
}

export type ChatState = {
  sessionId: string | null
  turns: Turn[]
}

// Everything that can happen. `type` says which one it is, and so which other fields exist.
export type Action =
  | { type: 'asked'; question: string }
  | { type: 'session'; session_id: string } // spelled as the server sends it
  | { type: 'token'; text: string }
  | { type: 'done'; found: boolean; answer: string; sources: Source[] }
  | { type: 'error'; message: string }
  | { type: 'opened'; sessionId: string | null; turns: Turn[] } // null: a new conversation

/** One line of the conversation list, as GET /api/sessions sends it. */
export type Conversation = { session_id: string; title: string }
