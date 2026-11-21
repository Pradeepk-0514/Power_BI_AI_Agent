# Power_BI_AI_Agent

## Quick start

### Backend

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

The API documentation is available at `http://127.0.0.1:8000/docs`.

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## Environment variables

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy database URL | Local SQLite database |
| `AUTH_SECRET` | JWT signing secret | Development-only secret |
| `CORS_ORIGINS` | Comma-separated frontend origins | Local Vite origins |
| `MAX_UPLOAD_BYTES` | Maximum dataset upload size | 25 MB |
| `LLM_PROVIDER` | `gemini`, `openai`, or `ollama` | `ollama` |
| `OPENAI_API_KEY` | OpenAI API key | None |
| `OPENAI_MODEL` | OpenAI model | `gpt-4o-mini` |
| `GEMINI_API_KEY` | Gemini API key | None |
| `GEMINI_MODEL` | Gemini model | `gemini-1.5-flash` |
| `OLLAMA_BASE_URL` | Ollama server URL | `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Ollama model | `llama3.2` |
| `VITE_API_URL` | Frontend backend URL | `http://127.0.0.1:8000` |

## LLM behavior

The orchestrator performs deterministic dataset calculations with pandas. Optional LLM
providers are used only to explain already-generated verified results and must never be
used to invent metrics or values.