<p align="center">
  <img src="assets/logo.svg" alt="Hitman" width="520">
</p>

<p align="center">
  <b>A REST client that lives in your terminal.</b><br>
  Like Postman, but keyboard-driven, with your requests in plain YAML files.
</p>

<p align="center">
  <a href="https://github.com/dornach-aleksander-kruk/hitman/actions/workflows/ci.yml"><img src="https://github.com/dornach-aleksander-kruk/hitman/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-blue" alt="Python 3.12+">
</p>

![Hitman sending a POST request and showing the JSON response](assets/screenshot.png)

## Features

- **REST requests**: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD` and `OPTIONS`
- **Everything you need to edit**: query params, headers, bearer and basic auth, JSON, text and form bodies
- **Environments**: write `{{base}}/users` once, then switch between dev and production
- **Readable responses**: status, time, size, headers and highlighted JSON
- **Response tests**: check status, time, headers and JSON with one line each
- **Postman import**: bring your collections and environments with you
- **MCP server**: let AI agents run your saved requests, with environment values kept hidden
- **Plain files**: one YAML file per request, no account and no cloud

## Installation

You need [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv tool install git+https://github.com/dornach-aleksander-kruk/hitman
hitman
```

## Quick start

1. Press `F3`, name the environment `dev` and add a variable:

   ```
   base=https://jsonplaceholder.typicode.com
   ```

2. Type `{{base}}/users/1` in the URL field and press `Enter`.
3. Press `Ctrl+S` to save the request to a collection.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `Ctrl+R` | Send the request (`Enter` in the URL field works too) |
| `Ctrl+S` | Save the request |
| `Ctrl+N` | New request |
| `F2` | Edit the selected environment |
| `F3` | New environment |
| `F4` | Go to the request list |
| `F5` | Import from Postman |
| `F8` | Delete the open request |
| `F9` | Rename the open request or move it to another collection |
| `Tab` / `Shift+Tab` | Next / previous field |
| `Ctrl+Q` | Quit |

## Editing requests

Params, headers and form bodies are plain text, one entry per line. Start a line with `#` to switch it
off without deleting it:

```
Accept: application/json
# X-Debug: true
```

`{{name}}` works in the URL, params, headers, auth and body. Variables can refer to other variables.
If one is missing, Hitman tells you which and doesn't send the request.

## Importing from Postman

Export your collection (Collection v2.1) and environments from Postman, then press `F5` and give the
path to a file, or to a folder with all of them. From the command line:

```bash
hitman import "My API.postman_collection.json" dev.postman_environment.json
```

- Nothing is overwritten: importing the same collection again creates `My API (2)`.
- Folders become collections, for example `My API - Users`.
- Auth set on a collection or folder is copied to its requests.
- Import environments together with the collection: its own variables are then added to each of them.
- Scripts, file uploads and some auth types are not supported. After the import you get a list of
  requests to check.

Exported files can contain real tokens, so delete them when you are done.

## Testing responses

Write tests in the **Tests** tab, one per line. They run every time you send the request.

```
status == 200
time < 500
header content-type contains json
json user.name == "Ada"
json items.length > 0
json items[0].id == {{id}}
json error missing
```

| Part | Options |
| --- | --- |
| What to check | `status`, `time` (ms), `body`, `header <name>`, `json <path>` |
| How | `==` `!=` `<` `<=` `>` `>=` `contains` `exists` `missing` |

## Using Hitman from AI agents

`hitman mcp` starts an [MCP](https://modelcontextprotocol.io) server on stdio. In Claude Code:

```bash
claude mcp add hitman -- hitman mcp
```

Agents can list, read and send your saved requests, and see the test results. They see the names of
environment variables, not their values, and credentials typed directly into auth fields or headers are
masked. A secret can still reach the agent if it is in a URL or a body, or if the API sends it back.

`hitman mcp --allow-write` also lets agents save requests.

> [!WARNING]
> An agent that can save requests chooses where they go, so it could send your `{{token}}` to any
> server. Use `--allow-write` only with agents and data you trust.

## Where your data lives

On Linux, everything is in `~/.local/share/hitman`; `hitman --help` shows the path on your system.
Use `--dir` to keep requests somewhere else, for example next to your project:

```bash
hitman --dir ./api
```

```
api/
├── collections/
│   └── users/
│       └── Create user.yaml
└── environments/
    └── dev.yaml
```

> [!WARNING]
> Tokens and passwords are stored as plain text, in files only your user can read.
> Keep secrets in environments, refer to them as `{{token}}`, and add `environments/` to
> `.gitignore` before you commit a collection.

## Development

```bash
git clone https://github.com/dornach-aleksander-kruk/hitman
cd hitman
uv run hitman
./check.sh   # lint, format, types and tests, the same checks as CI
```

Hitman is built with [Textual](https://textual.textualize.io),
the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and [HTTPX](https://www.python-httpx.org).
Tests are split into `tests/unit`, `tests/integration` (the UI and the MCP server) and
`tests/e2e` (the real command in a terminal).

## License

[MIT](LICENSE)
