# Registro histórico da verificação externa (21/12/2026)

Resumo dos logs e resultados fornecidos pelo operador; sem chave, endpoint, nome do modelo ou resposta bruta. Não é execução desta versão, nem homologação de uma planilha real.

- Windows / Python 3.15.3: operador reportou 126 testes aprovados na v4.1.4.
- PDF sintético de uma página (1.442 bytes). Modo IA primeiro.
- Teste 1: HTTP 400. Após retirar maxItems do esquema apenas em memória, teste 2: HTTP 503.
- Teste 3: chamada_llm etapa_fim sucesso, duração 1.444,14 ms. 990 tokens de entrada, 336 de saída, 1.326 totais; validacao_resposta_ia rejeitou campo ausente/formato/tamanho inválido.
- Fallback local recusou layout desconhecido; estratégias esgotadas; código 4, saída não promovida.
- Teste real completo com v4.1.5 pendente. O campo exato da falha histórica não pode ser determinado sem diagnóstico adicional. Causa do HTTP 400 não comprovada isoladamente.
