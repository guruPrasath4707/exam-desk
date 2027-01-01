<img src="docs/images/banner.webp" alt="Exam Desk. One plan a day: what to practise, what to revise, and what to skip.">

# Exam Desk

A study coach for one student with too many courses and one free hour. Tell it when your tests are and how you did, and it says what to study today, for how long, and why.

It runs on your own laptop, and your phone can reach it too. There is no account and no tracking, and your marks stay on your machine.

<img src="docs/images/today.webp" alt="The Today page: one topic to practise now, the next one beside it, and a warning that time is short">

<p align="center">
  <img src="docs/images/phone-today.webp" width="23%" alt="Today on a phone">
  <img src="docs/images/phone-topic.webp" width="23%" alt="A topic with three buttons: weak, shaky, solid">
  <img src="docs/images/phone-courses.webp" width="23%" alt="A grid of every unit of every course">
  <img src="docs/images/phone-marks.webp" width="23%" alt="Marks as tanks, with a line where the top grade starts">
</p>

<p align="center"><sub>Today, one topic, all courses, marks. The semester in these pictures is invented.</sub></p>

## What it does

- **Plans your day.** 30 to 60 minutes, one topic first, and a list of what to skip for now.
- **Asks for one tap.** Weak, shaky or solid. That decides when a topic comes back.
- **Warns you early.** If the time will not do, it says so while you can still change that, and how many minutes a day would.
- **Gives every test a target.** After each result the next target moves, and so does the plan.
- **Shows what you know.** One small bar per topic, for every unit of every course.
- **Keeps your material together.** Files, links and notes by unit, each with its source and page.
- **Starts a new semester from one file.** No code to change.
- **Looks after itself.** A backup every day, and a second copy on a USB drive if you want one.

## Why this topic?

Fold back the corner of the page, and it shows the working.

<img src="docs/images/why.webp" alt="The back of the page: marks times weakness times need, divided by turn and days">

Marks and weakness push a topic up, and a near test does too. Each repeat counts a little less, so no topic is forgotten.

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
- [How it works](docs/how-it-works.md): the code, explained phase by phase.
- [Design](docs/design.md): the rules behind the plan and the marks, and what was decided against.

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Python, FastAPI, Jinja2 and SQLite, with plain SQL and plain CSS. No JavaScript: the Content-Security-Policy allows no scripts, so even the folding corner is CSS.

## Licence

The code is here to read, but no licence to use it is granted. If you want to use it, open an issue and ask first.

The fonts are not ours. Gabarito and STIX Two Math are under the SIL Open Font License, in the `OFL` files in `exam_desk/static/fonts/`.
