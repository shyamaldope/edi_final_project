"""The AI assistant (SPEC F11): an agent that can ONLY act through our tools.

* tools.py: the six tools; they read the student's own results / GRs, never a DB
  of other users (the context holds one student's data only).
* guardrails.py: off-topic / injection / other-user refusals; the answer check
  (no eligibility claim without a results tool, citations must come from tools).
* orchestrator.py: the loop  plan -> tool -> plan -> ... -> answer  (max 4 tools).
* mock_planner.py: offline rule-based stand-in for the LLM (CLAUDE.md rule 7).

The LLM never decides eligibility (CLAUDE.md rule 1): it can only repeat what the
rule engine returned through `get_my_results` / `run_what_if`.
"""
