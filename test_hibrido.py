"""Testes offline da API, estratégias, evidência e manutenção; nenhuma rede."""
import base64
import copy
import gzip
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError, URLError

from extrair import main
from price_extractor.config import AIConfig
from price_extractor.settings import ENV_KEYS
from price_extractor.errors import InputError, LayoutError, OutputError, ProviderError
from price_extractor import llm, hybrid, retention
from test_operacao import invoke, events, PDF

SYNTH=Path(__file__).parent/"fixtures"/"fornecedor_sintetico.pdf"
NO_CURRENCY=Path(__file__).parent/"fixtures"/"sem_moeda.pdf"
FAKE_KEY="somente-chave-ficticia-testes"
TEST_URL="https://llm.example.invalid/v1/models/{model}:generateContent"
TEST_MODEL="modelo-teste-visao"
AUTH={"PRECO_MODO":"local-primeiro","PRECO_AUTORIZAR_ENVIO":"1","LLM_API_KEY":FAKE_KEY,
      "LLM_MODEL":TEST_MODEL,"LLM_ENDPOINT":TEST_URL,"LLM_AUTH_HEADER":"x-api-key"}

def record(product,code,finish,price,quote):
    return {"produto":product,"codigo":code,"configuracao":"","medidas":"","acabamento":finish,
            "inicio":"","fim":"","preco_original":price,"situacao":"Com preço","pagina":1,"evidencia":quote}

def payload():
    return {"moeda":"BRL","fornecedor":"Fornecedor Ficticio","versao":"","vigencia":"","condicoes_fonte":[],
            "paginas":[{"pagina":1,"status":"com_itens","registros":2}],
            "registros":[record("Cadeira","A-1","Azul","125,00","SKU A-1 Cadeira Azul R$ 125,00"),
                         record("Mesa","A-2","Madeira","350,00","SKU A-2 Mesa Madeira R$ 350,00")]}

def envelope(data,finish="STOP"):
    return json.dumps({"candidates":[{"finishReason":finish,"content":{"parts":[{"text":json.dumps(data)}]}}],
                       "usageMetadata":{"totalTokenCount":123}},ensure_ascii=False).encode()

def fake_http(data=None,finish="STOP",raw=None):
    opener=MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value=raw if raw is not None else envelope(data,finish)
    return opener

class HybridTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{**{k:v for k,v in os.environ.items() if k not in ENV_KEYS},
                                      "PRECO_MODO":"local","PRECO_AUTORIZAR_ENVIO":"0","LLM_API_KEY":""},clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.out=self.root/"result"
        self.logs=self.root/"logs"

    def run_cli(self,pdf=SYNTH,mode=None):
        args=[pdf,"--saida",self.out,"--logs",self.logs]
        if mode: args.extend(["--modo",mode])
        return invoke(args)

    def test_schema_simplified_and_local_row_limit_preserved(self):
        opener=fake_http(payload())
        config=AIConfig.from_env("ia-primeiro",settings=AUTH)
        with patch("price_extractor.llm.build_opener",return_value=opener):
            llm.request_json(b"pdf",config)
        schema=json.loads(opener.open.call_args.args[0].data)["generationConfig"]["responseJsonSchema"]
        self.assertNotIn("maxItems",schema["properties"]["registros"])
        self.assertEqual(schema["properties"]["registros"]["items"]["properties"]["situacao"]["enum"],
                         ["Com preço","Sob consulta","Indisponível"])
        self.assertEqual(llm.MAX_ROWS,500)
        opener.open.assert_called_once()
        p=payload();p["registros"]=[p["registros"][0]]*(llm.MAX_ROWS+1)
        with self.assertRaisesRegex(ProviderError,"Quantidade"):
            hybrid.validate_response(p,snapshot=SYNTH,total=1,digest="test",lang="eng")

    def test_null_optional_strings_are_absence(self):
        p=payload()
        for k in ("versao","vigencia"):
            p[k]=None
        for row in p["registros"]:
            for k in ("configuracao","medidas","inicio","fim"):
                row[k]=None
        opener=fake_http(p)
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.build_opener",return_value=opener):
            code,_,err=self.run_cli(mode="ia-primeiro")
        self.assertEqual(code,0,err);opener.open.assert_called_once()
        rows=json.loads((self.out/"registros.json").read_text(encoding="utf-8"))
        self.assertEqual([r["preco"] for r in rows],["125.00","350.00"])
        self.assertTrue(all(r["inicio"]==r["fim"]=="" for r in rows))
        self.assertTrue(all(r["conferencia"]=="Pendente" for r in rows))
        _,log=events(self.logs)
        self.assertTrue(any(e["evento"]=="ia_opcional_nulo_normalizado" and e.get("campo")=="inicio" and e.get("registro")==1 for e in log))

    def test_invalid_required_field_has_context_without_value(self):
        p=payload();p["registros"][0]["preco_original"]=None
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,err=self.run_cli(mode="ia-primeiro")
        self.assertEqual(code,4);self.assertFalse(self.out.exists())
        self.assertIn("Registro IA 1, página 1: campo preco_original",err)
        self.assertIn("local [4]",err);self.assertIn("ia [6]",err)
        _,log=events(self.logs)
        field=next(e for e in log if e["evento"]=="ia_campo_invalido")
        self.assertEqual((field["campo"],field["registro"],field["pagina"]),("preco_original",1,1))
        self.assertEqual(field["motivo"],"esperado texto")
        self.assertEqual(log[-1]["saida_publicada"],False)

    def test_field_rejections_without_value(self):
        for value,reason in ((None,"esperado texto"),(42,"esperado texto"),
                             ("  ","obrigatório vazio"),("X"*300,"tamanho excede"),
                             ("A\x00B","caractere de controle")):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ProviderError,reason) as ctx:
                    hybrid.check_string(value,256,True,field="produto",record=2,page=1)
                self.assertIn("produto",str(ctx.exception))
                self.assertIn("Registro IA 2, página 1",str(ctx.exception))
                self.assertNotIn("X"*300,str(ctx.exception))

    def test_missing_optional_key_still_rejected(self):
        p=payload();del p["registros"][0]["inicio"]
        with self.assertRaisesRegex(ProviderError,"ausentes: inicio"):
            hybrid.validate_response(p,snapshot=SYNTH,total=1,digest="test",lang="eng")

    def test_wrong_optional_type_not_coerced(self):
        with self.assertRaisesRegex(ProviderError,"medidas: esperado texto"):
            hybrid.check_string(123,256,field="medidas",record=1,page=1)

    def test_http_error_categories_and_safe_remote_codes(self):
        config=AIConfig.from_env("ia-primeiro",settings=AUTH)
        for status,category in ((400,"requisicao_invalida"),(401,"autenticacao"),(403,"permissao"),
                                (404,"recurso_nao_encontrado"),(429,"limite_quota"),(500,"erro_interno"),
                                (503,"indisponibilidade"),(307,"redirecionamento_recusado"),(418,"erro_http")):
            with self.subTest(status=status):
                opener=MagicMock()
                body={"error":{"status":"INVALID_ARGUMENT","message":"PRIVATE "+FAKE_KEY,
                               "details":[{"reason":FAKE_KEY},{"reason":"API_KEY_INVALID"}]}}
                opener.open.side_effect=HTTPError(config.endpoint,status,"remote",{},io.BytesIO(json.dumps(body).encode()))
                with patch("price_extractor.llm.build_opener",return_value=opener):
                    with self.assertRaises(ProviderError) as ctx:
                        llm.request_json(b"pdf",config)
                self.assertIn(f"HTTP {status} ({category})",str(ctx.exception))
                self.assertIn("API_KEY_INVALID",str(ctx.exception))
                self.assertNotIn(FAKE_KEY,str(ctx.exception));self.assertNotIn("PRIVATE",str(ctx.exception))
                opener.open.assert_called_once()

    def test_remote_error_body_limits_and_malformed(self):
        for raw in (b"not JSON", b'[]', b'{"error":[]}', b"x"*(llm.MAX_HTTP_ERROR_BYTES+1)):
            with self.subTest(size=len(raw)):
                exc=HTTPError("https://example.invalid",400,"bad",{},io.BytesIO(raw))
                try:self.assertEqual(llm.safe_http_details(exc),{})
                finally:exc.close()

    def test_http_503_both_strategies_terminal_and_log(self):
        opener=MagicMock()
        body={"error":{"status":"UNAVAILABLE","message":"PRIVATE "+FAKE_KEY}}
        opener.open.side_effect=HTTPError("https://example.invalid",503,"unavailable",{},io.BytesIO(json.dumps(body).encode()))
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.build_opener",return_value=opener):
            code,_,err=self.run_cli(mode="ia-primeiro")
        self.assertEqual(code,4);self.assertFalse(self.out.exists());opener.open.assert_called_once()
        self.assertIn("ia [6]",err);self.assertIn("HTTP 503",err);self.assertIn("local [4]",err)
        path,log=events(self.logs)
        event=next(e for e in log if e["evento"]=="llm_http_erro")
        self.assertEqual((event["http_status"],event["categoria"],event["status_remoto"]),(503,"indisponibilidade","UNAVAILABLE"))
        self.assertNotIn(FAKE_KEY,path.read_text(encoding="utf-8"))
        self.assertNotIn("PRIVATE",path.read_text(encoding="utf-8"))
        self.assertNotIn(FAKE_KEY,err)
        self.assertEqual(log[-1]["saida_publicada"],False)

    def test_key_alone_never_activates_network(self):
        with patch.dict(os.environ,{"LLM_API_KEY":FAKE_KEY}),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli()
        self.assertEqual(code,4);req.assert_not_called();self.assertFalse(self.out.exists())

    def test_local_override_even_when_environment_ia(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli(mode="local")
        self.assertEqual(code,4);req.assert_not_called()

    def test_explicit_ia_requires_authorization(self):
        with patch.dict(os.environ,{"LLM_API_KEY":FAKE_KEY}),patch("price_extractor.llm.request_json") as req:
            code,_,err=self.run_cli(mode="ia-primeiro")
        self.assertEqual(code,2);self.assertIn("AUTORIZAR",err);req.assert_not_called()

    def test_explicit_ia_requires_key(self):
        with patch.dict(os.environ,{"PRECO_AUTORIZAR_ENVIO":"1"}),patch("price_extractor.llm.request_json") as req:
            code,_,err=self.run_cli(mode="ia-primeiro")
        self.assertEqual(code,2);self.assertIn("LLM_API_KEY",err);req.assert_not_called()

    def test_local_first_success_never_calls_ai(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json") as req:
            code,stdout,err=self.run_cli(PDF)
        self.assertEqual(code,0,err);req.assert_not_called()
        self.assertEqual(json.loads(stdout)["metodo_selecionado"],"local")

    def test_local_first_fallback_real_pdf_simulated_http(self):
        opener=fake_http(payload())
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.build_opener",return_value=opener):
            code,stdout,err=self.run_cli()
        self.assertEqual(code,0,err)
        meta=json.loads(stdout)
        self.assertEqual(meta["metodo_selecionado"],"ia")
        self.assertEqual(meta["total_linhas"],2)
        self.assertEqual(meta["revisoes"],{"Prioritária":2})
        self.assertEqual([a["metodo"] for a in meta["tentativas_extracao"]],["local","ia"])
        self.assertEqual([a["status"] for a in meta["tentativas_extracao"]],["falha","sucesso"])
        rows=json.loads((self.out/"registros.json").read_text())
        self.assertEqual([r["preco"] for r in rows],["125.00","350.00"])
        self.assertEqual(rows[0]["inicio"],"")
        request=opener.open.call_args.args[0]
        self.assertEqual(request.get_header("X-api-key"),FAKE_KEY)
        self.assertEqual(request.full_url,TEST_URL.replace("{model}",TEST_MODEL))
        self.assertNotIn(FAKE_KEY,request.full_url)
        body=json.loads(request.data)
        self.assertEqual(base64.b64decode(body["contents"][0]["parts"][0]["inlineData"]["data"]),SYNTH.read_bytes())
        self.assertEqual(body["generationConfig"]["responseMimeType"],"application/json")
        self.assertNotIn("tools",body)
        path,log=events(self.logs)
        self.assertTrue(any(e["evento"]=="fallback_acionado" for e in log))
        self.assertTrue(any(e["evento"]=="envio_pdf_autorizado" for e in log))
        self.assertNotIn(FAKE_KEY,path.read_text())
        self.assertNotIn(FAKE_KEY,(self.out/"auditoria.json").read_text())

    def test_ai_first_success_does_not_call_local(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=payload()),patch("extrair.extract") as local:
            code,stdout,err=self.run_cli(mode="ia-primeiro")
        self.assertEqual(code,0,err);local.assert_not_called()
        self.assertEqual(json.loads(stdout)["metodo_selecionado"],"ia")

    def test_ai_first_429_falls_back_to_real_local(self):
        opener=MagicMock()
        opener.open.side_effect=HTTPError("https://example.invalid",429,"quota",{},io.BytesIO(b"PRIVATE ERROR "+FAKE_KEY.encode()))
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.build_opener",return_value=opener):
            code,stdout,err=self.run_cli(PDF,mode="ia-primeiro")
        self.assertEqual(code,0,err)
        meta=json.loads(stdout)
        self.assertEqual(meta["metodo_selecionado"],"local")
        self.assertEqual(meta["total_linhas"],105)
        self.assertEqual(meta["tentativas_extracao"][0]["codigo"],6)
        p,_=events(self.logs);self.assertNotIn("PRIVATE ERROR",p.read_text());self.assertNotIn(FAKE_KEY,p.read_text())

    def test_both_fail_no_output(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",side_effect=ProviderError("quota")):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())
        _,log=events(self.logs);self.assertTrue(any(e["evento"]=="estrategias_esgotadas" for e in log))

    def test_invalid_input_never_sends(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli(self.root/"inexistente.pdf",mode="ia-primeiro")
        self.assertEqual(code,2);req.assert_not_called()

    def test_protected_input_never_sends(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli(SYNTH.parent/"protegido.pdf",mode="ia-primeiro")
        self.assertEqual(code,2);req.assert_not_called()

    def test_unexpected_local_failure_does_not_send(self):
        with patch.dict(os.environ,AUTH),patch("extrair.extract",side_effect=OutputError("falha de disco")),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli()
        self.assertEqual(code,5);req.assert_not_called()

    def test_fake_price_and_forged_evidence_block(self):
        p=payload();p["registros"][0]["preco_original"]="999,00";p["registros"][0]["evidencia"]="SKU A-1 Cadeira Azul R$ 999,00"
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertIn(code,(4,6));self.assertFalse(self.out.exists())

    def test_missing_page_count_blocks(self):
        p=payload();p["paginas"]=[]
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_duplicate_rows_block(self):
        p=payload();p["registros"][1]=copy.deepcopy(p["registros"][0])
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertEqual(code,4);self.assertFalse(self.out.exists())

    def test_unconfirmed_currency_blocks(self):
        p=payload();p["moeda"]="INCERTA"
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_missing_brl_in_pdf_blocks(self):
        p=payload()
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli(NO_CURRENCY)
        self.assertIn(code,(4,6));self.assertFalse(self.out.exists())

    def test_invalid_date_blocks(self):
        p=payload();p["registros"][0]["inicio"]="2027-02-31"
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_hallucinated_product_blocks(self):
        p=payload();p["registros"][0]["produto"]="Produto inexistente"
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_wrong_status_blocks(self):
        p=payload();p["registros"][0]["situacao"]="Indisponível"
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_truncated_response_blocks(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.build_opener",return_value=fake_http(payload(),"MAX_TOKENS")):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_malformed_json_blocks(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.build_opener",return_value=fake_http(raw=b"bad")):
            code,_,_=self.run_cli()
        self.assertEqual(code,6);self.assertFalse(self.out.exists())

    def test_duplicate_json_keys_blocks(self):
        with self.assertRaises(ProviderError):
            llm.decode_json('{"a":1,"a":2}')

    def test_http_timeout_is_sanitized(self):
        opener=MagicMock();opener.open.side_effect=URLError("secret "+FAKE_KEY)
        with patch("price_extractor.llm.build_opener",return_value=opener):
            with self.assertRaises(ProviderError) as ctx:
                llm.request_json(b"pdf",AIConfig.from_env("ia-primeiro",settings=AUTH))
        self.assertNotIn(FAKE_KEY,str(ctx.exception))

    def test_pdf_limit_before_api(self):
        with patch.object(llm,"MAX_PDF_BYTES",2),patch("price_extractor.llm.build_opener") as opener:
            with self.assertRaises(ProviderError):llm.request_json(b"pdf",AIConfig.from_env("ia-primeiro",settings=AUTH))
        opener.assert_not_called()

    def test_redirect_refused(self):
        from urllib.request import Request
        with self.assertRaises(HTTPError) as caught:
            llm.NoRedirect().redirect_request(Request("https://example.invalid"),None,307,"",{},"https://other.invalid")
        caught.exception.close()

    def test_diagnostic_default_output_root(self):
        with patch.dict(os.environ,{"PRECO_OUTPUT_ROOT":str(self.root)}):
            code,stdout,err=invoke(["--diagnostico"])
        self.assertEqual(code,0,err)
        self.assertTrue((self.root/"logs"/json.loads(stdout)["log"]).exists())
        self.assertIn("tesseract",json.loads(stdout)["versoes_executaveis"])

    def test_custom_model_endpoint_and_bearer(self):
        opener=fake_http(payload())
        config=AIConfig.from_env("ia-primeiro",settings={**AUTH,"LLM_MODEL":"org/modelo-visao:2026",
                   "LLM_AUTH_HEADER":"Authorization","LLM_ENDPOINT":"https://gateway.example.invalid/models/{model}:generateContent"})
        with patch("price_extractor.llm.build_opener",return_value=opener):
            self.assertEqual(llm.request_json(b"pdf",config),payload())
        request=opener.open.call_args.args[0]
        self.assertEqual(request.full_url,"https://gateway.example.invalid/models/org%2Fmodelo-visao%3A2026:generateContent")
        self.assertEqual(request.get_header("Authorization"),"Bearer "+FAKE_KEY)
        self.assertEqual(config.public()["provedor"],"gateway.example.invalid")
        self.assertNotIn(FAKE_KEY,repr(config))

    def test_custom_endpoint_invalid_blocks_and_logs(self):
        for endpoint in ("http://host.example/{model}", "https://user:secret@host.example/{model}",
                         "https://{model}.host.example/path", "https://host.example/{model}?key=x",
                         "https://host.example/no-model","https://host.example/{model}#x","", 
                         "https://host.example:99999/{model}"):
            with self.subTest(endpoint=endpoint):
                logs=self.root/("logs_"+str(len(list(self.root.glob("logs_*")))))
                with patch.dict(os.environ,{**AUTH,"LLM_ENDPOINT":endpoint}),patch("price_extractor.llm.request_json") as req:
                    code,_,err=invoke(["--diagnostico","--logs",logs])
                self.assertEqual(code,2);self.assertIn("LLM_ENDPOINT",err);req.assert_not_called()
                _,ev=events(logs)
                self.assertTrue(any(e.get("etapa")=="configuracao_estrategia" and e.get("evento")=="etapa_erro" for e in ev))
                self.assertNotIn("user:secret",err)

    def test_missing_model_or_invalid_header_blocks_network(self):
        for override in ({"LLM_MODEL":""},{"LLM_AUTH_HEADER":"Content-Type"}):
            with self.subTest(override=override),self.assertRaises(InputError):
                AIConfig.from_env("ia-primeiro",settings={**AUTH,**override})

    def test_native_python_guard(self):
        with patch("extrair.sys.version_info",(3,9,0)):
            code,_,err=invoke(["--diagnostico","--logs",self.root/"unsupported_logs"])
        self.assertEqual(code,2);self.assertIn("Python",err)
        self.assertFalse((self.root/"unsupported_logs").exists())

    def test_native_python_expected_range_has_no_warning(self):
        for version,status in (((3,10,0),"faixa_prevista"),((3,11,9),"faixa_prevista"),
                               ((3,12,16),"referencia"),((3,13,0),"faixa_prevista")):
            with self.subTest(version=version):
                logs=self.root/("python_"+str(version[1]))
                with patch("extrair.sys.version_info",version),patch("extrair.check_dependencies",return_value={"mock":True}):
                    code,stdout,err=invoke(["--diagnostico","--logs",logs])
                self.assertEqual(code,0,err)
                self.assertNotIn("AVISO:",err)
                self.assertEqual(json.loads(stdout)["compatibilidade_python"]["status"],status)
                _,ev=events(logs)
                entry=next(e for e in ev if e["evento"]=="compatibilidade_python")
                self.assertEqual(entry["nivel"],"INFO")
                self.assertEqual(entry["versao_python"],".".join(map(str,version)))

    def test_native_python_future_versions_warn_and_continue(self):
        for version in ((3,14,0),(3,15,0),(4,0,0)):
            with self.subTest(version=version):
                logs=self.root/("python_"+"_".join(map(str,version)))
                with patch("extrair.sys.version_info",version),patch("extrair.check_dependencies",return_value={"mock":True}):
                    code,stdout,err=invoke(["--diagnostico","--logs",logs])
                self.assertEqual(code,0,err)
                self.assertIn("AVISO:",err);self.assertIn("ainda não homologado",err)
                status=json.loads(stdout)["compatibilidade_python"]
                self.assertEqual(status["versao_python"],".".join(map(str,version)))
                self.assertEqual(status["status"],"nao_homologada")
                _,ev=events(logs)
                entry=next(e for e in ev if e["evento"]=="compatibilidade_python")
                self.assertEqual(entry["nivel"],"WARNING")
                self.assertEqual(ev[-1]["codigo_saida"],0)

    def test_native_python_future_version_extraction_audit(self):
        with patch("extrair.sys.version_info",(3,15,0)):
            code,stdout,err=invoke([PDF,"--modo","local","--saida",self.out,"--logs",self.logs])
        self.assertEqual(code,0,err)
        self.assertIn("AVISO: Python 3.15.0",err)
        result=json.loads(stdout)
        self.assertEqual(result["total_linhas"],105)
        info=json.loads((self.out/"auditoria.json").read_text(encoding="utf-8"))["compatibilidade_python"]
        self.assertEqual(info["versao_python"],"3.15.0")
        self.assertEqual(info["status"],"nao_homologada")
        self.assertEqual(result["compatibilidade_python"],info)

    def test_implicit_missing_code_is_not_invented(self):
        p=payload();p["registros"][0]["codigo"]=""
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json",return_value=p):
            code,_,err=self.run_cli()
        self.assertEqual(code,0,err)
        self.assertEqual(json.loads((self.out/"registros.json").read_text())[0]["codigo"],"")

    def test_known_fixture_rejects_incomplete_keys_even_with_valid_evidence(self):
        # Fixture de evidência simulada: prova que o gabarito é independente e obrigatório.
        p=payload();p["registros"]=[record("Sofa","JAT-01","Grade 1","9.870,00","JAT-01 Sofa Grade 1 R$ 9.870,00")]
        p["registros"][0]["inicio"]="2027-01-04"
        p["paginas"][0]["registros"]=1
        with patch("price_extractor.tools.page_text",return_value="JAT-01 Sofa Grade 1 R$ 9.870,00"):
            from price_extractor.errors import ValidationError
            with self.assertRaises(ValidationError) as ctx:
                hybrid.validate_response(p,snapshot=SYNTH,total=1,digest=hybrid.FIXTURE_SHA,lang="eng")
        self.assertIn("Gabarito",str(ctx.exception))

    def test_maintenance_cli_dry_run(self):
        self.logs.mkdir()
        code,stdout,err=invoke(["--manter-logs","--logs",self.logs])
        self.assertEqual(code,0,err)
        self.assertTrue(json.loads(stdout)["simulacao"])
        _,log=events(self.logs)
        self.assertEqual(log[-1]["status"],"sucesso")

    def test_invalid_model_id_rejected(self):
        with patch.dict(os.environ,{**AUTH,"LLM_MODEL":"https://invalid.example"}),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli()
        self.assertEqual(code,2);req.assert_not_called()

    def test_ai_page_cap_does_not_call_provider(self):
        with patch.dict(os.environ,AUTH),patch.object(llm,"MAX_PAGES_AI",0),patch("price_extractor.llm.request_json") as req:
            code,_,_=self.run_cli()
        self.assertEqual(code,6);req.assert_not_called()

    def test_no_explicit_revisions_with_ai(self):
        with patch.dict(os.environ,AUTH),patch("price_extractor.llm.request_json") as req:
            code,_,_=invoke([SYNTH,"--saida",self.out,"--revisoes","abc.json"])
        self.assertEqual(code,2);req.assert_not_called()

class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
    def log(self,i,age,status=None):
        rid=f"{i:032x}"
        p=self.root/f"execucao_{rid}.jsonl"
        content=[{"evento":"execucao_inicio","run_id":rid}]
        if status:content.append({"evento":"execucao_fim","status":status,"run_id":rid})
        p.write_text("\n".join(json.dumps(x) for x in content)+"\n")
        when=time.time()-age*86400;os.utime(p,(when,when))
        return p
    def test_dry_run_no_mutation(self):
        p=self.log(1,40,"sucesso")
        result=retention.maintain(self.root)
        self.assertTrue(result["simulacao"]);self.assertTrue(p.exists())
        self.assertEqual(result["acoes"][0]["acao"],"excluir")
    def test_apply_compress_keep_incomplete_and_failed(self):
        old=self.log(1,40,"sucesso"); mid=self.log(2,15,"sucesso")
        active=self.log(3,40);fail=self.log(4,40,"falha")
        retention.maintain(self.root,apply=True)
        self.assertFalse(old.exists());self.assertFalse(mid.exists());self.assertTrue(active.exists())
        compressed=self.root/(mid.name+".gz")
        self.assertTrue(compressed.exists())
        self.assertIn("execucao_fim",gzip.open(compressed,"rt").read())
        self.assertTrue((self.root/(fail.name+".gz")).exists())  # falha compactada, não excluída
        self.assertFalse((self.root/".manutencao.lock").exists())
    def test_explicit_failure_retention(self):
        p=self.log(1,50,"falha")
        retention.maintain(self.root,retain_failure_days=45,apply=True)
        self.assertFalse(p.exists())
    def test_lock_prevents_concurrent_maintenance(self):
        (self.root/".manutencao.lock").touch()
        with self.assertRaises(OutputError):retention.maintain(self.root,apply=True)
    def test_invalid_policy(self):
        with self.assertRaises(InputError):retention.maintain(self.root,compress_days=30,retain_days=7)
