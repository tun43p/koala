FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS base

FROM base AS fetch
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends curl unzip
WORKDIR /dl
COPY tools.sha256 .
# Versions and checksums are pinned in tools.sha256: the build fails if a
# binary changed.
RUN set -eu; \
    arch="${TARGETARCH:-$(dpkg --print-architecture)}"; \
    grep "_linux_${arch}\." tools.sha256 > sums; \
    while read -r _ file; do \
      name="${file%%_*}"; rest="${file#*_}"; version="${rest%%_*}"; \
      case "$name" in ffuf) org=ffuf ;; *) org=projectdiscovery ;; esac; \
      curl -fsSLO "https://github.com/$org/$name/releases/download/v$version/$file"; \
    done < sums; \
    sha256sum -c sums; \
    mkdir /out; \
    for z in *.zip; do unzip -qo "$z" -d /out; done; \
    for t in *.tar.gz; do tar xzf "$t" -C /out; done

FROM base
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /usr/local/bin/uv
COPY --from=fetch /out/subfinder /out/httpx /out/katana /out/ffuf /usr/local/bin/
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
# uv.lock pins every Python dependency with its hashes.
RUN uv sync --locked --no-dev
COPY src ./src
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app/src PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "-m", "koala.cli"]
