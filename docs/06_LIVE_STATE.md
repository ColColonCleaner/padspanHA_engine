# 6. The live state

The live state is what the engine knows now and holds in memory: the scanners, the reports, which address belongs to which device, and each device's place. An event changes the part that it concerns, and the engine never rebuilds the whole state. The database holds what must outlive the process.

> [!IMPORTANT]
> This document is a proposal. No code follows it yet, and [6.9 Open decisions](#6.9%20Open%20decisions) lists what is not settled.

## 6.1 Why the state is in memory

A home hears hundreds of advertisements every second, and a solve reads all of them. A state that the engine rebuilds for each solve costs time for each device that the home hears. That includes a device that did not change. A state in the database is fast enough to write, but the engine then writes at least one page every second. Those writes wear out an SD card.

So the engine holds the state in memory and updates it by event. A screen gets each change from the same event, and it never waits for a build.

## 6.2 The rules

### 6.2.1 One owner, and only an event writes

Each part of the state has one owner module, and only that module changes it, in the handler of an event. A read changes nothing. A read that also cleaned up would give a result that depends on who read before.

### 6.2.2 An event changes only its own records

A handler updates the records that the event concerns, and it adds their ids to a change set. The streams and the history take the change sets, so they look at no other record.

### 6.2.3 A time and never an age

The state holds the time when a thing happened. A reader computes the age as the clock's present value minus that time. So no stored value changes only because time passes.

### 6.2.4 Each time names its clock

| Clock | What uses it |
|---|---|
| The bridge's monotonic clock, from the newest batch | A report and each limit on a report |
| The engine's wall clock | The history, and what a person sees as a date |
| The engine's monotonic clock | The solver's own state and the engine's timers |

A comparison never mixes two clocks.

### 6.2.5 A limit is an entry in a timer queue

A thing that ends at a time has an entry in a queue: a report that gets too old, a guess that ends, a device that counts as away. Each clock has one queue. So no scan looks for old records. For a limit on a count, the part keeps its records in order by the time last heard, and the limit reads that order.

### 6.2.6 A solve works on one input that nothing changes

The engine creates the input at the solve's start in one step with no `await`. An event that arrives in the middle of the solve changes the live state, and the next solve sees it.

- **The reports and the device records** are copied into the input, because they change all the time.
- **The house, the calibration, what the solver learned, the general configuration and the facts from Home Assistant** rarely change. Each of these is an object that never changes after its creation. A change creates a new object, which replaces the old one. So the input only needs a reference to each object, and no copy.
- **The solve changes nothing outside itself.** It returns its result: the places, the new state of its filters, and what it learned. The loop then puts each of them into the live state.

So a solve gives the same result on the loop, on a thread and in a test.

### 6.2.7 The engine can compute each part again

Each part has one function that computes it from its inputs. The start calls it, and so does a change to a configuration key that the part reads.

**After a delete, the engine recomputes each part that read a deleted row.** SQLite does not tell the engine about a row that a foreign key deletes, such as what the solver learned about a room. So a table in the repository says which part reads which database table. A test reads from the schema which rows each delete also deletes. The test fails when the function for that delete forgets a part that reads one of those rows ([4.5.4 What a delete also deletes](./04_DATABASE.md#4.5.4%20What%20a%20delete%20also%20deletes)).

### 6.2.8 A rule measures time, and not a number of runs

No rule counts how often something ran. A rule may count solves only when the count itself matters ([3.4.3 Counts and times](./03_ENGINE.md#3.4.3%20Counts%20and%20times)).

### 6.2.9 A fault affects only its own record

A handler that fails for one record counts the fault, logs it and continues with the next one. No fault empties a list.

### 6.2.10 The loop never waits for the disk

One writer thread owns the connection that writes ([5.3.1 One connection writes](./05_SQLITE_RULES.md#5.3.1%20One%20connection%20writes)). The loop gives it jobs in a queue. The kind of event decides what comes first, the live state or the database:

- **A person's change goes to the database first.** The command checks the request against the live state, gives the writer one transaction and waits. After the commit it changes the live state in one step and answers. When the write fails, nothing changed, and the answer reports the failure. The command keeps a lock from the check to the change, so two such commands never overlap. No command waits for the bridge while it has the lock.
- **An order to pause a vacuum goes to the database first too.** After a restart, the engine must know that the pause was its own. So it commits the time of the order before the bridge sends it.
- **Every other event changes the live state first.** Its rows go to the database with the next batch. They are history, or the engine can compute them again.

### 6.2.11 The live state decides what the retention deletes

The database holds the time last heard only roughly, because the engine does not write it often. So the live state says which address or device is old, and the retention deletes exactly those. A delete that uses the column could remove an address that the home heard again. The next report from that address would then make its whole batch fail.

### 6.2.12 A table names each writer

A table in the repository names each frame, input, command, timer and task, with the parts that it changes. A check reads the names from the code, and it fails when one of them has no row.

## 6.3 The parts

| Part | What it holds | What keeps it over a restart |
|---|---|---|
| Home Assistant's facts | The areas, floors, devices, entities and states that the bridge sends, each kind as one object | Nothing. The bridge sends them again |
| Scanners | For each scanner its place, its room, its marks, its offset and its health | `scanner`. The room follows from the place, or else from the area of its device in Home Assistant |
| Reports | For each address and scanner the newest signal strength with its time, the samples for the filter and the rate. An index by address and one by device, and an order by the time last heard | `positioning_signal_strength` has the reports of known and followed devices. The first solve after a start does not use them, and it waits for new reports |
| Identity | For each address its device, and the proof or the guess behind it | The `identifier_` tables. A guess that has no table starts empty |
| Devices | One record for each device, and one for each address with no device: the names, the type, the marks, and the times first and last heard | `device` and `identifier_address` |
| Vacuums | Where each one is, its state, and the part of a floor that it can reach | `vacuum` and its tables. The engine computes the part of the floor again at its start. The bridge keeps the rooms of the clean that runs, and the vacuum itself reports its progress |
| Solver | The state of its filters and votes, and each device's location with its reason | The newest row of the device in `positioning_device_location`, with the rows before it as its past. The filters start empty |
| Presence | Who is home or away, which device gives each person's place and since when, which room a device holds through a gap, the running stays, and where a lost thing was last | The stays of the guests with their times in the rooms, and the newest row of each device in `positioning_device_location`. The rest follows from the reports |
| The house and the calibration | The floors, rooms, floor components, places and calibration points, as objects that a change replaces | Their tables |
| General configuration | Each configuration key with its value | `configuration_general` |
| Counters | What the diagnostics show | Nothing |

A device record stays from the first report to the end of its lifetime. `Heard now` is a comparison of two times, and no second list of old devices exists.

## 6.4 The events

| Event | What it changes |
|---|---|
| A batch of reports | The reports. A new address or new content in an advertisement also changes the identity and the devices |
| An input from Home Assistant | The object of that kind, and then only the records whose source changed, such as the area of one scanner |
| A command | The records that it names, after its write |
| The start of a solve | Nothing. The guesses that need a regular step run one step before the solve starts |
| The end of a solve | The solver's state, the presence and the scanners' health |
| A timer | The one record that its entry names |
| A `SUBSCRIBE` | Nothing. The engine reads the live state once for the snapshot, and each later delta comes from the change sets |

The engine updates presence and lost things from these events, even when no screen is open. A thing that gets lost at night then has its record in the morning.

## 6.5 One second of the engine

1. Events change their records and fill the change sets.
2. At the solve's start, the guesses take their step, and the engine creates the input.
3. The solver works on the input.
4. The loop puts the result into the live state in one step.
5. At the end of its window, each stream sends what changed.
6. The history takes the new places and reports into its open batch.

Each solve looks at every device, even a silent one, because the answer for a silent device changes as time passes. That and the copy of the reports are the two things that still grow with the number of devices.

## 6.6 What goes to the database, and when

| What | When | What a stop of the process loses |
|---|---|---|
| Each thing that a person creates, updates or deletes | At its command, before the answer | Nothing |
| The end of a stay, a change of room, a notification that the engine sent | When it happens | Nothing |
| The start and the end of a vacuum's outing, a standstill that ended, the alarm of a fallen tag, a stop because of an error | When it happens | Nothing. The standstill that runs is lost |
| The start and the end of a session of an AI, and of each of its reads | When it happens | Nothing |
| The start and the end of a capture, in the file of that capture | When it happens | Nothing |
| A new address or device | With the next batch, or at once when a command names it | It is heard again |
| The history of locations and reports, which also says where each device was last | Every 300s (proposed) | 300s of history. A device in the house gets a new location at the first solves |
| What the solver learned | Never. The engine learns it again from the history at its start | Nothing |
| The numbers of the radio model | Never. The engine computes them from the calibration points at its start | Nothing |
| The time last heard | With a batch | A few minutes, and the next report corrects it |

A normal stop writes each open batch. [4.7 How much the engine writes](./04_DATABASE.md#4.7%20How%20much%20the%20engine%20writes) gives the amounts that are written.

### 6.6.1 Rules for a batch

- **Before each act and each delete of old rows, the engine writes the open batch.** A row that references a deleted thing would fail its whole transaction. And before a merge, each row belongs to the device under which it was measured.
- **When a batch fails, the writer tries the whole batch once more, and then it writes the batch row by row.** It discards each row that breaks a rule, counts it and logs it. The log holds no value, because a value can be an address. A batch never stops the engine.
- **When the disk is the reason, no row is discarded.** The disk is full or read-only, or another program holds the file. The rows then wait for the next try. At most 100,000 rows wait, and after that the oldest ones go.
- **A screen that shows history reads the open batch too,** so the newest minutes are not missing.

## 6.7 The start

1. The engine opens and checks the database ([8.5 The check at the start](./08_BACKUP_AND_RECOVERY.md#8.5%20The%20check%20at%20the%20start)).
2. It loads the house, the devices, the proofs, the general configuration, and the last place and the last room of each device, and it creates each index.
3. It puts each lifetime into the timer queue.
4. It waits for the bridge's facts and for the first batch with a report. The first solve comes after them.

Three things must not happen at a start:

- **No event for a room that a device already had.** The first room after a start is not a move, and the engine sends no notification for it.
- **No departure because nothing was heard yet.** A device counts as away only after this run has itself listened for the whole time limit.
- **No mark of an earlier run that this run did not observe,** such as the mark that an address is in use ([3.3.3 Is an address in use](./03_ENGINE.md#3.3.3%20Is%20an%20address%20in%20use)).

## 6.8 The tests

- **Each part has a test of its events,** with a clock that the test sets.
- **The function of 6.2.7 has a test against the events:** a part that events built equals the part that the function computes.
- **A solve has a test on two paths:** on the loop and on a thread, with events in the middle. Both give the same result.
- **A load test holds 80,000 addresses,** because a real home had that many. It measures the memory and the time of one solve.

## 6.9 Open decisions

| The question | Proposed | The other choice |
|---|---|---|
| The lifetime of a device that nobody identified | It starts at the last report | It starts when the last address leaves the memory, which can be hours later |
| The bridge sends nothing at all, not even an empty batch | The ages of the reports stand still, and the screen says that the bridge is silent | The ages increase by the engine's clock, and each device then counts as away |
| Two commands that change stored data at the same time | One lock, so the second one waits for the first | The live state changes first, and a failed write is repaired afterwards |
| A restore of a database | The engine starts again, so one path creates the live state | The running engine computes each part again |
| The times between two writes, and what a power loss may take | The values in 6.6 | [4.10 Design choices](./04_DATABASE.md#4.10%20Design%20choices) |
