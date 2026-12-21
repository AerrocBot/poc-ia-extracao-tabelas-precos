# Execução nativa no Windows / VS Code — v4.1.5

## 1. Preparar o ambiente

Abra a nova pasta do projeto no VS Code. Se preferir Python 3.15 (já instalado), use um ambiente virtual novo. Não copie a pasta .venv de outra versão.

```powershell
py -3.15 -m venv .venv315
.\.venv315\Scripts\python.exe -m pip install -r requirements.txt
.\.venv315\Scripts\python.exe --version
```

A ativação do ambiente é opcional: os comandos usam o executável direto.
Se quiser ativá-lo, use `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process` e `.\.venv315\Scripts\Activate.ps1`, respeitando políticas corporativas.

Se Poppler e Tesseract ainda não estiverem acessíveis no terminal, verifique a instalação. Atualize apenas o PATH da sessão:

```powershell
$env:Path += ";" + [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
if (Test-Path "C:\Program Files\Tesseract-OCR\tesseract.exe") {
    $env:Path += ";C:\Program Files\Tesseract-OCR"
}
Get-Command pdfinfo,pdftotext,pdftoppm,tesseract
tesseract --list-langs
```

O idioma eng deve aparecer. Se as ferramentas não estiverem instaladas, use os pacotes WinGet oschwartz10612.Poppler e UB-Mannheim.TesseractOCR, conforme política de TI. Para persistir, use as variáveis de ambiente do usuário e reinicie o VS Code. O PATH acima vale apenas para a sessão.

## 2. Validar offline, sem credenciais

```powershell
.\.venv315\Scripts\python.exe extrair.py --version
.\.venv315\Scripts\python.exe extrair.py --diagnostico --modo local --sem-env
# Primeiro teste a captura integral, sem depender do OCR instalado.
.\.venv315\Scripts\python.exe -m unittest -v test_extrair.UnitTests.test_complete_windows_ocr_fixture_without_external_tools
# Em seguida, rode a suíte integral com o OCR real do computador.
.\.venv315\Scripts\python.exe -m unittest discover -v
.\.venv315\Scripts\python.exe extrair.py Case_IA_Tabela_de_Precos_Exemplo.pdf --modo local --sem-env --saida resultado_local_415
```

O aviso de Python 3.15 ainda não homologado é esperado. A v4.1.4 teve 126 testes aprovados reportados pelo operador no Windows/Python 3.15.3. A v4.1.5 foi validada em Linux e requer nova homologação nativa. Na extração local, espere 105 registros, 15 prioritários e todas as linhas com conferência pendente. Use outra pasta de saída se já existir.

## 3. Configurar LLM sem fixar o provedor

```powershell
Copy-Item .env.example .env
notepad .env
```

Se já tiver um .env, não o sobrescreva. Copie suas configurações privadas da versão anterior com cuidado. Preencha as chaves existentes no arquivo, sem duplicá-las:

```ini
PRECO_MODO=ia-primeiro
PRECO_AUTORIZAR_ENVIO=1
LLM_API_KEY=CHAVE_DO_SERVICO_ESCOLHIDO
LLM_MODEL=IDENTIFICADOR_DO_MODELO
LLM_ENDPOINT=https://api.exemplo.invalid/v1/models/{model}:generateContent
LLM_AUTH_HEADER=x-api-key
LLM_TIMEOUT_S=90
LLM_MAX_OUTPUT_TOKENS=8192
PRECO_IDIOMA_OCR=eng
```

Substitua os placeholders por valores reais. Endpoint e cabeçalho conforme documentação do serviço escolhido. O modelo precisa de entrada PDF e JSON estruturado e a API precisa aceitar o contrato REST descrito em GUIA_IA.md. Outros contratos podem exigir adaptar somente llm.py. A chave e o modelo isoladamente não comprovam interoperabilidade. O valor 8192 é uma sugestão para o PDF pequeno, não um teto financeiro. Autorize somente o envio de documentos fictícios ou autorizados e confira a quota do serviço. O .env privado não integra a entrega.

## 4. Fazer uma chamada real apenas com o PDF sintético

```powershell
.\.venv315\Scripts\python.exe extrair.py --diagnostico --modo ia-primeiro
$destino = "resultado_ia_" + (Get-Date -Format "yyyyMMdd_HHmmss")
.\.venv315\Scripts\python.exe extrair.py fixtures/fornecedor_sintetico.pdf --modo ia-primeiro --saida $destino
if ($LASTEXITCODE -eq 0) {
    $audit = Get-Content "$destino\auditoria.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    $audit | Select-Object metodo_selecionado,total_linhas,tentativas_extracao
    Get-Content "$destino\registros.json" -Raw -Encoding UTF8 | ConvertFrom-Json | Select-Object codigo,produto,variacao,preco
}
```

Resultado esperado: metodo_selecionado=ia, 2 registros, A-1=125.00 e A-2=350.00. O diagnóstico não envia documentos. A execução faz no máximo uma chamada à API, sem repetição automática. Erros podem consumir quota; confira o log antes de repetir. A planilha será gerada na pasta de destino se a validação de evidência for aprovada.

## 5. Escolher o comportamento definitivo

- local: nenhuma chamada externa.
- local-primeiro: usa LLM só se falha elegível de extração local ocorrer.
- ia-primeiro: tenta LLM e, se falhar de modo elegível, tenta o local.

Depois do teste, use PRECO_MODO=local-primeiro para reduzir uso de API. Deixe PRECO_AUTORIZAR_ENVIO=0 e PRECO_MODO=local quando não quiser enviar PDFs externamente. Para garantir fluxo local apesar da configuração privada, utilize --modo local --sem-env.

## 6. Diagnóstico de falhas

```powershell
$log = Get-ChildItem .\logs\execucao_*.jsonl | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Get-Content $log.FullName -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { $_.nivel -eq "ERROR" -or $_.evento -in "fallback_acionado","normalizacao_comparacao_ocr","ruido_pontuacao_ocr","evidencia_ocr_falha_preservada","execucao_fim" } | Format-List
```

Nunca envie a chave de API nem o conteúdo do .env. Código 3: dependências; 4: OCR/layout/validação; 6: API/resposta. Veja CATALOGO_ERROS.md. Nenhum resultado é aprovado ou publicado automaticamente.

Se o OCR retornar texto e a extração local falhar, confira o arquivo `logs/ocr_falha_<run_id>_pagina<N>.txt` indicado no evento evidencia_ocr_falha_preservada. As evidências ficam fora da saída final e não implicam aprovação de preço. O TXT deve ser protegido e ter retenção manual, independente da manutenção JSONL. Não o envie sem verificar dados comerciais. A versão 4.1.5 preserva o texto integral capturado na v4.1.3 e o teste de regressão verifica JUC-01 e CAL-01.

### Diagnóstico de IA

Na v4.1.5, o terminal mostra as duas causas quando ambas as estratégias falham. Consulte no último JSONL os eventos `llm_http_erro`, `ia_campo_invalido`, `fallback_acionado` e `estrategias_esgotadas`. A chamada HTTP bem-sucedida pode ter resposta rejeitada pela validação local. Verifique as categorias e os campos informados sem enviar o .env ou qualquer dado sensível. Não repita a chamada sem investigar a causa.
