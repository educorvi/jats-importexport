FROM mcr.microsoft.com/devcontainers/python:3.13-trixie

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    weasyprint default-jre-headless && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*
