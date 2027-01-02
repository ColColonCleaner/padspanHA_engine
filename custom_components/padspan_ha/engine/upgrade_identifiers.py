# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the devices' identifiers, the guesses and the filter rules are upgraded (docs/07_UPGRADE.md, 7.6).

An address of a device needs a proof, and each other address that the home heard is a row with no device. The pre-engine
version guessed the next address of a tag or a phone in two stores. Such a guess stays one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .upgrade_device_keys import DeviceKey, identity_of, parse, resolving_key, shown
from .upgrade_readers import as_dict, as_list, as_number, as_word, dict_of, seconds_ms
from .upgrade_run import Run

if TYPE_CHECKING:
    from .upgrade_devices import DeviceBook, OldDevice

SETTINGS = "padspan_ha.settings"
# The old store of public addresses counts only when its file has this rule.
PUBLIC_RULE = 2
QUESTION_REASONS = {"gap": "long_gap", "place": "place_not_proven", "weak": "weak_match"}
MOST_REFUSALS = 64


@dataclass(slots=True)
class OldAddress:
    """One address before it has a row."""

    device: OldDevice | None = None
    proof: str | None = None
    first_ms: int | None = None
    last_ms: int | None = None
    name: str | None = None
    espresense_id: str | None = None
    power_dbm: int | None = None
    # What it sent last. The key is the type with the company's number or the UUID.
    payload: dict[tuple[str, str], bytes | None] | None = None
    id: int = 0


def create(run: Run, book: DeviceBook) -> None:
    """Creates the identifiers of all devices, and the addresses with no device."""
    addresses: dict[DeviceKey, OldAddress] = {}
    for device in book.devices:
        own = [key for key in device.keys if key.kind in ("address", "espresense")]
        for key in own:
            addresses[key] = OldAddress(device, "first_address" if key is own[0] else "user")
    _add_heard(run, book, addresses)
    public = dict_of(run.stores.data("public_addresses"))
    proven = as_dict(public, "addresses") if public.get("rule") == PUBLIC_RULE else {}
    _add_guessed(run, addresses)
    for key, address in addresses.items():
        _add_address(run, key, address, seconds_ms(proven.get(key.value)))
    _add_phone_keys(run, book)
    _add_identities(run, book)
    for device in book.devices:
        for key in device.keys:
            if key.kind == "entity":
                run.add("identifier_entity", entity_id=run.entity(key.value), device_id=device.id)
    _add_guesses(run, book, addresses)


# -- the addresses ---------------------------------------------------------------------------------------------------------


def _add_heard(run: Run, book: DeviceBook, addresses: dict[DeviceKey, OldAddress]) -> None:
    """Adds what the old history says about each heard object: the times, the last content, and each address of a phone."""
    for text, row in run.stores.data("object_history").items():
        key = parse(text)
        if key is None:
            run.notes.add("padspan_ha.object_history", "object", "device_key_not_readable", shown(text))
        if key is None or not isinstance(row, dict):
            continue
        device = book.by_key.get(key)
        own = [key] if key.kind in ("address", "espresense") else []
        if not own:
            texts = [row.get("address"), *as_list(row, "all_addresses")]
            own = [found for found in dict.fromkeys(map(parse, texts)) if found is not None and found.kind == "address"]
        proof = {"irk": "identity_resolving_key", "ibeacon": "ibeacon", "changing": "ibeacon"}.get(key.kind)
        for found in own:
            address = addresses.setdefault(found, OldAddress())
            if proof and address.device in (None, device):
                address.device, address.proof = device, proof
            _add_content(address, row, has_one_address=len(own) == 1)


def _add_content(address: OldAddress, row: Mapping[str, Any], *, has_one_address: bool) -> None:
    first, last = seconds_ms(row.get("_first_seen")), seconds_ms(row.get("_last_seen_ts"))
    address.first_ms = min((time for time in (address.first_ms, first, last) if time), default=None)
    address.last_ms = max((time for time in (address.last_ms, last) if time), default=None)
    # The row of a phone with several addresses does not say which one sent the content.
    if not has_one_address:
        return
    address.name = str(row.get("broadcast_name") or "").strip()[:248] or address.name
    address.espresense_id = str(row.get("espresense_id") or "").strip() or address.espresense_id
    power = as_number(row.get("tx_power"))
    address.power_dbm = int(power) if power is not None else address.power_dbm
    payload: dict[tuple[str, str], bytes | None] = {}
    for payload_type, part in (("manufacturer", "manufacturer_data"), ("service_data", "service_data")):
        for number, text in as_dict(row, part).items():
            content = _bytes(text)
            if content is not None and number:
                payload[payload_type, str(number).lower()] = content
    for uuid in as_list(row, "service_uuids"):
        if as_word(uuid):
            payload["service_uuid", uuid.lower()] = None
    address.payload = payload or address.payload


def _bytes(text: Any) -> bytes | None:
    """The bytes of a text such as `0x4C 0x00`."""
    parts = str(text).split()
    if not all(re.fullmatch(r"0x[0-9A-Fa-f]{2}", part) for part in parts):
        return None
    return bytes(int(part, 16) for part in parts)


def _add_address(run: Run, key: DeviceKey, address: OldAddress, public_ms: int | None) -> None:
    device = address.device
    heard = address.first_ms or (device.created_ms if device else None) or run.now_ms
    if public_ms is not None:
        address.proof = "public"
    address.id = run.add(
        "identifier_address",
        address=key.value if key.kind == "address" else None,
        espresense_id=key.value if key.kind == "espresense" else address.espresense_id,
        device_id=device.id if device else None,
        device_proof=address.proof if device else None,
        # The old stores have no time for a proof, so it is the time at which the home first heard the address.
        device_proven_ms=heard if device else None,
        public_address_proven_ms=public_ms,
        advertised_name=address.name,
        transmit_power_dbm=address.power_dbm,
        first_heard_ms=heard,
        last_heard_ms=address.last_ms or heard,
    )
    for (payload_type, number), content in (address.payload or {}).items():
        run.add(
            "identifier_address_payload",
            identifier_address_id=address.id,
            payload_type=payload_type,
            company_number_or_uuid=number,
            payload_data=content,
        )


# -- the guesses -----------------------------------------------------------------------------------------------------------


def _paths(run: Run) -> Iterable[tuple[str, str, list[dict[str, Any]]]]:
    """Each chain of guesses: the rule, the device's key, and the addresses after the first one. The old store has no time
    for a tag's earlier addresses, so each one is a millisecond older than the next."""
    for key, tag in as_dict(run.stores.data("findmy_bridge"), "tags").items():
        if isinstance(tag, dict):
            near = [str(address).upper() for address in as_list(tag, "near_owner")]
            path = [str(address).upper() for address in (*as_list(tag, "past"), tag.get("addr"))]
            last = as_number(tag.get("last_ts")) or run.now_ms / 1000
            yield "findmy", key, [
                {"a": address, "near": address in near, "ts": last - (len(path) - 1 - position) / 1000}
                for position, address in enumerate(path)
            ]
    for key, link in as_dict(run.stores.data("label_links"), "links").items():
        yield "address_rotation", key, [step for step in as_list(dict_of(link), "path") if isinstance(step, dict)]


def _add_guessed(run: Run, addresses: dict[DeviceKey, OldAddress]) -> None:
    """Adds each address that only a guess or a question names."""
    steps = [step for _, _, path in _paths(run) for step in path]
    steps += [ask for ask in as_dict(run.stores.data("label_links"), "asks").values() if isinstance(ask, dict)]
    for step in steps:
        key = parse(step.get("a"))
        if key is not None and key.kind == "address" and key not in addresses:
            addresses[key] = OldAddress(first_ms=seconds_ms(step.get("ts")))


def _add_guesses(run: Run, book: DeviceBook, addresses: dict[DeviceKey, OldAddress]) -> None:
    guessed: dict[int, int] = {}
    for rule, text, path in _paths(run):
        device = book.find(text)
        for step in path:
            key = parse(step.get("a"))
            address = addresses.get(key) if key is not None else None
            if device is None or address is None:
                continue
            owner_id = address.device.id if address.device is not None else guessed.get(address.id)
            if owner_id is not None:
                if owner_id != device.id:
                    store = "padspan_ha.findmy_bridge" if rule == "findmy" else "padspan_ha.label_links"
                    note = (store, "address", "guessed_address_of_another_device", str(step.get("a")))
                    run.notes.add(*note, name=device.name, new_value=run.name_of(owner_id))
                continue
            guessed[address.id] = device.id
            run.add(
                "identifier_address_guess",
                at_ms=seconds_ms(step.get("ts")),
                identifier_address_id=address.id,
                device_id=device.id,
                guess_rule=rule,
                confirmed_by_user=int(step.get("by") == "you"),
                tag_near_owner=1 if step.get("near") else None,
            )
    _add_answers(run, book, addresses)


def _add_answers(run: Run, book: DeviceBook, addresses: dict[DeviceKey, OldAddress]) -> None:
    """The open questions, the refused addresses, and until when the rule asks nothing."""
    links, tags = run.stores.data("label_links"), as_dict(run.stores.data("findmy_bridge"), "tags")
    for text, ask in as_dict(links, "asks").items():
        device, key = book.find(text), parse(dict_of(ask).get("a"))
        address, reason = addresses.get(key) if key else None, QUESTION_REASONS.get(str(dict_of(ask).get("why")))
        if device is not None and address is not None and reason is not None:
            run.add(
                "identifier_address_question",
                at_ms=seconds_ms(ask.get("ts")),
                device_id=device.id,
                identifier_address_id=address.id,
                question_reason=reason,
            )
    refused = [
        *((key, as_list(as_dict(links, "refused"), key)) for key in as_dict(links, "refused")),
        *((key, as_list(dict_of(tag), "refused")) for key, tag in tags.items()),
    ]
    for text, found in refused:
        device = book.find(text)
        keys = [key for key in map(parse, found) if key is not None and key.kind == "address"]
        for key in list(dict.fromkeys(keys))[-MOST_REFUSALS:] if device is not None else []:
            run.db.execute(
                "INSERT INTO identifier_address_refusal VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                (device.id if device else 0, key.value, run.now_ms, run.author_id, run.now_ms, run.author_id),
            )
    for text, until in as_dict(links, "quiet").items():
        device = book.find(text)
        if device is not None and (seconds_ms(until) or 0) > run.now_ms:
            run.db.execute(
                "UPDATE device SET address_rotation_questions_paused_until_ms = ? WHERE id = ?",
                (seconds_ms(until), device.id),
            )
    for text in as_list(links, "hint_off"):
        device = book.find(text)
        if device is not None:
            run.db.execute("UPDATE device SET identity_resolving_key_notice_dismissed = 1 WHERE id = ?", (device.id,))


# -- the identities that a device keeps ------------------------------------------------------------------------------------


def _add_phone_keys(run: Run, book: DeviceBook) -> None:
    """The Identity Resolving Keys. A key that a store names and that no list has comes from Home Assistant."""
    records: dict[str, dict[str, Any]] = {}
    for phone in as_list(run.stores.data("settings"), "irk_devices"):
        digits = re.sub(r"[^0-9A-Fa-f]", "", str(phone.get("irk_hex"))) if isinstance(phone, dict) else ""
        if len(digits) == 32:
            records.setdefault(resolving_key(digits), phone)
        else:
            name = phone.get("name") if isinstance(phone, dict) else None
            run.notes.add(SETTINGS, "irk_devices", "phone_key_not_readable", name=str(name or "") or None)
    for device in book.devices:
        for key in device.keys:
            if key.kind != "irk":
                continue
            phone = records.get(key.value, {})
            run.add(
                "identifier_identity_resolving_key",
                device_id=device.id,
                identity_resolving_key=key.value,
                phone_name=str(phone.get("name") or "").strip() or device.name or "Phone",
                creation_method="esp32" if phone.get("via") == "irk_capture" else "typed",
                home_assistant_device_id=str(phone.get("device_id") or "") or None,
            )


def _add_identities(run: Run, book: DeviceBook) -> None:
    """The iBeacon identities with the devices that send them. One with several senders is shared for good."""
    proofs = {
        identity_of(key) or "": record for key, record in as_dict(run.stores.data("shared_beacons"), "ids").items()
    }
    senders: dict[str, list[tuple[OldDevice, bool]]] = {identity: [] for identity in proofs if identity}
    for device in book.devices:
        whole = [key.value for key in device.keys if key.kind in ("ibeacon", "changing")]
        for identity in dict.fromkeys([*whole, *device.identities]):
            senders.setdefault(identity, []).append((device, identity in whole))
    for identity, found in senders.items():
        uuid, major, minor = identity.split(":")
        shared = identity in proofs or len(found) > 1
        identity_id = run.add(
            "identifier_advertised_identity",
            at_ms=seconds_ms(as_dict(proofs, identity).get("since")),
            identity_type="ibeacon",
            uuid=uuid,
            major=int(major),
            minor=int(minor),
            shared=int(shared),
        )
        takes_changing = False
        for device, is_whole in found:
            run.add(
                "identifier_advertised_identity_device",
                identifier_advertised_identity_id=identity_id,
                device_id=device.id,
                takes_changing_addresses=int(shared and is_whole and not takes_changing),
            )
            takes_changing = takes_changing or is_whole


# -- the filter rules ------------------------------------------------------------------------------------------------------


def add_filter_rules(run: Run, book: DeviceBook) -> None:
    """The rules that discard or accept advertisements. An ignored device that a person knows gets a mark and no rule."""
    settings = run.stores.data("settings")
    rules = [("keys", "discard", key) for key in as_list(settings, "excluded_objects")]
    for rule in as_list(settings, "ingest_rules"):
        match = as_dict(dict_of(rule), "match")
        action = "discard" if str(dict_of(rule).get("action") or "mask") == "mask" else "accept"
        rules += [
            (part, action, value)
            for part in ("keys", "uuids", "ouis", "addrs", "names")
            for value in as_list(match, part)
        ]
    taken: set[tuple[str, str]] = set()
    for part, action, value in rules:
        text = str(value).strip()
        key = parse(text) if part in ("keys", "addrs") else None
        device = book.by_key.get(key) if key is not None else None
        # Only an address and an identity can be the value of a rule. Another key names one device, and its mark says it.
        if key is not None and key.kind not in ("address", "ibeacon", "registry"):
            device = book.get(text)
            if device is not None and action == "discard":
                device.tracking_choice = "ignored"
        elif device is not None and device.is_known:
            # The engine accepts each known device, so a rule that accepts one says nothing more.
            if action == "discard":
                device.tracking_choice = "ignored"
        else:
            _add_filter_rule(run, _property(part, text), text, action, taken)


def _add_filter_rule(
    run: Run, found: tuple[str, str] | None, text: str, action: str, taken: set[tuple[str, str]]
) -> None:
    """Creates one rule. Where two rules have one value, the first one decided in the old version too."""
    if found is None:
        run.notes.add(SETTINGS, "filter_rule", "filter_rule_not_readable", shown(text))
    elif (found[0], found[1].lower()) not in taken:
        taken.add((found[0], found[1].lower()))
        run.add(
            "identifier_filter_rule",
            list_position=len(taken) - 1,
            matched_property=found[0],
            matched_value=found[1],
            rule_action=action,
        )


def _property(part: str, text: str) -> tuple[str, str] | None:
    """What a rule compares, and its value in the form of that property."""
    key = parse(text)
    if part == "names":
        return ("name", text) if text else None
    if part == "uuids":
        is_uuid = re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", text.lower())
        return ("uuid", text.lower()) if is_uuid else None
    if part == "ouis":
        return ("oui", text.upper()) if re.fullmatch(r"([0-9A-F]{2}:){2}[0-9A-F]{2}", text.upper()) else None
    if key is not None and key.kind == "ibeacon":
        return "advertised_identity", key.value.replace(":", "_")
    return ("address", key.value) if key is not None and key.kind == "address" else None
