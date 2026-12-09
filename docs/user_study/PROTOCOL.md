# User study protocol (J6, SPEC_VOICE_ASSISTANT.md section 9, last row)

**Question:** does the app help real students know which schemes they can get and prepare an application?

**Status:** ready to run. **Not run yet.** It needs the owner, the project guide's agreement, and real students.

## Before the first session (owner and project guide)
- [ ] The project guide agrees to the study and to this protocol.
- [ ] **Age.** Recruit students **18 or over** only. Under India's DPDP Act 2023, a person under 18 is a child and needs verifiable parental consent; that path needs the guide's written approval first.
- [ ] **No real personal data in the app.** Every participant uses a **persona card** (`PERSONA_CARDS.md`, synthetic people), not their own details or documents.
  - This keeps real Aadhaar numbers, incomes and documents out of the app, the database and Gemini. It also lets every participant do the same tasks.
  - Their own opinions, times and comments are still real.
- [ ] Run the app locally in mock mode (`make demo` or `.\scripts\local.ps1 demo`). Gemini stays off (`DOC_AI_PROVIDER=local`).
- [ ] One fresh student account per participant (`study01@demo.test`, ...). Create it through the app's own registration page.
- [ ] Print or open the consent text in the participant's language (`CONSENT.md`), the persona card, `SUS.md` and the record sheet (`record_sheet.csv`).
- [ ] The Marathi and Hindi texts in this folder were written by AI. Before the first session, ask a native speaker to read them once.

## Participants
- 10 to 15 students, at least 4 who prefer Marathi and 2 who prefer Hindi; a mix of school-leavers, diploma and degree students; ideally 2 or 3 who have applied for a scholarship before.
- Optional: 1 college scholarship-cell staff member (task 5 only).
- Participation is voluntary. Anyone can stop at any time without giving a reason. No payment is tied to the results.

## Session (about 30 minutes, one participant at a time)
1. **Consent (3 min).** Read `CONSENT.md` aloud in their language; they tick it. No consent, no session.
2. **Persona (1 min).** Hand over the persona card. "Pretend you are this student."
3. **Task 1: find out what you can get (time it).** "Use the app to find which scholarships this student can get."
   - Start the clock at the first screen after login.
   - Stop it when the participant says which schemes the student can get.
   - Record: time, number of questions answered, whether they used voice.
4. **Task 2: say the next step.** "What should this student do next?"
   - Correct = names at least one concrete step the app shows: a document to bring, an answer to give, or a scheme to apply for.
   - Record yes or no and their words.
5. **Task 3: prepare one application (time it).** "Prepare the application for <scheme on the card>."
   - Stop the clock when the application sheet PDF is downloaded, or the details are approved.
   - Record the time and where they got stuck.
6. **Task 4: voice (on their own Android phone, if they agree).** "Tell the app about the persona by speaking, in the language you prefer."
   - Record the language, whether speech recognition worked at all, and how many chips were right.
   - No audio is recorded by us; the browser vendor processes it. Say this beforehand.
7. **Questionnaire (5 min).** `SUS.md`: 10 usability statements and 3 trust statements.
8. **Wording (3 min).** "Was any word or sentence hard to understand?" Note each one: screen, language, the words, what they expected.
9. **Optional, staff member:** walk through a student's result and say whether it matches what the scholarship cell would tell the student.

The observer only helps if the participant is stuck for 2 minutes, and records it as "helped".

## What we record (`record_sheet.csv`, one row per participant)
No names, phone numbers or emails: only a code (P01, P02, ...). Raw sheets stay **outside git**: `docs/user_study/results/` is ignored. Only the summary table goes into the report.

| Column | Meaning |
|---|---|
| participant | P01, P02, ... |
| language | en / mr / hi (the language they used) |
| persona | card id |
| t1_seconds | time to know eligibility |
| t1_questions | questions answered in task 1 |
| t1_used_voice | yes / no |
| t2_next_step_correct | yes / no |
| t3_seconds | time to a prepared application (blank if not finished) |
| t3_finished | yes / no |
| helped | how many times the observer helped |
| voice_language | mr / hi / en / blank (task 4 skipped) |
| voice_worked | yes / no / blank |
| voice_chips_right | chips right out of chips shown, e.g. 4/5 |
| sus1 ... sus10 | 1 (strongly disagree) to 5 (strongly agree) |
| trust1 ... trust3 | 1 to 5 |
| problems | short notes, separated by ";" |
| wording | screen: words -> what they expected, separated by ";" |

## Analysis
Run `backend/.venv/Scripts/python.exe scripts/user_study_report.py docs/user_study/results/record_sheet.csv`. It writes `docs/user_study/RESULTS.md` with:
- the SUS score: standard scoring, 0 to 100; about 68 is average;
- the median and range of each time;
- the share who could say the next step;
- voice success by language;
- every wording problem and every problem note.

Report it as it is, failures included. With 10 to 15 people, the numbers are indications only, not statistics. Say so.
