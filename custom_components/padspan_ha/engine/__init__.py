# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The PadSpan engine: the computing and the data, in a process of its own.

This folder is the package `padspan_engine`. It imports no `homeassistant`
module. The bridge in custom_components/padspan_ha starts it through
run_padspan_engine.py and talks to it in frames over pipes
(CONVERSION_PLAN.md, sections 4 to 7).
"""
