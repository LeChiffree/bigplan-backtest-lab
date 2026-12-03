#!/usr/bin/env python3
"""Build a compact per-symbol 1m cache for the BigPlan 1m execution run.

Source : D:/1mDataBinance/1m/<SYMBOL>/<SYMBOL>-1m-YYYY-MM.{parquet,csv}
Target : D:/1mDataBinance/m1cache/<SYMBOL>.bin

Format (little endian):
    uint32 magic = 0x4D314F33
    uint32 n
    float64 t[n]
    float32 o[n], h[n], l[n], c[n]
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.csv as pc
import pyarrow.parquet as pq

ROOT = Path("D:/1mDataBinance/1m")
CACHE = Path("D:/1mDataBinance/m1cache")
UNIVERSE = Path("D:/BigPlan/out/universe.json")
MAGIC = 0x4D314F33
START = int(datetime(2022, 8, 1, tzinfo=timezone.utc).timestamp() * 1000)
END = int(datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp() * 1000)
FIELDS = ["open_time", "open", "high", "low", "close"]
CSV_TYPES = {
    "open_time": pa.int64(),
    "open": pa.float64(),
    "high": pa.float64(),
    "low": pa.float64(),
    "close": pa.float64(),
}
SCHEMA = pa.schema([(name, CSV_TYPES[name]) for name in FIELDS])


def load(symbol: str) -> tuple[np.ndarray, list[str]]:
    folder = ROOT / symbol
    prefix = symbol + "-1m-"
    chosen: dict[str, Path] = {}
    errors: list[str] = []
    for path in folder.glob(prefix + "*"):
        if path.suffix not in (".parquet", ".csv"):
            continue
        stamp = path.stem[len(prefix):]
        if not "2022-08" <= stamp[:7] <= "2026-08":
            continue
        old = chosen.get(stamp)
        if old is None or (path.suffix == ".parquet" and old.suffix != ".parquet"):
            chosen[stamp] = path

    tables = []
    for stamp in sorted(chosen):
        path = chosen[stamp]
        try:
            if path.suffix == ".parquet":
                tables.append(pq.read_table(path.as_posix(), columns=FIELDS).cast(SCHEMA))
            else:
                tables.append(
                    pc.read_csv(
                        path.as_posix(),
                        convert_options=pc.ConvertOptions(
                            include_columns=FIELDS, column_types=CSV_TYPES
                        ),
                    ).cast(SCHEMA)
                )
        except (OSError, ValueError, TypeError, KeyError) as err:
            errors.append(f"{path.name}: {err}")

    if not tables:
        return np.empty((0, 5)), errors
    table = pa.concat_tables(tables, promote_options="default")
    cols = [table[c].to_numpy(zero_copy_only=False) for c in FIELDS]
    arr = np.column_stack(cols).astype("float64", copy=False)
    t = arr[:, 0]
    valid = (t >= START) & (t < END) & (t % 60000 == 0)
    valid &= np.isfinite(arr[:, 1:]).all(axis=1) & (arr[:, 1:] > 0).all(axis=1)
    arr = arr[valid]
    if len(arr) > 1 and not (np.diff(arr[:, 0]) > 0).all():
        arr = arr[np.argsort(arr[:, 0], kind="stable")]
        arr = arr[np.r_[True, np.diff(arr[:, 0]) > 0]]
    return arr, errors


def build(symbol: str) -> dict:
    out = CACHE / (symbol + ".bin")
    if out.exists() and out.stat().st_size > 32:
        return {"symbol": symbol, "skipped": True, "count": (out.stat().st_size - 8) // 24}
    t0 = time.time()
    arr, errors = load(symbol)
    if len(arr) == 0:
        return {"symbol": symbol, "error": "no bars", "notes": errors[:3]}
    tmp = out.with_suffix(".bin.tmp")
    with tmp.open("wb") as fh:
        fh.write(struct.pack("<II", MAGIC, len(arr)))
        fh.write(np.ascontiguousarray(arr[:, 0], dtype="<f8").tobytes())
        for col in range(1, 5):
            fh.write(np.ascontiguousarray(arr[:, col], dtype="<f4").tobytes())
    os.replace(tmp, out)
    return {
        "symbol": symbol,
        "count": int(len(arr)),
        "first": int(arr[0, 0]),
        "last": int(arr[-1, 0]),
        "seconds": round(time.time() - t0, 2),
        "notes": errors[:3],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--symbols", nargs="*")
    args = ap.parse_args()

    if args.symbols:
        symbols = args.symbols
    else:
        data = json.loads(UNIVERSE.read_text(encoding="utf-8"))
        symbols = list(data["symbols"])
    if args.limit:
        symbols = symbols[: args.limit]
    CACHE.mkdir(parents=True, exist_ok=True)

    from concurrent.futures import ProcessPoolExecutor, as_completed

    done = 0
    total = len(symbols)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(build, s): s for s in symbols}
        for fut in as_completed(futures):
            sym = futures[fut]
            try:
                r = fut.result()
            except Exception as err:  # noqa: BLE001
                r = {"symbol": sym, "error": str(err)}
            done += 1
            if "error" in r:
                print(json.dumps(r, ensure_ascii=False), flush=True)
            elif done % 10 == 0 or done == total:
                print(
                    f"[{done}/{total}] {sym} {r.get('count', 0):,} bars "
                    f"({time.time() - t0:.0f}s)",
                    flush=True,
                )
    print(f"done {total} symbols in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
