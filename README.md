# Verified Text-to-SQL Analytics Agent

[![CI](https://github.com/Sangram-More/text-to-sql-analystic-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Sangram-More/text-to-sql-analystic-agent/actions/workflows/ci.yml)

Ask a question in plain English and get back an answer, **the SQL that ran**, the
result rows, and a **verification badge** that says whether the answer matches a
trusted query. Everything is **read-only**: the agent cannot change the data.

The same agent is available four ways: a Streamlit web page, a FastAPI web API,
an **MCP server** that Claude or any other AI agent can use as a tool, and an
eval runner that reports **execution accuracy, cost per query and failure types**.
The model that writes the SQL is swappable (Claude, OpenAI, Gemini, a local
Ollama model, or anything LiteLLM supports) by changing one line in `.env`.

```
 Streamlit UI ─┐                       ┌─ Schema context ─┐
 Any app ──────┼─ FastAPI ─┐           │  Golden retriever│      ┌─ SQL guard (sqlglot)
               │           ├─ Agent ───┤  SQL generator ──┼──────┤  one SELECT, LIMIT,
 Claude, other ┴─ MCP ─────┘  orches-  │  Verifier        │      │  no files/network
 AI agents        server      trator   │  Answer writer   │      └─ Read-only executor
                                       └─ Metrics recorder┘          (timeout)
                                              │                         │
                                 LLM provider layer              tpch.duckdb + 11 BIRD
                     (Anthropic, OpenAI, Gemini, Ollama, LiteLLM)  SQLite databases
```

## Quick start (Windows PowerShell)

```powershell
cd D:\Projects\text-to-sql-analytics-agent
pip install -e .[dev]
copy .env.example .env
```

Sign in to the model provider. For Claude, the simplest is a browser sign-in with
Anthropic's `ant` CLI (a Claude Console account, separate from claude.ai; usage is
billed to that Console organization):

```powershell
ant auth login
```

Or put `ANTHROPIC_API_KEY=...` in `.env`. For other providers see
[Switching models](#switching-models). To run free on your own computer instead,
install [Ollama](https://ollama.com), run `ollama pull qwen2.5-coder:7b`, and set
`LLM_PROVIDER=ollama` and `LLM_MODEL=qwen2.5-coder:7b` in `.env`.

Then start the pieces, each in its own terminal:

```powershell
uvicorn t2s.api.main:app --port 8000
```
```powershell
streamlit run src/t2s/ui/app.py
```

Open http://localhost:8501 to ask questions, and http://127.0.0.1:8000/docs to try
the API by clicking. The web page also works without the API running: it then
calls the agent directly.

Check everything works without spending anything:

```powershell
python -m pytest
```
```powershell
python evals/run_evals.py --suite all --check-gold
```

## The data

Both datasets are in `data/` (see `data/README.md` for samples).

| db_id | What it is | Engine |
|---|---|---|
| `tpch` | TPC-H wholesale supplier, 8 tables, 6M line items, 1992-1998 | DuckDB |
| `california_schools`, `formula_1`, `financial`, ... (11) | BIRD dev set: real, messy databases with 1,534 trusted question + SQL pairs | SQLite |

BIRD's trusted SQL is written for SQLite, so the BIRD databases are opened with
Python's built-in `sqlite3` (read-only) rather than through DuckDB. DuckDB treats
some SQL differently (for example `5 / 2` is `2` in SQLite and `2.5` in DuckDB),
which would mark correct answers wrong. Postgres is supported too: set
`POSTGRES_DSN` and `pip install -e .[postgres]`.

## How a question is answered

1. **Schema context**: table and column names, types, keys, sample values and
   column notes (`golden/schema_notes.yaml` for TPC-H, BIRD's description CSVs).
2. **Golden retriever**: the 3 most similar trusted questions (BM25 keyword search,
   no API needed) go into the prompt as examples.
3. **SQL generator**: the model writes one query. If it fails, the error goes back
   to the model to fix, up to 3 tries. An empty result gets one more look too.
4. **Safety layer**: the SQL guard parses the query with `sqlglot` and allows only
   a single SELECT/WITH/UNION, blocks file and network functions (`read_csv`,
   `glob`, `load_extension`, ...) and adds a LIMIT. The query then runs on a
   connection that is read-only at the database level (DuckDB with external access
   off; SQLite in `mode=ro` with an authorizer that only allows reads) with a
   timeout. Either wall alone stops writes.
5. **Verifier**: if a trusted question asks the same thing (text similarity ≥ 0.85),
   its SQL runs too and the results are compared, ignoring row order, column order
   and rounding. The badge is **verified**, **differs** or **unverified**.
6. **Answer writer**: one to three plain-English sentences from the rows.
7. **Metrics**: tokens, dollar cost, latency, success and failure type go to
   `metrics/metrics.sqlite`.

## Trusted queries

- `golden/queries.yaml`: 26 hand-checked TPC-H questions, from simple counts to
  TPC-H queries 1, 3, 5 and 6. Add your own; each needs a unique `id`. Set
  `order_matters: true` when the order of rows is part of the answer.
- BIRD `dev.json`: 1,534 pairs, loaded automatically.

`python evals/run_evals.py --suite all --check-gold` runs every trusted query
through the guard and databases with no model involved. On 2026-12-20 all 26
TPC-H and 1,532 of 1,534 BIRD queries ran; `bird-518` and `bird-701` take longer
than 60 seconds and are skipped.

## Results

Measured on 21 and 22 December 2026 with free local models (Ollama, CPU only, no graphics
card), hints on, one question at a time:

| Benchmark (same questions for both models) | Model | Execution accuracy | Simple / moderate / challenging | Avg latency | p95 latency | Cost |
|---|---|---:|---|---:|---:|---:|
| BIRD dev, 50 random questions (seed 42) | `qwen2.5:7b` | 60.0% | 65% / 64% / 20% | 146 s | 602 s | $0 |
| BIRD dev, 50 random questions (seed 42) | `qwen2.5-coder:7b` | **80.0%** | 85% / 73% / 60% | 125 s | 442 s | $0 |
| TPC-H trusted set, 26 questions | `qwen2.5:7b` | 76.9% | 100% / 82% / 33% | 92 s | 190 s | $0 |
| TPC-H trusted set, 26 questions | `qwen2.5-coder:7b` | 76.9% | 100% / 91% / 17% | 66 s | 217 s | $0 |

Switching to the code-trained `qwen2.5-coder:7b` (now the default) raised BIRD accuracy
from 60% to 80% and cut the slowest answers by a quarter; TPC-H stayed at 76.9%. With
50 questions, each question moves the score by 2 points, so treat the numbers as rough.
Full reports, with every failed question and its SQL: [docs/results/](docs/results/).
The coder BIRD run was interrupted after 31 questions and finished with `--ids`; its
report merges the two parts.

**What the model could see.** For each question the prompt holds the database schema, BIRD's
hint for that question (BIRD's standard "with evidence" setting), and up to 3 trusted
example questions with their SQL, picked by keyword search from the same database. The
question being graded and its SQL are always removed from the examples; answers are
checked only after the run (the verifier is switched off during evals), and a retry only
sends back the database's own error message. But the BIRD examples come from the BIRD
dev set itself, and dev has near-twin questions on the same database (for example "how
many drivers finished" next to "how many drivers did not finish" on the same date). In
this sample 3 questions had an example over 90% similar in wording, and 4 had an example
whose SQL returns the same rows; all 7 were answered correctly. So these BIRD scores are
**not comparable to the official BIRD leaderboard**, which uses no examples from dev.
They are a fair comparison between the two models, which saw the same prompts. For a
clean score, run zero-shot with `--examples 0`. The TPC-H examples come from this
project's own trusted set; none returns the same rows as the question being graded.

Reproduce with:

```powershell
python evals/run_evals.py --suite bird --limit 50 --seed 42 --workers 1
python evals/run_evals.py --suite tpch --workers 1
python evals/run_evals.py --suite bird --limit 50 --seed 42 --workers 1 --examples 0   # zero-shot
```

Latency is high because a 7B model reads a 3,000-token prompt on a CPU; with a cloud
model or a graphics card the same questions take seconds.

## Run with Docker

```powershell
docker compose up -d
```

This starts Ollama, downloads the model once (`qwen2.5-coder:7b`, or `LLM_MODEL` from
`.env`) and starts the API (http://localhost:8000/docs), the web page
(http://localhost:8501) and, if `MCP_API_KEY` is set, the MCP server
(http://localhost:8765/mcp). The image builds its own TPC-H data. To include the
BIRD databases, keep them in `data/bird/`; they are mounted read-only.

## Live demo on Hugging Face Spaces (free)

`deploy/huggingface/` holds an all-in-one image (Ollama with the small
`qwen2.5-coder:1.5b` model, API, MCP and web page behind nginx on port 7860)
for a free Docker Space (2 CPUs, 16 GB). One-time setup:

1. On huggingface.co, create a **Space** with the **Docker** SDK (blank template).
2. Create an access token with **write** permission (Settings, Access Tokens).
3. In this GitHub repository, under Settings, Secrets and variables, Actions, add
   the secret `HF_TOKEN` (the token) and the variable `HF_SPACE`
   (`<hf-username>/<space-name>`).
4. Run the **Deploy to Hugging Face Space** workflow from the Actions tab. After
   that, every push to `main` redeploys.
5. Optional: add a Space secret `MCP_API_KEY` to turn on the public `/mcp` endpoint.

On the Space, the web page is at the root, the API docs at `/api/docs`, and
`/ask` is limited to 10 requests per minute per visitor. Free Spaces sleep after
two days without visitors and wake on the next visit.

## Continuous integration

Every push and pull request runs `.github/workflows/ci.yml` on GitHub:

- **test**: builds TPC-H with `scripts/make_tpch.py` (cached), runs the unit tests
  (BIRD-only tests are skipped there) and checks that every trusted TPC-H query runs.
- **docker**: builds both Docker images.
- **eval**: installs Ollama, pulls `qwen2.5-coder:1.5b` and runs 6 TPC-H questions
  with a quality gate (`--min-accuracy 0.4`). The report appears on the run page.

## Evals: accuracy, cost and failures

```powershell
python evals/run_evals.py --suite tpch
python evals/run_evals.py --suite bird --limit 100 --seed 7
python evals/run_evals.py --suite bird --db formula_1 --difficulty simple
python evals/run_evals.py --suite bird --limit 100 --no-evidence
python evals/run_evals.py --suite bird --limit 100 --provider openai --model gpt-5
```

Each run writes `reports/<time>_<suite>_<model>.md` and `.json` with execution
accuracy overall and by difficulty and database, average and p95 cost and latency,
token counts, a failure-type breakdown and the first failures with both SQL
queries side by side. Runs are also recorded in the metrics store, so the
dashboard can plot accuracy against cost across models.

During evals the question being graded is never shown to the model as an example.
BIRD answers are scored with BIRD's official rule (same set of rows), so scores
are comparable with the public leaderboard, which uses the hints by default.
A full BIRD run is 1,534 questions; start with `--limit` to see the cost per
question first.

Failure types: `llm_error`, `refusal`, `no_sql`, `guard_rejected`, `syntax_error`,
`schema_error`, `execution_error`, `timeout`, `empty_result`, `wrong_result`.

## MCP server

The database tools are exposed over the Model Context Protocol:

| Tool | What it does |
|---|---|
| `list_databases` | Databases and what they hold |
| `list_tables`, `describe_table`, `get_schema` | Explore the schema |
| `run_sql` | Run one guarded, read-only query |
| `ask` | The full agent: SQL, rows, answer and verification |
| `list_golden_queries` | Trusted examples for a database |

**Claude Desktop with a Claude Pro plan (no API credits needed).** Claude
Desktop runs the conversation on your subscription and calls this server's tools
on your computer, so exploring tables and running read-only SQL costs nothing
extra. (The `ask` tool runs the project's own agent, which uses the model in
`.env`, so with Ollama that is free too, just slower.)

1. Install Claude Desktop from https://claude.ai/download and sign in.
2. In Claude Desktop open **Settings → Developer → Edit Config**. This opens
   `%APPDATA%\Claude\claude_desktop_config.json`.
3. Paste the contents of `config/claude_desktop_config.example.json` (if the file
   already has an `"mcpServers"` block, add the `"text-to-sql"` entry inside it).
   The `command` must be the full path to the Python that has this project
   installed; find it with `python -c "import sys; print(sys.executable)"`.
4. Quit Claude Desktop completely (also from the system tray) and start it again.
5. In a new chat, the tools menu should list **text-to-sql**. Try: *"Use the
   text-to-sql tools: which 5 countries' customers placed the most order value in
   the tpch database? Show the SQL you ran."*

**Claude Code:**

```powershell
claude mcp add text-to-sql -- python -m t2s.mcp_server.server
```

**Remote (HTTP), for the live website or other agents:**

```powershell
$env:MCP_API_KEY = "choose-a-long-random-key"
python -m t2s.mcp_server.server --http --port 8765
```

Clients connect to `http://<host>:8765/mcp` with the header
`Authorization: Bearer <key>`. The server refuses to listen on a public address
without a key.

## Switching models

The agent only talks to the `LLMProvider` interface in `src/t2s/llm/base.py`.
Change `.env`:

| Provider | `.env` | Credentials |
|---|---|---|
| Claude (default) | `LLM_PROVIDER=anthropic`, `LLM_MODEL=claude-opus-5-5` | `ant auth login` or `ANTHROPIC_API_KEY` |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_MODEL=<model>` | `OPENAI_API_KEY`, `pip install -e .[openai]` |
| Gemini | `LLM_PROVIDER=gemini`, `LLM_MODEL=<model>` | `GEMINI_API_KEY`, `pip install -e .[gemini]` |
| Local, free | `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen2.5-coder:7b` | Ollama running locally; `OLLAMA_NUM_CTX` sets the context window (default 16384) |
| 100+ others | `LLM_PROVIDER=litellm`, `LLM_MODEL=groq/...` | that provider's key, `pip install -e .[litellm]` |

A request can also pick its own model (`provider` and `model` fields on `/ask`,
or the Model box on the web page). Add each model's price to
`config/model_prices.yaml` so cost per query stays right. For Claude, the agent
uses adaptive thinking with `LLM_EFFORT` (default `medium`) and turns on the
API's server-side fallback, which re-runs a declined request on another model;
set `ANTHROPIC_FALLBACKS=` to turn that off.

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Status, databases, configured model |
| GET | `/databases` | Database list |
| GET | `/schema?db_id=tpch` | Tables, columns, samples, keys |
| POST | `/ask` | `{"question": "...", "db_id": "tpch"}` → answer, SQL, rows, verification, cost |
| POST | `/sql` | `{"sql": "SELECT ..."}` → rows (guarded, read-only) |
| GET | `/golden` | Trusted queries |
| GET | `/metrics` | Accuracy, cost, latency, failure types |
| GET | `/metrics/runs`, `/metrics/evals` | Raw rows and eval runs |

Set `API_KEY` in `.env` to require an `X-API-Key` header.

## Project layout

```
config/          model_prices.yaml, claude_desktop_config.example.json
data/            datasets (not in git)
evals/           run_evals.py
golden/          queries.yaml (trusted TPC-H queries), schema_notes.yaml
reports/         eval reports
src/t2s/
  config.py      settings from .env
  db/            base.py, duckdb_db.py, sqlite_db.py, postgres_db.py, registry.py
  guard/         sql_guard.py
  schema/        context.py
  golden/        store.py, retriever.py
  llm/           base.py, providers.py, factory.py, prompts.py, fake.py
  verify/        verifier.py
  metrics/       store.py, cost.py, failure_types.py
  agent/         orchestrator.py
  api/           main.py      (FastAPI)
  mcp_server/    server.py    (MCP)
  ui/            app.py, pages/1_Dashboard.py
  evals_cli.py   eval runner
tests/           64 tests, run with no API key (a scripted fake model stands in)
```
