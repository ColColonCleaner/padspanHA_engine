# 7. The upgrade

An upgrade takes a home from one version of PadSpan HA to a newer one, with all of its data. Between two versions with an engine, it runs the steps of [5.6 Migrations](./05_SQLITE_RULES.md#5.6%20Migrations). This document describes the other case: the upgrade from **the pre-engine version**, which keeps its data in store files of Home Assistant and has no database.

> [!NOTE]
> No code for this upgrade exists yet, and no store file of a real home went through the schema. The rules here follow the schema, so they change with it.

## 7.1 What a person sees

1. They make a backup of Home Assistant, update as always, and restart Home Assistant.
2. The engine finds store files and no database. It reads the files one time and fills the database.
3. The bridge gives each entity its new unique id. Each entity id stays, with its history and its automations.
4. The screen shows one time what the upgrade left out or changed.

### 7.1.1 What stays the same

- each entity id, and each event and action with its fields
- each address of a screen that a bookmark or a wall screen holds
- the choices that a browser holds
- the name of each command that acts, where the thing that it acts on has the same word

### 7.1.2 What changes

- A room, a floor and a device have an `id`, so a command names them by it and not by a name.
- The solver runs each second. A home whose stored interval is 5s, the default of the pre-engine version, gets the new default. The store file cannot say whether somebody chose the 5s. Each other value stays.
- Live data comes by a stream, in place of the commands that a screen repeated.

## 7.2 What the engine reads

| What | Where, below Home Assistant's config folder |
|---|---|
| The stores, one JSON file for each | `.storage/padspan_ha.<name>` |
| The recorded paths of the devices | `.storage/padspan_ha.traceback_segments/` |
| The captures | `.storage/padspan_ha.capture_sessions/` |
| The images of the floorplans | `padspan_ha/maps/`, and `www/padspan_ha/maps/` in a home that never ran the version 0.38.143 or a later one |

Some files are not for the engine:

- The stores of a feature of the bridge stay with the bridge, such as the licence and the sign-in data of a robovac.
- The settings are one file with keys for both parts. The engine takes its own keys. The licence key and each key of the bridge go to the bridge, and never into the database.
- A file `padspan_ha.<name>.unreadable.<time>` was set aside because nothing could read it. The report names it, and the upgrade does not use it.

## 7.3 The rules of the run

### 7.3.1 One time, whole, into an empty database

The upgrade runs in one transaction into a database with no row. A stop in the middle leaves an empty database, and the next start begins again. It never adds to a home that already has rows.

### 7.3.2 The store files stay as they are

The engine opens the files to read, and it changes and deletes none. First it puts a compressed copy of each file that it takes into `padspan_ha/pre-upgrade/`, because a person who goes back for a day changes the files. The copy of the settings holds the engine's keys alone, so no licence key and no sign-in data gets into the engine's folder. A factory reset removes both ([8.7 The factory reset](./08_BACKUP_AND_RECOVERY.md#8.7%20The%20factory%20reset)).

### 7.3.3 A later start never goes back to them

`upgrade_store_file` holds one row for each file, with its hash. After a finished upgrade, no start reads a store file into the database. A file that changed since then gets one line in the log and a repair issue, and it stays unread.

### 7.3.4 One form of the files

The upgrade takes the files as the last pre-engine version writes them. A file of an earlier one stops the upgrade with a message: start the last pre-engine version one time, and then upgrade again. That version brings its own files up to date.

### 7.3.5 A failure changes nothing

The engine reads each file before it writes the first row. When one cannot be read, or when the upgrade has a fault, the database stays empty, the files are whole, and a repair issue names the file and the reason. A home that starts without its rooms would look like a lost home.

A person then has two ways. They repair the file, such as from a backup, and the upgrade starts again. Or they say that it goes on without the file: its row then has the result `unreadable`.

### 7.3.6 Nothing goes in silence

`upgrade_omission` holds each record that the upgrade left out or changed, with a sentence for a person. The screen shows this list one time, and Settings keeps it. A person must not find a moved floorplan by accident.

A test holds the rule for each store: each record of the file is a row, or it is on that list.

## 7.4 General rules for a value

- A value in a wrong form gets the form of the schema where that is possible, such as an address with no colons. Where it is not, the upgrade makes no row and lists the value.
- A number outside its range goes to the end of the range. A word that no list knows becomes `not known` or the default, and the report names it.
- A setting that no code reads is left out.
- A mark that a step of an earlier upgrade ran is no setting. The engine reads it where a rule here needs it, and it stores none.
- **A place that a person measured wins over a place that a program guessed.**

## 7.5 The house

### 7.5.1 Floors and rooms

- **A floor** is known by the id of Home Assistant's floor, or by a word of PadSpan's own. The bridge sends the list of Home Assistant's floors before the upgrade starts. An area with no floor is normal in a home with one floor. In each other home, its room has no floor until a person draws it.
- **A floor with no storey number** gets its place in the order from its name, and the screen asks for a level in Home Assistant. The number decides how much signal a floor takes.
- **The height of a floor that a person set** stays. Home Assistant has no such value.
- **A room** has its name as its key in the store files. The upgrade makes one row for each room and links it to the area of Home Assistant with that name. Each other row then names the room by its `id`.
- **A name that no area has** comes from a rename while PadSpan was not running, or from a record of the past. It becomes a retired room, with the floor where the record gives one. So no record of the past loses its room.
- **Two rooms with one name** never become one.
- **A home that uses no areas** has the layout source `Standalone`. Its rooms have no area, and the bridge asks for them later.

### 7.5.2 Floorplans

- The bytes of the image go into the database. A floorplan with a missing file keeps its size and has no row for an image.
- A floorplan with no scale gets a provisional place over the rooms of its floor.
- A mirrored floorplan gets the same place as a turn and a shear, because each length in the schema is above 0.
- **The tie between two floorplans** and the edges that an image got for the things of another one are left out. Each floorplan has its own place in the house now, and no thing needs a larger image.
- A correction of a floorplan becomes an act in the history, so a person can take it back. Which room of the house a scanned room is goes to the scan itself.
- **The sessions of an AI** come along with their reads, also an open one, because a read costs a person money. The newest one of each kind keeps its undo. A suggestion that a person called wrong stays, so that it does not come again.
- The text that a person could give a floorplan or a calibration point is left out, because no screen shows it.

### 7.5.3 Drawings

- **A room with a drawing on several floorplans** has one outline in the house. The report names each drawing that differs from it.
- **A round room or subzone** becomes two corners: its centre, and a point on the circle. Its wall has one colour. Where a person gave parts of a round wall colours of their own, the wall takes the colour of the room, and the report names it.
- **A colour** in another form than `#rrggbb` becomes `none set`, and the report names it.
- **A material** that is no word of the client goes to the end of the barrier's name, and the barrier has no material.
- **A door or a window** can stand in two store files, one for the map and one for the 3D house. The upgrade makes one row for it. Where two lie on one line and have one type, they are one, and the entity comes from the map and the look from the 3D house.
- **A placeholder box** for a room that nobody drew stays marked as one with `starter_house`, so the drawing step stays open for it.

## 7.6 Devices and receivers

- A device with a name or a mark from a person becomes a known device. Each other one becomes an address with no device, or a device that nobody identified.
- A proof with no time gets the time at which the address was first heard.
- One iBeacon identity on several devices gets one row, and a link to each of them.
- A receiver with several marks for `out of use` takes `lost` first.
- A device that is both followed and ignored stays ignored, because the pre-engine version already drops what it hears of an ignored device.
- An alert with no switch and no target gets no row.

## 7.7 Entities, rules and the 3D house

- Each entity id makes one row of `entity`, or finds it.
- An entity that a setting names becomes a row of `setting_entity`. It must still fit the rule for its job, such as a sensor for weather warnings that is no leak sensor. One that does not fit goes to the report.
- **A device of Home Assistant can hold entities of PadSpan and of another integration.** Before Home Assistant 2026.8, two integrations that gave one Bluetooth address got one device. It stays one after the upgrade. So the bridge finds its entities by their unique id, and it never takes such a device as its own.
- An automation that can never run is left out and listed: one with an unknown trigger or action, or one that fits no device.
- **An automation that names its device by a text** becomes one rule for each known device with that name. A name decides nothing after the upgrade, so a device that gets the name later gets no rule.
- A rule with several values becomes one rule for each value, in the same order.
- A run of lights with no direction or no points gets no row, because no screen draws it.
- **An imported furniture library** gets its rows from its `catalog.json`. The files get their hashes as names. A piece that names a model by its number in the list finds the model there. A piece whose model is gone shows as a box, and the report names it.
- **A shared piece of furniture** keeps the id of its share. The owner token and a share that waits go to the bridge's own store.
- **What a person set up for lights** moves from the stores of the integration into the database: the lights of each room, the power teams, the WLED lights with their looks and teams, and the marks of the sensors. What runs at that moment stays with the bridge. A team that names an entity of another kind than a light or a switch is left out and listed. A WLED light keeps its hardware address as its key.

## 7.8 Calibration

- Each point gets one sender. A point of a device that is gone gets a sender with no device, one for each key, because the strength of a sender comes from its points.
- **A point that came by itself from a pinned beacon keeps its mark `automatic`.** Nothing can prove today that the beacon was at its place then. So a person can find these points and remove them together.
- The last result of the calibration test is left out. A person runs the test again.
- A point of a robovac names its outing, so a person can still take the points of that outing out.

### 7.8.1 Robovacs

The pre-engine version keeps one store for each robovac, and its records of the cleans apart from it.

- **A link to a floorplan** becomes a map with one line-up. Its six numbers become a place and a turn. Where they also hold another scale or a slant, the report says so, and the screen asks for a new line-up.
- **A place of an outing** stands in the house in the old store. It goes back onto the robovac's map through the link that gave it. Where the store does not say which link that was, the outing keeps its times and loses its places, because a guess would be wrong with no sign of it.
- **A direction in a robovac's own axes** becomes one on its map.
- **A room location run and a clean** each become an outing. The stops of a run become standstills of the type `target`.
- **The room of a segment** gets the word `line_up`, because the store does not say whether a person confirmed it. The screen shows the pairs, and a person can correct each one.
- **A preset names rooms by their names.** Each name finds its room, and a name that finds none goes to the report with the preset.
- **A rename or a delete of a room did not reach these stores.** So each name in them can be out of date, and the upgrade treats none as proof.
- **The switch for the room offsets** was one for each robovac, and one that was on was enough. It becomes one setting of the home, and it is on where one of them was.
- **A candidate for a calibration point that waited for a person** is left out. The robovac gives it again when it next stands there.
- **The furniture shapes** are left out. The engine finds them again after two outings.
- The address and the sign-in data go to the bridge's own store, under the new `id`.

## 7.9 History

- Two changes of room that follow each other become one span.
- A record of the past can name a room that no longer exists. 7.5.1 says what happens to it.
- **The stay of a guest comes along with its whole report.** The pre-engine version kept sums and counts, and not each time in a room. So the first arrival, the last departure, the two counts and the time in each room go to `guest_stay_upgrade_total` and `guest_stay_upgrade_total_room`. The report adds them to the new rows, also for a stay that runs at the upgrade. An old visit to a room that is off limits becomes a row of half a minute. A room that the home no longer has is a retired room, so the report keeps its name.

## 7.10 The bridge's part

1. The engine writes into `upgrade_key` which key became which `id`.
2. The bridge reads it one time and gives each entity of PadSpan its new unique id in Home Assistant's registry. The entity id stays, and so do the name, the history and the automations.
3. The bridge writes the new ids into its own stores.
4. It tells the engine that it is done, and the engine empties the table.

A stop between two of these steps does no harm, because each step can run again.

## 7.11 The way back

A person restores the backup of Home Assistant from before the upgrade. That brings back the code, the store files and the registry of the entities together.

The store files also stay on the disk. But the entities have their new unique ids in the registry by then. So the pre-engine version alone, with no restore, would make a second entity beside each one.

## 7.12 The import from PadSpan Bright

PadSpan Bright is another product, the edition with lights alone, so its data comes by an import and not by an upgrade. A home that has it can bring its house along: the floors, rooms, walls, lights, floorplans, settings and the 3D house. The import uses the rules for a value and for the house above, and these three:

- It runs only into an empty house. Where the house has a floor, a room or a floorplan, the screen offers nothing.
- A snapshot of the database comes first.
- It changes no file of PadSpan Bright.

## 7.13 The tests

- Each store has a made-up file with each case of its rules. A script writes these files, and no file holds data of a real home.
- A test stops the engine in the middle of the upgrade and finds an empty database.
- A second start changes nothing.
- A run on a private copy of a real home happens on the owner's machine alone. Its output names the store, the kind of difference and the count, and never a value.
