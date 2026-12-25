# AI Document Assistant

Upload PDF, Word and text files, then ask questions about them. Every answer points to the document and page it came from. Everything stays on your own computer.

![A question, its answer and the matching source passages](docs/screenshot.png)

## How it answers

| Mode | What you get |
|---|---|
| Without a model (default) | The sentences that match your question best, word for word |
| With a local [Ollama](https://ollama.com) model | A written answer based on the matching passages |

In both modes the passages come from a full-text search that also finds other forms of a word, so "refund" finds "refunded". If the documents do not seem to contain the answer, the app says so.

**Stack:** Python, FastAPI, SQLite full-text search, React, TypeScript, Vite

## Set up

You need **Python 3.11 or newer** and **Node.js 22.18 or newer**.

**1. Build the web page** (from the project folder)

```bash
cd frontend
npm ci
npm run build
cd ..
```

**2. Install the server**

macOS and Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Windows (PowerShell):

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

**3. Choose a password.** Open `backend/.env` and set `APP_PASSWORD` to at least 12 characters. The server does not start without it.

```bash
uvicorn app.main:create_app --factory --port 8000 --no-proxy-headers
```

Open http://localhost:8000.

Add `samples/employee-handbook.txt`, an invented document, and ask "How many days of annual leave do I get?"

### Written answers with Ollama

1. Install Ollama and run `ollama pull llama3.2`.
2. Set `OLLAMA_MODEL=llama3.2` in `backend/.env`.
3. Start the server again.

With Docker, also set `OLLAMA_URL=http://host.docker.internal:11434`.

### With Docker instead

Create `backend/.env` from `backend/.env.example` and set `APP_PASSWORD` first.

```bash
docker compose up --build
```

### While changing the code

Run the server with `--reload` in one terminal and `npm run dev` in `frontend` in another. Then open the address that Vite prints. It passes API calls on to port 8000.

## Tests

| Part | Tests | Command |
|---|---|---|
| Server | 70 (95% coverage) | `cd backend`, `pip install -r requirements-dev.txt`, `pytest` |
| Web page | 12 | `cd frontend`, `npm test` |

The server tests fail if coverage drops below 90%. GitHub Actions runs all tests on every push, together with a linter, a security scan (Bandit), checks for known vulnerabilities (pip-audit, npm audit) and a Docker build.

## Settings

Set these in `backend/.env`.

| Name | Default | Meaning |
|---|---|---|
| `APP_PASSWORD` | none | Required, at least 12 characters |
| `SESSION_HOURS` | `12` | How long a login lasts |
| `COOKIE_SECURE` | `false` | Set to `true` with HTTPS |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Host names the server answers to |
| `DATABASE_PATH` | `documents.db` | SQLite file |
| `MAX_UPLOAD_MB` | `20` | Largest file |
| `MAX_DOCUMENTS` | `200` | Largest number of documents |
| `EXTRACT_TIMEOUT_SECONDS` | `60` | Longest time to read one file |
| `OLLAMA_MODEL` | empty | Model for written answers |
| `OLLAMA_URL` | `http://localhost:11434` | Address of Ollama |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Longest wait for the model |

## API

Everything except `health` and `login` needs the session cookie. Requests that change something also need the header `X-Requested-With: app`.

| Request | Purpose |
|---|---|
| `GET /api/health` | Server status |
| `POST /api/login`, `POST /api/logout` | Session |
| `GET /api/documents`, `POST /api/documents` | List, add (form field `file`) |
| `DELETE /api/documents/<id>` | Delete a document and its text |
| `POST /api/ask` | JSON with `question` and optionally `document_ids` |

## Security

- Files are read in a separate process with a time limit, and a memory limit on Linux. A damaged or hostile file cannot take the server down.
- The content of a file must match its type. Oversized Word archives are refused, and Word files cannot pull in files from the server.
- Only the extracted text is stored, not the file. It is not encrypted, so protect the database file like the documents themselves.
- Documents are sent to the model as untrusted data, and citations to sources that do not exist are removed. A model can still be wrong or misled, so check the source.
- The session cookie is `HttpOnly` and `SameSite=Strict`. Login attempts are limited to 5 per minute and address.
- All SQL uses parameters, and answers are shown as text, never as HTML.

If other people should reach it, put it behind a reverse proxy that provides HTTPS, set `COOKIE_SECURE=true` and add the host name to `ALLOWED_HOSTS`. Replace `--no-proxy-headers` with `--forwarded-allow-ips=<address of the proxy>` so that login limits see the real visitor addresses.

## Project layout

```
backend/app/
  extract.py    reads PDF, DOCX and TXT in a separate process
  words.py      sentences and word stems
  library.py    stores passages and searches them
  answer.py     builds answers with sources
  auth.py       login and sessions
  main.py       API
frontend/src/   web page and its tests
```

## Limits

- Scanned pages contain no text. Run text recognition (OCR) on them first.
- The word matching is made for English. Other languages work, but only exact word forms match reliably.
- Without a model, answers match words and not meaning. A question that shares words with an unrelated sentence can bring up that sentence.
- Each question stands alone. The app does not remember earlier ones.
- Everyone who knows the password sees the same documents.
