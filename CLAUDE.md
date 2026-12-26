# Hitman

Terminal REST client (Postman-like TUI) in Python + Textual.

- At the start of every session read the Joplin note **"00 START: standardy i stan projektu"**
  (notebook `hitman`). It holds the project standards and current state.
- Plans, tasks and notes live only in the Joplin notebook `hitman`. Keep the state section up to date.
- Never add `Co-Authored-By` to commits.
- Before committing: `uv run ruff check . && uv run ruff format --check . && uv run pytest`
