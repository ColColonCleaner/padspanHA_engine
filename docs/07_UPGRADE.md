# 7. The upgrade

The upgrade takes a home from **the pre-engine version** of PadSpan HA to a version with an engine, with all of its data. The pre-engine version keeps its data in store files of Home Assistant and has no database. The upgrade creates the rows of the database from these files one time. A later install of a newer version changes the schema by the steps of [5.6 Migrations](./05_SQLITE_RULES.md#5.6%20Migrations), and no text calls that an upgrade.

> [!NOTE]
> No code for this upgrade exists yet, and no store file of a real home went through the schema. The rules here follow the schema, so they change with it.

## 7.1 What a person sees

1. They create a backup of Home Assistant, install the new version as always, and restart Home Assistant.
2. The engine finds store files and no database. It reads the files one time and creates the rows of the database.
3. The bridge gives each entity its new unique id. Each entity id is the same as before, with its history and its automations.
4. The screen shows one time what the upgrade omitted or changed.

### 7.1.1 What stays the same

- each entity id, and each event and action with its fields
- each key of a device in an event, until a person agrees to the new one ([7.10.3](#7.10.3%20The%20references%20to%20an%20old%20key))
- each address of a screen that a bookmark or a wall screen holds
- the choices that a browser holds
- the name of each command that acts, where the thing that it acts on has the same word

### 7.1.2 What changes

- A room, a floor and a device have an `id`, so a command names them by it and not by a name.
- The solver runs each second. A home whose stored interval is 5s, the default of the pre-engine version, gets the new default. The store file cannot say whether somebody chose the 5s. The upgrade keeps each other value.
- Live data comes by a stream, in place of the commands that a screen repeated.

## 7.2 What the engine reads

| What | Where, below Home Assistant's config folder |
|---|---|
| The stores, one JSON file for each | `.storage/padspan_ha.<name>` |
| The recorded paths of the devices | `.storage/padspan_ha.traceback_segments/` |
| The captures | `.storage/padspan_ha.capture_sessions/` |
| The images of the floorplans | `padspan_ha/maps/`, and `www/padspan_ha/maps/` in a home that never ran the version 0.38.143 or a later one |

Some files are not for the engine:

- The bridge keeps the stores of its own features, such as the license and the sign-in data of a robovac.
- The settings are one file with keys for both parts. The engine reads its own keys. The bridge gets the license key and each key of its own, and the database never holds them.
- PadSpan set a file `padspan_ha.<name>.unreadable.<time>` aside because nothing could read it. The report names it, and the upgrade does not use it.

## 7.3 The rules of the run

### 7.3.1 One time, whole, into an empty database

The upgrade runs in one transaction into a database with no row. A stop in the middle leaves an empty database, and the next start begins again. It never creates a row in a home that already has rows.

### 7.3.2 The store files stay as they are

The engine opens the files to read, and it changes and deletes none. First it creates a compressed copy of each file that it reads in `padspan_ha/pre-upgrade/`, because a person who uses the pre-engine version again for a day changes the files. The copy of the settings holds the engine's keys alone, so the engine's folder has no license key and no sign-in data. A factory reset deletes both ([8.7 The factory reset](./08_BACKUP_AND_RECOVERY.md#8.7%20The%20factory%20reset)).

### 7.3.3 No later start reads them again

`upgrade_store_file` holds one row for each file, with its hash. After a finished upgrade, no start reads a store file into the database. For a file that changed since then, the engine writes one line in the log, the bridge creates a repair issue, and nothing reads the file.

### 7.3.4 One form of the files

The upgrade takes the files as the last pre-engine version writes them. A file of an earlier one stops the upgrade with a message: start the last pre-engine version one time, and then upgrade again. That version brings its own files up to date.

### 7.3.5 A failure changes nothing

The engine reads each file before it creates the first row. When it cannot read one, or when the upgrade has a fault, the database is empty, the files are whole, and a repair issue names the file and the reason. A home that starts without its rooms would look like a lost home.

A person then has two ways. They repair the file, such as from a backup, and the upgrade starts again. Or they say that it goes on without the file: its row then has the result `unreadable`.

### 7.3.6 The upgrade lists each omission

`upgrade_note` holds each record that the upgrade omitted or changed, with the id of a sentence for a person and the values in it. The screen shows this list one time, and Settings keeps it. A person must not find a moved floorplan by accident.

A test holds the rule for each store: each record of the file is a row, or it is on that list.

## 7.4 General rules for a value

- A value in a wrong form gets the form of the schema where that is possible, such as an address with no colons. Where it is not, the upgrade creates no row and lists the value.
- A number outside its range becomes the nearest end of the range. A word that no list knows becomes `not known` or the default, and the report names it.
- The upgrade omits a setting that no code reads.
- A mark that a step of an earlier upgrade ran is no setting. The engine reads it where a rule here needs it, and it stores none.
- **Where a person measured a place and a program guessed another one, the upgrade uses the person's.**

## 7.5 The house

### 7.5.1 Floors and rooms

- **A floor** is known by the id of Home Assistant's floor, or by a word of PadSpan's own. The bridge sends the list of Home Assistant's floors before the upgrade starts. An area with no floor is normal in a home with one floor. In each other home, its room has no floor until a person draws it.
- **A floor with no storey number** gets its place in the order from its name, and the screen asks for a level in Home Assistant. The number decides how much signal a floor takes.
- **The height of a floor that a person set** is kept. Home Assistant has no such value.
- **A room** has its name as its key in the store files. The upgrade creates one row for each room, with the area of Home Assistant that has that name. Each other row then references the room by its `id`.
- **A name that no area has** is from a rename while PadSpan was not running, or from a record of the past. The upgrade creates a retired room for it, with the floor where the record gives one. So no record of the past loses its room.
- **The upgrade never merges two rooms with one name.**
- **A home that uses no areas** has the layout source `Standalone`. Its rooms have no area, and the bridge asks for them later.

### 7.5.2 Floorplans

- The database holds the bytes of the image. A floorplan with a missing file keeps its size, and it references no image.
- A floorplan with no scale gets a provisional place over the rooms of its floor.
- A mirrored floorplan gets the same place as a turn and a shear, because each length in the schema is above 0.
- **The upgrade omits the tie between two floorplans** and the edges that an image got for the things of another one. Each floorplan has its own place in the house now, and no thing needs a larger image.
- A correction of a floorplan becomes an act in the history, so a person can undo it. The scan itself holds which room of the house a scanned room represents.
- **The upgrade keeps the sessions of an AI** with their reads, also an open one, because a read costs a person money. A person can still undo the newest one of each kind. The upgrade also keeps a suggestion that a person called wrong, so that no session proposes it again.
- The upgrade omits the text that a person could give a floorplan or a calibration point, because no screen shows it.

### 7.5.3 Drawings

- **A room with a drawing on several floorplans** has one outline in the house. The report names each drawing that differs from it.
- **A round room or subzone** becomes two corners: its center, and a point on the circle. Its wall has one color. Where a person gave parts of a round wall colors of their own, the wall gets the color of the room, and the report names it.
- **A color** in another form than `#rrggbb` becomes `none set`, and the report names it.
- **A material** that is no word of the client becomes the end of the building element's name, and the building element has no material.
- **A door or a window** can be in two store files, one for the flat map and one for the 3D house of the pre-engine version. The upgrade creates one row for it. Where two lie on one line and have one type, they are one: the row gets the entity from the map, and its type, its swing and its color from the 3D house.
- **Each height above a floor** becomes a z in the frame of the house, from the surface of the thing's floor. Where a store has no height for a thing, the row gets the usual one for that kind and the mark that says so.
- **A thing with one place on the flat map and another one in the 3D house** gets the place on the map, because the rules read that one. The report names each thing whose two places differ.
- **A placeholder box** for a room that nobody drew keeps its mark with `starter_house`, so the drawing step is still open for it.

## 7.6 Devices and receivers

- A receiver gets no room. Its place says it, or else the area of its device in Home Assistant.
- The devices that belong in each room, from the action `set_room_tag_map`, become the expected rooms of those devices. A device with a place gets none, because its place says its room.
- A device with a name or a mark from a person becomes a known device. Each other one becomes an address with no device, or a device that nobody identified.
- A proof with no time gets the time at which the address was first heard.
- One iBeacon identity on several devices gets one row, and a row that references each of them.
- For a receiver that several marks disable, the upgrade uses `lost` first.
- **A device that a person pinned, or marked as one that never moves,** becomes a stationary device. The pre-engine version had two lists for that one fact.
- **The devices that a person carries** become `device.person_id`. The pre-engine version gave a device in two lists to the first person, and so does the upgrade. It also placed a person with no list by a device with the person's own name. The upgrade gives such a device to that person, because a name alone decides nothing any more.
- **The order of a person's devices** has no place in the new database, because the device that moved last decides and not the first one.
- **The one device that Locate took as the walker's own** goes to the user whose person carries it. Where nobody carries it, the upgrade omits it, and the screen asks each user.
- A device that is both followed and ignored is ignored after the upgrade, because the pre-engine version already discards what it hears of an ignored device.
- The upgrade creates no row for a notification rule with no switch and no target.

- **The upgrade omits what the pre-engine version learned of the rooms and the floors.** The engine learns it again from its own history, and its first day is enough. The upgrade also omits the usual moves between rooms.
- **The daily checks of the accuracy** become rows of `accuracy_daily_statistic`. The upgrade omits their counts for each room, because these cover 30 days and the new history gives them again.

## 7.7 Entities, rules and furniture

- For each entity id, the upgrade creates one row of `entity`, or finds it.
- **A light in a saved state of the house** gets the color in the one form that its color mode names. The old file holds the same color in up to three forms. Where a light has no color for its mode, the row keeps its brightness alone.
- An entity that a setting names becomes a row of `entity_house_job`. It must still fit the rule for its job, such as a sensor for weather warnings that is no leak sensor. The report lists one that does not fit.
- **A device of Home Assistant can hold entities of PadSpan and of another integration.** Before Home Assistant 2026.8, two integrations that gave one Bluetooth address got one device. It is one also after the upgrade. So the bridge finds its entities by their unique id, and it never treats such a device as its own.
- The upgrade omits and lists an automation that can never run: one with an unknown trigger or action, or one that fits no device.
- **An automation that names its device by a text** becomes one rule for each known device with that name. A name decides nothing after the upgrade, so a device that gets the name later gets no rule.
- A rule with several values becomes one rule for each value, in the same order.
- The upgrade creates no row for a strip with no direction or no points, because no screen draws it.
- **An imported furniture library** gets its rows from its `catalog.json`. The files get their hashes as names. A piece that names a model by its number in the list finds the model there. A piece whose model is missing shows as a box, and the report names it.
- **A shared piece of furniture** keeps the id of its share. The bridge's own store gets the owner token and a share that waits.
- **What a person set up for lights** moves from the stores of the integration into the database: the lights of each room, the light groups, the WLED lights with their saved states and groups, and the marks of the sensors. The bridge keeps what runs at that moment. The upgrade omits and lists a group that names an entity of another kind than a light or a switch. A WLED light keeps its hardware address as its key. Each group of the pre-engine version has numbers of its own for its day. The upgrade creates one curve for each different set of numbers, and the groups with equal numbers share it. A group that kept every default gets no curve and uses the standard one.

## 7.8 Calibration

- Each point gets one sender. A point of a deleted device gets a sender with no device, one for each key, because the engine computes the strength of a sender from its points.
- **A point that the pre-engine version created by itself from a stationary beacon keeps its mark `automatic`.** Nothing can prove today that the beacon was at its place then. So a person can find these points and delete them together.
- The upgrade omits the last result of the calibration test. A person runs the test again.
- A point of a robovac references its outing, so a person can still delete the points of that outing.

### 7.8.1 Robovacs

The pre-engine version keeps one store for each robovac, and its records of the cleans apart from it.

- **The tie of a map to a floorplan** becomes a map with one line-up. Its six numbers become a place and a rotation. Where they also hold another scale or a shear, the report says so, and the screen asks for a new line-up.
- **A place of an outing** is a place in the house in the old store. The upgrade computes its place on the robovac's map from the line-up that gave it. Where the store does not say which line-up that was, the outing keeps its times and has no places, because a guess would be wrong with no sign of it.
- **A direction in a robovac's own axes** becomes one on its map.
- **A room location run and a clean** each become an outing. The stops of a run become standstills of the type `target`.
- **The room of a segment** gets no row, because the store does not say whether a person confirmed it. The engine computes it from the line-up at each read. The screen shows the pairs, and a person can correct each one.
- **A preset names rooms by their names.** Each name finds its room, and the report lists a name that finds none, with the preset.
- **A rename or a delete of a room did not reach these stores.** So each name in them can be out of date, and the upgrade treats none as proof.
- **The switch for the room offsets** was one for each robovac, and one that was on was enough. It becomes one setting of the home, and it is on where one of them was.
- **The upgrade omits a candidate for a calibration point that waited for a person.** The robovac gives it again when it next stands there.
- **The upgrade omits the furniture shapes.** The engine computes them again after two outings.
- The address goes into the row of the robovac. The bridge's own store gets the user and the password, under the new `id`.

## 7.9 History

- Two changes of room that follow each other become one span.
- **The last room of a device,** which the old store holds beside the log, becomes the end of its newest span. Where the log has no span in that room, the upgrade creates one with an equal start and end, and it counts as no arrival. The last place goes into `history_device_location`.
- A record of the past can name a room that no longer exists. 7.5.1 says what the upgrade creates for it.
- **The upgrade keeps the whole report of a guest's stay.** The pre-engine version kept sums and counts, and not each time in a room. So `guest_stay_earlier_total` and `guest_stay_earlier_total_room` hold the first arrival, the last departure, the two counts and the time in each room. The report adds them to the new rows, also for a stay that runs at the upgrade. An old visit to a room that is off limits becomes a row of half a minute. The upgrade creates a retired room for one that the home no longer has, so the report keeps its name.

## 7.10 The ids in Home Assistant

### 7.10.1 What an automation can hold

| What the automation holds | What the upgrade does to it |
|---|---|
| An entity id, such as the one of a tracker | Nothing. The entity keeps it |
| The id that Home Assistant itself gave an entity or a device, as its editor writes it | Nothing. The entity and the device keep their entries in the registries |
| A label, the name of a room or a state | Nothing |
| The key of a device in an event: 'device_key' of `padspan_device_arrived` and `padspan_device_departed`, 'object_key' of `padspan_room_change` and `padspan_nfc_identify_result` | It becomes the `id` of the device, by the steps of 7.10.3 |
| The id of a tag, `padspan_…`, which PadSpan makes from that key | The same |
| The attribute `padspan_id` of a tracker or a sensor, in a template | The same |
| A key in the data of the action `padspan_ha.set_room_tag_map` | The same |

A unique id is no reference: no automation can name an entity by it. Home Assistant has a function of its own to give an entity another one, `async_update_entity` with `new_unique_id`. It changes that one value of the entry and keeps the rest.

### 7.10.2 The entities

1. The engine creates the rows of `upgrade_key`: for each old key, where Home Assistant can hold it, and the new `id`.
2. The bridge gives each entity of PadSpan its new unique id, and each device its new identifier. Both keep their ids in Home Assistant, their names and their history.
3. The bridge updates the ids in its own stores.
4. It tells the engine that it is done, and the engine deletes the rows with the type `unique_id`.

A stop between two of these steps does no harm, because each step can run again.

### 7.10.3 The references to an old key

**An old key works until somebody replaced it.** While a device has a row in `upgrade_key`, the bridge sends the old key in the events, the tag and the attribute, and an action accepts it. So each automation runs after the upgrade as before.

1. **The screen looks for the old keys.** An administrator opens it, and the client asks Home Assistant for the content of each automation, each script and each dashboard, by the commands that Home Assistant's own editors use. An old key is long and has a form of its own, so the search compares the whole key.
2. **The screen lists each reference,** with the automation, the place in it, and the text before and after. The new text has the `id` in place of the key, and nothing else changes.
3. **The person agrees for one device or for all.** The client first keeps the old content. Then it saves the new one through the editor's own command, and Home Assistant loads that automation again. When each save succeeded, the engine deletes the rows of the device in one transaction, and the bridge sends the `id` from then on. When one save fails, the client saves the old content back, and nothing changed.
4. **Home Assistant cannot save each automation.** An automation in a YAML package, an automation with no `id`, and a dashboard in the YAML mode have no command for it. The screen shows its text with the changes to copy. The device keeps its old key until the person says that they changed it.
5. **PadSpan cannot look into each program.** Node-RED, a template in a YAML file and a script on another machine can hold a key too. The screen says so, and a person can leave a device with its old key for as long as they want.

An undo gives the old content back and creates the rows again.

## 7.11 The way back

A person restores the backup of Home Assistant from before the upgrade. That restores the code, the store files and the registry of the entities together.

The store files are also still on the disk. But the entities have their new unique ids in the registry by then. So the pre-engine version alone, with no restore, would create a second entity beside each one.

## 7.12 The import from PadSpan Bright

PadSpan Bright is another product, the edition with lights alone, so its data needs an import and no upgrade. A home that has it can import its house: the floors, rooms, walls, lights, floorplans, settings and the 3D house. The import uses the rules for a value and for the house above, and these three:

- It runs only into an empty house. Where the house has a floor, a room or a floorplan, the screen offers nothing.
- The engine creates a snapshot of the database first.
- It changes no file of PadSpan Bright.

## 7.13 The tests

- Each store has a made-up file with each case of its rules. A script writes these files, and no file holds data of a real home.
- A test stops the engine in the middle of the upgrade and finds an empty database.
- A second start changes nothing.
- A run on a private copy of a real home happens on the owner's machine alone. Its output names the store, the kind of difference and the count, and never a value.
