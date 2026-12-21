"""Logging JSON Lines por execução, separado da saída transacional.

Não escreve texto OCR, valores do documento nem argumentos de subprocessos como
eventos regulares. Exceções podem mencionar códigos/trechos e caminhos; trate os
logs como dados de operação com acesso restrito.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import hashlib
import os
import logging
from pathlib import Path
import sys
import time
from uuid import uuid4
from .errors import OutputError

_ACTIVE = ContextVar("active_run", default=None)
_CONTEXT = ContextVar("stage_context", default={})


class JsonLineHandler(logging.Handler):
    def __init__(self, path):
        super().__init__()
        self.stream = path.open("x", encoding="utf-8", newline="\n")
        self.failure = None

    def emit(self, record):
        if self.failure is not None:
            return
        try:
            self.stream.write(json.dumps(record.payload, ensure_ascii=False, default=str)+"\n")
            self.stream.flush()
        except (OSError, UnicodeError) as exc:
            # Não silencia a perda de observabilidade; o pipeline verifica
            # a saúde do log antes da promoção da saída.
            self.failure = exc
            print(f"ERRO [5]: falha de gravação do log: {exc}", file=sys.stderr)

    def close(self):
        try:
            self.stream.close()
        finally:
            super().close()


class RunLog:
    def __init__(self, directory, *, mode, source=None):
        self.run_id = uuid4().hex
        self.directory = Path(directory)
        self.path = self.directory / f"execucao_{self.run_id}.jsonl"
        self.output_committed = False
        self.mode = mode
        self.source = Path(source).name if source else None
        self.started = time.perf_counter()
        self.logger = logging.Logger(f"precos.{self.run_id}", logging.DEBUG)
        self.logger.propagate = False
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.handler = JsonLineHandler(self.path)
            self.logger.addHandler(self.handler)
        except OSError as exc:
            raise OutputError(f"Não foi possível criar log em {self.directory}: {exc}") from exc

    def event(self, level, event, **fields):
        payload = {"timestamp":datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                   "nivel":logging.getLevelName(level), "run_id":self.run_id,
                   "evento":event, "modo":self.mode, **_CONTEXT.get(), **fields}
        self.logger.log(level,event,extra={"payload":payload})

    def healthy(self):
        if self.handler.failure is not None:
            raise OutputError("Log persistente indisponível; processamento não pode ser confirmado.")

    def __enter__(self):
        self.token = _ACTIVE.set(self)
        self.event(logging.INFO,"execucao_inicio",arquivo=self.source)
        return self

    def __exit__(self, kind, value, tb):
        _ACTIVE.reset(self.token)
        self.logger.removeHandler(self.handler)
        self.handler.close()

    def finish(self, status, code, **fields):
        self.event(logging.INFO if code==0 else logging.ERROR,"execucao_fim",status=status,
                   codigo_saida=code,duracao_ms=round((time.perf_counter()-self.started)*1000,2),**fields)


def event(level, name, **fields):
    run = _ACTIVE.get()
    if run:
        run.event(level,name,**fields)


def persist_failed_ocr(pages):
    """Dados comerciais vão em arquivo separado, não no evento JSONL.
    Só chamado quando falha a extração local após obter OCR.
    Nunca transforma uma falha original em sucesso ou em erro secundário."""
    run = _ACTIVE.get()
    if not run:
        return
    for page, raw in sorted(pages.items()):
        path = run.directory / f"ocr_falha_{run.run_id}_pagina{page}.txt"
        created = False
        try:
            data = raw.encode("utf-8")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os,"O_BINARY",0), 0o600)
            created = True
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            run.event(logging.WARNING, "evidencia_ocr_falha_preservada", pagina=page,
                      evidencia_arquivo=path.name, bytes=len(data),
                      sha256=hashlib.sha256(data).hexdigest())
        except (OSError, UnicodeError) as exc:
            if created:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            run.event(logging.ERROR, "evidencia_ocr_falha_indisponivel", pagina=page,
                      evidencia_arquivo=path.name, tipo_erro=type(exc).__name__)


def require_healthy():
    run = _ACTIVE.get()
    if run:
        run.healthy()


def current_run():
    return _ACTIVE.get()


@contextmanager
def stage(name, **fields):
    run = _ACTIVE.get()
    if not run:
        yield
        return
    inherited = _CONTEXT.get()
    token = _CONTEXT.set({**inherited, "etapa":name, **fields})
    started = time.perf_counter()
    run.event(logging.INFO,"etapa_inicio")
    try:
        run.healthy()
        yield
        run.event(logging.INFO,"etapa_fim",status="sucesso",
                  duracao_ms=round((time.perf_counter()-started)*1000,2))
        run.healthy()
    except BaseException as exc:
        run.event(logging.ERROR,"etapa_erro",status="falha",
                  duracao_ms=round((time.perf_counter()-started)*1000,2),
                  tipo_erro=type(exc).__name__,codigo_saida=getattr(exc,"code",130 if isinstance(exc,KeyboardInterrupt) else 5),
                  mensagem=str(exc)[:600])
        raise
    finally:
        _CONTEXT.reset(token)
