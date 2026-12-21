"""Configuração explícita da LLM. Nenhuma chamada sem opt-in e destino definido."""
from dataclasses import dataclass, field
import os
import re
from urllib.parse import quote, urlsplit

from .errors import InputError
from .settings import integer_setting

MODES = ("local", "local-primeiro", "ia-primeiro")


def resolve_endpoint(template, model):
    """URL HTTPS configurada apenas pelo operador, nunca pelo PDF/modelo.

    O modelo é interpolado como segmento codificado. Sem redirects, query
    string, credenciais embutidas, fragmentos ou placeholder no host.
    """
    try:
        if (len(template) > 1024 or template.count("{model}") != 1
                or re.search(r"[^\x21-\x7e]|[\\]", template)
                or "{" in template.replace("{model}", "")
                or "}" in template.replace("{model}", "")):
            raise ValueError
        raw = urlsplit(template)
        url = template.replace("{model}", quote(model, safe=""))
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname
                or not re.fullmatch(r"[A-Za-z0-9.-]+", parsed.hostname)
                or raw.username is not None or raw.password is not None
                or "?" in template or "#" in template
                or "{model}" not in raw.path
                or (parsed.port is not None and not 1 <= parsed.port <= 65535)):
            raise ValueError
        return url, parsed.hostname
    except (ValueError, TypeError):
        raise InputError("LLM_ENDPOINT inválido: use URL HTTPS confiável com {model} no caminho, sem credenciais, query ou fragmento.") from None


@dataclass(frozen=True)
class AIConfig:
    mode: str = "local"
    model: str = ""
    key: str = field(default="", repr=False)
    timeout_s: int = 90
    max_output_tokens: int = 49152
    endpoint: str = field(default="", repr=False)
    host: str = ""
    auth_header: str = "x-api-key"

    @classmethod
    def from_env(cls, override=None, *, settings=None):
        settings = os.environ if settings is None else settings
        mode = override if override is not None else settings.get("PRECO_MODO", "local")
        if mode not in MODES:
            raise InputError("Modo inválido. Use local, local-primeiro ou ia-primeiro.")
        if mode == "local":
            return cls()
        if settings.get("PRECO_AUTORIZAR_ENVIO") != "1":
            raise InputError("IA exige PRECO_AUTORIZAR_ENVIO=1 após autorizar o envio do PDF ao destino LLM configurado.")
        key = settings.get("LLM_API_KEY", "").strip()
        if not key or any(ord(c) < 33 or ord(c) > 126 for c in key):
            raise InputError("LLM_API_KEY ausente/inválida. Configure a chave localmente; não a envie no chat.")
        model = settings.get("LLM_MODEL", "")
        if "://" in model or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", model):
            raise InputError("LLM_MODEL inválido ou ausente; informe o identificador de um modelo multimodal compatível.")
        endpoint,host = resolve_endpoint(settings.get("LLM_ENDPOINT", ""), model)
        auth_header = (settings.get("LLM_AUTH_HEADER") or "x-api-key").lower()
        if auth_header != "authorization" and not re.fullmatch(r"[a-z][a-z0-9-]{0,55}-key", auth_header):
            raise InputError("LLM_AUTH_HEADER inválido; informe um header de autenticação suportado pela integração.")
        timeout = integer_setting(settings,"LLM_TIMEOUT_S",90,5,120)
        tokens = integer_setting(settings,"LLM_MAX_OUTPUT_TOKENS",49152,1024,49152)
        return cls(mode, model, key, timeout, tokens, endpoint, host, auth_header)

    def public(self):
        return {"modo": self.mode, "provedor": self.host if self.mode != "local" else None,
                "modelo": self.model if self.mode != "local" else None,
                "envio_externo_autorizado": self.mode != "local",
                "timeout_s": self.timeout_s if self.mode != "local" else None,
                "max_output_tokens": self.max_output_tokens if self.mode != "local" else None,
                "contrato_api": "REST PDF inline / JSON" if self.mode != "local" else None}
