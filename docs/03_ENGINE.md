# 3. The engine

The engine is a Python process of its own. It takes what the home's receivers hear, keeps the live state, computes each device's room and place, and owns the database. The bridge starts it, and it stops with the bridge.

## 3.1 The process

### 3.1.1 The start

The bridge starts `run_padspan_engine.py` with Home Assistant's own Python, with no shell, and with a short list of environment variables. So the engine inherits no secret from Home Assistant's environment. The launcher does three things:

1. It takes its own folder off Python's search path, so no module of the engine hides a module of Python.
2. It adds each entry of the bridge's search path that it lacks. The engine then finds numpy wherever Home Assistant installed it. An install with no virtual environment keeps packages in the user's folder, and Python's isolated mode would hide that folder. So the bridge uses `-E` and not `-I`.
3. It loads the engine's folder as the package `padspan_engine` and runs it.

The engine then takes an exclusive lock on `padspan_engine.lock` in its data folder. A second engine on the same folder says so and stops.

### 3.1.2 The exit codes

| Code | What it means |
|---|---|
| 0 | The bridge asked for the stop, or the bridge is gone |
| 2 | A frame broke the wire format |
| 3 | Another engine holds the lock |
| 4 | The database does not open, and no snapshot can replace it |

### 3.1.3 The loop and the threads

The engine runs one asyncio loop. It takes the frames, updates the live state and starts each solve. Three kinds of work leave the loop:

- **A thread reads stdin** and hands each piece to the loop.
- **One writer thread owns the database connection.** The loop never waits for the disk ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)).
- **A heavy job runs in a process of its own** ([3.7 Jobs](#3.7%20Jobs)).

### 3.1.4 The stop

At `SHUTDOWN` or at the end of stdin, the engine ends its streams, its commands and its jobs. It writes each open batch of rows, closes the database and gives the lock back.

### 3.1.5 What the engine says of itself

The command `padspan_engine/info` gives the contract version, the epoch, the uptime, the open streams, the count of each kind of fault, and the names of the loaded modules. A test uses that list to prove that a running engine loaded nothing of Home Assistant.

## 3.2 What the engine takes in

### 3.2.1 Three paths of a reading

A reading arrives on one of three paths, and each path counts in another way:

| Path | What it is | How it counts |
|---|---|---|
| The general callback | Home Assistant reports an advertisement | It is a sample of the signal and a sign of life |
| The callback of one address | Home Assistant reports each packet of an address that the bridge follows | It is a sample of the signal |
| The list of a receiver | The bridge reads what a receiver holds | It is a sign of life with the receiver's own time. It is no new sample |

A receiver that reports over MQTT, such as an ESPresense node, sends its own message. The bridge passes the message on, and the engine reads it.

### 3.2.2 Two times of one reading

A reading has the time at which the receiver heard it, on the bridge's monotonic clock. Its age is the difference to the clock of the newest batch. No age is stored, because an age changes with time alone.

### 3.2.3 The limits

A home next to a busy street hears tens of thousands of devices that nobody follows. The memory grows with each device that the home hears, and not with each device that a person follows. So each store in memory has a limit of its own:

- the readings of each address
- the addresses that no device owns
- the devices that nobody identified

A limit drops the address that the home heard longest ago, and it never drops a thing that a person named, followed, placed or lent. Each drop is counted. The switch `Low-memory mode` lowers the limits for a machine with 2GB. A new limit needs a measurement on a real install first, because a guess was wrong by a factor of 40 before.

## 3.3 Which device sent it

A device can change its address each few minutes, and several devices can send one identity. So the engine keeps what it knows apart from what it guesses.

### 3.3.1 A proof

These facts prove that an address belongs to a device:

- the address is public and does not change
- a phone key resolves the address
- the device sends an iBeacon identity or an Eddystone id that one device alone has
- a person said so

A proof goes into the database ([4.4.2 Devices and identifiers](./04_DATABASE.md#4.4.2%20Devices%20and%20identifiers)). The reports of the address stay as they are, because a report names the address and not the device.

### 3.3.2 A guess

The engine also guesses, such as when a new address appears at the place and time at which another one went silent. The screen shows a guess as a guess. No calibration uses it, and a proof ends it. A person can refuse a guess, and the engine does not make it again.

### 3.3.3 Is an address in use

Whether one device rotates or two devices send one identity depends on one question: does the old address still send? The engine measures that. An address is in use when the home heard it send again after the other one appeared.

- The look of an address answers nothing. Each rule by its look has a known group of false results.
- A list of the addresses of the last minute answers nothing either. A device that changes its address each 1.3s has many addresses in it.
- After a start, the engine heard no address send again. It then says `not known yet`, and it stores no mark of an earlier run. A stored mark would state something that this run never observed.

## 3.4 The solve

A solve gives each device its room, its floor and its place. It runs one time each second by default. A person can set the interval from 1s to 60s.

### 3.4.1 What a solve works with

The engine makes the input of a solve in one step at its start, and nothing changes that input ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)). The input holds, for each device, the newest reading of each receiver. One solve can hold readings of 0s, of 2s and of 5s from three receivers, and that is normal. No slow receiver slows the solve.

A reading counts while it is at most 10s old. The limit is a time and not a number of solves, so another solve interval changes nothing. The filter of a receiver's level takes each reading one time.

### 3.4.2 The steps

1. **Smooth** each receiver's level over time, for each device.
2. **Correct** each level by the offset of its receiver, and leave out each level below the receiver's lowest level.
3. **Place** the device: from the calibration points that look like the present levels, and from the distances to the receivers where three or more of them have a place.
4. **Choose the floor** and the room, with the barriers and the floors between the device and each receiver.
5. **Hold** the answer against single wrong solves, by a vote over a time.

Each answer has a confidence. A screen can show it as a percentage, or as the radius of a sphere in which the device is. The radius needs a method of its own, and that method is not designed yet.

### 3.4.3 Counts and times

A rule that counts solves changes its meaning with the solve interval. So each limit in the solver is a time, such as `for 15s`, unless the count itself is the point. Each such rule has a test at an interval of 1s and at one of 5s.

### 3.4.4 Missing evidence

No reading is no weak reading. A receiver serves many devices, so when it goes silent, a rule that mixes the two moves a whole home at once.

- **A rule takes its evidence from a window, and never from one solve.** A solve with no reading adds nothing to the window. It does not add a low value.
- **When the best receiver goes silent,** the next one can be 25dB to 30dB weaker. The device did not move by that.
- **The answer with the larger harm needs more evidence.** `The device is outside` stops the solve inside the house. So it needs a whole window, and one good reading ends it.

### 3.4.5 Outside

A device on the property and outside the house is heard by many receivers weakly and by none well. The strongest of these weak levels still names some room at the edge of the house. So the engine asks first whether the house hears the device well enough:

1. The calibration points show how strong the best receiver is at the worst indoor spots. That level is the limit of the house's own coverage. It comes from the home's own data and is no constant.
2. A device whose best level stays below that limit for a whole window is outside.
3. Where an outdoor receiver hears it, its area is the room. Where none does, the engine names no place in the house, because each such place would be wrong.

With too few calibration points, or with no outdoor floor, the rule does nothing.

### 3.4.6 Floors

- The floors between a device and a receiver decide the loss of the signal. Their number is the difference of two storey numbers. So two floors at one height, such as the garden and the ground floor, have one number.
- The height of a receiver counts from its own floor. The height of a floor counts from the zero level of the house. One default height for each floor fits no house exactly, and its error adds up from floor to floor. So the screen asks for the real one.
- A solve that picks one floor and then favours it feeds its own error. So the solver keeps the second best floor too, and it changes when the evidence for the other one lasts.

### 3.4.7 The answer names its reason

For each device the engine keeps why it is in its room: the receivers, their levels, the method and the rule that held or changed the answer. A person asks for it, and a report on a wrong room holds it.

## 3.5 Calibration

### 3.5.1 A point

A calibration point is a known place with the levels that each receiver heard there. It comes from a person who stands at a place, from a device with a fixed place, or from a robot vacuum that stands still.

- A point needs at least two receivers, and enough samples from each one. A point with one receiver fits many places, and it pulls other devices to its own.
- The engine keeps the count and the spread of the samples, so a poor point counts less.
- An automatic point names the device that made it. When a person takes the device's fixed place away, the engine can take back exactly these points.

### 3.5.2 A test holds out whole places

Two readings from one spot are nearly the same. A test that leaves out single readings then finds their twins, and it looks almost perfect. So a test leaves out a whole spot, a whole visit or a whole walk. The score stands beside a simple one: the room of the strongest receiver.

A learned model replaces the one before it only when its score on the places that it did not see is better.

### 3.5.3 Barriers

A barrier has a loss in dB. The usual published value of a wall is too high here, because the signal also goes round the wall through doors. So the defaults are lower. Metal lath under old plaster is the case in the other direction: it blocks as metal does.

## 3.6 Captures

A capture records what the solver took in, beside what it gave, so that a change of the solver can be scored on a real walk.

- **The input is the levels before the smoothing.** The smoothed level is an output, and no replay can make it from itself.
- **The state of the filters at the start** belongs to the recording. Without it, the first solves of a replay are noise.
- **A device with a fixed place** has that place as its answer. A score reads the solver's own answer.
- **The recording starts after the first solve,** and it says how many solves it holds.
- **A mark of a room comes late at the door,** so a score leaves out the first seconds after a mark.
- A capture stops by itself after its time or its size.

## 3.7 Jobs

A model fit, a test of the calibration and the geometry of an import take seconds or minutes. Each one runs in a child process with a lower priority. It reports its progress on a topic, a person can cancel it, and it writes its result in one step at its end. The engine's stop ends each job.

## 3.8 The load on the machine

- The engine runs at a lower priority than Home Assistant.
- It reads its own memory each 10s. Above a limit it drops the unidentified devices that it heard longest ago.
- The setting `CPU Mode` with the value `Dedicated core` binds the engine to one core, where the platform allows it. With the two other values the engine runs on each core.
- An SD card wears out by writes. A store that wrote its whole history each 15s wrote up to 30GB each day. So the engine adds rows in batches, and it never writes a whole history again ([4.7 How much the engine writes](./04_DATABASE.md#4.7%20How%20much%20the%20engine%20writes)).
