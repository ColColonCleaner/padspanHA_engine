# 1. The architecture

This document says what the rebuilt PadSpan HA is made of, which part owns what, and which rules hold in each part. The other documents describe one part each. They describe the target, and not what is built today. [CONVERSION_PLAN.md](../CONVERSION_PLAN.md) says in what order the parts are built.

A heading number such as 1.3.2 is unique in the whole set, because its first part is the number of its document. The label of each link shows that number.

| Document | What it describes |
|---|---|
| `01_ARCHITECTURE.md` | The parts, their owners, the words and the ground rules |
| `02_CONTRACT.md` | The frames, the messages, the streams and the commands between the parts |
| `03_ENGINE.md` | The process that computes and keeps the data |
| `04_DATABASE.md` | The one SQLite database |
| `05_SQLITE_RULES.md` | The rules for the schema and for the code that uses SQLite |
| `06_LIVE_STATE.md` | What the engine holds in memory, and what changes it |
| `07_UPGRADE.md` | How a home and its data move to a newer version, and the way back |
| `08_BACKUP_AND_RECOVERY.md` | Snapshots, backups, a restore and a reset |
| `09_BRIDGE.md` | The integration in Home Assistant |
| `10_CLIENT.md` | The screens |
| `11_TESTS.md` | What a test proves, and each kind of test |
| `12_RELEASE.md` | The install, a release, and what is not proven yet |

## 1.1 What PadSpan HA does

PadSpan HA is a custom integration for Home Assistant. It shows a home on its floorplans and in 3D, with each light, lock and sensor in its room. It also says in which room each Bluetooth device is, from what the home's Bluetooth scanners hear.

### 1.1.1 The goals of the rebuild

1. **The same product with a better structure.** Each feature that works in the pre-engine version works here, and the screens have the same appearance.
2. **Home Assistant stays responsive.** The heavy work runs in a process of its own, and not on the event loop of Home Assistant.
3. **A screen updates in place.** The engine sends a message when a value changes, and the screen redraws only the element that shows this value. No screen asks for data on a timer, and no screen is built again from nothing.
4. **The data is safe.** The engine's data is in one SQLite database with automatic snapshots, and it is part of each Home Assistant backup.
5. **Each install type stays supported:** Home Assistant OS, Container, Supervised and Core. Home Assistant 2024.8 is the oldest supported release.

### 1.1.2 What the rebuild does not promise

The rebuild leaves out a feature that the pre-engine version claims but that does not work. The owner of this repository can decide to build such a feature. The commands between the screens and the integration are internal. They change with the product, and no automation should call them. The entities, the events and the actions are the stable surface ([9.3 What Home Assistant sees](./09_BRIDGE.md#9.3%20What%20Home%20Assistant%20sees)).

## 1.2 The three parts

```text
Bluetooth proxies and adapters
        |
Home Assistant (its Bluetooth integration)
        |  one callback for each advertisement
   the BRIDGE: custom_components/padspan_ha (thin, bound to Home Assistant)
        |  pipes: frames with a length, batches in, changes out
   the ENGINE: a Python process of its own (numpy, SQLite, no Home Assistant import)
        |
   the BRIDGE passes the engine's bytes on over Home Assistant's websocket
        |
   the CLIENT: Svelte 5 and TypeScript, one custom element, updates in place
```

### 1.2.1 The engine

The engine computes, and it owns the data. It holds the live state in memory, runs the solver, calibrates, and writes the database. It imports no `homeassistant` module and opens no network connection. Home Assistant communicates with it only through messages.

### 1.2.2 The bridge

The bridge touches Home Assistant. It starts and watches the engine, feeds it the advertisements, serves the entities and the actions, checks who may do what, and passes the streams on. A feature that switches a light, sends a message or calls a server is a feature of the bridge.

### 1.2.3 The client

The client owns the screens. Its logic is in plain TypeScript modules, and Svelte components bind that logic to the page. The client never computes the place of a device. The engine computes each place, and the client draws it.

## 1.3 Which part owns a feature

These rules decide, in this order:

1. A feature that computes a place, a room, a model or a statistic from reports belongs to the engine, with its data.
2. A feature that acts on an object of Home Assistant or calls the network belongs to the bridge.
3. A feature that does both is divided. The engine holds the part that decides, and the bridge holds the part that acts.

The lights that follow a person show the third case. The engine reports who is in which room, and the bridge switches the light.

### 1.3.1 Data has one owner

The part that stores a fact owns it, and every other part asks the owner. When a bridge feature produces data that the engine owns, the bridge sends that data to the engine with a command. No fact is stored twice.

Two copies of the same fact become different over time, and nothing reports it, because each copy looks correct by itself. So a fact is stored in one form, and a function derives every other form from it.

### 1.3.2 What stays with the bridge

These data never reach the engine:

- the license key and its state
- the user and the password of a vacuum
- the access keys of a cloud service
- the data of a config entry of another integration, apart from the few facts that the contract names

The engine gets the answer that it needs, such as the list of features that the license unlocks. It never gets the secret behind that answer.

## 1.4 The words

Each thing has one name. The screens, the log lines, the commands, the database and the code all use that name.

| Word | What it names |
|---|---|
| **scanner** | A thing that hears Bluetooth for the home: a proxy, an adapter, or a node that reports over MQTT |
| **device** | One physical thing that sends Bluetooth, or that Home Assistant tracks |
| **identifier** | What a device sends that names it: an address, an iBeacon identity, an Eddystone id, an Identity Resolving Key, or an entity of Home Assistant |
| **report** | One item of a feed: what one scanner heard of one address at one time |
| **solve** | One run of the solver. It gives each device its room and its place |
| **solve interval** | The time from the start of one solve to the start of the next one |
| **live state** | What the engine knows now and holds in memory |
| **floorplan** | An image of one floor |
| **vacuum** | A robot vacuum cleaner, of any manufacturer |
| **map** | A vacuum's own map, and nothing else |
| **segment** | An area of a vacuum's map that the vacuum cleans as one. It can cover part of a room, or more than one room |
| **outing** | One trip of a vacuum from its start to its end: a clean, a mapping pass, or a room location run |
| **building element** | A built wall, a door, a window, a doorway or an open edge. The term comes from the built element in [IFC](https://standards.buildingsmart.org/IFC/DEV/IFC4_3/HTML/lexical/IfcBuiltElement.html), the standard of the building industry |
| **subzone** | An area inside a room, or on a floor with no room |
| **standstill** | A period in which a vacuum did not move |
| **snapshot** | A copy of the database. The first event of a stream is also called a snapshot. These documents then say `the snapshot of a stream` |
| **pre-engine version** | Any version of PadSpan HA that has no engine process and no database |
| **upgrade** | The move of a home and its data from one version to a newer one |
| **import** | Data from a file of another program or another product, such as a room scan |
| **topic** | One kind of live data that a screen can subscribe to |
| **stream** | One topic for one class of clients and one role |

The comment at the top of the database script lists the words that the schema uses ([4.2 The words of the schema](./04_DATABASE.md#4.2%20The%20words%20of%20the%20schema)).

## 1.5 The layout of the repository

An install copies `custom_components/padspan_ha/` and nothing else. So everything that runs in a home is below that folder.

| Path | Content |
|---|---|
| `custom_components/padspan_ha/` | The bridge |
| `custom_components/padspan_ha/engine/` | The engine. The folder is the package `padspan_engine` |
| `custom_components/padspan_ha/engine/contract/` | The messages between the parts |
| `custom_components/padspan_ha/engine/storage/` | The script of the database and the code that uses it |
| `custom_components/padspan_ha/www/app/` | The built client. It is committed to git, because an install does not run a build |
| `client/` | The source of the client |
| `tests/engine/`, `tests/bridge/`, `client/tests/` | The unit tests of each part |
| `tests_ha/` | The tests on a real Home Assistant |
| `e2e/` | The tests on a real screen |
| `tools/` | The programs for the development machine |
| `docs/` | These documents |

### 1.5.1 The engine's package has a name of its own

The bridge imports the contract as `custom_components.padspan_ha.engine.contract`, and the engine imports it as `padspan_engine.contract`. The same class then has a different module name in each process. A Python pickle stores the module name, so the other process could not load it. For that reason, each message crosses between the processes as encoded bytes, and never as a pickle.

The launcher `run_padspan_engine.py` loads the folder under the name `padspan_engine`. It takes the folder off Python's search path first. So an engine module cannot hide a standard library module that has the same name.

### 1.5.2 A name that is visible outside contains `padspan`

A person or another program sees some engine names without any context: the name of the process, a thread, a log line, a lock file or a command. Each such name contains `padspan`, such as `padspan_engine.lock`, `padspan-engine-stdin` and `padspan_engine/info`. A name inside the package needs no prefix, because the package name already identifies it.

## 1.6 The ground rules

### 1.6.1 One place for each fact

- Each place in the house is stored once, in meters. The place on an image is computed from it ([4.3 Places](./04_DATABASE.md#4.3%20Places)).
- Code that stores data never reads a value that exists only for drawing. So an error in a drawing never becomes a stored fact.
- Each write goes through the owner of the data. Other code that writes directly does not know what else must change. For example, a deleted room would then still appear on a screen and in a count.

### 1.6.2 A missing report is not a weak report

A decision never changes because a report is absent. `Nobody heard the device` and `one scanner heard it weakly` are two different facts, and each rule handles them separately ([3.4.4 Missing evidence](./03_ENGINE.md#3.4.4%20Missing%20evidence)).

### 1.6.3 A value on a screen proves nothing about the solve

The screen and the solver read each fact from the same source. If they read it from two sources, the screen can look right while the solver uses a default value. So a test checks the value that the solver used, and not the value that a screen showed.

### 1.6.4 A person's things are safe

- Some lists have a limit on the number of devices. Such a limit never removes a device that a person named, followed or placed.
- When a person set the identity or the place of a thing, PadSpan HA changes it only after a person agrees.
- When an action can lose data, a person can undo it, or PadSpan HA makes a backup first.

### 1.6.5 Another integration's things are not ours

PadSpan HA never changes a device or an entity of another integration by itself. It changes one only when a person presses a control that names this change.

### 1.6.6 A failure is shown where a person looks

A part that fails shows its failure on the screen, in a Home Assistant repair issue, or in the reply to a command. An empty page with no message is the most difficult failure to find. Each handled error is counted, and the diagnostics show the counts.

### 1.6.7 The parts can have different versions

A manual install can replace only some files, and a browser can hold an old client. So the contract has a version, and the engine, the bridge and the client each state the version that they use. When the versions differ, the screen asks the person to restart Home Assistant or to reload the page.

## 1.7 Privacy

- Each report, place and name stays in the home. The engine makes no network call.
- A capture and a diagnostics file can hold addresses, names and rooms. Each capture is a file of its own. It is not in PadSpan's own backups, and a factory reset deletes it.
- A report on the use of the product is sent only after an administrator turned it on. It holds counts, and it holds no address, no name and no key.
- A log line holds no key and no token.
