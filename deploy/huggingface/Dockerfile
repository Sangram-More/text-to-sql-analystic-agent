# All-in-one image for a free Hugging Face Space (Docker SDK, one public port: 7860).
# Runs Ollama + API + MCP + Streamlit behind nginx. Built from the project root:
#   docker build -f deploy/huggingface/Dockerfile -t t2s-space .
# Start from the official Ollama image (Ubuntu) and add Python + nginx to it.
FROM ollama/ollama:latest

ARG OLLAMA_MODEL=qwen2.5-coder:1.5b

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-pip nginx curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# Hugging Face runs the container as user 1000.
RUN (userdel -r ubuntu 2>/dev/null || true) && useradd -m -u 1000 user
ENV HOME=/home/user PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 T2S_HOME=/app \
    OLLAMA_MODELS=/home/user/.ollama/models OLLAMA_HOST=127.0.0.1:11434
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e .
COPY config ./config
COPY golden ./golden
COPY evals ./evals
COPY scripts ./scripts
COPY deploy/huggingface/nginx.conf deploy/huggingface/start.sh ./deploy/huggingface/
RUN python scripts/make_tpch.py \
    && sed -i "s/\r$//" deploy/huggingface/start.sh && chmod +x deploy/huggingface/start.sh \
    && mkdir -p metrics reports && chown -R user /app/metrics /app/reports

USER user
# Bake the model into the image so the Space starts without a download.
RUN (ollama serve > /tmp/ollama.log 2>&1 &) && sleep 5 && ollama pull "$OLLAMA_MODEL"

ENV LLM_PROVIDER=ollama LLM_MODEL=${OLLAMA_MODEL} LLM_BASE_URL=http://127.0.0.1:11434 \
    OLLAMA_NUM_CTX=8192 UI_API_URL=http://127.0.0.1:8000 RATE_LIMIT_PER_MINUTE=10 \
    DEFAULT_DB=tpch

EXPOSE 7860
ENTRYPOINT []
CMD ["/app/deploy/huggingface/start.sh"]
