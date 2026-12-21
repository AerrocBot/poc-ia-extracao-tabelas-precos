# Extração híbrida com LLM — v4.1.5

## 1. Estratégia recomendada

A PoC continua local por padrão. Não existe dependência de conta, API ou conexão
com a internet para reproduzir o PDF já homologado. A configuração escolhida
é o cenário 4 do desafio: **ativação explícita**, com as duas ordens disponíveis.

| Modo | Ordem | Resultado |
|---|---|---|
| local (padrão) | Poppler + OCR + regras | Sem envio externo. A falha é informada, sem tentativa IA. |
| local-primeiro | Local → LLM, se falhar em layout/OCR/validação | Recomendado quando o fornecedor conhecido funciona; IA só para exceções elegíveis. |
| ia-primeiro | LLM → validação local → local se IA falhar | Útil para testar layouts novos; não é intrinsicamente mais seguro. |

A existência da chave **não habilita a IA**. São exigidos modo explícito e
`PRECO_AUTORIZAR_ENVIO=1`. Se o modo IA for solicitado sem autorização ou chave,
o CLI falha com código 2 antes de transferir qualquer documento. Na dúvida,
use `--modo local`. O código sempre mantém conferência humana obrigatória.
Falhas de PDF inexistente, protegido/corrompido, dependência, I/O, configuração
ou erros inesperados nunca disparam envio automático para outro serviço.
A falha de layout/OCR/validação local pode abrir o fallback; a LLM não altera
resultado anterior, nem ignora regras de segurança. Manifesto de revisão
explícito é incompatível com os modos IA.

## 2. Seleção do modelo e do serviço

A PoC não fixa provedor ou identificador de modelo. Selecione um modelo
multimodal capaz de interpretar PDF e fornecer JSON estruturado. A chave,
o identificador, o endpoint e o cabeçalho de autenticação são definidos
pelo operador na configuração privada.

O cliente REST de referência utiliza o contrato de PDF inline (Base64),
systemInstruction, contents, generationConfig com esquema JSON e resposta
candidates/content/parts. O modelo é interpolado no caminho da URL por
`{model}`. APIs ou gateways compatíveis com esse contrato podem ser usados
por configuração. Para protocolos diferentes, ajuste o cliente isolado
`price_extractor/llm.py`; as regras, o fallback, a conferência e a exportação
não precisam ser reescritos. Não há homologação universal de modelos.

## 3. Credenciais e privacidade

Obtenha a chave no serviço escolhido e confira o contrato de API, as
capacidades multimodais, as quotas e o preço. Não existe garantia de que
qualquer conta ou modelo seja gratuito. Alguns serviços podem utilizar
as entradas e respostas para melhoria dos produtos. Consulte o contrato
de tratamento de dados do seu provedor e use somente documentos fictícios
ou expressamente autorizados em testes externos. Nunca compartilhe a chave
em repositórios, screenshots, chats ou logs.

## 4. Configure o .env e execute

Na raiz do projeto, no PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

Este é o modelo de configuração. Os valores abaixo são os padrões seguros
fornecidos no projeto; preencha a chave apenas localmente.

```dotenv
PRECO_MODO=local
PRECO_AUTORIZAR_ENVIO=0
LLM_API_KEY=
LLM_MODEL=
LLM_ENDPOINT=
LLM_AUTH_HEADER=x-api-key
LLM_TIMEOUT_S=90
LLM_MAX_OUTPUT_TOKENS=49152
PRECO_IDIOMA_OCR=eng
# PRECO_OUTPUT_ROOT=.
# PRECO_LOGS_DIR=logs
PRECO_COMPACTAR_DIAS=7
PRECO_RETER_DIAS=30
PRECO_RETER_FALHAS_DIAS=
```

| Variável | Finalidade |
|---|---|
| PRECO_MODO | local, local-primeiro ou ia-primeiro |
| PRECO_AUTORIZAR_ENVIO | 0 impede envio; 1 autoriza quando modo IA está ativo |
| LLM_API_KEY | Credencial privada do serviço escolhido |
| LLM_MODEL | Identificador do modelo multimodal, sem marca ou valor padrão |
| LLM_ENDPOINT | URL HTTPS autorizada, com {model} no caminho; sem query, credencial ou fragmento |
| LLM_AUTH_HEADER | Cabeçalho de autenticação: x-api-key, api-key, outro header terminado em -key, ou authorization (Bearer automático) |
| LLM_TIMEOUT_S | Timeout de conexão/leitura, inteiro 5–120 segundos |
| LLM_MAX_OUTPUT_TOKENS | Limite de tokens de saída, inteiro 1024–49152; não é garantia de custo zero |
| PRECO_IDIOMA_OCR | eng (validado), por ou por+eng conforme ambiente |
| PRECO_OUTPUT_ROOT | Diretório pai da saída padrão; omitir para usar o padrão do host ou Docker |
| PRECO_LOGS_DIR | Diretório de logs separado da saída; omitir para calcular pela saída |
| PRECO_COMPACTAR_DIAS | Dias até compactar logs finalizados, padrão 7 |
| PRECO_RETER_DIAS | Dias até expurgar logs de sucesso, padrão 30 |
| PRECO_RETER_FALHAS_DIAS | Dias até expurgar logs de falha; vazio preserva indefinidamente |

A manutenção de logs continua explícita: `--manter-logs` simula; só
`--aplicar-manutencao` modifica/deleta logs. Os valores de retenção são
inteiros de 1 a 3650 dias quando definidos.

Formato do arquivo: UTF-8 sem BOM para compatibilidade com Docker, linhas
CHAVE=VALOR, valores literais sem aspas, sem espaços nas extremidades, sem
interpolação, sem comentários na mesma linha. Comentários em linhas próprias
começam por #. Em execução nativa, chaves desconhecidas, repetidas ou valores
malformados causam erro 2; use exatamente as chaves do modelo para Docker
também. Nunca use o arquivo como script de shell/PowerShell.

**Precedência nativa:** parâmetro CLI específico > variável do processo >
arquivo .env > padrão. O arquivo é lido automaticamente, não altera o ambiente
global e o caminho padrão é a raiz do projeto. `--env-file caminho` troca
o arquivo; `--sem-env` o desativa, mas não apaga variáveis do processo.
O Docker usa `--env-file .env` para injetar a configuração como variáveis do
processo; dentro do container, não precisa haver um arquivo .env.

### Teste offline recomendado

```powershell
powershell -ExecutionPolicy Bypass -File .\validar_docker.ps1
```

O script constrói a imagem v4.1.5, não lê a configuração privada, verifica
usuário não-root, diagnóstico, testes, cobertura, extração e falha esperada.
Caso a biblioteca dev não possa ser instalada, use `-SemCoveragePy`.

### Smoke test real da API

Preencha chave, modelo, endpoint e cabeçalho no .env e defina PRECO_AUTORIZAR_ENVIO=1 **apenas se estiver
autorizado a enviar o PDF fictício**. Execute depois do build:

```powershell
powershell -ExecutionPolicy Bypass -File .\validar_ia.ps1
```

O script força modo ia-primeiro para enviar exclusivamente a fixture fictícia
fornecedor_sintetico.pdf. Mesmo se PRECO_MODO=local, o teste explícito força
IA primeiro; ainda exige consentimento e chave. Confirma método IA selecionado
e dois preços esperados: R$ 125,00 e R$ 350,00. Gera logs e planilha em uma pasta
nova. A chamada pode consumir quota ou custo de plano pago. Rota fallback que
for selecionada não conta como aprovação do smoke test de IA.

### Smoke test real no Windows, sem Docker

Após configurar o .env privado, com `PRECO_AUTORIZAR_ENVIO=1`, execute:

```powershell
.\.venv315\Scripts\python.exe extrair.py --diagnostico --modo ia-primeiro
$destino = "resultado_ia_" + (Get-Date -Format "yyyyMMdd_HHmmss")
.\.venv315\Scripts\python.exe extrair.py fixtures/fornecedor_sintetico.pdf --modo ia-primeiro --saida $destino
if ($LASTEXITCODE -eq 0) {
    Get-Content "$destino\auditoria.json" -Raw -Encoding UTF8 | ConvertFrom-Json | Select-Object metodo_selecionado,total_linhas,tentativas_extracao
}
```

O diagnóstico não envia PDF. A extração faz no máximo uma chamada ao provedor,
sem retry. Confirme metodo_selecionado=ia, total_linhas=2 e os preços
125,00 e 350,00; o código 0 sozinho não comprova sucesso da IA se outro
método foi selecionado. Para a fixture pequena, pode-se configurar
LLM_MAX_OUTPUT_TOKENS=8192; um limite insuficiente pode truncar a resposta.
Confira quota/plano do provedor antes de executar. Nunca divulgue a chave.

### Processar arquivos com a configuração escolhida

Escolha PRECO_MODO=local-primeiro ou ia-primeiro no .env. Execute no PowerShell
(somente se houver autorização de transferência para aquele documento):

```powershell
New-Item -ItemType Directory -Path resultados -Force | Out-Null
docker run --rm --env-file .env --mount "type=bind,source=$($PWD.Path)\resultados,target=/dados" tabela-precos:v4.1.5 /app/Case_IA_Tabela_de_Precos_Exemplo.pdf --saida /dados/resultado_env
```

Para forçar modo local e impedir rede, mesmo com uma chave em .env:

```powershell
docker run --rm --network none --mount "type=bind,source=$($PWD.Path)\resultados,target=/dados" tabela-precos:v4.1.5 /app/Case_IA_Tabela_de_Precos_Exemplo.pdf --modo local --sem-env --saida /dados/resultado_local
```

Na execução nativa com Python e dependências instalados, basta:

```powershell
python extrair.py --diagnostico
python extrair.py Case_IA_Tabela_de_Precos_Exemplo.pdf --saida resultado_env
```

Sempre use um destino inexistente. Se definir caminhos no .env, adapte-os
ao ambiente: no Docker, caminhos de saída devem apontar para /dados.
O modo da CLI prevalece sobre PRECO_MODO. No PowerShell nativo, variáveis
persistentes de uma sessão anterior podem sobrescrever o .env.

### Segurança das credenciais

Apenas .env.example entra no ZIP/Git/imagem; .env e variantes privadas
são ignorados pelo Git e pelo contexto de build Docker. Configure o .env
com permissões de arquivo restritas; ele é texto simples, não criptografado.
Não inclua esse arquivo em compartilhamentos ou backups públicos. A chave
é transmitida ao container pelo ambiente e ao provedor autorizado pelo cabeçalho HTTPS
configurado; administradores/daemon Docker podem inspecionar o ambiente.
Em produção, use secret manager e de preferência credenciais de curta duração.
O programa não registra a credencial; as ferramentas externas de OCR/PDF
não herdam variáveis terminadas em _API_KEY. Em caso de exposição, revogue e
gere uma nova chave.

## 5. Guardrails e limites

- Preflight: entrada PDF, tamanho até 50 MiB, até 50 páginas, proteção por senha,
  ferramentas locais, arquivo snapshot, SHA-256. Só após isso pode haver IA.
- IA: uma única requisição HTTPS, 10 MiB / 20 páginas / 500 linhas; 90 s de
  timeout de conexão/leitura por padrão e 49.152 tokens máximos de saída
  por padrão (configuráveis no .env dentro dos limites documentados), resposta até 8 MiB.
  Sem retry automático, sem ferramentas de navegação e sem seguir redirects.
- Schema JSON e validação Python: chaves, tipos, moeda BRL, preços originais,
  Decimal, duplicidades, vigências, estados e páginas. Evidências literais
  são verificadas em texto extraído ou OCR local; campos de um novo fornecedor
  precisam aparecer na fonte, código/data ausentes ficam vazios. Páginas sem
  registros com indícios monetários são bloqueadas. A geometria de OCR externo
  ao adaptador é limitada. LLM não pode atribuir aprovação.
- O gabarito dos 105 preços/chaves é obrigatório para o SHA da amostra mesmo
  quando a rota IA for escolhida, e há checagem adicional de estados/vigências.
- Schema e evidência não garantem associação à coluna correta nem completude
  sem gabarito independente. Um preço pode estar presente na mesma linha e
  corresponder a outra variação. Em layouts novos não há garantia de cobertura
  integral; **todas** as linhas da IA são prioritárias e pendentes.
- Se a validação literal rejeitar uma leitura visual correta (p.ex., OCR
  impreciso, colunas intercaladas ou acentos), o sistema falha de forma
  conservadora ou usa o método local. Não é prova de que o provedor está errado.
- Não mistura saídas parciais: cada tentativa produz lote completo próprio e
  só a selecionada é exportada. Logs registram estratégia, tentativa, provedor,
  modelo, duração, status, erros sanitizados e contagem de tokens se fornecida.
  Nunca registra o PDF enviado, prompt, chave, resposta HTTP bruta ou corpo
  de erro remoto.
- A v4.1.5 foi testada com transporte/resposta simulados; a homologação de ponta a ponta de chamadas reais,
  acurácia de extração do modelo escolhido e disponibilidade de plano gratuito na conta
  do usuário permanecem pendentes. O smoke test real é separado da suíte offline.

## 6. Como depurar a integração

- Execute `python extrair.py --diagnostico`: a configuração é validada sem chamar a API.
- O evento `estrategia_configurada` informa modelo, host e contrato de API; não registra credencial nem endereço completo.
- No evento `etapa_erro` da etapa `chamada_llm`, o código HTTP ou a falha de resposta é sanitizado. HTTP 401/403 sugere credenciais/permissão, 400/404 pode indicar contrato ou modelo incompatível e 429 pode indicar quota. O significado exato depende do serviço.
- O código 6 identifica falha da API/contrato de resposta; o modo híbrido pode tentar a extração local, sem trocar de provedor automaticamente. A confirmação de sucesso local não homologa o serviço externo.
- Para a primeira execução, use a fixture fictícia de validar_ia.ps1. Nunca inclua a chave ou o endereço completo com segredo no log.

## Diagnóstico de integração e contrato (v4.1.5)

- O esquema remoto exige chaves e tipos, mas não força maxItems. O prompt pede todas as linhas e o teto de 500; a aplicação rejeita mais de 500, sem truncar.
- Em campos textuais opcionais, null explícito equivale a ausência e é registrado sem o conteúdo. Chaves ausentes não são preenchidas. Produto, preço original, situação e evidência continuam obrigatórios e não podem ser nulos/vazios.
- Campo de situação usa enumeração exata: Com preço, Sob consulta, Indisponível.
- A API pode retornar JSON e ainda assim falhar na validação. A etapa chamada_llm bem-sucedida não comprova extração aceita. O evento ia_campo_invalido informa campo, registro, página e motivo quando disponíveis.
- A etapa llm_http_erro classifica 400 (requisição inválida), 401 (autenticação), 403 (permissão), 404 (recurso), 429 (quota), 500 (erro interno) e 503 (indisponibilidade). Códigos remotos conhecidos podem ser registrados; mensagens arbitrárias ou corpo bruto jamais são persistidos. Não há repetição automática.
- A mensagem final inclui ambas as causas em caso de falha das duas estratégias; o código de saída continua sendo o da última.

O teste real reportado na v4.1.4 recebeu uma resposta do serviço, com 1.326 tokens totais, após simplificação temporária do limite remoto. A validação rejeitou um campo sem identificar qual. Não há confirmação de extração real bem-sucedida; reexecute o smoke test da nova versão com PDF sintético e confira as duas linhas e o método IA.
