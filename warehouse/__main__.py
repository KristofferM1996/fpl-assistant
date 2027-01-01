"""python -m warehouse load, and python -m warehouse report"""

import argparse
import json
import sys
from pathlib import Path

from fpl.api import FplApi, FplError
from warehouse.files import write_files
from warehouse.report import make_report, show

SQL = Path(__file__).parent / "sql"
ROOT = Path(__file__).parent.parent
REPORT = ROOT / "record" / "crowd.json"  # shown on the page, which does not need Snowflake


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
    return f"Snowflake has {count_matches(db):,} player matches."


def check(db) -> None:
    [answers] = run_file(db, "checks")
    found = [f"{problem} ({count})" for problem, count in answers if count]
    if found:
        raise LoadProblem("The data was loaded, but: " + ", ".join(found))


def count_matches(db) -> int:
    [(count,)] = db.cursor().execute("select count(*) from season.matches")
    return count


def report(db, path: Path) -> str:
    crowd, twins, bandwagons = (list(run_file(db, name)[0]) for name in ("crowd", "twins", "bandwagons"))
    if not crowd or not twins:
        raise LoadProblem("There are too few gameweeks to compare yet. It takes six. Run: python -m warehouse load")
    result = make_report(crowd, twins, bandwagons, count_matches(db))
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return show(result)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m warehouse", description="FPL's whole season in Snowflake")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, explained in (
        ("load", "read FPL and load it into Snowflake"),
        ("report", "find out if it pays to follow the crowd, and save the answer for the page"),
    ):
        command = commands.add_parser(name, help=explained)
        command.add_argument("--connection", default="fpl", help="name in Snowflake's connections.toml (fpl)")
    args = parser.parse_args(arguments)
    sys.stdout.reconfigure(encoding="utf-8")

    import snowflake.connector

    try:
        # Read FPL first, so that Snowflake does not wait and cost credits.
        files = {}
        if args.command == "load":
            with FplApi() as api:
                files = write_files(api, ROOT / "data" / "warehouse")
        with snowflake.connector.connect(connection_name=args.connection, login_timeout=30) as db:
            print(load(db, files) if args.command == "load" else report(db, REPORT))
        return 0
    except (FplError, LoadProblem, snowflake.connector.Error) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
