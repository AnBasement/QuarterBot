"""Tests for the settings helpers in data/config.py."""

from data.config import name_list


class TestNameList:
    """Comma-separated setting values, e.g. DIGEST_SECTIONS."""

    def test_unset_gives_the_default(self):
        assert name_list(None, ("a", "b")) == ["a", "b"]

    def test_blank_gives_the_default(self):
        # A blank setting most likely isn't meant to post nothing at all.
        assert name_list("", ("a", "b")) == ["a", "b"]
        assert name_list(" , ", ("a", "b")) == ["a", "b"]

    def test_keeps_the_order_trims_and_lowercases(self):
        assert name_list(" PPR, Results ", ("a",)) == ["ppr", "results"]

    def test_empty_parts_are_skipped(self):
        assert name_list("ppr,,results,", ("a",)) == ["ppr", "results"]
