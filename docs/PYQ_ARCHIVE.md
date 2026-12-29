# CAT paper archive and the PYQ import tool

The Question Bank lists every CAT examination slot from 2015 to 2026. For each slot it shows the documents that were
found and checked. Each document records:

- its source (publisher, PDF link and the page that lists it)
- its verification status and completeness
- whether Zenith may store it

The current state of every year and slot is in [PYQ_COVERAGE.md](PYQ_COVERAGE.md). To regenerate it:

```sh
cd backend
python -m app.services.pyq_catalogue --report
```

## What ships with Zenith

`backend/app/data/pyq/catalogue.json` holds 31 exam slots and 171 checked PDFs. It is seeded automatically at startup,
and seeding only adds missing rows. `python -m app.services.pyq_catalogue --refresh` re-applies the file and overwrites
manual corrections.

No PDF is stored and no question is copied. None of the publishers (Collegedunia, 2IIM, Bodhee Prep) grants a
licence to redistribute, so every document is marked **Permission pending** and opens at the publisher's site.

## Statuses

| Verification | Meaning |
|---|---|
| Verified source | Obtained from the body that set the paper (the IIMs). None today: the IIMs release papers only inside the candidate login. |
| Third-party copy | A copy of the paper hosted by an education website. |
| Memory-based | Recalled by candidates; not the actual paper. |
| Partial | Fewer questions than the section or paper had. |
| Reconstructed | Rebuilt by a coaching website; wording may differ. |
| Rejected | Checked and found not to be what it claims. Never shown to students. |

| Permission | Effect |
|---|---|
| Stored in Zenith (`rehost_permitted`) | The PDF is kept in private storage and offered as Open/Download. Questions can be extracted for review. |
| Link only / Permission pending / Not permitted | The PDF is downloaded only to check it, then discarded. Students get a link to the publisher. |

## Importing a paper (administrators)

`POST /api/v1/admin/pyq/imports` takes these fields:

- `source_url`, `year`, `slot_number`, `subject` (empty for a whole paper)
- `doc_type`, `publisher`, `verification`
- `permission`, `license_note` (who granted what, or why permission is unclear)
- `has_answer_key`, `answer_key_kind`, `has_solutions`

The import job then runs these steps:

1. **Checks the link.** It downloads only from public http(s) hosts and never through sign-ins or paywalls (HTTP 401
   or 403 fails the import). The file must be at most 60 MB and must really be a PDF.
2. **Checks for duplicates.** It computes the SHA-256 hash and rejects files whose hash or link is already in the
   archive.
3. **Opens and inspects the PDF with PyMuPDF.** It reads:
   - the page count and text layer
   - the CAT year printed in the paper (a mismatch fails the import)
   - the questions per section, compared with that year's official pattern
   - any "memory-based" wording, which downgrades the status
4. **Stores the file, only when permitted.** Permission must be `rehost_permitted`. The file is stored as
   `pyq/<year>/<id>_CAT_<year>_SLOT_<n>[_<SECTION>][_WITH_SOLUTIONS][_MEMORY_BASED].pdf`, and question drafts are
   extracted.
5. **Waits for approval.** Every import ends unpublished.

Use `GET /api/v1/admin/pyq/imports` to see the log of each job, and `POST .../imports/{id}/retry` to retry a failed
one.

Other endpoints:

| Endpoint | Purpose |
|---|---|
| `PATCH /admin/pyq/documents/{id}` | Manual corrections (status, counts, slot, answer key). |
| `POST /admin/pyq/documents/{id}/publish` | Publication approval. A rejected or uninspected document can't be published. |
| `GET /admin/pyq/coverage` and `/coverage.md` | The coverage report. |

## Questions from permitted papers

The extractor follows the IIM paper layout (section headers, `Q.n`, question IDs, `Options 1.–4.`, type-in answers):

- **Original order.** Numbering must run 1, 2, 3… within a section, so stray labels such as "Q.1" for a quarter
  inside DILR data stay text.
- **Shared passages and sets stay together.** A reading-comprehension passage or DILR set is kept once and linked to
  each of its questions, including when the PDF repeats the passage before every question.
- **Unreadable content is flagged.** Questions whose text or options are images get `needs_review` with a note. Pages
  without a text layer go to OCR when the OCR engine is installed. Nothing is filled in.
- **Topics are suggested, not decided.** Each draft gets a topic suggestion from the CAT syllabus taxonomy, which the
  administrator confirms.

A draft becomes a practice question only through `POST /admin/pyq/drafts/{id}/approve`, which requires:

- a topic from the right section
- complete text and all four MCQ options
- an answer with its kind: `official` (only for a verified source) or `third_party`

Each published question keeps its document, page number, IIM question ID and answer provenance. Attempts feed My Weak
Areas, the Revision Planner, Analytics and Activity History like any other PYQ attempt.

AI-generated questions never enter this archive. They stay in the AI Practice Generator.
