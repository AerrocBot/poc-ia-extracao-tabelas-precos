# Revisão técnica — versão 4.1.5

O histórico abaixo registra a v3; veja os complementos v4, v4.1, v4.1.1, v4.1.2, v4.1.3, v4.1.4 e v4.1.5 para a situação atual.
## Parecer e escopo

A revisão recebida é pertinente: há um defeito de dados comprovado (promoção),
falhas de robustez importantes e limitações naturais de uma PoC. Não seria
adequado tratar todos os 13 pontos como bugs de igual criticidade ou declarar
a solução pronta para qualquer fornecedor. O protótipo deve resolver o PDF do
case e evidenciar controles, arquitetura evolutiva e critérios de aceite.

## Matriz de tratamento

| # | Prioridade | Apontamento e decisão | Evidência / situação |
|---|---|---|---|
| 1 | Alta | Dependências externas: diagnóstico explícito por executável e idioma. | `--diagnostico`; requisitos; instruções Windows/Docker. Teste simula ferramentas ausentes. |
| 2 | Alta | Layout fixo: roteamento por conteúdo e página, sem exigir exatamente cinco páginas no fluxo genérico do adaptador. | Layout desconhecido bloqueia. Cartões mantêm recorte A4 validado. Somente Oficina Modelo homologada. Novos fornecedores são evolução. |
| 3 | Alta | Parsing de preço, completude e falhas silenciosas. | Regex monetária estrita, Decimal, limites, reconciliação de códigos e preços; controle de 105 linhas e comparação de todas as chaves/valores com gabarito independente por hash da amostra. Em PDFs novos, OCR ainda pode produzir valor errado plausível; revisão obrigatória. |
| 4 | Alta | Idioma e qualidade do OCR. | Diagnóstico de idioma, timeout, cabeçalho e posição de grades, OCR bruto preservado. eng validado; por/por+eng ainda não homologados. |
| 5 | Alta | Revisões visuais sem validação. | Esquema v1, hash, página/código/campo, originais aceitos, fonte, responsabilidade técnica, log antes/depois, bloqueio de divergências. Não equivale a aprovação comercial. |
| 6 | Crítica | ALE-65 futuro conserva origem incorreta. | Corrigido `preco_original` de 01/02/2027 para `1.650,00`; evidência integral mantida; teste específico. |
| 7 | Alta | Injeção de fórmula. | CSV neutraliza prefixos mesmo após espaços/controles. XLSX escrito com células textuais literais, sem interpretação automática de fórmula/link. JSON preserva dado original; o consumidor não deve interpretá-lo como código. |
| 8 | Alta | Erros e mensagens técnicas. | Exceções de domínio, códigos de saída, validação de entrada, ferramentas, JSON, I/O, debug opcional e log JSONL persistente, com UUID, etapa/página/ferramenta e duração. |
| 9 | Alta | Lote parcial. | Destino novo, estágio irmão, lock cooperante, renomeação e limpeza; falha simulada não deixa lote final parcial. Manifesto SHA-256 por arquivo. |
| 10 | Alta | Cobertura de testes insuficiente. | 54 testes executados, 54 aprovados; incluem gabarito dos 105 registros e regressões de erros. |
| 11 | Média | Docker como root. | USER 10001:10001; imagem base da linha 3.12 bookworm. Dockerfile não construído nesta revisão (daemon ausente); script validar_docker.ps1 incluído. |
| 12 | Média | Dependências e configuração. | requirements.txt, pyproject.toml, .gitignore e .dockerignore. XlsxWriter 3.3.5 fixado; binários externos devem ser versionados/homologados em CI de produção. |
| 13 | Produção | Aprovação e ERP. | Planilha de conferência com decisão, revisor, data e comentário. Não implementado backend autenticado, trilha persistente de aprovação nem publicação. Isso exige requisitos e integração reais. |

## Critérios de aceite da PoC

1. Extrair as três famílias de layout do PDF original e preservar evidência de
   origem. Resultado: 105 linhas; 104 chaves de variação distintas.
2. Reconciliar os 105 valores/chaves temporais com o gabarito, incluindo nulos.
   Resultado: aprovado.
3. Manter preço em Decimal, sem preencher item sem valor com zero. Resultado:
   101 preços, 2 sob consulta, 2 indisponíveis.
4. Aplicar errata, promoção e descontinuação; manter suspeitas para conferência.
   Resultado: 15 linhas prioritárias e todas as 105 pendentes.
5. Gerar XLSX, CSV, JSON, OCR e auditoria na mesma execução; saída parcial não
   pode ser promovida. Resultado: aprovado em Linux; falha de escrita simulada.
6. Bloquear dados de layout desconhecido ou inconsistências estruturais,
   informar causa e não sobrescrever resultado anterior. Resultado: aprovado
   nos testes de casos tratados. Não implica detecção de todo erro de OCR.

## Próximos passos de engenharia (fora da PoC)

- Entrevistar usuários de Compras/Cadastro/Comercial/TI, obter amostras reais
  anonimizadas, catálogo mestre, volume mensal, SLA e amostra de gabarito.
- Avaliar e cadastrar adaptadores ou usar OCR + LLM com schema estrito,
  evidência por campo, avaliação por fornecedor e proteção contra instruções
  embutidas em PDFs. Não inferir preços.
- Pipeline com filas, armazenamento de originais, versionamento e
  idempotência persistida, segregação de acesso, observabilidade centralizada, retenção, alertas e DLQ.
- Tela de revisão com identidade, data, motivo, histórico, alçadas,
  publicação idempotente no ERP e rollback; nenhum preço sem aprovação.
- Pipeline de CI com imagem de Docker homologada/pin de sistema, testes
  de integração em Windows e Linux, análise de vulnerabilidades e limites
  de recursos por documento.

## Validação realizada

Python 3.12.16, XlsxWriter 3.3.5, Poppler e Tesseract 5.5.0 (eng), Linux.
Execução real do CLI sobre PDF original; 54 testes com unittest e 93,43%
de cobertura de linhas (896/959) pelo backend alternativo de tracing.
Também foi aberta e lida independentemente a planilha gerada para reconciliar
todas as linhas com JSON e confirmar ausência de fórmulas. Não foi testado
Docker Desktop nem execução nativa no Windows; passos de diagnóstico estão
documentados. O resultado não é certificação de produção.

## Escopo adicional realizado na versão 3

- Log por execução fora do lote final, com eventos de início/fim, erro e contexto
  de etapa. Sucesso correlacionado ao UUID de auditoria. Log de entrada inválida
  permanece mesmo sem lote; falha de gravação do próprio log bloqueia confirmação.
- Injeções de falhas de disco, ACL, timeout, interrupção, concorrência e erro
  inesperado. Fixtures PDFs protegidos, rotacionados e acima do limite.
- Gabarito em runtime exclusivo do SHA-256 da amostra para detectar preço
  OCR incorreto mas sintaticamente plausível. Não utiliza gabarito para extrair.
- Relatório de linhas por módulo, matriz de requisitos/testes e catálogo de erros.
  Cobertura de ramificações não medida; coverage.py não estava disponível no
  ambiente local, mas pode ser instalado com requirements-dev.txt.
- Desempenho: três extrações de cinco páginas, mediana 4,185 s sob as condições
  desta execução; 5 mil linhas sintéticas validadas em 0,02169 s, exclui OCR
  e escrita. Medição exploratória, não SLA.
- Script PowerShell de validação Docker Desktop: testes, cobertura, usuário não
  root, diagnóstico, PDF real e falha esperada. Execução pendente no Windows.
- Retenção/expurgo centralizado e garantia de persistência sob falha do disco,
  desligamento abrupto ou encerramento forçado não fazem parte da PoC.

## Complemento v4 — revisão do desenvolvedor e IA opcional (21/12/2026)

| Achado | Implementação v4 | Validação |
|---|---|---|
| 1. Aspas PowerShell | verificar_usuario.py elimina código Python embutido; validação Windows usa caminho do script | Script revisado; Windows/Docker v4 pendente. |
| 2. Diagnóstico /app sem permissão | PRECO_OUTPUT_ROOT=/dados no Docker; logs padrão no pai da saída; teste do diretório default | Teste local simulando variável de ambiente aprovado; Docker pendente. |
| 3. Build reproduzível | Digest de índice oficial Python 3.12.16 e pacotes diretos Bookworm pinados; dpkg-query registra transitivas | Pins consultados em Docker Hub/Debian; build v4 pendente. Não é congelamento integral de transitivas. |
| 4. Ambiente nativo incompatível | Guarda de versão Python 3.10–3.13, diagnóstico e versões Poppler/Tesseract | Teste de Python 3.9 simulado; Python 3.12 executado. |
| 5. Retenção de logs | --manter-logs simula, --aplicar-manutencao autoriza; gzip/expurgo, falhas preservadas por padrão | Testes dry-run, compactação, expurgo, atividade, lock e política aprovados. |
| 6. Extração IA opcional | Modos local, local-primeiro, ia-primeiro; LLM REST; dupla autorização, validação e fallback | Testes com transporte simulado sobre PDFs reais/fictícios. Nenhum envio real. |
| 7. Qualidade e segurança | CI GitHub, Ruff, Bandit, pip-audit, Trivy, coverage.py | Configuração entregue; CI/scans/branch coverage não executados aqui. |

### Resultados medidos, separados de hipóteses

- **93/93 testes aprovados** (54 da v3 + 39 novos), 0 erros, 0 falhas, 0 ignorados.
- **91,94% de linhas (1.323/1.439)** pelo backend sys.settrace/dis, métrica não
  equivalente a ramificações. A v3 mediu 93,43% em uma base de código menor.
- Rota local da amostra mantém 105 registros / 104 variações / 101 valores
  numéricos / 15 prioritários. Todas as linhas pendentes.
- Validação da rota LLM: mock do transporte HTTP e JSON, PDF sintético real,
  duas linhas/valores, ausência de chave em logs, fallback em HTTP 429,
  preflight, segurança, evidência, duplicidade, truncamento e JSON inválido.
  **Não significa acurácia medida do serviço LLM.**
- Teste ao vivo: validar_ia.ps1, exclusivo da fixture fictícia. Requer chave
  local, autorização explícita e acesso ao provedor autorizado. Não solicitar chave no chat.

A rota IA não é inerentemente mais segura: a leitura determinística conhecida
é comprovada e privada; a IA amplia cobertura potencial, mas pode alucinar
ou associar preços incorretamente. A checagem textual e gabarito quando
aplicável são controles, não substitutos de revisão humana integral. O
nível gratuito pode utilizar dados para melhoria; não enviar dados sensíveis
ou comerciais não autorizados. A decisão implementada é cenário 4.

## Complemento v4.1 — Configuração centralizada

- .env.example seguro; modo offline e envio externo bloqueado por padrão.
- Leitura nativa de um arquivo de valores literais, com validação, limites e precedência explícita.
- Ajuste de modelo, timeout, tokens, idioma OCR, caminhos e política de retenção.
- Docker recebe configuração de execução via --env-file; chave privada fora do Git, ZIP e imagem.
- Testes offline isolados da configuração e chaves reais; subprocessos de OCR/PDF não recebem as chaves de API.
- Erros de leitura sanitizados e indicador de carregamento sem revelar conteúdo.
- Resultado da execução: **92,32% de cobertura de linhas (1.394/1.510), 110/110 testes aprovados**.
- Docker/PowerShell e chamada real ao provedor autorizado ainda pendentes de homologação.
- .env é texto simples e não substitui secret manager. Dados de desempenho anteriores permanecem em historico/; o relatório principal acompanha a versão atual.

## Complemento v4.1.1 — Política de compatibilidade Python

- CLI e metadados de pacote aceitam Python >= 3.10, sem limite superior.
- Python >= 3.14 gera aviso em stderr e WARNING no log, sem bloquear processamento.
- Diagnóstico, auditoria e manutenção registram a versão e o status.
- A referência permanece Python 3.12.16 em Linux; a imagem Docker continua pinada.
- Testes novos verificam versões futuras simuladas, faixa prevista, continuidade da extração real da amostra e logs. Python 3.15 real ainda não foi executado.
- Matriz de CI preparada para 3.10, 3.11, 3.13, 3.14 e 3.15 (a tarefa de qualidade continua 3.12); execução externa pendente.
- Resultado: 92,39% de cobertura de linhas (1.408/1.524), 113/113 testes aprovados em Python 3.12.16. Validação adicional: 113/113 testes aprovados no Python 3.13.5 em Linux, utilizando cópia isolada da distribuição XlsxWriter 3.3.5 (wheel Python puro). Não houve instalação via pip nesse interpretador. Cobertura medida apenas no Python 3.12.16.

## Complemento v4.1.2 — Configuração LLM multimodal

- Configuração sem provedor/modelo fixos: LLM_API_KEY, LLM_MODEL, LLM_ENDPOINT, LLM_AUTH_HEADER, timeout e tokens.
- Cliente REST isolado em llm.py, preservando contrato PDF inline/JSON e validação/fallback. Endpoint HTTPS explicitamente escolhido com placeholder {model}; cabeçalho configurável e segredos ausentes de log.
- Modelos compatíveis com o contrato podem ser selecionados sem alterar código. Diferentes protocolos exigem adequação isolada do cliente; não houve teste real de múltiplos serviços.
- Testes de modelo arbitrário, URL configurável, autenticação Bearer, URL inválida e bloqueio de configuração incorreta.
- Resultado: 92,54% de cobertura de linhas (1.438/1.554), 116/116 testes aprovados em Python 3.12.16; Python 3.13.5: 116/116. Não houve chamada externa real.

## Complemento v4.1.3 — Portabilidade OCR e execução nativa

- Evidência Windows v4.1.2: diagnóstico aprovado com CPython 3.15.3, Poppler 26.09.0 e Tesseract 5.4.0. A suíte reportou 84 testes executados, 3 falhas e 2 erros de preparação; a causa comum observada foi a divergência JUC-01, p.5 (Poltrona Jugara |).
- Correção: comparação textual restrita a revisões autorizadas de produto/acabamento; NFC, espaços e barra vertical isolada nas extremidades. Sem fuzzy matching, sem substituir preço, sem apagar evidência. Evento JSONL e campos de auditoria novos.
- Testes: reprodução determinística do texto, integração com PDF real e OCR substituído, equivalências Unicode, bloqueio de divergências reais e isolamento do manifesto.
- Ajuste de compatibilidade: maxsplit nomeado em re.split e fechamento do HTTPError criado no teste de redirect.
- Resultado Linux v4.1.3: 121/121 testes aprovados no Python 3.12.16; 121/121 no Python 3.13.5. Cobertura de linhas 92,59% (1.449/1.565; tracing em 3.12). Extração completa: 105 registros, 15 prioritários; nenhuma aprovação automática.
- Pendentes: executar v4.1.3 no Windows/Python 3.15.3 e teste externo de LLM com autorização. A simulação não certifica todos os resultados OCR nas versões/plataformas. Docker/CI/scanners continuam sem execução neste ambiente.

## Complemento v4.1.4 — Captura integral Windows e diagnóstico de OCR

- Na v4.1.3, o diagnóstico Windows aprovado, 88 testes executados, 3 falhas e 2 erros de preparação. A causa comum agora era CAL-01, não JUC-01.
- Captura integral real da página 5 foi fornecida pelo operador. Fixture fixa preserva exatamente o texto, inclusive sufixo isolado de ponto após 3.780,00 e ruído da continuação 4.250,00.
- A correção separa preço completo com centavos de pontuação isolada permitida no final da linha. Rejeita dígitos adicionais, múltiplos valores e pontuação colada. Sem mudar valores, sem modificar manifesto, sem afrouxar gabarito.
- Novos eventos: ruido_pontuacao_ocr; evidencia_ocr_falha_preservada (arquivo UTF-8, SHA-256, bytes, página e UUID); evidencia_ocr_falha_indisponivel (sem mascarar erro original). O texto completo fica em TXT separado, sem inserir no JSONL. Evidência de falha local permanece inclusive se houver fallback bem-sucedido. Retenção separada manual/autorizada.
- Testes unitários independentes dos executáveis e integração do PDF com OCR fixture; regressões de preços ambíguos e preservação/indisponibilidade de evidência. Resultado Linux: 126/126 em Python 3.12.16 e 126/126 em Python 3.13.5, cobertura 92,65% (1.488/1.606, tracing).
- Pendente: repetir v4.1.4 no Windows/Python 3.15.3 e chamada real autorizada à LLM. A captura integral simulada não equivale a homologação de todas as plataformas. Docker/CI/scans ainda pendentes.

## Complemento v4.1.5 — Resiliência e diagnóstico do contrato LLM

- Caso real reportado pelo operador: HTTP 400, em seguida 503 após retirada temporária de maxItems; depois retorno JSON completo, rejeitado em validação de campo. A causa exata desse campo não foi registrada. Nenhuma extração via API real foi aceita.
- Removido maxItems do esquema remoto, preservado teto no prompt e na validação local. Situação com enumeração exata, instruções sobre vazios e ausência de condições. Null só é normalizado para texto opcional; nenhuma chave ausente é criada.
- Evento de erro de campo com localização e motivo; erro HTTP por categoria com códigos remotos em lista fechada; sem resposta livre ou credenciais nos logs. Resultado combinado das duas falhas sem alterar código final.
- Regressões offline adicionais. Resultado v4.1.5: 135/135 em Python 3.12.16 e 135/135 em Python 3.13.5, cobertura de linhas 92,94% (1.567/1.686) por tracing.
- O operador reportou 126 testes aprovados na v4.1.4 em Python 3.15.3/Windows. A v4.1.5 exige nova validação nativa e smoke test real; Docker/CI/scans permanecem pendentes. A solução não declara compatibilidade universal de modelos. Não há retries nem publicação automática.
