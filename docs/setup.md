# Setting up Exam Desk

The short version is in the [README](../README.md#set-it-up). This page has every step, the phone, backups and restoring.

## Install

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

Put everything new into `sources-private/inbox/`. Then open Add in the app: it shows what it read from each file name: the course, the unit and what kind of file it is. Correct what is wrong and confirm. On the phone, upload from the same page.

Names with the course and the unit work best, like `EX101T unit 2.pdf`. The files end up in `sources-private/<course code>/unit-<n>/`, and you can also put them there yourself.

Questions from a paper can be prepared by a Claude Code session on your laptop: see [Turning a paper into questions](prepare-material.md).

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
