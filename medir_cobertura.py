#!/usr/bin/env python3
"""Executa unittest e mede cobertura de aplicação.

Preferência: coverage.py (linhas e branches). Quando indisponível, usa
sys.settrace + linhas de bytecode via dis, sem depender da rede. A métrica
alternativa é de linhas executáveis observadas, não equivalente a branch coverage.
"""
import argparse
import dis
import json
from pathlib import Path
import sys
import threading
from types import CodeType
import unittest

ROOT=Path(__file__).resolve().parent
TARGETS=[ROOT/"extrair.py",*sorted((ROOT/"price_extractor").glob("*.py"))]


def executable_lines(code):
    lines=set()
    last_line=None
    for ins in dis.get_instructions(code):
        if ins.starts_line is not None:last_line=ins.starts_line
        if ins.opname not in {"RESUME","CACHE","EXTENDED_ARG","NOP","RETURN_GENERATOR"}:
            pos=getattr(ins,"positions",None)
            n=pos.lineno if pos else last_line
            if n and n>0:lines.add(n)
    for item in code.co_consts:
        if isinstance(item,CodeType):lines.update(executable_lines(item))
    return lines


def run_suite():
    suite=unittest.defaultTestLoader.discover(str(ROOT),pattern="test_*.py",top_level_dir=str(ROOT))
    return unittest.TextTestRunner(verbosity=2).run(suite)


def fallback():
    hits={str(p):set() for p in TARGETS}
    def local_trace(frame,ev,arg):
        if ev=="line":hits[frame.f_code.co_filename].add(frame.f_lineno)
        return local_trace
    def global_trace(frame,ev,arg):
        if ev=="call" and frame.f_code.co_filename in hits:return local_trace
        return None
    previous=sys.gettrace()
    previous_thread=threading.gettrace()
    sys.settrace(global_trace)
    threading.settrace(global_trace)
    try:result=run_suite()
    finally:
        sys.settrace(previous);threading.settrace(previous_thread)
    modules=[]
    for path in TARGETS:
        source=path.read_text(encoding="utf-8")
        required=executable_lines(compile(source,str(path),"exec"))
        observed=required & hits[str(path)]
        modules.append({"arquivo":path.relative_to(ROOT).as_posix(),"linhas_executaveis":len(required),
                        "linhas_executadas":len(observed),"linhas_nao_executadas":sorted(required-observed)})
    return result,modules,"sys.settrace + dis (linhas de bytecode)",None


def coverage_backend(out):
    import coverage
    cov=coverage.Coverage(branch=True,include=[str(p) for p in TARGETS],config_file=False,data_file=str(out/".coverage"))
    cov.start()
    try:result=run_suite()
    finally:cov.stop()
    cov.save()
    raw=out/"coverage_py.json"
    cov.json_report(outfile=str(raw))
    original=json.loads(raw.read_text(encoding="utf-8"))
    modules=[]
    for path,data in sorted(original["files"].items()):
        s=data["summary"]
        modules.append({"arquivo":path,"linhas_executaveis":s["num_statements"],"linhas_executadas":s["covered_lines"],
                        "linhas_nao_executadas":data["missing_lines"],"ramificacoes":s["num_branches"],
                        "ramificacoes_cobertas":s["covered_branches"]})
    total=original["totals"]
    branch={"total":total["num_branches"],"cobertas":total["covered_branches"]}
    cov.html_report(directory=str(out/"html"))
    return result,modules,f"coverage.py {coverage.__version__}",branch


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--saida",type=Path,default=ROOT/"cobertura")
    p.add_argument("--backend",choices=("auto","coverage","trace"),default="auto")
    a=p.parse_args(argv)
    out=a.saida.resolve();out.mkdir(parents=True,exist_ok=True)
    try:import coverage
    except ImportError:coverage=None
    if a.backend=="coverage" and coverage is None:
        p.error("coverage.py ausente; instale requirements-dev.txt ou use --backend trace.")
    use_coverage=a.backend!="trace" and coverage is not None
    result,modules,method,branches=coverage_backend(out) if use_coverage else fallback()
    lines=sum(m["linhas_executaveis"] for m in modules)
    covered=sum(m["linhas_executadas"] for m in modules)
    report={"metodo":method,"escopo":"extrair.py e price_extractor/*.py; testes, fixtures e dependências excluídos",
            "total_testes":result.testsRun,"falhas":len(result.failures),"erros":len(result.errors),
            "ignorados":len(result.skipped),"testes_aprovados":result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),
            "linhas_executaveis":lines,"linhas_executadas":covered,"cobertura_linhas_pct":round(100*covered/lines,2),
            "ramificacoes":branches,"modulos":modules}
    (out/"relatorio_cobertura.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    parts=["RELATÓRIO DE COBERTURA — aplicação v4.1.5",f"Método: {method}",f"Escopo: {report['escopo']}",
           f"Testes: {report['testes_aprovados']}/{result.testsRun}; falhas: {report['falhas']}; erros: {report['erros']}; ignorados: {report['ignorados']}",
           f"Cobertura de linhas: {covered}/{lines} ({report['cobertura_linhas_pct']:.2f}%)",
           f"Ramificações: {branches if branches is not None else 'não medidas neste backend'}","",
           f"{'Módulo':43} {'Executadas':>10} {'Total':>6} {'%':>7}","-"*72]
    for m in modules:
        n=m["linhas_executaveis"];k=m["linhas_executadas"]
        parts.append(f"{m['arquivo']:43} {k:10} {n:6} {(100*k/n if n else 100):6.1f}%")
        if m["linhas_nao_executadas"]:parts.append("  Linhas não executadas: "+", ".join(map(str,m["linhas_nao_executadas"])))
    parts += ["","Cobertura não prova correção e não cobre executáveis externos, OCR visual, Docker Desktop ou Windows."]
    value="\n".join(parts)+"\n"
    (out/"relatorio_cobertura.txt").write_text(value,encoding="utf-8")
    print(value)
    return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(main())
