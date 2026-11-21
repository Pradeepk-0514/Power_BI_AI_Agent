from fastapi.testclient import TestClient
from pathlib import Path
import tempfile

import pandas as pd

from app.main import app
from app.services.dataset_service import dataset_service


client = TestClient(app)


def test_root_and_health():
    root_response = client.get("/")
    health_response = client.get("/health")

    assert root_response.status_code == 200
    assert root_response.json()["message"] == "AI Dashboard Backend Running"
    assert health_response.status_code == 200
    assert health_response.json()["status"] == "Backend is running"


def test_unknown_dataset_returns_not_found():
    response = client.get("/api/dataset/not-a-real-dataset")

    assert response.status_code == 404
    assert response.json()["detail"] == "Dataset not found"


def test_orchestrator_executes_sales_trend():
    with tempfile.TemporaryDirectory() as directory:
        file_path = Path(directory) / "sales.csv"
        pd.DataFrame({
            "Order_Date": ["2026-01-10", "2026-01-20", "2026-02-10"],
            "Region": ["East", "West", "East"],
            "Sales": [100.0, 150.0, 200.0],
        }).to_csv(file_path, index=False)

        dataset = dataset_service.register_dataset(
            filename="sales.csv",
            file_path=str(file_path),
        )
        dataset_service.update_profile(
            dataset["dataset_id"],
            {
                "filename": "sales.csv",
                "rows": 3,
                "columns": 3,
                "column_names": ["Order_Date", "Region", "Sales"],
                "numeric_columns": ["Sales"],
                "categorical_columns": ["Region"],
                "date_columns": ["Order_Date"],
                "text_columns": [],
                "missing_values": {},
            },
        )

        response = client.post(
            "/api/analytics/orchestrate",
            json={
                "dataset_id": dataset["dataset_id"],
                "prompt": "Show monthly sales trend",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["execution_results"][0]["metric"] == "Sales"
    assert body["execution_results"][0]["rows"]
    assert body["charts"][0]["x_axis"]["field"] == "Order_Date"


def test_orchestrator_requests_clarification_for_unknown_prompt():
    dataset = {
        "dataset_id": "test-unknown",
        "file_path": "",
        "profile": {
            "filename": "sales.csv",
            "column_names": ["Order_Date", "Region", "Sales"],
            "numeric_columns": ["Sales"],
            "categorical_columns": ["Region"],
            "date_columns": ["Order_Date"],
        },
    }
    dataset_service.datasets["test-unknown"] = dataset

    response = client.post(
        "/api/analytics/orchestrate",
        json={
            "dataset_id": "test-unknown",
            "prompt": "Find unusual patterns",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "needs_clarification"


def test_register_and_login():
    email = "milestone2@example.com"
    register = client.post(
        "/api/auth/register",
        json={
            "name": "Milestone User",
            "email": email,
            "password": "strong-password",
        },
    )
    assert register.status_code in {200, 409}

    login = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": "strong-password",
        },
    )
    assert login.status_code == 200
    assert login.json()["access_token"]
