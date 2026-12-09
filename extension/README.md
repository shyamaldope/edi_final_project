# Autofill assistant (browser extension, Manifest V3)

Journey v2, section 6 and CLAUDE.md rule 8. **Today it works on the local MOCK portal only.**

What it does, when the student asks:

1. The student approves their details in the app (review gate) and presses
   "Get a one-time code" (8 characters, valid 5 minutes, works once).
2. The student logs in to the portal themselves, opens the page, opens this
   extension, types the code and presses **Check this page**.
3. The extension sends the code and the page address to our API (`POST /api/fill`)
   and gets back only the fields recorded for that exact page, with the student's
   confirmed values. It shows a **dry run**: what it would fill, and what it skips.
4. **Fill** fills them, highlights them in green and lists what it skipped, then
   **stops**. **Undo** restores the previous values. One page at a time.

It never logs in, never clicks anything, never submits, and never touches passwords,
OTP, CAPTCHA, the Aadhaar number, bank account, mobile, IFSC, declarations or any
checkbox or button (`fill.js`, `EXCLUDED_WORDS` / `EXCLUDED_TYPES`). A field it cannot
match with confidence is skipped and reported.

Permissions: `activeTab`, `scripting`, and only `http://localhost:5173/*` (the mock
portal) and `http://localhost:8000/*` (our API). The real portal domains are added
only after the owner confirms them and records fields from their own account.

Try it (Chrome or Edge): open `chrome://extensions` (or `edge://extensions`), turn
on Developer mode, **Load unpacked**, choose this `extension` folder. Then open
`http://localhost:5173/mock-portal/` while `make up` (or the dev servers) runs.

Rebuild the mock pages and their recording: `backend/.venv/Scripts/python.exe scripts/build_mock_portal.py`.
