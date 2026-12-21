"""Adaptador Oficina Modelo: roteamento por conteúdo e reconciliação de evidências.

Não é um extrator universal. Layout desconhecido bloqueia o lote, sem publicar.
"""
import re
import logging
import unicodedata
from collections import Counter
from .errors import LayoutError, ValidationError
from .observability import event
from .model import PRICE, CODE, DATE, GRADES, DASHES, add, flag, iso, next_day, money, cleaned


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn")


def classify(text, page):
    if not text.strip():
        return "ocr"
    n = folded(text)
    if page == 1 and "condicoes gerais" in n and "oficina modelo moveis" in n:
        return "capa"
    if all(word in n for word in ("estofados", "configuracao", "grade 1", "grade 4", "couro")):
        return "estofados"
    if "mesas, cadeiras e aparadores" in n and "correcoes desta edicao" in n:
        return "cartoes"
    raise LayoutError(f"Página {page}: layout textual desconhecido; cadastrar adaptador ou enviar para revisão manual.")


def cover_info(text):
    if classify(text, 1) != "capa":
        raise LayoutError("Capa do fornecedor Oficina Modelo não reconhecida.")
    vig = re.search(r"Vigência a partir de (" + DATE + ")", text, re.I)
    ver = re.search(r"TABELA DE PREÇOS N[º°]\s*(\d+)", text, re.I)
    if not vig or not ver:
        raise LayoutError("Capa sem versão ou vigência reconhecível.")
    conditions_block=re.split(r"Grades de tecido",text,flags=re.I)[0].split("Condições gerais",1)[-1]
    conditions=[" ".join(line.split()) for line in conditions_block.splitlines() if re.match(r"^\s*[0-9]+\.\s",line)]
    if not conditions or not any("sem IPI" in line for line in conditions):
        raise LayoutError("Condições comerciais da capa não reconhecidas; validar manualmente.")
    return {"fornecedor":"Oficina Modelo Móveis", "versao":ver[1], "vigencia":iso(vig[1]),
            "condicoes_fonte":conditions, "condicoes":["Preço extraído da tabela por unidade, sem IPI, conforme capa.",
             "COM, IPI, frete e desconto não calculados; validar condições de origem."]}


def upholstery(text, page, rows, start, family):
    found = set()
    for line in text.splitlines():
        line = cleaned(line)
        if not re.match(r"^"+CODE+r"\s", line):
            continue
        fields = re.split(r" {2,}", line)
        code = fields[0]
        prefix = code.split("-")[0]
        if code in found:
            raise LayoutError(f"Página {page}: linha de código repetida {code}.")
        found.add(code)
        if len(fields) == 9:
            _, product, cfg, dims, *prices = fields
            if prefix in family and family[prefix] != product:
                raise LayoutError(f"Página {page}: família de produtos ambígua ({prefix}).")
            family[prefix] = product
        elif len(fields) == 8 and prefix in family:
            _, cfg, dims, *prices = fields
            product = family[prefix]
        else:
            raise LayoutError(f"Página {page}: linha ou contexto de produto não reconhecido ({code}).")
        if len(prices) != 5 or not re.fullmatch(r"\d+\s*×\s*\d+\s*×\s*\d+", dims):
            raise LayoutError(f"Página {page}: grade/dimensões incompletas ({code}).")
        for finish, raw in zip(GRADES, prices):
            add(rows, code=code, product=product, cfg=cfg, dims=dims, finish=finish, raw=raw,
                page=page, start=start, evidence=line)
    # Códigos que aparecem no bloco de tabela mas não se tornaram linhas não podem sumir.
    expected = set(re.findall(CODE, text))
    if not found or expected != found:
        raise LayoutError(f"Página {page}: códigos não reconciliados: {sorted(expected-found)}.")
    return {"codigos_detectados": len(found), "registros": len(found)*5}


def cards(text, page, crops, rows, start):
    """Cartões em duas colunas: confere todos os preços e códigos contra o texto integral."""
    body, corrections = text.split("Correções desta edição", 1)
    initial = len(rows)
    code_set = set()
    printed_prices = 0
    no_price = 0
    promotions = []
    for crop in crops:
        product = code = cfg = dims = None
        for line in crop.splitlines():
            line = cleaned(line)
            if re.match(r"^(Mesa |Cadeira |Banqueta |Aparador )", line):
                product, code = line, None
            elif match := re.match(r"^("+CODE+r")\s*·\s*(.+)$", line):
                code, detail = match.groups()
                if not product:
                    raise LayoutError(f"Página {page}: produto não identificado para {code}.")
                if code in code_set:
                    raise LayoutError(f"Página {page}: cartão duplicado {code}.")
                code_set.add(code)
                cfg = "" if detail.endswith(" cm") else detail
                dims = detail.removesuffix(" cm") if detail.endswith(" cm") else ""
            elif re.search(r"\.\s+\.", line):
                if not code:
                    raise LayoutError(f"Página {page}: acabamento sem código.")
                finish = re.split(r"\s+\.\s+\.", line, maxsplit=1)[0].rstrip("*")
                values = re.findall(r"R\$\s*("+PRICE+r")(?![0-9.,])", line)
                consult = "sob consulta" in line.casefold()
                if len(values)>2 or (bool(values)==consult) or line.count("R$") != len(values):
                    raise LayoutError(f"Página {page}: preço de cartão ambíguo ({code}/{finish}).")
                printed_prices += len(values)
                no_price += int(consult)
                row = add(rows, code=code, product=product, cfg=cfg, dims=dims, finish=finish,
                          raw=values[-1] if values else "sob consulta", page=page, start=start,
                          evidence=line, original=" / ".join(values) if len(values)>1 else None)
                if len(values)>1:
                    promotions.append((row, values))
                    flag(row, "Dois preços impressos; conferir promoção e vigência.")
    expected_codes = set(re.findall(CODE, body))
    expected_prices = len(re.findall(r"R\$\s*"+PRICE+r"(?![0-9.,])", body))
    expected_missing = len(re.findall(r"sob consulta", body, re.I))
    if (code_set != expected_codes or printed_prices != expected_prices or no_price != expected_missing
        or not code_set or len(rows)==initial or {r["codigo"] for r in rows[initial:]} != code_set):
        raise LayoutError(f"Página {page}: recorte não reconciliou os cartões/códigos/preços com o texto integral.")
    return {"codigos_detectados":len(code_set),"registros":len(rows)-initial,
            "precos_impressos":printed_prices,"sem_preco":no_price}, corrections, promotions


def apply_corrections(rows, correction_pages, promos):
    """Interpreta apenas padrões explícitos, sem inferir alterações comerciais."""
    handled = set()
    for page, text in correction_pages:
        rules = [cleaned(line).lstrip("• ").strip() for line in text.splitlines() if line.strip().startswith("•")]
        if not rules:
            raise LayoutError(f"Página {page}: seção de correções vazia ou ilegível.")
        for line in rules:
            def find(code, finish):
                hits = [r for r in rows if r["codigo"]==code and r["acabamento"].casefold()==finish.casefold()]
                if len(hits)!=1:
                    raise LayoutError(f"Página {page}: errata com chave ausente/ambígua {code}/{finish}.")
                return hits[0]
            def evidence(row):
                row["evidencia"] += f" | p.{page}: {line}"
            if match := re.fullmatch(r".+?\(("+CODE+r")\),\s*([^:]+):\s*R\$\s*("+PRICE+r")\..+", line):
                code, finish, val = match.groups()
                row = find(code, finish)
                if row["preco"] is None:
                    raise ValidationError("Errata de preço sobre item sem preço; revisão necessária.")
                row["preco"] = str(money(val))
                evidence(row)
                flag(row, f"Preço corrigido pela errata da página {page}; validar antes de publicar.")
            elif match := re.fullmatch(r".+? em (.+?) \(("+CODE+r")\) sai de linha em ("+DATE+r")\..+", line):
                finish, code, end = match.groups()
                row = find(code, finish)
                row["fim"] = iso(end)
                evidence(row)
                flag(row, "Encerramento de pedidos na data indicada.")
            elif match := re.fullmatch(r".+? em (.+?) \(("+CODE+r")\): depois de ("+DATE+r"), volta a valer R\$\s*("+PRICE+r")\.", line):
                finish, code, end, val = match.groups()
                row = find(code, finish)
                matching = [values for promo, values in promos if promo is row]
                if len(matching)!=1 or money(matching[0][0]) != money(val):
                    raise LayoutError(f"Página {page}: retorno promocional não coincide com o preço regular impresso ({code}).")
                row["fim"] = iso(end)
                evidence(row)
                flag(row, "Preço promocional até o fim da vigência.")
                future = row.copy()
                future.update(preco=str(money(val)), preco_original=val, inicio=next_day(row["fim"]), fim="",
                              observacao=f"Retorno ao preço regular após promoção, conforme errata p.{page}.")
                rows.insert(rows.index(row)+1, future)
                handled.add(id(row))
            else:
                raise LayoutError(f"Página {page}: regra de errata não reconhecida: {line[:160]}")
    if {id(row) for row,_ in promos} != handled:
        raise LayoutError("Há preço promocional sem regra de vigência reconciliada.")


def parse_ocr(raw, page, rows, start, revisions):
    """Só interpreta tabelas OCR com cabeçalhos conhecidos, preservando posição de grades."""
    dim = r"([0-9]+\s*[x×]\s*[0-9]+\s*[x×]\s*[0-9]+)"
    grade_header = False
    finish_header = False
    last = None
    found = set()
    initial = len(rows)
    for source in raw.splitlines():
        line = cleaned(source)
        normalized = folded(line)
        if all(term in normalized for term in ("grade 1","grade 2","grade 3","grade 4","couro")):
            grade_header, finish_header, last = True, False, None
            continue
        if "acabamento" in normalized and "preco" in normalized:
            finish_header, last = True, None
            continue
        match = re.fullmatch(r"("+CODE+r")\s+(.+?)\s+\.?\s*"+dim+r"\s+(.*)",line)
        if match:
            code, product, dims, rest = match.groups()
            if code in found:
                raise LayoutError(f"Página {page}: OCR repetiu {code}.")
            found.add(code)
            dims = re.sub(r"\s*[x×]\s*", " × ", dims)
            original = product.strip(" .")
            product = revisions.apply(page,code,"produto",original)
            note = "Conferir OCR diretamente com a imagem."
            if product != original:
                note += f" Nome OCR: {original}; normalizado: {product}."
            if grade_header and not finish_header:
                tokens = [t.lstrip(".") if t.startswith(".") and len(t)>1 else t for t in rest.split()]
                if len(tokens)!=5 or not all(t in DASHES or (re.fullmatch(PRICE,t) and "," in t) for t in tokens):
                    raise LayoutError(f"Página {page}: OCR não reconheceu as cinco posições da grade ({code}).")
                for finish,val in zip(GRADES,tokens):
                    add(rows,code=code,product=product,cfg="",dims=dims,finish=finish,raw=val,page=page,
                        start=start,evidence=source,method="OCR",review="Prioritária",note=note)
                last = None
            elif finish_header:
                # Só aceita pontuação isolada APÓS um valor completo com centavos.
                # Não retira dígitos nem separadores colados ao valor.
                m = re.fullmatch(r"(.+?)\s+\.?("+PRICE+r")((?:\s+[.;]+)*)",rest)
                if not m or "," not in m[2] or re.search(r"[0-9]|R\s*\$",m[1]):
                    raise LayoutError(f"Página {page}: acabamento/preço OCR ambíguo para {code}.")
                if m[3]:
                    event(logging.INFO,"ruido_pontuacao_ocr",pagina=page,codigo_produto=code,
                          campo="preco",regra="sufixo_pontuacao_isolada")
                    note += " Pontuação isolada após o valor; evidência preservada."
                original_finish = m[1].strip(" .;")
                finish = revisions.apply(page,code,"acabamento",original_finish)
                if finish != original_finish:
                    note += f" Acabamento OCR: {original_finish}; normalizado: {finish}."
                add(rows,code=code,product=product,cfg="",dims=dims,finish=finish,raw=m[2],
                    page=page,start=start,evidence=source,method="OCR",review="Prioritária",note=note)
                last = code,product,dims
            else:
                raise LayoutError(f"Página {page}: linha OCR sem cabeçalho conhecido.")
        elif re.search(r"(?<!\d)"+PRICE+r"(?![\d.,])", line) and re.search(r",\d{2}\b",line):
            if not last or not finish_header:
                raise LayoutError(f"Página {page}: preço OCR sem linha reconhecida: {line[:100]}")
            # Retira ruído textual do início, mas exige acabamento seguido de valor com centavos.
            m = re.search(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ ]*?)\s+("+PRICE+r")((?:\s+[.;]+)*)$",line)
            if not m or "," not in m[2] or re.search(r"[0-9]|R\s*\$",line[:m.start()]):
                raise LayoutError(f"Página {page}: continuação OCR ambígua: {line[:100]}")
            code, product, dims = last
            note = "Conferir OCR diretamente com a imagem."
            if m[3]:
                event(logging.INFO,"ruido_pontuacao_ocr",pagina=page,codigo_produto=code,
                      campo="preco",regra="sufixo_pontuacao_isolada")
                note += " Pontuação isolada após o valor; evidência preservada."
            add(rows,code=code,product=product,cfg="",dims=dims,finish=m[1].strip(),raw=m[2],page=page,
                start=start,evidence=source,method="OCR",review="Prioritária",note=note)
    expected = set(re.findall(CODE,raw))
    if not grade_header or not finish_header or not found or found!=expected:
        raise LayoutError(f"Página {page}: OCR sem cabeçalhos esperados ou códigos não reconciliados.")
    return {"codigos_detectados":len(found),"registros":len(rows)-initial}
