"""Dance-Run recordings -> SurrealDB.

Dance-Run is Arnar's own watch app (ArnarValur/mermin-wrist, apps/dance-run). Its
activities reach Garmin Connect as indoor cardio, so garmin_fetch.py already keeps
their FIT files. What Garmin does not know is inside them as developer fields: when
the feet were going, bursts, breaks, "wrong" taps. This reads those files and writes

    DanceRunSession:[start]   one row per dance
    DanceRunSecond:[time]     one row per second of the dance

Row IDs depend only on the recording, so the copy from the USB cable and the copy
from Garmin Connect give the same rows, and running it again changes nothing. The raw
motion stays in the FIT file, only its strength per second ("Shake") goes in here.

    python garmin_grafana/dance_run.py [--dry-run] [--every SECONDS] [file.fit or folder ...]

Without a path it reads FIT_FILE_STORAGE_LOCATION. Files that are not Dance-Run are
skipped. With --every it keeps running and picks up new or changed files. SurrealDB settings are the same as for garmin_fetch.py.
"""

import argparse
import logging
import math
import os
import statistics
import sys
import time
from datetime import timedelta, timezone
from pathlib import Path

from fitparse import FitFile
from fitparse.utils import FitParseError

import surreal_store

FREE = 100
ORDERS = {0: "get ready", 1: "run", 2: "fun steps", 3: "walk", 4: "fold laundry",
          5: "carry + step", 6: "sofa", 7: "freestyle", FREE: "free"}

# FIT session field written by the watch app -> field in DanceRunSession
TOTALS = {
    "running_time": "RunningSeconds",
    "total_time": "TotalSeconds",
    "bursts": "Bursts",
    "longest_burst": "LongestBurstSeconds",
    "breaks": "Breaks",
    "steps": "Steps",
    "total_calories": "Calories",
    "lost_seconds": "LostSeconds",
    "asleep_seconds": "ScreenAsleepSeconds",
    "slowest_work": "SlowestWorkMs",
    "game_version": "GameVersion",
}


def _shake(record):
    """How hard the wrist shook in one second: spread of the acceleration, in g."""
    axes = [record.get(name) for name in ("acc_x", "acc_y", "acc_z")]
    if not all(isinstance(axis, (tuple, list)) for axis in axes):
        return None
    size = [math.sqrt(x * x + y * y + z * z) / 1000 for x, y, z in zip(*axes)
            if None not in (x, y, z)]
    return round(statistics.pstdev(size), 4) if size else None


def points(records, session):
    """Map the messages of one recording to points. Empty when it is not Dance-Run.

    Args:
        records: the FIT record messages as dicts.
        session: the FIT session message as a dict.

    Returns:
        Points in the shape surreal_store.write_points() takes.
    """
    seconds = {r["seq"]: r for r in records if r.get("acc_x") and r.get("seq") is not None}
    start = session.get("start_time")
    if not seconds or start is None:
        return []
    start = start.replace(tzinfo=timezone.utc)
    kind = "free" if any(r.get("step_id") == FREE for r in seconds.values()) else "teach"
    out, taps, pulse, marks = [], 0, [], 0
    for seq, record in sorted(seconds.items()):
        percent, running = record.get("guess") or (None, None)
        heart = record.get("heart_rate") or record.get("heart") or None
        if heart:
            pulse.append(heart)
        # A second tap takes the first one back, so the count can also go down.
        now = record.get("marks") or 0
        tap = "wrong" if now > marks else "undo" if now < marks else None
        marks = now
        out.append({
            "measurement": "DanceRunSecond",
            "time": start + timedelta(seconds=seq),
            "tags": {"Kind": kind},
            "fields": {
                "Running": None if running is None else bool(running),
                "Percent": percent,
                "Shake": _shake(record),
                "HeartRate": heart,
                "Steps": record.get("steps_now"),
                "Order": ORDERS.get(record.get("step_id")),
                "Tap": tap,
            },
        })
    taps = marks
    totals = {ours: session.get(theirs) for theirs, ours in TOTALS.items()}
    battery = session.get("battery_used")
    out.insert(0, {
        "measurement": "DanceRunSession",
        "time": start,
        "tags": {"Kind": kind},
        "fields": {
            **totals,
            "SecondsStored": len(seconds),
            "WrongTaps": taps,
            "AverageHeartRate": round(statistics.mean(pulse), 1) if pulse else None,
            "MaxHeartRate": max(pulse) if pulse else None,
            "BatteryUsedPercent": None if battery is None else battery / 10,
        },
    })
    return out


def read(path):
    """Points of one FIT file, or [] when it is not a Dance-Run recording."""
    fit = FitFile(str(path))
    fit.parse()
    records = [m.get_values() for m in fit.get_messages("record")]
    sessions = [m.get_values() for m in fit.get_messages("session")]
    return points(records, sessions[0]) if sessions else []


def files(paths):
    """The FIT files behind a mix of files and folders, oldest name first."""
    for path in map(Path, paths):
        yield from sorted(path.glob("*.fit")) if path.is_dir() else [path]


def import_new(paths, seen, dry_run=False):
    """Import the recordings that are new or changed since the last call.

    Args:
        paths: files and folders to look in.
        seen: {path: modification time} of files that are done. Updated here.
        dry_run: only show what would be written.

    Returns:
        The number of dances found.

    Raises:
        surreal_store.SurrealStoreError: the database refused. That file is tried
            again next time.
    """
    dances = 0
    for path in files(paths):
        try:
            changed = path.stat().st_mtime
            if seen.get(path) == changed:
                continue
            found = read(path)
        except (FitParseError, OSError) as err:
            logging.warning("Skipped : %s: %s", path, err)
            continue
        if found:
            dances += 1
            facts = {k: v for k, v in found[0]["fields"].items() if v is not None}
            logging.info("Dance-Run : %s, %s, %s", path.name, found[0]["time"].isoformat(), facts)
            if not dry_run:
                surreal_store.write_points(found)
        seen[path] = changed
    return dances


def main(argv=None):
    """Run the import once, or for ever with --every."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("paths", nargs="*", default=[os.getenv(
        "FIT_FILE_STORAGE_LOCATION", os.path.join(os.path.expanduser("~"), "fit_filestore"))])
    parser.add_argument("--dry-run", action="store_true", help="show what would be written")
    parser.add_argument("--every", type=int, metavar="SECONDS", help="keep running, look for new files this often")
    args = parser.parse_args(argv)
    seen, connected = {}, args.dry_run
    while True:
        try:
            if not connected:
                surreal_store.connect()
                connected = True
            dances = import_new(args.paths, seen, args.dry_run)
            if dances or not args.every:
                logging.info("Dance-Run : %d dances", dances)
        except surreal_store.SurrealStoreError as err:
            if not args.every:
                raise
            logging.error("Dance-Run : %s. Trying again in %d s", err, args.every)
        if not args.every:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s", stream=sys.stdout)
    main()
