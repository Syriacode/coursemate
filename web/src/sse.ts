export type SseEvent = { event: string; data: string }

/**
 * Yield each event of a server-sent event stream, by the same rules as sse_data() in coursemate/sse.py.
 *
 * An event ends at a blank line. Several data: lines are joined with a newline, and id:, retry: and
 * ":" comment lines are skipped. The chunks are bytes and may be cut anywhere.
 */
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let rest = '' // the start of a line whose end hasn't arrived yet
  let event = 'message' // the name an event has if it gives none
  let data: string[] = []

  // Takes one whole line; returns an event if this line finished one
  function take(raw: string): SseEvent | undefined {
    const line = raw.replace(/\r$/, '')
    if (line === '') {
      const finished = data.length ? { event, data: data.join('\n') } : undefined
      event = 'message'
      data = []
      return finished
    }
    // the SSE spec says to drop one leading space after the colon
    if (line.startsWith('data:')) data.push(line.slice('data:'.length).replace(/^ /, ''))
    else if (line.startsWith('event:')) event = line.slice('event:'.length).replace(/^ /, '')
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      // stream: true holds back half a character (é is two bytes) until the rest arrives
      rest += done ? decoder.decode() : decoder.decode(value, { stream: true })
      const lines = rest.split('\n')
      rest = lines.pop()!
      for (const line of lines) {
        const finished = take(line)
        if (finished) yield finished
      }
      if (done) break
    }
    // the stream may end without a final newline or blank line
    if (rest) take(rest)
    const last = take('')
    if (last) yield last
  } finally {
    // also runs when the caller stops early: this closes the connection
    await reader.cancel()
  }
}
