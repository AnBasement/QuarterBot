"""Text the bot posts to Discord, each overridable by an environment variable.

Admin channel messages and logs aren't here; they stay in English.
"""

import os


def _message(name: str, default: str) -> str:
    """Reads a message from the environment. A written "\\n" becomes a line break."""
    return os.getenv(name, default).replace("\\n", "\n")


# Command errors (core/bot.py)
PERMISSION_DENIED_MESSAGE = _message(
    "PERMISSION_DENIED_MESSAGE",
    "Maybe if you ask nicely enough, you'll be allowed to use the bot.",
)
COMMAND_USAGE_MESSAGE = _message(
    "COMMAND_USAGE_MESSAGE", "Couldn't read that. Usage: `{usage}`"
)

# Pick'em game (cogs/pickem.py)
WEEKLY_GAMES_POSTED_MESSAGE = _message(
    "WEEKLY_GAMES_POSTED_MESSAGE",
    "@everyone This week's games (week {week}) are posted in <#{channel}>!",
)
THURSDAY_GAME_REMINDER_MESSAGE = _message(
    "THURSDAY_GAME_REMINDER_MESSAGE",
    "@everyone Heads up, the week is starting soon, check <#{channel}>!",
)
SUNDAY_GAME_REMINDER_MESSAGE = _message(
    "SUNDAY_GAME_REMINDER_MESSAGE",
    "@everyone Picks lock at kickoff, don't forget <#{channel}>",
)
PICK_INSTRUCTIONS_MESSAGE = _message(
    "PICK_INSTRUCTIONS_MESSAGE",
    "React with the team you think will win on the messages above.",
)
EXPORT_SUCCESS_MESSAGE = _message(
    "EXPORT_SUCCESS_MESSAGE", "Game data exported to Sheets."
)
EXPORT_NO_DATA_MESSAGE = _message("EXPORT_NO_DATA_MESSAGE", "No values to update")
CURRENT_WEEK_LABEL = _message("CURRENT_WEEK_LABEL", "current")
RESULTS_HEADER_TEMPLATE = _message("RESULTS_HEADER_TEMPLATE", "Points for week {week}:")
SEASON_TOTAL_LABEL = _message("SEASON_TOTAL_LABEL", "Season total:")
RESULTS_UPDATED_MESSAGE = _message(
    "RESULTS_UPDATED_MESSAGE", "✅ Results for week {week} updated."
)

# PPR (cogs/ppr.py)
PPR_NO_DATA_MESSAGE = _message(
    "PPR_NO_DATA_MESSAGE", "@everyone, this week's PPR update: No data available."
)
PPR_UPDATE_MESSAGE = _message(
    "PPR_UPDATE_MESSAGE", "@everyone, this week's PPR update:\n```\n{rankings}\n```"
)
PPR_RECAP_HEADER_TEMPLATE = _message(
    "PPR_RECAP_HEADER_TEMPLATE", "**PPR after week {week}:**"
)
PPR_FINAL_HEADER_TEMPLATE = _message(
    "PPR_FINAL_HEADER_TEMPLATE", "**Final PPR {year}:**"
)
PPR_CAREER_HEADER_LABEL = _message("PPR_CAREER_HEADER_LABEL", "**Career PPR:**")
PPR_CAREER_LINE_TEMPLATE = _message(
    "PPR_CAREER_LINE_TEMPLATE",
    "{rank}. {team}: {average:.3f} ({change:+.3f}) {arrow} over {seasons} seasons",
)
PPR_CAREER_FIRST_LINE_TEMPLATE = _message(
    "PPR_CAREER_FIRST_LINE_TEMPLATE", "{rank}. {team}: {average:.3f} over 1 season"
)
PPR_CAREER_VALUE_TEMPLATE = _message(
    "PPR_CAREER_VALUE_TEMPLATE", "Career value: {value:+.3f} ({added:+.3f} this season)"
)
PPR_CAREER_FIRST_VALUE_TEMPLATE = _message(
    "PPR_CAREER_FIRST_VALUE_TEMPLATE", "Career value: {value:+.3f}"
)

# Best Streamer (cogs/streamer.py)
STREAMER_HEADER_TEMPLATE = _message(
    "STREAMER_HEADER_TEMPLATE",
    "**Best Streamer {year}, after week {week}**",
)
STREAMER_BEST_PICKUP_TEMPLATE = _message(
    "STREAMER_BEST_PICKUP_TEMPLATE",
    "Best pickup: {player} ({position}), {team}, week {week}: "
    "{points:.1f} points, {over:+.1f} over the waiver wire",
)
STREAMER_MOST_POSITIVE_TEMPLATE = _message(
    "STREAMER_MOST_POSITIVE_TEMPLATE",
    "Most successful streams: {team} ({count})",
)
STREAMER_BEST_WEEK_TEMPLATE = _message(
    "STREAMER_BEST_WEEK_TEMPLATE",
    "Best streaming week: {team}, week {week}, {over:+.1f} over the waiver wire",
)
STREAMER_NO_RANKING_MESSAGE = _message(
    "STREAMER_NO_RANKING_MESSAGE",
    "Nobody has started enough picked-up players to be ranked yet.",
)
STREAMER_NOT_STARTED_MESSAGE = _message(
    "STREAMER_NOT_STARTED_MESSAGE", "No week has been played yet."
)

STREAMER_AWARD_TEMPLATE = _message(
    "STREAMER_AWARD_TEMPLATE", "🏆 Streamer of the Year {year}: {team} ({score:+.2f})"
)
STREAMER_FULL_LIST_MESSAGE = _message(
    "STREAMER_FULL_LIST_MESSAGE", "Full list: `!streamer`"
)

# Fantasy reminders (cogs/fantasy_reminders.py)
WAIVER_REMINDER_MESSAGE = _message(
    "WAIVER_REMINDER_MESSAGE", "@everyone Don't forget waivers!"
)
DIGEST_FAILURE_MESSAGE = _message(
    "DIGEST_FAILURE_MESSAGE", "Could not generate matchup digest this week."
)
COOLDOWN_MESSAGE_TEMPLATE = _message(
    "COOLDOWN_MESSAGE_TEMPLATE",
    "{user} tried again too soon! Please wait {seconds:.1f} more seconds.",
)

# Weekly matchup digest
RECAP_HEADER_TEMPLATE = _message(
    "RECAP_HEADER_TEMPLATE", "**Weekly recap (Week {week}):**"
)
NO_GAMES_RECAP_LABEL = _message("NO_GAMES_RECAP_LABEL", "- No games to recap.")
# Playoff bracket labels, put in front of a game in the recap and preview
BRACKET_FINAL_LABEL = _message("BRACKET_FINAL_LABEL", "Final")
BRACKET_UPPER_LABEL = _message("BRACKET_UPPER_LABEL", "Upper bracket")
BRACKET_UPPER_CONSOLATION_LABEL = _message(
    "BRACKET_UPPER_CONSOLATION_LABEL", "Upper consolation"
)
BRACKET_LOWER_LABEL = _message("BRACKET_LOWER_LABEL", "Lower bracket")

# Award values, e.g. "Team X (142.30)"
SCORE_SUMMARY_TEMPLATE = _message("SCORE_SUMMARY_TEMPLATE", "{team} ({score:.2f})")
BENCH_SUMMARY_TEMPLATE = _message("BENCH_SUMMARY_TEMPLATE", "{team} ({score:.2f})")
OVERACHIEVER_SUMMARY_TEMPLATE = _message(
    "OVERACHIEVER_SUMMARY_TEMPLATE", "{team} ({diff:+.2f})"
)
UNDERACHIEVER_SUMMARY_TEMPLATE = _message(
    "UNDERACHIEVER_SUMMARY_TEMPLATE", "{team} ({diff:+.2f})"
)
NAILBITER_SUMMARY_TEMPLATE = _message(
    "NAILBITER_SUMMARY_TEMPLATE", "{home} vs {away} ({margin:.2f})"
)
STANDINGS_LINE_TEMPLATE = _message(
    "STANDINGS_LINE_TEMPLATE",
    "{medal}{rank}. {team}: {wins}-{losses} ({points:.2f} points)",
)
NAILBITER_LABEL = _message("NAILBITER_LABEL", "Nail-biter")
TOP_SCORER_LABEL = _message("TOP_SCORER_LABEL", "Top scorer")
LOWEST_SCORER_LABEL = _message("LOWEST_SCORER_LABEL", "Lowest scorer")
BENCH_AWARD_LABEL = _message("BENCH_AWARD_LABEL", "Best bench")
OVERACHIEVER_LABEL = _message("OVERACHIEVER_LABEL", "Overachiever")
UNDERACHIEVER_LABEL = _message("UNDERACHIEVER_LABEL", "Underachiever")
WIN_STREAKS_HEADER_LABEL = _message("WIN_STREAKS_HEADER_LABEL", "**Win streaks (3+):**")
LOSS_STREAKS_HEADER_LABEL = _message(
    "LOSS_STREAKS_HEADER_LABEL", "**Loss streaks (3+):**"
)
WIN_STREAK_LINE_TEMPLATE = _message("WIN_STREAK_LINE_TEMPLATE", "{name} ({run})")
LOSS_STREAK_LINE_TEMPLATE = _message("LOSS_STREAK_LINE_TEMPLATE", "{name} ({run})")
FINAL_STANDINGS_BANNER_TEMPLATE = _message(
    "FINAL_STANDINGS_BANNER_TEMPLATE", "**{league_name} {year}**"
)
SEASON_END_MESSAGE = _message("SEASON_END_MESSAGE", "Thanks for the season! \U0001f389")
PREVIEW_HEADER_TEMPLATE = _message(
    "PREVIEW_HEADER_TEMPLATE", "**Next week's games (Week {week}):**"
)

# Inactive-player alerts
INACTIVE_ALERT_HEADER_TEMPLATE = _message(
    "INACTIVE_ALERT_HEADER_TEMPLATE",
    "<@{user}>: You have inactive players in your lineup!",
)
INACTIVE_PLAYER_LINE_TEMPLATE = _message(
    "INACTIVE_PLAYER_LINE_TEMPLATE", "- {name} ({status}) starts around {time}"
)
INACTIVE_PLAYER_LINE_WITH_TEAM_TEMPLATE = _message(
    "INACTIVE_PLAYER_LINE_WITH_TEAM_TEMPLATE",
    "- {team}: {name} ({status}) starts around {time}",
)
SOON_LABEL = _message("SOON_LABEL", "soon")
INACTIVE_FALLBACK_HEADER = _message(
    "INACTIVE_FALLBACK_HEADER",
    "@everyone Someone has inactive players in their active lineup:",
)

# Transactions (cogs/transactions.py)
TRANSACTION_ADD_TEMPLATE = _message(
    "TRANSACTION_ADD_TEMPLATE", "\u2795 {team} added {player}"
)
TRANSACTION_WAIVER_TEMPLATE = _message(
    "TRANSACTION_WAIVER_TEMPLATE", "\u2795 {team} claimed {player} off waivers"
)
TRANSACTION_DROP_TEMPLATE = _message(
    "TRANSACTION_DROP_TEMPLATE", "\u2796 {team} dropped {player}"
)
TRANSACTION_TRADE_HEADER = _message("TRANSACTION_TRADE_HEADER", "\U0001f501 Trade:")
TRANSACTION_TRADE_LINE_TEMPLATE = _message(
    "TRANSACTION_TRADE_LINE_TEMPLATE", "{team} receives {players}"
)

# Release announcements (cogs/announcements.py)
RELEASE_ANNOUNCEMENT_TEMPLATE = _message(
    "RELEASE_ANNOUNCEMENT_TEMPLATE",
    "**quarterbot {version} is live!** What's new:\n{notes}",
)
