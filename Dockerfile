# Sparrow: un único contenedor con PostgreSQL 17, API (uvicorn) y worker bajo s6-overlay.
ARG PG_MAJOR=17
# Registro de las imágenes base (p. ej. mirror.gcr.io/library si Docker Hub limita)
ARG REGISTRO=docker.io/library

# ---- GUI (opcional: solo si existe web/) ----
FROM ${REGISTRO}/node:22-slim AS web
WORKDIR /src
COPY . .
RUN mkdir -p /out && if [ -f web/package.json ]; then \
      cd web && (npm ci || npm install) && npm run build && cp -r build/. /out/ ; \
    else echo "sin web/, se omite la GUI"; fi

# ---- Python: dependencias en un venv ----
FROM ${REGISTRO}/python:3.13-slim-trixie AS py
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY backend/pyproject.toml /src/backend/pyproject.toml
COPY backend/sparrow /src/backend/sparrow
RUN /opt/venv/bin/pip install /src/backend

# ---- Imagen final ----
FROM ${REGISTRO}/postgres:${PG_MAJOR}-trixie
ARG S6_VERSION=3.2.1.0
ARG TARGETARCH

# Python 3.13 del stage oficial (misma base Debian trixie)
COPY --from=py /usr/local/bin/python3.13 /usr/local/bin/
COPY --from=py /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=py /usr/local/lib/libpython3.13.so* /usr/local/lib/
COPY --from=py /opt/venv /opt/venv
RUN ln -sf /usr/local/bin/python3.13 /usr/local/bin/python3 && ln -sf /usr/local/bin/python3.13 /usr/local/bin/python \
    && ldconfig && /opt/venv/bin/python -c "import ssl, sqlite3, sparrow; print('python ok')"

# s6-overlay
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_VERSION}/s6-overlay-noarch.tar.xz /tmp/
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_VERSION}/s6-overlay-x86_64.tar.xz /tmp/
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_VERSION}/s6-overlay-aarch64.tar.xz /tmp/
RUN tar -C / -Jxpf /tmp/s6-overlay-noarch.tar.xz \
    && case "${TARGETARCH:-amd64}" in arm64) a=aarch64;; *) a=x86_64;; esac \
    && tar -C / -Jxpf /tmp/s6-overlay-$a.tar.xz && rm /tmp/s6-overlay-*.tar.xz

# ffprobe: subtitulos.buscar sondea el audio y los subtítulos de cada fichero importado.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* && ffprobe -version | head -n1

RUN groupadd -g 1000 sparrow && useradd -u 1000 -g sparrow -G postgres -M -d /app -s /usr/sbin/nologin sparrow

COPY docker/s6-rc.d /etc/s6-overlay/s6-rc.d
COPY docker/scripts /etc/s6-overlay/scripts
COPY backend /app/backend
COPY --from=web /out /app/web

# SPARROW_BD_URL, si no se indica, lo pone init-datos (Postgres interno por socket).
# Las variables ECOARR_* de instalaciones anteriores siguen valiendo.
ENV PATH="/opt/venv/bin:/command:$PATH" \
    PYTHONUNBUFFERED=1 \
    S6_CMD_WAIT_FOR_SERVICES_MAXTIME=0 \
    S6_BEHAVIOUR_IF_STAGE2_FAILS=2 \
    S6_KEEP_ENV=1

LABEL org.opencontainers.image.title="Sparrow" \
      org.opencontainers.image.description="Peticiones, indexadores, descargas, biblioteca y subtítulos en un solo contenedor" \
      org.opencontainers.image.source="https://github.com/kr0n7/arr"

VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/sistema/salud', timeout=4)" || exit 1
ENTRYPOINT ["/init"]
CMD []
