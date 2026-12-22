# Verified Text-to-SQL Analytics Agent: Complete Project Walkthrough

This guide explains every file in the project, what each piece of code does and why it was built that way. It is written for a beginner: each idea is explained the first time it shows up. The full source code of every file is printed at the end, with line numbers, so you can read the code side by side with the explanations.

## How to read this guide

- **Part 1** gives the big picture: what the project does and the ideas it is built on.
- **Part 2** follows one question all the way through the system, step by step.
- **Part 3** walks through every file, in the order the system is built: settings, databases, safety, schema, trusted queries, models, verification, metrics, the agent, and then the ways in (API, MCP, web page, evals).
- **Part 4** explains the tests.
- **Part 5** covers how to run it, switch models and connect Claude Desktop.
- **Part 6** covers deployment (Docker and a free public host), automated testing on GitHub (CI) and the published eval results.
- **Part 7** lists the main design decisions, their trade-offs and what to build next.
- **Appendix** has the full source code.

# Part 1. The big picture

## What the project does

You type a question such as "Which 5 countries' customers placed the most order value?". The agent:

1. Writes a SQL query that answers it.
2. Checks that the query only reads data, then runs it on a connection that cannot write.
3. Compares the result with a trusted answer, if one exists for the same question.
4. Explains the result in a plain-English sentence.
5. Records how much it cost, how long it took and whether anything went wrong.

You always see the SQL it ran, so you never have to trust a black box. That is what "verified" means here: the answer can be checked by a person (the SQL is shown) and by the system (the trusted queries).

## Key ideas, explained simply

**SQL** is the language used to ask databases questions. `SELECT n_name FROM nation` means "give me the name column from the nation table".

**A database** stores data in tables (like spreadsheets with strict column types). This project uses two kinds:

- **DuckDB**: a fast database stored in a single file, made for analytics. It holds TPC-H.
- **SQLite**: the most widely used database in the world, also a single file. The BIRD databases are SQLite files.

**TPC-H** is a standard, made-up wholesale business: customers in 25 countries ordering parts from suppliers between 1992 and 1998. It has 8 tables and 6 million order lines.

**BIRD** is a public benchmark (an exam) for text-to-SQL systems: 1,534 questions, each with correct SQL written by people, over 11 real databases. Scoring well on BIRD means the agent handles real, messy data.

**An LLM** (large language model) is the AI that writes the SQL, such as Claude or a local model through Ollama. The project talks to it through a small, swappable "adapter", so you can change the model without changing the rest of the code.

**A prompt** is the text sent to the LLM. Ours contains the rules, a description of the tables (the "schema"), a few example questions with their correct SQL, and the user's question.

**Few-shot examples** are those example question and SQL pairs. Showing a model similar solved examples is one of the most effective ways to improve its accuracy.

**Golden (trusted) queries** are question and SQL pairs that we know are correct: 26 hand-written TPC-H ones plus BIRD's 1,534.

**Read-only** means the agent can look but never change. Two independent "walls" enforce this, so a mistake in one is caught by the other.

**An API** (here built with FastAPI) is a web address that programs can send questions to and get JSON answers back from.

**MCP** (Model Context Protocol) is an open standard that lets AI assistants such as Claude Desktop use outside tools. Our MCP server offers tools like `run_sql` and `describe_table`, so Claude can query your data safely during a normal chat.

**Evals** (evaluations) run many trusted questions through the agent and score it. **Execution accuracy** is the share of questions where the agent's result equals the trusted result. This is the standard way to score text-to-SQL systems.

## The layers

The system is built in layers. Each layer only talks to the one below it, which keeps each part small and easy to replace.

```
 People                AI assistants
 Streamlit web page    Claude Desktop / Code, other MCP clients
        |                       |
   FastAPI (api/)          MCP server (mcp_server/)
        \_______________________/
                    |
          Agent orchestrator (agent/)
   schema context -> golden retriever -> SQL generator (LLM)
        -> safety layer -> verifier -> answer writer -> metrics
                    |
   Safety layer: SQL guard (guard/) + read-only executor (db/)
                    |
   Data: tpch.duckdb (DuckDB) + 11 BIRD databases (SQLite)

 Supporting: LLM provider layer (llm/), golden store (golden/),
             metrics store (metrics/), eval runner (evals_cli.py)
```

The most important design rule: **the web API and the MCP server both call the same agent**. There is one copy of the logic, so a fix or improvement shows up everywhere at once.

# Part 2. One question, start to finish

Let's follow the question "How many orders were placed in 1995?" on the `tpch` database.

1. **It arrives.** The web page sends it to FastAPI at `POST /ask`, or Claude Desktop calls the MCP tool `ask`. Both call `Agent.ask()` in `agent/orchestrator.py`.
2. **Pick the model and database.** `get_provider()` returns the configured LLM adapter (for example Ollama with `qwen2.5-coder:7b`). `get_database("tpch")` returns the read-only DuckDB connection.
3. **Build the schema context.** `build_schema_context()` lists every table with its columns, types, keys, three sample values per column and a short note from `golden/schema_notes.yaml`, for example "o_orderdate: the date of the order".
4. **Find similar trusted questions.** The golden retriever scores all 26 TPC-H trusted questions against the new one and picks the top 3, for example "How many orders were placed in 1995?" (an exact match) and two others.
5. **Ask the model for SQL.** The prompt is the rules plus the schema (the "system" message) and the examples plus the question (the "user" message). The model replies with SQL inside a ```sql block, and `extract_sql()` pulls it out.
6. **Guard and run.** `Database.execute()` first calls `check_sql()`: is it exactly one SELECT? does it avoid functions that read files? If it has no LIMIT, one is added. Then it runs on the read-only connection with a 30-second timer.
7. **Fix if it fails.** If the database returns an error, for example "Table with name custmer does not exist", the error is sent back to the model with "write a corrected query". Up to 3 tries in total. If the query runs but returns no rows, the model gets one more look, because an empty result is often a wrong filter value such as 'Germany' instead of 'GERMANY'.
8. **Verify.** The verifier asks the retriever: is there a trusted question that says the same thing (similarity of at least 0.85)? Here, yes: `tpch-002`. It runs the trusted SQL and compares the two results, ignoring row order and tiny rounding differences. They match, so the status is **verified**.
9. **Write the answer.** The rows go back to the model with "turn this into one to three plain sentences": "There were 228,637 orders placed in 1995."
10. **Record metrics.** Tokens in and out, cost in dollars (zero for local models), time taken, success, verification status and failure type are saved to `metrics/metrics.sqlite`.
11. **Return.** The caller gets JSON with the answer, SQL, columns, rows, verification, every attempt, cost and time.

# Part 3. Every file explained

## Project root files

### pyproject.toml

This is the project's "ID card" for Python. It says the package is called `t2s` (short for text-to-SQL), that its code lives in `src/`, and which libraries it needs.

- **dependencies**: the libraries always installed: `duckdb` (database), `sqlglot` (SQL parser for the guard), `pydantic` and `pydantic-settings` (validated settings and request bodies), `python-dotenv` and `PyYAML` (reading `.env` and YAML files), `anthropic` (Claude SDK), `fastapi`, `uvicorn` and `httpx` (web API, web server, HTTP client), `mcp` (MCP SDK), `streamlit`, `pandas` and `plotly` (web page and charts).
- **optional-dependencies**: extras you install only if you need them, for example `pip install -e .[openai]` or `.[postgres]`. This keeps the default install small.
- **project.scripts**: short commands created on install: `t2s-api`, `t2s-mcp`, `t2s-eval`.
- **tool.setuptools.packages.find where=src**: the "src layout". Keeping code in `src/` means tests always run against the installed package, not stray files in the current folder, which avoids a classic class of bugs.
- **tool.pytest**: tells `pytest` the tests are in `tests/`.

`pip install -e .` installs it in "editable" mode: Python points at your folder, so edits take effect without reinstalling.

### .env.example and .env

Settings that change between machines live in environment variables, collected in a `.env` file. `.env.example` lists every option with comments and is safe to commit. `.env` is your personal copy and is never committed (it may hold API keys). On this machine `.env` sets `LLM_PROVIDER=ollama` and `LLM_MODEL=qwen2.5-coder:7b`.

**Why:** keeping secrets and machine-specific values out of the code is a basic security and portability rule. Anyone can clone the project and supply their own values.

### .gitignore

Tells git which files never to save: `data/` (gigabytes, already on disk), `.env` (secrets), `metrics/` and `reports/` (generated output), and Python caches.

### README.md

The quick reference: setup, how a question is answered, evals, MCP, switching models, the API table and the folder layout.

### config/model_prices.yaml

Prices per million tokens, as `[input, output]` in US dollars, for each model. The cost module reads it to turn token counts into dollars. Patterns are allowed: `ollama/*: [0, 0]` makes every local model free, and `fake-*` covers the test model.

**Why a file instead of code:** prices change. Editing a YAML file is safer than editing Python, and you can add a new model without touching code.

### config/claude_desktop_config.example.json

The block to paste into Claude Desktop's settings so it starts our MCP server. `command` is the full path to the Python that has the project installed, and `args` runs the module `t2s.mcp_server.server`.

### golden/queries.yaml

The 26 hand-written trusted TPC-H questions. Each entry has:

- `id`: unique, such as `tpch-012`.
- `db_id`: which database (`tpch`).
- `difficulty`: simple, moderate or challenging.
- `question` and `sql`: the pair itself.
- `evidence` (optional): a hint that defines a business term, for example "Revenue = l_extendedprice * (1 - l_discount)".
- `order_matters` (optional): set to true when row order is part of the answer, as in "top 5". Then the verifier compares rows in order.

They range from counts ("How many customers are there?") to official TPC-H benchmark queries 1, 3, 5 and 6. Every one was run and checked.

**Why YAML:** it is easy for people to read and edit, supports multi-line SQL with `|`, and needs no code changes to add a question.

### golden/schema_notes.yaml

Plain-English notes about TPC-H tables and columns: what `o_orderstatus` codes mean (F, O, P), that `l_discount` is a fraction, that revenue is `l_extendedprice * (1 - l_discount)`. The schema builder adds them to the prompt. BIRD databases do not need this file, because BIRD ships its own description CSVs, which the SQLite backend reads.

**Why:** column names like `l_returnflag` are cryptic. Without notes, a model has to guess what 'R' means. Good descriptions are one of the cheapest ways to raise accuracy.

### evals/run_evals.py

A tiny launcher. It adds `src/` to Python's import path and calls `t2s.evals_cli.main()`. It exists so you can run `python evals/run_evals.py` even without installing the package. The real logic is in `src/t2s/evals_cli.py`, explained below.

### docs/

This guide (`walkthrough.md`), the script that turns it into a PDF (`build_walkthrough.py`) and the PDF itself.

## src/t2s/config.py: all settings in one place

**Purpose:** one `Settings` object that every module reads, instead of scattered constants.

- `PROJECT_ROOT` is computed from this file's location (two folders up), so paths like `data/tpch.duckdb` work no matter which folder you start Python from. The environment variable `T2S_HOME` can override it; the Docker images set it to `/app`.
- `class Settings(BaseSettings)` uses **pydantic-settings**. Each attribute has a type and a default. When created, it reads matching environment variables and the `.env` file automatically: `LLM_MODEL=qwen2.5-coder:7b` in `.env` fills `llm_model`. Types are checked, so `MAX_ROWS=abc` fails loudly at startup instead of causing a strange error later.
- The groups:
  - **LLM provider layer**: `llm_provider`, `llm_model`, `llm_effort` (how hard Claude thinks), `llm_max_tokens`, `llm_base_url`, `anthropic_fallbacks`, `ollama_num_ctx`.
  - **Data**: paths to TPC-H and BIRD, the default database and an optional Postgres address.
  - **Safety**: `max_rows` (1000) and `query_timeout_s` (30).
  - **Agent**: `max_sql_attempts` (3), `num_examples` (3), `verify_match_threshold` (0.85).
  - **Stores**: where the golden YAML, notes, prices, metrics database and reports live.
  - **Interfaces**: hosts, ports and optional API keys for FastAPI and MCP, `rate_limit_per_minute` for a public demo, and the URL the web page uses to reach the API.
- `get_settings()` is wrapped in `@lru_cache`, so the file is read once and everyone shares the same object.

## src/t2s/db/: talking to databases

### db/base.py: the common interface

**Purpose:** define what every database backend must be able to do, so the rest of the system does not care whether it is DuckDB, SQLite or Postgres.

- `QueryError`: the one exception every backend raises. Its `kind` says what went wrong: `guard_rejected`, `syntax_error`, `execution_error` or `timeout`. The metrics later turn these into failure types.
- `Column`, `ForeignKey`, `TableInfo`: small **dataclasses** (classes that just hold data) describing a table: column names, types, whether a column is a primary key, a description, sample values, foreign keys (links to other tables) and the row count.
- `QueryResult`: the outcome of a query: the SQL that really ran (after the guard), column names, rows, time in milliseconds, and `truncated` (were there more rows than we returned?). `to_dict()` converts it to JSON-friendly data.
- `_jsonable()`: databases return values like `Decimal` (exact money amounts) and `date`, which JSON cannot hold. This converts them to floats and text.
- `class Database(ABC)`: an **abstract base class**, a template. Subclasses must implement `list_tables()`, `describe_table()` and `_execute_raw()`.
- `Database.execute()` is the single door every query passes through:
  1. Calls `check_sql()` (the guard) with a limit of `max_rows + 1`.
  2. If the guard rejects the query, raises `QueryError(kind="guard_rejected")`.
  3. Runs the guarded SQL with `_execute_raw()` and a timeout, fetching at most `max_rows + 1` rows.
  4. If more than `max_rows` rows came back, marks the result `truncated` and keeps only `max_rows`.

**Why the "+1" trick:** asking for one extra row is a cheap way to know whether the result was cut off, without counting the whole result. **Why the guard lives here:** because `execute()` is the only public way to run SQL, there is no path, from the agent or from MCP, that skips the guard.

### db/duckdb_db.py: TPC-H on DuckDB

- `TPCH_FOREIGN_KEYS` and `TPCH_PRIMARY_KEYS`: TPC-H was generated without declared keys, so we list the joins by hand (for example `orders.o_custkey` points to `customer.c_custkey`). The schema context shows them, which helps the model join tables correctly.
- `_classify()`: turns a DuckDB error into a `kind`: an interrupt becomes `timeout`, a parser error becomes `syntax_error`, anything else `execution_error`.
- `DuckDBDatabase.__init__()` opens the file with three protections:
  - `read_only=True`: DuckDB refuses any write.
  - `enable_external_access: False`: blocks reading other files or URLs (for example `read_csv('C:/secret.csv')`).
  - `lock_configuration: True`: a query cannot switch those settings back on.
- `_cursor()`: DuckDB connections are shared, and each query gets its own cursor. Creating cursors is protected by a lock, because the web server runs requests on several threads at once.
- `list_tables()` and `describe_table()` read DuckDB's `information_schema` (its built-in catalogue of tables and columns), fetch 3 distinct sample values per column, and count rows.
- `_execute_raw()` starts a `threading.Timer` that calls `cursor.interrupt()` after the timeout, so a runaway query (for example joining 6 million rows to 6 million rows) is stopped. It returns column names and rows, and always cancels the timer and closes the cursor in `finally`.

### db/sqlite_db.py: the 11 BIRD databases on SQLite

**Why SQLite and not DuckDB here:** BIRD's trusted SQL is written for SQLite, and some SQL behaves differently in DuckDB. The clearest case is dividing two integers: `5 / 2` is `2` in SQLite and `2.5` in DuckDB. Running BIRD's SQL through DuckDB would mark correct answers wrong. Python's built-in `sqlite3` module runs it exactly as intended, with nothing extra to install.

- `_authorizer()`: SQLite can call a function before every action a query takes. Ours allows only reading (`SELECT`, `READ`, functions, recursive queries) and a few harmless `PRAGMA` lookups used to describe tables. Everything else (insert, delete, attach another file, change settings) is denied. This is defence in depth: a second lock behind the read-only file mode.
- `_read_descriptions()`: BIRD ships one CSV per table in `database_description/` explaining each column. This reads them into `{table: {column: text}}`, trying UTF-8 first and Latin-1 if that fails (some BIRD files use old encodings).
- `_connect()`: opens the file with the URI `file:...?mode=ro`, which is read-only at the operating-system level. `text_factory` decodes text with `errors="replace"`, because a few BIRD rows contain bytes that are not valid UTF-8 and would otherwise crash.
- `describe_table()` uses `PRAGMA table_info` (columns), `PRAGMA foreign_key_list` (links), sample values and a row count, and attaches the descriptions.
- `_execute_raw()` sets a **progress handler**, which SQLite calls every 10,000 steps of work. If the deadline has passed it returns 1, and SQLite aborts the query. That is how timeouts work on SQLite. It also installs the authorizer. A fresh connection per query keeps threads independent.

### db/postgres_db.py: optional Postgres

For connecting your own Postgres database later. It is only loaded if `POSTGRES_DSN` is set and `psycopg` is installed.

- Every connection is marked `read_only`, so every transaction is `READ ONLY`, and gets a `statement_timeout`.
- Results are fetched, then the transaction is rolled back, so nothing can persist.
- Use a database user that only has SELECT rights as well: a third wall.

### db/registry.py: finding the databases

- `BIRD_TOPICS`: a one-line description of each BIRD database, shown in the web page and to MCP clients.
- `available_databases()`: looks on disk and returns `{name: description}`: `tpch` if the DuckDB file exists, every folder in `dev_databases/` that holds a matching `.sqlite` file, and `postgres` if configured.
- `get_database(name)`: returns one shared instance per database (cached in `_cache` behind a lock). It picks the right class: DuckDB for `tpch`, Postgres for `postgres`, SQLite for everything else.

**Why cache:** opening a database and reading its schema takes time. Reusing one object makes every request after the first faster.

## src/t2s/guard/sql_guard.py: the first safety wall

**Purpose:** decide, before anything runs, whether a query is allowed.

It uses **sqlglot**, a SQL parser. Instead of searching the text for dangerous words (easy to trick, for example with comments or unusual spacing), it turns the SQL into a tree of parts, the same way the database would, and inspects the tree.

- `_ALLOWED_ROOTS`: the statement as a whole must be a `SELECT`, a set operation (`UNION`, `INTERSECT`, `EXCEPT`) or a bracketed subquery. A `WITH` clause is attached to the SELECT in sqlglot's tree, so CTEs are allowed automatically.
- `_FORBIDDEN_NODES`: statement types that must not appear anywhere in the tree: `INSERT`, `UPDATE`, `DELETE`, `DROP`, `CREATE`, `ALTER`, `MERGE`, `COPY`, `ATTACH`, `PRAGMA`, `SET`, transactions and others. Built with `getattr` so it works across sqlglot versions.
- `_FORBIDDEN_FUNCS`: functions that read files (`read_csv`, `read_parquet`, `glob`), reach other databases (`sqlite_scan`, `postgres_scan`), load code (`load_extension`), read server files on Postgres (`pg_read_file`) or stall the server (`pg_sleep`).
- `GuardResult`: `ok`, the SQL to run, a human-readable `reason` when rejected, and whether a LIMIT was added.
- `check_sql()` step by step:
  1. Empty input is rejected.
  2. Parse with the right dialect (`duckdb`, `sqlite` or `postgres`). A parse failure is rejected with the parser's message.
  3. Exactly one statement allowed, which blocks the classic `SELECT 1; DROP TABLE x`.
  4. The root must be an allowed type.
  5. Walk every node: no forbidden statement, no forbidden function (including anything starting with `read_`), and no table whose name looks like a file path (DuckDB lets you write `SELECT * FROM 'secrets.csv'`).
  6. If there is no LIMIT, append `LIMIT n` on a new line. The new line matters: if the query ends with a `-- comment`, a LIMIT on the same line would be commented out.
  7. Otherwise return the SQL unchanged (minus a trailing semicolon).

**Why keep the user's SQL text instead of re-printing it from the tree:** re-printing can subtly change meaning between dialects. Appending a LIMIT to the original text is safer, and the SQL you see is the SQL that ran.

## src/t2s/schema/context.py: a map of the data for the model

**Purpose:** turn a database's structure into compact text for the prompt.

- `_load_notes()`: reads `golden/schema_notes.yaml` once (cached).
- `table_infos()`: calls `describe_table()` for every table and caches the result per database, behind a lock.
- `_quote()`: names with spaces or symbols (BIRD has `Free Meal Count (K-12)`) are quoted with backticks for SQLite or double quotes otherwise, so the model sees how to write them.
- `build_schema_context()` writes, for each table: `TABLE name -- N rows. note`, then one line per column with type, `PRIMARY KEY`, the note or BIRD description, and `e.g.` sample values, then `FOREIGN KEY` lines. The finished text is cached.

**Why sample values:** they show the model what the data actually looks like, for example that country names are upper case ('GERMANY') or that dates are real dates. This prevents a very common mistake: filtering on a value that does not exist. **Why row counts:** they hint at which table is the big fact table (lineitem, 6 million rows) and which are lookups.

## src/t2s/golden/: trusted queries

### golden/store.py

- `GoldenQuery`: a frozen dataclass (cannot be changed after creation) holding id, database, question, SQL, evidence, difficulty, source (`custom` or `bird`) and `order_matters`.
- `load_yaml_golden()`: reads `golden/queries.yaml`.
- `load_bird_golden()`: reads BIRD's `dev.json` and prefixes ids with `bird-` so they never clash with ours.
- `GoldenStore`: holds all of them, with `get(id)`, `for_db(db_id)` and `filter(source, db_id, difficulty)`.
- `get_golden_store()`: built once and cached. 1,560 queries in total.

### golden/retriever.py

**Purpose:** find trusted questions similar to a new one, without any AI model or API key.

- `tokenize()`: lowercases, splits into words, drops filler words ("the", "how", "many"...) and a trailing "s" for a crude singular form, so "customers" matches "customer".
- `text_similarity()`: a 0-to-1 closeness score: the average of word overlap (Jaccard: shared words divided by all words) and character similarity (Python's `SequenceMatcher`).
- `GoldenRetriever` implements **BM25**, the classic search-engine ranking formula. For each word in your question it rewards trusted questions that contain it, gives more weight to rare words (idf: a word in every question tells you little), and adjusts for length. The question text and its hint are both searched. Indexes are built per database, since examples from another database would not help.
- `similar(question, db_id, k, exclude_ids)`: the top k matches, used as few-shot examples. `exclude_ids` lets evals hide the question being graded.
- `best_match(question, db_id, threshold)`: takes the BM25 top 10, then picks the one whose `text_similarity` is at least the threshold (0.85). Used by the verifier.

**Why two scores:** BM25 is good at "related" (sharing important words) but not at "the same question". A question about "revenue by region" is related to "revenue by year" but not the same. The stricter similarity check prevents the verifier from comparing against the wrong trusted answer. **Why not embeddings:** embeddings (AI-based similarity) can be better, but need a model or API. BM25 works offline, is instant and is easy to understand. It can be swapped later without touching anything else.

## src/t2s/llm/: the swappable model layer

### llm/base.py: the contract

- `LLMError` (the provider failed) and `LLMRefusal` (the model declined), so the agent can record the right failure type.
- `LLMResponse`: reply text, input and output token counts, model name, provider name, time taken.
- `LLMProvider`: the abstract class with one method, `generate(system, messages, max_tokens)`.

**Why this matters:** the agent only ever calls `generate()`. It never imports a vendor SDK. This is the **adapter pattern**: to support a new model, you write one small class, and nothing else changes. That is how the project can switch between Claude, OpenAI, Gemini and local models with one line in `.env`.

### llm/providers.py: one adapter per provider

- **AnthropicProvider (Claude):** uses the official `anthropic` SDK. It turns on adaptive thinking (Claude decides how much to reason) with an `effort` level, and the API's server-side fallback, which re-runs a request on another model if the first declines. It converts SDK errors into `LLMError` with a clear message, for example "run `ant auth login` or set ANTHROPIC_API_KEY". It checks for `stop_reason == "refusal"`, joins the text blocks of the reply and counts tokens, including cached ones.
- **OpenAIProvider:** uses the `openai` SDK's chat completions. `LLM_BASE_URL` points it at any OpenAI-compatible server (vLLM, LM Studio, Together and others).
- **OllamaProvider (local, free):** calls Ollama's own `/api/chat` with `httpx`. Two choices matter:
  - `num_ctx` (default 16,384) sets the context window, the amount of text the model can read at once. Ollama's default is small and it silently cuts off the start of long prompts, which would remove the schema. This is why the native API is used instead of Ollama's OpenAI-compatible one, which cannot set it.
  - `temperature` 0 makes answers repeatable, which matters for evals.
  It reports the model as `ollama/<name>`, so the price table rates it at zero.
- **GeminiProvider:** uses Google's `google-genai` SDK, mapping "assistant" to Gemini's "model" role and counting thinking tokens as output.
- **LiteLLMProvider:** one adapter for 100+ models through the LiteLLM library.

Each SDK is imported inside its class only, so you only need the libraries for the providers you actually use.

### llm/factory.py

- `DEFAULT_MODELS`: a sensible default model per provider.
- `get_provider(provider, model)`: reads settings, builds the right adapter and caches it, so connections are reused. Requests can override the provider and model, which is how the web page's model picker works.

### llm/prompts.py: the text sent to the model

- `SQL_SYSTEM`: the rules (one read-only SELECT, use only listed columns, quote odd names, ORDER BY plus LIMIT for "top N", follow the hint, reply in a ```sql block), then the schema.
- `SQL_USER`: examples plus the question plus the optional hint.
- `FIX_USER`: sent with the database error when a query fails, asking for a corrected query.
- `EMPTY_USER`: sent when a query returns no rows, asking the model to double-check filter values against the samples.
- `ANSWER_SYSTEM` and `ANSWER_USER`: turn the result table into one to three sentences, using only numbers that are in the result.
- `format_examples()` and `format_table()` build those blocks. `format_table()` shows at most 30 rows to keep the prompt short.
- `extract_sql()`: takes the last ```sql block from the reply. If there is none, it falls back to the first `SELECT` or `WITH` in the text.

**Why plain prompts:** they work on every provider without special features. **Why the schema goes in the system message:** it is the same for every question on a database, so providers that cache prompts (Claude, Ollama) can reuse it and answer faster and cheaper.

### llm/fake.py

`FakeProvider` returns scripted replies: either a list (one per call) or a function of the conversation. It records every call. The tests use it to check the agent's behaviour (retries, refusals, verification) without a real model, an API key, any cost or any randomness.

## src/t2s/verify/verifier.py: checking answers

- `VerifyStatus`: `verified` (matches a trusted result), `differs` (a trusted question exists and the results disagree), `unverified` (no trusted question asks this).
- `Verification`: the status plus which trusted query was used, its SQL, the similarity and a short explanation.
- `_norm()`: makes values comparable: numbers of every kind become floats, dates become ISO text, and numbers stored as text become numbers.
- `results_match()` compares two result sets:
  - Same number of rows, or no match.
  - Inside each row, values are sorted, so column order does not matter (`SELECT name, total` equals `SELECT total, name`).
  - Unless order matters, rows are sorted before comparing, so `ORDER BY` differences do not matter.
  - Numbers match if they are within 0.005 (so `ROUND(x, 2)` equals `x`) or within a one-in-a-million relative difference (so big sums computed in a different order still match).
- `bird_match()`: BIRD's official rule: both results are equal as sets of rows. Used in evals so our BIRD scores are comparable with the public leaderboard.
- `Verifier.verify()`: finds the trusted question through `best_match()`. If none, `unverified`. Otherwise it runs the trusted SQL (allowing up to 100,000 rows) and compares. If either result was truncated, a fair comparison is impossible, so it says `unverified` rather than guessing.

**Why ignore column names:** the model might call a column `orders` where the trusted SQL says `order_count`. The data is what matters.

## src/t2s/metrics/: measuring quality and cost

### metrics/failure_types.py

`FailureType` lists every way a question can fail: `llm_error`, `refusal`, `no_sql`, `guard_rejected`, `syntax_error`, `schema_error` (unknown table or column), `execution_error`, `timeout`, `empty_result` and `wrong_result`. `DESCRIPTIONS` gives each a sentence for the dashboard.

`classify_query_error()` maps a database error to a type by looking at its kind and message, for example "no such column" or "Catalog Error" mean `schema_error`.

**Why categories matter:** "73% accuracy" tells you how good the agent is. "Most failures are schema errors" tells you what to fix: better column descriptions. Categories turn a score into a to-do list.

### metrics/cost.py

`load_prices()` reads the YAML. `price_for(model)` finds a price by exact name, then without a `provider/` prefix, then by wildcard pattern. `cost_usd()` computes `(input tokens × input price + output tokens × output price) / 1,000,000`. An unknown model costs 0, with a warning in the log.

### metrics/store.py

Saves one row per question to a small SQLite file, `metrics/metrics.sqlite`. This is the app's own writable file, separate from the datasets, which stay read-only.

- `SCHEMA` creates the `runs` table: time, source (`ui`, `api`, `mcp` or `eval`), eval run id, database, question, SQL, provider, model, success, correct, verification, trusted query id, failure type, error, attempts, tokens, cost, latency, row count and difficulty.
- `record()` inserts a row. A lock makes it safe across threads.
- `rows()` returns recent rows for the dashboard table.
- `summary()` computes the headline numbers in SQL: questions, execution success rate, **execution accuracy** (correct divided by the questions that could be judged), total, average and p95 cost, average and p95 latency, tokens, failure counts, verification counts and a per-model breakdown.
- `eval_runs()` groups rows by eval run, which powers the accuracy-versus-cost chart.

**p95** means "95% of questions were at or below this value". It shows the slow or expensive cases that an average hides.

## src/t2s/agent/orchestrator.py: the brain

This file connects everything. Read Part 2 alongside it.

- `Attempt`: one try: the SQL, the error and the failure type.
- `AgentResult`: everything about one question: answer, SQL, columns, rows, success, failure type, verification, attempts, examples used, model, tokens, cost, time and the metrics row id. `to_dict()` turns it into JSON.
- `Agent.__init__()`: loads the golden store, builds the retriever and verifier, and accepts a model and metrics store from outside (the tests pass a fake model and a temporary store). This is called **dependency injection**, and it is what makes the agent testable.
- `_llm_for()`: the default model, or a per-request override.
- `ask()` runs the steps from Part 2. Key parameters:
  - `evidence`: an optional hint.
  - `synthesize`: write a sentence (off in evals to save time and money).
  - `verify`: compare with trusted queries (off in evals, which compare directly).
  - `record`: save metrics (evals record their own rows instead).
  - `exclude_golden_ids`: hide specific trusted queries from the examples and the verifier, so an eval never shows the model the answer it is graded on.
- `_call_llm()`: calls the model and adds tokens and cost to the running totals.
- `_generate_and_run()`: the retry loop, up to `max_sql_attempts` (3):
  - A refusal or provider error stops the loop with that failure type.
  - No SQL in the reply: record `no_sql`, ask again.
  - `QueryError`: classify it, send the error back, ask again.
  - Rows came back: done.
  - Empty result the first time: ask the model to double-check once, keeping the empty result in case the second try fails.
  The conversation grows with each try (the model's reply plus our feedback), so the model sees what it tried before.
- `_synthesize()`: writes the sentence. With no rows it says so without calling the model. If the call fails, it falls back to a simple text such as "orders: 228637", so a summary failure never hides a good result.
- `_finish()`: records metrics. Errors while recording are logged but never break the answer.
- `get_agent()`: one shared agent for the API, MCP server and web page.

## src/t2s/api/main.py: the web API (FastAPI)

**Purpose:** let any program use the agent over HTTP.

- `require_key()`: if `API_KEY` is set, every protected route needs the header `X-API-Key`. Used with `Depends(...)`, which FastAPI runs before the route.
- `rate_limit()`: an optional limit on how often one visitor can call `/ask` and `/sql`, for a public demo. It keeps, per client address, the times of their requests in the last minute (a "sliding window"); one more than `RATE_LIMIT_PER_MINUTE` gets HTTP 429 "Too many requests". Behind a proxy the real address comes from the `X-Forwarded-For` header. It is off unless the setting is above zero.
- `AskRequest` and `SQLRequest`: **pydantic models** describing the JSON body. FastAPI validates it automatically: an empty question gets a clear 422 error without your code running. `Field(...)` adds limits and examples that appear in the docs.
- Routes:
  - `GET /health`: status, databases, configured model, number of trusted queries.
  - `GET /databases`, `GET /schema`: what can be queried.
  - `POST /ask`: the full agent. It is `async` and uses `run_in_threadpool`, because the agent waits on the model and the database. Running it in a thread keeps the server free to handle other requests meanwhile.
  - `POST /sql`: run your own SQL through the same guard and read-only connection. A rejected query returns 400 with the reason.
  - `GET /golden`, `GET /metrics`, `GET /metrics/runs`, `GET /metrics/evals`: trusted queries and statistics for the dashboard.
- `run()`: starts the server with uvicorn on the configured host and port.

Visit `/docs` while it runs for an automatic, clickable page of every endpoint.

## src/t2s/mcp_server/server.py: tools for AI assistants

**Purpose:** let Claude Desktop, Claude Code or any MCP client use the database as tools.

- `server = MCPServer(...)` creates the server (in version 2 of the MCP Python SDK, the class formerly called FastMCP is named `MCPServer`). `instructions` tell the AI how to use the tools: explore first, then ask or run SQL.
- Each `@server.tool(...)` function becomes a tool. The description is what the AI reads to decide when to use it, and the Python type hints become its input schema.
  - `list_databases`, `list_tables`, `describe_table`, `get_schema`: explore.
  - `run_sql`: one guarded, read-only query, at most 5,000 rows. Errors come back as data (`{"error": ..., "kind": ...}`) so the AI can read them and fix its query.
  - `ask`: the full agent.
  - `list_golden_queries`: trusted examples.
- `@server.resource("schema://{db_id}")`: the schema as a readable resource.
- `BearerAuth`: a tiny piece of web middleware. For HTTP mode, it requires `Authorization: Bearer <key>` on every request and returns 401 otherwise.
- `main()`: with no flags it runs over **stdio**: Claude Desktop starts the program and talks to it through its input and output, with no network involved. With `--http` it runs a web server at `/mcp` for remote clients, and refuses to listen on a public address without `MCP_API_KEY`.

**Why the folder is called `mcp_server` and not `mcp`:** a folder named `mcp` could be confused with the MCP library itself, also called `mcp`, and break imports.

## src/t2s/ui/: the web page (Streamlit)

**Streamlit** turns a Python script into a web page. The script reruns from top to bottom every time you click something, and `st.session_state` remembers values between reruns.

### ui/backend.py

`Backend` decides how the page reaches the agent. On start it tries `GET /health` on the API. If the API answers, everything goes over HTTP (the layered design: page, then API, then agent). If not, it calls the agent directly in the same process, so the page still works when you only start Streamlit. Each method (`databases`, `ask`, `golden`, `metrics`, `runs`, `eval_runs`) has both paths.

### ui/app.py: the Ask page

- Sidebar: choose the database (with its description), optionally a provider and model, see the backend mode, and click a trusted question to fill the box (with its hint).
- Main area: the question and hint boxes and the Ask button. The result shows:
  - a coloured verification badge: green verified, yellow differs, blue unverified;
  - the answer, plus the error and failure type if it failed;
  - four numbers: rows, cost, time, attempts;
  - the SQL that ran;
  - the result table, plus a bar chart when the result looks like "label plus number";
  - "How it was checked": the trusted question and SQL used, and which examples the model saw;
  - "Attempts": every SQL tried and its error.
- `@st.cache_resource` creates the backend once, not on every rerun.

### ui/pages/1_Dashboard.py

Streamlit turns files in `pages/` into extra pages. This one shows:

- filters for time window and source;
- headline numbers: questions, execution accuracy, share of SQL that ran, cost per query (with p95 and total), latency;
- a bar chart of failure types, with what each means;
- a pie chart of verification results;
- a table comparing models;
- for eval runs, a scatter chart of accuracy against cost (each dot is a run, sized by number of questions), which is how you pick the best model for the money;
- the most recent questions.

## src/t2s/evals_cli.py: the eval runner

**Purpose:** score the agent on trusted questions and write reports.

- `select_queries()`: picks the suite (`tpch`, `bird`, `all`), then filters by database, difficulty or ids, then takes a random sample if `--limit` is given. The seed makes the sample the same every time, so runs are comparable.
- `compare()`: BIRD questions use BIRD's official set rule (or our tolerant rule, so floating-point noise is not counted as wrong). Our TPC-H questions use the tolerant rule, respecting `order_matters`.
- `eval_one()`:
  1. Runs the trusted SQL first. If that fails (for example it takes over 60 seconds), the question is skipped, since we cannot grade without a correct answer.
  2. With `--check-gold`, stops there: a free check that every trusted query works.
  3. Otherwise asks the agent with `exclude_golden_ids={q.id}`, so the model never sees the answer it is graded on, and with synthesis and verification turned off.
  4. Compares the results and sets `wrong_result` if they differ.
- `summarize()`: accuracy overall, by difficulty and by database, failure counts, cost (total, average, p95), latency, tokens and average attempts.
- `write_reports()`: a JSON file with every detail and a Markdown report with tables, the first failures with both SQL queries side by side, and the skipped questions.
- `--examples N`: how many trusted examples go in each prompt (default from `NUM_EXAMPLES`, normally 3; `0` means zero-shot). The report states which setting was used, so a score is never read without knowing what the model could see.
- `--min-accuracy`: a **quality gate**. If accuracy ends up below the number, the program exits with code 1, which marks a CI run as failed. On GitHub, the Markdown report is also written to the run's summary page (the `GITHUB_STEP_SUMMARY` file).
- Questions are sorted by database before running, so a local model can keep reusing the cached schema part of the prompt instead of re-reading a different schema for every question.
- `main()`: reads the command-line options (`argparse`), runs the questions in parallel threads (`ThreadPoolExecutor`), prints a line per question, records each in the metrics store with the run id, and prints where the reports are.

**Why parallel threads:** most time is spent waiting on the model, so running 4 questions at once makes cloud evals about 4 times faster. For a local model on a CPU, use `--workers 1`, since the computer can only run one at a time anyway.

**Why exclude the graded question:** otherwise the retriever would put the exact question and its correct SQL into the prompt, and the score would be meaningless. This is called "data leakage" and is one of the most common mistakes in evals.

# Part 4. The tests

Run them with `python -m pytest`. All 65 pass with no API key and no model, using the scripted `FakeProvider`. When the BIRD databases are not on disk (for example on GitHub's CI machines), the 4 tests that need them are skipped automatically: `conftest.py` defines `HAS_BIRD` and a `requires_bird` marker for that.

- **tests/conftest.py**: shared helpers: `sql_reply()` wraps SQL in a ```sql block; the `metrics` fixture gives each test its own temporary metrics database; `make_agent` builds an agent with scripted replies.
- **tests/test_guard.py**: 6 queries that must pass and 16 that must be blocked (DROP, DELETE, two statements, ATTACH, COPY, PRAGMA, SET, `read_csv`, reading a file by name, `glob`, `load_extension`, empty), the LIMIT rule and the SQLite dialect.
- **tests/test_db.py**: TPC-H tables, truncation, that the guard runs first, that the DuckDB connection itself refuses writes and file reads even when the guard is skipped, the timeout, that SQLite refuses writes, ATTACH and PRAGMA, that SQLite keeps SQLite's maths (`5 / 2 = 2`), BIRD descriptions and unknown databases.
- **tests/test_verifier_retriever.py**: the comparison rules (rounding, order, column order, row counts, nulls), BIRD's set rule, that all 1,534 BIRD questions load with unique ids, and that the retriever finds the right examples and exact matches and rejects unrelated questions.
- **tests/test_agent.py**: retry after a schema error ending in "verified"; a wrong answer flagged "differs"; "unverified" for new questions; a DROP blocked three times; replies with no SQL; the extra look after an empty result; refusals; that examples appear in the prompt and can be excluded; a BIRD question.
- **tests/test_api.py**: health, `/ask`, input validation, `/sql` blocking DROP, schema and metrics, the API key, and the rate limit (two requests pass, the third gets 429).
- **tests/test_mcp.py**: the tool list, `run_sql` guarded, schema tools, calling a tool through the server, and the bearer key on HTTP.
- **tests/test_llm_and_evals.py**: unknown provider, prices, SQL extraction, error classification, the free trusted-SQL check, and a full eval scored with a fake model that is right except on revenue questions, checking that accuracy and failure counts come out right.

**Why tests matter here:** the safety rules are the heart of the project. Tests prove that writes are blocked by both walls, and they keep proving it every time the code changes.

# Part 5. Running it

## Daily use

In PowerShell, inside the project folder:

```
uvicorn t2s.api.main:app                 # the API (http://127.0.0.1:8000/docs)
streamlit run src/t2s/ui/app.py          # the web page (http://localhost:8501)
python -m pytest                          # the tests
python evals/run_evals.py --suite tpch --workers 1      # an eval on the local model
python evals/run_evals.py --suite all --check-gold      # free check of trusted SQL
```

## The local model

`.env` points at Ollama with `qwen2.5-coder:7b`, a free model trained for code. The first runs used the general `qwen2.5:7b`; the coder model replaced it on 22 December 2026 because small general models often write SQL that runs but has a subtle mistake, such as a missing join condition. It is free and private (nothing leaves your computer), but slow on a computer without a graphics card, because the processor has to read the whole prompt (about 3,000 tokens of schema and examples). Ollama must be running.

The first test run on 20 December 2026 used 6 TPC-H questions (3 simple, 3 moderate). All 6 matched the trusted answers (100% execution accuracy), at zero cost and with no retries needed. The first question took about 4.6 minutes; the rest took under a minute each (87.7 seconds on average). The speed-up comes from Ollama reusing the schema part of the prompt, which is the same for every question on a database. That is why the schema goes in the system message (see llm/prompts.py). Six questions is a small sample; the larger runs in Part 6 (all 26 TPC-H questions and 50 BIRD questions) show where this model struggles.

To switch back or try another local model: `ollama pull <model>`, then set `LLM_MODEL=<model>` in `.env`.

## With Docker instead

If Docker Desktop is installed, `docker compose up -d` starts everything (Ollama, the model download, the API, the web page and, when `MCP_API_KEY` is set, the MCP server) without installing Python. Part 6 explains each file.

## Switching to Claude or another model later

Change two lines in `.env`, for example `LLM_PROVIDER=anthropic` and `LLM_MODEL=claude-opus-5-5`, then sign in with `ant auth login` or set `ANTHROPIC_API_KEY`. API usage is billed separately from a Claude Pro subscription. Run the same eval again and the dashboard will compare the two models on accuracy and cost.

## Claude Desktop with your Pro plan

Claude Desktop uses your subscription for the conversation and calls the MCP tools on your computer, so exploring and querying the data costs nothing extra.

1. Install Claude Desktop and sign in.
2. Open Settings, then Developer, then Edit Config. This opens `%APPDATA%\Claude\claude_desktop_config.json`.
3. Paste the block from `config/claude_desktop_config.example.json` (or add the `text-to-sql` entry inside an existing `mcpServers` block).
4. Fully quit Claude Desktop (including from the system tray) and start it again.
5. In a new chat, ask: "Use the text-to-sql tools: which 5 countries' customers placed the most order value in the tpch database? Show the SQL you ran."

Claude will call `list_tables`, `describe_table` and `run_sql` itself. The `ask` tool runs the project's own agent, which uses the model in `.env` (Ollama, so it is free but slow).

# Part 6. Deployment, automated testing and published results

These three upgrades turn the project from "works on my computer" into something other people can try, trust and check: it runs anywhere through Docker, every change is tested automatically on GitHub, and its accuracy, cost and speed are measured and published.

## Docker: the same setup on any computer

**Docker** packages an application together with everything it needs (the right Python, libraries, data and start-up commands) into an **image**. Running an image gives a **container**: an isolated mini-computer that behaves the same on your laptop, a server or a cloud host. This removes "it works on my machine" problems.

### scripts/make_tpch.py

The 270 MB TPC-H file is not stored in git (too big), so anywhere else needs a way to recreate it. This script uses DuckDB's built-in TPC-H generator: `INSTALL tpch`, `LOAD tpch`, then `CALL dbgen(sf=1)`. Scale factor 1 gives exactly the same data as your local file (6,001,215 line items), so all trusted answers stay correct. It skips the work if the file already exists, unless you pass `--force`. Docker builds and CI both use it.

### Dockerfile

The recipe for the app image, read top to bottom:

- `FROM python:3.11-slim`: start from a small official Python image.
- `ENV ... T2S_HOME=/app`: settings for Python (no `.pyc` files, unbuffered logs) and the project folder.
- Copy `pyproject.toml`, `README.md` and `src`, then `pip install -e .`. Dependencies are installed before the rest of the files are copied, because Docker caches each step: changing a YAML file later does not force a slow reinstall.
- Copy `config`, `golden`, `evals`, `scripts` and `docker`.
- `RUN python scripts/make_tpch.py`: build the TPC-H data inside the image. The `sed` command removes Windows line endings from the start script, which would otherwise break it on Linux.
- Create a non-root user `app` and switch to it. If someone ever broke in through the app, they would not be an administrator inside the container. Only `metrics/` and `reports/` are writable.
- Default settings for the container: listen on all addresses (`0.0.0.0`, needed inside a container), use Ollama at `http://ollama:11434` (the Ollama container's name in docker-compose).
- `EXPOSE 8000 8501 8765`: the API, web page and MCP ports.
- `HEALTHCHECK`: every 30 seconds Docker calls `/health`; if it stops answering, the container is marked unhealthy and can be restarted.
- `CMD`: run `docker/start.sh`.

### docker/start.sh

Starts three servers in the background: the API (uvicorn), the MCP server over HTTP (only if `MCP_API_KEY` is set, because inside a container it is reachable from outside) and Streamlit. `wait -n` waits until any one of them stops, and then the script exits with an error, so Docker's restart policy brings the whole container back instead of leaving it half-working.

### docker-compose.yml

**Docker Compose** starts several containers that work together, from one file, with `docker compose up -d`:

- `ollama`: the official Ollama image. Models are stored in a named **volume** (`ollama`), so they survive restarts and are downloaded only once.
- `ollama-pull`: a one-time helper that downloads the model (`qwen2.5-coder:7b` by default, or `LLM_MODEL` from `.env`) and exits.
- `app`: built from our Dockerfile. It reads your `.env` if present, points at the `ollama` container, publishes ports 8000, 8501 and 8765, mounts `data/bird` read-only (`:ro`) so the BIRD databases can be used without copying 1.4 GB into the image, and keeps metrics in a volume.

Containers in one compose file can reach each other by service name, which is why the app uses `http://ollama:11434`.

### .dockerignore and .gitattributes

`.dockerignore` keeps `data/`, `.env`, `.git`, reports and caches out of the image: smaller, faster builds, and no secrets baked in. `.gitattributes` makes git always store shell scripts and Dockerfiles with Linux line endings, and treat the PDF as binary.

## A free public demo on Hugging Face Spaces

**Hugging Face Spaces** hosts demo apps for free. A "Docker Space" builds and runs any Dockerfile, with 2 CPUs and 16 GB of memory on the free tier, enough to run a small local model. Spaces expose a single public port (7860) and run containers as user 1000, which shapes the design below.

### deploy/huggingface/Dockerfile

An all-in-one image, because a Space runs one container:

- Starts from the official `ollama/ollama` image (Ubuntu with Ollama installed), then adds Python in a virtual environment (`/opt/venv`) and nginx.
- Creates the user with id 1000 that Spaces require.
- Installs the project and builds TPC-H, as in the main Dockerfile.
- **Bakes the model into the image**: during the build it starts Ollama briefly and pulls `qwen2.5-coder:1.5b` (about 1 GB). The Space then starts without a download. A 1.5-billion-parameter model is used instead of the 7-billion one because the free Space has only 2 CPUs: it answers in tens of seconds rather than minutes, at some cost in accuracy.
- Sets `RATE_LIMIT_PER_MINUTE=10` so one visitor cannot keep the shared CPU busy, and `DEFAULT_DB=tpch` (the BIRD files are too big to ship).
- `ENTRYPOINT []` clears the Ollama image's default command so our start script runs instead.

### deploy/huggingface/start.sh and nginx.conf

The start script launches Ollama (waiting until it answers), the API (with `--root-path /api`, so its docs know they live under `/api`), the MCP server if `MCP_API_KEY` is set, and Streamlit, all on local-only addresses. Then it starts **nginx**, a web server used here as a **reverse proxy**: it is the only thing listening on the public port and forwards each request to the right local server:

- `/api/...` goes to FastAPI (so `/api/docs` is the clickable API page);
- `/mcp` goes to the MCP server, passing the `Authorization` header through;
- everything else goes to Streamlit, with the "Upgrade" headers that Streamlit's live connection (a websocket) needs.

The config writes its temporary files to `/tmp` because nginx is not running as an administrator.

### deploy/huggingface/README.md

A Space's README starts with a YAML block that Hugging Face reads: the title, `sdk: docker` and `app_port: 7860`. The rest is the text visitors see.

### .github/workflows/deploy-hf.yml

Publishes the Space automatically. It runs when you click "Run workflow" on GitHub, and on every push to `main` once the `HF_SPACE` variable is set. It assembles a folder with only what the Space needs (code, config, trusted queries, scripts and the Space's Dockerfile and README at the top level) and `git push`es it to the Space with the `HF_TOKEN` secret. Hugging Face then builds and starts it. The token is stored as a GitHub **secret**, so it never appears in the code or the logs.

## Continuous integration with GitHub Actions

**Continuous integration (CI)** means every change is tested automatically on a fresh machine. **GitHub Actions** runs the steps listed in YAML files under `.github/workflows/` on GitHub's computers whenever you push. A red cross or green tick appears next to each commit.

### .github/workflows/ci.yml

Runs on every push to `main`, every pull request, and by hand. `concurrency` cancels an older run when a newer push arrives. Three **jobs** run on fresh Ubuntu machines:

1. **test**
   - Installs Python 3.11 and the project (with pip's download cache).
   - Restores `data/tpch.duckdb` from the Actions cache, or builds it with `make_tpch.py` the first time. The cache key includes a hash of the script, so changing the script rebuilds the data.
   - Runs all unit tests (`-rs` lists which BIRD tests were skipped and why).
   - Runs every trusted TPC-H query with `--check-gold --min-accuracy 1.0`: if any trusted query stops working, CI fails.
2. **docker**: builds both images (the app image and the all-in-one Space image) without publishing them, so a broken Dockerfile is caught before deployment. Build layers are cached between runs.
3. **eval**: a small **real** eval, with no API key and no cost:
   - Installs Ollama on the CI machine and starts it, restoring the model from cache when possible.
   - Pulls a tiny model (`qwen2.5-coder:1.5b` by default; another can be chosen when running by hand).
   - Runs 6 TPC-H questions with `--min-accuracy 0.4`, a deliberately low quality gate for a tiny model on a shared CPU. It catches serious breakage, such as a prompt change that makes the model stop writing SQL, without failing on normal small-model mistakes.
   - Shows the report on the run page and uploads the report files.

**Why test and eval separately:** unit tests check that the code does what it should, fast and with certainty. Evals check how well the model and prompts work together, which is slower and has some randomness. Both matter.

## Published results

The numbers below come from the eval runner (Part 3) on Sangram's computer on 21 and 22 December 2026, using two free models through Ollama on the processor only. Both models answered exactly the same questions with the same prompts. Every question was graded by running the agent's SQL and the trusted SQL and comparing the rows. Copies of the full reports are in `docs/results/`.

| Benchmark (same questions for both models) | Model | Execution accuracy | Simple / moderate / challenging | Avg latency | p95 latency | Cost |
|---|---|---:|---|---:|---:|---:|
| BIRD dev, 50 random questions (seed 42) | `qwen2.5:7b` | 60.0% | 65% / 64% / 20% | 146 s | 602 s | $0 |
| BIRD dev, 50 random questions (seed 42) | `qwen2.5-coder:7b` | **80.0%** | 85% / 73% / 60% | 125 s | 442 s | $0 |
| TPC-H trusted set, 26 questions | `qwen2.5:7b` | 76.9% | 100% / 82% / 33% | 92 s | 190 s | $0 |
| TPC-H trusted set, 26 questions | `qwen2.5-coder:7b` | 76.9% | 100% / 91% / 17% | 66 s | 217 s | $0 |

**What the numbers say:**

- **A model trained for code writes better SQL.** Swapping `qwen2.5:7b` for `qwen2.5-coder:7b` (a settings change, nothing else) raised BIRD from 60% to 80%, and challenging BIRD questions from 20% to 60%. TPC-H stayed at 76.9%: the coder model did better on moderate questions and worse on challenging ones. That is why the coder model is now the default.
- **Accuracy falls with difficulty.** Challenging questions need several joins, ratios or nested queries, where a small model slips.
- **Most misses are wrong answers, not crashes.** For the old model on BIRD, 16 of 20 misses ran fine but returned different rows. For the coder model, 7 of 10 did. The guard and the read-only connections never had to block anything: the models never tried to change data.
- **Cost per query is zero** because the models run locally. The price table (config/model_prices.yaml) would show the cost of a cloud model on the same run.
- **p95 latency is the honest speed number.** The average hides the slow tail, mostly the first question on each new database, when the model has to read a new schema.
- **Small samples.** With 50 questions, each one moves the score by 2 points; with 26, by almost 4.

## How honest is the score?

**What the model could see.** For each question the prompt holds the database schema, BIRD's hint for that question (BIRD's standard "with evidence" setting), and up to 3 trusted example questions with their SQL, picked by keyword search from the same database. The question being graded and its SQL are always removed from the examples; answers are checked only after the run (the verifier is switched off during evals), and a retry only sends back the database's own error message. But the BIRD examples come from the BIRD dev set itself, and dev has near-twin questions on the same database (for example "how many drivers finished" next to "how many drivers did not finish" on the same date). In this sample 3 questions had an example over 90% similar in wording, and 4 had an example whose SQL returns the same rows; all 7 were answered correctly. So these BIRD scores are **not comparable to the official BIRD leaderboard**, which uses no examples from dev. They are a fair comparison between the two models, which saw the same prompts. For a clean score, run zero-shot with `--examples 0`. The TPC-H examples come from this project's own trusted set; none returns the same rows as the question being graded.

This matters because a score is only useful if it measures what it claims. The project's guard against the worst kind of leak (showing the model the answer it is graded on) is the `exclude_golden_ids` argument in `eval_one()`. The subtler leak (similar questions from the same test set) is why the eval runner has an `--examples` option: `--examples 0` removes all examples and gives a zero-shot score that can be compared with published results.

# Part 7. Design decisions, trade-offs and next steps

## Decisions and why

- **Two safety walls.** The guard catches bad SQL with a clear reason; the read-only connection makes writes impossible even if the guard has a gap. Security that depends on one check is fragile.
- **One agent, many doors.** The API, MCP server, web page and evals all call `Agent.ask()`. No duplicated logic.
- **Model behind an interface.** The agent never imports a vendor SDK, so switching models is a settings change, and evals can compare models fairly.
- **SQLite for BIRD.** Running the benchmark's SQL in the dialect it was written for keeps scores honest.
- **Keyword search (BM25) for examples.** Offline, instant, free and understandable. Embeddings can replace it later behind the same methods.
- **Show the SQL, always.** Trust comes from being checkable.
- **Metrics on every question.** Accuracy, cost, latency and failure types turn "it seems fine" into numbers you can improve.
- **No leakage in evals.** The graded question is always hidden from the model.
- **Free by default, everywhere.** The local model, the CI eval and the Hugging Face Space all run without an API key, so anyone can try the project and every check runs without a bill.

## Known limitations

- The verifier only checks questions that closely match a trusted one; everything else is honestly marked "unverified".
- Very large schemas would make prompts long; a schema-selection step (pick only relevant tables) would help.
- Two BIRD trusted queries (518 and 701) take over 60 seconds and are skipped in evals.
- The local model on CPU is slow: 92 seconds on average for TPC-H and 146 seconds for BIRD, with a p95 of 3 to 10 minutes. A graphics card or a cloud model is much faster.
- The free Hugging Face Space uses an even smaller model (1.5B) to fit its 2 processors, so it is a demo, not a benchmark.

## Ideas for next steps

1. Run BIRD zero-shot (`--examples 0`) to get a score comparable with the official leaderboard.
2. Grow the BIRD sample from 50 questions to the full 1,534 on a faster machine or a cloud model.
3. Add more TPC-H trusted questions from questions people actually ask.
4. Add schema selection for databases with many tables.
5. Add a "self-consistency" step: generate several SQL candidates and pick the result most of them agree on.
6. Move the public demo to a paid Space with a graphics card, or point it at a cloud model, so answers take seconds instead of minutes.
