"""The opt-in report's health.phones (phone_report.py): does anything but a key
follow an iPhone, and how well does each way work?

The owner asked for real field data on it. A house sends, as words and counts:
each phone, watch or tablet by kind and by the way PadSpan follows it, and for
each Bluetooth way the share of polls with a fresh reading and with a room and
the gaps over 10 minutes, kept apart for the time its person was home (by a
location or router tracker, never a Bluetooth one) and all day where nothing
can tell. Never a name, an address, a key or a person.

The point is a fair comparison between a key and the ways without one, so the
rules are the same for every way: a device never heard in the window is its own
figure (silent, and its hours) beside the shares of those heard; an address someone named for a phone that has a key now is
a leftover; another integration following a phone by its key is a key way; a
bridging guess is never "heard"; one phone is never counted twice.

The house below is made up: an iPhone with a key from irk-capture tied to its
Companion app, an iPhone followed by a rotating address someone named, an
Android phone followed by the Companion app's beacon, an iPhone with only the
app's GPS, an iPad whose person carries a watch PadSpan follows by its key, and
a key ring that is no phone.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.padspan_ha import phone_report as P
from custom_components.padspan_ha import private_ble_resolver as pbr
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha.const import DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.label_follow import LabelLinks

_IRK_A = "00112233445566778899aabbccddeeff"          # the iPhone's key, from irk-capture
_IRK_C = "a1b2c3d4e5f60718293a4b5c6d7e8f90"          # the watch's, from Private BLE Device
_MAC_SAM = "5A:11:22:33:44:55"                        # a rotating address, named by hand
_MAC_KEYS = "D4:11:22:33:44:66"                       # a key ring's fixed address
_UUID_J = "fda50693-a4e2-4fb1-afcf-c6eb07647825"      # the Android phone's Companion app beacon
_IB_J = f"ibeacon:{_UUID_J}:100:40004"
_KEY_A, _KEY_C, _SAM = "irk:" + _IRK_A, "irk:" + _IRK_C, f"ble:{_MAC_SAM}"
_SECRETS = [_IRK_A, _IRK_C, _MAC_SAM, _MAC_KEYS, _UUID_J, _UUID_J.replace("-", ""), "Alex", "Sam", "Jordan",
            "Robin", "Casey", "iPhone16,2", "Pixel 8", "Kitchen", "Den", "device_tracker", "person.", "dev-"]
_ROOT = Path(__file__).resolve().parents[1]


def _ent(eid, device_id=None, platform="mobile_app", entry=None):
    return SimpleNamespace(entity_id=eid, device_id=device_id, platform=platform, disabled_by=None,
                           config_entry_id=entry)


def _st(eid, state, **attrs):
    return SimpleNamespace(entity_id=eid, state=state, attributes=attrs)


def _house(monkeypatch, *, enabled=True):
    """A made-up house, registries and all. h.home(tracker, state) moves a tracker."""
    # The engine's two registry classes, which stand where Home Assistant's helper modules stood (ha_views.py).
    from padspan_engine.ha_views import device_registry as dr_mod, entity_registry as er_mod
    devices = {
        "dev-alex": SimpleNamespace(id="dev-alex", config_entry_id="e-alex", model="iPhone16,2", manufacturer="Apple",
                                    name="Alex's iPhone", name_by_user=None),
        "dev-jordan": SimpleNamespace(id="dev-jordan", config_entry_id="e-jordan", model="Pixel 8",
                                      manufacturer="Google", name="Jordan's Pixel 8", name_by_user=None),
        "dev-robin": SimpleNamespace(id="dev-robin", config_entry_id="e-robin", model="iPhone15,4",
                                     manufacturer="Apple", name="Robin's iPhone", name_by_user=None),
        "dev-casey": SimpleNamespace(id="dev-casey", config_entry_id="e-casey", model="iPad13,1", manufacturer="Apple",
                                     name="Casey's iPad", name_by_user=None),
        "dev-casey-watch": SimpleNamespace(id="dev-casey-watch", config_entry_id="e-pbd", model=None,
                                           manufacturer=None, name="Casey's Apple Watch", name_by_user=None),
        "dev-light": SimpleNamespace(id="dev-light", config_entry_id="e-hue", model="LCA001", manufacturer="Signify",
                                     name="Kitchen light", name_by_user=None),
    }
    ents = {e.entity_id: e for e in (
        _ent("device_tracker.alex_iphone", "dev-alex"), _ent("device_tracker.jordan_pixel", "dev-jordan"),
        _ent("sensor.jordan_pixel_ble_transmitter", "dev-jordan"), _ent("device_tracker.robin_iphone", "dev-robin"),
        _ent("device_tracker.casey_ipad", "dev-casey"),
        _ent("device_tracker.alex_padspan", None, DOMAIN),
        _ent("device_tracker.alex_router", None, "unifi"),
        _ent("device_tracker.casey_s_apple_watch", "dev-casey-watch", "private_ble_device", "e-pbd"),
    )}
    monkeypatch.setattr(dr_mod, "async_get", lambda hass: SimpleNamespace(devices=devices), raising=False)
    monkeypatch.setattr(er_mod, "async_get", lambda hass: SimpleNamespace(entities=ents, async_get=ents.get),
                        raising=False)
    states = {
        "device_tracker.alex_iphone": _st("device_tracker.alex_iphone", "home", source_type="gps"),
        "device_tracker.jordan_pixel": _st("device_tracker.jordan_pixel", "home", source_type="gps"),
        "device_tracker.robin_iphone": _st("device_tracker.robin_iphone", "not_home", source_type="gps"),
        "device_tracker.casey_ipad": _st("device_tracker.casey_ipad", "home", source_type="gps"),
        # Trackers that hear Bluetooth: never asked whether anyone is home.
        "device_tracker.casey_s_apple_watch": _st("device_tracker.casey_s_apple_watch", "not_home",
                                                  source_type="bluetooth_le"),
        "device_tracker.alex_padspan": _st("device_tracker.alex_padspan", "Kitchen", source_type="bluetooth_le"),
        # Alex's second tracker: the router's.
        "device_tracker.alex_router": _st("device_tracker.alex_router", "home", source_type="router"),
        "sensor.jordan_pixel_ble_transmitter": _st("sensor.jordan_pixel_ble_transmitter", "Transmitting",
                                                   UUID=_UUID_J, Major=100, Minor=40004),
    }
    persons = [
        _st("person.alex", "home", friendly_name="Alex", device_trackers=[
            "device_tracker.alex_iphone", "device_tracker.alex_padspan", "device_tracker.alex_router"]),
        _st("person.casey", "home", friendly_name="Casey",
            device_trackers=["device_tracker.casey_ipad", "device_tracker.casey_s_apple_watch"]),
    ]
    zones = [_st("zone.home", "2", friendly_name="Home", latitude=49.0, longitude=-123.0, radius=100),
             _st("zone.garden", "0", friendly_name="Garden", latitude=49.0001, longitude=-123.0, radius=5),
             _st("zone.work", "0", friendly_name="Work", latitude=49.2, longitude=-123.1, radius=100)]

    def _all(domain=None):
        return {"person": persons, "zone": zones}.get(domain, [])

    entries = [SimpleNamespace(entry_id="e-alex", data={"os_name": "iOS"}),
               SimpleNamespace(entry_id="e-jordan", data={"os_name": "Android"}),
               SimpleNamespace(entry_id="e-robin", data={"os_name": "iOS"}),
               SimpleNamespace(entry_id="e-casey", data={"os_name": "iPadOS"})]
    pbd = [SimpleNamespace(entry_id="e-pbd", data={})]
    labels = {_MAC_SAM: {"label": "Sam's iPhone"}, _MAC_KEYS: {"label": "Alex's keys"},
              _IB_J.upper(): {"label": "Jordan's Pixel"}}
    settings = SimpleNamespace(data={
        "telemetry_enabled": enabled,
        "telemetry_install_id": "8f0d0f7e-2c8f-4c8a-9d1c-0f2c3d4e5f60",
        "irk_devices": [{"name": "Alex's iPhone", "irk_hex": _IRK_A, "via": "irk_capture", "device_id": "dev-alex"}],
        "followed_addrs": [_IB_J.upper()],
    })
    h = MagicMock()
    h.data = {DOMAIN: {DATA_SETTINGS: settings, DATA_OBJECTS: SimpleNamespace(all=lambda: dict(labels))}}
    h.config_entries.async_entries = lambda domain: {"mobile_app": entries, "private_ble_device": pbd}.get(domain, [])
    h.states = SimpleNamespace(get=lambda eid, default=None: states.get(eid, default), async_all=_all)
    r = pbr.PrivateBLEResolver(h)
    r._devices = [{"canonical_id": _KEY_A, "name": "Alex's iPhone", "irk_bytes": bytes.fromhex(_IRK_A)},
                  {"canonical_id": _KEY_C, "name": "Casey's Apple Watch", "irk_bytes": bytes.fromhex(_IRK_C)}]
    r._source_info = [{"source": "padspan", "via": "irk_capture"},
                      {"source": "private_ble_device", "entry_id": "e-pbd"}]
    pbr._resolvers[id(h)] = r
    h.home = lambda tracker, state: setattr(states[tracker], "state", state)
    h.labels, h.ents, h.devices, h.states_by_id, h.persons = labels, ents, devices, states, persons
    return h


@pytest.fixture
def house(monkeypatch):
    # The engine's module marks a save of the counters in its own data, so the fixture replaces nothing for it.
    h = _house(monkeypatch)
    yield h
    pbr._resolvers.pop(id(h), None)


_FIRST = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc).timestamp()
_real_persist = T._persist_counters           # the fixture stubs it; the tests of the file put it back


def _objects(*, alex_age=3.0, sam_age=2.0, jordan_age=1.0, casey_age=4.0, drop=()):
    """The poll's result as the coordinator hands it over: the house's devices and a stranger."""
    out = {
        _KEY_A: {"key": _KEY_A, "kind": "private_ble", "age_s": alex_age, "room": "Kitchen",
                 "private_ble_name": "Alex's iPhone"},
        _KEY_C: {"key": _KEY_C, "kind": "private_ble", "age_s": casey_age, "room": "Office",
                 "private_ble_name": "Casey's Apple Watch", "linked_entities": ["device_tracker.casey_s_apple_watch"]},
        _SAM: {"key": _SAM, "kind": "ble", "address": _MAC_SAM, "age_s": sam_age, "room": "Den",
               "user_label": "Sam's iPhone", "identified": True, "address_type": "random",
               "first_seen": datetime.fromtimestamp(_FIRST - 300, tz=timezone.utc).isoformat()},
        f"ble:{_MAC_KEYS}": {"key": f"ble:{_MAC_KEYS}", "kind": "ble", "address": _MAC_KEYS, "age_s": 5.0,
                             "room": "Den", "user_label": "Alex's keys", "identified": True, "address_type": "random"},
        _IB_J: {"key": _IB_J, "kind": "ibeacon", "age_s": jordan_age, "room": "Hall", "user_label": "Jordan's Pixel",
                "identified": True},
        "ble:7B:00:00:00:00:01": {"key": "ble:7B:00:00:00:00:01", "kind": "ble", "age_s": 1.0, "room": "Hall"},
    }
    for k in drop:
        out.pop(k, None)
    return out


def _mine(objects):
    return lambda key: bool((objects.get(key) or {}).get("identified") or (objects.get(key) or {}).get("user_label")
                            or (objects.get(key) or {}).get("kind") == "private_ble")


def _poll(h, objects, t, links=None):
    if links is not None:
        h.data[DOMAIN]["label_links"] = links
    P.note_poll(h, objects, _mine(objects), now=t, wall=_FIRST + t)


def _run_polls(h, n, t, objects, links=None, step=10.0):
    for _ in range(n):
        _poll(h, objects(t) if callable(objects) else objects, t, links)
        t += step
    return t


def test_the_explicit_links_that_tie(house):
    """A key saved from the phone (device_id), the app's beacon UUID, a thing on the app's own
    Home Assistant device; and whose: a person's configured trackers, PadSpan's own among them."""
    objs = _objects()
    known = P.classify(house, objs, _mine(objs))
    assert known.tracks[_KEY_A].app.device_id == "dev-alex"                   # the key's own record
    assert known.tracks[_IB_J].app.device_id == "dev-jordan"                  # the beacon's UUID
    # An address on Robin's app device (a Bluetooth connection of it): Robin's phone, whatever its name.
    objs["ble:5B:22:33:44:55:66"] = {"key": "ble:5B:22:33:44:55:66", "kind": "ble", "address": "5B:22:33:44:55:66",
                                     "age_s": 2.0, "room": "Hall", "user_label": "Pocket", "identified": True,
                                     "address_type": "random", "device": {"device_id": "dev-robin"}}
    # Sam's address, whose person lists PadSpan's own tracker for it. The object carries the temporary padspan_id
    # every snapshot stamps on it, which device_tracker._stable_uid_key does not trust: its tracker's unique_id
    # is built from the key.
    from custom_components.padspan_ha.device_tracker import _stable_uid_key, tracker_unique_id
    objs[_SAM]["padspan_id"] = "eph_5a1122334455"
    uid = tracker_unique_id(_stable_uid_key(house, _SAM, objs[_SAM]))
    assert uid == f"padspan_ha__ble_{_MAC_SAM.replace(':', '_')}__tracker"
    house.ents["device_tracker.sam"] = SimpleNamespace(entity_id="device_tracker.sam", device_id=None, platform=DOMAIN,
                                                       disabled_by=None, config_entry_id=None, unique_id=uid)
    house.persons.append(_st("person.sam", "home", friendly_name="Sam", device_trackers=["device_tracker.sam"]))
    known = P.classify(house, objs, _mine(objs))
    t = known.tracks["ble:5B:22:33:44:55:66"]
    assert (t.kind, t.way, t.app.device_id, t.gate) == ("iphone", "addr", "dev-robin", "home")
    assert known.tracks[_SAM].person.entity_id == "person.sam" and known.tracks[_SAM].app is None


# ── the window: a send takes it, a failed one gives it back, a restart keeps it ──

class _Store:
    data = None
    saves: list

    def __init__(self):
        self.saves = []

    async def async_load(self):
        return self.data

    async def async_save(self, data):
        self.data = json.loads(json.dumps(data))
        self.saves.append(self.data)


def _drain(tasks):
    while tasks:
        asyncio.run(tasks.pop(0))


def test_the_window_survives_a_restart_and_is_kept_only_as_ids(house, monkeypatch):
    st = _Store()
    tasks = []
    house.async_create_task = tasks.append
    house.data[DOMAIN][T._DATA_COUNTERS_STORE] = st
    _run_polls(house, 31, 0.0, _objects())
    monkeypatch.setattr(T, "_persist_counters", _real_persist)
    T._persist_counters(house, now=True)
    _drain(tasks)
    assert st.data["phones"]["rows"]["iphone/key_irk_capture/home"][0] == 31
    text = json.dumps(st.data)
    for secret in (_IRK_A, _MAC_SAM, "Alex"):
        assert secret not in text, "the file keeps short ids, never an address or a key"
    h2 = _house(monkeypatch)
    try:
        h2.async_create_task = tasks.append
        h2.data[DOMAIN][T._DATA_COUNTERS_STORE] = st
        # Production order: the first polls come before the saved counters are read back. Unheard since the
        # restart, they wait; read back, the key was heard before it, so they count.
        _run_polls(h2, 2, 0.0, _objects(drop=(_KEY_A,)))
        assert P.window(h2).pending
        asyncio.run(T.async_restore_counters(h2))
        assert P.window(h2).rows["iphone/key_irk_capture/home"][0] == 33
        assert not any("iphone/key_irk_capture/home" in p for p in P.window(h2).pending.values())
        _drain(tasks)
    finally:
        pbr._resolvers.pop(id(h2), None)


def test_the_send_takes_the_window_a_failed_one_gives_it_back_and_two_at_once_lose_nothing(house, monkeypatch):
    """The production path: build_payload(consume=False), then _take_windows, the POST."""
    import sys
    import types
    from tests.test_telemetry import _hass as _report_hass
    monkeypatch.setattr(T, "_persist_counters", _real_persist)
    st = _Store()
    tasks = []
    h = _report_hass()
    h.async_create_task = tasks.append
    h.data[DOMAIN].update({k: v for k, v in house.data[DOMAIN].items() if k != DATA_SETTINGS})
    h.data[DOMAIN][DATA_SETTINGS].data.update({k: house.data[DOMAIN][DATA_SETTINGS].data[k]
                                               for k in ("irk_devices", "followed_addrs")})
    h.data[DOMAIN][T._DATA_COUNTERS_STORE] = st
    h.config_entries.async_entries = house.config_entries.async_entries
    h.states = house.states
    objs = _objects()
    h.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(_coverage_floor=None, data=objs,
                                                             is_identified_object=_mine(objs))
    pbr._resolvers[id(h)] = pbr._resolvers[id(house)]
    sent = []

    class _Resp:
        def __init__(self, status): self.status = status
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def json(self, content_type=None): return {"ok": True}

    class _Session:
        def __init__(self, status): self._s = status

        def post(self, url, data=None, **k):
            sent.append(json.loads(data))
            return _Resp(self._s)
    fake = types.ModuleType("homeassistant.helpers.aiohttp_client")
    monkeypatch.setitem(sys.modules, "homeassistant.helpers.aiohttp_client", fake)

    async def _no(*a, **k):
        return None
    monkeypatch.setattr(T, "ensure_snapshot", _no)
    monkeypatch.setattr(T, "ensure_hw", _no)
    monkeypatch.setattr(T, "ensure_plan_ai", _no)
    try:
        _run_polls(h, 31, 0.0, objs)
        fake.async_get_clientsession = lambda hass: _Session(500)
        assert asyncio.run(T.send_now(h, force=True))["sent"] is False
        phones = sent[-1]["health"]["phones"]
        assert phones["ways"]["iphone"]["key_irk_capture"]["home"]["fresh"] == 100
        assert P.window(h).rows["iphone/key_irk_capture/home"][0] == 31, "a failed send gives it back"
        fake.async_get_clientsession = lambda hass: _Session(200)
        assert asyncio.run(T.send_now(h, force=True))["sent"] is True
        assert P.window(h).empty(), "an accepted send took it"
        _drain(tasks)
        kept = st.data["phones"]
        assert not kept["rows"] and not kept["pending"] and not kept["secs"], "the file holds none of what went"
        assert kept["tracked"], "only what the window carries: what is followed, and its kind"
        # Two sends at once: each holds its own window, and only a failed one's comes back.
        _run_polls(h, 10, 400.0, objs)
        first = T._take_windows(h)
        _run_polls(h, 5, 600.0, objs)
        second = T._take_windows(h)
        assert first[4].rows["iphone/key_irk_capture/home"][0] == 10
        assert second[4].rows["iphone/key_irk_capture/home"][0] == 5
        T._give_back_windows(h, second)
        T._give_back_windows(h, first)
        assert P.window(h).rows["iphone/key_irk_capture/home"][0] == 15
        _drain(tasks)
    finally:
        pbr._resolvers.pop(id(h), None)


def test_opting_in_again_clears_the_phones_from_the_counters_file_too(house, monkeypatch):
    """Review probe: the old window was written after the opt-in reset."""
    monkeypatch.setattr(T, "_persist_counters", _real_persist)
    st = _Store()
    tasks = []
    house.async_create_task = tasks.append
    house.data[DOMAIN][T._DATA_COUNTERS_STORE] = st
    _run_polls(house, 31, 0.0, _objects())
    T._persist_counters(house, now=True)
    _drain(tasks)
    assert "phones" in st.data
    T.reset_windows(house)
    _drain(tasks)
    kept = st.saves[-1]["phones"]
    assert not kept["rows"] and not kept["pending"] and not kept["secs"] and P.window(house).empty()
    assert kept["tracked"], "what is followed and its kind are no count: kept"


def test_a_bad_count_drops_the_phones_alone_never_the_report(house):
    from custom_components.padspan_ha import quiet_errors as Q
    from tests.test_telemetry import _hass as _report_hass
    h = _report_hass()
    before = Q.COUNTS["phone_report:refused"]
    P.window(h).rows["iphone/addr/day"] = [10, 5, 9, 3, 0, 100.0, 0, 0]           # fresh above the polls aged: can't be
    p = T.build_payload(h)
    assert "phones" not in p["health"] and P.window(h).empty()
    assert Q.COUNTS["phone_report:refused"] == before + 1
    T.assert_shareable(p)
    # A saved window with impossible counts is not read back at all.
    bad = P.Window()
    bad.rows["iphone/addr/day"] = [10, 5, 3, 11, 0, 100.0, 0, 0]                  # placed above the polls
    assert P.Window.from_state(bad.to_state()).empty()
    good = P.Window()
    good.rows["iphone/addr/day"] = [10, 5, 3, 4, 1, 100.0, 2, 0]
    assert P.Window.from_state(good.to_state()).rows == good.rows


# ── the report ──────────────────────────────────────────────────────────────

def test_the_report_carries_kinds_ways_and_counts_and_nothing_from_the_house(house):
    _run_polls(house, 40, 0.0, _objects())
    ads = [
        {"address": "4A:00:00:00:00:01", "age_s": 5, "manufacturer_data": {"76": "0x10 0x05 0x01 0x18 0x44 0x55 0x66"},
         "_xref": {"kind": "private_ble", "identified": False, "label": "Alex's iPhone"}},
        {"address": "4A:00:00:00:00:02", "age_s": 20, "manufacturer_data": {"76": "0x10 0x05 0x01 0x18 0x44 0x55 0x77"},
         "_xref": None},
        {"address": "4A:00:00:00:00:02", "age_s": 21, "manufacturer_data": {"76": "0x10 0x05 0x01 0x18 0x44 0x55 0x77"}},
        {"address": "4A:00:00:00:00:03", "age_s": 200, "manufacturer_data": {"76": "0x10 0x05 0x01 0x18 0x44 0x55 0x66"}},
        {"address": "4A:00:00:00:00:04", "age_s": 1, "manufacturer_data": {"76": "0x07 0x05 0x01 0x18 0x44 0x55 0x66"}},
        {"address": "4A:00:00:00:00:05", "age_s": 1, "manufacturer_data": {"76": "0x02 0x15 0x01 0x18 0x44 0x55 0x66"}},
        {"address": "4A:00:00:00:00:06", "age_s": 1, "manufacturer_data": {}},
    ]
    out = P.section(house, P.window(house), _objects(), ads, _mine(_objects()))
    assert out["air"] == {"apple": 2, "own": 1}
    assert set(out) == {"hours", "app", "air", "ways"}
    assert set(out["ways"]) == {"iphone", "android", "apple_watch", "ipad"}
    assert set(out["ways"]["iphone"]) == {"key_irk_capture", "addr", "gps"}
    P.check(out)
    T.assert_shareable({"health": {"phones": out}})
    text = json.dumps(out)
    for secret in _SECRETS:
        assert secret not in text, secret
    assert len(text) < 800, len(text)


def test_the_whole_report_passes_the_receiver_s_own_checks(house):
    """server/telemetry.php's own lists, read from the file: the top-level keys it
    allows and every identifier shape it refuses, run over a report built the way a
    send builds it (consume=False). PHP itself is not run here."""
    from tests.test_telemetry import _hass as _report_hass
    php_path = _ROOT / "server" / "telemetry.php"
    if not php_path.exists():
        pytest.skip("no server/ in this tree (the Bright derivation carries none)")
    php = php_path.read_text(encoding="utf-8")
    allowed = set(re.findall(r"'([a-z_]+)'", php[php.index("$allowed = array("):].split(");")[0]))
    shapes_src = php[php.index("$shapes = array("):].split(");\n")[0]
    patterns = [m.group(1).replace("\\'", "'") for m in re.finditer(r"'((?:[^'\\]|\\.)*)'", shapes_src)]
    assert len(patterns) == 6
    h = _report_hass()
    objs = _objects()
    h.data[DOMAIN].update({k: v for k, v in house.data[DOMAIN].items() if k != DATA_SETTINGS})
    h.data[DOMAIN][DATA_SETTINGS].data.update({k: house.data[DOMAIN][DATA_SETTINGS].data[k]
                                               for k in ("irk_devices", "followed_addrs")})
    h.config_entries.async_entries = house.config_entries.async_entries
    h.states = house.states
    h.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(_coverage_floor=None, data=objs,
                                                             is_identified_object=_mine(objs))
    pbr._resolvers[id(h)] = pbr._resolvers[id(house)]
    try:
        _run_polls(h, 31, 0.0, objs)
        p = T.build_payload(h)
        assert p["health"]["phones"]["ways"]["iphone"]["key_irk_capture"]["home"]["fresh"] == 100
        assert set(p) <= allowed, set(p) - allowed
        flat = json.dumps({k: v for k, v in p.items() if k != "install_id"}, separators=(",", ":"))
        for pat in patterns:
            body, flags = pat[1:pat.rindex("/")], pat[pat.rindex("/") + 1:]
            assert not re.search(body, flat, re.I if "i" in flags else 0), f"telemetry.php would refuse: {pat}"
        T.assert_shareable(p)
        text = json.dumps(p)
        for secret in _SECRETS:
            assert secret not in text, secret
        assert not P.window(h).empty(), "building a report (the Preview) keeps the window"
    finally:
        pbr._resolvers.pop(id(h), None)


def test_a_house_with_no_phones_says_so_with_an_empty_section(monkeypatch):
    from homeassistant.helpers import device_registry as dr_mod, entity_registry as er_mod
    monkeypatch.setattr(dr_mod, "async_get", lambda hass: SimpleNamespace(devices={}), raising=False)
    monkeypatch.setattr(er_mod, "async_get", lambda hass: SimpleNamespace(entities={}, async_get=lambda e: None),
                        raising=False)
    h = MagicMock()
    h.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}}
    h.config_entries.async_entries = lambda domain: []
    h.states = SimpleNamespace(get=lambda eid, default=None: default, async_all=lambda domain=None: [])
    out = P.section(h, P.Window(), {}, [])
    assert out == {}
    P.check(out)


@pytest.mark.parametrize("bad", [
    {"ways": {"iphone": {"key_Alex": {"n": 1}}}},
    {"ways": {"toaster": {"addr": {"n": 1}}}},
    {"ways": {"iphone": {"addr": {"n": 1, "name": 3}}}},
    {"ways": {"iphone": {"addr": {"home": {"fresh": 101}}}}},
    {"ways": {"iphone": {"addr": {"day": {"n": -1}}}}},
    {"ways": {"iphone": {"addr": {"day": {"gaps": 1.5}}}}},
    {"ways": {"iphone": {"addr": {"home": {"hours": "1"}}}}},
    {"ways": {"iphone": {"addr": {"away": {"n": 1}}}}},
    {"ways": {"iphone": {"addr": {"n": True}}}},
    {"app": {"iphone": 1, "Alex": 1}},
    {"air": {"apple": 1, "neighbours": 1}},
    {"addr": {"iphone": {"home": {"spans": {"20 minutes": 1}}}}},
    {"addr": {"iphone": {"away": {"lost": 1}}}},
    {"addr": {"iphone": {"home": {"lost": "1"}}}},
    {"hours": -1},
    {"rooms": {"Kitchen": 1}},
    [],
])
def test_the_check_refuses_anything_off_the_lists(bad):
    with pytest.raises(ValueError):
        P.check(bad)
    with pytest.raises(ValueError):
        T.assert_shareable({"health": {"phones": bad}})


def test_the_ways_are_every_identity_source_and_no_way_looks_like_an_identifier():
    assert set(P.KEY_WAYS) == {f"key_{s}" for s in pbr.PrivateBLEResolver.IDENTITY_SOURCES}
    # Every word the section can hold, a kind at a time (all of them at once is past the report's cap).
    for k in P.KINDS:
        T.assert_shareable({"health": {"phones": {
            "hours": 23.4, "app": {k: 1, f"{k}_bt_set": 1, f"{k}_bt_heard": 1}, "misnamed": 1, "more": 1,
            "ways": {k: {w: {"n": 1, "untied": 1, "home": dict.fromkeys(P.GATE_STATS, 1),
                             "day": dict.fromkeys(P.GATE_STATS, 1)}
                         for w in P.WAYS if not (w == "addr_fixed" and k in ("iphone", "ipad", "apple_watch"))}},
            "addr": {k: {g: {"spans": dict.fromkeys(P.SPAN_BUCKETS, 1), "carried": 1, "bridged": 1,
                             **({"lost": 1} if g == "home" else {})} for g in P.GATES}}}}})


# ── the developer's side ────────────────────────────────────────────────────

def _summary():
    import importlib.util
    script = _ROOT / "server" / "telemetry_summary.py"
    if not script.exists():
        pytest.skip("no server/ in this tree (the Bright derivation carries none)")
    spec = importlib.util.spec_from_file_location("telemetry_summary", script)
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    return S


def test_the_summary_weighs_by_device_hours_keeps_home_and_day_apart_and_drops_no_short_row(tmp_path):
    S = _summary()

    def rep(iid, day, phones):
        return {"recv_day": day, "report": {
            "schema": 1, "install_id": iid, "day": day, "version": "0.38.361", "edition": "padspan", "tier": "free",
            "ha_version": "2026.12.2", "env": {}, "features": {}, "usage": {}, "errors": {},
            "health": {"phones": phones}}}
    a, b, c = ("8f0d0f7e-2c8f-4c8a-9d1c-0f2c3d4e5f6" + x for x in "012")
    key = "key_irk_capture"
    lines = [
        rep(a, "2026-12-17", {"app": {"iphone": 1, "iphone_bt_set": 1, "iphone_bt_heard": 1},
                              "ways": {"iphone": {key: {"n": 1, "home": {"n": 1, "hours": 18.0, "fresh": 90, "room": 80,
                                                                         "gaps": 2}}}}}),
        rep(a, "2026-12-18", {"app": {"iphone": 1, "iphone_bt_set": 1, "iphone_bt_heard": 1},
                              "ways": {"iphone": {key: {"n": 1, "home": {"n": 1, "hours": 6.0, "fresh": 50, "room": 40,
                                                                         "gaps": 1}}}}}),
        rep(b, "2026-12-18", {"app": {"iphone": 1, "android": 1, "android_bt_set": 1}, "air": {"apple": 6, "own": 1},
                              "misnamed": 1,
                              "ways": {"iphone": {"addr": {"n": 2, "untied": 2,
                                                           "day": {"n": 1, "hours": 0.3, "fresh": 20, "room": 15,
                                                                   "gaps": 0, "guess": 40, "silent": 1,
                                                                   "silent_hours": 2.5}},
                                                  "gps": {"n": 1}},
                                       "android": {"app": {"n": 1, "home": {"n": 1, "hours": 12.0, "fresh": 95,
                                                                            "room": 95, "gaps": 0},
                                                           "day": {"n": 1, "hours": 12.0, "fresh": 55, "room": 50,
                                                                   "gaps": 6, "ended": 1}},
                                                   # Another integration's tracker with no last-seen time.
                                                   "entity": {"n": 1, "day": {"n": 1, "hours": 5.0, "room": 80,
                                                                              "gaps": 2, "other": 100}}}},
                              "addr": {"iphone": {"day": {"spans": {"15_30m": 3, "5_15m": 1}, "carried": 1,
                                                          "bridged": 1},
                                                  "home": {"spans": {"5_15m": 1}, "carried": 0, "bridged": 0,
                                                           "lost": 1}}}}),
        rep(c, "2026-12-18", []),                     # counted, nothing here (an empty one, as stored)
    ]
    d = tmp_path / "spool"
    d.mkdir()
    (d / "2026-12-18.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    rows, reports = S.load(d, 10000)
    latest = {}
    for (iid, _day), r in sorted(rows.items(), key=lambda kv: kv[0][1]):
        latest[iid] = r
    out = "\n".join(S.phones_section(latest, reports))
    assert "(3 installs report it)" in out
    assert "iphone 2 (1 with a Bluetooth way tied to it, 1 of them heard in the window; 2 installs)" in out
    assert "android 1 (1 with a Bluetooth way tied to it, 0 of them heard in the window; 1 installs)" in out
    assert "6 in 1 installs, 1 of them the house's own" in out
    assert "named for an iPhone, iPad or Watch (never one of those): 1" in out
    assert "addr: fresh is what the owner sees" in out
    assert "-- devices, each install last report --" in out and "-- device-hours, every report --" in out
    rows_out = {tuple(x.split()[:3]): x.split()[3:] for x in out.splitlines() if x.startswith("  ") and len(x.split()) > 7}
    # Devices from the last report: installs, set up, untied, heard, ended, silent. Device-hours over every
    # report: weighted (90*18 + 50*6) / 24 = 80, (80*18 + 40*6) / 24 = 70; 3 gaps in one device-day.
    assert rows_out[("iphone", key, "home")] == ["1", "1", "0", "1", "0", "0", "24.0", "80%", "70%", "3.0", "-",
                                                 "0.0"]
    # A row under half an hour is shown, never dropped; beside its shares, the device never heard and its hours.
    assert rows_out[("iphone", "addr", "day")] == ["1", "2", "2", "1", "0", "1", "0.3", "20%", "15%", "0.0", "40%",
                                                   "2.5"]
    # Home and all day apart, for the same phones; a way that went silent for good says so (ended).
    assert rows_out[("android", "app", "home")][7:9] == ["95%", "95%"]
    assert rows_out[("android", "app", "day")] == ["1", "1", "0", "12.0", "55%", "50%", "12.0", "-", "0.0"]
    # Judged by another standard: marked, no fresh, and no gaps beside it to compare.
    assert rows_out[("android", "entity*", "day")] == ["1", "1", "0", "1", "0", "0", "5.0", "-", "80%", "-", "-",
                                                       "0.0"]
    # An all-day row has no home signal: lost is not measured there, and says so, never 0.
    assert "iphone day: 5_15m 1, 15_30m 3; carried by a name link 1, by MAC Rotation Bridging 1, lost -" in out
    assert "iphone home: 5_15m 1; carried by a name link 0, by MAC Rotation Bridging 0, lost 1" in out
    assert S.phones_section({}, []) == ["iPhones: ways followed and how well (0 installs report it)",
                                        "  none yet (0.38.361 and later)"]


# ── the second review ───────────────────────────────────────────────────────

def _label(house, objs, mac, label, address_type="random"):
    house.labels[mac] = {"label": label}
    objs[f"ble:{mac}"] = {"key": f"ble:{mac}", "kind": "ble", "address": mac, "age_s": 2.0, "room": "Den",
                          "user_label": label, "identified": True, **({"address_type": address_type}
                                                                       if address_type else {})}


# ── the third review ────────────────────────────────────────────────────────

_NEARBY = {"76": "0x10 0x05 0x01 0x18 0x44 0x55 0x66"}


def _pat_key(house):
    key = "irk:" + "cd" * 16
    r = pbr._resolvers[id(house)]
    r._devices.append({"canonical_id": key, "name": "Pat", "irk_bytes": bytes.fromhex("cd" * 16)})
    r._source_info.append({"source": "private_ble_device"})
    return key


# ── the fourth review ───────────────────────────────────────────────────────

def _link_only_beacon(house):
    house.labels.pop(_IB_J.upper())
    house.data[DOMAIN][DATA_SETTINGS].data["followed_addrs"] = []

    def objs_at(heard, key_too=True):
        o = _objects(drop=() if heard else ((_IB_J, _KEY_A) if key_too else (_IB_J,)))
        if heard:
            o[_IB_J] = {"key": _IB_J, "kind": "ibeacon", "age_s": 1.0, "room": "Hall", "identified": True}
        return o
    return objs_at


def test_the_phones_are_trimmed_before_any_usage_counter_iphones_last(house):
    from tests.test_telemetry import _hass as _report_hass
    h = _report_hass()
    objs = _objects()
    h.data[DOMAIN].update({k: v for k, v in house.data[DOMAIN].items() if k != DATA_SETTINGS})
    h.data[DOMAIN][DATA_SETTINGS].data.update({k: house.data[DOMAIN][DATA_SETTINGS].data[k]
                                               for k in ("irk_devices", "followed_addrs")})
    h.config_entries.async_entries = house.config_entries.async_entries
    h.states = house.states
    h.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(_coverage_floor=None, data=objs,
                                                             is_identified_object=_mine(objs))
    pbr._resolvers[id(h)] = pbr._resolvers[id(house)]
    try:
        _run_polls(h, 31, 0.0, objs)
        full = T.build_payload(h)
        assert set(full["health"]["phones"]["ways"]) == {"iphone", "android", "apple_watch", "ipad"}
        events = sorted(T.EVENTS)[:40]
        for e in events:
            T.bump(h, e)
        h.data[DOMAIN][DATA_SETTINGS].data["lights_showcase_presets"] = []      # nothing else that goes first
        p0 = T.build_payload(h)
        p0["health"].pop("quiet_errors", None)
        cap = len(json.dumps(p0)) - 120                                       # a little too full
        old = T._MAX_BYTES
        T._MAX_BYTES = cap
        try:
            p = T.build_payload(h)
        finally:
            T._MAX_BYTES = old
        phones, usage = p["health"]["phones"], p["usage"]
        assert len(json.dumps(p)) <= cap
        assert all(e in usage for e in events) and "usage_dropped" not in p["health"], "no usage counter went"
        assert phones["more"] >= 1 and "iphone" in phones["ways"], "phone rows went first, the iPhones kept"
        assert set(phones["ways"]) < {"iphone", "android", "apple_watch", "ipad"}
    finally:
        pbr._resolvers.pop(id(h), None)


def test_padspan_s_tracker_unique_id_is_the_entity_s_own():
    from custom_components.padspan_ha.device_tracker import PadSpanDeviceTracker, tracker_unique_id
    for key in ("ble:5A:11:22:33:44:55", "irk:" + _IRK_A, "ibeacon:x:1:2", "entity:sensor.a b/c"):
        assert tracker_unique_id(key) == PadSpanDeviceTracker.unique_id.fget(SimpleNamespace(_uid_key=key))
