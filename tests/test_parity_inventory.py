# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/parity/inventory.py: the parity inventories read the source and miss nothing that the manual's generator reads."""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("parity_inventory", ROOT / "tools" / "parity" / "inventory.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


inv = _load()


@pytest.fixture(scope="module")
def built() -> dict:
    return inv.build()


def test_files_naming_takes_whole_words_only_when_asked():
    sources = {"a.js": "x = poll_interval_s + 1", "b.js": "y = my_poll_interval_s", "c.js": "nothing"}
    assert inv.files_naming(["poll_interval_s"], sources, True) == {"poll_interval_s": ["a.js"]}
    assert inv.files_naming(["poll_interval_s"], sources, False) == {"poll_interval_s": ["a.js", "b.js"]}


def test_files_naming_gives_each_token_a_row_also_when_no_file_holds_it():
    assert inv.files_naming(["padspan_ha/gone"], {"a.js": "padspan_ha/other"}, False) == {"padspan_ha/gone": []}


def test_files_naming_prefers_the_longer_of_two_tokens_that_share_a_start():
    found = inv.files_naming(["padspan_ha/map", "padspan_ha/map_get"], {"a.js": "send('padspan_ha/map_get')"}, False)
    assert found == {"padspan_ha/map": [], "padspan_ha/map_get": ["a.js"]}


def test_browser_storage_reads_each_quote_style_and_skips_a_built_key():
    js = {"v.js": "localStorage.getItem('one'); sessionStorage.setItem(\"two\", 1); localStorage.removeItem(`three`);"
                  " localStorage.getItem(`pre_${id}`); localStorage.getItem(name)"}
    assert [(b["storage"], b["key"]) for b in inv.browser_storage(js)] == [
        ("localStorage", "one"), ("localStorage", "three"), ("sessionStorage", "two")]


def test_browser_storage_follows_a_key_that_a_constant_holds():
    js = {"fleet.js": "export const LAST_KEY = \"padspan_robot_last\";\nlocalStorage.setItem(LAST_KEY, id);",
          "card.js": "import { LAST_KEY } from './fleet.js';\nconst v = localStorage.getItem(LAST_KEY);",
          "other.js": "sessionStorage.getItem(someName)"}
    found = inv.browser_storage(js)
    assert [(b["storage"], b["key"], b["files"]) for b in found] == [
        ("localStorage", "padspan_robot_last", ["card.js", "fleet.js"])]
    assert inv.browser_storage_unresolved(js) == [{"storage": "sessionStorage", "name": "someName", "files": ["other.js"]}]


def test_browser_storage_never_takes_a_lower_case_name_for_a_constant():
    # A helper takes its key as a parameter. A lower-case const of that name elsewhere is no answer for it.
    js = {"panel.js": "const key = \"a PadSpan Pro key\";\nfunction _store(key, value){ localStorage.setItem(key, value); }"}
    assert inv.browser_storage(js) == []
    assert inv.browser_storage_unresolved(js) == [{"storage": "localStorage", "name": "key", "files": ["panel.js"]}]


def test_storage_key_constants_lists_a_key_that_reaches_storage_through_a_helper():
    js = {"screens.js": "const ID_KEY = \"padspan_screen_id\", NAME_KEY = \"padspan_screen_name\";\n"
                        "function _store(key, value){ localStorage.setItem(key, value); }\n_store(ID_KEY, 1);",
          "direct.js": "const LAST_KEY = \"padspan_robot_last\";\nlocalStorage.getItem(LAST_KEY);",
          "plain.js": "const NAME = \"padspan_not_storage\";"}
    assert inv.storage_key_constants(js) == [
        {"name": "ID_KEY", "value": "padspan_screen_id", "file": "screens.js"},
        {"name": "NAME_KEY", "value": "padspan_screen_name", "file": "screens.js"}]


def test_browser_storage_reads_each_constant_of_one_declaration():
    js = {"screens.js": "const ID_KEY = \"padspan_screen_id\", NAME_KEY = \"padspan_screen_name\";\n"
                        "localStorage.getItem(ID_KEY); localStorage.setItem(NAME_KEY, name);"}
    assert [b["key"] for b in inv.browser_storage(js)] == ["padspan_screen_id", "padspan_screen_name"]
    assert inv.browser_storage_unresolved(js) == []


def test_browser_storage_takes_a_constant_whose_name_starts_with_an_underscore():
    js = {"panel.js": "const _DATA_MODE_KEY = \"padspan_data_mode\";\nlocalStorage.getItem(_DATA_MODE_KEY);"}
    assert [b["key"] for b in inv.browser_storage(js)] == ["padspan_data_mode"]


def test_view_addresses_reads_both_separators():
    assert [v["view"] for v in inv.view_addresses({"p.js": "'?view=devices' + '&view=live-aboard'"})] == ["devices", "live-aboard"]


def test_config_path_and_store_and_view_are_found_in_python():
    tree = ast.parse(
        "class MapImage(HomeAssistantView):\n"
        "    url = '/api/demo/{map_id}'\n"
        "    requires_auth = False\n"
        "def f(hass):\n"
        "    store = Store(hass, 1, 'padspan_ha.demo')\n"
        "    return hass.config.path('demo', 'maps')\n")
    trees = {"m.py": tree}
    assert [s["key"] for s in inv.stored_keys(trees)] == ["padspan_ha.demo"]
    assert len(inv.calls_matching(trees, inv.is_config_path)) == 1
    assert len(inv.calls_matching(trees, lambda n: inv.call_name(n) == "Store")) == 1
    assert inv.http_views(trees) == [{"module": "m.py", "class": "MapImage", "url": "'/api/demo/{map_id}'",
                                      "extra_urls": "", "requires_auth": "False"}]


def test_stored_keys_say_whether_a_store_call_uses_them():
    trees = {"const.py": ast.parse("STORAGE_KEY_CAL = 'padspan_ha.cal'\n"),
             "cal.py": ast.parse("from .const import STORAGE_KEY_CAL\nstore = Store(hass, 1, STORAGE_KEY_CAL)\n"),
             "direct.py": ast.parse("store = Store(hass, 1, 'padspan_ha.direct')\n"),
             "note.py": ast.parse("notify(title='padspan_ha.dump_devices', notification_id='x')\n")}
    assert {s["key"]: s["in_store_call"] for s in inv.stored_keys(trees)} == {
        "padspan_ha.cal": True, "padspan_ha.direct": True, "padspan_ha.dump_devices": False}


def test_static_paths_take_the_integrations_own_helper_too():
    trees = {"panel.py": ast.parse("async def _register_static(hass, d, url):\n    hass.http.register_static_path(url, str(d), False)\n"),
             "models.py": ast.parse("async def serve(hass):\n    await _register_static(hass, folder, url=MODELS_URL)\n"),
             "other.py": ast.parse("x = static_value()\n")}
    assert [(c["module"], c["call"]) for c in inv.calls_matching(trees, inv.is_static_path)] == [
        ("panel.py", "hass.http.register_static_path(url, str(d), False)"),
        ("models.py", "_register_static(hass, folder, url=MODELS_URL)")]


def test_network_modules_names_the_import_or_the_call():
    trees = {"a.py": ast.parse("import aiohttp\n"), "b.py": ast.parse("s = async_get_clientsession(hass)\n"),
             "c.py": ast.parse("import json\n")}
    assert inv.network_modules(trees) == [{"module": "a.py", "through": ["aiohttp"]},
                                          {"module": "b.py", "through": ["async_get_clientsession"]}]


@needs_legacy_worktree
def test_commands_equal_the_manual_generators_list(built):
    ref = inv.manual_reference()
    assert [c["type"] for c in built["commands"]] == [c["type"] for c in ref.ws_commands_in_code()]
    assert len(built["commands"]) > 300
    by_type = {c["type"]: c for c in built["commands"]}
    assert by_type["padspan_ha/settings_get"]["panel_files"], "the panel reads its settings through this command"
    # A view calls call("cleanup_get", ...), and the helper adds the prefix, so the bare name counts as a caller too.
    assert any(f.endswith("cleanup_card.js") for f in by_type["padspan_ha/cleanup_get"]["panel_files"])


def test_callers_counts_the_name_with_and_without_its_prefix():
    sources = {"a.js": "send({type: 'padspan_ha/map_get'})", "b.js": "call('map_get', {})", "c.js": "remap_get()"}
    assert inv.callers(["padspan_ha/map_get"], sources) == {"padspan_ha/map_get": ["a.js", "b.js"]}


@needs_legacy_worktree
def test_settings_hold_each_default_and_each_key_that_the_save_command_accepts(built):
    ref = inv.manual_reference()
    by_key = {s["key"]: s for s in built["settings"]}
    assert sorted(by_key) == sorted(ref.setting_keys())
    assert all(s["python_files"] for s in built["settings"]), "each key is named in a Python file at least"
    # The save command's schema accepts keys that DEFAULT_SETTINGS does not hold. The panel writes them, so they count.
    extra = set(ref.schema_keys()) - set(ref.default_settings())
    assert extra, "the schema holds keys with no default"
    assert all(not by_key[k]["has_default"] and by_key[k]["in_schema"] for k in extra)
    assert all(by_key[k]["has_default"] for k in ref.default_settings())


@needs_legacy_worktree
def test_stored_keys_views_and_storage_hold_rows(built):
    assert len(built["stored_keys"]) >= 40
    assert all(k["key"].startswith("padspan_ha.") for k in built["stored_keys"])
    assert "MapImageView" in {v["class"] for v in built["http_views"]}, "the signed map image route is a view"
    assert built["http_registrations"], "the view is registered somewhere"
    assert built["browser_storage"] and built["view_addresses"] and built["network_modules"] and built["panels"]


@needs_legacy_worktree
def test_outputs_are_json_and_the_check_sees_a_stale_file(built, tmp_path, monkeypatch):
    monkeypatch.setattr(inv, "build", lambda: built)
    assert inv.main(["--out", str(tmp_path)]) == 0
    assert json.loads((tmp_path / "inventories.json").read_text(encoding="utf-8"))["commands"]
    assert inv.main(["--check", str(tmp_path)]) == 0
    (tmp_path / "inventories.md").write_text("old\n", encoding="utf-8")
    assert inv.main(["--check", str(tmp_path)]) == 1
