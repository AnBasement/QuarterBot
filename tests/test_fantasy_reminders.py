"""Tests for fantasy_reminders.py"""

import asyncio
from unittest.mock import AsyncMock, Mock, patch
from datetime import datetime
import pytest
import pytz
import requests

from cogs.fantasy_reminders import SECTION_DIVIDER, FantasyReminders, setup
from data.config import FANTASY_FINAL_WEEK
from cogs.ppr import PPR
from cogs.streamer import Streamer
from data.channel_ids import ADMIN_CHANNEL_ID, REMINDER_CHANNEL_ID
from core.errors import PPRFetchError, SheetNotFoundError, StreamerFetchError
from data.messages import (
    BENCH_AWARD_LABEL,
    BRACKET_FINAL_LABEL,
    BRACKET_LOWER_LABEL,
    BRACKET_UPPER_CONSOLATION_LABEL,
    BRACKET_UPPER_LABEL,
    LOSS_STREAKS_HEADER_LABEL,
    LOWEST_SCORER_LABEL,
    NAILBITER_LABEL,
    NO_GAMES_RECAP_LABEL,
    OVERACHIEVER_LABEL,
    SEASON_END_MESSAGE,
    TOP_SCORER_LABEL,
    UNDERACHIEVER_LABEL,
    WAIVER_REMINDER_MESSAGE,
    WIN_STREAKS_HEADER_LABEL,
)


def _close_instead_of_scheduling(coro):
    """Stands in for loop.create_task. The cog's background loops never run
    in these tests, so close them rather than leave them un-awaited (which
    fills the test output with "coroutine was never awaited" warnings)."""
    if asyncio.iscoroutine(coro):
        coro.close()


@pytest.fixture(name="mock_bot")
def fixture_mock_bot():
    bot = Mock()
    bot.loop = Mock()
    bot.loop.create_task = Mock(side_effect=_close_instead_of_scheduling)
    bot.wait_until_ready = AsyncMock()
    bot.get_channel = Mock()
    bot.add_cog = AsyncMock()
    return bot


@pytest.fixture(name="mock_channel")
def fixture_mock_channel():
    channel = Mock()
    channel.send = AsyncMock()
    return channel


class TestFantasyReminders:

    def test_init(self, mock_bot):
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)

            assert cog.bot == mock_bot
            assert cog.league_tz.zone == "Europe/Oslo"
            assert cog.last_sent_date is None

    def test_player_kickoff_normalizes_naive_datetime(self, mock_bot):
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)

        player = Mock()
        player.game_date = datetime(2024, 1, 1, 18, 0, 0)

        kickoff = cog._player_kickoff(player)

        assert kickoff is not None
        assert kickoff.tzinfo is not None
        assert kickoff.utcoffset() is not None

    def test_inactive_alert_send_time_normal_kickoff_unchanged(self, mock_bot):
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)

        tz = pytz.timezone("Europe/Oslo")
        kickoff = tz.localize(datetime(2024, 9, 8, 13, 0))

        send_time = cog._inactive_alert_send_time(kickoff)

        assert send_time == tz.localize(datetime(2024, 9, 8, 12, 0))

    def test_inactive_alert_send_time_early_morning_kickoff_clamped_to_previous_evening(
        self, mock_bot
    ):
        """E.g. an international game: warn the evening before, not at night."""
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)

        tz = pytz.timezone("Europe/Oslo")
        kickoff = tz.localize(datetime(2024, 9, 8, 2, 15))

        send_time = cog._inactive_alert_send_time(kickoff)

        assert send_time == tz.localize(datetime(2024, 9, 7, 22, 0))
        assert send_time < kickoff

    @pytest.mark.asyncio
    async def test_setup_function(self, mock_bot):
        await setup(mock_bot)
        mock_bot.add_cog.assert_called_once()

    @pytest.mark.asyncio
    async def test_final_week_standings_banner_uses_league_name_and_actual_year(
        self, mock_bot, mock_channel
    ):
        """The banner uses LEAGUE_NAME and the league's actual year."""
        team = Mock()
        team.team_name = "Test Team"
        team.wins = 10
        team.losses = 4
        team.points_for = 1234.56
        team.outcomes = []

        box = Mock()
        box.home_team = team
        box.away_team = team
        box.home_score = 100.0
        box.away_score = 90.0
        box.home_lineup = []
        box.away_lineup = []
        box.home_projected = 95.0
        box.away_projected = 95.0

        league = Mock()
        league.scoringPeriodId = 18  # Tuesday after FANTASY_FINAL_WEEK (17)
        league.year = 2031
        league.teams = [team]
        league.standings.return_value = [team]
        league.box_scores.return_value = [box]

        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)

        await cog.build_matchup_digest(mock_channel, league)

        mock_channel.send.assert_called_once()
        sent_message = mock_channel.send.call_args.args[0]
        assert "**The League 2031**" in sent_message


def streak_outcomes(streak_type: str, streak_length: int) -> list[str]:
    """A team's outcomes (espn_api's `team.outcomes`: one entry per week, "U"
    for a week not played yet) that end in the given streak."""
    if not streak_length:
        return []
    letter = "W" if streak_type.upper().startswith("WIN") else "L"
    other = "L" if letter == "W" else "W"
    return [other] + [letter] * streak_length + ["U"]


def make_digest_team(
    name: str, wins: int, streak_type: str = "", streak_length: int = 0
) -> Mock:
    team = Mock()
    team.team_name = name
    team.wins = wins
    team.losses = 14 - wins
    team.points_for = 1000.0
    team.outcomes = streak_outcomes(streak_type, streak_length)
    return team


def make_digest_league(scoring_period: int, teams: list) -> Mock:
    """A league as espn_api reports it on a Tuesday: scoringPeriodId is the
    week about to be played, and current_week is capped at the final
    scoring period (17)."""
    box = Mock()
    box.home_team, box.away_team = teams[0], teams[-1]
    box.home_score, box.away_score = 100.0, 90.0
    box.home_lineup = box.away_lineup = []
    box.home_projected = box.away_projected = 95.0
    league = Mock()
    league.scoringPeriodId = scoring_period
    league.current_week = min(scoring_period, 17)
    league.year = 2031
    league.teams = teams
    league.standings.return_value = teams
    league.box_scores.return_value = [box]
    return league


async def run_digest(mock_bot, mock_channel, league) -> bool:
    with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
        cog = FantasyReminders(mock_bot)
    return await cog.build_matchup_digest(mock_channel, league)


def make_player(points: float, slot: str) -> Mock:
    """A lineup entry. slot "BE" is the bench; anything else is a starter."""
    player = Mock()
    player.points = points
    player.slot_position = slot
    return player


def make_box(
    home,
    away,
    home_score: float,
    away_score: float,
    home_bench: float = 0.0,
    away_bench: float = 0.0,
    home_projected: float = 100.0,
    away_projected: float = 100.0,
    matchup_type: str = "NONE",
) -> Mock:
    box = Mock()
    box.matchup_type = matchup_type
    box.home_team, box.away_team = home, away
    box.home_score, box.away_score = home_score, away_score
    box.home_lineup = [make_player(50.0, "QB"), make_player(home_bench, "BE")]
    box.away_lineup = [make_player(50.0, "QB"), make_player(away_bench, "BE")]
    box.home_projected, box.away_projected = home_projected, away_projected
    return box


def make_golden_league(scoring_period: int) -> Mock:
    """Four teams, two games in the recap week and two in the preview week.
    The awards are spread over the teams, so a mix-up between two awards
    (say top and lowest scorer swapped) changes the message."""
    a = make_digest_team("Alpha", 6, streak_type="WIN", streak_length=4)
    # Bravo's streak of 2 is below the limit of 3, so it must not show.
    b = make_digest_team("Bravo", 5, streak_type="WIN", streak_length=2)
    c = make_digest_team("Charlie", 4)
    d = make_digest_team("Delta", 3, streak_type="LOSS", streak_length=3)
    league = make_digest_league(scoring_period, [a, b, c, d])
    recap = [
        # Alpha wins big; Bravo's projection is missing (-1), which the
        # over/underachiever code treats specially.
        make_box(
            a,
            b,
            140.5,
            90.25,
            home_bench=12.0,
            away_bench=4.0,
            home_projected=120.0,
            away_projected=-1,
        ),
        # Close game with the biggest bench (Delta).
        make_box(
            c,
            d,
            100.0,
            101.5,
            home_bench=7.0,
            away_bench=31.0,
            home_projected=110.0,
            away_projected=95.0,
        ),
    ]
    preview = [make_box(a, c, 0.0, 0.0), make_box(b, d, 0.0, 0.0)]

    def boxes_for(week: int) -> list:
        return recap if week == scoring_period - 1 else preview

    league.box_scores.side_effect = boxes_for
    return league


# Every award's label: the awards section has no header any more, so a test
# that awards are left out has to look for the awards themselves.
AWARD_LABELS = [
    NAILBITER_LABEL,
    TOP_SCORER_LABEL,
    LOWEST_SCORER_LABEL,
    BENCH_AWARD_LABEL,
    OVERACHIEVER_LABEL,
    UNDERACHIEVER_LABEL,
]


class TestDigestExactMessage:
    """The digest's exact text, so a refactor can't change it by accident.
    The expected texts are the layout from 01-12-2026."""

    @pytest.mark.asyncio
    async def test_regular_week_message_is_unchanged(self, mock_bot, mock_channel):
        league = make_golden_league(scoring_period=5)  # recaps week 4

        await run_digest(mock_bot, mock_channel, league)

        mock_channel.send.assert_called_once()
        sent = mock_channel.send.call_args.args[0]
        assert sent == "\n".join(
            [
                "**Weekly recap (Week 4):**",
                SECTION_DIVIDER,
                "**Alpha (140.50)** – Bravo (90.25)",
                "Charlie (100.00) – **Delta (101.50)**",
                SECTION_DIVIDER,
                "Nail-biter: Charlie vs Delta (1.50)",
                "Top scorer: Alpha (140.50)",
                "Lowest scorer: Bravo (90.25)",
                "Best bench: Delta (31.00)",
                "Overachiever: Bravo (+90.25)",
                "Underachiever: Charlie (-10.00)",
                SECTION_DIVIDER,
                "**Win streaks (3+):** Alpha (4)",
                "**Loss streaks (3+):** Delta (3)",
                SECTION_DIVIDER,
                "**Next week's games (Week 5):**",
                "Charlie (4-10) @ Alpha (6-8)",
                "Delta (3-11) @ Bravo (5-9)",
            ]
        )

    @pytest.mark.asyncio
    async def test_final_week_message_is_unchanged(self, mock_bot, mock_channel):
        league = make_golden_league(scoring_period=18)  # recaps the final, week 17
        # Both start with a blank line, like the real sections; the digest drops it.
        ppr = AsyncMock(return_value=["", "**PPR FINAL**", "1. Alpha: 1.000"])
        streamer = AsyncMock(return_value=["", "**STREAMER OF THE YEAR**"])

        with (
            patch.object(FantasyReminders, "_ppr_lines", ppr),
            patch.object(FantasyReminders, "_streamer_lines", streamer),
        ):
            await run_digest(mock_bot, mock_channel, league)

        mock_channel.send.assert_called_once()
        sent = mock_channel.send.call_args.args[0]
        assert sent == "\n".join(
            [
                "**Weekly recap (Week 17):**",
                SECTION_DIVIDER,
                "**Alpha (140.50)** – Bravo (90.25)",
                "Charlie (100.00) – **Delta (101.50)**",
                SECTION_DIVIDER,
                "Nail-biter: Charlie vs Delta (1.50)",
                "Top scorer: Alpha (140.50)",
                "Lowest scorer: Bravo (90.25)",
                "Best bench: Delta (31.00)",
                "Overachiever: Bravo (+90.25)",
                "Underachiever: Charlie (-10.00)",
                SECTION_DIVIDER,
                "**Win streaks (3+):** Alpha (4)",
                "**Loss streaks (3+):** Delta (3)",
                SECTION_DIVIDER,
                "=" * 40,
                "**The League 2031**",
                "=" * 40,
                "🥇 1. Alpha: 6-8 (1000.00 points)",
                "🥈 2. Bravo: 5-9 (1000.00 points)",
                "🥉 3. Charlie: 4-10 (1000.00 points)",
                "4. Delta: 3-11 (1000.00 points)",
                SECTION_DIVIDER,
                "**PPR FINAL**",
                "1. Alpha: 1.000",
                SECTION_DIVIDER,
                "**STREAMER OF THE YEAR**",
                SECTION_DIVIDER,
                "Thanks for the season! 🎉",
            ]
        )


class TestDigestSections:
    """DIGEST_SECTIONS chooses the digest's sections and their order. The cog
    imported the setting by name, so the tests patch the cog's copy."""

    @pytest.mark.asyncio
    async def test_sections_follow_the_setting_order(
        self, mock_bot, mock_channel, monkeypatch
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS", ["preview", "results"]
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert sent.index("Next week's games (Week 5)") < sent.index(
            "Weekly recap (Week 4)"
        )
        assert not any(label in sent for label in AWARD_LABELS)

    @pytest.mark.asyncio
    async def test_a_left_out_section_is_not_posted(
        self, mock_bot, mock_channel, monkeypatch
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS",
            ["results", "winningstreaks", "losingstreaks", "ppr", "preview"],
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert not any(label in sent for label in AWARD_LABELS)
        assert "Weekly recap (Week 4)" in sent
        assert "Win streaks" in sent
        assert "Next week's games (Week 5)" in sent

    @pytest.mark.asyncio
    async def test_an_unknown_section_is_logged_and_skipped(
        self, mock_bot, mock_channel, monkeypatch, caplog
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS", ["results", "resultz"]
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert sent.startswith("**Weekly recap (Week 4):**")
        assert "resultz" in caplog.text

    @pytest.mark.asyncio
    async def test_without_ppr_in_the_list_the_ppr_cog_is_not_asked(
        self, mock_bot, mock_channel, monkeypatch
    ):
        """A ranking that isn't posted isn't saved to the PPR history either."""
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS", ["results", "preview"]
        )
        league = make_golden_league(scoring_period=5)
        ppr = AsyncMock(return_value=["", "**PPR WEEKLY**"])

        with patch.object(FantasyReminders, "_ppr_lines", ppr):
            await run_digest(mock_bot, mock_channel, league)

        ppr.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_final_week_keeps_its_season_end_parts(
        self, mock_bot, mock_channel, monkeypatch
    ):
        """ppr and preview in the list are skipped in the final week: the
        season-end PPR takes their place, and there's no next week."""
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS", ["results", "ppr", "preview"]
        )
        league = make_golden_league(scoring_period=18)
        ppr = AsyncMock(return_value=["", "**PPR FINAL**"])
        streamer = AsyncMock(return_value=["", "**STREAMER OF THE YEAR**"])

        with (
            patch.object(FantasyReminders, "_ppr_lines", ppr),
            patch.object(FantasyReminders, "_streamer_lines", streamer),
        ):
            await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert "**The League 2031**" in sent
        assert "**PPR FINAL**" in sent
        assert "**STREAMER OF THE YEAR**" in sent
        assert sent.endswith(SEASON_END_MESSAGE)
        assert "Next week's games" not in sent
        ppr.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_only_unknown_sections_posts_nothing(
        self, mock_bot, mock_channel, monkeypatch, caplog
    ):
        """Reports "not posted", so !digest doesn't claim it posted a digest."""
        monkeypatch.setattr("cogs.fantasy_reminders.DIGEST_SECTIONS", ["nope"])
        league = make_golden_league(scoring_period=5)

        posted = await run_digest(mock_bot, mock_channel, league)

        assert posted is False
        mock_channel.send.assert_not_called()
        assert "left nothing to post" in caplog.text


class TestDigestAwards:
    """DIGEST_AWARDS chooses the weekly awards and their order. Like
    DIGEST_SECTIONS, the tests patch the cog's copy of the setting."""

    @pytest.mark.asyncio
    async def test_a_left_out_award_is_not_posted(
        self, mock_bot, mock_channel, monkeypatch
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_AWARDS",
            ["nailbiter", "topscorer", "lowestscorer", "overachiever", "underachiever"],
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert BENCH_AWARD_LABEL not in sent
        assert TOP_SCORER_LABEL in sent

    @pytest.mark.asyncio
    async def test_awards_follow_the_setting_order(
        self, mock_bot, mock_channel, monkeypatch
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_AWARDS", ["underachiever", "nailbiter"]
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert sent.index(UNDERACHIEVER_LABEL) < sent.index(NAILBITER_LABEL)
        assert TOP_SCORER_LABEL not in sent

    @pytest.mark.asyncio
    async def test_an_unknown_award_is_logged_and_skipped(
        self, mock_bot, mock_channel, monkeypatch, caplog
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_AWARDS", ["topscorer", "mvp"]
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert TOP_SCORER_LABEL in sent
        assert "mvp" in caplog.text


class TestDigestLayout:
    """The layout: a divider line between sections, one award per line, no
    bullets, and a streak line only when someone has a streak."""

    @pytest.mark.asyncio
    async def test_sections_are_separated_by_a_divider_not_blank_lines(
        self, mock_bot, mock_channel
    ):
        league = make_golden_league(scoring_period=5)
        # The real PPR section starts with a blank line; the digest drops it.
        ppr = AsyncMock(return_value=["", "**PPR WEEKLY**", "1. Alpha: 1.000"])

        with patch.object(FantasyReminders, "_ppr_lines", ppr):
            await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert "**PPR WEEKLY**" in sent
        assert "\n\n" not in sent
        lines = sent.split("\n")
        # The PPR section has a divider before and after it.
        ppr_at = lines.index("**PPR WEEKLY**")
        assert lines[ppr_at - 1] == SECTION_DIVIDER
        assert lines[ppr_at + 2] == SECTION_DIVIDER
        # Inside a section there is no divider: both results share one block.
        assert lines[1] == SECTION_DIVIDER  # under the recap header
        assert lines[2].startswith("**Alpha") and lines[3].startswith("Charlie")

    @pytest.mark.asyncio
    async def test_a_streak_section_without_streaks_is_left_out(
        self, mock_bot, mock_channel
    ):
        teams = [make_digest_team("A", 7), make_digest_team("B", 7)]
        league = make_digest_league(5, teams)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert WIN_STREAKS_HEADER_LABEL not in sent
        assert LOSS_STREAKS_HEADER_LABEL not in sent

    @pytest.mark.asyncio
    async def test_every_award_has_its_own_line(
        self, mock_bot, mock_channel, monkeypatch
    ):
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_AWARDS",
            ["nailbiter", "topscorer", "lowestscorer", "overachiever", "underachiever"],
        )
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        award_lines = [
            line
            for line in sent.split("\n")
            if any(label in line for label in AWARD_LABELS)
        ]
        assert len(award_lines) == 5
        assert all(" · " not in line for line in award_lines)

    @pytest.mark.asyncio
    async def test_matchups_have_no_bullets(self, mock_bot, mock_channel):
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert not any(line.startswith("- ") for line in sent.split("\n"))

    @pytest.mark.asyncio
    async def test_a_tied_matchup_has_no_bullet_either(self, mock_bot, mock_channel):
        a = make_digest_team("Alpha", 7)
        b = make_digest_team("Bravo", 7)
        league = make_digest_league(5, [a, b])
        league.box_scores.side_effect = lambda week: [make_box(a, b, 100.0, 100.0)]

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert "\nAlpha (100.00) – Bravo (100.00)\n" in sent
        assert not any(line.startswith("- ") for line in sent.split("\n"))

    @pytest.mark.asyncio
    async def test_win_and_loss_streaks_share_a_block_unless_split_up(
        self, mock_bot, mock_channel, monkeypatch
    ):
        league = make_golden_league(scoring_period=5)

        await run_digest(mock_bot, mock_channel, league)
        lines = mock_channel.send.call_args.args[0].split("\n")
        win_at = next(i for i, line in enumerate(lines) if "Alpha (4)" in line)
        assert "Delta (3)" in lines[win_at + 1]

        # With another section between them they are two blocks again.
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS",
            ["winningstreaks", "awards", "losingstreaks"],
        )
        mock_channel.send.reset_mock()
        await run_digest(mock_bot, mock_channel, league)
        lines = mock_channel.send.call_args.args[0].split("\n")
        win_at = next(i for i, line in enumerate(lines) if "Alpha (4)" in line)
        assert lines[win_at + 1] == SECTION_DIVIDER
        loss_at = next(i for i, line in enumerate(lines) if "Delta (3)" in line)
        assert lines[loss_at - 1] == SECTION_DIVIDER

    @pytest.mark.asyncio
    async def test_a_blank_line_inside_a_section_starts_a_new_block(
        self, mock_bot, mock_channel
    ):
        league = make_golden_league(scoring_period=5)
        ppr = AsyncMock(
            return_value=["", "**FINAL**", "1. Alpha: 1.000", "", "**CAREER**", "x"]
        )

        with patch.object(FantasyReminders, "_ppr_lines", ppr):
            await run_digest(mock_bot, mock_channel, league)

        lines = mock_channel.send.call_args.args[0].split("\n")
        final_at = lines.index("1. Alpha: 1.000")
        assert lines[final_at + 1] == SECTION_DIVIDER
        assert lines[final_at + 2] == "**CAREER**"

    @pytest.mark.asyncio
    async def test_an_empty_section_leaves_no_double_divider(
        self, mock_bot, mock_channel
    ):
        # Nobody has a streak, so both streak sections are empty.
        teams = [make_digest_team("A", 7), make_digest_team("B", 7)]
        league = make_digest_league(5, teams)

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert SECTION_DIVIDER + "\n" + SECTION_DIVIDER not in sent
        assert not sent.endswith(SECTION_DIVIDER)

    @pytest.mark.asyncio
    async def test_a_week_without_games_has_no_award_lines(
        self, mock_bot, mock_channel
    ):
        league = make_golden_league(scoring_period=5)
        league.box_scores.side_effect = lambda week: []

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert NO_GAMES_RECAP_LABEL in sent
        for label in AWARD_LABELS:
            assert label not in sent


class TestDigestSeasonEnd:
    """The season-end digest goes out after the final, once."""

    @pytest.mark.asyncio
    async def test_tuesday_before_the_final_previews_it_instead_of_ending_season(
        self, mock_bot, mock_channel
    ):
        league = make_digest_league(17, [make_digest_team("A", 10)])

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert "Next week's games (Week 17)" in sent
        assert "**The League 2031**" not in sent

    @pytest.mark.asyncio
    async def test_nothing_posted_once_the_final_has_been_recapped(
        self, mock_bot, mock_channel
    ):
        league = make_digest_league(19, [make_digest_team("A", 10)])

        await run_digest(mock_bot, mock_channel, league)

        mock_channel.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_final_standings_follow_playoff_result_not_wins(
        self, mock_bot, mock_channel
    ):
        champion = make_digest_team("Champion", 8)
        best_record = make_digest_team("Best Record", 12)
        # league.standings() is espn_api's playoff-aware order.
        league = make_digest_league(18, [champion, best_record])

        await run_digest(mock_bot, mock_channel, league)

        sent = mock_channel.send.call_args.args[0]
        assert "🥇 1. Champion" in sent


class TestTuesdayMessagesSeasonGate:
    """The waiver reminder (and digest) only during the season."""

    async def send(self, mock_bot, mock_channel, scoring_period: int) -> list[str]:
        league = make_digest_league(scoring_period, [make_digest_team("A", 10)])
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        with patch("cogs.fantasy_reminders.get_league", return_value=league):
            await cog._send_tuesday_messages(mock_channel)
        return [c.args[0] for c in mock_channel.send.call_args_list]

    @pytest.mark.asyncio
    async def test_in_season_sends_waiver_reminder_and_digest(
        self, mock_bot, mock_channel
    ):
        sent = await self.send(mock_bot, mock_channel, 5)
        assert sent[0] == WAIVER_REMINDER_MESSAGE
        assert "Weekly recap (Week 4)" in sent[1]

    @pytest.mark.asyncio
    async def test_offseason_sends_nothing(self, mock_bot, mock_channel):
        assert await self.send(mock_bot, mock_channel, 19) == []

    @pytest.mark.asyncio
    async def test_tuesday_after_final_sends_final_digest_but_no_waivers(
        self, mock_bot, mock_channel
    ):
        sent = await self.send(mock_bot, mock_channel, 18)
        assert WAIVER_REMINDER_MESSAGE not in sent
        assert "**The League 2031**" in sent[0]

    @pytest.mark.asyncio
    async def test_before_week_one_sends_waivers_but_no_empty_recap(
        self, mock_bot, mock_channel
    ):
        assert await self.send(mock_bot, mock_channel, 1) == [WAIVER_REMINDER_MESSAGE]

    @pytest.mark.asyncio
    async def test_espn_failure_only_notifies_admin(self, mock_bot, mock_channel):
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        cog._notify_admin = AsyncMock()
        with patch(
            "cogs.fantasy_reminders.get_league",
            side_effect=requests.exceptions.ConnectionError("ESPN down"),
        ):
            sent = await cog._send_tuesday_messages(mock_channel)

        mock_channel.send.assert_not_called()
        cog._notify_admin.assert_awaited_once()
        # Nothing went out, so the scheduler must not record the day as done.
        assert sent is False

    @pytest.mark.asyncio
    async def test_returns_true_after_sending(self, mock_bot, mock_channel):
        league = make_digest_league(5, [make_digest_team("A", 10)])
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        with patch("cogs.fantasy_reminders.get_league", return_value=league):
            assert await cog._send_tuesday_messages(mock_channel) is True

    @pytest.mark.asyncio
    async def test_failed_digest_still_counts_as_sent(self, mock_bot, mock_channel):
        # The waiver reminder is already out by then, and sending it again
        # would ping @everyone twice. Retrying the digest is a separate matter.
        league = make_digest_league(5, [make_digest_team("A", 10)])
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        cog._notify_admin = AsyncMock()
        cog.build_matchup_digest = AsyncMock(side_effect=ValueError("boom"))
        with patch("cogs.fantasy_reminders.get_league", return_value=league):
            sent = await cog._send_tuesday_messages(mock_channel)

        assert sent is True
        assert mock_channel.send.await_args_list[0].args[0] == WAIVER_REMINDER_MESSAGE


@pytest.mark.asyncio
async def test_slow_espn_does_not_freeze_the_bot(mock_bot, mock_channel):
    """A slow ESPN call must not block other work while it waits."""
    import asyncio
    import time

    league = make_digest_league(5, [make_digest_team("A", 10)])
    espn_done_at: list[float] = []

    def slow_get_league():
        time.sleep(0.3)
        espn_done_at.append(time.monotonic())
        return league

    ticked_at: list[float] = []

    async def other_work():
        await asyncio.sleep(0.05)
        ticked_at.append(time.monotonic())

    with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
        cog = FantasyReminders(mock_bot)
    with patch("cogs.fantasy_reminders.get_league", side_effect=slow_get_league):
        await asyncio.gather(cog._send_tuesday_messages(mock_channel), other_work())

    assert ticked_at[0] < espn_done_at[0]


class _StopLoop(BaseException):
    """Escapes the scheduler's broad `except Exception` to end the test."""


async def run_one_tuesday_iteration(
    mock_bot,
    mock_channel,
    hour,
    minute,
    last_sent_date=None,
    sheet_date=None,
    load_error=None,
    save_error=None,
    send_result=True,
):
    """Runs reminder_scheduler at a given Tuesday time (Oslo) until its first
    long sleep, and returns the cog. Its _send_tuesday_messages,
    _load_last_sent, _save_last_sent and _notify_admin are mocks to assert on.

    last_sent_date is what memory holds after a start (None for a fresh
    restart); sheet_date is what the spreadsheet's tab says; load_error and
    save_error make the tab raise. send_result is what _send_tuesday_messages
    returns (False: nothing could be sent)."""
    import asyncio as real_asyncio

    now = pytz.timezone("Europe/Oslo").localize(datetime(2026, 9, 29, hour, minute))
    assert now.weekday() == 1  # Tuesday

    async def fake_sleep(seconds):
        raise _StopLoop

    with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
        cog = FantasyReminders(mock_bot)
    cog._send_tuesday_messages = AsyncMock(return_value=send_result)
    cog._load_last_sent = AsyncMock(return_value=sheet_date, side_effect=load_error)
    cog._save_last_sent = AsyncMock(side_effect=save_error)
    cog._notify_admin = AsyncMock()
    cog.last_sent_date = last_sent_date
    with (
        patch("cogs.fantasy_reminders.get_text_channel", return_value=mock_channel),
        patch("cogs.fantasy_reminders.datetime") as mock_datetime,
        patch.object(real_asyncio, "sleep", fake_sleep),
    ):
        mock_datetime.now.return_value = now
        with pytest.raises(_StopLoop):
            await cog.reminder_scheduler()
    return cog


class TestTuesdayRestart:
    """A restart late on a Tuesday must not re-send."""

    @pytest.mark.asyncio
    async def test_sends_shortly_after_18(self, mock_bot, mock_channel):
        cog = await run_one_tuesday_iteration(mock_bot, mock_channel, 18, 30)
        cog._send_tuesday_messages.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_duplicate_when_already_sent_this_week(
        self, mock_bot, mock_channel
    ):
        cog = await run_one_tuesday_iteration(
            mock_bot, mock_channel, 18, 30, last_sent_date="2026-09-29"
        )
        cog._send_tuesday_messages.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_restart_late_evening_does_not_resend(self, mock_bot, mock_channel):
        cog = await run_one_tuesday_iteration(mock_bot, mock_channel, 22, 0)
        cog._send_tuesday_messages.assert_not_awaited()
        # Assuming it went out is a guess: it must not be written down.
        cog._save_last_sent.assert_not_awaited()
        # The spreadsheet is asked first; the guess only fills the gap.
        cog._load_last_sent.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_late_restart_with_unreadable_spreadsheet_is_not_assumed_sent(
        self, mock_bot, mock_channel
    ):
        # A read that failed at 18:58 is retried at 19:03. The retry must read
        # again (and fail again here), not skip the read because it is late.
        cog = await run_one_tuesday_iteration(
            mock_bot,
            mock_channel,
            19,
            3,
            load_error=requests.exceptions.ConnectionError("down"),
        )
        cog._load_last_sent.assert_awaited_once()
        cog._notify_admin.assert_awaited_once()
        cog._send_tuesday_messages.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_restart_inside_the_late_limit_hour_does_not_resend(
        self, mock_bot, mock_channel
    ):
        # The bug of 20-10-2026: sent at 18:00, restarted at 18:50. Memory is
        # empty after the restart, so only the spreadsheet knows.
        cog = await run_one_tuesday_iteration(
            mock_bot, mock_channel, 18, 50, sheet_date="2026-09-29"
        )
        cog._send_tuesday_messages.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_sends_when_the_spreadsheet_has_last_week(
        self, mock_bot, mock_channel
    ):
        cog = await run_one_tuesday_iteration(
            mock_bot, mock_channel, 18, 30, sheet_date="2026-09-22"
        )
        cog._send_tuesday_messages.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_saves_the_date_after_sending(self, mock_bot, mock_channel):
        cog = await run_one_tuesday_iteration(mock_bot, mock_channel, 18, 30)
        cog._save_last_sent.assert_awaited_once_with("2026-09-29")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "save_error",
        [
            requests.exceptions.ConnectionError("down"),
            # What get_sheet() raises when the spreadsheet can't be opened.
            SheetNotFoundError("quarterbot"),
        ],
        ids=["google-down", "spreadsheet-not-found"],
    )
    async def test_failed_save_does_not_resend(
        self, mock_bot, mock_channel, save_error
    ):
        cog = await run_one_tuesday_iteration(
            mock_bot, mock_channel, 18, 30, save_error=save_error
        )
        # Sent once, the loop went on to its long sleep (no retry), and the
        # admin was told that the date was not saved (not the generic
        # "retrying in 5 min" from the scheduler's catch-all).
        cog._send_tuesday_messages.assert_awaited_once()
        cog._notify_admin.assert_awaited_once()
        assert "could not save" in cog._notify_admin.await_args.args[0]

    @pytest.mark.asyncio
    async def test_nothing_saved_when_nothing_could_be_sent(
        self, mock_bot, mock_channel
    ):
        # ESPN failed, so neither message went out. Saving today as done would
        # stop a restart that evening from trying again.
        cog = await run_one_tuesday_iteration(
            mock_bot, mock_channel, 18, 30, send_result=False
        )
        cog._send_tuesday_messages.assert_awaited_once()
        cog._save_last_sent.assert_not_awaited()
        assert cog.last_sent_date is None

    @pytest.mark.asyncio
    async def test_unreadable_spreadsheet_sends_nothing(self, mock_bot, mock_channel):
        # Not knowing whether it went out is a reason to wait, not to send.
        cog = await run_one_tuesday_iteration(
            mock_bot,
            mock_channel,
            18,
            30,
            load_error=requests.exceptions.ConnectionError("down"),
        )
        cog._send_tuesday_messages.assert_not_awaited()
        cog._notify_admin.assert_awaited_once()


class FakeLastSentTab:
    """A one-cell tab: update() stores, get() returns what was stored."""

    def __init__(self):
        self.value = None

    def update(self, values, range_name):
        assert range_name == "A2"
        self.value = values[0][0]

    def get(self, range_name):
        assert range_name == "A2"
        return [] if self.value is None else [[self.value]]


class TestLastSentTab:
    @staticmethod
    def make_cog(mock_bot):
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        cog._state_tab = AsyncMock(return_value=FakeLastSentTab())
        return cog

    @pytest.mark.asyncio
    async def test_save_then_load_returns_the_same_text(self, mock_bot):
        cog = self.make_cog(mock_bot)
        await cog._save_last_sent("2026-09-29")
        assert await cog._load_last_sent() == "2026-09-29"

    @pytest.mark.asyncio
    async def test_load_from_an_empty_tab_is_none(self, mock_bot):
        cog = self.make_cog(mock_bot)
        assert await cog._load_last_sent() is None


@pytest.mark.asyncio
async def test_big_league_digest_is_split_under_discords_limit(mock_bot, mock_channel):
    """Discord rejects messages over 2,000 characters."""
    teams = [
        make_digest_team(f"A Rather Long Fantasy Team Name {i:02d}", 7)
        for i in range(14)
    ]
    league = make_digest_league(18, teams)  # final digest, with full standings
    boxes = []
    for home, away in zip(teams[::2], teams[1::2]):
        box = Mock()
        box.home_team, box.away_team = home, away
        box.home_score, box.away_score = 100.0, 90.0
        box.home_lineup = box.away_lineup = []
        box.home_projected = box.away_projected = 95.0
        boxes.append(box)
    league.box_scores.return_value = boxes

    await run_digest(mock_bot, mock_channel, league)

    sent = [c.args[0] for c in mock_channel.send.call_args_list]
    assert len("\n".join(sent)) > 2000  # the case this test is about
    assert len(sent) > 1
    assert all(len(m) <= 2000 for m in sent)


@pytest.mark.asyncio
async def test_playoff_bye_is_skipped_not_a_crash(mock_bot, mock_channel):
    """In playoff weeks a team with a bye has a box score with no opponent
    (None). The recap and preview leave it out instead of failing."""
    aces, bombers, comets = (
        make_digest_team("Aces", 9),
        make_digest_team("Bombers", 8),
        make_digest_team("Comets", 7),
    )
    league = make_digest_league(16, [aces, bombers, comets])
    game = league.box_scores.return_value[0]  # Aces v Comets
    bye = Mock()
    bye.home_team, bye.away_team = bombers, None
    bye.home_score, bye.away_score = 0.0, 0.0
    bye.home_lineup, bye.away_lineup = [], []
    bye.home_projected, bye.away_projected = 0.0, -1
    league.box_scores.return_value = [game, bye]

    await run_digest(mock_bot, mock_channel, league)

    sent = "\n".join(c.args[0] for c in mock_channel.send.call_args_list)
    assert "Aces" in sent and "Comets" in sent
    assert "Bombers (" not in sent  # no recap or preview line for the bye


@pytest.mark.asyncio
async def test_inactive_check_failures_notify_admin_once_then_on_recovery(
    mock_bot, mock_channel
):
    """A lasting failure must not post to the admin channel on every retry."""
    import asyncio as real_asyncio

    league = make_digest_league(5, [make_digest_team("A", 10)])
    league.teams = []  # nothing to alert about once it works
    # Fails 3 times, then works.
    outcomes = [RuntimeError("ESPN 401")] * 3 + [league]
    sleeps = 0

    async def fake_sleep(seconds):
        nonlocal sleeps
        sleeps += 1
        if sleeps == 4:
            raise _StopLoop

    with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
        cog = FantasyReminders(mock_bot)
    cog._notify_admin = AsyncMock()
    with (
        patch("cogs.fantasy_reminders.load_discord_ids", return_value={}),
        patch("cogs.fantasy_reminders.get_text_channel", return_value=mock_channel),
        patch("cogs.fantasy_reminders.get_league", side_effect=outcomes),
        patch.object(real_asyncio, "sleep", fake_sleep),
    ):
        with pytest.raises(_StopLoop):
            await cog.inactive_alert_scheduler()

    messages = [c.args[0] for c in cog._notify_admin.await_args_list]
    assert len(messages) == 2
    assert "Error checking" in messages[0]
    assert "working again" in messages[1]


def make_injured_team(team_id: int, name: str) -> Mock:
    """A team with one starter who is Out, with no kickoff time known."""
    player = Mock(lineupSlot="QB", injuryStatus="OUT", playerId=1)
    player.name = "Injured Starter"
    return Mock(team_id=team_id, team_name=name, roster=[player])


async def run_inactive_check_once(mock_bot, mock_channel, load_error):
    """Runs one round of inactive_alert_scheduler with loading
    discord_ids.json failing, and returns the cog."""
    import asyncio as real_asyncio

    league = Mock(teams=[make_injured_team(1, "Aces")])

    async def fake_sleep(seconds):
        raise _StopLoop

    with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
        cog = FantasyReminders(mock_bot)
    cog._notify_admin = AsyncMock()
    cog._player_kickoff = Mock(return_value=None)
    with (
        patch("cogs.fantasy_reminders.load_discord_ids", side_effect=load_error),
        patch("cogs.fantasy_reminders.get_text_channel", return_value=mock_channel),
        patch("cogs.fantasy_reminders.get_league", return_value=league),
        patch.object(real_asyncio, "sleep", fake_sleep),
    ):
        with pytest.raises(_StopLoop):
            await cog.inactive_alert_scheduler()
    return cog


@pytest.mark.asyncio
async def test_missing_discord_ids_file_falls_back_to_everyone(mock_bot, mock_channel):
    """Without discord_ids.json, injury warnings still go out, as the
    general @everyone message."""
    cog = await run_inactive_check_once(
        mock_bot, mock_channel, FileNotFoundError("discord_ids.json")
    )

    sent = [c.args[0] for c in mock_channel.send.await_args_list]
    assert any("@everyone" in m and "Injured Starter" in m for m in sent)
    cog._notify_admin.assert_not_awaited()  # the file is optional


@pytest.mark.asyncio
async def test_broken_discord_ids_file_falls_back_and_tells_admin(
    mock_bot, mock_channel
):
    """A broken discord_ids.json falls back the same way, and the admin
    channel hears about it so the file gets fixed."""
    cog = await run_inactive_check_once(
        mock_bot, mock_channel, ValueError("Could not read JSON")
    )

    sent = [c.args[0] for c in mock_channel.send.await_args_list]
    assert any("@everyone" in m and "Injured Starter" in m for m in sent)
    cog._notify_admin.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_alert_is_retried_next_round(mock_bot, mock_channel):
    """If Discord fails to send an inactive-player alert, the player must not
    count as notified: the next round tries again."""
    import asyncio as real_asyncio

    league = Mock(teams=[make_injured_team(1, "Aces")])
    mock_channel.send.side_effect = [RuntimeError("Discord down"), None]
    sleeps = 0

    async def fake_sleep(seconds):
        nonlocal sleeps
        sleeps += 1
        if sleeps == 2:
            raise _StopLoop

    with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
        cog = FantasyReminders(mock_bot)
    cog._notify_admin = AsyncMock()
    cog._player_kickoff = Mock(return_value=None)
    with (
        patch("cogs.fantasy_reminders.load_discord_ids", return_value={}),
        patch("cogs.fantasy_reminders.get_text_channel", return_value=mock_channel),
        patch("cogs.fantasy_reminders.get_league", return_value=league),
        patch.object(real_asyncio, "sleep", fake_sleep),
    ):
        with pytest.raises(_StopLoop):
            await cog.inactive_alert_scheduler()

    sent = [c.args[0] for c in mock_channel.send.await_args_list]
    assert len(sent) == 2  # the failed attempt, then the retry
    assert "Injured Starter" in sent[1]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


class TestPprInTheRecap:
    """The recap asks the PPR cog for its section. FANTASY_FINAL_WEEK is 17 and
    the regular season 15 weeks here."""

    @staticmethod
    def setup_recap(mock_bot, upcoming_week, ppr_cog_loaded=True):
        """A recap cog whose bot has a PPR cog with faked sections. Returns
        the recap cog, the PPR cog and the league."""
        ppr = PPR(Mock())
        ppr.recap_section = AsyncMock(
            return_value=["", "**PPR WEEKLY**", "1. Aces: 1.000 (+0.000) ="]
        )
        ppr.season_end_section = AsyncMock(
            return_value=["", "**PPR SEASON END**", "1. Aces: 1.000"]
        )
        mock_bot.get_cog = Mock(return_value=ppr if ppr_cog_loaded else None)
        teams = [make_digest_team("Aces", 10), make_digest_team("Bombers", 4)]
        league = make_digest_league(upcoming_week, teams)
        league.settings.reg_season_count = 15
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        cog._notify_admin = AsyncMock()
        return cog, ppr, league

    @staticmethod
    def sent_text(mock_channel) -> str:
        return "\n".join(call.args[0] for call in mock_channel.send.call_args_list)

    @pytest.mark.asyncio
    async def test_a_regular_season_week_gets_the_ppr_section_before_the_preview(
        self, mock_bot, mock_channel
    ):
        cog, ppr, league = self.setup_recap(mock_bot, upcoming_week=6)

        await cog.build_matchup_digest(mock_channel, league)

        text = self.sent_text(mock_channel)
        assert text.index("Weekly recap") < text.index("**PPR WEEKLY**")
        assert text.index("**PPR WEEKLY**") < text.index("Week 6")  # the preview
        ppr.recap_section.assert_awaited_once_with(league, 5)

    @pytest.mark.asyncio
    async def test_the_last_regular_season_week_still_gets_it(
        self, mock_bot, mock_channel
    ):
        cog, ppr, league = self.setup_recap(mock_bot, upcoming_week=16)

        await cog.build_matchup_digest(mock_channel, league)

        ppr.recap_section.assert_awaited_once_with(league, 15)

    @pytest.mark.asyncio
    async def test_a_playoff_week_gets_no_ppr_section(self, mock_bot, mock_channel):
        cog, ppr, league = self.setup_recap(mock_bot, upcoming_week=17)

        await cog.build_matchup_digest(mock_channel, league)

        ppr.recap_section.assert_not_awaited()
        ppr.season_end_section.assert_not_awaited()
        assert "PPR" not in self.sent_text(mock_channel)

    @pytest.mark.asyncio
    async def test_the_season_end_recap_gets_final_and_career_ppr(
        self, mock_bot, mock_channel
    ):
        cog, ppr, league = self.setup_recap(mock_bot, upcoming_week=18)

        await cog.build_matchup_digest(mock_channel, league)

        text = self.sent_text(mock_channel)
        assert text.index("**The League 2031**") < text.index("**PPR SEASON END**")
        assert text.index("**PPR SEASON END**") < text.index(SEASON_END_MESSAGE)
        ppr.season_end_section.assert_awaited_once_with(league)
        ppr.recap_section.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_long_season_end_recap_splits_between_final_and_career_ppr(
        self, mock_bot, mock_channel
    ):
        cog, ppr, league = self.setup_recap(mock_bot, upcoming_week=18)
        final = [f"{i}. Final line {i:02d} " + "." * 80 for i in range(1, 6)]
        career = [f"{i}. Career line {i:02d} " + "." * 80 for i in range(1, 16)]
        ppr.season_end_section = AsyncMock(
            return_value=["", "**FINAL PPR**", *final, "", "**CAREER PPR**", *career]
        )

        await cog.build_matchup_digest(mock_channel, league)

        sent = [call.args[0] for call in mock_channel.send.call_args_list]
        assert len(sent) > 1
        assert all(len(m) <= 2000 for m in sent)
        first_career = next(m for m in sent if "**CAREER PPR**" in m)
        assert first_career.startswith("**CAREER PPR**")  # a message of its own
        career_at = sent.index(first_career)
        assert career_at > 0
        before = sent[career_at - 1]
        assert before.endswith(final[-1])  # the one before ends with the final PPR

    @pytest.mark.asyncio
    async def test_a_ppr_failure_leaves_the_section_out_and_tells_the_admin(
        self, mock_bot, mock_channel
    ):
        cog, ppr, league = self.setup_recap(mock_bot, upcoming_week=6)
        ppr.recap_section = AsyncMock(side_effect=PPRFetchError("-", "2031", "down"))

        await cog.build_matchup_digest(mock_channel, league)

        text = self.sent_text(mock_channel)
        assert "Week 6" in text  # the recap still went out
        assert "PPR" not in text
        cog._notify_admin.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_without_the_ppr_cog_the_recap_is_unchanged(
        self, mock_bot, mock_channel
    ):
        cog, ppr, league = self.setup_recap(
            mock_bot, upcoming_week=6, ppr_cog_loaded=False
        )

        await cog.build_matchup_digest(mock_channel, league)

        assert "PPR" not in self.sent_text(mock_channel)
        ppr.recap_section.assert_not_awaited()


class TestStreamerInTheRecap:
    """The season-end recap asks the Streamer cog for the award section."""

    @staticmethod
    def setup_recap(mock_bot, upcoming_week, section=None, cog_loaded=True):
        streamer = Streamer(Mock())
        streamer.season_end_section = AsyncMock(
            return_value=["", "**STREAMER AWARD**"], side_effect=section
        )
        mock_bot.get_cog = Mock(
            side_effect=lambda name: (
                streamer if name == "Streamer" and cog_loaded else None
            )
        )
        teams = [make_digest_team("Aces", 10), make_digest_team("Bombers", 4)]
        league = make_digest_league(upcoming_week, teams)
        league.settings.reg_season_count = 15
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        cog._notify_admin = AsyncMock()
        return cog, streamer, league

    @staticmethod
    def sent_text(mock_channel) -> str:
        return "\n".join(call.args[0] for call in mock_channel.send.call_args_list)

    @pytest.mark.asyncio
    async def test_the_season_end_recap_gets_the_award_before_the_closing_message(
        self, mock_bot, mock_channel
    ):
        cog, streamer, league = self.setup_recap(mock_bot, upcoming_week=18)

        await cog.build_matchup_digest(mock_channel, league)

        text = self.sent_text(mock_channel)
        assert text.index("**The League 2031**") < text.index("**STREAMER AWARD**")
        assert text.index("**STREAMER AWARD**") < text.index(SEASON_END_MESSAGE)
        streamer.season_end_section.assert_awaited_once_with(league)

    @pytest.mark.asyncio
    async def test_a_normal_weekly_recap_never_asks_for_it(
        self, mock_bot, mock_channel
    ):
        cog, streamer, league = self.setup_recap(mock_bot, upcoming_week=6)

        await cog.build_matchup_digest(mock_channel, league)

        streamer.season_end_section.assert_not_awaited()
        assert "STREAMER" not in self.sent_text(mock_channel)

    @pytest.mark.asyncio
    async def test_an_espn_failure_leaves_it_out_and_tells_the_admin(
        self, mock_bot, mock_channel
    ):
        cog, _, league = self.setup_recap(
            mock_bot,
            upcoming_week=18,
            section=requests.exceptions.ConnectionError("down"),
        )

        await cog.build_matchup_digest(mock_channel, league)

        text = self.sent_text(mock_channel)
        assert SEASON_END_MESSAGE in text  # the rest of the recap still went out
        assert "STREAMER" not in text
        cog._notify_admin.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_a_response_that_is_not_as_expected_leaves_it_out(
        self, mock_bot, mock_channel
    ):
        cog, _, league = self.setup_recap(
            mock_bot, upcoming_week=18, section=StreamerFetchError("no slot counts")
        )

        await cog.build_matchup_digest(mock_channel, league)

        text = self.sent_text(mock_channel)
        assert SEASON_END_MESSAGE in text  # the rest of the recap still went out
        assert "STREAMER" not in text
        cog._notify_admin.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_without_the_streamer_cog_the_recap_is_unchanged(
        self, mock_bot, mock_channel
    ):
        cog, streamer, league = self.setup_recap(
            mock_bot, upcoming_week=18, cog_loaded=False
        )

        await cog.build_matchup_digest(mock_channel, league)

        assert SEASON_END_MESSAGE in self.sent_text(mock_channel)
        streamer.season_end_section.assert_not_awaited()


class TestDigestCommand:
    """!digest posts the digest by hand, in the reminder channel."""

    async def run(
        self,
        mock_bot,
        mock_channel,
        league=None,
        league_error=None,
        run_in=ADMIN_CHANNEL_ID,
    ):
        """Runs !digest as if typed in the channel with ID `run_in`."""
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            cog = FantasyReminders(mock_bot)
        ctx = Mock()
        ctx.send = AsyncMock()
        ctx.channel.id = run_in
        with (
            patch("cogs.fantasy_reminders.get_text_channel", return_value=mock_channel),
            patch(
                "cogs.fantasy_reminders.get_league",
                return_value=league,
                side_effect=league_error,
            ),
        ):
            await cog.digest.callback(cog, ctx)
        return ctx

    @pytest.mark.asyncio
    async def test_posts_digest_in_reminder_channel(self, mock_bot, mock_channel):
        league = make_digest_league(9, [make_digest_team("A", 10)])
        ctx = await self.run(mock_bot, mock_channel, league=league)

        assert mock_channel.send.called
        ctx.send.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_confirms_when_run_in_another_channel(self, mock_bot, mock_channel):
        league = make_digest_league(9, [make_digest_team("A", 10)])
        ctx = await self.run(mock_bot, mock_channel, league=league)

        assert "Posted the digest" in ctx.send.call_args.args[0]

    @pytest.mark.asyncio
    async def test_no_confirmation_when_run_in_the_reminder_channel(
        self, mock_bot, mock_channel
    ):
        """The league sees the digest there; a confirmation under it is noise."""
        league = make_digest_league(9, [make_digest_team("A", 10)])
        ctx = await self.run(
            mock_bot, mock_channel, league=league, run_in=REMINDER_CHANNEL_ID
        )

        assert mock_channel.send.called
        ctx.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_nothing_to_post_is_still_said_in_the_reminder_channel(
        self, mock_bot, mock_channel
    ):
        league = make_digest_league(1, [make_digest_team("A", 10)])
        ctx = await self.run(
            mock_bot, mock_channel, league=league, run_in=REMINDER_CHANNEL_ID
        )

        assert "Nothing to post" in ctx.send.call_args.args[0]

    @pytest.mark.asyncio
    async def test_espn_failure_tells_the_admin_and_posts_nothing(
        self, mock_bot, mock_channel
    ):
        ctx = await self.run(
            mock_bot, mock_channel, league_error=requests.exceptions.ConnectionError()
        )

        mock_channel.send.assert_not_called()
        assert "ESPN failed, nothing was posted" in ctx.send.call_args.args[0]

    @pytest.mark.asyncio
    async def test_espn_failing_while_building_the_digest_tells_the_admin(
        self, mock_bot, mock_channel
    ):
        league = make_digest_league(9, [make_digest_team("A", 10)])
        league.box_scores.side_effect = requests.exceptions.ConnectionError()
        ctx = await self.run(mock_bot, mock_channel, league=league)

        mock_channel.send.assert_not_called()
        assert "ESPN failed, nothing was posted" in ctx.send.call_args.args[0]

    @pytest.mark.asyncio
    async def test_says_nothing_was_posted_before_a_week_has_been_played(
        self, mock_bot, mock_channel
    ):
        league = make_digest_league(1, [make_digest_team("A", 10)])
        ctx = await self.run(mock_bot, mock_channel, league=league)

        mock_channel.send.assert_not_called()
        assert "Nothing to post" in ctx.send.call_args.args[0]

    @pytest.mark.asyncio
    async def test_an_empty_section_choice_is_named_as_a_reason(
        self, mock_bot, mock_channel, monkeypatch
    ):
        """Mid-season with only an empty section chosen, the reply mustn't
        claim the season is over or hasn't started."""
        monkeypatch.setattr(
            "cogs.fantasy_reminders.DIGEST_SECTIONS", ["winningstreaks"]
        )
        league = make_digest_league(6, [make_digest_team("A", 3)])
        ctx = await self.run(mock_bot, mock_channel, league=league)

        mock_channel.send.assert_not_called()
        assert "DIGEST_SECTIONS" in ctx.send.call_args.args[0]


class TestBracketLabels:
    """In the playoff weeks each game line starts with its bracket's label."""

    @staticmethod
    def make_cog(mock_bot) -> FantasyReminders:
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            return FantasyReminders(mock_bot)

    def results(self, mock_bot, matchup_type: str, week: int) -> str:
        a, b = make_digest_team("Alpha", 6), make_digest_team("Bravo", 5)
        box = make_box(a, b, 120.0, 100.0, matchup_type=matchup_type)
        lines = self.make_cog(mock_bot)._results_lines([box], week)
        return lines[-1]

    def test_lower_bracket_is_labelled_before_the_bold_winner(self, mock_bot):
        line = self.results(mock_bot, "LOSERS_CONSOLATION_LADDER", 16)
        assert line == f"{BRACKET_LOWER_LABEL}: **Alpha (120.00)** – Bravo (100.00)"

    def test_upper_bracket_game_in_the_final_week_is_the_final(self, mock_bot):
        line = self.results(mock_bot, "WINNERS_BRACKET", FANTASY_FINAL_WEEK)
        assert line.startswith(f"{BRACKET_FINAL_LABEL}: ")

    def test_upper_bracket_game_before_the_final_week_is_not_the_final(self, mock_bot):
        line = self.results(mock_bot, "WINNERS_BRACKET", FANTASY_FINAL_WEEK - 1)
        assert line.startswith(f"{BRACKET_UPPER_LABEL}: ")

    def test_third_place_game_is_not_mistaken_for_the_final(self, mock_bot):
        line = self.results(mock_bot, "WINNERS_CONSOLATION_LADDER", FANTASY_FINAL_WEEK)
        assert line.startswith(f"{BRACKET_UPPER_CONSOLATION_LABEL}: ")

    def test_regular_season_game_has_no_label(self, mock_bot):
        line = self.results(mock_bot, "NONE", 5)
        assert line == "**Alpha (120.00)** – Bravo (100.00)"

    def test_unknown_matchup_type_has_no_label_and_does_not_crash(self, mock_bot):
        line = self.results(mock_bot, "SOMETHING_NEW", FANTASY_FINAL_WEEK)
        assert line == "**Alpha (120.00)** – Bravo (100.00)"

    @pytest.mark.asyncio
    async def test_preview_lines_are_labelled_too(self, mock_bot):
        a, b = make_digest_team("Alpha", 6), make_digest_team("Bravo", 5)
        league = Mock()
        league.box_scores.return_value = [
            make_box(a, b, 0.0, 0.0, matchup_type="LOSERS_CONSOLATION_LADDER")
        ]

        lines = await self.make_cog(mock_bot)._preview_lines(league, 16)

        assert lines[-1].startswith(f"{BRACKET_LOWER_LABEL}: Bravo (5-9) @ Alpha")

    def test_a_lower_bracket_game_can_still_win_the_nailbiter(self, mock_bot):
        a, b = make_digest_team("Alpha", 6), make_digest_team("Bravo", 5)
        box = make_box(a, b, 100.04, 100.0, matchup_type="LOSERS_CONSOLATION_LADDER")

        lines = self.make_cog(mock_bot)._award_lines([box])

        assert any(NAILBITER_LABEL in line for line in lines)


class TestStreaks:
    """Streaks are counted from every game played, playoffs included. ESPN's own
    streak fields stop at the end of the regular season."""

    @staticmethod
    def make_cog(mock_bot):
        with patch.object(FantasyReminders, "reminder_scheduler", return_value=None):
            return FantasyReminders(mock_bot)

    def streak(self, mock_bot, outcomes: str) -> tuple:
        team = make_digest_team("Alpha", 8)
        team.outcomes = list(outcomes)
        return self.make_cog(mock_bot)._current_streak(team)

    def test_a_playoff_win_continues_a_regular_season_streak(self, mock_bot):
        # Fifteen regular season weeks ending in 6 wins, then a playoff win.
        assert self.streak(mock_bot, "LWWWWWWWLWWWWWWWU") == ("W", 7)

    def test_a_playoff_loss_ends_a_win_streak(self, mock_bot):
        assert self.streak(mock_bot, "LLWWWLWWWLWLWWWLU") == ("L", 1)

    def test_a_tie_ends_a_streak(self, mock_bot):
        assert self.streak(mock_bot, "WWWT") == (None, 0)
        # ...and the games before it don't count towards what follows.
        assert self.streak(mock_bot, "WWWTWW") == ("W", 2)

    def test_weeks_not_played_are_skipped(self, mock_bot):
        assert self.streak(mock_bot, "LWWWUU") == ("W", 3)

    def test_a_team_without_games_has_no_streak(self, mock_bot):
        assert self.streak(mock_bot, "") == (None, 0)
        assert self.streak(mock_bot, "UUU") == (None, 0)

    def test_the_streak_lines_use_the_outcomes_not_espns_stale_numbers(self, mock_bot):
        # ESPN still says WIN 6 and WIN 3, as it does from week 16 on.
        won_again = make_digest_team("Stavanger", 10, "WIN", 6)
        won_again.outcomes = list("LWWWWWWWLWWWWWWWU")
        lost = make_digest_team("Storhaug", 9, "WIN", 3)
        lost.outcomes = list("LLWWWLWWWLWLWWWLU")
        league = Mock()
        league.teams = [won_again, lost]

        lines = self.make_cog(mock_bot)._streak_lines(
            league, "W", "Streaks:", "{name} ({run})"
        )

        assert lines == ["Streaks: Stavanger (7)"]

    def test_a_streak_of_two_is_not_shown_and_three_is(self, mock_bot):
        two = make_digest_team("Two", 8, "WIN", 2)
        three = make_digest_team("Three", 8, "WIN", 3)
        league = Mock()
        league.teams = [two, three]

        lines = self.make_cog(mock_bot)._streak_lines(
            league, "W", "Streaks:", "{name} ({run})"
        )

        assert lines == ["Streaks: Three (3)"]
