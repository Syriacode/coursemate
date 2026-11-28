from dataclasses import dataclass, field
from pathlib import Path

from coursemate.chunking import chunk_document
from coursemate.embeddings import Embedder, Vector
from coursemate.guard import scan_text
from coursemate.store import VectorStore

SUFFIXES = {".md", ".txt"}


@dataclass(frozen=True)
class IngestReport:
    files: int
    chunks: int  # stored chunks; quarantined ones are not counted
    quarantined: list[str] = field(default_factory=list)  # "source > heading"


def find_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES)


def ingest(
    path: Path | str,
    embedder: Embedder,
    store: VectorStore,
    *,
    reset: bool = False,
    batch_size: int = 16,
) -> IngestReport:
    path = Path(path)
    store.prepare(embedder.model, embedder.dim, reset=reset)

    files = find_files(path)
    total_chunks = 0
    quarantined: list[str] = []
    for file in files:
        source = file.name if path.is_file() else file.relative_to(path).as_posix()

        # D1: a chunk that gives orders is reported, never embedded and never stored.
        chunks, texts = [], []
        for chunk in chunk_document(source, file.read_text(encoding="utf-8")):
            text = f"{chunk.heading}\n{chunk.text}" if chunk.heading else chunk.text
            if scan_text(text):
                quarantined.append(f"{source} > {chunk.heading}" if chunk.heading else source)
            else:
                chunks.append(chunk)
                texts.append(text)

        vectors: list[Vector] = []
        for start in range(0, len(texts), batch_size):
            vectors.extend(embedder.embed_documents(texts[start : start + batch_size]))

        # Called even when nothing is clean: it deletes what an earlier ingest stored.
        store.replace_source(source, chunks, vectors)
        total_chunks += len(chunks)

    return IngestReport(files=len(files), chunks=total_chunks, quarantined=quarantined)
