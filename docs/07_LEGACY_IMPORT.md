# 7. The import from the application before

A home that upgrades has its data in files of the application before this one. The engine reads them one time and fills its database. This document says what it reads, how an old record becomes a row, and what a person sees of it.

> [!NOTE]
> No importer exists yet, and no store of a real home went through the schema. The rules here follow the schema, so they change with it.

## 7.1 What the engine reads

| What | Where, below Home Assistant's config folder |
|---|---|
| The stores, one JSON file for each | `.storage/padspan_ha.<name>` |
| The recorded paths of the devices | `.storage/padspan_ha.traceback_segments/` |
| The captures | `.storage/padspan_ha.capture_sessions/` |
| The images of the floorplans | `padspan_ha/maps/`, and `www/padspan_ha/maps/` in a home that never ran the version 0.38.143 or a later one |

Some files are not for the engine:

- The stores of a feature of the bridge stay with the bridge, such as the licence and the sign-in data of a robot vacuum.
- The settings are one file with keys for both parts. The engine takes its own keys. The licence key and each key of the bridge go to the bridge, and never into the database.
- A file `padspan_ha.<name>.unreadable.<time>` is one that the old application could not read and set aside. The report names it, and nothing reads it.

## 7.2 The rules of the run

### 7.2.1 One time, whole, into an empty database

The import runs in one transaction into a database with no row. A stop in the middle leaves an empty database, and the next start begins again. It never adds to a home that already has rows, and it never joins two homes.

### 7.2.2 The old files stay as they are

The engine opens them to read, and it changes and deletes none. Before the import it also puts a compressed copy of each file that it imports into `padspan_ha/pre-import/`, because a person who goes back for a day changes the originals. The copy of the settings holds the engine's keys alone, so no licence key and no sign-in data gets into the engine's folder. A factory reset removes both ([8.7 The factory reset](./08_BACKUP_AND_RECOVERY.md#8.7%20The%20factory%20reset)).

### 7.2.3 A later start never brings old data back

`legacy_store_import` holds one row for each file, with its hash. A start with a finished import reads no old file into the database. A file that changed after its import gets one line in the log and a repair issue, and it stays unread.

### 7.2.4 Only the newest old form

The importer takes the form that the last version of the old application wrote. A file of an older version stops the import with a message: start the old application one time in its last version, and then upgrade again. So the importer carries no older repair.

### 7.2.5 A failure changes nothing

The importer reads each file before it writes the first row. When one cannot be read, or when the importer has a fault, the database stays empty, the old files are whole, and a repair issue names the file and the reason. A home that starts without its rooms would look like a lost home.

A person then has two ways. They repair the file, such as from a backup, and the import starts again. Or they say that the import goes on without it: its row then has the result `unreadable`.

### 7.2.6 Nothing goes in silence

`legacy_store_import_omission` holds each record that the importer left out or changed, with a sentence for a person. The screen shows this list after the upgrade, one time, and Settings keeps it. A person must not find a moved floorplan by accident.

A test holds the rule for each store: each record of the file is a row, or it is on that list.

## 7.3 General rules for a value

- A value in a wrong form gets the form of the schema where that is possible, such as an address with no colons. Where it is not, the importer makes no row and lists the value.
- A number outside its range goes to the end of the range, as in the old application. A word that no list knows becomes `not known` or the default, and the list names it.
- A setting that nothing read in the old application is left out.
- A mark of a migration that ran is no setting. The importer reads it where a rule here needs it, and it stores none.
- **A place that a person measured wins over a place that a program guessed.**

## 7.4 The house

### 7.4.1 Floors and rooms

- **A floor** is known by the id of Home Assistant's floor, or by a word of PadSpan's own. The bridge sends the list of Home Assistant's floors before the import. An area with no floor is normal in a home with one floor.
- **A floor with no storey number** gets a guess from its height and its name, and the screen asks for the real number. The number decides how much signal a floor takes.
- **The height of a floor that a person set** stays. Home Assistant has no such value.
- **A room** was known by its name. The importer makes one row for each room and links it to the area of Home Assistant with that name. Each other row then names the room by its `id`.
- **A name that no area has** comes from a rename while the old application was not running, or from an old record. With a floor beside it, it becomes a retired room. With none, the record goes to the list.
- **Two rooms with one name** never become one.
- **A home that used no areas** had the layout source `Standalone`. Its rooms have no area, and the bridge asks for them later.

### 7.4.2 Floorplans

- The bytes of the image go into the database. A floorplan with a missing file keeps its size and has no image.
- A floorplan with no scale gets a provisional place over the rooms of its floor.
- A mirrored floorplan gets the same place as a turn and a shear, because each length in the schema is above 0.
- A correction of a floorplan becomes an act that a person can take back.

### 7.4.3 Drawings

- **A room with a drawing on several floorplans** has one outline in the house. The list names each drawing that differs from it.
- **A round room or subzone** becomes a ring of 32 corners.
- **A colour** in another form than `#rrggbb` becomes `none set`, and the list names it.
- **A placeholder box** for a room that nobody drew stays marked as one with `starter_house`, so the drawing step stays open for it.

## 7.5 Devices and receivers

- A device with a name or a mark from a person becomes a known device. Each other one becomes an address with no device, or a device that nobody identified.
- A proof with no time gets the time at which the address was first heard.
- One iBeacon identity on several devices gets one row, and a link to each of them.
- A receiver with several marks for `out of use` takes `lost` first.
- An alert with no switch and no target gets no row.

## 7.6 Entities, rules and the 3D house

- Each entity id makes one row of `entity`, or finds it.
- An automation that can never run is left out and listed: one with an unknown trigger or action, or with no device and no name.
- A rule with several values becomes one rule for each value, in the same order.
- A run of lights with no direction or no points gets no row, because no screen drew it.

## 7.7 Calibration

- Each point gets one sender. A point of a device that is gone gets a sender with no device, one for each old key, because the strength of a sender comes from its points.
- **A point that the old application took by itself from a pinned beacon keeps its mark `automatic`.** Nobody checked that the beacon was still there. So a person can find these points and remove them together.
- The last result of the calibration test is left out. A person runs the test again.
- A point of a robot vacuum names its clean, so its undo still works.

## 7.8 History

- Two changes of room that follow each other become one span.
- A record of the past can name a room that no longer exists, because a rename never changed old records. 7.4.1 says what happens to it.
- The stay of a guest becomes a row. The old time in each room is one sum with no start and no end, so it goes to the list.

## 7.9 The bridge's part

The entities, their history and each automation of a person must stay.

1. The engine writes into `legacy_store_key` which old key became which `id`.
2. The bridge reads it one time and gives each entity of PadSpan its new unique id in Home Assistant's registry. The entity id stays, and so do the name, the history and the automations.
3. The bridge writes the new ids into its own stores.
4. It tells the engine that it is done, and the engine empties the table.

A stop between two of these steps does no harm, because each step can run again.

## 7.10 The import from PadSpan Bright

PadSpan Bright is the edition with lights alone. A home that has it can bring its house along: the floors, rooms, walls, lights, floorplans, settings and the 3D house. The import uses the rules above and these three:

- It runs only into an empty house. Where the house has a floor, a room or a floorplan, the screen offers nothing.
- A snapshot of the database comes first.
- It changes no file of PadSpan Bright.

## 7.11 The tests

- Each store has a made-up file with each case of its rules. A script writes these files, and no file holds data of a real home.
- A test stops the engine in the middle of the import and finds an empty database.
- A second start changes nothing.
- A run on a private copy of a real home happens on the owner's machine alone. Its output names the store, the kind of difference and the count, and never a value.
