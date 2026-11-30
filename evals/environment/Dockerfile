FROM python:3.12-slim

RUN apt-get -o Acquire::Retries=3 update && \
    apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
      bash ca-certificates curl file git jq procps ripgrep && \
    rm -rf /var/lib/apt/lists/*
