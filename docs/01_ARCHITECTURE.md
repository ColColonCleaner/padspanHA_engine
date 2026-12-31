# 1. The architecture

This document says what the rebuilt PadSpan HA is made of, which part owns what, and which rules hold in each part. The other documents describe one part each. They describe the target, and not what is built today. [CONVERSION_PLAN.md](../CONVERSION_PLAN.md) says in what order the parts are built.

A number such as 1.3.2 names one header in the whole set, because its first figure is the number of its document. A link's label gives that number.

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

PadSpan HA is a custom integration for Home Assistant. It shows a home on its floorplans and in 3D, with each light, lock and sensor in its room. It also says in which room each Bluetooth device is, from what the home's Bluetooth receivers hear.

### 1.1.1 The goals of the rebuild

1. **The same product with a better structure.** Each feature that works in the pre-engine version works here, with the same look.
2. **Home Assistant stays responsive.** The heavy work runs in a process of its own, and not on the event loop of Home Assistant.
3. **A screen updates in place.** The engine sends a message when a value changes, and the screen redraws only the element that shows this value. No screen asks for data on a timer, and no screen is built again from nothing.
4. **The data is safe.** The engine's data is in one SQLite database with automatic snapshots, and it is part of each Home Assistant backup.
5. **Each install type stays supported:** Home Assistant OS, Container, Supervised and Core. Home Assistant 2024.8 is the oldest release.

### 1.1.2 What the rebuild does not promise

A feature that the pre-engine version claims and that does not work gets no build, unless the owner of this repository decides to build it. The commands between the screens and the integration are internal. They change with the product, and no automation should call them. The entities, the events and the actions are the stable surface ([9.3 What Home Assistant sees](./09_BRIDGE.md#9.3%20What%20Home%20Assistant%20sees)).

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

The engine computes, and it owns the data. It holds the live state in memory, runs the solver, calibrates, and writes the database. It imports no `homeassistant` module and opens no network connection. Home Assistant reaches it only as messages.

### 1.2.2 The bridge

The bridge touches Home Assistant. It starts and watches the engine, feeds it the advertisements, serves the entities and the actions, checks who may do what, and passes the streams on. A feature that switches a light, sends a message or calls a server is a feature of the bridge.

### 1.2.3 The client

The client owns the screens. Its logic is in plain TypeScript modules, and Svelte components bind that logic to the page. It computes no place of a device: the engine places, and the client draws.

## 1.3 Which part owns a feature

One rule decides, in this order:

1. A feature that computes a place, a room, a model or a statistic from reports belongs to the engine, with its data.
2. A feature that acts on an object of Home Assistant or calls the network belongs to the bridge.
3. A feature that does both splits at that line. The engine decides, and the bridge acts.

The lights that follow a person show the third case. The engine reports who is in which room, and the bridge switches the light.

### 1.3.1 Data has one owner

The part that stores a fact owns it, and each other part asks the owner. Where a feature of the bridge produces data that the engine owns, the bridge sends it with a command of the engine. No fact has two stored copies.

Two copies of one fact drift apart, and nothing reports it, because each copy is consistent by itself. The remedy is one stored form and a function that derives each other form.

### 1.3.2 What stays with the bridge

These data never reach the engine:

- the license key and its state
- the user and the password of a robovac
- the access keys of a cloud service
- the data of a config entry of another integration, apart from the few facts that the contract names

The engine gets the answer that it needs, such as the list of the open features, and never the secret behind it.

## 1.4 The words

One word names one thing on a screen, in a log line, in a command, in the database and in the code.

| Word | What it names |
|---|---|
| **receiver** | A thing that hears Bluetooth for the home: a proxy, an adapter, or a node that reports over MQTT |
| **device** | One physical thing that sends Bluetooth, or that Home Assistant tracks |
| **identifier** | What a device sends that names it: an address, an iBeacon identity, an Eddystone id, a phone key, or an entity of Home Assistant |
| **report** | One item of a feed: what one receiver heard of one address at one time |
| **solve** | One run of the solver. It gives each device its room and its place |
| **solve interval** | The time from the start of one solve to the start of the next one |
| **live state** | What the engine knows now and holds in memory |
| **floorplan** | An image of one floor |
| **robovac** | A vacuum cleaner that drives by itself, of any maker |
| **map** | A robovac's own map, and nothing else |
| **segment** | An area of a robovac's map that the robovac cleans as one. It can be a part of a room, or more than one |
| **outing** | One way of a robovac from its start to its end: a clean, a mapping pass, or a room location run |
| **building element** | A built wall, a door, a window, a doorway or an open edge. The word follows the built element of the building industry's standard ([IFC](https://standards.buildingsmart.org/IFC/DEV/IFC4_3/HTML/lexical/IfcBuiltElement.html)) |
| **subzone** | An area inside a room, or on a floor with no room |
| **standstill** | A time in which a robovac stood at one place |
| **snapshot** | A copy of the database. The first event of a stream is also a snapshot, and the text then says `the snapshot of a stream` |
| **pre-engine version** | PadSpan HA up to the version that has no engine process and no database |
| **upgrade** | The move of a home and its data from one version to a newer one |
| **import** | Data from a file of another program or another product, such as a room scan |
| **topic** | One kind of live data that a screen can subscribe to |
| **stream** | One topic for one class of clients and one role |

The head of the database script lists the words of the data ([4.2 The words of the schema](./04_DATABASE.md#4.2%20The%20words%20of%20the%20schema)).

## 1.5 The layout of the repository

An install copies `custom_components/padspan_ha/` and nothing else. So everything that runs in a home is below that folder.

| Path | Content |
|---|---|
| `custom_components/padspan_ha/` | The bridge |
| `custom_components/padspan_ha/engine/` | The engine. The folder is the package `padspan_engine` |
| `custom_components/padspan_ha/engine/contract/` | The messages between the parts |
| `custom_components/padspan_ha/engine/storage/` | The script of the database and the code that uses it |
| `custom_components/padspan_ha/www/app/` | The built client, which git holds, because no install runs a build |
| `client/` | The source of the client |
| `tests/engine/`, `tests/bridge/`, `client/tests/` | The unit tests of each part |
| `tests_ha/` | The tests on a real Home Assistant |
| `e2e/` | The tests on a real screen |
| `tools/` | The programs for the development machine |
| `docs/` | These documents |

### 1.5.1 The engine's package has a name of its own

The bridge imports the contract as `custom_components.padspan_ha.engine.contract`, and the engine imports it as `padspan_engine.contract`. One class then has two module names, so no message crosses between the processes as a pickle. Each message crosses as encoded bytes.

The launcher `run_padspan_engine.py` loads the folder under the name `padspan_engine`. It takes the folder off Python's search path first. A module of the engine with the name of a module of Python then hides nothing.

### 1.5.2 Each name says that it is PadSpan's

A person or another program meets some names of the engine with no context: the process, a thread, a log line, a lock file and a command. Each such name holds PadSpan's name, such as `padspan_engine.lock`, `padspan-engine-stdin` and `padspan_engine/info`. A name inside the package takes it from the package.

## 1.6 The ground rules

### 1.6.1 One place for each fact

- Each place in the house is stored in meters, one time. A place on an image is computed from it ([4.3 Places](./04_DATABASE.md#4.3%20Places)).
- Code that writes reads no value that exists only to draw. An error in one drawing then never becomes a stored fact.
- Each write goes through the owner of the data. A write past the owner misses what the owner also keeps, and then a deleted room still draws and still counts.

### 1.6.2 No evidence is no weak evidence

A decision never changes because a report is absent. `Nobody heard the device` and `one receiver heard it weakly` are two facts, and each rule handles them apart ([3.4.4 Missing evidence](./03_ENGINE.md#3.4.4%20Missing%20evidence)).

### 1.6.3 A value on a screen proves nothing about the solve

The screen and the solver read one source for each fact. Where they read two, the screen can look right while the solver works with a default. A test compares the value that the solver used, and not the value that a screen showed.

### 1.6.4 A person's things are safe

- No limit drops a device that a person named, followed or placed.
- No change of an identity or of a place happens to a thing that a person set, unless that person agrees.
- A person can undo an act that can lose something, or a backup comes before it.

### 1.6.5 Another integration's things are not ours

PadSpan HA never changes a device or an entity of another integration by itself. It changes one only when a person presses the control that says so.

### 1.6.6 A failure says so

A part that fails shows its failure at the place where a person looks: on the screen, in a repair issue of Home Assistant, or in the reply to a command. An empty page with no message is the most expensive failure to find. Each handled error is counted, and the diagnostics show the counts.

### 1.6.7 The parts can have different ages

An install by hand can replace a part of the files alone, and a browser can hold an old client. So the contract has a version, and the engine, the bridge and the client each say which one they speak. A difference shows on the screen as a request to restart or to reload.

## 1.7 Privacy

- Each report, place and name stays in the home. The engine makes no network call.
- A capture and a diagnostics file can hold addresses, names and rooms. A capture stays out of PadSpan's own backups, and a factory reset deletes it.
- A report on the use of the product is sent only after an administrator turned it on. It holds counts, and it holds no address, no name and no key.
- A log line holds no key and no token.
