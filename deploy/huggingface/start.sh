#!/bin/bash
# Start order: Ollama, API, MCP (if MCP_API_KEY is set), Streamlit, then nginx in front.
set -e
cd /app

ollama serve > /tmp/ollama.log 2>&1 &
for i in $(seq 1 30); do curl -sf http://127.0.0.1:11434/api/tags > /dev/null && break; sleep 1; done
ollama list | grep -q "^${LLM_MODEL}" || ollama pull "$LLM_MODEL"

uvicorn t2s.api.main:app --host 127.0.0.1 --port 8000 --root-path /api --proxy-headers &

if [ -n "$MCP_API_KEY" ]; then
  python -m t2s.mcp_server.server --http --host 127.0.0.1 --port 8765 &
else
  echo "MCP_API_KEY not set: /mcp is off"
fi

streamlit run src/t2s/ui/app.py --server.address 127.0.0.1 --server.port 8501 \
  --server.headless true --browser.gatherUsageStats false &

nginx -c /app/deploy/huggingface/nginx.conf -g "daemon off;" &
wait -n
exit 1
