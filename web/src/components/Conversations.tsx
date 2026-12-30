import type { Conversation } from '../types.ts'

type Props = {
  conversations: Conversation[]
  currentId: string | null
  onNew: () => void
  onOpen: (sessionId: string) => void
}

export default function Conversations({ conversations, currentId, onNew, onOpen }: Props) {
  return (
    <nav className="conversations" aria-label="Conversations">
      <h1>CourseMate</h1>
      <button type="button" onClick={onNew}>
        New conversation
      </button>
      <ul>
        {conversations.map(({ session_id, title }) => (
          <li key={session_id}>
            <button
              type="button"
              className="conversation"
              aria-current={session_id === currentId ? 'true' : undefined}
              onClick={() => onOpen(session_id)}
            >
              {title}
            </button>
          </li>
        ))}
      </ul>
    </nav>
  )
}
