"""League-specific team codes printed on public split boards."""

from actions_tracker.media_ats import _team_code
from actions_tracker.player_rankings import NBA_CODES

_ALIASES = {
    "nba": {**NBA_CODES, "WSH": "WAS", "PHO": "PHX", "BRK": "BKN"},
    "ncaaf": {"NAV": "NAVY", "ARM": "ARMY", "IND": "IU"},
}


# Board spellings of a college team's place that ESPN writes differently ("Miami (FL)" is ESPN's "Miami").
_COLLEGE_PLACES = {"miami fl": "miami"}


def college_side_matches(label, game, side):
    """A board's college team label ("Miami (FL)", "Ole Miss") against one side of an ESPN fixture."""
    from actions_tracker.matching import normalize
    name = normalize(label)
    name = _COLLEGE_PLACES.get(name, name)
    if not name:
        return False
    known = {normalize(game.get(side + "_location")), normalize(game.get(side + "_name")),
             normalize(game.get(side + "_abbr"))} - {""}
    return name in known


def board_team_code(label, league):
    if league == "nba":
        code = str(label or "").upper().strip()
    else:
        code = _team_code(label, league)
    return _ALIASES.get(league, {}).get(code, code)
