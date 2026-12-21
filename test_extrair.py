"""Testes de regressão, erros simulados e integração com o PDF de exemplo."""
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr,redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from extrair import main as cli_main
from price_extractor.settings import ENV_KEYS
from price_extractor import adapter, tools
from price_extractor.errors import DependencyError, InputError, LayoutError, OutputError, ValidationError
from price_extractor.export import csv_literal, write_output
from price_extractor.model import GRADES, money, validate
from price_extractor.pipeline import extract,FIXTURE_SHA,DEFAULT_REVISIONS
from price_extractor.revisions import Revisions
from price_extractor.observability import RunLog
from gabarito import UPHOLSTERY,CARDS

HERE=Path(__file__).parent
PDF=HERE/"Case_IA_Tabela_de_Precos_Exemplo.pdf"
WINDOWS_OCR=HERE/"fixtures"/"ocr_windows_pagina5.txt"


def main(args):
    # Nunca herdar chaves, caminhos ou configuração privada do usuário.
    with patch.dict(os.environ,{k:v for k,v in os.environ.items() if k not in ENV_KEYS},clear=True):
        return cli_main(["--sem-env","--modo","local",*args])


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows,cls.ocr,cls.meta=extract(PDF,"eng")
        cls.index={(r["codigo"],r["acabamento"],r["inicio"]):r for r in cls.rows}

    def row(self,code,finish,start="2027-01-04"):
        return self.index[(code,finish,start)]

    def test_all_105_prices_and_keys(self):
        expected={}
        for code,values in UPHOLSTERY.items():
            for finish,val in zip(GRADES,values): expected[(code,finish,"2027-01-04")]=val
        for code,values in CARDS.items():
            for finish,val in values.items(): expected[(code,finish,"2027-01-04")]=val
        expected[("ALE-65","Freijó","2027-02-01")]=1650
        actual={k:None if r["preco"] is None else Decimal(r["preco"]) for k,r in self.index.items()}
        self.assertEqual(actual,expected)
        self.assertEqual(len(self.rows),105)

    def test_critical_rules(self):
        self.assertEqual(self.row("JAT-02","Grade 2")["revisao"],"Prioritária")
        self.assertEqual(self.row("CAM-01","Couro")["preco_original"],"7.490,00")
        self.assertIn("errata",self.row("CAM-01","Couro")["observacao"])
        self.assertEqual(self.row("ALE-65","Freijó")["fim"],"2027-01-31")
        self.assertEqual(self.row("QUA-45","Travertino")["fim"],"2027-03-31")
        self.assertEqual(self.row("IPE-01","Couro")["situacao"],"Sob consulta")
        self.assertEqual(self.row("JUC-01","Grade 4")["situacao"],"Indisponível")
        self.assertEqual(self.row("IPE-03","Grade 1")["produto"],"Sofá Ipê")
        self.assertEqual(self.row("JUC-01","Couro")["produto"],"Poltrona Juçara")
        self.assertEqual(self.row("CAL-01","Freijó")["produto"],"Mesa de centro Calcário")
        self.assertTrue(all(r["conferencia"]=="Pendente" for r in self.rows))

    def test_future_original_price_fix(self):
        self.assertEqual(self.row("ALE-65","Freijó","2027-02-01")["preco_original"],"1.650,00")
        self.assertEqual(self.row("ALE-65","Freijó","2027-02-01")["preco"],"1650.00")
        self.assertIn("1.390,00",self.row("ALE-65","Freijó")["evidencia"])
        self.assertEqual(self.row("ALE-65","Freijó")["preco_original"],"1.650,00 / 1.390,00")

    def test_routing_and_audit(self):
        self.assertEqual([p["layout"] for p in self.meta["roteamento"]],["capa","estofados","estofados","cartoes","ocr"])
        self.assertEqual(self.meta["por_pagina"],{"2":45,"3":30,"4":23,"5":7})
        self.assertEqual(self.meta["roteamento"][3]["registros_apos_erratas"],23)
        self.assertEqual(self.meta["sha256"],FIXTURE_SHA)
        self.assertEqual(self.meta["revisoes"],{"Pendente":90,"Prioritária":15})
        self.assertEqual(len(self.meta["correcoes_visuais"]),3)
        self.assertTrue(self.meta["condicoes_fonte"])

    def test_windows_ocr_variant_full_pipeline(self):
        # Reproduz o texto reportado no Windows sem depender da versão do OCR.
        original=self.ocr[5]
        variant,n=re.subn(r"(?m)^JUC-01\s+.*?(?=\s+80\s*[x×]\s*85)",
                          "JUC-01 Poltrona Jugara |",original)
        self.assertEqual(n,1)
        with patch("price_extractor.tools.page_ocr",return_value=variant):
            rows,ocr,meta=extract(PDF,"eng")
        self.assertEqual(len(rows),105)
        self.assertTrue(meta["cobertura_amostra_validada"])
        self.assertEqual(ocr[5],variant)
        revision=next(x for x in meta["correcoes_visuais"] if x["codigo"]=="JUC-01")
        self.assertEqual(revision["original"],"Poltrona Jugara |")
        self.assertEqual(revision["original_comparacao"],"Poltrona Jugara")
        self.assertTrue(revision["normalizacao_ocr"])
        self.assertEqual([(r["codigo"],r["preco"],r["produto"]) for r in rows],
                         [(r["codigo"],r["preco"],r["produto"]) for r in self.rows])
        self.assertTrue(all(r["conferencia"]=="Pendente" for r in rows))

    def test_full_captured_windows_ocr_reconciles_all_105(self):
        raw=WINDOWS_OCR.read_text(encoding="utf-8")
        with patch("price_extractor.tools.page_ocr",return_value=raw):
            rows,ocr,meta=extract(PDF,"eng")
        self.assertEqual(len(rows),105)
        self.assertEqual(ocr[5],raw)
        self.assertTrue(meta["cobertura_amostra_validada"])
        self.assertEqual([(r["codigo"],r["acabamento"],r["inicio"],r["preco"]) for r in rows],
                         [(r["codigo"],r["acabamento"],r["inicio"],r["preco"]) for r in self.rows])
        self.assertTrue(all(r["conferencia"]=="Pendente" for r in rows))
        freijo=next(r for r in rows if r["codigo"]=="CAL-01" and r["acabamento"]=="Freijó")
        self.assertEqual(freijo["preco"],"3780.00")
        self.assertEqual(freijo["preco_original"],"3.780,00")
        self.assertIn("3.780,00 .",freijo["evidencia"])

    def test_duplicate_blocked(self):
        with self.assertRaises(ValidationError):validate(self.rows+[self.rows[0].copy()])

    def test_overlap_blocked(self):
        extra=self.rows[0].copy();extra["inicio"]="2027-01-05"
        with self.assertRaises(ValidationError):validate(self.rows+[extra])

    def test_bad_status_price_blocked(self):
        extra=self.rows[0].copy();extra["preco"]=None
        with self.assertRaises(ValidationError):validate([extra])

    def test_invalid_date_blocked(self):
        extra=self.rows[0].copy();extra["inicio"]="2027-02-31"
        with self.assertRaises(ValidationError):validate([extra])

    def test_csv_json_xlsx_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            audit=write_output(self.rows,self.ocr,self.meta,out)
            with (out/"precos.csv").open(encoding="utf-8-sig",newline="") as f:
                records=list(csv.DictReader(f,delimiter=";"))
            self.assertEqual(len(records),105)
            future=next(r for r in records if r["codigo"]=="ALE-65" and r["acabamento"]=="Freijó" and r["inicio"]=="2027-02-01")
            self.assertEqual(future["preco"],"1650,00")
            self.assertEqual(future["preco_original"],"1.650,00")
            data=json.loads((out/"registros.json").read_text(encoding="utf-8"))
            self.assertEqual(data,self.rows)
            self.assertEqual(len(audit["arquivos"]),4)
            for name,info in audit["arquivos"].items():
                self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(),info["sha256"])
            with ZipFile(out/"Tabela_de_Precos_Extraida.xlsx") as z:
                self.assertIsNone(z.testzip())
                ns={"x":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                sh=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
                self.assertEqual(len([row for row in sh.findall(".//x:row",ns) if int(row.attrib["r"])>=7]),105)
                cells=sh.findall(".//x:c",ns)
                price_cells=[c for c in cells if c.attrib.get("r","").startswith("D") and int(c.attrib["r"][1:])>=7 and c.find("x:v",ns) is not None]
                self.assertEqual(len(price_cells),101)
                self.assertIsNotNone(sh.find("x:autoFilter",ns))
                self.assertIsNotNone(sh.find("x:dataValidations",ns))
            with self.assertRaises(OutputError):write_output(self.rows,self.ocr,self.meta,out)

    def test_atomic_failure_leaves_no_partial_lot(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"result"
            with patch("price_extractor.export.write_xlsx",side_effect=OSError("falha simulada de gravação")):
                with self.assertRaises(OutputError):write_output(self.rows,self.ocr,self.meta,out)
            self.assertFalse(out.exists())
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_literal_xlsx_and_csv_injection(self):
        row=self.rows[0].copy()
        row["produto"]="=1+1";row["variacao"]="  @SUM(A1:A2)";row["evidencia"]="https://example.invalid"
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"safe"
            write_output([row],{},self.meta,out)
            with ZipFile(out/"Tabela_de_Precos_Extraida.xlsx") as z:
                for name in ("xl/worksheets/sheet1.xml","xl/worksheets/sheet2.xml"):
                    xml=ET.fromstring(z.read(name))
                    ns={"x":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                    self.assertEqual(xml.findall(".//x:f",ns),[])
                    self.assertEqual(xml.findall(".//x:hyperlink",ns),[])
                self.assertIn("=1+1",z.read("xl/sharedStrings.xml").decode())
            with (out/"precos.csv").open(encoding="utf-8-sig",newline="") as f:
                exported=next(csv.DictReader(f,delimiter=";"))
            self.assertEqual(exported["produto"],"'=1+1")
            self.assertEqual(exported["variacao"],"'  @SUM(A1:A2)")
            self.assertEqual(json.loads((out/"registros.json").read_text()) [0]["produto"],"=1+1")


class UnitTests(unittest.TestCase):
    def test_price_formats_and_bounds(self):
        self.assertEqual(money("2.350"),Decimal("2350.00"))
        self.assertEqual(money("1.389,00"),Decimal("1389.00"))
        self.assertEqual(money(" 1.389,00\u00a0"),Decimal("1389.00"))
        for bad in ("sob consulta","1.38,00","1,389.00","1.389,0","0","-20","9999999999","NaN"):
            with self.subTest(bad=bad),self.assertRaises(ValidationError):money(bad)

    def test_missing_tools(self):
        with patch("price_extractor.tools.shutil.which",return_value=None):
            with self.assertRaises(DependencyError) as err:tools.check_dependencies()
        self.assertIn("pdftotext",str(err.exception));self.assertIn("tesseract",str(err.exception))

    def test_missing_ocr_language(self):
        with patch("price_extractor.tools.shutil.which",return_value="/bin/mock"),patch("price_extractor.tools.run_tool",return_value="List of languages:\neng\n"):
            with self.assertRaises(DependencyError):tools.check_dependencies("por")

    def test_external_timeout(self):
        with patch("price_extractor.tools.subprocess.run",side_effect=subprocess.TimeoutExpired("tesseract",1)):
            with self.assertRaises(LayoutError):tools.run_tool("tesseract",timeout=1)

    def test_external_nonzero(self):
        result=subprocess.CompletedProcess(["pdfinfo"],1,"","bad pdf")
        with patch("price_extractor.tools.subprocess.run",return_value=result):
            with self.assertRaises(LayoutError):tools.run_tool("pdfinfo")

    def test_missing_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(InputError):tools.load_pdf(Path(tmp)/"missing.pdf")

    def test_invalid_pdf_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"false.pdf";f.write_text("not a pdf")
            with self.assertRaises(InputError):tools.load_pdf(f)

    def test_real_pdf_unknown_layout_cli(self):
        # PDF mínimo válido, com uma página e texto sem o cabeçalho do fornecedor.
        stream=b"BT /F1 12 Tf 30 700 Td (Fornecedor diferente) Tj ET"
        objects=[b"<< /Type /Catalog /Pages 2 0 R >>",
                 b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                 b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
                 b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream",
                 b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        pdf=bytearray(b"%PDF-1.4\n")
        positions=[]
        for i,obj in enumerate(objects,1):
            positions.append(len(pdf));pdf.extend(f"{i} 0 obj\n".encode()+obj+b"\nendobj\n")
        start=len(pdf);pdf.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
        for pos in positions:pdf.extend(f"{pos:010d} 00000 n \n".encode())
        pdf.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
        with tempfile.TemporaryDirectory() as tmp,redirect_stderr(io.StringIO()) as stderr:
            source=Path(tmp)/"outro.pdf";source.write_bytes(pdf)
            out=Path(tmp)/"out"
            self.assertEqual(main([str(source),"--saida",str(out)]),4)
            self.assertIn("layout",stderr.getvalue().lower())
            self.assertFalse(out.exists())

    def test_corrupt_pdf_cli(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stderr(io.StringIO()) as stderr:
            source=Path(tmp)/"corrupt.pdf";source.write_bytes(b"%PDF-1.4\ninvalid")
            out=Path(tmp)/"out"
            self.assertEqual(main([str(source),"--saida",str(out)]),4)
            self.assertIn("pdfinfo",stderr.getvalue())
            self.assertFalse(out.exists())

    def test_unknown_layout_page(self):
        with self.assertRaises(LayoutError):adapter.classify("Tabela de fornecedor desconhecido",2)
        self.assertEqual(adapter.classify("",7),"ocr")

    def test_ocr_windows_reported_line_and_log(self):
        raw=("Código Produto Medidas Grade 1 Grade 2 Grade 3 Grade 4 Couro\n"
             "JUC-01 Poltrona Jugara | 80 x 85 x 90 5.290,00 5.640,00 6.180,00 - .7.350,00\n"
             "Código Produto Medidas Acabamento Preço\n"
             "CAL-01 Mesa de centro Calcario 100 x 60 x 35 Freijé 3.780,00")
        revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
        rows=[]
        with tempfile.TemporaryDirectory() as temp:
            with RunLog(temp,mode="local") as run:
                adapter.parse_ocr(raw,5,rows,"2027-01-04",revisions)
            messages=[json.loads(line) for line in run.path.read_text(encoding="utf-8").splitlines()]
        entry=next(m for m in messages if m["evento"]=="normalizacao_comparacao_ocr")
        self.assertEqual(entry["pagina"],5)
        self.assertEqual(entry["codigo_produto"],"JUC-01")
        self.assertEqual(entry["campo"],"produto")
        rows=[r for r in rows if r["codigo"]=="JUC-01"]
        self.assertEqual([r["preco"] for r in rows],["5290.00","5640.00","6180.00",None,"7350.00"])
        self.assertTrue(all(r["produto"]=="Poltrona Juçara" and r["revisao"]=="Prioritária" for r in rows))
        self.assertTrue(all("Poltrona Jugara |" in r["evidencia"] for r in rows))

    def test_complete_windows_ocr_fixture_without_external_tools(self):
        raw=WINDOWS_OCR.read_text(encoding="utf-8")
        rows=[]
        revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
        with tempfile.TemporaryDirectory() as temp:
            with RunLog(temp,mode="local") as run:
                detail=adapter.parse_ocr(raw,5,rows,"2027-01-04",revisions)
            messages=[json.loads(line) for line in run.path.read_text(encoding="utf-8").splitlines()]
        revisions.finish()
        self.assertEqual(detail,{"codigos_detectados":2,"registros":7})
        self.assertEqual([r["preco"] for r in rows],["5290.00","5640.00","6180.00",None,"7350.00","3780.00","4250.00"])
        self.assertEqual([r["acabamento"] for r in rows[-2:]],["Freijó","Travertino"])
        self.assertTrue(all(r["revisao"]=="Prioritária" for r in rows))
        logs=[m for m in messages if m["evento"]=="ruido_pontuacao_ocr"]
        self.assertEqual(len(logs),2)
        self.assertTrue(all(m["codigo_produto"]=="CAL-01" for m in logs))

    def test_ocr_punctuation_never_hides_invalid_or_multiple_prices(self):
        raw=WINDOWS_OCR.read_text(encoding="utf-8")
        for wrong in ("3.780,00 9.000,00", "3.780,00.5", "3.780,00.", "3.780,00 texto",
                      "3.780,00 2", "3.780,000", "3.780"):
            with self.subTest(wrong=wrong):
                revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
                with self.assertRaises(LayoutError):
                    adapter.parse_ocr(raw.replace("3.780,00 .",wrong),5,[],"2027-01-04",revisions)
        revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
        with self.assertRaises(LayoutError):
            adapter.parse_ocr(raw.replace("Travertino 4.250,00 . ;","Travertino 1.000,00 4.250,00"),5,[],"2027-01-04",revisions)

    def test_ocr_missing_grade(self):
        raw="Código Produto Medidas Grade 1 Grade 2 Grade 3 Grade 4 Couro\nJUC-01 Poltrona Juçara 80 x 85 x 90 5.290,00 5.640,00 6.180,00 7.350,00"
        with self.assertRaises(LayoutError):adapter.parse_ocr(raw,9,[],"2027-01-04",Revisions())

    def test_ocr_grade_position_is_not_hardcoded(self):
        raw="Código Produto Medidas Grade 1 Grade 2 Grade 3 Grade 4 Couro\nJUC-01 Poltrona Juçara 80 x 85 x 90 5.290,00 - 6.180,00 7.350,00 8.000,00\nCódigo Produto Medidas Acabamento Preço\nCAL-01 Mesa 100 x 60 x 35 Freijó 3.780,00"
        rows=[];adapter.parse_ocr(raw,9,rows,"2027-01-04",Revisions())
        self.assertIsNone(rows[1]["preco"]);self.assertEqual(rows[3]["preco"],"7350.00")

    def test_ocr_unexpected_price(self):
        raw="Código Produto Medidas Grade 1 Grade 2 Grade 3 Grade 4 Couro\n99,99"
        with self.assertRaises(LayoutError):adapter.parse_ocr(raw,9,[],"2027-01-04",Revisions())

    def test_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"bad.json";f.write_text("{")
            with self.assertRaises(InputError):Revisions.load(f,FIXTURE_SHA)

    def test_revision_wrong_pdf_hash(self):
        with self.assertRaises(InputError):Revisions.load(DEFAULT_REVISIONS,"0"*64)
        self.assertFalse(Revisions.load(DEFAULT_REVISIONS,"0"*64,optional_default=True).entries)

    def test_revision_unexpected_original(self):
        revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
        with self.assertRaises(ValidationError):revisions.apply(5,"JUC-01","produto","Produto totalmente diferente")

    def test_revision_ocr_equivalent_variants_keep_original(self):
        for original in ("Poltrona Jugara |", "| Poltrona Jugara", "| Poltrona  Jugara |",
                         "Poltrona\u00a0Jucara", "Poltrona Juc\u0327ara"):
            with self.subTest(original=original):
                revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
                self.assertEqual(revisions.apply(5,"JUC-01","produto",original),"Poltrona Juçara")
                self.assertEqual(revisions.log[-1]["original"],original)
                self.assertTrue(revisions.log[-1]["normalizacao_ocr"])

    def test_revision_ocr_does_not_hide_semantic_difference(self):
        for original in ("Poltrona Jugara XL |","Poltrona | Jugara","Poltrona Jugara|",
                         "Poltrona Outra |","|","Poltrona Juçara 2"):
            with self.subTest(original=original):
                revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
                with self.assertRaises(ValidationError):
                    revisions.apply(5,"JUC-01","produto",original)
                self.assertFalse(revisions.log)

    def test_revision_normalization_is_scoped_to_manifest(self):
        revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
        self.assertEqual(revisions.apply(6,"JUC-01","produto","Poltrona Jugara |"),"Poltrona Jugara |")
        self.assertEqual(revisions.apply(5,"JUC-01","preco","125 |"),"125 |")
        self.assertFalse(revisions.log)

    def test_revision_unused(self):
        revisions=Revisions.load(DEFAULT_REVISIONS,FIXTURE_SHA)
        with self.assertRaises(ValidationError):revisions.finish()

    def test_revision_rejects_price_override(self):
        data=json.loads(DEFAULT_REVISIONS.read_text(encoding="utf-8"))
        data["revisoes"][0]["campo"]="preco"
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bad.json";p.write_text(json.dumps(data))
            with self.assertRaises(InputError):Revisions.load(p,FIXTURE_SHA)

    def test_csv_invisible_prefix(self):
        for s in ("=2+2","\t=2+2"," \u200b@SUM(A1:A2)","\r-1","+teste","-legítimo"):
            with self.subTest(s=s):self.assertEqual(csv_literal(s),"'"+s)
        self.assertEqual(csv_literal("Sofá A"),"Sofá A")
        self.assertEqual(csv_literal("—"),"—")

    def test_cli_friendly_invalid_file(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stderr(io.StringIO()) as stderr:
            code=main([str(Path(tmp)/"missing.pdf"),"--saida",str(Path(tmp)/"out")])
            self.assertEqual(code,2);self.assertIn("PDF não encontrado",stderr.getvalue());self.assertNotIn("Traceback",stderr.getvalue())

    def test_cli_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stderr(io.StringIO()) as stderr:
            existing=Path(tmp)/"existing";existing.mkdir()
            code=main([str(PDF),"--saida",str(existing)])
            self.assertEqual(code,5);self.assertIn("já existe",stderr.getvalue())

    def test_cli_diagnostic_exit(self):
        with tempfile.TemporaryDirectory() as tmp,patch("extrair.check_dependencies",side_effect=DependencyError("Tesseract ausente")),redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main(["--diagnostico","--logs",str(Path(tmp)/"logs")]),3)
            self.assertIn("Tesseract ausente",stderr.getvalue())


if __name__=="__main__":
    unittest.main(verbosity=2)
