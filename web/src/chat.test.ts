// @vitest-environment node
import { expect, test } from 'vitest'
import { chatReducer, emptyChat } from './chat.ts'
import type { Action, ChatState, Source, Turn } from './types.ts'

const source: Source = {
  n: 1,
  source: 'syllabus.md',
  heading: 'Late work',
  score: 0.8,
  text: 'Labs and projects lose 10% per day.',
}

const earlier: Turn = {
  question: 'Office hours?',
  answer: 'Monday [1].',
  sources: [source],
  status: 'answered',
}

// A new object every time, so one test can't spoil another's state
function streaming(): ChatState {
  const turn: Turn = { question: 'Late penalty?', answer: 'Lose', sources: [], status: 'streaming' }
  return { sessionId: 's1', turns: [structuredClone(earlier), turn] }
}

function play(actions: Action[]): ChatState {
  return actions.reduce(chatReducer, emptyChat)
}

const soFar: Action[] = [
  { type: 'asked', question: 'Late penalty?' },
  { type: 'token', text: 'Lose' },
  { type: 'token', text: ' 10%' },
]

test('tokens add to the answer, and done replaces it', () => {
  expect(play(soFar.slice(0, 1)).turns).toEqual([
    { question: 'Late penalty?', answer: '', sources: [], status: 'streaming' },
  ])
  expect(play(soFar.slice(0, 2)).turns[0].answer).toBe('Lose')
  expect(play(soFar).turns[0].answer).toBe('Lose 10%')
  expect(play(soFar).turns[0].status).toBe('streaming')

  const done = play([
    ...soFar,
    { type: 'done', found: true, answer: 'Lose 10% [1].', sources: [source] },
  ])
  expect(done.turns[0]).toEqual({
    question: 'Late penalty?',
    answer: 'Lose 10% [1].',
    sources: [source],
    status: 'answered',
  })
})

test('a failed check takes the streamed words back', () => {
  const done = play([
    ...soFar,
    { type: 'done', found: false, answer: "I don't know.", sources: [] },
  ])
  expect(done.turns[0].answer).toBe("I don't know.")
  expect(done.turns[0].status).toBe('unknown')
})

test('an error keeps the words', () => {
  const failed = play([...soFar, { type: 'error', message: 'model is down' }])
  expect(failed.turns[0]).toMatchObject({
    answer: 'Lose 10%',
    status: 'failed',
    error: 'model is down',
  })
})

test('earlier turns stay as they are', () => {
  const state = streaming()
  const next = chatReducer(state, { type: 'token', text: ' 10%' })
  expect(next.turns).toHaveLength(2)
  expect(next.turns[0]).toBe(state.turns[0]) // the same object, not only an equal one
  expect(next.turns[0]).toEqual(earlier)
})

test('session sets the id, and opened replaces the conversation', () => {
  expect(play([{ type: 'session', session_id: 's2' }]).sessionId).toBe('s2')
  const opened = chatReducer(streaming(), { type: 'opened', sessionId: 's3', turns: [earlier] })
  expect(opened).toEqual({ sessionId: 's3', turns: [earlier] })
})

test('the input state is never changed', () => {
  const actions: Action[] = [
    { type: 'asked', question: 'Another?' },
    { type: 'session', session_id: 's2' },
    { type: 'token', text: ' 10%' },
    { type: 'done', found: true, answer: 'Lose 10% [1].', sources: [source] },
    { type: 'error', message: 'model is down' },
    { type: 'opened', sessionId: 's3', turns: [] },
  ]
  for (const action of actions) {
    const state = streaming()
    const before = structuredClone(state)
    chatReducer(state, action)
    expect(state, action.type).toEqual(before)
  }
})
