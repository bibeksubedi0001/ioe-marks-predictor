# IOE Internal Marks Predictor

A web tool for IOE (Institute of Engineering, Tribhuvan University) students to predict internal assessment marks and reverse-calculate teacher-given marks from published grade sheets.

## Live

**[ioe.bibeksubedi0001.com.np](https://ioe.bibeksubedi0001.com.np)**

## Features

- **Predict Mode** — Enter marks given by your teacher (Asst.) and your external score (Final) to see the predicted marksheet internal marks and grade.
- **Reverse Mode** — Enter your actual marksheet Asst. & Final marks to find out what your teacher originally gave you.
- GPA calculation with overall grade
- Print-friendly marksheet layout
- All 12 IOE bachelor programmes: BCE, BCT, BEI, BEL, BME, BAR, BAM, BIE, BAS, BCH, BGE, BAG
- Every semester of the 2080 curriculum: I/I through IV/II (V/II for Architecture)

## How It Works

IOE applies an internal moderation rule:

| Condition                   | Effect                                |
| --------------------------- | ------------------------------------- |
| External ≥ 80%              | No change to internal marks           |
| Internal–External gap > 20% | Reduction = (gap − 20) × 2            |
| External > pass mark        | Internal guaranteed ≥ 40% of Asst. FM |

This tool applies those rules to predict or reverse-engineer the marks.

## GPA

Every row of the grade sheet (theory and practical are separate rows) gets a letter grade and a grade point on the IOE scale. The grade point rises steadily inside each band:

| Marks %   | Grade | Grade point |
| --------- | ----- | ----------- |
| 90 – 100  | A     | 4.0         |
| 80 – 89.9 | A-    | 3.7 – 3.99  |
| 70 – 79.9 | B+    | 3.3 – 3.69  |
| 60 – 69.9 | B     | 3.0 – 3.29  |
| 50 – 59.9 | B-    | 2.7 – 2.99  |
| 40 – 49.9 | C+    | 2.3 – 2.69  |

The GPA is the plain average of all rows' grade points, rounded to two decimals. Every row counts the same, whatever its full marks. The overall grade is read from the rounded GPA using the same table, so an average of 3.699 is printed as 3.70 with grade A-.

A sheet with a failed paper has no GPA and no overall grade. The failed row shows `NU` (not used) for its assessment marks and a `*` after its final marks, with no total and no grade.

A back-exam sheet lists only the papers that were retaken, but its GPA covers every row of those subjects, practical rows included. To reproduce one, fill in only those subjects together with their practical marks.

These rules were checked against real IOE grade sheets: two full regular sheets (GPA 3.09 and 3.7), a regular sheet with a failed paper (no GPA) and the back sheet that followed it (GPA 3.29).

## Subject Data

Subjects, credits and full marks are taken from the official IOE curriculum-structure pages ([ioe.tu.edu.np](https://ioe.tu.edu.np/pages/bachelor-2594)) and stored in `data/curriculum.json`. Pass marks are 40% of full marks.

To refresh the data after IOE updates its pages:

```
python tools/build_curriculum.py
```

The script downloads the 12 programme pages, checks every course's marks against its printed total, and rewrites `data/curriculum.json` and `data/curriculum-data.js`. Afterwards, bump the `?v=` number on the `curriculum-data.js` script tag in `index.html` so browsers load the new file.

## Project Structure

```
├── index.html                # Main application
├── assets/
│   └── logo.svg              # TU logo
├── data/
│   ├── curriculum-data.js    # Subject data loaded by the page (generated)
│   ├── curriculum.json       # Same data in readable form (generated)
│   ├── subject-data.js       # Old campus-routine data (no longer used)
│   └── subject.json          # Old campus-routine data (no longer used)
├── tools/
│   └── build_curriculum.py   # Rebuilds data/ from the official IOE pages
├── .github/workflows/
│   └── deploy.yml            # GitHub Pages deploy workflow
├── CNAME                     # Custom domain for GitHub Pages
└── README.md
```

## Setup

No build step required — just open `index.html` in a browser, or visit the live site.

## Author

**Bibek Subedi** — [bibeksubedi0001.com.np](https://bibeksubedi0001.com.np)
