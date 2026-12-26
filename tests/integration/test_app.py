import json

from textual.widgets import Input, Select, Static, TextArea, Tree

from hitman.app import HitmanApp
from hitman.models import Environment, Request
from hitman.screens import ConfirmScreen
from hitman.storage import Storage


async def test_create_environment_send_and_save(tmp_path, server_url):
    storage = Storage(tmp_path)
    app = HitmanApp(storage)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("f3")
        await pilot.pause()
        app.screen.query_one("#name", Input).value = "dev"
        app.screen.query_one("#variables", TextArea).text = f"base={server_url}"
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert app.query_one("#environment", Select).value == "dev"

        app.query_one("#method", Select).value = "POST"
        app.query_one("#url", Input).value = "{{base}}/users"
        app.query_one("#params", TextArea).text = "page=2"
        app.query_one("#body-type", Select).value = "json"
        app.query_one("#body", TextArea).text = '{"a": 1}'
        app.query_one("#tests", TextArea).text = "status == 201\njson method == GET"
        await pilot.press("ctrl+r")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert str(app.query_one("#status", Static).render()).startswith("201")
        shown = json.loads(app.query_one("#response-body", TextArea).text)
        assert shown == {"method": "POST", "path": "/users?page=2", "body": '{"a": 1}'}

        assert "Tests: 1/2 passed" in str(app.query_one("#status", Static).render())
        assert app.query_one("#test-results", TextArea).text.splitlines() == [
            "✓ status == 201",
            '✗ json method == GET  (got "POST")',
        ]

        await pilot.press("ctrl+s")
        await pilot.pause()
        app.screen.query_one("#collection", Input).value = "api"
        app.screen.query_one("#name", Input).value = "Create user"
        await pilot.click("#save")
        await pilot.pause()
        assert storage.load_request("api", "Create user").url == "{{base}}/users"


async def test_open_request_guards_unsaved_changes(tmp_path):
    storage = Storage(tmp_path)
    storage.save_request("api", Request(name="one", url="http://one"))
    app = HitmanApp(storage)
    async with app.run_test(size=(120, 40)) as pilot:
        url = app.query_one("#url", Input)
        url.value = "http://draft"
        tree = app.query_one("#requests", Tree)
        leaf = tree.root.children[0].children[0]

        tree.move_cursor(leaf)
        tree.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.press("escape")
        await pilot.pause()
        assert url.value == "http://draft"

        await pilot.press("enter")
        await pilot.pause()
        await pilot.click("#confirm")
        await pilot.pause()
        assert url.value == "http://one"


async def test_missing_variable_is_reported(tmp_path):
    storage = Storage(tmp_path)
    storage.save_environment(Environment("dev", {}))
    app = HitmanApp(storage)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#url", Input).value = "{{base}}/x"
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        assert "base" in str(app.query_one("#status", Static).render())


async def test_quit_without_changes(tmp_path):
    app = HitmanApp(Storage(tmp_path))
    async with app.run_test() as pilot:
        await pilot.press("ctrl+q")
        await pilot.pause()
    assert not app.is_running


async def test_quit_from_dialog_still_guards_changes(tmp_path):
    app = HitmanApp(Storage(tmp_path))
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one("#url", Input).value = "http://draft"
        await pilot.press("f3")
        await pilot.pause()
        await pilot.press("ctrl+q")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert len(app.screen_stack) == 2
        await pilot.press("escape")
        await pilot.pause()
        assert app.is_running
        assert app.query_one("#url", Input).value == "http://draft"


async def test_rename_keeps_unsaved_edits(tmp_path):
    storage = Storage(tmp_path)
    storage.save_request("api", Request(name="one", url="http://one"))
    app = HitmanApp(storage)
    async with app.run_test(size=(120, 40)) as pilot:
        tree = app.query_one("#requests", Tree)
        tree.select_node(tree.root.children[0].children[0])
        await pilot.pause()
        app.query_one("#url", Input).value = "http://edited"
        await pilot.press("f9")
        await pilot.pause()
        app.screen.query_one("#name", Input).value = "uno"
        await pilot.press("enter")
        await pilot.pause()
        assert storage.list_requests("api") == ["uno"]
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert storage.load_request("api", "uno").url == "http://edited"
        assert storage.list_requests("api") == ["uno"]


async def test_delete_environment(tmp_path):
    storage = Storage(tmp_path)
    storage.save_environment(Environment("dev", {"a": "1"}))
    app = HitmanApp(storage)
    async with app.run_test(size=(120, 40)) as pilot:
        select = app.query_one("#environment", Select)
        select.value = "dev"
        await pilot.press("f2")
        await pilot.pause()
        await pilot.click("#delete")
        await pilot.pause()
        assert storage.list_environments() == ["dev"]
        await pilot.click("#confirm")
        await pilot.pause()
        assert storage.list_environments() == []
        assert select.value is Select.NULL


async def test_import_from_postman(tmp_path):
    source = tmp_path / "api.json"
    request = {"method": "GET", "url": "http://x"}
    items = [{"name": "List", "request": request}]
    source.write_text(json.dumps({"info": {"name": "Shop"}, "item": items}))
    storage = Storage(tmp_path / "data")
    app = HitmanApp(storage)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("f5")
        await pilot.pause()
        app.screen.query_one("#path", Input).value = str(source)
        await pilot.press("enter")
        await pilot.pause()
        assert "Collection Shop: 1 requests" in app.screen.query_one("#report", TextArea).text
        await pilot.press("escape")
        await pilot.pause()
        tree = app.query_one("#requests", Tree)
        assert [str(node.label) for node in tree.root.children] == ["Shop"]
