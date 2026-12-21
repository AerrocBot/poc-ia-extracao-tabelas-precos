"""Manutenção opt-in de logs finalizados: dry-run padrão, gzip e expurgo."""
import gzip
import json
import logging
import os
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile
import time

from .errors import InputError, OutputError
from .observability import event, require_healthy

NAME = re.compile(r"execucao_([0-9a-f]{32})\.jsonl(\.gz)?$")


def completion(path, run_id):
    opener=gzip.open if path.suffix==".gz" else open
    try:
        with opener(path,"rt",encoding="utf-8") as stream:
            last=None
            for line in stream:
                last=json.loads(line)
                if not isinstance(last,dict) or last.get("run_id")!=run_id:
                    return None
        if last and last.get("evento")=="execucao_fim" and last.get("status") in ("sucesso","falha","interrompida"):
            return last["status"]
    except (OSError, ValueError, UnicodeError, EOFError):
        return None
    return None


def maintain(directory, *, compress_days=7, retain_days=30, retain_failure_days=None, apply=False):
    if not 1<=compress_days<retain_days<=3650 or (retain_failure_days is not None and not 1<=retain_failure_days<=3650):
        raise InputError("Retenção inválida: 1 <= compactação < retenção <= 3650; falhas 1..3650 ou omitido.")
    directory=Path(directory)
    lock=directory/".manutencao.lock"
    locked=False
    actions=[]
    now=time.time()
    try:
        if apply:
            try:
                fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            except FileExistsError:
                raise OutputError("Outra manutenção de logs está ativa ou há lock órfão.") from None
            locked=True
            os.close(fd)
        for path in sorted(directory.iterdir()):
            match=NAME.fullmatch(path.name)
            if not match or path.is_symlink() or not path.is_file():
                continue
            info=path.stat()
            age=(now-info.st_mtime)/86400
            if age<min(compress_days,retain_failure_days or compress_days):
                continue
            status=completion(path,match[1])
            if not status:
                continue  # log ativo, incompleto, truncado ou desconhecido
            limit=retain_days if status=="sucesso" else retain_failure_days
            action="excluir" if limit is not None and age>=limit else (
                "compactar" if age>=compress_days and path.suffix!=".gz" else None)
            if not action:
                continue
            record={"arquivo":path.name,"acao":action,"status_execucao":status,"aplicada":False}
            if apply:
                require_healthy()
                # Verificar alteração ou troca desde leitura.
                fresh=path.stat()
                if path.is_symlink() or (fresh.st_dev,fresh.st_ino,fresh.st_size,fresh.st_mtime_ns)!=(info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns):
                    event(logging.WARNING,"log_alterado_manter",arquivo=path.name)
                    continue
                if action=="excluir":
                    path.unlink()
                else:
                    dest=path.with_name(path.name+".gz")
                    if dest.exists() or dest.is_symlink():
                        event(logging.WARNING,"log_compactado_existente",arquivo=path.name)
                        continue
                    temp=None
                    try:
                        with NamedTemporaryFile(dir=directory,prefix=".gzip-",delete=False) as f:
                            temp=Path(f.name)
                            with path.open("rb") as raw,gzip.GzipFile(fileobj=f,mode="wb",mtime=0) as zipped:
                                shutil.copyfileobj(raw,zipped)
                        os.utime(temp,(info.st_atime,info.st_mtime))
                        os.replace(temp,dest)
                        temp=None
                        path.unlink()
                    finally:
                        if temp is not None:
                            temp.unlink(missing_ok=True)
                record["aplicada"]=True
            actions.append(record)
            event(logging.INFO,"manutencao_log",**record)
        return {"simulacao":not apply,"acoes":actions}
    except OSError as exc:
        raise OutputError(f"Falha na manutenção de logs: {exc}") from exc
    finally:
        if locked:
            lock.unlink(missing_ok=True)
