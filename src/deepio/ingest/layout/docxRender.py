from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def sofficeBin() -> str | None:
    for name in ("soffice", "libreoffice"):
        if p := shutil.which(name):
            return p
    mac = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    return mac if Path(mac).exists() else None


def renderDocx(docx: Path, outPdf: Path, timeout: int = 180) -> Path | None:
    exe = sofficeBin()
    if exe is None:
        return None
    outPdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([exe, f"-env:UserInstallation=file://{tmp}/lo", "--headless", "--convert-to", "pdf",
                            "--outdir", tmp, str(docx)], check=True, capture_output=True, timeout=timeout)
        except (subprocess.SubprocessError, OSError):
            return None
        produced = Path(tmp) / (docx.stem + ".pdf")
        if not produced.exists():
            return None
        shutil.move(str(produced), outPdf)
    return outPdf
