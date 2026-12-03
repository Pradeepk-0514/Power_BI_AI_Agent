from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

NULL_TOKENS = {"", "null", "none", "n/a", "na", "nan", "nil", "-", "--", "undefined"}
CURRENCY_HINT_RE = re.compile(r"^\s*[\(\-]?\s*[\$€£¥₹]\s*[\d,]+(?:\.\d+)?\s*\)?\s*$")
NUMERIC_STR_RE = re.compile(r"^\s*[\(\-]?\s*[\$€£¥₹]?\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*%?\s*\)?\s*$|^\s*[\(\-]?\s*[\$€£¥₹]?\s*\d+(?:\.\d+)?\s*%?\s*\)?\s*$")
CURRENCY_NAME_HINTS = ("sales", "revenue", "profit", "cost", "price", "amount", "budget", "income", "spend", "margin_val", "total_value")
PERCENT_NAME_HINTS = ("pct", "percent", "percentage", "margin", "rate", "ratio", "discount")


class DatasetUnderstandingAgent:
    """Automated dataset cleaner, type normalizer, and schema profiler."""

    def __init__(self, chunk_size: int = 10_000):
        self.chunk_size = chunk_size

    def analyze(self, file_path: str, cleaned_output_path: str | None = None) -> dict[str, Any]:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset not found: {file_path}")

        raw_df = self._load_dataframe(path)
        if raw_df.empty:
            raise ValueError("Dataset is empty or contains no readable rows")

        cleaned_df, cleaning_report = self._clean_dataframe(raw_df)
        if cleaned_df.empty:
            raise ValueError("Dataset has no valid rows remaining after cleaning empty rows")

        target_path = Path(cleaned_output_path) if cleaned_output_path else path.with_name(f"cleaned_{path.stem}.csv")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        cleaned_df.to_csv(target_path, index=False, encoding="utf-8")

        profile = self._build_profile(cleaned_df, path, target_path, cleaning_report)
        return profile

    def _load_dataframe(self, path: Path) -> pd.DataFrame:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            last_error: Exception | None = None
            for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin1"):
                try:
                    return pd.read_csv(path, encoding=encoding, low_memory=False)
                except UnicodeDecodeError as exc:
                    last_error = exc
                except pd.errors.EmptyDataError as exc:
                    raise ValueError("Uploaded CSV file is empty") from exc
            if last_error:
                raise ValueError(f"Unable to decode CSV file: {last_error}")
        elif suffix in {".xlsx", ".xls"}:
            try:
                xl = pd.ExcelFile(path)
                for sheet in xl.sheet_names:
                    df = xl.parse(sheet)
                    if not df.empty:
                        return df
                return pd.DataFrame()
            except Exception as exc:
                raise ValueError(f"Unable to read Excel file: {exc}") from exc
        else:
            raise ValueError(f"Unsupported file format: {suffix}")
        return pd.DataFrame()

    def _clean_dataframe(self, raw_df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
        df = raw_df.copy()
        rows_before = int(len(df))
        cols_before = int(len(df.columns))

        # 1. Clean and deduplicate column names
        cleaned_cols: list[str] = []
        seen_cols: dict[str, int] = {}
        for idx, col in enumerate(df.columns):
            name = re.sub(r"\s+", " ", str(col).strip())
            if not name or name.lower().startswith("unnamed:"):
                name = f"Column_{idx + 1}"
            base = name
            if base in seen_cols:
                seen_cols[base] += 1
                name = f"{base}_{seen_cols[base]}"
            else:
                seen_cols[base] = 0
            cleaned_cols.append(name)
        df.columns = cleaned_cols

        # 2. Trim whitespace and normalize null-like tokens on text columns
        whitespace_trimmed = 0
        for col in df.columns:
            if pd.api.types.is_object_dtype(df[col]) or pd.api.types.is_string_dtype(df[col]):
                s = df[col].astype(object)
                mask = s.notna()
                if mask.any():
                    original_vals = s[mask].astype(str)
                    stripped = original_vals.str.strip()
                    whitespace_trimmed += int((original_vals != stripped).sum())
                    normalized = stripped.where(~stripped.str.lower().isin(NULL_TOKENS), pd.NA)
                    df.loc[mask, col] = normalized

        # 3. Drop completely empty rows & completely empty columns
        rows_pre_empty = len(df)
        df = df.dropna(axis=0, how="all")
        empty_rows_dropped = int(rows_pre_empty - len(df))

        cols_pre_empty = len(df.columns)
        df = df.dropna(axis=1, how="all")
        empty_cols_dropped = int(cols_pre_empty - len(df.columns))

        # 4. Remove duplicate rows
        rows_pre_dup = len(df)
        df = df.drop_duplicates().reset_index(drop=True)
        duplicates_removed = int(rows_pre_dup - len(df))

        # 5. Parse currency, percentage, numeric, and ISO date columns
        currency_cols_parsed: list[str] = []
        percentage_cols_parsed: list[str] = []
        date_cols_standardized: list[str] = []
        column_formats: dict[str, str] = {}

        for col in df.columns:
            series = df[col]
            col_lower = col.lower()

            if pd.api.types.is_numeric_dtype(series):
                if any(h in col_lower for h in CURRENCY_NAME_HINTS):
                    column_formats[col] = "currency"
                elif any(h in col_lower for h in PERCENT_NAME_HINTS):
                    column_formats[col] = "percentage"
                elif pd.api.types.is_integer_dtype(series):
                    column_formats[col] = "integer"
                else:
                    column_formats[col] = "number"
                continue

            if pd.api.types.is_datetime64_any_dtype(series):
                dt = pd.to_datetime(series, errors="coerce")
                df[col] = self._format_iso_dates(dt)
                date_cols_standardized.append(col)
                column_formats[col] = "date"
                continue

            non_null = series.dropna().astype(str).str.strip()
            if non_null.empty:
                column_formats[col] = "text"
                continue

            # Check currency / percentage / formatted numbers
            sample = non_null.head(500)
            numeric_match_ratio = float(sample.str.match(NUMERIC_STR_RE).mean())
            if numeric_match_ratio >= 0.75:
                has_currency = bool(sample.str.contains(r"[\$€£¥₹]", regex=True).any())
                has_percent = bool(sample.str.contains(r"%", regex=False).any())
                parsed_num = self._parse_formatted_numeric(series)
                non_null_mask = series.notna()
                if non_null_mask.any() and parsed_num[non_null_mask].notna().mean() >= 0.75:
                    df[col] = parsed_num
                    if has_currency:
                        currency_cols_parsed.append(col)
                        column_formats[col] = "currency"
                    elif has_percent:
                        percentage_cols_parsed.append(col)
                        column_formats[col] = "percentage"
                    elif any(h in col_lower for h in CURRENCY_NAME_HINTS):
                        column_formats[col] = "currency"
                    else:
                        column_formats[col] = "number"
                    continue

            # Check dates (avoid misclassifying pure numeric IDs or short codes)
            date_hint = any(k in col_lower for k in ("date", "time", "month", "year", "day", "created", "order_dt"))
            looks_like_date = sample.str.contains(r"[-/]|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec", case=False, regex=True).mean() >= 0.6
            if date_hint or looks_like_date:
                parsed_dt = pd.to_datetime(series, errors="coerce", format="mixed")
                non_null_mask = series.notna()
                if non_null_mask.any() and parsed_dt[non_null_mask].notna().mean() >= 0.75:
                    df[col] = self._format_iso_dates(parsed_dt)
                    date_cols_standardized.append(col)
                    column_formats[col] = "date"
                    continue

            column_formats[col] = "text"

        # 6. Intelligent missing value imputation
        nulls_found = int(df.isna().sum().sum())
        nulls_handled = 0

        for col in df.columns:
            col_nulls = int(df[col].isna().sum())
            if col_nulls == 0:
                continue

            fmt = column_formats.get(col, "text")
            if pd.api.types.is_numeric_dtype(df[col]):
                median_val = df[col].median()
                fill_val = float(median_val) if pd.notna(median_val) else 0.0
                df[col] = df[col].fillna(fill_val)
                nulls_handled += col_nulls
            elif fmt == "date":
                # Keep valid ISO dates; drop/mark missing dates only if needed, or forward-fill/keep NA
                # Fill missing dates with mode date if available so time charts never fail
                mode_series = df[col].dropna()
                if not mode_series.empty:
                    df[col] = df[col].fillna(mode_series.mode().iloc[0])
                    nulls_handled += col_nulls
            else:
                df[col] = df[col].fillna("Unknown")
                nulls_handled += col_nulls

        rows_after = int(len(df))
        rows_cleaned = duplicates_removed + empty_rows_dropped + nulls_handled
        total_cells = max(rows_before * max(cols_before, 1), 1)
        issue_ratio = min((nulls_found + duplicates_removed + empty_rows_dropped) / total_cells, 0.5)
        health_score = round((1.0 - issue_ratio) * 100, 1)

        detected_column_types = {}
        for col in df.columns:
            fmt = column_formats.get(col, "text")
            if fmt == "date":
                detected_column_types[col] = "dateTime"
            elif pd.api.types.is_numeric_dtype(df[col]):
                detected_column_types[col] = fmt
            else:
                detected_column_types[col] = "string"

        cleaning_report = {
            "rows_before": rows_before,
            "rows_after": rows_after,
            "rows_cleaned": rows_cleaned,
            "columns_before": cols_before,
            "columns_after": int(len(df.columns)),
            "duplicates_removed": duplicates_removed,
            "empty_rows_dropped": empty_rows_dropped,
            "empty_cols_dropped": empty_cols_dropped,
            "nulls_found": nulls_found,
            "nulls_handled": nulls_handled,
            "whitespace_cells_trimmed": whitespace_trimmed,
            "currency_columns_parsed": currency_cols_parsed,
            "percentage_columns_parsed": percentage_cols_parsed,
            "date_columns_standardized": date_cols_standardized,
            "detected_column_types": detected_column_types,
            "column_formats": column_formats,
            "health_score": health_score,
        }
        return df, cleaning_report

    @staticmethod
    def _parse_formatted_numeric(series: pd.Series) -> pd.Series:
        def _convert(val: Any) -> float | None:
            if pd.isna(val):
                return np.nan
            s = str(val).strip()
            if not s or s.lower() in NULL_TOKENS:
                return np.nan
            negative = False
            if s.startswith("(") and s.endswith(")"):
                negative = True
                s = s[1:-1].strip()
            s = re.sub(r"[\$€£¥₹,\s%]", "", s)
            if not s:
                return np.nan
            try:
                num = float(s)
                return -num if negative else num
            except ValueError:
                return np.nan

        return series.map(_convert).astype("float64")

    @staticmethod
    def _format_iso_dates(dt_series: pd.Series) -> pd.Series:
        has_time = False
        valid = dt_series.dropna()
        if not valid.empty:
            has_time = bool(((valid.dt.hour != 0) | (valid.dt.minute != 0) | (valid.dt.second != 0)).any())
        fmt = "%Y-%m-%dT%H:%M:%S" if has_time else "%Y-%m-%d"
        return dt_series.dt.strftime(fmt).where(dt_series.notna(), pd.NA)

    def _build_profile(
        self,
        df: pd.DataFrame,
        raw_path: Path,
        cleaned_path: Path,
        cleaning_report: dict[str, Any],
    ) -> dict[str, Any]:
        numeric: list[str] = []
        dates: list[str] = []
        categorical: list[str] = []
        text: list[str] = []
        data_types: dict[str, str] = {}
        cardinality: dict[str, int] = {}
        column_stats: dict[str, dict[str, Any]] = {}
        column_formats = cleaning_report.get("column_formats", {})

        for column in df.columns:
            col_name = str(column)
            series = df[column]
            n_unique = int(series.nunique(dropna=True))
            cardinality[col_name] = n_unique

            if column_formats.get(col_name) == "date":
                dates.append(col_name)
                data_types[col_name] = "dateTime"
                valid_dates = series.dropna().astype(str)
                column_stats[col_name] = {
                    "type": "dateTime",
                    "distinct_count": n_unique,
                    "min": str(valid_dates.min()) if not valid_dates.empty else None,
                    "max": str(valid_dates.max()) if not valid_dates.empty else None,
                }
                continue

            if pd.api.types.is_numeric_dtype(series):
                numeric.append(col_name)
                data_types[col_name] = "double"
                column_stats[col_name] = {
                    "type": "double",
                    "format": column_formats.get(col_name, "number"),
                    "distinct_count": n_unique,
                    "sum": round(float(series.sum()), 4),
                    "mean": round(float(series.mean()), 4),
                    "min": round(float(series.min()), 4),
                    "max": round(float(series.max()), 4),
                }
                continue

            unique_ratio = n_unique / max(len(df), 1)
            average_length = float(series.dropna().astype(str).str.len().mean()) if series.notna().any() else 0.0
            is_id_like = ("_id" in col_name.lower() or col_name.lower().endswith("id")) and n_unique > 50
            if (unique_ratio > 0.5 and n_unique > 40) or average_length > 100 or is_id_like:
                text.append(col_name)
            else:
                categorical.append(col_name)
            data_types[col_name] = "string"
            top_vals = [str(v) for v in series.value_counts().head(8).index.tolist()]
            column_stats[col_name] = {
                "type": "string",
                "distinct_count": n_unique,
                "top_values": top_vals,
            }

        sample_rows = []
        for row in df.head(5).to_dict(orient="records"):
            sample_rows.append({
                str(k): (v.item() if hasattr(v, "item") else (None if pd.isna(v) else v))
                for k, v in row.items()
            })

        return {
            "filename": raw_path.name,
            "cleaned_filename": cleaned_path.name,
            "cleaned_file_path": str(cleaned_path),
            "file_size_bytes": raw_path.stat().st_size,
            "rows": int(len(df)),
            "columns": int(len(df.columns)),
            "column_names": [str(c) for c in df.columns],
            "numeric_columns": sorted(numeric),
            "categorical_columns": sorted(categorical),
            "date_columns": sorted(dates),
            "text_columns": sorted(text),
            "data_types": data_types,
            "column_formats": column_formats,
            "cardinality": cardinality,
            "column_stats": column_stats,
            "sample_rows": sample_rows,
            "table_name": "Dataset",
            "missing_values": {str(c): int(v) for c, v in df.isna().sum().items()},
            "cleaning_report": cleaning_report,
        }
