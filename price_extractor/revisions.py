"""Correções técnicas declarativas, vinculadas ao hash do PDF e valor de origem."""
import json
import logging
import re
from pathlib import Path
from .errors import InputError, ValidationError
from .model import CODE, cleaned
from .observability import event


def comparison_text(text):
    """Somente comparação textual de revisões autorizadas: NFC, espaços e
    separador vertical isolado nas bordas. Não corrige letras nem preços."""
    normalized = " ".join(cleaned(text).split())
    return re.sub(r"^(?:\|\s+)+|(?:\s+\|)+$", "", normalized).strip()


class Revisions:
    def __init__(self, entries=()):
        self.entries = {(item["pagina"], item["codigo"], item["campo"]): item for item in entries}
        if len(self.entries) != len(entries):
            raise InputError("Correções visuais duplicadas (página/código/campo).")
        self.used = set()
        self.log = []

    @classmethod
    def load(cls, path, digest, *, optional_default=False):
        if path is None:
            return cls()
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise InputError(f"Arquivo de revisões não pode ser lido: {path}. {exc}") from exc
        if not isinstance(data, dict) or set(data) != {"schema_version", "pdf_sha256", "revisoes"} or data["schema_version"] != 1:
            raise InputError("JSON de revisões fora do esquema v1 (schema_version, pdf_sha256, revisoes).")
        if not isinstance(data["pdf_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", data["pdf_sha256"]):
            raise InputError("Hash SHA-256 inválido no JSON de revisões.")
        if data["pdf_sha256"] != digest:
            if optional_default:
                return cls()
            raise InputError("O JSON de revisões pertence a outro PDF. Não será aplicado.")
        entries = data["revisoes"]
        required = {"pagina","codigo","campo","originais_aceitos","valor","fonte","responsavel_tecnico"}
        if not isinstance(entries, list):
            raise InputError("O campo revisoes deve ser uma lista.")
        for item in entries:
            if not isinstance(item, dict) or set(item) != required:
                raise InputError("Cada revisão precisa dos campos definidos no esquema.")
            if type(item["pagina"]) is not int or item["pagina"] < 1 or not isinstance(item["codigo"], str) or not re.fullmatch(CODE, item["codigo"]):
                raise InputError("Página ou código inválido no JSON de revisões.")
            if item["campo"] not in ("produto","acabamento"):
                raise InputError("Só se permite normalizar produto ou acabamento; preços não podem ser substituídos por revisão visual.")
            for field in ("valor","fonte","responsavel_tecnico"):
                if not isinstance(item[field], str) or not item[field].strip():
                    raise InputError(f"Revisão sem {field}.")
            originals = item["originais_aceitos"]
            if not isinstance(originals,list) or not originals or not all(isinstance(x,str) and x.strip() for x in originals):
                raise InputError("originais_aceitos deve conter textos não vazios.")
        return cls(entries)

    def apply(self, page, code, field, original):
        key = page, code, field
        entry = self.entries.get(key)
        if not entry:
            return original
        comparison = comparison_text(original)
        value = cleaned(entry["valor"])
        allowed = {comparison_text(value), *(comparison_text(x) for x in entry["originais_aceitos"])}
        if not comparison or comparison not in allowed:
            raise ValidationError(f"Página {page}, {code}/{field}: OCR diferente do previsto na revisão visual ({original!r}). Revise a imagem.")
        self.used.add(key)
        normalized = comparison != original
        if normalized:
            event(logging.INFO, "normalizacao_comparacao_ocr", pagina=page, codigo_produto=code,
                  campo=field, regra="nfc_espacos_barra_isolada_borda")
        self.log.append({"pagina":page,"codigo":code,"campo":field,"original":original,"valor":value,
                         "original_comparacao":comparison,"normalizacao_ocr":normalized,
                         "aplicada":original!=value,"fonte":entry["fonte"],
                         "responsavel_tecnico":entry["responsavel_tecnico"],
                         "aprovacao_comercial":"Pendente"})
        return value

    def finish(self):
        unused = set(self.entries) - self.used
        if unused:
            raise ValidationError(f"Revisões não utilizadas: {sorted(unused)}. Confira o OCR e a configuração.")
