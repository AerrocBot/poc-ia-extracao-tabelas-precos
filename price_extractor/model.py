"""Modelo normalizado e regras de integridade independentes do layout."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import re
import unicodedata
from .errors import ValidationError

PRICE = r"(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]{2})?"
CODE = r"[A-Z]{3}-[0-9]{2,3}"
DATE = r"[0-9]{2}/[0-9]{2}/[0-9]{4}"
GRADES = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]
FIELDS = ["produto","variacao","preco","codigo","configuracao","medidas","acabamento",
          "inicio","fim","situacao","revisao","pagina","metodo","preco_original","evidencia","observacao",
          "conferencia","revisor","data_conferencia","comentario_conferencia"]
DASHES = {"—", "–", "-", "="}


def cleaned(text):
    return unicodedata.normalize("NFC", text).replace("\xa0", " ").replace("\u202f", " ").strip()


def iso(br):
    try:
        return datetime.strptime(br, "%d/%m/%Y").date().isoformat()
    except ValueError as exc:
        raise ValidationError(f"Data inválida: {br}") from exc


def next_day(iso_date):
    return (date.fromisoformat(iso_date) + timedelta(days=1)).isoformat()


def money(raw):
    raw = cleaned(raw)
    if not re.fullmatch(PRICE, raw):
        raise ValidationError(f"Preço inválido ou ambíguo: {raw!r}")
    try:
        value = Decimal(raw.replace(".", "").replace(",", ".")).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValidationError(f"Preço fora do intervalo válido: {raw!r}") from exc
    if not Decimal("0") < value <= Decimal("999999999.99"):
        raise ValidationError(f"Preço não positivo ou fora do limite: {raw!r}")
    return value


def flag(row, note):
    row["revisao"] = "Prioritária"
    if note not in row["observacao"]:
        row["observacao"] = " ".join(filter(None, [row["observacao"], note]))


def add(rows, *, code, product, cfg, dims, finish, raw, page, start, evidence,
        method="Texto", end="", note="", review="Pendente", original=None):
    raw = cleaned(raw)
    if raw.casefold() == "sob consulta":
        price, status = None, "Sob consulta"
    elif raw in DASHES:
        price, status = None, "Indisponível"
    else:
        price, status = str(money(raw)), "Com preço"
    variation = " / ".join(x for x in (cfg, dims, finish) if x)
    row = dict(produto=product, variacao=variation, preco=price, codigo=code, configuracao=cfg,
               medidas=dims, acabamento=finish, inicio=start, fim=end, situacao=status,
               revisao=review, pagina=page, metodo=method, preco_original=original or raw,
               evidencia=evidence, observacao=note, conferencia="Pendente", revisor="",
               data_conferencia="", comentario_conferencia="")
    rows.append(row)
    return row


def validate(rows, *, generic=False):
    if not rows:
        raise ValidationError("Nenhum registro extraído.")
    seen = set()
    groups = defaultdict(list)
    by_key = defaultdict(list)
    for row in rows:
        if generic:
            # Identidade comercial sem código: produto + variação; não inventa SKU.
            identity = (row["codigo"] or row["produto"]).casefold()
            variant = row["variacao"].casefold()
            key = identity, variant, row["inicio"]
            valid_code = not row["codigo"] or bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,63}",row["codigo"]))
            valid_variant = bool(row["variacao"])
        else:
            key = row["codigo"], row["acabamento"], row["inicio"]
            valid_code = bool(re.fullmatch(CODE,row["codigo"]))
            valid_variant = bool(row["acabamento"])
        if not valid_code or not row["produto"] or not valid_variant or not row["evidencia"]:
            raise ValidationError(f"Campos obrigatórios ausentes ou chave inválida: {key}")
        if key in seen:
            raise ValidationError(f"Registro duplicado: {key}")
        seen.add(key)
        try:
            start = date.fromisoformat(row["inicio"]) if (row["inicio"] or not generic) else None
            end = date.fromisoformat(row["fim"]) if row["fim"] else None
            if end and (start is None or end < start):
                raise ValueError("fim anterior ao início")
        except (ValueError, TypeError) as exc:
            raise ValidationError(f"Vigência inválida: {key}") from exc
        if row["situacao"] == "Com preço":
            try:
                price = Decimal(row["preco"])
                if not price.is_finite() or not Decimal("0") < price <= Decimal("999999999.99") or price != price.quantize(Decimal(".01")):
                    raise ValueError("preço inválido")
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValidationError(f"Preço normalizado inválido: {key}") from exc
        elif row["situacao"] in ("Sob consulta", "Indisponível") and row["preco"] is None:
            flag(row, "Não cadastrar preço zero; verificar disponibilidade.")
        else:
            raise ValidationError(f"Situação incompatível com o preço: {key}")
        groups[(key[0], row["inicio"])].append(row)
        by_key[key[:2]].append(row)
    for group in groups.values():
        base = next((r for r in group if r["acabamento"] == "Grade 1"), None)
        if base and base["preco"] is not None:
            for row in group:
                if row["acabamento"] in GRADES[1:] and row["preco"] is not None and Decimal(row["preco"]) < Decimal(base["preco"]):
                    flag(row, "Preço inferior à Grade 1 do mesmo código; confirmar com fornecedor, sem alterar.")
    for key, entries in by_key.items():
        ordered = sorted(entries, key=lambda r: r["inicio"])
        for a, b in zip(ordered, ordered[1:]):
            if not a["fim"] or a["fim"] >= b["inicio"]:
                raise ValidationError(f"Vigências sobrepostas: {key}")
