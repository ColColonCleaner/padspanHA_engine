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

### 3.2.1 Three paths of a report

A report arrives on one of three paths, and each path counts in another way:

| Path | What it is | How it counts |
|---|---|---|
| The general callback | Home Assistant reports an advertisement | It is a sample of the signal and a sign of life |
| The callback of one address | Home Assistant reports each packet of an address that the bridge follows | It is a sample of the signal |
| The list of a receiver | The bridge reads what a receiver holds | It is a sign of life with the receiver's own time. It is no new sample |

A receiver that reports over MQTT, such as an ESPresense node, sends its own message. The bridge passes the message on, and the engine reads it.

### 3.2.2 Two times of one report

A report has the time at which the receiver heard it, on the bridge's monotonic clock. Its age is the difference to the clock of the newest batch. No age is stored, because an age changes with time alone.

### 3.2.3 The limits

A home next to a busy street hears tens of thousands of devices that nobody follows. The memory grows with each device that the home hears, and not with each device that a person follows. So each store in memory has a limit of its own:

- the reports of each address
- the addresses that no device owns
- the devices that nobody identified

A limit drops the address that the home heard longest ago, and it never drops a thing that a person named, followed, placed or lent. Each drop is counted. The switch `Low-memory mode` lowers the limits for a machine with 2GB. A new limit needs a measurement on a real install first, because a guess can be wrong by a factor of 40.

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

The engine also guesses, such as when a new address appears at the place and time at which another one went silent. The screen shows a guess as a guess. No calibration uses it, and a proof ends it. A person can refuse a guess, and the engine does not guess it again.

- **A changed address** is the same device only when four things fit: the kind of the device, the end of the old address, the start of the new one at that moment, and the place. Two tags that lie together and change at once stay apart. A tag that changed out of range comes back as a new device.
- **One iBeacon identity can be several beacons,** because a pack can ship with one. The engine separates them when it hears two addresses with it at the same time for ten minutes, or when a person names two of them.
- **A phone and its watch** are two devices and one person. The count of people counts two devices as one person when each receiver hears both at nearly the same strength.
- **Keys at home are no person.** The count leaves out each device that nobody carries as their phone, watch or tag. A nameless phone counts only when two or more receivers hear it well, because a neighbor's phone comes through the wall.

### 3.3.3 Is an address in use

Whether one device rotates or two devices send one identity depends on one question: does the old address still send? The engine measures that. An address is in use when the home heard it send again after the other one appeared.

- The look of an address answers nothing. Each rule by its look has a known group of false results.
- A list of the addresses of the last minute answers nothing either. A device that changes its address each 1.3s has many addresses in it.
- After a start, the engine heard no address send again. It then says `not known yet`, and it stores no mark of an earlier run. A stored mark would state something that this run never observed.

## 3.4 The solve

A solve gives each device its room, its floor and its place. It runs one time each second by default. A person can set the interval from 1s to 60s.

### 3.4.1 What a solve works with

The engine creates the input of a solve in one step at its start, and nothing changes that input ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)). The input holds, for each device, the newest report of each receiver. One solve can hold reports of 0s, of 2s and of 5s from three receivers, and that is normal. No slow receiver slows the solve.

A report counts while it is at most 10s old. A receiver that sends its list more seldom has a longer limit, one that fits its own interval. The limit is a time and not a number of solves, so another solve interval changes nothing. The filter of a receiver's level takes each report one time.

The longer limit is for a receiver with a regular list, such as one with Tasmota, which sends its list each 10s at the fastest. The engine measures the interval between the lists. The limit is one and a half times that interval, as a proposal, so it is 15s for a Tasmota receiver at its fastest. The test of the solver with receivers of different rates decides the factor. The screen names a receiver with a longer limit, because its devices show a move later.

A source with no regular interval keeps the 10s, so it cannot hold a room. A sensor that sends only on an event is such a source, and the screen names it.

### 3.4.2 The steps

1. **Smooth** each receiver's level over time, for each device.
2. **Correct** each level by the offset of its receiver, and leave out each level below the receiver's lowest level.
3. **Place** the device: from the calibration points that look like the present levels, and from the distances to the receivers where three or more of them have a place.
4. **Choose the floor** and the room, with the building elements and the floors between the device and each receiver.
5. **Hold** the answer against single wrong solves, by a vote over a time.

Each answer has a confidence. A screen can show it as a percentage, or as the radius of a sphere in which the device is. The radius needs a method of its own, and that method is not designed yet.

### 3.4.3 Counts and times

A rule that counts solves changes its meaning with the solve interval. So each limit in the solver is a time, such as `for 15s`, unless the count itself is the point. Each such rule has a test at an interval of 1s and at one of 5s.

### 3.4.4 Missing evidence

No report is no weak report. A receiver serves many devices, so when it goes silent, a rule that mixes the two moves a whole home at once.

- **A rule takes its evidence from a window, and never from one solve.** A solve with no report adds nothing to the window. It does not add a low value.
- **When the best receiver goes silent,** the next one can be 25dB to 30dB weaker. The device did not move by that.
- **The answer with the larger harm needs more evidence.** `The device is outside` stops the solve inside the house. So it needs a whole window, and one good report ends it.

### 3.4.5 Outside

A device on the property and outside the house is heard by many receivers weakly and by none well. The strongest of these weak levels still names some room at the edge of the house. So the engine asks first whether the house hears the device well enough:

1. The calibration points show how strong the best receiver is at the worst indoor spots. That level is the limit of the house's own coverage. It comes from the home's own data and is no constant.
2. A device whose best level stays below that limit for a whole window is outside.
3. Where an outdoor receiver hears it, its area is the room. Where none does, the engine names no place in the house, because each such place would be wrong.

With too few calibration points, or with no outdoor floor, the rule does nothing.

### 3.4.6 Floors

- The floors between a device and a receiver decide the loss of the signal. Their number is the difference of two storey numbers. So two floors at one height, such as the garden and the ground floor, have one number.
- Each place has a z, which counts from the surface of the ground floor. A person types the height of a receiver above its floor, and the engine computes the z from it. One default height for each floor fits no house exactly, and its error adds up from floor to floor. So the screen asks for the real one.
- A solve that picks one floor and then favours it feeds its own error. So the solver keeps the second best floor too, and it changes when the evidence for the other one lasts.

### 3.4.7 The answer names its reason

For each device the engine keeps why it is in its room: the receivers, their levels, the method and the rule that held or changed the answer. A person asks for it, and a report on a wrong room holds it. The engine also keeps the inputs of the last minutes, because a person reports a wrong room after the device moved on.

### 3.4.8 What the receivers allow

| The home has | The engine can say |
|---|---|
| One receiver with an area | Home or away. A room would be a promise that it cannot keep |
| Receivers in two areas or more | The room of the receiver that hears the device best. This needs no floorplan and no scale |
| Three receivers or more with a place on one floor | A place between them, and so a room with no receiver of its own |

A receiver with no area gives no room. The engine still names the devices that only such a receiver hears.

### 3.4.9 What moves a device and what holds it

- **A new room needs a lead that lasts.** The default is 40s, and a clear move needs half of that. Two rooms can be some dB apart, and a receiver with a printed antenna then changes the answer at random.
- **A device that nobody hears keeps its last room** until the away time is over. The engine never solves it again from old reports, because it would drift to another room or floor.
- **A gap on the screen is another setting than the solve.** A room can stay on the screen through a gap, and that never changes the vote.
- **A thing that nobody carries** can keep its room for up to 48 hours. Keys on a table do not leave because they are silent.
- **Beside an open stairwell,** a receiver upstairs can hear a room below better than the receiver there. So the floor changes only when the loudest receiver of the other floor leads by 8dB for some seconds, and it goes back when that lead is below 4dB.
- **A steel door** takes signal only while it is shut. Its sensor must say the same for some seconds before the loss changes, or a loose contact moves people between rooms.
- **A receiver on an outside wall hears the street.** It has a lowest level of its own. The levels below it stay out of the solve and out of the count of people, and each list still shows them.

### 3.4.10 The health of a receiver

Most wrong rooms come from a receiver that is silent or that has the wrong area, and not from the solver.

- **A receiver is silent** when nothing came from it for 10 minutes.
- **A receiver can be online and hear far less than usual.** The rooms near it are then wrong, and the check for silence does not find it. So the engine compares the count of its messages with its own usual count, while the other receivers are fine. A restart of the receiver often helps.
- **A figure on the reliability of a receiver** says how often it agrees with the others. The solver does not use it.
- A receiver that a person marked as lost or switched off starts no warning. After 3 days, an administrator sees one line about a receiver that is switched off and still works, because people forget it. Nothing turns it on by itself.

### 3.4.11 The count of people

The engine counts people and never devices.

- **A known person is a person entity of Home Assistant that is home.** Two such entities with one tracker are one person.
- **A person who is home and has no room can be the one with a phone that nobody claimed.** So the engine takes the two as one person, and it does not count them twice.
- **A room with a sensor for occupancy and nobody placed in it** raises the possible range, and not the count, unless nobody is known at all.
- **A motion sensor that stays on for more than an hour is stuck,** and it does not count.

### 3.4.12 Where a person is

A person can have several devices, such as a phone, a watch and a tag on the keys. The engine places each device. It then chooses one of them for the person, and it computes that choice again with each solve. No row holds it.

**The device that moved last gives the person's place.** A device that lies somewhere sends as often as one in a pocket, so neither the newest report nor the strongest signal says who has it. A device that changes its place does say it, because somebody moves it. [Home Assistant's own `person`](https://www.home-assistant.io/integrations/person/) takes the tracker with the newest update. That answers whether the person is at home, and not in which room.

1. **The candidates** are the person's devices that are at home and that the solver placed. A device that a person gave a place is none, because it is a beacon at that time.
2. **A move** is a new room by the rules of [3.4.9](#3.4.9%20What%20moves%20a%20device%20and%20what%20holds%20it), an arrival at the house, or a new place in the same room that is farther away than the device's own error at rest. An answer that jumps between two rooms is no move. So a phone on a table between two rooms does not take the person back.
3. **Devices at one place** are with the person together. The one with the smallest error gives the place.
4. **The choice stays** until another device of the person moves. A person who sits for three hours with no move of any device stays where the last one stopped.
5. **When the chosen device goes silent,** the next one takes its place only when it moves. Until then the person has the last room of the chosen device, and after the away time no room. The person is still at home while any of the devices is, because an empty battery looks the same as a departure, and a wrong `away` can switch an alarm on.
6. **Each answer names its device and its reason,** such as `the watch, moved 2 minutes ago`. When no device of the person moved for a long time, the screen says for how long, and it lists where each other device lies.

- **What the engine cannot know:** a person who walks with no device stays at the last one, and a child who takes the phone takes the person along. The screen shows the device, so somebody sees why.
- **The past has the same rule.** The start of a row in `history_room_span` is a move. So the rooms of a person in the last week are a query of that table over the person's devices.
- **After a restart** the engine reads the last move of each device from the history, so a phone on a table does not win by being heard first.
- **One device has one person.** A device that two persons share, such as a car key, says of neither where they are.
- **The limits of a move are measured, and not chosen.** The recorded walks give them, with one device that lies still and one in a pocket.

## 3.5 Calibration

### 3.5.1 A point

A calibration point is a known place with the levels that each receiver heard there. It comes from a person who stands at a place, from a device with a fixed place, or from a robovac that stands still.

- A point needs at least two receivers, and enough samples from each one. A point with one receiver fits many places, and it pulls other devices to its own.
- The engine keeps the count and the spread of the samples, so a poor point counts less.
- An automatic point references the device from which the engine created it. When a person clears the device's fixed place, the engine can delete exactly these points. These points are off in a new install, because nothing proves that the device still lies at its place.
- **Each sender has a strength of its own.** One level of a strong tag and of a weak tag means two distances.
- **Many points at one spot count as one look at that spot.** A beacon that lay there for a day would outweigh the rest of the home.
- **After a receiver moves, the points near it are wrong.** So the engine compares two measurements of one spot from different days. Where a receiver's level steps at a date and the levels of the others do not, that receiver changed at that date, and the engine names the points from before it. A new place on the floorplan proves no such change, because a person often only corrects the drawing. It looks at the receivers first and at the points second, because a moved receiver makes good points look bad.
- **A receiver in the wrong room shows in the points.** When most of the spots that it hears best lie in one other room, the engine asks. It never changes the area itself. A room with no points cannot be told from the next one, so the engine asks only when the receiver's own room has some.
- **A device that moves gets no fixed place,** also when a person ticks it. A phone with a key and a followed tag are such devices.
- **The engine never creates a point again that a person deleted.** This holds for a later rule, for a new choice for the points of a robovac, and for the undo of another act. Only the undo of that delete creates it again.

### 3.5.2 A test holds out whole places

Two measurements from one spot are nearly the same. A test that leaves out single ones then finds their twins, and it looks almost perfect. So a test leaves out a whole spot, a whole visit or a whole walk. The score stands beside a simple one: the room of the strongest receiver.

A learned model replaces the one before it only when its score on the places that it did not see is better. A home with too few points keeps what it had. The screen shows this one score, and never a kinder one beside it.

### 3.5.3 Building elements

A building element, such as a built wall or a door, has a loss in dB. The usual published value of a wall is too high here, because the signal also goes round the wall through doors. So the defaults are lower. Metal lath under old plaster is the case in the other direction: it blocks as metal does.

A floor has a loss too. It starts at 10dB, and the engine learns the value for each pair of floors. It does not learn the loss of a wall.

### 3.5.4 A tag on a robovac

A robovac knows its own place, so each standstill gives a known place with a measured signal.

- **The tag can fall off.** It is then still heard, and each later report is wrong. Nobody is asked, because nobody answers. The engine sees it: the levels stay as they are while the robovac goes on. It leaves out what came after the last standstill that is proven, and it keeps the ones before.
- **A margin in dB alone proves no change,** because each home has its own spread. The rule compares with the spread that the engine measured at that spot, on three receivers or more.
- **A robovac that moved in its standstill** gives no point.
- **A person chooses how much these points count.** They never change a point of a person, and a person can delete all points of one outing together.
- **One stop in four goes to a spot that nothing learns from.** Only these spots give an honest score.
- **A correction that the engine learned for a room** ends at once when a receiver, a building element or the radio model changes.
- **One sign that a receiver stands wrong is no proof,** because a wall that is not drawn gives the same sign. So the engine names a receiver only when two of three independent checks agree, or one is very strong.

### 3.5.5 The daily check

One time each day, the engine compares its answers with things whose place is known: the tag on a robovac at its dock and at its standstills, and the calibration spots, each one left out of its own test. An administrator sees how often the floor and the room were right, and at most one thing to do. The check moves nothing.

The engine also learns from rooms of which it is sure. Such learning can learn an error. So it stops in a room where the daily check finds it often wrong, and it starts again when the two agree.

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
- An SD card wears out by writes. A whole history of 5MB that is written each 15s is up to 30GB each day. So the engine adds rows in batches, and it never writes a whole history again ([4.7 How much the engine writes](./04_DATABASE.md#4.7%20How%20much%20the%20engine%20writes)).

## 3.9 The house

### 3.9.1 Floors and rooms

- **A room is an area of Home Assistant,** and a floor is one of its floors. A home with one floor often has none there, and that is normal. The engine follows a rename and a move by the id of the area.
- **An area can have no floor also in a home with several floors.** Its room then has no floor, and each floorplan offers it. It takes part in no rule that compares floors. A person who draws the room gives it a floor.
- **A room with a deleted area** is retired and keeps its outline. The screen lists it, and a person reactivates it, gives its outline to another room, or deletes it.
- **The bridge compares the areas at each start,** because a rename can happen while PadSpan does not run. A list that follows events alone misses it.
- **An equal name never merges two rooms.** Only a person merges them.
- **A room that moves to another floor keeps its outline,** with its subzones and the things inside it. The image of the old floorplan stays on its floor. Where a person gives it the floor in PadSpan, the bridge writes that into Home Assistant first, so the two never differ.
- **An equal id is no proof either.** Home Assistant builds the id of an area from its name. So a new area with the name of a deleted one has its id, and it can be another place. The engine creates a new room, and the screen offers the retired one.
- **The order of the floors decides the loss of the signal between them.** Home Assistant can give a floor a level. Where it has none, the engine guesses from the name, and the screen asks for the level.
- **A room can have a bottom and a top of its own,** such as a tall hall or a sunken room. They do not change those of its floor. A gallery inside a hall is a floor of its own with its own bottom.
- **An outdoor room is one by its kind of space,** and not by the name of its floor. A list of names holds one language.

### 3.9.2 The starter house

A home with no floorplan gets one box for each area when a person asks for it. People and devices show in the boxes at once. Each box stays marked as a box. So the setup still asks for the drawing, and a real outline takes its place. A box that a person changed is theirs, and nothing replaces it.

### 3.9.3 A floorplan

- **An image can be stretched.** One known length gives the scale, and a second one across it proves that both directions agree. Where they do not, each direction has a scale of its own.
- **The house in meters is the truth.** An image is a help for drawing. After the delete of a floorplan that was measured, its rooms and its calibration points stay ([4.3 Places](./04_DATABASE.md#4.3%20Places)).
- **The place of a thing says which floorplans it is on, and no row does.** So a person can drag a thing to another floorplan or to another floor, and nothing is ever off the map because of the image on which somebody first placed it.
- **When a floorplan gets another place, size, rotation or shear, a person chooses what moves:** the image alone, or the image with the things on it. The save lists the things, with the calibration points apart ([4.3 Places](./04_DATABASE.md#4.3%20Places)).
- **A line-up by an AI moves an image alone.** Each thing on the image keeps its place.
- The engine refuses a line-up that puts more than half of the floorplan's calibration points outside the map.

### 3.9.4 A file from another program

- **A file can have no unit, or the wrong one.** An Easy Floorplan file has none, and the header of a DXF file can say meters while the drawing is in feet. So the engine compares the size with a plausible house, and it asks before it draws.
- **A DXF file of a room scan is read by its layers.** The walls have a layer of their own that holds most of the lines. A reader of all lines would take the dimensions and the furniture for walls. In an architect's sheet, the wall layer is a small part, and the file is read as any other drawing.
- **A room in a file is an outline, and never a new room.** A person gives each outline to an area.
- **Two rooms can fit a scan equally well.** The engine then asks which one it is.
- What the engine does not use is on a list that the person sees.

### 3.9.5 The map of a robovac

The engine knows one kind of robovac, with the words and the units of Valetudo, the open software for robovacs. The bridge's driver for each maker turns its own words into these ([9.5.6 Robovacs](./09_BRIDGE.md#9.5.6%20Robovacs)). A map is in cm, with its origin at the top left corner and y down. It has layers of the types `floor`, `wall` and `segment`, and points, lines and areas such as the dock or a carpet.

- **A line-up is three numbers:** the place of the map's origin in the house, and a turn. The robovac's laser measures real lengths, so a map has no scale of its own.
- **What the robovac recorded stays on its map.** These are the ways, the standstills, its Wi-Fi reports and the survey spots. The engine computes their places in the house through the line-up. So a new line-up is one updated row, and it is right for the earlier outings too.
- **Two results are in the meters of the house,** and the engine computes them again at each new line-up: the robovac's calibration points, and the part of the floor that it can reach, which is in memory alone. A point that references no standstill moves by the change between the two line-ups.
- **The undo of a line-up** gives the map the line-up from before it, by the history, and the engine computes the two results again. Where no earlier line-up exists, the map has no place in the house, and no reader counts what is on it.
- **A survey spot never moves on its map.** The scores need places that the calibration never saw. In the frame of the house, a better line-up could bring a calibration point into such a spot.
- **A map follows the rooms above it.** Where each of them moves by the same change, the map moves with them. Where only some of them move, the engine fits the map again, and a person looks at it.
- **A segment is no room.** A person can split a room into two segments, or a segment can hold two rooms. So the engine keeps the reference from a segment to its room apart from both, with what assigned it. A new match never replaces the word of a person.
- **After a split or a merge, or on a new map, a segment is another segment,** also when it has the number of the old one. A preset that references the old one is out of date, and a person corrects it.
- **Only a map that the robovac saved is lined up.** The robovac draws a map that it did not save again at each run, and that map can lie turned. The robovac saves a map when it gets back to its dock by itself.
- **The engine lines a map up by itself only when it is sure:** the fit is good, nearly all of the robovac's floor lies inside the rooms, and no other floor fits nearly as well. In each other case a person looks and says yes.

### 3.9.6 What a robovac's map says about furniture and floors

- A shape counts as furniture only when two maps after different cleans show it. A chair can stand out for one day.
- A carpet below 0.3m² is a speck of the sensor. A carpet is a fitted one only when it covers 85% of its room.
- A robovac that names one floor type for each room often gives only its default, and the screen says so.
- A robovac measures a doorway narrower than it is, so the 3D house draws it at least as wide as a door.
- **A floor type that a person chose never changes by a machine's reading.**

### 3.9.7 A proposal that waits for a person

A line-up, an outline from an AI and a set of doors from a file are proposals. A person looks at them, and minutes or days can pass.

- **The house can change in the meantime.** So a proposal holds what it was computed from, and a save stops when that changed.
- **A door that exists already is offered as a correction,** and never as a second door.
- **An outline that leaves half of a room's calibration points outside is not chosen in advance.** The person sees the count for each room.
- **The undo of a whole session leaves later changes alone** ([4.5.2 The history of the configuration](./04_DATABASE.md#4.5.2%20The%20history%20of%20the%20configuration)).

## 3.10 Guests

A person can lend a tag to a guest for a stay.

- **The guest's name belongs to the stay, and not to the tag.** The entity of the tag stays the same from guest to guest, so an automation goes on.
- **A guest who passes a doorway was not in the room.** The notification for a room that is off limits needs half a minute in it.
- **While the stay runs, the tag's own notification rule is quiet,** and the stay sends its own.
- **A person forgets to end a stay.** It ends by itself after a week in which nobody heard the tag.
- **The stay owns each time in a room.** The engine writes it when it happens, beside the history. The report is a query of these rows: the first arrival, the last departure, each time out and back, and the time in each room. So it stays right when the engine deletes old history, and when a person deletes the tag.
- The name of a guest is in no report on use and in no backup of PadSpan. An administrator alone sees it on a map while `Enhanced security` is on.
- **A beacon does not warn the one who carries it,** and tracking a person without their consent is against the law in many countries. So the screen asks the person to tell their guest.
- An AirTag is no guest tag. The guest's phone warns of it, and it plays a sound away from its owner.

## 3.11 The record of each device nearby

A home can record which devices its receivers heard, so that a person can search it after a break-in. It records neighbors and people who pass by too.

- It is off until an administrator turns it on and confirms it.
- **Its time limit also works after it is off,** and one button deletes all of it.
- A search that reaches back before the start of the recording says so.
- Most phones change their address, and an address can be faked. So a result is a lead and no proof.
