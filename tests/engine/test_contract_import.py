# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The bridge imports the contract as a subpackage of the integration, with no engine and no package beside it."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# What the bridge does with the contract: it writes a frame with a message, and it reads one.
_AS_THE_BRIDGE = """
import json, sys
from custom_components.padspan_ha.engine.contract import CONTRACT_VERSION, frames, messages
sent = messages.Command(type="padspan_ha/example", data={"a": 1})
data = frames.encode(frames.Frame(frames.Kind.COMMAND, 7, 0, json.dumps(messages.to_dict(sent)).encode()))
(frame,) = frames.Decoder().feed(data)
same = messages.from_dict(messages.Command, json.loads(frame.payload)) == sent
outside = sorted({name.split(".")[0] for name in sys.modules} - set(sys.stdlib_module_names) - {"__main__", "custom_components"})
engine = [name for name in sys.modules if name.startswith("custom_components.padspan_ha.engine.") and ".contract" not in name]
print(json.dumps([CONTRACT_VERSION, frame.stream, same, outside, engine]))
"""


def test_the_bridge_uses_the_contract_with_the_standard_library_alone() -> None:
    # `-S` leaves out the site packages, so an import of a third-party package in the contract fails here.
    run = subprocess.run(
        [sys.executable, "-S", "-c", _AS_THE_BRIDGE], capture_output=True, text=True, cwd=ROOT, timeout=60, check=False
    )
    assert run.returncode == 0, run.stderr
    version, stream, same, outside, engine = json.loads(run.stdout)
    assert version >= 1 and stream == 7 and same is True
    assert outside == [], "the contract loaded a package that is not in the standard library"
    assert engine == [], "the contract loaded a module of the engine"
