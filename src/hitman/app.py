"""The Textual application."""

from __future__ import annotations

from collections.abc import Sequence

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import Center, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
    Tree,
)

from hitman.assertions import TestResult
from hitman.http_client import RequestError, pretty_body
from hitman.importer import ImportFailedError, import_postman, parse_typed_paths
from hitman.kvtext import format_pairs, parse_pairs
from hitman.logo import LOGO
from hitman.models import AUTH_TYPES, BODY_TYPES, METHODS, Auth, Request, Response
from hitman.runner import run_request
from hitman.screens import (
    ConfirmScreen,
    EnvironmentScreen,
    ImportScreen,
    ReportScreen,
    SaveScreen,
)
from hitman.storage import Storage, StorageError
from hitman.variables import UnresolvedVariablesError

# Highlighting very large responses would freeze the UI.
_MAX_HIGHLIGHTED_CHARS = 300_000

_TESTS_HELP = """\
One test per line (# disables a line):
status == 200
time < 500
header content-type contains json
json user.name == "Ada"
json items.length > 0"""

_NO_RESPONSE = "No response yet"

RequestKey = tuple[str, str]


class HitmanApp(App[None]):
    TITLE = "Hitman"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        ("ctrl+r", "send", "Send"),
        ("ctrl+s", "save", "Save"),
        ("ctrl+n", "new", "New"),
        ("f2", "edit_environment", "Edit env"),
        ("f3", "new_environment", "New env"),
        ("f4", "focus_requests", "Requests"),
        ("f5", "import", "Import"),
        ("f8", "delete", "Delete"),
        ("f9", "rename", "Rename"),
    ]

    def __init__(self, storage: Storage) -> None:
        super().__init__()
        self.storage = storage
        self.current: RequestKey | None = None
        self._saved = Request(name="")

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Select[str]([], prompt="No environment", id="environment")
                yield Tree[RequestKey]("Requests", id="requests")
            with Vertical():
                with Horizontal(id="address"):
                    yield Select[str].from_values(METHODS, allow_blank=False, id="method")
                    yield Input(placeholder="https://api.example.com or {{base}}/path", id="url")
                    yield Button("Send", id="send", variant="primary")
                with TabbedContent(id="editor"):
                    with TabPane("Params"):
                        yield TextArea(id="params", placeholder="name=value  (# disables a line)")
                    with TabPane("Headers"):
                        yield TextArea(id="headers", placeholder="Name: value  (# disables a line)")
                    with TabPane("Auth"):
                        yield Select[str].from_values(AUTH_TYPES, allow_blank=False, id="auth-type")
                        yield Input(placeholder="Token, e.g. {{token}}", id="token")
                        yield Input(placeholder="Username", id="username")
                        yield Input(placeholder="Password", password=True, id="password")
                    with TabPane("Body"):
                        yield Select[str].from_values(BODY_TYPES, allow_blank=False, id="body-type")
                        yield TextArea(id="body", placeholder="Body (form: name=value per line)")
                    with TabPane("Tests"):
                        yield TextArea(id="tests", placeholder=_TESTS_HELP)
                yield Static(_NO_RESPONSE, id="status", markup=False)
                with Center(id="welcome"):
                    yield Static(LOGO, id="logo")
                with TabbedContent(id="response"):
                    with TabPane("Response"):
                        yield TextArea(id="response-body", read_only=True)
                    with TabPane("Response headers"):
                        yield TextArea(id="response-headers", read_only=True)
                    with TabPane("Test results"):
                        yield TextArea(id="test-results", read_only=True)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#requests", Tree).show_root = False
        self._show_request(None, Request(name=""))
        self._reload_tree()
        self._reload_environments(None)
        self.query_one("#url").focus()

    # Form

    def _show_request(self, key: RequestKey | None, request: Request) -> None:
        self.workers.cancel_group(self, "send")
        self.current = key
        self.query_one("#method", Select).value = request.method
        self.query_one("#url", Input).value = request.url
        self.query_one("#params", TextArea).text = format_pairs(request.params, "=")
        self.query_one("#headers", TextArea).text = format_pairs(request.headers, ":")
        self.query_one("#auth-type", Select).value = request.auth.type
        self.query_one("#token", Input).value = request.auth.token
        self.query_one("#username", Input).value = request.auth.username
        self.query_one("#password", Input).value = request.auth.password
        self.query_one("#body-type", Select).value = request.body_type
        self.query_one("#body", TextArea).text = request.body
        self.query_one("#tests", TextArea).text = "\n".join(request.tests)
        self._show_response(_NO_RESPONSE)
        self.sub_title = " / ".join(key) if key else "New request"
        self._saved = self._read_form()

    def _read_form(self) -> Request:
        return Request(
            name=self.current[1] if self.current else "",
            method=str(self.query_one("#method", Select).value),
            url=self.query_one("#url", Input).value,
            params=parse_pairs(self.query_one("#params", TextArea).text, "="),
            headers=parse_pairs(self.query_one("#headers", TextArea).text, ":"),
            auth=Auth(
                type=str(self.query_one("#auth-type", Select).value),
                token=self.query_one("#token", Input).value,
                username=self.query_one("#username", Input).value,
                password=self.query_one("#password", Input).value,
            ),
            body_type=str(self.query_one("#body-type", Select).value),
            body=self.query_one("#body", TextArea).text,
            tests=self.query_one("#tests", TextArea).text.splitlines(),
        )

    async def _may_discard(self) -> bool:
        if self._read_form() == self._saved:
            return True
        return bool(
            await self.push_screen_wait(ConfirmScreen("Discard unsaved changes?", "Discard"))
        )

    @on(Select.Changed, "#auth-type")
    def _show_auth_fields(self, event: Select.Changed) -> None:
        self.query_one("#token").display = event.value == "bearer"
        self.query_one("#username").display = event.value == "basic"
        self.query_one("#password").display = event.value == "basic"

    @on(Select.Changed, "#body-type")
    def _show_body_editor(self, event: Select.Changed) -> None:
        body = self.query_one("#body", TextArea)
        body.display = event.value != "none"
        body.language = "json" if event.value == "json" else None

    # Requests

    def _reload_tree(self) -> None:
        tree: Tree[RequestKey] = self.query_one("#requests", Tree)
        tree.clear()
        for collection in self.storage.list_collections():
            node = tree.root.add(Text(collection), expand=True)
            for name in self.storage.list_requests(collection):
                node.add_leaf(Text(name), data=(collection, name))
        tree.root.expand()

    @on(Tree.NodeSelected, "#requests")
    @work(group="dialog", exclusive=True)
    async def _open_request(self, event: Tree.NodeSelected[RequestKey]) -> None:
        key = event.node.data
        if key is None or key == self.current:
            return
        try:
            request = self.storage.load_request(*key)
        except StorageError as error:
            self._error(error)
            return
        if await self._may_discard():
            self._show_request(key, request)

    @work(group="dialog", exclusive=True)
    async def action_new(self) -> None:
        if await self._may_discard():
            self._show_request(None, Request(name=""))
            self.query_one("#url").focus()

    @work(group="dialog", exclusive=True)
    async def action_save(self) -> None:
        key = self.current
        if key is None:
            collections = self.storage.list_collections()
            key = await self.push_screen_wait(
                SaveScreen("Save request", collections[0] if collections else "")
            )
            if key is None:
                return
            if self.storage.request_exists(*key) and not await self.push_screen_wait(
                ConfirmScreen(f"Overwrite {' / '.join(key)}?", "Overwrite")
            ):
                return
        request = self._read_form()
        request.name = key[1]
        try:
            self.storage.save_request(key[0], request)
        except StorageError as error:
            self._error(error)
            return
        self.current = key
        self._saved = request
        self.sub_title = " / ".join(key)
        self._reload_tree()
        self.notify("Saved")

    @work(group="dialog", exclusive=True)
    async def action_delete(self) -> None:
        """Delete the request that is open."""
        key = self.current
        if key is None:
            self.notify("Open a saved request first", severity="warning")
            return
        if await self.push_screen_wait(ConfirmScreen(f"Delete {' / '.join(key)}?", "Delete")):
            try:
                self.storage.delete_request(*key)
            except StorageError as error:
                self._error(error)
                return
            self._show_request(None, Request(name=""))
            self._reload_tree()

    @work(group="dialog", exclusive=True)
    async def action_rename(self) -> None:
        """Rename or move the open request. Unsaved edits stay in the form."""
        key = self.current
        if key is None:
            self.notify("Open a saved request first", severity="warning")
            return
        target = await self.push_screen_wait(SaveScreen("Rename or move request", *key))
        if target is None or target == key:
            return
        try:
            self.storage.move_request(key, target)
        except StorageError as error:
            self._error(error)
            return
        self.current = target
        self._saved.name = target[1]
        self.sub_title = " / ".join(target)
        self._reload_tree()

    @work(group="dialog", exclusive=True)
    async def action_import(self) -> None:
        typed = await self.push_screen_wait(ImportScreen())
        paths = parse_typed_paths(typed or "")
        if not paths:
            return
        try:
            summary = import_postman(paths, self.storage)
        except ImportFailedError as error:
            self._error(error)
            return
        self._reload_tree()
        self._reload_environments(self._active_environment())
        await self.push_screen_wait(ReportScreen("Imported from Postman", summary))

    def action_focus_requests(self) -> None:
        self.query_one("#requests").focus()

    async def action_quit(self) -> None:
        self._quit()

    @work(group="dialog", exclusive=True)
    async def _quit(self) -> None:
        # Ctrl+Q also works inside dialogs; this worker replaced the one awaiting the dialog.
        while isinstance(self.screen, ModalScreen):
            await self.pop_screen()
        if await self._may_discard():
            self.exit()

    # Environments

    def _reload_environments(self, selected: str | None) -> None:
        select: Select[str] = self.query_one("#environment", Select)
        select.set_options([(Text(n), n) for n in self.storage.list_environments()])
        if selected is not None:
            select.value = selected

    def _active_environment(self) -> str | None:
        value = self.query_one("#environment", Select).value
        return None if value is Select.NULL else str(value)

    @work(group="dialog", exclusive=True)
    async def action_edit_environment(self) -> None:
        await self._edit_environment(self._active_environment())

    @work(group="dialog", exclusive=True)
    async def action_new_environment(self) -> None:
        await self._edit_environment(None)

    async def _edit_environment(self, name: str | None) -> None:
        try:
            environment = self.storage.load_environment(name) if name else None
            edited = await self.push_screen_wait(
                EnvironmentScreen(environment, self.storage.list_environments())
            )
            if edited is None:
                return
            if edited == "delete":
                confirmed = await self.push_screen_wait(
                    ConfirmScreen(f"Delete environment {name}?", "Delete")
                )
                if name and confirmed:
                    self.storage.delete_environment(name)
                    self._reload_environments(None)
                return
            self.storage.save_environment(edited)
        except StorageError as error:
            self._error(error)
            return
        self._reload_environments(edited.name)
        self.notify("Environment saved")

    # Sending

    @on(Button.Pressed, "#send")
    @on(Input.Submitted, "#url")
    def action_send(self) -> None:
        self._send()

    @work(group="send", exclusive=True)
    async def _send(self) -> None:
        self._show_response("Sending…")
        try:
            name = self._active_environment()
            variables = self.storage.load_environment(name).variables if name else {}
            response, results = await run_request(self._read_form(), variables)
        except (StorageError, UnresolvedVariablesError, RequestError) as error:
            self._show_response(str(error), "error")
            return
        summary = (
            f"{response.status} {response.reason}  "
            f"{response.elapsed_ms:.0f} ms  {response.size:,} B"
        )
        succeeded = response.status < 400
        if results:  # the tests decide: an expected 404 is a success
            passed = sum(result.passed for result in results)
            succeeded = passed == len(results)
            summary += f"  Tests: {passed}/{len(results)} passed"
        self._show_response(summary, "success" if succeeded else "error", response, results)

    def _show_response(
        self,
        status: str,
        kind: str = "",
        response: Response | None = None,
        results: Sequence[TestResult] = (),
    ) -> None:
        label = self.query_one("#status", Static)
        label.update(status)
        label.set_classes(kind)
        self.query_one("#welcome").display = status == _NO_RESPONSE
        self.query_one("#response").display = status != _NO_RESPONSE
        text, language = pretty_body(response) if response else ("", None)
        body = self.query_one("#response-body", TextArea)
        body.language = language if len(text) <= _MAX_HIGHLIGHTED_CHARS else None
        body.text = text
        headers = response.headers if response else []
        self.query_one("#response-headers", TextArea).text = "\n".join(
            f"{key}: {value}" for key, value in headers
        )
        self.query_one("#test-results", TextArea).text = "\n".join(
            f"{'✓' if r.passed else '✗'} {r.test}{f'  ({r.detail})' if r.detail else ''}"
            for r in results
        )

    def _error(self, error: Exception) -> None:
        self.notify(str(error), severity="error", markup=False)
