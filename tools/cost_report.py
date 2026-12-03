#!/usr/bin/env python3
"""BigPlan maliyet raporu: komisyon, kayma ve funding ayrı ayrı.

Girdi : out/pro_bundle.json (veya BP_BUNDLE)
Çıktı : out/COST-RAPORU.csv ve konsol özeti
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(os.environ.get("BP_BUNDLE", ROOT / "out" / "pro_bundle.json"))
OUT = ROOT / "out" / "COST-RAPORU.csv"


def main() -> None:
    data = json.loads(BUNDLE.read_text(encoding="utf-8"))
    rows = []
    total = {"comm": 0.0, "slip": 0.0, "fund": 0.0, "n": 0}
    for st in data.get("states", []):
        agg = st.get("agg") or {}
        n = int(agg.get("n") or 0)
        costs = st.get("costs") or {}
        comm = float(costs.get("comm") or 0.0)
        slip = float(costs.get("slip") or 0.0)
        fund = float(costs.get("fund") or 0.0)
        total["comm"] += comm
        total["slip"] += slip
        total["fund"] += fund
        total["n"] += n
        rows.append({
            "key": st.get("key", ""),
            "strateji": st.get("title") or st.get("id", ""),
            "tf": st.get("tf", ""),
            "filtre": st.get("ad", ""),
            "islem": n,
            "komisyon": round(comm, 4),
            "kayma": round(slip, 4),
            "funding": round(fund, 4),
            "toplam": round(comm + slip + fund, 4),
            "islem_basi": round((comm + slip + fund) / n, 8) if n else 0.0,
            "net_getiri": round(float(st.get("totAvg") or 0.0) * 100, 4),
        })

    rows.sort(key=lambda r: (-r["islem"], r["key"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        writer.writeheader()
        writer.writerows(rows)

    n = total["n"]
    print(f"durum: {len(rows)} · işlem: {n:,}")
    print(f"komisyon: {total['comm']:.4f} · kayma: {total['slip']:.4f} · funding: {total['fund']:.4f}")
    if n:
        print(
            "işlem başına: "
            f"komisyon {total['comm'] / n:.6f} · kayma {total['slip'] / n:.6f} · "
            f"funding {total['fund'] / n:.6f} · toplam {(total['comm'] + total['slip'] + total['fund']) / n:.6f}"
        )
    print(f"yazıldı: {OUT}")


if __name__ == "__main__":
    main()
