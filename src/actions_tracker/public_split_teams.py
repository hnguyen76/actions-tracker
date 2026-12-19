"""League-specific team codes printed on public split boards."""

from actions_tracker.media_ats import _team_code
from actions_tracker.player_rankings import NBA_CODES

_ALIASES = {
    "nba": {**NBA_CODES, "WSH": "WAS", "PHO": "PHX", "BRK": "BKN"},
    "ncaaf": {"NAV": "NAVY", "ARM": "ARMY", "IND": "IU"},
}


def board_team_code(label, league):
    if league == "nba":
        code = str(label or "").upper().strip()
    else:
        code = _team_code(label, league)
    return _ALIASES.get(league, {}).get(code, code)
