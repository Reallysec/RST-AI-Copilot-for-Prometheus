# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Knowledge base on PostgreSQL/pgvector (rag.py)."""
from __future__ import annotations

import asyncio

import pytest

from backend import rag


def test_lexical_tokens_cover_cjk_bigrams_and_words():
    t = rag._tokens("接口 down 怎么排查 ifOperStatus")
    assert {"接口", "down", "排查", "ifoperstatus"} <= t


def test_parse_runbook_splits_front_matter_and_languages():
    front, zh, en = rag.parse_runbook("---\nid: x\nalerts: [A]\n---\n# 中文\n正文\n---\n# English\nbody\n")
    assert front["id"] == "x" and front["alerts"] == ["A"]
    assert zh.startswith("# 中文") and en.startswith("# English")


def test_augment_unchanged_without_database(monkeypatch):
    monkeypatch.delenv("RST_DB_URL", raising=False)
    monkeypatch.delenv("RST_USER_DB_URL", raising=False)
    out, used = asyncio.run(rag.augment_prompt_meta("prompt", retrieval_query="接口 down"))
    assert (out, used) == ("prompt", 0)


def test_store_retrieve_delete_without_embedding_model(pg, monkeypatch):
    monkeypatch.setattr(rag, "embedding_configured", lambda: False)
    kb = rag.get_kb()
    r = asyncio.run(kb.add_document("接口中断排查", "接口 down 时先看对端 ifOperStatus，再看光模块。",
                                    {"source_key": "t1"}))
    assert r["chunk_count"] == 1 and r["embedded"] is False
    asyncio.run(kb.add_document("CPU 高", "看 hwEntityCpuUsage", {}))
    hits = asyncio.run(kb.retrieve("接口 down 怎么排查", top_k=3))
    assert hits[0]["title"] == "接口中断排查" and hits[0]["match"] == "lexical"
    docs = asyncio.run(kb.list_documents())
    assert len(docs) == 2
    assert asyncio.run(kb.delete_by_source_key("t1")) == 1
    assert asyncio.run(kb.delete_document(r["doc_id"])) == 0


def test_vector_retrieval_and_dim_guard(pg, monkeypatch):
    class _Emb:
        def __init__(self, dim):
            self.dim = dim

        async def embed_texts(self, texts):
            # "接口" texts point one way, everything else the other.
            return [[1.0] + [0.0] * (self.dim - 1) if "接口" in t else [0.0, 1.0] + [0.0] * (self.dim - 2)
                    for t in texts]

    monkeypatch.setattr(rag, "embedding_configured", lambda: True)
    monkeypatch.setattr(rag, "get_embedding_client", lambda: _Emb(4))
    kb = rag.get_kb()
    asyncio.run(kb.add_document("接口", "接口 down", {}))
    asyncio.run(kb.add_document("风扇", "fan failure", {}))
    assert asyncio.run(kb.index_dims()) == 4
    hits = asyncio.run(kb.retrieve("接口 状态", top_k=1))
    assert hits[0]["title"] == "接口" and hits[0]["match"] == "vector" and hits[0]["score"] > 0.99
    monkeypatch.setattr(rag, "get_embedding_client", lambda: _Emb(8))
    with pytest.raises(rag.KBDimsMismatch):
        asyncio.run(kb.add_document("x", "y", {}))


def test_content_pack_import_is_idempotent_and_runbook_lookup(pg, monkeypatch):
    monkeypatch.setattr(rag, "embedding_configured", lambda: False)
    first = asyncio.run(rag.import_content_pack())
    again = asyncio.run(rag.import_content_pack())
    assert first["imported"] == again["imported"] > 0
    st = asyncio.run(rag.content_pack_status())
    assert st["imported"] == first["imported"]
    hits = asyncio.run(rag.runbook_chunks_for_alert("NetworkInterfaceDown", "zh"))
    assert hits and hits[0]["metadata"]["runbook_id"] == "interface_down"
