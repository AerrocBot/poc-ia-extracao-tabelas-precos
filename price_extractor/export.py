"""Exportação transacional de CSV, JSON e XLSX com células de texto literais."""
from pathlib import Path
from datetime import datetime
from decimal import Decimal
from tempfile import mkdtemp
import csv
import hashlib
import logging
import json
import os
import re
import shutil
import unicodedata
import xlsxwriter
from .errors import OutputError
from .observability import current_run, stage as log_stage, event, require_healthy
from .model import FIELDS

FORMULA_PREFIXES = ("=", "+", "-", "@")


def csv_literal(value):
    """Protege células interpretadas por Excel, inclusive prefixos após espaço/controle.

    JSON mantém a evidência integral; o escape fica restrito ao CSV.
    """
    if not isinstance(value,str):
        return value
    # Excel e outros leitores podem ignorar espaços, tabs, CR e caracteres invisíveis.
    i=0
    while i<len(value) and (value[i].isspace() or unicodedata.category(value[i]) in ("Cc","Cf")):
        i+=1
    if value[i:].startswith(FORMULA_PREFIXES) or value.startswith(("\t","\r","\n")):
        return "'" + value
    return value


def write_csv(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=FIELDS,delimiter=";")
        writer.writeheader()
        for row in rows:
            item={key:csv_literal(row.get(key,"")) for key in FIELDS}
            item["preco"]=row["preco"].replace(".",",") if row["preco"] is not None else ""
            writer.writerow(item)


def write_xlsx(path,rows,meta):
    # Desliga detecção automática de fórmulas, links e números em strings do PDF.
    # Usa write_string explicitamente para todos os textos não confiáveis.
    with xlsxwriter.Workbook(str(path),{"strings_to_formulas":False,"strings_to_urls":False,
                                       "strings_to_numbers":False}) as wb:
        wb.set_properties({"title":"Tabela de preços extraída","comments":"PoC; nenhuma linha aprovada automaticamente."})
        header=wb.add_format({"bold":True,"bg_color":"#DCE7EE","font_color":"#233B50","font_size":10,"valign":"vcenter","align":"center","text_wrap":True})
        title=wb.add_format({"bold":True,"font_size":14,"font_color":"#233B50","bottom":1,"bottom_color":"#B5CBD8"})
        text=wb.add_format({"font_size":10,"valign":"vcenter","font_color":"#233B50"})
        center=wb.add_format({"font_size":10,"valign":"vcenter","align":"center","font_color":"#233B50"})
        note=wb.add_format({"font_size":10,"italic":True,"font_color":"#607482"})
        wrapped=wb.add_format({"font_size":10,"valign":"vcenter","text_wrap":True,"font_color":"#233B50"})
        price=wb.add_format({"font_size":10,"num_format":'"R$" #,##0.00',"valign":"vcenter","font_color":"#233B50"})
        datefmt=wb.add_format({"font_size":10,"num_format":"dd/mm/yyyy","valign":"vcenter","font_color":"#233B50"})
        review=wb.add_format({"font_size":10,"bg_color":"#FFF4D6","valign":"vcenter"})
        critical=wb.add_format({"font_size":10,"bold":True,"bg_color":"#FFF1DB","font_color":"#9A4C00"})
        def sheet(name,label,description,headers,widths):
            sh=wb.add_worksheet(name);sh.hide_gridlines(2);sh.freeze_panes(6,0)
            sh.set_column(0,0,2)
            for idx,width in enumerate(widths,1):sh.set_column(idx,idx,width)
            sh.write_string(1,1,label,title)
            for i in range(2,len(headers)+1):sh.write_blank(1,i,None,title)
            sh.write_string(2,1,name,note)
            sh.write_string(4,1,description,note)
            sh.set_row(1,23);sh.set_row(5,25)
            for col,label in enumerate(headers,1):sh.write_string(5,col,label,header)
            sh.set_landscape();sh.fit_to_pages(1,0);sh.repeat_rows(0,5)
            return sh
        def literal(sh,r,c,value,fmt=text):
            if value is None or value=="":sh.write_blank(r,c,None,fmt)
            else:sh.write_string(r,c,str(value),fmt)
        def dt(sh,r,c,value,fmt=datefmt):
            if value:sh.write_datetime(r,c,datetime.fromisoformat(value),fmt)
            else:sh.write_blank(r,c,None,fmt)
        main_headers=["Produto","Variação","Preço (R$)","Código","Início","Fim (inclusive)","Situação",
                      "Prioridade","Conferência","Revisor","Data da conferência","Comentário","Página","Motivo da revisão"]
        sh=sheet("Preços","Tabela de preços extraída",
                 meta.get("descricao_precos", "Preço por unidade, sem IPI. Conferência é manual; esta planilha não publica no ERP."),
                 main_headers,[30,50,15,13,13,15,17,15,22,24,18,35,9,56])
        for r,row in enumerate(rows,6):
            literal(sh,r,1,row["produto"]);literal(sh,r,2,row["variacao"])
            if row["preco"] is not None:sh.write_number(r,3,float(Decimal(row["preco"])),price)
            else:sh.write_blank(r,3,None,price)
            literal(sh,r,4,row["codigo"],center);dt(sh,r,5,row["inicio"]);dt(sh,r,6,row["fim"])
            literal(sh,r,7,row["situacao"])
            literal(sh,r,8,"Prioritária" if row["revisao"]=="Prioritária" else "Normal",critical if row["revisao"]=="Prioritária" else text)
            literal(sh,r,9,row["conferencia"],review);literal(sh,r,10,"",review)
            dt(sh,r,11,"",review);literal(sh,r,12,"",review)
            sh.write_number(r,13,row["pagina"],center);literal(sh,r,14,row["observacao"],wrapped)
            sh.set_row(r,max(15,14*max(1,(len(row["observacao"])+65)//66)))
        sh.autofilter(5,1,len(rows)+5,len(main_headers))
        sh.data_validation(6,9,len(rows)+5,9,{"validate":"list","source":["Pendente","Aprovado","Corrigir","Consultar fornecedor"],"error_type":"stop"})
        sh.data_validation(6,11,len(rows)+5,11,{"validate":"date","criteria":"between","minimum":datetime(2000,1,1),"maximum":datetime(2100,12,31)})
        # Data de conferência precisa de formato de data, destacando a entrada.
        input_date=wb.add_format({"num_format":"dd/mm/yyyy","bg_color":"#FFF4D6","font_size":10})
        for r in range(6,len(rows)+6):sh.write_blank(r,11,None,input_date)
        evidence_headers=["Código","Acabamento","Início","Página","Método","Preço impresso","Evidência","Observação"]
        ev=sheet("Evidências","Rastreabilidade da extração","Chave: código + acabamento + início. Texto de origem; espaços compactados.",
                 evidence_headers,[13,30,13,9,12,25,96,64])
        for r,row in enumerate(rows,6):
            for c,key in ((1,"codigo"),(2,"acabamento"),(5,"metodo"),(6,"preco_original")):literal(ev,r,c,row[key])
            dt(ev,r,3,row["inicio"]);ev.write_number(r,4,row["pagina"],center)
            evidence=" | ".join(part.strip() for part in re.split(r" {2,}",row["evidencia"]) if part.strip())
            literal(ev,r,7,evidence,wrapped);literal(ev,r,8,row["observacao"],wrapped)
            ev.set_row(r,max(15,14*max((len(evidence)+99)//100,(len(row["observacao"])+69)//70)))
        ev.autofilter(5,1,len(rows)+5,len(evidence_headers))
        ctl=sheet("Controle","Controle de processamento","Todas as linhas permanecem pendentes; use os campos de conferência, não a evidência original.",
                  ["Campo","Resultado"],[35,94])
        items=[("Fornecedor",meta["fornecedor"]),("Versão da tabela",meta["versao"]),("Arquivo",meta["arquivo"]),
               ("SHA-256",meta["sha256"]),("Vigência inicial",meta["vigencia"]),("Registros",meta["total_linhas"]),
               ("Variações distintas",meta["variacoes_distintas"]),("Com preço",meta["situacoes"].get("Com preço",0)),
               ("Sob consulta",meta["situacoes"].get("Sob consulta",0)),("Indisponível",meta["situacoes"].get("Indisponível",0)),
               ("Revisão prioritária",meta["revisoes"].get("Prioritária",0)),("Publicação",meta["publicacao"])]
        for r,(label,value) in enumerate(items,6):
            literal(ctl,r,1,label)
            if isinstance(value,int):ctl.write_number(r,2,value,text)
            else:literal(ctl,r,2,value,wrapped)
        for i,value in enumerate(meta["condicoes"],len(items)+7):literal(ctl,i,2,value,wrapped)
        source_start=len(items)+7+len(meta["condicoes"])+1
        literal(ctl,source_start,1,"Condições comerciais da capa",header)
        for i,value in enumerate(meta.get("condicoes_fonte",[]),source_start+1):
            literal(ctl,i,2,value,wrapped)
            ctl.set_row(i,max(15,14*((len(value)+94)//95)))
        ctl.set_row(17,30)


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def write_output(rows,ocr_texts,meta,out):
    """Gera em diretório irmão, com lock exclusivo e promoção do conjunto completo."""
    out=Path(out).absolute()
    lock=out.parent/("."+out.name+".lock")
    temp_stage=None
    locked=False
    try:
        with log_stage("preparacao_saida"):
            out.parent.mkdir(parents=True,exist_ok=True)
            if out.exists() or out.is_symlink():
                raise OutputError(f"Pasta de saída já existe: {out}. Escolha um caminho novo.")
            try:
                fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            except FileExistsError as exc:
                raise OutputError("Destino ocupado por outra execução ou lock órfão; não sobrescrever.") from exc
            locked=True
            os.close(fd)
            temp_stage=Path(mkdtemp(prefix="."+out.name+".tmp-",dir=out.parent))
        with log_stage("exportacao_csv"):
            write_csv(temp_stage/"precos.csv",rows)
        with log_stage("exportacao_json"):
            write_json(temp_stage/"registros.json",rows)
        with log_stage("exportacao_evidencias_ocr"):
            for page,raw in ocr_texts.items():
                (temp_stage/f"ocr_pagina{page}.txt").write_text(raw,encoding="utf-8")
        with log_stage("exportacao_xlsx"):
            write_xlsx(temp_stage/"Tabela_de_Precos_Extraida.xlsx",rows,meta)
        with log_stage("manifesto_integridade"):
            hashes={p.name:{"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size} for p in sorted(temp_stage.iterdir())}
            audit={**meta,"arquivos":hashes,"status":"Concluído para conferência"}
            write_json(temp_stage/"auditoria.json",audit)
        with log_stage("promocao_saida"):
            if out.exists() or out.is_symlink():
                raise OutputError("Destino criado durante a execução; nenhum arquivo anterior será sobrescrito.")
            require_healthy()
            os.rename(temp_stage,out)
            temp_stage=None
            active = current_run()
            if active:
                active.output_committed = True
            event(logging.INFO,"saida_promovida",arquivos=len(hashes)+1)
        return audit
    except OutputError:
        raise
    except (OSError, ValueError, xlsxwriter.exceptions.XlsxWriterException) as exc:
        if temp_stage is None and out.exists():
            raise OutputError(f"Falha ao concluir confirmação da saída: {exc}. Confira auditoria e integridade da pasta existente.") from exc
        raise OutputError(f"Não foi possível concluir a pasta de saída: {exc}. Nenhum lote parcial foi promovido.") from exc
    finally:
        if temp_stage is not None:
            shutil.rmtree(temp_stage,ignore_errors=True)
            event(logging.INFO,"estagio_temporario_descartado")
        if locked:
            try:lock.unlink()
            except OSError:
                event(logging.WARNING,"lock_nao_removido",mensagem="Verifique a existência de lock órfão antes de repetir.")
