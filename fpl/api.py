"""Reads the public Fantasy Premier League API. It needs no sign-in, and nothing is ever sent or changed."""

import time

import httpx2

BASE = "https://fantasy.premierleague.com/api/"
BUSY = (429, 502, 503, 504)  # FPL answers this when it is busy, and often works a moment later
WAITS = (1, 3)  # seconds before the second and third try


class FplError(RuntimeError):
    """FPL could not be reached, or answered with something else than data."""


class FplApi:
    def __init__(self, transport: httpx2.BaseTransport | None = None) -> None:
        # The transport tries again when the connection fails. Tests put a made-up FPL here.
        self.http = httpx2.Client(base_url=BASE, timeout=20, transport=transport or httpx2.HTTPTransport(retries=2))

    def __enter__(self) -> "FplApi":
        return self

    def __exit__(self, *error) -> None:
        self.http.close()

    def _get(self, path: str) -> dict | list:
        try:
            response = self.http.get(path)
            for wait in WAITS:
                if response.status_code not in BUSY:
                    break
                time.sleep(wait)
                response = self.http.get(path)
            response.raise_for_status()
            return response.json()
        except httpx2.HTTPStatusError as error:
            code = error.response.status_code
            if code == 404 and path.startswith("entry/"):
                raise FplError("FPL has no team with that number. It is in the address of your Points page.") from error
            hint = " FPL closes for a while around each deadline." if code == 503 else ""
            raise FplError(f"FPL answered {code} for {path}.{hint}") from error
        except (httpx2.HTTPError, ValueError) as error:
            raise FplError(f"Could not read {path} from FPL: {error}") from error

    def season(self) -> dict:
        return self._get("bootstrap-static/")

    def fixtures(self) -> list:
        return self._get("fixtures/")

    def gameweek(self, number: int) -> dict:
        return self._get(f"event/{number}/live/")

    def player_history(self, player: int) -> dict:
        return self._get(f"element-summary/{player}/")

    def team_history(self, team: int) -> dict:
        return self._get(f"entry/{team}/history/")

    def team_transfers(self, team: int) -> list:
        return self._get(f"entry/{team}/transfers/")

    def team_picks(self, team: int, gameweek: int) -> dict:
        return self._get(f"entry/{team}/event/{gameweek}/picks/")
