# Power BI AI Agent

A FastAPI multi-agent dashboard generator. Upload CSV/XLSX data, enter a natural-language dashboard brief, and receive an interactive web dashboard plus a generated Power BI Project (`.pbip`) ZIP export.

## What changed

- Added a shared Hugging Face client for `urchade/gliner_medium-v2.1` entity extraction and `deepseek-ai/DeepSeek-V3.2` DAX generation.
- Added semantic-model-aware mapping: only uploaded table and column names are used in plans and DAX.
- Added deterministic fallbacks so local generation still works when `HF_TOKEN` is absent or GLiNER is not provider-deployed.
- Added `DashboardOrchestrator` for upload → profile → prompt entities → analysis plan → local execution → KPI/DAX → dashboard → PBIP/TMDL → ZIP.
- Added a responsive frontend at `/app/` with Chart.js tooltips, KPI cards, entity traceability, and PBIP download.
- Added CSV and Excel ingestion, safe upload names, CORS, and a clean FastAPI entrypoint.

## Run in VS Code

```bash
cd Power_BI_AI_Agent
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
# .venv\\Scripts\\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
cp .env.example .env   # Windows: copy .env.example .env
# edit .env and set HF_TOKEN

cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/app/` for the UI, or `http://127.0.0.1:8000/docs` for Swagger.

## API flow

1. `POST /api/upload` with a multipart `file`.
2. `POST /api/dataset/{dataset_id}/analyze`.
3. `POST /api/orchestrate` with `{ "dataset_id": "...", "prompt": "Show monthly sales trend by region" }`.
4. Download `GET /api/projects/{project_name}/download`.

The response also contains chart data, generated measures, analysis results, extraction provenance, project directory, and created file paths.

## Hugging Face note

DeepSeek V3.2 is called through Hugging Face's OpenAI-compatible router. The exact GLiNER model is attempted through the HF inference route, but its model card currently indicates that it is not provider-deployed. The app exposes `entity_extraction.provider` and falls back to semantic-column matching instead of failing the whole request. For production GLiNER inference, point `HF_INFERENCE_BASE_URL` at a compatible dedicated endpoint or provider deployment.

## PBIP compatibility

The generator writes a PBIP-oriented report/semantic-model structure and TMDL measures. Open the exported project in a current Power BI Desktop version and validate/adjust any tenant-specific schema requirements before production publishing.
