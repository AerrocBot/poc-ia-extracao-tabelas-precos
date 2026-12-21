"""Configuração privada e controles de não vazamento (sem chamadas reais)."""
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from extrair import main
from price_extractor.config import AIConfig
from price_extractor.errors import InputError
from price_extractor import settings, llm, tools
from test_hibrido import SYNTH, payload, fake_http, TEST_URL, TEST_MODEL

SECRET = "ficticio-teste-sem-credencial"
ROOT = Path(__file__).resolve().parent

def invoke(args):
    with redirect_stdout(io.StringIO()) as out,redirect_stderr(io.StringIO()) as err:
        code=main([str(a) for a in args])
    return code,out.getvalue(),err.getvalue()

class DotenvTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ,{k:v for k,v in os.environ.items() if k not in settings.ENV_KEYS},clear=True)
        self.env.start();self.addCleanup(self.env.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.path=self.root/".env"
        self.logs=self.root/"logs"

    def write(self,content):
        self.path.write_text(content,encoding="utf-8")
        return self.path

    def test_template_is_valid_and_safe(self):
        v=settings.parse_env_file(ROOT/".env.example")
        self.assertEqual(v["LLM_API_KEY"],"")
        self.assertEqual(v["LLM_MODEL"],"")
        self.assertEqual(v["LLM_ENDPOINT"],"")
        self.assertEqual(v["PRECO_MODO"],"local")
        self.assertEqual(v["PRECO_AUTORIZAR_ENVIO"],"0")

    def test_literal_bom_crlf_and_internal_spaces(self):
        self.path.write_bytes(("\ufeff# teste\r\nPRECO_LOGS_DIR=Meus logs\r\nLLM_API_KEY="+SECRET+"\r\n").encode("utf-8"))
        v=settings.parse_env_file(self.path)
        self.assertEqual(v["PRECO_LOGS_DIR"],"Meus logs")
        self.assertEqual(v["LLM_API_KEY"],SECRET)

    def test_auto_load_project_dotenv_without_mutating_environment(self):
        self.write("PRECO_MODO=local\nLLM_API_KEY="+SECRET+"\n")
        with patch.object(settings,"DEFAULT_ENV_FILE",self.path):
            v,loaded=settings.load_settings()
        self.assertTrue(loaded);self.assertEqual(v["LLM_API_KEY"],SECRET)
        self.assertNotIn("LLM_API_KEY",os.environ)

    def test_missing_default_is_optional_explicit_missing_fails(self):
        with patch.object(settings,"DEFAULT_ENV_FILE",self.path):
            self.assertEqual(settings.load_settings(),({},False))
        with self.assertRaises(InputError):
            settings.load_settings(self.path)

    def test_process_env_wins_and_empty_key_does_not_fall_back(self):
        self.write("PRECO_MODO=ia-primeiro\nPRECO_AUTORIZAR_ENVIO=1\nLLM_API_KEY="+SECRET+"\n")
        v,loaded=settings.load_settings(self.path,environ={"PRECO_MODO":"local","LLM_API_KEY":""})
        self.assertTrue(loaded);self.assertEqual(v["PRECO_MODO"],"local");self.assertEqual(v["LLM_API_KEY"],"")
        self.assertEqual(AIConfig.from_env(settings=v).mode,"local")
        with self.assertRaises(InputError):
            AIConfig.from_env("ia-primeiro",settings=v)

    def test_sem_env_ignores_existing_file(self):
        self.write("PRECO_MODO=ia-primeiro\nPRECO_AUTORIZAR_ENVIO=1\nLLM_API_KEY="+SECRET+"\n")
        with patch.object(settings,"DEFAULT_ENV_FILE",self.path):
            v,loaded=settings.load_settings(disabled=True)
        self.assertFalse(loaded);self.assertNotIn("LLM_API_KEY",v)

    def test_invalid_lines_fail_without_leaking_value(self):
        for malformed in (
            "UNSUPPORTED="+SECRET, "LLM_API_KEY="+SECRET+"\nLLM_API_KEY=duplicate",
            "LLM_API_KEY='"+SECRET+"'", "LLM_API_KEY="+SECRET+" #comment",
            "LLM_API_KEY=${"+SECRET+"}", "export LLM_API_KEY="+SECRET,
            "LLM_API_KEY="+SECRET+"\x00", "LLM_API_KEY= "+SECRET,
        ):
            with self.subTest():
                self.write(malformed+"\n")
                with self.assertRaises(InputError) as ctx:
                    settings.parse_env_file(self.path)
                self.assertNotIn(SECRET,str(ctx.exception))

    def test_large_and_non_utf8_file_rejected(self):
        self.path.write_bytes(b"x"*(settings.MAX_ENV_BYTES+1))
        with self.assertRaises(InputError):settings.parse_env_file(self.path)
        self.path.write_bytes(b"LLM_API_KEY=\xff")
        with self.assertRaises(InputError):settings.parse_env_file(self.path)

    def test_key_only_does_not_enable_ai(self):
        self.write("LLM_API_KEY="+SECRET+"\n")
        v,_=settings.load_settings(self.path)
        self.assertEqual(AIConfig.from_env(settings=v).mode,"local")

    def test_authorization_required_despite_key_in_file(self):
        self.write("PRECO_MODO=ia-primeiro\nLLM_API_KEY="+SECRET+"\n")
        c,_,err=invoke(["--env-file",self.path,"--diagnostico","--logs",self.logs])
        self.assertEqual(c,2);self.assertNotIn(SECRET,err)

    def test_diagnostic_reads_dotenv_and_omits_key(self):
        self.write("PRECO_MODO=ia-primeiro\nPRECO_AUTORIZAR_ENVIO=1\nLLM_API_KEY="+SECRET+"\nLLM_MODEL=modelo-teste-visao\nLLM_ENDPOINT="+TEST_URL+"\nPRECO_IDIOMA_OCR=eng\n")
        with patch("price_extractor.llm.request_json") as request:
            c,out,err=invoke(["--env-file",self.path,"--diagnostico","--logs",self.logs])
        self.assertEqual(c,0,err);request.assert_not_called()
        result=json.loads(out)
        self.assertTrue(result["arquivo_env_carregado"]);self.assertEqual(result["estrategia"]["modelo"],"modelo-teste-visao")
        self.assertNotIn(SECRET,out+err)
        self.assertNotIn(SECRET,(self.logs/result["log"]).read_text())

    def test_cli_overrides_file_and_forces_local(self):
        self.write("PRECO_MODO=ia-primeiro\nPRECO_AUTORIZAR_ENVIO=1\nLLM_API_KEY="+SECRET+"\nPRECO_IDIOMA_OCR=xxx\n")
        with patch("price_extractor.llm.request_json") as request:
            c,out,err=invoke(["--env-file",self.path,"--diagnostico","--modo","local","--idioma-ocr","eng","--logs",self.logs])
        self.assertEqual(c,0,err);request.assert_not_called()
        self.assertEqual(json.loads(out)["estrategia"]["modo"],"local")

    def test_cli_env_file_errors_are_sanitized(self):
        self.write("UNKNOWN="+SECRET+"\n")
        c,out,err=invoke(["--env-file",self.path,"--diagnostico","--logs",self.logs])
        self.assertEqual(c,2);self.assertIn("linha 1",err);self.assertNotIn(SECRET,out+err)
        self.assertFalse(self.logs.exists())

    def test_bounds_for_timeout_and_tokens(self):
        base={"PRECO_MODO":"ia-primeiro","PRECO_AUTORIZAR_ENVIO":"1","LLM_API_KEY":SECRET,"LLM_MODEL":TEST_MODEL,"LLM_ENDPOINT":TEST_URL}
        for key,value in (("LLM_TIMEOUT_S","1"),("LLM_TIMEOUT_S","abc"),("LLM_MAX_OUTPUT_TOKENS","999999"),("LLM_MAX_OUTPUT_TOKENS","1")):
            with self.subTest(key=key,value=value),self.assertRaises(InputError):
                AIConfig.from_env(settings={**base,key:value})
        config=AIConfig.from_env(settings={**base,"LLM_TIMEOUT_S":"40","LLM_MAX_OUTPUT_TOKENS":"4096"})
        self.assertEqual((config.timeout_s,config.max_output_tokens),(40,4096))

    def test_timeout_and_token_config_used_in_http_mock(self):
        self.write("PRECO_MODO=ia-primeiro\nPRECO_AUTORIZAR_ENVIO=1\nLLM_API_KEY="+SECRET+"\nLLM_MODEL="+TEST_MODEL+"\nLLM_ENDPOINT="+TEST_URL+"\nLLM_TIMEOUT_S=42\nLLM_MAX_OUTPUT_TOKENS=4096\n")
        opener=fake_http(payload())
        with patch("price_extractor.llm.build_opener",return_value=opener):
            c,out,err=invoke(["--env-file",self.path,SYNTH,"--saida",self.root/"out","--logs",self.logs])
        self.assertEqual(c,0,err)
        args,kwargs=opener.open.call_args
        self.assertEqual(kwargs["timeout"],42)
        self.assertEqual(json.loads(args[0].data)["generationConfig"]["maxOutputTokens"],4096)
        self.assertNotIn(SECRET,out+err)
        self.assertNotIn(SECRET,(self.root/"out"/"auditoria.json").read_text())

    def test_dotenv_paths_and_maintenance_policy(self):
        self.write("PRECO_OUTPUT_ROOT="+str(self.root)+"\nPRECO_LOGS_DIR="+str(self.logs)+"\nPRECO_COMPACTAR_DIAS=3\nPRECO_RETER_DIAS=14\n")
        with patch("extrair.maintain",return_value={"simulacao":True,"acoes":[]}) as maintain:
            c,out,err=invoke(["--env-file",self.path,"--manter-logs"])
        self.assertEqual(c,0,err)
        self.assertEqual(maintain.call_args.kwargs["compress_days"],3)
        self.assertEqual(maintain.call_args.kwargs["retain_days"],14)
        self.assertFalse(maintain.call_args.kwargs["apply"])

    def test_subprocess_does_not_receive_api_credentials(self):
        with patch.dict(os.environ,{"LLM_API_KEY":SECRET,"OTHER_API_KEY":SECRET}),patch.object(tools.subprocess,"run",return_value=subprocess.CompletedProcess(["pdfinfo"],0,"ok","")) as run:
            self.assertEqual(tools.run_tool("pdfinfo"),"ok")
        env=run.call_args.kwargs["env"]
        self.assertNotIn("LLM_API_KEY",env)
        self.assertNotIn("OTHER_API_KEY",env)

if __name__=="__main__":unittest.main()
