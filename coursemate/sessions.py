import uuid
from dataclasses import dataclass, field

from coursemate.chat import Turn


class UnknownSession(KeyError):
    """No session with this id (never created, or dropped to make room)."""


TITLE_LENGTH = 60


@dataclass
class Session:
    turns: list[Turn] = field(default_factory=list)
    # the first question; kept apart from the turns, because old turns are dropped
    title: str = ""


class SessionStore:
    """Conversation history kept in memory, so it is lost when the server restarts."""

    def __init__(self, max_turns: int = 5, max_sessions: int = 1000) -> None:
        self.max_turns = max_turns
        self.max_sessions = max_sessions
        # a dict keeps insertion order, so the first key is the oldest session
        self._sessions: dict[str, Session] = {}

    def create(self) -> str:
        if len(self._sessions) >= self.max_sessions:
            del self._sessions[next(iter(self._sessions))]  # drop the oldest
        session_id = uuid.uuid4().hex
        self._sessions[session_id] = Session()
        return session_id

    def exists(self, session_id: str) -> bool:
        return session_id in self._sessions

    def history(self, session_id: str) -> list[Turn]:
        """A copy of the turns, so callers can't change the stored history by accident."""
        return list(self._session(session_id).turns)

    def add(self, session_id: str, turn: Turn) -> None:
        session = self._session(session_id)
        if not session.title:
            session.title = " ".join(turn.question.split())[:TITLE_LENGTH]
        session.turns.append(turn)
        del session.turns[: -self.max_turns]  # keep only the last max_turns

    def conversations(self) -> list[dict[str, str]]:
        """Sessions that have an answer, newest first."""
        return [
            {"session_id": session_id, "title": session.title}
            for session_id, session in reversed(self._sessions.items())
            if session.title
        ]

    def _session(self, session_id: str) -> Session:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise UnknownSession(session_id) from None
