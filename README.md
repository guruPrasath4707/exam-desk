<img src="docs/images/banner.webp" alt="Exam Desk. One plan a day: what to practise, what to revise, and what to skip.">

# Exam Desk

A study coach for one student with too many courses and one free hour. Tell it when your tests are and how you did, and it says what to study today, for how long, and why.

It runs on your own laptop, and your phone can reach it too. There is no account and no tracking, and your marks stay on your machine.

<img src="docs/images/today.webp" alt="The Today page: one thing to work on now, the next one beside it, and the minutes done so far">

<p align="center">
  <img src="docs/images/phone-today.webp" width="23%" alt="Today on a phone">
  <img src="docs/images/phone-recall.webp" width="23%" alt="The recall step on a phone: a question with a drawing, and a box for the answer">
  <img src="docs/images/phone-courses.webp" width="23%" alt="A grid of every unit of every course">
  <img src="docs/images/phone-marks.webp" width="23%" alt="Marks as tanks, with a line where the top grade starts">
</p>

<p align="center"><sub>Today, recalling a topic, all courses, marks. The semester in these pictures is invented.</sub></p>

## What it does

- **Plans your day.** 30 to 60 minutes, one topic first, and a list of what to skip for now.
- **Runs the sitting.** Read, recall, compare. It hides your notes, asks a real question, times you, and remembers what you missed.
- **Tells tested from believed.** A topic you only call solid looks different from one you proved on a question.
- **Sits a mock with you.** Timed, in the pattern of a real paper, from your own question bank. It shows where the marks went.
- **Warns you early.** If the time will not do, it says so while you can still change that, and how many minutes a day would.
- **Plans deadlines too.** A project becomes small steps beside your topics, in the same minutes.
- **Gives every test a target.** After each result the next target moves, and so does the plan.
- **Shows what you know.** One small bar per topic, for every unit of every course.
- **Files your material.** Drop everything into one folder. It reads the names, says where each file goes, and waits for your yes.
- **Starts a new semester from one file.** No code to change.
- **Looks after itself.** A backup every day, and a second copy on a USB drive if you want one.

## One sitting

Press Start, and the app takes one topic through three steps.

1. **Read** your notes on it once.
2. **Recall** them on an empty page. The notes are not hidden there, they are not sent at all.
3. **Compare** and tick what you had.

<img src="docs/images/compare.webp" alt="The compare step: what you wrote on the left, the question, its answer and the key points to tick on the right">

If your question bank has one on the topic, you answer it in step 2, and its result decides: weak, shaky or solid. You can rate yourself lower, never higher. What you missed comes first next time.

## Why this topic?

Fold back the corner of the page, and it shows the working.

<img src="docs/images/why.webp" alt="The back of the page: the marks, the need and the spare days that put this step first">

For a topic it is the marks it can bring, how weak you are, and how near the test is. Each repeat counts a little less, so no topic is forgotten. For a step of a project it is its share of the marks and the days to spare, as here.

That last rule came from a mistake. Every test passed, but over 25 simulated days the plan kept repeating four topics and ignored whole courses. It also said there was "enough time" when a third of the topics were never touched. Both are fixed, and a small version of the simulation now runs with the other tests.

## Set it up

You need Python 3.11 or newer.

1. Install the libraries.

   ```bash
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and fill in the two secrets.
3. Load the example semester, then start the app.

   ```bash
   python -m exam_desk load-semester examples/semester-example.yaml
   python -m exam_desk
   ```

4. Open <http://localhost:8000>.

The [setup guide](docs/setup.md) covers your own semester, your phone, backups and restoring.

## Documentation

- [Setup guide](docs/setup.md): every step, the phone, and backups.
- [Turning a paper into questions](docs/prepare-material.md): a routine for Claude Code, with your own files.
- [How it works](docs/how-it-works.md): the code, explained phase by phase.
- [Design](docs/design.md): the rules behind the plan and the marks, and what was decided against.

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Python, FastAPI, Jinja2 and SQLite, with plain SQL and plain CSS. No JavaScript: the Content-Security-Policy allows no scripts, so even the timer and the folding corner are CSS.

## Licence

The code is here to read, but no licence to use it is granted. If you want to use it, open an issue and ask first.

The fonts are not ours. Gabarito and STIX Two Math are under the SIL Open Font License, in the `OFL` files in `exam_desk/static/fonts/`.
