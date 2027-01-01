# Details

The [README](../README.md) has the short version. This is for those who want to know how each part works and how it was tested.

- [Commands](#commands)
- [What the assistant can do](#what-the-assistant-can-do)
- [Choices worth explaining](#choices-worth-explaining)
- [Does it pay to follow the crowd?](#does-it-pay-to-follow-the-crowd)
- [How good is the forecast?](#how-good-is-the-forecast)
- [Does the assistant give more points?](#does-the-assistant-give-more-points)
- [How well does the rule search work?](#how-well-does-the-rule-search-work)
- [How good are the answers?](#how-good-are-the-answers)
- [Limits](#limits)

## Commands

### Without a language model

```
python -m fpl team
python -m fpl transfers
python -m fpl transfers --together 3
python -m fpl fixtures arsenal
python -m fpl rules "Do I get my old team back afterwards?"
```

The first rule search downloads a small language model (67 MB) that runs on your PC.

```
Arsenal

      match      attack  defence
GW19  IPS home        1        3
GW20  BRE home        2        3
GW21  HUL away        1        2
GW22  NEW home        5        2
GW23  MCI away        3        5

1 is easiest and 5 is hardest
```

The same match can be good for one player and bad for another. Newcastle at home is hard for Arsenal's forwards, but not for the defenders. FPL has one number for both.

`python -m fpl page` makes a page like the live one for your own team and opens it in the browser. It is saved only on your PC.

### From Claude Code

The folder has an `.mcp.json` file. Start `claude` in the folder, approve the server `fpl`, and ask about your team.

### From the command line

This uses the Claude API, which costs money per question. "Who should I sell this week?" used about 18,000 tokens in and 800 out, which is less than 0.10 US dollars.

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m fpl ask "Who should I sell this week?"
```

The program shows each check while Claude works, then the answer, the rules it used and the number of tokens. `python -m fpl chat` lets you ask more questions about the same thing, such as "And who should be captain?". Set `FPL_MODEL` to use another model than `claude-opus-5-6`.

![A question in the terminal. The assistant looks up two players and the rules, recommends Haaland as captain, and lists the rules it used.](answer.png)

This is a real answer from Claude Opus 5.6 on 31 December 2026.

## What the assistant can do

| Tool | What it gives |
|---|---|
| `get_my_team` | Squad, expected points, bench, captain, selling prices, bank, free transfers, chips and injuries |
| `get_players` | Numbers for up to six players, to compare them, and how far from the forecast the points usually are |
| `find_players` | The best available players in a position under a price |
| `get_fixtures` | The next matches for a club, and how hard they are |
| `suggest_transfers` | The best transfers for your team, how much they are expected to give, and if it is better to save the transfer |
| `plan_transfers` | The best two or more transfers to make together, with and without points deducted |
| `check_transfer` | If a transfer is allowed, and what it costs |
| `search_rules` | The rules that fit a question, with a source |

It cannot make a transfer or change your team.

## Choices worth explaining

- **Python does the arithmetic.** Language models are unreliable at sums and rules with exceptions. Free transfers, selling prices and the limit of three players per club are calculated in `team.py`. I compared the calculation of free transfers with my own season, and it explains every points deduction FPL gave me.
- **It never guesses a player.** Several players are called Wilson. The tool answers with their full names and clubs, and Claude has to choose or ask.
- **The forecast looks at chances, not goals.** Goals are partly luck. The program uses expected goals and assists, and adjusts for the opponent, home or away, and how much the player has played lately. Few matches count less, so one good day does not decide.
- **A player is only out for as long as FPL says.** FPL gives the chance of playing in the next gameweek. For the matches after that, the program uses the date in the news, such as "Suspended until 16 Jan". Without a date, an injured player is out and a suspended one is back after one match. A doubtful player gets back half of what he lacks each gameweek, which is a guess.
- **Transfers are judged by the line-up, not the player.** A goalkeeper who is worse in total can still be the best one to buy, if he is good in the gameweeks when the other one is not.
- **Several transfers are solved as one problem.** There are too many combinations to try. `plan.py` describes the rules as equations and lets SciPy find the best squad. A test compares the answer with trying every pair.
- **The database is opened read-only.** SQLite itself stops any change when the assistant is using it, so this does not depend on the prompt.
- **An update is all or nothing.** FPL closes for a while around each deadline. If that happens halfway, the old data stays as it was.
- **Finished gameweeks are only read once.** The first update reads every gameweek, and later ones only the current one.
- **Every match has its own row.** FPL adds the numbers together when a club plays twice in a gameweek, and does not say which club a player was at. For those players the program reads the match history of the player instead.
- **My team number is not sent to Claude**, only the squad.
- **One set of functions for both.** The agent and the MCP server use the same eight functions.

## Does it pay to follow the crowd?

FPL shows how many managers buy and sell each player, and what he scored. `python -m warehouse load` reads all of it, 12,022 player matches so far, and loads it into Snowflake as JSON. SQL makes the tables, and `python -m warehouse report` answers the question.

1. **Before and after.** [`crowd.sql`](../warehouse/sql/crowd.sql) takes the 20 most bought players in each gameweek and compares their points in the 3 gameweeks before with the 3 from the transfer on. They went from 6.28 to 4.11. The 20 most sold went from 2.69 to 2.87.
2. **Similar players.** A drop is expected after a very good run, whoever buys the player. [`twins.sql`](../warehouse/sql/twins.sql) therefore finds players in the same gameweek and position, with almost the same form and price, that few people bought or sold. 173 of the 260 buys had at least one. The popular ones got 4.16 points per gameweek and the similar ones 3.46.
3. **Luck.** Players in the same gameweek share luck, so I drew whole gameweeks at random 5,000 times. The lead was between 0.2 and 1.2 points in 95% of the draws. The 3-gameweek periods overlap, so the real range is probably a little wider.
4. **Other settings.** With only the 5 or 10 most bought, or with stricter limits for form and price, the lead was still between 0.6 and 0.9.

The similar players had 212 minutes in the 3 gameweeks and the popular ones 238, so part of the lead is playing time. This is one half season, and it shows what happened, not why.

### In Snowflake

- **FPL's answers are kept as they came** in the schema `raw`. The tables in `season` are made from them again on every load, so a mistake in a query can be fixed without asking FPL.
- **Nothing is counted twice.** Each file is removed when it has been loaded, and the newest answer counts when a match has been read several times.
- **[Checks](../warehouse/sql/checks.sql) run after every load**, such as two rows for the same match, or a match without a player. If one finds something, the load fails.
- **A gameweek without a match counts as 0 points**, since that is what the managers got. There were none up to gameweek 18.
- **The program has its own user.** It signs in with a key instead of a password, can only use this database, and has a monthly limit on what it can spend. See [`setup.sql`](../warehouse/sql/setup.sql).

To run it you need a [Snowflake trial](https://signup.snowflake.com). Run `setup.sql` there once with your own public key, and add a connection called `fpl` to [`connections.toml`](https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect#connecting-using-the-connections-toml-file). Then:

```
python -m pip install -r warehouse/requirements.txt
python -m warehouse load
python -m warehouse report
```

## How good is the forecast?

`python -m fpl backtest` goes back in time. For each gameweek it makes a forecast from the gameweeks before, and compares it with what happened. This is every gameweek from 4 to 18, with 3,051 forecasts for players who start regularly. Before gameweek 4 there are too few matches to forecast from.

| Method | Typical miss (RMSE) | Average miss | Right order (rank correlation) |
|---|---|---|---|
| **Forecast** | **3.09** | **2.42** | **0.25** |
| Average points this season | 3.25 | 2.50 | 0.20 |
| Average points in the last 5 matches | 3.31 | 2.56 | 0.20 |

**Why RMSE comes first.** At first I only looked at the average miss. That is the wrong main measure for *expected* points. Most players get 1 or 2 points and a few get 15, so the average miss rewards a method that guesses low for everyone. RMSE is lowest for the true average, which is what the forecast tries to find. The forecast is best on both.

**Does 4.6 mean 4.6?** I sorted the forecasts from lowest to highest, split them into 8 equal groups, and compared what was said with what the players got.

| | Lowest group | Middle (4th) | Highest group |
|---|---|---|---|
| **Forecast**: said, got | 2.1, 2.0 | 3.1, 3.1 | 4.6, 4.6 |
| Season average: said, got | 1.3, 2.2 | 2.9, 3.0 | 6.1, 4.0 |

The season average promises too much for players in form and too little for the others. This matters for transfers, because the gain is one expected number minus another.

**The strictest test.** I chose the settings on gameweeks 6 to 11. Gameweeks 12 to 18 had not been used. There the lead is smaller, 3.08 against 3.15, and the forecast was better in 6 of the 7 gameweeks. The highest group was expected to get 4.6 and got 4.5. When I drew whole gameweeks at random 3,000 times, the forecast stayed ahead in more than 95% of the draws.

A single match is mostly luck, which is why the assistant is told to say what is uncertain, and that a small gain is no reason to use a transfer.

### Saved before each deadline

A test on old matches can always be suspected of being tuned to look good. So from gameweek 19, GitHub Actions saves the forecasts in [`record/forecasts.json`](../record/forecasts.json) before each deadline, named by season and gameweek, and scores them when FPL has checked the points. The Git history shows when each one was made.

## Does the assistant give more points?

A better forecast is only useful if it gives a better team. So `python -m fpl simulate` plays the season again, one gameweek at a time, with only what was known before each deadline. There are 100 different squads, and every way of choosing transfers starts with the same ones. It counts the captain, the bench, automatic substitutions, prices and free transfers.

| Way to choose transfers | Points per gameweek, 4 to 18 | Lead of the assistant (95% range) | From gameweek 12 |
|---|---|---|---|
| **FPL Assistant** | **54.5** | | **53.4** |
| No transfers | 49.6 | +4.9 (+1.8 to +8.6) | 52.1 |
| Best season average | 52.6 | +1.9 (-1.5 to +5.4) | 56.9 |
| Best form in the last 5 | 51.9 | +2.6 (-0.3 to +5.7) | 53.7 |
| Most bought player | 55.3 | -0.8 (-4.9 to +3.2) | 57.7 |

**What it says.** The transfers are clearly better than none over the whole period. They are not clearly better than simple rules, and from gameweek 12 two of the three were ahead. The ranges are wide, because all squads share the same 15 gameweeks. I have not changed the forecast after seeing this, since a model that is adjusted until it wins has not shown anything.

**A possible reason** is that the crowd knows who is injured, and the forecast could not know that here: FPL does not say who was injured in earlier gameweeks. In real use the program does see the injuries.

**Is a saved transfer worth anything?** I tried different limits for how much a transfer must give, on gameweeks 4 to 11 with 200 squads. Anything from 0 to 3 points gave almost the same result, and 4 was worse. The program uses 2. Transfers that cost 4 points gave nothing extra.

**How likely is a transfer to succeed?** With a gain of 5 points over three gameweeks, the program says about 75%. I compared 117,000 random pairs of players in the same position. When it said 53, 63 and 76%, the better one got more points in 52, 63 and 74% of the cases.

## How well does the rule search work?

`python -m fpl evaluate` asks 30 questions the way players talk, such as "What does a hit cost?" and "How bad is getting sent off?".

| Method | Right rule first | Right rule in the top 4 |
|---|---|---|
| Keywords (BM25) | 57% | 73% |
| **Vectors** | **57%** | **87%** |
| Both combined | 63% | 73% |

Combining the two is often recommended. Here it was a little better at putting the right rule first, but worse at having it among the four that Claude gets to read. That is what matters, so the program uses vectors only. It still misses some slang, such as "defcon". Claude rewrites the question before it searches, and found the right rule for all four questions that the search alone missed.

The rules are short enough that all of them would fit in the prompt. I search them anyway to get a source for each answer, and because I wanted to learn and measure it.

## How good are the answers?

I asked Claude ten questions through the MCP server, about transfers, captains and rules, and checked the answers against the database and the rules. It stopped a transfer that would have given four players from one club, saw that a player was injured, and said that it did not know which TV channel shows a match.

`python -m fpl evaluate-answers` asks 10 rule questions, and 5 of them have no answer in the rules. Claude cited the right rule for the first five, and nothing for the others. Ten questions are too few to be sure, but the command makes it easy to check again after a change.

## Limits

- The numbers on the example page are updated several times a day, but the answers from Claude were saved before gameweek 20. The page does not ask Claude when you open it.
- The forecast does not know about news from today. Claude can see who takes the penalties, but the forecast does not use it, because FPL does not say who took them earlier, so it could not be tested. From gameweek 20 the takers are saved together with the forecasts, so that it can be tested later. A player who has been injured for a while looks worse than he is.
- A new signing has no forecast before he has played in the league, and the program says so. 41 players arrived after gameweek 3, and they got 0.2 points on average in each of their first three matches, so 0 is usually close. Few of them were expensive, so it says less about a big signing.
- It plans transfers for the next gameweek only, and not which ones to make in the gameweeks after that.
- Transfers you have already made for the next gameweek are not included, because FPL keeps them secret until the deadline.
- FPL gives teams new numbers every season, so the team has to be added again in August.
- My Snowflake account is a 30-day trial from 31 December 2026, so the warehouse is not updated after that. The code and the results stay here.
- The rules are my own summary for 2026/27. [FPL's rules](https://fantasy.premierleague.com/help/rules) are the ones that count.
