# 4. The database

The engine keeps its data in one SQLite file, `padspan.db`. One script makes each table, index and trigger: `custom_components/padspan_ha/engine/storage/schema.sql`. The script is the source. Its head states the rules that hold in each table, and each table and each column has a comment that says what it holds. This document gives the reasons, and it describes the whole that no single comment shows.

> [!IMPORTANT]
> The schema is a proposal. No code of the engine uses it, no store of a real home went through it, and it can change. [4.10 Open decisions](#4.10%20Open%20decisions) lists what is not settled.

## 4.1 The aims

The form of each table follows this order:

1. The schema holds the facts correctly. A key, a foreign key or a rule refuses a wrong state where SQLite can state it.
2. A reader who knows the application understands each table and each column from its name and its comment.
3. A person never waits for an answer in a way that they notice, and no other process on the machine has a problem from the writes.
4. The file is small. This aim waits until the design is clear.

A slower form that is clearer wins while the third aim holds.

## 4.2 The words of the schema

| Word | What it names |
|---|---|
| **outline** | The closed line round a room or a subzone. A **corner** is a point of it |
| **wall** | One straight side of a room |
| **barrier** | A line on a floor on which something stands, such as a door, or a built wall that weakens a signal |
| **entity** | An entity of Home Assistant |
| **report** | One item of a feed: what one receiver heard of one address at one time |
| **level** | The strength of a signal |
| **offset** | A value that the engine adds to a level or to an answer |
| **correction** | The fit of a floorplan to a room scan, and nothing else |
| **alert** | A message that goes to a person when a device moves |
| **notice** | A text on a screen that a person can dismiss |
| **span** | A time with a start and an end |

The names follow four rules:

- A table's name starts with the part of the application that it belongs to, such as `floorplan_` or `calibration_`.
- A column's name spells each word whole, and it ends with its unit where it has one, such as `_ms`, `_m` or `_dbm`.
- `id` is the one key of a row, and it never changes. `name` is a text for a person, and nothing uses it as a key.
- An id that another system makes has that system's name in its column, such as `home_assistant_area_id`.

## 4.3 Places

The house has one frame, in metres. Each place in the house is stored in that frame, one time. Only a mark on an image itself is a fraction of that image: the two ends of a known length, and what a room scan saw.

- A thing that a person drew on a floorplan names the floorplan and its floor. When the floorplan moves or gets another floor, the thing goes with it.
- A floorplan that nobody measured has a provisional place. No solve reads a thing on it. When such a floorplan goes, the places on it go too. When a measured one goes, each thing keeps its place and loses the link alone.
- A height counts from the floor of the thing. The base of a floor counts from the zero level of the house.

## 4.4 The tables

![1000](./images/database.png)

[The same picture as an SVG](./images/database.svg) is sharp at each size. A box is a table, a row is a column, and a line joins a link to the key that it names.

### 4.4.1 The house

| Part | Tables |
|---|---|
| Floors, rooms and walls | `floor`, `room`, `room_wall` |
| Floorplans | `floorplan`, `floorplan_extension`, `floorplan_helper_session`, `floorplan_reference_measurement`, `floorplan_tie_in` |
| Room scans and corrections | `floorplan_scan` and its four tables, `floorplan_correction`, `floorplan_correction_room`, `floorplan_correction_alignment` |
| Barriers | `floor_barrier`, `floor_barrier_point`, `floor_barrier_door` |
| Subzones | `subzone`, `subzone_corner` |
| Receivers | `receiver` |
| The 3D house | `house3d_piece`, `house3d_recipe`, `house3d_library_submission`, and the three tables of the camera |

A room, a floor and a receiver never go from the database. The engine retires them, because the history names them. A retired room comes back by its area in Home Assistant or by a person's choice.

### 4.4.2 Devices and identifiers

`device` holds one physical thing, with its name, its type, its marks and its current place. Each kind of identifier has a table of its own: `identifier_address`, `identifier_ibeacon`, `identifier_eddystone`, `identifier_phone_key` and `identifier_entity`.

- **A report names the address, and the address names the device.** The engine can learn days later whose address it was. It then changes one row, and no report.
- **A proof and a guess are in different tables.** `identifier_address.device_id` holds a proof alone. `identifier_address_guess` holds a guess with its rule. The database refuses a guess for an address that has a proof.
- **An address with no device is normal.** A neighbour's phone makes a new address several times each hour. Such an address has a row and its reports, and it goes when it is old.
- **An iBeacon identity can be on several devices.** `identifier_ibeacon` then holds since when that is proven, and by which fact.

### 4.4.3 Home Assistant's entities

Each entity that PadSpan uses is a row of `entity`, and each other table links to that row. When Home Assistant gives an entity a new id, the engine writes it in one place. The place of a light, the presets and the relay builds hang on that row too.

### 4.4.4 Calibration and learning

`calibration_point` holds a known place, `calibration_receiver_level` holds what each receiver heard there, and `calibration_sender` holds who sent it. The results of the calibration and of the learning have tables of their own. The engine can compute each of them again, so they go with their room or their receiver.

### 4.4.5 The history

| Table | The question that it answers |
|---|---|
| `history_rssi_report` | How strong was an address at a receiver at a time |
| `history_device_location` | Where did the solver place a device at a time |
| `history_room_span` | When was a device in which room |
| `history_heard_span` | When did the home hear an address, and by which receivers |

The guests, the robot vacuums and the statistics read these tables and keep no copy.

A capture is the one exception. It is a recording, so it owns its devices, addresses, reports and answers in the `capture_` tables. No retention, no delete and no join changes it.

### 4.4.6 Robot vacuums

A tag on a robot vacuum is a device like each other one. The robot knows its place on its own map. So each time that it stands still gives a known place with a measured signal. `robovac_clean` holds a clean, and `robovac_standstill` holds each such place. The levels and the solver's answers are the tag's rows in the common history.

### 4.4.7 Settings

`setting` holds each setting with one value. A setting that is a list has a table or a column of its own, such as `presence_automation` or `device.ignored`. A value that the database does not know has no place in it: the schema has a version, and an older engine does not open a newer database.

## 4.5 Rules with a wide effect

### 4.5.1 An id never comes back

Home Assistant, a client and a file can hold an `id` after its row went. So SQLite never gives a number two times. A restore of an older file brings older counters, and the engine then raises each counter to its value before the restore ([8.4 A restore](./08_BACKUP_AND_RECOVERY.md#8.4%20A%20restore)).

### 4.5.2 An act that a person can take back

Such an act is a row of `undo_act`, and `undo_act_change` holds each value from before it and after it. A row that the act removed stays, names the act, and each reader skips it. The undo puts a value back only while it is still as the act left it. So a later change by a person is never lost.

### 4.5.3 A join of two things

A join moves the rows of the thing that goes to the thing that stays, in one transaction.

- **Two devices:** the identifiers, the calibration points, the history, the automations and the marks move. The name of the device that stays wins. The engine refuses the join of two devices that each have a guest at that time, and of the tags of two robot vacuums.
- **Two rooms:** each link names the room that stays. The room that goes is retired, and its learned values go, because the engine learns again.
- **Two entities:** where Home Assistant gives one entity the id of another, the links move to one row.

### 4.5.4 What goes with what

A part of a thing goes with it, such as the corners of a subzone. A fact that stays true without the thing loses the link alone, such as the sender of a calibration point. A thing that the history names cannot go at all. A trigger does the few cases that a link cannot state, and its comment gives the reason.

## 4.6 Values that stay one text

A value is one JSON text only where the engine always reads and writes it whole, and it names no other row. The main ones are the parameters of a 3D recipe, the saved state of a light in a preset, the input of a line-up, and the solver's own input and state in a capture. Each other fact has a column.

## 4.7 How much the engine writes

Home Assistant's recorder uses the same disk, and an SD card wears out by writes. So the amount that the engine writes decides more than the time that a write takes.

The measurements below are from a virtual machine with 2 cores and 4 threads, SQLite 3.46.1 and made-up rows of 20 devices and 6 receivers. No SD card was measured.

| The engine writes the history | Written each day | What a power loss takes |
|---|---|---|
| each 10s | 3.3GB | 10s of history |
| each 30s | 1.7GB | 30s |
| each 60s | 1.1GB | 60s |
| each 300s | 0.35GB | 5 minutes |

The new rows alone are 43MB each day. The rest is pages: the history has the device first in its key, so each batch changes a page for each device, however few rows it adds. A key with the time first writes less, but the delete of one address then reads the whole table.

A write of each device's current place takes 6ms for 2,000 devices. The path of one device over a day takes 8ms to read. A person notices neither.

## 4.8 How long the rows stay

| Rows | How they go |
|---|---|
| Reports and places of the history | After a time that is a setting |
| An address with no device | When the home did not hear it for a time. The live state decides it, and not the column in the database ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)) |
| A device that nobody identified | The same |
| A device that a person named, followed or placed | Never by itself |
| A capture | When a person deletes it |

A delete of old rows goes in small steps, so no long transaction holds the one writer.

## 4.9 Versions

The number of the schema is in `user_version`. Each step from one version to the next runs in one transaction, after a copy of the file. The engine refuses a file with a newer number than its own. [5.6 Migrations](./05_SQLITE_RULES.md#5.6%20Migrations) gives the rules for a step.

## 4.10 Open decisions

Each row names the form in the script and the other choice.

| The question | In the script | The other choice |
|---|---|---|
| A round room | A ring of 32 corners, as each other outline | A centre and a radius, with columns, rules and triggers for circles alone |
| The link of a robot vacuum to a floorplan, and its runs through rooms | With the bridge | In the database, where a run and a clean are one kind of thing |
| The e-mail address and the notify target of an alert | In the database, so an alert goes with its device | With the bridge |
| The ended stay of a guest | It goes with the device of the tag | A stored summary that outlives the device |
| Which reports the history keeps | Rows for each known and each followed device | Each report of each address, which is about 173 million rows each day for 500 addresses |
| How long the history stays | A setting. 7 days for the reports and 30 days for the places are proposed | Another time |
| How long a capture stays | Until a person deletes it | A time that is a setting. The application before used 14 days, and a capture holds addresses and rooms |
| The images of the floorplans | In the database, so each snapshot holds them | As files beside it |
| What a snapshot holds | Everything apart from the large history and the captures | A whole copy one time each day, with no second step at a restore |
| The lowest SQLite version | 3.45.3, from the container of Home Assistant 2024.8 | 3.40.1 with no `UPSERT`, or 3.53.0, which needs Home Assistant 2026.7 |
| The time between two writes of the history | Not in the script. 300s is proposed, and 10s for the current places | 10s to 60s, with the amounts of 4.7 |
| What a power loss may take | Not in the script. `synchronous=FULL` is proposed, because the engine commits a few times each minute, and a person's last change then stays | `NORMAL`, with no sync at each commit. A person's last change can then be lost |

The radius of a place's confidence has its columns. The method that computes it is not designed.
