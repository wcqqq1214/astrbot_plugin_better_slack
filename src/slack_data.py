"""Read Slack tables and present structured data in the current conversation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from astrbot.api.event import MessageChain
from astrbot.api.message_components import Plain
from astrbot.api.platform import AstrBotMessage
from astrbot.core.agent.tool import FunctionTool
from astrbot.core.astr_agent_runtime.context import AgentContextWrapper
from astrbot.core.astr_agent_runtime.tools.output import prepare_tool_output
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent

from .config_state import SETTINGS


def _cell_text(cell: dict) -> str:
    if cell["type"] == "raw_number":
        return str(cell["value"])
    if cell["type"] == "user":
        return f"@{cell['user_id']}"
    if cell["type"] == "emoji":
        return f":{cell['name']}:"
    if cell["type"] == "action_cell":
        return cell["element"]["text"]["text"]
    return (
        cell.get("text")
        or cell.get("url")
        or "".join(_cell_text(child) for child in cell.get("elements", []))
    )


def include_tables(message: AstrBotMessage) -> None:
    """Append the table blocks that AstrBot's Slack text parser skips."""
    raw = message.raw_message
    for source in (raw, *raw.get("attachments", [])):
        for block in source.get("blocks", []):
            if block["type"] not in {"table", "data_table"}:
                continue
            lines = ["[Slack table] " + block.get("caption", "")]
            for row in block["rows"]:
                lines.append("\t".join(_cell_text(cell) for cell in row))
            text = "\n" + "\n".join(lines)
            message.message_str += text
            message.message.append(Plain(text))


@dataclass
class SlackDataMessage(MessageChain):
    """Carry a validated block alongside a portable plain-text representation."""

    block: dict = field(default_factory=dict)


class SlackDataTool(FunctionTool):
    """Send tabular or numeric data to the requesting Slack thread."""

    async def call(
        self,
        context: AgentContextWrapper,
        *,
        kind: str,
        title: str,
        columns: list[str],
        rows: list[list[str | float]],
        final: bool = True,
    ) -> str | None:
        """Build a Slack block without accepting arbitrary destinations or Block Kit.

        Args:
            context: Runtime context controlling delivery.
            kind: Table or chart type.
            title: Chart title or table caption.
            columns: Header row with column names.
            rows: Data, with one value per column.
            final: End the turn after delivering this block.

        Returns:
            None for a final delivery, otherwise a receipt for the caller.

        Raises:
            ValueError: The requested presentation is invalid.
        """
        event = context.context.event
        if not SETTINGS.native_data_blocks or not isinstance(event, SlackMessageEvent):
            raise ValueError("Slack data output is disabled for this session.")
        if not rows or not columns or any(len(row) != len(columns) for row in rows):
            raise ValueError("Provide non-empty rows matching the column count.")
        values: list[Sequence[str | float]] = [columns, *rows]
        block: dict
        text = title + "\n" + "\n".join("\t".join(map(str, row)) for row in values)
        if kind == "table":
            if (
                len(rows) > 200
                or len(columns) > 20
                or sum(len(str(cell)) for row in values for cell in row) > 20_000
            ):
                raise ValueError(
                    "A Slack table supports 200 rows, 20 columns and 20,000 characters."
                )
            block = {
                "type": "data_table",
                "caption": title,
                "rows": [
                    [
                        {"type": "raw_text", "text": cell}
                        if isinstance(cell, str)
                        else {"type": "raw_number", "value": cell, "text": str(cell)}
                        for cell in row
                    ]
                    for row in values
                ],
            }
        else:
            labels = [str(row[0]) for row in rows]
            names = columns[1:]
            if (
                kind not in {"bar", "line", "area", "pie"}
                or not 1 <= len(names) <= 12
                or len(rows) > 20
                or len(set(names)) != len(names)
                or len(set(labels)) != len(labels)
                or any(len(name) > 20 for name in names + labels)
            ):
                raise ValueError(
                    "Charts require up to 20 unique labels and 1–12 unique series, each up to 20 characters."
                )
            series: list[dict] = []
            chart: dict
            for i, name in enumerate(names, 1):
                series.append(
                    {
                        "name": name,
                        "data": [
                            {"label": label, "value": float(row[i])}
                            for label, row in zip(labels, rows, strict=True)
                        ],
                    }
                )
            if kind == "pie":
                if (
                    len(names) != 1
                    or len(rows) > 12
                    or any(point["value"] <= 0 for point in series[0]["data"])
                ):
                    raise ValueError(
                        "Pie charts require one series with up to 12 positive values."
                    )
                chart = {"type": kind, "segments": series[0]["data"]}
            else:
                chart = {
                    "type": kind,
                    "series": series,
                    "axis_config": {
                        "categories": labels,
                        "x_label": columns[0][:50],
                        "y_label": ", ".join(names)[:50],
                    },
                }
            block = {"type": "data_visualization", "title": title, "chart": chart}

        message = SlackDataMessage(block=block, type="tool_direct_result").message(text)
        if not prepare_tool_output(context.context, message):
            return "Prepared the data for the caller."
        await event.send(message)
        if final:
            return None
        return "Sent the data in Slack. Continue with the remaining work."


DATA_TOOL = SlackDataTool(
    name="slack_send_data",
    description=(
        "Display a table or chart in this Slack conversation. Use only for structured data. "
        "For charts use the first column as category labels and numeric values for other columns. "
        "Charts accept 20 rows and 12 series, with names and labels up to 20 characters. "
        "Pie charts accept one positive series with up to 12 rows."
    ),
    parameters={
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["table", "bar", "line", "area", "pie"]},
            "title": {"type": "string", "minLength": 1, "maxLength": 50},
            "final": {
                "type": "boolean",
                "description": "Ends the turn by default. Set false if more actions or an explanation should follow.",
            },
            "columns": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
                "maxItems": 20,
            },
            "rows": {
                "type": "array",
                "items": {
                    "type": "array",
                    "items": {"anyOf": [{"type": "string"}, {"type": "number"}]},
                },
                "minItems": 1,
                "maxItems": 200,
            },
        },
        "required": ["kind", "title", "columns", "rows"],
        "additionalProperties": False,
    },
)
