# Local semantic browser evaluation

All tasks used synthetic documents in isolated headless Microsoft Edge and a
local qwen2.5vl:3b Ollama server. No external websites or personal browser tabs
were involved. One run per case, no manual approval or user think time.
The harness selected approved test actions only in disposable practice pages.
Times include browser startup and model inference but exclude server startup
and browser teardown. Initial model load is visible in each batch.

The initial benchmark_web.py used an independent state check to stop trials.
All six reached the expected state. This did not test autonomous stopping.
benchmark_web_done.py required the planner to stop too. Only 1/4 passed before
adding deterministic checks for verified goals and repeated steps. The same
four passed after the changes. benchmark_web_followup.py also ran four new
tasks after those edits. Results below are from the revised version.

| Goal | Set | Exact and stopped | Planning seconds | Total seconds |
|---|---|---|---:|---:|
| Museum details | Regression | yes | 14.607 | 16.855 |
| Catalog title | Regression | yes | 1.344 | 2.795 |
| Trail scroll | Regression | yes | 1.104 | 2.527 |
| Map and return | Regression | yes | 2.679 | 4.917 |
| Recipe ingredients | Additional | yes | 12.496 | 13.376 |
| City field | Additional | yes | 1.117 | 2.263 |
| Glossary scroll | Additional | yes | 1.062 | 2.040 |
| Recipes and return | Additional | yes | 1.628 | 2.744 |

New cases used different text and pages but the same families of controls.
These are small developer-written tests, not independent evidence of broad
website competence. A hidden Tk integration check in check_web_ui.py uses
scripted planner choices and synthetic confirmation responses to test review,
cancellation, a suspicious page and the three-scroll bound separately.
No production website, visible human approval or competitor test was run.
