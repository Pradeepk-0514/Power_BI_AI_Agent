from __future__ import annotations

import re
from typing import Any, Dict, List

from app.services.huggingface_client import hf_client


class KPIGenerationAgent:
    """Generates Power BI DAX measures using DeepSeek-V3.2 with grounded deterministic fallback."""

    def __init__(self, profile: Dict[str, Any]):
        self.profile = profile
        self.numeric_columns: list[str] = profile.get("numeric_columns", [])
        self.date_columns: list[str] = profile.get("date_columns", [])
        self.categorical_columns: list[str] = profile.get("categorical_columns", [])
        self.text_columns: list[str] = profile.get("text_columns", [])
        self.column_formats: dict[str, str] = profile.get("column_formats", {})
        self.column_stats: dict[str, dict[str, Any]] = profile.get("column_stats", {})
        self.sample_rows: list[dict[str, Any]] = profile.get("sample_rows", [])
        self.table_name: str = profile.get("table_name", "Dataset")
        self.last_generation_meta: dict[str, Any] = {
            "provider": "deterministic_fallback",
            "model": hf_client.dax_model,
            "reason": None,
        }

    def generate(self, prompt: str, entities: dict[str, Any] | None = None) -> List[Dict[str, Any]]:
        requested = entities or {}
        measures = self._deepseek_measures(prompt, requested)
        if not measures:
            measures = self._fallback_measures(prompt, requested)
        return measures

    def _deepseek_measures(self, prompt: str, entities: dict[str, Any]) -> list[dict[str, Any]]:
        schema = {
            "type": "object",
            "properties": {
                "measures": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "metric": {"type": "string"},
                            "aggregation": {"type": "string"},
                            "expression": {"type": "string"},
                            "format_string": {"type": "string"},
                            "description": {"type": "string"},
                            "business_meaning": {"type": "string"},
                        },
                    },
                }
            },
        }
        system_msg = (
            "You are a senior Power BI Semantic Model & DAX architect. "
            "Generate production-grade, valid DAX measures strictly grounded in the provided dataset schema. "
            "Use CALCULATE, SUM, SUMX, AVERAGE, DIVIDE, DISTINCTCOUNT, DATEADD where appropriate. "
            "Return ONLY valid JSON with a top-level 'measures' array."
        )
        user_msg = (
            f"Table: {self.table_name}\n"
            f"Numeric columns: {self.numeric_columns}\n"
            f"Date columns: {self.date_columns}\n"
            f"Categorical columns: {self.categorical_columns}\n"
            f"Column formats: {self.column_formats}\n"
            f"Sample rows: {self.sample_rows[:3]}\n"
            f"GLiNER/grounded entities: {entities}\n"
            f"User request: {prompt}\n\n"
            "Return JSON: {\"measures\": [{\"name\": string, \"metric\": string (exact numeric column or 'ratio' or 'count'), "
            "\"aggregation\": \"sum|average|min|max|count|distinct_count|ratio\", "
            "\"expression\": string (using 'Dataset'[ColumnName] syntax), "
            "\"format_string\": string (e.g. \"$#,##0.00\" or \"0.0%\" or \"#,##0\"), "
            "\"description\": string, \"business_meaning\": string}]}. Generate 4 to 6 high-value measures."
        )
        meta = hf_client.generate_json_with_meta(system_msg, user_msg, schema=schema)
        self.last_generation_meta = {
            "provider": "huggingface_deepseek" if meta.get("available") else "deterministic_fallback",
            "model": meta.get("model", hf_client.dax_model),
            "reason": meta.get("reason"),
        }
        result = meta.get("data")
        if not result:
            return []

        all_cols = set(self.numeric_columns + self.date_columns + self.categorical_columns + self.text_columns)
        output: list[dict[str, Any]] = []
        for item in result.get("measures", []):
            if not isinstance(item, dict) or not item.get("name") or not item.get("expression"):
                continue
            expression = str(item["expression"]).strip()
            if not self._safe_expression(expression, all_cols):
                continue
            metric = str(item.get("metric") or (self.numeric_columns[0] if self.numeric_columns else ""))
            if metric not in all_cols and metric not in {"ratio", "count"}:
                metric = self.numeric_columns[0] if self.numeric_columns else "count"
            agg = str(item.get("aggregation", "sum")).lower()
            fmt = str(item.get("format_string") or self._default_format(metric, agg))
            output.append({
                "name": str(item["name"]).strip(),
                "metric": metric,
                "aggregation": agg,
                "expression": expression,
                "format_string": fmt,
                "description": str(item.get("description", "AI-generated DAX measure.")),
                "business_meaning": str(item.get("business_meaning", "Supports executive KPI tracking.")),
            })
        return output

    def _fallback_measures(self, prompt: str, entities: dict[str, Any]) -> list[dict[str, Any]]:
        sales = self._find_column(["sales", "revenue", "amount", "turnover", "total_sales"]) or (
            entities.get("metric", [None])[0] if entities.get("metric") else None
        ) or (self.numeric_columns[0] if self.numeric_columns else None)
        profit = self._find_column(["profit", "net_profit", "gross_profit", "earnings", "margin"])
        cost = self._find_column(["cost", "cogs", "expense", "spend"])
        quantity = self._find_column(["quantity", "qty", "units", "units_sold", "volume"])
        order_id = self._find_text_or_cat_column(["order_id", "transaction_id", "invoice_id", "id"])
        date_col = self.date_columns[0] if self.date_columns else None

        measures: list[dict[str, Any]] = []
        seen_names: set[str] = set()

        def add(name: str, metric: str, agg: str, expression: str, fmt: str, meaning: str) -> None:
            if name in seen_names or not expression:
                return
            seen_names.add(name)
            measures.append({
                "name": name,
                "metric": metric,
                "aggregation": agg,
                "expression": expression,
                "format_string": fmt,
                "description": f"Calculated {name.lower()} across the cleaned dataset.",
                "business_meaning": meaning,
            })

        if sales:
            s_fmt = "$#,##0.00" if self.column_formats.get(sales) == "currency" else "#,##0.00"
            add(
                f"Total {self._pretty(sales)}",
                sales,
                "sum",
                f"SUM('{self.table_name}'[{sales}])",
                s_fmt,
                f"Cumulative {self._pretty(sales).lower()} performance across all records.",
            )

        if profit and profit != sales:
            p_fmt = "$#,##0.00" if self.column_formats.get(profit) == "currency" else "#,##0.00"
            add(
                f"Total {self._pretty(profit)}",
                profit,
                "sum",
                f"SUM('{self.table_name}'[{profit}])",
                p_fmt,
                f"Net {self._pretty(profit).lower()} generated across operations.",
            )

        if sales and profit and sales != profit:
            add(
                "Profit Margin %",
                "ratio",
                "ratio",
                f"DIVIDE(SUM('{self.table_name}'[{profit}]), SUM('{self.table_name}'[{sales}]), 0)",
                "0.0%",
                f"Ratio of {self._pretty(profit).lower()} to {self._pretty(sales).lower()}.",
            )
        elif sales and cost and sales != cost:
            add(
                "Gross Margin %",
                "ratio",
                "ratio",
                f"DIVIDE(SUM('{self.table_name}'[{sales}]) - SUM('{self.table_name}'[{cost}]), SUM('{self.table_name}'[{sales}]), 0)",
                "0.0%",
                "Gross profitability percentage after direct costs.",
            )

        if sales:
            s_fmt = "$#,##0.00" if self.column_formats.get(sales) == "currency" else "#,##0.00"
            add(
                f"Avg {self._pretty(sales)}",
                sales,
                "average",
                f"AVERAGE('{self.table_name}'[{sales}])",
                s_fmt,
                f"Average {self._pretty(sales).lower()} per transaction.",
            )

        if quantity and quantity not in {sales, profit}:
            add(
                f"Total {self._pretty(quantity)}",
                quantity,
                "sum",
                f"SUM('{self.table_name}'[{quantity}])",
                "#,##0",
                f"Total {self._pretty(quantity).lower()} volume moved.",
            )

        if order_id:
            add(
                "Total Orders",
                order_id,
                "distinct_count",
                f"DISTINCTCOUNT('{self.table_name}'[{order_id}])",
                "#,##0",
                "Total distinct transactions in the dataset.",
            )
        else:
            add(
                "Total Records",
                sales or "count",
                "count",
                f"COUNTROWS('{self.table_name}')",
                "#,##0",
                "Total cleaned rows analyzed.",
            )

        if sales and date_col and len(measures) < 6:
            s_fmt = "$#,##0.00" if self.column_formats.get(sales) == "currency" else "#,##0.00"
            add(
                f"Prior Month {self._pretty(sales)}",
                sales,
                "prior_month",
                f"CALCULATE(SUM('{self.table_name}'[{sales}]), DATEADD('{self.table_name}'[{date_col}], -1, MONTH))",
                s_fmt,
                f"Previous month {self._pretty(sales).lower()} for period-over-period comparison.",
            )

        # Cover any extra numeric column if fewer than 4 KPIs
        for col in self.numeric_columns:
            if len(measures) >= 5:
                break
            if col not in {sales, profit, quantity, cost}:
                fmt = "$#,##0.00" if self.column_formats.get(col) == "currency" else "#,##0.00"
                add(
                    f"Average {self._pretty(col)}",
                    col,
                    "average",
                    f"AVERAGE('{self.table_name}'[{col}])",
                    fmt,
                    f"Mean {self._pretty(col).lower()} across cleaned records.",
                )

        return measures[:6]

    def _safe_expression(self, expression: str, all_cols: set[str]) -> bool:
        if not expression or len(expression) > 500:
            return False
        allowed = re.compile(r"^[A-Za-z0-9_\[\]().,' \"%+*/:<>=-]+$")
        if not allowed.match(expression):
            return False
        # Verify any 'Dataset'[Col] references exist in the dataset
        refs = re.findall(r"'[^']+'\[([^\]]+)\]", expression)
        return all(col in all_cols for col in refs)

    def _default_format(self, metric: str, agg: str) -> str:
        if agg == "ratio":
            return "0.0%"
        if agg in {"count", "distinct_count"}:
            return "#,##0"
        if self.column_formats.get(metric) == "currency":
            return "$#,##0.00"
        if self.column_formats.get(metric) == "percentage":
            return "0.0%"
        return "#,##0.00"

    def _find_column(self, names: list[str]) -> str | None:
        mapping = {str(c).lower(): c for c in self.numeric_columns}
        for name in names:
            if name in mapping:
                return mapping[name]
        for name in names:
            for col in self.numeric_columns:
                if name in col.lower():
                    return col
        return None

    def _find_text_or_cat_column(self, names: list[str]) -> str | None:
        pool = self.text_columns + self.categorical_columns
        mapping = {str(c).lower(): c for c in pool}
        for name in names:
            if name in mapping:
                return mapping[name]
        for name in names:
            for col in pool:
                if name in col.lower():
                    return col
        return None

    @staticmethod
    def _pretty(col: str) -> str:
        return col.replace("_", " ").strip().title()
