# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The two commands that parse a floorplan file, of the engine's side (ws_floorplan_import.py).

The first five cases came from the legacy files tests/test_roomplan_import.py and tests/test_addon_gates.py, which
called each websocket handler with a connection. A case here calls the command through `commands.run`, and it asserts
on the reply what the legacy case asserted on the connection. The legacy gate case gave the settings a licence key.
The engine holds no key, so its case gives the engine the bridge's answer in the input `features`. Each other case
is new, and its docstring says so.
"""
from __future__ import annotations

import base64
import io
import zipfile
from types import SimpleNamespace

import pytest

from padspan_engine import commands, licence
from padspan_engine import quiet_errors as Q
from padspan_engine import ws_floorplan_import as WFI
from padspan_engine.const import DATA_SETTINGS, DOMAIN, FREE_BASICS_FROM_TS
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.sh3d_import import parse_sh3d
from padspan_engine.storage import db
from tests.engine.test_roomplan_import import _bytes, _room

SH3D, ROOMPLAN = "padspan_ha/floorplan_import_sh3d", "padspan_ha/floorplan_import_roomplan"
_B64 = base64.b64encode(_bytes(_room())).decode("ascii")


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


def _engine(database, tmp_path, on: bool | None) -> Engine:
    """An engine whose settings hold the RoomPlan switch as `on`, or no such key for None."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={} if on is None else {"roomplan_import_enabled": on})}
    return engine


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


async def _rp(engine: Engine, b64: str) -> messages.Reply:
    return await commands.run(engine, ROOMPLAN, {"roomplan_base64": b64})


def _sh3d_file() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Home.xml", '<home><room name="A"><point x="0" y="0"/><point x="100" y="0"/>'
                                '<point x="100" y="100"/></room></home>')
    return buf.getvalue()


async def test_off_by_default_and_refused_while_off(database, tmp_path) -> None:
    assert DEFAULT_SETTINGS["roomplan_import_enabled"] is False
    for on in (None, False):
        code, message = _refused(await _rp(_engine(database, tmp_path, on), _B64))
        assert code == WFI.ROOMPLAN_OFF_CODE and message == "RoomPlan import is off (Settings -> Features)"


async def test_on_it_parses_the_upload(database, tmp_path) -> None:
    out = _result(await _rp(_engine(database, tmp_path, True), _B64))
    assert out["source"] == "roomplan" and out["rooms"][0]["name"] == "Kitchen"


@pytest.mark.parametrize("b64,code", [
    ("A" * ((WFI.MAX_SH3D_BYTES * 4) // 3 + 8), "upload_too_large"),
    ("not base64!!", "bad_base64"),
    (base64.b64encode(b"{}").decode("ascii"), "parse_failed"),
], ids=["too-large", "bad-base64", "not-roomplan"])
async def test_same_upload_cap_and_errors_as_the_sh3d_command(database, tmp_path, b64, code) -> None:
    assert _refused(await _rp(_engine(database, tmp_path, True), b64))[0] == code


async def test_the_sh3d_command_is_unchanged_and_ignores_the_setting(database, tmp_path) -> None:
    raw = _sh3d_file()
    b64 = base64.b64encode(raw).decode("ascii")
    for on in (None, False, True):
        out = _result(await commands.run(_engine(database, tmp_path, on), SH3D, {"sh3d_base64": b64}))
        assert out == parse_sh3d(raw)


@pytest.mark.parametrize("answer, now, later", [
    (None, True, False),                                    # no answer yet: kept until maps is on sale, then refused
    ({"tier": "free", "addons": []}, True, False),          # free: the same
    ({"tier": "free", "addons": ["audio"]}, True, False),   # another add-on: the same
    ({"tier": "free", "addons": ["maps"]}, True, True),
    ({"tier": "pro", "addons": list(licence.ADDONS)}, True, True),
])
async def test_the_basic_scan_import_gate(database, tmp_path, monkeypatch, answer, now: bool, later: bool) -> None:
    """A floor plan from a scan is each install's until the add-on `maps` is on sale. From that moment it needs the
    add-on, which the bridge's answer names for a key that holds it and for the Pro tier."""
    engine = _engine(database, tmp_path, True)
    if answer is not None:
        licence.take_input(engine, answer)
    assert (await _rp(engine, _B64)).ok is now
    monkeypatch.setattr(licence, "_clock", lambda: float(FREE_BASICS_FROM_TS))
    reply = await _rp(engine, _B64)
    assert reply.ok is later
    if not later:
        assert _refused(reply) == (WFI.ROOMPLAN_ADDON_CODE, WFI.ROOMPLAN_ADDON_MESSAGE)


async def test_the_refusal_of_a_large_upload_holds_its_template_and_its_value(database, tmp_path) -> None:
    """New: the legacy refusal sent the sentence as a template with the limit as its value, so each language shows
    it. The reply holds both, for each of the two commands."""
    limit = 10 * 1024 * 1024                    # the legacy limit in bytes, as a number of this test's own
    big = "A" * ((limit * 4) // 3 + 5)          # one character more than the limit's base64 text can have
    engine = _engine(database, tmp_path, True)
    for name, field in ((SH3D, "sh3d_base64"), (ROOMPLAN, "roomplan_base64")):
        reply = await commands.run(engine, name, {field: big})
        assert _refused(reply) == ("upload_too_large", "File exceeds the 10 MB limit")
        assert (reply.translation_key, reply.translation_placeholders) == ("File exceeds the {mb} MB limit", {"mb": 10})
        # One character less than the limit is no large upload: the text is then refused as no base64 or no file.
        assert _refused(await commands.run(engine, name, {field: big[:-2]}))[0] != "upload_too_large"


async def test_an_upload_that_is_no_base64_is_counted_and_a_missing_field_is_an_empty_upload(database, tmp_path) -> None:
    """New: each command counts a text that is no base64 under its own quiet error site. The bridge's schema does
    not require the field, and the legacy body read an absent one as empty text, which is no file."""
    engine = _engine(database, tmp_path, True)
    assert _refused(await commands.run(engine, SH3D, {"sh3d_base64": "not base64!!"})) == ("bad_base64", "Could not decode the uploaded file")
    assert _refused(await _rp(engine, "not base64!!")) == ("bad_base64", "Could not decode the uploaded file")
    assert (Q.COUNTS["ws_floorplan_import:sh3d_base64"], Q.COUNTS["ws_floorplan_import:roomplan_base64"]) == (1, 1)
    assert _refused(await commands.run(engine, SH3D, {}))[0] == "parse_failed"
    assert _refused(await commands.run(engine, ROOMPLAN, {}))[0] == "parse_failed"


async def test_a_file_that_is_no_sh3d_gets_the_parsers_sentence(database, tmp_path) -> None:
    """New: the sh3d command gives the parser's own sentence for a file that it cannot read."""
    reply = await commands.run(_engine(database, tmp_path, None), SH3D, {"sh3d_base64": base64.b64encode(b"no zip").decode("ascii")})
    code, message = _refused(reply)
    assert code == "parse_failed" and message
    with pytest.raises(Exception) as caught:
        parse_sh3d(b"no zip")
    assert message == str(caught.value)
