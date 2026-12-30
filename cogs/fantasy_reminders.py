"""Fantasy league reminders: Tuesday waivers and digest, inactive-player alerts."""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
import logging
import pytz
import requests
import gspread.exceptions
from gspread.worksheet import Worksheet
from discord.ext import commands
import discord
from cogs.ppr import PPR, PLAYED
from cogs.sheets import get_or_create_tab
from cogs.streamer import Streamer
from core.errors import PPRFetchError, PPRSnapshotError, StreamerFetchError, SheetsError
from espn_api.football import League
from espn_api.requests.espn_requests import (
    ESPNAccessDenied,
    ESPNInvalidLeague,
    ESPNUnknownError,
)
from discord.ext.commands import Bot
from data.channel_ids import REMINDER_CHANNEL_ID, ADMIN_CHANNEL_ID
from data.config import (
    LEAGUE_TIMEZONE,
    FANTASY_FINAL_WEEK,
    LEAGUE_NAME,
    DIGEST_SECTIONS,
    DIGEST_AWARDS,
    PICKEM_SHEET_NAME,
)
from data.discord_ids import load_discord_ids
from core.decorators import admin_only
from core.utils.espn_helpers import ESPN_ERRORS, get_league
from core.utils.discord_helpers import get_text_channel, pack_blocks
from core.utils.quiet_hours import clamp_to_quiet_hours
from data.messages import (
    WAIVER_REMINDER_MESSAGE,
    DIGEST_FAILURE_MESSAGE,
    RECAP_HEADER_TEMPLATE,
    NO_GAMES_RECAP_LABEL,
    BRACKET_FINAL_LABEL,
    BRACKET_UPPER_LABEL,
    BRACKET_UPPER_CONSOLATION_LABEL,
    BRACKET_LOWER_LABEL,
    NAILBITER_LABEL,
    NAILBITER_SUMMARY_TEMPLATE,
    TOP_SCORER_LABEL,
    LOWEST_SCORER_LABEL,
    BENCH_AWARD_LABEL,
    OVERACHIEVER_LABEL,
    UNDERACHIEVER_LABEL,
    SCORE_SUMMARY_TEMPLATE,
    BENCH_SUMMARY_TEMPLATE,
    OVERACHIEVER_SUMMARY_TEMPLATE,
    UNDERACHIEVER_SUMMARY_TEMPLATE,
    STANDINGS_LINE_TEMPLATE,
    WIN_STREAKS_HEADER_LABEL,
    LOSS_STREAKS_HEADER_LABEL,
    WIN_STREAK_LINE_TEMPLATE,
    LOSS_STREAK_LINE_TEMPLATE,
    FINAL_STANDINGS_BANNER_TEMPLATE,
    SEASON_END_MESSAGE,
    PREVIEW_HEADER_TEMPLATE,
    INACTIVE_ALERT_HEADER_TEMPLATE,
    INACTIVE_PLAYER_LINE_TEMPLATE,
    INACTIVE_PLAYER_LINE_WITH_TEAM_TEMPLATE,
    SOON_LABEL,
    INACTIVE_FALLBACK_HEADER,
)

logger = logging.getLogger(__name__)

STATE_TAB = "Tuesday messages"

# What a Google Sheets call can raise when Google is the problem. SheetsError
# is what get_sheet() turns Google failures into, e.g. a missing spreadsheet
# or a failed login.
SHEETS_ERRORS = (
    gspread.exceptions.GSpreadException,
    requests.exceptions.RequestException,
    SheetsError,
)

# A line between the digest's sections. Discord draws strikethrough over
# spaces, which makes a horizontal rule.
SECTION_DIVIDER = "~~" + " " * 73 + "~~"

# espn_api blocks while it waits for ESPN, so its network calls
# (get_league(), league.box_scores()) go through asyncio.to_thread().


# One inactive-player alert: (team ID, player ID or name, kickoff time).
AlertKey = tuple[int, str | int | None, str | None]

# After a restart later than this on a Tuesday, assume the Tuesday messages
# already went out.
WAIVER_REMINDER_LATE_LIMIT = timedelta(hours=1)


def played_matchups(boxes: list) -> list:
    """The box scores with a team on both sides.

    In playoff weeks, a team with a bye shows up as a box score with only one
    team (espn_api gives None for the other side). There's no game to recap,
    preview or give awards for.
    """
    return [box for box in boxes if box.home_team and box.away_team]


# ESPN's box.matchup_type for the playoff games, and the label for each.
# "NONE" (a regular-season game) is deliberately missing: no label. The final
# is missing too: ESPN has no value for it (see bracket_prefix).
BRACKET_LABELS = {
    "WINNERS_BRACKET": BRACKET_UPPER_LABEL,
    "WINNERS_CONSOLATION_LADDER": BRACKET_UPPER_CONSOLATION_LABEL,
    "LOSERS_CONSOLATION_LADDER": BRACKET_LOWER_LABEL,
}


def bracket_prefix(box, week: int) -> str:
    """The label to put in front of a game ("Lower bracket: "), or "" for none.

    A regular-season game ("NONE") and a value we don't know get no label.
    ESPN gives the semifinals and the final the same matchup_type
    (WINNERS_BRACKET), so the final is the one in FANTASY_FINAL_WEEK.
    """
    label: str | None
    if box.matchup_type == "WINNERS_BRACKET" and week == FANTASY_FINAL_WEEK:
        label = BRACKET_FINAL_LABEL
    else:
        label = BRACKET_LABELS.get(box.matchup_type)
    return f"{label}: " if label else ""


def bench_points(lineup: list) -> float:
    """The points scored by a lineup's bench players."""
    return sum(p.points for p in lineup if p.slot_position == "BE")


class FantasyReminders(commands.Cog):
    """Scheduled fantasy league messages in REMINDER_CHANNEL_ID."""

    def __init__(self, bot: Bot) -> None:
        self.bot: Bot = bot
        self.league_tz = pytz.timezone(LEAGUE_TIMEZONE)
        self.last_sent_date: str | None = None
        self.inactive_notified: set[AlertKey] = set()
        self.bot.loop.create_task(self.reminder_scheduler())
        self.bot.loop.create_task(self.inactive_alert_scheduler())

    async def _state_tab(self) -> Worksheet:
        """The Tuesday messages tab of the spreadsheet, created if missing."""
        return await asyncio.to_thread(
            get_or_create_tab, PICKEM_SHEET_NAME, STATE_TAB, ["last_sent_date"]
        )

    async def _load_last_sent(self) -> str | None:
        """Date of last Tuesday message, or None if none has been yet."""
        tab = await self._state_tab()
        values = await asyncio.to_thread(tab.get, "A2")
        raw = values[0][0] if values and values[0] else ""
        return raw if raw else None

    async def _save_last_sent(self, date_text: str) -> None:
        """Writes the date of last Tuesday message to the spreadsheet."""
        tab = await self._state_tab()
        await asyncio.to_thread(tab.update, [[date_text]], "A2")

    async def _notify_admin(self, message: str) -> None:
        """Posts to the admin channel. A failed send is logged, never raised."""
        admin_channel = self.bot.get_channel(ADMIN_CHANNEL_ID)
        if not isinstance(admin_channel, discord.TextChannel):
            return
        try:
            await admin_channel.send(message)
        except Exception as exc:
            logger.warning("Failed to send admin warning in FantasyReminders: %s", exc)

    def _current_streak(self, team) -> tuple[str | None, int]:
        """("W" or "L", length) of a team's current streak over all games played,
        playoffs included, or (None, 0). A tie ends a streak."""
        played = [outcome for outcome in team.outcomes if outcome in PLAYED]
        if not played or played[-1] == "T":
            return None, 0
        length = 0
        for outcome in reversed(played):
            if outcome != played[-1]:
                break
            length += 1
        return played[-1], length

    async def build_matchup_digest(
        self, channel: discord.TextChannel, league: League
    ) -> bool:
        """Posts last week's results, awards, streaks and next week's matchups.

        The digest recapping FANTASY_FINAL_WEEK shows final standings instead
        of a preview; nothing is posted after that. Returns whether a digest
        was posted.
        """
        # The week about to be played. Not league.current_week: espn_api caps
        # it at the final week, so it can't tell when the season is over.
        upcoming_week = league.scoringPeriodId

        if upcoming_week <= 1:
            logger.info("Skipping matchup digest, no week played yet")
            return False
        last_week = upcoming_week - 1
        next_week = upcoming_week
        if last_week > FANTASY_FINAL_WEEK:
            logger.info(
                "Skipping matchup digest, fantasy season ended week %s "
                "(now week %s)",
                FANTASY_FINAL_WEEK,
                upcoming_week,
            )
            return False
        # The Tuesday after the championship, which it recaps.
        is_final_week = last_week == FANTASY_FINAL_WEEK

        recap_boxes = played_matchups(
            await asyncio.to_thread(league.box_scores, week=last_week)
        )
        # Each section with its name, for the divider rule below. The season-end
        # parts have no name of their own.
        sections: list[tuple[str, list[str]]] = []
        for name in DIGEST_SECTIONS:
            if is_final_week and name in ("ppr", "preview"):
                continue  # the season-end parts below take their place
            sections.append(
                (
                    name,
                    await self._section(
                        name, league, recap_boxes, last_week, next_week
                    ),
                )
            )
        if is_final_week:
            sections += [
                ("", self._final_standings_lines(league)),
                ("", await self._ppr_lines(league, last_week, is_final_week)),
                ("", await self._streamer_lines(league)),
                ("", [SEASON_END_MESSAGE]),
            ]

        blocks: list[list[str]] = []
        previous_name = ""
        for name, lines in sections:
            # A blank line starts a new block: a section begins with one, and the
            # season-end PPR section has one between the final and the career PPR.
            groups: list[list[str]] = [[]]
            for line in lines:
                if line == "":
                    groups.append([])
                else:
                    groups[-1].append(line)
            groups = [group for group in groups if group]
            if not groups:
                continue  # an empty section must not leave a double divider
            # The win and loss streaks read as one block: no divider between.
            if previous_name == "winningstreaks" and name == "losingstreaks" and blocks:
                blocks[-1] += groups[0]
                groups = groups[1:]
            blocks += groups
            previous_name = name

        if not blocks:
            logger.warning("DIGEST_SECTIONS left nothing to post")
            return False

        if channel:
            for message in pack_blocks(
                ["\n".join(block) for block in blocks], SECTION_DIVIDER
            ):
                await channel.send(message)
        return True

    async def _section(
        self, name: str, league: League, boxes: list, last_week: int, next_week: int
    ) -> list[str]:
        """The lines of one digest section, by its DIGEST_SECTIONS name."""
        if name == "results":
            return self._results_lines(boxes, last_week)
        if name == "awards":
            return self._award_lines(boxes)
        if name == "winningstreaks":
            return self._streak_lines(
                league, "W", WIN_STREAKS_HEADER_LABEL, WIN_STREAK_LINE_TEMPLATE
            )
        if name == "losingstreaks":
            return self._streak_lines(
                league, "L", LOSS_STREAKS_HEADER_LABEL, LOSS_STREAK_LINE_TEMPLATE
            )
        if name == "ppr":
            # Never asked for in the final week: build_matchup_digest skips it.
            return await self._ppr_lines(league, last_week, False)
        if name == "preview":
            return await self._preview_lines(league, next_week)
        logger.warning("Unknown digest section %r in DIGEST_SECTIONS, skipped", name)
        return []

    def _results_lines(self, boxes: list, week: int) -> list[str]:
        """The recap header with a divider under it, then one line per game, or
        the no-games line."""
        lines = [RECAP_HEADER_TEMPLATE.format(week=week), SECTION_DIVIDER]
        recap_lines = []
        for box in boxes:
            home, away = box.home_team, box.away_team
            hs, ascore = box.home_score, box.away_score
            if hs > ascore:
                line = (
                    f"**{home.team_name} ({hs:.2f})** – "
                    f"{away.team_name} ({ascore:.2f})"
                )
            elif ascore > hs:
                line = (
                    f"{home.team_name} ({hs:.2f}) – "
                    f"**{away.team_name} ({ascore:.2f})**"
                )
            else:
                line = f"{home.team_name} ({hs:.2f}) – {away.team_name} ({ascore:.2f})"
            recap_lines.append(bracket_prefix(box, week) + line)

        if recap_lines:
            lines += recap_lines
        else:
            lines.append(NO_GAMES_RECAP_LABEL)
        return lines

    def _award_lines(self, boxes: list) -> list[str]:
        """The week's award winners, two per line, in DIGEST_AWARDS order."""
        nailbiter: Optional[Tuple[float, str]] = None
        highest_scorer: Optional[Tuple[float, str]] = None
        lowest_scorer: Optional[Tuple[float, str]] = None
        bench_award: Optional[Tuple[float, str]] = None
        overachiever: Optional[Tuple[float, str]] = None
        underachiever: Optional[Tuple[float, str]] = None
        for box in boxes:
            home, away = box.home_team, box.away_team
            hs, ascore = box.home_score, box.away_score
            margin = abs(hs - ascore)
            nailbiter_summary = NAILBITER_SUMMARY_TEMPLATE.format(
                home=home.team_name, away=away.team_name, margin=margin
            )
            if nailbiter is None:
                nailbiter = (margin, nailbiter_summary)
            elif margin < nailbiter[0]:
                nailbiter = (margin, nailbiter_summary)
            for team, score in [(home, hs), (away, ascore)]:
                summary = SCORE_SUMMARY_TEMPLATE.format(
                    team=team.team_name, score=score
                )
                if highest_scorer is None:
                    highest_scorer = (score, summary)
                elif score > highest_scorer[0]:
                    highest_scorer = (score, summary)
                if lowest_scorer is None:
                    lowest_scorer = (score, summary)
                elif score < lowest_scorer[0]:
                    lowest_scorer = (score, summary)

            home_bench = bench_points(box.home_lineup)
            away_bench = bench_points(box.away_lineup)
            for team, bench_sum in [(home, home_bench), (away, away_bench)]:
                bench_summary = BENCH_SUMMARY_TEMPLATE.format(
                    team=team.team_name, score=bench_sum
                )
                if bench_award is None:
                    bench_award = (bench_sum, bench_summary)
                elif bench_sum > bench_award[0]:
                    bench_award = (bench_sum, bench_summary)

            # Over/underachievers vs. projected points
            for team, actual, projected in [
                (home, hs, box.home_projected),
                (away, ascore, box.away_projected),
            ]:
                diff = actual - projected if projected not in (None, -1) else actual
                over_summary = OVERACHIEVER_SUMMARY_TEMPLATE.format(
                    team=team.team_name, diff=diff
                )
                under_summary = UNDERACHIEVER_SUMMARY_TEMPLATE.format(
                    team=team.team_name, diff=diff
                )
                if overachiever is None:
                    overachiever = (diff, over_summary)
                elif diff > overachiever[0]:
                    overachiever = (diff, over_summary)
                if underachiever is None:
                    underachiever = (diff, under_summary)
                elif diff < underachiever[0]:
                    underachiever = (diff, under_summary)

        winners = {
            "nailbiter": (NAILBITER_LABEL, nailbiter),
            "topscorer": (TOP_SCORER_LABEL, highest_scorer),
            "lowestscorer": (LOWEST_SCORER_LABEL, lowest_scorer),
            "bench": (BENCH_AWARD_LABEL, bench_award),
            "overachiever": (OVERACHIEVER_LABEL, overachiever),
            "underachiever": (UNDERACHIEVER_LABEL, underachiever),
        }
        awards = []
        for name in DIGEST_AWARDS:
            if name not in winners:
                logger.warning("Unknown award %r in DIGEST_AWARDS, skipped", name)
                continue
            label, best = winners[name]
            if best is not None:
                awards.append(f"{label}: {best[1]}")
        return awards

    def _streak_lines(
        self, league: League, kind: str, header: str, template: str
    ) -> list[str]:
        """One line with every team on a streak of 3 or more of kind "W" or
        "L", or no line at all when nobody is."""
        parts = []
        for team in league.teams:
            last, run = self._current_streak(team)
            if last == kind and run >= 3:
                parts.append(template.format(name=team.team_name, run=run))
        if not parts:
            return []
        return [f"{header} {', '.join(parts)}"]

    def _final_standings_lines(self, league: League) -> list[str]:
        """The season-end banner and the final standings with medals."""
        lines = [
            "=" * 40,
            FINAL_STANDINGS_BANNER_TEMPLATE.format(
                league_name=LEAGUE_NAME, year=league.year
            ),
            "=" * 40,
        ]
        # Final playoff placement (regular-season rank until it's set),
        # so the champion gets the gold medal, not the best record.
        standings = league.standings()

        for i, team in enumerate(standings, start=1):
            medal = ""
            if i == 1:
                medal = "🥇 "
            elif i == 2:
                medal = "🥈 "
            elif i == 3:
                medal = "🥉 "

            lines.append(
                STANDINGS_LINE_TEMPLATE.format(
                    medal=medal,
                    rank=i,
                    team=team.team_name,
                    wins=team.wins,
                    losses=team.losses,
                    points=team.points_for,
                )
            )
        return lines

    async def _preview_lines(self, league: League, week: int) -> list[str]:
        """The preview header and next week's games."""
        lines = [PREVIEW_HEADER_TEMPLATE.format(week=week)]
        preview_boxes = played_matchups(
            await asyncio.to_thread(league.box_scores, week=week)
        )
        for box in preview_boxes:
            home, away = box.home_team, box.away_team
            lines.append(
                f"{bracket_prefix(box, week)}"
                f"{away.team_name} ({away.wins}-{away.losses}) @ "
                f"{home.team_name} ({home.wins}-{home.losses})"
            )
        return lines

    async def _ppr_lines(
        self, league: League, week: int, is_final_week: bool
    ) -> list[str]:
        """The recap's PPR lines: the week's ranking after a regular-season week,
        final and career PPR in the season-end recap, nothing otherwise. A PPR
        problem leaves them out (the admin is told) instead of stopping the recap."""
        ppr = self.bot.get_cog("PPR")
        if not isinstance(ppr, PPR):
            return []
        try:
            if is_final_week:
                return await ppr.season_end_section(league)
            if week <= league.settings.reg_season_count:
                return await ppr.recap_section(league, week)
        except (PPRFetchError, PPRSnapshotError) as exc:
            logger.warning("PPR left out of the recap: %s", exc)
            await self._notify_admin(
                f"[fantasy_reminders] PPR left out of the recap: {exc}"
            )
        return []

    async def _streamer_lines(self, league: League) -> list[str]:
        """The Streamer of the Year section of the season-end recap. A problem
        leaves it out (the admin is told) instead of stopping the recap."""
        streamer = self.bot.get_cog("Streamer")
        if not isinstance(streamer, Streamer):
            return []
        try:
            return await streamer.season_end_section(league)
        except (*ESPN_ERRORS, StreamerFetchError) as exc:
            logger.warning("Streamer of the Year left out of the recap: %s", exc)
            await self._notify_admin(
                f"[fantasy_reminders] Streamer of the Year left out of the recap: {exc}"
            )
        return []

    @staticmethod
    def _too_late_for_tuesday_messages(now: datetime, reminder_time: datetime) -> bool:
        """Whether now is more than WAIVER_REMINDER_LATE_LIMIT past reminder_time."""
        return now > reminder_time + WAIVER_REMINDER_LATE_LIMIT

    async def _send_tuesday_messages(self, channel: discord.TextChannel) -> bool:
        """Sends the waiver reminder while weeks are left to play, then the digest.

        The digest decides for itself whether to post, since it still recaps
        the championship after the last week. Returns False if nothing was sent because the
        league could not be fetched.
        """
        try:
            league = await asyncio.to_thread(get_league)
        except (
            requests.exceptions.RequestException,
            ESPNAccessDenied,
            ESPNInvalidLeague,
            ESPNUnknownError,
            ValueError,
        ) as exc:
            # Admin only: without the league we can't tell if it's even the
            # season, so a public message could repeat all offseason.
            logger.error("Could not fetch ESPN league for Tuesday messages: %s", exc)
            await self._notify_admin(
                f"[fantasy_reminders] Could not fetch ESPN league, skipped "
                f"waiver reminder and digest: {exc}"
            )
            return False

        if 1 <= league.scoringPeriodId <= FANTASY_FINAL_WEEK:
            await channel.send(WAIVER_REMINDER_MESSAGE)
        try:
            await self.build_matchup_digest(channel, league)
        except Exception as exc:
            # Broad on purpose: a failed digest must not stop the reminder loop.
            logger.exception("Error in matchup digest: %s", exc)
            await self._notify_admin(
                f"[fantasy_reminders] Error in matchup digest: {exc}"
            )
            await channel.send(DIGEST_FAILURE_MESSAGE)

        return True

    @commands.command(name="digest")
    @admin_only()
    async def digest(self, ctx: commands.Context) -> None:
        """Posts the weekly matchup digest in the reminder channel, for when the
        Tuesday one failed. Safe to run once: it saves the PPR ranking again.
        Confirms in the channel it was run in, unless that is the reminder
        channel."""
        channel = get_text_channel(self.bot, REMINDER_CHANNEL_ID)
        if channel is None:
            await ctx.send(
                f"Could not find the reminder channel {REMINDER_CHANNEL_ID}."
            )
            return
        try:
            league = await asyncio.to_thread(get_league)
            posted = await self.build_matchup_digest(channel, league)
        except ESPN_ERRORS as exc:
            # The digest is sent as its last step, so nothing was posted.
            await ctx.send(f"ESPN failed, nothing was posted: {exc}")
            return
        if posted:
            # Run in the reminder channel, the digest itself shows it worked.
            if ctx.channel.id != REMINDER_CHANNEL_ID:
                await ctx.send(f"Posted the digest in <#{REMINDER_CHANNEL_ID}>.")
        else:
            await ctx.send(
                "Nothing to post: no week has been played yet, the season is over, "
                "or `DIGEST_SECTIONS` left nothing to show. The log says which."
            )

    async def reminder_scheduler(self) -> None:
        """Sends the Tuesday 18:00 messages once a week. Runs forever.

        Errors are logged, and the loop retries after five minutes.
        """
        await self.bot.wait_until_ready()
        channel = get_text_channel(self.bot, REMINDER_CHANNEL_ID)
        while channel is None:
            logger.warning(
                "Could not find text channel with id %s, retrying in 30s",
                REMINDER_CHANNEL_ID,
            )
            await asyncio.sleep(30)
            channel = get_text_channel(self.bot, REMINDER_CHANNEL_ID)

        while True:
            now: datetime = datetime.now(self.league_tz)
            weekday: int = now.weekday()

            try:
                if weekday == 1:  # Tuesday
                    today: str = now.date().isoformat()
                    reminder_time: datetime = now.replace(
                        hour=18, minute=0, second=0, microsecond=0
                    )

                    if now < reminder_time:
                        sleep_seconds: float = (reminder_time - now).total_seconds()
                        await asyncio.sleep(sleep_seconds)

                    if self.last_sent_date is None:
                        # First check since the bot started: ask the spreadsheet.
                        self.last_sent_date = await self._load_last_sent()

                    if (
                        self.last_sent_date != today
                        and self._too_late_for_tuesday_messages(now, reminder_time)
                    ):
                        # The spreadsheet has no answer for today and it is far past 18:00:
                        # assume the messages went out. Only a guess, so it is not saved.
                        self.last_sent_date = today

                    if self.last_sent_date != today:
                        if channel:
                            if await self._send_tuesday_messages(channel):
                                self.last_sent_date = today
                                try:
                                    await self._save_last_sent(today)
                                except SHEETS_ERRORS as exc:
                                    # Sent already: telling the admin beats raising, because
                                    # the scheduler's retry would send everything again.
                                    logger.error(
                                        "Could not save the Tuesday messages: %s", exc
                                    )
                                    await self._notify_admin(
                                        f"[fantasy_reminders] Sent the Tuesday messages, but could "
                                        f"not save that to the spreadsheet: {exc}. A restart "
                                        "before next Tuesday may send them again."
                                    )
                                logger.info("Tuesday messages sent for %s", today)

                    tomorrow: datetime = reminder_time + timedelta(days=1)
                    sleep_seconds = (
                        tomorrow - datetime.now(self.league_tz)
                    ).total_seconds()
                    await asyncio.sleep(sleep_seconds)
                    continue

                next_tuesday: datetime = now + timedelta(days=(1 - weekday) % 7)
                next_tuesday = next_tuesday.replace(
                    hour=18, minute=0, second=0, microsecond=0
                )
                if next_tuesday <= now:
                    next_tuesday += timedelta(days=7)

                sleep_seconds = (next_tuesday - now).total_seconds()
                await asyncio.sleep(sleep_seconds)

            except Exception as e:
                # Broad on purpose: the scheduler loop must never die.
                logger.exception("Error in FantasyReminders: %s. Retrying in 5 min.", e)
                await self._notify_admin(
                    f"[fantasy_reminders] Error in FantasyReminders: {e}. Retrying in 5 min."
                )
                await asyncio.sleep(300)

    def _inactive_alert_send_time(self, kickoff: datetime) -> datetime:
        """One hour before kickoff, moved out of quiet hours if needed."""
        natural_time = kickoff - timedelta(hours=1)
        return clamp_to_quiet_hours(natural_time)

    @staticmethod
    def _ensure_aware_datetime(
        value: datetime, default_tz: timezone | pytz.tzinfo.BaseTzInfo = timezone.utc
    ) -> datetime:
        """Makes a naive datetime aware, assuming it's in default_tz."""
        if value.tzinfo is not None:
            return value.astimezone(default_tz)
        return value.replace(tzinfo=default_tz)

    def _player_kickoff(self, player) -> datetime | None:
        """A player's next kickoff, from a direct field if espn_api has one,
        else their schedule. None if unknown."""
        for attr in ("game_date", "gameDate", "game_start_time", "game_start"):
            kickoff = getattr(player, attr, None)
            if isinstance(kickoff, datetime):
                return self._ensure_aware_datetime(kickoff, timezone.utc)
            if isinstance(kickoff, (int, float)):
                return datetime.fromtimestamp(kickoff / 1000, tz=timezone.utc)

        schedule = getattr(player, "schedule", None) or {}
        upcoming: list[datetime] = []
        for _, entry in schedule.items():
            if isinstance(entry, list):
                # Some espn_api schedules have a list of games per week.
                games = entry
            else:
                games = [entry]
            for game in games:
                date_val = game.get("date")
                if isinstance(date_val, datetime):
                    upcoming.append(self._ensure_aware_datetime(date_val, timezone.utc))
                elif isinstance(date_val, (int, float)):
                    upcoming.append(
                        datetime.fromtimestamp(date_val / 1000, tz=timezone.utc)
                    )
        now_utc = datetime.now(timezone.utc)
        future_games = [d for d in upcoming if d >= now_utc]
        if not future_games and upcoming:
            # All in the past: the latest one is better than nothing.
            return sorted(upcoming)[-1]
        if future_games:
            return sorted(future_games)[0]
        return None

    async def inactive_alert_scheduler(self) -> None:
        """Every 10 minutes, warns managers about Out/Doubtful/etc. starters.

        The warning goes to the manager from discord_ids.json (or @everyone
        if unmapped) an hour before kickoff, once per player per game.
        """
        await self.bot.wait_until_ready()
        # Without a mapping, every team gets the general @everyone warning.
        id_map: dict[int, int] = {}
        try:
            id_map = load_discord_ids()
        except FileNotFoundError:
            logger.info("No discord_ids.json, injury warnings go to @everyone.")
        except ValueError as exc:
            logger.error("Could not read discord_ids.json: %s", exc)
            await self._notify_admin(
                f"[inactive-alert] Could not read discord_ids.json ({exc}). "
                "Injury warnings go to @everyone until it's fixed and the bot restarts."
            )

        channel = get_text_channel(self.bot, REMINDER_CHANNEL_ID)
        while channel is None:
            logger.warning(
                "Could not find text channel with id %s, retrying in 30s",
                REMINDER_CHANNEL_ID,
            )
            await asyncio.sleep(30)
            channel = get_text_channel(self.bot, REMINDER_CHANNEL_ID)
        admin_channel = get_text_channel(self.bot, ADMIN_CHANNEL_ID)
        # Tell the admin channel when checks start failing and when they
        # recover, not on every retry.
        failing = False

        while True:
            now = datetime.now(self.league_tz)
            try:
                league = await asyncio.to_thread(get_league)
                missing_id_flags: list[str] = []
                # Players in the @everyone message, marked as notified once
                # it's actually sent.
                missing_id_keys: list[AlertKey] = []
                for team in league.teams:
                    discord_id = id_map.get(team.team_id)
                    team_display = getattr(team, "team_name", f"Team {team.team_id}")

                    flagged: list[tuple[str, str, datetime | None]] = []
                    flagged_keys: list[AlertKey] = []
                    for player in team.roster:
                        slot = getattr(player, "lineupSlot", "")
                        if slot in {"BE", "IR"}:
                            continue

                        status = getattr(player, "injuryStatus", "") or ""
                        if status.upper() not in {
                            "OUT",
                            "DOUBTFUL",
                            "INACTIVE",
                            "SUSPENSION",
                        }:
                            continue

                        kickoff = self._player_kickoff(player)
                        if kickoff:
                            kickoff = self._ensure_aware_datetime(kickoff, timezone.utc)
                            kickoff = kickoff.astimezone(self.league_tz)
                            send_time = self._inactive_alert_send_time(kickoff)
                            if now < send_time or now >= kickoff:
                                continue
                            key_time = kickoff.isoformat()
                        else:
                            key_time = None

                        unique_key = (
                            team.team_id,
                            getattr(player, "playerId", getattr(player, "name", None)),
                            key_time,
                        )
                        if unique_key in self.inactive_notified:
                            continue

                        flagged.append((player.name, status, kickoff))
                        # Marked as notified only after the message is sent, so
                        # a failed send is retried in the next round.
                        flagged_keys.append(unique_key)

                    if flagged and discord_id is not None:
                        lines = [INACTIVE_ALERT_HEADER_TEMPLATE.format(user=discord_id)]
                        for name, status, kickoff in flagged:
                            when_txt = (
                                kickoff.strftime("%H:%M") if kickoff else SOON_LABEL
                            )
                            lines.append(
                                INACTIVE_PLAYER_LINE_TEMPLATE.format(
                                    name=name, status=status, time=when_txt
                                )
                            )
                        await channel.send("\n".join(lines))
                        self.inactive_notified.update(flagged_keys)
                        if isinstance(admin_channel, discord.TextChannel):
                            msg = (
                                f"[inactive-alert] Notified <@{discord_id}> about "
                                f"{len(flagged)} player(s)."
                            )
                            await admin_channel.send(msg)
                    elif flagged and discord_id is None:
                        missing_id_keys.extend(flagged_keys)
                        for name, status, kickoff in flagged:
                            when_txt = (
                                kickoff.strftime("%H:%M") if kickoff else SOON_LABEL
                            )
                            missing_id_flags.append(
                                INACTIVE_PLAYER_LINE_WITH_TEAM_TEMPLATE.format(
                                    team=team_display,
                                    name=name,
                                    status=status,
                                    time=when_txt,
                                )
                            )

                if missing_id_flags:
                    lines = [INACTIVE_FALLBACK_HEADER]
                    lines.extend(missing_id_flags)
                    await channel.send("\n".join(lines))
                    self.inactive_notified.update(missing_id_keys)
                    if isinstance(admin_channel, discord.TextChannel):
                        await admin_channel.send(
                            f"[inactive-alert] Sent @everyone fallback for "
                            f"{len(missing_id_flags)} player(s)."
                        )
                if failing:
                    failing = False
                    await self._notify_admin(
                        "[fantasy_reminders] Inactive-player checks are working again."
                    )
            except Exception as exc:
                # Broad on purpose: one failed check must not stop the loop.
                logger.exception(
                    "Error checking for inactive players: %s. Retrying in 10 min.",
                    exc,
                )
                if not failing:
                    failing = True
                    await self._notify_admin(
                        "[fantasy_reminders] Error checking for inactive players: "
                        f"{exc}. Retrying every 10 min, you'll get one message "
                        "here when it works again."
                    )
            await asyncio.sleep(600)


async def setup(bot: Bot) -> None:
    await bot.add_cog(FantasyReminders(bot))
