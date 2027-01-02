# 4. The database

The engine keeps its data in one SQLite file, `padspan.db`. One script creates all tables, indexes and triggers: `custom_components/padspan_ha/engine/storage/schema.sql`. Only a capture has a file of its own, and the script `custom_components/padspan_ha/engine/storage/capture.sql` creates it ([4.4.5 Positioning](#4.4.5%20Positioning)). The first script defines the schema, and this document explains it. The comment at the top of the script states the rules for all tables. Each table, column, check, key and index also has its own comment.

> [!NOTE]
> The database schema is at version 59. The storage code and the upgrade use it, and no data from a real home was loaded into it. [4.10 Design choices](#4.10%20Design%20choices) gives the reason for each choice, and the alternative.

## 4.1 The aims

These aims decide the form of each table, in this order:

1. The schema holds the facts correctly. Where SQLite can express a rule, a key, a foreign key or a check refuses wrong data.
2. A reader who knows the application understands each table and each column from its name and its comment.
3. A person never notices that they wait for the database, and the writes do not disturb other programs on the machine.
4. The file is small. This aim is considered only after the design is clear.

A clearer form wins over a faster one, as long as the third aim is met.

## 4.2 Schema terms

One term names one thing. **When Home Assistant's documentation has a term for a thing, the schema uses that term for the same thing.** The sources are [Home Assistant's glossary](https://www.home-assistant.io/docs/glossary/), its user documentation and its developer documentation:

| Term | What it names | Home Assistant's page |
|---|---|---|
| **scanner** | A radio that receives Bluetooth signals: an adapter, a proxy, or a node of ESPresense or Tasmota | [Bluetooth](https://www.home-assistant.io/connectivity/bluetooth/) |
| **vacuum** | A robot that cleans the floors | [Vacuum](https://www.home-assistant.io/integrations/vacuum/) |
| **level** | The number of a floor: 0 is the ground floor, and a basement is below 0 | [Floors](https://www.home-assistant.io/docs/organizing/floors/) |
| **signal strength** | How strongly a scanner hears a signal. The name of such a column contains `rssi` | [Sensor](https://www.home-assistant.io/integrations/sensor/) |
| **manufacturer** | The company that makes a thing: a device, a model of furniture or a vacuum | [Device registry](https://developers.home-assistant.io/docs/device_registry_index) |
| **Identity Resolving Key** | The secret key that says which device uses a changing address | [Private BLE Device](https://www.home-assistant.io/integrations/private_ble_device/) |
| **announcement** | A message that a media player speaks to a person | [Glossary, text-to-speech](https://www.home-assistant.io/docs/glossary/) |
| **AI Task** | The entity that reads an image for PadSpan | [AI Task](https://www.home-assistant.io/integrations/ai_task/) |
| **light group**, **scene**, **automation**, **notification**, **person**, **area** | As in Home Assistant | [Glossary](https://www.home-assistant.io/docs/glossary/) |

Four terms look like Home Assistant's terms, but have a different definition in PadSpan:

| Term | Home Assistant's term | Why it differs |
|---|---|---|
| **device** | device | A device here is a thing that sends Bluetooth signals or that Home Assistant tracks. Home Assistant's own device is an entry in its registry, and a column that holds the id of one is `home_assistant_device_id` |
| **room** | area | A room is a part of the house with an outline, a bottom and a top. An area is a group of devices and has no outline. A room can represent an area, and a room can also have no area |
| **entity id** | entity ID | `entity_id` is the `id` of a row of `entity`. Home Assistant's own entity ID is a text such as `light.desk`, and only `entity.home_assistant_entity_id` holds it |
| **tag** | none | A device that moves with a person, a guest or a vacuum. Home Assistant's `tag` is an NFC tag. These documents always write `NFC tag` for that one |

The other terms:

| Term | What it names |
|---|---|
| **floorplan** | An image of one floor |
| **place** | Where a thing is on its floor, in three dimensions: its x, its y and its z |
| **placement** | The place, the size and the rotation of a floorplan or of a vacuum's map on its floor |
| **position** | The number of a thing in an order, such as in a list. It never says where a thing is |
| **viewer** | The one picture of the house on a screen. A person moves its camera: straight above the house, at an angle, or into a room ([10.5 The viewer](./10_CLIENT.md#10.5%20The%20viewer)) |
| **layer** | A group of things that the viewer can show or hide, such as the furniture or the floorplans |
| **marker** | A flat sign that the viewer or a floorplan's image shows at the place of a thing |
| **width, depth and height** | The size of a thing: its two sides seen from above, and how high it is |
| **floor material** | The material of a room's floor, indoors and outdoors |
| **outline** | The closed line around a room or a subzone, as seen from above. A **corner** is a point of it. A round outline has two rows: its center, and a point on the circle |
| **wall** | One straight side of a room, from one corner to the next one |
| **floor component** | A built wall, a door, a window, a doorway or an open edge. It is an upright surface that belongs to one floor. The surface on which a person walks is not one |
| **built wall** | A floor component that weakens a signal and has no opening. It stands where no side of a room is, or it goes through several rooms |
| **entity** | A Home Assistant entity |
| **report** | One item of a feed: what one scanner heard from one address at one time |
| **signal strength at 1m** | How strongly a scanner hears one sender at a distance of 1m. The name of such a column contains `rssi` and `1m` |
| **walk** | A walk by a person who carries a device, for the calibration |
| **visit** | All calibration points of one sender at one spot, which the radio model counts as one |
| **line-up** | The act that gives a floorplan or a vacuum's map its placement, by a person or by the engine |
| **spot** | A small area around one place, such as a cell of 0.5m. All measurements in it count as one |
| **score spot** | A cell of a vacuum's map that never gives a calibration point, so that the scores have places that the calibration does not know |
| **offset** | A value that the engine adds to a signal strength, to an answer or to a time |
| **confidence** | How sure the solver is of an answer |
| **location** | What the solver gave for a device at one time: its floor, its room and its place |
| **correction** | The fit of a floorplan to a room scan, and nothing else |
| **beacon** | A device at a place that a person gave it. `Beacon program` is the name of a feature: it measures a vacuum's tag |
| **stationary** | Describes a device that never moves |
| **known** | Describes a device that the engine keeps, because a person or a rule did something with it |
| **author** | Who or what creates or updates a row: a user at a screen, an AI, Home Assistant, the engine or the upgrade |
| **alarm** | A state that needs a person now, such as smoke, or a tag that fell off a vacuum |
| **notification rule** | The rule that says when the engine sends a person a notification about the move of a device |
| **recipient** | A phone, an e-mail address or an action of Home Assistant to which PadSpan sends notifications. Home Assistant's SMTP integration has the same term |
| **notice** | A text on a screen that a person can dismiss |
| **tip** | A notice about a feature of PadSpan or about its accuracy. The client has the list of all tips |
| **span** | A period with a start and an end |
| **snapshot** | A copy of the database that the engine creates, without the history and the stays of guests ([8.2 Snapshots](./08_BACKUP_AND_RECOVERY.md#8.2%20Snapshots)) |
| **capture** | A recording of the signals and of the solver's answers that a person started, for a later replay. Each one is a file of its own |
| **outing** | One trip of a vacuum from its start to its end: a clean, a mapping pass, or a room location run |
| **standstill** | A period when a vacuum did not move |
| **map** | A vacuum's own map, and nothing else |
| **segment** | An area of a vacuum's map that the vacuum cleans as one |
| **group** | Several lights that work as one light |
| **scene** | The states of lights and fans that a person saved under one name |
| **preset** | The rooms for a vacuum to clean, which a person saved under one name |
| **view** | From where the viewer shows the house: the place of its camera, and the floors |
| **style** | What the viewer draws and how: the theme, the light, and which things it shows |
| **strip** | An object that is a line of lights: a strip of LEDs or a string of bulbs |
| **object** | A thing that stands, hangs or lies in the house: furniture, stairs, a lamp, a sensor, a scanner or a beacon. It can represent an entity, a device or a scanner |
| **suggestion** | A thing that a file or an AI proposes for the house. It changes nothing until a person accepts it |
| **piece** | A piece of furniture in the file of a room scan |
| **form** | How a thing looks in the house: its type, its size and its colors |
| **configuration** | Everything that a person or an AI set up: the rooms, the floorplans, the lights, the rules, and the choices with one value for the whole house. Most of it has tables of its own. Nothing in PadSpan is called a setting |
| **configuration key** | The name of one choice with one value for the whole house, in a row of `configuration_general` |
| **configuration changes** | What each act created, updated or deleted, for an undo: the other tables whose name starts with `configuration_` |
| **history** | The recorded signals, locations and periods: `positioning_signal_strength`, `positioning_device_location`, `positioning_room_span` and `identifier_heard_span` |
| **job** | What an entity does for the house, or at a door or a window |
| **director** | The part of the viewer that moves its camera by itself |
| **automation** | An action that an event starts. A presence automation is PadSpan's own, and it is not in Home Assistant's list of automations |
| **wall control** | A dimmer or a switch on the wall that controls smart bulbs |
| **power** | An electrical power in watts, or the transmit power of a sender in dBm. For a light, the terms are `turned on` and `turned off` |
| **shared library** | The furniture that houses share over a server. A furniture library is a file that a person imported |

**The verbs follow the same rule,** in this document, in the script and in each message. The industry's own terms are `create`, `read`, `update` and `delete` (CRUD):

| Verb | What it does to a row |
|---|---|
| **create** | Inserts a new row into a table |
| **read** | Gets a row and changes nothing |
| **update** | Changes a value in an existing row |
| **delete** | Removes a row from its table permanently |
| **reference** | Holds the key of another row in a foreign key |
| **clear** | Updates a column to NULL |
| **retire** | Sets `retired_ms`. The row still exists, and the house no longer uses the thing, or the vacuum or the library that it came from no longer has it |
| **reactivate** | Clears `retired_ms`, so that the house uses the thing again |
| **keep** | Does not delete a row, or does not update a value |
| **merge** | Turns the rows of two things into the rows of one thing |
| **undo** | Gives each row of an act its values from before the act |
| **restore** | Replaces the original with a copy, such as a copy of the database |
| **drop** | Removes a table or a column from the schema, in a step to a later version |

| Verb | What the engine or a person does |
|---|---|
| **measure** | Gets a value from a radio or from a sensor |
| **compute** | Gets a value from other values |
| **hear** | Receives an advertisement, as a scanner does |
| **discard** | Takes an advertisement or a report, and stores nothing of it |
| **omit** | Creates no row for a part of a file |
| **assign** | Says to which room, floor or device a thing belongs |
| **place** | Gives a thing its place in the house |
| **move** | Gives a thing another place |
| **line up** | Gives a floorplan or a vacuum's map its placement |
| **save** | Keeps what a person changed on a screen. The engine then creates, updates or deletes the rows |
| **dismiss** | Removes a notice from the screens, so that it does not come back |
| **snooze** | Removes a notice from the screens for some time |
| **install** | Puts a version of PadSpan into Home Assistant. No text calls a new version an update, because an update changes a row |
| **upgrade** | Moves a home and its data to a later version. The upgrade from the pre-engine version creates the rows of this database from the files of that version |

The names follow these rules:

- A table's name starts with the part of the application that it belongs to, such as `floorplan_` or `calibration_`.
- No name has an abbreviated word. When the value of a column has a unit, the name ends with it, such as `_ms`, `_m` or `_dbm`.
- **Five endings have one meaning in every table.** `_by` references an `author`. `_method` says how something was created, found, measured or computed. `_number` counts the parts of one thing from 1. `_position` is a place in an order, from 0. `_sha256` is a hash.
- `id` is the one key of a row, and no update changes it. `name` is a text for a person, and nothing uses it as a key.
- When a column holds an id from another system, its name contains the name of that system, such as `home_assistant_area_id`.
- **The name of a foreign key says what the reference is for.** `created_by` references an `author`. The name does not repeat that, because the foreign key itself already says it. When a reference has no special purpose, its name is the parent's name with `_id`, such as `room_id`.
- A table's name starts with `viewer_` only when its facts are about the picture. The type, the size and the place of a thing are facts for the whole application.

## 4.3 Places

**The house is three-dimensional, and so is each place in it.** The house has one coordinate system in meters, with an x, a y and a z that points up. Each floor has a place in it: the x, the y and the z of the floor's origin, and a rotation.

**Everything on a floor is tied to that floor.** A room, a wall, a door, an object, a subzone, a floorplan, the map of a vacuum, a calibration point and a recorded location each have their place in the coordinates of their floor, where the z is 0 at the floor's surface. So when a person lines up two floors or corrects the height of a floor, the engine updates one row, and everything on the floor moves with it. The configuration changes then have one change, and an undo updates one row too.

**Each thing still has one place, in three dimensions.** The database stores it once. One engine function adds the place of the floor, and the solver, the calibration, the rules and the viewer all read the result. The engine keeps these results in memory and computes them again only after a change.

Three kinds of place are in other coordinates. The engine computes the place on the floor from them:

- **A place on an image** is stored as a fraction of the image's width and height. These are the two ends of a known length, the places in an imported file, and the places that an AI proposed.
- **A place that a vacuum measured** is stored on the vacuum's own map, in meters from the map's origin ([3.9.5 The map of a vacuum](./03_ENGINE.md#3.9.5%20The%20map%20of%20a%20vacuum)). A calibration point of a vacuum takes its place from there too, through its standstill.
- **A point of a strip** is stored in meters from the place of its object. So a move or a rotation of the strip updates one row.

These rules hold for all places:

- **The place of a thing decides which floorplans show it,** and no column links a thing to a floorplan. A floorplan shows each thing on its floor whose place is inside the part of the image that shows. So a person can drag a thing to another floorplan or to another floor, and the engine updates only its place and its floor.
- **When a person lines up a floorplan with one of another floor, the whole floor moves.** That is how two floors get the right place relative to each other. `floor.line_up_is_provisional` says that nobody did it yet.
- **When a person changes the place, the size, the rotation or the shear of a floorplan on its floor, they choose what moves:** only the image, or the image with the things on it. The screen lists the things. The engine then updates each of these places in the same transaction, so that each thing stays at the same point of the image. The rotation of the things changes too, and when the image is mirrored, the hinges of a door change sides. When a thing is also on another measured floorplan, the engine does not move it unless the person selects it, because its place fits the other floorplan.
- **A place is in meters and not a fraction of an image,** for three reasons. A thing can be in the house without any floorplan. Several floorplans can show the same room. And the solver compares places from all floorplans. So the engine computes the places once when a floorplan moves, and not during each read.
- **A crop or a rotation of an image updates one row.** The placement of a floorplan is the placement of its whole image, and four fractions say which part of the image shows. So a crop does not move a place on the image, and a rotation of the image is a new rotation on the floor.
- **A share of a whole is a fraction from 0 to 1,** such as the confidence in a room or a brightness. No column holds a percentage.
- **The engine does not round.** It stores and computes each value in full precision, and only a screen rounds. A computation uses a whole number only where its method needs one, such as the column of a cell in a grid. SQLite stores a number with a fraction in 8 bytes, so a rounded number would need the same space ([Datatypes in SQLite](https://www.sqlite.org/datatype3.html)).
- **A floorplan that nobody measured has a provisional placement.** When only such floorplans show a thing, its x and its y are a guess. The same holds for a thing that no floorplan shows, when its floor has only such floorplans. On a floor with no floorplan, each place counts. No solve uses a guessed place, and the engine creates no calibration point at one. This is not the same as a mark such as `z_is_provisional` on a thing, which says only that one number is the usual one. When a person deletes such a floorplan, the engine deletes these places too. When a person deletes a measured floorplan, each thing keeps its place.
- **A room, a subzone and a floor component have a bottom and a top.** When a subzone or a floor component has none of its own, it gets them from its room, and outside of a room from its floor. When a room has none of its own, its bottom is the surface of the floor, and its top is the height of the floor. So sunken rooms, galleries and half-high walls are possible. One engine function gives these heights to every reader.
- **The z of a thing is its height above the surface of its floor.** A person types and reads the same number. When the bottom of a room changes, such as the bottom of a sunken room, the engine moves each thing in that room by the same difference, because a thing is tied to its floor and not to a room.
- **An object that is attached to another one has its own place on the floor.** When a person moves the shelf, the engine moves the strip below it in the same transaction. If the place of the strip were relative to the shelf, the same column would have two meanings, and a delete of the shelf would leave a wrong place.
- **A row with no floor has its place in the coordinates of the house.** That is a floorplan that nobody assigned, an old calibration point, a location for which the solver gave no floor, and a view of all floors.
- **When nobody gave a height, the row says so.** The engine uses the usual height for that type of thing and sets a mark that ends in `_is_provisional`. So each reader gets a complete place, and a screen can ask for the real height. A size is different: a light or a tag can have a form with no size. The column is then NULL, and the client draws the usual size of that type.
- **The floor of a thing is a fact of its own.** The z cannot give it. For example, a lamp under a gallery hangs higher than the surface of the gallery, but it belongs to the hall.
- **A thing that stands in the house has its place once, in its object.** When an object represents a lamp, the place of the object is the place of the lamp, for the rules and in the viewer.
- **The outline of a room or a subzone says its shape.** A circle has two rows: its center and a point on it. Each corner repeats the shape, so the database refuses a third corner of a circle, and a corner in a room with no outline. One engine function computes the circle for every reader. A person moves the circle by its center and changes its size with the other point.

## 4.4 The tables

![1000](./04_DATABASE.png)

Open the picture in full size to read the tables. Its title says which version of the script it shows. [The same picture as an SVG](./04_DATABASE.svg) is sharp at any size, and [the draw.io file](./04_DATABASE.drawio) is the one to click through. A tool draws all three from the script, so nobody edits them by hand. In draw.io, a click on a table, a key or an arrow shows what it joins, and the view stays where it is. The tables in the file of a capture are not in it. Each box is a table, and each line of text in it is a column. An arrow goes from a foreign key to the key that it references. For a column with a fixed list of values, the box shows the values. Below its columns, a box shows the indexes and the checks of the whole table. The four columns that say who created and updated a row, and when, share one line of text, and the picture draws no arrows for them.

The tables have 13 parts. The script has the same parts in the same order, and a check compares the two.

### 4.4.1 General configuration and configuration changes

**The configuration is everything that a person or an AI set up:** the rooms, the floorplans, the lights, the rules, and the choices with one value for the whole house. Most of it has tables of its own in the other parts. This part holds two things. `configuration_general` holds the choices for the whole house, such as how long the engine keeps the history. The other tables hold each change to the whole configuration, for an undo. Nothing in PadSpan is called a setting.

| What it holds | Tables |
|---|---|
| Who or what created and updated a row | `author` |
| Each choice with one value for the whole house | `configuration_general` |
| Each change by a person or an AI, for an undo ([4.5.2](#4.5.2%20The%20configuration%20changes)) | `configuration_act`, `configuration_change`, `configuration_change_value` |

The engine's code has the list of all configuration keys, with the type, the range and the default of each one. [CONFIGURATION.md](./reference/CONFIGURATION.md) shows that list, with the function of each key and its name in the pre-engine version. The engine checks each value when it creates, updates or reads it. Each choice is a row and not a column for two reasons. First, versions often add and remove choices. Second, a wrong value here has a safe substitute, which is its default. No other fact in the database has that.

- A value that the engine computes and must keep is in a table of its part, such as `calibration_radio_model`.
- A list whose items have several facts has its own table, such as `presence_automation`. A choice for a thing is a column of that thing, such as `device.tracking_choice`.
- A list whose items have only one fact is a group of configuration keys, such as the lines of the morning message.

An older engine never opens a database with a newer schema, so the database never holds a value that its engine does not know.

### 4.4.2 House

| What it holds | Tables |
|---|---|
| Floors, rooms and the corners of their outlines | `floor`, `room`, `room_corner` |
| The floor components: built walls, doors, windows, doorways and open edges | `floor_component`, `floor_component_point`. `floor_component_entity` holds the contact sensor, the opener and the lock of a door or a window. `floor_component_door` holds what only a door has |
| The objects: each thing that stands, hangs or lies in the house, with its place and its form. Stairs have a row of their own for what only they have | `house_object` with `house_object_color`, `house_object_stairs` |
| A strip or another line of lights, and its points | `house_object_strip`, `house_object_strip_point` |
| Imported furniture libraries | `furniture_model_library`, `furniture_model` |

- **Each thing that stands in the house is an object.** `house_object` holds the place, the type, the size and the colors of a piece of furniture, a lamp, a sensor, a scanner or a beacon. The viewer draws it from one row in every view, and the solver reads the same place.
- **An object can represent an entity, a device or a scanner.** It then shows the state of that thing, and the thing is where its object is. So no other table has a place for them. An entity can have several objects, such as three lamps on one switch.
- **Each thing has one name.** A device has it in its own row, and a scanner has the name of its device in Home Assistant. An object that represents an entity can have a name of its own, because one switch can have three lamps.
- **An object can be attached to another one,** such as a strip under a shelf. When a person moves the shelf, the strip moves with it. A subzone can be attached in the same way, such as the subzone around a bed.
- **An object that shows a model from a library has the size of the model,** and its row repeats no size. The row holds a size only when a person gave another one.
- **The entities of doors and windows are rows,** one for each job: the state, the opener and the lock. When a door becomes a window, its entities stay.
- **When a person can edit the points of an outline or a line, each point is a row with its own `id`.** So an update of one point changes no other row, and the configuration changes say which point changed. The points from a file or from an AI have no `id`, because nobody edits them.
- **No column holds the room of a lamp, a beacon, a scanner, a calibration point or a subzone.** The engine computes the room from the place, so it is still right when somebody changes an outline. When a scanner has no place, the engine uses the area of its device in Home Assistant.
- **A room that a person stated has its own column.** Examples are the room of a walk for the calibration, the room that a vacuum's segment represents, and the room where the keys belong. NULL means that nobody stated it.
- **A row holds a loss only when a person typed it.** The material of a wall says the usual loss, so the two can never disagree.
- **A wall of a room is a side of its outline, with its color, its material and its loss.** So a wall follows each change to the outline, and the viewer and the solver read the same wall. A built wall is a separate thing, for a wall that is not a side of a room.

The engine never deletes a room, a floor or a scanner that the history, the calibration or another thing in the house references. It retires them. A person can delete a room, a floor or a scanner that nothing references, such as a room that the house never used. The engine then also deletes its parts and what it learned about it. That delete reads the whole history once, and it is rare.

Only a person reactivates a retired room. Two rooms in use never have the same Home Assistant id or the same ESPresense id, and two floors in use never have the same Home Assistant id.

The models of a furniture library are stored beside the database, because one library can be 400MB. **Each model is one file** in the binary form of [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html), which holds the mesh, the materials and their pictures, upright and in meters. The import creates it from the files of the library. So the viewer reads one form, and it gets a piece with one request. The name of each file is its hash, and the row of the model holds the hash.

### 4.4.3 Floorplans

| What it holds | Tables |
|---|---|
| Floorplans. `floorplan_vacuum_map` says which map of a vacuum a floorplan shows, and which part of it | `floorplan`, `floorplan_image`, `floorplan_known_length`, `floorplan_vacuum_map` |
| The file of a room scan or of a drawing: the ends of its walls, and what the import omitted | `floorplan_file`, `floorplan_file_wall_end`, `floorplan_file_omitted_part` |
| What an AI read and asked | `floorplan_ai_session`, `floorplan_ai_read`, and `floorplan_ai_question` with `floorplan_ai_question_point` |
| What a file or an AI proposes for the house | `floorplan_suggestion` with `floorplan_suggestion_point`. `floorplan_suggestion_placement` holds what only a proposed placement has |

- **A room in a file is only a suggestion.** Its row holds its name in the file and the room of the house that it represents. When a person corrects a floorplan, the engine compares the two outlines.
- **The floorplan of a vacuum's map has no placement of its own.** The map has one, and the engine computes the place of the image from it. When a person drags the image, the engine updates the placement of the map. So the image and the vacuum's path always fit each other.
- **`floorplan_image` holds the width and the height of the image in pixels,** even when the image file is missing. A blank floorplan has no image. The floorplan holds the size of the area that the image shows, in meters.
- **A suggestion has no effect until a person accepts it.** It is a room, a piece of furniture, stairs or another thing that a file or an AI proposes, and its row holds the person's answer. So a screen has one list and one form for all of them. When a person called an AI's suggestion wrong, the engine keeps that row after the session ends, so that no later session proposes the same thing again.

### 4.4.4 Scanners, devices and identifiers

`device` holds one physical thing, with its name, its type and its marks. The place that a person gave it is in its object (`house_object`). `positioning_device_location` holds where the solver found the device over time. Its newest row for a device says where the device was last, and the engine keeps that row until a person deletes the device. The view `device_known` lists the devices with which a person or a rule did something. Each kind of identifier has its own table.

| What it holds | Tables |
|---|---|
| A scanner: a radio that hears the signals of the devices | `scanner` |
| A device, and the view of the devices that the engine keeps | `device`, `device_known` |
| An address, and what it sent last | `identifier_address`, `identifier_address_payload` |
| A guess that an address belongs to a device, a question to a person about it, and the addresses that somebody refused | `identifier_address_guess`, `identifier_address_question`, `identifier_address_refusal` |
| An identity that a sender advertises, which is an iBeacon identity or an Eddystone UID, and each device that sends it | `identifier_advertised_identity`, `identifier_advertised_identity_device` |
| An Identity Resolving Key, and an entity that represents a device | `identifier_identity_resolving_key`, `identifier_entity` |
| A rule that discards or accepts advertisements before the engine stores them | `identifier_filter_rule` |
| When the home heard an address, and with which scanners | `identifier_heard_span`, `identifier_heard_span_scanner` |

- **A report references the address, and the address references the device.** The engine can learn days later which device an address belongs to. It then updates one row, and no report.
- **Proofs and guesses are in different tables.** `identifier_address.device_id` holds only a proof. `identifier_address_guess` holds a guess with its rule. The database refuses a guess for an address that has a proof.
- **An address without a device is normal.** A neighbor's phone uses a new address several times an hour. Such an address has a row and its reports, and the engine deletes it when it is old.
- **The object of a device holds the place that a person gave it** (`house_object`). The device is then a beacon. No solve updates that place, and an undo restores it. `device.stationary` says that the device never moves, and no other column says it. Each screen and each rule uses the place of a stationary beacon, and the solver's answer for it only shows the solver's error. A beacon that lies at a place for only one measurement is not stationary.
- **The room where a device belongs is not its place.** `device.expected_room_id` holds the room in which an automation expects the device, such as the hall for the keys. A screen lists the devices that are not in their room. A stationary device with a place belongs at that place, so this column is empty there.
- **The type of a device says what sends the signal,** and nothing else. Another column marks a guest tag, and `device.vacuum_id` says on which vacuum a tag is.
- **When a device that nobody identified is old, the engine deletes it.** When a person created something for the device, such as a notification rule, the foreign key refuses that delete ([4.5.4 What a delete also deletes](#4.5.4%20What%20a%20delete%20also%20deletes)).
- **The addresses of a device hold the time at which it was last heard.** The engine never deletes the newest address of a device because of its age.
- **Several devices can send the same identity,** such as the beacons of one pack. `identifier_advertised_identity.shared` is then 1, and nothing sets it to 0 again.
- **An advertised identity stays after the delete of its device.** The undo of the delete then gives the identity back to the device. The retention deletes an identity with no device later, but never a shared one.

### 4.4.5 Positioning

**Positioning says where each device is in the house, and how good that answer is.** The solver computes the place of each device from the signal strengths that the scanners measure ([03_ENGINE.md](./03_ENGINE.md)). The present places are only in the live state in memory ([06_LIVE_STATE.md](./06_LIVE_STATE.md)). These tables hold the recorded signals and locations, the calibration, and the tests of the accuracy.

| What it holds | Tables |
|---|---|
| How strongly a scanner heard an address at a given time | `positioning_signal_strength` |
| Where the solver placed a device at a given time. The room is the room of that one answer, before the delay for a change of room. A known or followed device has one row every 10s. A vacuum's tag has one row for each solve during an outing and on the dock | `positioning_device_location` |
| In which room a device was, and from when to when. This is the room that the screens showed, after the delay for a change of room | `positioning_room_span` |
| A known place, what each scanner heard there, and which device sent the signal | `calibration_point`, `calibration_point_signal_strength`, `calibration_sender` |
| A person's walk that gave several points: through one room, or through the house with the phone's camera | `calibration_walk` |
| The type of the radio model in use, and the last test of the types | `calibration_radio_model` |
| How far the solver's answers in a room are from the places that a vacuum measured there, and the batches of these offsets | `calibration_room_offset_batch`, `calibration_room_offset` |
| The newest test of the calibration for each point, and the scores before and after new points | `accuracy_test_point`, `accuracy_calibration_score` |
| The accuracy of each day, and a person's answer to a finding | `accuracy_daily_statistic`, `accuracy_finding_answer` |

The vacuums and the statistics read the recorded signals and locations, and keep no copy. In the documents, these tables and the periods in which the house heard an address are `the history`.

**The calibration.** Each point has its place on a floor, except a point of a vacuum. Its standstill has the place, on the vacuum's map. So no line-up updates a point, and one engine function gives the place of each point to every reader.

Each point has a sender. The upgrade creates two senders for old points that name no device: one for the points of vacuums, and one for all others.

A walk is a row, so a person can see what one walk changed and delete it whole at any time. The foreign keys then delete its points and its scores.

**A result of the calibration has a table only when the engine cannot compute it at its start.** That holds for the results of the tests, because a test of the points takes minutes, and for the type of the radio model in use, because a new type depends on the one before it. `calibration_radio_model` has one row with that type, the last test of the types, and the weights with which the solver chooses a floor.

**No table holds the numbers of the radio model:** the signal strength at 1m of each sender, and the line of each scanner. The engine computes them from the type and the points, at its start and after each change, and it keeps them in memory. So they always fit the points. In a test with made-up points, a fit for 40 senders, 30 scanners and 2000 points took 0.1s in plain Python, and one for 80 senders, 60 scanners and 6000 points took 0.5s.

**No table holds what the engine learns from daily use,** because the history gives it. The engine learns how strongly each scanner hears a device in each room compared with the other scanners, and how much a floor weakens the signal. In a made-up home with 20 devices and 6 scanners, one day of reports gives at least 10,000 samples for each room and scanner, and the engine reads them in 2.3s at its start. The pre-engine version stored a mean in which the newest 20 samples have the most weight, so the history contains more. A query of `positioning_room_span` counts the moves between two rooms, and how often the solver mixes them up. The engine computes from the outlines which rooms are next to each other. In a home without outlines, it uses the usual moves.

The calibration points of vacuums at the same spot count as one point. The engine computes these groups during each fit, so no table holds them.

**The accuracy has a long-term statistic.** For the days that the history still has, and for the newest test of the calibration, a query says how often the solver was right, for the house and for each room. `accuracy_daily_statistic` holds one row for each day and each kind of known place, and the engine never deletes them. Home Assistant does the same: [it deletes its states after some days, and it keeps its long-term statistics](https://data.home-assistant.io/docs/statistics/).

**A capture is a SQLite file of its own,** and no row of the database names it. A replay reads one capture as a whole, and nothing that happens to the house later can change a recording. So a delete, a merge, an undo or a restore never touches a capture, and a room that a capture names can still be deleted. The files are in the folder `captures` beside the database, and each name has the capture's start time, such as `capture-20260921T141320Z.db`. A person saves or deletes the whole file. The engine reads the row of `capture` from each file at its start, for the list on the screen. The tables in the file are:

| What it holds | Tables |
|---|---|
| The capture, with its devices and their addresses | `capture`, `capture_device`, `capture_device_address` |
| What happened during it: the reports, the answers of the solver, the changes of its inputs, and a person's statements | `capture_signal_strength`, `capture_device_location`, `capture_input_change`, `capture_statement` |

These rows have the `id` that a room, a floor, a scanner or a device had in the house, with no foreign key. The names and the places are in `capture.solver_input`, which holds the house as it was at the start. `user_version` holds the version of the file's form. For an older form, a replay works on a copy that the engine migrated, and the file does not change.

### 4.4.6 Vacuums

A tag on a vacuum is a device like any other. The vacuum knows its place on its own map, so each standstill gives a known place with a measured signal. The signal strengths and the solver's answers are in the same tables as those of the other devices ([4.4.5 Positioning](#4.4.5%20Positioning)).

| What it holds | Tables |
|---|---|
| The vacuum with its tag and a person's choices, the alarm that its tag fell off, and its last stop because of an error | `vacuum`, `vacuum_tag_alarm`, `vacuum_error_stop` |
| The Beacon program, which pauses a vacuum during a clean to measure its tag | `vacuum_beacon_program` |
| Its maps, their placements on a floor, the maps as the vacuum gave them, and their segments | `vacuum_map`, `vacuum_map_placement`, `vacuum_map_read`, `vacuum_segment` |
| The cleaning presets | `vacuum_preset`, `vacuum_preset_room` |
| Its outings with their track | `vacuum_outing`, `vacuum_outing_track_point` |
| Its standstills, and its own Wi-Fi signal strength | `vacuum_standstill`, `vacuum_wifi_signal_strength` |
| The spots of a map that the engine keeps for the scores | `vacuum_score_spot` |

- **The model is Valetudo's.** The type of an outing, the status and the layers of a map have Valetudo's terms. So the engine does not need the terms of each manufacturer.
- **The address of a vacuum is in the database, and its user name and password are not.** A person sets the address up, and it is not a secret. Each vacuum in use has an entity, an address or both, because the bridge needs one of them to reach it.
- **A map and its placement are separate.** A vacuum can keep several maps, and a person can line up a map again. A segment, an outing and a standstill belong to the map, and the placement gives their floor and their place on it. So a new line-up updates one row, and it changes nothing that the vacuum measured.
- **A preset can reference only segments of its own vacuum.** The foreign key refuses a segment of another vacuum, because the vacuum would then clean the wrong room.
- **No table holds the area in which a vacuum can drive.** The engine computes it from the maps and the tracks, and keeps it in memory. On the machine from 4.7, it computes the area from the tracks of 24 months in 3.5s.
- **A clean and a room location run are both outings.** A run is an outing of the type `target`.
- **The map from Valetudo is stored as one value.** The engine always reads it as a whole, like an image. It computes the furniture from the newest maps, so no table holds these shapes.

### 4.4.7 Occupancy

| What it holds | Tables |
|---|---|
| A part of a room or of a floor, such as a desk, with the rule for when a device is in it | `subzone`, `subzone_corner` |
| What happens when a device arrives or leaves | `presence_automation` |
| A person's count of the people in the house, beside the engine's estimate | `occupancy_person_count_check` |

The occupancy of a whole room needs no table of its own. The history has each time of a device in a room, and a query over it says who is there.

### 4.4.8 Persons and guests

| What it holds | Tables |
|---|---|
| A person, and the person's figure in the viewer | `person`, `person_figure` |
| A guest's stay, the rooms of the stay, the rooms that are off limits, the recipients and the notifications | `guest_stay`, `guest_stay_room_span`, `guest_stay_off_limits_room`, `guest_stay_recipient`, `guest_stay_notification` |
| The totals of a stay from the pre-engine version | `guest_stay_pre_engine_total`, `guest_stay_pre_engine_total_room` |

- **A device belongs to at most one person,** in `device.person_id`. No row says where the person is, because the engine computes it from the person's devices ([3.4.12 Where a person is](./03_ENGINE.md#3.4.12%20Where%20a%20person%20is)). When the column is empty, the engine uses the person in Home Assistant whose list of trackers contains an entity of the device.

**A guest's stay has its own rows,** because the engine keeps a stay longer than the history and the device. `guest_stay_room_span` has one row for each time that the guest was in a room. The whole summary of the stay is a query of these rows: the arrivals, the departures, each absence, and the time in each room. A notification of the stay references the row that caused it.

### 4.4.9 Notifications

| What it holds | Tables |
|---|---|
| Each phone or e-mail address to which PadSpan sends notifications | `notification_recipient` |
| The rule that says when a person gets a message about a device, the rooms that the rule watches, and its recipients | `notification_rule`, `notification_rule_room`, `notification_rule_recipient` |

- **A person adds each phone and each e-mail address once.** It is a row of `notification_recipient`. The rule of a device and the stay of a guest choose from these recipients, and each can have several. Without one of its own, a rule or a stay uses each recipient with the mark `receives_by_default`.
- **The marks of a recipient say which notifications of the whole house it receives:** the alarms, the other notifications about the house, and the morning message. So no configuration key turns these messages on or off. While the table has no row, the bridge picks a phone for the alarms, and the configuration key 'alarm_substitute_phone_enabled' can turn that off.
- **A notification goes to a notify entity, through an action, or to an e-mail address.** Home Assistant has both of the first two, and older integrations have only an action. Only `notification_recipient` holds them. The name of an action is a text, because Home Assistant gives an action no other id.

### 4.4.10 Home Assistant entities

Each entity that PadSpan uses is a row of `entity`, and every other table references that row. When Home Assistant gives an entity a new id, the engine updates one row. The domain, which is the part before the dot, never changes. So a foreign key that needs a light still references a light.

**The database holds what a person set up, even when the bridge carries it out.** There are two exceptions. The bridge holds who may do what, because it checks each command, even while the engine starts. It also holds whether the vacation mode runs. So one backup holds everything else, a restore keeps the references to rooms and devices right, and a new entity id is one updated row. [9.11 What the bridge stores](./09_BRIDGE.md#9.11%20What%20the%20bridge%20stores) lists what the bridge keeps.

| What it holds | Tables |
|---|---|
| The room, the volume limit and the sources of a media player | `entity_media_player`, `entity_media_player_source` |
| The one entity that a person selected for a job of the whole house: the rain sensor, the weather, the weather warnings, the voice of a message, and the AI that reads pictures | `entity_house_job` |
| A single fact about an entity, such as that a sensor is not a leak sensor | A column of `entity` |
| Each opener, lock or light that the relay wizard created from relays, with what it created in Home Assistant | `relay`, `relay_part` |

- No configuration key holds the id of an entity, because a new entity id would break the value, and nothing would report it. A row of `entity_house_job` references the entity instead.

**Some rows let PadSpan switch something while nobody is present:** the presence automations, the lights of a room and the light groups. Each of these rows also holds the domain of its entity. The foreign key checks the domain, and a check lists the allowed ones. So even with a fault in the code, such a row can never reference a lock or a garage door.

**A row of `relay` lists only what the wizard created,** so that a person can delete exactly those things. The physical relays and the times are in Home Assistant's scripts, where a person can change them. A copy in the database would then be wrong. The engine creates the row before the first part, so a stop in the middle leaves no part that no row names.

### 4.4.11 Lights and scenes

| What it holds | Tables |
|---|---|
| The lights of a room that follow people | `light_room_rule`, `light_room_rule_entity`, and a mark of each device |
| A light group: smart bulbs, WLED lights or both, which work as one light, with their wall control, their wake-up, their bedtime and their night light | `light_group`, `light_group_member`, `light_group_wake_up` with `light_group_wake_up_weekday`, and `light_group_bedtime` with `light_group_bedtime_weekday` |
| A day curve, which several light groups can use: how bright and how warm the light is, and when the day starts and ends | `light_day_curve`, `light_day_curve_sun_event` |
| What only a WLED light has: its controller, its saved states, and the sync configuration that it had before | `light_wled`, `light_wled_saved_state`, `light_wled_original_sync` |
| The scenes of the house | `scene`, `scene_light`, `scene_fan` |

**All lights use one kind of group.** A light group can contain smart bulbs, WLED lights, or both, and its day curve, its wake-up, its bedtime and its wall control work for each of them. The role of a member says what the group sets: everything, everything except the color, or only the color. A WLED light that keeps its color comes on with its newest saved state. When the group has a WLED sync group, the WLED lights follow the one that leads, and PadSpan switches every other member itself.

**The key of a WLED light is its hardware address.** Home Assistant gives such a controller one light entity for each part of its LEDs, and one more for all of them only when it has several parts or an option is on ([WLED integration](https://www.home-assistant.io/integrations/wled/)). So no entity always stands for the whole light. The row references none, the bridge finds the entities by the address, and a light group references the WLED light itself. The sync configuration that the light had before is a fact about the light and not a person's choice. So it has a table of its own, and no undo changes it.

**The standard curve of the light is a row too.** It is the row of `light_day_curve` with no name. Each light group references a curve, so a person can change the light of all groups with the standard curve in one place.

### 4.4.12 Viewer and other screens

| What it holds | Tables |
|---|---|
| What the camera of the viewer follows by itself: a person, a device or an entity, in one list | `viewer_director_subject`, `viewer_director_subject_room` |
| The view and the style of the house, and the ones that a person saved, with the layers that each style shows | `viewer_view`, `viewer_style`, `viewer_style_layer` |
| What happened to a notice from the client about the whole house | `client_notice` |
| The device that a user carries while they use the Locate screen | `client_locate_carried_device` |

- **A view says from where the viewer shows the house, and a style says what it draws and how.** So they are two tables of the same form. In each table, the one row with no name belongs to the house, and every other row is one that a person saved under a name.
- **Each screen starts with the view and the style of the house.** A browser can remember a saved view as its home view, a saved style for its screen, and another one for the time after sunset.
- **Each layer that a style shows is a row of `viewer_style_layer`,** such as the furniture, the people, the shades or the signal strength. No layer belongs to only one view. A new layer needs a new word and no new column.
- **Each choice of how the viewer draws the house is a column of `viewer_style`,** and not a configuration key. So a saved style brings all of them back together. Two groups of choices stay configuration keys. The quality depends on the speed of the screen's graphics chip, and the options for the picture of the signal strength belong to the tools for the calibration.
- A notice about the whole house has several facts, such as when a screen showed it and until when a person snoozed it. So these notices, and the tips among them, have the table `client_notice`.

### 4.4.13 Pre-engine upgrade helper tables

These tables only help with the one upgrade of a home from the pre-engine version ([07_UPGRADE.md](./07_UPGRADE.md)). A new home has no row in them, and a later upgrade does not use them. A later version of the schema drops them, except `upgrade_automation_key`, because a person can leave an old key in an automation for years.

| What it holds | Tables |
|---|---|
| Each store file that the upgrade read, and what it says about a record that it omitted or changed | `upgrade_store_file`, `upgrade_note` |
| Each old key from which the bridge computes the old ids of PadSpan's entities and devices in Home Assistant, until the bridge is done | `upgrade_bridge_key` |
| Each old key of a device that an automation, a script or a dashboard can hold | `upgrade_automation_key` |

The totals of an old guest stay also come only from this upgrade. Their two tables are in [4.4.8](#4.4.8%20Persons%20and%20guests), because the summary of a stay reads them.

## 4.5 Rules with a wide effect

### 4.5.1 SQLite never reuses an id

Home Assistant, a client and a file can still hold an `id` after the engine deleted its row. So SQLite never gives the same number to another row. When a person restores an older file, that file has lower counters. The engine then raises each counter to its value from before the restore ([8.4 A restore](./08_BACKUP_AND_RECOVERY.md#8.4%20A%20restore)).

### 4.5.2 The configuration changes

Three tables record every change to what a person or an AI set up. They hold only the changes. The configuration itself is in the tables of its parts, such as `room` and `light_group`, and in `configuration_general`. The three tables hold the act, each row that the act created, updated or deleted, and each changed value before and after. So a person can undo one act, a group of acts such as a session of an AI, or every act after a point in time.

- **No code can forget to record a change.** When the engine opens the database, it creates the triggers that record the changes, from the columns of each table. The triggers also record a row that a foreign key deletes or updates.
- **An undo computes nothing.** It goes through the changes from the last one to the first one, and gives each value back as it was. So each place gets exactly the same number again.
- **An undo is an act too,** so a person can undo it.
- **After an undo, the engine compares the floors, the rooms and the entities with Home Assistant again.** So an area that got a new name in Home Assistant keeps the new name.
- **The undo of an older act does not destroy later work.** When a later act updated the same columns of a row, the engine does not change that row, and the screen lists it.
- **An undo never deletes a new thing on which a later act built.** For example, a person adds a floor, and a later act puts a room on it. The undo of the first act alone keeps the floor, and the screen lists it.
- **An undo can remove a thing that a measured history references,** such as a room in which a device was. The engine then retires the thing and does not delete it.
- **An undo cannot create some rows again,** such as an Identity Resolving Key that a person deleted. It also does not give back a reference that the delete cleared in a measured history, such as the device of an ended stay. A test holds the list of these references. When a restored row references such a row, the rule of that foreign key decides. The engine clears the reference, or does not create the row, or refuses the undo.
- **The undo of a device's delete gives the device its identifiers back.** The thing can continue to send after the delete, and the engine then creates a new device that nobody identified. Before the undo, the engine deletes that new device, so its identifiers are free.
- **Each row says who created it and who last updated it.** Each table has `created_ms`, `created_by`, `updated_ms` and `updated_by`, so a reader does not need to search the changes. Seven tables do not have these columns. Four of them are `author` and the three tables of the configuration changes, where the act already has an author and a time. The other three have one row for each measurement or solve. Only the engine creates their rows, each row has its own time, and the columns would make `positioning_signal_strength` 60% larger.
- **What a vacuum did is never a part of an act, and what a person decides about it is.** The engine creates each outing and each standstill with no act. When a person takes an outing out of the calibration, gives it another influence, or deletes one of its points, the act records that, and an undo gives it back.
- **Some acts can be undone only after another one.** For example, the calibration points on a floorplan depend on its first measurement. So the engine refuses to undo that measurement while a later calibration point references the floorplan. The screen lists what a person must undo first.

Each table is in one of three lists in part 1 of the script, and a test checks that:

| The list | Its tables | Why |
|---|---|---|
| Needs an act | The house, the floorplans, the notification rules, the lights, the presence automations, the scenes, the views, the styles and the cleaning presets | A change without an open act is an error |
| Recorded with an act | The devices, the scanners, the identifiers, the calibration points and walks, the vacuums with their outings and standstills, the rooms that are off limits for a guest, the general configuration, what an AI asked and proposed, and the keys from the upgrade | The engine also creates and updates these by itself, and that is not a change to the configuration |
| Never recorded | What the engine measured or learned, the stays of guests, the files of images and models, and the Identity Resolving Keys | It is a measurement or a large file, or a person must be able to delete it permanently |

The configuration changes can contain the e-mail address of a recipient. So a support report contains the acts, the tables and the columns, and never a value.

### 4.5.3 A merge of two things

A merge is one transaction, and a person chooses which of the two things stays. The kept thing gets everything that applies from now on. The records of the past stay with the other thing, and the engine keeps its row. So an undo of the merge separates the two again and loses nothing.

- **Two devices:** the kept device gets the identifiers, the sender of the calibration points, the presence automations, the old keys from the upgrade, and the marks. It also replaces the other device in the list that the camera follows, on the Locate screen, as the tag of a vacuum, and as the device that a scanner belongs to. It keeps its own name when it has one. The row of the other device stays as a merged device. Its column `merged_into` references the kept device, and the row holds nothing else that a person set. No screen lists it. The engine refuses to merge a device with a guest into another one, because a stay cannot be undone. The person then keeps that device, or ends the stay first. The engine also refuses to merge the tags of two vacuums.
  - **The history and the ended stays** still reference the merged device, because they were measured with it. A reader of a device's history reads the rows of both. When both have a row for the same time, the row of the kept device counts. So no device is in two rooms at the same time.
  - **A device can have only one object and one notification rule.** The kept device gets those of the other one only when it has none. The rooms and the recipients of a notification rule move together with the rule.
  - **An Identity Resolving Key** goes to the kept device. The configuration changes do not hold keys, so an undo leaves the key there. The screen says so before the merge.
  - **The engine deletes a merged device** when the act of the merge is deleted because of its age and no row references the device.
- **Two rooms:** the kept room gets an outline around both, and the engine retires the other room. Three things happen to the rows that reference the retired room. The table after this list names each table, and a test compares it with the foreign keys.
  - **Rows that apply from now on** get the kept room: the devices that belong in it, the media players, the segments of a vacuum, the lists of rooms, the walks for the calibration, and the rooms that people stated at calibration points. When both rooms have lights that follow people, the kept room gets all of these lights, and it keeps its own delay and hours.
  - **Rows about the past** keep the retired room, and a screen shows the name that it had: the history, the stays of guests, the scores, the answers to a finding, and the last alarm and the last error of a vacuum.
  - **The engine deletes the offsets** that it computed for the retired room, because it computes them again.
- **Two entities:** when Home Assistant gives one entity the id of another, the engine updates every reference to one row and deletes the other row.

What a merge of two rooms does to each table that references a room:

| What happens | The tables |
|---|---|
| The row gets the kept room | `floorplan_suggestion`, `scanner`, `device`, `notification_rule_room`, `entity_media_player`, `light_room_rule`, `calibration_walk`, `calibration_point`, `guest_stay_off_limits_room`, `viewer_director_subject_room`, `vacuum_segment`, `vacuum_preset_room` |
| The row keeps the retired room | `room_corner`, `accuracy_test_point`, `positioning_device_location`, `positioning_room_span`, `accuracy_finding_answer`, `guest_stay_room_span`, `guest_stay_pre_engine_total_room`, `vacuum_tag_alarm`, `vacuum_error_stop` |
| The engine deletes the row and computes it again | `calibration_room_offset` |

### 4.5.4 What a delete also deletes

A delete of one row can remove much more than that row. So the foreign keys follow three rules:

- **A foreign key deletes its row together with the parent in only three cases.** The row is part of a thing that only a person deletes, such as a corner of a subzone. Or the row is a result that the engine computes again, such as a learned signal strength. Or the row is an answer about a thing, such as `Ignore` for a finding about a scanner, and has no meaning without the thing.
- **A foreign key refuses the delete when the row is a person's work or a measured history.** The engine deletes some rows by itself: a device that nobody identified, an address, and an entity that no row references. None of these deletes can remove a person's work. The delete of a person or a scanner cannot do that either.
- **A foreign key is cleared when the row is still true without it,** such as the sender of a calibration point. That never changes the meaning of a result or of a record of the past.

The engine's code deletes everything else, and it names each table. If the code forgets a table, the foreign key refuses the delete. So nothing is ever deleted unnoticed.

**Why the engine's code does this, and not a trigger:**

- **When a foreign key or a trigger deletes a row, the engine does not know it.** But the live state holds a copy of many rows, and Home Assistant holds an entity for a device and for a subzone. So each delete is one engine function. It gets the ids of the deleted rows from the statement itself (`RETURNING`), updates the live state, and tells the bridge which entities to delete.
- **SQLite runs inside the engine,** so a statement needs no message to a server ([SQLite's page on many small queries](https://www.sqlite.org/np1queryprob.html)). On the machine from 4.7, a delete of 2,000 devices took 263ms with foreign keys and a trigger, and 95ms with one statement for each table. A person does not notice either of them, so speed is not a reason for a trigger.
- **The engine can delete a long history in small steps.** For a device with 260,000 places, one transaction blocked all other writes for 504ms. In steps of 5,000 rows, the longest step took 27ms. All steps together took 775ms, because each step waits for the disk.

The database enforces the rules. It refuses a delete that would lose something, and a transaction applies the whole change or nothing. The few triggers check rules between the rows of the identifiers, and the domain of an entity.

| The delete | What the engine's code does first | What the foreign keys also delete |
|---|---|---|
| A WLED light | It takes the light out of its group. The bridge then gives the light its original sync configuration back. The engine then deletes that configuration and the saved states | Nothing |
| A light group | Nothing. When WLED's sync controlled the group, the bridge gives each WLED light its own choice back | Its members, its wake-up and its bedtime. The lights stay |
| A device | It clears the device in its addresses, and keeps the addresses with their signal. It deletes the devices that were merged into it, the notification rule, the Identity Resolving Keys, the presence automations, its object, its line in the list that the camera follows, the choice of a user on the Locate screen, the history, the old keys from the pre-engine version and the automatic calibration points | The other identifiers, the guesses and the refusals |
| A device that nobody identified | It clears the addresses and deletes the history. Its code names no table with a person's work | The same |
| A measured floorplan | Nothing. Each thing on it keeps its place | The known lengths, the content of its file, and what an AI read. The engine keeps the image as long as an undo can need it |
| A floorplan that nobody measured | It deletes each outline and each place that is only on this floorplan, because nobody measured them | The same |
| An act that is older than its limit | Nothing | Its changes with their values |
| An address | It deletes the reports | What the address sent last, a guess and a question |
| A room that no row references | It deletes all rows of the calibration's last test when one of them references the room | The corners, the offsets from a vacuum, and the answers to a finding about the room |
| A person | It deletes the person from the list that the camera follows | The person's figure. The devices stay, without a person |

- **The engine deletes the history first, in small steps,** because a device can have several hundred thousand rows, and all other writes would wait for one large step. The rest is one transaction. If the engine stops in the middle, the thing still exists.
- **Before a person deletes a thing, the screen lists what else the engine will delete** ([10.8 What a person must confirm](./10_CLIENT.md#10.8%20What%20a%20person%20must%20confirm)), and the engine creates a snapshot.
- **A test has a list** of the foreign keys that may delete rows. A new foreign key of this kind fails the test until somebody reviews it and adds it to the list.

## 4.6 Values that stay as JSON text

Normally, each fact has a column, and each item of a list has a row. The database can then check each value, and a query can read it. It also needs less space, because a JSON text repeats each name in each row. These sizes were measured with made-up values, for one thing each:

| The value | As a JSON text | As columns |
|---|---|---|
| A person's figure | 270 bytes | 98 bytes |
| A light in a scene | 84 bytes | 32 bytes |

A column holds a JSON text only when three things are true: another program defines the form of the value, every reader reads the whole value, and no query reads a part of it. A test has the list of these columns, so a new one needs a reason here:

| The value | Why it stays as JSON text |
|---|---|
| The sync configuration, the LED setup and the states of a WLED light | WLED gives them, and it gets the same text back. A later version of WLED adds fields, and the light must get those back too |
| The map of a vacuum | Valetudo defines the form. The engine reads the map as a whole, like an image |
| The answer of an AI | It is what the AI said. The engine creates the questions and the suggestions from it, and those have columns |
| The parameters of a form, and the sheet that describes a piece | Each of the 40 types of things has different parameters, and the client's builders define them. The shared library defines the fields of the sheet. With one row for each parameter, they need 98 bytes and not 41 |
| The key of a changed row in the configuration changes | Each table has different key columns. One row for each part of a key needs 34 bytes and not 8 |

### 4.6.1 A text for a person

**No row holds a text that PadSpan itself writes.** The row holds the id of the text and the values in it, and the catalog of each language holds the sentences ([10.3.2 The texts](./10_CLIENT.md#10.3.2%20The%20texts)). So a person reads an old row in the language that they use now, and a corrected sentence is also correct for old rows. A notice has `client_notice.notice_id`, an act of the configuration has `configuration_act.act_type`, and a note of the upgrade has `upgrade_note.note_type` with the name and the two values that its sentence shows.

**A word of PadSpan's own code has one form.** An act, a theme or a reason for a failure is lower case English with underscores. When a later version can add words to such a list, the `CHECK` tests only the form, and not the number of characters.

**A text has a maximum length only when a standard or another system gives one.** Examples are 254 characters for an e-mail address, 255 for the id of an entity, and 248 for a Bluetooth name. No fact gives a limit for any other text, such as a name that a person types. The engine never shortens a text, because a shortened id would be a different id.

## 4.7 How much the engine writes

Home Assistant's recorder uses the same disk, and writes wear out an SD card. So the amount that the engine writes matters more than the time that a write takes.

The measurements below are from a virtual machine with 2 cores and 4 threads, SQLite 3.46.1, and made-up rows for 20 devices and 6 scanners. No SD card was measured.

| The engine writes the history | Written each day | What a power loss loses |
|---|---|---|
| every 10s | 3.3GB | 10s of history |
| every 30s | 1.7GB | 30s |
| every 60s | 1.1GB | 60s |
| every 300s | 0.35GB | 5 minutes |

The new rows themselves are only 43MB each day. The rest is whole pages. The key of the history starts with the device, so each batch changes at least one page for each device, even when it adds only a few rows. A key that starts with the time would write less, but the delete of one address would then read the whole table.

To read the path of one device over a day takes 8ms, which a person does not notice.

## 4.8 How long the engine keeps the rows

| Rows | When the engine deletes them |
|---|---|
| Reports and locations in the history | After a period that a configuration key defines. The engine keeps the newest location of each device and its newest time in a room |
| An address without a device | When the home did not hear it for some time. The engine uses the time in the live state, and not the column in the database ([6.2 The rules](./06_LIVE_STATE.md#6.2%20The%20rules)) |
| A device that nobody identified | The same |
| A device that a person named, followed or placed | Never. Only a person deletes it |
| A device that was merged into another one | When the act of the merge is deleted, and no row in the history or a stay references the device |
| An act in the configuration changes | After a period that a configuration key defines. The default is 365 days |
| A guest's stay that ended, with its summary | After a period that an administrator sets, or when a person deletes it |
| A capture, which is a whole file | When a person deletes it, or some days after its end. A configuration key defines the number of days, with a default of 14, because a capture shows where people were |

The engine deletes old rows in small steps, so no long transaction blocks the other writes.

## 4.9 Versions

`user_version` holds the version number of the schema, and `application_id` holds the number 1348752240, which are the four letters `PdSp`. It says that the file is a database of PadSpan. Before a step from one version to the next, the engine copies the file. The step itself is one transaction. The engine refuses a file with a higher version number than its own. [5.6 Migrations](./05_SQLITE_RULES.md#5.6%20Migrations) gives the rules for a step.

## 4.10 Design choices

Each row gives the choice in the script with its reason, and the alternative.

| The question | In the script, and why | The alternative |
|---|---|---|
| Where are the e-mail address, the notify entity and the notify action of a recipient | In the database, because a person set them up, and each one only once | In the bridge, or in each rule |
| How is the summary of a guest's stay stored | One row for each time in a room, created when it happens. The time in each room is important, and the engine keeps the history for a shorter period than the stay | Totals at the end of the stay, which do not say when the guest was in a room |
| How are the places of things on a floorplan stored | In meters on the floor, with a z. The engine updates them only when one floorplan moves on its floor or gets another scale | As fractions of the image. Each read would then compute the place, and a thing without a floorplan would need a second form |
| Where is a wall between two rooms | As a side of each room, because its two faces are at two places and can have two colors. The solver counts it once | As one row that both rooms reference. Each long wall would then need a split where a third room starts, and a move of one room would change the other one |
| In which coordinates is the place of a thing | In those of its floor, for the x, the y, the z and the rotation. So the thing is tied to the floor: a new line-up or a new height of the floor updates one row, and nothing can be left behind | In those of the house. A reader would need no second row. But a new line-up would update every thing on the floor, the configuration changes would have a row for each one, and the old locations would stay at the wrong place |
| Where does the floorplan of a vacuum's map get its place | From the placement of the map, so the two cannot differ | In both rows. The engine would then have to keep them equal at each move and at each undo |
| Which reports does the history keep | Those of known and followed devices, because no function reads the others | Every report of every address, which is about 173 million rows each day for 500 addresses |
| How long does the engine keep the history | A configuration key for each, with a default of 7 days for the reports and 30 days for the places. The pre-engine version keeps 7 days | Another period |
| Where are the places that a vacuum measured | On its own map, where the vacuum measured them. A new line-up then updates one row | On the floor. Each new line-up would then update every one of them |
| How are the choices for the whole house stored | As rows with a key, because versions often add and remove choices, and a wrong value has its default | A column for each choice |
| Where is the last place of a device | In the newest row of the history. A second table could say something else | A table with the last location of each device, which the engine would write every 10s |
| Where is the place that a person gave a device | In the object that represents the device, like the place of a scanner, a lamp and a piece of furniture (`house_object`). A solve never changes them, and an undo restores them | The newest row of the history, which the next solve would replace |
| What says what carries a device | The device: a person, a vacuum or a guest. So one check refuses two of them, and a carried device is never stationary | The vacuum, for its tag. The rule would then be in the engine's code |
| What says on which floorplan a thing is | Its place | A column with the floorplan. A person could not then simply drag the thing to another floorplan |
| Where are the scenes and the presence automations of PadSpan | In the database, so an undo and a snapshot cover them, and the engine allows only some domains | In Home Assistant. But [a scene that an action of Home Assistant creates is temporary](https://www.home-assistant.io/actions/scene.create/), and a lasting one is in the user's own file `scenes.yaml`, which PadSpan would have to change |
| How does an undo work | The configuration changes hold each value before and after the change. So a person can undo every act, and no table needs a column for an undo | Separate code and data for each act that a person can undo |
| How long can a person undo an act | A configuration key, with a default of 365 days, because the changes of a year are small | A maximum number of acts |
| How is a crop of an image stored | As the edges of the part that shows. The image stays whole, so a person can take the crop back, and no place on the image changes | As a new image. The engine would then compute each known length, each wall end of a file and each suggestion again |
| Where are the images of the floorplans | In the database, so each snapshot contains them | As files beside it |
| Where is a capture | In a SQLite file of its own, because a replay reads it alone and nothing that happens to the house may change it | In seven tables of the database. A capture would then block the delete of a room or a scanner, and a restore would have to copy each capture |
| Where are the files of 3D models | Beside the database, because one library can be 400MB | In the database |
| In which form are the 3D models | As one glTF file for each model, which the import creates | As the files of the library. Two more tables would then hold the path of each file and the rotation of each model, and the client would read a second form |
| What does a snapshot contain | The setup of the house, the results of the calibration, and the last place and the last room of each device. A Home Assistant backup contains the whole file | A whole copy each day |
| What is the lowest SQLite version | 3.45.3, from the container of Home Assistant 2024.8, the oldest release that PadSpan supports | 3.40.1, where a fault in SQLite would stop the engine from using `UPSERT`. Or 3.53.0, which needs Home Assistant 2026.7 |
| How often does the engine write the history | The script does not set it. The plan is every 300s, because the engine writes to the disk that Home Assistant uses | Every 10s to 60s, with the amounts in 4.7 |

The columns for the radius of a place's confidence exist. The method that computes the radius is not designed yet.
