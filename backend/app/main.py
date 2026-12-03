from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agents.orchestrator import orchestrator
from app.agents.prompt_understanding_agent import PromptUnderstandingAgent
from app.api.upload import router as upload_router
from app.services.dataset_service import dataset_service


class PromptRequest(BaseModel):
    dataset_id: str
    prompt: str = Field(..., min_length=3)


class FilterRequest(BaseModel):
    dataset_id: str
    filters: dict[str, Any] = Field(default_factory=dict)


app = FastAPI(
    title="Power BI AI Agent",
    version="2.1.0",
    description="Upload a dataset, auto-clean & profile it, and generate an interactive BI dashboard + PBIP project.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(upload_router)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
INDEX_FILE = FRONTEND_DIR / "index.html"


@app.get("/")
def root():
    if INDEX_FILE.exists():
        return RedirectResponse(url="/app/")
    return {"message": "Power BI AI Agent is running", "docs": "/docs"}


@app.get("/health")
def health():
    return {"status": "ok", "frontend_available": INDEX_FILE.exists()}


@app.post("/api/prompt/analyze")
def analyze_prompt(request: PromptRequest):
    dataset = dataset_service.get_dataset(request.dataset_id)
    if not dataset:
        raise HTTPException(404, "Dataset not found")
    if not dataset.get("profile"):
        raise HTTPException(400, "Dataset has not been analyzed yet")
    result = PromptUnderstandingAgent(dataset["profile"]).understand(request.prompt)
    return {"dataset_id": request.dataset_id, "prompt": request.prompt, **result}


@app.post("/api/orchestrate")
def orchestrate(request: PromptRequest):
    try:
        return orchestrator.run(request.dataset_id, request.prompt)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"Dashboard generation failed: {exc}")


@app.post("/api/filter")
def filter_dashboard(request: FilterRequest):
    try:
        return orchestrator.filter_dashboard(request.dataset_id, request.filters)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"Cross-filtering failed: {exc}")


@app.get("/api/projects/{project_name}/download")
def download_project(project_name: str):
    base = Path(__file__).resolve().parents[1] / "generated_projects"
    safe_name = Path(project_name).name
    path = base / f"{safe_name}.zip"
    if not path.exists():
        raise HTTPException(404, "PBIP export not found")
    return FileResponse(path, filename=path.name, media_type="application/zip")


if FRONTEND_DIR.exists():
    app.mount("/app", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
