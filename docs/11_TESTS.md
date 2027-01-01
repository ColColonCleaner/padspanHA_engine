# 11. The tests

This document says what a test is, which kinds exist, and where their data comes from. It also says how the rebuilt application is compared with the one before it.

## 11.1 What a test is

A test proves a case by running a function in the product. It gives the function an input or an event. It then compares what the function returns, stores, sends or draws with the expected result.

- **No test reads source text.** A test that looks for characters in a file of code proves nothing about what the code does. This holds for each language.
- **A rule on the form of the code belongs to the linter,** such as an import that must not exist.
- **A test must be able to fail.** A test that nobody has seen fail can pass for a wrong reason. So a developer makes the change that the test guards against once, by hand, and the test must then fail.
- **An input must be able to trigger the fault.** A sample that cannot show the fault is worse than no sample. The test also asserts that its input can still trigger the fault.
- **A guard finds its targets by itself.** A list that a person maintains by hand goes out of date, and the guard then still passes.
- **A test reads the database with SQL,** and never its bytes.
- **A test waits for a state, and never for a time.** A test that passes only on a second try has not passed.
- **No test calls an outside server.** A fixture fails each connection that is not local.

Two other checks exist, and they are not tests: a generated file against its source, and the documents against each other.

## 11.2 The kinds

| Kind | Where | What it proves |
|---|---|---|
| Unit tests of the engine | `tests/engine/` | Each rule of each module, with no `homeassistant` loaded |
| Tests of the schema | `tests/engine/` | [5.8 The checks of the script](./05_SQLITE_RULES.md#5.8%20The%20checks%20of%20the%20script) |
| Process tests | `tests/engine/` | A real child process: start, heartbeat, stop, a broken frame, the lock, and the end of its parent |
| Property tests | `tests/engine/` | The geometry gives no infinite and no impossible value for any input |
| Accuracy tests | `tests/engine/` | [11.4 The accuracy](#11.4%20The%20accuracy) |
| Unit tests of the bridge | `tests/bridge/` | Each module, with a fake engine and simple fakes of Home Assistant's objects |
| Unit tests of the client | `client/tests/` | Each store, each rule of a stream, and each state of a component on a mounted page |
| The contract check | `tools/contract/generate.py --check` | Both sides have the same messages |
| Workflow tests | `tests_ha/` | The three parts together on a real Home Assistant core |
| Tests of the screens | `e2e/` | Each control does what its name says |
| Load tests | `tests/engine/`, and a machine of its own | The times and the memory of [11.6 The load](#11.6%20The%20load) |

The kinds up to the contract check run before each commit, for the parts that the commit changes. The others run before a push that finishes a feature.

### 11.2.1 The workflow tests

They start a real Home Assistant core, set the integration up, and call each command over a real websocket. The list of commands comes from the contract, so the tests cannot miss a command.

They run on three versions: 2024.8 as the oldest one, the last one before 2026.10, because it is the newest with no callback for one address, and the newest release. Each case is something that a person does or sees:

- A device goes from one room to another, and an automation runs.
- The engine is killed, and the entities come back with the same unique ids.
- A backup runs while the engine writes, and a restore gives the data back.
- A user who is not an administrator is refused.
- A client stops reading, and its connection stays open.
- Hostile values arrive at each command.
- A home of the pre-engine version is upgraded, and each entity keeps its id.

### 11.2.2 The tests of the screens

A control works when a press has the effect that its name promises. A test looks at both ends: the screen shows the result, and the server holds it. It reads the server through Home Assistant's websocket and never through the page.

A crawler finds each control by itself, so it reports a new control that has no test. It also reports a wait that does not end after 10s, an error on the console, a request that failed, and a text such as `undefined` or `NaN`.

A passing test and a code review do not show how a screen behaves in use. So a person uses each new screen before it counts as done.

## 11.3 Fakes that behave like the real thing

A fake Bluetooth home has scanners and devices with their real habits, because a feed with no delay hides most faults:

- **Scanners:** a proxy that reports each packet, a passive one whose repeat reports are held back, one that reports over MQTT, and one that goes silent and comes back.
- **Devices:** a phone that changes its address, a tag that sleeps, two tags with one shared iBeacon identity, a device that gives its name only to an active scan, and a crowd of strangers.
- **Times:** the interval of a device, the batch of a scanner, a delay with a variation, and lost packets. The profile of each kind is a file, and each number in it names its source: a measurement or a data sheet.

A fake proves how the product handles a case. It does not prove that a real scanner does the same.

A clock that the test sets makes ten minutes of traffic run in a few seconds.

## 11.4 The accuracy

### 11.4.1 A test leaves out whole places

Two measurements from one spot are nearly equal, so a random split tests a measurement against its twin. In a published study, one method had a median error of 0.66m on places that it knew and 9.42m on places that it did not ([arXiv 2610.22680](https://arxiv.org/abs/2610.22680)). So a test leaves out a whole spot with each point within 1.5m, a whole visit, or a whole walk through a room. The points of a walk with the phone's camera count as spots, because such a walk can be the only one in the house.

### 11.4.2 How a score is read

- **The test's output shows each score next to a simple baseline,** which is the strongest scanner's room. A method that does not beat the baseline is not worth its cost.
- **A missing answer counts as a wrong answer,** and the test's output also counts missing answers separately. Otherwise a method that gives no answer looks good.
- **The first 5s after a mark do not count.** A person marks the room at its door.
- **Two cases have two scores:** a person who stays, and the 40s after a change of room. A filter helps the first and harms the second.
- One walk is one person, one device and one afternoon. A decision needs walks from several days.
- The score of a tag on a vacuum, 10cm above the floor and at rest, says little about a phone in a pocket.

### 11.4.3 The comparison with the pre-engine version

The solver is new, and the design does not prescribe its method. It must place a device at least as well as the pre-engine version does. Both versions get the same input, and the test judges them only against the known places. No test asks for equal answers.

- **The input:** the made-up walks of the pre-engine version's harness through its made-up house, and recordings in which a person said where the device was. A made-up walk gives the place at each moment.
- **What must hold:** the new solver names the right room at least as often, and the right floor at least as often. Its median error in meters and its 95th percentile are no larger. The median delay before a change of room shows is no longer.
- **How it counts:** each solve with a known place counts once. A solve with no answer counts as a wrong room. The test's output gives the numbers for each walk, so a good walk cannot hide a bad one.
- **A configuration value that belongs to only one version** keeps the value of that version, such as the time between two solves. A person sees the result of the whole version, and not of one rule.

The same comparison runs on the owner's machine with the recordings of a real home.

## 11.5 Data

- **No data of a real home is in the repository:** no name, no address, no room, no capture. A made-up address has a prefix that no manufacturer has. A git hook scans each commit.
- **A private copy of a real home stays on the owner's machine.** An environment variable names its folder, and the test is skipped when the variable is absent. It prints the kind of a difference and its count, and never a value.
- When a test fails on private data, a developer writes an invented file with the same shape. That file stays in the repository as a test.

## 11.6 The load

| Case | Size |
|---|---|
| A large home | 600 addresses, 9 scanners, 750 advertisements a second |
| A home next to a busy street | 3,000 addresses, 19 scanners, 3,750 advertisements a second |
| The worst home that was reported | 80,000 devices in memory |

The machine has 2 cores and 4 threads, which is the class of a small server for Home Assistant. When a result depends on the speed of the machine, the test's output names the machine.

| Measure | Target |
|---|---|
| The time of a solve, for 99 of 100 solves | Below 200ms |
| PadSpan's share of the time of Home Assistant's event loop | At most 25% of what the pre-engine version took |
| Bytes to one open screen each minute | At most 5% of the pre-engine version |
| The processor of a wall screen | At most 50% of the pre-engine version |
| Rows for Home Assistant's recorder each hour | No more than the pre-engine version |
| Memory of Home Assistant and the engine together | At most 125% of Home Assistant with the pre-engine version |
| A run of 24 hours with the first case | No restart of the engine |

No measurement supports these targets yet. When a measurement shows that a target is wrong, the target changes, and the document cites that measurement next to it.

## 11.7 The appearance of the screens

The rebuilt screens look like those of the pre-engine version. Both versions draw the same made-up house, with animations off and a fixed clock, on a desktop, a phone and a wall screen, in both skins. The tolerance comes from two pictures that show the same screen, so it equals the noise in the comparison method. Each intentional difference is on a list, and a person looks at each screen.

## 11.8 A test on a real home

A test that changes something runs only on a target that is marked as disposable. A house never is. A test that only reads can run there, and it takes its token from the environment of the shell and never from a file.
