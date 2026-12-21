# Docker Hub index digest, Python 3.12.16 slim-bookworm (consultado 21/12/2026).
ARG PYTHON_BASE=python:3.12.16-slim-bookworm@sha256:98cf8a2fa29362c1e5e12f3dd2f8c664a983f97a1cb73b6f068ce8c10ff80fc2
FROM ${PYTHON_BASE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PRECO_OUTPUT_ROOT=/dados
# Pacotes diretos fixados nas versões Debian Bookworm; transitivas registradas.
# Atualize conscientemente args quando uma atualização de segurança estiver disponível.
ARG POPPLER_VERSION=22.12.0-2+deb12u3
ARG TESSERACT_VERSION=5.3.0-2
ARG TESSERACT_LANG_VERSION=1:4.1.0-2
RUN apt-get update \
    && apt-get install -y --no-install-recommends "poppler-utils=${POPPLER_VERSION}" "tesseract-ocr=${TESSERACT_VERSION}" "tesseract-ocr-eng=${TESSERACT_LANG_VERSION}" "tesseract-ocr-por=${TESSERACT_LANG_VERSION}" "tesseract-ocr-osd=${TESSERACT_LANG_VERSION}" \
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
