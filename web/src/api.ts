// The calls to the Python server. TypeScript trusts that the server sends these shapes.
import { readSse } from './sse.ts'
import type { Action, Conversation, Source, Turn } from './types.ts'

async function problem(response: Response): Promise<string> {
  let detail = ''
  try {
    const body = await response.json()
    if (typeof body.detail === 'string') detail = `: ${body.detail}`
  } catch {
    // the body wasn't JSON: the status is all we know
  }
  return `HTTP ${response.status}${detail}`
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal })
  if (!response.ok) throw new Error(await problem(response))
  return (await response.json()) as T
}

export function listConversations(): Promise<Conversation[]> {
  return getJson('/api/sessions')
}

export async function openConversation(sessionId: string, signal: AbortSignal): Promise<Turn[]> {
  type Stored = { question: string; answer: string; sources: Source[] }
  const url = `/api/sessions/${encodeURIComponent(sessionId)}`
  const turns = await getJson<Stored[]>(url, signal)
  // a checked answer always cites a source, so no sources means "I don't know"
  return turns.map((turn) => ({ ...turn, status: turn.sources.length ? 'answered' : 'unknown' }))
}

/** Ask a question; yield what happens as actions for the reducer. */
export async function* ask(
  question: string,
  sessionId: string | null,
  signal: AbortSignal,
): AsyncGenerator<Action> {
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, session_id: sessionId }),
      signal,
    })
    if (!response.ok || !response.body) {
      yield { type: 'error', message: await problem(response) }
      return
    }
    for await (const { event, data } of readSse(response.body)) {
      const payload = JSON.parse(data)
      if (event === 'session') {
        yield { type: 'session', session_id: payload.session_id }
      } else if (event === 'token') {
        yield { type: 'token', text: payload.text }
      } else if (event === 'done') {
        const { found, answer, sources } = payload
        yield { type: 'done', found, answer, sources }
        return
      } else if (event === 'error') {
        yield { type: 'error', message: payload.message }
        return
      }
    }
    yield { type: 'error', message: 'The connection closed before the answer finished.' }
  } catch (error) {
    yield { type: 'error', message: `Network error: ${(error as Error).message}` }
  }
}
