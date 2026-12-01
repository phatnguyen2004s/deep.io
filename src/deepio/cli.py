from __future__ import annotations

import json
from pathlib import Path

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command()
def ingest(paths: list[Path], reset: bool = typer.Option(False, help="Xóa dữ liệu cũ trước khi nạp")):
    from .ingest.pipeline import ingestPaths

    ingestPaths(paths, reset=reset)


@app.command()
def reindex():
    from .ingest.pipeline import reindexAll

    reindexAll()


@app.command()
def rechunk(out: Path | None = None):
    from .ingest.pipeline import rechunkAll

    stats = rechunkAll()
    print(stats["method"], stats["docs"], "tài liệu", stats["chunks"], "chunk", stats["llmCalls"], "lượt LLM", stats["seconds"], "s")
    if out:
        out.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")


@app.command()
def docinfo():
    from .ingest.pipeline import addDocInfo

    print(addDocInfo(), "đoạn thông tin văn bản")


@app.command()
def ask(question: str, debug: bool = False):
    from .query.orchestrator import Orchestrator

    ans, trace = Orchestrator().ask(question)
    print(ans.answer)
    for c in ans.citations:
        print(f"  [{c.sourceId}] {c.fileName} tr.{c.page or '-'}: {c.quote[:120]}")
    if debug:
        print(json.dumps(trace.toJsonDict(), ensure_ascii=False, indent=1)[:4000])


bench = typer.Typer(no_args_is_help=True, help="Tạo corpus mẫu và đo đánh giá")
app.add_typer(bench, name="bench")


@bench.command("corpus")
def benchCorpus(out: Path = Path("data/betaCorpus"), seed: int = 20261118):
    from .bench.corpus import makeCorpus

    print(json.dumps(makeCorpus(out, seed), ensure_ascii=False))


@bench.command("corpusExtra")
def benchCorpusExtra(corpus: Path = Path("data/betaCorpus"), seed: int = 20261126):
    from .bench.corpusExtra import extendCorpus

    print(json.dumps(extendCorpus(corpus, seed), ensure_ascii=False))


@bench.command("alphaExtra")
def benchAlphaExtra(corpus: Path = Path("data/alphaCorpus")):
    from .bench.alphaExtra import extendAlpha

    print(json.dumps(extendAlpha(corpus), ensure_ascii=False))


@bench.command("tables")
def benchTables(corpus: Path = Path("data/betaCorpus"), out: Path = Path("data/bench/beta"), mineru: Path | None = None):
    from .bench.tables import runTables

    s = runTables(corpus, out, mineru)
    s["native"].pop("rows", None)
    print(json.dumps(s, ensure_ascii=False, indent=1))


@bench.command("charts")
def benchCharts(corpus: Path = Path("data/betaCorpus"), parsed: Path | None = None, out: Path = Path("data/bench/beta")):
    from .bench.charts import runCharts
    from .settings import loadSettings

    parsed = parsed or loadSettings().path("paths.parsedDir")

    s = runCharts(corpus, parsed, out)
    s["nonChartFigures"].pop("rows", None)
    print(json.dumps(s, ensure_ascii=False, indent=1))


@bench.command("qa")
def benchQa(questions: Path = Path("data/betaCorpus/questionsV0.json"), out: Path = Path("data/bench/beta"), think: bool = False):
    from .bench.qa import runQa

    def show(r):
        print(f"{r['id']} {r['type']:<5} đúng={r['correct']} hạng={r.get('rank')} {r['seconds']:.1f}s", flush=True)

    print(json.dumps(runQa(questions, out, show, think=think), ensure_ascii=False, indent=1))


@bench.command("retrieval")
def benchRetrieval(questions: Path = Path("data/betaCorpus/questionsV0.json"), out: Path = Path("data/bench/beta")):
    from .bench.retrieval import runRetrieval

    print(json.dumps(runRetrieval(questions, out), ensure_ascii=False, indent=1))


@bench.command("judge")
def benchJudge(qa: Path = Path("data/bench/beta/qa.json"), model: str | None = None):
    from .bench.judge import runJudge

    print(json.dumps(runJudge(qa, model), ensure_ascii=False, indent=1))


@bench.command("questions")
def benchQuestions(corpus: Path = Path("data/betaCorpus")):
    from .bench.questionsV1 import build

    print(json.dumps(build(corpus, corpus / "questionsV1extra.json", corpus / "questionsV1.json"), ensure_ascii=False))


@bench.command("citereplay")
def benchCiteReplay(qa: Path = Path("data/bench/alpha/qa.json"), questions: Path = Path("data/alphaCorpus/questionsV1.json")):
    from .bench.citeReplay import replayTableCitations

    print(json.dumps(replayTableCitations(qa, questions), ensure_ascii=False, indent=1))


@bench.command("exact")
def benchExact(out: Path = Path("data/bench/beta")):
    from .bench.retrieval import runExactMatch

    print(json.dumps(runExactMatch(out), ensure_ascii=False, indent=1))


@bench.command("citepages")
def benchCitePages(qa: Path = Path("data/bench/alpha/qa.json"), questions: Path = Path("data/alphaCorpus/questions.json"),
                   docs: Path = Path("data/alphaCorpus/docs"), out: Path = Path("data/bench/alpha")):
    from .bench.citeDiag import runCiteDiag

    print(json.dumps(runCiteDiag(qa, questions, docs, out), ensure_ascii=False, indent=1))


@bench.command("export")
def benchExport(parsed: Path | None = None, out: Path = Path("data/export/beta")):
    from .bench.export import exportCorpus
    from .settings import loadSettings

    parsed = parsed or loadSettings().path("paths.parsedDir")

    s = exportCorpus(parsed, out)
    print(json.dumps({k: v for k, v in s.items() if k != "rows"}, ensure_ascii=False))


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    import uvicorn

    uvicorn.run("deepio.api.app:app", host=host, port=port)


@app.command()
def ui(host: str = "127.0.0.1", port: int = 8000):
    serve(host, port)


if __name__ == "__main__":
    app()
