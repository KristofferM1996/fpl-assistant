# FPL Assistant

[![Tests](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml)

I play Fantasy Premier League (FPL), and before each deadline I used to check injuries, fixtures, prices and rules in different places. This assistant does the checking. I can ask "Who should I sell this week?", and it looks at my real team before it answers.

```mermaid
flowchart LR
    fpl[FPL's public API] -->|update| db[(SQLite database)]
    db --> tools[Six read-only tools<br>Python and SQL]
    rules[The rules] -->|vector search| tools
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
python -m fpl fixtures arsenal
python -m fpl rules "Do I get my old team back afterwards?"
```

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

### From Claude Code

The folder has an `.mcp.json` file. Start `claude` in the folder, approve the server `fpl`, and ask about your team.

### From the command line

This uses the Claude API, which costs money per question. "Who should I sell this week?" used about 37,000 tokens in and 2,000 out, which is less than 0.20 US dollars.

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m fpl ask "Who should I sell this week?"
```

The program prints every check Claude made, the answer, the rules it used and the number of tokens. Set `FPL_MODEL` to use another model than `claude-opus-5-6`.

## A real answer

> **Is Haaland or Thiago the better forward for the next three gameweeks?**

Claude Opus 5.6 looked up both players and answered (shortened):

> **Haaland is the better pick over the next three gameweeks, but not by much.**
>
> | | Haaland (15.9m) | Thiago (8.0m) |
> |---|---|---|
> | Points, last 5 | 39 | 33 |
> | xG, last 5 | 4.58 | 3.62 |
> | GW19 | TOT (H), difficulty 4 | CRY (H), difficulty 1 |
> | GW20 | LEE (A), difficulty 5 | ARS (A), difficulty 5 |
> | GW21 | NFO (H), difficulty 3 | BHA (H), difficulty 4 |
>
> **What is uncertain:** three matches is a small sample, and one goal could reverse this.

I asked Claude ten questions through the MCP server, about transfers, captains and rules, and checked the answers against the database and the rules. It stopped a transfer that would have given four players from one club, saw that a player was injured, and said that it did not know which TV channel shows a match.

## What the assistant can do

| Tool | What it gives |
|---|---|
| `get_my_team` | Squad, bench, captain, selling prices, bank, free transfers, chips and injuries |
| `get_players` | Numbers for up to six players, to compare them |
| `find_players` | The best available players in a position under a price |
| `get_fixtures` | The next matches for a club, and how hard they are |
| `check_transfer` | If a transfer is allowed, and what it costs |
| `search_rules` | The rules that fit a question, with a source |

It cannot make a transfer or change your team.

## Choices worth explaining

- **Python does the arithmetic.** Language models are unreliable at sums and rules with exceptions. Free transfers, selling prices and the limit of three players per club are calculated in `team.py`. I compared the calculation of free transfers with my own season, and it explains every points deduction FPL gave me.
- **It never guesses a player.** Several players are called Wilson. The tool answers with their full names and clubs, and Claude has to choose or ask.
- **The database is opened read-only.** SQLite itself stops any change when the assistant is using it, so this does not depend on the prompt.
- **An update is all or nothing.** FPL closes for a while around each deadline. If that happens halfway, the old data stays as it was.
- **Finished gameweeks are only read once.** The first update reads every gameweek, and later ones only the current one.
- **Double gameweeks are left out of the averages.** When a club plays twice in a gameweek, FPL adds the numbers together, so the program cannot tell which match they came from.
- **My team number is not sent to Claude**, only the squad.
- **One set of functions for both.** The agent and the MCP server use the same six functions.

## How well does the rule search work?

`python -m fpl evaluate` asks 30 questions the way players talk, such as "What does a hit cost?" and "How bad is getting sent off?".

| Method | Right rule first | Right rule in the top 4 |
|---|---|---|
| Keywords (BM25) | 43% | 67% |
| **Vectors** | **57%** | **87%** |
| Both combined | 57% | 73% |

Combining the two is often recommended, but here it was worse, so the program uses vectors only. It still misses some slang, such as "defcon". Claude rewrites the question before it searches, and found the right rule for all four questions that the search alone missed.

The rules are short enough that all of them would fit in the prompt. I search them anyway to get a source for each answer, and because I wanted to learn and measure it.

## Tests

```
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests use a made-up FPL with six clubs, so they need no internet connection to FPL and no key. The real Anthropic SDK runs against a made-up server, and the MCP tools are called through a real MCP client.

`python -m fpl evaluate-answers` lets Claude answer 10 rule questions, 5 of them without an answer in the rules, and checks the sources. On 31 December 2026, Claude Opus 5.6 cited the right rule for all five it could answer, and nothing for the other five.

## Limits

- It does not predict points. It shows what has happened and what the fixtures look like.
- Transfers you have already made for the next gameweek are not included, because FPL keeps them secret until the deadline.
- When a player changes club, his old matches no longer count for the old club, so its numbers become a little too low.
- The rules are my own summary for 2026/27. [FPL's rules](https://fantasy.premierleague.com/help/rules) are the ones that count.

This is a hobby project and is not connected to the Premier League. The code was written with AI coding agents.
