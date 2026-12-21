"""Orquestra extração, validação e auditoria; não publica registros."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import logging
from . import __version__, adapter, tools
from .errors import LayoutError, ValidationError
from .model import validate
from .revisions import Revisions
from .observability import stage,event,persist_failed_ocr
from .reference import verify_fixture

FIXTURE_SHA = "fde2c2e6231d186d3c362d10688bb27bd2e4346b8a8afe732d3b36aa53b07add"
DEFAULT_REVISIONS = Path(__file__).resolve().parents[1] / "revisoes_visuais.json"


def extract(pdf, lang="eng", revisions_path=None, *, no_default_revisions=False):
    ocr_texts = {}
    try:
        return _extract(pdf, lang, revisions_path, no_default_revisions, ocr_texts)
    except Exception:
        persist_failed_ocr(ocr_texts)
        raise


def _extract(pdf, lang, revisions_path, no_default_revisions, ocr_texts):
    pdf = Path(pdf)
    with stage("validacao_entrada"):
        data,digest = tools.load_pdf(pdf)
        event(logging.INFO,"entrada_identificada",sha256=digest,bytes=len(data))
    with stage("validacao_dependencias"):
        deps = tools.check_dependencies(lang)
    with stage("configuracao_revisoes"):
        revisions = Revisions.load(revisions_path or (None if no_default_revisions or not DEFAULT_REVISIONS.is_file() else DEFAULT_REVISIONS),
                                   digest, optional_default=revisions_path is None)
    metadata = {"arquivo":pdf.name,"sha256":digest,"versao_prototipo":__version__,"idioma_ocr":lang,
                "dependencias":{"xlsxwriter":deps["xlsxwriter"],"idiomas_ocr":deps["idiomas_ocr"],"versoes_executaveis":deps["versoes_executaveis"]}}
    rows, pages, correction_pages, promos = [], [], [], []
    family = {}
    with TemporaryDirectory(prefix="precos-input-") as temp:
        directory = Path(temp)
        snapshot = directory / "input.pdf"
        with stage("snapshot_e_inspecao_pdf"):
            snapshot.write_bytes(data)
            total = tools.pdf_info(snapshot)
            event(logging.INFO,"pdf_inspecionado",paginas=total)
        with stage("leitura_capa",pagina=1):
            tools.ensure_a4(snapshot,1)
            cover = tools.page_text(snapshot,1)
            metadata.update(adapter.cover_info(cover))
        start = metadata["vigencia"]
        pages.append({"pagina":1,"layout":"capa","registros":0})
        for page in range(2,total+1):
            with stage("classificacao_pagina",pagina=page):
                tools.ensure_a4(snapshot,page,allow_landscape=True)
                text = tools.page_text(snapshot,page)
                layout = adapter.classify(text,page)
                event(logging.INFO,"layout_identificado",layout=layout)
            with stage("extracao_pagina",pagina=page,layout=layout):
                if layout=="estofados":
                    detail=adapter.upholstery(text,page,rows,start,family)
                elif layout=="cartoes":
                    tools.ensure_a4(snapshot,page)
                    crops = [tools.page_text(snapshot,page,crop) for crop in ((0,100,297,390),(298,100,297,390))]
                    detail, correction, promotions = adapter.cards(text,page,crops,rows,start)
                    correction_pages.append((page,correction))
                    promos.extend(promotions)
                elif layout=="ocr":
                    tools.ensure_a4(snapshot,page)
                    with stage("ocr_pagina",pagina=page):
                        raw = tools.page_ocr(snapshot,page,lang,directory)
                        ocr_texts[page] = raw
                    with stage("interpretacao_ocr",pagina=page):
                        detail = adapter.parse_ocr(raw,page,rows,start,revisions)
                    event(logging.WARNING,"conferencia_ocr_obrigatoria",registros=detail.get("registros",0))
                else:
                    raise LayoutError(f"Página {page}: página repetida/fora do fluxo conhecido.")
                pages.append({"pagina":page,"layout":layout,**detail})
                event(logging.INFO,"pagina_extraida",registros_pagina=detail.get("registros",0),acumulado=len(rows))
        with stage("reconciliacao_e_erratas"):
            seen_layouts = {p["layout"] for p in pages}
            expected_layouts = {"capa","estofados","cartoes","ocr"}
            if not expected_layouts.issubset(seen_layouts):
                raise LayoutError(f"Documento incompleto para o adaptador: faltam {sorted(expected_layouts-seen_layouts)}.")
            adapter.apply_corrections(rows,correction_pages,promos)
            revisions.finish()
        with stage("validacao_registros"):
            validate(rows)
            by_page = dict(Counter(str(r["pagina"]) for r in rows))
            if digest == FIXTURE_SHA:
                if total!=5 or len(rows)!=105 or by_page!={"2":45,"3":30,"4":23,"5":7}:
                    raise ValidationError("A cobertura da amostra divergiu do gabarito (105 registros). Revise o OCR/layout.")
                verify_fixture(rows)
                event(logging.INFO,"gabarito_conferido",registros=len(rows))
            else:
                event(logging.WARNING,"gabarito_nao_disponivel",mensagem="Documento diferente da amostra; conferência humana integral.")
    for entry in pages:
        entry["registros_apos_erratas"]=by_page.get(str(entry["pagina"]),0)
    metadata.update(paginas=total,total_linhas=len(rows),
                    variacoes_distintas=len({(r["codigo"],r["acabamento"]) for r in rows}),
                    situacoes=dict(Counter(r["situacao"] for r in rows)),
                    revisoes=dict(Counter(r["revisao"] for r in rows)),
                    por_pagina=by_page,roteamento=pages,correcoes_visuais=revisions.log,
                    cobertura_amostra_validada=(digest==FIXTURE_SHA),
                    publicacao="Bloqueada: todas as linhas aguardam conferência humana; sem integração ERP.")
    event(logging.INFO,"registros_validados",registros=len(rows),prioritarios=metadata["revisoes"].get("Prioritária",0))
    return rows,ocr_texts,metadata
