# FPL Assistant

[![Tests](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml)
[![Page](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/page.yml/badge.svg)](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/page.yml)

I play Fantasy Premier League (FPL), and before each deadline I used to check injuries, fixtures, prices and rules in different places. This assistant does the checking. I can ask "Who should I sell this week?", and it looks at my real team, works out what every possible transfer is expected to give, and explains what it recommends.

**[Open the example page](https://kristofferm1996.github.io/fpl-assistant/)**. Nothing to install. Tap a player to see who should replace him, read real answers from Claude, and see who has the easiest matches. GitHub Actions updates it every morning.

[![The best line-up on a pitch with expected points for each player, and the best transfers beside it.](docs/page.png)](https://kristofferm1996.github.io/fpl-assistant/)

**Built with** Python, SQL (SQLite and Snowflake), the Claude API, MCP, vector search (RAG), HTML and JavaScript without frameworks, pytest and GitHub Actions.

```mermaid
flowchart LR
    fpl[FPL's public API] -->|update| db[(SQLite database)]
    db --> forecast[Forecast of points]
    forecast --> tools
    db --> tools[Seven read-only tools<br>Python and SQL]
    rules[The rules] -->|vector search| tools
    tools --> page[Web page<br>published daily by GitHub Actions]
    tools --> agent[Agent<br>Claude API]
    tools --> mcp[MCP server]
    agent --> me[Answer with the<br>checks it made]
    mcp --> apps[Claude Code and<br>other AI programs]
```

## Try it

You need Python 3.12 or newer. No FPL sign-in is needed, because everything comes from FPL's public pages.

```
git clone https://github.com/KristofferM1996/fpl-assistant.git
cd fpl-assistant
python -m pip install -r requirements.txt
python -m fpl update --team 123456
```

Replace 123456 with your own team number. It is in the address of your Points page: `fantasy.premierleague.com/entry/123456/event/18`. It is stored only on your PC. Without `--team`, everything except your own team works.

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

`python -m fpl page` makes the page above for your own team and opens it in the browser. It is saved only on your PC.

### From Claude Code

The folder has an `.mcp.json` file. Start `claude` in the folder, approve the server `fpl`, and ask about your team.

### From the command line

This uses the Claude API, which costs money per question. "Who should I sell this week?" used about 18,000 tokens in and 800 out, which is less than 0.10 US dollars.

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m fpl ask "Who should I sell this week?"
```

The program shows each check while Claude works, then the answer, the rules it used and the number of tokens. `python -m fpl chat` lets you ask more questions about the same thing, such as "And who should be captain?". Set `FPL_MODEL` to use another model than `claude-opus-5-6`.

![A question in the terminal. The assistant looks up two players and the rules, recommends Haaland as captain, and lists the rules it used.](docs/answer.png)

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

## How good is the forecast?

`python -m fpl backtest` goes back in time. For each gameweek it makes a forecast from the gameweeks before, and compares it with what happened. This is every gameweek from 4 to 17, with 2,846 forecasts for players who start regularly. Before gameweek 4 there are too few matches to forecast from.

| Method | Average miss in points | Right order (rank correlation) |
|---|---|---|
| **Forecast** | **2.41** | **0.26** |
| Average points this season | 2.50 | 0.20 |
| Average points in the last 5 matches | 2.55 | 0.21 |

The forecast was closer than the season average in 10 of the 14 gameweeks.

I chose the settings on gameweeks 6 to 11, so the strictest test is gameweeks 12 to 17, which I had not used. There the lead is smaller: 2.35 against 2.38 and 2.47. That could be chance. A single match is mostly luck, which is why the assistant is told to say what is uncertain, and that a small gain is no reason to use a transfer.

### Saved before each deadline

A test on old matches can always be suspected of being tuned to look good. So from gameweek 19, GitHub Actions saves the forecasts in [`record/forecasts.json`](record/forecasts.json) before each deadline, and scores them when FPL has checked the points. The Git history shows when each one was made.

## Does it pay to follow the crowd?

Millions of managers buy the same players every week. To find out whether that is wise, I needed every price, transfer and score from the whole season, so I built a small data warehouse in Snowflake.

```mermaid
flowchart LR
    fpl[FPL's public API] -->|files with JSON| stage[Stage in Snowflake]
    stage -->|COPY INTO| raw[(raw<br>exactly what FPL sent)]
    raw -->|SQL| season[(season<br>players, matches, gameweeks, prices)]
    season --> checks[Checks]
    season --> answers[Answers]
```

For each gameweek I took the 20 most bought and the 20 most sold players, and compared their points in the 3 gameweeks before the transfer with the 3 after it. There are 12,022 player matches from gameweeks 1 to 18 behind this.

| Players | Times | Points before | Points after | Did better than before |
|---|---|---|---|---|
| Most bought | 260 | 6.28 | **4.11** | 21% |
| Same form, but few bought them | 391 | 5.82 | 3.14 | 10% |
| Most sold | 260 | 2.69 | 2.87 | 48% |

**People buy after the best matches, and usually get less than they saw.** But the crowd is not wrong. The players it buys still did better than others in the same form. Part of the reason can be that few people buy a player who is injured or about to lose his place, so this does not prove that following the crowd is what helps. The query is in [`crowd.sql`](warehouse/sql/crowd.sql).

To run it you need a [Snowflake trial](https://signup.snowflake.com), which is free for 30 days. Run [`setup.sql`](warehouse/sql/setup.sql) there once with your own public key, and add a connection called `fpl` to [`connections.toml`](https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect#connecting-using-the-connections-toml-file). Then:

```
python -m pip install -r warehouse/requirements.txt
python -m warehouse load
python -m warehouse ask crowd
python -m warehouse ask prices
```

- **FPL's answers are kept as they came.** The tables are made from them with SQL, so a mistake in a query can be fixed without asking FPL again.
- **Nothing is counted twice.** Snowflake skips a file it has already loaded, and the newest answer counts when a match has been read several times.
- **Six checks run after every load**, such as two rows for the same match, or a match without a player. If one finds something, the load fails.
- **The program has its own user.** It signs in with a key instead of a password, can only use this database, and has a monthly limit on what it can spend.

The assistant itself does not need Snowflake. It uses the small database on your PC.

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

## Tests

```
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests use a made-up FPL with six clubs, so they need no key. They also hide any key or sign-in on your PC, so they can never cost money. The real Anthropic SDK runs against a made-up server, and the MCP tools are called through a real MCP client.

## Limits

- The numbers on the example page are updated every morning, but the answers from Claude were saved on 31 December 2026. The page does not ask Claude when you open it.
- The forecast does not know about news from today, new signings, or who takes the penalties. A player who has been injured for a while looks worse than he is.
- It suggests one transfer at a time, not two that only work together.
- Transfers you have already made for the next gameweek are not included, because FPL keeps them secret until the deadline.
- When a player changes club, his old matches no longer count for the old club, so its numbers become a little too low.
- My Snowflake account is a 30-day trial from 31 December 2026, so the warehouse is not updated after that. The code and the results stay here.
- The rules are my own summary for 2026/27. [FPL's rules](https://fantasy.premierleague.com/help/rules) are the ones that count.

This is a hobby project and is not connected to the Premier League. The code was written with AI coding agents.
