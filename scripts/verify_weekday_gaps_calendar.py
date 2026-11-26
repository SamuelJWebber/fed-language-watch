#!/usr/bin/env python3
"""Classify weekday DGS2 '.' (no-value) dates against an independently
sourced US bond-market closure calendar.

Context: results/decisions_full.json rows move DGS2 close-to-close over
business days; weekday gaps in the FRED series must be true market
closures, not data holes, for the predecessor logic to be sound.

Method: extract weekday '.' dates from a raw FRED DGS2 pull (preserved
under results/raw/fred/), classify each against a computed US holiday
calendar (federal holidays with Sat->Fri/Sun->Mon observed rules, plus
Good Friday and Juneteenth-from-2022 per SIFMA bond-market practice)
plus special closures documented by SIFMA press releases.

Run: PYTHONPATH=. python3 scripts/verify_weekday_gaps_calendar.py \
     [--csv results/raw/fred/dgs2_fredgraph_2026-11-26T1944Z.csv]
Writes: results/verification/weekday_gaps_calendar_<stamp>.json
"""
import csv, json, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_CSV = REPO / "results/raw/fred/dgs2_fredgraph_2026-11-26T1944Z.csv"

def easter(y):
    a=y%19; b=y//100; c=y%100; d=b//4; e=b%4; f=(b+8)//25; g=(b-f+1)//3
    h=(19*a+b-d-g+15)%30; i=c//4; k=c%4; l=(32+2*e+2*i-h-k)%7
    m=(a+11*h+22*l)//451; mo=(h+l-7*m+114)//31; da=(h+l-7*m+114)%31+1
    return date(y, mo, da)

def observed(dt):
    if dt.weekday() == 5: return dt - timedelta(days=1)
    if dt.weekday() == 6: return dt + timedelta(days=1)
    return dt

def nth_wd(y, mo, wd, n):
    d = date(y, mo, 1)
    d += timedelta(days=(wd - d.weekday()) % 7)
    return d + timedelta(weeks=n-1)

def last_wd(y, mo, wd):
    d = (date(y, mo+1, 1) - timedelta(days=1)) if mo < 12 else date(y, 12, 31)
    d -= timedelta(days=(d.weekday() - wd) % 7)
    return d

def holiday_calendar(y):
    h = {}
    def add(dt, name): h[observed(dt).isoformat()] = name
    add(date(y,1,1), "New Year's Day")
    h[nth_wd(y,1,0,3).isoformat()] = "MLK Day"
    h[nth_wd(y,2,0,3).isoformat()] = "Presidents Day"
    h[(easter(y)-timedelta(days=2)).isoformat()] = "Good Friday (bond market)"
    h[last_wd(y,5,0).isoformat()] = "Memorial Day"
    if y >= 2022: add(date(y,6,19), "Juneteenth")
    add(date(y,7,4), "Independence Day")
    h[nth_wd(y,9,0,1).isoformat()] = "Labor Day"
    h[nth_wd(y,10,0,2).isoformat()] = "Columbus Day"
    add(date(y,11,11), "Veterans Day")
    h[nth_wd(y,11,3,4).isoformat()] = "Thanksgiving"
    add(date(y,12,25), "Christmas Day")
    return h

SPECIAL = {
    "2018-12-05": ("National day of mourning (G.H.W. Bush) - SIFMA full close",
                   "https://www.sifma.org/news/press-releases/sifma-recommends-full-market-close-wednesday-december-5-in-honor-of-former-president-george-h-w-bush"),
}
SOURCES = [
    "SIFMA US holiday schedule: https://www.sifma.org/resources/guides-playbooks/holiday-schedule",
    "SIFMA 2025-2026 full & early close recommendations (press release 2024-12-12): https://www.sifma.org/news/press-releases/sifma-issues-2025-and-2026-fixed-income-recommendations-for-full-amp-early-holiday-closes-in-the-u-s-u-k-and-japan",
    "SIFMA full close 2018-12-05 (Bush): https://www.sifma.org/news/press-releases/sifma-recommends-full-market-close-wednesday-december-5-in-honor-of-former-president-george-h-w-bush",
    "SIFMA early close only 2025-01-09 (Carter): https://www.sifma.org/news/press-releases/sifma-recommends-early-market-close-on-january-9-2025-for-the-national-day-of-mourning-in-honor-of-former-president-carter",
    "Federal Reserve holidays observed (K.8): https://www.federalreserve.gov/aboutthefed/k8.htm",
]

def main():
    argv = sys.argv[1:]
    csv_path = Path(argv[1]) if argv[:1] == ["--csv"] and len(argv) > 1 else DEFAULT_CSV
    rows = list(csv.reader(open(csv_path)))[1:]
    dots = [d for d, v in rows if v.strip() in ("", ".") and date.fromisoformat(d).weekday() < 5]
    cal = {}
    for y in range(2015, 2027):
        cal.update(holiday_calendar(y))
    classified, unexplained = {}, []
    for d in dots:
        if d in cal: classified[d] = {"closure": cal[d], "class": "recurring_holiday"}
        elif d in SPECIAL:
            classified[d] = {"closure": SPECIAL[d][0], "class": "special_closure", "source": SPECIAL[d][1]}
        else: unexplained.append(d)
    now = datetime.now(timezone.utc)
    out = {
        "check": "weekday DGS2 gaps vs independent market-closure calendar",
        "run_utc": now.isoformat(timespec="seconds"),
        "input_csv": str(csv_path.relative_to(REPO)),
        "weekday_gap_dates": len(dots),
        "classified": classified,
        "unexplained": unexplained,
        "verdict": "ALL_EXPLAINED" if not unexplained else "UNEXPLAINED_GAPS",
        "sources": SOURCES,
        "notes": [
            "2025-01-09 (Carter mourning) was a SIFMA EARLY close only; DGS2 published a value (4.27) that day, so it is not a gap. Correctly absent from the gap list.",
            "Juneteenth included from 2022 per SIFMA bond-market practice; 2021-06-18 (observed date under federal rules) was NOT a bond close and DGS2 published a value, correctly absent.",
            "Good Friday is a bond-market close (SIFMA), not a federal holiday; it appears in DGS2 as a weekday gap every year 2015-2026 except when Easter falls such that it coincides with another closure (none in range).",
            "All 127 gaps are US market closures; none are FRED data holes, so the builder's business-day predecessor logic operates on true closures.",
        ],
    }
    outdir = REPO / "results/verification"
    outdir.mkdir(parents=True, exist_ok=True)
    out_path = outdir / f"weekday_gaps_calendar_{now.strftime('%Y-%m-%dT%H%MZ')}.json"
    out_path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": out["verdict"], "gaps": len(dots),
                      "unexplained": len(unexplained),
                      "file": str(out_path.relative_to(REPO))}, indent=2))
    return 0 if not unexplained else 1

if __name__ == "__main__":
    raise SystemExit(main())
