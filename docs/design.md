# Exam Desk design

Status: approved on 30 December 2026. Phase 0 is built and waits for the owner to use it.

## What it is for

One place that holds what each exam asks, where that claim came from, whether you answered it unaided, and what it is worth to your grade. It must work for later semesters without code changes, and without AI.

It is not a notes app, a flashcard app or a portal viewer. Notes can stay in Obsidian and loose facts go to Anki.

## Approaches considered

| Way | Good | Bad |
|---|---|---|
| **Plain `sqlite3` with SQL files (chosen)** | You already know SQL, every query is visible, few dependencies | A little more typing per page |
| SQLAlchemy with Alembic | Less SQL, migrations generated for you | Two more systems to learn, and hard to fix alone |
| Markdown files as the record | Easy to edit anywhere | Weak for attempts, marks and the queue, which are the point |

## How you reach it

The app listens on `127.0.0.1` only. For the phone, `tailscale serve` on the laptop forwards your private Tailscale address to it over HTTPS.

- Nothing else on the college network can reach it.
- Offline use on the phone (Phase 10) needs HTTPS, so this avoids changing the setup later.
- Turning on HTTPS puts the laptop's Tailscale machine name in a public certificate log. Give the machine a plain name first. The app itself stays private.
- The laptop must be awake for the phone to connect, until Phase 10.

## Login

- Everything except the login page needs a login, including files, styles and scripts. The check sits in front of all routes, so a new page is locked by default.
- FastAPI's automatic `/docs` pages are switched off.
- After 5 wrong keys, a wait that doubles each time, up to 15 minutes. It is counted for the whole app, because all phone requests arrive through Tailscale.
- The cookie lasts 14 days, is not readable by scripts, and is not sent from other sites. Forms from other sites are refused.

## Tables

```
regulation > semester > course > unit > topic
                          |       |
                          |       +-- note_point     one point of a summary or formula sheet
                          |       +-- missing_item   what the unit still lacks
                          |       +-- material       file or link
                          |       +-- question --+-- key_point
                          |                      +-- attempt
                          +-- mark_component
                          +-- exam ---- exam_unit    which units an exam covers
```

| Table | Main columns |
|---|---|
| regulation | id, name |
| semester | id, regulation, number, dates, status (past, current, archived), SGPA and credits for past ones |
| course | id, semester, code, name, credits, syllabus version, code confirmed or not, scheme source, classes held, classes attended |
| unit | id, course, number, title, syllabus text, source |
| topic | id, unit, position, title |
| note_point | unit, topic, kind (summary, formula), text, file, page, status |
| material | unit, topic, kind (file, link, visual), title, path or address, fingerprint, source, date, campus, faculty, status, wrong flag and reason |
| missing_item | unit, text, done date |
| question | unit, topic, text, marks, exam (FT-I to FT-IV, semester), type, answer, source, year, status, wrong flag |
| key_point | question, position, text |
| attempt | question, times, on paper or typed, text, result (full, partial, failed), why marks were lost |
| mark_component | course, name, group (internal, paper), weight, maximum, score, date |
| exam | course, kind, date, date confirmed or not |
| answer_checklist | mark value, text, source |
| setting | daily minutes, O cut-off and its source, second backup folder |

**Status** is always one of: unchecked, checked by me, confirmed by faculty.

**IDs** are written in the semester file, for example `s4-daa-u2-t03`. They are not built from the course code, so correcting a code breaks nothing.

**Reloading a semester file** adds and updates. If something disappears from the file, the app reports it and keeps the data.

**What owns what:** the file owns courses, units and topics. The pages own marks, exams and dates.

## Pages

| Page | Phase | What it does |
|---|---|---|
| Login | 0 | One key field |
| Courses | 0 | This semester's courses; past semesters below |
| Course | 0 | Units with counts of notes and questions; zero is shown as "none yet" |
| Unit | 0 | Topics now; summary, material, missing list and questions as phases land |
| Backup | 0 | Back up now, download JSON, last backup time, second folder |
| Marks | 1 | All courses: earned, lost, still reachable, paper mark needed |
| Course marks | 1 | Edit components and scores, attendance, scheme source |
| Import | 2, 3 | Preview first, then confirm |
| Question | 3 | Add or edit one question |
| Attempt | 4 | Question, your attempt, then answer and self-marking |
| Mistakes | 4 | Failed and partial attempts with reasons |
| Today | 5 | The queue; becomes the home page |
| Exams | 5 | Dates, units covered, daily minutes |

A menu entry appears only when its phase is finished.

Today, on a phone:

```
Today                      60 min planned
-----------------------------------------
1  DAA, Unit 2      15 marks    27 min
   Not attempted. FT-I in 9 days
   [ Attempt ]
2  PQT, Unit 1       8 marks    15 min
   Failed last time. FT-I in 7 days
   [ Attempt ]
-----------------------------------------
Does not fit today: 6 questions, 71 min
   [ Show them ]
```

Marks for one course:

```
Algorithms              scheme UNCONFIRMED
Earned 18.5   Lost 4   Still reachable 56/60
Paper mark needed: 66 out of 75
  if you score everything still left
O cut-off 91 (unofficial)
University rounding and normalisation are
unpublished, so 91 here may not be an O.
```

## Marks rules

- Lost = weight x (maximum - score) / maximum, added up over graded components only.
- Paper mark needed = ceil((cut-off - (internal weight - lost)) x paper maximum / paper weight).
- Sums use Python's `Fraction`, which stays exact where decimals cannot (50 marks split over 3 tests). Numbers are rounded only for display.
- If the weights do not add up to 100, the page says so and shows no paper mark.
- No paper: show the highest total still possible.
- Once the paper is graded, show the total.

## Queue rules

Order = marks x weakness x need / days, as in the build prompt. Four cases it leaves open:

| Case | Choice |
|---|---|
| "Half the days left" is not whole | Round down, minimum 1 |
| No exam date at all for a course | Never guess one. List its questions last under "No exam date set", with a link to add it |
| A course with no semester exam | Its report or viva date is its last exam. After that it leaves the queue |
| How long a question takes | Marks x 1.8 minutes, from 50 marks in 90 minutes (unconfirmed, editable) |

A submitted attempt that is not marked yet stays at the top until you mark it.

## Files and backup

- All files live in `sources-private/<course code>/unit-<n>/`. The app reads them there and also saves uploads there, under their own names. If a different file with that name exists, it refuses and asks.
- A fingerprint of each file finds it again if a folder moves.
- Deleting in the app asks once, then deletes the file. A copy stays in backups for 14 days.
- Daily backup on the first use of each day, also if the app was left running: a safe database copy, plus any new files from Phase 2 on. The last 14 are kept.
- "Back up now" makes one zip: database and JSON, and files from Phase 2 on.
- If the second folder is set, each backup is copied there. If that fails, every page shows a warning.
- Restore is a command. It refuses to write over a database that has data.
- A backup is taken before every migration.

## Import formats

Both are Markdown, previewed before saving. An AI can prepare them ahead of time, but the app never calls one.

- **Summary points:** one block per point, ending in `[file.pdf p. 12]`. A point without a file and page is refused.
- **Questions:** one heading per question, then `marks:`, `exam:`, `year:`, `source:`, the answer and the key points. An empty answer stays empty and is shown as missing.

Answer checklists for 2, 8 and 15 marks start empty. You fill them from faculty advice, with the source.

## Folders

```
exam_desk/
  __main__.py       start, load-semester, backup, restore
  config.py         reads .env, refuses empty secrets
  db.py             connection and migrations
  migrations/       0001_foundation.sql, 0002_...
  auth.py           login, cookie, rate limit
  semester.py       loads a semester file
  backup.py
  render.py         turns templates into pages
  web.py            builds the app
  marks.py          sums only: no web, no database
  revision.py       queue sums only: no web, no database
  pages/            one file per area
  templates/
  static/           own CSS, HTMX and KaTeX files kept locally
examples/semester-example.yaml     made up
tests/
docs/
data/               ignored by git: database, backups, real semester files
sources-private/    ignored by git: your files
```

Marks and queue sums are separate from the web code so you can read, test and explain them alone.

**Libraries:** FastAPI, Uvicorn, Jinja2, python-multipart, itsdangerous (signed cookies), PyYAML, python-dotenv, and markdown-it-py from Phase 2. Tests use pytest and httpx2. HTMX and KaTeX (maths) are ready-made files stored in the repo with their licences, so pages work without the internet. Each is added in the first phase that needs it; Phase 0 uses no JavaScript.

## Tests per phase

| Phase | Must pass |
|---|---|
| 0 | Every route and file refuses a logged-out request; a backup restores into an empty database; reloading a semester file changes no IDs; empty secrets stop the start |
| 1 | Lost 0, 2, 4, 6, 9, 10 give 59, 62, 66, 70, 75, not possible; nothing graded gives 59; a course with no paper shows 100 - lost |
| 2 | Files need a login; original names are kept; a wrong item is hidden; backups contain files |
| 3 | Importing the same file twice adds nothing |
| 4 | The page before submitting does not contain the answer; mastery follows the latest attempt |
| 5 | Exam today, no exam set, past exam, fully mastered question |

## Changes to existing files in Phase 0

- `.env.example`: add `EXAM_DESK_SESSION_SECRET`.
- `.gitignore`: add SQLite side files (`*.db-*`) and backup zips.
