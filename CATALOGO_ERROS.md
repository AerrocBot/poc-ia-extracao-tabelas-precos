# Catálogo de erros — v4.1.5

Localize a execução pelo `run_id` apresentado no terminal ou na auditoria. Abra o JSONL no diretório de logs e procure o primeiro evento `etapa_erro` (o erro mais interno). Eventos superiores podem repetir o erro por propagação. Compare `etapa`, `pagina`, `layout`, `ferramenta`, `tipo_erro`, `mensagem` e `codigo_saida`. O evento `execucao_fim` registra o resultado consolidado.

| Código | Etapa provável / exemplo | Ação operacional |
|---|---|---|
| 0 | execucao_fim / sucesso | Conferir planilha, evidências e auditoria; não equivale a aprovação. |
| 2 | validacao_parametros / PDF omitido; validacao_entrada / PDF inexistente, assinatura inválida, acima de 50 MiB; snapshot_e_inspecao_pdf / PDF protegido; configuracao_revisoes / JSON inválido | Confirmar arquivo, hash, parâmetros, revisões e permissões. |
| 3 | validacao_dependencias ou diagnostico_dependencias / binários ou idioma faltando | Executar --diagnostico, instalar dependências, confirmar PATH e idioma. |
| 4 | snapshot_e_inspecao_pdf / PDF corrompido, acima de 50 páginas; classificacao_pagina / orientação/layout incompatível | Obter PDF original íntegro, validar adaptador; não forçar parsing. |
| 4 | ocr_pagina / falha ou timeout; interpretacao_ocr / inconsistência estrutural | Examinar página/qualidade; reproduzir com idioma validado; escalar exceção. |
| 4 | reconciliacao_e_erratas, validacao_registros / duplicação, vigência sobreposta, revisão não usada, divergência do gabarito | Conferir fonte e regra; não alterar preço para passar validação; corrigir adaptador se necessário. |
| 5 | preparacao_saida / existente, lock órfão ou concorrência; exportacao_csv/json/xlsx, manifesto_integridade / disco cheio ou permissão; promoção / falha de I/O | Verificar disco, pasta nova, volume e permissões. Confirmar ausência de processo ativo antes de limpar lock órfão. |
| 5 | próprio log indisponível ou exceção inesperada em qualquer etapa | Verificar stderr, espaço, ACL e destino --logs. Se possível reproduzir com --debug em local seguro. |
| 6 | chamada_llm / quota, HTTP, timeout, JSON truncado, evidência ou esquema inválido | Verificar logs sanitizados, conta/modelo/quota, origem e política de privacidade. Não inventar preço ou repetir automaticamente. |
| 130 | Interrupção via Ctrl+C | Verificar log e saída; repetir em novo destino. |
 
## Exemplos objetivos

Os arquivos JSONL reais no diretório `logs/` do pacote demonstram uma extração completa e uma falha por entrada inexistente. O cenário de falta de espaço, permissão negada, timeout do OCR, interrupção, escrita do próprio log e concorrência foi simulado nos testes quando necessário, sem causar danos ao sistema. 

- Se houver `etapa_erro` e `execucao_fim` com status falha, a execução não pode ser aprovada. Uma falha pós-promoção pode deixar lote completo já gravado; confira `saida_publicada`, UUID e hashes.
- Se o log não terminar em `execucao_fim`, considere tentativa inconclusiva; consulte stderr, processo, disco e auditoria.
- Se não existir log, pode ser falha antes da abertura (parâmetros, ACL, espaço, destino). O stderr é o canal restante.
- Não elimine logs durante investigação. Um arquivo por execução não substitui política de retenção, alertas e log centralizado.

## Novas etapas

- configuracao_estrategia: código 2 se modo, autorização, chave ou modelo inválidos.
- preflight_hibrido / snapshot_hibrido: entradas e dependências validadas antes de qualquer transferência.
- chamada_llm: erro HTTP/timeout/limite/resposta inválida (6); corpo remoto e chave não aparecem no log.
- validacao_resposta_ia: código 6 em contrato/evidência/moeda/página; código 4 em validação comercial/gabarito.
- fallback_acionado: evento WARNING com origem/destino e código da primeira falha. Não representa aprovação.
- estrategias_esgotadas: ambas as tentativas falharam, código final da última tentativa; nenhum lote promovido.
- manutencao_logs: simulação por padrão, erro 2 para política inválida, 5 para I/O/lock.

## Configuração .env (v4.1)

| Condição | Código | Diagnóstico |
|---|---|---|
| Arquivo explícito ausente, inacessível, acima de 64 KiB ou inválido | 2 | stderr antes de inicializar o log; nenhuma credencial é reproduzida. |
| Chave desconhecida ou repetida, formato não literal | 2 | stderr com número de linha; valores não são exibidos. |
| Modo IA não autorizado, chave ausente, modelo ou limites inválidos | 2 | etapa configuracao_estrategia, erro sanitizado no JSONL. |
| Política de retenção inválida | 2 | etapa manutencao_logs, sem executar manutenção. |

O evento configuracao_ambiente registra apenas se um arquivo .env foi carregado
diretamente pela CLI, sem valores ou credenciais. Quando Docker injeta variáveis
via --env-file, esse indicador pode ser falso (a CLI lê o ambiente do processo).

## Compatibilidade Python (v4.1.5)

| Condição | Resultado | Diagnóstico |
|---|---|---|
| Python inferior a 3.10 | 2 | Mensagem em stderr antes do início do log. |
| Python 3.10 a 3.13 | Execução permitida | Versão e status de compatibilidade no diagnóstico, auditoria e log. |
| Python 3.14 ou superior | Execução permitida com aviso | Aviso no stderr e evento WARNING compatibilidade_python no JSONL. Não sinaliza falha nem garante homologação. |

Uma dependência incompatível ainda pode causar falha real. Utilize a versão
de referência Python 3.12/Docker quando necessário.

## Configuração LLM (v4.1.5)

| Condição | Código | Diagnóstico |
|---|---|---|
| Modelo ausente, URL HTTPS inválida ou cabeçalho inválido | 2 | Etapa configuracao_estrategia, mensagem sanitizada e nenhum envio. |
| API incompatível, erro HTTP, timeout, envelope/resposta inválida | 6 | Etapa chamada_llm ou validacao_resposta_ia, detalhes sanitizados, fallback conforme modo. |

O modelo e o host autorizado são registrados, sem chave ou URL completa.

## OCR e revisões no Windows (v4.1.5)

O evento INFO `normalizacao_comparacao_ocr` registra página, codigo_produto, campo e regra aplicada. Na auditoria, confira `correcoes_visuais[].original`, `original_comparacao`, `normalizacao_ocr` e `valor`. A evidência OCR integral permanece no lote bem-sucedido. Divergência relevante mantém erro 4; não use `--sem-revisoes` para tentar aprovar valores. Compare a imagem e o manifesto associado ao hash. Se houver falha, consulte a etapa `interpretacao_ocr` e os códigos/páginas do JSONL.

### Preço OCR e evidência após falha

Evento INFO `ruido_pontuacao_ocr`: sufixo isolado de ponto ou ponto e vírgula após preço completo, sem alteração de dígitos. Evento WARNING `evidencia_ocr_falha_preservada`: arquivo `ocr_falha_<run_id>_pagina<N>.txt` no diretório de logs, página, bytes e hash SHA-256. Evento ERROR `evidencia_ocr_falha_indisponivel`: arquivo não disponível; confira permissões/espaço. Código de erro original permanece. A evidência não é lote comercial e pode existir mesmo quando outro método é selecionado. Proteger e reter/expurgar o TXT separadamente por política autorizada; ele não é comprimido ou excluído pela manutenção JSONL.

## Diagnóstico de IA e estratégias esgotadas (v4.1.5)

| Evento / situação | Significado e ação |
|---|---|
| llm_http_erro: 400 | Requisição inválida. Validar contrato, parâmetros, esquema e credencial. |
| 401 / 403 | Autenticação / permissão. Conferir conta e chave localmente. |
| 404 | Conferir identificador e endpoint. |
| 429 | Conferir quota/limites. Não repetir automaticamente. |
| 500 / 503 | Falha interna / indisponibilidade. Aguardar e investigar, só repetir manualmente. |
| ia_campo_invalido | Consultar campo, motivo, número do registro e página (quando aplicável). Não presuma nem publique valores. |
| ia_opcional_nulo_normalizado | Ausência de campo textual opcional (null explícito), sem inferência. Chaves obrigatórias ausentes e conteúdo obrigatório vazio são rejeitados. |
| estrategias_esgotadas | As duas causas aparecem no terminal e JSONL; código final conforme última estratégia. Não existe lote final aceito. |

Status/motivo remoto é registrado apenas quando pertence à lista conhecida; mensagens livres do serviço, credenciais e corpo remoto não são registrados. O operador deve proteger logs e evidências comerciais.
