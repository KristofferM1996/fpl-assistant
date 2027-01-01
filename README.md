# FPL Assistant

[![Tests](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/KristofferM1996/fpl-assistant/actions/workflows/tests.yml)

**Finds the best transfers for my Fantasy Premier League team, and lets me ask Claude why.**

It looks at my team before each deadline and works out what every legal transfer is expected to give.

## [Open the example page in your browser](https://kristofferm1996.github.io/fpl-assistant/)

[![The best line-up on a pitch with expected points for each player, and the best transfers beside it.](docs/page.png)](https://kristofferm1996.github.io/fpl-assistant/)

`Python` · `SQL` · `Snowflake` · `Claude API` · `MCP` · `RAG` · `JavaScript` · `GitHub Actions`

## What I found out

**Popular players disappoint.** The 20 most bought players averaged 6.3 points per gameweek before everyone bought them, and 4.1 after. It happened in all 13 gameweeks I could test. They still did better than similar players that few people bought.

[![Average points before and after, for each gameweek from 4 to 16. The points after are lower every time.](docs/crowd.png)](https://kristofferm1996.github.io/fpl-assistant/#crowd)

**Form overpromises, and my forecast does not.** The players with the best season averages had 6.1 points per match, and got 4.0 in the next one. The players my forecast liked best were expected to get 4.6, and got 4.5. It had a smaller typical miss than the season average in 14 of the 15 gameweeks from 4 to 18, though the lead is smaller in the gameweeks I had not used to choose the settings.

[![What was said and what the players got. My forecast follows the line for exactly right. The season average promises too much for the best players.](docs/forecast.png)](https://kristofferm1996.github.io/fpl-assistant/#test)

A single match is still mostly luck: the typical miss is 3.1 points, against 3.25 for the average. Each forecast is now saved in public before the deadline, so anyone can check it.

**Good forecasts are not enough to win.** I played gameweeks 4 to 18 again with 100 different squads. The assistant got 54.5 points per gameweek, and 49.6 without any transfers. But it was not clearly better than simple rules: buying the most popular player gave 55.3. From gameweek 12 on, which I had not used to choose the settings, two of the three simple rules did better. Half a season is too short to say which way is best.

**Simple search won.** Combining keywords and vectors is often recommended. On my 30 test questions about the rules, vectors alone had the right rule among the first four in 87% of the cases, and the combination in 73%.

How I tested [the crowd](docs/details.md#does-it-pay-to-follow-the-crowd), [the forecast](docs/details.md#how-good-is-the-forecast), [the transfers](docs/details.md#does-the-assistant-give-more-points) and [the search](docs/details.md#how-well-does-the-rule-search-work).

## How it works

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
| **Python** | Forecasts, every legal transfer, and the best ones to make together | [`forecast.py`](fpl/forecast.py), [`plan.py`](fpl/plan.py) |
| **SQL and Snowflake** | The analysis of 12,022 player matches | [`warehouse/`](warehouse) |
| **Claude API and MCP** | An agent that answers with the numbers and rules it looked up | [`agent.py`](fpl/agent.py), [`server.py`](fpl/server.py) |
| **RAG** | Finding the right rule, and showing it as a source | [`search.py`](fpl/search.py) |
| **GitHub Actions** | Tests on Windows and Linux, and a new page several times a day | [`workflows/`](.github/workflows) |
| **HTML and JavaScript** | The page, without frameworks | [`page.html`](fpl/page.html) |

## Try it

You need Python 3.12 or newer. Your team number is in the address of your Points page, and it stays on your PC.

```
git clone https://github.com/KristofferM1996/fpl-assistant.git
cd fpl-assistant
python -m pip install -r requirements.txt
python -m fpl update --team 123456
python -m fpl page
```

To ask Claude, start `claude` in the folder, or see [all the commands](docs/details.md#commands).

## Tests

```
python -m pip install -r requirements-dev.txt
python -m pytest
```

They need no keys and cost nothing.

## Limits

- It does not know today's news, and the forecast does not use who takes the penalties.
- It plans transfers for the next gameweek, and not which ones to make later.
- The answers from Claude on the live page are saved examples, and the Snowflake analysis stops at gameweek 18, when I made it.

[More about the limits](docs/details.md#limits)

The code was written with AI coding agents. [MIT licence](LICENSE). Not connected to the Premier League.
