# Turning a paper into questions

For a Claude Code session on your own laptop. It reads a paper and writes a questions file. The app itself never calls an AI, and nothing is saved before you confirm the preview.

## What you do

1. Put the paper, and your notes or the answer key if you have them, into `sources-private/inbox/`.
2. Open Claude Code in the `exam-desk` folder and say:

   > Read docs/prepare-material.md. Prepare questions from sources-private/inbox/ct1-2026.pdf.

3. Open **Add** in the app. Check the questions against the paper, then file them.

Nothing in `sources-private/` ever goes to GitHub. Git ignores the folder.

## Rules for the session

**Read, never invent.**

- Copy each question as the paper prints it. Do not improve, merge or shorten it, and never write one yourself.
- Every question carries its `file` and `page`.
- If a part cannot be read, write `[not readable]` at that place and tell the owner. Do not guess a number, a sign or a word.
- Leave out what the paper does not say: no year, no marks from habit. Without marks a question cannot be imported, so ask the owner.
- Answers and key points come only from the owner's own files, never from memory. Start the answer with its source, like `From: notes.pdf p. 12`. If there is no source, leave `### Answer` and `### Key points` out. The app then shows "Answer missing".
- Set `topic` only if it clearly fits one topic of the unit. Otherwise leave it out and list the question for the owner.
- Use only files that the owner put there. Do not fetch papers from websites, and do not get around logins.

**Steps.**

1. List the unit and topic ids:

   ```
   python -m exam_desk ids
   ```

2. Look at every page of the paper as a picture too, not only at its text. Extracted text loses formulas, tables and drawings.
3. Save a drawing that a question needs as `png` in the unit's folder, `sources-private/<course code>/unit-<n>/`. Describe what it shows in the brackets. If the drawing gives the answer away, it belongs under `### Answer`.
4. Write `sources-private/inbox/questions-<paper>.md` in the format below.
5. Check it, and correct it until it reports no problems:

   ```
   python -m exam_desk check-questions sources-private/inbox/questions-ct1-2026.md
   ```

6. Tell the owner: how many questions, which have no answer, which have no topic, and everything that was not readable.

Do not write into the database, do not rename the owner's files, and do not commit anything.

## The format

```
## Question
unit: ex1-tea-u1
topic: Drying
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
From: notes.pdf p. 12

Air moves up through each shelf.

### Key points
- Air enters below
- Each shelf slows it
```

- Required: `unit`, `marks` and the question text.
- `type` is one of: mcq, short, problem, derivation, trace, design.
- An empty line stands between the fields and the question.
- Maths goes between `$` signs, in LaTeX.
- For "either or" questions, write two questions and say in each: `(Either)` or `(Or)`.
- A multiple choice question keeps its options in the text, as the paper prints them.
