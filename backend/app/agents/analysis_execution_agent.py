from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd


class AnalysisExecutionAgent:
    """Executes analysis plans and KPI computations on cleaned Pandas DataFrames."""

    def load_dataframe(self, file_path: str) -> pd.DataFrame:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset not found: {file_path}")
        if path.suffix.lower() == ".csv":
            df = pd.read_csv(path, low_memory=False)
        else:
            df = pd.read_excel(path)
        if df.empty:
            raise ValueError("Dataset is empty")
        return df

    def execute(
        self,
        file_path: str,
        analysis_plan: list[dict[str, Any]],
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        df = self.load_dataframe(file_path)
        return self.execute_dataframe(df, analysis_plan, filters=filters)

    def execute_dataframe(
        self,
        dataframe: pd.DataFrame,
        analysis_plan: list[dict[str, Any]],
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        working = self._apply_cross_filters(dataframe, filters)
        return [self._execute_step(working, step) for step in analysis_plan]

    def compute_kpi_values(
        self,
        file_path_or_df: str | pd.DataFrame,
        kpis: list[dict[str, Any]],
        profile: dict[str, Any],
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        df = self.load_dataframe(file_path_or_df) if isinstance(file_path_or_df, str) else file_path_or_df
        working = self._apply_cross_filters(df, filters)
        column_formats: dict[str, str] = profile.get("column_formats", {})
        date_cols: list[str] = profile.get("date_columns", [])

        enriched: list[dict[str, Any]] = []
        for kpi in kpis:
            item = dict(kpi)
            metric = str(item.get("metric", ""))
            agg = str(item.get("aggregation", "sum")).lower()
            fmt = str(item.get("format_string", ""))
            expr = str(item.get("expression", ""))

            val, val_format = self._evaluate_kpi(working, metric, agg, expr, fmt, column_formats, date_cols)
            delta_pct, delta_label = self._compute_period_delta(working, metric, agg, date_cols)

            item["value"] = round(float(val), 4) if isinstance(val, (int, float)) else 0.0
            item["value_format"] = val_format
            item["formatted_value"] = self._format_number(item["value"], val_format)
            item["delta_pct"] = delta_pct
            item["delta_label"] = delta_label
            item["row_count"] = int(len(working))
            enriched.append(item)
        return enriched

    def _evaluate_kpi(
        self,
        df: pd.DataFrame,
        metric: str,
        agg: str,
        expr: str,
        fmt_hint: str,
        column_formats: dict[str, str],
        date_cols: list[str],
    ) -> tuple[float, str]:
        if df.empty:
            return 0.0, "number"

        # Handle DIVIDE(SUM('Dataset'[A]), SUM('Dataset'[B]), ...)
        if agg == "ratio" or "DIVIDE(" in expr.upper():
            val = self._evaluate_divide_expression(df, expr)
            if val is not None:
                return val, "percentage"

        # Prior month / DATEADD expression
        if agg == "prior_month" or "DATEADD(" in expr.upper():
            if metric in df.columns and date_cols and date_cols[0] in df.columns:
                dt_series = pd.to_datetime(df[date_cols[0]], errors="coerce")
                valid = df.assign(_dt=dt_series).dropna(subset=["_dt"])
                if not valid.empty:
                    periods = valid["_dt"].dt.to_period("M")
                    unique_periods = sorted(periods.unique())
                    target_period = unique_periods[-2] if len(unique_periods) >= 2 else unique_periods[-1]
                    subset = valid.loc[periods == target_period, metric]
                    val_fmt = column_formats.get(metric, "currency" if "$" in fmt_hint else "number")
                    return float(subset.sum()), val_fmt

        if metric not in df.columns:
            if agg in {"count", "distinct_count"} or "COUNTROWS" in expr.upper():
                return float(len(df)), "integer"
            return 0.0, "number"

        series = df[metric]
        if agg in {"distinct_count", "nunique"}:
            return float(series.nunique(dropna=True)), "integer"
        if agg == "count":
            return float(series.count()), "integer"

        if not pd.api.types.is_numeric_dtype(series):
            series = pd.to_numeric(series, errors="coerce")

        val_fmt = "percentage" if "%" in fmt_hint else column_formats.get(metric, "currency" if "$" in fmt_hint else "number")
        if agg in {"average", "mean"}:
            v = series.mean()
            return (float(v) if pd.notna(v) else 0.0), val_fmt
        if agg == "min":
            v = series.min()
            return (float(v) if pd.notna(v) else 0.0), val_fmt
        if agg == "max":
            v = series.max()
            return (float(v) if pd.notna(v) else 0.0), val_fmt
        if agg == "median":
            v = series.median()
            return (float(v) if pd.notna(v) else 0.0), val_fmt
        v = series.sum()
        return (float(v) if pd.notna(v) else 0.0), val_fmt

    @staticmethod
    def _evaluate_divide_expression(df: pd.DataFrame, expr: str) -> float | None:
        refs = re.findall(r"'[^']+'\[([^\]]+)\]", expr)
        # Check for (SUM(A) - SUM(B)) / SUM(A)
        if len(refs) >= 3 and "-" in expr and refs[0] in df.columns and refs[1] in df.columns and refs[2] in df.columns:
            num = float(df[refs[0]].sum()) - float(df[refs[1]].sum())
            den = float(df[refs[2]].sum())
            return (num / den * 100.0) if den else 0.0
        if len(refs) >= 2 and refs[0] in df.columns and refs[1] in df.columns:
            num = float(df[refs[0]].sum())
            den = float(df[refs[1]].sum())
            return (num / den * 100.0) if den else 0.0
        return None

    @staticmethod
    def _compute_period_delta(
        df: pd.DataFrame,
        metric: str,
        agg: str,
        date_cols: list[str],
    ) -> tuple[float | None, str | None]:
        if not date_cols or date_cols[0] not in df.columns or metric not in df.columns:
            return None, None
        if agg not in {"sum", "average", "mean"} or not pd.api.types.is_numeric_dtype(df[metric]):
            return None, None
        dt = pd.to_datetime(df[date_cols[0]], errors="coerce")
        valid = df.assign(_period=dt.dt.to_period("M")).dropna(subset=["_period"])
        if valid.empty:
            return None, None
        grouped = valid.groupby("_period")[metric].agg("mean" if agg in {"average", "mean"} else "sum").sort_index()
        if len(grouped) < 2:
            return None, None
        prev_val = float(grouped.iloc[-2])
        curr_val = float(grouped.iloc[-1])
        if prev_val == 0:
            return None, None
        delta = round(((curr_val - prev_val) / abs(prev_val)) * 100.0, 2)
        return delta, f"vs {grouped.index[-2]}"

    def _execute_step(self, df: pd.DataFrame, step: dict[str, Any]) -> dict[str, Any]:
        metric = step.get("metric")
        aggregation = str(step.get("aggregation", "sum")).lower()
        group_by = step.get("group_by")
        granularity = step.get("time_granularity")
        sort_order = str(step.get("sort_order", "desc")).lower()
        limit = int(step.get("limit") or 12)

        if metric not in df.columns:
            raise ValueError(f"Metric '{metric}' not found in dataset")

        working = df.copy()
        filter_condition = step.get("filter_condition")
        if filter_condition:
            working = self._apply_filter(working, str(filter_condition))

        if working.empty:
            return {
                "step": step.get("step"),
                "analysis_type": step.get("analysis_type", "general"),
                "metric": metric,
                "aggregation": aggregation,
                "group_by": group_by,
                "time_granularity": granularity,
                "rows": [],
                "total": 0.0,
                "average": 0.0,
            }

        if granularity:
            if not group_by or group_by not in working.columns:
                raise ValueError("Date grouping requires a valid date column")
            working[group_by] = pd.to_datetime(working[group_by], errors="coerce")
            working = working.dropna(subset=[group_by])
            working["_time_group"] = self._create_time_group(working[group_by], granularity)
            grouped = working.groupby("_time_group", dropna=False)[metric].agg(self._agg(aggregation)).reset_index()
            grouped.columns = [group_by, metric]
            grouped = grouped.sort_values(group_by, ascending=True)
            if limit > 0 and len(grouped) > limit:
                grouped = grouped.tail(limit)
            return self._result(step, grouped, group_by, is_time=True)

        if group_by:
            if group_by not in working.columns:
                raise ValueError(f"Column '{group_by}' not found in dataset")
            grouped = working.groupby(group_by, dropna=False)[metric].agg(self._agg(aggregation)).reset_index()
            ascending = sort_order == "asc"
            grouped = grouped.sort_values(metric, ascending=ascending)
            if limit > 0 and len(grouped) > limit:
                grouped = grouped.head(limit)
            return self._result(step, grouped, group_by, is_time=False)

        val = self._aggregate(working[metric], aggregation)
        return {
            "step": step.get("step"),
            "analysis_type": step.get("analysis_type", "general"),
            "metric": metric,
            "aggregation": aggregation,
            "group_by": None,
            "value": val,
            "rows": [{metric: val}],
        }

    def _result(self, step: dict[str, Any], grouped: pd.DataFrame, group_by: str, is_time: bool) -> dict[str, Any]:
        metric = str(step.get("metric"))
        records = self._records(grouped)
        values = [float(r[metric]) for r in records if isinstance(r.get(metric), (int, float))]
        total = sum(values) if values else 0.0
        avg = (total / len(values)) if values else 0.0

        prev_val: float | None = None
        for row in records:
            v = float(row.get(metric, 0) or 0)
            row[metric] = round(v, 2)
            row["_share_pct"] = round((v / total) * 100.0, 2) if total else 0.0
            row["_vs_avg_pct"] = round(((v - avg) / abs(avg)) * 100.0, 2) if avg else 0.0
            if is_time and prev_val is not None and prev_val != 0:
                row["_delta_pct"] = round(((v - prev_val) / abs(prev_val)) * 100.0, 2)
            else:
                row["_delta_pct"] = None
            prev_val = v

        return {
            "step": step.get("step"),
            "analysis_type": step.get("analysis_type", "general"),
            "metric": metric,
            "aggregation": step.get("aggregation", "sum"),
            "group_by": group_by,
            "time_granularity": step.get("time_granularity"),
            "total": round(total, 2),
            "average": round(avg, 2),
            "rows": records,
        }

    @staticmethod
    def _create_time_group(series: pd.Series, granularity: str) -> pd.Series:
        freq = {"day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y"}.get(str(granularity).lower())
        if not freq:
            raise ValueError(f"Unsupported time granularity: {granularity}")
        return series.dt.to_period(freq).astype(str)

    @staticmethod
    def _agg(aggregation: str) -> str:
        return {
            "sum": "sum",
            "average": "mean",
            "mean": "mean",
            "min": "min",
            "max": "max",
            "count": "count",
            "distinct_count": "nunique",
            "nunique": "nunique",
            "median": "median",
        }.get(aggregation, "sum")

    def _aggregate(self, series: pd.Series, aggregation: str) -> float | int:
        if aggregation == "count":
            return int(series.count())
        if aggregation in {"distinct_count", "nunique"}:
            return int(series.nunique(dropna=True))
        value = getattr(series, self._agg(aggregation))()
        return round(float(value), 2) if pd.notna(value) else 0.0

    @staticmethod
    def _apply_cross_filters(df: pd.DataFrame, filters: dict[str, Any] | None) -> pd.DataFrame:
        if not filters:
            return df
        working = df
        for col, target in filters.items():
            if col not in working.columns or target in (None, "", "All", "__ALL__"):
                continue
            if isinstance(target, list):
                targets = {str(t).strip().lower() for t in target if t is not None}
                if targets:
                    working = working[working[col].astype(str).str.strip().str.lower().isin(targets)]
            else:
                val = str(target).strip().lower()
                working = working[working[col].astype(str).str.strip().str.lower() == val]
        return working

    @staticmethod
    def _apply_filter(df: pd.DataFrame, condition: str) -> pd.DataFrame:
        clauses = re.split(r"\s+AND\s+", condition, flags=re.I)
        working = df
        for clause in clauses:
            clause = clause.strip()
            if "!=" in clause:
                col, val = [p.strip().strip("'\"") for p in clause.split("!=", 1)]
                if col in working.columns:
                    working = working[working[col].astype(str).str.lower() != val.lower()]
            elif ">=" in clause:
                col, val = [p.strip().strip("'\"") for p in clause.split(">=", 1)]
                if col in working.columns:
                    working = working[pd.to_numeric(working[col], errors="coerce") >= float(val)]
            elif "<=" in clause:
                col, val = [p.strip().strip("'\"") for p in clause.split("<=", 1)]
                if col in working.columns:
                    working = working[pd.to_numeric(working[col], errors="coerce") <= float(val)]
            elif "=" in clause:
                col, val = [p.strip().strip("'\"") for p in clause.split("=", 1)]
                if col in working.columns:
                    working = working[working[col].astype(str).str.lower() == val.lower()]
            elif " contains " in clause.lower():
                parts = re.split(r"\s+contains\s+", clause, maxsplit=1, flags=re.I)
                if len(parts) == 2 and parts[0].strip() in working.columns:
                    col = parts[0].strip()
                    val = parts[1].strip().strip("'\"")
                    working = working[working[col].astype(str).str.contains(val, case=False, na=False)]
        return working

    @staticmethod
    def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
        records = []
        for row in df.to_dict(orient="records"):
            records.append({
                str(k): (v.item() if hasattr(v, "item") else str(v) if hasattr(v, "isoformat") else v)
                for k, v in row.items()
            })
        return records

    @staticmethod
    def _format_number(value: float, fmt: str) -> str:
        if fmt == "percentage":
            return f"{value:.1f}%"
        if fmt == "integer":
            return f"{int(round(value)):,}"
        prefix = "$" if fmt == "currency" else ""
        abs_val = abs(value)
        sign = "-" if value < 0 else ""
        if abs_val >= 1_000_000_000:
            return f"{sign}{prefix}{abs_val / 1_000_000_000:.2f}B"
        if abs_val >= 1_000_000:
            return f"{sign}{prefix}{abs_val / 1_000_000:.2f}M"
        if abs_val >= 10_000:
            return f"{sign}{prefix}{abs_val / 1_000:.1f}K"
        return f"{sign}{prefix}{abs_val:,.2f}" if abs_val % 1 else f"{sign}{prefix}{int(abs_val):,}"
