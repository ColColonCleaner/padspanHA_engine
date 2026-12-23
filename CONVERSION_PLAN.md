# PadSpan HA conversion plan

This file is the whole plan for the conversion of PadSpan HA into three parts: an engine in its own process, a thin Home Assistant integration that acts as a bridge, and a TypeScript client. It says what the conversion builds, in what order, and how each step is proven.

**Status:** the plan is complete and reviewed. Phase 1 is in work, and section 12 marks each gate that passed. The repository holds the legacy build and two results of Phase 0: the inventory tool `tools/parity/inventory.py`, and the parity list in `tools/parity/list/`.

**Where it starts:** the starting commit is `9c6fc55a6`. The conversion takes no code from any other repository, and it works on the branch `main`.

**What a reader needs:** this repository, and a knowledge of upstream's product from its own repository. This file sits in the repository that it converts. The tree at the starting commit is the legacy build, and the parity list is in `tools/parity/list/`. Three things stay with the owner, because a public repository cannot hold them: the evidence behind the parity list, the private copy of a real installation's data that some gates use, and the owner's word at each gate.

## Words used in this file

- **Upstream** is the original project, `gbroeckling/padspanHA`, and **the developer** is its author.
- **The preparation** is the cleanup of upstream's release v0.38.364 that came before this plan, as the first part of Phase 0. The starting commit holds it as one commit over upstream's commit `cef92ec5e`. Section 3 says what it changed.
- **The legacy build** is the product at the starting commit: upstream's release v0.38.364 with the preparation's changes. It is what the conversion replaces and what parity is measured against.
- **The owner** is the person who owns this repository and decides each gate. The owner is not the developer.
- **A finding** is a fact that somebody read or measured in the source, with its file and line. **A parity row** is one feature of the legacy build that a person can see or use, with the files, commands and settings that carry it.
- **A store** is one of the legacy build's JSON files in Home Assistant's `.storage` folder, named `padspan_ha.<name>`.
- **A panel** is an entry in Home Assistant's sidebar, and the legacy build has two. **A screen** is what a panel's menu names, such as Calibration, and the manual's appendix B lists 25. **A view** is the code that draws one screen, and the address names it as `?view=`. **A page** is what one browser tab shows at one time.
- **An install type** is one way to run Home Assistant: Home Assistant OS, Container, Supervised or Core.
- **A fault** of the engine is an exit that the bridge did not ask for, or a restart by the watchdog.
- **The client harness** is the built client on a fixture server (section 10). **The reference harness** is the legacy test tool `tests/golden_poll.py` (section 13).

## 1. Goals

1. **The same product, a better structure.** The conversion gives every feature that works in the legacy build, with the same look, on every install type that the legacy build supports. Home Assistant OS does not become a requirement.
2. **Home Assistant stays responsive.** The heavy work leaves Home Assistant's event loop and runs in a separate process.
3. **Screens update in place.** A screen receives changes as a stream of events and changes only the parts that changed. No screen polls, and no screen destroys and builds its content again at each update.
4. **Data is safe.** The engine's data lives in one SQLite database with automatic snapshots, and it rides in Home Assistant's own backup. A few small stores of bridge features stay in Home Assistant's own storage (section 8). The import of the legacy files leaves each original file untouched.
5. **The developer can accept the result.** The conversion keeps each feature that the developer's own service needs. It follows this repository's contribution rules, with three departures:
   - `CONTRIBUTING.md` asks for vanilla JavaScript with no framework, and the manual's appendix D describes plain modules with no build step. The owner chose Svelte 5 with TypeScript and a build. Section 10 says how the client stays portable to plain JavaScript if the developer asks for it.
   - `CONTRIBUTING.md` asks for a feature branch. The conversion works on `main` of this separate repository, which serves as that branch.
   - `CONTRIBUTING.md` asks for a test of each change on a running Home Assistant. The conversion runs on one only in Phases 5 and 6, before any result goes to the developer.

   Two code rules of `CONTRIBUTING.md` take a new form. The escape of each name through `ctx.helpers.esc` becomes the rule of no `innerHTML` (section 10). The decorator `@admin_if_enhanced_security` and its test become the bridge's access rule for each command, with a test for each one (section 6).

## 2. Ground rules

- **The application runs only after the last phase.** No phase installs the conversion. The phases are logical steps of the build order.
- **Nothing has to work between the phases.** A phase may leave the tree broken: an import that leads nowhere, a bridge with no engine, a client with no server. No phase writes code only to keep the old application alive. So the plan has no compatibility shim, no adapter to the legacy panel, no staged storage and no period in which two code paths compute the same thing.
- **The legacy code is reference, never a dependency.** The conversion deletes a legacy file in the phase that replaces it. Git keeps each file at the starting commit, and a check that needs the legacy build runs it from a worktree at that commit.
- **The worktree of the starting commit is the one place where a tool reads legacy source.** `git worktree add --detach ../starting-commit 9c6fc55a6` makes it beside the repository, and `tools/conversion/legacy.py` finds it there, or at the path in the environment variable `PADSPAN_LEGACY_WORKTREE`. The parity inventories and each design table of Phase 1 describe the legacy build, so their tools read the worktree, and a table stays true after a legacy file leaves `main`. The checks of a phase do not run without the worktree, and the test workflow makes it. No file in the worktree changes.
- **A legacy test moves with the code that it tests.** A test function moves into `tests/engine/` when everything that it uses from the legacy code is in the engine package. A test that also uses a legacy module, a legacy test helper or a panel file stays in its legacy file, and that file fails at its import until the phase of its module ports the test or deletes it. `tests/conftest.py` holds no stand-in for Home Assistant from the move of the first modules on, so a test of the engine runs with no `homeassistant` module loaded.
- **Tests follow the stage.** Phases 1 to 4 write unit tests, replay tests, property tests, benchmarks and static checks. Integration tests and UI functional tests start in Phase 5, when the parts first run together. No gate does work that a later phase undoes.
- **Parity means what works.** A feature that the legacy build claims and that does not work gets no build, unless the owner decides to build it with a fix. Section 11 gives the list and each decision.
- **No test calls the developer's servers.** Each test of a feature that calls `padspan.traks.ca` or `traks.ca` runs against a fake. Section 13 gives the controls.
- **Nothing breaks for a person who upgrades.** Each entity keeps its unique ID. A setting that a receiver may need stays. A command that acts keeps its legacy name, because an automation or a script outside the panel can call it.
- **The tree is broken on `main` on purpose, so the checks follow the phase.** While Phases 1 to 4 run, a push runs only the checks of the phase in work: its unit tests and its static checks. The first conversion commit changes the test workflow in `.github/workflows/` to do that. The run of `tests_ha` before each push stops with that commit, and it returns in Phase 5. The legacy tests of a deleted file go with the file. A legacy test whose module moves into the engine moves with it. hassfest runs from Phase 3 on, when the manifest and the bridge exist in their new form.
- **No instance installs from this repository before Phase 6.** `hacs.json` lets the Marketplace install the files of `main`'s newest commit, and that tree is broken until Phase 5 ends. So the first conversion commit puts a notice at the top of `README.md`: the tree does not run, and nobody installs it. No instance runs from this repository today.
- **The new code keeps the rules that the preparation set.** Section 3 gives the state of upstream's release that each rule replaced.
  - **One name for one thing.** A thing has the same word on the screen, in a log line, in a command and in the code. A receiver is a "receiver" in each of them, and a new identifier never says "scanner" or "radio". One act has one name, and one name never covers two acts. So a person who reads a log finds the word that the screen showed.
  - **One table.** Each table is the shared table component. A click on a column's header sorts by that column, and the next click turns the order. The sort happens in place, and each table has a default order that suits its data.
  - **One age format.** An age reads the same on each page, and it counts up each second between updates.
  - **One dialog.** Each question, message and text entry opens in the panel's own dialog. No code calls the browser's `confirm`, `prompt` or `alert`.
  - **A token for each colour.** A style names a colour by its role, never by a hex value.
  - **One language in the code.** Each comment, log line and identifier is English. Each text that a person reads on a screen lives in a catalog under a stable key, English included (section 10). So the code has one language to read and to search.
  - **No PHP.** The folder `server/` holds the developer's own server code. The conversion changes no file there, and its build and its tests need no PHP.
  - **`CHANGELOG_FORK.md` stays true.** That file lists each difference between this repository and upstream's release, with what the difference gives a person. A commit that changes a difference changes the file in the same commit. The file is no log of commits. While the tree is broken, its section `Rebuild` says what the conversion holds so far, and each other entry changes in Phase 5, when the new behaviour is known.
- **The repository's own rules for a change hold too:** `black` and `isort` formatting for Python (`CONTRIBUTING.md`), one note in `changelog.d/` for the conversion, which Phase 5 writes, a line in `requirements_test.txt` for a new third-party import of a test (appendix D), and upstream's rule to look at a change rendered and not only parsed (`docs/09_HARD_WON_RULES.md`). The last rule meets the phase order in one place: Phase 4 writes the client with no Home Assistant, so the person who writes a view looks at it in the client harness, and the full comparison with the legacy look is a Phase 5 gate.
- **The conversion carries the starting commit and nothing later.** A feature that upstream releases after v0.38.364 is no part of the conversion, and the conversion takes no merge from upstream. This plan ends at Phase 6. Whether and how the result goes to the developer is the owner's decision after that, and this plan gives no route for it.
- **Each new source file carries the GPL v3 header** that the repository's files carry.
- **The engine's code runs on Python 3.12 through 3.14,** the range of Home Assistant 2024.8 to 2026.12. The oldest supported Home Assistant stays 2024.8.

## 3. What the conversion carries

**The preparation: what Phase 0 changed in upstream's release.** Before the plan, the owner cleaned upstream's release v0.38.364. The cleanup made the plan easier to build, and it removed sources of confusion, such as one thing with two names. `CHANGELOG_FORK.md` gives each change with upstream's behaviour beside it. The conversion builds on these changes:

- **One name for one thing.** Upstream's English text calls a receiver a "scanner" in some places and a "radio" in others. Each text now says "receiver". Upstream's `Delete` erases one calibration point in one place and all of a receiver's stored data in another. Those acts are now `Erase point` and `Reset receiver`. The words for a device's label and the control `Floor spacing` got the same cleanup. So one parity row names one thing.
- **One shared module for each repeated job in the panel.** Upstream's panel builds a table by hand in 42 places and formats an age in 9 functions. It asks with the browser's `confirm`, `prompt` or `alert` in 119 calls, and it escapes HTML in 22 functions. The preparation added `views/data_table.js`, `views/live_time.js`, `views/ask.js`, one escape in `views/util_html.js`, and `views/parts.js` for a page that draws each part again on its own. `tests/test_ui_paradigm_ratchet.py` caps what a page still builds by hand. So the client's shared kit (section 10) replaces a few modules, and the conversion has no set of differing copies to unify.
- **A role token for each colour.** About 2,925 colour declarations name a token `--ps-*` in place of a hex value. Decision D4 in section 11 finishes that work.
- **Heavy work in child processes.** The radio model's remake and the Random Forest's training run in Python child processes at a lower priority (`fabric_worker.py`, `rf_worker.py`). The fingerprint match runs in numpy, so `manifest.json` already requires numpy. The engine's jobs (section 7) follow that pattern.
- **Corrections to positioning and calibration.** The map draws one place for each device, from the trained model, in 3D with its floor. The calibration accuracy check holds out a point's whole spot. A receiver has one place in metres, and each plan follows it. A receiver's own beacon can serve as a pinned reference. The reference records of section 13 come from this code, so the engine reproduces these corrections and not upstream's behaviour.
- **More of PadSpan in Home Assistant.** PadSpan shows as one device with system sensors and three buttons, so the button platform is new. Six actions are new: `capture_start`, `capture_stop`, `capture_mark`, `restart`, `house_import` and `models_import`.
- **The address holds the page.** The address carries `?view=` and `?tab=` after each click, and the browser's Back button works inside the panel. The client's routes (section 10) keep that.
- **Install and checks.** `hacs.json` names no release zip, so the Marketplace installs the files of `main`'s newest commit. Upstream's release is the zip `padspan_ha.zip`. The repository's GitHub workflows no longer run the Home Assistant tests on several versions, and Phase 5 brings that run back on three versions (section 13).

So a count in this file can differ from upstream's manual. Upstream's release has 332 websocket commands, 6 actions and 4 entity platforms. The starting commit has 337, 12 and 5.

**The counts.** Measured at the starting commit by `tools/parity/inventory.py` and by counts of the source. The tool came in a later commit, and no later commit changed the files that it reads.

| Part | Count |
|---|---|
| Python files of the integration | 211 files, 133,202 lines |
| Files that import `homeassistant` at module level | 121 files, about 70% of the lines |
| Files that import it only inside a function | 14 files, about 10% of the lines |
| Files that never import it | 76 files, about 20% of the lines |
| Websocket commands | 337 |
| Settings keys | 304: 276 with a default, and 28 that the save command accepts with no default |
| Strings named `padspan_ha.<name>` | 43: 34 that a `Store` call holds, 3 folder names, 5 that another helper holds, 1 notification title |
| Actions in `services.yaml` | 12 |
| Entity classes on 5 platforms | 13 |
| Events that the code fires | 7 |
| Panels | 2: `padspan-ha` and `padspan-lights` (titled Atlas) |
| JavaScript outside `vendor/` and `lib/` | 211 files, 162,273 lines |
| Browser storage keys | 39 read at a storage call, and 5 more that reach storage through a helper |

Two facts follow. First, about four fifths of the Python lines sit in files that import Home Assistant, so the pure domain core is a large extraction. Second, many features are not presence features: lights, WLED, the robot vacuum, vacation mode, energy, alarms, the AI plan features, the usage report and the licence. Each one stays in the bridge and reads the engine's events in place of its own polls.

## 4. Architecture

```text
Bluetooth proxies and adapters
        |
Home Assistant (Bluetooth integration)
        |  per-address advertisement callbacks
   the BRIDGE: custom_components/padspan_ha (thin, bound to Home Assistant)
        |  pipes: length-prefixed frames, batches in, events out
   the ENGINE: its own Python process (numpy, SQLite, no Home Assistant import)
        |
   the BRIDGE relays the engine's event bytes over Home Assistant's websocket
        |
   the CLIENT: Svelte 5 and TypeScript, one custom element, updates in place
```

**The engine sees Home Assistant only as data.** The diagram shows the Bluetooth feed, which is the largest input. The bridge also sends the engine each other fact that the engine's logic reads:

| Input | Where the bridge takes it from |
|---|---|
| Advertisements | Home Assistant's Bluetooth integration, and the receivers that report over MQTT (ESPresense and Tasmota). The bridge puts both into the same batch records |
| Areas and floors, and each receiver's area | Home Assistant's area, floor and device registries. Rooms and floors in PadSpan are Home Assistant's areas and floors |
| Phone keys | The Private BLE Device integration, each key that a person adds in PadSpan (`padspan_ha/irk_add`), and each key that PadSpan finds in the system's Bluetooth bonds (`padspan_ha/irk_auto_detect`). The engine resolves a private address with the key |
| Entity states that the engine's logic reads | Person entities and motion sensors for occupancy, door and window sensors, and the Companion app's beacons |
| Settings, time zone, unit system, location and language | Home Assistant's configuration, in the first frame and at each change |

The table holds the inputs that the manual and the parity rows name, and it is not yet complete. Phase 1 takes an inventory of these inputs before it fixes the contract: `tools/parity/inventory.py` gains a list of each read of a Home Assistant state or registry by a module that moves into the engine. Each such read becomes a message kind from the bridge, or the module stays in the bridge. That inventory is `tools/conversion/tables/ha-inputs.json`, which `tools/conversion/ha_inputs.py` writes from the source. Of the modules that go to the engine, whole or in part, 64 use Home Assistant today: 17 read entity states, 14 read a registry, 20 read Home Assistant's configuration, and 27 hold a `Store`.

**Which side owns a feature.** One rule decides, in this order:
1. A feature that computes a place, a room, a model or a statistic from readings belongs to the engine, with its data.
2. A feature that acts on a Home Assistant object or calls the network belongs to the bridge. It reads engine events, and it keeps its own small store in Home Assistant's storage.
3. A feature that does both splits at that line: the engine decides, and the bridge acts. Lights follow is the pattern: the engine reports who is where, and the bridge switches the light.

By that rule the engine owns presence, calibration, mapping, the house model, sub-zones as shapes, guest stays, occupancy, Follow, Forensics, Traceback and the histories. The bridge owns the entities, the power teams and each other light, WLED, the robot vacuum, vacation mode, energy, alarms, Tell a person and announcements, the door openers, the licence and each call to the developer's servers. The licence key and its state stay in the bridge's own store, and the engine gets one fact from it: which gated features are open. The gated features are the ones behind PadSpan Pro and its add-ons (the manual, chapter 25).

**Data has one owner: the side that stores it.** When a bridge feature produces data that the engine owns, the bridge sends it through an engine command. A robot vacuum's run adds calibration points that way. The legacy settings file follows the same rule key by key: a key that only a bridge feature reads, such as `wled_teams`, `tester_signup` or the vacation pattern, goes to the bridge's store with the licence keys. Phase 1's table gives each of the 304 settings keys its owner.

- **The engine** owns the computing and the data: the ingest, the position and room solver, calibration, mapping, the models, the histories, the settings schema and the database.
- **The bridge** owns everything that touches Home Assistant: the engine's supervision, the Bluetooth feed, the entities, the actions, the command relay with its access rules, the stream relay, the backup platform, and each feature that needs Home Assistant objects or the network.
- **The client** owns the screens. Its logic lives in plain TypeScript modules, and Svelte components bind those modules to the DOM.

## 5. Repository layout

The manual's chapter 3 gives three routes to install the product. The Marketplace serves Home Assistant 2026.11 and newer, and HACS serves 2026.10 and older. The third route is a hand copy of the release's `padspan_ha.zip`. Each route puts only `custom_components/padspan_ha/` on the machine, so everything that ships sits under that folder.

- **The bridge:** `custom_components/padspan_ha/`, Python, bound to Home Assistant.
- **The engine:** `custom_components/padspan_ha/engine/padspan_engine/`, a top-level package that imports no `homeassistant` module. The launcher `custom_components/padspan_ha/engine/run_engine.py` starts it, and the folder `engine/` holds nothing else. A test proves the rule twice: a scan of the package's imports, and a run that checks `sys.modules` after a full engine start.
- **The contract:** message classes in `padspan_engine/contract/`, as plain `dataclasses` that import only the standard library. Home Assistant ships `orjson` on every install, and `orjson` encodes dataclasses, so the runtime needs no new compiled package. The bridge imports the classes as the subpackage `custom_components.padspan_ha.engine.padspan_engine.contract`, and the engine imports them as `padspan_engine.contract`. The two imports give two module names for one class, so no message crosses the process boundary as a pickle: messages cross as encoded bytes only. The contract holds each message between the bridge and the engine and each message between the client and the bridge, also for a command that only the bridge answers. A decoder skips a field that it does not know and fills a missing field from its default, so a newer engine's extra field breaks no older reader.
- **When the contract is fixed.** Phase 1 writes the envelope, the stream rules, the frame header and the input messages, and those do not change later without a gate. Phases 2 to 4 add topics, commands and fields as each module is written. An added message is no break, and a changed or removed one fails the contract check on the other side.
- **The build-time tool** is `tools/contract/generate.py`. It writes `custom_components/padspan_ha/engine/padspan_engine/contract/schema.json` and `client/src/contract.ts` from the classes, on the development machine only.
- **The client source:** `client/` at the repository root, with `package.json`, a lockfile, the Svelte and TypeScript source, and the component tests.
- **The client build:** `custom_components/padspan_ha/www/app/`, committed to git, because an install copies the folder as it is and no install route runs a build. A check rebuilds the client and fails when the committed build differs. The build is deterministic: a pinned Node version, a lockfile, and no timestamp in a file.
- **Generated and checked:** the two files above. A check regenerates both and fails on a difference.
- **Tests:** `tests/engine/` for the engine, `tests/` for the bridge's unit tests, `tests_ha/` for the workflow suite on a real Home Assistant, `client/tests/` for the client, `e2e/` for the UI suite, and `tools/parity/` for the parity inventory.

## 6. The contract

- **The envelope.** One command, `padspan_ha/subscribe`, with a `topic` and its parameters. Its first reply is a `snapshot` event with a sequence number `seq`. Each later event is a `delta` with the next `seq`. A `resync` event tells the client that the server cannot serve from its `seq`, and the client takes a new snapshot.
- **The topics.** `tools/conversion/tables/topics.json` holds each topic: its side, what it holds, the legacy reads that it replaces, and the fields of each role's stream. Phase 1 read each call site of each legacy read in the panel. A read becomes a topic when the panel repeats it on a timer, when it is a subscription already, or when the panel keeps its answer as state that several screens show. Of the 337 commands, 215 act and 122 read. Of the reads, 30 become topics, 90 stay commands and 2 have no caller (`tools/conversion/tables/commands.json`).
- **The 30 reads make 24 topics.** The engine serves 13: `status`, `devices`, `lost_and_found`, `model`, `maps`, `calibration`, `house3d`, `settings`, `guests`, `capture`, `occupancy`, `setup` and `movement`. The bridge serves 11: `build`, `alerts`, `room_tags`, `energy`, `emergency`, `motion`, `robot`, `robot_card`, `plan_jobs`, `wled_exact` and `wled_live`. Four more topics replace no legacy read as a whole, and Phase 2 writes them: `receivers` and `people` (the slim set for wall screens) from the read behind `devices`, `map:<id>` from the read behind `maps`, and `jobs` for the progress of the engine's own jobs. Phases 2 to 4 can add a topic, as section 5 says.
- **A read that stays a command runs when a person asks.** Five reads stay commands although the legacy panel repeats them, such as the Traceback read behind the 3D view's trails. The topic table names each one with what the rebuild does in place of the repeat, so no screen polls. Bulk data, such as the calibration points, comes through a paged command, never through a topic. The topic `devices` keeps the legacy rule for a crowd (the manual, chapter 23): past 2,000 unnamed devices in the history, it holds each device that was heard in the last 15 minutes and each device that a person named, follows, pinned or linked. A view that lists the others loads them through a paged command.
- **A delta holds only what changed.** It lists upserts and removals by entity id, and a changed entity carries only its changed fields.
- **The rate.** The engine solves at the rate of the setting `presence_poll_interval_s`, 5s by default, because the legacy solver derives its stale-reading limit and its vote window from that interval. A faster tick is a later change with its own gate. The engine merges changes into one delta for each window and each client class: 250ms for the class `desktop`, and 1000ms for the class `wall`. Each stream has its own `seq`. Between two solver ticks, a delta carries what does not come from the solver: a new reading's signal and age, a job's progress, an edit from another client and a status number.
- **A stream is one topic for one class and one role.** The class is `desktop` or `wall`, and the client names it when it subscribes. The Atlas panel on a wall screen subscribes as `wall`, and so does each page that opens with `?kiosk=1` in its address. Each other page subscribes as `desktop`. The role is `administrator` or `member`, and the bridge sets it from the Home Assistant user, never from the client's word. A topic whose content is the same for both roles has one stream for each class. A topic with a parameter, such as `map:<id>`, has its streams for each value of the parameter.
- **The frame header lets the bridge route without decoding.** Each frame from the engine starts with a fixed binary header: the frame's kind, the stream's number and the `seq`, in network byte order. The payload follows as encoded bytes. The bridge reads the header, counts, and puts the payload's bytes into each client's event envelope with no decode and no new encode. So a stream holds no per-user data. A client asks for a signed map link by a command.
- **Who does what on a subscribe.** The bridge checks the access rule and sends the engine one `subscribe` frame for a stream that no client has open. The engine builds the snapshot, keeps the stream's ring of deltas, and sends frames. The bridge keeps, for each client, the last `seq` that it sent and the last that the client acknowledged. A later client of an open stream gets a snapshot that the bridge asks the engine for, and then the same deltas as the others.
- **A topic of bridge-owned data.** Some live data belongs to the bridge, such as the energy figures, the emergency test's status and a robot vacuum's map. The bridge serves a topic for such data by itself, through the same `padspan_ha/subscribe` command and the same envelope, with its own `seq` and a ring of the same bounds. The client sees one protocol, and it does not know which side serves a topic.
- **The access rule of `padspan_ha/subscribe`** comes from the legacy read commands that the topic replaces, and a topic never takes from a member what a legacy read gives a member. When those reads have one rule, the topic has that rule. When they differ, the topic has a stream for each role, and the member's stream holds only the fields of the reads that a member may call. A legacy read that needs an administrator only while `enhanced_security` is on follows that setting: the member's stream carries its fields while the setting is off. When the setting changes, the bridge sends a `resync` on each member's stream of such a topic. With the legacy setting `panels_admin_only` on, only an administrator may subscribe at all.
- **Flow control.** Home Assistant closes a client's connection when 4096 messages wait to send, and when more than 1024 wait for 10s (`homeassistant/components/websocket_api/const.py` and `http.py`). The client sends `padspan_ha/ack` once a second with the latest `seq` of each stream. The bridge counts the unacknowledged messages of each stream. The threshold is 3 times the stream's messages in one second: 12 for a `desktop` stream at 4 messages a second, and 3 for a `wall` stream. When a stream passes its threshold, the bridge stops sending deltas on it and marks it for a `resync`. The bridge also holds the sum over all streams of one connection under 100: at 100, it marks the stream with the most unacknowledged messages for a `resync`. The bridge sends the `resync` event at once, and the client answers with a new subscribe for that stream. A stalled client costs one snapshot for each stream, never a closed connection. A client that falls behind again within 30s of a `resync` waits 2s for its next snapshot. Each further time doubles the wait, up to 60s, and then the bridge closes that stream with a log line.
- **Resume.** The engine keeps, for each stream, a ring of its last deltas: 60s deep, and at most 256 deltas or 5MB. Each event carries the engine's epoch, a number that changes at each engine start. A client that reconnects asks with its last `seq` and its epoch. It gets the missed deltas when the ring still holds them, and a `resync` when it does not or when the epoch differs.
- **Hidden pages ask for nothing.** A page that is not visible unsubscribes, and it subscribes again, with a snapshot, when it shows. The stores live at module level, so a returning page shows its last state at once.
- **Commands.** Each command keeps the prefix `padspan_ha/` and its access rule. Of the 337 legacy commands, 175 always need an administrator, 72 need one only when `enhanced_security` is on, and 90 never need one. A command has one name. A command that acts keeps its legacy name, and the new client calls it by that name, so a script outside the panel and the client use the same command. A legacy read has one of three fates:
  - **A topic.** A read that a view repeats to show live state has no successor as a command. Its data comes through a topic of the engine or of the bridge. This holds for each read on a timer, such as the robot vacuum's map every 10s, so no screen polls.
  - **A command that stays.** A read that is a question with parameters, or a fetch on a person's act, keeps its legacy name and its access rule. `padspan_ha/forensics_query` with its two times is one. Such a read runs when a person asks, never on a timer.
  - **None.** A read that only a dropped view used goes with the view. A read that a tool in this repository calls follows the tool, which moves to the new client or goes.

  A command is `act` when any form of it can change stored data, a device or a Home Assistant object. A command that only returns data, or only subscribes, is `read`. A command that is new in the conversion takes a name in the legacy form, `padspan_ha/<thing>_<verb>`, with the word that the screen shows for the thing. Section 11 gives the decision behind this.
- **Versions.** The bridge's topic `build` carries the contract version, the build's version and the build's asset id. So a client finds a new build also while the engine is down. A client with another contract version or another asset id shows a banner that asks for a reload. The legacy build does the same for its asset id. A wall screen reloads itself by the legacy rules. It waits until 120s passed with no touch on the screen. It never reloads under a dialog, a drag or an edit, and a loop guard stops a reload that changes nothing.
- **Authentication.** Home Assistant's own websocket login covers each message. The engine opens no network port.

## 7. The engine

- **The process.** The bridge starts it with `asyncio.create_subprocess_exec`, with no shell, as `sys.executable -E run_engine.py`. It does not use `-I`, because isolated mode drops the user's site-packages folder, where Home Assistant installs a requirement on an install with no virtual environment. The child gets a short list of environment variables of its own, so it inherits no secret from Home Assistant's environment. The bridge passes its own `sys.path` as an argument, and the engine adds each entry that it lacks. So the engine finds numpy wherever Home Assistant put it, and the missing environment cannot hide a package folder. numpy is the engine's one compiled requirement, and the legacy manifest already requires it.
- **The transport.** Pipes. The bridge writes frames to the child's stdin and reads frames from its stdout. A frame is a 4-byte length in network byte order, then the header and the payload. The header has 16 bytes: the kind in 1 byte, 3 bytes of zero, the stream's number in 4 bytes and the `seq` in 8 bytes (`contract/frames.py`). The kinds 1 to 15 go from the bridge to the engine, and 17 to 31 go the other way. A command and its reply carry the request's number in the stream field. A frame is at most 16MB, and a snapshot above that pages. A frame that breaks this format stops the engine with exit code 2, and the bridge starts it again. The child exits when stdin ends, so no engine outlives a killed Home Assistant. The child's stdout carries frames only: the engine redirects `sys.stdout` to stderr at start, so a stray `print` cannot corrupt a frame.
- **One engine for one database.** The engine takes an exclusive lock on a lock file in its data folder. A second engine prints a clear message and exits with code 3.
- **The database opens at the engine's start, and the legacy data comes in at the first `init`.** The engine opens `padspan.db` in its data folder before its first frame, and it exits with code 4 when the file does not open as a database. The bridge's `init` message names Home Assistant's config folder. The engine then copies each legacy store into `pre-import`, imports each engine-owned store and the two folders by the rules of section 8, and keeps a report: the database's identifier, the result of its check, and the name of each file that it imported, that changed after its import, or that failed, with the reason (`storage/startup.py`). A second start imports nothing.
- **The engine speaks of itself.** The command `engine/info` returns the contract version, the epoch, the uptime, the counts of the frames that it could not use, the report on the stored data, and the names of the modules that it loaded. The bridge's diagnostics use it, and a test uses it to prove that a running engine loaded no Home Assistant module.
- **The watchdog.** The engine sends a heartbeat each second. The first heartbeat has 60s, because a cold import of numpy and the database's check come first. After it, the bridge restarts the engine after 5s of silence, with a wait of 1s, 2s, 4s and so on, up to 60s. After 5 failures in 10 minutes it stops and raises a repair issue. At stop and at unload, the bridge sends `shutdown`, waits 10s, terminates, and kills after 5s more.
- **A slow engine never slows Home Assistant's start.** The integration's setup returns before the engine is ready. At a later engine restart, the bridge holds each entity's last state for a grace time of 30s, so a short restart writes no state change and fires no automation.
- **Resource bounds.** The engine runs at a lower priority. It bounds its ingest queue, drops the oldest unidentified advertisements first, and counts each drop in `status`. The switch `Low-memory mode` stays, with the caps that the manual gives it: with the switch on, the engine holds the unidentified devices to those caps. Apart from the switch, the engine reads its own memory every 10s, and above a soft limit it sheds the oldest unidentified devices. Phase 2 sets that limit from the benchmark, as a share of the machine's memory. The benchmark feeds the engine the first load of section 13's fake feed, with no bridge, and it records the machine beside each result.
- **CPU Mode.** The legacy setting `cpu_mode` chooses where the room work runs: `Shared` on Home Assistant's loop, `Single core` on one background worker, and `Dedicated core` on a worker pinned to a core of its own. In the conversion the room work never runs on Home Assistant's loop. The owner decided that the setting and each stored value stay. `Dedicated core` pins the engine process to a core of its own, where the platform can. `Shared` and `Single core` both run the engine unpinned, and the card says so.
- **Ingest.** The bridge collects the advertisement callbacks and sends one batch frame each 100ms. A record is a compact tuple: address, source, signal strength and time. It carries the name and the payload data only when they changed.
- **Which addresses the bridge follows.** All of them, as the legacy build does. The conversion may cost less, and it may not discover less. Home Assistant's general callback, `bluetooth.async_register_callback`, reports each new address with its first advertisement. The bridge then follows that address with `bluetooth.async_register_advertisement_callback`, which fires for each advertisement from each receiver. It drops the subscription when the address leaves Home Assistant's Bluetooth cache.
- **Start.** After a start, the bridge reads each receiver's own list of heard devices through `bluetooth.async_scanner_devices_by_address` and `bluetooth.async_discovered_service_info`, and the stream feeds the engine from then on. Below Home Assistant 2026.10, which has no per-address callback, the bridge keeps the legacy read of each receiver's list as the feed. The engine takes the same batches from either feed. The workflow suite runs the fallback feed on Home Assistant 2024.8 and on the last release below 2026.10.
- **A known gap in the stream.** habluetooth drops some Apple advertisements before they reach a per-address callback, and the legacy build types devices from such packets. So the bridge keeps a slow read of each receiver's list, every 30s, to carry those device-type facts. That read carries no signal reading.
- **The reseed stays, with its two settings.** `ble_reseed_interval_s` and `aggressive_ble_reseed` keep their meaning: the bridge reads each receiver's own list at that interval, beside the stream, and takes the signal readings from it.
  - **Why the legacy build has it.** The manual's chapter 5 says that, since Home Assistant 2026.4, repeat readings from passive receivers can be held back, and that PadSpan fetches them again on a timer. A passive receiver is one that only listens, such as a Shelly.
  - **Why the stream may not need it.** In habluetooth 7.2.1, the manager calls the per-address callbacks before it skips an advertisement whose data did not change. Its own comment says that per-address subscribers see every advertisement. Nobody has measured that on a passive receiver.
  - **The owner's decision.** An upgraded home keeps its stored interval. An upgraded home that never stored one keeps 5s, as it runs today. A new install starts at 0, which turns the reseed off, and this default is a departure from the legacy default of 5s. The range becomes 0 to 60, where the legacy range is 1 to 60.
  - **The edge cases.** `aggressive_ble_reseed` still holds the interval at 5s or less, so it turns the reseed on at 5s in a home whose interval is 0. On the fallback feed, the read of each receiver's list is the feed itself, so an interval of 0 counts as 5s there. The Settings card keeps its text for a home that needs the reseed.
- **Jobs.** A heavy job, such as a model fit or the geometry work of a plan import, runs in a process of its own that the engine starts. A job reports progress as events, and the engine can cancel it.
- **The engine makes no network call.** A feature that needs the network stays in the bridge, and the engine gets its result. The bridge sends the time zone, the unit system, the location and the language in the first frame, and again when Home Assistant changes them.
- **Logs and numbers.** The engine logs to stderr, and the bridge passes the lines to Home Assistant's logger. `status` carries the tick time, the ingest queue depth, the advertisements a second by receiver, the drops, the memory and the database size.

## 8. Storage, backup and import

- **SQLite in WAL mode,** one file in `<config>/padspan_ha/`, the folder that the legacy build already uses for its map images. One writer connection runs in its own thread. A reader holds a transaction for at most 1s and pages a long result. On a network filesystem, where WAL does not work, the engine uses the rollback journal and the bridge raises a repair issue.
- **One schema, written once.** Phase 1 designs the final schema. Data that the engine queries or changes in parts gets tables, such as the calibration points, the devices and the histories. A small store that is always read whole stays one JSON row. The importer writes each store into its final form in one step, so no store is imported twice. Each collection of a larger store, such as the calibration points, is a table with one row for each entity: its key, its place in the list, its whole document as JSON, and a column for each field that the engine queries (`storage/entity_tables.py`). The document is the one source of an entity's data, so a field that the schema does not know is never lost. The rest of such a store is one JSON row, which also records how each collection was keyed, so the store comes back exactly.
- **Choices and state are separate.** The legacy settings store holds 276 keys with a default. The save command accepts 220 of them and refuses 56, and it accepts 28 more keys that have no default. Those 304 keys are the ones that Phase 1's owner table covers. The table also takes each settings key that the parity list names in a detail that starts with `not in the inventories`, such as `bright_import_done`. `tools/conversion/tables/settings.json` is that table, with 312 keys: 229 belong to the engine and 83 to the bridge. So the conversion keeps a table of a person's choices, each with a default, and a table of the product's own state, such as migration stamps and the flags for cards that a person closed. The importer puts each stored key into one of the two. The licence keys are the exception: the legacy build keeps them in the settings file, and the bridge takes them into its own store, because the licence belongs to the bridge (section 4).
- **Home Assistant's backup carries the database.** Home Assistant's native backup archives the whole config folder. A copy of a WAL database in use can be torn, so the bridge implements Home Assistant's backup platform: before a backup, the engine writes a fresh snapshot. The hook never raises, because a failing hook fails the whole backup: on a timeout it logs a warning and returns.
- **Automatic snapshots.** When the database changed, the engine writes a compressed snapshot every 30 minutes and after each import, with `VACUUM INTO` on a read connection. It keeps the newest 12, one for each day of the last 7 days, and one for each week of the last 4 weeks. The snapshots together stay under 10% of the disk's free space, and under 1GB.
- **A readable copy of what people author.** Once a day, the engine writes the maps, rooms, walls, pins, labels and settings as JSON in the legacy store format. The copy leaves out the licence key.
- **The check at start, and the recovery.** At each start the engine checks the database. When the check fails, it keeps the bad file under another name, restores the newest snapshot that passes, and the bridge raises a repair issue. A new administrator action, `padspan_ha.restore_snapshot`, restores a snapshot by name.
- **After a restore of a Home Assistant backup,** the copied database and its log can disagree and still pass the check. So the engine detects a restore: the database's identifier differs from the one in its own record, or its last write is older than the newest snapshot beside it. It then takes the snapshot that the backup hook wrote for that backup, and not the copied live file. Where the hook did not run for that backup, the engine takes the newest automatic snapshot that passes the check, which is at most 30 minutes older than the backup.
- **The importer is engine code, and it never changes an original file.** The bridge gives the engine the path of Home Assistant's config folder. The engine reads each legacy store file as bytes, hashes it, parses the JSON, checks the store's version, and maps the store's `data` object into its final tables. It runs no legacy code: each default and each rule that a legacy load function applies moves into the importer's own mapping, with a unit test for each store. So Phase 1 writes and tests the importer with no bridge, on store files in a temporary folder. The engine keeps a table of imports: the file's path, its hash, its size, the time and the result. At each start:
  - No row for a file: import it and record its hash.
  - A row with the same hash: do nothing. A restart never puts an old file over the database.
  - A row with another hash: ignore the file, warn once, and show a repair issue. A new administrator action, `padspan_ha.import_original_file`, imports such a file on request, and shows what differs first.
  - The database is lost and the files exist: import them again.
- **The importer accepts the store versions that the legacy build writes.** It carries no older repair. A person on an older version starts the legacy build once before the upgrade. A file of an older version gets a repair issue that says so. The importer ignores the legacy build's set-aside files, `padspan_ha.<name>.unreadable.<time>`.
- **What `export` proves.** The round-trip test imports a store file and exports it again, and compares the exported `data` object with the file's `data` object, as parsed JSON. Equal has this meaning:
  - Each key of the file is in the export with an equal value.
  - The export can hold more than the file, and a value can differ, only where a legacy load function adds a default or changes a value's form. A list names each such key with the legacy function that does it.
  - A key that the legacy build writes and the conversion does not carry is on a second list with its reason.
  - The test fails on a difference that neither list holds.
  - The two lists are `LOAD_CHANGES` and `NOT_CARRIED` in `storage/importer.py`. Both are empty after Phase 1, because each mapper keeps a store's whole document.
  - For `padspan_ha.settings`, the test in Phase 1 covers the engine-owned keys, and the bridge's test in Phase 3 covers the bridge-owned keys.
  - The check on private data covers each store that the installation has, and its output names each store that the installation lacks.
- **Data that is not a store file.** Each folder below gets the rule beside it:

| Data | Where the legacy build keeps it | Rule |
|---|---|---|
| Map pictures | `<config>/padspan_ha/maps` | Stay as files in place. The database holds their names |
| The model library for Live Aboard | `<config>/padspan_ha/models`, served at `/padspan_ha_models` | Stays as files in place |
| WLED device backups | `<config>/padspan_ha/wled_backups` | Stay as files, with the bridge |
| Capture sessions | A folder under `.storage` | The import copies them into the database folder as files, and the originals stay. They stay out of PadSpan's own backups, as today, because a capture holds real addresses and names |
| The robot vacuum's Beacon program records | A folder under `.storage` | Stay as files, with the bridge |
| Traceback segments | A folder under `.storage` | Become tables with retention. The older store `padspan_ha.traceback` is not imported: the legacy build moves it into these segments at its start |

- **PadSpan's own Backup and Restore.** The legacy build keeps its own backups in one store file, with copies of the stores and the pictures, restores by ticked parts with merge rules, and makes an automatic backup before a risky change (the manual, chapter 22). In the conversion the bridge runs a backup. It asks the engine for a snapshot of the ticked parts, with the pictures, and it adds a copy of each bridge store that a legacy backup holds: the settings with the licence key, what PadSpan remembers about each WLED device, and the robot vacuum's link. The backups live in the database folder. The bridge keeps the 3 newest backups that a person made and the 3 newest automatic ones, as the legacy build does. A restore copies the ticked parts back by the legacy merge rules, each part to the side that owns it. A backup in the legacy file still restores: its parts go through the importer's mapping. The automatic backup before a risky change stays.
- **Factory Reset.** The bridge runs it. The engine empties its tables, its automatic snapshots and PadSpan's own backups, and the bridge empties its stores. Both follow the legacy list of what a reset erases and keeps: the licence key, a tester sign-up, the furniture that the home shared and Vacation Mode's learned routine stay. A reset also removes the legacy store files and the `pre-import` copy, because a person who resets asks for that data to go. It is the one act of the conversion that removes them. The engine records the reset in the table of imports, so the importer never brings old data back after it.
- **The bridge's part of the import.** Phase 3 writes it: the bridge takes the licence keys and each bridge-owned settings key from the legacy settings file into its own store, with a unit test on a synthetic settings file.
- **The import from PadSpan Bright** stays as a feature: it reads Bright's files and writes through the same mapping.
- **Stores that stay with the bridge.** A bridge feature that needs Home Assistant objects keeps its small store in Home Assistant's `Store`: the licence, the usage counters, Tell a person's messages, the vacation log, the WLED looks, the emergency test, the robot vacuum's stores and the performance runs. The table `tools/conversion/tables/stores.json` gives each of the 43 names of section 3 its owner, by the rule of section 4. 22 belong to the engine and 18 to the bridge. The settings store is split, and two names are no data that the importer takes: a notification's ID, and the older Traceback store. The bridge also keeps the alert settings of Follow, the energy samples, the AI read count, the plan AI's sessions and the makers that the maker lookup kept, because each one serves a feature that acts on Home Assistant or calls the network. The table also takes the 9 other names of section 3: the 3 folders, the 5 names that another helper holds, and the notification title. Some stores take a device's ID into their name, such as `padspan_ha.vacuum.<id>`. The parity list names each of those in a detail that starts with `not in the inventories`, and the table takes each one too.
- **The way back** is to restore the Home Assistant backup from before the update. The original files also stay untouched, so the legacy build can start on them with the data from the day of the update. The engine's `export` command writes one store in the legacy format.

## 9. The bridge

- **Entities.** The five platforms keep each unique ID, so each entity ID, its history and each automation stay. One subscription to the engine feeds all entities. An entity writes its state only when its state or its attributes changed.
- **Actions.** The 12 actions keep their names and fields, and two are new: `padspan_ha.restore_snapshot` and `padspan_ha.import_original_file`. An action whose work is the bridge's stays in the bridge whole: `wled_on`, `wled_off`, `reload_screens`, `announce` and `restart` act on Home Assistant objects. An action whose work is the engine's calls an engine command with a timeout of 5s, and it fails soft with a clear message when the engine is down. `padspan_ha.import_original_file` shows what differs on a card in Settings before a person confirms, and the action alone returns the difference as its response.
- **Features that need Home Assistant objects** stay bridge modules: lights follow, WLED, the robot vacuum, vacation mode, energy, alarms and the emergency test. They read engine events in place of their own polls.
- **What happens to a legacy file that imports Home Assistant.** Such a file is the bridge's raw material, and Phase 3 does not write it again from nothing. Where the file only acts on Home Assistant objects, Phase 3 keeps it and changes two things: its input becomes engine events, and its data access follows the store's owner. Where the file mixes computing with acting, the computing moves to the engine in Phase 2 and the rest stays. A file that only served the legacy poll or the legacy panel goes.
- **Each feature that calls the developer's servers stays:** the licence key's activation and its homes, the usage report, with the Showcase preset values that it carries, the tester sign-up, the Pro invite and the sale cards, the shared furniture catalog, Install Base and the update notice. The parity inventory lists each module that reaches the network, and that list is the full set. Each call stays in the bridge. The Pro gates and the add-on gates work as they do in the legacy build.
- **Panels.** The two panels register as today, and the new client serves both.
- **Hooks that stay as they are:** the config flow with its single entry, the intents for Assist, the blueprints, the diagnostics download, and the device and entity identity.
- **Two hooks are new:** the backup platform and the engine's part in the diagnostics. The legacy build already raises one repair issue, for a save that it could not confirm (`safe_store.py`). That issue stays for each store that stays a `Store` file. A failed commit to the database raises a repair issue of the engine. The conversion also adds repair issues for an engine that does not start, for the import and for a database that fails its check.
- **With the engine down,** the bridge keeps working: entities go `unavailable` after the grace time, the actions fail soft, and a repair issue names the cause.
- **The validation library.** Current Home Assistant validates with `probatio` and aliases `voluptuous` to it, and Home Assistant 2024.8 has no `probatio`. So the bridge imports one small module that picks the library, and no other bridge file imports either one.
- **The usage counters' save timer ends at unload.** The legacy build leaves it scheduled, and its own test holds that as an expected failure.

## 10. The client

- **The stack.** TypeScript in strict mode, Svelte 5 with runes, and Vite. One entry defines the custom element `padspan-app`. Home Assistant sets the properties `hass`, `narrow`, `route` and `panel` on a panel element, and the component declares all four. The client holds a narrow adapter in place of `hass` as a whole: it keeps the connection, the service call, the user, the locale, the themes, and a slice of state for only the entities that open views name. A new `hass` assignment that changes no slice renders nothing.
- **Portable by design.** The client's logic lives in plain TypeScript modules that import no `svelte` module: the stream client, the stores, the adapter, the contract types, the geometry and the formatting. A Svelte component binds these modules to the DOM and holds no business rule. A test fails when a module outside `components/` imports `svelte`. So a later port to plain JavaScript replaces the components, and the rest stays. The repository's contribution rules ask for plain JavaScript, and this is the route to it if the developer asks.
- **The data layer.** A store for each topic holds its entities by id. A burst of deltas applies in one batch for each animation frame. Each component reads the entities that it shows, so one changed field changes one text node or one attribute.
- **No `innerHTML` and no `{@html}`,** with one exception: a single component that sanitizes help text. A lint rule and a test hold it.
- **The views.** Each view is a lazy chunk, keyed by a route. A route takes the screen's word, and a table maps each legacy `?view=` address to its route, so no bookmark and no wall screen breaks. Four legacy view ids differ from their screen title: `purelive` is Live Tracker, `maps` is Mapping, `wifi` is Wi-Fi coverage, and `installbase` is Install Base. The two hidden views that the conversion does not build still have a row in the table: `?view=events` opens Manage → History → Session Events (the tab's name in `views/history.js`), which shows the same session log, and `?view=debug` opens Diagnostics, which holds the state report. The client also keeps each other address parameter that the README and the manual give, with its legacy meaning: `?room=`, `?follow=`, `?kiosk=1`, `?light=`, the wall screen's size parameters and the others. The parity inventory lists each one.
- **The client harness** is the built client on a fixture server. Phase 4 writes the fixture server first. It speaks the contract's client messages from fixture files, and the contract's types check each file. The fixtures stay as test data.
- **The shared kit** is the set of components that more than one view uses: the data table with its two-click sort, the live age text, the question dialog, the card, the tab bar, the map canvas with pan and zoom, and the form controls. Phase 4 writes it before the first view.
- **Browser storage.** The legacy panel keeps 44 keys in the browser by the inventory's count, such as the wall screen's identity. The parity list names more in details that start with `not in the inventories`, such as `padspan_robot_last`. The client reads each legacy key under its legacy name, so a wall screen keeps its name and a browser keeps its choices at the upgrade. A key that a dropped feature used is the only kind that goes.
- **Themes, modes and languages.** The client carries each theme of the legacy build, the modes Basic, Advanced and Development, and the catalogs for `de`, `fr` and `nl`.
- **The build stamp and the cache.** The legacy build stamps a release in `build_info.py` and in `panel.js`, and it hashes the panel's files into an asset id that the panel's address carries (`docs/06_UI_CACHE_BUSTING.md`). The conversion keeps the stamp in `build_info.py` and the asset id in the entry's address. Vite gives each lazy chunk a name with its content hash, so a browser never mixes two builds. `scripts/release.py` is upstream's release tool, and this repository publishes no release. Phase 5 changes the script and its tests to the new layout, so that the developer can release from the result. Phase 4 changes `THIRD_PARTY_NOTICES.md`: it gains Svelte and each bundled package, and it loses Preact and htm.
- **Live Aboard** is 35 files and 36,123 lines. Its scene graph updates from deltas and is never built again from nothing. three.js stays at r170 and pdf.js stays at its version through the conversion, because parity needs no upgrade and an upgrade adds a second cause for each visual difference.
- **The Atlas renderer** is 7,268 lines of SVG string building in the legacy build. It becomes a scene model in a framework-free module, drawn by keyed components, so a change to one light changes one node.
- **Preact** is in the legacy panel's `lib/` folder, and the Live Tracker uses it (`THIRD_PARTY_NOTICES.md`). The conversion does not carry it.
- **Theme and skins.** Each colour comes from a design token. Both skins stay, `2025` and `classic`, by the setting `ui_skin`. A skin is one set of token values and its own layout rules.
- **Text.** Each text gets a stable key, and English gets a catalog of its own. The legacy build uses the English text as the key, so a corrected word orphans its `de`, `fr` and `nl` entries. One script writes the new keys into the catalog files, so no translation is lost.
- **Accessibility** is no worse than in the legacy build, by an automated check on both.
- **Budgets:** one change replaces at most 3 DOM nodes, and the main thread has no task above 50ms with 100 devices and every stream of a view at its full rate, which is 4 deltas a second for each `desktop` stream.
- **Browsers.** Svelte 5 needs Chrome or Edge 96, Firefox 95 or Safari 15.2, or newer, by Svelte's own support table. The build target is that floor.
- **PadSpan Bright.** Upstream generates a second product, PadSpan Bright, from the legacy panel's source with `scripts/bright_build.py`. By its own header, the script copies the tree and changes four strings, two folder names and one stamp. The owner decided that the conversion leaves that generator in the tree and does not support it. The conversion changes the files that hold those strings, so the script needs a change before it works on the new layout, and that change is work for the developer after the conversion.

## 11. Parity

**The rule.** The conversion gives each feature that works in the legacy build. A feature that the legacy build claims and that does not work gets no build, unless the owner decides to build it with a fix. A feature leaves the list only by the owner's decision.

**The inventories.** `tools/parity/inventory.py` reads the source, imports nothing from the integration, and lists each websocket command with the files that call it, each setting, each stored key, each `config.path` use, each HTTP view, each served folder, each panel, each browser storage key, each view address and each module that reaches the network. It takes the entities, services, events, settings, menu and commands from `scripts/build_manual_reference.py`, so the inventories and the manual's tables never disagree. `tests/test_parity_inventory.py` holds its tests.

**The parity list.** Readers went through every source file of the integration and the panel, with the user manual beside it. They wrote one row for each feature that a person can see or use. The list holds 735 rows, with 4,656 finer details as the build's checklist. The owner's generator runs a check each time it writes the list, and that check proves two things. A row names each of the 337 commands, the 304 settings, the 34 stored keys in a `Store` call and the 12 actions. And each source file has a row.

**Where the list is.** The folder `tools/parity/list/` holds it: one JSON file for each area, and the index `parity-list.md`. The index also describes each field of a row: its ID, its feature, its status, its phase, its details and the names of what it uses. The evidence behind each status stays with the owner, because part of it comes from a private installation. So the status of a row is the owner's statement, and a reader who doubts one reads the row's files.

**How a detail counts as done.** Phase 1 adds the file `tools/parity/done.json` and its check. For each row ID, the file gives each finished detail by its number and its text, with the test that proves it. The first detail of a row is number 1. A detail that is a label or a reader's note takes a line that says why no test applies. A detail that describes a legacy mechanism which this plan replaces takes a line that names the section or the decision that replaces it. The issue that asks for a gate lists each detail of those two kinds, for the owner's word. The check fails when a test does not exist, and when a text is not the text of that detail in the list. A row stays open while it has an unfinished detail.

**The map from a row to its place.** A row gives no side, no topic and no screen. So Phase 1 adds the file `tools/parity/map.json`. For each row ID, it gives three things:
- The side or the sides that carry the row: the engine, the bridge or the client.
- The row's topics: the topic of each legacy read of the row that becomes a topic. 152 rows have one or more.
- The row's screen, or its view outside the menu.

The Phase 4 gate reads a view's rows from that file.

| Area | Features |
|---|---|
| The Atlas, the wall screens and the robot vacuum | 138 |
| Live Aboard and Furnish | 107 |
| Settings and administration | 99 |
| Mapping | 93 |
| Home Assistant: entities, actions, events and alerts | 83 |
| The Diagnose and Internals screens | 80 |
| Presence: the live views and the panel's shell | 70 |
| Calibration | 65 |

**How a row counts as working.** A test runs the feature's own code, or a reader read its whole path from the screen's control to the code that does the work. A paid key is no obstacle. A device or an outside service can be a fake in the test. By that rule 719 rows work, 9 do not, and 7 cannot be shown from the repository.

**The 9 features that do not work, each checked in the code:**

| Feature | What the code shows | Decision |
|---|---|---|
| Settings switch `Remind me to update calibration when needed for accuracy` | The switch stores a value, and no timer or notification acts on it. The button `Check Now` on the same card runs the calibration check and works | The switch is not built. `Check Now` is built |
| Manage, Data: `Reset room color settings` | The button sends an empty list of rooms, so no colour changes, and the panel says that it cleared them | Built, and fixed: the button clears each room's own colour, as its text says |
| HA Tags Integration card: the list of tag IDs | The card shows an ID from the followed address, and the event sends an ID from the object's key | Built, and fixed: the card shows the ID that the event sends |
| `Remove everything in Live Aboard` | No screen sends the whole clear. `Remove all furniture` works | Not built |
| Settings, AI: `Ask your voice assistant where someone is` | Marked as coming soon, with a disabled checkbox | Not built |
| A sub-zone from a Live Aboard furniture piece | The command `padspan_ha/subzone_from_piece` has no caller in the panel, and its handler is complete | Built as a command with no screen. It acts, so it keeps its legacy name (D9) |
| The Events view and the Debug view | Each opens only by a typed address. Manage → History → Session Events shows the same log, and Diagnostics holds the state report | Not built. Each address opens its successor (section 10) |
| Forget one device's lost and found record | The command `padspan_ha/lost_and_found_forget` has no caller in the panel, and its handler is complete | Built as a command with no screen. It acts, so it keeps its legacy name (D9) |
| A language choice for one browser | The panel reads a browser storage key that nothing writes | Not built |

**The 7 features that cannot be shown from the repository** move as the legacy code has them, with no promise that they work: a wall screen's Wake Lock, night dimming on a Fully Kiosk tablet, three robot vacuum makes that the manual calls not yet tried, NFC tap-to-identify, phone auto-link on an NFC scan, the three blueprints, and the import from ESPresense Companion.

**Design decisions, where exact parity with the legacy design was in question:**

| ID | Area | Decision |
|---|---|---|
| D1 | Who may change the home's shared setup | Parity. The legacy build already turns `enhanced_security` on for a new install and keeps an older home's stored value. With it on, each of the 72 commands that change the shared setup needs an administrator. A person can still switch it off |
| D2 | The settings that bound polling | `ble_reseed_interval_s` and `aggressive_ble_reseed` stay (section 7). One departure: a new install starts with the interval at 0, where the legacy default is 5s. An upgraded home keeps its value, or 5s when it never stored one. `optimize_for_scale` leaves the Settings screen, because the stream does what it switches on, and the importer keeps its value. Rows P0103, P0575, P0578, P0610, P0657 and P0734 name these settings |
| D3 | The key of a translated text | Stable keys and an English catalog |
| D4 | Colours | Each colour comes from a token. The legacy build mixes inline colours with its role tokens |
| D5 | Skins | Both skins stay (rows P0607, P0614 and P0648) |
| D6 | Features that call the developer's servers | Each one stays |
| D7 | The usage counters' save timer | It ends at unload |
| D8 | One-time repairs inside the start-up | The importer accepts the store versions that the legacy build writes, and carries no older repair |
| D9 | The legacy command names | A legacy read that showed live state becomes a topic, a read that is a question with parameters stays a command with its legacy name, and a read of a dropped view goes (section 6). A command that acts keeps its legacy name, also one that no screen calls. Phase 1 sorts each of the 337 commands into `read` or `act`. Upstream's manual says that the commands are no stable public interface (appendix D), and the owner still chose to keep each acting command, so that no automation outside the panel breaks |
| D10 | One subscription for each heard address | Parity: the bridge follows each address |
| D11 | Internal state in the settings store | Choices and state get separate tables, and the upgrade from each stored settings file is part of the design |
| D12 | The setting CPU Mode | The setting and each stored value stay. `Dedicated core` pins the engine process to a core of its own, and the two other values run the engine unpinned (section 7). Rows P0597 and P0655 name the setting |

**A design decision never rests on one finding.** A decision that changes, hides or removes a setting, a command or a stored key cites each parity row that names it, and the row's details decide. The rule exists because two early decisions read a defaults table and missed what the code does with the value. D2, D5 and D12 name their rows in the table above. Each row that D2 or D12 changes carries the decision in its `decision` field, and D5 changes no row. D9 and D11 change many commands and keys, so they cite them through Phase 1's command table and its settings table.

**No decision is open with the owner.**

## 12. The phases and their gates

The phases follow the layers, and the parts meet only in Phase 5. A phase starts when the previous gate passed and the owner said to go on. The owner gave that word for every phase in advance: the work goes on from one phase to the next where a step needs nothing from the owner. A check or an approval that needs the owner stays open in the gate's record, and the other work does not wait for it. The first install on an instance stays the owner's act.

**What a gate holds.** The gates of Phases 1 to 4 hold only checks that stay true to the end: the unit tests of the code that the phase wrote, the replay tests for the solver, the contract check and the static checks. No such gate starts Home Assistant, a browser or a second part.

| Phase | Work | Gate |
|---|---|---|
| 0. Preparation | The cleanup of upstream's release (section 3). The parity inventories and the parity list, the design decisions, the performance targets, this plan | The owner's review of the list and each decision. Passed |
| 1. Contract and engine core | In this order. The three tables that the design rests on: the owner of each of the 34 stores and of each of the 304 settings keys, the `read` or `act` class of each of the 337 commands with the fate of each read, and the inventory of the Home Assistant inputs that engine-bound code reads. The progress file `tools/parity/done.json` with its check, and the map `tools/parity/map.json`. The synthetic store files of section 13. The contract's fixed part: the envelope, the frame header, the stream rules and the input messages, with the generated schema and types. The engine's process: start, heartbeat, stop, the frame codec and the lock. The final storage schema, and the importer for each engine-owned store. The pure modules move into `padspan_engine/` with their unit tests. A closure check picks them: a module moves when it imports no `homeassistant` module, directly or through a module that it imports, and takes no `hass` object as a parameter | The moved modules' unit tests pass. The engine starts, restarts and stops under a fake parent in a unit test. For each engine-owned store, the import of a store file and then the `export` gives a `data` object equal to the file's, both for a synthetic file in the repository and for a private copy of a real installation's file. Ten restarts and a second import leave the database unchanged. The engine imports no `homeassistant` |
| 2. The engine, complete | Everything that computes or owns data: ingest, the solver, the events, calibration, mapping, the models, the jobs, the settings schema, the histories, the snapshots, and a handler for each engine command and each topic | Each module has unit tests. The engine reproduces the reference records of section 13: each poll's rooms, positions, events and state, for the same advertisement script, with each position within 1mm. The tick's 99th percentile stays under 200ms in the benchmark, on the reference machine that Phase 2's first step names and the owner approves. Each parity row that `map.json` gives to the engine alone is closed |
| 3. The bridge | The engine's supervision, the Bluetooth feed and its fallback, the five entity platforms, the 12 actions and the two new ones, the command relay with its access rules, the stream relay with flow control, the backup platform, the repair issues, and each feature that needs Home Assistant objects | Unit tests with a fake engine and plain fakes for Home Assistant's objects. Each of the 12 legacy actions in `services.yaml` equals its legacy entry. Each entity's unique ID equals the pattern in the entity table of this repository's manual (`docs/manual/14-home-assistant-reference.md`), which a script writes from the legacy code. No bridge module imports numpy or computes a position, by an import-boundary check. hassfest passes. Each parity row that `map.json` gives to the bridge alone, or to the engine and the bridge, is closed |
| 4. The client | The fixture server, the shell, the stream layer, the stores and the shared kit. Then each of the 25 screens of the manual's appendix B, and each view outside that list: Diagnostics, the Atlas panel with the wall display, and Live Aboard. The order: Health, QA and Diagnostics. The Overview and Calibration → Beacon Tune. The presence screens: Live Tracker, Follow, Devices, Receivers, Rooms, Occupancy, Bluetooth, Presence, Monitor and Sandbox. Setup, Calibration and Mapping. The Atlas and the wall display. Live Aboard in three parts: the scene, the edit tools, the model libraries. Settings and Manage. Traceback, Forensics and Guests. Energy, Wi-Fi coverage and the other features on Home Assistant objects. Last Training, Install Base, the wizards, the usage report and the licence screens | The type check, the lint and `svelte-check` pass. Each store, each stream rule and each component has unit tests. A view is done when each parity row of the view has a component that shows it and a unit test for its states, and each of the row's details is ticked. Each legacy `?view=` address has a route |
| 5. Integration and validation | The three parts run together for the first time, on disposable targets only. This phase finds what does not mesh and fixes it. It writes the workflow suite and the UI suite, and it runs every comparison with the legacy build | Section 13 |
| 6. Acceptance | The owner runs this phase. The first install on real instances: a test instance first, then a house. The owner sends each fault as an issue with no address and no name in it, and the team fixes it. A restore of the Home Assistant backup from before the install is the way back | On the house, for 14 days after the install: the engine does not restart for a fault. The engine records its own input there for one day, as the advertisement script of section 13, and the reference harness at the starting commit, started from a copy of that day's stores, gives the same rooms and events for that script, by the comparison table of section 13. The entities keep their unique IDs, by a list of the entity registry from before the install |

**What a gate needs from the owner.** Each gate ends with the owner's word, and the word has one form: the owner's commit that writes `Passed` into the table above. The team asks for it with an issue that names the phase and holds the output of each check of the gate. An approval inside a phase takes the same route: the team commits the file, such as the comparison table, the measuring procedure or `e2e/visual-differences.md`, and opens an issue, and the owner's answer on the issue approves it.

**The checks on private data.** Three gates hold a check on the private copy of a real installation's data: the round trip in Phase 1, the upgrade tests in Phase 5, and all of Phase 6. Those checks run on the owner's machine, and every other check runs from this repository alone.
- The environment variable `PADSPAN_PRIVATE_DATA` names the folder. It holds a copy of a config folder's `.storage` and `padspan_ha` folders, as Home Assistant keeps them.
- A test on private data prints no value. A failure names the store, the path of the key inside it and the kind of difference, such as a missing key or another type. So the owner can send a failure to the team as it is. `storage/compare.py` writes each such line: `[]` stands for each item of a list, and `{}` for each key that is data, such as a room name or an address.
- The Phase 1 check is `tests/engine/test_private_data.py`. With the variable set, `python -m pytest tests/engine/test_private_data.py -s` imports the copy into a database in a temporary folder, compares each engine-owned store with its export, counts the frames of each Traceback segment, imports a second time, and proves that no file of the copy changed. Without the variable, the test skips itself.
- The team reproduces such a failure with a synthetic store file that has the same shape, and that file joins the repository's fixtures.

**The documentation belongs to Phase 5.** The manual's reference tables come from the code: `scripts/build_manual_reference.py` writes them, and `tests/test_manual_reference.py` fails when a table differs from the code. The generator reads legacy modules and `panel.js`, so the test stops with the first phase that deletes one of them. Phase 5 does three things:
- It moves the generator to the contract and the new bridge, generates each table again, and brings the test back. The Phase 5 gate holds that test.
- It rewrites each chapter whose content the conversion changes: install and update (chapter 3), backup and restore (chapter 22), performance and small machines (chapter 23), the developer's appendix (appendix D), and the developer notes in `docs/` on the architecture, the websocket API, the data model and the tests. A note that is only a placeholder today gets its text then.
- It gives the German manual in `docs/manual/de/` the same changes.

**Why the layers, and what it costs.** A feature-by-feature order would need a working bridge and a working client for each slice, and glue that the next slice changes. The layer order writes each part once. Its cost is that a mismatch between two parts shows only in Phase 5. Three things bound that cost: one contract with generated types on both sides, the replay tests that prove the solver in Phase 2 with no bridge, and a Phase 5 that ends only when its gate passes.

## 13. Tests

| Layer | What it proves | When |
|---|---|---|
| Engine unit tests | One rule for each module, with the tests that the pure legacy modules already have | Phases 1 and 2 |
| Engine replay tests | Each reference script, fed through the engine, gives the records of the code at the starting commit | Phase 2 |
| Property tests | Geometry never gives a non-finite or an out-of-range value | Phase 2 |
| Benchmarks with limits | The tick's time, the engine's memory and the batch cost | Phase 2 |
| Contract tests | The generated schema and types equal the classes. A message that changes on one side fails the other side's build | Phase 1 on |
| Bridge unit tests | Each bridge module against a fake engine | Phase 3 |
| Client unit tests | Each store, each stream rule and each component's states | Phase 4 |
| Static checks | `black`, `isort`, a linter and a type checker for the engine, eslint and `svelte-check` for the client, and hassfest from Phase 3 on | Each phase |
| Workflow suite, `tests_ha/` | The legacy suite on a real Home Assistant core, moved to the new parts, with the engine running as a child | Phase 5 |
| UI suite, `e2e/` | Each control on the screen does what its name says, at the screen and at the server's end | Phase 5 |
| Visual comparison | Legacy against new, from one fixture, at three sizes and in both skins | Phase 5 |
| Upgrade tests | From each synthetic store file, and from a private copy of a real installation's stores, the new version keeps each unique ID, each setting's meaning and each action | Phase 5 |

**Where the test data comes from.** Real data never enters the repository, because a store and a capture hold real addresses, names and room names.
- **The reference records** are the oracle for the engine. The legacy suite already holds the harness: `tests/golden_poll.py` runs the legacy Bluetooth feed and one real coordinator poll every 5s on a simulated clock. It covers synthetic walks and a synthetic house with two floors and nine devices, and it records everything that each poll returned and the state between polls. `tests/golden_tools.py` compares such records across machines. At the start of Phase 2, a worktree at the starting commit runs that harness under the legacy suite's stand-ins for Home Assistant, and writes each advertisement script and each record as files in `tests/engine/reference/`. The engine's replay test feeds the same script through the engine's ingest and compares each poll. So the reference covers the ingest, the solver, the events and the state, and it needs no Home Assistant.
- **An advertisement script** is a file of JSON lines, one line for each record of the contract's ingest batch: the time, the address, the source, the signal strength, and the name and the payload data when they change. Phase 2 writes the format once, with a reader that feeds a script into the reference harness, and a recorder in the engine that writes one. So the reference harness and the engine take the same file, also the one that Phase 6 records.
- **Captures.** The legacy build records a capture as the per-poll signal vector of each followed device with the room and the position that the solver gave (`docs/08_RSSI_VECTOR_CAPTURE.md`). A capture proves the match from a vector to a room and a position, and nothing before that step. The repository's capture tests build synthetic sessions through the real recorder, and they move with the recorder.
- **A reference set** is what one scenario of the reference harness gives: the store files that the synthetic house holds at its start, its areas, floors and settings as the bridge's input messages, the advertisement script, and the records. The engine's replay test imports the store files, feeds the input messages, and then feeds the script. The tools that write and read a set live in `tests/engine/reference/tools/` on `main`, and they load the harness from the worktree's path.
- **The comparison table** is Phase 2's first step. For each field of a legacy record, it gives the engine's field and the tolerance: a position within 1mm, a room and a floor equal, and the events equal in kind, device, rooms and order. A legacy field that the engine does not reproduce is on a list with its reason. The owner approves the table before the first comparison.
- **Synthetic store files** live in the repository from Phase 1 on: one for each store, and the upgrade fixtures that `tests_ha/` already holds. A script in `tests/engine/fixtures/` builds each one: it runs the legacy store code from the worktree on made-up data. `build_store_files.py` writes the 8 engine stores that the upgrade fixture lacks into `tests/engine/fixtures/stores/`, with a fixed clock, so a second run writes the same bytes. A test runs the script's check against the worktree `../starting-commit`, which `git worktree add --detach ../starting-commit 9c6fc55a6` makes.
- **Private copies of a real installation's stores and captures** stay outside the repository, on the owner's machine. A test reads them from a folder that an environment variable names, and it is skipped where the variable is absent. A gate that names a real copy passes only on a run that had it.

**The targets.** A test runs on one of five targets: the client harness, a real Home Assistant core inside pytest, a disposable Home Assistant container, a test instance, and a house. A target file gives each target its address and a flag `disposable`. The harness, the core inside pytest and the container are disposable by their nature. A test instance is disposable only when its owner sets the flag. A house never is. Each test carries the tag `@readonly` or `@mutating`, and the runner refuses a `@mutating` test on a target that is not disposable. No file holds a token: a test on a live target takes its token from an environment variable of the run's shell.

**The workflow suite.** The legacy `tests_ha/` starts a real Home Assistant core, sets the integration up from a config entry, and calls each command over a real websocket. Each file moves to the new parts:
- The commands. The command list comes from the contract, so no command can hide from it.
- The hostile values, at the bridge's schema and at the engine's decoder.
- Setup and reload, with the engine's start and stop.
- The upgrade from each synthetic house in `tests_ha/`.
- The stores in a real config folder.

New cases follow a user story through the real core:
- A device walks from one room to another, and an automation runs.
- The engine crashes, and the entities recover with the same unique IDs.
- The backup platform takes a snapshot, and a restore returns the data.
- The bridge refuses a user who is no administrator.
- The stream holds under a stalled client.

The suite runs on three Home Assistant versions. 2024.8 is the oldest supported one. The last release below 2026.10 is the newest one on the fallback feed. The third is the newest release at the time of Phase 5.

**The UI suite.** A control is functional when pressing it has the effect that its name promises, and a test sees that effect at two ends: the screen shows the result, and the server holds the result, which the test reads through Home Assistant's websocket and never through the page. The suite has four parts: a control inventory from a crawl of the legacy panel, an effect test for each control, the repository's click-through crawler moved to the new client, and hand-written journeys for each user story. A test waits on an observable state, never on a timer, and the gate runs with no retries.

**No test calls the developer's servers.** Four controls hold the rule:
- Each new unit test folder has a fixture that fails a connection to a host that is not local.
- The real-core harness already fails each request that leaves the machine, and the new suite keeps that fixture for the bridge and for the engine's child.
- The container has no route to the outside. A fake server inside the test network answers for the two host names.
- A test that makes the product call a server carries the tag `@upstream-server`, and the runner never runs that tag on a test instance or a house.

**The fake Bluetooth feed.** Each test above the unit level takes its Bluetooth data from fakes, and a fake behaves as the real hardware does.
- **Each receiver kind has a fake:** a proxy that reports each advertisement, a receiver that reports over MQTT, and a passive receiver. Home Assistant holds a passive receiver's repeat readings back, so they arrive only through the read of the receiver's own list.
- **Each device kind has a fake,** also a device that needs a poll before it responds: one that gives its name or its data only in the answer to an active scan, which a passive receiver never hears.
- **Each fake has the delays of a real one:** a device's own advertisement interval, a receiver's batch interval, the time from an advertisement to its arrival with its variation, lost packets, and a receiver that goes silent and returns. No fake answers at once.
- **The delay profiles are data, with a source.** Phase 5's first step writes the profile of each kind into a file. A number comes from a measurement on a real receiver or device of that kind where the owner has one, and from the kind's documentation otherwise. Each number names its source.
- **The unit tests of the bridge's feed use the same profiles** on a simulated clock, so 10 minutes of traffic run in seconds.
- **A fake proves the product's handling, and no more.** The fake passive receiver follows the hold-back rule in habluetooth's source, so it is no proof of what a real passive receiver does (section 16).

**The Phase 5 gate:**
- The workflow suite passes on the three Home Assistant versions.
- The UI suite passes on the container: each control in the inventory has an effect test, the journeys pass, and the crawler finds nothing stuck, no error and no junk text.
- The visual comparison passes for each view, and the owner looks at each view and approves it. The sizes are a desktop at 1920x1080, a phone at 390x844 with touch, and a wall screen in wall mode. Both builds draw the same fixture with animations off and a fixed clock. The fixture is the legacy build's own sample house. `sample_house.js` answers the panel's read commands from made-up data, in the shapes that the server sends, and the website demo in `tools/demo/` runs the legacy panel on a fake `hass` object with no Home Assistant. A converter in `e2e/` writes the same data as fixture files for the client harness. Each view is compared in both skins with the default theme. Five views are also compared in each other theme, in each of the modes Basic, Advanced and Development, and in each language: the Overview, Live Tracker, Calibration → Beacon Tune, Settings and the Atlas. A view passes when each marker and each text box sits inside a tolerance in pixels, and the difference outside the masks stays under a limit. Phase 5 sets both numbers before the first comparison, from two renders of the same legacy view, so the harness's own noise is the measure. An element that differs on purpose goes on a list that the owner signs.
- The crawler's words have fixed meanings. `Stuck` is a spinner or a loading text that stays after 10s. `Junk text` is `undefined`, `NaN`, `null`, `[object Object]` or an unfilled placeholder on the screen. An `error` is a page error, a console error or a failed request. The accessibility count is the number of findings of the automated check `axe` on a view.
- One change replaces at most 3 DOM nodes, and the accessibility count is no worse than the legacy build's.
- The upgrade tests pass on the synthetic store files and on a private copy of a real installation's stores. The fresh-install test passes on an empty config folder.
- No parity row is open: `done.json` holds each detail of each row.
- The container runs the whole product with a fake Bluetooth feed for 24 hours, and the engine does not restart. The fake feed is a test-only component that registers fake scanners with Home Assistant's Bluetooth integration. So each build takes the feed by its own route, and the comparison of the two builds is fair. The first run's fake feed is a large home's load: 750 advertisements a second from 9 receivers for 600 addresses. A second run sends 3,000 addresses from 19 receivers at the same rate for each address, which is 3,750 advertisements a second. That is near the scale that `docs/MINIMUM_REQUIREMENTS.md` gives for the developer's house.
- Each performance target holds, measured for the legacy build and for the new build on the same container with the same fake feed:

| Measure | Target |
|---|---|
| PadSpan's share of Home Assistant's loop time | At most 25% of the legacy build's share |
| Bytes sent to each open screen each minute | At most 5% of the legacy build's |
| A browser's processor use on the wall display | At most 50% of the legacy build's |
| DOM nodes that one change replaces | At most 3 |
| Recorder rows each hour | No more than the legacy build's |
| Resident memory of Home Assistant plus the engine | At most 125% of Home Assistant's with the legacy build |
| The solver's tick, 99th percentile | Under 200ms |

No measurement backs these numbers yet. A target that a measurement shows to be wrong goes back to the owner with its numbers. Phase 5's first step writes the measuring procedure for each row: the tool, the duration, the machine and the number of screens. The owner approves the procedure before the first run.

**Tools that this plan names once.** The engine's linter is `ruff`, and its type checker is `mypy`. The file `.nvmrc` pins the Node version, which is the newest long-term-support version at the start of Phase 4. The target file is `e2e/targets.json`. The signed list of intended visual differences is `e2e/visual-differences.md`.

## 14. Upgrade, the way back and a fresh install

- **Before the first import,** the engine copies each legacy store file into `<config>/padspan_ha/pre-import/`, compressed. The originals stay too, and only a Factory Reset removes them (section 8). The copy exists because another tool, or a person who goes back to the legacy build for a day, can change an original later, and the copy keeps the state of the day of the upgrade. It stays until a person removes it.
- **The upgrade** is an update through the route that installed the product: the Marketplace, HACS or a hand copy. At the first start, the engine imports the legacy files, and the entities keep their IDs.
- **A failed import** leaves the original files untouched and records no import. The bridge raises a repair issue that names the file and the reason, and the entities stay `unavailable`.
- **The way back** is the restore of the Home Assistant backup from before the update.
- **A fresh install** starts with an empty database and no legacy files.
- **A crash during a write** is safe by SQLite's own rule. A test kills the engine in the middle of an import and checks that the database holds the whole store or none of it.

## 15. Risks

| Risk | What bounds it |
|---|---|
| The rebuild is very large: 133,202 lines of Python and 162,273 of JavaScript | The layer order, with a gate for each phase. Progress counts parity rows, never lines |
| The parts meet only in Phase 5 | One contract with generated types on both sides, the replay tests in Phase 2, and a Phase 5 that ends only when its gate passes |
| A child process is unusual in an integration | Home Assistant's own go2rtc integration keeps a long-lived child with a watchdog, and the legacy build already starts Python children for two jobs. Unit tests start, kill and stop a real child |
| The stream may miss data that the legacy read of each receiver's list has | The slow read for the Apple packets, and the reseed settings that stay |
| Home Assistant may close a screen's connection | Flow control with acknowledgements, far under Home Assistant's limits |
| Data loss at the import, or a corrupt database later | Round-trip tests, originals that stay untouched, the record of imports, automatic snapshots, the daily readable copy, the check at start, and Home Assistant's own backup |
| The new look drifts from the legacy look | Tokens, the visual comparison in both skins, and the owner's look at each view |
| A control looks right and does nothing | The control inventory and an effect test at both ends for each control |
| Committed build output adds a large diff | A deterministic build, the build only under `www/app/`, and a check that rebuilds and compares |
| A second process that holds numpy uses memory | The memory target, the engine's soft memory limit, and `Low-memory mode` as the engine's retention bound |

## 16. Claims that the build must still prove

Each one has a test in the phase that writes its code, or a measure in Phase 5 or Phase 6. None has a known reason to fail.

- **The engine as a child process:** start, restart, stop and death with its parent on each install type. An install with no virtual environment keeps numpy in the user's site-packages, which is why the launcher avoids isolated mode.
- **The Bluetooth stream:** the batch cost at a house's advertisement rate, and how completely the stream carries what the legacy read carries. If it falls short, the bridge keeps the read of each receiver's list, which the fallback feed needs anyway.
- **The stream relay:** no closed connection with several live clients and one stalled client.
- **SQLite with real data:** load and commit times, the log's size through a day of writes, and a restore from a backup that was taken during writes.
- **The Svelte panel:** a custom element as a Home Assistant panel on a desktop browser, a phone and a kiosk. Section 10 gives the oldest browser versions that Svelte 5 runs on.
- **The reference harness:** `tests/golden_poll.py` runs from a worktree at the starting commit and writes its advertisement scripts and its records as files. Its records are the same on a second run and on a second machine.
- **Each install type:** the container of Phase 5 is the Container type, and the owner's instances in Phase 6 add the install types that the owner runs. For each other install type, a unit test starts the engine from a Python with no virtual environment, and this plan has nothing more.
- **Bytes through the relay:** Home Assistant's `send_message` takes bytes on a current version. The workflow suite proves it on 2024.8.
- **The sample house as the visual fixture:** the legacy panel draws each compared view from the sample house in the demo's harness, and one converter gives the client harness the same data. A view that the sample house cannot fill gets a fixture of its own.
- **The backup hook:** Home Assistant calls the backup platform before a backup on each supported version and each install type. Where it does not, the newest automatic snapshot serves (section 8).
- **A passive receiver on the stream:** the per-address stream carries a passive receiver's repeat readings, as habluetooth's source says (section 7). Only a real passive receiver, such as a Shelly, can show it, so this claim waits for a home that has one.
- **The importer with no legacy code:** for each store, the importer's own mapping gives what the legacy load function gives. The round-trip test of section 8 is the proof.
- **A fake Bluetooth feed on a container,** for the Phase 5 run.
