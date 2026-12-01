"""Settings read from the environment. See .env.example for descriptions."""

import os

# Name of the weekly pick'em game in the bot's messages.
GAME_NAME = os.getenv("GAME_NAME", "Weekly Pick'em")

# Name of the fantasy league, e.g. in the season-end standings banner.
LEAGUE_NAME = os.getenv("LEAGUE_NAME", "The League")

# Spreadsheets are found by name and must be shared with the service account.
PICKEM_SHEET_NAME = os.getenv("PICKEM_SHEET_NAME", "Pick'em")

# Only post player updates for positions the league has a lineup slot for
PLAYER_UPDATES_ONLY_LEAGUE_POSITIONS = os.getenv(
    "PLAYER_UPDATES_ONLY_LEAGUE_POSITIONS", "false"
).strip().lower() in {"true", "1", "yes"}

# Written into the pick'em sheet and searched for later, so they must match
# what's already in the sheet (or season totals restart from zero).
WEEKLY_POINTS_SHEET_LABEL = os.getenv("WEEKLY_POINTS_SHEET_LABEL", "Weekly points")
SEASON_TOTAL_SHEET_LABEL = os.getenv("SEASON_TOTAL_SHEET_LABEL", "Season total")
DRAW_SHEET_LABEL = os.getenv("DRAW_SHEET_LABEL", "Tie")

# IANA timezone name, e.g. America/New_York.
LEAGUE_TIMEZONE = os.getenv("LEAGUE_TIMEZONE", "Europe/Oslo")

# Last week of the ESPN fantasy season, playoffs included.
FANTASY_FINAL_WEEK = int(os.getenv("FANTASY_FINAL_WEEK", "17"))

# The weekly digest's sections and awards, by name. The settings list which to
# post, comma-separated, in posting order; the default is all of them.
DIGEST_SECTION_NAMES = (
    "results",
    "awards",
    "winningstreaks",
    "losingstreaks",
    "ppr",
    "preview",
)
DIGEST_AWARD_NAMES = (
    "nailbiter",
    "topscorer",
    "lowestscorer",
    "bench",
    "overachiever",
    "underachiever",
)


def name_list(raw: str | None, default: tuple[str, ...]) -> list[str]:
    """Comma-separated names from a setting, trimmed and lowercased.
    The default when the setting is missing or holds no names."""
    names = [name.strip().lower() for name in (raw or "").split(",")]
    names = [name for name in names if name]
    return names or list(default)


DIGEST_SECTIONS = name_list(os.getenv("DIGEST_SECTIONS"), DIGEST_SECTION_NAMES)
DIGEST_AWARDS = name_list(os.getenv("DIGEST_AWARDS"), DIGEST_AWARD_NAMES)
