"""Modal dialogs."""

from __future__ import annotations

from typing import Literal

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, TextArea

from hitman.kvtext import format_pairs, parse_pairs
from hitman.models import Environment, KeyValue
from hitman.storage import StorageError, validate_name


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [("escape", "dismiss(False)", "Cancel")]

    def __init__(self, question: str, confirm_label: str) -> None:
        super().__init__()
        self.question = question
        self.confirm_label = confirm_label

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.question, markup=False)
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button(self.confirm_label, id="confirm", variant="error")

    @on(Button.Pressed)
    def close(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")


class SaveScreen(ModalScreen[tuple[str, str] | None]):
    """Ask for a collection and a request name."""

    BINDINGS = [("escape", "dismiss(None)", "Cancel")]

    def __init__(self, title: str, collection: str, name: str = "") -> None:
        super().__init__()
        self.dialog_title = title
        self.collection = collection
        self.request_name = name

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.dialog_title)
            yield Input(self.collection, placeholder="Collection", id="collection")
            yield Input(self.request_name, placeholder="Request name", id="name")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#name" if self.collection else "#collection").focus()

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted)
    @on(Button.Pressed, "#save")
    def save(self) -> None:
        try:
            collection = validate_name(self.query_one("#collection", Input).value)
            name = validate_name(self.query_one("#name", Input).value)
        except StorageError as error:
            self.notify(str(error), severity="error", markup=False)
            return
        self.dismiss((collection, name))


class ImportScreen(ModalScreen[str | None]):
    """Ask what to import."""

    BINDINGS = [("escape", "dismiss(None)", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label("Import from Postman")
            yield Label("Exported collection or environment, or a folder with all of them")
            yield Input(placeholder="~/Downloads/My API.postman_collection.json", id="path")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Import", id="import", variant="primary")

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted)
    @on(Button.Pressed, "#import")
    def submit(self) -> None:
        self.dismiss(self.query_one("#path", Input).value)


class ReportScreen(ModalScreen[None]):
    """Show a longer text."""

    BINDINGS = [("escape", "dismiss", "Close")]

    def __init__(self, title: str, text: str) -> None:
        super().__init__()
        self.report_title = title
        self.text = text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.report_title)
            yield TextArea(self.text, read_only=True, id="report")
            with Horizontal(classes="buttons"):
                yield Button("Close", id="close", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#close").focus()

    @on(Button.Pressed)
    def close(self) -> None:
        self.dismiss()


class EnvironmentScreen(ModalScreen[Environment | Literal["delete"] | None]):
    """Edit one environment. Returns the new version, or "delete"."""

    BINDINGS = [("escape", "dismiss(None)", "Cancel"), ("ctrl+s", "save", "Save")]

    def __init__(self, environment: Environment | None, taken_names: list[str]) -> None:
        super().__init__()
        self.environment = environment
        self.taken_names = taken_names

    def compose(self) -> ComposeResult:
        variables = self.environment.variables if self.environment else {}
        pairs = [KeyValue(key, value) for key, value in variables.items()]
        with Vertical(classes="dialog"):
            yield Label("Edit environment" if self.environment else "New environment")
            yield Input(
                self.environment.name if self.environment else "",
                placeholder="Name, e.g. dev",
                id="name",
                disabled=self.environment is not None,
            )
            yield Label("Variables, one per line: name=value")
            yield TextArea(format_pairs(pairs, "="), id="variables")
            with Horizontal(classes="buttons"):
                if self.environment:
                    yield Button("Delete", id="delete", variant="error")
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#variables" if self.environment else "#name").focus()

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#delete")
    def delete(self) -> None:
        self.dismiss("delete")

    @on(Button.Pressed, "#save")
    def action_save(self) -> None:
        try:
            name = validate_name(self.query_one("#name", Input).value)
            if self.environment is None and name in self.taken_names:
                raise StorageError(f"Environment already exists: {name}")
            text = self.query_one("#variables", TextArea).text
            for line in text.splitlines():
                if line.strip() and ("=" not in line or line.lstrip().startswith(("#", "="))):
                    raise StorageError(f"Expected name=value, got: {line.strip()}")
        except StorageError as error:
            self.notify(str(error), severity="error", markup=False)
            return
        self.dismiss(Environment(name, {p.key: p.value for p in parse_pairs(text, "=")}))
