#!/usr/bin/env python3
"""Benchmark exploratório; não é garantia de SLA."""
import argparse
import json
from pathlib import Path
import platform
import statistics
from time import perf_counter
from price_extractor.pipeline import extract
from price_extractor.model import validate

ROOT=Path(__file__).resolve().parent


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--saida",type=Path,default=ROOT/"desempenho.json")
    p.add_argument("--repeticoes",type=int,default=3)
    a=p.parse_args()
    if not 1<=a.repeticoes<=10:p.error("repetições deve estar entre 1 e 10.")
    durations=[]
    for _ in range(a.repeticoes):
        start=perf_counter();rows,_,_=extract(ROOT/"Case_IA_Tabela_de_Precos_Exemplo.pdf")
        durations.append(round(perf_counter()-start,3))
    synthetic=[]
    for i in range(5000):
        r=rows[0].copy();r["codigo"]=f"AA{chr(65+i//1000)}-{i%1000:03}";synthetic.append(r)
    start=perf_counter();validate(synthetic);validation=round(perf_counter()-start,5)
    report={"ambiente":platform.system(),"python":platform.python_version(),
            "amostra":{"paginas":5,"registros":len(rows),"repeticoes":a.repeticoes,"tempos_segundos":durations,
                       "mediana_segundos":statistics.median(durations),"inclui":"leitura, OCR, validação; não inclui exportação"},
            "lote_sintetico":{"registros":5000,"tempo_validacao_segundos":validation,
                              "inclui":"apenas validação em memória, sem PDF/OCR ou escrita"},
            "limite_operacional":"50 MiB / 50 páginas; 90 s por subprocesso",
            "qualificacao":"Medição exploratória em Linux; sem extrapolação para SLAs ou PDFs grandes."}
    a.saida.parent.mkdir(parents=True,exist_ok=True)
    a.saida.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":main()
