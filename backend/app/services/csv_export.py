"""清单 CSV 渲染：实时导出与按交接快照重发旧清单共用同一份列序与转义规则。"""
from __future__ import annotations

import csv
import io
from typing import Any


def render_module_csv(module: str, list_fields: list[str], rows: list[dict[str, Any]]) -> str:
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *list_fields, "status"])
    for item in rows:
        values = [
            item.get("id"),
            *(item.get(field, "") for field in list_fields),
            item.get("status", ""),
        ]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return output.getvalue()
