#!/usr/bin/env python3
"""Refresh data/publications.js.

The list of works comes from the public ORCID record; authors, volume and pages come from
Crossref. Nothing here needs a password or an API key. Run it from the repository root:

    python3 scripts/update_publications.py

It prints one line per work and exits with status 0 when the file is in place. If ORCID cannot
be reached, the existing file is left untouched and the exit status is 1.
"""
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "publications.js")
PREFIX = "window.SITE_DATA = window.SITE_DATA || {};\nwindow.SITE_DATA.publications = "


def load_json(*parts, default=None):
    path = os.path.join(ROOT, *parts)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


CONFIG = load_json("scripts", "config.json", default={})
OVERRIDES = {k.lower(): v for k, v in (load_json("data", "overrides.json", default={}) or {}).items()
             if not k.startswith("_")}
USER_AGENT = "%s publication updater (%s)" % (CONFIG.get("site_name", "site"), CONFIG.get("site_url", ""))


# ------------------------------------------------------------------ text clean-up
ROMAN = r"(?:0|I{1,3}|IV|V|VI{0,3}|IX|X)"
MAIN_KINDS = ("article", "chapter", "conference")


def clean_plain(s):
    s = html.unescape(s or "")
    s = s.replace("‐", "-").replace("‑", "-").replace("­", "")
    return re.sub(r"\s+", " ", s).strip()


def clean_title(s):
    """Publisher titles arrive with JATS, MathML or TeX fragments and with the spacing around
    inline tags lost. Return a title that only uses <i>, <sub> and <sup>."""
    s = html.unescape(s or "")
    s = s.replace("‐", "-").replace("‑", "-").replace("­", "")
    s = re.sub(r"<mml:math\b.*?</mml:math>",
               lambda m: "<i>" + re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", m.group(0))) + "</i>", s, flags=re.S)
    s = re.sub(r"\${1,2}(.+?)\${1,2}",
               lambda m: "<i>" + re.sub(r"\\[a-zA-Z]+|[{}\\\s]", "", m.group(1)) + "</i>", s)
    s = re.sub(r"</scp>\s*([–-])\s*<scp>", r"</scp>\1<scp>", s)
    s = re.sub(r"</scp>\s+-", "</scp>-", s)
    s = re.sub(r"<scp>(.*?)</scp>", lambda m: m.group(1).upper() if m.group(1).islower() else m.group(1), s)
    s = re.sub(r"<(/?)em\b[^>]*>", r"<\1i>", s, flags=re.I)
    s = re.sub(r"<(/?)(i|sub|sup)\b[^>]*>", lambda m: "<%s%s>" % (m.group(1), m.group(2).lower()), s, flags=re.I)
    s = re.sub(r"<(?!/?(?:i|sub|sup)>)[^>]*>", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+<(sub|sup)>", r"<\1>", s)
    s = re.sub(r"</(sub|sup)>\s+(?=[,.;:)\]–-])", r"</\1>", s)
    s = re.sub(r"</(sub|sup)>\s+(?=[A-Z](?![a-zA-Z]))", r"</\1>", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"\s+\)", ")", s)
    s = re.sub(r"(?<=\w)\s+\((%s)\)" % ROMAN, r"(\1)", s)
    s = re.sub(r"(?<=[A-Za-z])−(?=[A-Za-z])", "–", s)
    s = re.sub(r"</i>\s+-(?=\w)", "</i>-", s)
    if s.endswith("”") and "“" not in s:
        s = s[:-1].rstrip()
    return s


def initials(given):
    out = []
    for tok in re.split(r"\s+", (given or "").replace(".", " ").strip()):
        if tok:
            out.append("-".join(p[0].upper() + "." for p in re.split(r"[-‐‑]", tok) if p))
    return " ".join(out)


def format_author(given, family, name=""):
    if family:
        return clean_plain((initials(given) + " " + family).strip())
    return clean_plain(name)


def canonical_author(name):
    """Publishers spell the same person in several ways; config.json maps them to one form."""
    name = clean_plain(name)
    for pattern, canonical in CONFIG.get("author_aliases", []):
        if re.search(pattern, name, re.I):
            return canonical
    return name


def format_pages(page):
    page = clean_plain(page)
    m = re.fullmatch(r"(\w+)\s*-\s*(\w+)", page)
    if m:
        return m.group(1) if m.group(1) == m.group(2) else m.group(1) + "–" + m.group(2)
    return page


# ------------------------------------------------------------------ dates and kinds
def parts(date):
    """'2026-7-17' -> (2026, 7, 17); missing pieces are 0."""
    nums = [int(x) for x in re.findall(r"\d+", date or "")][:3]
    return tuple(nums + [0] * (3 - len(nums)))


def iso(p):
    return "%04d-%02d-%02d" % (p[0], p[1] or 1, p[2] or 1)


def pick_dates(raw):
    """Citation year: the printed issue if there is one, else first appearance online.
    Sort date: the first full date we have for the work."""
    pp, po, issued, created, orcid = (parts(raw.get(k, "")) for k in ("pp", "po", "issued", "created", "orcid_date"))
    year = pp[0] or po[0] or issued[0] or orcid[0] or created[0]
    full = [d for d in (po, issued) if d[0] and d[1] and d[2]]
    if full:
        sort = min(full)
    elif created[0]:
        sort = created
    else:
        sort = next((d for d in (pp, issued, orcid) if d[0]), (year, 0, 0))
    if sort[0] > year:
        sort = (year, 12, 31)
    return year, iso(sort)


def classify(raw, title):
    plain = re.sub(r"<[^>]+>", "", title).strip().lower()
    ctype = raw.get("crossref_type") or ""
    otype = raw.get("orcid_type") or ""
    if re.match(r"(correction|erratum|corrigendum|retraction)\b", plain):
        return "correction"
    if re.match(r"((inside|outside)\s+)?(front|back)\s+cover\b", plain):
        return "cover"
    kinds = {"journal-article": "article", "book-chapter": "chapter", "posted-content": "preprint",
             "proceedings-article": "conference", "book": "book", "edited-book": "book",
             "monograph": "book", "reference-book": "book", "preprint": "preprint",
             "conference-paper": "conference"}
    return kinds.get(ctype) or kinds.get(otype) or "other"


def normalize(raw):
    """One raw record (ORCID summary + Crossref fields) -> the record the page displays."""
    doi = (raw.get("doi") or "").lower()
    title = clean_title(raw.get("title") or raw.get("orcid_title") or "")
    year, sort = pick_dates(raw)
    rec = {
        "doi": doi,
        "title": title,
        "authors": [canonical_author(a) for a in raw.get("authors", []) if a],
        "journal": clean_plain(raw.get("journal") or raw.get("orcid_journal") or ""),
        "year": year,
        "date": sort,
        "volume": clean_plain(raw.get("volume")),
        "issue": clean_plain(raw.get("issue")),
        "pages": format_pages(raw.get("page")),
        "kind": classify(raw, title),
        "url": ("https://doi.org/" + doi) if doi else (raw.get("url") or ""),
    }
    over = OVERRIDES.get(doi) or OVERRIDES.get(re.sub(r"<[^>]+>", "", title).lower())
    if over:
        rec.update({k: v for k, v in over.items() if k != "note"})
    return rec


def finish(records):
    records = [r for r in records if not r.get("hide")]
    records.sort(key=lambda r: (r["year"], r["date"], r["title"]), reverse=True)
    return records


def write_output(records, today=None):
    today = today or datetime.date.today().isoformat()
    previous = read_output()
    changed = (previous or {}).get("items") != records
    payload = {
        "orcid": CONFIG.get("orcid", ""),
        "self": CONFIG.get("self_name", ""),
        "updated": today if changed or not previous else previous.get("updated", today),
        "checked": today,
        "aliases": CONFIG.get("author_aliases", []),
        "hidden": sorted(k for k, v in OVERRIDES.items() if v.get("hide")),
        "overrides": {k: {f: x for f, x in v.items() if f not in ("note", "hide")} for k, v in OVERRIDES.items() if not v.get("hide")},
        "items": records,
    }
    head = json.dumps({k: v for k, v in payload.items() if k != "items"}, ensure_ascii=False)
    lines = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in records)
    text = ("/* Generated by scripts/update_publications.py from ORCID and Crossref. "
            "Edits made here by hand are overwritten; use data/overrides.json instead. */\n"
            + PREFIX + head[:-1] + ', "items": [\n' + lines + "\n]};\n")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text)
    return changed


def read_output():
    if not os.path.exists(OUT):
        return None
    text = open(OUT, encoding="utf-8").read()
    start = text.find(PREFIX)
    if start < 0:
        return None
    try:
        return json.loads(text[start + len(PREFIX):].rstrip().rstrip(";"))
    except ValueError:
        return None


# ------------------------------------------------------------------ network
def http_json(url, tries=4):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            last = err
        except Exception as err:          # timeouts, resets, bad JSON
            last = err
        time.sleep(3 * (attempt + 1))
    raise last


def value(node, *keys):
    for key in keys:
        node = (node or {}).get(key)
    return node or ""


def date_parts(node):
    dp = (node or {}).get("date-parts") or [[]]
    return "-".join(str(x) for x in dp[0] if x)


def orcid_works(orcid):
    data = http_json("https://pub.orcid.org/v3.0/%s/works" % orcid)
    if not data or "group" not in data:
        raise RuntimeError("ORCID returned no works list")
    works = []
    for group in data["group"]:
        summary = group["work-summary"][0]
        ids = value(group, "external-ids", "external-id") or []
        doi = next((i.get("external-id-value", "") for i in ids if i.get("external-id-type") == "doi"), "")
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.strip(), flags=re.I).lower()
        date = summary.get("publication-date") or {}
        works.append({
            "doi": doi,
            "orcid_title": value(summary, "title", "title", "value"),
            "orcid_journal": value(summary, "journal-title", "value"),
            "orcid_type": summary.get("type", ""),
            "orcid_date": "-".join(x for x in (value(date, "year", "value"), value(date, "month", "value"),
                                               value(date, "day", "value")) if x),
            "url": value(summary, "url", "value"),
        })
    return works


def add_crossref(raw):
    data = http_json("https://api.crossref.org/works/" + urllib.parse.quote(raw["doi"], safe="/"))
    if not data:
        return False
    m = data["message"]
    raw.update({
        "title": (m.get("title") or [""])[0],
        "journal": (m.get("container-title") or [""])[0],
        "authors": [format_author(a.get("given", ""), a.get("family", ""), a.get("name", "")) for a in m.get("author", [])],
        "volume": m.get("volume", ""),
        "issue": m.get("issue", ""),
        "page": m.get("page") or m.get("article-number") or "",
        "crossref_type": m.get("type", ""),
        "pp": date_parts(m.get("published-print")),
        "po": date_parts(m.get("published-online")),
        "issued": date_parts(m.get("issued")),
        "created": date_parts(m.get("created")),
    })
    return True


def main():
    orcid = CONFIG.get("orcid")
    if not orcid:
        sys.exit("scripts/config.json has no ORCID iD")
    try:
        works = orcid_works(orcid)
    except Exception as err:
        print("ORCID could not be read (%s). The existing file is unchanged." % err)
        return 1
    previous = {r["doi"]: r for r in (read_output() or {}).get("items", []) if r.get("doi")}
    records = []
    for raw in works:
        rec = None
        if raw["doi"]:
            try:
                if add_crossref(raw):
                    rec = normalize(raw)
            except Exception as err:
                print("  Crossref failed for %s (%s)" % (raw["doi"], err))
                rec = previous.get(raw["doi"])      # keep what we had rather than lose detail
            time.sleep(0.6)
        if rec is None:
            rec = normalize(raw)
        records.append(rec)
        print("%-11s %s  %s" % (rec["kind"], rec["year"], re.sub(r"<[^>]+>", "", rec["title"])[:80]))
    records = finish(records)
    changed = write_output(records)
    shown = sum(1 for r in records if r["kind"] in MAIN_KINDS)
    print("%d works written (%d in the main list). %s" % (len(records), shown, "List changed." if changed else "No change."))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write("changed=%s\n" % ("true" if changed else "false"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
