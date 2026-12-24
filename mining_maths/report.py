"""One report, printed either as aligned text or as JSON."""
from __future__ import annotations

import json
import textwrap
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Line:
    key: str
    label: str  # empty: in the JSON only
    value: Any  # goes into the JSON unrounded
    text: str  # goes on the screen


@dataclass
class Report:
    command: str
    title: str
    inputs: list[Line] = field(default_factory=list)
    results: list[Line] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    table_key: str = "table"
    table: list[dict[str, Any]] = field(default_factory=list)  # rows for JSON
    table_text: list[list[str]] = field(default_factory=list)  # header and rows for the screen

    def given(self, key: str, label: str, value: Any, text: Optional[str] = None) -> None:
        self.inputs.append(Line(key, label, value, str(value) if text is None else text))

    def result(self, key: str, label: str, value: Any, text: Optional[str] = None) -> None:
        self.results.append(Line(key, label, value, str(value) if text is None else text))

    def as_json(self) -> str:
        data: dict[str, Any] = {"command": self.command, "inputs": {line.key: line.value for line in self.inputs},
                                "results": {line.key: line.value for line in self.results}}
        if self.table:
            data[self.table_key] = self.table
        data["notes"] = self.notes
        return json.dumps(data, indent=2)

    def as_text(self) -> str:
        out = [self.title]
        width = max((len(line.label) for line in self.inputs + self.results), default=0)
        for heading, lines in (("Inputs", self.inputs), ("Result", self.results)):
            if lines:
                out += ["", heading] + [f"  {line.label:<{width}}  {line.text}" for line in lines if line.label]
        if self.table_text:
            out += [""] + [("  " + row).rstrip() for row in align(self.table_text)]
        if self.notes:
            out += [""] + [textwrap.fill("Note: " + note, 100, subsequent_indent="      ") for note in self.notes]
        return "\n".join(out)


def align(table: list[list[str]]) -> list[str]:
    """Pad the cells of a table: first column left, the others right."""
    widths = [max(len(row[i]) for row in table) for i in range(len(table[0]))]
    return ["  ".join(cell.ljust(w) if i == 0 else cell.rjust(w) for i, (cell, w) in enumerate(zip(row, widths)))
            for row in table]
