# Exam Desk

A personal exam preparation app: internal marks tracker, question bank and mock papers.

Built so far: login, courses, units, backups. The plan is in [docs/design.md](docs/design.md).

## Access

The code is visible here, but no licence to use it is granted.
If you want to use it, ask the owner first by opening an issue.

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

After changing the semester file, run `load-semester` again. It adds and updates, and never deletes.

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

- A copy of the database is made on the first use of each day. The last 14 are kept in `data/backups/daily/`.
- "Back up now" on the Backup page makes a zip with the database and a JSON copy.
- Set a second folder there, so a broken laptop does not take the backups with it.
- To restore, stop the app, move `data/exam_desk.db` away, then:

  ```
  python -m exam_desk restore path/to/backup.zip
  ```

## Tests

```
python -m pytest
```
