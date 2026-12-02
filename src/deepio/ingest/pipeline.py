from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

from ..models.registry import getEmbedder, getLlm, getVlm
from ..schema import Document, Table
from ..settings import loadSettings
from ..store.db import Store
from ..store.vector.qdrantStore import VectorStore
from ..utils.hashing import sha256File
from ..utils.logging import getLogger
from .chunkers import chunkWith
from .router import UnsupportedFormat, detectDocType, detectFormat, iterFiles
from .summarize import summarizeTables

log = getLogger("ingest")
_ENT_VI = {"cve": "mã CVE", "ipv4": "địa chỉ IPv4", "ipv6": "địa chỉ IPv6", "domain": "tên miền", "md5": "mã băm MD5",
           "sha1": "mã băm SHA-1", "sha256": "mã băm SHA-256", "mitre": "kỹ thuật MITRE", "threatActor": "nhóm tấn công"}


_FMT_WHY = {"pdf": "PDF: chữ ký %PDF ở đầu tệp (không dựa vào đuôi tệp)",
            "docx": "DOCX: gói ZIP có word/document.xml",
            "txt": "TXT: văn bản thuần"}
_DOC_TYPE_VI = {"periodicReport": "Báo cáo định kỳ", "incidentReport": "Báo cáo sự cố", "procedure": "Quy trình",
                "playbook": "Playbook", "alertStats": "Thống kê cảnh báo", "threatIntel": "Tình báo mối đe doạ",
                "other": "Khác"}


def _noopStage(text, detail=None, kind="step"):
    return {"kind": kind, "text": text, "detail": detail}


def parseFile(path: Path, vlm=None, onStage=None) -> Document:
    stage = onStage or _noopStage
    fmt = detectFormat(path)
    stage("Nhận diện định dạng", _FMT_WHY.get(fmt.value, fmt.value), kind="format")
    h = sha256File(path)
    doc = Document(docId="d" + h[:10], fileName=path.name, fileHash=h, sourceFormat=fmt)
    stage("Tính mã băm SHA-256", f"Mã tài liệu {doc.docId}", kind="hash")
    if fmt.value == "pdf":
        from .parsers.pdfParser import PdfParser

        PdfParser(vlm=vlm).parse(path, doc, onStage=stage)
    elif fmt.value == "docx":
        from .parsers.docxParser import DocxParser

        ev = stage("Đọc đoạn văn, bảng và biểu đồ trong DOCX", kind="read")
        DocxParser(vlm=vlm).parse(path, doc)
        ev["detail"] = f"{len(doc.elements)} phần tử theo đúng thứ tự trong tệp"
        if loadSettings().get("ingest.renderDocx", True):
            ev = stage("Dựng trang PDF từ DOCX để định vị từng đoạn", kind="pages")
            from .layout.docxAlign import align
            from .layout.docxRender import renderDocx

            pdf = renderDocx(path, loadSettings().path("paths.dataDir") / "rendered" / f"{doc.docId}.pdf")
            if pdf is not None:
                n = align(doc, pdf)
                ev["detail"] = f"{len(doc.pages)} trang, định vị được {n}/{len(doc.elements)} phần tử"
                log.info("%s: dựng %d trang, định vị %d/%d phần tử", path.name, len(doc.pages), n, len(doc.elements))
    else:
        from .parsers.txtParser import TxtParser

        ev = stage("Đọc văn bản", kind="read")
        TxtParser().parse(path, doc)
        ev["detail"] = f"Bảng mã {doc.metadata.get('encoding', 'UTF-8')}, {len(doc.elements)} phần tử"
    n = {k: sum(1 for e in doc.elements if e.elementType.value == k) for k in ("heading", "paragraph", "listItem", "table", "chart", "figure")}
    found = [f"{n['heading']} tiêu đề" if n["heading"] else None, f"{n['paragraph'] + n['listItem']} đoạn văn",
             f"{n['table']} bảng" if n["table"] else None, f"{n['chart']} biểu đồ" if n["chart"] else None,
             f"{n['figure']} hình" if n["figure"] else None]
    stage("Nhận ra cấu trúc tài liệu", ", ".join(x for x in found if x), kind="found")
    doc.docType = detectDocType(path.name, doc.title)
    stage("Phân loại tài liệu", f"{_DOC_TYPE_VI.get(doc.docType.value, doc.docType.value)}"
          f"{' · tiêu đề: ' + doc.title if doc.title else ''} (theo từ khoá trong tên tệp và tiêu đề)", kind="classify")
    doc.metadata["sourcePath"] = str(path.resolve())
    doc.ingestedAt = dt.datetime.now()
    return doc


def tableOpts(s) -> dict:
    return {"restitch": s.get("ingest.restitchTables", False), "tableChars": s.get("ingest.tableChunkChars", 1500)}


def ingestPaths(paths: list[Path], reset: bool = False, onProgress=None, onStage=None) -> list[Document]:
    s = loadSettings()
    store, vs = Store(), VectorStore(s)
    embedder = getEmbedder(s)
    think = s.get("ingest.think", True)
    vlm = getVlm(s, think=think) if s.get("ingest.useVlm", True) else None
    llm = getLlm(s, think=think) if s.get("ingest.llmTableSummary", False) else None
    method = s.get("ingest.chunking", "docBased")
    chunkLlm = getLlm(s, think=False) if method == "llm" else None
    if reset:
        store.reset()
    parsedDir = s.path("paths.parsedDir")
    parsedDir.mkdir(parents=True, exist_ok=True)
    first = True
    docs = []
    for f in iterFiles(paths):
        t0 = time.perf_counter()

        def stage(text, detail=None, kind="step", name=f.name):
            ev = {"kind": kind, "text": text, "detail": detail}
            if onStage:
                onStage(name, ev)
            return ev

        try:
            doc = parseFile(f, vlm, onStage=stage)
        except UnsupportedFormat as e:
            log.warning("Bỏ qua: %s", e)
            continue
        except Exception:
            log.exception("Không đọc được %s, bỏ qua tệp này", f.name)
            stage("Lỗi khi đọc tệp, bỏ qua", kind="error")
            continue
        tables = [e for e in doc.elements if isinstance(e, Table)]
        if tables:
            stage(f"Tóm tắt {len(tables)} bảng thành câu mô tả", "bằng LLM" if llm else "tất định, theo hàng / cột / giá trị",
                  kind="summary")
        doc.cacheFiles += summarizeTables(tables, llm)
        ev = stage("Chia đoạn và gắn ngữ cảnh (đề mục, trang, mốc thời gian)", kind="chunk")
        chunks, _ = chunkWith(doc, method, embedder, chunkLlm, s.get("ingest.minChunkChars", 0), s.get("ingest.docInfo", False),
                                     **tableOpts(s))
        avg = round(sum(len(c.displayText) for c in chunks) / len(chunks)) if chunks else 0
        ev["detail"] = f"{len(chunks)} đoạn, trung bình {avg} ký tự"
        keys = sorted({k for c in chunks for k in c.payload.entityKeys})
        periods = list(dict.fromkeys(p.label for c in chunks for p in c.entities.periods))
        groups = {}
        for k in keys:
            groups.setdefault(k.split(":")[0], []).append(k.split(":", 1)[1])
        ent = [f"{len(v)} {_ENT_VI.get(g, g)}" for g, v in groups.items()]
        stage("Trích mã định danh và mốc thời gian",
              (", ".join(ent) or "Không có mã định danh") + (" · mốc: " + ", ".join(periods[:4]) if periods else ""),
              kind="entity")
        texts = [c.embedText for c in chunks]
        ev = stage(f"Tạo vector ngữ nghĩa và từ khoá cho {len(chunks)} đoạn (BGE-M3)", kind="embed")
        dense = embedder.embedDense(texts) if texts else []
        sparse = embedder.embedSparse(texts) if texts else []
        if dense:
            ev["detail"] = f"vector {len(dense[0])} chiều + vector từ khoá thưa"
        if dense:
            vs.ensure(len(dense[0]), reset=reset and first)
            first = False
        for old in set(store.docIdsByFileName(doc.fileName)) | {doc.docId}:
            vs.deleteDoc(old)
            store.deleteDocument(old)
            if old != doc.docId:
                log.info("Thay phiên bản cũ %s của %s", old, doc.fileName)
                stage("Xoá phiên bản cũ cùng tên", f"Mã {old}", kind="replace")
        if chunks:
            vs.upsert(chunks, dense, sparse)
        stage("Ghi chỉ mục vector Qdrant", f"{len(chunks)} điểm (ngữ nghĩa + từ khoá)", kind="index")
        store.save(doc, chunks)
        stage("Lưu vào SQLite", f"{len(doc.elements)} phần tử, {len(chunks)} đoạn và thông tin tài liệu", kind="save")
        (parsedDir / f"{doc.docId}.json").write_text(json.dumps(doc.toJsonDict(), ensure_ascii=False, indent=1),
                                                       encoding="utf-8")
        n = {k: sum(1 for e in doc.elements if e.elementType.value == k) for k in ("paragraph", "table", "chart")}
        log.info("%s [%s] %s: %d phần tử (%s), %d chunk, %.1fs", doc.docId, doc.sourceFormat.value, f.name,
                 len(doc.elements), n, len(chunks), time.perf_counter() - t0)
        doc.metadata["ingestSeconds"] = round(time.perf_counter() - t0, 1)
        doc.metadata["chunks"] = len(chunks)
        docs.append(doc)
        if onProgress:
            onProgress(doc)
    return docs


def reindexAll() -> None:
    s = loadSettings()
    store, vs = Store(), VectorStore(s)
    chunks = store.allChunks()
    emb = getEmbedder(s)
    texts = [c.embedText for c in chunks]
    dense, sparse = emb.embedDense(texts), emb.embedSparse(texts)
    vs.ensure(len(dense[0]), reset=True)
    vs.upsert(chunks, dense, sparse)
    log.info("Đã index lại %d chunk", len(chunks))


def rechunkAll(onDoc=None) -> dict:
    s = loadSettings()
    store, vs = Store(), VectorStore(s)
    method = s.get("ingest.chunking", "docBased")
    emb = getEmbedder(s)
    llm = getLlm(s, think=False) if method == "llm" else None
    stats = {"method": method, "docs": 0, "chunks": 0, "llmCalls": 0, "seconds": 0.0, "perDoc": {}}
    t0 = time.perf_counter()
    first = True
    for meta in store.listDocuments():
        d0 = time.perf_counter()
        doc = store.loadDocument(meta["docId"])
        chunks, calls = chunkWith(doc, method, emb, llm, s.get("ingest.minChunkChars", 0), s.get("ingest.docInfo", False),
                                     **tableOpts(s))
        secs = time.perf_counter() - d0
        texts = [c.embedText for c in chunks]
        dense, sparse = emb.embedDense(texts), emb.embedSparse(texts)
        vs.ensure(len(dense[0]), reset=first)
        first = False
        vs.deleteDoc(doc.docId)
        vs.upsert(chunks, dense, sparse)
        store.save(doc, chunks)
        stats["docs"] += 1
        stats["chunks"] += len(chunks)
        stats["llmCalls"] += calls
        stats["perDoc"][doc.fileName] = {"chunks": len(chunks), "llmCalls": calls, "chunkSeconds": round(secs, 1),
                                         "lengths": [len(c.displayText) for c in chunks if c.payload.representation == "main"]}
        log.info("%s: %d chunk (%s), %.1fs", doc.fileName, len(chunks), method, secs)
        if onDoc:
            onDoc(doc, chunks)
    stats["seconds"] = round(time.perf_counter() - t0, 1)
    return stats


def addDocInfo() -> int:
    from .docInfo import docInfoChunk

    s = loadSettings()
    store, vs = Store(), VectorStore(s)
    emb = getEmbedder(s)
    chunks = [c for d in store.listDocuments() if (c := docInfoChunk(store.loadDocument(d["docId"]))) is not None]
    if not chunks:
        return 0
    texts = [c.embedText for c in chunks]
    vs.upsert(chunks, emb.embedDense(texts), emb.embedSparse(texts))
    store.saveChunks(chunks)
    log.info("Thêm %d đoạn thông tin văn bản", len(chunks))
    return len(chunks)
