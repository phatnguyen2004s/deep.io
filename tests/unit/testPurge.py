import json

from deepio.schema import Chunk, ChunkPayload, Document, ElementType
from deepio.settings import Settings
from deepio.store.db import Store
from deepio.store.purge import purgeDocument
from deepio.store.vector.qdrantStore import VectorStore


def makeSettings(root):
    data = root / "data"
    return Settings({
        "profile": "test",
        "paths": {"dataDir": str(data), "rawDir": str(data / "raw"), "parsedDir": str(data / "parsed"),
                  "assetsDir": str(data / "assets"), "cacheDir": str(data / "cache"),
                  "tracesDir": str(data / "traces"), "dbPath": str(data / "db" / "test.sqlite")},
        "qdrant": {"mode": "local", "path": str(data / "qdrant"), "collection": "testChunks"},
    })


def addDoc(s, store, vs, docId, fileName, cacheFiles):
    data = s.path("paths.dataDir")
    doc = Document(docId=docId, fileName=fileName, fileHash=docId, sourceFormat="txt", cacheFiles=cacheFiles)
    chunk = Chunk(chunkId=f"{docId}_c1", elementIds=[f"{docId}_l1_par1"], embedText="x", displayText="x",
                  payload=ChunkPayload(docId=docId, fileName=fileName, elementType=ElementType.PARAGRAPH))
    store.save(doc, [chunk])
    vs.upsert([chunk], [[0.1, 0.2, 0.3, 0.4]], [{1: 0.5}])
    (data / "assets" / docId).mkdir(parents=True, exist_ok=True)
    (data / "assets" / docId / "page_1.png").write_bytes(b"png")
    (data / "parsed").mkdir(parents=True, exist_ok=True)
    (data / "parsed" / f"{docId}.json").write_text("{}")
    (data / "raw").mkdir(parents=True, exist_ok=True)
    (data / "raw" / fileName).write_text("nội dung")
    for rel in cacheFiles:
        p = data / "cache" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{}")


def testPurgeRemovesEverythingButSharedCache(tmp_path):
    s = makeSettings(tmp_path)
    store = Store(s.path("paths.dbPath"))
    vs = VectorStore(s)
    vs.ensure(4)
    addDoc(s, store, vs, "dAAA", "a.txt", ["vlm/own.json", "vlm/shared.json", "tableSummary/own.json"])
    addDoc(s, store, vs, "dBBB", "b.txt", ["vlm/shared.json"])
    traces = s.path("paths.tracesDir")
    traces.mkdir(parents=True)
    (traces / "t1.json").write_text(json.dumps({"retrieved": [{"chunkId": "dAAA_c1"}]}))
    (traces / "t2.json").write_text(json.dumps({"retrieved": [{"chunkId": "dBBB_c1"}]}))

    out = purgeDocument("dAAA", store, vs, s)

    data = s.path("paths.dataDir")
    assert out["remaining"] == {"sqlite": {"documents": 0, "elements": 0, "chunks": 0}, "qdrantPoints": 0, "files": 0}
    assert out["cacheFiles"] == 2 and out["traceFiles"] == 1 and out["assetFiles"] == 1
    assert out["parsedJson"] and out["rawFile"]
    assert not (data / "cache/vlm/own.json").exists() and not (data / "cache/tableSummary/own.json").exists()
    assert (data / "cache/vlm/shared.json").exists()
    assert not (traces / "t1.json").exists() and (traces / "t2.json").exists()
    assert not (data / "assets/dAAA").exists() and (data / "assets/dBBB").exists()
    assert (data / "raw/b.txt").exists() and vs.countDoc("dBBB") == 1
    assert [d["docId"] for d in store.listDocuments()] == ["dBBB"]
