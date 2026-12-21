# Matriz de rastreabilidade e critérios de aceite — v4.0.0

| ID | Requisito / risco | Evidência automatizada | Critério |
|---|---|---|---|
| RF01 | Extração do PDF recebido | test_all_105_prices_and_keys, test_real_success_log_and_run_id | 105 registros temporais, 104 variações, 101 preços; chaves e preços iguais ao gabarito. |
| RF02 | Promoções, erratas, indisponibilidade | test_critical_rules, test_future_original_price_fix, test_bad_status_price_blocked | Vigências e preços originais preservados; não inventar preço. |
| RF03 | Validação comercial e consistência | test_duplicate_blocked, test_overlap_blocked, test_invalid_date_blocked, test_price_formats_and_bounds | Duplicidade, sobreposição, datas e valores inválidos bloqueiam. |
| RF04 | Exportar e conferir | test_csv_json_xlsx_and_manifest, test_routing_and_audit, test_real_success_log_and_run_id | Arquivos completos, evidências, hash, UUID, campos de revisão. |
| RF05 | Revisão visual restrita | test_invalid_json, test_revision_wrong_pdf_hash, test_revision_unexpected_original, test_revision_unused, test_revision_rejects_price_override | Revisão vinculada ao documento e valor; preço não sobrescrito. |
| RF06 | OCR e qualidade | test_ocr_missing_grade, test_ocr_grade_position_is_not_hardcoded, test_ocr_unexpected_price, test_ocr_plausible_incorrect_price_blocked_by_fixture, test_price_reference_rejects_wrong_key_and_price | Inconsistência bloqueia. Preço sintaticamente válido mas errado bloqueia na amostra conhecida. |
| RF07 | Layout desconhecido | test_real_pdf_unknown_layout_cli, test_unknown_layout_page, test_rotated_pdf_real | Rejeitar formato incompatível, não inventar campos. |
| RNF01 | Ambiente e dependências | test_missing_tools, test_missing_ocr_language, test_cli_diagnostic_exit, test_external_timeout, test_external_nonzero | Identificar ausência/falha/timeout, com códigos e etapa. |
| RNF02 | Entrada inválida | test_missing_pdf, test_invalid_pdf_signature, test_corrupt_pdf_cli, test_password_protected_pdf_real, test_cli_friendly_invalid_file, test_oversize_input_limit, test_actual_pdf_exceeds_page_limit | Bloquear arquivo ausente, inválido, protegido ou acima dos limites. |
| RNF03 | Integridade e publicação local | test_atomic_failure_leaves_no_partial_lot, test_cli_existing_output_is_not_overwritten, test_concurrent_same_destination, test_disk_full_during_export_logs_step_and_rolls_back, test_permission_failure_during_export, test_interruption_cleans_temp_and_persists_log | Não sobrescrever, não promover lote parcial, preservar log/limpar estágio quando possível. |
| RNF04 | Segurança da planilha | test_literal_xlsx_and_csv_injection, test_csv_invisible_prefix | Dados em células literais; neutralizar prefixos de fórmula no CSV. |
| RNF05 | Logs estruturados e correlação | test_real_success_log_and_run_id, test_missing_input_keeps_failure_log, test_separate_log_per_execution, test_ocr_timeout_log_has_page_and_tool, test_unexpected_exception_logged_at_stage, test_debug_traceback_persisted_before_raise | UUID, etapa, página/ferramenta, duração, evento de erro e encerramento. |
| RNF06 | Falha da observabilidade | test_logs_cannot_be_inside_final_output, test_log_permission_denied_fails_before_extraction, test_log_write_failure_blocks_output | Log separado; sem confirmação de sucesso se log falhar. |
| RNF07 | Caminhos e volume | test_paths_with_spaces_and_accents, test_5000_synthetic_rows_validation, test_actual_pdf_exceeds_page_limit, test_oversize_input_limit | Caminhos com Unicode; validação de 5 mil linhas; limites de entrada. |
| RNF08 | Cobertura e reprodutibilidade | medir_cobertura.py, cobertura/relatorio_cobertura.json, testes.txt | Relatório real de linhas e testes. Branch coverage quando coverage.py estiver disponível. |
| RNF09 | Container não root e Windows | Dockerfile, validar_docker.ps1 | Build, UID não root, suite, volume e extração pelo Docker Desktop. **Pendente nesta estação.** |

## Limites do aceite

- Testes reais: PDF de referência e fixtures protegida, rotacionada e com 51 páginas. Falhas de permissão, disco, ferramentas e interrupção são injeções controladas, não incidentes reais.
- Métrica de cobertura de linhas não cobre todos os caminhos, nem mede a precisão OCR de outros fornecedores. O backend coverage.py (ramificações/HTML) está preparado, ainda não executado neste ambiente.
- O teste de 5.000 linhas é de validação em memória; não demonstra processamento de milhares de páginas, SLA, tolerância a falhas distribuídas ou uso concorrente além do lock local.
- Logs por execução evitam arquivo compartilhado; manutenção opt-in implementada na v4. Agendamento de retenção e política corporativa, autenticação de revisão, observabilidade central/alertas, integração ERP e homologação multi-fornecedor são evoluções de produção.
- A v4 implementa IA opt-in. A chamada ao provedor real permanece pendente; testes de integração usam HTTP simulado. Cada linha IA permanece prioritária e pendente.

## Requisitos e testes adicionados na v4

| ID | Requisito | Evidência / aceite |
|---|---|---|
| RF08 | Estratégia local padrão | test_key_alone_never_activates_network, test_local_override_even_when_environment_ia. Chave isolada não ativa rede. |
| RF09 | Autorização e configuração | test_explicit_ia_requires_authorization, test_explicit_ia_requires_key, test_invalid_model_id_rejected. Código 2 antes de transferência. |
| RF10 | Local primeiro | test_local_first_success_never_calls_ai, test_local_first_fallback_real_pdf_simulated_http. Só aciona IA em falha elegível. |
| RF11 | IA primeiro | test_ai_first_success_does_not_call_local, test_ai_first_429_falls_back_to_real_local, test_both_fail_no_output. Fallback sem lote parcial. |
| RF12 | Validação de resposta e evidência | test_fake_price_and_forged_evidence_block, test_missing_page_count_blocks, test_duplicate_rows_block, test_invalid_date_blocks, test_wrong_status_blocks, test_hallucinated_product_blocks, test_implicit_missing_code_is_not_invented, test_known_fixture_rejects_incomplete_keys_even_with_valid_evidence. |
| RF13 | Não enviar entrada insegura | test_invalid_input_never_sends, test_protected_input_never_sends, test_unexpected_local_failure_does_not_send, test_no_explicit_revisions_with_ai. |
| RF14 | Moeda explícita | test_unconfirmed_currency_blocks, test_missing_brl_in_pdf_blocks. |
| RNF10 | Transporte JSON/HTTPS | test_truncated_response_blocks, test_malformed_json_blocks, test_duplicate_json_keys_blocks, test_http_timeout_is_sanitized, test_pdf_limit_before_api, test_ai_page_cap_does_not_call_provider, test_redirect_refused. |
| RNF11 | Diagnóstico e compatibilidade | test_diagnostic_default_output_root, test_native_python_guard; Docker v4 ainda pendente. |
| RNF12 | Retenção configurável | RetentionTests e test_maintenance_cli_dry_run. Não remover log ativo; controle opt-in. |
| RNF13 | CI/scans e dependências | quality workflow, requirements-quality.txt, Dockerfile pinado; execução externa pendente. |
| RNF14 | Homologação LLM real | validar_ia.ps1 exige conta, chave e consentimento; pendente. |

Medição v4: 93/93 testes, 91,94% de linhas via tracing. Branch coverage
e testes do provedor real não foram executados.

## Requisitos adicionados na v4.1

| ID | Requisito | Evidência / aceite |
|---|---|---|
| RNF15 | Configuração privada | test_template_is_valid_and_safe, test_auto_load_project_dotenv_without_mutating_environment, test_sem_env_ignores_existing_file. |
| RNF16 | Precedência determinística | test_process_env_wins_and_empty_key_does_not_fall_back, test_cli_overrides_file_and_forces_local. |
| RNF17 | Validação e erros sem segredos | test_invalid_lines_fail_without_leaking_value, test_cli_env_file_errors_are_sanitized, test_large_and_non_utf8_file_rejected, test_missing_default_is_optional_explicit_missing_fails. |
| RNF18 | Opt-in preservado | test_key_only_does_not_enable_ai, test_authorization_required_despite_key_in_file. |
| RNF19 | Configuração operacional | test_bounds_for_timeout_and_tokens, test_timeout_and_token_config_used_in_http_mock, test_dotenv_paths_and_maintenance_policy, test_literal_bom_crlf_and_internal_spaces. |
| RNF20 | Credenciais não propagadas/exibidas | test_diagnostic_reads_dotenv_and_omits_key, test_subprocess_does_not_receive_api_credentials; validação Docker pendente. |

Medição v4.1: **92,32% de cobertura de linhas (1.394/1.510), 110/110 testes aprovados**.

## Requisitos adicionados na v4.1.1

| ID | Requisito | Evidência / aceite |
|---|---|---|
| RNF21 | Compatibilidade sem limite superior | test_native_python_guard, test_native_python_expected_range_has_no_warning, test_native_python_future_versions_warn_and_continue. |
| RNF22 | Continuidade e observabilidade | test_native_python_future_version_extraction_audit; simula versão 3.15 e processa o PDF original com 105 registros, aviso e auditoria. |
| RNF23 | Verificação em outras versões reais | Matriz de CI runtime 3.10 a 3.15; execução externa pendente. |

Medição v4.1.1: **92,39% de cobertura de linhas (1.408/1.524), 113/113 testes aprovados em Python 3.12.16**. Validação adicional: 113/113 testes aprovados no Python 3.13.5 em Linux, utilizando cópia isolada da distribuição XlsxWriter 3.3.5 (wheel Python puro). Não houve instalação via pip nesse interpretador. Cobertura medida apenas no Python 3.12.16.

## Requisitos adicionados na v4.1.2

| ID | Requisito | Evidência / aceite |
|---|---|---|
| RNF24 | Seleção de modelo e endpoint por configuração | test_custom_model_endpoint_and_bearer. Identificador arbitrário codificado no caminho, host auditado e credencial em header. |
| RNF25 | Validação de endpoint e autenticação | test_custom_endpoint_invalid_blocks_and_logs, test_missing_model_or_invalid_header_blocks_network. Erro 2 antes do envio; evento de etapa. |
| RNF26 | Contrato REST desacoplado | llm.py, test_local_first_fallback_real_pdf_simulated_http. Um contrato de referência com adaptação localizada quando necessário. |

Medição v4.1.2: 92,54% de cobertura de linhas (1.438/1.554), 116/116 testes aprovados em Python 3.12.16; Python 3.13.5: 116/116.

## Requisitos adicionados na v4.1.3

| ID | Requisito | Evidência / aceite |
|---|---|---|
| RNF27 | Tolerância restrita a ruído visual no OCR | test_revision_ocr_equivalent_variants_keep_original; test_ocr_windows_reported_line_and_log. |
| RNF28 | Preservar evidência e impedir divergência semântica | test_revision_ocr_does_not_hide_semantic_difference; test_revision_normalization_is_scoped_to_manifest; original e original_comparacao auditáveis. |
| RNF29 | Reconciliar 105 registros com OCR variante | test_windows_ocr_variant_full_pipeline, comparação dos preços, produtos e gabarito completo; teste nativo Windows pendente. |

Medição v4.1.3: 92,59% de linhas (1.449/1.565), 121/121 testes em Python 3.12.16 e 121/121 em Python 3.13.5 (Linux).

## Requisitos adicionados na v4.1.4

| ID | Requisito | Evidência / aceite |
|---|---|---|
| RNF30 | Captura integral real do OCR Windows | fixtures/ocr_windows_pagina5.txt; test_complete_windows_ocr_fixture_without_external_tools; test_full_captured_windows_ocr_reconciles_all_105. |
| RNF31 | Normalização limitada de pontuação isolada sem aceitar preços ambíguos | test_ocr_punctuation_never_hides_invalid_or_multiple_prices; evento ruido_pontuacao_ocr. |
| RNF32 | Preservação de OCR após falha local, com integridade e rastreabilidade | test_ocr_failure_preserves_original_bytes_and_hash; test_ocr_evidence_write_failure_keeps_original_error; test_ocr_plausible_incorrect_price_blocked_by_fixture. |

Medição v4.1.4: 92,65% de linhas (1.488/1.606), 126/126 em Python 3.12.16 e 126/126 em Python 3.13.5 (Linux).

## Regressões adicionais v4.1.5

| Controle | Testes |
|---|---|
| Esquema simplificado, enum e limite local | test_schema_simplified_and_local_row_limit_preserved |
| Ausência opcional sem relaxar obrigatórios | test_null_optional_strings_are_absence, test_invalid_required_field_has_context_without_value, test_missing_optional_key_still_rejected, test_wrong_optional_type_not_coerced |
| Diagnóstico de campo sem conteúdo | test_field_rejections_without_value |
| Categorias HTTP e sanitização | test_http_error_categories_and_safe_remote_codes, test_remote_error_body_limits_and_malformed |
| Falha dupla e uma chamada | test_http_503_both_strategies_terminal_and_log |

Medição v4.1.5: 92,94% de linhas (1.567/1.686), 135/135 testes em Python 3.12.16 e 135/135 em Python 3.13.5 (Linux).
