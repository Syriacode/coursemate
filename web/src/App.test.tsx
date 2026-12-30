import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function sse(event: string, data: object): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
}

function done(answer: string, texts: string[]): string {
  const sources = texts.map((text, i) => ({
    n: i + 1,
    source: 'syllabus.md',
    heading: 'Late work',
    score: 0.5,
    text,
  }))
  return sse('done', { found: true, answer, sources })
}

// The page's network: /api/chat gives the next reply, the conversation list is empty
function fakeServer(...replies: BodyInit[]) {
  vi.stubGlobal('fetch', async (url: string) =>
    url === '/api/chat' ? new Response(replies.shift()) : Response.json([]),
  )
}

// A reply the test writes to, piece by piece
function openStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const state = { cancelled: false }
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c
    },
    cancel() {
      state.cancelled = true
    },
  })
  const push = (text: string) => controller.enqueue(new TextEncoder().encode(text))
  return { body, push, state }
}

async function ask(question: string) {
  await userEvent.type(screen.getByRole('textbox', { name: 'Question' }), `${question}{Enter}`)
}

test('clicking a citation highlights its source', async () => {
  fakeServer(done('Lose 10% [1]. Ask early [2].', ['Labs lose 10%.', 'Two grace days.']))
  render(<App />)
  await ask('Late penalty?')

  await userEvent.click(await screen.findByRole('button', { name: 'Source 2' }))

  const panel = screen.getByRole('complementary', { name: 'Sources' })
  const [first, second] = within(panel).getAllByRole('listitem')
  expect(second.getAttribute('aria-current')).toBe('true')
  expect(second.textContent).toContain('Two grace days.')
  expect(first.getAttribute('aria-current')).toBeNull()
})

test('HTML in an answer or a source shows as text', async () => {
  const html = '<img src=x onerror=alert(1)>'
  fakeServer(done(`${html} [1]`, [html]))
  const { container } = render(<App />)
  await ask('Show me')

  await screen.findByRole('button', { name: 'Source 1' })

  expect(screen.getAllByText(/<img src=x/)).toHaveLength(2)
  expect(container.querySelector('img')).toBeNull()
})

test('a stream that stops early shows an error', async () => {
  fakeServer(sse('session', { session_id: 's1' }) + sse('token', { text: 'Lose' }))
  render(<App />)
  await ask('Late penalty?')

  const alert = await screen.findByRole('alert')

  expect(alert.textContent).toContain('closed before the answer finished')
  expect(screen.getByText('Lose')).toBeTruthy()
})

test('a cancelled answer never writes into the next conversation', async () => {
  const old = openStream()
  const next = openStream()
  fakeServer(old.body, next.body)
  render(<App />)
  await ask('First question')
  old.push(sse('token', { text: 'early' }))
  await screen.findByText('early')

  await userEvent.click(screen.getByRole('button', { name: 'New conversation' }))
  await ask('Second question')
  next.push(sse('token', { text: 'fresh' }))
  await screen.findByText('fresh')
  await act(async () => old.push(sse('token', { text: 'late' })))

  await waitFor(() => expect(old.state.cancelled).toBe(true))
  expect(screen.queryByText(/late/)).toBeNull()
  expect(screen.getByText('fresh')).toBeTruthy()
})
