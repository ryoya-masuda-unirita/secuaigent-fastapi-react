#!/bin/sh
# ファイルのテキストの取り出し（Apache Tika。移植元 `TikaService` の移植）のため、Tika の
# サーバー（jar）と JRE を、コンテナの中に入れる。移植元は Tika をサーバー本体の
# プロセスの中で使う。Python 版は、同じコンテナの中で子プロセスとして起動し、localhost で
# 呼ぶ（別のサービスにしない）。jar はビルドのときに取得し、固定した SHA-512（公式の
# .sha512 と一致を確認済み）で検証する。実行時にはダウンロードしない。
#
# server/Dockerfile（本番用）と server/Dockerfile.dev（開発用）の両方から呼ぶ。
# 版と SHA-512 をここ 1 か所で持ち、2 つのイメージで Tika がずれないようにする。
set -eu

TIKA_VERSION=3.1.0
TIKA_SHA512=e9f6df28329cb36519b748e04eb9c96db2e776f4bfafcb92a48b799e9448ee182c908eeb3e807a98f6c59af79a01e72022d7f5654764342b6d6688c288817c8e
# Dockerfile の ENV TIKA_SERVER_JAR と同じパス
TIKA_SERVER_JAR=/opt/tika-server.jar

apt-get update
apt-get install -y --no-install-recommends default-jre-headless curl ca-certificates
curl -fsSL -o "${TIKA_SERVER_JAR}" \
    "https://archive.apache.org/dist/tika/${TIKA_VERSION}/tika-server-standard-${TIKA_VERSION}.jar"
echo "${TIKA_SHA512}  ${TIKA_SERVER_JAR}" | sha512sum -c -
# curl は jar の取得にだけ使うため消す（JRE と ca-certificates は実行時に要る）
apt-get purge -y --auto-remove curl
rm -rf /var/lib/apt/lists/*
