from __future__ import annotations

import json
import os
import queue
import threading
import time
import uuid
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..settings import CONFIG_DIR, loadSettings

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
ALLOWED = {".pdf", ".docx", ".txt"}
MAX_BYTES = 50 * 1024 * 1024


@asynccontextmanager
async def _lifespan(_: FastAPI):
    if os.environ.get("DEEPIO_WARMUP", "1") != "0":
        startWarmup()
    yield


app = FastAPI(title="deep.io API", version="0.1.0", lifespan=_lifespan,
              description="Hỏi đáp có trích dẫn trên tài liệu PDF/DOCX/TXT.")
_askLock = threading.Lock()
_jobs: dict[str, dict] = {}


_orchLock = threading.Lock()


@lru_cache(maxsize=1)
def _orchestrator():
    from ..query.orchestrator import Orchestrator

    return Orchestrator()


def orchestrator():
    with _orchLock:
        return _orchestrator()


class AskRequest(BaseModel):
    question: str
    model: str | None = None
    history: list[dict] | None = None


@app.get("/health")
def health():
    from ..store.vector.qdrantStore import VectorStore

    return {"status": "ok", "profile": loadSettings().profile, "chunks": VectorStore().count()}


def _checkAsk(req: AskRequest) -> tuple[str, str | None, list[dict], list[dict]]:
    from ..models.registry import llmChoices

    q = req.question.strip()
    if not q:
        raise HTTPException(400, "Câu hỏi rỗng")
    opts, default = llmChoices()
    model = req.model or default
    if opts and model not in {o["id"] for o in opts}:
        raise HTTPException(400, f"Không có mô hình '{model}'")
    history = [{"question": str(h.get("question", ""))[:500], "answer": str(h.get("answer", ""))[:800]}
               for h in (req.history or [])[-3:] if isinstance(h, dict) and h.get("question")]
    return q, model, opts, history


_warm = False


def _warmSearch() -> None:
    global _warm
    o = orchestrator()
    o.embedder.embedSparse(["khởi động"])
    o.reranker.score("khởi động", ["khởi động"])
    _warm = True


def _warmUp(emit) -> None:
    if _warm:
        return
    t0 = time.perf_counter()
    emit({"type": "load", "phase": "start", "text": "Đang nạp mô hình tìm kiếm BGE-M3 và bge-reranker-v2-m3 vào bộ nhớ"})
    _warmSearch()
    emit({"type": "load", "phase": "done", "ms": round((time.perf_counter() - t0) * 1000)})


WARM_PARTS = ("store", "search", "llm")
_warmup: dict = {"status": "idle", "stage": None, "step": 0, "steps": 3, "model": None, "label": None,
                 "error": None, "startedAt": None, "ms": None, "parts": dict.fromkeys(WARM_PARTS, "idle")}
_warmupGuard = threading.Lock()


def _partText(part: str, state: str, name: str | None) -> str:
    if part == "store":
        return "kho tài liệu"
    if part == "search":
        return "mô hình tìm kiếm BGE-M3 và reranker"
    return "máy chủ Ollama" if state == "starting" else f"mô hình trả lời {name or ''}".strip()


def _syncStage() -> None:
    parts = _warmup["parts"]
    busy = [_partText(k, v, _warmup["label"]) for k, v in parts.items() if v in ("loading", "starting")]
    ready = sum(v == "ready" for v in parts.values())
    starting = "starting" in parts.values()
    head = "Đang khởi động" if starting and len(busy) == 1 else "Đang nạp"
    _warmup.update(step=min(len(WARM_PARTS), ready + 1),
                   stage=f"{head} {' và '.join(busy)}" if busy else None)


def _runWarmup(modelId: str | None) -> None:
    from ..models.registry import getLlm, getLlmChoice, llmChoices

    opts, _ = llmChoices()
    label = next((o["label"] for o in opts if o["id"] == modelId), None)
    t0 = time.perf_counter()
    parts = _warmup["parts"]
    errors: list[Exception] = []

    def setPart(part: str, state: str) -> None:
        parts[part] = state
        _syncStage()

    def loadLlm() -> None:
        try:
            llm = getLlmChoice(modelId)[0] if modelId and opts else getLlm()
            _warmup.update(label=label or llm.model)
            http = getattr(llm, "http", None)
            if http is not None and hasattr(http, "ensureServer") and not http.isUp():
                setPart("llm", "starting")
                http.ensureServer()
            setPart("llm", "loading")
            if http is not None and hasattr(http, "isLoaded") and not http.isLoaded(llm.model):
                http.load(llm.model)
            setPart("llm", "ready")
        except Exception as e:
            setPart("llm", "error")
            errors.append(e)

    try:
        with _askLock:
            llmThread = threading.Thread(target=loadLlm, daemon=True)
            llmThread.start()
            if not _warm:
                setPart("store", "loading")
                orchestrator()
                setPart("store", "ready")
                setPart("search", "loading")
                _warmSearch()
            setPart("store", "ready")
            setPart("search", "ready")
            llmThread.join()
        if errors:
            raise errors[0]
        _warmup.update(status="ready", stage=None, error=None, ms=round((time.perf_counter() - t0) * 1000))
    except Exception as e:
        _warmup.update(status="error", stage=None, error=f"{e.__class__.__name__}: {e}",
                       ms=round((time.perf_counter() - t0) * 1000))


def startWarmup(modelId: str | None = None) -> dict:
    from ..models.registry import llmChoices

    opts, default = llmChoices()
    modelId = modelId or default
    with _warmupGuard:
        if _warmup["status"] == "loading" or (_warmup["status"] == "ready" and _warmup["model"] == modelId):
            return dict(_warmup)
        _warmup.update(status="loading", model=modelId,
                       label=next((o["label"] for o in opts if o["id"] == modelId), None),
                       error=None, startedAt=time.time(), ms=None,
                       parts={"store": "ready" if _warm else "loading", "search": "ready" if _warm else "loading",
                              "llm": "loading"})
        _syncStage()
        threading.Thread(target=_runWarmup, args=(modelId,), daemon=True).start()
        return dict(_warmup)


class WarmupRequest(BaseModel):
    model: str | None = None


@app.get("/api/warmup")
def warmupStatus():
    return {**_warmup, "parts": dict(_warmup["parts"]), "serverNow": time.time()}


@app.post("/api/warmup")
def warmupModel(req: WarmupRequest):
    from ..models.registry import llmChoices

    opts, _ = llmChoices()
    if req.model and opts and req.model not in {o["id"] for o in opts}:
        raise HTTPException(400, f"Không có mô hình '{req.model}'")
    st = startWarmup(req.model)
    return {**st, "parts": dict(st["parts"]), "serverNow": time.time()}


def _answer(q: str, model: str | None, opts: list[dict], history: list[dict] | None = None, onEvent=None) -> dict:
    from ..query.smalltalk import detectSmalltalk
    from .view import answerHtml, buildAnswerView

    label = next((x["label"] for x in opts if x["id"] == model), None)
    if (reply := detectSmalltalk(q, label)) is not None:
        return {"status": "outofscope", "statusLabel": "Ngoài phạm vi", "answerHtml": answerHtml(reply), "sources": [], "checks": [],
                "warnings": [], "numbers": [], "debug": {}, "elapsedMs": 0, "model": None}

    with _askLock:
        _warmUp(onEvent or (lambda ev: None))
        o = orchestrator()
        ans, trace = o.ask(q, llmId=model if opts else None, onEvent=onEvent, history=history)
        view = buildAnswerView(o, ans, trace)
        view["model"] = next((x["label"] for x in opts if x["id"] == model), trace.models.get("llm"))
        return view


@app.post("/api/ask")
def apiAsk(req: AskRequest):
    return _answer(*_checkAsk(req))


@app.post("/api/ask/stream")
def apiAskStream(req: AskRequest):
    q, model, opts, history = _checkAsk(req)
    events: queue.Queue = queue.Queue()

    def work():
        if _askLock.locked():
            events.put({"type": "step", "kind": "wait", "text": "Đang chờ câu hỏi trước xử lý xong"})
        try:
            events.put({"type": "done", "data": _answer(q, model, opts, history, onEvent=events.put)})
        except Exception as e:
            events.put({"type": "error", "message": f"{e.__class__.__name__}: {e}"})
        events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def lines():
        while (ev := events.get()) is not None:
            yield json.dumps(ev, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/config")
def uiConfig():
    f = CONFIG_DIR / "ui.yaml"
    from ..models.registry import llmChoices

    data = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else {}
    opts, default = llmChoices()
    return {"welcome": data.get("welcome", ""), "models": [{"id": o["id"], "label": o["label"]} for o in opts],
            "defaultModel": default}


def _runIngest(jobId: str, paths: list[Path]) -> None:
    from ..ingest.pipeline import ingestPaths
    from ..schema import Chart, Table
    from ..store.db import Store
    from ..utils.hashing import sha256File

    job = _jobs[jobId]
    job["status"] = "running"

    def emit(kind, text, detail=None, file=None):
        ev = {"kind": kind, "text": text, "detail": detail, "file": file}
        job["events"].append(ev)
        return ev

    def onStage(name, ev):
        ev["file"] = name
        job["events"].append(ev)
        job["current"] = {**(job.get("current") or {"fileName": name, "startedAt": time.time()}), "stage": ev["text"]}

    job["current"] = {"fileName": paths[0].name, "stage": "Chuẩn bị mô hình đọc tài liệu", "startedAt": time.time()}
    ev = emit("prepare", "Chuẩn bị mô hình đọc tài liệu")
    t0 = time.time()
    try:
        orchestrator()
    except Exception as e:
        job.update(status="error", error=f"{e.__class__.__name__}: {e}", current=None)
        return
    ev["detail"] = f"BGE-M3 và Docling sẵn sàng sau {max(1, round(time.time() - t0))} giây" if time.time() - t0 > 1 else "đã có sẵn trong bộ nhớ"
    store = Store()
    for k, p in enumerate(paths, 1):
        emit("file", f"Tệp {k}/{len(paths)}: {p.name}", file=p.name)
        same = next((d for d in store.listDocuments() if d["fileHash"] == sha256File(p)), None)
        if same:
            job["same"].append({"fileName": p.name, "existing": same["fileName"]})
            emit("skip", "Bỏ qua: nội dung giống hệt tài liệu đã có", same["fileName"], file=p.name)
            if same["fileName"] != p.name:
                p.unlink(missing_ok=True)
            continue
        replaced = bool(store.docIdsByFileName(p.name))
        job["current"] = {"fileName": p.name, "stage": "Bắt đầu", "startedAt": time.time()}
        try:
            docs = ingestPaths([p], onStage=onStage)
        except Exception as e:
            docs, err = [], f"{e.__class__.__name__}: {e}"
        else:
            err = "Định dạng không hỗ trợ hoặc không đọc được nội dung"
        if not docs:
            job["failed"].append({"fileName": p.name, "error": err})
            emit("fail", "Không nạp được tệp này", err, file=p.name)
            if not store.docIdsByFileName(p.name):
                p.unlink(missing_ok=True)
            continue
        doc = docs[0]
        sec = doc.metadata.get("ingestSeconds")
        emit("done", "Xong, sẵn sàng để hỏi", f"trong {sec:.1f} giây".replace(".", ",") if sec is not None else None, file=p.name)
        job["done"].append({"fileName": doc.fileName, "docId": doc.docId, "docType": doc.docType.value,
                            "title": doc.title, "format": doc.sourceFormat.value,
                            "tables": sum(isinstance(e, Table) for e in doc.elements),
                            "charts": sum(isinstance(e, Chart) for e in doc.elements),
                            "pages": len(doc.pages), "chunks": doc.metadata.get("chunks", 0),
                            "seconds": sec, "replaced": replaced})
    job["current"] = None
    job.update(status="done", storeCount=len(store.listDocuments()), finishedAt=time.time())


@app.post("/api/documents")
async def addDocuments(files: Annotated[list[UploadFile], File()]):
    raw = loadSettings().path("paths.rawDir")
    raw.mkdir(parents=True, exist_ok=True)
    saved, rejected = [], []
    for f in files:
        name = Path(f.filename or "").name
        if Path(name).suffix.lower() not in ALLOWED:
            rejected.append({"fileName": name, "reason": "Chỉ nhận PDF, DOCX, TXT"})
            continue
        data = await f.read()
        if len(data) > MAX_BYTES:
            rejected.append({"fileName": name, "reason": "Tệp lớn hơn 50 MB"})
            continue
        p = raw / name
        p.write_bytes(data)
        saved.append(p)
    jobId = uuid.uuid4().hex[:10]
    _jobs[jobId] = {"id": jobId, "status": "queued" if saved else "done", "files": [p.name for p in saved],
                     "done": [], "failed": [], "same": [], "events": [], "rejected": rejected, "skipped": [], "current": None,
                     "startedAt": time.time()}
    if saved:
        threading.Thread(target=_runIngest, args=(jobId, saved), daemon=True).start()
    return _jobs[jobId]


@app.get("/api/documents")
def listDocuments():
    from ..store.db import Store

    store = Store()
    chunks = store.chunkCounts()
    return {"documents": [d | {"chunks": chunks.get(d["docId"], 0)} for d in store.listDocuments()]}


@app.delete("/api/documents/{docId}")
def deleteDocument(docId: str):
    from ..store.purge import purgeDocument

    if any(j["status"] in ("queued", "running") for j in _jobs.values()):
        raise HTTPException(409, "Đang nạp tài liệu, hãy xoá sau khi nạp xong.")
    if not _askLock.acquire(blocking=False):
        raise HTTPException(409, "Đang trả lời một câu hỏi, hãy xoá sau khi trả lời xong.")
    try:
        return purgeDocument(docId)
    except KeyError:
        raise HTTPException(404, "Không có tài liệu này trong kho (có thể đã bị xoá).") from None
    finally:
        _askLock.release()


@app.get("/api/jobs/{jobId}")
def job(jobId: str):
    if jobId not in _jobs:
        raise HTTPException(404, "Không có tác vụ")
    job = _jobs[jobId]
    return {**job, "events": [dict(e) for e in list(job.get("events", []))], "serverNow": time.time()}


@app.get("/assets/{path:path}")
def assets(path: str):
    base = loadSettings().path("paths.assetsDir").resolve()
    p = (base / path).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "Không có asset")
    return FileResponse(p)


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
