"""Reproduce the UCI 247 protocol. All intraday clocks and vintages are simulated."""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from math import fsum, isfinite
from pathlib import Path

from audit import Forecast, Source, metrics

URL = "https://archive.ics.uci.edu/static/public/247/data.csv"
SHA256 = "a01d8921bd9bfa7bed330f2058279e7d587bb795007b612dc29dfea9905c2853"
HEADER = "date,ISE,ISE,SP,DAX,FTSE,NIKKEI,BOVESPA,EU,EM".split(",")
SERIES = ("ISE_TL", "ISE_USD", *HEADER[3:])
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
WARMUP = 400
MODELS = ("persistence", "mean22", "ewma94")
WINDOWS = {"persistence": 1, "mean22": 22}


@dataclass(frozen=True)
class Panel:
    dates: tuple[datetime, ...]
    values: dict[str, tuple[float, ...]]


def load(path: Path) -> Panel:
    """Pin the exact bytes before parsing. Preserve both ISE columns by position."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("UCI 247 SHA-256 mismatch. Supply the unmodified pinned CSV.")
    reader = csv.reader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("Unexpected UCI 247 header")
    dates = []
    columns = {name: [] for name in SERIES}
    for row in reader:
        if len(row) != len(HEADER):
            raise ValueError(f"Wrong field count on line {reader.line_num}")
        day, month, year = row[0].split("-")
        stamp = datetime(2000 + int(year), MONTHS.index(month) + 1, int(day),
                         20, tzinfo=timezone.utc)
        if dates and stamp <= dates[-1]:
            raise ValueError(f"Non-increasing UCI date on line {reader.line_num}")
        dates.append(stamp)
        for name, cell in zip(SERIES, row[1:], strict=True):
            proxy = (100 * float(cell)) ** 2
            if not isfinite(proxy):
                raise ValueError(f"Nonfinite {name} on line {reader.line_num}")
            columns[name].append(proxy)
    if (len(dates) != 536 or dates[0].date().isoformat() != "2009-01-05"
            or dates[-1].date().isoformat() != "2011-02-22"):
        raise ValueError("Unexpected UCI 247 coverage")
    return Panel(tuple(dates), {name: tuple(values) for name, values in columns.items()})


def keys_hash(keys: Iterable[tuple[str, datetime, datetime]]) -> str:
    """SHA-256 over sorted series, cutoff and target ISO triples with LF endings."""
    digest = hashlib.sha256()
    for series, cutoff, target in sorted(keys):
        digest.update(f"{series},{cutoff.isoformat()},{target.isoformat()}\n".encode())
    return digest.hexdigest()


def clean(panel: Panel) -> dict:
    """Use a single walk through each series for all three one-step forecasts."""
    pooled = {name: [] for name in MODELS}
    per_series = {}
    keys = []
    for series, values in panel.values.items():
        errors = {name: [] for name in MODELS}
        ewma = values[0]
        for t in range(1, len(values)):
            if t >= WARMUP:
                keys.append((series, panel.dates[t - 1].replace(hour=22), panel.dates[t]))
                errors["persistence"].append(values[t - 1] - values[t])
                errors["mean22"].append(fsum(values[t - 22:t]) / 22 - values[t])
                errors["ewma94"].append(ewma - values[t])
            ewma = 0.94 * ewma + 0.06 * values[t]
        per_series[series] = {model: metrics(err) for model, err in errors.items()}
        for model in MODELS:
            pooled[model].extend(errors[model])
    return {"n": len(keys), "keys_sha256": keys_hash(keys),
            "pooled": {model: metrics(err) for model, err in pooled.items()},
            "per_series": per_series}


def _issue(k: int) -> str | None:
    if k < 0:
        return None
    return {0: "future", 3: "late", 6: "revision"}.get(k % 10)


def replay(panel: Panel, model: str, *, inject: bool = True
           ) -> tuple[list[Source], list[Forecast], dict[str, str | None]]:
    """Log a consumer reading final values regardless of availability, plus shifts."""
    if model not in WINDOWS:
        raise ValueError("Replay model must be persistence or mean22")
    width = WINDOWS[model]
    sources, forecasts, expected = [], [], {}
    for series, values in panel.values.items():
        ids = [f"{series}-{stamp.date()}" for stamp in panel.dates]
        threshold = fsum(values[:WARMUP]) / WARMUP
        for i, stamp in enumerate(panel.dates):
            # Observation i is the newest historical input for target i + 1.
            issue = _issue(i + 1 - WARMUP) if inject and i + 1 < len(values) else None
            if issue == "revision":
                sources.append(Source(ids[i] + "-pre", series, stamp,
                                      stamp.replace(hour=21), values[i] / 2))
            release_hour = 23 if issue in ("late", "revision") else 21
            sources.append(Source(ids[i], series, stamp, stamp.replace(hour=release_hour),
                                  values[i]))
        for t in range(WARMUP, len(values)):
            issue = _issue(t - WARMUP) if inject else None
            used = ids[t - width:t]
            if issue == "future":
                used[-1] = ids[t]
            forecast_id = f"f-{ids[t]}"
            forecasts.append(Forecast(forecast_id, series, panel.dates[t - 1].replace(hour=22),
                                      panel.dates[t], values[t], threshold, tuple(used)))
            expected[forecast_id] = issue
    return sources, forecasts, expected
