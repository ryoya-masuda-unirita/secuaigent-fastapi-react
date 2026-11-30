FROM python:3.12-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /usr/local/bin/uv

# Tika のサーバー（jar）と JRE を入れる。理由・版・SHA-512 は docker/install-tika.sh に書く
# （Dockerfile と Dockerfile.dev で共通）
COPY docker/install-tika.sh /tmp/install-tika.sh
RUN sh /tmp/install-tika.sh && rm /tmp/install-tika.sh
ENV TIKA_SERVER_JAR=/opt/tika-server.jar

# uv.lock も併せてコピーし --frozen を付けることで、ロックファイルで固定した
# バージョンをそのままイメージに焼き込む（コピーしないと uv sync がその場で
# 依存を解決し直し、ロックファイルの意味がなくなる）
COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --frozen

COPY app/ ./app/

# alembic.ini / alembic/ はマイグレーション実行（CI/CDの one-off task）に必要なため含める
COPY alembic.ini ./
COPY alembic/ ./alembic/

EXPOSE 8000

# --no-sync がないと uv run が起動時に依存を再解決し、--no-dev で除外したはずの
# 開発用パッケージ（ruff/mypy 等）まで実行時にダウンロードしてしまう
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
