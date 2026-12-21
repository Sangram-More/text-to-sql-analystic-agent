#!/bin/bash
# Starts the API, the MCP server (only if MCP_API_KEY is set, since it listens publicly)
# and the Streamlit UI. If any of them exits, the container stops so the host restarts it.
set -e
cd /app

uvicorn t2s.api.main:app --host "${API_HOST:-0.0.0.0}" --port "${API_PORT:-8000}" &

if [ -n "$MCP_API_KEY" ]; then
  python -m t2s.mcp_server.server --http --host "${MCP_HOST:-0.0.0.0}" --port "${MCP_PORT:-8765}" &
else
  echo "MCP_API_KEY not set: HTTP MCP server not started"
fi

streamlit run src/t2s/ui/app.py --server.address "${UI_HOST:-0.0.0.0}" --server.port "${UI_PORT:-8501}" \
  --server.headless true --browser.gatherUsageStats false &

wait -n
exit 1
