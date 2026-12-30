"""CourseMate with a fake model that answers slowly: no Postgres and no Ollama.

    py -m tests.demo_server [--port 8000]

A question with the word "car" gets a reply without a citation, so the check fails.
"""

import argparse
import asyncio
import re
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import uvicorn

from coursemate.api import create_app
from coursemate.embeddings import FakeEmbedder
from coursemate.ingest import ingest
from coursemate.llm import Message
from coursemate.store import MemoryStore
from coursemate.streaming import FakeStreamer, StreamEnd, TextDelta

NOTES = Path(__file__).parent.parent / "notes" / "sample"
CITED = (
    "Labs and projects lose 10% per day late, up to three days [1]. "
    "Work submitted after three days is not accepted [1]."
)
UNCITED = "The professor drives a small red car and parks it behind the library every morning."
SECONDS_PER_WORD = 0.08


class SlowStreamer(FakeStreamer):
    async def stream(
        self,
        messages: Sequence[Message],
        *,
        temperature: float = 0.0,
        max_tokens: int = 512,
    ) -> AsyncIterator[TextDelta | StreamEnd]:
        # the last message holds the notes and then the question; look at the question only
        question = messages[-1]["content"].rsplit("Question:\n", 1)[-1]
        reply = UNCITED if re.search(r"\bcar\b", question, re.IGNORECASE) else CITED
        async for event in FakeStreamer([reply]).stream(messages):
            if isinstance(event, TextDelta):
                await asyncio.sleep(SECONDS_PER_WORD)
            yield event


def main() -> None:
    parser = argparse.ArgumentParser(description="CourseMate with a fake model.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    embedder = FakeEmbedder()
    store = MemoryStore()
    ingest(NOTES, embedder, store)
    app = create_app(embedder, store, SlowStreamer(), min_score=0.05)
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
