# 7. The upgrade

The upgrade takes a home from **the pre-engine version** of PadSpan HA to a version with an engine, with all of its data. The pre-engine version keeps its data in Home Assistant's store files and has no database. The upgrade creates the rows of the database from these files once. This document is only about that first upgrade. A later upgrade changes the schema by the steps of [5.6 Migrations](./05_SQLITE_RULES.md#5.6%20Migrations).

> [!NOTE]
> The code exists for every store (`upgrade.py` and the files beside it). Its tests use made-up files, and no store file from a real home has been converted to the schema. The rules here follow the accepted schema, version 59. A change to the schema changes them in the same commit.

## 7.1 What a person sees

1. They create a backup of Home Assistant, install the new version as usual, and restart Home Assistant.
2. The engine finds store files and no database. It reads the files once and creates the rows of the database.
3. The bridge gives each entity its new unique id, where the old one contains an old key. Each entity id is the same as before, with its history and its automations.
4. The screen shows once what the upgrade omitted or changed.

### 7.1.1 What stays the same

- each entity id, and each event and action with its fields
- each key of a device in an event, until a person agrees to the new one ([7.10.3](#7.10.3%20The%20references%20to%20an%20old%20key))
- each URL of a screen that a bookmark or a wall screen holds
- the choices that a browser holds
- the name of each command that changes something, when the word for the changed thing stays the same

### 7.1.2 What changes

- A room, a floor and a device have an `id`, so a command names them by it and not by a name.
- The solver runs every second. A home whose stored interval is 5s, the default of the pre-engine version, gets the new default. The store file cannot say whether somebody chose the 5s. The upgrade keeps every other value.
- Live data comes through a stream, instead of through commands that a screen repeated.

## 7.2 What the engine reads

| What | Where, below Home Assistant's config folder |
|---|---|
| The stores, one JSON file for each | `.storage/padspan_ha.<name>` |
| The recorded paths of the devices | `.storage/padspan_ha.traceback_segments/` |
| The captures | `.storage/padspan_ha.capture_sessions/` |
| The records of each vacuum's cleans and standstills, and the signal strengths during its newest cleans | `.storage/padspan_ha.robot_beacon_records/` and its folder `signal/` |
| The images of the floorplans | `padspan_ha/maps/`, and `www/padspan_ha/maps/` in a home that never ran the version 0.38.143 or a later one |

Some files are not for the engine:

- The bridge keeps the stores of its own features, such as the license and the sign-in data of a vacuum.
- The configuration keys of the pre-engine version are in one file, for both parts. The engine reads its own keys. The bridge gets the license key and each key of its own, and the database never holds them.
- The pre-engine version renames a file that it cannot read to `padspan_ha.<name>.unreadable.<time>`. The upgrade does not use such a file. The file gets a row in `upgrade_store_file` with the result `unreadable`, and the list in 7.3.6 names it.

## 7.3 The rules of the run

### 7.3.1 The upgrade runs once, as a whole, into an empty database

The upgrade creates the rows in one transaction, in a new file with the ending `.part`. The file gets the name of the database only when it is complete and checked. So a stop in the middle leaves no database, and the next start begins again. It never runs in a home that already has a database.

### 7.3.2 The store files stay as they are

The engine opens the files only for reading, and it changes or deletes none of them. First it creates a compressed copy of each file in `padspan_ha/pre-upgrade/`. A person can use the pre-engine version again for a day, and that would change the original files. The copy of the file with the keys has only the engine's keys, so the engine's folder has no license key and no sign-in data. A factory reset deletes the store files and their copies ([8.7 The factory reset](./08_BACKUP_AND_RECOVERY.md#8.7%20The%20factory%20reset)).

### 7.3.3 No later start reads them again

`upgrade_store_file` holds one row for each file, with its hash. After a finished upgrade, no start reads a store file into the database. For a file that changed since then, the engine writes one line in the log, the bridge creates a repair issue, and nothing reads the file.

### 7.3.4 One form of the files

The upgrade accepts only the file format that the last pre-engine version writes. A file from an earlier version stops the upgrade with a message. The message tells the person to start the last pre-engine version once, and then to upgrade again. That version brings its own files up to date.

### 7.3.5 A failure changes nothing

The engine reads each file before it creates the first row. When it cannot read one, or when the upgrade has a fault, no database exists, the files are whole, and a repair issue names the file and the reason. A home that starts without its rooms would look like a lost home.

A person then has two options. They repair the file, for example from a backup, and the upgrade starts again. Or they tell the upgrade to continue without the file, and the row for that file then has the result `unreadable`.

### 7.3.6 The upgrade lists each omission

`upgrade_note` holds each record that the upgrade omitted or changed, with the id of a sentence for a person and the values in it. The screen shows this list once, and a person can find it later on the configuration screen. A person must learn about a moved floorplan from this list, and not by accident.

A test checks the rule for each store: each record is a row, or it is on that list. These parts of a file are neither:

| The store | The omitted part | Why |
|---|---|---|
| `model` | 'room_adjacency' | The pre-engine version learned by itself which rooms are neighbors. The engine learns it again |
| `model` | `world_gauge` | The scale of its old map. Each floorplan has its own placement here |
| `fabric` | `history` | A log that names each changed room and not its old outline, so it cannot undo anything |
| `fabric` | `legacy_fingerprint`, `legacy_drift` | Marks of an earlier upgrade |
| `plan_ai` | `stall` | A count for each month: how often a session of an AI stopped, by reason |
| `calibration` | `cleared`, for a scanner that no other store names | The time applies to a scanner that has no row |
| `guests` | `label` of a guest tag | A copy. The name in the device store is the present one |
| `vacuum` | `added` in the list of vacuums | The time at which a person added the vacuum. The pre-engine version never read it |

### 7.3.7 The start

The engine starts the upgrade by itself, in a home that has store files and no database. A home with a snapshot is not such a home, because the snapshot replaces the lost database.

1. The engine waits for `INIT`, which names the config folder.
2. It asks the bridge for the facts about Home Assistant with the request `give_upgrade_facts`: the floors, the areas, the scanners, the persons and a few more. The bridge answers after Home Assistant started. Before that, a scanner can be missing, and the upgrade would retire it.
3. It runs the upgrade beside its heartbeat, and then it opens the new database as at every other start.
4. When the upgrade fails, the engine sends the file and the reason with the request `report_failed_upgrade`. Then it stops with exit code 5.

When a person continues without a file, the bridge starts the engine again. The answer to `give_upgrade_facts` then has the name of that file.

## 7.4 General rules for a value

- **No value in a store file stops the upgrade.** A file that is not readable at all does, as 7.3.5 says. A test gives about one field in ten a wrong value, in 40 different ways, and runs the upgrade each time.
- When a value has the wrong form, such as an address without colons, the upgrade converts it. If that is not possible, it creates no row and lists the value.
- A number outside its range becomes the nearest end of the range. A size that is not above 0 counts as none, and a time that nothing can read becomes the usual one. A word that no list knows becomes `not known` or the default, and the upgrade's list names it. The list names an unreadable time, color or material too.
- **A choice that equals the new default gets no row,** because the old file holds every default and cannot say whether a person chose one.
- The upgrade omits a key that no code reads. [CONFIGURATION.md](./reference/CONFIGURATION.md) gives each old key and where its value goes. A duration becomes seconds, a length becomes meters, and a percentage becomes a fraction.
- Some keys in that file only record that a step of an earlier upgrade ran. Such a key is not a part of the configuration. The engine reads it when a rule here needs it, and the database stores no such key.
- **When a person measured a place and a program guessed a different one, the upgrade uses the person's.**

## 7.5 The house

### 7.5.1 Floors and rooms

- **A floor** is known by the id of Home Assistant's floor, or by a word of PadSpan's own. The bridge sends the list of Home Assistant's floors before the upgrade starts. An area with no floor is normal in a home with one floor. In every other home, its room has no floor until a person draws it. There, the floor `main` in a room's old record says nothing, because the pre-engine version wrote that word when it knew no floor.
- **The outdoor floor in the store files** is Home Assistant's floor with the id `outside`, where Home Assistant has one.
- **The level of a floor** is the one in Home Assistant when every floor there has one. Otherwise the stored level counts first. A floor with no level at all gets the usual one for a word such as `cellar` or `attic`. Any other floor comes above all others, in the order of the names, and the screen asks the person to set the level in Home Assistant. The level decides how much a floor weakens the signal.
- **The height of a floor that a person set** is kept, and so is the height of its surface. Home Assistant has no such values. Without them, a surface is as high as all the heights below it together. The upgrade does not use a stored surface that is not above every floor of a lower level, and its list names that floor.
- **A stored floor that Home Assistant does not have** becomes a floor only when a room is on it. The upgrade's list names every other one, except the floor `Main Floor` that the pre-engine version created by itself.
- **A room** has its name as its key in the store files. The upgrade creates one row for each room, with the area of Home Assistant that has that name. Every other row then references the room by its `id`.
- **A name that no area has** is from a rename while PadSpan was not running, or from a record of the past. The upgrade creates a retired room for it, with the floor where the record gives one. So no record of the past loses its room.
- **The floor of a room** is the one on which a person drew it. When Home Assistant has the area on another floor, the upgrade's list names both. A room with no drawing is on the floor of its area.
- **The upgrade never merges two rooms with the same name.**
- **A home that uses no areas** has the layout source `Standalone`. Its rooms have no area, and the bridge asks for them later.

### 7.5.2 Floorplans

- The database holds the bytes of the image. A floorplan with a missing file keeps its size: it references a row of `floorplan_image` that has the width and the height and no bytes. An image that is not a PNG file, or that is larger than 20MB, gives such a row too. The upgrade's list names each of these floorplans.
- An image that a person cut or turned in the pre-engine version comes as it is, because the old file holds only the result. So all of it shows.
- **A floorplan that a person measured or lined up** keeps its placement. One with no scale gets a provisional placement. When the house has the same rooms, the image lies with its rooms over them. Otherwise the whole image covers the rooms of its floor. On a floor with no rooms, the image is 12m wide.
- **A blank floor into which a person put an image** becomes a floorplan with that image. The old file still calls it blank, so the upgrade compares the image with the blank sheet that the pre-engine version painted.
- **The floorplan with the image of a vacuum's map** gets its row together with that map, and its place comes from the map. When a person gave such a floorplan another shape or moved it to another floor, it stays a usual floorplan with its own placement.
- **Each floor gets the origin of the house and no rotation,** because the pre-engine version has one coordinate system for all floors. So the places on a floor are the old ones. A floor whose floorplans nobody measured gets the mark `line_up_is_provisional`.
- The upgrade stores a mirrored floorplan as a rotation and a shear that give the same result. The reason is that each length in the schema is above 0.
- **The upgrade omits the link between two floorplans.** It also omits the empty margins that the pre-engine version added to an image so that things from another floorplan had space on it. Each floorplan now has its own placement on its floor, so a thing can be outside of an image.
- A correction of a floorplan becomes an act in the configuration changes, so a person can undo it. The old store has a copy of each record that the correction changed. The upgrade puts these copies back into the stores' data, converts the house a second time into a file of its own, and compares the two databases. Each difference becomes a change in the act. When somebody moved the floorplan after the correction, the upgrade creates no act, as the pre-engine version refused that undo too. The upgrade's list then names the floorplan. The scan itself holds which room of the house a scanned room represents.
- **The walls that Enclose made around a room** become the loss of that room's walls. They then follow the room when a person changes its outline. The upgrade finds them by their form: they have no material and the loss of 3dB that **Enclose** gives, and each side of the room has one. Every other built wall stays a built wall with its material, even where it runs along a room.
- **The rooms and the furniture from a room scan or a drawing file** become suggestions. A piece that a person kept is an object already, and its suggestion says so. A suggestion for a room names one of the house's rooms when a person said which one it is: at the upload of a scan with one room, or in a correction. A height that the pre-engine version guessed stays empty. The height of a scanned room is the highest wall in the scan.
- **The upgrade keeps the sessions of an AI** with their reads, even an open session, because a read costs a person money. The answer of a read has the form in which the pre-engine version kept it. The old file has one cost for a whole session, so each answer gets an equal part. A session is open while a question or a suggestion waits for a person.
- **A suggestion that waits for an answer** is upgraded only when the image and the placement of its floorplan are as the AI saw them. The upgrade's list names every other one, because the pre-engine version refused to save it too. The old file does not say what the suggestion was about, so `basis_sha256` has 64 zeros, which no present state has.
- **A suggestion that a person called wrong** stays, so that no session proposes it again. When its session is gone, the old file has only its type and its place. Such stairs get the usual size, and such a light gets the type `unknown`. When the floorplan changed after the answer, the pre-engine version no longer used the suggestion, and the upgrade's list names it.
- **A person can still undo the newest session of each type from which something was saved.** All its saves become one act, in the same way as a correction. A thing that changed after the save stays as it is. When nothing is left to undo, the upgrade creates no act, and its list names the session. The upgrade omits the undo of older sessions.
- **After a person moved a floorplan,** the pre-engine version offered to move the rooms and the things on it too. The upgrade moves nothing by itself. When such an offer still waits, the upgrade's list names the floorplan.
- The upgrade omits the text that a person could give a floorplan or a calibration point, because no screen shows it.

### 7.5.3 Drawings

- **A room with a drawing on several floorplans** has one outline on its floor. The upgrade's list names each drawing that differs from it by more than 0.1m. A drawing on a floorplan with a provisional placement says nothing about a difference.
- **A room that only a floorplan shows** gets its outline from there, through that floorplan's placement. A measured floorplan counts first, and then the oldest one.
- **A starter house's box** keeps the creation method 'starter_house' as long as nobody changed it.
- **A round room or subzone** becomes two corners: its center, and a point on the circle. Its wall has one color. When a person gave different colors to parts of a round wall, the wall gets the color of the room, and the upgrade's list names it.
- **The color of one wall** goes to the corner at which that wall starts. The pre-engine version counted the walls after it left out each corner that was almost at the place of another one, and the upgrade counts in the same way.
- **A room with pavers and another floor material** gets the one that the 3D house showed: the pavers outdoors, and the other one indoors. The upgrade's list names the second one.
- **The color of a room** that the pre-engine version computed from the room's name becomes NULL, because nobody chose it.
- **A color** in a form other than `#rrggbb` becomes NULL, and the upgrade's list names it. The list also names the outside color of a floor that the house does not have.
- **A wall whose loss is the usual one for its material** keeps only the material, because the person chose that and typed no number. A wall with another loss keeps the number. So does a door or a window with no material, because an opening with no material and no number counts as the wall around it.
- **A floor component with no type** gets one from the class of its entity, its material and its name, in this order. The bridge sends the classes before the upgrade starts. A door, a window or an open edge has two ends, so a line with a corner becomes one component for each part.
- **A door from the 3D house with no wall above it** is a doorway with a height of 10m in the old file. It becomes an open edge.
- **The side of a door that is `in`** was the first room's side on the old map, where both sides have an indoor room. The door's line gives it now, so the upgrade can turn the line around. Each door then looks as before.
- When PadSpan does not know a material, the upgrade adds that word after the floor component's name. The floor component then has no material.
- **A door or a window** can be in two store files, one for the flat map and one for the 3D house of the pre-engine version. The upgrade creates one row for it. When the two records lie on the same line and have the same type, they are the same door or window. The row then gets its place, its entity and its loss from the map, and its type, its swing, its heights and its color from the 3D house.
- **The shape, the style and the railing of stairs** become a row of `house_object_stairs`. Stairs with no shape become straight ones.
- **Each height above a floor** becomes the z of the thing. When a store has no height for a thing, the row gets the usual height for that type and the mark `_is_provisional`.
- **When a thing has different places on the flat map and in the 3D house,** it gets the place on the map, because the rules use that one. The upgrade's list names each such thing.
- **A placeholder box** for a room that nobody drew keeps its mark with `starter_house`, so the drawing step is still open for it.

- **A subzone** keeps its outline, its margins, its time and its occupancy sensor. When a person created it from a piece of furniture, it follows that piece. When the house no longer has the piece, the subzone stays at its place. Its room is not stored, because the engine computes the room from the place. The upgrade's list names a subzone on no known floor, and one whose outline nothing can read.

## 7.6 Devices and scanners

- **The pre-engine version had no list of its scanners.** The upgrade creates a row for each key that a place, a room, an offset, a limit or a mark has.
- **The room of a scanner** goes into its row only when Home Assistant has no device for it. Otherwise the area of that device gives the room, and the upgrade's list names the room that a person chose in PadSpan when it is another one.
- **A room's id in ESPresense Companion** goes into the row of that room. A room keeps the first id, and the upgrade's list names every other one.
- The devices that belong in each room, from the action `set_room_tag_map`, become the expected rooms of those devices. A stationary device with a place gets none, because its place gives its room.
- A device with a name or a mark from a person becomes a known device. Every other device becomes an address with no device, or a device that nobody identified.
- **An old key has one form after the upgrade.** The old stores wrote one key in lower or upper case, and a phone's key in two byte orders. The upgrade's list names each key that it cannot read. It shows `irk` in place of a phone's key, because that key is a secret.
- A device that two stores name by different keys becomes one device when the old device store joined those keys. A key that two devices had stays with the first one.
- A proof with no time gets the time at which the address was first heard. A phone's key and an iBeacon identity prove more than a list does, so they replace that proof. An address in the old list of public addresses gets a row only when another store names it too.
- **The addresses that the old version guessed for a tag or a phone** become rows of `identifier_address_guess`. An address that a person confirmed keeps that fact. An address that belongs to another device gets no such row, and the upgrade's list names both devices. The open questions and the refused addresses stay, and so does a pause for the questions. A device keeps its newest 64 refused addresses.
- A phone's key that only Home Assistant knew gets a row too, because the old key of that device holds it.
- **An excluded device that a person knows gets the choice `ignored`.** So does an excluded phone or entity, because no filter rule can name one. Every other excluded address or identity becomes a filter rule. The engine accepts each known device, so a rule that accepts one gets no row.
- A scanner that sends a beacon of its own gets a reference to the device with that beacon. Its old place as a pinned beacon makes no device stationary, because the scanner has that place.
- When several devices send the same iBeacon identity, the identity gets one row, and each of the devices gets a row that references it.
- The id of a scanner in the old store has the feed as its first part, such as `tasmota_`. It becomes `scanner.feed_type` and the id without that part.
- A scanner with the mark `lost` becomes a retired one. A scanner that another mark disables becomes a disabled one.
- **A device that a person pinned, or marked as one that never moves,** becomes a stationary device. The pre-engine version had two lists for that one fact. A device that a person carries, or that is a guest tag, can move, so it is not stationary, and the upgrade's list names it.
- Nobody carries a guest tag. The upgrade's list names a guest tag that was in a person's list.
- A beacon that a person took out of its group in the beacon report gets the mark `alone_in_beacon_report`.
- **The room lights followed a name, and not a device.** The upgrade gives the choice to each device with that name. The lights never follow a guest tag after the upgrade, and the list names a tag that they followed before.
- **The devices that a person carries** become `device.person_id`. When a device was in two lists, the pre-engine version gave it to the first person. So does the upgrade, and its list names the other person. For a person with no list, the pre-engine version used a device that had the person's own name. The upgrade gives such a device to that person, because a name alone no longer decides anything.
- **The new database does not store the order of a person's devices.** The device that moved last gives the person's place, and not the first device in a list.
- **The one device that Locate took as the walker's own** goes to the user whose person carries it. If nobody carries it, the upgrade omits it, and the screen asks each user.
- A device that is both followed and ignored is ignored after the upgrade, because the pre-engine version already discards what it hears of an ignored device.
- The upgrade creates no row for a notification rule with no switch and no target. It keeps a rule with no switch that names a target or a room. A rule that names no room watches every room.
- **The upgrade omits what the pre-engine version learned about the rooms and the floors.** The engine learns it again from its own history, and its first day is enough. The upgrade also omits the usual moves between rooms.
- **The daily checks of the accuracy** become rows of `accuracy_daily_statistic`. The upgrade omits their counts for each room, because these cover 30 days and the new history gives them again.

## 7.7 Entities, rules and furniture

- For each entity id, the upgrade creates one row of `entity`, or finds it. An entity that one list includes and another one excludes is excluded, as in the pre-engine version. The upgrade's list names an entity whose domain does not fit the choice.
- **A media player** keeps its room, its position there, its highest volume and its sources. The upgrade's list names the players whose area is not one of the house's rooms.
- **What the relay wizard created** becomes a row of `relay` with its parts, so a person can still delete all of it.
- **A light in a saved state of the house** gets the color only in the form that its color mode uses. The old file holds the same color in up to three forms. When a light has no color for its mode, the row keeps only its brightness.
- **Each different target of a notification becomes one recipient** (`notification_recipient`). It is a notify entity where the old file names one. The name of an action stays a name. A rule with a target and an e-mail address gets two recipients.
- **The notifications in Home Assistant itself** become one recipient with the action `notify.persistent_notification`. A stay that showed them there gets this recipient, also when it ended, because the screen proposes the newest stay's recipients for a new stay.
- **When a rule had no target, the pre-engine version picked one by itself.** The bridge says which one that is, and it becomes the recipient with the mark `receives_by_default`. It also gets the alarms when no rule had a target and the home has another recipient, such as the one for the morning message. In a home with no recipient at all, the bridge still picks a phone for the alarms.
- **A device has one notification rule.** Where two old rules are about one device, the first one stays, and the upgrade's list names the other one. The targets of both stay recipients.
- **The first five recipients that a notification rule names receive the alarms and the other notifications about the house,** as in the pre-engine version. When the messages about alarms were off, no recipient gets the mark `receives_alarms`, and the configuration key 'alarm_substitute_phone_enabled' is 0. The target of the morning message gets its mark only when that message was on.
- An entity that an old key names becomes a row of `entity_house_job`. It must still fit the rule for its job, such as a sensor for weather warnings that is not a leak sensor. The upgrade's list names one that does not fit.
- **A device of Home Assistant can hold entities of PadSpan and of another integration.** Before Home Assistant 2026.8, two integrations that registered the same Bluetooth address shared one device. They still share that device after the upgrade. So the bridge finds its entities by their unique id, and it never treats such a device as its own.
- The upgrade omits and lists an automation that can never run: one with an unknown trigger or action, or one that fits no device.
- **An automation that names its device by a text** becomes one rule for each known device with that name. A name decides nothing after the upgrade, so a device that gets the name later gets no rule. Two automations with the same device, event and entity become one. One that is on counts before one that is off, and otherwise the later one counts. The upgrade's list names the other one.
- A rule with several values becomes one rule for each value, in the same order.
- The upgrade creates no row for a strip with no direction or no points, because no screen draws it.
- **Each thing that has a place becomes an object,** a row of `house_object` that represents its entity, device or scanner. A piece of furniture that showed an entity becomes one object with both. A marker of that entity at most 1m from the piece is the same thing, and the upgrade's list names it. A marker farther away stays an object of its own.
- **A marker that nobody changed** has the old default shape, color and size. It gives its object no type, no color and no size. The old map filled in the name of a marker from Home Assistant, so the object gets no name from it.
- **The old map showed the house at a slant, and it stored the size and the rotation of a marker as on that picture.** The upgrade computes the size and the rotation on the floor, as the 3D house did. A marker smaller than 0.3m had no size there, and it gets none.
- **The height of a thing** comes from the map first, and then from the 3D house. When a person chose the usual height, or gave none, the object gets the usual height for its type and the mark `placed_z_is_provisional`. A thing with a height and no place gets no object, and the upgrade's list names it.
- **When a person designed a scanner or a beacon in the 3D house,** that design becomes the form of its object. It can exist without a place.
- **A piece that a person kept from a room scan** answers the suggestion of that scan, so the screen does not propose it again. The piece's place and its type say which suggestion it is. When the scan had no height and the old version guessed one, the height stays empty.
- **Stairs that name no floor** lead to the next floor up, as the 3D house drew them. Their height stays empty, because they go up to that floor.
- **The shape of a marker becomes the type of its object,** such as `bar` or `hexagon`. Where a light has a type in the 3D house too, that type stays, and the upgrade's list names the other one. The color of a marker becomes the first color of the object in the same way.
- **A marker that ran around a room becomes a strip.** Its points follow the walls of the room, at the distance that the marker had, and it shines up. In a round room it has 32 points. A marker in no room stays a marker.
- **A size that nobody gave** stays empty, such as the height of a piece from a room scan. The upgrade does not store the usual size that the pre-engine version used there.
- **An imported furniture library** gets its rows from its `catalog.json`. The engine converts the models into glTF files after the upgrade, in the background, and the ones that the house shows come first. Until then, a piece shows as a box of its size. A piece that names a model by its number in the list finds the model there. A piece whose model is missing shows as a box, and the upgrade's list names it.
- **A piece with the size of its model** gets no size of its own.
- **The figure of a person** becomes a row of `person_figure`. A choice that the old file does not hold gets the old default.
- **A shared piece of furniture** keeps the id of its share. The bridge's own store gets the owner token and a share that waits.
- **What a person set up for lights** moves from the stores of the integration into the database: the lights of each room, the light groups, the WLED lights with their saved states, and the marks of the sensors. A group of WLED lights from the pre-engine version becomes a light group like any other. Its lights keep their own colors, and it does not follow the day until a person chooses that. The bridge keeps only the state of what is running. The upgrade omits and lists a group with a member that is not a light, or with a wall control that is not a light or a switch. A WLED light keeps its hardware address as its key. In the pre-engine version, each group has its own brightness and color values for the day. The upgrade creates one curve for each different set of values, and the groups with equal values share that curve. A group that kept every default uses the standard curve, which is the row with no name. Every other curve gets the name of the first group that uses it.
- **A wake-up or a bedtime that is off** gets a row only when a person changed one of its values. The hours of a night light that is off get no row, because the new group has no place for them.
- **A light is in one group.** When two old groups have the same light, the first one keeps it. The same rule holds for the sync group of WLED. The upgrade's list names each light and each sync group that a group lost.
- **The sync that a WLED light had before PadSpan or a group changed it** becomes its row in `light_wled_original_sync`. So the bridge can give it back to the light.
- **A saved state of a WLED light** has the state and its warnings in `saved_state`, and the LED setup with the version and the chip in `led_setup`. An old group names a WLED light by its device in Home Assistant, and the bridge says which hardware address that device has.
- **The rule for the lights of a room** keeps its room by name, and a room that the house no longer has becomes a retired one. A delay below 30 seconds becomes 30 seconds. A rule that waits for a dark room but has no light sensor turns the lights on at each time, as before.

### 7.7.1 The viewer

- **A theme that was off** becomes the theme `plain`, which draws only the colors of the rooms. The upgrade's list names the old theme, so a person can choose it again.
- **What a person saved for the flat map** becomes a row of `viewer_style`. When it also has a view, that view becomes a row of `viewer_view` with the same name, and the style references it. When a saved style does not say one of the choices, it takes that choice from the style of the house. The gap and the shift between the floors are in pixels in the old store, and the upgrade computes them in meters.
- **The saved views of the 3D house** are in the storage of each browser, where the engine cannot read them. When a browser opens the new version for the first time, the client sends its views once, and each one becomes a row of `viewer_view`. The browser keeps the choice of its home view.
- **The style of the house** comes from the choices for the flat map, the Overview and the 3D house, which the old version kept separately. Where two of them differ, the choice for the flat map counts, and the upgrade's list names the other one.
- **The view of the house** comes from the floor, the gap and the shift that a person saved for the Overview. It fits the house into the picture.
- **A home in which nobody changed one of these choices** gets no view or no style for the house, and the viewer uses the client's own.
- **The gap in the old picture** went from one floor to the next one, so it contained the height of a floor. The upgrade subtracts the floors' mean height, and a smaller gap becomes 0.
- **The Overview could show two floors together.** No view here does that, so such a choice becomes a view of all floors, and the upgrade's list names it.
- **Each old switch for a layer** turns on the layer that replaces it. The layers that the old screens always drew are on in each style: `room_outlines`, `room_names`, `doors`, `windows`, `railings`, `stairs`, `people`, `lights`, `strips`, `fans`, `locks`, `motion_sensors` and `readings`. The house's own style also shows `devices`, and it shows `floorplans` when the Overview did not use the flat map.
- **The choice to hide each light that nobody changed** turns off the layer `unplaced_lights`, because most of these lights had no place.
- **The director** follows the entities first, then the persons and the devices, in their old order. A person or a device with no list of rooms moves the camera at every room change. A device that the director follows gets its row in `device`, also when nothing else uses it.
- **Each card and each tip that a person answered or saw** becomes one row of `client_notice`, so it does not come back. The tips about accuracy and the offer to let an AI read a floorplan are in the same table.
- **The device that the Locate screen took as the walker's own** was one choice for the whole home. It goes to the user whose person carries that device. When nobody carries it, or that person has no user, the upgrade's list names the device.

## 7.8 Calibration

- Each point gets one sender. A point of a deleted device gets a sender with no device, one for each key, because the engine computes the signal strength at 1m of a sender from its points. Two more senders are for the points that name no device: one for the points of vacuums, and one for all others.
- **The label of a point says what made it,** or its mark does, such as `[auto]` for a stationary beacon. Every other point is a spot.
- **A point gets no room that a person stated.** The pre-engine version computed the room of each point from the outlines. Only where the floor of a point is not known does the row keep that room.
- **A point with no height of its own** gets the height that the house has for a carried device, with the mark `z_is_provisional`.
- **A weight above 1** becomes 1, because a point counts at most once. A vacuum's visits to one spot shared one weight, and each of their points gets the whole weight back. The fit divides it.
- **The old file's samples give the median, the mean and the spread** of each signal strength. Where it has no samples, its median is also the mean.
- **The upgrade omits and lists** a point with no place in meters on a floorplan that has no place, and a point with no signal strength.
- **A scanner that only an old point names** gets a retired row when Home Assistant does not have it. A node of ESPresense or Tasmota stays in the house, because Home Assistant cannot say whether it is gone.
- **The time at which a person deleted a scanner's calibration** becomes `scanner.calibration_start_ms`. So does the time before which a person set a scanner's measurements aside on the Cleanup card, because somebody had moved the scanner. The later one counts.
- **A point that the pre-engine version created by itself from a stationary beacon gets the creation method `stationary_beacon`.** Nothing can prove today that the beacon was at its place then. So a person can find these points and delete them together.
- **Each walk through a room becomes a row of `calibration_walk`,** with the points of that room's walk. Each walk with the phone's camera becomes a row too. After an import of exported points, only the label of a point says which walk gave it. So a person can now delete such a walk at any time.
- **The type of the radio model in use** stays. The upgrade omits the numbers of the model, because the engine computes them from the points. The row has a hash that no input has, so the engine runs the test at its first start. The upgrade's own time goes into `locations_changed_since_ms`, because the new solver gives other answers.
- The upgrade omits the last result of the calibration test. The engine runs the test again on the first day. It also omits the score of the last walk through a room, because the old store has it only as a percentage, with no count of spots.
- **A point of a vacuum references its standstill,** and takes its place from there. Where the store names no standstill, or the standstill has no place on a map, the point keeps the place that it has in the old file.
- A point of a vacuum references its outing, so a person can still delete the points of that outing. Its weight goes to the outing as the influence of the vacuum. Only a point with no known outing keeps the weight itself.

### 7.8.1 Vacuums

The pre-engine version keeps one store for each vacuum, and its records of cleans in a separate store.

- **The link of a map to a floorplan** becomes a map with a placement. Its six numbers become a place and a rotation. The method of the line-up is `fit` where the store says that the engine did it, and `user` otherwise. When they also contain a different scale or a shear, the upgrade's list says so, and the screen asks for a new line-up.
- **A place of an outing** is a place in the house in the old store. The upgrade computes its place on the vacuum's map from the line-up that gave it. When the store does not say which line-up that was, the outing keeps its times and has no places, because a guess could be wrong and nothing would show the error.
- **A direction in a vacuum's own axes** becomes one on its map. Valetudo counts a direction from north, and the other sources count from the vacuum's own x axis.
- **The stop of a room location run** names a floorplan and no line-up. So its place counts only with the line-up of that floorplan. When the vacuum drew its map again, an older stop gets no place, because nothing says how often the map changed before.
- **The records of a clean** name its line-up at each standstill. A clean whose standstills name two line-ups has no places.
- **A clean with no record of its own** gets its times from its standstills and the reason `record_cut`. One that was open when Home Assistant stopped has the reason `engine_restart`, and its choices come from the vacuum's store.
- **The tag of an outing** is the one that its calibration points or its run name. An outing that names none has the vacuum's present tag, but only when no point and no run for this vacuum names another tag. With no known tag, the outing keeps its standstills and loses their signal strengths.
- **The device with the present tag's address** becomes the vacuum's tag (`device.vacuum_id`). The upgrade's list names a tag that no device has, or whose device a person carries.
- **A standstill keeps the signal strength of each second.** The old file has the mean of a second, and the row has that mean as its median. A stop of a room location run has one median for the whole stop.
- **The signal strengths of a whole clean** exist for the newest 40 cleans, as one mean every 2s. They count only outside the standstills that have their own.
- **The word `left_out` for a tag** means `refuted` only since version 2 of its tag rules. Before that, it meant that nothing proved the tag.
- **A point that the store calls added and that no longer exists** means that a person deleted it, so the engine never creates it again. When a person took back a whole outing, the outing gets the mark `excluded_by_user`. An outing whose points are in the calibration again has no such mark.
- **A Wi-Fi signal strength** gets the standstill whose span contains its time. One from a drive gets the line-up of that time. The upgrade's list gives the count of those with no place.
- **The cells that the Beacon program kept for the scores** were in the house, and a score spot is on a map. Each old cell becomes the map's cell that contains its middle, on the first vacuum with a present map on that floor.
- **An answer to a finding** stays where it is about a scanner, a calibration point or two rooms. The old list named each finding only by a hash, so the upgrade computes the hash of each possible one. An answer about a place, such as a doorway, has no place in the old store. The upgrade omits it, and its list gives the count. The engine asks again when it still finds such a thing.
- **The upgrade omits the accuracy scores of a room location run,** because the old store has only rounded percentages, with no count of their spots.
- **The upgrade omits the old room offsets** and their versions (the store `robot_beacon_tighten`). They correct the old solver, and the new one gives other answers. The engine computes its own from later standstills.
- **The upgrade omits what the engine computes again:** the floor that a vacuum reached, the visits to each cell, the counts, and what the old solver said about the tag.
- **A room location run and a clean** each become an outing. The stops of a run become standstills of the type `target`. When the store does not say how many targets the run planned, its two counts of targets stay NULL.
- **A link also holds the link before it.** When the vacuum drew a new map since then, the older one becomes a retired map, and the records of that time keep their places. When both links name the same map, only the newer placement counts. The image of an older map stays with that map.
- **The name of a vacuum** stays empty, because the old file only copied it from Home Assistant.
- **A vacuum that is no longer in the list of vacuums** is retired, and so is one with no entity and no address. The upgrade's list names the first kind.
- **The room of a segment** gets no row, because the store does not say whether a person confirmed it. The engine computes it from the placement during each read. The screen shows the pairs, and a person can correct each one.
- **A preset names rooms by their names.** Each name finds its room, and the upgrade's list names one that finds none, with the preset.
- **A rename or a delete of a room did not reach these stores.** So each name in them can be out of date, and the upgrade treats none as proof.
- **The switch for the room offsets** existed for each vacuum, and the offsets were on when any switch was on. The switch becomes a single configuration key for the home. That key is on when at least one switch was on.
- **The upgrade omits a candidate for a calibration point that waited for a person.** The vacuum gives it again when it next stands there.
- **The upgrade omits the furniture shapes.** The engine computes them again after two outings.
- The address goes into the row of the vacuum. The bridge's own store gets the user name and the password, under the new `id`.

## 7.9 History

- **The recorded paths of a device give its places and its spans.** The pre-engine version wrote a frame about every 10s, with the room of each device that was in the house. Each frame becomes a row of `positioning_device_location`, and the frames with the same room become one span.
- **After 300s with no frame, a device was away or the pre-engine version did not run.** When the frames of other devices went on, the next span is an arrival. Otherwise its reason is `engine_start`, because nothing says which one it was.
- **The log of the room changes counts only for a device with no frame.** Two successive changes become one span there. The log holds no absence, so a day at work would count as time in the hall.
- **A place gets the height that the house has for a carried device,** because the old solver computed each place at that height. A place on no known floor is left out, and its room stays.
- **The upgrade's list names each device of the history that the home no longer knows,** and it gives the count of those with no name. The upgrade omits their history.
- **The last room of a device,** which the old store holds in addition to the paths, becomes the end of its newest span. When the newest span is in another room, the upgrade creates one with the same start and end, and it does not count as an arrival. An older last room changes nothing.
- **Each period during which the house heard an address** becomes a row of `identifier_heard_span` with its scanners. An address that no other store names gets its row here, with no device.
- **Each count of persons that somebody confirmed** becomes a row of `occupancy_person_count_check`, with the old estimate beside it.
- **Each capture** becomes a file of its own. The upgrade's transaction does not cover these files, so an upgrade that starts again replaces each one.
  - `solver_input` holds the old header as it is, and the ids that its scanners, its rooms and its floors have here. Its version is 0, because the new solver counts its own forms from 1.
  - A phone's key is a secret, and a person can share a capture. So the file says `irk` in its place.
  - A device that the home does not know gets a negative id, so nobody can confuse it with another device.
  - For a stationary beacon, the old capture holds the room that a person gave. So its answers have no room, and they keep the solver's place.
  - A capture with no end stopped with Home Assistant. It ends at its newest line, with the reason `engine_restart`.
- **The upgrade copies neither the old captures nor the recorded paths into `pre-upgrade/`,** because nobody changes them and a week of paths can be 100MB. They stay where they are.
- A record of the past can name a room that no longer exists. 7.5.1 says what the upgrade creates for it.
- **The upgrade keeps the whole summary of a guest's stay.** The pre-engine version kept totals and counts, and not each period in a room. So `guest_stay_pre_engine_total` and `guest_stay_pre_engine_total_room` hold the first arrival, the last departure, the two counts and the time in each room. The summary of the stay adds them to the new rows, even for a stay that runs during the upgrade. When the guest was in a room that is off limits, that becomes a row of half a minute. The summary does not add its time, because the total of that room already has it. When the home no longer has that room, the upgrade creates a retired room, so the summary still has its name.
- **A stay runs only with a guest tag, and only one stay with each tag.** When a running stay has no such tag, the upgrade ends it with the reason `not_heard`, at the time when the house last heard the guest. The upgrade's list gives the id of that stay and never the guest's name, because the list can exist longer than the stay.

## 7.10 The ids in Home Assistant

### 7.10.1 What an automation can hold

| What the automation holds | What the upgrade does to it |
|---|---|
| An entity id, such as the id of a tracker | Nothing. The entity keeps it |
| The id that Home Assistant itself gave an entity or a device, as its editor writes it | Nothing. The entity and the device keep their entries in the registries |
| A label, the name of a room or a state | Nothing |
| The key of a device in an event: 'device_key' of `padspan_device_arrived` and `padspan_device_departed`, 'object_key' of `padspan_room_change` and `padspan_nfc_identify_result` | It becomes the `id` of the device, by the steps of 7.10.3 |
| The id of a tag, `padspan_…`, which PadSpan makes from that key | The same |
| The attribute `padspan_id` of a tracker or a sensor, in a template | The same |
| A key in the data of the action `padspan_ha.set_room_tag_map` | The same |

A unique id is not a reference: no automation can name an entity by it. Home Assistant has a function of its own to give an entity a new unique id, `async_update_entity` with `new_unique_id`. It changes that one value of the entry and keeps the rest.

### 7.10.2 The entities

The pre-engine version built a unique id from the keys of the things that the entity is about:

| The entity | The old unique id contains | The new one contains |
|---|---|---|
| The tracker, the room and the distance of a device | the key of the device | the `id` of the device |
| The distance from a device to one scanner | the key of the device and the key of the scanner | the `id` of each |
| The two sensors of a subzone | the key of the subzone | the `id` of the subzone |
| The light of a light group | the key of the group | the `id` of the group |
| An entity for the whole house, such as the vacation mode | no key of a thing | It stays as it is |

So the engine gives the bridge the old keys and not the old unique ids. Only the bridge knows the form of an id in Home Assistant.

The engine gives each key in every form that the pre-engine version wrote. An address has one form with `ble:` and one without it. A phone's key has one form for each byte order. A sender of a shared iBeacon identity has a form with the identity and the address. An event and an NFC tag never had the id from the old device store, and the attribute has only that id.

1. The engine creates the rows of `upgrade_bridge_key`, each with an old key and the device, scanner, vacuum, subzone or light group that has it now. It also creates the rows of `upgrade_automation_key`, each with an old key and its device.
2. The bridge computes the old and the new unique id of each entity from these rows. Then it gives each entity its new unique id, and each device of PadSpan its new identifier. Both keep their ids in Home Assistant, their names and their history.
3. The bridge replaces the old keys in its own stores, such as the key of the vacuum that a password belongs to.
4. It tells the engine that it is done, and the engine deletes the rows of `upgrade_bridge_key`.

A stop between two of these steps does no harm, because each step can run again. An entity whose old key has no row keeps its old unique id. Nothing updates it, and a person can delete it in Home Assistant.

### 7.10.3 The references to an old key

**An old key works until somebody replaces it.** While a device has a row in `upgrade_automation_key`, the bridge sends the old key in the events, the tag and the attribute, and an action accepts it. So each automation runs after the upgrade as before.

1. **The screen looks for the old keys.** An administrator opens it, and the client asks Home Assistant for the content of each automation, each script and each dashboard, with the commands that Home Assistant's own editors use. An old key is long and has a form of its own, so the search compares the whole key.
2. **The screen lists each reference,** with the automation, the position in it, and the text before and after the change. The new text has the `id` instead of the key, and nothing else changes.
3. **The person agrees for one device or for all.** The client first keeps the old content. Then it saves the new one through the editor's own command, and Home Assistant loads that automation again. When each save succeeded, the engine deletes the rows of the device in one transaction, and the bridge sends the `id` from then on. When one save fails, the client saves the old content back, and nothing changed.
4. **Home Assistant cannot save every automation.** An automation in a YAML package, an automation with no `id`, and a dashboard in the YAML mode have no command for it. The screen shows its text with the changes to copy. The device keeps its old key until the person says that they changed it.
5. **PadSpan cannot look into every program.** Node-RED, a template in a YAML file and a script on another machine can hold a key too. The screen says so, and a person can leave a device with its old key for as long as they want.

An undo gives the old content back and creates the rows again.

## 7.11 The way back

A person restores the backup of Home Assistant from before the upgrade. That restores the code, the store files and the registry of the entities together.

The store files are also still on the disk. But the entities have their new unique ids in the registry by then. So if a person installs the pre-engine version again without a restore, it creates a second entity next to each existing entity.

## 7.12 The import from PadSpan Bright

PadSpan Bright is another product, the edition with only lights. So its data needs an import, and not an upgrade. A home that has it can import its house: the floors, rooms, walls, lights, floorplans, configuration and the 3D house. The import uses the rules for a value and for the house above, and these three:

- It runs only into an empty house. If the house has a floor, a room or a floorplan, the screen does not offer the import.
- The engine creates a snapshot of the database first.
- It changes no file of PadSpan Bright.

## 7.13 The tests

- Each store has a made-up file with each case of its rules. A script writes these files, and no file holds data of a real home.
- A test stops the engine in the middle of the upgrade and finds no database.
- A second start changes nothing.
- A test stops the bridge in the middle of 7.10.2. After the next start, each entity has its new unique id and its old entity id. The made-up home has two devices, two scanners, a subzone and a light group.
- A run on a private copy of a real home happens only on the owner's machine. Its output names the store, the kind of difference and the count, and never a value.
