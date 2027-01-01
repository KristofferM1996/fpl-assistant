import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import fpl
from fpl.api import FplApi, FplError
from fpl.database import DATABASE, query, sql, update
from fpl.tools import OLD, SAVED, ToolProblem, Tools

MANAGER = Path(__file__).parent.parent / "record" / "manager.json"  # shown on the page


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m fpl", description=fpl.__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("update", help="get new data from FPL")
    new.add_argument("--team", type=int, help="your team number, from the address of your Points page. Remembered.")
    commands.add_parser("team", help="show your team and the next fixtures")
    transfers = commands.add_parser("transfers", help="find the best transfers for your team")
    transfers.add_argument("--gameweeks", type=int, default=3, help="how far to look ahead (default 3)")
    transfers.add_argument("--together", type=int, metavar="N", help="find up to N transfers to make together")
    commands.add_parser("fixtures", help="show how hard the next matches are for a club").add_argument("club")
    commands.add_parser("rules", help="search the rules, without a language model").add_argument("question")
    commands.add_parser("ask", help="let Claude answer").add_argument("question")
    commands.add_parser("chat", help="ask Claude several questions in a row")
    page = commands.add_parser("page", help="show your team, the best transfers and the fixtures as a web page")
    page.add_argument("--example", metavar="FILE", help="write the page for the example team to this file instead")
    page.add_argument("--record", metavar="FILE", help="show the saved forecasts from this file on the example page")
    record = commands.add_parser("record", help="save the forecast before a deadline, and score it afterwards")
    record.add_argument("file", type=Path)
    commands.add_parser("backtest", help="test the forecast on gameweeks that have been played")
    commands.add_parser("simulate", help="play the season again with different ways of choosing transfers (2 minutes)")
    commands.add_parser("evaluate", help="measure how often the right rule is found")
    answers = commands.add_parser("evaluate-answers", help="let Claude answer rule questions (costs money)")
    answers.add_argument("--limit", type=int, default=5, help="questions of each kind (default 5)")
    commands.add_parser("serve", help="start the MCP server")
    return parser.parse_args()


def main() -> int:
    args = arguments()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        if args.command == "update":
            with FplApi() as api:
                print(update(DATABASE, api, args.team))
            return 0
        return run(args)
    except (FplError, ToolProblem) as error:
        print(error, file=sys.stderr)
        return 1


def run(args: argparse.Namespace) -> int:
    from fpl.documents import load

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    if args.command in ("team", "transfers", "fixtures", "page", "ask", "chat", "serve"):
        try:
            warn_if_old()
        except FplError as error:
            if args.command != "serve":
                raise
            print(error, file=sys.stderr)  # the server starts anyway, so that Claude can tell what is missing
    if args.command == "backtest":
        from fpl.backtest import report

        print(report(query(DATABASE, sql("history"))))
        return 0
    if args.command == "simulate":
        from fpl.manager import read_season, report

        print("Reading every match from FPL. This takes a minute.", file=sys.stderr)
        with FplApi() as api:
            season = read_season(api)
        print(report(season, SAVED, MANAGER, workers=min(8, os.cpu_count() or 1)))
        return 0
    tools = Tools(DATABASE, load())
    if args.command == "team":
        print(show_team(tools.get_my_team()))
    elif args.command == "page":
        from fpl.page import make_page

        print(f"Saved {make_page(tools, args.example, args.record)}")
    elif args.command == "record":
        from fpl.record import update_record

        print(update_record(tools, args.file))
    elif args.command == "transfers":
        if args.together:
            print(show_plans(tools.plan_transfers(args.gameweeks, args.together)))
        else:
            print(show_transfers(tools.suggest_transfers(args.gameweeks)))
    elif args.command == "fixtures":
        print(show_fixtures(tools.get_fixtures(args.club)))
    elif args.command == "rules":
        for section in tools.search_rules(args.question):
            print(f"{section.source}\n{section.text}\n")
    elif args.command == "evaluate":
        from fpl.evaluate import load_questions, report

        print(report(tools.rules, load_questions()["answerable"]))
    elif args.command == "serve":
        from fpl.server import make_server

        make_server(tools).run()
    else:
        return use_claude(args, tools)
    return 0


def warn_if_old() -> None:
    [row] = query(DATABASE, "SELECT value FROM facts WHERE name = 'updated'")
    if datetime.now(UTC) - datetime.fromisoformat(row["value"]) > OLD:
        print("The data is more than 6 hours old. Run: python -m fpl update", file=sys.stderr)


def show_team(team: dict) -> str:
    week = team["next_gameweek"]
    lines = [
        f"Gameweek {week}, deadline {team['next_deadline']}" if week else "The season is over",
        f"Bank {team['bank']:.1f}, free transfers {team['free_transfers_next_gameweek']}",
        "",
    ]
    for p in team["players"]:
        role = {"captain": " (C)", "vice-captain": " (V)"}.get(p["role"], "")
        fixture = p["next_fixtures"][0] if p["next_fixtures"] else "the season is over"
        lines.append(f"{p['place']:<8} {p['position']} {p['name'] + role:<22} {fixture}")
        if p["news"]:
            lines.append(f"{'':<13}{p['news']}")
    return "\n".join(lines)


def show_transfers(result: dict) -> str:
    if not result["suggestions"]:
        return "No transfer is expected to make the team better."
    lines = [
        f"Next {result['gameweeks']} gameweeks, {result['free_transfers']} free transfers",
        f"Expected points without a transfer: {result['expected_points_without_transfer']}",
        "",
        f"{'out':<18}{'in':<24}{'gain':>5}{'bank after':>12}",
    ]
    for s in result["suggestions"]:
        player = f"{s['in']} ({s['club']})"
        lines.append(f"{s['out']:<18}{player:<24}{s['gain']:>+5.1f}{s['bank_after']:>12.1f}")
    if result["points_deducted"]:
        lines += ["", "You have no free transfers, so each of these also costs 4 points."]
    return "\n".join([*lines, "", result["advice"], "This is a forecast, and single matches are mostly luck."])


def show_plans(result: dict) -> str:
    if not result["plans"]:
        return "No transfer is expected to make the team better."
    lines = [f"Next {result['gameweeks']} gameweeks, {result['free_transfers']} free transfers"]
    for plan in result["plans"]:
        cost = f" - {plan['points_deducted']} = {plan['net_gain']:+.1f}" if plan["points_deducted"] else ""
        lines += ["", f"{plan['transfers']}: {plan['gain']:+.1f}{cost} points, bank after {plan['bank_after']:.1f}"]
        lines += [f"   out  {', '.join(plan['out'])}", f"   in   {', '.join(plan['in'])}"]
    return "\n".join([*lines, "", result["advice"], "This is a forecast, and single matches are mostly luck."])


def show_fixtures(result: dict) -> str:
    lines = [result["club"], "", "      match      attack  defence"]
    for week in result["gameweeks"]:
        for m in week["matches"] or [{"opponent": "none", "venue": "", "attack": "", "defence": ""}]:
            attack, defence = (m[side] if m[side] is not None else "?" for side in ("attack", "defence"))
            lines.append(f"GW{week['gameweek']:<3} {m['opponent']} {m['venue']:<6} {attack:>6}  {defence:>7}")
    return "\n".join([*lines, "", "1 is easiest and 5 is hardest"])


def use_claude(args: argparse.Namespace, tools: Tools) -> int:
    import anthropic

    from fpl.agent import AgentError, Conversation, ask
    from fpl.evaluate import check_answers, load_questions

    try:
        if args.command == "evaluate-answers":
            print(check_answers(load_questions(), lambda question: ask(question, tools), args.limit))
            return 0
        talk = Conversation(tools, on_step=lambda step: print(f"> {step}", flush=True))
        if args.command == "chat":
            chat(talk)
        else:
            show_answer(talk.ask(args.question))
        return 0
    except AgentError as error:
        print(error, file=sys.stderr)
    except (anthropic.AuthenticationError, anthropic.CredentialsError):
        print("Claude did not accept the key or sign-in. See Commands in docs/details.md.", file=sys.stderr)
    except anthropic.APIError as error:
        print(explain(error), file=sys.stderr)
    except TypeError as error:  # what the SDK raises when this PC has no key or sign-in
        if "authentication" not in str(error):
            raise
        print("No key or sign-in for Claude on this PC. See Commands in docs/details.md.", file=sys.stderr)
    return 1


def explain(error) -> str:
    import anthropic

    if isinstance(error, anthropic.RateLimitError):
        return "Too many requests right now. Try again in a minute."
    if isinstance(error, anthropic.APIConnectionError):
        return "Could not reach Claude. Check the internet connection."
    return f"Claude answered with an error: {error.message}"


def show_answer(answer) -> None:
    print(f"\n{answer}\n\nTokens: {answer.input_tokens} in, {answer.output_tokens} out")


def chat(talk) -> None:
    import anthropic

    from fpl.agent import AgentError

    print("Ask about your team, players or the rules. Press Enter on an empty line to stop.")
    while question := read_question():
        try:
            show_answer(talk.ask(question))
        except AgentError as error:  # the conversation can go on
            print(error, file=sys.stderr)
        except anthropic.AuthenticationError:
            raise  # asking again does not help
        except anthropic.APIError as error:
            print(explain(error), file=sys.stderr)


def read_question() -> str:
    try:
        return input("\n? ").strip()
    except (EOFError, KeyboardInterrupt):
        return ""


if __name__ == "__main__":
    raise SystemExit(main())
