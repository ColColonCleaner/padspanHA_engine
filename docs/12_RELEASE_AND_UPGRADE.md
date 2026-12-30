# 12. Release and upgrade

This document says how PadSpan HA reaches a home, how a home of the application before moves to it, and how a person goes back.

## 12.1 What an install copies

An install copies `custom_components/padspan_ha/` and nothing else. No install runs a build and none compiles. The only package with compiled code is numpy, which the application before needed too.

| Way | For |
|---|---|
| The Marketplace of Home Assistant | From Home Assistant 2026.11. The setup opens with no restart |
| HACS | Before 2026.11. The first install needs a full restart |
| By hand | Each version. It gets no offer of an update |

The archive of a release has no folder of its own inside. Its `manifest.json` must lie at `custom_components/padspan_ha/manifest.json`. A check opens the archive and looks.

### 12.1.1 The versions that work

- **Home Assistant 2024.8 and later.** So the code runs on Python 3.12 to 3.14, and a feature of a newer Home Assistant has a test for its absence.
- **Each install type.** Home Assistant OS and Container have the requirements in one place. An install with no virtual environment has them in the user's folder, which [3.1.1 The start](./03_ENGINE.md#3.1.1%20The%20start) covers.

## 12.2 A release

1. The checks of [11.2 The kinds](./11_TESTS.md#11.2%20The%20kinds) pass on this commit.
2. The generated files and the built client equal their sources.
3. The version is in one place, and each part reads it from there: the manifest, the engine, the client.
4. A note says what changed for a person, and what a person must do.

A beta goes only to a person who asked for one.

### 12.2.1 A default that changes

A new default reaches a home only where nobody chose a value. The engine writes a row of `setting` only when somebody sets it, and never for a default, so the engine sees the difference. A change of a default needs no mark of a migration then.

## 12.3 The upgrade from the application before

### 12.3.1 What a person does

They make a backup of Home Assistant, update as always, and restart Home Assistant.

### 12.3.2 What happens

1. The engine finds no database and finds the old files.
2. It copies them, and imports them in one transaction ([7. The import from the application before](./07_LEGACY_IMPORT.md)).
3. The bridge gives each entity its new unique id. The entity ids, their history and the automations stay.
4. The screen shows one time what the import left out or changed.

### 12.3.3 What stays the same

- each entity id, and each event and action with its fields
- each address of a screen that a bookmark or a wall screen holds
- the choices that a browser holds
- the name of each command that acts, where the thing that it acts on has the same word

### 12.3.4 What changes

- A room, a floor and a device have an `id`, so a command names them by it and not by a name.
- The solver runs each second. A home whose stored interval is the old default of 5s gets the new one at the import, because the old file cannot say whether somebody chose it. Each other value stays.
- Live data comes by a stream. The commands that a screen repeated before are gone.

## 12.4 The way back

A person restores the backup of Home Assistant from before the update. That brings the old code, the old files and the registry of the entities back together.

The old files also stay on the disk. But the old code with the new registry finds its entities under unknown unique ids, and makes new ones beside them. So a copy of the old code alone is not the way back.

## 12.5 A fresh install

The engine makes an empty database. The screen shows the sample house until the first receiver is heard. `Enhanced security` is on.

## 12.6 What is not proven

Each line is a claim that the design rests on and that nobody saw on a real install yet.

| The claim | What proves it |
|---|---|
| The callback for one address carries each repeat reading of a passive receiver | A home with a Shelly on Home Assistant 2026.10 or later. If it is false, the read of each list stays |
| The engine starts, stops and dies with its parent on each install type | A run on each type |
| Home Assistant calls the hook before a backup on 2024.8 and later, for each way to start a backup | A backup on the oldest and the newest version |
| A copy with the checkpoints off is whole, as in the test of [8.3.1 The hook](./08_BACKUP_AND_RECOVERY.md#8.3.1%20The%20hook), on the disk of a small machine too | The same test on an SD card |
| `send_message` of Home Assistant takes bytes on 2024.8 | A workflow test there |
| A custom element with Svelte 5 works as a panel in the Companion app and in a kiosk browser | A look on each one |
| The writes of the engine are small enough for an SD card | A day on such a machine, with the bytes counted |
| The database keeps its speed with 30 days of history of a real home | A copy of a real home |

## 12.7 Risks

| Risk | What bounds it |
|---|---|
| The rebuild is large | The order by layers in [CONVERSION_PLAN.md](../CONVERSION_PLAN.md), with a gate after each phase. Progress counts finished features, and never lines |
| The parts meet late | One contract with generated types on both sides, and a phase of its own that ends only when the parts work together |
| A feature of the old application gets lost | The list of the features. A feature leaves it only by the owner's decision |
| A child process is unusual in an integration | Home Assistant's own integration for go2rtc does it too. The process tests kill it in each state |
| The accuracy is worse than before | The comparison of [11.4.3 The comparison with the application before](./11_TESTS.md#11.4.3%20The%20comparison%20with%20the%20application%20before), before anybody installs it |
| A home loses data at the upgrade | The import in one transaction, old files that stay, and the backup |
| The schema is wrong for a real home | A run of the import on a private copy, before the first release |
