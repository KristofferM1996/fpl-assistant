"""python -m warehouse load, and python -m warehouse ask crowd"""

import argparse
import sys
from pathlib import Path

from fpl.api import FplApi, FplError
from warehouse.files import write_files

SQL = Path(__file__).parent / "sql"
FOLDER = Path(__file__).parent.parent / "data" / "warehouse"
QUESTIONS = ("crowd", "prices")


class LoadProblem(RuntimeError):
    """Something in Snowflake is not as it should be."""


def run_file(db, name: str) -> list:
    """Runs every statement in a file and returns the cursor of each."""
    return list(db.execute_string((SQL / f"{name}.sql").read_text(encoding="utf-8"), remove_comments=True))


def load(db, files: dict[str, Path]) -> str:
    """Files go to a stage in Snowflake first, and from there into tables."""
    run_file(db, "tables")
    for kind, path in files.items():
        db.cursor().execute(f"put 'file://{path.as_posix()}' @raw.files/{kind}/ auto_compress = false")
    run_file(db, "load")
    run_file(db, "season")
    check(db)
    [(players, matches, days)] = db.cursor().execute(
        "select (select count(*) from season.players), (select count(*) from season.matches),"
        " (select count(distinct day) from season.days)"
    )
    dates = "1 day" if days == 1 else f"{days:,} days"
    return f"Snowflake has {players:,} players, {matches:,} player matches and prices from {dates}."


def check(db) -> None:
    [answers] = run_file(db, "checks")
    found = [f"{problem} ({count})" for problem, count in answers if count]
    if found:
        raise LoadProblem("The data was loaded, but: " + ", ".join(found))


def ask(db, question: str) -> str:
    [answer] = run_file(db, question)
    names = [column[0].lower().replace("_", " ") for column in answer.description]
    rows = [["" if value is None else str(value) for value in row] for row in answer]
    widths = [max(len(r[i]) for r in [names, *rows]) for i in range(len(names))]
    return "\n".join("  ".join(v.ljust(w) for v, w in zip(row, widths, strict=True)).rstrip() for row in [names, *rows])


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m warehouse", description="FPL's whole season in Snowflake")
    commands = parser.add_subparsers(dest="command", required=True)
    loader = commands.add_parser("load", help="read FPL and load it into Snowflake")
    loader.add_argument("--only-prices", action="store_true", help="one quick request, without the matches")
    asker = commands.add_parser("ask", help="answer a question with SQL in Snowflake")
    asker.add_argument("question", choices=QUESTIONS)
    parser.add_argument("--connection", default="fpl", help="name in Snowflake's connections.toml (fpl)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    import snowflake.connector

    try:
        # Read FPL first, so that Snowflake does not wait and cost credits.
        files = write_files(FplApi(), FOLDER, not args.only_prices) if args.command == "load" else {}
        with snowflake.connector.connect(connection_name=args.connection, login_timeout=30) as db:
            print(load(db, files) if args.command == "load" else ask(db, args.question))
        return 0
    except (FplError, LoadProblem, snowflake.connector.Error) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
