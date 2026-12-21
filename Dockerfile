# Docker Hub index digest, Python 3.12 slim-trixie (consultado 21/12/2026).
ARG PYTHON_BASE=python:3.12-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
FROM ${PYTHON_BASE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PRECO_OUTPUT_ROOT=/dados
# Use the Debian package repositories so security updates are installed instead
# of retaining the versions present in the pinned base image.
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-por tesseract-ocr-osd \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --no-create-home app \
    && mkdir /app /dados && chown 10001:10001 /dados \
    && dpkg-query -W > /app/pacotes-sistema.tsv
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
