"""Tests for dance_run: Dance-Run recordings become rows, other files are left alone.

dance_run_fake.fit is made up (tools/dance-run/test_session.py in mermin-wrist): a free
session of 40 s, second 12 missing, a wrong tap at 8 s, one at 30 s taken back at 32 s.
"""

import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

import dance_run
import surreal_store
from conftest import rows

FAKE = Path(__file__).parent / "dance_run_fake.fit"
START = datetime(2021, 9, 8, 1, 46, 40, tzinfo=timezone.utc)


def test_session_row():
    session = dance_run.read(FAKE)[0]
    assert (session["measurement"], session["time"], session["tags"]) == ("DanceRunSession", START, {"Kind": "free"})
    want = {"RunningSeconds": 26, "TotalSeconds": 41, "Bursts": 1, "Steps": 80, "Calories": 7, "SecondsStored": 39,
            "WrongTaps": 1, "AverageHeartRate": 120, "BatteryUsedPercent": 0.4}
    assert {k: session["fields"][k] for k in want} == want


def test_second_rows():
    seconds = {round((p["time"] - START).total_seconds()): p["fields"] for p in dance_run.read(FAKE)[1:]}
    assert sorted(set(range(40)) - set(seconds)) == [12]
    assert {s: f["Tap"] for s, f in seconds.items() if f["Tap"]} == {8: "wrong", 30: "wrong", 32: "undo"}
    assert seconds[5]["Shake"] > 0.2 and seconds[39]["Shake"] == 0
    assert (seconds[39]["Steps"], seconds[39]["Order"], seconds[39]["Running"]) == (78, "free", True)


def test_other_activities_give_nothing():
    assert dance_run.points([{"heart_rate": 120, "timestamp": START}], {"start_time": START}) == []


def test_import_new_reads_each_file_once_and_survives_a_broken_one(tmp_path):
    shutil.copy(FAKE, tmp_path / "20210908T014640UTC-indoor_cardio.fit")
    (tmp_path / "broken.fit").write_bytes(b"not a fit file")
    seen = {}
    assert dance_run.import_new([tmp_path], seen, dry_run=True) == 1
    assert dance_run.import_new([tmp_path], seen, dry_run=True) == 0


def test_a_refused_write_is_tried_again(tmp_path, monkeypatch):
    shutil.copy(FAKE, tmp_path / "dance.fit")

    def refuse(_):
        raise surreal_store.SurrealStoreError("down")
    monkeypatch.setattr(surreal_store, "write_points", refuse)
    seen = {}
    with pytest.raises(surreal_store.SurrealStoreError):
        dance_run.import_new([tmp_path], seen)
    assert seen == {}
    monkeypatch.setattr(surreal_store, "write_points", len)
    assert dance_run.import_new([tmp_path], seen) == 1


def test_importing_both_copies_gives_the_same_rows(store, root_db, tmp_path):  # pylint: disable=unused-argument
    db, _ = root_db
    for name in ("cable.fit", "garmin-connect.fit"):
        shutil.copy(FAKE, tmp_path / name)
        os.utime(tmp_path / name)
    assert dance_run.import_new([tmp_path], {}) == 2
    assert rows(db, "SELECT count() FROM DanceRunSession GROUP ALL;") == [{"count": 1}]
    assert rows(db, "SELECT count() FROM DanceRunSecond GROUP ALL;") == [{"count": 39}]
    day = rows(db, "SELECT * FROM DanceRunSecond:[d'2021-09-08T01:46:40Z']..[d'2021-09-08T01:46:50Z'];")
    assert len(day) == 10 and day[8]["Tap"] == "wrong"
