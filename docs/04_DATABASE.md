# 4. The database

The engine keeps its data in one SQLite file, `padspan.db`. One script creates each table, index and trigger: `custom_components/padspan_ha/engine/storage/schema.sql`. The script is the source. Its head states the rules that hold in each table, and each table and each column has a comment that says what it holds. This document gives the reasons, and it describes the whole that no single comment shows.

> [!IMPORTANT]
> The schema is a proposal. No code of the engine uses it, no store of a real home went through it, and it can change. [4.10 Choices of the design](#4.10%20Choices%20of%20the%20design) gives the choices that a reader could make in another way.

## 4.1 The aims

The form of each table follows this order:

1. The schema holds the facts correctly. A key, a foreign key or a rule refuses a wrong state where SQLite can state it.
2. A reader who knows the application understands each table and each column from its name and its comment.
3. A person never waits for an answer in a way that they notice, and no other process on the machine has a problem from the writes.
4. The file is small. This aim waits until the design is clear.

A slower form that is clearer wins while the third aim holds.

## 4.2 The words of the schema

One word names one thing. Where Home Assistant has a word for it, the schema uses that word ([the glossary of Home Assistant](https://www.home-assistant.io/docs/glossary/)). Four words differ:

| Word | Home Assistant's word | Why it differs |
|---|---|---|
| **room** | area | A room is a volume with an outline, a bottom and a top. An area is a group of devices with no shape. A room can stand for an area |
| **receiver** | scanner, adapter or proxy | A node of ESPresense or of Tasmota is a receiver too, and it is none of the three |
| **robovac** | vacuum | The maintainers chose it |
| **tag** | none | Home Assistant's `tag` is an NFC tag. The text here says `NFC tag` for that one |

The other words:

| Word | What it names |
|---|---|
| **floorplan** | An image of one floor |
| **place** | Where a thing is in the house, in three dimensions: its x, its y and its z |
| **placement** | The place, the size and the rotation of a floorplan or of a robovac's map in the house |
| **position** | The number of a thing in an order, such as in a list. It is never where a thing is |
| **viewer** | The one picture of the house on a screen. A person moves its camera: straight above the house for the plan, at an angle, or into a room ([10.5 The viewer](./10_CLIENT.md#10.5%20The%20viewer)) |
| **layer** | A group of things that the viewer draws or leaves out, such as the furniture or the floorplans |
| **marker** | A flat sign that the viewer shows at the place of a thing |
| **width, depth and height** | The size of a thing: its two sides seen from above, and how high it is |
| **volume** | A floor, a room, a subzone or a building element: its outline or its line, with a bottom and a top |
| **outline** | The closed line round a room or a subzone, as seen from above. A **corner** is a point of it. An outline with exactly two corners is a circle: its center, and a point on it |
| **wall** | One straight side of a room, from one corner to the next one |
| **building element** | A built wall, a door, a window, a doorway or an open edge. It is an upright surface with a place in the house. The word follows the built element of the building industry's standard ([IFC](https://standards.buildingsmart.org/IFC/DEV/IFC4_3/HTML/lexical/IfcBuiltElement.html)) |
| **entity** | An entity of Home Assistant |
| **report** | One item of a feed: what one receiver heard of one address at one time |
| **level** | The strength of a signal. A column that holds one says `rssi`, the radio standard's own word |
| **visit** | One sender at one spot, in the radio model |
| **line-up** | The act that gives a floorplan or a robovac's map its placement, by a person or by the engine |
| **offset** | A value that the engine adds to a level, to an answer or to a time |
| **confidence** | How sure the solver is of an answer |
| **location** | What the solver gave for a device at one time: its floor, its room and its place |
| **correction** | The fit of a floorplan to a room scan, and nothing else |
| **tag** | A device that moves with a person, a guest or a robovac |
| **beacon** | A device at a place that a person gave it. `Beacon program` is the name of a feature: it measures a robovac's tag |
| **stationary** | Said of a device that never moves |
| **known** | Said of a device about which a person or a rule did something, so that the engine keeps it |
| **maker** | The company that makes a thing: a device, a model of furniture or a robovac |
| **author** | Who or what creates or updates a row: a user at a screen, an AI, Home Assistant, the engine or the upgrade |
| **alarm** | A state that needs a person now, such as smoke, or a tag that fell off a robovac |
| **notification** | A message that goes to a person when a device moves. A **notification rule** says when it goes |
| **notice** | A text on a screen that a person can dismiss |
| **tip** | A notice about a feature of PadSpan or about its accuracy, by its id in the client's list |
| **span** | A time with a start and an end |
| **outing** | One trip of a robovac from its start to its end: a clean, a mapping pass, or a room location run |
| **standstill** | A time in which a robovac stood at one place |
| **map** | A robovac's own map, and nothing else |
| **segment** | An area of a robovac's map that the robovac cleans as one |
| **group** | Several lights that work as one light |
| **scene** | The states of lights and fans that a person saved under one name |
| **preset** | Other things that a person saved under one name: rooms for a robovac to clean, or how the viewer looks |
| **strip** | A light that is a line of lights: a strip of LEDs or a string of bulbs |
| **piece** | A piece of furniture, a set of stairs or a model that stands in the house |
| **recipe** | What the client needs to draw the form of one thing: its type, its size and its colors |
| **director** | The part of the viewer that moves its camera by itself |
| **automation** | An action that an event starts. A presence automation is PadSpan's own, and it is not in Home Assistant's list of automations |
| **wall control** | A dimmer or a switch on the wall that feeds smart bulbs |
| **power** | An electrical power in watts, or the transmit power of a sender in dBm. It is never the supply of a light |
| **shared library** | The furniture that houses share over a server. A furniture library is a file that a person imported |

**The verbs follow the same rule,** in this document, in the script and in each message. Of these, `create`, `read`, `update` and `delete` are the industry's own terms (CRUD):

| Word | What it does to a row |
|---|---|
| **create** | Inserts a new row into a table |
| **read** | Gets a row and changes nothing |
| **update** | Changes a value of a row that exists |
| **delete** | Removes a row from its table for good |
| **reference** | Holds the key of another row in a foreign key |
| **clear** | Updates a column to NULL |
| **retire** | Sets `retired_ms`. The row exists, and the house no longer uses the thing |
| **reactivate** | Clears `retired_ms`, so that the house uses the thing again |
| **keep** | Does not delete a row, or does not update a value |
| **merge** | Turns the rows of two things into the rows of one thing |
| **undo** | Gives each row of an act its values from before the act |
| **restore** | Puts a copy, such as one of the database, in the place of the original |
| **drop** | Removes a table or a column from the schema, at a step to a later version |

| Word | What the engine or a person does |
|---|---|
| **measure** | Gets a value from a radio or from a sensor |
| **compute** | Gets a value from other values |
| **hear** | Receives an advertisement, as a receiver does |
| **discard** | Takes an advertisement or a report, and stores nothing of it |
| **omit** | Creates no row for a part of a file |
| **assign** | Says to which room, floor or device a thing belongs |
| **place** | Gives a thing its place in the house |
| **move** | Gives a thing another place |
| **line up** | Gives a floorplan or a robovac's map its placement |
| **install** | Puts a version of PadSpan into Home Assistant. No text calls a new version an update, because an update changes a row |
| **upgrade** | Creates the rows of this database one time, from the files of the pre-engine version |

The names follow five rules:

- A table's name starts with the part of the application that it belongs to, such as `floorplan_` or `calibration_`.
- A column's name spells each word whole, and it ends with its unit where it has one, such as `_ms`, `_m` or `_dbm`.
- `id` is the one key of a row, and no update changes it. `name` is a text for a person, and nothing uses it as a key.
- An id of another system has that system's name in its column, such as `home_assistant_area_id`.
- **A foreign key says the relation, and not the table again.** `created_by` references an `author`, and its foreign key says so. A plain reference has the parent's name with `_id`, such as `room_id`.
- A table starts with `viewer_` only where its facts are about the picture. What a thing is, how large it is and where it is hold for the whole application.

## 4.3 Places

**The house has three dimensions, and so does each place.** It has one frame, in meters: an x, a y and a z that goes up. The z is 0 at the surface of the ground floor, unless a person gave that floor another one. Each thing has one place in the frame, stored one time. The solver, the calibration, the rules and the viewer all read that one.

Two kinds of place are stored where something measured them, and the engine computes the place in the house from them:

- **A place on an image** is a fraction of that image: the two ends of a known length, what a file gave, and what an AI proposed.
- **What a robovac measured** is on the robovac's own map, in meters from the map's origin ([3.9.5 The map of a robovac](./03_ENGINE.md#3.9.5%20The%20map%20of%20a%20robovac)).

These rules hold for the places in the house:

- **A place says which floorplans a thing is on, and no column does.** A thing is on each floorplan of its floor whose area holds the place. So a person can drag it to another floorplan or to another floor, and the engine updates its place and its floor alone.
- **When a floorplan's place, size, rotation or shear changes, a person chooses what moves:** the image alone, or the image with the things on it. The screen lists the things. The engine then updates each such place in the same transaction. The result is the one that a place as a fraction of the image would give. The rotation of a thing follows too, and on a mirrored image a door changes the side of its hinges. A thing that is also on another measured floorplan stays at first, because it fits that one.
- **A place is in meters, and no fraction of an image,** because a thing can stand in the house with no floorplan, one room shows on several floorplans, and the solver compares places of all of them. So the engine computes the places one time at a move, and not at each read.
- **A share is a fraction from 0 to 1,** such as the confidence in a room or a brightness. No column holds a percentage.
- **The engine rounds nothing.** It stores and computes each value in its full precision, and a screen rounds for its reader. A step rounds only where a whole number is a part of its method, such as the column of a cell in a grid. SQLite stores a number with a fraction in 8 bytes, so a round one takes no less room ([Datatypes in SQLite](https://www.sqlite.org/datatype3.html)).
- A floorplan that nobody measured has a provisional placement. No solve reads a thing that is on it and on no measured one, and the engine creates no calibration point there. When a person deletes such a floorplan, the engine deletes those places too. When a person deletes a measured one, each thing keeps its place.
- **A volume has a bottom and a top.** Where a subzone or a building element has none, it has those of the room at its place, or else those of its floor. A room with none has those of its floor. So a sunken room, a gallery and a half-high wall are possible, and one function of the engine gives the numbers to each reader.
- **No column holds a height above a floor.** A person types such a height and reads it, and the engine computes the z from it. When the bottom of a floor moves, the engine moves each thing on it by the same difference.
- **Where nobody gave a height, the row says so.** The engine takes the usual height for that type of thing and sets a mark that ends in `_is_provisional`. So each reader gets a whole place, and a screen can ask for the real height.
- **The floor of a thing says to which storey it belongs.** It is no second form of the z: a lamp under a gallery hangs higher than the gallery's surface, and it belongs to the hall.
- **A thing that another thing shows has no second place.** Where a piece of furniture shows a lamp, the lamp is at the piece, for the rules and on each view.
- A round room or subzone has two corners in place of three or more: the center of the circle, and a point on it. No other outline can have two, because a closed line with two corners has no area. One function of the engine gives the outline to each reader, and it computes the circle there. A person moves the circle by its center, and sets its size by the other point.

## 4.4 The tables

![1000](./images/database.png)

[The same picture as an SVG](./images/database.svg) is sharp at each size. A box is a table, a row is a column, and a line goes from a foreign key to the key that it references. A column with a list of values shows each value. Below the columns, a box shows its indexes and the rules of the whole table. The four columns that say who created and updated a row, and when, share one row there, and their foreign keys have no line.

### 4.4.1 The house

| Part | Tables |
|---|---|
| Who or what created and updated a row | `author` |
| The history of each change by a person or an AI, for each undo ([4.5.2](#4.5.2%20The%20history%20of%20the%20configuration)) | `config_act`, `config_change`, `config_change_value` |
| Floors, rooms and the corners of their outlines | `floor`, `room`, `room_corner` |
| Floorplans | `floorplan`, `floorplan_image`, `floorplan_known_length` |
| What a room scan or a drawing file gave | `floorplan_file`, `floorplan_file_omitted_part`, `floorplan_file_room`, `floorplan_file_room_corner`, `floorplan_file_wall_end`, `floorplan_file_piece` |
| What an AI read, asked and proposed | `floorplan_ai_session`, `floorplan_ai_read`, `floorplan_ai_question`, `floorplan_ai_suggestion`, the points of these two, and what a proposed placement or proposed stairs alone have: `floorplan_ai_suggestion_placement`, `floorplan_ai_suggestion_stairs` |
| Built walls, doors, windows, doorways and open edges | `building_element`, `building_element_point`, and one table for what a door, a window or an open edge alone has: `building_element_door`, `building_element_window`, `building_element_open_edge` |
| Subzones | `subzone`, `subzone_corner` |
| Receivers | `receiver` |
| The one floor that the viewer shows, where a person chose one | A column of `floor` |
| The furniture, the form of each thing that has one, and what the director follows | `furniture_piece`, `viewer_recipe` with `viewer_recipe_color`, and the three tables of the camera |
| Imported furniture libraries | `furniture_model_library`, `furniture_model`, `furniture_model_rotation`, `furniture_model_file` |

- **A room in a file is an outline, and no room of the house.** `floorplan_file_room` holds the outline's name in the file and the room that it represents. A correction of a floorplan compares the two.
- **The size of an image is at the image.** `floorplan_image` holds its width and its height in pixels, also where the file is missing. The floorplan holds the size of the area that the image shows in the house.
- **Each point of an outline or a line that a person edits is a row with its own id.** So an update of one point changes no other row, and the history says which point changed. The points that a file or an AI gave have none, because nobody edits them.
- **The room of a lamp, a beacon, a receiver, a calibration point or a subzone has no column.** The engine computes it from the place, so it is right after each change of an outline. A receiver with no place is in the room of its device's area in Home Assistant.
- **A room that a person named is another fact.** A person says in which room they walk for the calibration, which room a segment of a robovac stands for, and in which room the keys belong. Each of these has a column whose name says it, and NULL means that nobody said it.
- **A suggestion of an AI counts for nothing until a person accepts it.** It keeps the person's answer. The engine keeps one that a person called wrong longer than its session, so that no session proposes it again.

The engine never deletes a room, a floor or a receiver that the history, the calibration or another thing of the house references. It retires them. A person can delete one that nothing of this kind references, such as a room that the house never used. The delete then also deletes its own parts and what the engine learned of it. That delete reads the whole history one time, and it is rare.

Only a person reactivates a retired room. An id that Home Assistant or ESPresense gave is unique among the rooms in use, and an id of Home Assistant among the floors in use.

The files of a furniture library lie beside the database, each under its hash, because one library can have 400MB. The table holds the path and the hash of each file.

### 4.4.2 Devices and identifiers

`device` holds one physical thing, with its name, its type, its marks and the place that a person gave it. Where the solver found the device over time is in `history_device_location`, one row for each location. The newest row says where the device was last, and the retention keeps that one until a person deletes the device. The view `device_known` lists the devices about which a person or a rule did something. Each kind of identifier has a table of its own: `identifier_address`, `identifier_ibeacon`, `identifier_eddystone`, `identifier_phone_key` and `identifier_entity`.

- **A report references the address, and the address references the device.** The engine can learn days later whose address it was. It then updates one row, and no report.
- **A proof and a guess are in different tables.** `identifier_address.device_id` holds a proof alone. `identifier_address_guess` holds a guess with its rule. The database refuses a guess for an address that has a proof.
- **An address with no device is normal.** A neighbor's phone uses a new address several times each hour. Such an address has a row and its reports, and the retention deletes it when it is old.
- **A place that a person gave a device is in its row.** The device is then a beacon. No solve updates that place, and an undo gives it back. `device.stationary` says that it never moves, and no other column says it. A stationary beacon is at its place on each screen and for each rule, and the solver's answer for it only shows the solver's error. A beacon that lies there for one measurement is not stationary.
- **Where a device belongs is no place.** `device.expected_room_id` holds the room in which an automation expects the device, such as the hall for the keys, and a screen lists the ones that are missing. A device with a place has none, because the place says its room.
- **A device has one person at most,** in `device.person_id`. No row says where the person is, because the engine computes it from the person's devices ([3.4.12 Where a person is](./03_ENGINE.md#3.4.12%20Where%20a%20person%20is)). With no person in the row, the engine takes the one whose list of trackers in Home Assistant has an entity of the device.
- **The type of a device is what the device sends,** and nothing else. A guest tag has a mark of its own, and a robovac references its tag.
- **The retention deletes a device that nobody identified when it is old.** Where a person created something for the device, such as a notification rule, that row refuses the delete ([4.5.4 What a delete also deletes](#4.5.4%20What%20a%20delete%20also%20deletes)).
- **When a device was heard last** is in its addresses. The newest address of a device never expires.
- **An iBeacon identity can be on several devices.** `identifier_ibeacon` then holds since when that is proven, and by which fact.

### 4.4.3 Home Assistant's entities

Each entity that PadSpan uses is a row of `entity`, and each other table references that row. When Home Assistant gives an entity a new id, the engine updates one row. The part before the dot never changes, so a foreign key that needs a light still references a light. The points of a strip, the scenes and the relay builds reference that row too.

**What a person set up is in the database, also where the bridge carries it out.** One backup then holds everything, a restore keeps the references to rooms and devices right, and a new entity id is one updated row. [9.11 What the bridge stores](./09_BRIDGE.md#9.11%20What%20the%20bridge%20stores) lists what the bridge keeps.

| What a person set up | Tables |
|---|---|
| The lights of a room that follow people | `light_room_rule`, `light_room_rule_entity`, and a switch for each device |
| A light group: smart bulbs that work as one light, with their wall control, their wake-up, their bedtime and their night light | `light_group`, `light_group_member`, `light_group_wake_up`, `light_group_bedtime`, and the weekdays of these two |
| A curve of the day, which several light groups use: how bright and how warm the light is, and when the day starts and ends | `light_day_curve`, `light_day_curve_end` |
| The room, the volume limit and the sources of a media player | `entity_media_player`, `entity_media_source` |
| WLED lights, their saved states and their groups | `light_wled`, `light_wled_state`, `light_wled_group` |
| The scenes of the house and the relay builds | `house_scene`, `house_scene_light`, `house_scene_fan`, `relay_build` and `relay_build_part` |
| The one entity that a person picked for a job of the whole house: the rain sensor, the weather, the weather warnings, the voice of a message, and the AI that reads pictures | `entity_house_job` |
| One fact for an entity, such as that a sensor is no leak sensor | A column of `entity` |

**A row by which PadSpan switches something with no person present holds the domain of its entity.** The foreign key checks the domain, and a rule lists the ones that are allowed. So no such row can ever reference a lock or a garage door, also after a fault in the code. These rows are the presence automations, the lights of a room and the light groups.

**A relay build lists only what the wizard created,** so that a person can delete exactly that. The relays and the times are in Home Assistant's scripts, where a person can change them. A copy here would then be wrong.

**A WLED light is one controller, by its hardware address.** Home Assistant gives such a controller one light entity for each segment, and these entities change with the segments. So the row references no entity, and the bridge finds the entities by the address.

### 4.4.4 Calibration and learning

`calibration_point` holds a known place, `calibration_receiver_level` holds what each receiver heard there, and `calibration_sender` holds who sent it. The results of the calibration have tables of their own, because a test of the points takes minutes and because the model in use depends on the one before it. The engine can compute each of them again, so the delete of their receiver also deletes them. The strength of each sender and the line of each receiver belong to one row of `calibration_radio_model`, and the delete of that row deletes them. So no result belongs to an older model. The same row holds the weights with which the solver chooses a floor, because they are learned with that model and hold for it alone.

**What the engine learns from the house in use has no table,** because the history gives it. The engine learns how strongly each receiver hears a device in each room against the other receivers, and how much a floor weakens a signal. One day of reports gives at least 10,000 samples for each room and receiver in a made-up home of 20 devices and 6 receivers, and the engine reads them in 2.3s at its start. The pre-engine version stored a mean whose newest 20 samples count the most, so the history knows more than its file did. A query over `history_room_span` counts the moves between two rooms, and the bounces between two rooms that the solver mixes up. The engine computes from the outlines which rooms lie beside each other, or from the usual moves in a home with no outline.

The points of the robovacs at one spot count as one point. The engine computes these groups at each fit, so no table holds them.

### 4.4.5 The history

| Table | The question that it answers |
|---|---|
| `history_rssi_report` | How strong was an address at a receiver at a time |
| `history_device_location` | Where did the solver place a device at a time, by its whole answer. Its room is the one of that answer, before the delay. One row for each 10s, for a known or followed device. A robovac's tag has one for each solve in an outing and on the dock |
| `history_room_span` | When was a device in which room, and in which room was it last. This is the room that the screens showed, after the delay for a change of room |
| `history_heard_span` | When did the home hear an address, and by which receivers |

The robovacs and the statistics read these tables and keep no copy.

Two things have rows of their own, because the engine keeps them longer than the history and the device. A guest's stay has one row in `guest_stay_room` for each time in a room, and its whole report is a query of these rows: the arrivals, the departures, each time out and back, and the time in each room. A notification of the stay references the row that gave it.

**The accuracy has a long-term statistic.** For the days that the history still has, a query gives how often the solver was right, for the house and for each room. `accuracy_daily_statistic` holds one row for each day and each kind of known place, and the engine deletes none. Home Assistant makes the same split: [its states end after some days, and its long-term statistics stay](https://data.home-assistant.io/docs/statistics/).

A capture is a recording, so its devices, addresses, reports and answers are in the `capture_` tables. The delete or the merge of a device changes nothing in it, and a delete deletes the whole capture.

### 4.4.6 Robovacs

A tag on a robovac is a device like each other one. The robovac knows its place on its own map. So each time that it stands still gives a known place with a measured signal. The levels and the solver's answers are the tag's rows in the common history.

| What it holds | Tables |
|---|---|
| The robovac, with its tag, each choice of a person, the alarm that its tag fell off, and its last stop by an error | `robovac`, `robovac_tag_alarm`, `robovac_error_stop` |
| Its maps, their line-ups in the house, the maps as it gave them, and their segments | `robovac_map`, `robovac_map_placement`, `robovac_map_read`, `robovac_segment` |
| The cleaning presets | `robovac_preset`, `robovac_preset_room` |
| Its outings: the track, and the accuracy before and after | `robovac_outing`, `robovac_outing_track`, `robovac_outing_accuracy` |
| The places where it stood, and its own Wi-Fi level | `robovac_standstill`, `robovac_wifi_level` |
| What the engine keeps of a floor from it: the spots for the scores, and the offsets of the rooms | `robovac_survey_spot`, `robovac_room_offset_batch`, `robovac_room_offset` |

- **The model is Valetudo's.** Its words name the type of an outing, the status and the layers of a map. So the engine knows no maker's own words.
- **The address of a robovac is here, and its user and its password are not.** A person sets the address up, and it is no secret. A robovac in use has an entity, an address or both, because the bridge cannot reach it in another way.
- **A map and its line-up are two things.** A robovac can keep several maps, and a person can line one map up again. A segment, an outing and a standstill belong to the map, and the line-up gives their floor and their place in the house. So a new line-up updates one row, and it changes nothing that the robovac measured.
- **A preset references segments of its own robovac alone.** The foreign key refuses another one, because the robovac would then clean another room than the person meant.
- **Where a robovac can drive has no table.** The engine computes it from the maps and the tracks, and holds it in memory. On the machine of 4.7, the tracks of 24 months take 3.5s, beside its other work.
- **A clean and a room location run are one kind of thing,** an outing. A run is an outing of the type `target`.
- **The map in the form of Valetudo is one value.** The engine reads it whole, as it reads an image. It computes the furniture again from the newest reads, so no table holds a shape.

### 4.4.7 Settings

`setting` holds each setting with one value: what a person set, or how far a person came with a guide. What the engine computes and must keep has a table of its part, such as `calibration_radio_model`.

The engine's code has the list of the settings, with the type, the range and the default of each one, and it tests each value at each create, update and read. A setting is a row and no column for two reasons. Versions add and remove settings often. And a wrong setting has a safe value, its default, which no other fact in the database has.

A list of things with several facts each has a table or a column of its own, such as `presence_automation` or `device.ignored`. A list with one fact for each thing is a group of settings, such as the skipped steps of the setup. No setting holds the id of an entity, because a new id of the entity would then break it with no word: that is a row of `entity_house_job`. A value that the database does not know has no place in it: the schema has a version, and an older engine does not open a newer database.

## 4.5 Rules with a wide effect

### 4.5.1 SQLite gives each id one time

Home Assistant, a client and a file can hold an `id` after the engine deleted its row. So SQLite never gives a number two times. A restore of an older file has older counters, and the engine then raises each counter to its value before the restore ([8.4 A restore](./08_BACKUP_AND_RECOVERY.md#8.4%20A%20restore)).

### 4.5.2 The history of the configuration

Each change of what a person or an AI set up is in one history. It holds the act, each row that the act created, updated or deleted, and each changed value from before and after. So a person can undo one act, a group of acts such as a session of an AI, or each act after a point in time.

- **No path in the code can forget a change.** The engine creates the triggers of the history when it opens the database, from the columns that each table has. The history also holds a row that a foreign key deletes or updates.
- **An undo computes nothing.** It sets each value from before, from the last change to the first. So each place is exactly the number that it was.
- **An undo is an act too,** so a person can undo it.
- **The undo of one older act keeps later work.** The engine does not update a row that a later act updated in the same columns, and the screen lists it.
- **The engine retires a new thing that a measured history references,** such as a room in which a device was. It does not delete it.
- **A foreign key to a row that no undo creates again follows its own delete rule.** The engine clears it, or it does not create the row, or it refuses the undo.
- **A row says by itself who created it and who updated it last.** Each table has `created_ms`, `created_by`, `updated_ms` and `updated_by`, so a reader needs no search in the history. Nine tables lack them: `author`, the three tables of the history, whose act says it, and the five tables with one row for each measurement or solve. The engine alone creates those five and updates none, each row has its time, and the columns would make `history_rssi_report` 60% larger.
- **Some undos wait for another one.** The engine refuses to undo the first measurement of a floorplan while a later calibration point references the floorplan, because the point's meters rest on it. The screen lists what stands in the way.

Each table is in one of three lists in part 1 of the script, and a test holds that:

| The list | Its tables | Why |
|---|---|---|
| Needs an act | The house, the floorplans, the receivers, the notification rules, the lights, the presence automations, the scenes and the presets | A change with no open act is an error |
| Recorded with an act | The devices, their identifiers, the calibration points, the robovacs and the settings | The engine creates and updates them by itself too, and that is no change of the configuration |
| Never recorded | What the engine measured or learned, the recordings, the stays of guests, the files of images and models, and the keys of phones | It is a measurement or a large file, or a person must be able to delete it for good |

The history can hold an e-mail address of a notification rule. So the support report gives the acts, the tables and the columns, and never a value.

### 4.5.3 A merge of two things

A merge is one transaction, and a person chooses the thing that the engine keeps. What holds from now on goes to the kept thing. What was true at a time stays with the other one, and the engine keeps its row. So an undo of the merge separates the two again and loses nothing.

- **Two devices:** the kept device gets the identifiers, the calibration points, the presence automations and the marks. It keeps its own name where it has one. The other row stays as a merged device: `device.merged_into` references the kept one, and the row holds nothing that a person set. No screen lists it. The engine refuses the merge of a device with a guest into another one, because a stay has no undo. The person then keeps that device, or ends the stay first. It also refuses the merge of the tags of two robovacs.
  - **The history, the captures and the ended stays** keep the merged device, because they were measured under it. A reader of a device's history takes the rows of both. Where both have a row at one time, the row of the kept device counts, so no device is in two rooms at one time.
  - **What a device has one time,** such as its place, its form and its notification rule: the kept device gets it where it has none. It gets the rooms of a notification rule only with that rule, because a rule with no room watches each room.
  - **A phone key** goes to the kept device. No act records a key, so an undo leaves it there. The screen says so before the merge.
  - **The retention deletes a merged device** when the act of the merge is older than the limit of the acts and no row references the device.
- **Two rooms:** the outline of the kept room goes round both, and the engine retires the other room. Three things happen to the rows that reference the retired one.
  - **What holds from now on** gets the kept room: the devices that belong in it, the players, the lists of rooms, and the rooms that persons named at calibration points.
  - **What was true at a time** keeps the retired room, and a screen shows its name of then: the history, the captures, the stays of guests and the scores.
  - **What the engine learns** is deleted, because the engine learns it again.
- **Two entities:** where Home Assistant gives one entity the id of another, the engine updates each reference to one row and deletes the other one.

### 4.5.4 What a delete also deletes

A delete of one row can lose much more than that row. So the foreign keys follow three rules:

- **A foreign key deletes its row with the parent in three cases alone.** The row is a part of a thing that only a person deletes, such as a corner of a subzone. Or it is a result that the engine computes again, such as a learned level. Or it is an answer about a thing, such as `Ignore` at a finding about a receiver, and it says nothing without the thing.
- **A person's work and a measured history refuse the delete.** The engine deletes some rows by itself: a device that nobody identified, an address, and an entity that no row references. None of these deletes can delete a person's work, and neither can the delete of a person or a receiver.
- **A foreign key is cleared where the row is true without it,** such as the sender of a calibration point. That never changes what a result or a past record says.

The engine's code does the rest, each kind of row by its name. A kind that the code forgets gives an error, and no row is deleted with no word.

**Why the engine's code does it, and no trigger:**

- **A row that a foreign key or a trigger deletes tells the engine nothing.** But the live state holds a copy of many rows, and Home Assistant holds an entity for a device and for a subzone. So each delete is one function of the engine. It gets the ids of the deleted rows from the statement itself (`RETURNING`), updates the live state, and tells the bridge which entities to delete.
- **SQLite runs inside the engine,** so a statement costs no message to a server ([SQLite's page on many small queries](https://www.sqlite.org/np1queryprob.html)). On the machine of 4.7, a delete of 2,000 devices took 263ms with foreign keys and a trigger, and 95ms with one statement for each table. A person notices neither, so the speed is no reason to leave the work to a trigger.
- **The engine can delete a long history in steps.** A device with 260,000 places held the writer for 504ms in one transaction. In steps of 5,000 rows, the longest one took 27ms. All steps together took 775ms, because each one waits for the disk.

The database keeps the rules. It refuses a delete that would lose something, and one transaction makes the rest whole or not at all. The few triggers hold a rule between rows of the identifiers, and one for the kind of an entity.

| The delete | What the engine's code does first | What the foreign keys also delete |
|---|---|---|
| A device | It clears the device in its addresses, and keeps the addresses with their signal. It deletes each device that was merged into it, the notification rule, the phone keys, the presence automations, its form in the viewer, the choice of a user on the Locate screen, the history and the automatic calibration points | The other identifiers, the guesses and the refusals |
| A device that nobody identified | It clears the addresses and deletes the history. Its code names no table with a person's work | The same |
| A measured floorplan | Nothing. Each thing on it keeps its place | The known lengths, what a file gave, and what an AI read. The engine keeps the image while an undo can need it |
| A floorplan that nobody measured | It deletes each outline and each place that is on it and on no other one, because nobody measured them | The same |
| An act that is older than the limit of the history | Nothing | Its changes with their values |
| An address | It deletes the reports | What the address sent last, a guess and a question |
| A room that no row references | It deletes the last test of the calibration where an answer references the room | The corners, and the offsets from a robovac |
| A person | It deletes the line in the list of the camera | The person's figure. The devices stay, with no person |

- **The engine deletes the history first, in small steps,** because one device can have some hundred thousand rows, and each other write would wait. The rest is one transaction. After a stop in the middle, the thing still exists.
- **The screen lists what the engine will delete** before a person deletes a thing ([10.8 What a person must confirm](./10_CLIENT.md#10.8%20What%20a%20person%20must%20confirm)), and the engine creates a snapshot first.
- **A test holds the list** of the rows that a foreign key may delete. A new foreign key of this kind fails that test until somebody judged it.

## 4.6 Values that stay one text

A fact has a column, and a list has rows. The database then checks each value, a query can read it, and it needs less space, because a JSON text repeats each name in each row. These are measurements with made-up values, for one thing each:

| The value | As a JSON text | As columns |
|---|---|---|
| A preset of the viewer | 490 bytes | 68 bytes |
| A person's figure | 270 bytes | 98 bytes |
| A light in a scene | 84 bytes | 32 bytes |

A column holds a JSON text only where somebody else owns the form of the value, each reader reads it whole, and no query reads inside. A test holds the list, so a new one needs a reason here:

| The value | Why it stays one text |
|---|---|
| The sync settings, the LED setup and the states of a WLED light | WLED gives them, and it gets the same text back. A later version of WLED adds fields, and the light must get those back too |
| The map of a robovac | Valetudo owns the form. The engine reads the map whole, as it reads an image |
| The answer of an AI | It is what the AI said. The engine creates the questions and the suggestions from it, and those have columns |
| The solver's input and state in a capture | The form belongs to the version of the solver that wrote them. A replay needs the whole value |
| The parameters of a recipe, and the sheet that describes a piece | Each of the 40 types of a thing has other parameters, and the client's builders own them. The shared library owns the fields of the sheet. With one row for each parameter, they need 98 bytes in place of 41 |
| The key of a changed row in the history of the configuration | Each table has other key columns. One row for each part of a key needs 34 bytes in place of 8 |

### 4.6.1 A text for a person

**No row holds a text that PadSpan itself writes.** The row holds the id of the text and the values in it, and the catalog of each language holds the words ([10.3.2 The words](./10_CLIENT.md#10.3.2%20The%20words)). So a person reads an old row in the language that is set now, and a corrected sentence is correct in each old row too. A tip has `client_tip.tip_id`, an act of the configuration has `config_act.act_type`, and a note of the upgrade has `upgrade_note.note_type` with the name and the two values that its sentence shows.

**An id, a path or a word of another system has no upper limit.** Nothing proves how long one can be, and a cut id is another id. So the engine never cuts one. A name that only a person reads has a limit, and so has a text that a person types.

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

The path of one device over a day takes 8ms to read. A person does not notice it.

## 4.8 How long the engine keeps the rows

| Rows | When the engine deletes them |
|---|---|
| Reports and locations of the history | After a time that is a setting. The newest location of each device stays, and so does its newest time in a room |
| An address with no device | When the home did not hear it for a time. The live state decides it, and not the column in the database ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)) |
| A device that nobody identified | The same |
| A device that a person named, followed or placed | Never by itself |
| A device that was merged into another one | When the act of the merge is deleted, and no row of the history, a capture or a stay references the device |
| An act of the configuration's history | After a time that is a setting, 365 days at first |
| A guest's stay that ended, with its report | After a time that an administrator sets, or when a person deletes it |
| A capture | When a person deletes it, or some days after its end. The number of days is a setting, 14 at first, because a capture holds where persons were |

A delete of old rows goes in small steps, so no long transaction holds the one writer.

## 4.9 Versions

The number of the schema is in `user_version`. Each step from one version to the next runs in one transaction, after a copy of the file. The engine refuses a file with a newer number than its own. [5.6 Migrations](./05_SQLITE_RULES.md#5.6%20Migrations) gives the rules for a step.

## 4.10 Choices of the design

Each row names the form in the script, the reason, and the other way.

| The question | In the script, and why | The other way |
|---|---|---|
| The e-mail address and the notify action of a notification rule | In the database, because a person set them up. The delete of a device then deletes its rule too | With the bridge |
| The report of a guest's stay | One row of the stay for each time in a room, created when it happens. The time in each room is important, and the engine keeps the history for a shorter time | Sums at the end of the stay, which lose when it was |
| The places of things on a floorplan | In meters of the house, with a z. The engine updates them when the floorplan moves | As fractions of the image, so each read computes the place, and a thing on no floorplan needs a second form |
| Which reports the history keeps | Rows for each known and each followed device, because no function reads the others | Each report of each address, which is about 173 million rows each day for 500 addresses |
| How long the history stays | A setting, 7 days for the reports and 30 days for the places at first. The pre-engine version keeps 7 days | Another time |
| The places that a robovac measured | On its own map, where the robovac measured them. A new line-up then updates one row | In the house, so each new line-up updates each of them |
| The settings | Rows with a key, because versions add and remove settings often, and a wrong one has its default | A column for each setting |
| The history of locations, and where a device was last | Two facts, each in one table. The newest location of a device is its last place, and its newest time in a room is its last room. So no other table can say another one | A table with the last location of each device, which is written each 10s |
| The place that a person gave a device | Columns of the device, as a receiver, an entity and a piece of furniture have them. A solve never changes them, and an undo gives them back | The newest row of the history, which the next solve would replace |
| Which floorplan a thing is on | Its place says it | A column with the floorplan, which stops a person who drags the thing to another floorplan |
| The undo | One history of each changed value, with the value from before and after it. So a person can undo each act, and no table has a column for an undo | A form of its own for each act that a person can undo |
| How long a person can undo an act | A setting, 365 days at first, because a year of changes is small | Until a count of acts |
| The images of the floorplans | In the database, so each snapshot holds them | As files beside it |
| The files of 3D models | Beside the database, each under its hash, because one library can have 400MB | In the database |
| What a snapshot holds | The set-up of the house, the results of the calibration, and the last place and the last room of each device. A backup of Home Assistant holds the whole file | A whole copy each day |
| The lowest SQLite version | 3.45.3, from the container of Home Assistant 2024.8, the oldest release that PadSpan supports | 3.40.1 with no `UPSERT`, or 3.53.0, which needs Home Assistant 2026.7 |
| The time between two writes of the history | Not in the script. 300s, because the engine writes to the disk that Home Assistant uses | 10s to 60s, with the amounts of 4.7 |

The radius of a place's confidence has its columns. The method that computes it is not designed.
