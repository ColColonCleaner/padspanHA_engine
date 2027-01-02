# 3. The engine

The engine is a separate Python process. It receives what the home's scanners hear, keeps the live state, computes the room and the place of each device, and owns the database. The bridge starts it, and it stops with the bridge.

## 3.1 The process

### 3.1.1 The start

The bridge starts `run_padspan_engine.py` with Home Assistant's own Python, without a shell, and with a short list of environment variables. So the engine gets no secret from Home Assistant's environment. The launcher does three things:

1. It removes its own folder from Python's search path, so an engine module cannot hide a standard library module.
2. It adds the entries of the bridge's search path that are missing in its own. The engine then finds numpy wherever Home Assistant installed it. An install without a virtual environment keeps packages in the user's folder, and Python's isolated mode would hide that folder. So the bridge uses `-E` and not `-I`.
3. It loads the engine's folder as the package `padspan_engine` and runs it.

The engine then takes an exclusive lock on `padspan_engine.lock` in its data folder. A second engine on the same folder reports that the lock is taken, and then it stops.

The engine sends `HELLO` and its heartbeat first, and the writer thread opens the database at the same time. So a long migration never looks like an engine that hangs.

A home with no database and no snapshot can have the pre-engine version's store files. The engine then waits for `INIT`, which names the config folder, and it looks for these files before it creates a database ([7.3.7 The start](./07_UPGRADE.md#7.3.7%20The%20start)).

### 3.1.2 The exit codes

| Code | What it means |
|---|---|
| 0 | The bridge asked for the stop, or the bridge no longer runs |
| 2 | A frame broke the wire format |
| 3 | Another engine holds the lock |
| 4 | The database does not open, and no snapshot can replace it |
| 5 | The upgrade from the pre-engine version created no database |

### 3.1.3 The loop and the threads

The engine runs one asyncio loop. The loop reads the frames, updates the live state and starts each solve. Three kinds of work run outside the loop:

- **A thread reads stdin** and gives each piece to the loop.
- **One writer thread owns the connection that writes to the database, and two reader threads have a connection each.** The loop never waits for the disk ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)).
- **A heavy job runs in its own process** ([3.7 Jobs](#3.7%20Jobs)).

### 3.1.4 The stop

At `SHUTDOWN` or at the end of stdin, the engine ends its streams, its commands and its jobs. It writes the rows that still wait, closes the database and releases the lock.

### 3.1.5 What the engine reports about itself

The command `padspan_engine/info` returns the contract version, the epoch, the uptime, the open streams, the count of each kind of fault, the state of the database, and the names of the loaded modules. A test uses that list to prove that a running engine loaded no Home Assistant module.

## 3.2 What the engine takes in

### 3.2.1 Three paths of a report

A report arrives on one of three paths, and the engine uses each path in a different way:

| Path | What it is | How the engine uses it |
|---|---|---|
| The general callback | Home Assistant reports an advertisement | As a sample of the signal, and as proof that the scanner works |
| The callback of one address | Home Assistant reports each packet from an address that the bridge follows | As a sample of the signal |
| The list of a scanner | The bridge reads what a scanner holds | As proof that the scanner works, with the scanner's own time. It is not a new sample |

A scanner that reports over MQTT, such as an ESPresense node, sends its own message. The bridge passes the message on, and the engine reads it.

### 3.2.2 The time and the age of a report

A report holds the time when the scanner heard it, on the bridge's monotonic clock. The age of the report is the clock time in the newest batch minus that time. The engine does not store the age, because it changes all the time.

### 3.2.3 The limits

A home next to a busy street hears tens of thousands of devices that nobody follows. The memory grows with each device that the home hears, and not only with the devices that a person follows. So each store in memory has its own limit:

- the reports of each address
- the addresses that no device owns
- the devices that nobody identified

When a store is full, the engine removes the address that the home has not heard for the longest time. It never removes a thing that a person named, followed, placed or lent. The engine counts each removal. The switch `Low-memory mode` lowers the limits for a machine with 2GB. A new limit needs a measurement on a real install first, because a guess can be wrong by a factor of 40.

## 3.3 Which device sent it

A device can change its address every few minutes, and several devices can send the same identity. So the engine keeps what it knows separate from what it guesses.

### 3.3.1 A proof

These facts prove that an address belongs to a device:

- the address is public and does not change
- an Identity Resolving Key resolves the address
- the device sends an iBeacon identity or an Eddystone id that no other device sends
- a person said so

The engine writes a proof into the database ([4.4.4 Scanners, devices and identifiers](./04_DATABASE.md#4.4.4%20Scanners,%20devices%20and%20identifiers)). The reports of the address stay as they are, because a report names the address and not the device.

### 3.3.2 A guess

The engine also guesses, for example when a new address appears at the place and time at which another address went silent. The screen marks a guess as a guess. The calibration never uses it, and a proof replaces it. When a person refuses a guess, the engine does not make that guess again.

- **When a device changes its address,** the engine recognizes it only when four things match: the type of the device, the time when the old address stopped, the time when the new address started, and the place. Two tags that lie together and change their addresses at the same time stay two devices. A tag that changes its address while no scanner hears it comes back as a new device.
- **Several beacons can send the same iBeacon identity,** because all beacons in one pack can have the same identity from the factory. The engine separates them when it hears two addresses send that identity at the same time for ten minutes, or when a person names two of them.
- **A phone and its watch** are two devices and one person. The engine counts two devices as one person when each scanner hears both at nearly the same strength.
- **Keys that lie at home are not a person.** The count of people leaves out each device that nobody carries as their phone, watch or tag. A phone with no name counts only when two or more scanners hear it well, because one scanner can also hear a neighbor's phone through a wall.

### 3.3.3 Is an address in use

Two addresses with the same identity can have two reasons: one device changed its address, or there are two devices. To decide, the engine checks whether the old address still sends. An address is in use when the home heard it again after the new address appeared.

- The format of an address does not answer the question. Every rule that uses the format is known to give false results in some cases.
- A list of the addresses of the last minute does not answer it either. A device that changes its address every 1.3s has many addresses in that list.
- Directly after a start, the engine has not heard any address a second time. It then says `not known yet`. It does not use a result of an earlier run, because that would state something that this run never observed.

## 3.4 The solve

A solve gives each device its room, its floor and its place. It runs once a second by default. A person can set the interval from 1s to 60s.

### 3.4.1 What a solve works with

At the start of a solve, the engine creates its input in one step, and nothing changes that input afterwards ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)). For each device, the input holds the newest report of each scanner. One solve can use three reports with the ages 0s, 2s and 5s from three scanners, and that is normal. So a slow scanner does not slow the solve.

A solve uses a report while it is at most 10s old. A scanner that sends its list less often has a longer limit, which fits its own interval. The limit is a time and not a number of solves, so it does not depend on the solve interval. Several solves can use the same report, but the filter that smooths a scanner's signal strength uses it only once.

The longer limit is for a scanner that sends a regular list, such as a Tasmota scanner, which sends its list every 10s at the fastest. The engine measures the interval between the lists. The proposed limit is one and a half times that interval, so it is 15s for a Tasmota scanner at its fastest. A test of the solver with scanners of different intervals will decide the factor. The screen names a scanner with a longer limit, because it shows the moves of its devices later.

A source without a regular interval has the limit of 10s, so its last report cannot keep a device in a room for longer. A sensor that sends only when something happens is such a source, and the screen names it.

### 3.4.2 The steps

1. **Smooth** the signal strength of each scanner over time, for each device.
2. **Correct** each signal strength by the offset of its scanner, and leave out each signal strength below the scanner's weakest signal.
3. **Place** the device. The engine uses the calibration points whose signal strengths are similar to the present ones. When three or more scanners have a place, it also uses the distances to them.
4. **Choose the floor** and the room, with the floor components and the floors between the device and each scanner.
5. **Hold** the answer with a vote over a period, so that one wrong solve does not change it.

Each answer has a confidence. A screen can show it as a percentage, or as the radius of a sphere in which the device is. The radius needs its own method, and that method is not designed yet.

### 3.4.3 Counts and times

A rule that counts solves changes its meaning when the solve interval changes. So each limit in the solver is a time, such as `for 15s`, unless the count itself matters. Each such rule has a test at an interval of 1s and at an interval of 5s.

### 3.4.4 Missing evidence

A missing report is not a weak report. A scanner hears many devices. If a rule treated its silence as a weak signal, all of these devices would change their room at the moment when the scanner goes silent.

- **A rule takes its evidence from a period, and never from one solve.** A solve without a report adds nothing to the evidence. It does not add a low value.
- **When the best scanner goes silent,** the next one can be 25dB to 30dB weaker. That does not mean that the device moved.
- **An answer that can do more harm needs more evidence.** With the answer `The device is outside`, the engine no longer places the device in the house. So this answer needs evidence for the whole period, and one good report ends it.

### 3.4.5 Outside

When a device is on the property but outside the house, many scanners hear it weakly and no scanner hears it well. The strongest of these weak signals still points to some room at the edge of the house. So the engine first checks whether the house hears the device well enough:

1. The calibration points show how strong the best scanner is at the worst indoor places. That signal strength is the limit of the house's own coverage. It comes from the data of this home and is not a constant.
2. A device whose best signal stays below that limit for the whole period is outside.
3. If an outdoor scanner hears the device, the area of that scanner is the device's room. If no outdoor scanner hears it, the engine gives it no place, because any place in the house would be wrong.

When the home has too few calibration points, or has no outdoor floor, the engine does not use this rule.

### 3.4.6 Floors

- The floors between a device and a scanner weaken the signal. Their number is the difference between the two levels. So two floors at the same height, such as the garden and the ground floor, have the same level.
- Each place has a z, which is its height above the surface of its floor. A person types that number for a scanner. For a solve, the engine adds the place of the floor in the house, because a signal crosses floors. No default height fits every house, and its error grows from floor to floor. So the screen asks for the real height.
- A solver that picks a floor and then prefers that floor makes its own error stronger. So the solver also keeps the second best floor, and it changes to that floor when the evidence for it lasts.

### 3.4.7 The answer names its reason

For each device, the engine keeps the reason for its room: the scanners, their signal strengths, the method, and the rule that kept or changed the answer. A person can ask for this reason, and a support report about a wrong room contains it. The engine also keeps the input of the last minutes, because a person often notices a wrong room only after the device moved on.

### 3.4.8 What the scanners allow

| The home has | The engine can say |
|---|---|
| One scanner with an area | Home or away. One scanner is not enough for a room |
| Scanners in two areas or more | The room of the scanner that hears the device best. This needs no floorplan and no scale |
| Three scanners or more with a place on one floor | A place between them, and so also a room that has no scanner |

A scanner without an area cannot give a room. The engine still lists the devices that only such a scanner hears.

### 3.4.9 What moves a device and what holds it

- **The engine changes the room only when the new room leads for some time.** The default is 40s, and a clear move needs half of that. The signals of two rooms can differ by only a few dB, and without this rule the answer would then change at random.
- **A device that nobody hears keeps its last room** until the away time is over. The engine never solves it again from old reports, because it would drift to another room or floor.
- **A separate configuration key says how long a screen keeps showing a room after the reports stop.** That key never changes the solver's vote.
- **A thing that nobody carries** can keep its room for up to 48 hours. Keys on a table can be silent and still be there.
- **Beside an open stairwell,** a scanner upstairs can hear a device in the room below better than the scanner in that room. So the floor changes only when the strongest signal on the other floor leads by 8dB for some seconds. It changes back when that lead is below 4dB.
- **A steel door** weakens the signal only while it is shut. Its sensor must report the same state for some seconds before the engine uses it. Otherwise a loose contact would move people between rooms.
- **A scanner on an outside wall hears the street.** So it has its own weakest signal. The solve and the count of people ignore the signal strengths below it, and each list still shows them.

### 3.4.10 The health of a scanner

The reason for most wrong rooms is a scanner that is silent or has the wrong area, and not the solver.

- **A scanner is silent** when it sent nothing for 10 minutes.
- **A scanner can be online and hear far less than usual.** The rooms near it are then wrong, and the check for silence does not find it. So the engine compares the number of its messages with the usual number for this scanner, while the other scanners are normal. A restart of the scanner often helps.
- **A figure on the reliability of a scanner** says how often it agrees with the others. The solver does not use it.
- **A person can disable a scanner that is in the house, and retire one that is no longer there.** The engine uses no signal strength of either one and gives no warning that it is silent. When a disabled scanner still sends after 3 days, an administrator sees one line about it, because people forget to enable it again. When a retired scanner sends again, a screen offers to reactivate it. PadSpan HA does neither by itself.

### 3.4.11 The count of people

The engine counts people and never devices.

- **A known person is a Home Assistant person entity with the state `home`.** Two such entities with the same tracker are one person.
- **A person who is home but has no room can be the owner of a phone that nobody claimed.** So the engine counts this person and this phone as one person.
- **An occupancy sensor can report a person in a room where the engine placed nobody.** That raises the highest possible count and not the count itself. The engine raises the count only when it knows of nobody at all.
- **A motion sensor that stays on for more than an hour is stuck,** and the engine ignores it.

### 3.4.12 Where a person is

A person can have several devices, such as a phone, a watch and a tag on the keys. The engine places each device. It then chooses one of them for the person, and it makes that choice again with each solve. The database does not store the choice.

**The device that moved last gives the person's place.** A device on a table sends as often as a device in a pocket. So neither the newest report nor the strongest signal shows which device is with the person. A device that changes its place shows it, because somebody moves it. [Home Assistant's own `person`](https://www.home-assistant.io/integrations/person/) uses the tracker with the newest update. That answers whether the person is at home, and not in which room.

1. **The candidates** are the person's devices that are at home and that the solver placed. When a person gave a device a fixed place, it is not a candidate, because it then works as a beacon.
2. **A move** is one of these: a new room by the rules of [3.4.9](#3.4.9%20What%20moves%20a%20device%20and%20what%20holds%20it), an arrival at the house, or a new place in the same room that is farther away than the device's own error at rest. An answer that jumps between two rooms is not a move. So a phone on a table between two rooms does not take the person's place back.
3. **When several devices are at the same place,** the person carries all of them. The one with the smallest error gives the place.
4. **The choice stays** until another device of the person moves. When a person sits for three hours and no device moves, the person stays where the last device stopped.
5. **When the chosen device goes silent,** another device replaces it only when that device moves. Until then the person keeps the last room of the chosen device. After the away time, the person has no room. The person counts as at home while any of their devices is at home. An empty battery looks the same as a departure, and a wrong `away` can arm an alarm.
6. **Each answer names its device and its reason,** such as `the watch, moved 2 minutes ago`. When none of the person's devices moved for a long time, the screen says for how long, and it lists the place of every other device.

- **What the engine cannot know:** when a person walks away without a device, the engine still shows them at their last device. When a child takes the phone, the engine shows its owner where the child is. The screen names the device, so a person can see the reason.
- **The same rule holds for the past.** The start of a row in `positioning_room_span` is a move. So a query of that table over the person's devices gives the rooms of the last week.
- **After a restart,** the engine reads the last move of each device from the history. Otherwise a phone on a table could win because a scanner heard it first.
- **A device belongs to one person.** When two people share a device, such as a car key, it cannot say where either of them is.
- **The limits that define a move come from measurements.** They come from recorded walks, with one device that lies still and one device in a pocket.

## 3.5 Calibration

### 3.5.1 A point

A calibration point is a known place with the signal strengths that each scanner heard there. It comes from a person who stands at a place or walks, from a device with a fixed place, or from a vacuum that stands still.

- A point needs at least two scanners, and enough samples from each one. A point with only one scanner fits many places, and it pulls other devices to its own place.
- The engine keeps the count and the spread of the samples, so a poor point has less weight.
- An automatic point references the device from which the engine created it. When a person clears the device's fixed place, the engine can delete exactly these points. A new install creates no such points, because nothing proves that the device is still at its place.
- **Each sender has its own signal strength at 1m.** The same signal strength from a strong tag and from a weak tag means two different distances.
- **Many points at the same spot count as one measurement of that spot.** Otherwise a beacon that lay there for a day would outweigh the rest of the home.
- **After a scanner moves, the points near it are wrong.** So the engine compares measurements of the same spot from different days. When the signal strength of one scanner jumps on a date and the signal strengths of the others do not, that scanner changed on that date. The engine then lists the points from before that date. A new place on the floorplan does not prove such a change, because a person often only corrects the drawing. The engine checks the scanners first and the points second, because a moved scanner makes good points look bad.
- **The points can show that a scanner is in the wrong room.** When most of the spots that a scanner hears best are in one other room, the engine asks a person. It never changes the area by itself. The engine asks only when the scanner's own room has some points, because it cannot separate a room without points from the next one.
- **A device that moves gets no fixed place,** even when a person selects it for one. A phone with a key and a followed tag are such devices.
- **When a person deletes a point, the engine never creates it again.** This holds for a later rule, for a new choice about the points of a vacuum, and for the undo of another act. Only the undo of that delete creates the point again. For a vacuum, the row of the standstill keeps the decision. A stationary beacon has no such row, because each later measurement of it is a new point. So a person who wants no more points from stationary beacons turns their measurement off.

### 3.5.2 A test leaves out whole places

Two measurements at one spot are nearly the same. When a test leaves out only single measurements, a nearly equal one stays in, and the result looks almost perfect. So a test leaves out a whole spot, a whole visit or a whole walk through a room. The screen shows the score beside the score of a simple method, which always takes the room of the strongest scanner.

A new learned model replaces the old one only when its score is better at the places that it did not learn from. A home with too few points keeps its present model. The screen shows only this score, and never another one that looks better.

### 3.5.3 Floor components

A wall of a room and a floor component, such as a built wall or a door, can have a loss in dB. It comes from its material, or from a number that a person typed. The engine has the list of the usual losses, so a better number in a later version also reaches the walls that a person drew before:

| The material | Its usual loss |
|---|---|
| `brick` | 4dB |
| `concrete` | 8dB |
| `metal` | 12dB |
| Another one, or not known | 6dB |

A wall of a room for which nobody gave a material or a number counts for nothing in the solver. Where two rooms share a wall, the solver counts it once, with the higher loss of the two sides. The usual published values for walls are too high here, because the signal also goes around the wall through doors. So the defaults are lower. Metal lath under old plaster is the opposite case, because it blocks the signal like a metal sheet.

A door, a window or a doorway is a gap in its wall. Where a signal goes through the gap, the engine uses the opening's loss and not the wall's loss. When nobody gave the opening a loss or a material, such as for a door that a person drew only for the picture, the loss of the wall counts.

A floor has a loss too. It starts at 10dB, and the engine learns the value for each pair of floors. It does not learn the loss of a wall.

### 3.5.4 A tag on a vacuum

A vacuum knows its own place, so each standstill gives a known place with a measured signal.

- **The tag can fall off.** The scanners then still hear it, and every later report is wrong. The engine cannot rely on a person to notice it. It finds the fall by itself, because the signal strengths stay the same while the vacuum moves on. It keeps the standstills up to the last one that is proven, and it leaves out all later ones.
- **A fixed margin in dB does not prove a change,** because the spread of the signal strengths is different in each home. The engine compares the change with the spread that it measured at that spot, on three scanners or more.
- **When the vacuum moved during a standstill,** that standstill gives no point.
- **A person chooses the weight of these points** with the influence of the vacuum: a quarter, a half or the whole of a usual point. Each outing keeps the influence that counts for its points, and the fit reads it there. The points never change a point that a person measured, and a person can delete all points of one outing together.
- **The engine learns nothing from one standstill in four.** Only the spots of these standstills give an honest score.
- **When the engine computed an offset for a room,** that offset ends at once when a scanner, a floor component or the radio model changes.
- **One sign that a scanner has the wrong place is not a proof,** because a wall that nobody drew gives the same sign. So the engine names a scanner only when two of three independent checks agree, or when one of them is very strong.

### 3.5.5 The daily check

Once a day, the engine compares its answers with things whose place is known: the tag on a vacuum at its dock and at its standstills, and the calibration spots, where each spot is left out of its own test. The check of the spots is the same test that the Calibration page shows, so there is only one. The engine runs it once a day, and when a person asks. An administrator sees how often the floor and the room were right, and at most one thing to do. The check changes no place.

The engine also learns from its own answers when it is sure of the room. Such learning can make an error stronger. So the engine stops it for a room in which the daily check often finds a wrong answer. It starts again when the answers for that room are right again. The newest test of the spots and the history of the vacuums' tags give the result for each room.

### 3.5.6 A walk with the phone's camera

A person can calibrate the house in three ways: at single spots, with a walk through one room, or with a walk through the house with the phone's camera. The camera walk is an option. One such walk gives many places with their measured height, but only some phones can do it.

- **The phone knows its own place.** The browser gives it through WebXR, in meters and in a coordinate system that starts where the phone started. The phone also measures the distance to what it sees ([WebXR Depth Sensing](https://immersive-web.github.io/depth-sensing/)). No camera image leaves the phone.
- **A line-up connects the phone's coordinates with the house.** The person points the phone at the floor and at the walls, and the engine finds the place at which the measured distances fit the walls of the rooms. The viewer draws the house over the camera's picture, so the person sees whether the two agree, and corrects it. When two places fit about equally well, such as in two identical rooms, the engine asks for the room.
- **The engine computes the line-up, and not the client.** So a test can run it with recorded distances and without a phone.
- **The person walks with the device in the same hand as the phone,** because the engine uses the phone's place and height for the device. The screen says that before the start. So the height of such a point is measured and not the usual one.
- **The engine creates one point for each cube of 0.5m.** A point needs two scanners with at least three signal strengths each. The place of a signal is between the two nearest places of the phone in time. The engine does not use a signal when the camera lost its place, when the two places are more than 0.5s apart, or when the phone jumped.
- **One walk can go through several rooms and floors,** and up the stairs. The engine leaves out each place that is in no room, and each place on a floor whose floorplans nobody measured.
- **The screen shows the points in the house before the save,** with the count of the points that the engine left out and why. A correction of the line-up moves all points of the walk, even after the walk.
- **The track and the signals of a walk are only in memory** until the save. When the connection breaks for a moment, the phone keeps its track and sends it later. When the page closes, the engine discards the walk.
- **The engine says at once when something goes wrong:** when no signal from the device arrives any more, such as after a change of its address, or when the camera's floor moved away from the floor of the house.
- **A saved walk is one act and one row** (`calibration_walk`). So a person can undo it or delete it at any time. A second walk adds points and replaces none.
- **The score of the calibration treats the points of a camera walk like single spots.** It leaves out each point within 1.5m of the tested one. It cannot leave out the whole walk, because a house can have only that one.

## 3.6 Captures

A capture records the input and the output of the solver. So a change to the solver can be scored later with the data of a real walk.

- **Each capture is one SQLite file beside the database.** It holds the signals, the answers, a person's statements, and the house as it was at the start. A replay needs no other file. So a later change in the house, a merge or a restore changes no capture ([4.4.5 Positioning](./04_DATABASE.md#4.4.5%20Positioning)).
- **The input is the signal strengths before the smoothing.** The smoothed signal strength is an output, and a replay must compute it again.
- **The state of the filters at the start** is part of the recording. Without it, the first solves of a replay are noise.
- **For a device with a fixed place, the engine shows that place.** A score uses the answer that the solver computed, and not the fixed place.
- **The recording starts after the first solve,** and it says how many solves it holds.
- **A person marks a new room a little after they walked through its door.** So a score leaves out the first seconds around each mark.
- A capture stops by itself when it reaches its time limit or its size limit.

## 3.7 Jobs

A model fit, a test of the calibration and the geometry of an import take seconds or minutes. Each one runs in a child process with a lower priority. It reports its progress on a topic, a person can cancel it, and it writes its result in one step at its end. When the engine stops, it ends each job.

## 3.8 The load on the machine

- The engine runs at a lower priority than Home Assistant.
- It checks its own memory use every 10s. Above a limit, it removes the unidentified devices that it has not heard for the longest time.
- The choice `CPU Mode` with the value `Dedicated core` binds the engine to one core, where the platform allows it. With the two other values, the engine can use every core.
- Writes wear out an SD card. If the engine wrote a whole history of 5MB every 15s, that would be up to 30GB each day. So the engine adds rows in batches, and it never rewrites the whole history ([4.7 How much the engine writes](./04_DATABASE.md#4.7%20How%20much%20the%20engine%20writes)).

## 3.9 The house

### 3.9.1 Floors and rooms

- **A room represents a Home Assistant area,** and a floor represents a Home Assistant floor. A home with one floor often has no floor in Home Assistant, and that is normal. The engine follows a new name and a move by the id of the area.
- **An area can have no floor, even in a home with several floors.** Its room then has no floor, and a person can draw it on any floorplan. No rule that compares floors uses it. When a person draws the room, it gets the floor of that floorplan.
- **When an area is deleted in Home Assistant,** its room is retired and keeps its outline. The screen lists it. A person then reactivates it, gives its outline to another room, or deletes it.
- **The bridge compares the areas at each start,** because an area can get a new name while PadSpan does not run, and no event then reports it.
- **The engine never merges two rooms because they have the same name.** Only a person merges them. When a new area has the name of a room with no area, the engine creates a second room, and the screen asks whether the two are one.
- **A room that moves to another floor keeps its outline,** with its subzones and the things inside it. The image of the old floorplan stays on its floor. When a person changes the floor in PadSpan, the bridge writes the change into Home Assistant first, so the two never differ.
- **The same id does not prove that two areas are the same place.** Home Assistant builds the id of an area from its name. So a new area with the name of a deleted one gets the same id, and it can be a different place. The engine creates a new room, and the screen offers the retired one.
- **The order of the floors decides the loss of the signal between them.** Home Assistant can give a floor a level. When it has none, the engine guesses the order from the name, and the screen asks for the level.
- **A room can have its own bottom and top,** such as a tall hall or a sunken room. They do not change those of its floor. A gallery inside a hall is a separate floor with its own bottom.
- **The engine reads from the type of the space whether a room is outdoors,** and not from the name of its floor. A list of floor names would work in only one language.

### 3.9.2 The starter house

When a home has no floorplan, a person can ask for a starter house. It has one box for each area, and people and devices appear in the boxes at once. Each box stays marked as a box, so the setup still asks for the drawing, and a real outline then replaces the box. When a person changed a box, the engine never replaces it.

### 3.9.3 A floorplan

- **An image can be stretched.** One known length gives the scale. A second length at a right angle to it shows whether both directions have the same scale. If they do not, each direction gets its own scale.
- **The house in meters is what counts.** An image only helps to draw it. When a person deletes a floorplan that was measured, its rooms and its calibration points stay ([4.3 Places](./04_DATABASE.md#4.3%20Places)).
- **The place of a thing decides which floorplans show it.** The database stores no link from a thing to a floorplan. So a person can drag a thing to another floorplan or to another floor.
- **When a person changes the place, the size, the rotation or the shear of a floorplan, they choose what moves:** only the image, or the image with the things on it. Before the save, the screen lists the things, and it lists the calibration points separately ([4.3 Places](./04_DATABASE.md#4.3%20Places)).
- **A crop of the image only says which part of it shows.** The image, its placement and each place on it stay as they are. So a person can take a crop back at any time.
- **A rotation of the image is a rotation of the floorplan on its floor.** The person chooses what moves, as for every other change to the placement.
- **A line-up with a floorplan of another floor moves the whole floor.** The place and the rotation of the floor in the house change, and everything on the floor stays where it is on the floor.
- **A person can replace the image.** The known lengths, the content of the old file and the suggestions belong to the old image, so the engine deletes them. The placement stays only when the new image has the same proportions and the person says that it shows the same area. Otherwise a person lines up the new image before they draw on it. The rooms and the things keep their places on the floor, because a person measured them.
- **When an AI lines up an image, only the image moves.** Each thing on the image keeps its place.
- The engine refuses a line-up that puts more than half of the floorplan's calibration points outside the image.

### 3.9.4 A file from another program

- **A file can have no unit, or the wrong one.** An Easy Floorplan file has none, and the header of a DXF file can say meters while the drawing is in feet. So the engine checks whether the size is plausible for a house, and it asks before it draws.
- **The engine reads a DXF file of a room scan by its layers.** The walls have their own layer, which holds most of the lines. A program that reads all lines would take the dimension lines and the furniture for walls. In an architect's drawing, the wall layer is only a small part, and the engine reads the file like any other drawing.
- **A room in a file is only an outline, and it never creates a room.** A person assigns each outline to an area.
- **Two rooms can fit a scan equally well.** The engine then asks which one it is.
- The person sees a list of everything in the file that the engine does not use.

### 3.9.5 The map of a vacuum

The engine has one model for all vacuums, with the words and the units of Valetudo, the open software for robot vacuums. For each manufacturer, a driver in the bridge translates the manufacturer's data into this model ([9.5.6 Vacuums](./09_BRIDGE.md#9.5.6%20Vacuums)). A map is in cm, with its origin at the top left corner and y down. It has layers of the types `floor`, `wall` and `segment`, and points, lines and areas such as the dock or a carpet.

- **A line-up gives a map its placement on a floor.** The map then moves with that floor. The placement has four numbers: the x, the y and the z of the map's origin, and the rotation. The vacuum's laser measures real lengths, so a map needs no scale.
- **What the vacuum recorded stays on its map.** This is its path, its standstills with their calibration points, its Wi-Fi signal strengths and the score spots. The engine computes their places on the floor from the placement. So a new line-up updates only one row, and it also corrects the earlier outings and the calibration.
- **The engine computes two results again after each new line-up:** the radio model, and the part of the floor that the vacuum can reach. Both are only in memory. An old calibration point from the upgrade can lack a standstill. It has its own place, and the engine moves it by the difference between the two placements.
- **When a person undoes a line-up,** the map gets its earlier placement back from the configuration changes, and the engine computes the two results again. If there is no earlier placement, the map has no place in the house, and the engine uses nothing on that map until it has one.
- **A score spot never moves on its map.** The scores need places that the calibration never used. If the spots were stored in the house, a better placement could move a calibration point into such a spot.
- **A map moves with the rooms that it covers.** When all of these rooms move by the same amount, the map moves with them. When only some of them move, the engine lines up the map again, and a person checks it.
- **A segment is not a room.** A person can split a room into two segments, and a segment can cover two rooms. So a segment has a room only when a person assigned one. For every other segment, the engine computes the room during each read, and nothing stores it. So an automatic match never replaces a person's choice.
- **After a split, a merge or a new map, the same number can name a different segment.** A preset that references the old segment is then out of date, and a person corrects it.
- **A floorplan can show the map of a vacuum.** It has the place of the map. A person who moves the image lines up the map with the same act.
- **The engine lines up only a map that the vacuum saved.** The vacuum draws an unsaved map again during each run, and that map can have a different rotation. The vacuum saves a map when it returns to its dock by itself.
- **The engine lines up a map by itself only when it is sure:** the fit is good, nearly all of the vacuum's floor is inside the rooms, and no other floor fits nearly as well. In every other case, a person checks the line-up and accepts it.

### 3.9.6 What a vacuum's map says about furniture and floors

- A shape counts as furniture only when two maps from different cleans show it. A chair can be in an unusual place for one day.
- A carpet smaller than 0.3m² is a sensor error. A carpet counts as wall-to-wall only when it covers 85% of its room.
- When a vacuum names one floor type for each room, it often gives only its default, and the screen says so.
- A vacuum measures a doorway narrower than it is, so the viewer draws it at least as wide as a door.
- **When a person chose a floor type, a vacuum's data never changes it.**

### 3.9.7 A proposal that waits for a person

A line-up and an outline from an AI are proposals. A person checks them, sometimes minutes or days later. The doors and the windows of a file do not wait. A person picks them during the import, and the engine stores only these.

- **The house can change in the meantime.** So a proposal records the data from which it was computed, and the engine refuses to save it when that data changed.
- **When a proposed door already exists, the screen offers to change that door,** and never creates a second one.
- **When an outline leaves half of a room's calibration points outside, the screen does not select it in advance.** The person sees the count for each room.
- **The undo of a whole session does not change later work** ([4.5.2 The configuration changes](./04_DATABASE.md#4.5.2%20The%20configuration%20changes)).

### 3.9.8 The sessions of an AI

A session has one of four types. The type says what the AI reads, what the session asks, and what it suggests:

| The type | What the AI reads | What the session asks | What it suggests |
|---|---|---|---|
| `scale` | One floorplan | Nothing | A known length, with its two ends |
| `line_up` | The floorplans of one floor | At most 3 questions: whether it read a printed length correctly, and where one corner of the house is on two floorplans | For a floorplan, a new placement or another floor |
| `rooms` | One floorplan, twice or more | Nothing | Rooms, doors and windows |
| `stairs_and_lights` | One floorplan | Nothing | Stairs, their railings and the types of lights |

- **A question is about the next step of the session, and a suggestion is about the house.** The answer to a question only helps the engine to compute a better suggestion. So a printed length in a question never becomes a known length of the floorplan.
- **For the rooms, the screen selects in advance only what two reads found.** Each suggestion holds the count of the reads that found it.
- **The same read is never paid for twice.** The AI gets the part of the image that shows, in the quarter turn that is nearest to its rotation in the house. The engine stores the hash of both with the answer. When a later session needs the same read by the same AI, the engine uses that answer. A small correction of the placement changes no hash.
- **An accepted suggestion is one act,** and all acts of a session are one group. So a person can undo one suggestion or the whole session.
- **A read that failed can have an answer too.** The engine uses the part that the AI gave before the failure.

## 3.10 Guests

A person can lend a tag to a guest for a stay.

- **The guest's name belongs to the stay, and not to the tag.** The tag's entity stays the same for every guest, so an automation continues to work.
- **A guest who only passes a doorway was not in the room.** So the engine sends the notification for a room that is off limits only after the guest was in it for half a minute.
- **While the stay runs, the tag's own notification rule is off,** and the stay sends its own notifications. Home Assistant's own list of notifications is a recipient like a phone, through [the action `notify.persistent_notification`](https://www.home-assistant.io/actions/notify.persistent_notification/). So a person chooses it for a stay, a device or the alarms in the same list.
- **People forget to end a stay.** So it ends by itself when nobody heard the tag for a week.
- **The stay keeps its own record of the time in each room.** The engine writes this record during the stay, in addition to the history. The summary of the stay is a query of these rows: the first arrival, the last departure, each absence, and the time in each room. So the summary stays right when the engine deletes old history, and when a person deletes the tag.
- The name of a guest is never in a usage report or in PadSpan's own backup. While `Enhanced security` is on, only an administrator sees the name in the viewer.
- **A beacon does not warn the person who carries it,** and in many countries it is illegal to track a person without their consent. So the screen asks the person to tell their guest.
- An AirTag cannot be a guest tag. The guest's phone warns about it, and it plays a sound when it is away from its owner.

## 3.11 The record of each device nearby

A home can record which devices its scanners heard, so that a person can search the record after a break-in. It also records neighbors and people who pass by.

- It is off until an administrator turns it on and confirms it.
- **The time limit of the record still holds after the recording is turned off,** and one button deletes the whole record.
- A search that goes back before the start of the recording says so. The row of the configuration key that enables the recording says when the recording started.
- Most phones change their address, and an address can be faked. So a result is a lead and not a proof.
