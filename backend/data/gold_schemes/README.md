# Gold schemes (real schemes, hand-entered from official GRs)

These files describe **real** schemes. Every official value (income limit, amount,
dates, department, document validity, links, GR quotes and page numbers) must be
copied by a person from the official Government Resolution (GR). Values not yet
checked are `TODO_VERIFY_FROM_GR` (CLAUDE.md rule 2).

- A scheme containing any `TODO_VERIFY_FROM_GR` **cannot be published**
  (`app/schemes/versioning.publish` refuses it). The engine treats a TODO rule value
  as "unknown" (`CANNOT_DECIDE`), never as pass or fail.
- `make seed` loads these as `needs_review`. `GET /api/admin/todo-verify` lists every
  open TODO.

## How to complete a gold scheme
1. Download the GR PDF from the official site and record its URL and page.
2. For each condition, replace `value` with the exact limit and set
   `source.quote` to the exact sentence and `source.page` to its page.
3. Fill `benefit`, `application_window`, `department`, `official_link`.
4. Set document validity rules (e.g. `"validity": {"financial_year": "current_or_previous"}`)
   only if the GR says so.
5. Run the tests, then publish through the reviewer UI.

The 8 demo schemes in `../synthetic_schemes/` are **made up** for tests and demos.
