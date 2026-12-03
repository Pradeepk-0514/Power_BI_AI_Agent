from typing import Dict, List


class AnalysisPlanAgent:
    """Converts grounded prompt tasks into executable analysis plan steps."""

    def generate_plan(self, prompt_result: Dict) -> Dict:
        tasks = prompt_result.get("tasks", [])
        analysis_plan: List[Dict] = []

        for index, task in enumerate(tasks, start=1):
            step = {
                "step": index,
                "operation": "aggregate",
                "metric": task.get("metric"),
                "aggregation": task.get("operation", "sum"),
                "group_by": task.get("dimension"),
                "time_granularity": task.get("time_granularity"),
                "analysis_type": task.get("analysis", "general"),
                "filter_condition": task.get("filter_condition"),
                "chart_type": task.get("chart_type"),
                "sort_order": task.get("sort_order", "desc"),
                "limit": task.get("limit", 12),
            }
            analysis_plan.append(step)

        return {
            "intent": prompt_result.get("intent", "unknown"),
            "analysis_plan": analysis_plan,
        }
