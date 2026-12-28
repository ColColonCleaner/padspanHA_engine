# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/topic_table.py gives each legacy read that becomes live data its topic, and each role its fields.

The cases on the rules use made-up handlers and a made-up design. The last
cases hold the committed table against the design, the command table and the
legacy handlers.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "topic_table.py"
TABLES = ROOT / "tools" / "conversion" / "tables"

SOURCES = {
    "ws_a": '''
from . import helper
from .helper import summary, Store
from .other import Thing


@websocket_api.websocket_command({"type": "padspan_ha/plain"})
async def ws_plain(hass, connection, msg):
    connection.send_result(msg["id"], {"one": 1, "two": 2})


@websocket_api.websocket_command({vol.Required("type"): "padspan_ha/named", vol.Optional("x"): str})
async def ws_named(hass, connection, msg):
    out = {"first": 1}
    out["second"] = 2
    out.update({"third": 3}, fourth=4)
    if msg.get("x"):
        connection.send_result(msg["id"], {"empty": True})
        return
    connection.send_result(msg["id"], out)


@websocket_api.websocket_command({"type": "padspan_ha/same_module"})
async def ws_same_module(hass, connection, msg):
    connection.send_result(msg["id"], await _build(hass))


async def _build(hass):
    if not hass:
        return {"none": True}
    def inner():
        return {"inside": 1}
    return {"built": inner(), **_more()}


def _more():
    return {"more": 1}


@websocket_api.websocket_command({"type": "padspan_ha/imported"})
async def ws_imported(hass, connection, msg):
    connection.send_result(msg["id"], summary(hass))


@websocket_api.websocket_command({"type": "padspan_ha/through_module"})
async def ws_through_module(hass, connection, msg):
    connection.send_result(msg["id"], await hass.async_add_executor_job(helper.catalog, 1))


@websocket_api.websocket_command({"type": "padspan_ha/method"})
async def ws_method(hass, connection, msg):
    store = Store()
    connection.send_result(msg["id"], store.status() if store else {"recording": False})


@websocket_api.websocket_command({"type": "padspan_ha/method_twice"})
async def ws_method_twice(hass, connection, msg):
    connection.send_result(msg["id"], thing.stats())


@websocket_api.websocket_command({"type": "padspan_ha/unknown"})
async def ws_unknown(hass, connection, msg):
    connection.send_result(msg["id"], {"known": 1, **elsewhere(hass)})


@websocket_api.websocket_command({"type": "padspan_ha/subscription"})
async def ws_subscription(hass, connection, msg):
    connection.subscriptions[msg["id"]] = lambda: None
    connection.send_message({"id": msg["id"], "type": "event", "event": {"now": 1}})


def not_a_handler(hass, connection, msg):
    connection.send_result(msg["id"], {"never": 1})
''',
    "helper": '''
def summary(hass):
    return dict(total=1, parts=[])


def catalog(n):
    return {"catalogs": [], "url": ""}


class Store:
    def status(self):
        return {"recording": True, "frames": 0}

    def stats(self):
        return {"helper_stats": 1}
''',
    "other": '''
class Thing:
    def stats(self):
        return {"other_stats": 1}
''',
    "far": '''
class Far:
    def stats(self):
        return {"far_stats": 1}
''',
}


def _load():
    spec = importlib.util.spec_from_file_location("topic_table", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load()


@pytest.fixture(scope="module")
def replies() -> dict:
    reader = tool.Replies(SOURCES)
    return {kind: reader.reply(module, func) for kind, (module, func) in reader.handlers().items()}


def test_a_handler_is_a_function_with_a_command_type_in_its_decorator(replies) -> None:
    assert sorted(replies) == [f"padspan_ha/{n}" for n in sorted(
        ["plain", "named", "same_module", "imported", "through_module", "method", "method_twice", "unknown", "subscription"])]


def test_a_handler_that_answers_with_events_alone_is_open_and_never_a_reply_with_no_field(replies) -> None:
    assert replies["padspan_ha/subscription"] == ([], ["the handler sends events, and no reply with a value"])


def test_a_reply_that_is_a_dict_gives_its_keys(replies) -> None:
    assert replies["padspan_ha/plain"] == (["one", "two"], [])


def test_a_reply_by_a_name_gives_each_key_that_the_function_puts_into_it_and_each_reply_counts(replies) -> None:
    assert replies["padspan_ha/named"] == (["empty", "first", "fourth", "second", "third"], [])


def test_a_call_is_followed_into_its_function_and_not_into_a_function_inside_it(replies) -> None:
    assert replies["padspan_ha/same_module"] == (["built", "more", "none"], [])


def test_a_function_of_another_module_is_followed_by_its_import(replies) -> None:
    assert replies["padspan_ha/imported"] == (["parts", "total"], [])
    assert replies["padspan_ha/through_module"] == (["catalogs", "url"], [])


def test_a_method_is_followed_when_one_class_has_it_and_both_branches_of_a_choice_count(replies) -> None:
    assert replies["padspan_ha/method"] == (["frames", "recording"], [])


def test_a_method_of_several_classes_is_followed_only_into_the_one_module_that_the_handlers_file_imports() -> None:
    reader = tool.Replies(SOURCES)
    module, func = reader.handlers()["padspan_ha/method_twice"]
    assert reader.reply(module, func) == ([], ["thing.stats()"])       # helper and other are both imported
    sources = dict(SOURCES, ws_a=SOURCES["ws_a"].replace("from .other import Thing\n", ""))
    reader = tool.Replies(sources)
    module, func = reader.handlers()["padspan_ha/method_twice"]
    assert reader.reply(module, func) == (["helper_stats"], [])


def test_a_part_that_the_tool_cannot_follow_stays_open_beside_the_keys_that_it_found(replies) -> None:
    assert replies["padspan_ha/unknown"] == (["known"], ["elsewhere(hass)"])


def _row(name: str, side: str = "engine", admin: str = "never", fate: str = "topic") -> dict:
    return {"type": f"padspan_ha/{name}", "side": side, "admin": admin, "fate": fate, "class": "read", "module": f"ws_{name}.py"}


def _fields(**by_name) -> dict:
    return {f"padspan_ha/{name}": {"fields": fields, "open": []} for name, fields in by_name.items()}


def _design(**topics) -> dict:
    return {"about": "made up", "topics": {name: {"holds": name, "reads": reads} for name, reads in topics.items()}}


def test_a_topic_whose_reads_any_user_may_call_has_one_stream_for_each_role() -> None:
    table = tool.build_table([_row("a"), _row("b")], _design(things=["a", "b"]), _fields(a=["x"], b=["y", "x"]))
    topic = table["topics"]["things"]
    assert table["faults"] == [] and topic["side"] == "engine" and topic["access"] == "each role"
    assert topic["streams"] == {"each role": ["x", "y"]}
    assert topic["reads"]["padspan_ha/b"] == {"access": "never", "module": "ws_b.py", "fields": ["y", "x"]}


def test_a_topic_whose_reads_all_need_an_administrator_is_for_the_administrator_only() -> None:
    table = tool.build_table([_row("a", "bridge", "always")], _design(admin=["a"]), _fields(a=["x"]))
    assert table["topics"]["admin"]["access"] == "administrator only"
    assert table["topics"]["admin"]["streams"] == {"administrator": ["x"]} and table["topics"]["admin"]["side"] == "bridge"


def test_a_topic_with_two_rules_has_a_stream_for_each_role_and_the_member_gets_only_the_members_reads() -> None:
    rows = [_row("open"), _row("secret", admin="always"), _row("guarded", admin="with Enhanced security")]
    table = tool.build_table(rows, _design(mixed=["open", "secret", "guarded"]), _fields(open=["o"], secret=["s"], guarded=["g"]))
    topic = table["topics"]["mixed"]
    assert topic["access"] == "a stream for each role"
    assert topic["streams"] == {"administrator": ["g", "o", "s"], "member": ["o"], "member while Enhanced security is off": ["g", "o"]}


def test_a_handlers_own_rule_replaces_the_commands_gate_and_the_table_says_why() -> None:
    design = _design(guests=["here", "tags"])
    design["topics"]["guests"]["rules"] = {"here": {"access": "with Enhanced security", "why": "a member gets nobody while the setting is on"}}
    table = tool.build_table([_row("here"), _row("tags")], design, _fields(here=["here"], tags=["tags"]))
    topic = table["topics"]["guests"]
    assert table["faults"] == [] and topic["access"] == "a stream for each role"
    assert topic["streams"] == {"administrator": ["here", "tags"], "member": ["tags"], "member while Enhanced security is off": ["here", "tags"]}
    assert topic["reads"]["padspan_ha/here"] == {"access": "with Enhanced security", "module": "ws_here.py", "fields": ["here"],
                                                 "access_why": "a member gets nobody while the setting is on"}
    assert "access_why" not in topic["reads"]["padspan_ha/tags"]


def test_a_rule_with_fields_holds_for_those_fields_only() -> None:
    design = _design(guests=["here"])
    design["topics"]["guests"]["rules"] = {"here": {"access": "with Enhanced security", "fields": ["here"], "why": "names go to an administrator"}}
    table = tool.build_table([_row("here")], design, _fields(here=["enabled", "here"]))
    topic = table["topics"]["guests"]
    assert table["faults"] == []
    assert topic["streams"] == {"administrator": ["enabled", "here"], "member": ["enabled"],
                                "member while Enhanced security is off": ["enabled", "here"]}
    read = topic["reads"]["padspan_ha/here"]
    assert read["access"] == "never" and read["field_access"] == {"here": "with Enhanced security"} and read["access_why"]
    design["topics"]["guests"]["rules"]["here"]["fields"] = ["gone"]
    assert "guests: rules names the field gone, which the reply of here lacks" in tool.build_table([_row("here")], design, _fields(here=["here"]))["faults"]


def test_a_topic_whose_content_differs_by_role_inside_a_field_has_a_stream_for_each_role() -> None:
    design = _design(settings=["settings"])
    design["topics"]["settings"]["role_difference"] = "a key that only an administrator gets"
    topic = tool.build_table([_row("settings")], design, _fields(settings=["settings"]))["topics"]["settings"]
    assert topic["access"] == "a stream for each role" and topic["role_difference"] == "a key that only an administrator gets"
    assert topic["streams"] == {"administrator": ["settings"], "member": ["settings"]}


def test_a_field_of_one_user_stays_out_of_each_stream_and_goes_by_a_command() -> None:
    design = _design(tell=["tell"])
    design["topics"]["tell"]["by_command"] = {"tell": {"fields": ["waiting"], "why": "the caller's own messages"}}
    table = tool.build_table([_row("tell", "bridge")], design, _fields(tell=["enabled", "waiting"]))
    topic = table["topics"]["tell"]
    assert table["faults"] == [] and topic["streams"] == {"each role": ["enabled"]}
    assert topic["reads"]["padspan_ha/tell"]["fields"] == ["enabled"]
    assert topic["by a command"] == {"padspan_ha/tell": {"fields": ["waiting"], "why": "the caller's own messages"}}


def test_a_field_that_a_bridge_module_makes_stays_out_of_each_stream_of_the_engine() -> None:
    design = _design(house=["house"])
    design["topics"]["house"]["by_bridge"] = {"house": {"fields": ["robot"], "why": "a module of the bridge makes it"}}
    table = tool.build_table([_row("house")], design, _fields(house=["data", "robot"]))
    topic = table["topics"]["house"]
    assert table["faults"] == [] and topic["streams"] == {"each role": ["data"]}
    assert topic["reads"]["padspan_ha/house"]["fields"] == ["data"]
    assert topic["by the bridge"] == {"padspan_ha/house": {"fields": ["robot"], "why": "a module of the bridge makes it"}}
    assert "by a command" not in topic


def test_each_fault_of_a_field_by_bridge_is_named() -> None:
    design = _design(house=["house"], card=["card"])
    design["topics"]["house"]["by_bridge"] = {"house": {"fields": ["robot", "gone"]}, "other": {"fields": [], "why": "x"}}
    design["topics"]["house"]["by_command"] = {"house": {"fields": ["robot"], "why": "y"}}
    design["topics"]["card"]["by_bridge"] = {"card": {"fields": ["x"], "why": "z"}}
    faults = tool.build_table([_row("house"), _row("card", "bridge")], design, _fields(house=["data", "robot"], card=["x"]))["faults"]
    assert "house: by_bridge for house gives no reason" in faults
    assert "house: by_bridge names other, which is no read of the topic" in faults
    assert "house: by_bridge names the field gone, which the reply of house lacks" in faults
    assert "house: the field robot of house is in by_command and in by_bridge" in faults
    assert "card: by_bridge is for a topic of the engine" in faults


def test_each_fault_of_a_rule_or_of_a_field_by_command_is_named() -> None:
    design = _design(one=["a"])
    design["topics"]["one"]["rules"] = {"b": {"access": "always", "why": "x"}, "a": {"access": "sometimes"}}
    design["topics"]["one"]["by_command"] = {"a": {"fields": ["gone"], "why": "y"}}
    faults = tool.build_table([_row("a"), _row("b")], _design(one=["a"], two=["b"]) | {"topics": {**design["topics"], "two": {"holds": "two", "reads": ["b"]}}},
                              _fields(a=["x"], b=["y"]))["faults"]
    assert "one: rules names b, which is no read of the topic" in faults
    assert "one: rules for a gives no reason" in faults
    assert "one: an access rule that the table does not know, ['sometimes']" in faults
    assert "one: by_command names the field gone, which the reply of a lacks" in faults


def test_each_fault_of_a_design_is_named() -> None:
    rows = [_row("a"), _row("b", side="bridge"), _row("left"), _row("stays", fate="command")]
    design = _design(one=["a", "b"], two=["a"], three=["stays"], four=["gone"])
    faults = tool.build_table(rows, design, _fields(a=[], b=[]))["faults"]
    assert "one: its reads belong to two sides, bridge and engine" in faults
    assert "a is in the topics one and two" in faults
    assert "three: stays is no read with the fate topic in the command table" in faults
    assert "four: gone is no read with the fate topic in the command table" in faults
    assert "three: the topic replaces no read" in faults
    assert "left has the fate topic and no topic" in faults


def test_a_topic_from_a_read_takes_its_side_and_access_rule_and_the_read_counts_once() -> None:
    rows = [_row("whole"), _row("secret", "bridge", "always")]
    design = _design(whole=["whole"], part=[], hidden=[], parameter=[])
    design["topics"]["part"]["from"] = "whole"
    design["topics"]["hidden"]["from"] = "secret"
    design["topics"]["parameter"] |= {"from": "whole", "parameter": "id",
                                      "by_command": {"whole": {"fields": ["link"], "why": "one user's link"}}}
    design["topics"]["secret"] = {"holds": "secret", "reads": ["secret"]}
    table = tool.build_table(rows, design, _fields(whole=["snapshot", "link"], secret=["x"]))
    assert table["faults"] == []
    part = table["topics"]["part"]
    assert (part["side"], part["access"], part["streams"], part["reads"]) == ("engine", "each role", {"each role": ["link", "snapshot"]}, {})
    assert part["from"] == {"padspan_ha/whole": {"access": "never", "module": "ws_whole.py", "fields": ["snapshot", "link"]}}
    hidden = table["topics"]["hidden"]
    assert (hidden["side"], hidden["access"], hidden["streams"]) == ("bridge", "administrator only", {"administrator": ["x"]})
    with_parameter = table["topics"]["parameter"]
    assert with_parameter["parameter"] == "id" and with_parameter["streams"] == {"each role": ["snapshot"]}
    assert with_parameter["by a command"] == {"padspan_ha/whole": {"fields": ["link"], "why": "one user's link"}}
    # Each read is replaced once: a topic from a read adds no read and takes no read from the topic that replaces it.
    assert table["counts"]["reads"] == 2 and table["counts"]["topics"] == 5 and table["counts"]["engine"] == 3
    assert list(table["topics"]["whole"]["reads"]) == ["padspan_ha/whole"] and "from" not in table["topics"]["whole"]


def test_each_fault_of_a_topic_from_a_read_is_named() -> None:
    design = _design(whole=["whole"], both=["whole"], gone=[])
    design["topics"]["both"]["from"] = "whole"
    design["topics"]["gone"]["from"] = "nothing"
    faults = tool.build_table([_row("whole")], design, _fields(whole=["x"]))["faults"]
    assert faults == ["both: a topic with from replaces no read, so its list of reads is empty",
                      "gone: from names nothing, which is no read with the fate topic in the command table"]


def test_a_command_that_the_panel_repeats_is_listed_with_what_the_rebuild_does() -> None:
    rows = [_row("a"), _row("poll", fate="command"), _row("acts", fate="command") | {"class": "act"}]
    design = _design(one=["a"]) | {"commands_with_a_repeat": {"poll": {"repeat": "every 60s", "then": "the client asks once"}}}
    table = tool.build_table(rows, design, _fields(a=["x"]))
    assert table["faults"] == [] and table["counts"]["commands with a repeat"] == 1
    assert table["commands_with_a_repeat"] == {"padspan_ha/poll": {"repeat": "every 60s", "then": "the client asks once"}}
    design["commands_with_a_repeat"] = {"a": {"repeat": "x", "then": "y"}, "acts": {"repeat": "x", "then": "y"}, "poll": {"repeat": "x"}}
    faults = tool.build_table(rows, design, _fields(a=["x"]))["faults"]
    assert "commands_with_a_repeat names a, which is no read with the fate command" in faults
    assert "commands_with_a_repeat names acts, which is no read with the fate command" in faults
    assert "commands_with_a_repeat for poll lacks its repeat or what the rebuild does" in faults


def test_a_read_with_no_handler_and_a_reply_with_an_open_part_show_in_the_table_and_in_the_counts() -> None:
    replies = {"padspan_ha/a": {"fields": ["x"], "open": ["view(hass)"]}}
    table = tool.build_table([_row("a"), _row("b")], _design(things=["a", "b"]), replies)
    reads = table["topics"]["things"]["reads"]
    assert reads["padspan_ha/a"]["open"] == ["view(hass)"] and reads["padspan_ha/b"]["open"] == ["no handler found"]
    assert table["counts"]["reads with an open reply"] == 2 and table["counts"]["topics"] == 1 and table["counts"]["reads"] == 2


@needs_legacy_worktree
def test_the_committed_table_is_current_and_the_design_has_no_fault() -> None:
    assert tool.main(["--check", str(TABLES / "topics.json")]) == 0


@pytest.fixture(scope="module")
def committed() -> dict:
    return json.loads((TABLES / "topics.json").read_text(encoding="utf-8"))


def test_each_read_with_the_fate_topic_is_in_one_topic_and_each_topic_has_one_side(committed) -> None:
    commands = json.loads((TABLES / "commands.json").read_text(encoding="utf-8"))["commands"]
    wanted = sorted(row["type"] for row in commands if row.get("fate") == "topic")
    placed = sorted(kind for topic in committed["topics"].values() for kind in topic["reads"])
    assert placed == wanted and committed["faults"] == []
    assert all(topic["side"] in ("engine", "bridge") and topic["holds"] for topic in committed["topics"].values())


def test_the_plans_first_topics_are_in_the_table(committed) -> None:
    for name in ("status", "devices", "maps", "calibration", "house3d", "settings"):
        assert name in committed["topics"], name


def test_no_members_stream_holds_a_field_of_a_read_that_needs_an_administrator(committed) -> None:
    for name, topic in committed["topics"].items():
        if topic["access"] != "a stream for each role":
            continue
        members = {f for read in topic["reads"].values() if read["access"] == "never" for f in read["fields"]
                   if read.get("field_access", {}).get(f, "never") == "never"}
        assert set(topic["streams"]["member"]) == members, name
