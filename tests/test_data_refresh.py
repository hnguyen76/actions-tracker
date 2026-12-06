import json
import re

import pandas as pd

from actions_tracker.build_site import build_site


def test_refresh_assets_only_change_when_public_data_changes(tmp_path):
    output = tmp_path / "site"
    tables = {
        "Upcoming": pd.DataFrame([{"game_id": 1}]),
        "Research_Journal": pd.DataFrame([{"title": "private research secret"}]),
        "Pregame_Snapshots": pd.DataFrame([{"game_id": 1, "snapshot_json": "{}"}]),
    }
    path = build_site(tables, [], output, None, "2026-12-06T12:00:00Z")
    embedded = json.loads(re.search(r"const DATA = (.*?);\n", path.read_text(), re.S).group(1))
    first = json.loads((output / "data-version.json").read_text())
    snapshot = json.loads((output / "snapshot-data.json").read_text())
    assert snapshot == embedded
    assert first["data_version"] == snapshot["data_version"]
    assert first["generated_at"] == snapshot["generated_at"]
    assert re.fullmatch(r"[0-9a-f]{10}", first["site_version"])
    assert "Research_Journal" not in snapshot["tables"]
    assert "private research secret" not in (output / "snapshot-data.json").read_text()
    assert snapshot["table_files"]["Pregame_Snapshots"]

    build_site(tables, [], output, None, "2026-12-06T12:05:00Z")
    assert json.loads((output / "data-version.json").read_text())["data_version"] == first["data_version"]
    tables["Upcoming"] = pd.DataFrame([{"game_id": 2}])
    build_site(tables, [], output, None, "2026-12-06T12:10:00Z")
    assert json.loads((output / "data-version.json").read_text())["data_version"] != first["data_version"]
