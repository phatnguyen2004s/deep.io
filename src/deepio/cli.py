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
def ask(question: str, debug: bool = False):
    from .query.orchestrator import Orchestrator

    ans, trace = Orchestrator().ask(question)
    print(ans.answer)
    for c in ans.citations:
        print(f"  [{c.sourceId}] {c.fileName} tr.{c.page or '-'}: {c.quote[:120]}")
    if debug:
        print(json.dumps(trace.toJsonDict(), ensure_ascii=False, indent=1)[:4000])


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    import uvicorn

    uvicorn.run("deepio.api.app:app", host=host, port=port)


@app.command()
def ui(host: str = "127.0.0.1", port: int = 8000):
    serve(host, port)


if __name__ == "__main__":
    app()
