# App image: FastAPI + MCP server + Streamlit. The LLM runs elsewhere
# (an Ollama container, see docker-compose.yml, or a cloud API).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    T2S_HOME=/app

WORKDIR /app

# Dependencies first, so code changes don't reinstall everything.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e .

COPY config ./config
COPY golden ./golden
COPY evals ./evals
COPY scripts ./scripts
COPY docker ./docker

# TPC-H is not in git: generate it at build time (about a minute).
RUN python scripts/make_tpch.py && sed -i "s/\r$//" docker/*.sh && chmod +x docker/*.sh

# A non-root user. Data is read-only anyway; only metrics/ and reports/ are written.
RUN useradd --create-home app && mkdir -p metrics reports && chown -R app /app/metrics /app/reports
USER app

ENV API_HOST=0.0.0.0 API_PORT=8000 MCP_HOST=0.0.0.0 MCP_PORT=8765 \
    UI_API_URL=http://127.0.0.1:8000 \
    LLM_PROVIDER=ollama LLM_MODEL=qwen2.5-coder:7b LLM_BASE_URL=http://ollama:11434

EXPOSE 8000 8501 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["/app/docker/start.sh"]
