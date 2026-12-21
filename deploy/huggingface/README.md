---
title: Verified Text-to-SQL Agent
emoji: 🔎
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Ask questions about data in plain English; see the SQL.
---

# Verified Text-to-SQL Analytics Agent (live demo)

Ask questions about the TPC-H sample business in plain English. Every answer shows
the SQL that ran and whether it matches a trusted query. The database is read-only.

- Web page: this Space
- API docs: `/api/docs`
- MCP endpoint: `/mcp` (needs the Space's `MCP_API_KEY` as a bearer token)

The model is a small local model (`qwen2.5-coder:1.5b`) running on the Space's CPU, so
answers take a while and are less accurate than a large model. Source code and
eval results: see the GitHub repository.
