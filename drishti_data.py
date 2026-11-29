#!/usr/bin/env python3
"""
Drishti data fetcher  (no installs needed, only Python)

Run:   python drishti_data.py 30      (fetch last 30 days; first test)
       python drishti_data.py 400     (full history, takes a while)
       python drishti_data.py 3       (daily update after market close, ~7 PM IST)
On Mac use python3 instead of python.

It makes a folder  docs/data  next to this file:
  stocks/     one CSV per NSE stock (date,open,high,low,close,volume)
  indices/    one CSV per NSE index
  participant_oi.csv   FII / DII / Pro / Client open interest, day by day
Already downloaded days are skipped, so you can run it again any time.
"""
import csv, json, os, re, sys, time, glob, urllib.request, urllib.error
from datetime import date, datetime, timedelta

BASE = "https://nsearchives.nseindia.com"
URLS = {
    "stocks": BASE + "/products/content/sec_bhavdata_full_{d}.csv",
    "indices": BASE + "/content/indices/ind_close_all_{d}.csv",
    "participant": BASE + "/content/nsccl/fao_participant_oi_{d}.csv",
}
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "docs", "data")
HDR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
OHLC = ["name", "date", "open", "high", "low", "close", "volume"]


def fetch(url):
    """Returns (status, text). status: 'ok', 'missing' (no file that day), 'blocked', 'error'."""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HDR)
            with urllib.request.urlopen(req, timeout=40) as r:
                return "ok", r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return "missing", ""
            if e.code in (401, 403):
                return "blocked", ""
        except Exception:
            pass
        time.sleep(2 * (attempt + 1))
    return "error", ""


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def iso(s):
    s = (s or "").strip()
    for f in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%B-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return None


def rows_from(text, first_col):
    """Skip any title lines, then read the table; strips spaces and quotes everywhere."""
    lines = text.lstrip("\ufeff").splitlines()
    start = 0
    for i, l in enumerate(lines):
        if l.strip().strip('"').lower().startswith(first_col):
            start = i
            break
    for r in csv.DictReader(lines[start:]):
        yield {(k or "").strip().strip('"'): (v or "").strip().strip('"') for k, v in r.items()}


def parse_stocks(text, day):
    out = []
    for r in rows_from(text, "symbol"):
        if r.get("SERIES") != "EQ":
            continue
        o, h, l, c, v = (num(r.get(k)) for k in ("OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY"))
        if None in (o, h, l, c):
            continue
        out.append([r["SYMBOL"], iso(r.get("DATE1")) or day, o, h, l, c, v or 0])
    return out


def parse_indices(text, day):
    out = []
    for r in rows_from(text, "index name"):
        o, h, l, c = (num(r.get(k)) for k in ("Open Index Value", "High Index Value", "Low Index Value", "Closing Index Value"))
        if None in (o, h, l, c):
            continue
        out.append([r["Index Name"], iso(r.get("Index Date")) or day, o, h, l, c, num(r.get("Volume")) or 0])
    return out


def parse_participant(text):
    return [r for r in rows_from(text, "client type") if r.get("Client Type")]


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def safe(name):
    return re.sub(r"[^A-Za-z0-9&_-]+", "_", name).strip("_")


def build():
    for kind, folder in (("stocks", "stocks"), ("indices", "indices")):
        series = {}
        for fp in sorted(glob.glob(os.path.join(DATA, "daily_" + kind, "*.csv"))):
            with open(fp, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    series.setdefault(r["name"], []).append([r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"]])
        for name, rows in series.items():
            rows.sort(key=lambda x: x[0])
            write_csv(os.path.join(DATA, folder, safe(name) + ".csv"), ["date", "open", "high", "low", "close", "volume"], rows)
        print("  built", len(series), kind)
    manifest = {"updated": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
                "stocks": sorted(os.path.basename(x)[:-4] for x in glob.glob(os.path.join(DATA, "stocks", "*.csv"))),
                "indices": sorted(os.path.basename(x)[:-4] for x in glob.glob(os.path.join(DATA, "indices", "*.csv")))}
    with open(os.path.join(DATA, "manifest.json"), "w") as f:
        json.dump(manifest, f)
    allrows, head = [], None
    for fp in sorted(glob.glob(os.path.join(DATA, "daily_participant", "*.csv"))):
        day = os.path.basename(fp)[:-4]
        with open(fp, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                head = head or list(r.keys())
                allrows.append([day] + [r.get(k, "") for k in head])
    if head:
        write_csv(os.path.join(DATA, "participant_oi.csv"), ["date"] + head, allrows)
        print("  built participant_oi.csv with", len(allrows), "rows")


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    os.makedirs(DATA, exist_ok=True)
    skip_file = os.path.join(DATA, "holidays.txt")
    skip = set(open(skip_file).read().split()) if os.path.exists(skip_file) else set()
    today = date.today()
    got = 0
    for n in range(days):
        d = today - timedelta(days=n)
        day = d.isoformat()
        if d.weekday() >= 5 or day in skip:
            continue
        tag = d.strftime("%d%m%Y")
        todo = [k for k in URLS if not os.path.exists(os.path.join(DATA, "daily_" + k, day + ".csv"))]
        if not todo:
            continue
        print(day, end=" ... ", flush=True)
        for k in todo:
            status, text = fetch(URLS[k].format(d=tag))
            if status == "blocked":
                print("\nNSE refused the download (blocked). Wait some time and try again, or tell Claude.")
                build()
                return
            if status != "ok":
                if k == "stocks" and status == "missing" and n > 2:
                    skip.add(day)
                    open(skip_file, "w").write("\n".join(sorted(skip)))
                print(k + ":" + status, end=" ", flush=True)
                if k == "stocks" and status == "missing":
                    break
                continue
            if k == "participant":
                rows = parse_participant(text)
                if rows:
                    write_csv(os.path.join(DATA, "daily_participant", day + ".csv"), list(rows[0].keys()), [list(r.values()) for r in rows])
            else:
                rows = (parse_stocks if k == "stocks" else parse_indices)(text, day)
                if rows:
                    write_csv(os.path.join(DATA, "daily_" + k, day + ".csv"), OHLC, rows)
            print(k + ":" + str(len(rows)), end=" ", flush=True)
            time.sleep(0.6)
        print()
        got += 1
    print("Building your CSV files...")
    build()
    print("Done. Open the folder:", DATA)


if __name__ == "__main__":
    main()
