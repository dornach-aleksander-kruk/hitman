# Hitman

Terminal REST client (Postman-like TUI) in Python + Textual.

- At the start of every session read the Joplin note **"00 START: standardy i stan projektu"**
  (notebook `hitman`). It holds the project standards and current state.
- Plans, tasks and notes live only in the Joplin notebook `hitman`. Keep the state section up to date.
- Never add `Co-Authored-By` to commits.
- Never push without asking: get explicit approval for every push.
- Before committing run `./check.sh` (ruff, format, mypy, tests), the same checks as CI.
- Write tests where they make sense: `tests/unit` (logic), `tests/integration` (Textual pilot),
  `tests/e2e` (real process in a pseudo-terminal).
