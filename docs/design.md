# Exam Desk design

Status: approved on 30 December 2026, with six changes included below. Phase 0 is done. Phase 1 is built and used. Phase 2 is built and waits for the owner to use it. The look was replaced and the daily plan built on 31 December 2026. The sitting, the inbox and the week were built on 1 January 2027, deadlines and honest time on 2 January. They wait for the owner to use them. The question bank (Phase 3), attempts (Phase 4) and timed mocks were built on 2 January 2027 as well.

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
                          |                      +-- question_image
                          |                      +-- attempt
                          +-- mark_component
                          +-- exam ---- exam_unit    which units an exam covers
```

| Table | Main columns |
|---|---|
| regulation | id, name |
| semester | id, regulation, number, dates, status (past, current, archived) |
| test_window | id, semester, name, first day, last day, source, confirmed or not: when tests are held, for the countdown |
| semester_result | semester number, SGPA, credits: finished semesters, for the CGPA. Separate, so an old semester needs no course list |
| course | id, semester, code, name, credits, syllabus version, code confirmed or not, scheme source, classes held, classes attended |
| unit | id, course, number, title, syllabus text, source, started or not |
| topic | id, unit, position, title |
| note_point | unit, topic, kind (summary, formula), text, file, page, status, wrong reason |
| material | unit, topic, kind (file, link, visual), sort (question paper, notes, slides, book, syllabus, other), title, path or address, fingerprint, source, date, campus, faculty, status, wrong reason |
| missing_item | unit, text, done date |
| question | unit, topic, text, marks, exam (FT-I to FT-IV, semester), type, answer, source, file, page, year, status, wrong flag |
| question_image | question, side (question or answer), position, file, description |
| key_point | question, position, text |
| topic_check | topic, day, result (weak, shaky, solid), minutes |
| sitting | topic, day, times of the three steps, what was typed, the rating it gave |
| missed_point | sitting, note point: what was not recalled |
| course_link | course, title, address |
| topic_note | what you will try with a topic that stays weak |
| pattern, pattern_part | a paper pattern: minutes, source, its parts |
| mock, mock_question | course, times, target, each question with its score and reason |
| attempt, attempt_point | question, sitting, times, what was typed, result (full, partial, failed), why marks were lost, the key points that were there |
| mark_component | course, name, group (internal, paper), weight, maximum, score, date |
| exam, exam_unit | course and test window, its own day, the units it covers |
| answer_checklist | mark value, text, source |
| grade | letter, lowest mark, source |
| setting | daily minutes, minutes per weekday, second backup folder |
| deadline, step, step_work | the date of a part, its steps with minutes, the work on them |
| day_plan | a day with other minutes than usual; 0 is a day off |

**Status** is always one of: unchecked, checked by me, confirmed by faculty.

**IDs** are written in the semester file, for example `s4-daa-u2-t03`. They are not built from the course code, so correcting a code breaks nothing.

**Reloading a semester file** adds and updates. If something disappears from the file, the app reports it and keeps the data.

**What owns what:** the file owns courses, units, topics and test dates. It may also bring a marking scheme and what each test covers, but only for a course that has none yet. The pages own marks, exams, dates and the started switch, so loading the file again never changes them.

**Course codes** come from the official curriculum. They live only in the private semester file, and stay marked unconfirmed until checked in the portal.

## Pages

| Page | Phase | What it does |
|---|---|---|
| Login | 0 | One key field |
| Today | Daily plan | Countdown, the plan with a reason for each topic, time check, a tile per course with its next target, the last seven days, what to skip, test dates |
| Courses | Redesign after 2 | Every unit of every course in one grid, progress by credits, past semesters |
| Course | 0, redesigned after 2 | Units as steps, what each unit holds, the paper mark needed, marks |
| Unit | 0 | Started switch and topics now; summary, material, missing list and questions as phases land |
| Backup | 0 | Back up now, download JSON, last backup time, second folder |
| Marks | 1 | All courses with the paper mark for the highest grade still possible; earlier semesters and CGPA |
| Course marks | 1 | Earned, lost, still reachable, what each grade needs, scores, attendance |
| Marking scheme | 1 | Parts, weights, maximum marks, and where the scheme was checked |
| Grades | 1 | Lowest mark for each grade, with its source |
| Add files and links | 2 | Files found in the unit's folder, uploads, links |
| File or link | 2 | Details, status, wrong reason, delete after asking |
| Notes | 2 | Summary and formula sheet, each point with its page; check, correct or mark wrong |
| Import | 2, 3 | Preview first, then confirm |
| Questions | 3 | A unit's questions without answers, import with preview |
| Question | 3 | Add or edit one question |
| Attempt | 4 | Question, your attempt, then answer and self-marking. Also inside a sitting |
| Shelf | 3.3 | A course's papers by year, notes by unit, syllabus and links. With three or more papers: what they asked, as history |
| What if | 5.3 | Possible scores and the paper mark each grade would need. Nothing is saved |
| Mocks | 5.1 | Patterns, start, the running paper, marking, the result |
| Mistakes | 4 | Questions whose last try was not full, by course and reason, each with "Try again" |
| Sitting | 1 January 2027 | Read, recall, compare, for one topic |
| Add material | 1 January 2027 | The inbox: what the app read from each file, and where it goes |
| Deadline | 2 January 2027 | One part: date, steps, work so far |
| Your time | 2 January 2027 | Minutes per weekday, days off |
| Topic | Daily plan | Start a sitting, its files, the rating, what you rated before |
| Test | Daily plan | One test window: the day and units of every course on one page |

A menu entry appears only when its phase is finished.

## Look

Chosen on 31 December 2026: "One thing now", with a grid of all units on the Courses page. It replaces the line map.

Three looks were weighed. The line map worked, but felt bare in use. "Highlighted syllabus" showed every unit at once, but still left the owner to choose where to start. "One thing now" makes that choice, and the grid adds the overview it lacks.

- **One field leads.** The Today page takes the colour of the course to study now. The next two courses wait beside it, below it on a phone.
- **Colours** belong to the course's place in the semester file. Eight flat colours, the same in light and dark, always with dark text. Neighbours are checked for colour-blind readers. A course is always named on or beside its colour. A ninth course and later ones are grey.
- **Started** is a filled block, **not started** a dashed one. The word or a tick says it too, so colour is never the only sign.
- **Marks** stand up like a tank out of 100: earned fills from the bottom, lost pushes down from the top, and a dashed line shows where the top grade starts. On one course the same sums lie down as a bar.
- **The folded corner** on Today turns the page over and shows the working behind the first topic. It is a `details` element with CSS, no script.
- **The gauge** beside the title fills with the minutes done today.
- **Dark violet** is for the countdown, the main button and what is next.
- **Type** is Gabarito, stored in the repo.
- Light and dark follow the device. There is no switch.
- No JavaScript, no CDN, and the Content-Security-Policy stays as it was.

### Today page rules

- **Countdown:** days to the first day of the next test. On test days it says the test is on. If the last day is not known, it never claims the exams are over.
- **The plan:** see "Daily plan rules". The first topic is the large field, with what its sitting holds.
- **Last seven days:** minutes per day against your own number, and how many topics are solid now and a week ago. No streaks and no points.

### Courses page rules

- **Tested or self-rated:** a solid topic counts as tested if a question was answered fully since it became solid. Otherwise it is solid only by your own word. The bar, the label and the counts tell them apart.
- **Grid:** a row per course, a column per unit number. Each box has one small bar per topic: solid, shaky, weak or not practised, and the count in words. On a phone "3/7" means 3 of 7 topics are solid. The states are the ones the plan uses.
- **Progress:** each course counts its credits by the share of its units started. Credits without a unit list are left out, and the page says how many. It measures what is started, not what is known.

Marks for one course:

```
Algorithms              scheme UNCONFIRMED
Earned 18.5   Lost 4   Internals still possible 56/60
Paper mark for O: 66 out of 75
  if you score everything still left
O starts at 91 (regulations, R 8.1)
How the university normalises marks is
unpublished, so 91 here may not be an O.
```

When O is out of reach:

```
Earned 21   Lost 12   Internals still possible 48/60
O is not possible.
Highest grade still possible: A+
Paper mark for A+: 62 out of 75
  if you score everything still left
```

## Marks rules

- Lost = weight x (maximum - score) / maximum, added up over graded components only.
- Paper mark for a grade = ceil((lowest mark of the grade - (internal weight - lost)) x paper maximum / paper weight), and never below 0.
- Lowest marks, from regulation R 8.1: O 91, A+ 81, A 71, B+ 61, B 56, C 50. They are stored with their source and can be edited.
- **Target grade** = the highest grade whose paper mark is not above the paper maximum. The page shows it with its paper mark. If it is not O, the page first says "O is not possible".
- If even C is out of reach, the page says so and shows no paper mark.
- Sums use Python's `Fraction`, which stays exact where decimals cannot (50 marks split over 3 tests). Numbers are rounded only for display.
- A scheme starts from one of three kinds: theory, theory with practical, project. You choose how many unit tests count, because that is not confirmed. They share the CLA-1 weight equally, as the regulations take their average.
- A weight can be a fraction such as 50/3.
- If the weights do not add up to 100, the page says so and shows no paper mark.
- No paper: show the highest total still possible (100 - lost) and the grade it gives.
- Once the paper is graded, show the total and its grade.
- Every marks page says that rounding and normalisation are unpublished.

## Sitting rules

Start opens a sitting of three steps: read, recall, compare. Recalling before looking again is the part that makes it stick, so the app does not offer a way past it.

- **Order:** a new or weak topic starts with reading. A shaky or solid one starts with recall, because reading first only feels like knowing.
- **Hidden:** the recall page holds no notes at all, not even hidden ones. It says how many points there are.
- **Question:** if the topic has questions, recalling brings one: never tried first, then failed, then the oldest. Its answer, key points and answer pictures are not in the page, and their addresses are refused until you go on.
- **Result of a question:** full, partial or failed, and never better than the key points you ticked. If marks were lost you say why: did not know it, forgot a step, careless slip, ran out of time, misread it.
- **Compare:** you tick each point you had. What you missed comes first the next time.
- **Rating with a question:** full is solid, partial is shaky, failed is weak. You can rate lower, not higher. One sitting gives one rating.
- **Rating without one:** every point and a question solved elsewhere without help is solid. Half the points, or the question, is shaky. Less is weak. Without the question a topic is never solid, because tests ask for solving.
- **No notes on the topic:** you compare with your file or book and choose the rating yourself.
- **Minutes** are timed from Start, and you can correct them. Nothing else has to be typed.
- An unfinished sitting stays open until the end of its day. Stopping it saves nothing.
- Taking a rating back removes the sitting and what it missed.

## Visuals

The first one is the recursion tree, at `/visuals/recursion-tree`. Topic pages link to it when their title names recurrences, divide and conquer, merge sort or binary search.

- Each step is its own page, drawn as SVG on the server. The address holds the step, so Back works.
- You predict the work of a level before it appears, and at the end how the sum grows.
- A table below holds the same numbers as the drawing.
- Four recurrences show the three cases: every level equal, the leaves decide, the root decides.

## Mock rules

- **Pattern:** you copy it from a real paper: parts, questions, how many to answer, marks, minutes, and which paper it was. The app ships without one and does not guess it.
- **Questions** come from your bank, by exact marks, for the units you tick: never tried first, then failed, then the oldest, spread over the topics. If there are too few, the page says how many are missing for each part, and nothing starts. Multiple choice stays out.
- **Time** is kept by the server. The page shows the end and, at each load, what is left. It loads itself once more when the time is over.
- **Answers** are not sent before you hand in. You answer on paper and mark it yourself, with a reason wherever marks went.
- **Result:** score, the target for the best grade still possible, marks lost by reason, and topics from the weakest up. Questions you should have answered and did not count as "not answered".
- **Ratings:** each topic gets one: all marks solid, half or more shaky, less weak. The time is shared by marks, and counts until the end of the mock at most.
- A mock never changes your real marks.

## Inbox rules

Everything new goes into `sources-private/inbox/`, or comes from the phone on the Add page.

- The app reads the file name, the folder names and the headings of a notes text. It cannot look inside a PDF or a photo, and the page says so.
- It looks for the course (its code, its initials, the word in its id, words of its name), then the unit number, then words of unit and topic titles.
- Every guess comes with its reason. It is ticked at first only if the name gives the course and nothing disagrees.
- It also suggests what the file is: question paper, notes, slides, book or syllabus. You confirm or correct everything on one page.
- Nothing moves until you confirm. Then the file is copied, the fingerprint of the copy is checked, and only then the original goes. Names never change, and a different file with the same name is never replaced.
- A text in the notes format shows how many points it holds, and they are imported when you confirm. With a mistake in it, it stays where it is.
- Files leaving the inbox do not count as vanished for the backup.

## Daily plan rules

Built on 31 December 2026, before the question phases, because it needs only topics. Goal: the best grade in every graded course with as little study time as possible.

**One topic is one sitting** (see "Sitting rules"). Its rating is weak, shaky or solid, and that is all the plan needs. When attempts on questions land, they feed the same rating.

**Order** = marks x weakness x need / turn / days.

| Part | Meaning |
|---|---|
| marks | Weight of the course's next test, shared by the topics it covers. Without a marking scheme it is taken as 10 and marked as a guess |
| weakness | Never practised 1, weak 3/4, shaky 3/5, solid 3/10 |
| need | 1, plus how far the last graded part was below its target, as a share |
| turn | 1, plus one for each earlier day it was practised, up to 3. Each repeat brings less, so topics never touched get their turn |
| days | Until the test, at least 1 |

Each task taken makes its course a quarter less urgent for that day, which mixes courses. The plan never goes over your minutes (45 at first, 20 to 180 possible). A shorter task may fill the rest.

**Your time.** The page "Your time" holds minutes per weekday and days off. The plan and the time check use the real minutes of each day. "One more topic" on the finished page makes room for today only.

**Own times.** Once you have five sittings on topics of one kind (new, weak, shaky, solid), the median of your own minutes replaces the estimate, but never with less than half of it. Until then the pages say "estimate".

**Stuck.** After three weak days in a row the topic page stops giving the same advice. It suggests another source, a worked example or asking, and keeps a note of what you will try.

**When a topic comes back:** weak after 1 day, shaky after 2, solid after 3, 7, 14 and 30 days in a row. Never later than half the days left to the test, rounded down, at least 1. Several ratings on one day count as one step, and the last one wins.

**Which test counts:** the next one of that course that is not graded and not over. The final covers every unit, so it counts only once no unit test is left. If the units of a test are not set, the started units count, or the first one. The page says so.

**Skip for now** always says why: no time today, not due yet, not in the next test, or not planned (0 credits, no topics, no test).

**Is there enough time?** A new or weak topic is taken as 45 minutes until ready (learn 20, repeat 15, revise 10), shaky as 25, solid as 10 if it comes back before the test. The page compares this with your minutes for each coming test and warns about the tightest. These are estimates, not measurements.

A simulation decided two of these numbers. With 30 minutes until ready, the page said "enough time" although a third of the topics were never touched. Without "turn", four topics with many marks crowded out two whole courses.

**Credits are not in the order, on purpose.** Weighing them when time is short was tried on 2 January 2027. With courses of 4, 4, 4 and 3 credits it changed nothing. With an exaggerated difference it left a whole course untouched.

### Deadlines

Every ungraded part of a scheme that is neither a unit test nor the paper can have a date and steps: projects, practicals, reports, CLA-2.

- A step is one line with its minutes. You log work on it and say if it is finished. Its rest is the estimate minus the work, but at least 10 minutes.
- Only the first open step of a part is planned, at most 30 minutes before something else may have its turn. Under 15 minutes it waits for the next day.
- **Order** = marks x need / spare days. The marks are the part's weight by the share of its minutes. The spare days are the days until it is due, minus the days that its own work takes. So a project of 20 hours moves up weeks before its date, and a report of one hour does not.
- Steps and topics share the same minutes, and the time check adds both up.
- A part without a date is listed with "No date yet". An overdue part stays until its mark is entered.

### Targets and what happens after a test

- The marks you can still lose are spread evenly over everything not graded yet. So every part has a target: (91 - earned) / open marks, for the best grade still possible.
- After a test the page shows the score beside the target it had, for 14 days, and the new target for the next one.
- Below the target: the course gets more need, and solid topics from that test count as shaky until you practise them again.
- When O is out of reach the page says so at once, and the targets switch to the best grade left.
- When a test is over and has no score, the page asks for it.
- The first part with "test" in its name belongs to the first test window, and so on. The paper belongs to the final. A window is the final if the file says `final: yes`. If no window says anything, it is the last one, if its name contains exam, final or semester.

## Maths

Formulas are written in LaTeX between `$` signs. The server turns them into MathML, which browsers show without JavaScript. This replaces the earlier plan to use KaTeX, because KaTeX needs scripts and the Content-Security-Policy allows none.

The converter is not trusted: it copies some text through and silently drops what it does not know. So `notes.py` lets only known maths tags out. A formula that cannot be read completely is shown as typed, marked "Formula not readable", and named in the import preview.

## Images in questions and answers

- Written as `![what it shows](file.png)` in the question or answer text. The file sits in the unit's folder. The description is required, because screen readers use it.
- PNG, JPEG, WebP and GIF. No SVG, because it can carry scripts.
- Every image needs a login, like everything else.
- While you attempt a question, the page holds only the question's images. It says that the answer has images only after you submit.
- An answer image has its own address under the attempt, `/attempts/<id>/images/<id>`. The server refuses it until that attempt is submitted, so knowing the address does not help.
- The edit page for a question shows its answer text, and the names of its pictures. It does not show answer pictures, so their only address is under an attempt.
- An import whose image file is missing says so in the preview and does not save that question.

## Files and backup

- All files live in `sources-private/<course code>/unit-<n>/`. The app reads them there and also saves uploads there, under their own names. If a different file with that name exists, it refuses and asks.
- A fingerprint of each file finds it again if a folder moves, for example after a course code was corrected.
- PDF, images and plain text open in the browser. Everything else, also web pages and SVG, is only offered as a download, because it could carry scripts.
- Marking something wrong hides it from the lists and counts, with the reason, until the reason is cleared.
- Deleting in the app asks once, then deletes the file.

**Backups hold a complete copy of all current files, which never expires.** Only old database copies and deleted files expire.

| Part | What it holds | Kept |
|---|---|---|
| `files/current/` | Every file in `sources-private/` and `data/semesters/`, as ordinary files | Always |
| `files/deleted/<date>/` | Files you deleted or replaced | 14 days |
| `daily/` | One safe database copy per day | The last 14 |
| `manual/` | Zips from "Back up now", each with the database, JSON and all files | Until you delete them |

- The daily backup runs on the first use of each day, also if the app was left running.
- The second folder gets the same parts, and is filled as soon as you set it. If a copy fails, every page shows a warning.
- If more than half of the backed-up files in `sources-private/` or `data/semesters/` vanish at once, the copies are kept and you are warned. That is more likely an accident than a wish. They are listed in `files/kept.json` and stay kept, however many new files arrive, until you put them back or delete the copies yourself.
- If a folder cannot be opened, nothing in its copy is changed.
- Each install has its own id, and writes it into the second folder. A folder that holds another install's backup, or one that does not say whose it is, is refused and left untouched. This is checked at every backup, because another drive can get the same letter. A restored install keeps its id, so it can go on using its folder.
- A file that cannot be read keeps its old copy.
- Restore is a command. It takes a whole backup folder, a zip or one database copy. It refuses to write over a database that has data or over a file that differs, and checks this before writing anything.
- A backup is taken before every migration.

## Import formats

Both are Markdown, previewed before saving. An AI can prepare them ahead of time, but the app never calls one.

- **Notes:** as below. An empty line ends a point, and every point ends in its file and page. If one point has no source, nothing is imported. A line with `##` names the topic, by title or id. Points that are there already are left out, also if capitals or spacing differ. The preview names files that are not in the unit's folder and formulas that cannot be shown.

```
# Summary

## Drying
Green tea is not rolled. [handout.pdf p. 12]

# Formulas

$$m = \frac{w}{d}$$ [handout.pdf p. 14-15]

# Missing
- A past question about drying
```

  Texts in the unit's folder whose names start with `summary` or `formulas` and end in `.md` are offered by themselves.
- **Questions:** as below. `unit`, `marks` and the question text are required. Anything else left out is shown as missing, never filled in.

```
## Question
unit: ex1-tea-u1
topic: ex1-tea-u1-t02
type: problem
marks: 8
exam: FT-I
year: 2030
source: Class test paper
file: ct1-2030.pdf
page: 2

Explain how this rack dries the leaves.
![Side view of a drying rack with three shelves](rack.png)

### Answer
Air moves up through each shelf.
![Arrows showing the air path](rack-answer.png)

### Key points
- Air enters below
- Each shelf slows it
```

`type` is one of: mcq, short, problem, derivation, trace, design. The preview refuses an unknown unit, topic or type, and a topic from another unit.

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
  plan.py           the daily plan, sums only: no web, no database
  inbox.py           guesses where a new file belongs, same rule
  pages/            one file per area
  templates/
  static/           own CSS and icon, and two fonts with their licences
examples/semester-example.yaml     made up
tests/
docs/
data/               ignored by git: database, backups, real semester files
sources-private/    ignored by git: your files
```

Marks and plan sums are separate from the web code so you can read, test and explain them alone.

**Libraries:** FastAPI, Uvicorn, Jinja2, python-multipart, itsdangerous (signed cookies), PyYAML, python-dotenv, markdown-it-py with mdit-py-plugins (Markdown), and latex2mathml (maths). Tests use pytest and httpx2. So far no page needs JavaScript, so HTMX is not in the repo yet.

## Tests per phase

| Phase | Must pass |
|---|---|
| 0 | Every route and file refuses a logged-out request; a backup restores into an empty database; a file added 40 days ago restores from the main and the second folder; a deleted file goes after 14 days; another install's backup folder is refused and unchanged; files that vanish many at once stay; reloading a semester file changes no IDs; empty secrets stop the start |
| 1 | Lost 0, 2, 4, 6, 9, 10 give 59, 62, 66, 70, 75, not possible; nothing graded gives 59; lost 10 gives A+ at 59, 19 gives A+ at 75, 20 gives A at 59, 50 gives C at 75, 51 gives no passing grade; a course with no paper shows 100 - lost |
| 2 | Files need a login; original names are kept; a wrong item is hidden; backups contain files |
| 3 | Importing the same file twice adds nothing; unit, topic, type, file and page are kept; a missing image is refused; images need a login |
| 4 | The page before submitting contains neither the answer nor its images, and their addresses are refused; mastery follows the latest attempt |
| Sitting | The recall page holds no notes; the ticks give the rating; missed points come first; an unfinished one waits; taking back removes it |
| Inbox | Nothing moves before confirming; no guess without a reason; nothing is replaced; filing many files is no accident for the backup |
| Mocks | No answer before handing in; the server keeps the time; missing questions are counted; one rating per topic; real marks unchanged |
| Daily plan | Exam today, no exam set, past exam, solid topic; what a test covers; the plan stays inside the minutes; every topic is touched before repeats pile up; targets move after a score; loading a semester file never overwrites a scheme |

## Changes to existing files in Phase 0

- `.env.example`: add `EXAM_DESK_SESSION_SECRET`.
- `.gitignore`: add SQLite side files (`*.db-*`) and backup zips.
