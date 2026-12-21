# Case Novo Ambiente — extração de tabelas de preços
**Versão 4.1.5 | PoC híbrida opt-in em Python**

## 1. Objetivo e escopo

Ler o PDF de exemplo, estruturar uma linha por produto + variação + vigência e
gerar CSV, JSON e XLSX com rastreabilidade para conferência. O layout Oficina
Modelo Móveis é o único adaptador homologado. A solução identifica o tipo de
cada página por conteúdo, não pelo número fixo de páginas, mas ainda exige as
seções e os padrões desse fornecedor. Um layout desconhecido bloqueia a
exportação local. A versão 4.1.5 mantém adaptador LLM opcional, com autorização
explícita, fallback e validação de evidência local. Por padrão o programa é
offline e não há integração com ERP. Consulte `GUIA_IA.md`.

## 2. Execução recomendada no Windows: Docker Desktop

No PowerShell, após extrair o ZIP **em uma pasta nova**, entre na pasta que contém
o Dockerfile. Não use a imagem/container da versão anterior.

```powershell
cd C:\Projetos\prototipo_v4_1_4
docker build -t tabela-precos:v4.1.5 .
docker run --rm tabela-precos:v4.1.5 --diagnostico
docker run --rm --mount "type=bind,source=$($PWD.Path),target=/dados" tabela-precos:v4.1.5
docker run --rm --entrypoint python tabela-precos:v4.1.5 -m unittest discover -v
```

Para validar ambiente, usuário não root, toda a suíte, cobertura, extração e falha esperada de uma vez:

```powershell
powershell -ExecutionPolicy Bypass -File .\validar_docker.ps1
```

Use `-SemCoveragePy` se não puder instalar a dependência de desenvolvimento. A validação no Windows permanece pendente; o script não foi executado neste ambiente.

O primeiro processamento cria `C:\Projetos\prototipo_v4_1_4\resultado` com todos
os arquivos. O destino **não pode existir**. Para uma segunda execução, use:

```powershell
docker run --rm --mount "type=bind,source=$($PWD.Path),target=/dados" tabela-precos:v4.1.5 /app/Case_IA_Tabela_de_Precos_Exemplo.pdf --saida /dados/resultado2
```

Para fornecer outro PDF, copie-o à pasta do projeto e indique
`/dados/nome.pdf` em vez de `/app/Case_IA_Tabela_de_Precos_Exemplo.pdf`.
A aplicação somente aceita formatos suportados.

O container roda como usuário não root (UID/GID 10001). O diretório
compartilhado precisa permitir gravação por esse usuário. No Linux, normalmente
é necessário executar com `--user "$(id -u):$(id -g)"` (usuário comum) e montar o
**diretório pai**, não o próprio destino. Se aparecer erro de permissão, não
desative o controle: confira as permissões do diretório compartilhado.

O relatório do case atualizado acompanha esta entrega; métricas exploratórias de desempenho anteriores estão em `historico/`.

A versão 3 foi construída e teve 54 testes aprovados no Docker pelo analista
no Windows. O script anterior falhava por aspas e o diagnóstico por diretório
sem permissão. Ambos foram corrigidos na v4, ainda não homologada em Docker
Desktop: não há daemon nem PowerShell neste ambiente. Os testes locais foram
feitos em Linux. A imagem base está pinada por digest de índice oficial e os
pacotes diretos por versão Debian; dependências transitivas são inventariadas,
mas não totalmente congeladas. O build falha se um pin não estiver disponível:
verifique atualizações autorizadas em vez de remover os controles em silêncio.

> Windows PowerShell 5 pode exibir acentos incorretamente em arquivos UTF-8.
> Use `Get-Content README.md -Encoding UTF8`. O CSV é gerado em UTF-8 com BOM.

## 3. Alternativa: execução direta

Requer Python **3.10 ou superior**, Poppler (pdfinfo, pdftotext, pdftoppm),
Tesseract e XlsxWriter. A v4.1.5 mantém a política sem limite superior no CLI e no
pyproject.toml (introduzida na v4.1.1). Python 3.10–3.13 constitui a faixa prevista, sendo 3.12.16
(Linux) a referência de execução e de Docker. Versões 3.14 e superiores
continuam a operação com aviso em stderr: não há garantia de compatibilidade
de dependências. Python anterior a 3.10 é rejeitado (código 2).
O diagnóstico, a auditoria e os logs JSONL recebem a versão e o status de
compatibilidade. A configuração de ambiente permanece inalterada.

Python 3.15 é aceito pela política. Na v4.1.2, houve execução real do diagnóstico
no Windows com Python 3.15.3, Poppler 26.09.0 e Tesseract 5.4.0: as dependências
foram detectadas, mas a suíte parou por divergência textual no OCR da página 5.
Na v4.1.3, o primeiro desvio foi corrigido, mas o Windows reportou outro erro
na linha CAL-01. A v4.1.4 passou a usar a captura integral do OCR real do Windows como
fixture de regressão e aceita apenas pontuação isolada após um preço completo.
Na v4.1.4, o operador reportou 126 testes aprovados em Python 3.15.3 no Windows. A v4.1.5 ainda requer reexecução nesse ambiente.
A guarda e o fluxo de extração também foram testados simulando sys.version_info. A matriz de CI prepara testes
reais em 3.10, 3.11, 3.13, 3.14 e 3.15; a tarefa principal permanece em 3.12.
A matriz depende da disponibilidade dos interpretadores e dependências.

Para confirmar seu ambiente Windows (inclusive o executável selecionado):

```powershell
python --version
python -m pip install -r requirements.txt
python extrair.py --diagnostico --modo local --sem-env
python -m unittest discover -v
```

Se o Python mais recente apresentar incompatibilidade de instalação ou
execução, use Python 3.12 ou Docker. Não é necessário substituir uma versão
já instalada. Validação adicional: 135/135 testes aprovados no Python 3.13.5 em Linux, utilizando cópia isolada da distribuição XlsxWriter 3.3.5 (wheel Python puro). Não houve instalação via pip nesse interpretador. Cobertura medida apenas no Python 3.12.16. Em Ubuntu/WSL:

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-por
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python extrair.py --diagnostico
python extrair.py Case_IA_Tabela_de_Precos_Exemplo.pdf --saida resultado
python -m unittest discover -v
```

No Windows nativo, instale Python e os utilitários Poppler/Tesseract, adicione
seus binários ao PATH e execute:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe extrair.py --diagnostico
.\.venv\Scripts\python.exe extrair.py Case_IA_Tabela_de_Precos_Exemplo.pdf --saida resultado
.\.venv\Scripts\python.exe -m unittest discover -v
```

Idioma padrão `eng` porque foi o que reproduziu a amostra e seu gabarito.
`--idioma-ocr por` ou `por+eng` são opções se os pacotes estiverem instalados;
não foram homologadas nesta execução. As versões dos utilitários/idiomas
influenciam OCR. O XlsxWriter está fixado à versão usada nos testes; as versões
dos pacotes de sistema são resolvidas pelo APT durante o build, com atualização dos pacotes disponíveis; as versões efetivas ficam no inventário, na auditoria e no diagnóstico.
Use `--debug` para traceback técnico. Use `--version` para a versão.

Para o passo a passo com Python 3.15, PATH do Windows, testes offline e teste
real de uma única chamada LLM, consulte `GUIA_EXECUCAO_WINDOWS.md`.

## 3.1. Configuração privada (.env)

Copie o modelo versionado e mantenha o novo arquivo apenas no seu computador:

```powershell
Copy-Item .env.example .env
notepad .env
```

Por padrão, o modo é local e o envio externo está bloqueado. Para usar LLM,
preencha `LLM_API_KEY`, `LLM_MODEL`, `LLM_ENDPOINT` e ajuste `LLM_AUTH_HEADER`, escolha `PRECO_MODO=local-primeiro` ou
`ia-primeiro` e, **somente com autorização para enviar o documento ao provedor autorizado**,
defina `PRECO_AUTORIZAR_ENVIO=1`. Consulte `GUIA_IA.md` para os demais parâmetros,
privacidade, quotas e teste sintético.

A CLI nativa carrega automaticamente o .env na raiz do projeto. As opções
específicas da CLI prevalecem sobre as variáveis do processo, que prevalecem
sobre o arquivo .env e finalmente sobre os padrões internos. 
`--env-file caminho` seleciona outro arquivo; `--sem-env` ignora o arquivo,
mas **não** as variáveis já existentes no processo. Para impor modo offline,
use `--modo local --sem-env`.

O Docker recebe os valores por `--env-file .env`, sem copiar credenciais para
a imagem. Exemplo com saída em um volume separado do arquivo privado:

```powershell
New-Item -ItemType Directory -Path resultados -Force | Out-Null
docker run --rm --env-file .env --mount "type=bind,source=$($PWD.Path)\resultados,target=/dados" tabela-precos:v4.1.5 /app/Case_IA_Tabela_de_Precos_Exemplo.pdf --saida /dados/resultado_env
```

O script `validar_docker.ps1` continua offline e não recebe seu .env.
O script `validar_ia.ps1` recebe o .env e impõe modo IA primeiro para a fixture
fictícia, sem dispensar a autorização explícita. O .env é texto simples:
não envie a terceiros nem publique em Git, ZIP, logs ou imagem. O arquivo
`.env.example` não contém chave; produção deve usar um gerenciador de segredos.

## 4. Arquitetura do código

| Componente | Responsabilidade |
|---|---|
| extrair.py | CLI, diagnósticos, parâmetros, códigos de saída e ciclo de execução. |
| price_extractor/tools.py | Leitura e snapshot do PDF, dependências, Poppler e Tesseract, timeout. |
| price_extractor/pipeline.py | Orquestração, identificação de páginas, cobertura e auditoria. |
| price_extractor/adapter.py | Adaptador conhecido: tabelas, cartões, OCR e erratas. |
| price_extractor/model.py | Esquema, decimal, datas, duplicidades, vigências e anomalias. |
| price_extractor/revisions.py | Validação de revisões por hash, página, código, campo e valor original. |
| price_extractor/export.py | CSV/JSON/XLSX e publicação atômica do lote local. |
| price_extractor/config.py | Opt-in de IA, autorização e credencial de configuração privada. |
| price_extractor/settings.py | Leitura do .env, precedência das configurações e validação sem expor segredos. |
| price_extractor/hybrid.py | Estratégias local/IA, preflight, fallback e validação local de evidências. |
| price_extractor/llm.py | REST HTTPS, JSON estruturado e erros sanitizados. |
| price_extractor/retention.py | Manutenção explícita de logs finalizados. |
| price_extractor/observability.py | Logs JSONL por execução, contexto de etapa/página e tempos. |
| price_extractor/reference.py, gabarito.py | Gabarito independente da amostra, vinculado ao hash. |
| test_extrair.py, test_operacao.py, test_hibrido.py, test_settings.py | Testes de regressão, integração e falhas operacionais. |

Fluxo: PDF validado → snapshot/hash → classificação página a página →
extração/adaptador → aplicação das erratas → validação e gabarito (quando disponível) → geração em pasta
temporária → renomeação para o destino → conferência humana.

Para adicionar fornecedor, implementar adaptador e testes de cobertura com
amostras anotadas. A etapa LLM para formatos novos tem implementação opt-in
no arquivo `price_extractor/llm.py`; o contrato está no código e o guia de
uso em `GUIA_IA.md`. A seleção de modelos é configurável, sem lista ou nome padrão; APIs que aceitam o contrato REST PDF inline/JSON podem ser utilizadas por configuração. Outros formatos de API exigem ajuste localizado no cliente, sem mudar a validação ou a exportação. Testes com API simulada foram executados. A v4.1.4 com esquema simplificado em memória recebeu uma resposta real, mas a validação local rejeitou um campo; a extração completa via API real da v4.1.5 ainda requer teste autorizado. Em produção, separar
as interfaces do adaptador, integrar fornecedor/SKU ao catálogo mestre,
adotar fila de exceções e avaliação com conjunto de documentos.

## 5. Saída e conferência

- `Tabela_de_Precos_Extraida.xlsx`: abas Preços (campos de aprovação), Evidências e Controle.
- `precos.csv`: formato delimitado por ponto e vírgula, preço com vírgula decimal,
  UTF-8 BOM; importe no Excel como Português Brasil.
- `registros.json`: preços decimais como strings, sem perda de centavos,
  evidência bruta preservada. Não é planilha; seu consumidor precisa usar células literais se exportar.
- `ocr_paginaN.txt`: texto bruto OCR por página processada.
- `auditoria.json`: hash do PDF, contagem por página/estado, condições da capa,
  revisões originais e normalizadas, hash/tamanho dos arquivos exportados.
- `testes.txt`: resultado dos testes executados na revisão.

Os três primeiros campos de saída são produto, variação e preço. Preço vazio não
é zero. O registro futuro ALE-65 Freijó preserva `preco_original = "1.650,00"`.
O registro promocional preserva ambos os valores impressos. Os 105 registros
continuam pendentes (15 prioritários). O revisor pode preencher decisão, nome,
data e comentário na planilha. Isso é um **formulário de conferência local**,
não uma trilha de aprovação autenticada nem um comando de publicação.

A pasta final só é criada depois de gerar todos os arquivos, com manifestos de
integridade. Se a execução falhar, não há lote final parcial. O lock impede
execuções cooperantes no mesmo destino; interrupção abrupta do sistema pode
deixar estágio/lock oculto. Não há garantia de durabilidade ACID em caso de
queda de energia. Confira processos em execução antes de remover um lock órfão.

### Revisão de OCR

A v4.1.3 corrigiu a primeira divergência reproduzida no Windows: o OCR retornou
`Poltrona Jugara |` na p.5, JUC-01. Na comparação com o manifesto, normaliza
NFC, espaços e a barra vertical isolada nas extremidades do texto. A regra
só atua em produto/acabamento com revisão correspondente por hash, página,
código e campo. Não altera algarismos, preços, medidas, letras, separadores
internos ou nomes não previstos. O texto original, texto de comparação,
valor revisado, indicador de normalização e evidência bruta ficam auditáveis;
o evento JSONL `normalizacao_comparacao_ocr` identifica página, código e campo.
Divergências semânticas continuam bloqueando o lote (erro 4). Todos os itens
OCR continuam sujeitos à conferência prioritária. A regressão substitui o
texto OCR na leitura do PDF real e reconcilia os mesmos 105 registros.

Na v4.1.5, a fixture `fixtures/ocr_windows_pagina5.txt` contém todo o
texto capturado no Windows (Python 3.15.3, Poppler 26.09.0, Tesseract 5.4.0).
O erro CAL-01 ocorreu pelo sufixo isolado em `Freijé 3.780,00 .`.
O parser reconhece apenas sufixos de ponto/ponto e vírgula separados por
espaço após o valor com centavos, e registra `ruido_pontuacao_ocr`.
Dados numéricos adicionais, caracteres colados ao preço e texto inesperado
são bloqueados. O preço original e a linha bruta permanecem na auditoria
de origem; nenhum preço é substituído por regra de correção.
A captura inteira produz sete linhas da página 5 e, no pipeline com OCR
substituído, os 105 registros reconciliam com o gabarito. O teste real no
Windows continua necessário.

`revisoes_visuais.json` tem versão de esquema, SHA-256, página, código, campo,
texto original aceito, valor revisado, fonte e responsável técnico declarado.
Correções não aprovam comercialmente o preço. É proibido sobrescrever preços
por esse mecanismo. Uma revisão não utilizada ou valor original inesperado
bloqueia o lote. O arquivo padrão só é aplicado ao hash correspondente.
Para apontar outro manifesto use `--revisoes caminho.json`; para não aplicar
o manifesto padrão, use `--sem-revisoes` (nomes podem permanecer imperfeitos,
todos os registros OCR exigem revisão).

### Diagnóstico de falhas

| Código de saída | Significado |
|---|---|
| 0 | Processamento/diagnóstico bem-sucedido |
| 2 | Entrada ou configuração inválida |
| 3 | Dependência/idioma ausente |
| 4 | Layout, OCR, errata ou validação inválida |
| 5 | Falha de gravação/log, destino existente ou erro inesperado |
| 6 | Provedor LLM indisponível/resposta IA inválida |
| 130 | Interrupção via teclado (Ctrl+C) |

Nenhuma publicação automática em ERP. O limite de entrada é 50 MB/50 páginas,
com timeout de 90 s por subprocesso. A PoC não substitui isolamento operacional
de documentos não confiáveis, autenticação ou antivírus em produção.

## 6. Logs e diagnóstico operacional

Cada execução (inclusive diagnóstico e falhas de entrada) cria
`logs/execucao_<run_id>.jsonl` por padrão no diretório pai da saída, ou em
`--logs <diretorio>`. O log deve estar fora da pasta final e é independente
do lote temporário. Arquivos são exclusivos; não há sobrescrita por execução.
Cada linha JSON inclui timestamp UTC, nível, evento, modo e UUID; nos eventos
de etapa também há etapa, duração ao terminar, tipo de erro e código se falhar,
e página, layout e ferramenta quando pertinentes. No encerramento registra
status, código de saída e se o lote foi promovido. O UUID e nome do log também
constam na auditoria de sucesso. Consulte `CATALOGO_ERROS.md`.

Se a extração local falhar depois de obter OCR, a v4.1.5 grava o texto bruto
das páginas já obtidas em `logs/ocr_falha_<run_id>_pagina<N>.txt` (UTF-8),
fora da pasta de saída; o evento `evidencia_ocr_falha_preservada` registra
página, nome, tamanho e SHA-256. Se não for possível gravar, registra
`evidencia_ocr_falha_indisponivel`, sem ocultar o erro original. O fluxo
pode posteriormente selecionar IA em um modo híbrido; a evidência da
tentativa local permanece. Não há arquivo adicional se a extração local
for bem-sucedida, nem se OCR não tiver retornado texto.
Essas evidências contêm dados comerciais e devem ser protegidas por ACL
no Windows e permissões de diretório no Linux; não compartilhe sem revisar.
A manutenção automática de JSONL não expurga esses arquivos TXT de falha;
defina revisão e retenção manual/autorizada na operação.

```powershell
Get-ChildItem .\logs\*.jsonl | Sort-Object LastWriteTime -Descending
Get-Content .\logs\execucao_ID.jsonl -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object nivel -eq ERROR
```

```bash
python extrair.py Case_IA_Tabela_de_Precos_Exemplo.pdf --saida resultado_novo --logs logs
python extrair.py inexistente.pdf --saida falha --logs logs
```

A segunda chamada deve retornar 2 e manter log, sem pasta final. Erro no
próprio log bloqueia confirmação de sucesso (código 5); se o volume de log
falhar, não é possível garantir registro completo e a mensagem vai ao stderr.
Uma falha ocorrida *depois* da promoção pode deixar lote completo, mas não
confirmado; verifique o UUID, auditoria e hashes antes de reutilizar. Ctrl+C
é tratado, SIGKILL/desligamento não têm garantia de conclusão. Manutenção
configurável: simula por padrão e exige confirmação explícita para efetivar.
Compacta logs finalizados após 7 dias, exclui sucessos após 30 dias, preserva
falhas por padrão e ignora logs ativos/incompletos/links simbólicos.
Política de dias é configurável e precisa ser aprovada. Exemplos:

```powershell
python extrair.py --manter-logs --logs logs
python extrair.py --manter-logs --logs logs --compactar-dias 7 --reter-dias 30 --aplicar-manutencao
```

Logs e evidências
podem conter nomes, paths e mensagens com dados comerciais: restrinja acesso.
`--debug` persiste traceback para desenvolvimento e relança a exceção.
Erros anteriores ao início da execução (argumentos inválidos do argparse,
arquivo .env inválido, destino de log inválido ou impossibilidade de abrir log) saem em stderr;
não é possível registrar um arquivo no destino indisponível.

### Diagnóstico LLM (v4.1.5)

- `llm_http_erro`: status HTTP, categoria, códigos remotos conhecidos quando disponíveis; não grava mensagem livre, credencial, corpo remoto, headers nem PDF.
- `ia_campo_invalido`: campo, motivo, índice do registro e página quando conhecidos, sem ecoar o valor rejeitado.
- `ia_opcional_nulo_normalizado`: string opcional explicitamente nula é convertida em vazia, sem presumir dado. Chaves ausentes, campos obrigatórios nulos/vazios, valores ambíguos e evidências inválidas continuam bloqueados.
- `fallback_acionado` e `estrategias_esgotadas`: a mensagem de cada tentativa é preservada; se ambas falharem, o terminal mostra as duas causas e mantém o código da última estratégia.
- O contrato de geração não impõe mais maxItems=500, para reduzir complexidade. O limite de 500 permanece no prompt e na validação local; não há truncamento ou aumento do limite.
- Uma chamada por execução; nenhum retry automático em HTTP 400, 429, 503 ou outros erros.

Evidência histórica: na v4.1.4, três testes reais com PDF fictício retornaram HTTP 400, HTTP 503 e resposta completa (990 tokens de entrada, 336 de saída). O último falhou em validação local de campo; não produziu uma planilha aprovada. A causa exata do campo não foi registrada. Veja `historico/diagnostico_ia_v4_1_4.md`.

## 7. Testes, cobertura e limites

No PDF original: 105 registros temporais, 104 variações distintas, 101 com
preço, 2 sob consulta, 2 indisponíveis, 15 prioritários. Os testes das versões anteriores foram ampliados na versão 4.1.5: testes unitários,
de integração com PDF real e injeções de falha operacional, incluindo os
105 preços/chaves, rastreamento de execução, erro de log, timeout, arquivo
protegido, rotação, limites de entrada, concorrência, interrupção, estratégias de IA, respostas simuladas e manutenção de logs.
Consulte `cobertura/relatorio_cobertura.txt` e `MATRIZ_RASTREABILIDADE.md`.

```bash
python -m unittest discover -v
python -m pip install -r requirements-dev.txt
python medir_cobertura.py --backend coverage
# Alternativa sem dependência (somente linhas, não ramificações):
python medir_cobertura.py --backend trace
python medir_desempenho.py
```

A medição local usou o backend alternativo (sys.settrace/dis), pois coverage.py
não estava instalado. O backend coverage.py mede ramificações e gera HTML
quando disponível; a execução atual encontra-se em `cobertura/relatorio_cobertura.txt`.
A última execução mediu **92,94% de cobertura de linhas (1.567/1.686), 135/135 testes aprovados em Python 3.12.16**. A medida exclui dependências, ferramentas externas, testes e fixtures. A medição
de desempenho arquivada na v4 é exploratória: três extrações locais e validação de 5 mil
linhas sintéticas em memória; não equivale a teste de carga de PDFs grandes.

Não se promete 100% de precisão para PDFs novos. Preços visualmente diferentes
podem ser reconhecidos incorretamente sem violar uma regex. A comparação em runtime com o gabarito independente bloqueia preços plausíveis
mas errados **somente quando o hash é o da amostra original**; não corrige
valores nem recorre ao gabarito para produzir os dados. O controle da amostra não substitui gabaritos adicionais nem revisão humana.
IPI, COM, frete e desconto ficam registrados como condições, sem materializar
preços comerciais derivados. Consulte `REVISAO_TECNICA.md` para a matriz dos 13
apontamentos e itens remanescentes de produção.

## 8. Validação de qualidade e CI/CD

O workflow `.github/workflows/qualidade.yml` executa testes, coverage.py,
Ruff, Bandit, pip-audit, build e execução Docker como usuário não root,
inventário de pacotes e Trivy. A CI nunca recebe chave LLM e os containers
de teste são executados sem rede.

### Política de segurança: demonstração da PoC versus produção

- **PoC (push/pull request):** o Trivy gera relatório JSON completo de
  vulnerabilidades, sem filtrar severidade nem disponibilidade de correção.
  O gate falha diante de achados HIGH/CRITICAL com correção disponível
  (opção `--ignore-unfixed`) ou segredos HIGH/CRITICAL detectados.
  Erros de execução do scanner continuam sendo falhas.
- **Produção:** antes de qualquer promoção, exigir a validação estrita:
  no GitHub Actions, executar manualmente o workflow com
  `validar_producao=true`. Esse gate falha para qualquer achado HIGH/CRITICAL,
  inclusive aqueles sem correção disponível. Não há etapa de deploy neste
  repositório; a execução manual do gate não constitui aprovação automática
  nem substitui controles corporativos.
- **Evidências:** o artefato `docker-evidencias` guarda o relatório
  `trivy-completo.json`, inventário de pacotes e resultado da extração.
  O resumo da execução informa os achados HIGH/CRITICAL, com e sem versão
  corrigida informada. Os achados sem correção não foram resolvidos nem
  devem ser considerados seguros.
- As execuções anteriores identificaram vulnerabilidades HIGH/CRITICAL na
  imagem Debian, mesmo após atualizar os pacotes disponíveis. A variante
  Alpine avaliada também apresentou divergência de OCR. Preservou-se a
  imagem Debian validada funcionalmente. Não se afirma ausência de CVEs.

```bash
python -m pip install -r requirements-quality.txt
ruff check --select E9,F63,F7,F82 extrair.py price_extractor test_*.py
bandit -r price_extractor extrair.py -ll -ii
pip-audit -r requirements.txt
```

A CI anterior validou os testes nas versões Python 3.10 a 3.15, o build e
a execução Docker offline com 105 registros, Ruff, Bandit e pip-audit.
A aprovação do gate atualizado depende da sua execução. A imagem base,
os pacotes e as versões/digests das ferramentas precisam ser revisados
periodicamente; o scanner Trivy também requer homologação em produção.
Não se declara certificação de segurança ou build completo reproduzível.
