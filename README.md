# FPL Assistant

[![Tests](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml)
[![Page](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/page.yml/badge.svg)](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/page.yml)

I play Fantasy Premier League. Before each deadline I want to know who to sell, and this program looks at my team, works out what every legal transfer is expected to give, and lets me ask Claude about it.

### [Try the live page](https://kristofferm1996.github.io/fpl-assistant/)

[![The best line-up on a pitch with expected points for each player, and the best transfers beside it.](docs/page.png)](https://kristofferm1996.github.io/fpl-assistant/)

## What I found out

**Popular players disappoint.** The 20 most bought players averaged 6.3 points per gameweek before everyone bought them, and 4.1 after. It happened in all 13 gameweeks I could test. They still did better than similar players that few people bought.

[![Average points before and after, for each gameweek from 4 to 16. The points after are lower every time.](docs/crowd.png)](https://kristofferm1996.github.io/fpl-assistant/#crowd)

**Form overpromises, and my forecast does not.** The players with the best season averages had 6.1 points per match, and got 4.0 in the next one. The players my forecast liked best were expected to get 4.6, and got 4.5. It had a smaller typical miss than the season average in 14 of the 15 gameweeks from 4 to 18, though the lead is smaller in the gameweeks I had not used to choose the settings.

[![What was said and what the players got. My forecast follows the line for exactly right. The season average promises too much for the best players.](docs/forecast.png)](https://kristofferm1996.github.io/fpl-assistant/#test)

A single match is still mostly luck: the typical miss is 3.1 points, against 3.25 for the average. Each forecast is now saved in public before the deadline, so anyone can check it.

**Simple search won.** Combining keywords and vectors is often recommended. On my 30 test questions about the rules, vectors alone had the right rule among the first four in 87% of the cases, and the combination in 73%.

How I tested [the crowd](docs/details.md#does-it-pay-to-follow-the-crowd), [the forecast](docs/details.md#how-good-is-the-forecast) and [the search](docs/details.md#how-well-does-the-rule-search-work).

## How it is built

```mermaid
flowchart LR
    fpl[FPL's public API] --> db[(SQLite<br>this week)]
    fpl --> sf[(Snowflake<br>whole season)]
    db --> tools[Forecast, transfers<br>and rule search]
    tools --> page[Live page]
    sf --> page
    tools --> claude[Claude<br>API and MCP]
```

| | Used for | Where |
|---|---|---|
| **Python** | Forecasts and every legal transfer | [`forecast.py`](fpl/forecast.py), [`tools.py`](fpl/tools.py) |
| **SQL and Snowflake** | The analysis of 12,022 player matches | [`warehouse/`](warehouse) |
| **Claude API and MCP** | An agent that answers with the numbers and rules it looked up | [`agent.py`](fpl/agent.py), [`server.py`](fpl/server.py) |
| **RAG** | Finding the right rule, and showing it as a source | [`search.py`](fpl/search.py) |
| **GitHub Actions** | Tests on Windows and Linux, and a new page every morning | [`workflows/`](.github/workflows) |
| **HTML and JavaScript** | The page, without frameworks | [`page.html`](fpl/page.html) |

## Try it with your own team

You need Python 3.12 or newer. Your team number is in the address of your Points page, and it stays on your PC.

```
git clone https://github.com/KristofferM1996/fpl-assistant.git
cd fpl-assistant
python -m pip install -r requirements.txt
python -m fpl update --team 123456
python -m fpl page
```

To ask Claude, start `claude` in the folder, or see [all the commands](docs/details.md#commands). Run the tests with `python -m pip install -r requirements-dev.txt` and `python -m pytest`. They need no keys and cost nothing.

## What it cannot do

- It does not know today's news or who takes the penalties.
- It suggests one transfer at a time.
- The answers from Claude on the live page are saved examples, and the Snowflake analysis stops at gameweek 18, when I made it.

[More about the limits](docs/details.md#limits)

This is a hobby project and is not connected to the Premier League. I used AI coding agents to write the code.
