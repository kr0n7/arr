# syntax=docker/dockerfile:1.7-labs
# Sparrow: un único contenedor con PostgreSQL 17, API (uvicorn) y worker bajo s6-overlay.
# Multi-arquitectura (linux/amd64, linux/arm64):
#   docker buildx build --platform linux/amd64,linux/arm64 -t sparrow .
ARG PG_MAJOR=17
# Registro de las imágenes base (p. ej. mirror.gcr.io/library si Docker Hub limita)
ARG REGISTRO=docker.io/library
ARG S6_VERSION=3.2.1.0

# ---- GUI: estática, se compila una vez en la arquitectura del builder ----
FROM --platform=$BUILDPLATFORM ${REGISTRO}/node:22-slim AS web
WORKDIR /src
COPY web/ ./web/
RUN mkdir -p /out && if [ -f web/package.json ]; then \
      cd web && (npm ci --no-audit --no-fund || npm install --no-audit --no-fund) \
      && npm run build && cp -r build/. /out/ ; \
    else echo "sin web/, se omite la GUI"; fi

# ---- Python: dependencias en un venv (primero las dependencias, para cachearlas) ----
FROM ${REGISTRO}/python:3.13-slim-trixie AS py
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY backend/pyproject.toml /src/backend/pyproject.toml
RUN mkdir -p /src/backend/sparrow && touch /src/backend/sparrow/__init__.py \
    && /opt/venv/bin/pip install /src/backend && /opt/venv/bin/pip uninstall -y sparrow
COPY backend/sparrow /src/backend/sparrow
# Fuera los restos de la instalación del stub: si queda build/ con el
# __init__.py vacío, setuptools lo cree más nuevo que el real y no lo recopia.
RUN rm -rf /src/backend/build /src/backend/sparrow.egg-info \
    && /opt/venv/bin/pip install --no-deps /src/backend \
    && /opt/venv/bin/pip uninstall -y pip

# ---- s6-overlay: solo el binario de la arquitectura de destino, con checksum ----
FROM scratch AS s6-amd64
ARG S6_VERSION
ADD --checksum=sha256:8bcbc2cada58426f976b159dcc4e06cbb1454d5f39252b3bb0c778ccf71c9435 \
    https://github.com/just-containers/s6-overlay/releases/download/v${S6_VERSION}/s6-overlay-x86_64.tar.xz /s6-arch.tar.xz
FROM scratch AS s6-arm64
ARG S6_VERSION
ADD --checksum=sha256:c8fd6b1f0380d399422fc986a1e6799f6a287e2cfa24813ad0b6a4fb4fa755cc \
    https://github.com/just-containers/s6-overlay/releases/download/v${S6_VERSION}/s6-overlay-aarch64.tar.xz /s6-arch.tar.xz
FROM s6-${TARGETARCH} AS s6
ARG S6_VERSION
ADD --checksum=sha256:42e038a9a00fc0fef70bf0bc42f625a9c14f8ecdfe77d4ad93281edf717e10c5 \
    https://github.com/just-containers/s6-overlay/releases/download/v${S6_VERSION}/s6-overlay-noarch.tar.xz /s6-noarch.tar.xz

# ---- Imagen final ----
FROM ${REGISTRO}/postgres:${PG_MAJOR}-trixie
ARG VERSION=dev
ARG REVISION=

# ffprobe (subtitulos.buscar sondea audio y subtítulos) y xz para desempaquetar s6.
# Una sola capa: ni listas de apt ni documentación en la imagen.
RUN --mount=type=bind,from=s6,target=/tmp/s6 \
    apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg xz-utils \
    && tar -C / -Jxpf /tmp/s6/s6-noarch.tar.xz && tar -C / -Jxpf /tmp/s6/s6-arch.tar.xz \
    && apt-get purge -y --auto-remove xz-utils \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/* /usr/share/info/* \
    && ffprobe -version | head -n1

# Python 3.13 del stage oficial (misma base Debian trixie)
COPY --from=py /usr/local/bin/python3.13 /usr/local/bin/
COPY --from=py /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=py /usr/local/lib/libpython3.13.so* /usr/local/lib/
COPY --from=py /opt/venv /opt/venv
RUN ln -sf /usr/local/bin/python3.13 /usr/local/bin/python3 && ln -sf /usr/local/bin/python3.13 /usr/local/bin/python \
    && ldconfig && /opt/venv/bin/python -c "import ssl, sqlite3, sparrow; print('python ok')" \
    && groupadd -g 1000 sparrow && useradd -u 1000 -g sparrow -G postgres -M -d /app -s /usr/sbin/nologin sparrow

COPY docker/s6-rc.d /etc/s6-overlay/s6-rc.d
COPY docker/scripts /etc/s6-overlay/scripts
# El paquete ya está en el venv; aquí solo lo que Alembic lee del disco.
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/migrations /app/backend/migrations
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
      org.opencontainers.image.source="https://github.com/kr0n7/arr" \
      org.opencontainers.image.url="https://github.com/kr0n7/arr" \
      org.opencontainers.image.documentation="https://github.com/kr0n7/arr/blob/HEAD/docs/INSTALACION.md" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --start-period=90s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/v1/sistema/salud' % os.environ.get('SPARROW_PUERTO','8080'), timeout=4)" || exit 1
ENTRYPOINT ["/init"]
CMD []
