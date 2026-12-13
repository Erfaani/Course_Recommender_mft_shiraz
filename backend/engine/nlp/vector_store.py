"""Vector index abstraction over FAISS and ChromaDB.

Both backends satisfy one small interface, so the recommendation engine never
depends on which is deployed. FAISS is the default: for a few hundred vectors
it is one small library and one file. ChromaDB remains available as an optional
install (`requirements-chroma.txt`) for anyone already using it.

The corpus here is ~266 courses. At that scale exact search is instantaneous, so
neither backend uses approximate indexing — recall is 100% by construction, and
there is nothing to tune.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import structlog

from django.conf import settings as default_settings

if TYPE_CHECKING:  # pragma: no cover
    import numpy as np

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class VectorMatch:
    """One nearest-neighbour hit."""

    course_id: int
    #: Cosine similarity in 0..1, already converted from whatever the backend
    #: reports so callers never handle distance semantics.
    similarity: float
    metadata: dict[str, Any]


class VectorStore(Protocol):
    """Contract for a course vector index."""

    def upsert(
        self, course_ids: list[int], vectors: "np.ndarray", metadata: list[dict[str, Any]]
    ) -> None: ...

    def delete(self, course_ids: list[int]) -> None: ...

    def search(
        self, vector: "np.ndarray", *, top_k: int, where: dict[str, Any] | None = None
    ) -> list[VectorMatch]: ...

    def count(self) -> int: ...

    def ids(self) -> set[int]: ...

    def reset(self) -> None: ...


class ChromaVectorStore:
    """ChromaDB-backed store using a persistent local client."""

    def __init__(self, config: Settings | None = None) -> None:
        self._settings = config or default_settings
        self._collection: Any | None = None
        self._lock = threading.Lock()

    def _ensure_collection(self) -> Any:
        if self._collection is not None:
            return self._collection
        with self._lock:
            if self._collection is not None:
                return self._collection

            import chromadb
            # Aliased on import: Chroma also exports a class named `Settings`,
            # which would otherwise shadow our application settings type.
            from chromadb.config import Settings as ChromaSettings

            path = Path(self._settings.VECTOR_STORE_PATH)
            path.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(
                path=str(path),
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
            )
            # Chroma attaches a DefaultEmbeddingFunction (ONNX MiniLM) to every
            # collection, which would download a model on first use. It is never
            # invoked here because `upsert` and `search` always pass explicit
            # vectors produced by `app.nlp.embeddings` — Chroma only calls its own
            # embedding function when given raw `documents`. Air-gapped
            # deployments are therefore unaffected.
            self._collection = client.get_or_create_collection(
                name=self._settings.VECTOR_COLLECTION,
                # Cosine space, matching the L2-normalised vectors we produce.
                metadata={"hnsw:space": "cosine"},
            )
            logger.info(
                "vector_store.ready",
                backend="chroma",
                collection=self._settings.VECTOR_COLLECTION,
                count=self._collection.count(),
            )
            return self._collection

    def upsert(
        self, course_ids: list[int], vectors: "np.ndarray", metadata: list[dict[str, Any]]
    ) -> None:
        if not course_ids:
            return
        collection = self._ensure_collection()
        collection.upsert(
            ids=[str(cid) for cid in course_ids],
            embeddings=[v.tolist() for v in vectors],
            metadatas=[_flatten_metadata(m) for m in metadata],
        )

    def delete(self, course_ids: list[int]) -> None:
        if not course_ids:
            return
        self._ensure_collection().delete(ids=[str(cid) for cid in course_ids])

    def search(
        self, vector: "np.ndarray", *, top_k: int, where: dict[str, Any] | None = None
    ) -> list[VectorMatch]:
        collection = self._ensure_collection()
        total = collection.count()
        if total == 0:
            return []

        result = collection.query(
            query_embeddings=[vector.tolist()],
            n_results=min(top_k, total),
            where=where or None,
            include=["metadatas", "distances"],
        )
        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0] or [{}] * len(ids)

        matches: list[VectorMatch] = []
        for raw_id, distance, meta in zip(ids, distances, metadatas, strict=False):
            try:
                course_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            matches.append(
                VectorMatch(
                    course_id=course_id,
                    # Chroma reports cosine *distance* (1 - similarity).
                    similarity=_clamp_unit(1.0 - float(distance)),
                    metadata=dict(meta or {}),
                )
            )
        return matches

    def count(self) -> int:
        return self._ensure_collection().count()

    def ids(self) -> set[int]:
        return {int(i) for i in self._ensure_collection().get(include=[]).get("ids", [])}

    def reset(self) -> None:
        collection = self._ensure_collection()
        existing = collection.get(include=[]).get("ids", [])
        if existing:
            collection.delete(ids=existing)


class FaissVectorStore:
    """FAISS-backed store with a JSON sidecar for id/metadata mapping.

    FAISS stores only vectors, so the id ordering and metadata are persisted
    alongside the index. Uses ``IndexFlatIP`` — exact inner-product search, which
    equals cosine similarity for unit-normalised vectors.

    The scheduler writes the index and the API reads it, from two processes
    sharing one directory. Files are therefore replaced atomically, and a reader
    reloads as soon as the sidecar on disk changes.
    """

    def __init__(self, config: Settings | None = None) -> None:
        self._settings = config or default_settings
        self._index: Any | None = None
        self._ids: list[int] = []
        self._metadata: dict[int, dict[str, Any]] = {}
        # Reentrant by necessity: the public mutators hold this lock for the
        # duration of a read-modify-write, and then call `_ensure_index`, which
        # locks again. A plain Lock deadlocks here.
        self._lock = threading.RLock()
        base = Path(self._settings.VECTOR_STORE_PATH)
        self._index_path = base / f"{self._settings.VECTOR_COLLECTION}.faiss"
        self._sidecar_path = base / f"{self._settings.VECTOR_COLLECTION}.json"
        #: Identity of the sidecar file this process last loaded or wrote.
        self._stamp: tuple[int, int] | None = None

    def _disk_stamp(self) -> tuple[int, int] | None:
        try:
            stat = self._sidecar_path.stat()
        except FileNotFoundError:
            return None
        return stat.st_mtime_ns, stat.st_size

    def _ensure_index(self) -> Any:
        stamp = self._disk_stamp()
        if self._index is not None and stamp == self._stamp:
            return self._index
        with self._lock:
            if self._index is not None and stamp == self._stamp:
                return self._index

            import faiss

            self._index_path.parent.mkdir(parents=True, exist_ok=True)
            if stamp is not None and self._index_path.exists():
                index = faiss.read_index(str(self._index_path))
                sidecar = json.loads(self._sidecar_path.read_text(encoding="utf-8"))
                ids = [int(i) for i in sidecar.get("ids", [])]
                if index.ntotal != len(ids) and self._index is not None:
                    # Caught the other process between its two file swaps. Keep
                    # the previous index for now; the stamp still differs, so
                    # the next call looks again.
                    return self._index
                if index.ntotal != len(ids):
                    logger.warning("vector_store.inconsistent", vectors=index.ntotal, ids=len(ids))
                    index = faiss.IndexFlatIP(self._settings.EMBEDDING_DIMENSIONS)
                    ids = []
                self._index = index
                self._ids = ids
                self._metadata = {
                    int(k): v for k, v in (sidecar.get("metadata") or {}).items()
                }
                self._stamp = stamp
            elif self._index is None:
                self._index = faiss.IndexFlatIP(self._settings.EMBEDDING_DIMENSIONS)
                self._ids = []
                self._metadata = {}
            logger.info("vector_store.ready", backend="faiss", count=len(self._ids))
            return self._index

    def _persist(self) -> None:
        import faiss

        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        new_index = self._index_path.with_suffix(".faiss.tmp")
        new_sidecar = self._sidecar_path.with_suffix(".json.tmp")
        faiss.write_index(self._index, str(new_index))
        new_sidecar.write_text(
            json.dumps({"ids": self._ids, "metadata": self._metadata}, ensure_ascii=False),
            encoding="utf-8",
        )
        # The sidecar goes last: its change is what tells readers to reload.
        os.replace(new_index, self._index_path)
        os.replace(new_sidecar, self._sidecar_path)
        self._stamp = self._disk_stamp()

    def upsert(
        self, course_ids: list[int], vectors: "np.ndarray", metadata: list[dict[str, Any]]
    ) -> None:
        """Insert or replace vectors.

        ``IndexFlatIP`` has no in-place update, so an upsert that touches existing
        ids rebuilds the index. At this corpus size a full rebuild costs
        milliseconds, which is a fair trade for keeping the code simple and
        correct.
        """
        if not course_ids:
            return
        import numpy as np

        with self._lock:
            self._ensure_index()
            incoming = dict(zip(course_ids, vectors, strict=True))
            for cid, meta in zip(course_ids, metadata, strict=True):
                self._metadata[cid] = _flatten_metadata(meta)

            if any(cid in self._ids for cid in course_ids):
                self._rebuild(upsert=incoming)
                return

            # Pure append: the common case on a first index build.
            self._index.add(np.ascontiguousarray(vectors, dtype=np.float32))
            self._ids.extend(course_ids)
            self._persist()

    def _rebuild(
        self,
        *,
        upsert: dict[int, "np.ndarray"] | None = None,
        remove: set[int] | None = None,
    ) -> None:
        """Rebuild the flat index from scratch, applying an upsert and/or removal.

        ``IndexFlatIP`` supports neither in-place update nor deletion, so both
        operations are expressed as a rebuild. Vectors that are being kept are
        recovered with ``reconstruct`` before the new index is built.

        Must be called with ``self._lock`` held.
        """
        import faiss
        import numpy as np

        upsert = upsert or {}
        remove = remove or set()
        dimensions = self._settings.EMBEDDING_DIMENSIONS

        # Positions must be read against the *current* id ordering, before it is
        # replaced — indexing by value would be both wrong and O(n^2).
        retained: list[tuple[int, int]] = [
            (position, course_id)
            for position, course_id in enumerate(self._ids)
            if course_id not in remove and course_id not in upsert
        ]

        if retained:
            existing = np.vstack(
                [self._index.reconstruct(position) for position, _ in retained]
            ).astype(np.float32)
        else:
            existing = np.zeros((0, dimensions), dtype=np.float32)

        new_ids = [course_id for _, course_id in retained] + list(upsert)
        blocks = [existing]
        if upsert:
            blocks.append(np.array(list(upsert.values()), dtype=np.float32))
        stacked = np.vstack(blocks) if len(blocks) > 1 else existing

        index = faiss.IndexFlatIP(dimensions)
        if len(stacked):
            index.add(np.ascontiguousarray(stacked, dtype=np.float32))

        self._index = index
        self._ids = new_ids
        for course_id in remove:
            self._metadata.pop(course_id, None)
        self._persist()

    def delete(self, course_ids: list[int]) -> None:
        if not course_ids:
            return
        with self._lock:
            self._ensure_index()
            removed = set(course_ids) & set(self._ids)
            if not removed:
                return
            self._rebuild(remove=removed)

    def search(
        self, vector: "np.ndarray", *, top_k: int, where: dict[str, Any] | None = None
    ) -> list[VectorMatch]:
        import numpy as np

        # Taken together under the lock, so a reload in another thread cannot
        # pair one index with another's ids.
        with self._lock:
            index = self._ensure_index()
            ids, metadata = self._ids, self._metadata
        if not ids:
            return []

        query = np.ascontiguousarray(vector.reshape(1, -1), dtype=np.float32)
        # Over-fetch when filtering, since filtering happens after the search.
        fetch = min(len(ids), top_k * 4 if where else top_k)
        scores, indices = index.search(query, fetch)

        matches: list[VectorMatch] = []
        for score, position in zip(scores[0], indices[0], strict=False):
            if position < 0 or position >= len(ids):
                continue
            course_id = ids[position]
            meta = metadata.get(course_id, {})
            if where and not _matches_filter(meta, where):
                continue
            matches.append(
                VectorMatch(
                    course_id=course_id,
                    similarity=_clamp_unit(float(score)),
                    metadata=meta,
                )
            )
            if len(matches) >= top_k:
                break
        return matches

    def count(self) -> int:
        self._ensure_index()
        return len(self._ids)

    def ids(self) -> set[int]:
        self._ensure_index()
        return set(self._ids)

    def reset(self) -> None:
        import faiss

        with self._lock:
            self._index = faiss.IndexFlatIP(self._settings.EMBEDDING_DIMENSIONS)
            self._ids = []
            self._metadata = {}
            self._persist()


def _flatten_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Coerce metadata into scalars, which both backends require.

    Lists are joined into a delimited string so they survive a round trip and
    remain usable for substring filters.
    """
    flat: dict[str, Any] = {}
    for key, value in metadata.items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            flat[key] = value
        elif isinstance(value, (list, tuple, set)):
            flat[key] = "|".join(str(v) for v in value)
        else:
            flat[key] = str(value)
    return flat


def _matches_filter(metadata: dict[str, Any], where: dict[str, Any]) -> bool:
    """Evaluate a Chroma-style equality/``$in`` filter against flat metadata."""
    for key, condition in where.items():
        actual = metadata.get(key)
        if isinstance(condition, dict):
            if "$eq" in condition and actual != condition["$eq"]:
                return False
            if "$ne" in condition and actual == condition["$ne"]:
                return False
            if "$in" in condition and actual not in condition["$in"]:
                return False
            if "$lte" in condition and (actual is None or actual > condition["$lte"]):
                return False
            if "$gte" in condition and (actual is None or actual < condition["$gte"]):
                return False
        elif actual != condition:
            return False
    return True


def _clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, value))


_store: VectorStore | None = None
_store_lock = threading.Lock()


def get_vector_store(config: Settings | None = None) -> VectorStore:
    """Return the process-wide vector store for the configured backend."""
    global _store
    if _store is not None:
        return _store
    with _store_lock:
        if _store is None:
            cfg = config or default_settings
            _store = (
                ChromaVectorStore(cfg)
                if cfg.VECTOR_BACKEND == "chroma"
                else FaissVectorStore(cfg)
            )
        return _store


def set_vector_store(store: VectorStore | None) -> None:
    """Override the store. Intended for tests."""
    global _store
    _store = store
