# Exam Desk

A personal exam preparation app: internal marks tracker, question bank and mock papers.

Built so far: login, courses, units, backups, marks, material library, daily plan. The plan is in [docs/design.md](docs/design.md).

## Access

The code is visible here, but no licence to use it is granted.
If you want to use it, ask the owner first by opening an issue.
The fonts in `exam_desk/static/fonts/` are not ours. Gabarito and STIX Two Math have their own licence, the SIL Open Font License, in the `OFL` files there.

Study material, marks and keys are not stored in this repository.

## Set up

You need Python 3.11 or newer.

1. Make an environment and install the libraries.

   Windows:

   ```
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements-dev.txt
   ```

   Linux or macOS:

   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   ```

2. Copy `.env.example` to `.env` and fill in the two secrets. The app will not start without them.
3. Put your semester file in `data/semesters/`. Start from `examples/semester-example.yaml`.
4. Load it, then start the app.

   ```
   python -m exam_desk load-semester data/semesters/your-file.yaml
   python -m exam_desk
   ```

5. Open <http://localhost:8000>.

The semester file can also hold the test dates (`test_windows`). They drive the countdown on the Today page.

It can hold marking schemes and what each test covers too, so a new semester needs only its file. Set the old semester's `status` to `past`.

After changing the semester file, run `load-semester` again. It adds and updates, and never deletes.

## Study material

Put files in `sources-private/<course code>/unit-<n>/`, for example `sources-private/EX101T/unit-1/`. Open the unit in the app and it offers to list them. You can also upload from the phone.

Notes are imported from a text where every point ends in its file and page. The Import page of a unit shows how to write one.

## Updating

After `git pull`, install the libraries again, because an update can need new ones:

```
pip install -r requirements-dev.txt
```

## Phone

The app only accepts connections from the laptop itself. Tailscale brings the phone in.

1. Install Tailscale on both devices and log in to the same account.
2. Turning on HTTPS publishes the laptop's Tailscale machine name in a public list. Rename the machine first if its name says anything about you.
3. On the laptop:

   ```
   tailscale serve --bg 8000
   ```

4. Open the `https://...ts.net` address it prints on the phone.

Use `serve`, never `funnel`: `funnel` would put the app on the public internet.

## Backups

On the first use of each day the app updates `data/backups/`:

- `files/current/` is a complete copy of `sources-private/` and `data/semesters/`. It never expires.
- `files/deleted/` keeps files you deleted or replaced for 14 days.
- `daily/` keeps the last 14 copies of the database.

Set a second folder on the Backup page, for example a USB drive. It gets the same complete copy. The app refuses a folder that holds another install's backup, and changes nothing in it.

Moving to a new laptop? Restore first, then set the second folder.

If more than half of your files vanish at once, their copies are kept and every page warns you. Put the files back, or delete the copies from `files/current/` in each backup folder if you meant it.

"Back up now" makes one zip with everything. These zips are never deleted for you, so clear old ones when they take too much space.

`.env` is in no backup. Keep your access key somewhere safe.

To restore, stop the app and move `data/exam_desk.db` away. Then give it a backup folder or a zip:

```
python -m exam_desk restore path/to/backup
```

To get back one file, copy it by hand from `files/current/` or `files/deleted/`.

## Tests

```
python -m pytest
```
