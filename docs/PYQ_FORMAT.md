# Previous-year paper format

Zenith ships with **no** previous-year questions. It never generates, paraphrases or reconstructs them.
The Question Bank shows only papers imported by the operator. Each slot records where the paper came from,
under what licence, where the answer key came from, and whether it is a verified original or a reconstruction.

Import a file:

```sh
cd backend
python -m app.services.pyq_import path/to/cat2024.json            # fails if a slot already exists
python -m app.services.pyq_import path/to/cat2024.json --replace  # replaces existing slots of that year
```

The whole file is validated before anything is written. Any error aborts the import with a message naming the question.

## Schema

```jsonc
{
  "year": 2024,
  "source_note": "Shown on the year card, e.g. where the paper set was obtained.",
  "slots": [
    {
      "slot_number": 1,                  // 1–3
      "label": "Slot 1",
      "verification": "verified",        // verified | reconstructed (from candidate memory; labelled in the UI)
      "is_complete": true,               // false → the UI marks the slot as incomplete; never pad missing questions
      "source": "Where this paper text comes from",
      "license_note": "Why you are allowed to redistribute it",
      "answer_key_source": "e.g. official final answer key",
      "sections": [
        {
          "subject": "VARC",             // QA | DILR | VARC
          "groups": [                    // shared context for sets and passages
            {
              "key": "rc1",
              "kind": "rc_passage",      // rc_passage | dilr_set
              "title": "Passage 1",
              "context": "Full passage or set data (markdown; tables allowed; LaTeX with $…$)."
            }
          ],
          "questions": [
            {
              "number": 1,
              "group": "rc1",            // optional: key of a group above
              "topic_code": "VARC.RC.INFER",   // must exist in the taxonomy and belong to this subject
              "difficulty": "medium",    // easy | medium | hard (your judgement; shown as such)
              "qtype": "mcq",            // mcq | tita
              "stem": "Question text",
              "options": ["…", "…", "…", "…"],     // exactly 4 for mcq; omit for tita
              "correct_answer": "B",     // letter for mcq; the exact value for tita
              "solution": "Optional worked solution"
            }
          ]
        }
      ]
    }
  ]
}
```

## Rules enforced by the importer

- `topic_code` must be a valid code in `backend/app/data/taxonomy/cat_taxonomy_v1.json` and belong to the section's subject. List the codes with `GET /api/v1/taxonomy`.
- MCQs need exactly four options and an answer letter A–D.
- Question numbers are unique within a section.
- A `group` reference must name a group in the same section.
- `source`, `license_note` and `answer_key_source` are required, so every paper's provenance is recorded.
