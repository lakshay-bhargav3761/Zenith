"""Qdrant vector index for resource chunks. Every point carries user_id so retrieval is always user-isolated."""
from __future__ import annotations

import re
import threading
from functools import lru_cache

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from app.core.config import settings
from app.services.embeddings import embed, get_embedder

_lock = threading.Lock()


@lru_cache
def client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)
    if settings.environment == "test":
        return QdrantClient(location=":memory:")
    return QdrantClient(path=settings.qdrant_path)


def collection_name() -> str:
    emb = get_embedder()
    slug = re.sub(r"[^a-z0-9]+", "_", emb.name.lower())
    return f"{settings.qdrant_collection}__{slug}"


def ensure_collection() -> str:
    name = collection_name()
    with _lock:
        c = client()
        if not c.collection_exists(name):
            c.create_collection(name, vectors_config=qm.VectorParams(size=get_embedder().dim, distance=qm.Distance.COSINE))
            for field in ("user_id", "resource_id", "subject", "topic_code"):
                try:
                    c.create_payload_index(name, field, qm.PayloadSchemaType.KEYWORD)
                except Exception:
                    pass  # local mode ignores payload indexes
    return name


def index_chunks(chunks: list[dict]) -> int:
    """chunks: dicts with id, user_id, resource_id, text, subject, topic_code, in_scope, page_start, page_end, heading."""
    if not chunks:
        return 0
    name = ensure_collection()
    vecs = embed([c["text"] for c in chunks])
    points = [
        qm.PointStruct(id=c["id"], vector=v.tolist(), payload={k: c.get(k) for k in (
            "user_id", "resource_id", "subject", "topic_code", "in_scope", "page_start", "page_end", "heading")})
        for c, v in zip(chunks, vecs)
    ]
    for i in range(0, len(points), 128):
        client().upsert(name, points[i:i + 128])
    return len(points)


def delete_resource_vectors(resource_id: str) -> None:
    name = ensure_collection()
    client().delete(name, points_selector=qm.FilterSelector(filter=qm.Filter(must=[
        qm.FieldCondition(key="resource_id", match=qm.MatchValue(value=resource_id))])))


def delete_user_vectors(user_id: str) -> None:
    name = ensure_collection()
    client().delete(name, points_selector=qm.FilterSelector(filter=qm.Filter(must=[
        qm.FieldCondition(key="user_id", match=qm.MatchValue(value=user_id))])))


def search(user_id: str, query: str, *, subject: str | None = None, topic_codes: list[str] | None = None,
           resource_ids: list[str] | None = None, k: int = 6) -> list[dict]:
    name = ensure_collection()
    must = [qm.FieldCondition(key="user_id", match=qm.MatchValue(value=user_id)),
            qm.FieldCondition(key="in_scope", match=qm.MatchValue(value=True))]
    if subject:
        must.append(qm.FieldCondition(key="subject", match=qm.MatchValue(value=subject)))
    if topic_codes:
        must.append(qm.FieldCondition(key="topic_code", match=qm.MatchAny(any=topic_codes)))
    if resource_ids:
        must.append(qm.FieldCondition(key="resource_id", match=qm.MatchAny(any=resource_ids)))
    vec = embed([query])[0].tolist()
    res = client().query_points(name, query=vec, query_filter=qm.Filter(must=must), limit=k, with_payload=True)
    return [{"chunk_id": str(p.id), "score": float(p.score), **(p.payload or {})} for p in res.points]
