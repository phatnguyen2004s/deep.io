#!/bin/zsh
cd /Users/macintosh/iDo/deep.io
S=/private/tmp/claude-501/-Users-macintosh--claude-spares-spare-EQ2OuH/80cb8e1f-e618-4497-aa76-dc576eabbcbe/scratchpad/mvpBaseline.py
D=/Users/macintosh/iDo/deep.io/data
M=/Users/macintosh/iDo/deep.io-mvp
log() { echo "$(date +%H:%M) $*" >> data/bench/v2/queue.log; }
while pgrep -f "questionsV2.json --out data/bench/v2/beta" >/dev/null; do sleep 20; done
log "beta QA finished"
DEEPIO_STORE=alpha uv run deepio bench qa --questions data/alphaCorpus/questionsV2.json --out data/bench/v2/alpha > data/bench/v2/qaAlpha.log 2>&1
log "alpha QA finished rc=$?"
(cd $M && DEEPIO_PROFILE=mvpBeta uv run python $S $D/betaCorpus $D/betaCorpus/questionsV0.json data/bench/betaV0.json skipIngest > data/bench/betaV0.log 2>&1)
log "mvp beta finished rc=$?"
(cd $M && DEEPIO_PROFILE=mvpAlpha uv run python $S $D/alphaCorpus data/bench/alphaV0.json data/bench/alphaV0res.json skipIngest > data/bench/alphaV0q.log 2>&1)
log "mvp alpha finished rc=$?"
DEEPIO_STORE=beta uv run python - > data/bench/v2/reingestSoDo.log 2>&1 <<'EOF'
from pathlib import Path
from deepio.store.db import Store
from deepio.store.purge import purgeDocument
from deepio.ingest.pipeline import ingestPaths
for d in Store().listDocuments():
    if d["fileName"] == "SoDo_KienTruc_GiamSat_2026.pdf":
        purgeDocument(d["docId"])
doc = ingestPaths([Path("data/betaCorpus/docs/SoDo_KienTruc_GiamSat_2026.pdf")])[0]
print([(e.elementType.value, getattr(e, "caption", None)) for e in doc.elements])
EOF
log "SoDo reingest rc=$?"
DEEPIO_STORE=beta uv run deepio bench charts --out data/bench/v2/beta > data/bench/v2/chartsBeta.log 2>&1
DEEPIO_STORE=beta uv run deepio bench tables --out data/bench/v2/beta --mineru data/bench/beta/mineru > data/bench/v2/tablesBeta.log 2>&1
log "beta charts/tables rc=$?"
DEEPIO_STORE=alpha uv run deepio bench charts --corpus data/alphaCorpus --out data/bench/v2/alpha > data/bench/v2/chartsAlpha.log 2>&1
DEEPIO_STORE=alpha uv run deepio bench tables --corpus data/alphaCorpus --out data/bench/v2/alpha --mineru data/bench/alpha/mineru > data/bench/v2/tablesAlpha.log 2>&1
log "alpha charts/tables rc=$?"
DEEPIO_STORE=beta uv run deepio bench exact --out data/bench/v2/beta > data/bench/v2/exactBeta.log 2>&1
DEEPIO_STORE=alpha uv run deepio bench exact --out data/bench/v2/alpha > data/bench/v2/exactAlpha.log 2>&1
log "exact finished rc=$?"
log "ALL DONE"
