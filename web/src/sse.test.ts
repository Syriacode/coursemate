// @vitest-environment node
import { expect, test } from 'vitest'
import { readSse, type SseEvent } from './sse.ts'

const text =
  'event: token\ndata: {"text": "café"}\n\n' +
  ': a comment\nevent: note\ndata: one\ndata: two\n\n' +
  'event: token\r\ndata: x\r\n\r\n' +
  'data: the end' // no event name and no final blank line

const expected: SseEvent[] = [
  { event: 'token', data: '{"text": "café"}' },
  { event: 'note', data: 'one\ntwo' },
  { event: 'token', data: 'x' },
  { event: 'message', data: 'the end' },
]

function streamOf(...chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
}

test('gives the same events wherever the bytes are cut', async () => {
  const bytes = new TextEncoder().encode(text)
  for (let cut = 0; cut <= bytes.length; cut++) {
    const events: SseEvent[] = []
    for await (const event of readSse(streamOf(bytes.slice(0, cut), bytes.slice(cut)))) {
      events.push(event)
    }
    expect(events, `cut at byte ${cut}`).toEqual(expected)
  }
})

test('cancels the stream when the caller stops early', async () => {
  let cancelled = false
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode('data: first\n\ndata: second\n\n'))
    },
    cancel() {
      cancelled = true
    },
  })
  for await (const event of readSse(body)) {
    expect(event.data).toBe('first')
    break
  }
  expect(cancelled).toBe(true)
})
