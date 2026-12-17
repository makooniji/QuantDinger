# QuantDinger Backend API Dockerfile
# BASE_IMAGE can be overridden from docker-compose (e.g. IMAGE_PREFIX for mirror pulls).
ARG BASE_IMAGE=python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
FROM ${BASE_IMAGE}

# BUILD_REGION switches apt/PyPI sources:
#   global  -> use Debian/PyPI official directly, skip Aliyun entirely (default)
#   cn      -> Aliyun mirrors first, fall back to official on failure
ARG BUILD_REGION=global
ARG APP_VERSION=""
ARG GIT_TAG=""

WORKDIR /app

# Apt: when BUILD_REGION=cn, try Aliyun Debian mirror first (typical win in mainland) and
# restore official on failure. Otherwise go straight to official sources so overseas
# builders (e.g. GitHub-hosted runners) don't waste time hitting cn mirrors.
RUN set -eux; \
    APT_TIMEOUT='Acquire::http::Timeout=35'; \
    if [ "$BUILD_REGION" = "cn" ]; then \
      if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
        cp /etc/apt/sources.list.d/debian.sources /tmp/debian.sources.bak; \
        sed -i -E \
          's|https?://deb.debian.org|https://mirrors.aliyun.com|g; s|https?://security.debian.org|https://mirrors.aliyun.com|g' \
          /etc/apt/sources.list.d/debian.sources; \
        if ! apt-get -o "$APT_TIMEOUT" -o Acquire::https::Timeout=35 update; then \
          cp /tmp/debian.sources.bak /etc/apt/sources.list.d/debian.sources; \
          sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
          apt-get -o "$APT_TIMEOUT" update; \
        fi; \
      else \
        sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
        apt-get -o "$APT_TIMEOUT" update; \
      fi; \
    else \
      apt-get -o "$APT_TIMEOUT" update; \
    fi; \
    apt-get install -y --no-install-recommends --fix-missing \
      ca-certificates \
      curl \
      build-essential \
      python3-dev \
      libffi-dev \
      libssl-dev \
      fonts-noto-core \
      fonts-noto-cjk \
      gosu \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements.lock ./

# Pip: when BUILD_REGION=cn, try Aliyun PyPI first; on any failure retry default index.
# Otherwise install from PyPI official directly.
RUN set -eux; \
    if [ "$BUILD_REGION" = "cn" ]; then \
      python -m pip install --no-cache-dir --timeout 180 --retries 5 --upgrade \
          -i https://mirrors.aliyun.com/pypi/simple/ \
          "pip>=26.1.2,<27"; \
      pip install --no-cache-dir --prefer-binary --timeout 180 \
          -i https://mirrors.aliyun.com/pypi/simple/ \
          --no-deps \
          -r requirements.lock \
        || pip install --no-cache-dir --prefer-binary --timeout 180 --no-deps -r requirements.lock; \
    else \
      python -m pip install --no-cache-dir --timeout 180 --retries 5 --upgrade "pip>=26.1.2,<27"; \
      pip install --no-cache-dir --prefer-binary --timeout 180 --no-deps -r requirements.lock; \
    fi; \
    python -m pip check; \
    apt-get purge -y --auto-remove build-essential python3-dev libffi-dev libssl-dev; \
    rm -rf /var/lib/apt/lists/*

# Refresh runtime security updates independently of the expensive Python layer.
# Bump this value (or override the build arg) for each security rebuild.
ARG OS_PATCH_LEVEL=2026-12-07
RUN set -eux; \
    echo "OS patch level: ${OS_PATCH_LEVEL}"; \
    apt-get update; \
    apt-get upgrade -y --no-install-recommends; \
    rm -rf /var/lib/apt/lists/*

# Only the optional agents worker image carries the Claude CLI (pinned and checksum-verified).
ARG CLAUDE_CLI=""
RUN set -eux; \
    if [ -n "$CLAUDE_CLI" ]; then \
      VERSION=2.1.345; \
      case "$(dpkg --print-architecture)" in \
        arm64) ARCH=arm64; SHA=e6685d4edc1ea4371505f7f1991eb8f679e150d71a408853984ff2c36313c0fa1724c3fad8593982a3dd79ea352e5a5019d6742f5d6a8263ef2ad5d048aad7e6 ;; \
        amd64) ARCH=x64; SHA=1dc7c95eff44ee9ab573ebd3e7f81e4e4113afcccefaa73106e4716c9cb8a9df85a28fae34f3ecf8a528ca7df5b9bcbdc5626ef7e63c32b110383fc07e7cde06 ;; \
        *) echo "The Claude CLI has no build for this architecture" >&2; exit 1 ;; \
      esac; \
      curl -fsSL --retry 3 -o /tmp/claude.tgz "https://registry.npmjs.org/@anthropic-ai/claude-code-linux-$ARCH/-/claude-code-linux-$ARCH-$VERSION.tgz"; \
      echo "$SHA  /tmp/claude.tgz" | sha512sum -c -; \
      tar -xzf /tmp/claude.tgz -C /usr/local/bin --strip-components=1 package/claude; \
      chown root:root /usr/local/bin/claude; \
      chmod 755 /usr/local/bin/claude; \
      rm /tmp/claude.tgz; \
    fi

COPY . .

RUN groupadd --gid 10001 quantdinger \
    && useradd --uid 10001 --gid quantdinger --create-home --shell /usr/sbin/nologin quantdinger

RUN printf '%s\n' "$APP_VERSION" > /app/BUILD_VERSION \
    && printf '%s\n' "$GIT_TAG" > /app/BUILD_GIT_TAG

COPY docker-entrypoint.sh /usr/local/bin/
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

RUN mkdir -p logs data/memory \
    && chown -R quantdinger:quantdinger /app/logs /app/data

EXPOSE 5000

ENV PYTHONUNBUFFERED=1
ENV PYTHON_API_HOST=0.0.0.0
ENV PYTHON_API_PORT=5000
ENV HOME=/home/quantdinger

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["gunicorn", "-c", "gunicorn_config.py", "run:app"]
