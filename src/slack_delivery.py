"""Deliver ordered Slack messages, media and Block Kit fallbacks."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from itertools import groupby
from typing import Any

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import (
    ActionRow,
    At,
    BaseMessageComponent,
    File,
    Image,
    Plain,
    Record,
    Reply,
    Video,
)
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from astrbot.core.utils.media_utils import MediaResolver
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from .config_state import SETTINGS
from .slack_data import SlackDataMessage
from .slack_markdown import MARKDOWN_LIMIT, split_slack_markdown
from .slack_stream import slack_api_request
from .slack_threads import remember_thread

_BLOCK_FORMAT_ERRORS = {
    "invalid_blocks",
    "invalid_blocks_format",
    "msg_blocks_too_long",
    "msg_too_long",
    "too_many_blocks",
}


def _delivery_parts(
    segments: list[BaseMessageComponent],
) -> Iterator[str | list[BaseMessageComponent]]:
    """Keep short mixed blocks together and send media in its original position."""
    text_types = (Plain, Reply, At)
    text_only = all(isinstance(part, text_types) for part in segments)
    if (
        text_only
        or sum(
            len(part.text) if isinstance(part, Plain) else len(f"<@{part.qq}>")
            for part in segments
            if isinstance(part, (Plain, At))
        )
        > MARKDOWN_LIMIT
    ):
        # Send long text runs separately so Markdown splitting can preserve fences.
        for is_text, run in groupby(
            segments, lambda part: isinstance(part, text_types)
        ):
            if is_text:
                yield "".join(
                    part.text if isinstance(part, Plain) else f"<@{part.qq}>"
                    for part in run
                    if not isinstance(part, Reply)
                )
            else:
                for part in run:
                    yield [part]
        return

    for is_media, run in groupby(
        segments, lambda part: isinstance(part, (Record, Video))
    ):
        if is_media:
            for part in run:
                yield [part]
        else:
            yield list(run)


async def _parse_slack_blocks(
    segments: list[BaseMessageComponent],
    web_client: AsyncWebClient,
    channel_id: str,
    plain_texts: set[str],
    thread_ts: str | None,
) -> tuple[list[dict], str]:
    """Build Slack blocks and upload audio and video to the destination conversation."""
    blocks = []
    text_content = ""
    fallback_text = ""

    for segment in segments:
        if isinstance(segment, Plain):
            text_content += segment.text
            fallback_text += segment.text
        elif isinstance(segment, At):
            text_content += f"<@{segment.qq}>"
        elif isinstance(segment, (Record, Video)):
            try:
                if not channel_id:
                    raise ValueError("Slack media upload requires a destination.")
                if channel_id.startswith(("U", "W")):
                    response = await web_client.conversations_open(users=channel_id)
                    channel_id = response["channel"]["id"]
                audio = isinstance(segment, Record)
                media = MediaResolver(
                    await segment._resolve_file_source(),
                    media_type="audio" if audio else "video",
                )
                async with media.as_path(
                    target_format="wav" if audio else None
                ) as resolved:
                    response = await web_client.files_upload_v2(
                        file=await asyncio.to_thread(resolved.path.read_bytes),
                        filename=resolved.path.name,
                        channel=channel_id,
                        **({"thread_ts": thread_ts} if thread_ts else {}),
                    )
                if not response["ok"]:
                    raise RuntimeError(response.get("error", "Media upload failed"))
                remember_thread(web_client, channel_id, thread_ts)
            except Exception:
                if isinstance(segment, Video):
                    raise
                logger.warning("Slack audio upload failed.", exc_info=True)
                if segment.text not in plain_texts:
                    text_content += segment.text or "[Audio]"
        else:
            if text_content.strip():
                blocks.append(
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": text_content},
                    }
                )
                text_content = ""

            block = await SlackMessageEvent._from_segment_to_slack_block(
                segment, web_client
            )
            if block:
                blocks.append(block)
            if isinstance(segment, ActionRow):
                fallback_text += segment.fallback_text or " / ".join(
                    button.label for button in segment.buttons
                )

    if text_content.strip():
        blocks.append(
            {"type": "section", "text": {"type": "mrkdwn", "text": text_content}}
        )

    if any(isinstance(segment, ActionRow) for segment in segments):
        return blocks, fallback_text
    return blocks, "" if blocks else text_content


async def send_slack_message(
    message: MessageChain,
    web_client: AsyncWebClient,
    channel_id: str,
    plain_texts: set[str] | None = None,
    thread_ts: str | None = None,
) -> None:
    """Send one ordered message to a Slack destination.

    Args:
        message: Components in display order.
        web_client: Client for this Slack workspace.
        channel_id: Conversation ID or recipient user ID.
        plain_texts: Text already sent separately alongside audio.
        thread_ts: Parent timestamp for a thread reply.
    """
    destination: dict[str, Any] = {"channel": channel_id}
    if thread_ts:
        destination["thread_ts"] = thread_ts

    async def post(**body: Any) -> None:
        await slack_api_request(web_client, "chat_postMessage", **destination, **body)
        remember_thread(web_client, channel_id, thread_ts)

    if isinstance(message, SlackDataMessage):
        body = {"text": message.get_plain_text(), "mrkdwn": False}
        try:
            await post(**body, blocks=[message.block])
        except SlackApiError as exc:
            if exc.response.get("error") not in _BLOCK_FORMAT_ERRORS | {
                "feature_not_enabled"
            }:
                raise
            await post(**body)
        return

    plain_texts = (plain_texts or set()) | {
        segment.text for segment in message.chain if isinstance(segment, Plain)
    }
    for segments in _delivery_parts(message.chain):
        if isinstance(segments, str):
            for part in split_slack_markdown(segments):
                if not part.strip():
                    continue
                if not SETTINGS.enable_progressive_streaming:
                    await post(text=part)
                    continue
                try:
                    await post(markdown_text=part)
                except SlackApiError as error:
                    if error.response.get("error") != "no_text":
                        raise
                    await post(text=part, mrkdwn=False)
            continue

        blocks, text = await _parse_slack_blocks(
            segments, web_client, channel_id, plain_texts, thread_ts
        )
        if not blocks and not text.strip():
            continue

        if any(block["type"] == "image" for block in blocks) and all(
            isinstance(segment, (Plain, Reply, At, Image)) for segment in segments
        ):
            markdown_length = sum(
                len(block["text"]["text"])
                for block in blocks
                if block["type"] == "section"
            )
            if (
                SETTINGS.enable_progressive_streaming
                and 0 < markdown_length <= MARKDOWN_LIMIT
            ):
                markdown_blocks = [
                    {"type": "markdown", "text": block["text"]["text"]}
                    if block["type"] == "section"
                    else block
                    for block in blocks
                ]
                fallback_text = "\n\n".join(
                    block["text"]
                    if block["type"] == "markdown"
                    else f"[{block['alt_text']}]"
                    for block in markdown_blocks
                )
                try:
                    await post(text=fallback_text, blocks=markdown_blocks)
                except SlackApiError as error:
                    if error.response.get("error") not in _BLOCK_FORMAT_ERRORS:
                        raise
                else:
                    continue

        try:
            await post(text=text, blocks=blocks or None)
        except SlackApiError as error:
            if error.response.get("error") not in _BLOCK_FORMAT_ERRORS:
                raise
            parts = []
            for segment in segments:
                if isinstance(segment, Plain):
                    parts.append(segment.text)
                elif isinstance(segment, At):
                    parts.append(f"<@{segment.qq}>")
                elif isinstance(segment, File):
                    parts.append(f" [文件: {segment.name}] ")
                elif isinstance(segment, Image):
                    parts.append(" [图片] ")
                elif isinstance(segment, ActionRow):
                    parts.append(
                        segment.fallback_text
                        or " / ".join(button.label for button in segment.buttons)
                    )
                elif isinstance(segment, Record) and segment.text not in plain_texts:
                    parts.append(segment.text or "[Audio]")
            await post(text="".join(parts))
