# 11. The tests

This document says what a test is, which kinds exist, and where their data comes from. It also says how the rebuilt application is compared with the one before it.

## 11.1 What a test is

A test proves a case by a run of the product's function. It gives the function an input or an event, and it compares what the function returns, stores, sends or draws.

- **No test reads source text.** A test that looks for characters in a file of code proves nothing about what the code does. This holds for each language.
- **A rule on the form of the code belongs to the linter,** such as an import that must not exist.
- **A test must be able to fail.** A test that nobody saw red can be green for a wrong reason. So the change that a test guards against is made one time, by hand, and the test must turn red.
- **An input must reach the fault.** A sample that cannot show the fault is worse than no sample. The test also asserts that its input still does.
- **A guard finds its targets by itself.** A list by hand goes out of date, and the guard then stays green.
- **A test reads the database with SQL,** and never its bytes.
- **A test waits for a state, and never for a time.** A run with a second try is no pass.
- **No test calls a server outside.** A fixture fails each connection that is not local.

Two other checks exist, and they are no tests: a generated file against its source, and the documents against each other.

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

They start a real Home Assistant core, set the integration up, and call each command over a real websocket. The list of the commands comes from the contract, so no command can hide.

They run on three versions: 2024.8 as the oldest one, the last one before 2026.10, because it is the newest with no callback for one address, and the newest release. The cases follow a person:

- A device goes from one room to another, and an automation runs.
- The engine is killed, and the entities come back with the same unique ids.
- A backup runs while the engine writes, and a restore gives the data back.
- A user who is no administrator is refused.
- A client stops reading, and its connection stays open.
- Hostile values arrive at each command.
- A home of the pre-engine version is upgraded, and each entity keeps its id.

### 11.2.2 The tests of the screens

A control works when a press has the effect that its name promises. A test looks at both ends: the screen shows the result, and the server holds it. It reads the server through Home Assistant's websocket and never through the page.

A crawler finds each control by itself, so a new control with no test shows up. It also reports a wait that does not end after 10s, an error on the console, a request that failed, and a text such as `undefined` or `NaN`.

A green test and a read of the code do not show how a screen is in use. So a person uses each new screen before it counts as done.

## 11.3 Fakes that behave like the real thing

A fake Bluetooth home has receivers and devices with their real habits, because a feed with no delay hides most faults:

- **Receivers:** a proxy that reports each packet, a passive one whose repeat reports are held back, one that reports over MQTT, and one that goes silent and comes back.
- **Devices:** a phone that changes its address, a tag that sleeps, two tags with one shared iBeacon identity, a device that gives its name only to an active scan, and a crowd of strangers.
- **Times:** the interval of a device, the batch of a receiver, a delay with a variation, and lost packets. The profile of each kind is a file, and each number in it names its source: a measurement or a data sheet.

A fake proves how the product handles a case. It is no proof that a real receiver does the same.

A clock that the test sets makes ten minutes of traffic run in some seconds.

## 11.4 The accuracy

### 11.4.1 A test holds out whole places

Two measurements from one spot are nearly equal, so a random split tests a measurement against its twin. In a published study, one method had a median error of 0.66m on places that it knew and 9.42m on places that it did not ([arXiv 2610.22680](https://arxiv.org/abs/2610.22680)). So a test leaves out a whole spot with each point within 1.5m, a whole visit, or a whole walk.

### 11.4.2 How a score is read

- **Beside each score stands the simple one:** the room of the strongest receiver. A method that does not beat it is not worth its cost.
- **No answer is a wrong answer,** and it is also counted apart. A method that stays silent looks good otherwise.
- **The first 5s after a mark do not count.** A person marks the room at its door.
- **Two cases have two scores:** a person who stays, and the 40s after a change of room. A filter helps the first and harms the second.
- One walk is one person, one device and one afternoon. A decision needs walks of several days.
- The score of a tag on a robovac, 10cm above the floor and at rest, says little about a phone in a pocket.

### 11.4.3 The comparison with the pre-engine version

The solver is new, and its method is free. It must place a device at least as well as the pre-engine version does. Both versions get the same input, and only the known places judge them. No test asks for equal answers.

- **The input:** the made-up walks of the pre-engine version's harness through its made-up house, and recordings in which a person said where the device was. A made-up walk gives the place at each moment.
- **What must hold:** the new solver names the right room at least as often, and the right floor at least as often. Its median error in meters and its 95th percentile are no larger. A change of room shows no later in the median.
- **How it counts:** each solve with a known place counts one time. A solve with no answer counts as a wrong room. The report gives the numbers for each walk, so a good walk cannot hide a bad one.
- **A setting that belongs to one version alone** keeps the value of that version, such as the time between two solves. A person sees the result of the whole version, and not of one rule.

The same comparison runs on the owner's machine with the recordings of a real home.

## 11.5 Data

- **No data of a real home is in the repository:** no name, no address, no room, no capture. A made-up address has a prefix that no maker has. A hook of git scans each commit.
- **A private copy of a real home stays on the owner's machine.** An environment variable names its folder, and the test is skipped where it is absent. It prints the kind of a difference and its count, and never a value.
- A failure on private data becomes a made-up file with the same shape, and that file stays as a test.

## 11.6 The load

| Case | Size |
|---|---|
| A large home | 600 addresses, 9 receivers, 750 advertisements each second |
| A home next to a busy street | 3,000 addresses, 19 receivers, 3,750 advertisements each second |
| The worst home that was reported | 80,000 devices in memory |

The machine has 2 cores and 4 threads, which is the class of a small server for Home Assistant. A result that depends on time names the machine beside it.

| Measure | Target |
|---|---|
| The time of a solve, for 99 of 100 solves | Below 200ms |
| PadSpan's share of the time of Home Assistant's event loop | At most 25% of what the pre-engine version took |
| Bytes to one open screen each minute | At most 5% of the pre-engine version |
| The processor of a wall screen | At most 50% of the pre-engine version |
| Rows for Home Assistant's recorder each hour | No more than the pre-engine version |
| Memory of Home Assistant and the engine together | At most 125% of Home Assistant with the pre-engine version |
| A run of 24 hours with the first case | No restart of the engine |

No measurement stands behind these targets yet. A target that a measurement shows to be wrong changes with that measurement beside it.

## 11.7 The look

The rebuilt screens look like the ones of the pre-engine version. Both versions draw the same made-up house, with animations off and a fixed clock, on a desktop, a phone and a wall screen, in both skins. The tolerance comes from two pictures of the same screen, so the noise of the method is the measure. Each difference on purpose is on a list, and a person looks at each screen.

## 11.8 A test on a real home

A test that changes something runs only on a target that is marked as disposable. A house never is. A test that only reads can run there, and it takes its token from the environment of the shell and never from a file.
