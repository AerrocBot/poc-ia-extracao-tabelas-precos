#!/usr/bin/env python3
"""Extrai tabelas de preços Oficina Modelo para CSV, JSON e XLSX."""
import argparse
import json
import logging
import sys
import traceback
from pathlib import Path
from price_extractor import __version__
from price_extractor.errors import ExtractionError, InputError, OutputError
from price_extractor.observability import RunLog, stage
from price_extractor.tools import check_dependencies
from price_extractor.pipeline import extract
from price_extractor.config import AIConfig, MODES
from price_extractor.settings import load_settings, integer_setting
from price_extractor.hybrid import extract_hybrid
from price_extractor.retention import maintain


def main(argv=None):
    versao = tuple(sys.version_info[:3])
    if versao < (3,10):
        print("ERRO [2]: Python 3.10 ou superior requerido; utilize Python 3.12/Docker.",file=sys.stderr)
        return 2
    versao_texto = ".".join(str(v) for v in versao)
    fora_faixa_prevista = versao >= (3,14)
    compatibilidade = {
        "versao_python": versao_texto,
        "status": ("nao_homologada" if fora_faixa_prevista else
                   "referencia" if versao[:2] == (3,12) else "faixa_prevista"),
        "referencia_testada": "Python 3.12.16 (Linux)",
        "versao_minima": "3.10",
    }
    if fora_faixa_prevista:
        print(f"AVISO: Python {versao_texto} ainda não homologado nesta versão do projeto. "
              "A execução continuará; em caso de incompatibilidade, utilize Python 3.12/Docker.",
              file=sys.stderr)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf",type=Path,nargs="?",help="PDF de entrada")
    parser.add_argument("--saida",type=Path,help="Pasta nova, não existente")
    parser.add_argument("--logs",type=Path,help="Diretório independente de logs (padrão: irmão de --saida)")
    env_group=parser.add_mutually_exclusive_group()
    env_group.add_argument("--env-file",type=Path,help="Arquivo .env alternativo; padrão: .env na raiz do projeto")
    env_group.add_argument("--sem-env",action="store_true",help="Não ler .env; usa apenas variáveis do processo e defaults")
    parser.add_argument("--modo",choices=MODES,help="Estratégia; padrão PRECO_MODO ou local (sem rede).")
    parser.add_argument("--idioma-ocr",help="eng (validado), por ou por+eng se instalados")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--revisoes",type=Path,help="JSON de revisões vinculado ao hash do PDF")
    group.add_argument("--sem-revisoes",action="store_true",help="Não aplicar revisão visual da amostra")
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument("--diagnostico",action="store_true",help="Verificar dependências e idiomas OCR")
    actions.add_argument("--manter-logs",action="store_true",help="Simular manutenção de logs finalizados")
    parser.add_argument("--compactar-dias",type=int)
    parser.add_argument("--reter-dias",type=int)
    parser.add_argument("--reter-falhas-dias",type=int,help="Sem definir, nunca excluir logs de falha")
    parser.add_argument("--aplicar-manutencao",action="store_true",help="Executar compactação/expurgo (padrão simulação)")
    parser.add_argument("--debug",action="store_true",help="Mostrar traceback para desenvolvimento")
    parser.add_argument("--version",action="version",version=__version__)
    args=parser.parse_args(argv)
    try:
        settings, dotenv_loaded = load_settings(args.env_file,disabled=args.sem_env)
    except InputError as exc:
        # Antes de escolher destino de logs; não ecoar dados do arquivo.
        print(f"ERRO [2]: {exc}",file=sys.stderr)
        return 2
    output=(args.saida or Path(settings.get("PRECO_OUTPUT_ROOT") or ".")/"saida").absolute()
    logs=args.logs or (Path(settings["PRECO_LOGS_DIR"]) if settings.get("PRECO_LOGS_DIR") else output.parent/"logs")
    idioma=args.idioma_ocr if args.idioma_ocr is not None else settings.get("PRECO_IDIOMA_OCR","eng")
    try:
        if logs.resolve().is_relative_to(output.resolve()):
            raise OutputError("Diretório de logs deve ficar fora da pasta de saída.")
        run=RunLog(logs,mode="manutencao" if args.manter_logs else "diagnostico" if args.diagnostico else "extracao",source=args.pdf)
    except (ExtractionError,OSError,RuntimeError) as exc:
        print(f"ERRO [5]: {exc}",file=sys.stderr)
        if args.debug:raise
        return 5
    committed=False
    with run:
        try:
            run.healthy()
            run.event(logging.INFO,"configuracao_ambiente",arquivo_env_carregado=dotenv_loaded)
            run.event(logging.WARNING if fora_faixa_prevista else logging.INFO,
                      "compatibilidade_python", **compatibilidade)
            if args.aplicar_manutencao and not args.manter_logs:
                raise InputError("--aplicar-manutencao exige --manter-logs.")
            if args.manter_logs:
                with stage("manutencao_logs"):
                    compactar=args.compactar_dias if args.compactar_dias is not None else integer_setting(settings,"PRECO_COMPACTAR_DIAS",7,1,3650)
                    reter=args.reter_dias if args.reter_dias is not None else integer_setting(settings,"PRECO_RETER_DIAS",30,1,3650)
                    falhas=args.reter_falhas_dias if args.reter_falhas_dias is not None else integer_setting(settings,"PRECO_RETER_FALHAS_DIAS",None,1,3650)
                    result=maintain(logs,compress_days=compactar,retain_days=reter,
                                    retain_failure_days=falhas,apply=args.aplicar_manutencao)
                result.update(run_id=run.run_id,log=run.path.name,compatibilidade_python=compatibilidade)
                run.finish("sucesso",0,saida_publicada=False)
                run.healthy()
                print(json.dumps(result,ensure_ascii=False,indent=2))
                return 0
            with stage("configuracao_estrategia"):
                config=AIConfig.from_env(args.modo,settings=settings)
                run.event(logging.INFO,"estrategia_configurada",**config.public())
            if args.diagnostico:
                with stage("diagnostico_dependencias"):
                    result=check_dependencies(idioma)
                result.update(run_id=run.run_id,log=run.path.name,estrategia=config.public(),arquivo_env_carregado=dotenv_loaded,compatibilidade_python=compatibilidade)
            else:
                with stage("validacao_parametros"):
                    if args.pdf is None:
                        raise InputError("Informe o PDF ou use --diagnostico.")
                    if output.exists() or output.is_symlink():
                        raise OutputError(f"Pasta de saída já existe: {output}. Escolha um caminho novo.")
                if config.mode == "local":
                    rows,ocr,meta=extract(args.pdf,idioma,args.revisoes,no_default_revisions=args.sem_revisoes)
                    meta.update(estrategia=config.public(),metodo_selecionado="local",
                                tentativas_extracao=[{"metodo":"local","status":"sucesso"}])
                else:
                    rows,ocr,meta=extract_hybrid(args.pdf,idioma,args.revisoes,args.sem_revisoes,config,extract)
                meta.update(run_id=run.run_id,log=run.path.name,arquivo_env_carregado=dotenv_loaded,compatibilidade_python=compatibilidade)
                # Import tardio evita erro opaco se a dependência estiver ausente.
                with stage("preparacao_exportacao"):
                    from price_extractor.export import write_output
                result=write_output(rows,ocr,meta,output)
                committed=True
            run.finish("sucesso",0,saida_publicada=committed)
            run.healthy()
            print(json.dumps(result,ensure_ascii=False,indent=2))
            print(f"Log da execução {run.run_id}: {run.path}",file=sys.stderr)
            return 0
        except KeyboardInterrupt:
            run.finish("interrompida",130,saida_publicada=committed or run.output_committed,mensagem="Interrupção solicitada.")
            print(f"ERRO [130]: Execução interrompida. Log: {run.path}",file=sys.stderr)
            if args.debug:raise
            return 130
        except Exception as exc:
            # Erros inesperados também produzem um encerramento registrado.
            code=exc.code if isinstance(exc,ExtractionError) else 5
            if args.debug:
                run.event(logging.DEBUG,"traceback",traceback=traceback.format_exc())
            run.finish("falha",code,saida_publicada=committed or run.output_committed,tipo_erro=type(exc).__name__,mensagem=str(exc)[:600])
            suffix=" A saída pode estar completa; confira auditoria." if committed or run.output_committed else ""
            print(f"ERRO [{code}]: {exc}.{suffix} Log: {run.path}",file=sys.stderr)
            if args.debug:raise
            return code


if __name__=="__main__":
    raise SystemExit(main())
