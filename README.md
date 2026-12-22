# Lexara

Lexara is a multilingual document Q&A and research app. Upload a PDF, DOCX, or TXT file, ask a question, and open the source references alongside the answer.

**[Open the live app](https://lexara-top.vercel.app)** · **[Backend guide](backend/README.md)**

Choose **Try the demo** on the landing page to replay locally recorded retrieval on synthetic documents, inspect the exact passages, and try no-evidence and interrupted states. The replay sends no AI requests and requires no account. [Reproduce the recording and see what it measures](docs/reviewer-retrieval.md). Sign up to try document chat in your own workspace. The API runs on Render’s free tier, so the first request after inactivity can take about a minute.

## Try document Q&A

1. Save this sample as `travel-policy.txt` and upload it to your workspace.

   > Travel policy, section 2. Submit a travel-expense claim within 30 calendar days of returning. Attach a receipt for any individual expense over $25.

2. Wait until the document is ready, then ask “When is my travel-expense claim due, and when do I need a receipt?”
3. Check the answer for the 30-day deadline and $25 receipt threshold. Open **References** to see which file Lexara retrieved.
4. Ask a question the file cannot answer, such as “What is the daily hotel allowance?” A grounded answer should say the document does not provide that information.

## How retrieval works

1. FastAPI accepts a file up to 10 MB and queues background indexing. The worker extracts passages, batches embedding requests, and writes the chunks and vectors to PostgreSQL.
2. For each question, Lexara checks workspace access, embeds the question, and combines pgvector cosine search with BM25 keyword ranking using reciprocal rank fusion. A cross-encoder reranker can be enabled through configuration.
3. The model receives the selected document excerpts and recent conversation history. The streaming chat endpoint returns both the answer and the retrieved sources.

The app also includes legal corpus search, web-assisted research with Tavily, an admin dashboard, and Paddle billing integration. Legal corpus search requires indexed legal documents. Web-assisted research requires a Tavily API key.

## Run locally

Prerequisites are Python 3.11, Node.js 24, and PostgreSQL with the pgvector extension available.

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Fill in `DATABASE_URL`, `OPENAI_API_KEY`, and a generated `JWT_SECRET_KEY` in `backend/.env`. The embedding model must produce the 1536 dimensions used by the database schema.

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

In a second terminal, from the repository root:

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

Open [the frontend](http://localhost:5173) or [the local API docs](http://localhost:8000/docs).

## Verify changes

From `backend/`, activate the virtual environment and run:

```bash
python -m pip install pytest pytest-asyncio
python -m pytest -q
```

From `frontend/`:

```bash
npm ci
npm run lint
npm test
npm run build
```

For the read-only production revision check and rollout limits, see [release verification](docs/release-verification.md).
