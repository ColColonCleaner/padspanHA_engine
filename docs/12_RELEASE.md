# 12. The release

This document says how PadSpan HA reaches a home, what a release holds, and what is not proven yet. [7. The upgrade](./07_UPGRADE.md) says how a home moves from the pre-engine version to this one.

## 12.1 What an install copies

An install copies `custom_components/padspan_ha/` and nothing else. No install runs a build and none compiles. The only package with compiled code is numpy, which the pre-engine version needs too.

| Way | For |
|---|---|
| The Marketplace of Home Assistant | From Home Assistant 2026.11. The setup opens without a restart |
| HACS | Before 2026.11. The first install needs a full restart |
| By hand | Each version. Home Assistant does not offer a newer version for such an install |

The archive of a release has no extra top-level folder. Its `manifest.json` must be at `custom_components/padspan_ha/manifest.json`. A check opens the archive and confirms that path.

### 12.1.1 The versions that work

- **Home Assistant 2024.8 and later.** So the code runs on Python 3.12 to 3.14. Before the code uses a feature of a newer Home Assistant, it checks whether that feature exists.
- **Each install type.** Home Assistant OS and Container have the requirements in one place. An install with no virtual environment has them in the user's folder, which [3.1.1 The start](./03_ENGINE.md#3.1.1%20The%20start) covers.

## 12.2 A release

1. The checks of [11.2 The kinds](./11_TESTS.md#11.2%20The%20kinds) pass on this commit.
2. The generated files and the built client match their sources.
3. The version is in one place, and each part reads it from there: the manifest, the engine, the client.
4. A note says what changed for a person, and what a person must do.

A beta goes only to a person who asked for one. A person asks for a beta with a switch entity. That entity is disabled by default, in HACS and in the Marketplace. So the text for testers tells them to enable the entity before they switch it on.

A tool generates the lists in the user manual from the code, such as the entities, the events, the actions and the configuration keys with their defaults. A list that a person maintains by hand contradicts the code after a few releases.

### 12.2.1 A default that changes

A new default reaches a home only when nobody chose a value. The engine writes a row of `configuration_general` only when somebody sets a value, and never for a default. So the engine can tell a chosen value from a default. A change to a default therefore needs no upgrade step and no mark that such a step ran.

## 12.3 A fresh install

The engine creates an empty database. The screen shows the sample house until the first scanner is heard. `Enhanced security` is on.

## 12.4 What is not proven

The design depends on each of these claims, and nobody has confirmed them on a real install yet.

| The claim | What proves it |
|---|---|
| The callback for one address carries each repeat report of a passive scanner | A home with a Shelly on Home Assistant 2026.10 or later. If it is false, the read of each list stays |
| The engine starts, stops and dies with its parent on each install type | A run on each type |
| Home Assistant calls the hook before a backup on 2024.8 and later, for each way to start a backup | A backup on the oldest and the newest version |
| A copy with the checkpoints off is whole, as in the test of [8.3.1 The hook](./08_BACKUP_AND_RECOVERY.md#8.3.1%20The%20hook), on the disk of a small machine too | The same test on an SD card |
| `send_message` of Home Assistant takes bytes on 2024.8 | A workflow test there |
| A custom element with Svelte 5 works as a panel in the Companion app and in a kiosk browser | A manual check on each one |
| The writes of the engine are small enough for an SD card | A day on such a machine, with the bytes counted |
| The database keeps its speed with 30 days of history from a real home | A copy of a real home |

## 12.5 Risks

| Risk | What limits it |
|---|---|
| The rebuild is large | The order by layers in [CONVERSION_PLAN.md](../CONVERSION_PLAN.md), with a gate after each phase. Progress counts finished features, and never lines |
| The parts come together late | One contract with generated types on both sides, and a phase of its own that ends only when the parts work together |
| A feature of the pre-engine version gets lost | The list of the functions, which was checked against the pre-engine version. A function leaves it only by a decision that the plan records with its reason |
| A child process is unusual in an integration | Home Assistant's own integration for go2rtc does it too. The process tests kill it in each state |
| The accuracy is lower than in the pre-engine version | The comparison of [11.4.3 The comparison with the pre-engine version](./11_TESTS.md#11.4.3%20The%20comparison%20with%20the%20pre-engine%20version), before anybody installs it |
| A home loses data during the upgrade | One transaction, store files that stay, and the backup |
| The schema is wrong for a real home | A run of the upgrade on a private copy, before the first release |
