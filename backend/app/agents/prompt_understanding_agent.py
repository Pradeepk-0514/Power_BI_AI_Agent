from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict

from app.services.huggingface_client import hf_client

ENTITY_LABELS = [
    "metric",
    "kpi",
    "dimension",
    "time_period",
    "filter_condition",
    "chart_type",
    "aggregation",
    "sort_order",
]

BI_SYNONYMS: dict[str, list[str]] = {
    "sales": ["sales", "revenue", "turnover", "gmv", "income", "billing", "total_sales", "amount"],
    "revenue": ["revenue", "sales", "turnover", "income", "amount", "gross_sales"],
    "profit": ["profit", "net_profit", "gross_profit", "earnings", "margin_amount", "ebitda"],
    "cost": ["cost", "cogs", "expense", "spend", "expenditure"],
    "quantity": ["quantity", "qty", "units", "units_sold", "volume", "count"],
    "discount": ["discount", "rebate", "markdown", "promo"],
    "price": ["price", "unit_price", "rate", "aov"],
    "region": ["region", "territory", "zone", "area", "market", "geography"],
    "state": ["state", "province", "territory"],
    "city": ["city", "town", "location", "branch", "store"],
    "category": ["category", "dept", "department", "product_line", "group", "type"],
    "sub_category": ["sub_category", "subcategory", "subcat", "segment_type"],
    "product": ["product", "product_name", "item", "sku", "brand", "service"],
    "segment": ["segment", "customer_segment", "tier", "cohort", "channel"],
    "payment": ["payment", "payment_mode", "payment_method", "pay_type"],
    "status": ["status", "order_status", "state_flag", "stage"],
    "customer": ["customer", "customer_name", "client", "account", "buyer"],
}

CHART_TYPE_MAP = {
    "line": "line_chart",
    "line chart": "line_chart",
    "trend": "line_chart",
    "area": "area_chart",
    "area chart": "area_chart",
    "bar": "bar_chart",
    "bar chart": "bar_chart",
    "column": "bar_chart",
    "horizontal": "horizontal_bar_chart",
    "horizontal bar": "horizontal_bar_chart",
    "ranking": "horizontal_bar_chart",
    "donut": "donut_chart",
    "doughnut": "donut_chart",
    "pie": "donut_chart",
    "pie chart": "donut_chart",
    "share": "donut_chart",
    "breakdown": "donut_chart",
    "kpi": "kpi_card",
}


class PromptUnderstandingAgent:
    """Turn a natural-language BI request into grounded, multi-visual analysis tasks."""

    def __init__(self, dataset_profile: Dict[str, Any]):
        self.profile = dataset_profile
        self.columns: list[str] = dataset_profile.get("column_names", [])
        self.numeric: list[str] = dataset_profile.get("numeric_columns", [])
        self.categorical: list[str] = dataset_profile.get("categorical_columns", [])
        self.dates: list[str] = dataset_profile.get("date_columns", [])
        self.cardinality: dict[str, int] = dataset_profile.get("cardinality", {})
        self.column_stats: dict[str, dict[str, Any]] = dataset_profile.get("column_stats", {})

    def understand(self, prompt: str) -> Dict[str, Any]:
        hf_result = hf_client.extract_entities(prompt, ENTITY_LABELS)
        raw_entities = hf_result.get("entities", [])
        mapped = self._map_entities(raw_entities, prompt)
        tasks = self._build_tasks(mapped, prompt)
        provider = "huggingface_gliner" if hf_result.get("available") else "semantic_grounding_fallback"
        return {
            "intent": "business_analysis" if tasks else "general_query",
            "tasks": tasks,
            "entities": mapped,
            "raw_entities": raw_entities,
            "entity_extraction": {
                "provider": provider,
                "model": hf_client.gliner_model,
                "reason": hf_result.get("reason"),
            },
        }

    def generate(self, prompt: str) -> Dict[str, Any]:
        return self.understand(prompt)

    def _map_entities(self, raw: list[dict[str, Any]], prompt: str) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {label: [] for label in ENTITY_LABELS}
        for entity in raw:
            label = str(entity.get("label", "")).lower().replace(" ", "_")
            text = str(entity.get("text", "")).strip()
            if label in result and text:
                result[label].append(text)

        lower = prompt.lower()

        # Ground metrics & KPIs against numeric columns
        grounded_metrics = self._ground_columns(result["metric"] + result["kpi"], self.numeric, prompt)
        if not grounded_metrics:
            grounded_metrics = self._ground_from_prompt_tokens(self.numeric, lower)
        if not grounded_metrics and self.numeric:
            grounded_metrics = [self._pick_primary_metric()]
        result["metric"] = self._dedupe_preserve(grounded_metrics)
        result["kpi"] = self._dedupe_preserve(
            self._ground_columns(result["kpi"], self.numeric, prompt) or result["metric"][:2]
        )

        # Ground dimensions against categorical + date columns
        grounded_dims = self._ground_columns(result["dimension"], self.categorical + self.dates, prompt)
        if not grounded_dims:
            grounded_dims = self._ground_from_prompt_tokens(self.categorical, lower)
        result["dimension"] = self._dedupe_preserve(grounded_dims)

        # Time period
        if not result["time_period"]:
            for keyword, gran in [
                ("daily", "day"), ("day", "day"),
                ("weekly", "week"), ("week", "week"),
                ("monthly", "month"), ("month", "month"),
                ("quarterly", "quarter"), ("quarter", "quarter"),
                ("yearly", "year"), ("annual", "year"), ("year", "year"),
            ]:
                if re.search(rf"\b{keyword}\b", lower):
                    result["time_period"] = [gran]
                    break
        else:
            normalized_periods = []
            for p in result["time_period"]:
                pl = p.lower()
                if "day" in pl or "dai" in pl:
                    normalized_periods.append("day")
                elif "week" in pl:
                    normalized_periods.append("week")
                elif "quarter" in pl or "qtr" in pl:
                    normalized_periods.append("quarter")
                elif "year" in pl or "annual" in pl:
                    normalized_periods.append("year")
                else:
                    normalized_periods.append("month")
            result["time_period"] = self._dedupe_preserve(normalized_periods)

        # Aggregation
        if not result["aggregation"]:
            for keyword, agg in [
                ("average", "average"), ("avg", "average"), ("mean", "average"),
                ("count", "count"), ("how many", "count"),
                ("minimum", "min"), ("min", "min"), ("lowest", "min"),
                ("maximum", "max"), ("max", "max"), ("highest", "max"),
                ("median", "median"),
                ("sum", "sum"), ("total", "sum"),
            ]:
                if re.search(rf"\b{re.escape(keyword)}\b", lower):
                    result["aggregation"] = [agg]
                    break
        else:
            norm_aggs = []
            for a in result["aggregation"]:
                al = a.lower()
                if al in {"mean", "avg", "average"}:
                    norm_aggs.append("average")
                elif al in {"total", "sum"}:
                    norm_aggs.append("sum")
                elif al in {"minimum", "min"}:
                    norm_aggs.append("min")
                elif al in {"maximum", "max"}:
                    norm_aggs.append("max")
                else:
                    norm_aggs.append(al)
            result["aggregation"] = self._dedupe_preserve(norm_aggs)

        # Sort order
        if not result["sort_order"]:
            if any(w in lower for w in ("bottom", "lowest", "worst", "ascending", "asc", "smallest")):
                result["sort_order"] = ["asc"]
            elif any(w in lower for w in ("top", "highest", "best", "largest", "descending", "desc")):
                result["sort_order"] = ["desc"]

        # Filter condition detection (explicit "Col = Val" or natural "in South" / "for Electronics")
        if not result["filter_condition"]:
            inferred_filters = self._extract_filters_from_prompt(prompt)
            if inferred_filters:
                result["filter_condition"] = inferred_filters

        # Chart type normalization
        normalized_charts: list[str] = []
        for c in result["chart_type"]:
            cl = c.lower().strip()
            normalized_charts.append(CHART_TYPE_MAP.get(cl, cl))
        for kw, ctype in CHART_TYPE_MAP.items():
            if re.search(rf"\b{re.escape(kw)}\b", lower) and ctype not in normalized_charts:
                normalized_charts.append(ctype)
        result["chart_type"] = self._dedupe_preserve(normalized_charts)

        return result

    def _build_tasks(self, entities: dict[str, list[str]], prompt: str) -> list[dict[str, Any]]:
        if not self.numeric:
            return []

        lower = prompt.lower()
        metrics = entities["metric"] or [self._pick_primary_metric()]
        primary_metric = metrics[0]
        secondary_metric = metrics[1] if len(metrics) > 1 else self._pick_secondary_metric(primary_metric)

        dims = [d for d in entities["dimension"] if d in self.categorical]
        if not dims:
            dims = self._rank_categorical_dimensions()[:3]

        agg = (entities["aggregation"] or ["sum"])[0]
        if agg in {"minimum", "maximum"}:
            agg = "min" if agg == "minimum" else "max"
        sort_order = (entities["sort_order"] or ["desc"])[0]
        filter_cond = (entities["filter_condition"] or [None])[0]
        top_n_match = re.search(r"\b(?:top|bottom)\s+(\d+)\b", lower)
        limit = int(top_n_match.group(1)) if top_n_match else 12

        tasks: list[dict[str, Any]] = []
        seen_keys: set[tuple[Any, ...]] = set()

        def add_task(
            metric: str,
            dimension: str | None,
            analysis: str,
            chart_type: str,
            time_granularity: str | None = None,
            operation: str = agg,
            task_sort: str = sort_order,
            task_limit: int = limit,
        ) -> None:
            key = (metric, dimension, analysis, time_granularity, operation)
            if key in seen_keys or not metric:
                return
            seen_keys.add(key)
            tasks.append({
                "metric": metric,
                "operation": operation,
                "dimension": dimension,
                "analysis": analysis,
                "time_granularity": time_granularity,
                "filter_condition": filter_cond,
                "chart_type": chart_type,
                "sort_order": task_sort,
                "limit": task_limit,
            })

        wants_trend = bool(
            entities["time_period"]
            or any(w in lower for w in ("trend", "over time", "monthly", "quarterly", "yearly", "daily", "weekly", "growth", "timeline"))
        )
        time_gran = (entities["time_period"] or ["month"])[0]

        # 1. Explicit or primary Time Trend (line/area)
        if self.dates and (wants_trend or len(self.categorical) < 2 or "dashboard" in lower or len(prompt.split()) >= 3):
            trend_chart = "area_chart" if "area" in entities["chart_type"] else "line_chart"
            add_task(primary_metric, self.dates[0], "trend", trend_chart, time_granularity=time_gran, task_sort="asc", task_limit=36)

        donut_used = False

        def pick_chart(dim: str, idx: int) -> str:
            nonlocal donut_used
            card = self.cardinality.get(dim, 10)
            if idx == 0 and any(c in {"bar_chart", "donut_chart", "horizontal_bar_chart"} for c in entities["chart_type"]):
                preferred = next(c for c in entities["chart_type"] if c in {"bar_chart", "donut_chart", "horizontal_bar_chart"})
                if preferred == "donut_chart" and (card > 8 or donut_used):
                    preferred = "horizontal_bar_chart" if card > 8 else "bar_chart"
            else:
                preferred = self._smart_chart_for_dimension(dim, idx, allow_donut=not donut_used)
            if preferred == "donut_chart":
                donut_used = True
            return preferred

        # 2. Primary categorical comparisons requested in prompt
        for idx, dim in enumerate(dims[:4]):
            chosen_chart = pick_chart(dim, idx)
            # Pair secondary metric with first categorical comparison if prompt mentions e.g. "profit by region"
            use_secondary = (
                secondary_metric
                and secondary_metric in metrics
                and idx == 0
                and len(dims) >= 2
                and lower.find(secondary_metric.lower().replace("_", " ")) > lower.find(primary_metric.lower().replace("_", " "))
            )
            target_metric = secondary_metric if use_secondary else primary_metric
            add_task(target_metric, dim, "comparison", chosen_chart)

        # 3. Secondary metric view (e.g., Profit by Category or Profit Trend) to enrich dashboard
        if secondary_metric and secondary_metric != primary_metric:
            if self.dates and len(tasks) < 5:
                add_task(secondary_metric, self.dates[0], "trend", "area_chart", time_granularity=time_gran, task_sort="asc", task_limit=36)
            if dims and len(tasks) < 6:
                target_dim = dims[1] if len(dims) > 1 else dims[0]
                add_task(secondary_metric, target_dim, "comparison", pick_chart(target_dim, len(tasks)))

        # 4. Additional informative categorical slice if fewer than 5 charts
        for dim in self._rank_categorical_dimensions():
            if len(tasks) >= 6:
                break
            if all(t["dimension"] != dim for t in tasks):
                add_task(primary_metric, dim, "comparison", pick_chart(dim, len(tasks)))

        # Fallback single KPI aggregation if no dimensions or dates exist
        if not tasks:
            add_task(primary_metric, None, "aggregation", "kpi_card")

        return tasks[:6]

    def _smart_chart_for_dimension(self, dim: str, order_index: int, allow_donut: bool = True) -> str:
        card = self.cardinality.get(dim, 6)
        dim_lower = dim.lower()
        if card > 8 or any(k in dim_lower for k in ("product", "sub_cat", "subcat", "city", "state", "customer", "item")):
            return "horizontal_bar_chart"
        if allow_donut and card <= 6 and (order_index >= 1 or any(k in dim_lower for k in ("segment", "mode", "payment", "status", "type", "channel", "tier", "category"))):
            return "donut_chart"
        return "bar_chart"

    def _pick_primary_metric(self) -> str:
        for hint in ("sales", "revenue", "amount", "profit", "income", "value", "total", "price"):
            for col in self.numeric:
                if hint in col.lower():
                    return col
        return self.numeric[0]

    def _pick_secondary_metric(self, primary: str) -> str | None:
        for hint in ("profit", "margin", "cost", "quantity", "units", "sales", "revenue", "discount"):
            for col in self.numeric:
                if col != primary and hint in col.lower():
                    return col
        for col in self.numeric:
            if col != primary:
                return col
        return None

    def _rank_categorical_dimensions(self) -> list[str]:
        """Rank categorical columns by BI analytical usefulness (cardinality 2..20 preferred)."""
        def score(col: str) -> tuple[int, int]:
            card = self.cardinality.get(col, 10)
            cl = col.lower()
            priority = 0
            if any(k in cl for k in ("region", "category", "segment", "department", "channel")):
                priority += 40
            elif any(k in cl for k in ("sub_cat", "product", "payment", "status", "state", "city")):
                priority += 25
            if 2 <= card <= 12:
                priority += 30
            elif 13 <= card <= 30:
                priority += 15
            elif card > 50:
                priority -= 20
            return (-priority, card)

        return sorted(self.categorical, key=score)

    def _ground_columns(self, mentions: list[str], candidates: list[str], prompt: str) -> list[str]:
        if not candidates:
            return []
        found_with_pos: list[tuple[int, str]] = []
        prompt_norm = re.sub(r"[_\-]+", " ", prompt.lower())

        # Direct substring / normalized match in prompt or mentions (ordered by prompt position)
        for col in candidates:
            col_norm = re.sub(r"[_\-]+", " ", col.lower()).strip()
            m_prompt = re.search(rf"\b{re.escape(col_norm)}(?:s|es)?\b", prompt_norm)
            if m_prompt:
                found_with_pos.append((m_prompt.start(), col))
                continue
            for m in mentions:
                m_norm = re.sub(r"[_\-]+", " ", m.lower()).strip()
                if m_norm == col_norm or (len(m_norm) >= 3 and (m_norm in col_norm or col_norm in m_norm)):
                    pos = prompt_norm.find(m_norm)
                    found_with_pos.append((pos if pos >= 0 else 9999, col))
                    break

        found_with_pos.sort(key=lambda item: item[0])
        found = [col for _, col in found_with_pos]

        # Synonym + fuzzy match for unresolved mentions
        for m in mentions:
            m_norm = re.sub(r"[_\-]+", " ", m.lower()).strip()
            if not m_norm:
                continue
            best_col = self._fuzzy_or_synonym_match(m_norm, candidates)
            if best_col and best_col not in found:
                found.append(best_col)

        return found

    def _ground_from_prompt_tokens(self, candidates: list[str], prompt_lower: str) -> list[str]:
        matched_with_pos: list[tuple[int, str]] = []
        prompt_norm = re.sub(r"[_\-]+", " ", prompt_lower)

        # Direct word matches (supporting optional plural 's' / 'ies')
        for col in candidates:
            col_norm = re.sub(r"[_\-]+", " ", col.lower()).strip()
            m = re.search(rf"\b{re.escape(col_norm)}(?:s|es)?\b", prompt_norm)
            if m:
                matched_with_pos.append((m.start(), col))

        # Synonym matches (supporting optional plural 's')
        for canonical, synonyms in BI_SYNONYMS.items():
            for syn in synonyms:
                syn_norm = syn.replace("_", " ")
                m = re.search(rf"\b{re.escape(syn_norm)}(?:s|es)?\b", prompt_norm)
                if m:
                    matched = self._fuzzy_or_synonym_match(canonical, candidates)
                    if matched and all(c != matched for _, c in matched_with_pos):
                        matched_with_pos.append((m.start(), matched))
                    break

        matched_with_pos.sort(key=lambda item: item[0])
        return [col for _, col in matched_with_pos]

    def _fuzzy_or_synonym_match(self, term: str, candidates: list[str]) -> str | None:
        term_norm = re.sub(r"[_\-]+", " ", term.lower()).strip()
        # Check synonym buckets
        expanded_terms = [term_norm]
        for key, syns in BI_SYNONYMS.items():
            if term_norm == key or term_norm in syns:
                expanded_terms.extend([key] + syns)

        best_score = 0.0
        best_col: str | None = None
        for col in candidates:
            col_norm = re.sub(r"[_\-]+", " ", col.lower()).strip()
            for t in expanded_terms:
                if t == col_norm:
                    return col
                if t in col_norm or col_norm in t:
                    score = 0.88
                else:
                    score = SequenceMatcher(None, t, col_norm).ratio()
                if score > best_score:
                    best_score = score
                    best_col = col
        return best_col if best_score >= 0.68 else None

    def _extract_filters_from_prompt(self, prompt: str) -> list[str]:
        filters: list[str] = []
        # Match explicit patterns like Region = South
        for col in self.categorical:
            pattern = re.compile(rf"\b{re.escape(col)}\s*(?:=|is)\s*['\"]?([A-Za-z0-9 _-]+)['\"]?", re.I)
            m = pattern.search(prompt)
            if m:
                val = m.group(1).strip()
                filters.append(f"{col} = {val}")
                continue
            # Match known top categorical values preceded by "in" or "for" or "only"
            top_vals = self.column_stats.get(col, {}).get("top_values", [])
            for val in top_vals:
                if len(val) >= 3 and re.search(rf"\b(?:in|for|only|from)\s+{re.escape(val)}\b", prompt, re.I):
                    filters.append(f"{col} = {val}")
                    break
        return filters

    @staticmethod
    def _dedupe_preserve(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out
