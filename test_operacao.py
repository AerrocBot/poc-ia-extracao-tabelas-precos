"""Regressão de observabilidade e cenários operacionais da versão 3."""
import errno
import hashlib
import io
import json
import logging
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr,redirect_stdout
from pathlib import Path
from unittest.mock import patch

from extrair import main
from price_extractor.settings import ENV_KEYS
from price_extractor import tools,export
from price_extractor.errors import InputError,LayoutError,OutputError,ValidationError
from price_extractor.model import validate
from price_extractor.observability import RunLog,stage,JsonLineHandler
from price_extractor.pipeline import extract
from price_extractor.reference import verify_fixture

HERE=Path(__file__).parent
PDF=HERE/"Case_IA_Tabela_de_Precos_Exemplo.pdf"
FIXTURES=HERE/"fixtures"


def invoke(args):
    with redirect_stdout(io.StringIO()) as out,redirect_stderr(io.StringIO()) as err:
        code=main(["--sem-env",*[str(a) for a in args]])
    return code,out.getvalue(),err.getvalue()


def events(directory):
    files=list(Path(directory).glob("execucao_*.jsonl"))
    if len(files)!=1:raise AssertionError(f"Esperado um log, encontrado {len(files)}")
    return files[0],[json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]


class OperationalTests(unittest.TestCase):
    def setUp(self):
        isolated=patch.dict(os.environ,{k:v for k,v in os.environ.items() if k not in ENV_KEYS},clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)

    @classmethod
    def setUpClass(cls):
        cls.rows,cls.ocr,cls.meta=extract(PDF)

    def test_real_success_log_and_run_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"resultado"
            code,stdout,stderr=invoke([PDF,"--saida",out])
            self.assertEqual(code,0,stderr)
            result=json.loads(stdout)
            path,log=events(parent/"logs")
            self.assertEqual(result["run_id"],log[0]["run_id"])
            self.assertEqual(result["log"],path.name)
            self.assertEqual(json.loads((out/"auditoria.json").read_text())["run_id"],result["run_id"])
            self.assertTrue(all(e["run_id"]==result["run_id"] for e in log))
            self.assertEqual(log[0]["evento"],"execucao_inicio")
            self.assertEqual(log[-1]["evento"],"execucao_fim")
            self.assertEqual(log[-1]["status"],"sucesso")
            self.assertTrue(log[-1]["saida_publicada"])
            self.assertTrue(all(e["duracao_ms"]>=0 for e in log if "duracao_ms" in e))
            for name in ("validacao_entrada","validacao_dependencias","leitura_capa","ocr_pagina","exportacao_xlsx","promocao_saida"):
                self.assertTrue(any(e.get("etapa")==name and e["evento"]=="etapa_fim" for e in log),name)
            self.assertTrue(any(e.get("pagina")==5 and e.get("ferramenta")=="tesseract" for e in log))
            self.assertTrue(any(e["nivel"]=="WARNING" and e["evento"]=="conferencia_ocr_obrigatoria" for e in log))
            self.assertTrue(any(e["evento"]=="gabarito_conferido" for e in log))
            self.assertNotIn("5.290,00",path.read_text(encoding="utf-8"))
            self.assertFalse(list((parent/"logs").glob("ocr_falha_*.txt")))

    def test_missing_input_keeps_failure_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"resultado"
            code,stdout,stderr=invoke([parent/"missing.pdf","--saida",out])
            self.assertEqual(code,2)
            self.assertFalse(out.exists())
            path,log=events(parent/"logs")
            self.assertIn(str(path),stderr)
            self.assertTrue(any(e.get("etapa")=="validacao_entrada" and e["evento"]=="etapa_erro" and e["tipo_erro"]=="InputError" for e in log))
            self.assertEqual(log[-1]["codigo_saida"],2)

    def test_separate_log_per_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs=Path(tmp)/"logs"
            for _ in range(2):
                code,_,_=invoke(["--diagnostico","--logs",logs])
                self.assertEqual(code,0)
            paths=list(logs.glob("*.jsonl"))
            self.assertEqual(len(paths),2)
            ids={json.loads(p.read_text().splitlines()[0])["run_id"] for p in paths}
            self.assertEqual(len(ids),2)

    def test_logs_cannot_be_inside_final_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            code,_,stderr=invoke([PDF,"--saida",out,"--logs",out/"logs"])
            self.assertEqual(code,5)
            self.assertIn("fora",stderr)
            self.assertFalse(out.exists())

    def test_log_permission_denied_fails_before_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("price_extractor.observability.JsonLineHandler.__init__",side_effect=PermissionError(errno.EACCES,"acesso negado")),patch("extrair.extract") as extract_mock:
                code,_,stderr=invoke([PDF,"--saida",out])
                self.assertEqual(code,5)
                self.assertIn("criar log",stderr)
                extract_mock.assert_not_called()
                self.assertFalse(out.exists())

    def test_log_write_failure_blocks_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            original=JsonLineHandler.emit
            def fail_on_export(handler,record):
                if record.payload.get("etapa")=="exportacao_xlsx":
                    # Simula falha real de gravação depois da abertura.
                    with patch.object(handler.stream,"write",side_effect=OSError(errno.ENOSPC,"sem espaço para log")):
                        original(handler,record)
                else:
                    original(handler,record)
            with patch("extrair.extract",return_value=(self.rows,self.ocr,self.meta.copy())),patch.object(JsonLineHandler,"emit",fail_on_export):
                code,_,stderr=invoke([PDF,"--saida",out])
            self.assertEqual(code,5)
            self.assertIn("falha de gravação do log",stderr)
            self.assertFalse(out.exists())
            self.assertFalse(list(parent.glob(".result.*")))
            _,log=events(parent/"logs")
            self.assertEqual(log[0]["evento"],"execucao_inicio")
            self.assertFalse(any(e["evento"]=="execucao_fim" for e in log))

    def test_unexpected_exception_logged_at_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp)
            with patch("price_extractor.tools.load_pdf",side_effect=RuntimeError("falha inesperada")):
                code,_,_=invoke([PDF,"--saida",parent/"result"])
            self.assertEqual(code,5)
            _,log=events(parent/"logs")
            self.assertTrue(any(e.get("etapa")=="validacao_entrada" and e.get("tipo_erro")=="RuntimeError" for e in log))
            self.assertEqual(log[-1]["status"],"falha")

    def test_disk_full_during_export_logs_step_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("extrair.extract",return_value=(self.rows,self.ocr,self.meta.copy())),patch("price_extractor.export.write_csv",side_effect=OSError(errno.ENOSPC,"sem espaço")):
                code,_,_=invoke([PDF,"--saida",out])
            self.assertEqual(code,5)
            self.assertFalse(out.exists())
            self.assertFalse(list(parent.glob(".result.*")))
            _,log=events(parent/"logs")
            self.assertTrue(any(e.get("etapa")=="exportacao_csv" and e["evento"]=="etapa_erro" for e in log))
            self.assertTrue(any(e["evento"]=="estagio_temporario_descartado" for e in log))

    def test_permission_failure_during_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("extrair.extract",return_value=(self.rows,self.ocr,self.meta.copy())),patch("price_extractor.export.write_xlsx",side_effect=PermissionError(errno.EACCES,"acesso negado")):
                code,_,_=invoke([PDF,"--saida",out])
            self.assertEqual(code,5)
            self.assertFalse(out.exists())
            _,log=events(parent/"logs")
            self.assertTrue(any(e.get("etapa")=="exportacao_xlsx" and e["tipo_erro"]=="PermissionError" for e in log if e["evento"]=="etapa_erro"))

    def test_interruption_cleans_temp_and_persists_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("extrair.extract",return_value=(self.rows,self.ocr,self.meta.copy())),patch("price_extractor.export.write_xlsx",side_effect=KeyboardInterrupt()):
                code,_,_=invoke([PDF,"--saida",out])
            self.assertEqual(code,130)
            self.assertFalse(out.exists())
            self.assertFalse(list(parent.glob(".result.*")))
            _,log=events(parent/"logs")
            self.assertEqual(log[-1]["status"],"interrompida")
            self.assertTrue(any(e["evento"]=="etapa_erro" and e.get("etapa")=="exportacao_xlsx" for e in log))

    def test_ocr_timeout_log_has_page_and_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            original=tools._run_tool
            def fail_tesseract(*args,timeout=90):
                if args[0]=="tesseract" and "--psm" in args:
                    raise LayoutError("tesseract excedeu 90 s (simulação)")
                return original(*args,timeout=timeout)
            with patch("price_extractor.tools._run_tool",side_effect=fail_tesseract):
                code,_,_=invoke([PDF,"--saida",out])
            self.assertEqual(code,4)
            self.assertFalse(out.exists())
            _,log=events(parent/"logs")
            self.assertTrue(any(e.get("pagina")==5 and e.get("ferramenta")=="tesseract" and e["evento"]=="etapa_erro" for e in log))

    def test_ocr_plausible_incorrect_price_blocked_by_fixture(self):
        original=tools.page_ocr
        def altered(*args,**kwargs):
            raw=original(*args,**kwargs)
            self.assertIn("7.350,00",raw)
            return raw.replace("7.350,00","7.950,00")
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("price_extractor.tools.page_ocr",side_effect=altered):
                code,_,stderr=invoke([PDF,"--saida",out])
            self.assertEqual(code,4,stderr)
            self.assertIn("Gabarito",stderr)
            self.assertFalse(out.exists())
            _,log=events(parent/"logs")
            self.assertTrue(any(e.get("etapa")=="validacao_registros" and e["evento"]=="etapa_erro" for e in log))
            self.assertTrue(any(e["evento"]=="evidencia_ocr_falha_preservada" for e in log))

    def test_ocr_failure_preserves_original_bytes_and_hash(self):
        raw=(FIXTURES/"ocr_windows_pagina5.txt").read_text(encoding="utf-8").replace("3.780,00 .","3.780,00 texto")
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("price_extractor.tools.page_ocr",return_value=raw):
                code,_,stderr=invoke([PDF,"--saida",out,"--modo","local"])
            self.assertEqual(code,4,stderr)
            self.assertFalse(out.exists())
            path,log=events(parent/"logs")
            record=next(e for e in log if e["evento"]=="evidencia_ocr_falha_preservada")
            self.assertEqual(record["pagina"],5)
            self.assertEqual(record["evidencia_arquivo"],f"ocr_falha_{record['run_id']}_pagina5.txt")
            evidence=path.parent/record["evidencia_arquivo"]
            self.assertEqual(evidence.read_bytes(),raw.encode("utf-8"))
            self.assertEqual(record["sha256"],hashlib.sha256(evidence.read_bytes()).hexdigest())
            self.assertNotIn("3.780,00 texto",path.read_text(encoding="utf-8"))
            self.assertEqual(log[-1]["codigo_saida"],4)

    def test_ocr_evidence_write_failure_keeps_original_error(self):
        raw=(FIXTURES/"ocr_windows_pagina5.txt").read_text(encoding="utf-8").replace("3.780,00 .","3.780,00 texto")
        real_open=os.open
        def fail_evidence(path,*args,**kwargs):
            if Path(path).name.startswith("ocr_falha_"):
                raise PermissionError(errno.EACCES,"negado")
            return real_open(path,*args,**kwargs)
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);out=parent/"result"
            with patch("price_extractor.tools.page_ocr",return_value=raw),patch("price_extractor.observability.os.open",side_effect=fail_evidence):
                code,_,stderr=invoke([PDF,"--saida",out,"--modo","local"])
            self.assertEqual(code,4,stderr)
            self.assertFalse(out.exists())
            _,log=events(parent/"logs")
            self.assertTrue(any(e["evento"]=="evidencia_ocr_falha_indisponivel" for e in log))
            self.assertEqual(log[-1]["codigo_saida"],4)

    def test_price_reference_rejects_wrong_key_and_price(self):
        mutated=[r.copy() for r in self.rows]
        mutated[0]["preco"]="999.00"
        with self.assertRaises(ValidationError):verify_fixture(mutated)

    def test_concurrent_same_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            entered=threading.Event();release=threading.Event()
            real=export.write_csv
            def blocking(*args):
                entered.set()
                if not release.wait(10):raise RuntimeError("Timeout no teste de concorrência")
                return real(*args)
            with patch("price_extractor.export.write_csv",side_effect=blocking),ThreadPoolExecutor(max_workers=2) as pool:
                first=pool.submit(export.write_output,self.rows,self.ocr,self.meta,out)
                try:
                    self.assertTrue(entered.wait(10))
                    second=pool.submit(export.write_output,self.rows,self.ocr,self.meta,out)
                    with self.assertRaisesRegex(OutputError,"lock"):second.result(timeout=10)
                    self.assertFalse(out.exists())
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=10)["total_linhas"],105)
            self.assertTrue((out/"auditoria.json").exists())
            self.assertFalse(list(Path(tmp).glob(".result.*")))

    def test_paths_with_spaces_and_accents(self):
        with tempfile.TemporaryDirectory(prefix="Preço teste ") as tmp:
            parent=Path(tmp);source=parent/"Tabela Ação 2027.pdf";source.write_bytes(PDF.read_bytes())
            code,_,stderr=invoke([source,"--saida",parent/"Resultado revisão","--logs",parent/"Logs operação"])
            self.assertEqual(code,0,stderr)
            self.assertTrue((parent/"Resultado revisão"/"Tabela_de_Precos_Extraida.xlsx").is_file())

    def test_password_protected_pdf_real(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            code,_,stderr=invoke([FIXTURES/"protegido.pdf","--saida",out])
            self.assertEqual(code,2,stderr)
            self.assertIn("senha",stderr)
            self.assertFalse(out.exists())

    def test_rotated_pdf_real(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            code,_,stderr=invoke([FIXTURES/"rotacionado.pdf","--saida",out])
            self.assertEqual(code,4,stderr)
            self.assertIn("geometria",stderr)
            self.assertFalse(out.exists())

    def test_actual_pdf_exceeds_page_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            code,_,stderr=invoke([FIXTURES/"51_paginas.pdf","--saida",out])
            self.assertEqual(code,4,stderr)
            self.assertIn("50",stderr)
            self.assertFalse(out.exists())

    def test_oversize_input_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            huge=Path(tmp)/"grande.pdf"
            with huge.open("wb") as f:
                f.write(b"%PDF-1.4\n");f.truncate(tools.MAX_BYTES+1)
            code,_,stderr=invoke([huge,"--saida",Path(tmp)/"result"])
            self.assertEqual(code,2)
            self.assertIn("limite",stderr)

    def test_5000_synthetic_rows_validation(self):
        base=self.rows[0]
        rows=[]
        for i in range(5000):
            row=base.copy()
            row["codigo"]=f"AA{chr(65+i//1000)}-{i%1000:03}"
            rows.append(row)
        validate(rows)
        self.assertEqual(len(rows),5000)

    def test_debug_traceback_persisted_before_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp)
            with redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()),self.assertRaises(InputError):
                main(["--sem-env",str(parent/"missing.pdf"),"--saida",str(parent/"out"),"--debug"])
            _,log=events(parent/"logs")
            self.assertTrue(any(e["evento"]=="traceback" and "InputError" in e["traceback"] for e in log))


if __name__=="__main__":unittest.main(verbosity=2)
