"""Local sentence embeddings.

Runs entirely on-premises with no external API and no API key. The default model
is ``paraphrase-multilingual-MiniLM-L12-v2``: Apache-2.0, ~120 MB, 384
dimensions, strong Persian support, and fast enough on CPU that a full 266-course
re-index takes well under a minute. ``EMBEDDING_MODEL`` accepts any
sentence-transformers checkpoint, so a deployment can trade size for quality
(e.g. ``intfloat/multilingual-e5-base``) without code changes.

Loading is lazy and cached: the model is materialised on first use, not at import,
so the API process starts fast and a container that never embeds never pays the
memory cost.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import structlog

from django.conf import settings as default_settings
from engine.nlp.persian import normalize

if TYPE_CHECKING:  # pragma: no cover - import cost avoided at runtime
    import numpy as np

logger = structlog.get_logger(__name__)


class EmbeddingBackend(Protocol):
    """Minimal contract an embedding provider must satisfy.

    Declared as a Protocol so tests can substitute a deterministic fake without
    downloading a model, and so an alternative local runtime (ONNX, llama.cpp)
    can be dropped in later.
    """

    @property
    def dimensions(self) -> int: ...

    @property
    def model_name(self) -> str: ...

    def encode(self, texts: list[str], *, is_query: bool = False) -> "np.ndarray": ...


@dataclass(slots=True)
class CourseEmbeddingInput:
    """The text fields that define a course's semantic identity."""

    title: str
    summary: str | None = None
    description: str | None = None
    keywords: list[str] | None = None
    objectives: list[str] | None = None
    categories: list[str] | None = None
    skills: list[str] | None = None

    def to_text(self, *, max_chars: int = 2000) -> str:
        """Compose the single string that gets embedded.

        The title is repeated deliberately. Sentence-transformer models mean-pool
        over tokens, so in a long document the title's contribution is diluted;
        repeating it keeps the course's actual subject dominant in the vector
        rather than letting shared marketing boilerplate — every page on this site
        carries the same certificate and contact blurb — pull unrelated courses
        together.
        """
        parts: list[str] = [self.title, self.title]
        if self.categories:
            parts.append("، ".join(self.categories))
        if self.skills:
            parts.append("، ".join(self.skills))
        if self.keywords:
            parts.append("، ".join(self.keywords))
        if self.summary:
            parts.append(self.summary)
        if self.objectives:
            parts.extend(self.objectives)
        if self.description:
            parts.append(self.description)

        text = normalize("\n".join(p for p in parts if p))
        return text[:max_chars]

    def content_hash(self) -> str:
        """Stable digest of the embedded text, for skipping unchanged re-embeds."""
        return hashlib.sha256(self.to_text().encode("utf-8")).hexdigest()


class SentenceTransformerBackend:
    """``sentence-transformers`` backend, loaded lazily and thread-safely."""

    def __init__(self, config: Settings | None = None) -> None:
        self._settings = config or default_settings
        self._model: object | None = None
        self._lock = threading.Lock()
        self._dimensions = self._settings.EMBEDDING_DIMENSIONS

    @property
    def model_name(self) -> str:
        return self._settings.EMBEDDING_MODEL

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _ensure_model(self) -> object:
        """Load the model once, under a lock.

        Double-checked locking: the fast path avoids the lock entirely once
        loaded, while concurrent first calls cannot load the model twice (which
        would double peak memory).
        """
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model

            if self._settings.HF_OFFLINE:
                # Air-gapped deployments bake the model into the image; refuse
                # network access rather than hanging on a blocked download.
                import os

                os.environ["HF_HUB_OFFLINE"] = "1"
                os.environ["TRANSFORMERS_OFFLINE"] = "1"

            from sentence_transformers import SentenceTransformer

            if self._settings.EMBEDDING_THREADS > 0:
                import torch

                torch.set_num_threads(self._settings.EMBEDDING_THREADS)

            logger.info("embeddings.loading", model=self.model_name)
            model = SentenceTransformer(
                self.model_name,
                cache_folder=self._settings.MODEL_CACHE_DIR,
                device=self._settings.EMBEDDING_DEVICE,
            )
            # Trust the model's own dimensionality over the configured value, so
            # a model swap cannot silently desynchronise the vector store.
            actual = model.get_sentence_embedding_dimension()
            if actual and actual != self._dimensions:
                logger.warning(
                    "embeddings.dimension_mismatch",
                    configured=self._dimensions,
                    actual=actual,
                    model=self.model_name,
                )
                self._dimensions = actual
            self._model = model
            logger.info("embeddings.loaded", model=self.model_name, dimensions=self._dimensions)
            return model

    def encode(self, texts: list[str], *, is_query: bool = False) -> "np.ndarray":
        """Encode texts into L2-normalised vectors.

        Args:
            texts: Input strings. Empty inputs yield zero vectors rather than
                raising, so one bad course cannot fail a whole batch.
            is_query: Marks the input as a search query. E5-family models require
                asymmetric ``query:``/``passage:`` prefixes; applying them for
                other models would corrupt the embedding, so this is
                model-conditional.

        Returns:
            Array of shape ``(len(texts), dimensions)``, unit-normalised so that
            a dot product is cosine similarity.
        """
        import numpy as np

        if not texts:
            return np.zeros((0, self.dimensions), dtype=np.float32)

        model = self._ensure_model()
        prepared = [self._prepare(text, is_query=is_query) for text in texts]

        vectors = model.encode(  # type: ignore[attr-defined]
            prepared,
            batch_size=self._settings.EMBEDDING_BATCH_SIZE,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float32)

    def _prepare(self, text: str, *, is_query: bool) -> str:
        cleaned = normalize(text) or "بدون توضیح"
        lowered = self.model_name.lower()
        if "e5" in lowered:
            # E5 models are trained with these exact prefixes.
            return f"{'query' if is_query else 'passage'}: {cleaned}"
        if "bge" in lowered and is_query:
            return f"Represent this sentence for searching relevant passages: {cleaned}"
        return cleaned


class HashingBackend:
    """Deterministic, dependency-free fallback backend.

    Not semantically meaningful — it is a hashed bag-of-tokens projection. Its
    purpose is to keep the API, the test suite and CI runnable without a model
    download. Selected only when explicitly requested, never silently: a silent
    downgrade would make recommendation quality collapse with no visible cause.
    """

    def __init__(self, dimensions: int = 384) -> None:
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return f"hashing-{self._dimensions}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def encode(self, texts: list[str], *, is_query: bool = False) -> "np.ndarray":
        import numpy as np

        from engine.nlp.persian import tokenize

        out = np.zeros((len(texts), self._dimensions), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in tokenize(text):
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                index = int.from_bytes(digest, "little") % self._dimensions
                out[row, index] += 1.0
            norm = float(np.linalg.norm(out[row]))
            if norm > 0:
                out[row] /= norm
        return out


_backend: EmbeddingBackend | None = None
_backend_lock = threading.Lock()


def get_embedding_backend(config: Settings | None = None) -> EmbeddingBackend:
    """Return the process-wide embedding backend."""
    global _backend
    if _backend is not None:
        return _backend
    with _backend_lock:
        if _backend is None:
            cfg = config or default_settings
            if cfg.EMBEDDING_MODEL.startswith("hashing"):
                _backend = HashingBackend(cfg.EMBEDDING_DIMENSIONS)
            else:
                _backend = SentenceTransformerBackend(cfg)
        return _backend


def set_embedding_backend(backend: EmbeddingBackend | None) -> None:
    """Override the backend. Intended for tests and offline tooling."""
    global _backend
    _backend = backend
