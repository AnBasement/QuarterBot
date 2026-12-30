"""Shared discord.py helpers."""

import discord


def get_text_channel(
    bot: discord.Client, channel_id: int
) -> discord.TextChannel | None:
    """Returns the channel if it exists and is a text channel, else None."""
    channel = bot.get_channel(channel_id)
    return channel if isinstance(channel, discord.TextChannel) else None


DISCORD_MESSAGE_LIMIT = 2000  # characters; Discord rejects longer messages


def split_message(text: str, limit: int = DISCORD_MESSAGE_LIMIT) -> list[str]:
    """Splits text into messages within Discord's limit, breaking between lines.

    A single line longer than the limit is cut.
    """
    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def pack_blocks(
    blocks: list[str], separator: str, limit: int = DISCORD_MESSAGE_LIMIT
) -> list[str]:
    """Packs blocks of text into messages within Discord's limit.

    A block is never split if it fits in a message by itself. Blocks that share
    a message have `separator` as a line between them. A block longer than the
    limit is cut by split_message().
    """
    messages: list[str] = []
    current = ""
    for block in blocks:
        candidate = f"{current}\n{separator}\n{block}" if current else block
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            messages.append(current)
            current = ""
        if len(block) <= limit:
            current = block
        else:
            *full, current = split_message(block, limit)
            messages += full
    if current:
        messages.append(current)
    return messages
