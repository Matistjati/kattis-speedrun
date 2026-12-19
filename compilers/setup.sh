#!/usr/bin/env bash
# Gets the container images backend/model/compile_check.py compiles in, the same
# versions as https://open.kattis.com/languages. Skips what is already there.
# Without an image, that language just isn't checked before it goes to Kattis.
cd "$(dirname "$0")"
failed=0
for image in gcc:15.2.0 pypy:3.11-slim rust:1.96.1-slim eclipse-temurin:25-jdk node:24-alpine \
             perl:5.40-slim ruby:4.0-slim php:8.5.4-cli-alpine bash:5.3 haskell:9.10-slim-bookworm; do
    docker image inspect "$image" >/dev/null 2>&1 || docker pull -q "$image" || failed=1
done
for name in gcc go kotlin csharp; do
    docker image inspect "speedrun-$name" >/dev/null 2>&1 || docker build -q -t "speedrun-$name" "$name" || failed=1
done
exit $failed
