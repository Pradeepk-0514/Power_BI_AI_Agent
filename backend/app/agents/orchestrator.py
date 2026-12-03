from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from app.agents.analysis_execution_agent import AnalysisExecutionAgent
from app.agents.analysis_plan_agent import AnalysisPlanAgent
from app.agents.dataset_agent import DatasetUnderstandingAgent
from app.agents.insight_agent import InsightGenerationAgent
from app.agents.kpi_agent import KPIGenerationAgent
from app.agents.powerbi_project_generation_agent import PowerBIProjectGenerationAgent
from app.agents.prompt_understanding_agent import PromptUnderstandingAgent
from app.services.dataset_service import dataset_service
from app.services.powerbi_project_builder import PowerBIProjectBuilder


class DashboardOrchestrator:
    def __init__(self) -> None:
        self.dataset_agent = DatasetUnderstandingAgent()
        self.plan_agent = AnalysisPlanAgent()
        self.execution_agent = AnalysisExecutionAgent()
        self.insight_agent = InsightGenerationAgent()
        self.project_agent = PowerBIProjectGenerationAgent()
        self.project_builder = PowerBIProjectBuilder()

    def run(self, dataset_id: str, prompt: str) -> dict[str, Any]:
        dataset = dataset_service.get_dataset(dataset_id)
        if not dataset:
            raise KeyError("Dataset not found")

        profile = dataset.get("profile")
        if not profile:
            raw_path = dataset.get("raw_file_path") or dataset["file_path"]
            cleaned_path = Path(raw_path).with_name(f"cleaned_{dataset_id}.csv")
            profile = self.dataset_agent.analyze(raw_path, cleaned_output_path=str(cleaned_path))
            dataset = dataset_service.update_profile(
                dataset_id,
                profile,
                cleaned_file_path=profile.get("cleaned_file_path"),
                cleaning_report=profile.get("cleaning_report"),
            )

        active_path = dataset.get("cleaned_file_path") or dataset["file_path"]

        prompt_result = PromptUnderstandingAgent(profile).understand(prompt)
        plan_result = self.plan_agent.generate_plan(prompt_result)
        analysis_plan = plan_result.get("analysis_plan", [])

        results = self.execution_agent.execute(active_path, analysis_plan)

        kpi_agent = KPIGenerationAgent(profile)
        raw_kpis = kpi_agent.generate(prompt, prompt_result.get("entities"))
        kpis = self.execution_agent.compute_kpi_values(active_path, raw_kpis, profile)

        insights = self.insight_agent.generate(results)
        charts = self._charts(analysis_plan, results, profile)
        title = self._title(prompt, profile)
        filter_dimensions = self._filter_dimensions(profile)

        dashboard = {
            "dashboard_title": title,
            "pages": [
                {
                    "page_number": 1,
                    "page_name": "Overview",
                    "visuals": charts,
                    "kpis": kpis,
                }
            ],
        }

        project = self.project_agent.generate(profile, dashboard)
        project["files"] = self._inject_measure_metadata(project["project_name"], project["files"], profile, kpis)
        build = self.project_builder.build(project["project_name"], project["files"])
        zip_path = self._zip_project(project["project_name"], Path(build["project_directory"]))

        # Cache latest run metadata on dataset for fast interactive cross-filtering
        dataset["last_run"] = {
            "prompt": prompt,
            "analysis_plan": analysis_plan,
            "kpis": raw_kpis,
        }

        return {
            "dataset_id": dataset_id,
            "prompt": prompt,
            "title": title,
            "intent": prompt_result.get("intent"),
            "entities": prompt_result.get("entities", {}),
            "raw_entities": prompt_result.get("raw_entities", []),
            "entity_extraction": prompt_result.get("entity_extraction", {}),
            "dax_generation": kpi_agent.last_generation_meta,
            "cleaning_report": profile.get("cleaning_report", {}),
            "profile_summary": {
                "rows": profile.get("rows"),
                "columns": profile.get("columns"),
                "numeric_columns": profile.get("numeric_columns", []),
                "categorical_columns": profile.get("categorical_columns", []),
                "date_columns": profile.get("date_columns", []),
                "column_formats": profile.get("column_formats", {}),
            },
            "filter_dimensions": filter_dimensions,
            "analysis_plan": analysis_plan,
            "results": results,
            "kpis": kpis,
            "insights": insights,
            "dashboard": dashboard,
            "project_name": project["project_name"],
            "project_directory": build["project_directory"],
            "files_created": build["files_created"],
            "created_files": build["created_files"],
            "pbip_zip": str(zip_path),
        }

    def filter_dashboard(self, dataset_id: str, filters: dict[str, Any]) -> dict[str, Any]:
        dataset = dataset_service.get_dataset(dataset_id)
        if not dataset:
            raise KeyError("Dataset not found")
        profile = dataset.get("profile")
        if not profile:
            raise ValueError("Dataset has not been analyzed yet")
        last_run = dataset.get("last_run")
        if not last_run:
            raise ValueError("No generated dashboard found for this dataset yet")

        active_path = dataset.get("cleaned_file_path") or dataset["file_path"]
        analysis_plan = last_run["analysis_plan"]
        raw_kpis = last_run["kpis"]

        results = self.execution_agent.execute(active_path, analysis_plan, filters=filters)
        kpis = self.execution_agent.compute_kpi_values(active_path, raw_kpis, profile, filters=filters)
        insights = self.insight_agent.generate(results)
        charts = self._charts(analysis_plan, results, profile)

        return {
            "dataset_id": dataset_id,
            "active_filters": filters,
            "kpis": kpis,
            "charts": charts,
            "results": results,
            "insights": insights,
        }

    @staticmethod
    def _charts(plan: list[dict[str, Any]], results: list[dict[str, Any]], profile: dict[str, Any]) -> list[dict[str, Any]]:
        charts: list[dict[str, Any]] = []
        column_formats = profile.get("column_formats", {})
        for index, (step, result) in enumerate(zip(plan, results)):
            rows = result.get("rows", [])
            metric = step.get("metric")
            group_by = step.get("group_by")
            gran = step.get("time_granularity")

            chart_type = step.get("chart_type")
            if not chart_type:
                if gran:
                    chart_type = "line_chart"
                elif 2 <= len(rows) <= 6 and index % 2 == 1:
                    chart_type = "donut_chart"
                elif len(rows) > 8:
                    chart_type = "horizontal_bar_chart"
                else:
                    chart_type = "bar_chart"
            elif chart_type == "donut_chart" and len(rows) > 9:
                chart_type = "horizontal_bar_chart"

            value_format = column_formats.get(str(metric), "number")
            agg = str(step.get("aggregation", "sum"))
            if agg in {"count", "distinct_count"}:
                value_format = "integer"

            metric_label = str(metric or "Value").replace("_", " ").title()
            dim_label = str(group_by or "Total").replace("_", " ").title()
            title = (
                f"{gran.title()} {metric_label} Trend"
                if gran
                else f"{metric_label} by {dim_label}"
            )

            charts.append({
                "visual_id": f"visual_{index + 1}",
                "title": title,
                "visual_type": chart_type,
                "x_axis": group_by,
                "y_axis": metric,
                "aggregation": agg,
                "value_format": value_format,
                "total": result.get("total", 0.0),
                "average": result.get("average", 0.0),
                "data": rows if rows else ([{str(metric): result.get("value", 0)}] if "value" in result else []),
                "configuration": {
                    "chart_type": chart_type,
                    "x_axis": group_by,
                    "y_axis": metric,
                    "aggregation": agg,
                    "value_format": value_format,
                    "interactions": {"tooltip": True, "cross_filter": True},
                },
                "position": {
                    "x": (index % 2) * 600,
                    "y": (index // 2) * 350,
                    "width": 560,
                    "height": 300,
                },
            })
        return charts

    @staticmethod
    def _filter_dimensions(profile: dict[str, Any]) -> list[dict[str, Any]]:
        dims: list[dict[str, Any]] = []
        stats = profile.get("column_stats", {})
        cardinality = profile.get("cardinality", {})
        for col in profile.get("categorical_columns", []):
            card = cardinality.get(col, 0)
            if 2 <= card <= 15:
                vals = stats.get(col, {}).get("top_values", [])
                if vals:
                    dims.append({"column": col, "values": vals})
        return dims[:4]

    @staticmethod
    def _title(prompt: str, profile: dict[str, Any]) -> str:
        words = prompt.strip().split()
        if not words:
            return f"{profile.get('filename', 'Dataset')} Dashboard"
        cleaned = " ".join(words[:8]).rstrip(".,;:")
        return f"{cleaned.title()} Dashboard" if "dashboard" not in cleaned.lower() else cleaned.title()

    @staticmethod
    def _inject_measure_metadata(
        project_name: str,
        files: list[dict[str, Any]],
        profile: dict[str, Any],
        kpis: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        tmdl_file = next((item for item in files if str(item.get("path", "")).endswith("Dataset.tmdl")), None)
        if tmdl_file and kpis:
            measure_blocks = []
            for idx, k in enumerate(kpis, start=1):
                expr = k.get("expression")
                if not expr:
                    continue
                name = str(k["name"]).replace("'", "''")
                fmt = k.get("format_string") or "#,##0.00"
                measure_blocks.append(
                    f"\n    measure '{name}' = {expr}\n"
                    f"        formatString: {fmt}\n"
                    f"        lineageTag: 00000000-0000-0000-0001-{idx:012d}\n"
                )
            tmdl_file["content"] += "".join(measure_blocks)

        # Also emit model.json in .SemanticModel for structured JSON semantic inspection
        model_json = {
            "name": "SemanticModel",
            "compatibilityLevel": 1600,
            "model": {
                "culture": "en-US",
                "tables": [
                    {
                        "name": profile.get("table_name", "Dataset"),
                        "columns": [
                            {
                                "name": col,
                                "dataType": profile.get("data_types", {}).get(col, "string"),
                            }
                            for col in profile.get("column_names", [])
                        ],
                        "measures": [
                            {
                                "name": k["name"],
                                "expression": k["expression"],
                                "formatString": k.get("format_string", "#,##0.00"),
                                "description": k.get("description", ""),
                            }
                            for k in kpis
                            if k.get("expression")
                        ],
                    }
                ],
            },
        }
        files.append({
            "path": f"{project_name}.SemanticModel/model.json",
            "content": json.dumps(model_json, indent=2),
        })
        return files

    def _zip_project(self, project_name: str, directory: Path) -> Path:
        zip_path = directory.parent / f"{project_name}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in directory.rglob("*"):
                if file.is_file():
                    archive.write(file, file.relative_to(directory.parent))
        return zip_path


orchestrator = DashboardOrchestrator()
