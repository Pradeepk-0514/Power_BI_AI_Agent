from typing import Any, Dict

from app.agents.analysis_plan_agent import AnalysisPlanAgent
from app.agents.chart_configuration_agent import ChartConfigurationAgent
from app.agents.execution_agent import DataExecutionAgent
from app.agents.insight_agent import InsightGenerationAgent
from app.agents.kpi_agent import KPIGenerationAgent
from app.agents.prompt_understanding_agent import PromptUnderstandingAgent
from app.agents.validation_agent import PromptValidationAgent
from app.agents.visualization_agent import VisualizationRecommendationAgent


class AnalyticsOrchestrator:
    """Coordinates the existing agents through one deterministic workflow."""

    def __init__(self) -> None:
        self.plan_agent = AnalysisPlanAgent()
        self.execution_agent = DataExecutionAgent()
        self.validation_agent = PromptValidationAgent()
        self.insight_agent = InsightGenerationAgent()
        self.visualization_agent = VisualizationRecommendationAgent()
        self.chart_agent = ChartConfigurationAgent()

    def run(
        self,
        dataset: Dict[str, Any],
        prompt: str,
    ) -> Dict[str, Any]:
        profile = dataset.get("profile")
        if profile is None:
            raise ValueError("Dataset has not been analyzed yet")

        prompt_result = PromptUnderstandingAgent(profile).generate(prompt)
        plan_result = self.plan_agent.generate_plan(prompt_result)
        analysis_plan = plan_result["analysis_plan"]

        if not analysis_plan:
            return {
                "status": "needs_clarification",
                "dataset_id": dataset["dataset_id"],
                "prompt": prompt,
                "intent": "general_query",
                "clarification": [{
                    "step": 0,
                    "field": "prompt",
                    "value": prompt,
                    "message": (
                        "The prompt could not be mapped to a supported "
                        "metric or dimension. Please specify a dataset "
                        "column and an operation or analysis type."
                    ),
                }],
                "analysis_plan": [],
                "kpis": [],
                "execution_results": [],
                "insights": [],
                "visualizations": [],
                "charts": [],
            }

        validation = self.validation_agent.validate(
            profile,
            analysis_plan,
            prompt,
        )

        if not validation["valid"]:
            return {
                "status": "needs_clarification",
                "dataset_id": dataset["dataset_id"],
                "prompt": prompt,
                "intent": plan_result["intent"],
                "clarification": validation["issues"],
                "analysis_plan": analysis_plan,
                "kpis": [],
                "execution_results": [],
                "insights": [],
                "visualizations": [],
                "charts": [],
            }

        kpis = KPIGenerationAgent(profile).generate(prompt)
        execution_results = self.execution_agent.execute(
            dataset["file_path"],
            analysis_plan,
        )
        insights = self.insight_agent.generate(execution_results)
        visualizations = self.visualization_agent.generate(
            profile,
            analysis_plan,
        )
        charts = self.chart_agent.generate(profile, visualizations)
        for chart, result in zip(charts, execution_results):
            chart["data"] = result.get("rows", [])
            if "value" in result:
                chart["data"] = [{"value": result["value"]}]

        return {
            "status": "completed",
            "dataset_id": dataset["dataset_id"],
            "prompt": prompt,
            "intent": plan_result["intent"],
            "clarification": [],
            "analysis_plan": analysis_plan,
            "kpis": kpis,
            "execution_results": execution_results,
            "insights": insights,
            "visualizations": visualizations,
            "charts": charts,
        }