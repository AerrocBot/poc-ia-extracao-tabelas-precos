"""Estratégias opt-in, validação local e rastreabilidade. Nunca publica no ERP."""
from collections import Counter
from datetime import date
import logging
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import __version__, llm, tools
from .config import AIConfig
from .errors import InputError, LayoutError, ProviderError, ValidationError
from .model import add, cleaned, validate
from .observability import event, stage, require_healthy
from .pipeline import FIXTURE_SHA
from .reference import verify_fixture


def compact(value):
    return " ".join(cleaned(value).split()).casefold()


def contains_token(text, value):
    # Não aceita 1390 dentro de 11390 nem parte de um valor com centavos.
    return bool(re.search(r"(?<![\w.,])"+re.escape(compact(value))+r"(?![\w.,])",compact(text)))


def invalid_field(field, reason, *, record=None, page=None):
    # Campos, motivos e índices definidos pelo código, nunca valores da resposta.
    context = {"campo": field, "motivo": reason}
    if record is not None:
        context["registro"] = record
    if page is not None:
        context["pagina"] = page
    event(logging.ERROR, "ia_campo_invalido", **context)
    where = ("Registro IA "+str(record)+(f", página {page}" if page is not None else "")+": ") if record is not None else "Resposta IA: "
    raise ProviderError(f"{where}campo {field}: {reason}.")


def check_string(value, limit=512, required=False, *, field, record=None, page=None):
    # Null explícito é ausência apenas para texto opcional. Chaves ausentes
    # continuam bloqueadas no contrato; nenhum dado obrigatório é preenchido.
    if value is None and not required:
        fields = {"campo": field}
        if record is not None:
            fields["registro"] = record
        if page is not None:
            fields["pagina"] = page
        event(logging.INFO, "ia_opcional_nulo_normalizado", **fields)
        return ""
    if not isinstance(value, str):
        invalid_field(field, "esperado texto", record=record, page=page)
    if len(value) > limit:
        invalid_field(field, f"tamanho excede {limit} caracteres", record=record, page=page)
    if required and not value.strip():
        invalid_field(field, "valor obrigatório vazio", record=record, page=page)
    if any(ord(c)<32 and c not in "\t\n\r" for c in value):
        invalid_field(field, "caractere de controle", record=record, page=page)
    return cleaned(value)


def check_date(value, *, field, record=None, page=None):
    value=check_string(value,10,field=field,record=record,page=page)
    if value:
        try:
            if date.fromisoformat(value).isoformat()!=value:
                raise ValueError
        except ValueError:
            invalid_field(field, "vigência inválida (esperado AAAA-MM-DD)", record=record, page=page)
    return value


def page_counts(payload,total,rows):
    if not isinstance(payload,list) or len(payload)!=total:
        raise ProviderError("IA não declarou todas as páginas.")
    counts=Counter(r["pagina"] for r in rows)
    result={}
    for item in payload:
        if (not isinstance(item,dict) or set(item)!={"pagina","status","registros"}
            or type(item["pagina"]) is not int or not 1<=item["pagina"]<=total
            or type(item["registros"]) is not int):
            raise ProviderError("Mapa de páginas IA inválido.")
        page=item["pagina"]; n=counts[page]
        if (page in result or item["registros"]!=n or
            item["status"]!=("com_itens" if n else "sem_itens")):
            raise ProviderError("Mapa IA incompleto, incerto ou divergente da extração.")
        result[page]={"pagina":page,"layout":"llm","registros":n,"registros_apos_erratas":n}
    return [result[p] for p in range(1,total+1)]


def guarded_ocr(snapshot,page,lang):
    info=tools.run_tool("pdfinfo","-f",page,"-l",page,snapshot)
    size=re.search(r"size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts",info)
    if not size or not all(10 <= float(size[i]) <= 1200 for i in (1,2)):
        raise ProviderError("Página fora do limite geométrico seguro para OCR local.")
    return tools.page_ocr(snapshot,page,lang,snapshot.parent)


def validate_response(payload, *, snapshot, total, digest, lang):
    if not isinstance(payload,dict):
        invalid_field("raiz", "esperado objeto JSON")
    if set(payload)!=llm.TOP_KEYS:
        missing=sorted(llm.TOP_KEYS-set(payload))
        invalid_field("raiz", "chaves obrigatórias ausentes: "+", ".join(missing) if missing else "chaves extras não permitidas")
    if payload["moeda"]!="BRL":
        raise ProviderError("Moeda não confirmada como BRL; não converter nem presumir.")
    if not isinstance(payload["registros"],list) or not 1<=len(payload["registros"])<=llm.MAX_ROWS:
        raise ProviderError("Quantidade de registros IA inválida ou fora do limite.")
    supplier=check_string(payload["fornecedor"],256,field="fornecedor")
    version=check_string(payload["versao"],128,field="versao")
    start=check_date(payload["vigencia"],field="vigencia")
    if not isinstance(payload["condicoes_fonte"],list) or len(payload["condicoes_fonte"])>50:
        raise ProviderError("Condições comerciais IA inválidas.")
    conditions=[check_string(c,2000,True,field=f"condicoes_fonte[{i}]") for i,c in enumerate(payload["condicoes_fonte"],1)]
    evidence_by_page={}; ocr={}
    def source(page):
        if page not in evidence_by_page:
            evidence_by_page[page]=tools.page_text(snapshot,page)
        return evidence_by_page[page]
    def verified(page,quote):
        if compact(quote) in compact(source(page)):
            return True
        if page not in ocr:
            with stage("conferencia_evidencia_ocr",pagina=page):
                ocr[page]=guarded_ocr(snapshot,page,lang)
        return compact(quote) in compact(ocr[page])
    # Confirmar moeda localmente; não confiar só na classificação da LLM.
    all_text=" ".join(source(p) for p in range(1,total+1))
    currency_expr=r"(?:R\s*\$|\bBRL\b|\breais\b)"
    if not re.search(currency_expr,all_text,re.I):
        # PDF escaneado: OCR só até que exista confirmação explícita.
        for p in range(1,total+1):
            if p not in ocr:
                with stage("conferencia_moeda_ocr",pagina=p):
                    ocr[p]=guarded_ocr(snapshot,p,lang)
            if re.search(currency_expr,ocr[p],re.I):
                break
        else:
            raise ProviderError("Moeda BRL sem confirmação local no documento.")
    if re.search(r"(?:\bUSD\b|\bEUR\b|US\s*\$|€|\bGBP\b)",all_text+" "+" ".join(ocr.values()),re.I):
        raise ProviderError("Documento contém múltiplas moedas ou moeda não BRL; revisão manual.")
    rows=[]
    for i,item in enumerate(payload["registros"],1):
        if not isinstance(item,dict):
            invalid_field("registro", "esperado objeto JSON", record=i)
        p=item.get("pagina")
        valid_page = type(p) is int and 1<=p<=total
        if set(item)!=llm.ROW_KEYS:
            missing=sorted(llm.ROW_KEYS-set(item))
            invalid_field("registro", "chaves obrigatórias ausentes: "+", ".join(missing) if missing else "chaves extras não permitidas", record=i, page=p if valid_page else None)
        if not valid_page:
            invalid_field("pagina", "página inválida", record=i)
        product=check_string(item["produto"],256,True,field="produto",record=i,page=p)
        code=check_string(item["codigo"],64,field="codigo",record=i,page=p)
        cfg=check_string(item["configuracao"],256,field="configuracao",record=i,page=p)
        dims=check_string(item["medidas"],256,field="medidas",record=i,page=p)
        finish=check_string(item["acabamento"],256,field="acabamento",record=i,page=p)
        beginning=check_date(item["inicio"],field="inicio",record=i,page=p)
        end=check_date(item["fim"],field="fim",record=i,page=p)
        raw=check_string(item["preco_original"],64,True,field="preco_original",record=i,page=p)
        status=check_string(item["situacao"],32,True,field="situacao",record=i,page=p)
        quote=check_string(item["evidencia"],2500,True,field="evidencia",record=i,page=p)
        if not verified(p,quote):
            invalid_field("evidencia", "evidência literal não encontrada no texto/OCR local", record=i, page=p)
        anchor=code or product
        if not contains_token(quote,anchor):
            invalid_field("evidencia", "identificador não localizado na evidência", record=i, page=p)
        if not contains_token(quote,raw):
            invalid_field("preco_original", "preço/estado sem evidência literal", record=i, page=p)
        try:
            row=add(rows,code=code,product=product,cfg=cfg,dims=dims,finish=finish,
                    raw=raw,page=p,start=beginning,end=end,evidence=quote,
                    method="LLM + evidência local", review="Prioritária",
                    note="Proposta da IA: conferir associação produto/variação, preço, vigência e completude com o PDF.")
        except ValidationError:
            invalid_field("preco_original", "preço inválido ou fora do limite comercial", record=i, page=p)
        if row["situacao"]!=status:
            invalid_field("situacao", "situação não corresponde ao preço impresso", record=i, page=p)
        if not row["variacao"]:
            row["variacao"]="Sem variação informada"
    pages=page_counts(payload["paginas"],total,rows)
    for page_info in pages:
        p=page_info["pagina"]
        if not page_info["registros"]:
            # OCR de páginas sem camada textual, para não aceitar silenciosamente
            # uma possível omissão. Um PDF realmente em branco pode exigir revisão.
            if not source(p).strip() and p not in ocr:
                with stage("conferencia_pagina_sem_itens",pagina=p):
                    ocr[p]=guarded_ocr(snapshot,p,lang)
            if re.search(r"R\s*\$\s*\d|(?<!\d)\d[\d.]*,\d{2}(?!\d)",source(p)+" "+ocr.get(p,""),re.I):
                raise ProviderError(f"Página {p} declarada sem itens, mas contém valor monetário; conferir completude.")
    known=digest==FIXTURE_SHA
    validate(rows,generic=not known)
    if known:
        verify_fixture(rows)
        # Critérios adicionais da amostra, independentes da saída produzida pela IA.
        for r in rows:
            expected_end=("2027-01-31" if (r["codigo"],r["acabamento"],r["inicio"])==("ALE-65","Freijó","2027-01-04")
                          else "2027-03-31" if (r["codigo"],r["acabamento"])==("QUA-45","Travertino") else "")
            if r["fim"]!=expected_end:
                raise ProviderError("Vigência final diverge da referência conhecida.")
            if r["preco"] is None:
                expected_status="Sob consulta" if r["codigo"] in ("IPE-01","ARD-160") else "Indisponível"
                if r["situacao"]!=expected_status:
                    raise ProviderError("Estado sem preço diverge da referência conhecida.")
    # Checagem de presença dos atributos da IA no texto local. Não é prova
    # de associação na coluna correta; revisão integral ainda é obrigatória.
    semantic_source=compact(all_text+" "+" ".join(ocr.values()))
    for i,r in enumerate(rows,1):
        if not known:
            for field in ("produto","configuracao","medidas","acabamento"):
                if r[field] and compact(r[field]) not in semantic_source:
                    invalid_field(field, "atributo sem confirmação textual local", record=i, page=r["pagina"])
            for field in ("inicio","fim"):
                if r[field]:
                    br=date.fromisoformat(r[field]).strftime("%d/%m/%Y")
                    if not (contains_token(semantic_source,br) or contains_token(semantic_source,r[field])):
                        invalid_field(field, "vigência sem confirmação literal local", record=i, page=r["pagina"])
    # Metadados não verificados nunca são tratados como fatos comerciais automáticos.
    full_source=compact(all_text+" "+" ".join(ocr.values()))
    conditions=[c for c in conditions if compact(c) in full_source]
    supplier=supplier if supplier and compact(supplier) in full_source else ""
    version=version if version and contains_token(full_source,version) else ""
    if start:
        br=date.fromisoformat(start).strftime("%d/%m/%Y")
        if not (contains_token(full_source,start) or contains_token(full_source,br)):
            start=""
    meta={"fornecedor":supplier or "Não confirmado", "versao":version or "Não confirmada",
          "vigencia":start, "condicoes_fonte":conditions,
          "condicoes":["Valores em reais conforme fonte; impostos, frete, descontos e unidade exigem conferência.",
                       "IA: evidências literais verificadas localmente; associação, vigências e completude exigem revisão humana."],
          "descricao_precos":"Preços em R$ conforme fonte. Conferência manual integral; não publica no ERP.",
          "paginas":total,"total_linhas":len(rows),
          "variacoes_distintas":len({(r["codigo"] or r["produto"],r["acabamento"] or r["variacao"]) for r in rows}),
          "situacoes":dict(Counter(r["situacao"] for r in rows)),"revisoes":dict(Counter(r["revisao"] for r in rows)),
          "por_pagina":dict(Counter(str(r["pagina"]) for r in rows)),"roteamento":pages,
          "correcoes_visuais":[],"cobertura_amostra_validada":known,
          "publicacao":"Bloqueada: todas as linhas de IA aguardam conferência humana integral; sem integração ERP."}
    event(logging.INFO,"resultado_ia_validado",registros=len(rows),gabarito_conferido=known)
    return rows,ocr,meta


def extract_hybrid(pdf, lang, revisions_path, no_default_revisions, config: AIConfig, local_extract):
    if config.mode=="local":
        return local_extract(pdf,lang,revisions_path,no_default_revisions=no_default_revisions)
    if revisions_path is not None:
        raise InputError("Manifestos de revisão explícitos exigem --modo local; IA não ignora correções fornecidas.")
    # Preflight fora de qualquer fallback: arquivo/corrupção/senha, dependências,
    # volume e autorização. Lê bytes uma vez, usa a mesma cópia em ambos os caminhos.
    pdf=Path(pdf)
    with stage("preflight_hibrido"):
        data,digest=tools.load_pdf(pdf)
        deps=tools.check_dependencies(lang)
    attempts=[]
    with TemporaryDirectory(prefix="precos-hibrido-") as tmp:
        snapshot=Path(tmp)/"input.pdf"
        with stage("snapshot_hibrido"):
            snapshot.write_bytes(data)
            total=tools.pdf_info(snapshot)
        def local():
            with stage("extracao_local"):
                return local_extract(snapshot,lang,None,no_default_revisions=no_default_revisions)
        def ai():
            with stage("extracao_ia"):
                if total>llm.MAX_PAGES_AI:
                    raise ProviderError("PDF excede limite IA (20 páginas).")
                require_healthy()
                payload=llm.request_json(data,config)
                with stage("validacao_resposta_ia"):
                    return validate_response(payload,snapshot=snapshot,total=total,digest=digest,lang=lang)
        order=[("local",local),("ia",ai)] if config.mode=="local-primeiro" else [("ia",ai),("local",local)]
        for idx,(method,call) in enumerate(order):
            try:
                rows,ocr,meta=call()
            except (LayoutError,ValidationError,ProviderError) as exc:
                # Nunca converte falhas de I/O, dependência, entrada, configuração
                # ou erros inesperados em uma transferência externa.
                attempts.append({"metodo":method,"status":"falha","codigo":exc.code,"tipo":type(exc).__name__,
                                 "mensagem":str(exc)[:240]})
                # A mensagem da estratégia anterior não pode desaparecer no
                # terminal. Preserva o código final e os tipos nos logs/auditoria.
                if idx==len(order)-1:
                    event(logging.ERROR,"estrategias_esgotadas",tentativas=attempts)
                    detail=" | ".join(f"{a['metodo']} [{a['codigo']}]: {a['mensagem']}" for a in attempts)
                    raise type(exc)(f"Todas as estratégias falharam: {detail}") from None
                event(logging.WARNING,"fallback_acionado",origem=method,destino=order[idx+1][0],
                      tipo_erro=type(exc).__name__,codigo_saida=exc.code,mensagem=attempts[-1]["mensagem"])
                continue
            attempts.append({"metodo":method,"status":"sucesso"})
            meta.update(arquivo=pdf.name,sha256=digest,versao_prototipo=__version__,
                        idioma_ocr=lang,dependencias={"xlsxwriter":deps["xlsxwriter"],"idiomas_ocr":deps["idiomas_ocr"],"versoes_executaveis":deps["versoes_executaveis"]},
                        estrategia=config.public(),metodo_selecionado=method,tentativas_extracao=attempts)
            return rows,ocr,meta
    raise RuntimeError("Estratégia sem resultado.")
