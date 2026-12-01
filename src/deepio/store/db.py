from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from pydantic import TypeAdapter

from ..schema import Chunk, Document, Element
from ..settings import loadSettings

_ELEMENT = TypeAdapter(Element)
_lock = threading.Lock()

DDL = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, file_name TEXT, file_hash TEXT, source_format TEXT, doc_type TEXT,
  title TEXT, n_pages INTEGER, ingested_at TEXT, json TEXT
);
CREATE TABLE IF NOT EXISTS elements (
  element_id TEXT PRIMARY KEY, doc_id TEXT, element_type TEXT, ord INTEGER, page_start INTEGER, json TEXT
);
CREATE INDEX IF NOT EXISTS ix_elements_doc ON elements(doc_id, ord);
CREATE TABLE IF NOT EXISTS chunks (chunk_id TEXT PRIMARY KEY, doc_id TEXT, json TEXT);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(doc_id);
"""


class Store:
    def __init__(self, path: Path | None = None):
        path = path or loadSettings().path("paths.dbPath")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(DDL)

    def reset(self) -> None:
        with _lock:
            self.conn.executescript("DELETE FROM documents; DELETE FROM elements; DELETE FROM chunks;")
            self.conn.commit()

    def deleteDocument(self, docId: str) -> None:
        with _lock:
            for t in ("documents", "elements", "chunks"):
                self.conn.execute(f"DELETE FROM {t} WHERE doc_id = ?", (docId,))
            self.conn.commit()

    def countDocument(self, docId: str) -> dict[str, int]:
        return {t: self.conn.execute(f"SELECT COUNT(*) FROM {t} WHERE doc_id = ?", (docId,)).fetchone()[0]
                for t in ("documents", "elements", "chunks")}

    def chunkCounts(self) -> dict[str, int]:
        return dict(self.conn.execute(
            "SELECT doc_id, COUNT(*) FROM chunks WHERE COALESCE(json_extract(json, '$.payload.representation'), 'main')"
            " = 'main' GROUP BY doc_id").fetchall())

    def docIdsByFileName(self, fileName: str) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT doc_id FROM documents WHERE file_name = ?", (fileName,))]

    def save(self, doc: Document, chunks: list[Chunk]) -> None:
        self.deleteDocument(doc.docId)
        meta = doc.model_copy(update={"elements": []})
        with _lock:
            self.conn.execute(
                "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?)",
                (doc.docId, doc.fileName, doc.fileHash, doc.sourceFormat.value, doc.docType.value, doc.title,
                 len(doc.pages), doc.ingestedAt.isoformat() if doc.ingestedAt else None,
                 json.dumps(meta.toJsonDict(), ensure_ascii=False)),
            )
            self.conn.executemany(
                "INSERT INTO elements VALUES (?,?,?,?,?,?)",
                [(e.elementId, e.docId, e.elementType.value, e.order, e.provenance.pageStart,
                  json.dumps(e.toJsonDict(), ensure_ascii=False)) for e in doc.elements],
            )
            self.conn.executemany(
                "INSERT INTO chunks VALUES (?,?,?)",
                [(c.chunkId, c.payload.docId, json.dumps(c.toJsonDict(), ensure_ascii=False)) for c in chunks],
            )
            self.conn.commit()


    def saveChunks(self, chunks: list[Chunk]) -> None:
        with _lock:
            self.conn.executemany(
                "INSERT OR REPLACE INTO chunks VALUES (?,?,?)",
                [(c.chunkId, c.payload.docId, json.dumps(c.toJsonDict(), ensure_ascii=False)) for c in chunks],
            )
            self.conn.commit()

    def getElement(self, elementId: str) -> Element | None:
        row = self.conn.execute("SELECT json FROM elements WHERE element_id = ?", (elementId,)).fetchone()
        return _ELEMENT.validate_python(json.loads(row[0])) if row else None

    def getElements(self, ids: list[str]) -> dict[str, Element]:
        if not ids:
            return {}
        q = ",".join("?" * len(ids))
        rows = self.conn.execute(f"SELECT element_id, json FROM elements WHERE element_id IN ({q})", ids).fetchall()
        return {r[0]: _ELEMENT.validate_python(json.loads(r[1])) for r in rows}

    def getDocument(self, docId: str) -> Document | None:
        row = self.conn.execute("SELECT json FROM documents WHERE doc_id = ?", (docId,)).fetchone()
        return Document.model_validate(json.loads(row[0])) if row else None

    def loadDocument(self, docId: str) -> Document | None:
        doc = self.getDocument(docId)
        if doc is None:
            return None
        rows = self.conn.execute("SELECT json FROM elements WHERE doc_id = ? ORDER BY ord", (docId,)).fetchall()
        doc.elements = [_ELEMENT.validate_python(json.loads(r[0])) for r in rows]
        return doc

    def listDocuments(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT doc_id, file_name, source_format, doc_type, title, n_pages, ingested_at, file_hash FROM documents "
            "ORDER BY file_name"
        ).fetchall()
        keys = ["docId", "fileName", "sourceFormat", "docType", "title", "nPages", "ingestedAt", "fileHash"]
        return [dict(zip(keys, r)) for r in rows]

    def allChunks(self) -> list[Chunk]:
        return [Chunk.model_validate(json.loads(r[0])) for r in self.conn.execute("SELECT json FROM chunks")]

    def payloads(self, ids: list[str]) -> dict[str, dict]:
        return {cid: c.payload.toJsonDict() | {"chunkId": cid, "elementIds": c.elementIds}
                for cid, c in self.getChunks(ids).items()}

    def getChunks(self, ids: list[str]) -> dict[str, Chunk]:
        if not ids:
            return {}
        q = ",".join("?" * len(ids))
        rows = self.conn.execute(f"SELECT chunk_id, json FROM chunks WHERE chunk_id IN ({q})", ids).fetchall()
        return {r[0]: Chunk.model_validate(json.loads(r[1])) for r in rows}
