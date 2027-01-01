# Exam Desk: rules for every session

A personal exam preparation app for one owner. Design: `docs/design.md`.
This file is public. Never put marks, names, campus or other personal details in it.

## Stack
- Python, FastAPI, Jinja2, HTMX, SQLite. No TypeScript, no Node build step.
- Plain `sqlite3` and SQL files. No ORM.
- Keep the code simple enough for the owner to run, change and explain without AI help.
- Read current library documentation before using a library. Pin versions.

## Safety
- The repo is public. Never commit keys, `.env`, databases, marks, study material, past papers, `data/` or `sources-private/`.
- Before every commit, run `git status` and read the file list. Ask before pushing.
- Commits carry only the owner's name: set `user.name` and `user.email` from the owner's own commits. No AI co-author lines, session links or generated-by notes.
- One owner login, checked on the server. The key is `EXAM_DESK_ACCESS_KEY`, compared in constant time, failed tries rate limited. Cookies are signed with `EXAM_DESK_SESSION_SECRET`. Refuse to start if either is empty.
- Every page and file needs the login. New routes are locked by default.
- Never listen on all interfaces. No public hosting.
- Never ask for, store or use university portal passwords. No portal scraping.

## Content
- Never invent syllabus content, answers, marking rules or dates. Show missing things as missing.
- Summaries cite file and page on every point and stay "unchecked" until the owner checks them.
- If a page cannot be read, say so. Do not guess it.
- Notes for import follow the format in `docs/design.md` ("Import formats"). Write them to `sources-private/<course code>/unit-<n>/summary.md`, and never write them straight into the database.
- Never rename or rewrite the owner's files. Do not get around logins or paywalls.
- Link to VisuAlgo and videos. Do not copy or embed their files.

## Product
- No ads, payments, streaks, points or AI chat. The running app never depends on a live AI.
- Every page works on a phone, has labels and keyboard controls, and never uses colour as the only signal.
- Every visual asks for a prediction before showing the next step and has a text step table.
- An answer is not sent to the browser until an attempt is submitted.
- The look is "One thing now" (`docs/design.md`, "Look"): one large field in the colour of the course to study. Reuse its pieces in `parts.html` and `style.css`. Text on a course colour is always dark.
- Styles are plain CSS, charts are inline SVG, fonts are files in the repo. No CDN. Do not loosen the Content-Security-Policy.
- Do not build: portal scraping, a code judge, an MCQ test series, AI as final grader, peer features.

## Way of working
- One phase at a time. A phase is done when its tests pass and the owner has used it. Then stop, explain the code, and wait.
- No placeholder buttons or half features. If time runs out, stop at a finished phase.
- IDs never change. Schema changes go through numbered migration files.
- Update `sources-private/coverage.md` after each phase, if it is present on this machine.
- Tag a release after each phase. No changes during test windows.
