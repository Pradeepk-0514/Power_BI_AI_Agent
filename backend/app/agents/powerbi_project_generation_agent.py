import json
import re
from pathlib import Path
from typing import Any, Dict, List


class PowerBIProjectGenerationAgent:
    """
    Generates a Power BI Project (PBIP) structure.

    Target structure:

        Project/
        ├── Project.pbip
        ├── Project.Report/
        │   ├── definition.pbir
        │   └── definition/
        │       └── pages/
        │           └── Overview/
        │               ├── page.json
        │               └── visuals/
        │                   ├── ...
        │
        └── Project.SemanticModel/
            ├── definition.pbism
            └── definition/
                ├── database.tmdl
                ├── model.tmdl
                └── tables/
                    └── Dataset.tmdl

    Note:
    This generates a structured PBIP-oriented project.
    Power BI Desktop compatibility still needs to be
    validated against the exact PBIP/PBIR/TMDL schemas.
    """

    def __init__(self):
        pass

    # ==========================================================
    # PUBLIC METHOD
    # ==========================================================

    def generate(
        self,
        profile: Dict[str, Any],
        dashboard: Dict[str, Any],
        source_path: str = ""
    ) -> Dict[str, Any]:

        dashboard_title = dashboard.get(
            "dashboard_title",
            "AI Generated Dashboard"
        )

        pages = dashboard.get("pages", [])

        project_name = self._create_project_name(
            dashboard_title
        )

        files: List[Dict[str, Any]] = []

        # ------------------------------------------------------
        # 1. PBIP PROJECT FILE
        # ------------------------------------------------------

        files.append({
            "path": f"{project_name}.pbip",
            "content": self._generate_pbip_file(
                project_name
            )
        })

        # ------------------------------------------------------
        # 2. REPORT DEFINITION
        # ------------------------------------------------------

        files.append({
            "path": (
                f"{project_name}.Report/"
                "definition.pbir"
            ),
            "content": self._generate_definition_pbir(
                project_name
            )
        })

        files.append({
            "path": (
                f"{project_name}.Report/"
                "definition/version.json"
            ),
            "content": self._generate_report_version()
        })

        files.append({
            "path": (
                f"{project_name}.Report/"
                "definition/report.json"
            ),
            "content": self._generate_report_definition()
        })

        # ------------------------------------------------------
        # 3. REPORT PAGES + VISUALS
        # ------------------------------------------------------

        report_files = self._generate_report_files(
            project_name,
            pages
        )

        files.extend(report_files)

        # ------------------------------------------------------
        # 4. SEMANTIC MODEL DEFINITION
        # ------------------------------------------------------

        files.append({
            "path": (
                f"{project_name}.SemanticModel/"
                "definition.pbism"
            ),
            "content": self._generate_definition_pbism()
        })

        files.append({
            "path": (
                f"{project_name}.SemanticModel/"
                "version.json"
            ),
            "content": self._generate_definition_version()
        })

        # ------------------------------------------------------
        # 5. TMDL SEMANTIC MODEL
        # ------------------------------------------------------

        semantic_files = self._generate_tmdl_files(
            project_name,
            profile,
            source_path
        )

        files.extend(semantic_files)

        # ------------------------------------------------------
        # RETURN
        # ------------------------------------------------------

        return {
            "project_name": project_name,
            "project_type": "Power BI Project",
            "status": "generated",
            "files": files
        }

    # ==========================================================
    # PROJECT NAME
    # ==========================================================

    def _create_project_name(
        self,
        dashboard_title: str
    ) -> str:

        name = dashboard_title.strip()

        if not name:
            name = "AI_Generated_Dashboard"

        name = re.sub(
            r"[^a-zA-Z0-9_]+",
            "_",
            name
        )

        name = re.sub(
            r"_+",
            "_",
            name
        )

        name = name.strip("_")

        if not name:
            name = "AI_Generated_Dashboard"

        return name

    # ==========================================================
    # PBIP
    # ==========================================================

    def _generate_pbip_file(
        self,
        project_name: str
    ) -> str:

        pbip = {
            "version": "1.0",
            "artifacts": [
                {
                    "report": {
                        "path": (
                            f"{project_name}.Report"
                        )
                    }
                }
            ]
        }

        return json.dumps(
            pbip,
            indent=4
        )

    # ==========================================================
    # DEFINITION.PBIR
    # ==========================================================

    def _generate_definition_pbir(
        self,
        project_name: str
    ) -> str:

        definition = {
            "$schema": (
                "https://developer.microsoft.com/"
                "json-schemas/fabric/item/"
                "report/definitionProperties/"
                "2.0.0/schema.json"
            ),
            "version": "4.0",
            "datasetReference": {
                "byPath": {
                    "path": (
                        f"../{project_name}"
                        ".SemanticModel"
                    )
                }
            }
        }

        return json.dumps(
            definition,
            indent=4
        )

    def _generate_report_version(self) -> str:

        definition_version = {
            "$schema": (
                "https://developer.microsoft.com/"
                "json-schemas/fabric/item/report/definition/"
                "versionMetadata/1.0.0/schema.json"
            ),
            "version": "1.0.0"
        }

        return json.dumps(
            definition_version,
            indent=4
        )

    def _generate_report_definition(self) -> str:

        definition = {
            "$schema": (
                "https://developer.microsoft.com/"
                "json-schemas/fabric/item/report/definition/"
                "report/1.0.0/schema.json"
            ),
            "layoutOptimization": "None",
            "themeCollection": {},
            "sections": [
                {
                    "name": "Overview",
                    "displayName": "Overview",
                    "visualContainers": []
                }
            ]
        }

        return json.dumps(
            definition,
            indent=4
        )

    # ==========================================================
    # REPORT FILES
    # ==========================================================

    def _generate_report_files(
        self,
        project_name: str,
        pages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:

        files: List[Dict[str, Any]] = []

        if not pages:
            pages = [{
                "page_number": 1,
                "page_name": "Overview",
                "purpose": (
                    "AI generated dashboard overview."
                ),
                "visuals": []
            }]

        for page_index, page in enumerate(
            pages,
            start=1
        ):

            page_name = page.get(
                "page_name",
                f"Page {page_index}"
            )

            page_folder_name = (
                self._safe_folder_name(page_name)
            )

            page_path = (
                f"{project_name}.Report/"
                f"definition/pages/"
                f"{page_folder_name}"
            )

            # --------------------------------------------------
            # PAGE JSON
            # --------------------------------------------------

            page_definition = {
                "$schema": (
                    "https://developer.microsoft.com/"
                    "json-schemas/fabric/item/report/definition/"
                    "page/1.0.0/schema.json"
                ),
                "name": page_folder_name,
                "displayName": page_name,
                "displayOption": "FitToPage",
                "width": 1280,
                "height": 720,
                "filters": "[]",
                "config": "{}",
                "visualContainers": []
            }

            files.append({
                "path": (
                    f"{page_path}/page.json"
                ),
                "content": json.dumps(
                    page_definition,
                    indent=4
                )
            })

        return files

    # ==========================================================
    # VISUAL DEFINITION
    # ==========================================================

    def _generate_visual_definition(
        self,
        visual: Dict[str, Any],
        visual_id: str
    ) -> Dict[str, Any]:

        requested_type = visual.get(
            "visual_type",
            visual.get(
                "type",
                "chart"
            )
        )

        visual_type = {
            "line_chart": "lineChart",
            "bar_chart": "clusteredBarChart",
            "kpi_card": "card",
            "card": "card"
        }.get(
            requested_type,
            "card"
        )

        title = visual.get(
            "title",
            "AI Generated Visual"
        )

        position = visual.get(
            "position",
            {
                "x": 0,
                "y": 0,
                "width": 400,
                "height": 250
            }
        )

        configuration = visual.get(
            "configuration",
            {}
        )

        return {
            "$schema": (
                "https://developer.microsoft.com/"
                "json-schemas/fabric/item/report/definition/"
                "visualContainer/1.0.0/schema.json"
            ),
            "name": visual_id,
            "position": {
                "x": position.get("x", 0),
                "y": position.get("y", 0),
                "width": position.get("width", 400),
                "height": position.get("height", 250)
            },
            "visual": {
                "visualType": visual_type,
                "query": {
                    "queryState": {}
                }
            }
        }

    # ==========================================================
    # SEMANTIC MODEL
    # ==========================================================

    def _generate_definition_pbism(self) -> str:

        definition = {
            "$schema": (
                "https://developer.microsoft.com/"
                "json-schemas/fabric/item/"
                "semanticModel/definitionProperties/"
                "1.0.0/schema.json"
            ),
            "version": "4.0"
        }

        return json.dumps(
            definition,
            indent=4
        )

    def _generate_definition_version(self) -> str:

        definition_version = {
            "$schema": (
                "https://developer.microsoft.com/"
                "json-schemas/fabric/item/version/"
                "1.0.0/schema.json"
            ),
            "version": "1.0.0"
        }

        return json.dumps(
            definition_version,
            indent=4
        )

    # ==========================================================
    # TMDL FILES
    # ==========================================================

    def _generate_tmdl_files(
        self,
        project_name: str,
        profile: Dict[str, Any],
        source_path: str
    ) -> List[Dict[str, Any]]:

        files: List[Dict[str, Any]] = []

        base_path = (
            f"{project_name}.SemanticModel/"
            "definition"
        )

        # ------------------------------------------------------
        # DATABASE.TMDL
        # ------------------------------------------------------

        database_tmdl = self._generate_database_tmdl()

        files.append({
            "path": (
                f"{base_path}/database.tmdl"
            ),
            "content": database_tmdl
        })

        # ------------------------------------------------------
        # MODEL.TMDL
        # ------------------------------------------------------

        model_tmdl = self._generate_model_tmdl()

        files.append({
            "path": (
                f"{base_path}/model.tmdl"
            ),
            "content": model_tmdl
        })

        # ------------------------------------------------------
        # DATASET TABLE
        # ------------------------------------------------------

        table_tmdl = self._generate_dataset_table_tmdl(
            profile,
            source_path
        )

        files.append({
            "path": (
                f"{base_path}/tables/"
                "Dataset.tmdl"
            ),
            "content": table_tmdl
        })

        return files

    # ==========================================================
    # DATABASE.TMDL
    # ==========================================================

    def _generate_database_tmdl(self) -> str:

        return """database
    compatibilityLevel: 1606
"""

    # ==========================================================
    # MODEL.TMDL
    # ==========================================================

    def _generate_model_tmdl(self) -> str:

        return """model Model
    culture: en-US
    defaultPowerBIDataSourceVersion: powerBI_V3
"""

    # ==========================================================
    # DATASET.TMDL
    # ==========================================================

    def _generate_dataset_table_tmdl(
        self,
        profile: Dict[str, Any],
        source_path: str
    ) -> str:

        numeric_columns = profile.get(
            "numeric_columns",
            []
        )

        categorical_columns = profile.get(
            "categorical_columns",
            []
        )

        date_columns = profile.get(
            "date_columns",
            []
        )

        lines: List[str] = []

        lines.append(
            "table Dataset"
        )

        lines.append(
            "    lineageTag: "
            "00000000-0000-0000-0000-000000000001"
        )

        lines.append("")

        lines.extend(
            self._generate_partition_tmdl(
                profile,
                source_path
            )
        )

        lines.append("")

        # ------------------------------------------------------
        # NUMERIC COLUMNS
        # ------------------------------------------------------

        for index, column in enumerate(
            numeric_columns,
            start=1
        ):

            safe_column = self._safe_tmdl_name(
                column
            )

            lines.append(
                f"    column {safe_column}"
            )

            lines.append(
                "        dataType: double"
            )

            lines.append(
                f"        sourceColumn: {safe_column}"
            )

            lines.append(
                "        summarizeBy: sum"
            )

            lines.append(
                f"        lineageTag: "
                f"00000000-0000-0000-0000-"
                f"{index:012d}"
            )

            lines.append("")

        # ------------------------------------------------------
        # TEXT COLUMNS
        # ------------------------------------------------------

        for index, column in enumerate(
            categorical_columns,
            start=100
        ):

            safe_column = self._safe_tmdl_name(
                column
            )

            lines.append(
                f"    column {safe_column}"
            )

            lines.append(
                "        dataType: string"
            )

            lines.append(
                f"        sourceColumn: {safe_column}"
            )

            lines.append(
                "        summarizeBy: none"
            )

            lines.append(
                f"        lineageTag: "
                f"00000000-0000-0000-0000-"
                f"{index:012d}"
            )

            lines.append("")

        # ------------------------------------------------------
        # DATE COLUMNS
        # ------------------------------------------------------

        for index, column in enumerate(
            date_columns,
            start=200
        ):

            safe_column = self._safe_tmdl_name(
                column
            )

            lines.append(
                f"    column {safe_column}"
            )

            lines.append(
                "        dataType: dateTime"
            )

            lines.append(
                f"        sourceColumn: {safe_column}"
            )

            lines.append(
                "        summarizeBy: none"
            )

            lines.append(
                f"        lineageTag: "
                f"00000000-0000-0000-0000-"
                f"{index:012d}"
            )

            lines.append("")

        return "\n".join(lines)

    def _generate_partition_tmdl(
        self,
        profile: Dict[str, Any],
        source_path: str
    ) -> List[str]:

        if not source_path:
            source_path = "C:/data/dataset.csv"

        else:
            source_path = str(
                Path(source_path).resolve()
            )

        escaped_path = source_path.replace(
            "\\",
            "/"
        ).replace(
            '"',
            '""'
        )

        extension = source_path.lower().rsplit(
            ".",
            1
        )[-1]

        if extension == "csv":
            source = [
                "            let",
                (
                    '                Source = Csv.Document('
                    f'File.Contents("{escaped_path}"), '
                    '[Delimiter=",", Encoding=65001, '
                    'QuoteStyle=QuoteStyle.Csv]),'
                ),
                (
                    "                PromotedHeaders = "
                    "Table.PromoteHeaders(Source, "
                    "[PromoteAllScalars=true])"
                ),
                "            in",
                "                PromotedHeaders"
            ]
        else:
            source = [
                "            let",
                (
                    '                Source = Excel.Workbook('
                    f'File.Contents("{escaped_path}"), '
                    "null, true),"
                ),
                (
                    "                FirstSheet = Source{0}[Data],"
                ),
                (
                    "                PromotedHeaders = "
                    "Table.PromoteHeaders(FirstSheet, "
                    "[PromoteAllScalars=true])"
                ),
                "            in",
                "                PromotedHeaders"
            ]

        return [
            "    partition Dataset = m",
            "        mode: import",
            "        source =",
            *source
        ]

    # ==========================================================
    # SAFE FOLDER NAME
    # ==========================================================

    def _safe_folder_name(
        self,
        value: str
    ) -> str:

        value = value.strip()

        value = re.sub(
            r"[^a-zA-Z0-9_-]+",
            "_",
            value
        )

        value = re.sub(
            r"_+",
            "_",
            value
        )

        value = value.strip("_")

        if not value:
            return "Unnamed"

        return value

    # ==========================================================
    # SAFE TMDL NAME
    # ==========================================================

    def _safe_tmdl_name(
        self,
        value: str
    ) -> str:

        value = str(value).strip()

        value = re.sub(
            r"[^a-zA-Z0-9_]+",
            "_",
            value
        )

        value = value.strip("_")

        if not value:
            return "Column"

        return value