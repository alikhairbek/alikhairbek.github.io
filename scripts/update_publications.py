#!/usr/bin/env python3
"""Refresh data/publications.js: the publication list and the peer-review record.

The list of works comes from the public ORCID record; authors, volume and pages come from
Crossref. Web of Science comes in twice:

  * through ORCID, with no key: the Web of Science researcher profile pushes its publications
    to ORCID, and each of those arrives with its Web of Science accession number;
  * directly, when the environment variable WOS_API_KEY holds a key for the Web of Science
    Starter API: every document Web of Science attributes to the researcher is read, matched
    to the ORCID list by DOI, and added if ORCID does not have it. Plans that return citation
    counts also fill in "cited" for each paper.

The peer-review record also comes from ORCID: publishers and Web of Science add a verified
record there for each completed review (journal and year; never the manuscript). Journal names
come from Crossref. data/reviews.json holds the few corrections and the journals listed by hand.

Run it from the repository root:

    python3 scripts/update_publications.py

It prints one line per work and exits with status 0 when the file is in place. If ORCID cannot
be reached, the existing file is left untouched and the exit status is 1. If Web of Science
cannot be reached, the list is still refreshed from ORCID and what was known from Web of Science
is kept. If the peer reviews cannot be read, the earlier list of reviews is kept.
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


def wos_id(value_):
    """A Web of Science accession number in its usual form, 'WOS:001719359800001'."""
    v = re.sub(r"\s+", "", str(value_ or "")).upper()
    if re.fullmatch(r"\d{15}", v):
        v = "WOS:" + v
    return v if re.fullmatch(r"[A-Z]+:[0-9A-Z]+", v) else ""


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
    if raw.get("wos"):
        rec["wos"] = raw["wos"]                 # Web of Science accession number
    if raw.get("cited") is not None:
        rec["cited"] = raw["cited"]             # times cited in the Web of Science Core Collection
    if raw.get("via"):
        rec["via"] = raw["via"]                 # "wos": known from Web of Science only, not on ORCID
    over = OVERRIDES.get(doi) or OVERRIDES.get(re.sub(r"<[^>]+>", "", title).lower())
    if over:
        rec.update({k: v for k, v in over.items() if k != "note"})
    return rec


def finish(records):
    records = [r for r in records if not r.get("hide")]
    records.sort(key=lambda r: (r["year"], r["date"], r["title"]), reverse=True)
    return records


def h_index(counts):
    h = 0
    for i, c in enumerate(sorted(counts, reverse=True), 1):
        if c >= i:
            h = i
    return h


def wos_summary(records, source):
    """What the page says about Web of Science under the list."""
    linked = [r for r in records if r.get("wos")]
    out = {"rid": CONFIG.get("wos_researcher_id", ""), "source": source, "indexed": len(linked)}
    counts = [r["cited"] for r in linked if isinstance(r.get("cited"), int)]
    if counts:
        out["cited"] = sum(counts)
        out["h"] = h_index(counts)
    return out


def reviews_text(rv):
    """The peer-review summary as JSON, one journal a line so that a new review shows as a one-line change."""
    head = json.dumps({k: v for k, v in rv.items() if k != "journals"}, ensure_ascii=False)
    rows = ",\n    ".join(json.dumps(j, ensure_ascii=False) for j in rv.get("journals") or [])
    return (head[:-1] + ", " if head != "{}" else "{") + '"journals": [' + ("\n    " + rows + "\n  " if rows else "") + "]}"


def write_output(records, today=None, wos_source="orcid", reviews=None):
    today = today or datetime.date.today().isoformat()
    previous = read_output()
    if reviews is None:
        reviews = (previous or {}).get("reviews")
    changed = (previous or {}).get("items") != records or (previous or {}).get("reviews") != reviews
    payload = {
        "orcid": CONFIG.get("orcid", ""),
        "self": CONFIG.get("self_name", ""),
        "updated": today if changed or not previous else previous.get("updated", today),
        "checked": today,
        "wos": wos_summary(records, wos_source),
        "aliases": CONFIG.get("author_aliases", []),
        "hidden": sorted(k for k, v in OVERRIDES.items() if v.get("hide")),
        "overrides": {k: {f: x for f, x in v.items() if f not in ("note", "hide")} for k, v in OVERRIDES.items() if not v.get("hide")},
    }
    head = json.dumps(payload, ensure_ascii=False)
    lines = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in records)
    text = ("/* Generated by scripts/update_publications.py from ORCID, Crossref and Web of Science. "
            "Edits made here by hand are overwritten; use data/overrides.json and data/reviews.json instead. */\n"
            + PREFIX + head[:-1]
            + (',\n  "reviews": ' + reviews_text(reviews) if reviews is not None else "")
            + ',\n  "items": [\n' + lines + "\n]};\n")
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
def http_json(url, tries=4, headers=None):
    last = None
    for attempt in range(tries):
        try:
            head = {"User-Agent": USER_AGENT, "Accept": "application/json"}
            head.update(headers or {})
            req = urllib.request.Request(url, headers=head)
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            if err.code in (400, 401, 403):     # a bad query or a refused key will not get better
                raise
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
            "wos": wos_id(next((i.get("external-id-value", "") for i in ids if i.get("external-id-type") == "wosuid"), "")),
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


# ------------------------------------------------------------------ Web of Science (Starter API)
WOS_API = "https://api.clarivate.com/apis/wos-starter/v1/documents"
ACRONYMS = {"ACS", "RSC", "AIP", "APL", "IEEE", "ACM", "BMC", "MRS", "PNAS", "JACS", "SIAM", "IET", "IOP"}
SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


def tidy_caps(s):
    """Web of Science prints some source titles in capitals: 'JOURNAL OF X' -> 'Journal of X'."""
    s = clean_plain(s)
    if not s or s != s.upper():
        return s
    words = []
    for i, w in enumerate(s.split(" ")):
        if w in ACRONYMS:
            words.append(w)
        elif i and w.lower() in SMALL_WORDS:
            words.append(w.lower())
        else:
            words.append("-".join(p[:1] + p[1:].lower() for p in w.split("-")))
    return " ".join(words)


def title_key(title):
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"<[^>]+>", "", html.unescape(title or "")).lower())


def wos_documents(key, identifiers):
    """Every document that Web of Science attributes to these author identifiers."""
    query = "AI=(%s)" % " OR ".join(i for i in identifiers if i)
    docs, page = [], 1
    while page <= 20:
        url = WOS_API + "?" + urllib.parse.urlencode({"q": query, "db": "WOS", "limit": 50, "page": page})
        data = http_json(url, headers={"X-ApiKey": key})
        if not data or "hits" not in data:
            raise RuntimeError("Web of Science returned no list of documents")
        docs.extend(data["hits"])
        total = value(data, "metadata", "total") or 0
        if not data["hits"] or len(docs) >= total:
            break
        page += 1
        time.sleep(1.2)                         # the free plan allows one request a second
    return docs


def wos_raw(doc):
    """One Web of Science document in the shape of a raw record."""
    src = doc.get("source") or {}
    ids = doc.get("identifiers") or {}
    authors = []
    for a in (doc.get("names") or {}).get("authors") or []:
        name = a.get("displayName") or a.get("wosStandard") or ""
        family, _, given = name.partition(",")
        given = given.strip()
        if given.isalpha() and given.isupper() and len(given) <= 4:      # 'Khairbek, AA'
            given = " ".join(given)
        authors.append(format_author(given, family.strip()) if given else clean_plain(name))
    types = " ".join(doc.get("types") or []).lower()
    otype = "book-chapter" if "book" in types else "proceedings-article" if "proceeding" in types else "journal-article"
    cited = next((c.get("count") for c in doc.get("citations") or [] if c.get("db") == "WOS"), None)
    uid = wos_id(doc.get("uid"))
    return {
        "doi": (ids.get("doi") or "").strip().lower(),
        "wos": uid,
        "cited": cited if isinstance(cited, int) else None,
        "orcid_title": doc.get("title") or "",
        "orcid_journal": tidy_caps(src.get("sourceTitle") or ""),
        "orcid_type": otype,
        "orcid_date": str(src.get("publishYear") or ""),
        "authors": authors,
        "volume": src.get("volume") or "",
        "issue": src.get("issue") or "",
        "page": (src.get("pages") or {}).get("range") or src.get("articleNumber") or "",
        "url": ("https://www.webofscience.com/wos/woscc/full-record/" + uid) if uid else "",
    }


def merge_wos(works, docs):
    """Attach Web of Science details to the ORCID works; append what ORCID does not have."""
    by_doi = {w["doi"]: w for w in works if w.get("doi")}
    by_title = {title_key(w.get("orcid_title")): w for w in works if w.get("orcid_title")}
    added = 0
    for doc in docs:
        raw = wos_raw(doc)
        hit = by_doi.get(raw["doi"]) if raw["doi"] else None
        if hit is None:
            hit = by_title.get(title_key(raw["orcid_title"]))
        if hit is None:
            if not raw["orcid_title"]:
                continue
            raw["via"] = "wos"
            works.append(raw)
            if raw["doi"]:
                by_doi[raw["doi"]] = raw
            by_title[title_key(raw["orcid_title"])] = raw
            added += 1
        else:
            if raw["wos"]:
                hit["wos"] = raw["wos"]
            if raw["cited"] is not None:
                hit["cited"] = raw["cited"]
    return added


def keep_wos(works, old_items):
    """Web of Science could not be read this time: keep what the last good run knew."""
    old_by_doi = {r["doi"]: r for r in old_items if r.get("doi")}
    seen = {w["doi"] for w in works if w.get("doi")} | {"t:" + title_key(w.get("orcid_title")) for w in works}
    for w in works:
        old = old_by_doi.get(w.get("doi") or "")
        if old:
            if old.get("wos") and not w.get("wos"):
                w["wos"] = old["wos"]
            if old.get("cited") is not None:
                w["cited"] = old["cited"]
    return [r for r in old_items if r.get("via") == "wos" and r.get("doi") not in seen
            and "t:" + title_key(r.get("title")) not in seen]


# ------------------------------------------------------------------ peer reviews
# ORCID keeps one record for each completed review. Only trusted organisations can add such a
# record: the journal's publisher, or Clarivate for a review verified in the Web of Science
# researcher profile. The reviewer cannot type one in, so every record has been checked. The
# record names the journal (by ISSN) and the year; the manuscript itself stays confidential.
# A review is sometimes reported twice, once by the publisher and once by Web of Science, so in
# each journal and year the count is that of the reporter with the most reviews, not the sum.
REVIEWS = load_json("data", "reviews.json", default={}) or {}
ISSN_RE = re.compile(r"^\d{4}-\d{3}[\dX]$")


def issn_of(group_id):
    """'issn:1144-0546' -> '1144-0546'; anything that is not a journal ISSN -> ''."""
    m = re.match(r"^\s*issn:\s*(\d{4})-?(\d{3}[\dXx])\s*$", group_id or "")
    return "%s-%s" % (m.group(1), m.group(2).upper()) if m else ""


def reporter(name):
    """One key per reporting organisation: 'SpringerNature' and 'Springer Nature', or
    'Clarivate PLC' and 'Clarivate Analytics', are the same reporter."""
    s = re.sub(r"[^a-z]+", " ", (name or "").lower())
    s = re.sub(r"\b(plc|inc|ltd|llc|gmbh|co|analytics|the)\b", " ", s)
    return re.sub(r"\s+", "", s)


def orcid_reviews(orcid):
    data = http_json("https://pub.orcid.org/v3.0/%s/peer-reviews" % orcid)
    if data is None or "group" not in data:
        raise RuntimeError("ORCID returned no peer-review list")
    rows = []
    for group in data.get("group") or []:
        for sub in group.get("peer-review-group") or []:
            for s in sub.get("peer-review-summary") or []:
                ids = value(s, "external-ids", "external-id") or []
                rows.append({
                    "group": (s.get("review-group-id") or "").strip(),
                    "role": (s.get("reviewer-role") or "reviewer").strip().lower(),
                    "year": value(s, "completion-date", "year", "value"),
                    "org": value(s, "convening-organization", "name") or value(s, "source", "source-name", "value"),
                    "id": next((i.get("external-id-value") for i in ids if i.get("external-id-value")), "")
                          or str(s.get("put-code") or ""),
                })
    return rows


def journal_settings():
    return {k.strip().upper(): v for k, v in (REVIEWS.get("journals") or {}).items()
            if not k.startswith("_") and isinstance(v, dict)}


def same_journal(issn, settings):
    """Follow "same_as" in data/reviews.json: an old ISSN counted under the journal's current one."""
    seen = set()
    while (settings.get(issn) or {}).get("same_as") and issn not in seen:
        seen.add(issn)
        issn = settings[issn]["same_as"].strip().upper()
    return issn


def journal_lookup(issn):
    """Name and every ISSN of a journal, from Crossref. None when Crossref does not know it."""
    data = http_json("https://api.crossref.org/journals/" + issn)
    if not data:
        return None
    m = data.get("message") or {}
    issns = {issn}
    for i in (m.get("issn-type") or []):
        v = ((i or {}).get("value") or "").strip().upper()
        if ISSN_RE.match(v):
            issns.add(v)
    for v in (m.get("ISSN") or []):
        v = (v or "").strip().upper()
        if ISSN_RE.match(v):
            issns.add(v)
    title = m.get("title")
    title = title[0] if isinstance(title, list) and title else title
    return {"title": tidy_caps(clean_plain(title or "")), "issns": sorted(issns)}


def name_journals(issns, cache):
    """Give each ISSN [key, name]. The key is the smallest ISSN of the journal, so the print and
    the electronic ISSN of one journal count together. Names already known are not asked again."""
    for issn in sorted(issns):
        if issn in cache:
            continue
        try:
            info = journal_lookup(issn)
        except Exception as err:
            print("  Crossref could not name the journal with ISSN %s (%s); it is asked again next time." % (issn, err))
            continue
        if not info:
            print("  Crossref does not know the ISSN %s; set a title for it in data/reviews.json." % issn)
            continue
        key = info["issns"][0]
        for i in info["issns"]:
            cache.setdefault(i, [key, info["title"]])
        time.sleep(0.4)


def journal_title(key, cache, settings):
    for issn, s in sorted(settings.items()):
        if s.get("title") and (issn == key or (cache.get(issn) or [""])[0] == key):
            return clean_plain(s["title"])
    for issn, (k, title) in sorted(cache.items()):
        if k == key and title:
            return title
    return "ISSN " + key


def also_reviewed(journals):
    shown = {title_key(j["title"]) for j in journals}
    return [clean_plain(t) for t in REVIEWS.get("also_reviewed_for") or []
            if isinstance(t, str) and t.strip() and title_key(t) not in shown]


def summarize_reviews(rows, cache):
    """Count verified reviews per journal and per year."""
    settings = journal_settings()
    counts = {}                                   # key -> year -> reporter -> number of reviews
    used = 0
    for r in rows:
        if r["role"] != "reviewer":
            continue
        issn = same_journal(issn_of(r["group"]), settings)
        if not issn:
            print("  A review not tied to a journal ISSN is left out: %s" % (r["group"] or "no group"))
            continue
        key = (cache.get(issn) or [issn])[0]
        year = r["year"] if re.match(r"^\d{4}$", r["year"] or "") else ""
        by_reporter = counts.setdefault(key, {}).setdefault(year, {})
        by_reporter[reporter(r["org"])] = by_reporter.get(reporter(r["org"]), 0) + 1
        used += 1
    journals, years = [], {}
    for key, by_year in counts.items():
        n_year = {y: max(rep.values()) for y, rep in by_year.items()}
        span = sorted(int(y) for y in n_year if y)
        j = {"title": journal_title(key, cache, settings), "issn": key, "n": sum(n_year.values())}
        if span:
            j["from"], j["to"] = span[0], span[-1]
        journals.append(j)
        for y, n in n_year.items():
            if y:
                years[y] = years.get(y, 0) + n
    journals.sort(key=lambda j: (-j["n"], -j.get("to", 0), j["title"].lower()))
    out = {"total": sum(j["n"] for j in journals), "records": used}
    if years:
        out["from"], out["to"] = int(min(years)), int(max(years))
    out["years"] = {y: years[y] for y in sorted(years)}
    out["also"] = also_reviewed(journals)
    out["journals"] = journals
    keys = {j["issn"] for j in journals}
    out["issns"] = {i: cache[i] for i in sorted(cache) if cache[i][0] in keys}
    return out


def read_reviews(orcid, old):
    """The peer-review summary for the page, or the last good one if ORCID cannot be read."""
    cache = {k: list(v) for k, v in ((old or {}).get("issns") or {}).items()}
    try:
        rows = orcid_reviews(orcid)
        settings = journal_settings()
        wanted = {same_journal(issn_of(r["group"]), settings) for r in rows if r["role"] == "reviewer"} - {""}
        name_journals(wanted, cache)
        rv = summarize_reviews(rows, cache)
    except Exception as err:
        print("ORCID peer reviews could not be read (%s). The earlier list of reviews is kept." % err)
        rv = dict(old) if old else {"total": 0, "records": 0, "years": {}, "journals": [], "issns": {}}
        rv["also"] = also_reviewed(rv.get("journals") or [])
        return rv
    print("Peer reviews: %d records on ORCID, %d once reviews reported twice are counted once, in %d journals%s."
          % (rv["records"], rv["total"], len(rv["journals"]),
             (", %d to %d" % (rv["from"], rv["to"])) if rv.get("from") else ""))
    return rv


def main():
    orcid = CONFIG.get("orcid")
    if not orcid:
        sys.exit("scripts/config.json has no ORCID iD")
    try:
        works = orcid_works(orcid)
    except Exception as err:
        print("ORCID could not be read (%s). The existing file is unchanged." % err)
        return 1
    old = read_output() or {}
    old_items = old.get("items", [])
    previous = {r["doi"]: r for r in old_items if r.get("doi")}

    key = (os.environ.get("WOS_API_KEY") or "").strip()
    rid = CONFIG.get("wos_researcher_id", "")
    wos_source, carried = "orcid", []
    if key and rid:
        try:
            docs = wos_documents(key, [rid, orcid])
            added = merge_wos(works, docs)
            wos_source = "api"
            print("Web of Science: %d documents read, %d of them not on ORCID." % (len(docs), added))
        except Exception as err:
            code = getattr(err, "code", None)
            hint = {401: " The key was refused: check the WOS_API_KEY secret.",
                    403: " The key has no access to this API or its daily limit is used up.",
                    429: " Too many requests for the plan."}.get(code, "")
            print("Web of Science could not be read (%s).%s Its earlier details are kept." % (err, hint))
            carried = keep_wos(works, old_items)
            wos_source = (old.get("wos") or {}).get("source", "orcid")
    else:
        print("No WOS_API_KEY: Web of Science is read through ORCID only.")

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
                if rec:
                    rec = dict(rec)
                    for field in ("wos", "cited"):
                        if raw.get(field) is not None and raw.get(field) != "":
                            rec[field] = raw[field]
            time.sleep(0.6)
        if rec is None:
            rec = normalize(raw)
        records.append(rec)
        print("%-11s %s  %s" % (rec["kind"], rec["year"], re.sub(r"<[^>]+>", "", rec["title"])[:80]))
    records = finish(records + carried)
    reviews = read_reviews(orcid, old.get("reviews"))
    changed = write_output(records, wos_source=wos_source, reviews=reviews)
    shown = sum(1 for r in records if r["kind"] in MAIN_KINDS)
    linked = sum(1 for r in records if r.get("wos"))
    print("%d works written (%d in the main list, %d with a Web of Science record), %d verified reviews. %s"
          % (len(records), shown, linked, reviews.get("total", 0), "Something changed." if changed else "No change."))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write("changed=%s\n" % ("true" if changed else "false"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
