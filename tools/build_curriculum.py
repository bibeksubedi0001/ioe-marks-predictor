#!/usr/bin/env python3
"""Rebuild the curriculum data used by index.html.

Source of record
    The "Curriculum Structure" pages published by the Institute of Engineering,
    Tribhuvan University (index: https://ioe.tu.edu.np/pages/bachelor-2594).
    Each page lists, per semester, every course with its credits, weekly hours
    and examination scheme (theory assessment/final, practical assessment/final).

What this script does
    1. Downloads the 12 programme pages (or reuses copies from --cache).
    2. Reads every course table and checks it:
         - each course's four mark components add up to its printed total,
         - the course code agrees with the year/part of the table it sits in,
         - every programme has the expected number of semesters.
       Any failure aborts the build without touching the data files.
    3. Writes  data/curriculum.json     (readable, one course per line)
               data/curriculum-data.js  (same data as a script for index.html)

Usage
    python tools/build_curriculum.py
    python tools/build_curriculum.py --cache <folder>   # keep/reuse the downloaded pages

Marks are copied exactly as IOE publishes them. Only course titles are tidied
(footnote asterisks removed, the misspellings in TITLE_FIXES corrected).
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.request
from html.parser import HTMLParser

INDEX_URL = "https://ioe.tu.edu.np/pages/bachelor-2594"
BASE_URL = "https://ioe.tu.edu.np/pages/"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# code -> (programme name, page slug, number of semesters)
PROGRAMMES = {
    "BCE": ("Civil Engineering", "civil-engineering-curriculum-structure-2583", 8),
    "BCT": ("Computer Engineering", "computer-engineering-curriculum-structure-2635", 8),
    "BEI": ("Electronics, Communication and Information Engineering",
            "electronics-engineering-curriculum-structure-2660", 8),
    "BEL": ("Electrical Engineering", "electrical-engineering-curriculum-structure-2659", 8),
    "BME": ("Mechanical Engineering", "mechanical-engineering-curriculum-structure-2661", 8),
    "BAR": ("Architecture", "architecture-curriculum-structure-2665", 10),
    "BAM": ("Automobile Engineering", "automobile-engineering-curriculum-structure-2662", 8),
    "BIE": ("Industrial Engineering", "industrial-engineering-curriculum-structure-2658", 8),
    "BAS": ("Aerospace Engineering", "aerospace-engineering-curriculum-structure-2652", 8),
    "BCH": ("Chemical Engineering", "chemical-engineering-curriculum-structure-2666", 8),
    "BGE": ("Geomatics Engineering", "geometics-engineering-curriculum-structure-2663", 8),
    "BAG": ("Agricultural Engineering", "agriculture-engineering-curriculum-structure-2664", 8),
}

# Misspellings on the official pages (after footnote marks are stripped).
TITLE_FIXES = {
    "Propogation and Antennna": "Propagation and Antenna",
    "Industrial Attachement": "Industrial Attachment",
    "Logic circuit": "Logic Circuit",
}

BLANK = {"", "-", "\u2013", "\u2014", "--"}
CODE_RE = re.compile(r"^EN[A-Z]{2} \d{3}(-\d{3})?$")
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}


# --------------------------------------------------------------------------
# HTML tables -> rectangular grids
# --------------------------------------------------------------------------
class TableGrabber(HTMLParser):
    """Collect top-level tables plus the text that precedes each one."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.depth = 0
        self.table = self.row = self.cell = None
        self.before = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "table":
            self.depth += 1
            if self.depth == 1:
                heading = re.sub(r"\s+", " ", " ".join(self.before)).strip()
                self.table = {"heading": heading[-200:], "rows": []}
                self.before = []
        elif self.depth == 1 and tag == "tr":
            self.row = []
        elif self.depth == 1 and tag in ("td", "th") and self.row is not None:
            self.cell = {"text": [], "rowspan": _span(attrs.get("rowspan")),
                         "colspan": _span(attrs.get("colspan"))}
        elif tag == "br" and self.cell is not None:
            self.cell["text"].append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag == "table":
            if self.depth == 1 and self.table is not None:
                self.tables.append(self.table)
                self.table = None
            self.depth = max(0, self.depth - 1)
        elif self.depth == 1 and tag in ("td", "th") and self.cell is not None and self.row is not None:
            text = "".join(self.cell["text"]).replace("\xa0", " ")
            self.cell["text"] = re.sub(r"\s+", " ", text).strip()
            self.row.append(self.cell)
            self.cell = None
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            if self.table is not None:
                self.table["rows"].append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.cell is not None and self.depth == 1:
            self.cell["text"].append(data)
        elif self.depth == 0:
            self.before.append(data)


def _span(value):
    digits = re.sub(r"\D", "", value or "")
    return max(1, int(digits)) if digits else 1


def to_grid(rows):
    """Expand rowspan/colspan so that a column index means the same in every row."""
    grid, carried = [], {}                      # carried: column -> [rows left, text]
    for row in rows:
        out, col, cells = [], 0, list(row)
        while cells or any(c >= col for c in carried):
            if col in carried:
                left, text = carried[col]
                out.append(text)
                if left <= 1:
                    del carried[col]
                else:
                    carried[col] = [left - 1, text]
                col += 1
            elif not cells:
                nxt = min(c for c in carried if c >= col)
                out.extend([""] * (nxt - col))
                col = nxt
            else:
                cell = cells.pop(0)
                for _ in range(cell["colspan"]):
                    out.append(cell["text"])
                    if cell["rowspan"] > 1:
                        carried[col] = [cell["rowspan"] - 1, cell["text"]]
                    col += 1
        grid.append(out)
    width = max((len(r) for r in grid), default=0)
    return [r + [""] * (width - len(r)) for r in grid]


# --------------------------------------------------------------------------
# Grid -> courses
# --------------------------------------------------------------------------
def column_map(grid):
    """Find the columns by their header text. Returns (map, index of first course row)."""
    first = next((i for i, r in enumerate(grid) if re.fullmatch(r"\d+\.?", r[0].strip())), None)
    if first is None:
        return None, None
    labels = []
    for c in range(len(grid[0])):
        parts = []
        for r in grid[:first]:
            t = r[c].strip()
            if t and t not in parts:
                parts.append(t)
        labels.append(" > ".join(parts).lower())
    cols = {}
    for i, label in enumerate(labels):
        duration = "duration" in label or "hours" in label
        if "course code" in label:
            cols.setdefault("code", i)
        elif "course title" in label:
            cols.setdefault("title", i)
        elif "credit" in label:
            cols.setdefault("credit", i)
        elif "theory" in label and "assess" in label:
            cols.setdefault("thAsst", i)
        elif "theory" in label and not duration and "marks" in label:
            cols.setdefault("thFinal", i)
        elif "practical" in label and "assess" in label:
            cols.setdefault("prAsst", i)
        elif "practical" in label and not duration and "marks" in label:
            cols.setdefault("prFinal", i)
        elif label.endswith("> l"):
            cols.setdefault("L", i)
        elif label.endswith("> t"):
            cols.setdefault("T", i)
        elif label.endswith("> p"):
            cols.setdefault("P", i)
        elif label == "total":
            cols["total"] = i                    # marks total: right-most bare "Total"
    return cols, first


def number(text):
    """Table cell -> number (0 for blank/dash). Raises ValueError on anything else."""
    text = (text or "").strip().replace(",", "").rstrip(".").strip()
    if text in BLANK:
        return 0
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", text)
    if m:
        value = int(m.group(1)) / int(m.group(2))
    elif re.fullmatch(r"\d+(\.\d+)?", text):
        value = float(text)
    else:
        raise ValueError("not a number: %r" % text)
    return int(value) if value == int(value) else value


def clean_title(title):
    title = re.sub(r"\s*[*+]+\s*$", "", title).strip()
    return TITLE_FIXES.get(title, title)


def heading_semester(heading):
    found = re.findall(r"Year\s*[:\-]?\s*(IV|V|III|II|I)\s*[:,/\-\u2013]?\s*Part\s*[:\-]?\s*(II|I)\b",
                       heading, flags=re.I)
    if not found:
        return None
    year, part = found[-1]
    return (ROMAN[year.upper()] - 1) * 2 + ROMAN[part.upper()]


def code_semester(code):
    year, tens = int(code[5]), int(code[6])
    return (year - 1) * 2 + (2 if tens >= 5 else 1)


def parse_programme(key, html, expected_semesters):
    """-> (semesters: {semN: [course, ...]}, errors, warnings)"""
    grabber = TableGrabber()
    grabber.feed(html)
    errors, warnings, semesters = [], [], {}
    required = ["code", "title", "credit", "L", "T", "P", "thAsst", "thFinal", "prAsst", "prFinal", "total"]
    position = 0
    for table in grabber.tables:
        grid = to_grid(table["rows"])
        header = " ".join(" ".join(r) for r in grid[:4]).lower()
        if "course code" not in header:
            continue
        cols, first = column_map(grid)
        if cols is None or any(k not in cols for k in required):
            errors.append("%s: a course table has unexpected columns: %s" % (key, cols))
            continue
        position += 1
        where = "%s sem%d" % (key, position)
        named = heading_semester(table["heading"])
        if named is not None and named != position:
            errors.append("%s: heading says semester %d" % (where, named))
        courses, printed = [], None
        for row in grid[first:]:
            code = re.sub(r"\s+", " ", row[cols["code"]]).strip()
            if row[0].strip().lower().startswith("total"):
                printed = row
                continue
            if not code and not row[cols["title"]].strip():
                continue
            code = re.sub(r"\s*-\s*", "-", code)
            try:
                course = {"code": code, "title": clean_title(row[cols["title"]])}
                for field in ("credit", "L", "T", "P", "thAsst", "thFinal", "prAsst", "prFinal"):
                    course[field] = number(row[cols[field]])
                total = number(row[cols["total"]])
            except ValueError as exc:
                errors.append("%s %s: %s" % (where, code, exc))
                continue
            label = "%s %s (%s)" % (where, code, course["title"])
            if not CODE_RE.match(code):
                errors.append("%s: unexpected course code format" % label)
                continue
            if code_semester(code) != position:
                errors.append("%s: code belongs to semester %d" % (label, code_semester(code)))
            parts = course["thAsst"] + course["thFinal"] + course["prAsst"] + course["prFinal"]
            if parts != total:
                errors.append("%s: marks %s+%s+%s+%s = %s but the page prints total %s" % (
                    label, course["thAsst"], course["thFinal"], course["prAsst"], course["prFinal"], parts, total))
            if parts <= 0 or course["credit"] <= 0:
                errors.append("%s: no marks or no credit" % label)
            if (course["thFinal"] and not course["thAsst"]) or (course["prFinal"] and not course["prAsst"]):
                errors.append("%s: final marks without assessment marks" % label)
            if any(course[f] % 5 for f in ("thAsst", "thFinal", "prAsst", "prFinal")):
                errors.append("%s: marks are not multiples of 5 (pass marks would be fractional)" % label)
            courses.append(course)
        if len({c["code"] for c in courses}) != len(courses):
            errors.append("%s: duplicate course code" % where)
        if not courses:
            errors.append("%s: no courses found" % where)
        if printed is not None:
            for field in ("credit", "thAsst", "thFinal", "prAsst", "prFinal", "total"):
                try:
                    shown = number(printed[cols[field]])
                except ValueError:
                    continue
                if field == "total":
                    summed = sum(c["thAsst"] + c["thFinal"] + c["prAsst"] + c["prFinal"] for c in courses)
                else:
                    summed = sum(c[field] for c in courses)
                if shown and shown != summed:
                    warnings.append("%s: page's Total row prints %s=%s, its courses add up to %s"
                                    % (where, field, shown, summed))
        semesters["sem%d" % position] = courses
    if position != expected_semesters:
        errors.append("%s: found %d semester tables, expected %d" % (key, position, expected_semesters))
    return semesters, errors, warnings


# --------------------------------------------------------------------------
# Download + output
# --------------------------------------------------------------------------
def fetch(key, url, cache_dir):
    path = os.path.join(cache_dir, key + ".html") if cache_dir else None
    if path and os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                html = response.read().decode("utf-8", errors="replace")
            break
        except Exception as exc:                 # network hiccup: wait and retry
            last = exc
            time.sleep(3 * (attempt + 1))
    else:
        raise SystemExit("Could not download %s: %s" % (url, last))
    if path:
        os.makedirs(cache_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
    return html


def dump_readable(data):
    """JSON with one course per line, so that changes show up cleanly in git diffs."""
    out = ["{"]
    for field in ("curriculum", "source", "generated"):
        out.append("  %s: %s," % (json.dumps(field), json.dumps(data[field], ensure_ascii=False)))
    out.append('  "programmes": {')
    programmes = list(data["programmes"].items())
    for pi, (key, prog) in enumerate(programmes):
        out.append("    %s: {" % json.dumps(key))
        out.append('      "name": %s,' % json.dumps(prog["name"], ensure_ascii=False))
        out.append('      "source": %s,' % json.dumps(prog["source"]))
        out.append('      "semesters": {')
        sems = list(prog["semesters"].items())
        for si, (sem, courses) in enumerate(sems):
            out.append("        %s: [" % json.dumps(sem))
            for ci, course in enumerate(courses):
                comma = "," if ci < len(courses) - 1 else ""
                out.append("          " + json.dumps(course, ensure_ascii=False) + comma)
            out.append("        ]" + ("," if si < len(sems) - 1 else ""))
        out.append("      }")
        out.append("    }" + ("," if pi < len(programmes) - 1 else ""))
    out.append("  }")
    out.append("}")
    return "\n".join(out) + "\n"


def main():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", metavar="DIR", help="keep downloaded pages here and reuse them")
    ap.add_argument("--out", metavar="DIR", default=os.path.join(repo, "data"), help="output folder (default: data/)")
    args = ap.parse_args()

    programmes, errors, warnings = {}, [], []
    for key, (name, slug, expected) in PROGRAMMES.items():
        url = BASE_URL + slug
        semesters, errs, warns = parse_programme(key, fetch(key, url, args.cache), expected)
        errors += errs
        warnings += warns
        programmes[key] = {"name": name, "source": url, "semesters": semesters}
        courses = sum(len(v) for v in semesters.values())
        marks = sum(c["thAsst"] + c["thFinal"] + c["prAsst"] + c["prFinal"] for v in semesters.values() for c in v)
        credits = sum(c["credit"] for v in semesters.values() for c in v)
        print("%s  %2d semesters  %3d courses  %5g credits  %5d marks" % (key, len(semesters), courses, credits, marks))

    # The same code must mean the same course everywhere (the page shows one pop-up per code).
    seen = {}
    for key, prog in programmes.items():
        for sem, courses in prog["semesters"].items():
            for course in courses:
                other = seen.setdefault(course["code"], (key, sem, course))
                if other[2] != course:
                    errors.append("%s differs between %s %s and %s %s" % (course["code"], other[0], other[1], key, sem))

    if warnings:
        print("\nNotes (the page's own Total row disagrees with its course rows; course rows are used):")
        for w in warnings:
            print("  - " + w)
    if errors:
        print("\nERRORS - data files were NOT written:")
        for e in errors:
            print("  - " + e)
        return 1

    data = {
        "curriculum": "IOE (Tribhuvan University) bachelor programmes, 2080 curriculum",
        "source": INDEX_URL,
        "generated": datetime.date.today().isoformat(),
        "programmes": programmes,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "curriculum.json"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(dump_readable(data))
    with open(os.path.join(args.out, "curriculum-data.js"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("var CURRICULUM_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print("\nWrote %s and %s" % (os.path.join(args.out, "curriculum.json"),
                                 os.path.join(args.out, "curriculum-data.js")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
