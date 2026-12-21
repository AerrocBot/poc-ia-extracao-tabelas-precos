# Base Alpine: validar compatibilidade OCR e regressão no CI antes do merge.
ARG PYTHON_BASE=python:3.12-alpine
FROM ${PYTHON_BASE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PRECO_OUTPUT_ROOT=/dados
RUN apk upgrade --no-cache \
    && apk add --no-cache poppler-utils tesseract-ocr tesseract-ocr-data-eng tesseract-ocr-data-por tesseract-ocr-data-osd \
    && addgroup -g 10001 app && adduser -D -H -u 10001 -G app app \
    && mkdir /app /dados && chown 10001:10001 /dados \
    && apk info -v > /app/pacotes-sistema.tsv
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
ARG INSTALL_DEV=0
RUN if [ "$INSTALL_DEV" = "1" ]; then pip install --no-cache-dir -r requirements-dev.txt; else pip install --no-cache-dir -r requirements.txt; fi
COPY price_extractor/ price_extractor/
COPY fixtures/ fixtures/
COPY .env.example extrair.py revisoes_visuais.json Case_IA_Tabela_de_Precos_Exemplo.pdf test_extrair.py test_operacao.py test_hibrido.py test_settings.py gabarito.py medir_cobertura.py medir_desempenho.py verificar_usuario.py ./
USER 10001:10001
ENTRYPOINT ["python", "/app/extrair.py"]
CMD ["/app/Case_IA_Tabela_de_Precos_Exemplo.pdf", "--saida", "/dados/resultado", "--logs", "/dados/logs"]
