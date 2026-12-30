import uuid
from dataclasses import dataclass, field

from coursemate.chat import Turn


class UnknownSession(KeyError):
    """No session with this id (never created, or dropped to make room)."""


TITLE_LENGTH = 60


@dataclass
class Session:
    owner: str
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

    def create(self, owner: str = "local") -> str:
        if len(self._sessions) >= self.max_sessions:
            del self._sessions[next(iter(self._sessions))]  # drop the oldest
        session_id = uuid.uuid4().hex
        self._sessions[session_id] = Session(owner)
        return session_id

    def exists(self, session_id: str, owner: str = "local") -> bool:
        session = self._sessions.get(session_id)
        return session is not None and session.owner == owner

    def history(self, session_id: str, owner: str = "local") -> list[Turn]:
        """A copy of the turns, so callers can't change the stored history by accident."""
        return list(self._session(session_id, owner).turns)

    def add(self, session_id: str, turn: Turn, owner: str = "local") -> None:
        session = self._session(session_id, owner)
        if not session.title:
            session.title = " ".join(turn.question.split())[:TITLE_LENGTH]
        session.turns.append(turn)
        del session.turns[: -self.max_turns]  # keep only the last max_turns

    def conversations(self, owner: str = "local") -> list[dict[str, str]]:
        """The owner's sessions that have an answer, newest first."""
        return [
            {"session_id": session_id, "title": session.title}
            for session_id, session in reversed(self._sessions.items())
            if session.title and session.owner == owner
        ]

    def _session(self, session_id: str, owner: str) -> Session:
        # someone else's session looks exactly like one that doesn't exist
        session = self._sessions.get(session_id)
        if session is None or session.owner != owner:
            raise UnknownSession(session_id)
        return session
