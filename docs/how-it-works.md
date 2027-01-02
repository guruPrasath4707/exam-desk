# How the code works

Written so you can explain it yourself. Updated after each phase.

## Phase 0: what happens when you open a course

1. `python -m exam_desk` runs `main()` in `__main__.py`. With no command it calls `start()`.
2. `config.py` reads `.env`. If a secret is empty it raises `ConfigError` and nothing starts.
3. `create_app()` in `web.py` first calls `db.migrate()`, so the tables are up to date. Then it connects the parts and makes today's backup.
4. The browser asks for `/courses/s4-pqt`. Before any page code runs, the request passes three checks:
   - **Host name.** Only `localhost`, `127.0.0.1` and Tailscale names are accepted.
   - **Cookie.** The signature is checked. A changed cookie counts as no cookie.
   - **`guard()` in `auth.py`.** Not logged in means no page.
5. `show_course()` in `pages/courses.py` runs two SQL queries and passes the rows to `course.html`.
6. `page()` in `render.py` adds backup warnings and builds the HTML.

## The ideas worth knowing

**Locked by default.** `guard()` sits in front of everything and lets only `/login` through. A new page needs no extra code to be safe. The other way round, marking each private page, fails the day you forget one.

**Signed cookie.** The cookie says "owner: true" in readable form. What protects it is a signature made with a secret only the server has. Change one letter and the signature no longer matches.

**`compare_digest`.** Normal `==` stops at the first wrong letter, so its timing can give away how much of a key was right. `compare_digest` always takes the same time.

**Forms from other sites.** Another site could contain a form that posts to this app, and your browser would send your cookie with it. Browsers also send an `Origin` header naming the real site, so `from_this_site()` compares it with our own address.

**Migrations.** Each file in `migrations/` runs once, in order, inside a transaction: all of it or none of it. The `migration` table remembers which ones ran. Never edit one that has run. Add the next number.

**Permanent ids.** `s4-daa-u2` says nothing about the course code, so correcting a code changes one column and breaks no links.

**Check first, then write.** `read_file()` in `semester.py` checks the whole YAML file and lists every problem before the database is touched.

**Safe copies.** Copying a database file while it is being written can give a broken copy. SQLite's own `backup()` cannot. The copy also gets a `.part` name until it is complete.

**Complete copies, not only new files.** If a dated backup held only that day's new files and was deleted after 14 days, an old PDF would vanish from every backup. So `copy_files()` in `backup.py` keeps one full copy equal to your folder, and only what you deleted or replaced goes to a dated folder that expires.

**When in doubt, keep.** To a program, an accident looks the same as "you deleted these". If more than half of the files vanish at once, `copy_files()` keeps their copies and warns you. It also writes them to `kept.json`. Without that list, the vanished files would drop below half once enough new files arrived, and then expire after all.

**Whose backup is it?** Every install has a random id in its database. `claim()` writes it into the second folder and checks it before each copy. Otherwise a new install would see the old files on the drive, not find them in its own folder, and treat them as deleted.

**The started switch belongs to the page.** `semester.py` updates only the columns that come from the file, so loading it again leaves `started` alone.

## Change it yourself

| To | Look at |
|---|---|
| Change wording on a page | `templates/` |
| Change colours | the top of `static/style.css` |
| Add a page | a function in `pages/`, a template, a test |
| Add a column | a new file in `migrations/` |
| Change how long the login lasts | `SessionMiddleware` in `web.py` (`max_age`, in seconds) |

## Test yourself

1. Why does the login page carry its own copy of the styles?
2. What happens to a unit that you delete from the YAML file?
3. Why does the login limit count wrong keys for the whole app, not per phone?
4. You delete a PDF by mistake and notice 10 days later. Where is it? And after 20 days?
5. Which test fails if someone changes `127.0.0.1` to `0.0.0.0`?

## Phase 1: marks

### What happens when you save a score

1. The form sends the id and score of every part to `save_scores()` in `pages/marks.py`.
2. If the ids are not exactly the saved ones, the scheme was changed in another tab. Nothing is saved and you see "That page was out of date".
3. Each score is checked by `read_number()`. If one is wrong, none is saved, and the page comes back with what you typed.
4. The browser is sent back to the page, which calls `summary()` in `marks.py` and shows the result.

### The sum, by hand

You lost 4 internal marks, so 60 - 4 = 56 are still reachable. O starts at 91, so the paper must give 91 - 56 = 35 of its 40. The paper is marked out of 75: 35 x 75 / 40 = 65.6, rounded up to 66.

`summary()` does this for every grade. The first one that does not need more than 75 is the target.

### The ideas worth knowing

**Lost, not earned.** On day one you have earned 0, but lost nothing. Counting from what is lost is why the page says 59 and not "not possible".

**Exact numbers.** Three tests sharing 50 marks are worth 50/3 each. As a normal computer number that is slightly off, and one such error at the edge turns "75" into "not possible". `Fraction` keeps the top and bottom of the fraction instead. Rounding happens only in `show()`, never before a comparison.

**Sums apart from pages.** `marks.py` knows nothing about the web or the database. You can try it in a Python prompt, and Phase 5 can use it for the queue.

### Test yourself

1. You lost 10. Why is O gone, although 100 - 10 = 90 is so close?
2. Why does attendance of 2249 out of 3000 show 74.9% and not 75%?
3. What must change if a new regulation adds a grade between A and B+? (No function has to.)

## The look: one thing now

### How the Today page is made

1. `show_today()` in `pages/today.py` reads the courses, units, marks and test dates of the current semester.
2. It gives them to `overview.py`, which has the sums: `countdown()`, `dates()` and `progress()`. Like `marks.py`, it knows nothing about the web or the database.
3. `today.html` draws the result. The first task of the plan becomes the large field, the next two stand beside it.

`show_courses()` uses the same data for the grid in `courses.html`.

### The ideas worth knowing

**One colour variable.** `colour()` in `render.py` gives a course a class like `c2`. In `style.css` that class sets `--field`, and everything inside uses `var(--field)`. Changing a colour is one line at the top.

**Units by number, not by counting.** The grid asks for unit 3 of a course, not for the third one in the list. If a unit is missing, its box stays empty and the others do not slide to the left.

**Drawing with percentages.** A tank out of 100 needs no drawing library. "Earned 22.5" is a box with `height:22.5%`, and the browser does the rest at any screen size.

**Shared pieces.** `parts.html` holds macros, which are functions for templates. The bar, the tank and the paper mark are each written once, so pages cannot disagree.

**Fonts and the login page.** All files need a login, also fonts. So the login page uses the device's own font and carries its styles inside.

### Test yourself

1. A course has 4 credits and 2 of 5 units started. How many credits does it add to the progress?
2. Why does the progress say 99% and not 100% when one unit of 200 is left?
3. Why is the text on a course colour dark in both themes?

## The daily plan

### What happens when you open Today

1. `show_today()` in `pages/today.py` asks `sheets.py` for one sheet per course: its topics with their ratings, its tests, and what its marks say.
2. `plan.make()` gives every topic of the next test a value, then takes the best one again and again until your minutes are used up.
3. `plan.outlook()` adds up the work until each test and returns the tightest one.
4. `marks.aim()` works out what share of the open marks you need. `marks.review()` compares each score with the target it had at that time.

### The ideas worth knowing

**Nothing is stored as "the plan".** It is worked out again at every visit from ratings, marks and dates. So a new mark or a missed day needs no repair.

**Greedy.** Taking the best task again and again is the greedy method from your own course. It does not always fill the minutes perfectly, but you can follow by hand why a topic is there.

**Tested by living with it.** All unit tests passed while the plan still ignored two courses. Following it for 25 simulated days showed that. A test now repeats a small version of it.

**The file gives, the page owns.** A semester file may bring a marking scheme. Loading it again leaves the scheme alone, because you may have corrected it.

### Test yourself

1. You lost 4 marks in the first test. What share of the open marks do you need now for O, and what is that out of 50?
2. Why is a solid topic revised after 4 days, not 14, when the test is in 9 days?
3. Two topics have the same value and both take 20 minutes. Which one comes first, and why can that change after the first pick?

## Phase 2: the material library

### What happens when you upload a file

1. `add_files()` in `pages/units.py` first checks the details: source, date and topic. If one is wrong, no file is written.
2. `library.save()` checks the name, writes the file as `name.part`, and compares it with a file of that name if there is one. The same content is fine. Different content is refused, and nothing is replaced.
3. The database gets the place of the file and its fingerprint, not the file itself.

### What happens when you import notes

1. `notes.read_summary()` splits the text at empty lines. Every block must end in `[file p. N]`.
2. The preview shows the points as they will look. It saves nothing.
3. When you save, the server reads the text again. It does not trust what the preview page sent back.
4. Every point starts as "unchecked". Only you change that.

### The ideas worth knowing

**A path from outside is never trusted.** `library.find()` works out where a path really ends, following links, and refuses anything outside `sources-private/`. Files are opened by number, `/files/3`, so the address holds no path at all.

**Text becoming HTML.** Notes may come from anywhere, so typed HTML is shown as text. Formulas go through a converter that lets `<script>` through inside `\text{}`. We found that by trying it. So `to_mathml()` reads the result again and accepts only a list of known maths tags. A list of what is allowed is safer than a list of what is forbidden, because you cannot forget something.

**Fingerprints.** A sha256 hash is a short number computed from the content. Same content, same number. If the folder is renamed, the app compares numbers and finds the file again.

### Test yourself

1. Why must an empty line end a point, instead of allowing it inside one?
2. An HTML file is only downloaded, never opened in the browser. What could happen otherwise?
3. You correct a course code in the semester file and rename the folder. What does the app do at the next visit, and why does it not lose the files?

## The sitting and the inbox

### What happens when you press Start

1. `start()` in `pages/sitting.py` writes a row into `sitting` with the time. Nothing is kept in the browser.
2. `show_sitting()` works out the step from that row: no `closed_at` means reading, no `compared_at` means recalling.
3. `move()` fills in the times. `finish()` counts your ticks, and `plan.rate()` turns them into weak, shaky or solid.
4. The points without a tick go into `missed_point`, and `get_points()` puts them first the next time.

### What happens to a new file

1. `library.waiting()` lists the folder. `inbox.guess()` looks at the name and returns a unit, a topic and a reason.
2. You confirm. `file_one()` runs once per file, each in its own transaction, so one problem does not undo the others.
3. `library.file_away()` copies the file, compares the fingerprints of both, and only then removes the original. It refuses if another file has that name.

### The ideas worth knowing

**What is not sent cannot leak.** The recall page could hide the notes with CSS, but they would still be in the page source. The server leaves them out instead. Every answer in this app works like that.

**The state lives in the database.** You can reload, lose the connection or go on with the phone. The page is only a picture of the row.

**A timer without JavaScript.** The bar is a CSS animation as long as the sitting. Its delay is negative, minus the seconds already gone, so after a reload it starts where the clock is.

**A guess says how sure it is.** On a real course list, "queue problems.pdf" was once sent to the topic "Toy problems" of another course, because of one shared word. Now common words do not count, and a guess without a course name is never ticked for you.

### Test yourself

1. You recalled all points but did not solve a question. Which rating do you get, and why not solid?
2. Two tabs show the same sitting and you save in both. What does the second one answer?
3. Why does the backup need to know about the inbox?

## Questions, attempts and mocks

### What happens when you try a question

1. `questions_on()` in `pages/attempts.py` sorts a topic's questions: never tried, failed, oldest. A sitting takes the first one.
2. `start_attempt()` writes a row without `submitted_at`. As long as that is empty, `show_parts()` leaves the answer and key points out of the page, and `show_answer_picture()` refuses the pictures.
3. You submit. Now the page holds the answer, and you tick key points.
4. `plan.judge()` takes the lower of what you said and what the ticks show. `plan.rate_question()` turns it into weak, shaky or solid.

### What happens in a mock

1. `mock.build()` picks questions for each part. It always takes the least used topic next, so one topic cannot fill the paper.
2. The row in `mock` holds the end time. The page calculates what is left from it at every load, so your laptop's clock or a closed tab changes nothing.
3. `mock.by_topic()` and `mock.lost_by_reason()` are plain sums over your marks.

### The ideas worth knowing

**Your own word counts less.** A tap on "solid" is a feeling. So the plan keeps both, and `plan.tested()` asks: was a question answered fully since it became solid?

**One sitting, one rating.** Five questions on one topic in a mock are still one day of practice. Counting them as five would send the topic away for weeks.

**Import is strict, and says where.** A questions file with one mistake saves nothing. Half an import is harder to repair than none.

### Test yourself

1. You say "all of it" but tick 2 of 3 key points. Which rating does the topic get?
2. Why must the app refuse the address of an answer picture, and not only hide the picture?
3. A mock of 60 minutes is handed in after 3 hours. How many minutes count, and why?
