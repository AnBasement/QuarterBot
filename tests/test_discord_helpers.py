"""Tests for core/utils/discord_helpers.py."""

from core.utils.discord_helpers import pack_blocks, split_message


def test_short_text_is_one_message():
    assert split_message("a\nb") == ["a\nb"]


def test_long_text_splits_between_lines_under_the_limit():
    """A 12-14 team digest can pass 2,000 characters."""
    lines = [f"- Team {i:02d} with {100 + i}.00 points" for i in range(200)]
    text = "\n".join(lines)

    chunks = split_message(text)

    assert len(chunks) > 1
    assert all(len(c) <= 2000 for c in chunks)
    assert "\n".join(chunks) == text  # nothing lost, no line cut in half


def test_single_overlong_line_is_hard_cut():
    chunks = split_message("x" * 4500)

    assert [len(c) for c in chunks] == [2000, 2000, 500]


SEP = "---"


def test_blocks_that_fit_share_one_message_with_the_separator_between():
    assert pack_blocks(["a", "b", "c"], SEP) == ["a\n---\nb\n---\nc"]


def test_a_new_message_starts_when_the_next_block_would_pass_the_limit():
    # "aaaa" + "\n---\n" + "bbbb" is 13 characters: too long for a limit of 12.
    messages = pack_blocks(["aaaa", "bbbb", "cc"], SEP, limit=12)

    assert messages == ["aaaa", "bbbb\n---\ncc"]
    # The separator only sits between blocks that share a message.
    assert not any(m.startswith(SEP) or m.endswith(SEP) for m in messages)


def test_a_block_that_fits_is_never_cut_even_if_the_first_message_stays_short():
    messages = pack_blocks(["a", "b" * 9, "c"], SEP, limit=10)

    assert messages == ["a", "b" * 9, "c"]


def test_a_block_over_the_limit_is_cut_by_lines_and_the_next_block_joins_the_last_piece():
    big = "\n".join(["x" * 6] * 4)  # 4 lines, 27 characters

    messages = pack_blocks([big, "y"], SEP, limit=20)

    # Cut between lines (three lines fit in 20), then "y" joins the last piece.
    assert messages == ["xxxxxx\nxxxxxx\nxxxxxx", "xxxxxx\n---\ny"]


def test_no_blocks_give_no_messages():
    assert pack_blocks([], SEP) == []
