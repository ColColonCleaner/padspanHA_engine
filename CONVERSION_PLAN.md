# The conversion plan for PadSpan HA

This file says how PadSpan HA becomes an engine in its own process, a thin integration for Home Assistant, and a client in TypeScript. It says what is built, in what order, and how each step is proven. It is complete on its own. The documents in [docs/](./docs/01_ARCHITECTURE.md) describe the target in detail, and each link here names the document and the number of its section.

## 1. Where the work stands

| Part | State |
|---|---|
| The design documents | Written. They describe the target, and they list each open decision |
| The contract: the frame, the envelope, the streams, the commands | Built, with tests |
| The process of the engine: start, heartbeat, stop, lock, streams | Built, with tests |
| The script of the database | Built, with tests. The owner accepted it at version 59 |
| The code around the database: the writer, the readers, the batch, the changes with their undo, the migrations, the snapshots and the restore | Built, with tests |
| The upgrade from the pre-engine version, for each of its stores | Built, with tests on made-up files. No file of a real home has gone through it yet |
| Everything else | Not built |

**What comes next:** steps 6 and 7 in [7.2 Phase 1, the core: in progress](#7.2%20Phase%201,%20the%20core:%20in%20progress). Nearly every feature builds on the database script, so a change to it now needs a reason that the work itself shows.

**Nobody can install this repository.** A notice in [README.md](./README.md) says so until phase 6.

## 2. Words

- **The pre-engine version** is PadSpan HA as this repository held it at the commit `9c6fc55a6`. It is release v0.38.364 of `gbroeckling/padspanHA` with a cleanup of its names and its shared parts. Each phase compares its result with that version.
- **Upstream** is the project `gbroeckling/padspanHA`, and **the developer** is its author.
- **The owner** is the person who owns this repository and decides each open point.
- **The list of the functions** is [docs/reference/FUNCTIONS.md](./docs/reference/FUNCTIONS.md). It names the 380 functions of the pre-engine version. Each one has an ID such as `FN229`, what a person can do or see, each fact that it remembers, its limits, all other systems that it uses, and each name that an automation can hold. It comes from the documentation of the pre-engine version, and each function was checked once against its code. An older list in the history of this repository, with 735 rows, only served as a check for gaps.
- [1.4 The words](./docs/01_ARCHITECTURE.md#1.4%20The%20words) holds the words of the product.
- **Home Assistant's own word comes first.** Where Home Assistant has a word for a thing, the code, the database and the screens use it, such as `group`, `scene`, `notification` or `automation` ([the glossary of Home Assistant](https://www.home-assistant.io/docs/glossary/)). The spelling is American, as in [the style guide of its documentation](https://developers.home-assistant.io/docs/documenting/general-style-guide). [4.2 Schema words](./docs/04_DATABASE.md#4.2%20Schema%20words) lists the exceptions with their reasons. A public name of the pre-engine version stays, such as the attribute `padspan_power_team`, because an automation can hold it.

## 3. Goals

1. **The same product with a better structure.** Each feature that works before works after, and the screens have the same appearance, on each install type. No home loses a function or a fact that matters to a person during the upgrade.
2. **Home Assistant stays responsive.** The heavy work leaves its event loop and runs in a process of its own.
3. **Screens update in place.** They take changes as a stream. No screen polls, and none builds its content again at each update.
4. **The data is safe.** It is in one SQLite database with snapshots, and each backup of Home Assistant holds it. A power loss takes nothing that PadSpan called saved. The upgrade leaves the store files as they are.
5. **The developer can accept the result.** Each feature that his service needs stays, such as the license. The code follows the rules of his repository, with these departures: the client is Svelte 5 with a build, the work happens on `main` of this repository, and a test of a change on a running Home Assistant comes in the last two phases.
6. **No inefficient method of the pre-engine version carries over.** A part can work in a fundamentally different way inside, when a person gets the same result. The engine holds the live state in memory, and each event updates its own part of it.
7. **A place is as fresh as its data.** The solver runs every second on the newest reports that it has. No slow scanner slows it down, and a marker moves smoothly on the screen.
8. **A person can undo each change to the configuration,** back to any point, and also what an AI changed. The database holds each change, with the value from before and the value after it ([4.5.2 The configuration changes](./docs/04_DATABASE.md#4.5.2%20The%20configuration%20changes)).
9. **A reader understands the database from its script.** A clear and cohesive schema comes first. A speed that nobody notices and the size of the file come after it ([4.1 The aims](./docs/04_DATABASE.md#4.1%20The%20aims)).
10. **The house is three-dimensional everywhere behind the screens.** Each thing has one place, with an x, a y and a z, and each part of the application reads that one. A view in two dimensions is a picture of it, for a person who wants that view or works more easily in it ([4.3 Places](./docs/04_DATABASE.md#4.3%20Places)).
11. **A fact is stored only once.** When other rows or the live state already give a value, the engine computes it when a reader needs it, and no column holds a copy.

## 4. What is taken along, and what is not

### 4.1 Features and not code

**Each feature is written from scratch for the new design.** No file of the pre-engine version moves into this repository, and its code is not a model for the design. The list of the functions says what a feature does. How a feature works inside follows the new design, because an engine with its own database allows other ways. Only the upgrade reads the old code, because it must understand the old store files.

**The result of a function counts, and not the way in which a person set it up.** The new design can have fewer steps, or different ones, when a person gets the same result.

Before somebody writes a feature, they read two things: its functions on the list, and its part of the design documents. When the list does not answer a question about a function, that is a fault in the list, and the list gets a correction.

### 4.2 Which features

- **Each function on the list is built.** Where a part of one is not built, its **Limits** say so.
- **A feature that is claimed and does not work is not built,** apart from the ones in the table below.
- **7 features could not be proven without a real device or a live home.** They are built as the list describes them, with no promise: the wake lock of a wall screen, the night dimming on a Fully Kiosk tablet, three makes of vacuums, the identification by a tap on an NFC tag, the link of a phone by an NFC scan, the blueprints, and the import from ESPresense Companion.
- **A function leaves the list only by the owner's decision.**

| Feature that does not work in the pre-engine version | Decision |
|---|---|
| `Reset room color settings` clears nothing | Built, and it clears each room's color |
| The list of tag IDs shows a different ID than the event sends | Built, and both are the same |
| A subzone from a piece of furniture has no button | Built as a command, with no button |
| `Forget` for one lost thing has no button | Built as a command, with no button |
| The switch for a reminder to calibrate does nothing | Not built. `Check Now` stays |
| `Remove everything in Live Aboard` | Not built. `Remove all furniture` stays |
| `Ask your voice assistant where someone is`, marked as coming soon | Not built |
| The two hidden views for events and for debugging | Not built. Their addresses open the screens that hold the same content |
| A language for one browser that nothing sets | Not built |

### 4.3 Decisions on the design

| ID | About | Decision |
|---|---|---|
| D1 | Who may change the home's setup | An administrator, by default in a new install. An upgraded home keeps its choice |
| D2 | The timer that reads each scanner's list | It stays. A new install starts at 0, which turns it off. An upgraded home keeps its value, or 5s. `Optimize for scale` goes, because the streams do what it did |
| D3 | The texts | A stable key for each text, and a catalog for English too |
| D4 | The colors | Each color comes from a named role |
| D5 | The skins | Both stay |
| D6 | Features that call the developer's servers | Each one stays, in the bridge |
| D7 | Timers | Each one ends with the integration |
| D8 | One-time repairs at the start | None. The upgrade takes the files of the last pre-engine version |
| D9 | The names of commands | A command that acts keeps its name. A read that a screen repeated becomes a stream, and a read of a dropped view goes |
| D10 | Which addresses are followed | Each one that the home hears, as before |
| D11 | The store of the configuration | Choices, states and learned data are separate |
| D12 | `CPU Mode` | It stays. `Dedicated core` binds the engine to one core, and the two other values do not |
| D13 | The interval of the solve | 1s by default. It was 5s. The upgrade changes a stored 5 to 1 once, and it keeps every other value. A marker moves smoothly between two places |
| D14 | The age limit of a reading | 10s, as a time that no interval changes. It was three intervals. A scanner that sends its list less often has a longer limit, one that fits its own interval |
| D15 | What a power loss may take | Nothing that PadSpan answered with `saved`. SQLite's `synchronous` is `FULL` |

A decision that changes or removes a configuration key, a command or a stored value names each function that it touches.

## 5. The target

```text
Bluetooth proxies and adapters
        |
Home Assistant
        |  one callback for each advertisement
   the BRIDGE: the integration, thin
        |  pipes: batches in, changes out
   the ENGINE: a Python process with numpy and SQLite
        |
   the BRIDGE passes the bytes on over Home Assistant's websocket
        |
   the CLIENT: Svelte 5 and TypeScript, one custom element
```

### 5.1 Who owns what

A feature that computes from readings belongs to the engine, with its data. A feature that acts on Home Assistant or calls the network belongs to the bridge. A feature that does both splits there: the engine decides, and the bridge acts. Each fact has one owner and one stored form. [1.3 Which part owns a feature](./docs/01_ARCHITECTURE.md#1.3%20Which%20part%20owns%20a%20feature) gives the cases.

- **The engine** owns the feed's content, the identity of devices, the solver, the calibration, the house with its floorplans and its furniture, the presence and the guests, the history, the captures, the maps and the outings of vacuums with what they teach, the rules for reading floorplans with an AI, and the configuration of these.
- **The bridge** owns the care of the engine, the feed from Home Assistant, the entities, the events and the actions, the rights of users, the lights and WLED, the drivers of vacuums, the vacation mode, the energy, the alarms, the messages to people, the door openers, the license, and each call to the outside.
- **The client** owns the screens, and it computes no place.

### 5.2 The contract

The parts exchange frames over two pipes. A frame has a length, a kind, the number of its stream and its number in that stream, so the bridge can pass it on without reading its content. A screen subscribes to a topic. It gets one snapshot and then deltas, each with a number. When it misses some deltas, it gets them from a ring buffer, or it gets a new snapshot. For a slow screen, the bridge builds no queue and sends a new snapshot later. A command reads data once or changes something. Python classes define each message, and a tool writes the schema and the client's types from them. [2. The contract](./docs/02_CONTRACT.md) gives each form.

### 5.3 The engine

The bridge starts it with Home Assistant's own Python and a short environment. It sends a heartbeat, holds a lock for its folder, and ends with its parent. It holds the live state in memory, and each event changes only its own part ([6.2 The rules](./docs/06_LIVE_STATE.md#6.2%20The%20rules)). A solve runs every second on one input that nothing changes, and it gives each device its room, floor, place and confidence ([3.4 The solve](./docs/03_ENGINE.md#3.4%20The%20solve)). A model fit and other long work run in a process of their own.

### 5.4 The data

One SQLite file holds the data, including the images of the floorplans. Only a capture is a SQLite file of its own, and the 3D models of a furniture library are files beside the database. Each place is stored once, in meters, in the coordinates of its floor. The floor has its place in the house, so everything on a floor moves with it ([4.3 Places](./docs/04_DATABASE.md#4.3%20Places)). A report names an address, and the address names its device, so the engine can learn later whose it was. The history is in rows, and the guests, the vacuums and the statistics read them ([4.4 The tables](./docs/04_DATABASE.md#4.4%20The%20tables)). One thread writes, in batches, because an SD card wears out ([4.7 How much the engine writes](./docs/04_DATABASE.md#4.7%20How%20much%20the%20engine%20writes)). [5. The rules for SQLite](./docs/05_SQLITE_RULES.md) hold for each statement.

The engine creates a snapshot once a day and before a risky action. It checks the file at each start, and it restores the newest good snapshot by itself ([8.5 The check at the start](./docs/08_BACKUP_AND_RECOVERY.md#8.5%20The%20check%20at%20the%20start)). A Home Assistant backup contains a whole copy, and the engine continues to work during the backup ([8.3 The backup of Home Assistant](./docs/08_BACKUP_AND_RECOVERY.md#8.3%20The%20backup%20of%20Home%20Assistant)).

### 5.5 The bridge

It feeds the engine with a callback for each address, or with the lists of the scanners before Home Assistant 2026.10 ([9.2 The Bluetooth feed](./docs/09_BRIDGE.md#9.2%20The%20Bluetooth%20feed)). The entities, events and actions keep their names and fields, because people's automations depend on them ([9.3 What Home Assistant sees](./docs/09_BRIDGE.md#9.3%20What%20Home%20Assistant%20sees)). It checks the rights for each command. [9.5 Actions on real things](./docs/09_BRIDGE.md#9.5%20Actions%20on%20real%20things) holds the rules for a light, a lock, an alarm and a vacuum.

### 5.6 The client

One custom element, with its logic in plain TypeScript and its drawing in Svelte. A store for each topic holds the entities, and one changed field changes one text. It draws each view, theme, skin and language of the pre-engine version, and each address of its screens still works. [10. The client](./docs/10_CLIENT.md) gives the rules.

## 6. Rules of the work

- **Nothing runs between the phases.** The parts do not fit together until phase 5, and that is normal. So no code exists only to keep a pre-engine part alive: no adapter, no second path and no stage in the storage.
- **The tests follow the phase.** Unit tests come with the code. Tests on a real Home Assistant and on a real screen start in phase 5, when there is something to run. No gate does work that a later phase undoes.
- **A test runs the product's code.** None reads source text ([11.1 What a test is](./docs/11_TESTS.md#11.1%20What%20a%20test%20is)). No test of the pre-engine version carries over in its form. Its case does, as a new test.
- **No test calls the developer's servers.** Each such call goes to a fake.
- **No data of a real home enters the repository.** This holds for a name, an address, a room and a capture.
- **One name for one thing, and one verb for one operation,** in the code, in the documents, on the screen and in the log. A row is created, read, updated or deleted. The head of the database script lists the nouns and the verbs, and a check refuses the words that the list replaces.
- **Each table, each column and each part has a reason that holds today.** That the pre-engine version had it is not a reason. A value that other rows give is a query, and not a column.
- **When a fault appears in one place, all similar places are searched for it.**
- **The engine rounds nothing that it stores or computes,** unless the rounding is a part of the method. A screen rounds for its reader.
- **Before a delete also deletes other rows, somebody looks at what is lost by it.** The database refuses a delete that can lose a person's work, or the engine's code does the delete step by step ([4.5.4 What a delete also deletes](./docs/04_DATABASE.md#4.5.4%20What%20a%20delete%20also%20deletes)).
- **The code follows the standard practices of good software.** A linter, a type checker, `black` and `isort` run as checks, and `pyproject.toml` has the configuration of each one.
- **Each check runs on the developer's machine before a push.** Checks on GitHub come after the first run on a live Home Assistant.
- **A change to the design changes its document in the same commit.** A change to a message changes the generated files, and a change to the schema changes its tests.
- **Each source file has the header of the GPL v3.** The code runs on Python 3.12 to 3.14.
- **Nothing comes from another repository.** A feature that upstream releases after v0.38.364 is not part of this work.

### 6.1 Good practices that are not in place yet

The criteria of two lists were compared with this repository: the [OpenSSF Best Practices badge](https://www.bestpractices.dev/en/criteria) and Home Assistant's [Integration Quality Scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/checklist). These are missing. The others are in place, or they have no meaning here.

| The practice | What is missing | When it comes |
|---|---|---|
| The tests' coverage is measured | Nothing measures it. The badge's silver level asks for tests that run 80% of all statements, and its gold level asks the same for 80% of all branches | Phase 1, when the tool for it is installed |
| The dependencies are checked for known weaknesses | `tools/dependencies/check_weaknesses.py` checks the tools of the tests. Nothing checks the packages that Home Assistant provides to the engine, or the packages of the client | Phase 3 and phase 4 |
| A person can see how to contribute, how to report a weakness, and how to behave | The repository has no `CONTRIBUTING.md`, no `SECURITY.md` and no `CODE_OF_CONDUCT.md`. The pre-engine version has all three | Before phase 6, when other people can install it |
| Each release has a version, a tag and notes that a person can read | There is no release | Phase 6 |
| The checks run on GitHub too | They run on the developer's machine | After the first run on a live Home Assistant |
| The Integration Quality Scale | The bridge does not exist. Each of its rules gets an answer there | Phase 3 |
| A build gives the same files each time | The client has no build yet | Phase 4 |
| The type check covers the tests | It covers the engine and the tools. In the tests, it has 54 findings, and they are all about the types of made-up data | Not planned |
| A second person reviews each change | One person works on this repository. An independent review looks at each design before it is built | Not planned |

## 7. The phases

A phase starts when the gate of the phase before it passes. The work continues by itself where it needs nothing from the owner. A point that waits for the owner stays open in the record of the gate, and the other work does not wait for it.

### 7.1 Phase 0, the preparation: done

The cleanup of the pre-engine version, the list of its functions, the decisions in 4.3, and the targets for the performance.

### 7.2 Phase 1, the core: in progress

1. The contract's fixed part. Done.
2. The process of the engine. Done.
3. The script of the database, and the owner's word on it. Done, at version 59.
4. The code around the database: the one writer, the pragmas of a connection, the batches, the configuration changes with their undo, the migrations, the care of the file ([5.3 The connections](./docs/05_SQLITE_RULES.md#5.3%20The%20connections), [5.6 Migrations](./docs/05_SQLITE_RULES.md#5.6%20Migrations)). Done.
5. The snapshots, the check at the start and the restore. Done.
6. The upgrade from the pre-engine version, for each of its stores, with made-up files ([7. The upgrade](./docs/07_UPGRADE.md)).
7. The record of the finished features: a file that names, for each function and each of its limits, the test that proves it. A check fails when that test does not exist.

**The gate:** each record of a made-up home and of a private copy of a real one is a row or is on the list of what the upgrade omitted. A stop in the middle of an upgrade or of a write leaves a whole file. Ten restarts change nothing. The engine imports no `homeassistant`.

### 7.3 Phase 2, the engine

In this order, because each step builds on the one before it:

1. The live state with its events, its timers and its change sets.
2. The feed: the batches, the lists of the scanners, ESPresense and Tasmota.
3. The identity of a device: proofs, guesses, and the merge and the split.
4. The house: floors, rooms, floor components, subzones, and floorplans with their scale.
5. The solver: signal strengths, room, floor, place, the vote and the reason.
6. The calibration, the models, their test on unseen places, and the learning.
7. The presence: home and away, guests, lost things, and the count of people.
8. The history, the retention, the captures and their replay.
9. The data of vacuums, of the furniture, and of the reading of floorplans.
10. Each topic and each command of the engine.

**The gate:** each module has its tests. On walks and recordings with known places, the solver names the right room and the right floor at least as often as the pre-engine version, and its error in meters is no larger ([11.4.3 The comparison with the pre-engine version](./docs/11_TESTS.md#11.4.3%20The%20comparison%20with%20the%20pre-engine%20version)). 99 of 100 solves take less than 200ms on a machine with 2 cores. Every function that needs only the engine is done.

### 7.4 Phase 3, the bridge

1. The care of the engine: start, watchdog, stop, log and repair issues.
2. The feed on each version of Home Assistant.
3. The relay of commands and streams, with the rights and the flow control.
4. The entities, the events, the actions and Assist, with the ids of an upgraded home.
5. The hook of the backup.
6. Each feature that acts: the lights that follow people, the light groups, WLED, the vacation mode, the energy, the alarms, the messages, the door openers and the vacuums.
7. The license and all other calls to the outside.

**The gate:** each module has its tests with a fake engine. Each action, event and entity has the same name and the same fields as in the pre-engine version. A test names the access rule for each command. The check `hassfest` passes. Every function that needs only the bridge, or the bridge and the engine, is done.

### 7.5 Phase 4, the client

1. A server with made-up data that speaks the contract, so a screen can be seen without Home Assistant.
2. The frame of the application, the streams, the stores and the shared parts.
3. The viewer, which shows the house on each screen ([10.5 The viewer](./docs/10_CLIENT.md#10.5%20The%20viewer)): the scene, the camera, the layers and the markers. A measurement on the weakest wall screen comes first.
4. Health and Diagnostics. The Overview. The live screens: Live Tracker, Follow, Devices, Scanners, Rooms, Occupancy, Bluetooth, Presence and Monitor.
5. Setup, Calibration and Mapping.
6. The Atlas and the wall screens.
7. The furniture: the edit tools and the libraries.
8. Configuration and Manage. Traceback, Forensics and Guests. Energy, Wi-Fi coverage, the license, and the rest.

**The gate:** the type check and the linter pass. Each store, each rule of a stream and each state of a component has a test on a mounted page. Each function of a view is done, and a person used the view. Each address of a pre-engine screen opens its screen.

### 7.6 Phase 5, the parts together

The three parts run together for the first time, on machines that can be thrown away. This phase finds what does not fit, and it repairs it. It writes the tests of [11.2.1 The workflow tests](./docs/11_TESTS.md#11.2.1%20The%20workflow%20tests) and of [11.2.2 The tests of the screens](./docs/11_TESTS.md#11.2.2%20The%20tests%20of%20the%20screens), the fake Bluetooth home, the comparison of the appearance, and the manual for the user.

**The gate:**

- The workflow tests pass on three versions of Home Assistant.
- Each control on the screen has a test that sees its effect at both ends.
- Each view looks like its pre-engine view, apart from a signed list of differences.
- An upgrade from each made-up home and from a private copy of a real one keeps each entity, each choice and each automation.
- The whole product runs for 24 hours with a large made-up home, and the engine does not restart because of a fault.
- The targets of [11.6 The load](./docs/11_TESTS.md#11.6%20The%20load) hold, or the owner changed one with a measurement beside it.
- No function on the list is open.

### 7.7 Phase 6, on real homes

The owner installs it, first on a test instance and then in a house. For 14 days the engine does not restart because of a fault, the entities keep their unique ids, and on a recording of one day with known places, the rooms are right at least as often as in the pre-engine version. The way back is the backup of Home Assistant from before the install ([7.11 The way back](./docs/07_UPGRADE.md#7.11%20The%20way%20back)).

Whether and how the result goes to the developer is the owner's decision after this phase.

### 7.8 Why this order

With one feature at a time, the bridge and the client would have to work from the first day, with temporary code that the next feature changes. With the order by layers, each part is written only once. The disadvantage is that a misfit between two parts is found late. Three things limit that risk: one contract with generated types on both sides, the comparison of the solver in phase 2 with no bridge, and a phase 5 that ends only when its gate passes.

## 8. Open decisions

The owner decides each of these. Phase 2 waits for the first one.

1. The form of the live state, with the points in [6.9 Open decisions](./docs/06_LIVE_STATE.md#6.9%20Open%20decisions).
2. The method behind the radius of a place's confidence. The percentage stays the default, and a person can switch to the radius.

## 9. What is not proven yet

[12.4 What is not proven](./docs/12_RELEASE.md#12.4%20What%20is%20not%20proven) lists each claim that the design rests on, with what would prove it. The three with the largest effect are these:

- the callback for one address carries each reading of a passive scanner, such as a Shelly
- the engine starts and stops on each install type
- the writes of a day are small enough for an SD card
