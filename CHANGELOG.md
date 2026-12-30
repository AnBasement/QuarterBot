# Changelog

All notable changes to this project are documented in this file.

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/) starting with the `1.0.0` public release.

## [Unreleased]

## [1.7.0] - 30-12-2026

### Changed
- The season-end recap is split into Discord messages between its sections, never in the middle of one, so for example the career PPR is no longer cut apart
- The career PPR lines are shorter: the number of seasons is no longer shown. `PPR_CAREER_LINE_TEMPLATE` text that uses `{seasons}` still works. `PPR_CAREER_FIRST_LINE_TEMPLATE` does not receive `{seasons}`, so remove it from custom text.
- The Streamer of the Year section in the season-end recap has a heading, medals for the top three, a line saying what the score means, and the best pickup's player in bold. The new texts are `STREAMER_AWARD_HEADER_TEMPLATE` and `STREAMER_AWARD_UNIT_LABEL`; the old `STREAMER_AWARD_TEMPLATE` is no longer used

### Removed
- Career value, the second line under each manager's career PPR. `PPR_CAREER_VALUE_TEMPLATE` and `PPR_CAREER_FIRST_VALUE_TEMPLATE` are gone; a value left in your environment is ignored

## [1.6.1] - 30-12-2026

### Fixed
- Win and loss streaks in the weekly recap now continue into the playoff weeks. They used ESPN's regular-season record, so from week 16 on they stayed frozen at the last regular-season value. Every game counts, lower bracket included, and a tie ends a streak

## [1.6.0] - 29-12-2026

### Added
- In the playoff weeks, each game in the weekly recap and preview is labelled with its bracket (final, upper bracket, upper consolation, lower bracket). The four texts are `BRACKET_FINAL_LABEL`, `BRACKET_UPPER_LABEL`, `BRACKET_UPPER_CONSOLATION_LABEL` and `BRACKET_LOWER_LABEL`. The final is the upper-bracket game in `FANTASY_FINAL_WEEK`. Regular-season games have no label

### Fixed
- The Tuesday waiver reminder and weekly recap were sent a second time if the bot restarted between 18:00 and 19:00. The bot now saves in a new `Tuesday messages` tab which Tuesday it has sent them for, and the tab is created automatically. Deploy outside 18:00 to 19:00 on a Tuesday the first time

## [1.5.1] - 10-12-2026

### Changed
- `!streamer` has a fairer rule: each time you add a player from waivers or free agency, the first two starts count, whether you keep the player or not. Teams are ranked by one average over all those starts, with at least 8 needed. The "nobody ranked" message is reworded to match (`STREAMER_NO_RANKING_MESSAGE`)
- The transactions check asks ESPN for the newest move first and fetches the full list only when there's something new, cutting about 55 requests a minute down to one and with it most of the bot's outbound bandwidth

## [1.5.0] - 08-12-2026

### Added
- `!streamer` posts the Best Streamer ranking: which manager is getting the most out of streaming D/ST, K, TE and QB, measured in points over the waiver wire, with the best pickup and the best streaming week. Anyone can run it and it counts the weeks played so far. The season-end recap also announces the Streamer of the Year after the final PPR: the winner, places 2 and 3, the best pickup and a pointer to `!streamer`. It has eight new message settings (`STREAMER_*`, see `.env.example`). `!streamer 2024` shows an earlier season (tested on 2020 and later)
- `DIGEST_SECTIONS` chooses which parts of the weekly recap are posted, and in which order (`results`, `awards`, `winningstreaks`, `losingstreaks`, `ppr`, `preview`; default all). The season-end recap always adds its final standings, PPR and Streamer of the Year
- `DIGEST_AWARDS` chooses which weekly awards are posted, and in which order (`nailbiter`, `topscorer`, `lowestscorer`, `bench`, `overachiever`, `underachiever`; default all)
- `NAILBITER_SUMMARY_TEMPLATE` makes the nail-biter text configurable

### Changed
- The weekly recap is shorter and easier to read: a divider line between the sections, the matchups and the awards one per line with no bullets and no awards header, and each streak section on one line, left out when nobody has a streak of three or more. The default award, summary and streak texts are shorter to match; instances that set their own keep them
- `AWARDS_HEADER_LABEL` and `NO_STREAKS_LABEL` are no longer used, since the recap has no awards header and no "None" lines

### Fixed
- `!digest` run in the reminder channel no longer posts "Posted the digest" under the digest itself

## [1.4.0] - 03-11-2026

### Added
- `!digest` (admin only) posts the weekly matchup digest in the reminder channel by hand, for when the Tuesday one failed. Run it once, it saves the PPR ranking again

### Fixed
- The Tuesday matchup digest is still posted but without the PPR section, when Google Sheets is down, instead of failing completely

## [1.3.1] - 22-10-2026

### Fixed
- Player updates: reports that showed up in ESPN's feed a few minutes after newer ones were never posted. The bot now remembers which reports it has handled over the last 12 hours and posts any it hasn't, however late. The `Player updates` tab gets a third column, `handled_reports`, added automatically

## [1.3.0] - 20-10-2026

### Added
- `PLAYER_UPDATES_ONLY_LEAGUE_POSITIONS`: when set to `true`, player updates are only posted for positions your ESPN league has a lineup slot for. As an example, a league with no defensive players starting won't see any updates for them. Setting is off by default, and requires the ESPN settings. If the league can't be loaded, every position is posted

### Changed
- The player updates warning in the admin channel about not being able to load the fantasy league now says what is kept in use (the last known managers, and positions if the filter is on)

## [1.2.0] - 09-10-2026

### Added
- A player updates channel, fetching NFL injury and status reports from ESPN and posting to a specified channel as they come in, pinging league managers if the player is on their fantasy team. Activated with `PLAYER_UPDATES_CHANNEL_ID`, posted as embeds coloured by status
- PPR is posted as part of the weekly recap. The ranking with changes since last week after every regular-season week, and the final and career PPR (average over finished seasons, number of seasons, career value) in the season-end recap. Career PPR shows how the season just ended moved it (change and rank arrows) and what it added to career value. The headings and career lines are configurable (`PPR_RECAP_HEADER_TEMPLATE`, `PPR_FINAL_HEADER_TEMPLATE`, `PPR_CAREER_HEADER_LABEL`, `PPR_CAREER_LINE_TEMPLATE`, `PPR_CAREER_FIRST_LINE_TEMPLATE`, `PPR_CAREER_VALUE_TEMPLATE`, `PPR_CAREER_FIRST_VALUE_TEMPLATE`)
- The bot needs the **Embed Links** permission (for player updates)
- Release announcements. With `CHANGELOG_CHANNEL_ID` set the bot will post version notes from the CHANGELOG every time it runs a new version. It remembers the last version announced in the `Announced version` tab in the spreadsheet to avoid repeating on restart. Configurable heading in `RELEASE_ANNOUNCEMENT_TEMPLATE`

### Changed
- `!ppr` calculates PPR from the ESPN league instead of reading it from a league spreadsheet, and keeps its history in a `PPR history` tab in the pick'em spreadsheet. The league spreadsheet is no longer needed: `LEAGUE_SHEET_NAME`, `PPR_MANAGERS` and `PPR_HISTORY_SHEET_NAME` are no longer used and can be removed. The first `!ppr` after updating shows no changes, since the history starts fresh

## [1.1.0] - 05-10-2026

### Added
- Picks lock automatically at the first Sunday kickoff (the first game of the week in the playoffs). They're exported to the sheet then, so later picks (reactions) don't count. This means that Thursday and Saturday games are on the honor system. A failed lock is retried for an hour, and the admin channel is told once if it still hasn't worked after 10 minutes. If it never works, picks are exported on Tuesday as before
- The `State` tab gets a third column, `last_exported_week`, added automatically to existing tabs
- A transactions channel: every add, drop, waiver claim and completed trade in the ESPN league is posted within about a minute. Switch it on with `TRANSACTIONS_CHANNEL_ID`; the message text is configurable like the rest (the vars `TRANSACTION_*` in `.env.example`)
- The bot automatically reacts to each pick'em game with each team's emoji, so making a pick requires just one click/tap instead of manually finding the correct emoji

### Changed
- The Sunday reminder's default text says that picks lock at kickoff
- The Tuesday run only processes weeks that were locked; it no longer exports them again
- ESPN or Google hiccups during the pick lock are retried quietly instead of posting to the admin channel on every attempt
- The health check page returns an error (503) while the bot isn't connected to Discord, instead of always saying it's running. With Render's Health Check Path set to `/`, a bot that loses its connection gets restarted
- The bot logs in to Google once and reuses the connection, instead of individual logins for every spreadsheet action. If you replace `credentials.json`, restart the bot
- For Pick'em, weeks are scored from Tuesday 18:00, as soon as ESPN has marked every game final, and the next week's games are posted right after. Before, both waited until ESPN switched weeks on Wednesday morning. The week waits for delayed games
- The Super Bowl week's games are posted right after the conference championships, since the Pro Bowl week in between has nothing to pick
- A game still not final 60 hours after the week's last kickoff (postponed or canceled) no longer holds the week up: the week is scored without it, and the admin channel is told
- `!games` now posts the pick instructions and the same notice as the automated weekly job, with the week number

### Fixed
- An unplayed game (postponed or canceled) was scored as a 0-0 tie. It is now voided, so no-one gets points
- A Discord error while posting the week's games stopped the weekly posting until the bot restarted. It's now retried an hour later
- Any other unexpected error in the weekly scoring and posting (e.g. ESPN changing its data format) also stopped it silently until a restart. It's now logged, reported to the admin channel and retried an hour later, like the other scheduled tasks
- If the game channel couldn't be found, the week was still announced and marked as posted, without any games, and never retried. It's now retried every hour, and the admin channel is told once
- The Thursday game reminder could in some circumstance be skipped. The bot looked for Thursday's game on Wednesday morning, before ESPN had switched to the new week, found last week's game, and went back to sleep until Saturday. Reminders now ask ESPN for the games on that date
- Export and results read the pick'em players' Discord IDs without a time limit, freezing the bot while Google answered, and a Google error there wasn't reported as an export or results error. That read now works like every other spreadsheet call
- A failed Google login during the pick lock posted to the admin channel on every retry, instead of being retried quietly like other Google hiccups
- An inactive-player alert was marked as notified before the Discord message went out. In situations where Discord failed to send the message, these were never retried. It's now sent in the next check, 10 minutes later
- A `discord_ids.json` that was valid JSON but not `{...}` (e.g. a list), or that couldn't be read, stopped the injury warnings until the bot restarted. It's now treated like a broken file: warnings go to `@everyone` and the admin channel is told
- The weekly recap failed in weeks where a playoff team had a BYE (ESPN lists the bye as a matchup without an opponent). Byes are now left out of the recap, awards and preview
- A cog that failed to load at startup was only logged: the admin channel message was sent before the bot was connected, so it never arrived. Startup problems are now posted to the admin channel once the bot is online
- `!ppr` froze the whole bot while Google answered some of its spreadsheet calls. They now run in the background, and the list of tabs is fetched once instead of twice
- A Google hiccup while the bot started disabled `!ppr` until the next restart. The league spreadsheet is now opened the first time `!ppr` needs it
- If Discord failed partway through posting a week's games (or before the pick instructions), the rest was never posted. The next attempt now posts what's missing

### Removed
- `GAMES_POSTED_MESSAGE` has been removed, as `!games` now uses `WEEKLY_GAMES_POSTED_MESSAGE`

## [1.0.0] - 25-09-2026

The first public release. Before this, the bot ran privately for one league.

### Added
- Settings as environment variables, all documented in `.env.example`: channel IDs, `LEAGUE_TIMEZONE`, `FANTASY_FINAL_WEEK`, `GAME_NAME`, `LEAGUE_NAME`, the spreadsheet names (`PICKEM_SHEET_NAME`, `LEAGUE_SHEET_NAME`, `PPR_HISTORY_SHEET_NAME`) and the pick'em sheet labels (`WEEKLY_POINTS_SHEET_LABEL`, `SEASON_TOTAL_SHEET_LABEL`, `DRAW_SHEET_LABEL`)
- Every message the bot posts can be overridden with an environment variable, e.g. to translate it. `\n` in a value becomes a line break
- `PPR_MANAGERS` sets the manager tabs and team names for `!ppr`
- Custom commands from an optional `custom_commands.json` (see `custom_commands.example.json`)
- Team emoji: built-in Unicode defaults, or the server's own custom emoji when named after the team (e.g. `ne`)
- The keep-alive web server listens on the host's `PORT` (default `8080`)
- A usage hint for commands with a missing or invalid required argument (`COMMAND_USAGE_MESSAGE`)
- Type hints, checked by mypy in CI
- README: setup notes and a plain-language explanation of the PPR formula

### Changed
- Everything is in English. Commands have English names, and the Norwegian names still work as aliases
- Renamed `cogs/vestsk_tipping.py` to `cogs/pickem.py` (`VestskTipping` and `VestskError` to `Pickem` and `PickemError`), and `data/brukere.py` to `data/discord_ids.py`
- Game reminders are timed from the actual kickoff and kept out of quiet hours (22:00 to 08:00), in any timezone. The Sunday reminder goes out an hour before the first game
- Inactive-player warnings are kept out of quiet hours too
- The waiver reminder is only sent during the fantasy season
- The matchup digest is split into several messages when it's longer than Discord allows
- `!export` can be rerun: it updates the week's rows instead of adding them again
- The Pro Bowl is no longer posted as a game to pick
- Super Bowl picks are exported and scored automatically
- The admin channel is told once when inactive-player checks start failing, and once when they recover
- A restart late on a Tuesday no longer sends the Tuesday messages again
- `!ping` always replies "Pong! ✅"
- Pinned `espn_api`, `google-auth` and `aiohttp` in `requirements.txt`. CI runs Python 3.12
- Broad `except Exception` blocks narrowed to specific exceptions, except around the scheduler loops. `print()` replaced with logging
- Shorter comments and docstrings, and the pull request template is in English
- Test suite rewritten and extended; tests that couldn't fail were replaced

### Removed
- Hardcoded league data: team emoji IDs, manager and team names, the inside-joke commands and the league's sheet names
- `PING_MESSAGE` and `PPR_MANAGER_NAMES` (replaced by `PPR_MANAGERS`)
- `format_cell()` and the `gspread-formatting` dependency, and `ResponseError`
- `runtime.txt`, which Render doesn't read. On Render, set `PYTHON_VERSION` instead

### Fixed
- If Google Sheets failed during `!export` or `!results`, the week was still marked as done. The weekly processing now retries
- Rerunning `!results` counted the week's points twice, and a rematch from an earlier week was scored again
- `!results` run before `!export` overwrote another week's rows. It now reports an error
- `!export` on a new sheet with empty A1 and A2 overwrote the Discord ID row
- `!results` broke for leagues with more than 25 managers
- A new install started mid-season never posted any games
- The season-end digest went out a week early, repeated every Tuesday after that, and ranked teams by record instead of playoff result
- The digest "recapped" week 1 before it had been played
- A slow ESPN response froze the whole bot
- The season-end banner had the league's name and the year hardcoded
- `!ppr` always read the 2026 row. It now uses `ESPN_YEAR`
- `!ppr` locked out admins listed after a space in `ADMIN_IDS`
- A non-admin trying an admin command was reported to the admin channel as an error
- The bot kept running (and answering the health check) after failing to start
- Running locally with a `.env` file crashed at startup
- Several message examples in `.env.example` didn't match the real defaults, and some broke messages when copied
- The "credentials file not found" error repeated itself
- Saving state: a week value of `0` was discarded, and `.update()` passed its arguments in the wrong order for gspread 6
- Loading state couldn't tell "no state yet" from a failed load or corrupt data
- The season window had a wrong timezone offset (+00:53)
- Channel IDs were read as text instead of numbers, so no channel was found
- `get_league()` raised `TypeError` instead of `ValueError` when the ESPN settings were missing
- A pick'em sheet that can't be opened at startup (e.g. a wrong sheet name) is now reported in the admin channel and retried, instead of silently stopping the weekly game posts
- A reaction that isn't one of the game's two teams (e.g. 👍, or the wrong team) no longer replaces a player's pick on export
- Without `discord_ids.json` (or with a broken one), injury warnings stopped completely. They now go out as one general `@everyone` message

[Unreleased]: https://github.com/AnBasement/QuarterBot/compare/v1.7.0...HEAD
[1.7.0]: https://github.com/AnBasement/QuarterBot/compare/v1.6.1...v1.7.0
[1.6.1]: https://github.com/AnBasement/QuarterBot/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/AnBasement/QuarterBot/compare/v1.5.1...v1.6.0
[1.5.1]: https://github.com/AnBasement/QuarterBot/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/AnBasement/QuarterBot/releases/tag/v1.5.0