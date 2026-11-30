#!/usr/bin/env python3
"""Look for protests and strikes we may have missed, using GDELT's free daily event files.

  python3 tools/gdelt_check.py [--days 4] [--base 14] [-o gdelt_leads.md] [--cache DIR]

GDELT (gdeltproject.org) is an open index of world news: every day it publishes one file of machine-coded
events (data.gdeltproject.org/events/YYYYMMDD.export.CSV.zip, about 4 MB). Its use is free and unrestricted,
with a citation. This script downloads the last --base days, keeps only PROTEST events (CAMEO root code 14:
rallies, strikes and boycotts, blockades, riots) located in our 38 countries, and compares each recent day
with that country's usual level.

It lists RECENT DAYS WITH UNUSUALLY MANY PROTEST REPORTS THAT WE DO NOT HAVE AN EVENT FOR (within one day),
with the most-reported article links. These are LEADS, not facts:
- GDELT codes events by machine; it mixes up places, old news and metaphors ("protest" by a minister...).
- A lead only becomes an event after it is confirmed in a source we trust. Never cite GDELT or its links blindly.
It never changes data. Downloads go to a temporary folder (or --cache) and are not kept in the repo.
"""
import argparse, collections, csv, datetime as dt, io, json, os, statistics, subprocess, sys, tempfile, zipfile

URL = "https://data.gdeltproject.org/events/{d}.export.CSV.zip"
# our country code -> GDELT (FIPS 10-4) country code
FIPS = {"AL": "AL", "AT": "AU", "BA": "BK", "BE": "BE", "BG": "BU", "CH": "SZ", "CY": "CY", "CZ": "EZ", "DE": "GM",
        "DK": "DA", "EE": "EN", "ES": "SP", "FI": "FI", "FR": "FR", "GB": "UK", "GR": "GR", "HR": "HR", "HU": "HU",
        "IE": "EI", "IS": "IC", "IT": "IT", "LT": "LH", "LV": "LG", "MD": "MD", "ME": "MJ", "MK": "MK", "NL": "NL",
        "NO": "NO", "PL": "PL", "PT": "PO", "RO": "RO", "RS": "RI", "SE": "SW", "SI": "SI", "SK": "LO", "TR": "TU",
        "UA": "UP", "XK": "KV"}
BACK = {v: k for k, v in FIPS.items()}
KIND = {"140": "protest", "141": "rally", "142": "hunger strike", "143": "strike or boycott", "144": "blockade", "145": "riot"}
# column positions in GDELT 1.0 event files (58 tab-separated columns)
SQLDATE, CODE, ROOT, NARTICLES, GEO_TYPE, GEO_NAME, GEO_CC, URLCOL = 1, 26, 28, 33, 49, 50, 51, 57


def get(day, folder):
    path = os.path.join(folder, f"{day}.zip")
    if not os.path.exists(path):
        r = subprocess.run(["curl", "-s", "-f", "-m", "180", "-o", path, URL.format(d=day)])
        if r.returncode != 0:
            if os.path.exists(path): os.remove(path)
            return None
    try:
        z = zipfile.ZipFile(path)
        return io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8", errors="replace")
    except zipfile.BadZipFile:
        os.remove(path)
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/briefings.json")
    ap.add_argument("--days", type=int, default=4, help="recent days to check (the routine runs every 3 to 4 days)")
    ap.add_argument("--base", type=int, default=14, help="days used to learn each country's usual level")
    ap.add_argument("--ratio", type=float, default=2.5, help="flag a day at this many times the usual level...")
    ap.add_argument("--min", type=int, default=25, help="...and with at least this many protest articles")
    ap.add_argument("--cache", help="keep downloaded files here (default: a temporary folder)")
    ap.add_argument("-o", "--out")
    a = ap.parse_args()
    D = json.load(open(a.data, encoding="utf-8"))
    folder = a.cache or tempfile.mkdtemp(prefix="gdelt_")
    os.makedirs(folder, exist_ok=True)

    # newest published day: files appear the morning after, so start from yesterday and step back if missing
    today = dt.date.today()
    days, d = [], today - dt.timedelta(days=1)
    vol = collections.defaultdict(collections.Counter)          # country -> day -> articles
    links = collections.defaultdict(collections.Counter)        # (country, day) -> url -> articles
    kinds = collections.defaultdict(collections.Counter)        # (country, day) -> kind -> articles
    places = collections.defaultdict(collections.Counter)       # (country, day) -> place -> articles
    missing = []
    while len(days) < a.base and d > today - dt.timedelta(days=a.base + 5):
        f = get(d.strftime("%Y%m%d"), folder)
        if f is None:
            missing.append(d.isoformat()); d -= dt.timedelta(days=1); continue
        days.append(d.isoformat())
        lo = (d - dt.timedelta(days=2)).strftime("%Y%m%d")      # ignore events dated long before the file (old news)
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) < 58 or row[ROOT] != "14" or row[GEO_CC] not in BACK or row[SQLDATE] < lo:
                continue
            c, n = BACK[row[GEO_CC]], int(row[NARTICLES] or 1)
            day = f"{row[SQLDATE][:4]}-{row[SQLDATE][4:6]}-{row[SQLDATE][6:]}"
            vol[c][day] += n
            links[c, day][row[URLCOL]] += n
            kinds[c, day][KIND.get(row[CODE][:3], "protest")] += n
            if row[GEO_TYPE] in ("3", "4"): places[c, day][row[GEO_NAME].split(",")[0]] += n
        d -= dt.timedelta(days=1)
    if not days:
        print("No GDELT files could be downloaded.", file=sys.stderr); sys.exit(1)
    days.sort()
    recent = days[-a.days:]
    have = {c: {e["date"] for e in (D[c].get("events") or [])} for c in D}
    near = lambda c, day: any(abs((dt.date.fromisoformat(day) - dt.date.fromisoformat(x)).days) <= 1 for x in have.get(c, ()))

    out = [f"# GDELT leads · {today} · recent days {recent[0]} to {recent[-1]}", "",
           f"Protest reports per country and day from GDELT's daily event files ({len(days)} days read, usual level = median of the days before).",
           "Leads only: GDELT codes the news by machine. Confirm any national protest or strike in a trusted source before adding it; never cite GDELT.", ""]
    flagged, known = [], []
    for c in sorted(vol, key=lambda c: D[c]["country"]):
        base = [vol[c][x] for x in days if x not in recent]
        usual = statistics.median(base) if base else 0
        for day in recent:
            n = vol[c][day]
            if n < a.min or n < a.ratio * max(usual, 1):
                continue
            (known if near(c, day) else flagged).append((c, day, n, usual))
    if flagged:
        out += ["## Unusual protest coverage with no event on file", ""]
        for c, day, n, usual in sorted(flagged, key=lambda t: -t[2] / max(t[3], 1)):
            k = ", ".join(x for x, _ in kinds[c, day].most_common(2))
            p = ", ".join(x for x, _ in places[c, day].most_common(3))
            out.append(f"### {D[c]['country']} ({c}) · {day} · {n} articles, usually {usual:g} a day · {k}{' · ' + p if p else ''}")
            out += [f"- {u}" for u, _ in links[c, day].most_common(5)] + [""]
    else:
        out += ["No unusual protest coverage outside the events we already list.", ""]
    if known:
        out += ["## Spikes that match an event we already list (no action needed)", ""]
        out += [f"- {D[c]['country']} {day}: {n} articles, usually {usual:g}" for c, day, n, usual in known] + [""]
    if missing:
        out += [f"Files not available (yet): {', '.join(sorted(missing))}.", ""]
    text = "\n".join(out)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    else:
        print(text)
    print(f"{len(flagged)} lead(s), {len(known)} matched, {len(days)} days read", file=sys.stderr)


if __name__ == "__main__":
    main()
