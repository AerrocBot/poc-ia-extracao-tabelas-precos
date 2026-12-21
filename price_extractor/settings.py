"""Formato .env compartilhado com docker run --env-file, sem executar código."""
import os
from pathlib import Path
import re

from .errors import InputError

ENV_KEYS = frozenset({
    "PRECO_MODO", "PRECO_AUTORIZAR_ENVIO", "LLM_API_KEY", "LLM_MODEL",
    "LLM_ENDPOINT", "LLM_AUTH_HEADER", "LLM_TIMEOUT_S", "LLM_MAX_OUTPUT_TOKENS", "PRECO_IDIOMA_OCR",
    "PRECO_OUTPUT_ROOT", "PRECO_LOGS_DIR", "PRECO_COMPACTAR_DIAS",
    "PRECO_RETER_DIAS", "PRECO_RETER_FALHAS_DIAS",
})
DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
MAX_ENV_BYTES = 65536


def parse_env_file(path):
    """Leitura UTF-8/BOM/CRLF, valores literais não aspados, sem interpolação.

    Mensagens identificam apenas a linha. Não ecoam o arquivo ou seus valores.
    """
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(MAX_ENV_BYTES + 1)
        if len(data) > MAX_ENV_BYTES:
            raise InputError("Arquivo de configuração .env excede 64 KiB.")
        content = data.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise InputError("Não foi possível ler o arquivo .env em UTF-8.") from None
    result = {}
    for i, raw in enumerate(content.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        key, sep, value = raw.partition("=")
        if (not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key)
                or key not in ENV_KEYS or key in result):
            raise InputError(f"Configuração .env inválida na linha {i}: chave desconhecida, repetida ou formato inválido.")
        if (value != value.strip() or value.startswith(('"', "'"))
                or any(ord(c) < 32 or ord(c) == 127 for c in value)
                or "$" in value or "#" in value):
            raise InputError(f"Configuração .env inválida na linha {i}: use valor literal, sem aspas, expansão ou comentário inline.")
        result[key] = value
    return result


def load_settings(explicit_path=None, *, disabled=False, environ=None):
    """Precedência: variáveis do processo > .env > defaults.

    Não altera os.environ e não envia valores a subprocessos.
    """
    source = os.environ if environ is None else environ
    values = {}
    loaded = False
    if not disabled:
        path = Path(explicit_path) if explicit_path is not None else DEFAULT_ENV_FILE
        if explicit_path is not None or path.exists() or path.is_symlink():
            values = parse_env_file(path)
            loaded = True
    values.update({k: source[k] for k in ENV_KEYS if k in source})
    return values, loaded


def integer_setting(settings, key, default, minimum, maximum):
    raw = settings.get(key)
    if raw is None or raw == "":
        return default
    if not re.fullmatch(r"[0-9]{1,9}", raw):
        raise InputError(f"{key} precisa ser um inteiro entre {minimum} e {maximum}.")
    value = int(raw)
    if not minimum <= value <= maximum:
        raise InputError(f"{key} precisa ser um inteiro entre {minimum} e {maximum}.")
    return value
