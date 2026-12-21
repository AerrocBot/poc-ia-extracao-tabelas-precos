"""I/O de PDF/OCR; sem shell, com limite de tempo e diagnóstico explícito."""
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import hashlib
import logging
import time
import os
import re
import shutil
import subprocess
from .errors import DependencyError, InputError, LayoutError
from .observability import stage, event

BINARIES = ("pdfinfo", "pdftotext", "pdftoppm", "tesseract")
MAX_BYTES = 50 * 1024 * 1024
MAX_PAGES = 50
TIMEOUT_SECONDS = 90


def run_tool(*args, timeout=TIMEOUT_SECONDS):
    with stage("ferramenta_externa", ferramenta=str(args[0]), timeout_s=timeout):
        return _run_tool(*args, timeout=timeout)


def _run_tool(*args, timeout=TIMEOUT_SECONDS):
    env = os.environ.copy()
    for key in tuple(env):
        if not key.upper().endswith("_API_KEY"):
            continue
        env.pop(key,None)
    env.update({"LC_ALL": "C", "LANG": "C"})
    try:
        proc = subprocess.run(
            list(map(str, args)), check=False, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=env,
        )
    except FileNotFoundError as exc:
        raise DependencyError(f"Executável ausente: {args[0]}. Consulte --diagnostico.") from exc
    except subprocess.TimeoutExpired as exc:
        raise LayoutError(f"{args[0]} excedeu {timeout} s. Confira tamanho e integridade do PDF.") from exc
    except OSError as exc:
        raise DependencyError(f"Não foi possível executar {args[0]}: {exc}") from exc
    if proc.returncode:
        event(logging.ERROR,"ferramenta_codigo_retorno",codigo_retorno=proc.returncode)
        detail = " ".join(proc.stderr.split())[:300]
        if args[0]=="pdfinfo" and "password" in detail.lower():
            raise InputError("PDF protegido por senha; forneça uma cópia autorizada sem criptografia.")
        raise LayoutError(f"{args[0]} falhou (código {proc.returncode}). {detail or 'Confira o PDF e as dependências.'}")
    if len(args)==2 and str(args[1]) in ("-v","--version"):
        return proc.stdout+"\n"+proc.stderr
    return proc.stdout


def check_dependencies(lang="eng"):
    missing = [name for name in BINARIES if not shutil.which(name)]
    try:
        excel_version = version("XlsxWriter")
    except PackageNotFoundError:
        missing.append("biblioteca Python XlsxWriter (pip install -r requirements.txt)")
        excel_version = None
    if missing:
        raise DependencyError("Dependências ausentes: " + ", ".join(missing) +
                              ". No Windows, prefira Docker ou instale Poppler/Tesseract no PATH.")
    if not re.fullmatch(r"[a-z]{3}(?:\+[a-z]{3})*", lang):
        raise InputError("Idioma OCR inválido. Exemplos: eng, por, por+eng.")
    installed = set(run_tool("tesseract", "--list-langs").splitlines()[1:])
    absent = sorted(set(lang.split("+")) - installed)
    if absent:
        raise DependencyError(f"Pacotes de idioma OCR ausentes: {', '.join(absent)}. Instale-os ou use um idioma disponível.")
    tool_versions={}
    for name in BINARIES:
        arg="--version" if name=="tesseract" else "-v"
        lines=[x.strip() for x in run_tool(name,arg).splitlines() if x.strip()]
        tool_versions[name]=lines[0][:200] if lines else "não identificado"
    return {"versoes_executaveis":tool_versions,"executaveis": {name: shutil.which(name) for name in BINARIES},
            "xlsxwriter": excel_version, "idiomas_ocr": sorted(installed), "idioma_selecionado": lang}


def load_pdf(path: Path):
    try:
        if not path.is_file():
            raise InputError(f"PDF não encontrado: {path}")
        if path.stat().st_size > MAX_BYTES:
            raise InputError(f"PDF excede o limite de {MAX_BYTES // 1024**2} MB.")
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except OSError as exc:
        raise InputError(f"Não foi possível ler o PDF: {exc}") from exc
    if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
        raise InputError("Arquivo inválido ou acima do limite; forneça um PDF íntegro.")
    return data, hashlib.sha256(data).hexdigest()


def pdf_info(pdf):
    info = run_tool("pdfinfo", pdf)
    match = re.search(r"^Pages:\s+(\d+)", info, re.M)
    if not match or not 1 <= int(match[1]) <= MAX_PAGES:
        raise LayoutError(f"Quantidade de páginas inválida ou superior a {MAX_PAGES}.")
    if re.search(r"^Encrypted:\s+yes", info, re.M | re.I):
        raise InputError("PDF protegido por senha; forneça uma cópia autorizada sem criptografia.")
    return int(match[1])


def page_text(pdf, page, crop=None):
    args = ["pdftotext", "-enc", "UTF-8", "-layout", "-f", str(page), "-l", str(page)]
    if crop:
        x, y, w, h = crop
        args += ["-x", str(x), "-y", str(y), "-W", str(w), "-H", str(h)]
    return run_tool(*args, pdf, "-")


def ensure_a4(pdf, page, *, allow_landscape=False):
    info = run_tool("pdfinfo", "-f", page, "-l", page, pdf)
    size = re.search(r"size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", info)
    rotation = re.search(r"rot:\s+(\d+)", info)
    portrait=bool(size and abs(float(size[1])-595.276)<=3 and abs(float(size[2])-841.89)<=3)
    landscape=bool(size and abs(float(size[1])-841.89)<=3 and abs(float(size[2])-595.276)<=3)
    if not (portrait or (allow_landscape and landscape)) or (rotation and int(rotation[1]) != 0):
        raise LayoutError(f"Página {page}: layout fora da geometria A4 conhecida.")


def page_ocr(pdf, page, lang, directory):
    stem = directory / f"raster-{page}"
    run_tool("pdftoppm", "-f", page, "-l", page, "-r", "300", "-png", "-singlefile", pdf, stem)
    image = stem.with_suffix(".png")
    if not image.is_file():
        raise LayoutError(f"Página {page}: renderização não produziu imagem.")
    raw = run_tool("tesseract", image, "stdout", "-l", lang, "--psm", "6")
    if not raw.strip():
        raise LayoutError(f"Página {page}: OCR vazio; confira a imagem.")
    return raw
