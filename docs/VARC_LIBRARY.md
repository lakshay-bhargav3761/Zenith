# The VARC library

VARC practice does not need an AI model. Passages, questions, answers and explanations are stored in the database
(`varc_passages`, `varc_items`) and loaded from `backend/app/data/varc/*.txt` when the API starts.

| Content | Amount |
|---|---|
| Reading passages | 27: 9 subject areas × Easy, Medium, Hard |
| Questions on passages | 135: main idea, detail, inference, tone and argument for every passage |
| Verbal Ability | 90: Para Jumbles, Para Summary, Odd Sentence Out, Sentence Placement and Para Completion, 6 each per level |

All of it was written for Zenith. It is not taken from CAT papers or coaching material.

## How a set is made (`services/varc_engine.py`)

1. The layout fixes how many questions go on each passage and how many stand alone. It always adds up to the number asked for.
2. Entries the student has not had come first, then those from longest ago. In a revision, earlier mistakes come first.
3. Options and sentence numbers are shuffled, and the explanation is written to match.
4. If the library cannot make the set, the student is told what it has and what to choose instead.

A saved session keeps its own copy of every passage, question and explanation, so later changes to the library do not alter it.

## What is checked

`services/varc_text.py` refuses an entry when, for example:

- a passage is too short or incomplete, or reads at another level than its label;
- an answer has no quotation from the passage, or the quotation is not in it;
- options repeat, a wrong option has no reason, or the explanation is missing;
- the linking words of a Para Jumble do not fix its order, or the odd sentence shares nothing with the others;
- the text nearly repeats another entry.

These checks cannot judge meaning. Whether an option is the *only* defensible one was decided by the author, so have a person read
new entries before importing them. The Medium and Hard levels of Verbal Ability also rest partly on that judgement.

## Adding material

Only import text you wrote, or are licensed to use. The format is described at the top of `varc_text.py`.

```powershell
cd backend
.venv\Scripts\python -m app.services.varc_bank --check my_questions.txt
.venv\Scripts\python -m app.services.varc_bank --import my_questions.txt --source "Author" --licence "Licence"
```

Administrators can do the same over the API: `GET /api/v1/admin/varc` searches, `POST /api/v1/admin/varc/import` checks
(`dry_run: true`, the default) or stores. One bad entry stops the whole import, and nothing is stored.

## With an AI provider

An Anthropic, OpenAI or Gemini key adds new questions; it never replaces the library. By default the library is used first and the
model writes only what is missing. A new question is used only if it passes the structural checks, is no repeat, and a second request
that is not shown the key reaches the same answer. If the provider fails, the library fills the set.
