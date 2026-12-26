# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RAG knowledge-base endpoints (mounted in main.py via `include_router`).

Routes:
  POST   /api/kb/upload                 — chunk + embed + store a document (admin)
  GET    /api/kb/documents              — list documents
  POST   /api/kb/search                 — retrieve top-k chunks for a query
  DELETE /api/kb/{doc_id}               — delete a document (admin)
  GET    /api/kb/content-pack           — runbooks shipped in the content pack vs imported
  POST   /api/kb/content-pack/import    — import (or re-import) them (admin)

Without an embedding model the KB still works: chunks are stored without a
vector and found by the lexical fallback (see rag.py). A configured but failing
embedding endpoint surfaces as 503 — an operator config problem, not a crash.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import audit, llm_cost
from .api_errors import ApiError
from .auth import current_user, require_admin
from .rag import KBDimsMismatch, content_pack_status, get_kb, import_content_pack

logger = logging.getLogger("rst.rag.api")

router = APIRouter(tags=["rag"])
llm_post = llm_cost.marker(router)  # 见 llm_cost.py


class KBUploadRequest(BaseModel):
    title: str = Field(..., max_length=500)
    content: str = Field(..., max_length=2_000_000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBUploadResponse(BaseModel):
    doc_id: str
    chunk_count: int
    total_chars: int
    embedded: bool = False


class KBSearchRequest(BaseModel):
    query: str = Field(..., max_length=4000)
    top_k: int = 5
    doc_ids: list[str] | None = None


class KBSearchHit(BaseModel):
    doc_id: str | None
    chunk_id: str | None
    title: str | None
    content: str | None
    score: float | None
    match: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBDocument(BaseModel):
    doc_id: str | None
    title: str | None
    chunk_count: int
    first_indexed_at: str | None = None
    embedded: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBDeleteResponse(BaseModel):
    deleted: int


def _store_error(e: Exception, code: str) -> ApiError:
    if isinstance(e, KBDimsMismatch):
        return ApiError("kb_dims_mismatch", 500, index_dims=e.index_dims, embed_dims=e.embed_dims)
    if isinstance(e, ValueError):
        return ApiError("invalid_request", reason=e)
    if isinstance(e, RuntimeError):
        # No database / embedding endpoint configured but failing: operator config.
        return ApiError("embedding_not_configured", 503, reason=e)
    # Fixed text: driver errors carry hostnames; details stay in the log.
    return ApiError(code, 500)


@router.post("/api/kb/upload", response_model=KBUploadResponse)
async def kb_upload(req: KBUploadRequest, request: Request) -> KBUploadResponse:
    # Admin-gated: KB text is injected into generation / investigation prompts,
    # so an uploader can steer answers across the product.
    require_admin(request)
    if not req.content.strip():
        raise ApiError("content_empty")
    if not req.title.strip():
        raise ApiError("title_empty")
    try:
        result = await get_kb().add_document(title=req.title.strip(), content=req.content,
                                             metadata=req.metadata or {})
    except Exception as e:  # noqa: BLE001
        logger.warning("kb_upload_failed", extra={"title": req.title[:120], "error": str(e)[:200]})
        raise _store_error(e, "kb_upload_failed")
    audit.fire_and_forget(audit.write_event(
        "kb_upload", user=current_user(request),
        extra={"doc_id": result["doc_id"], "title": req.title[:120],
               "chunk_count": result["chunk_count"], "embedded": result["embedded"]}))
    return KBUploadResponse(**result)


@router.get("/api/kb/documents", response_model=list[KBDocument])
async def kb_documents() -> list[KBDocument]:
    try:
        rows = await get_kb().list_documents()
    except Exception as e:  # noqa: BLE001
        logger.warning("kb_list_failed", extra={"error": str(e)[:200]})
        raise _store_error(e, "kb_list_failed")
    return [KBDocument(**{**r, "metadata": r.get("metadata") or {}}) for r in rows]


@llm_post("/api/kb/search", rpm_env="RST_RATELIMIT_KB_SEARCH", rpm=60.0,
          response_model=list[KBSearchHit])
async def kb_search(req: KBSearchRequest) -> list[KBSearchHit]:
    if not req.query.strip():
        raise ApiError("query_empty")
    if req.top_k <= 0 or req.top_k > 50:
        raise ApiError("top_k_out_of_range")
    try:
        hits = await get_kb().retrieve(query=req.query, top_k=req.top_k, filter_doc_ids=req.doc_ids)
    except Exception as e:  # noqa: BLE001
        logger.warning("kb_search_failed", extra={"error": str(e)[:200]})
        raise _store_error(e, "kb_search_failed")
    return [KBSearchHit(**{**h, "metadata": h.get("metadata") or {}}) for h in hits]


@router.delete("/api/kb/{doc_id}", response_model=KBDeleteResponse)
async def kb_delete(doc_id: str, request: Request) -> KBDeleteResponse:
    require_admin(request)
    if not doc_id.strip():
        raise ApiError("doc_id_required")
    try:
        deleted = await get_kb().delete_document(doc_id.strip())
    except Exception as e:  # noqa: BLE001
        logger.warning("kb_delete_failed", extra={"doc_id": doc_id, "error": str(e)[:200]})
        raise _store_error(e, "kb_delete_failed")
    audit.fire_and_forget(audit.write_event(
        "kb_delete", user=current_user(request), extra={"doc_id": doc_id, "chunks": deleted}))
    return KBDeleteResponse(deleted=deleted)


@router.get("/api/kb/content-pack")
async def kb_content_pack_status() -> dict[str, Any]:
    try:
        return await content_pack_status()
    except Exception as e:  # noqa: BLE001
        raise _store_error(e, "kb_list_failed")


@router.post("/api/kb/content-pack/import")
async def kb_content_pack_import(request: Request) -> dict[str, Any]:
    require_admin(request)
    try:
        result = await import_content_pack()
    except Exception as e:  # noqa: BLE001
        logger.warning("kb_content_pack_import_failed", extra={"error": str(e)[:200]})
        raise _store_error(e, "kb_upload_failed")
    audit.fire_and_forget(audit.write_event(
        "kb_import_content_pack", user=current_user(request), extra=result))
    return {**result, **(await content_pack_status())}
