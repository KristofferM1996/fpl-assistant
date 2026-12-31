# Details

The [README](../README.md) has the short version. This is for those who want to know how each part works and how it was tested.

- [Commands](#commands)
- [What the assistant can do](#what-the-assistant-can-do)
- [Choices worth explaining](#choices-worth-explaining)
- [Does it pay to follow the crowd?](#does-it-pay-to-follow-the-crowd)
- [How good is the forecast?](#how-good-is-the-forecast)
- [How well does the rule search work?](#how-well-does-the-rule-search-work)
- [How good are the answers?](#how-good-are-the-answers)
- [Limits](#limits)

## Commands

### Without a language model

```
python -m fpl team
python -m fpl transfers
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
| `get_players` | Numbers for up to six players, to compare them |
| `find_players` | The best available players in a position under a price |
| `get_fixtures` | The next matches for a club, and how hard they are |
| `suggest_transfers` | The best transfers for your team, and how much they are expected to give |
| `check_transfer` | If a transfer is allowed, and what it costs |
| `search_rules` | The rules that fit a question, with a source |

It cannot make a transfer or change your team.

## Choices worth explaining

- **Python does the arithmetic.** Language models are unreliable at sums and rules with exceptions. Free transfers, selling prices and the limit of three players per club are calculated in `team.py`. I compared the calculation of free transfers with my own season, and it explains every points deduction FPL gave me.
- **It never guesses a player.** Several players are called Wilson. The tool answers with their full names and clubs, and Claude has to choose or ask.
- **The forecast looks at chances, not goals.** Goals are partly luck. The program uses expected goals and assists, and adjusts for the opponent, home or away, and how much the player has played lately. Few matches count less, so one good day does not decide.
- **The database is opened read-only.** SQLite itself stops any change when the assistant is using it, so this does not depend on the prompt.
- **An update is all or nothing.** FPL closes for a while around each deadline. If that happens halfway, the old data stays as it was.
- **Finished gameweeks are only read once.** The first update reads every gameweek, and later ones only the current one.
- **Double gameweeks are left out of the averages.** When a club plays twice in a gameweek, FPL adds the numbers together, so the program cannot tell which match they came from.
- **My team number is not sent to Claude**, only the squad.
- **One set of functions for both.** The agent and the MCP server use the same seven functions.

## Does it pay to follow the crowd?

FPL shows how many managers buy and sell each player, and what he scored. `python -m warehouse load` reads all of it, 12,022 player matches so far, and loads it into Snowflake as JSON. SQL makes the tables, and `python -m warehouse report` answers the question.

1. **Before and after.** [`crowd.sql`](../warehouse/sql/crowd.sql) takes the 20 most bought players in each gameweek and compares their points in the 3 gameweeks before with the 3 from the transfer on. They went from 6.28 to 4.11. The 20 most sold went from 2.69 to 2.87.
2. **Similar players.** A drop is expected after a very good run, whoever buys the player. [`twins.sql`](../warehouse/sql/twins.sql) therefore finds players in the same gameweek and position, with almost the same form and price, that few people bought or sold. 173 of the 260 buys had at least one. The popular ones got 4.16 points per gameweek and the similar ones 3.46.
3. **Luck.** Players in the same gameweek share luck, so I drew whole gameweeks at random 5,000 times. The lead was between 0.2 and 1.2 points in 95% of the draws. The 3-gameweek periods overlap, so the real range is probably a little wider.
4. **Other settings.** With only the 5 or 10 most bought, or with stricter limits for form and price, the lead was still between 0.6 and 0.9.

The similar players had 212 minutes in the 3 gameweeks and the popular ones 238, so part of the lead is playing time. This is one half season, and it shows what happened, not why.

### In Snowflake

- **FPL's answers are kept as they came** in the schema `raw`. The tables in `season` are made from them again on every load, so a mistake in a query can be fixed without asking FPL.
- **Nothing is counted twice.** Snowflake skips files it has already loaded, and the newest answer counts when a match has been read several times.
- **[Checks](../warehouse/sql/checks.sql) run after every load**, such as two rows for the same match, or a match without a player. If one finds something, the load fails.
- **The program has its own user.** It signs in with a key instead of a password, can only use this database, and has a monthly limit on what it can spend. See [`setup.sql`](../warehouse/sql/setup.sql).

To run it you need a [Snowflake trial](https://signup.snowflake.com). Run `setup.sql` there once with your own public key, and add a connection called `fpl` to [`connections.toml`](https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect#connecting-using-the-connections-toml-file). Then:

```
python -m pip install -r warehouse/requirements.txt
python -m warehouse load
python -m warehouse report
```

## How good is the forecast?

`python -m fpl backtest` goes back in time. For each gameweek it makes a forecast from the gameweeks before, and compares it with what happened. This is every gameweek from 4 to 18, with 3,050 forecasts for players who start regularly. Before gameweek 4 there are too few matches to forecast from.

| Method | Typical miss (RMSE) | Average miss | Right order (rank correlation) |
|---|---|---|---|
| **Forecast** | **3.10** | **2.42** | **0.25** |
| Average points this season | 3.25 | 2.51 | 0.20 |
| Average points in the last 5 matches | 3.31 | 2.56 | 0.20 |

**Why RMSE comes first.** At first I only looked at the average miss. That is the wrong main measure for *expected* points. Most players get 1 or 2 points and a few get 15, so the average miss rewards a method that guesses low for everyone. RMSE is lowest for the true average, which is what the forecast tries to find. The forecast is best on both.

**Does 4.6 mean 4.6?** I sorted the forecasts from lowest to highest, split them into 8 equal groups, and compared what was said with what the players got.

| | Lowest group | Middle (4th) | Highest group |
|---|---|---|---|
| **Forecast**: said, got | 2.1, 2.0 | 3.1, 3.1 | 4.6, 4.5 |
| Season average: said, got | 1.3, 2.1 | 2.9, 3.0 | 6.1, 4.0 |

The season average promises too much for players in form and too little for the others. This matters for transfers, because the gain is one expected number minus another.

**The strictest test.** I chose the settings on gameweeks 6 to 11. Gameweeks 12 to 18 had not been used. There the lead is smaller, 3.08 against 3.15, and the forecast was better in 6 of the 7 gameweeks. The highest group was expected to get 4.6 and got 4.5. When I drew whole gameweeks at random 3,000 times, the forecast stayed ahead in more than 95% of the draws.

A single match is mostly luck, which is why the assistant is told to say what is uncertain, and that a small gain is no reason to use a transfer.

### Saved before each deadline

A test on old matches can always be suspected of being tuned to look good. So from gameweek 19, GitHub Actions saves the forecasts in [`record/forecasts.json`](../record/forecasts.json) before each deadline, and scores them when FPL has checked the points. The Git history shows when each one was made.

## How well does the rule search work?

`python -m fpl evaluate` asks 30 questions the way players talk, such as "What does a hit cost?" and "How bad is getting sent off?".

| Method | Right rule first | Right rule in the top 4 |
|---|---|---|
| Keywords (BM25) | 43% | 67% |
| **Vectors** | **57%** | **87%** |
| Both combined | 57% | 73% |

Combining the two is often recommended, but here it was worse, so the program uses vectors only. It still misses some slang, such as "defcon". Claude rewrites the question before it searches, and found the right rule for all four questions that the search alone missed.

The rules are short enough that all of them would fit in the prompt. I search them anyway to get a source for each answer, and because I wanted to learn and measure it.

## How good are the answers?

I asked Claude ten questions through the MCP server, about transfers, captains and rules, and checked the answers against the database and the rules. It stopped a transfer that would have given four players from one club, saw that a player was injured, and said that it did not know which TV channel shows a match.

`python -m fpl evaluate-answers` asks 10 rule questions, and 5 of them have no answer in the rules. Claude cited the right rule for the first five, and nothing for the others. Ten questions are too few to be sure, but the command makes it easy to check again after a change.

## Limits

- The numbers on the example page are updated every morning, but the answers from Claude were saved on 31 December 2026. The page does not ask Claude when you open it.
- The forecast does not know about news from today, new signings, or who takes the penalties. A player who has been injured for a while looks worse than he is.
- It suggests one transfer at a time, not two that only work together.
- Transfers you have already made for the next gameweek are not included, because FPL keeps them secret until the deadline.
- When a player changes club, his old matches no longer count for the old club, so its numbers become a little too low.
- My Snowflake account is a 30-day trial from 31 December 2026, so the warehouse is not updated after that. The code and the results stay here.
- The rules are my own summary for 2026/27. [FPL's rules](https://fantasy.premierleague.com/help/rules) are the ones that count.
