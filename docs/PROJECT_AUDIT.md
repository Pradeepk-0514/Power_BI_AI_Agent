# Milestone 1 - Project Audit

## Repository structure

- `backend/app/main.py`: FastAPI application and route registration.
- `backend/app/api/`: HTTP endpoints for datasets, prompts, execution, charts, dashboards, insights, and Power BI.
- `backend/app/agents/`: Rule-based and analytical agent implementations.
- `backend/app/services/`: In-memory dataset storage and Power BI project file builder.
- `backend/app/schemas/`: Pydantic request and response models.
- `backend/generated_projects/`: Generated PBIP project output.
- `backend/uploads/`: Uploaded dataset files.
- `frontend/`: React frontend directories, but no application entry point or package manifest.
- `tests/`: No existing automated test suite.

## Implemented or partially implemented features

- FastAPI application starts and registers all current routers.
- CSV upload and dataset profiling through the dataset and upload APIs.
- Rule-based prompt understanding and analysis-plan generation.
- Data execution for CSV data in at least some agent implementations.
- KPI, insight, chart, dashboard, and Power BI project endpoints exist.
- A PBIP/TMDL-oriented file builder writes generated project files to disk.

## Critical audit findings

1. `main.py` registered the upload and visualization routers multiple times, producing duplicate OpenAPI routes.
2. Dataset state is held only in a process-local dictionary, so it is lost on restart and cannot support users or shared workers.
3. Uploaded filenames were reused as server filenames, allowing path traversal and filename collisions.
4. Excel upload is advertised, but the dataset, execution, and orchestration paths primarily reject or do not support `.xlsx` and `.xls`.
5. Some agent modules have duplicate implementations with different interfaces (`chart_agent`/`chart_configuration_agent`, `dashboard_agent`/`dashboard_plan_agent`, and two Power BI project agent implementations).
6. The central orchestrator exists but is empty.
7. The project generation endpoint contains substantial duplicate prompt interpretation and bypasses the standard orchestrator.
8. Several endpoints catch broad exceptions and expose raw exception text.
9. PBIP/TMDL compatibility is unverified and should not be presented as fully validated until tested in Power BI Desktop.
10. No authentication, authorization, database persistence, migration, or user ownership model exists.
11. The requirements file was UTF-16 encoded and pinned package versions that are not reliable across supported Python environments.
12. The frontend has no package manifest or functional application pages.
13. Automated tests do not exist.
14. The dataset service is not thread-safe and is inaccessible from separate application processes.

## Architecture recommendations

- Preserve the existing FastAPI endpoint surface for compatibility while introducing a shared orchestrator.
- Move persisted entities to SQLAlchemy models and use a repository/service layer for datasets and dashboards.
- Use one canonical implementation for prompt understanding, planning, execution, insights, visualization, and PBIP generation.
- Separate deterministic pandas calculations from optional LLM explanations.
- Define one Pydantic contract per API domain and remove ad-hoc dictionaries at route boundaries.
- Generate uploads under UUID-based names and keep original filenames in metadata.
- Keep dataset profiles and analytical results in persistent storage.
- Build the React/Vite frontend only after stabilizing and testing backend contracts.

## Milestone 1 implementation plan

1. Remove duplicate route registration.
2. Normalize dependency declarations.
3. Make uploaded paths safe and collision-resistant.
4. Add baseline smoke tests for application startup and 404 behavior.
5. Validate every Python source file and import the FastAPI application.
6. Document remaining integration gaps and then begin shared service/orchestrator work.

## Milestone 2 status

- Implemented a canonical `AnalyticsOrchestrator` in `backend/app/agents/orchestrator.py`.
- Added `POST /api/analytics/orchestrate` for one coordinated understand-plan-validate-execute-insight-chart workflow.
- Added clarification responses when prompts cannot be mapped to a supported analysis plan.
- Added CSV and Excel loading support to dataset profiling and deterministic execution.
- Added focused tests for successful trend execution and unknown-prompt clarification.
