-- The PadSpan engine's database, schema version 44. This one script creates all tables, indexes and triggers.
--
-- The parts of the script, in order:
--    1. The authors, and the history of the configuration for each undo
--    2. The house: the floors, the rooms and their corners
--    3. The floorplans: the images of a floor, and what a person draws on them
--    4. The building elements: the built walls, the doors, the windows, the doorways and the open edges
--    5. The devices
--    6. The identifiers of a device
--    7. The scanners
--    8. The persons
--    9. The Home Assistant entities: what a person set for them, the scenes, the lights that PadSpan switches, and what
--       the relay wizard built
--   10. The calibration
--   11. The history
--   12. The captures
--   13. The accuracy
--   14. The subzones
--   15. The guests
--   16. The presence automations
--   17. The objects in the house, and the viewer
--   18. The settings, and what the client keeps for the house
--   19. The vacuums
--   20. The upgrade from the pre-engine version
--
-- Rules for all tables:
--
--   What gets a table or a column.
--     The database holds a fact only when the engine or a screen reads it, or when a person set it. A value that other rows
--     give is a query. A value that the engine computes quickly is only in its memory. A later function adds its own column.
--     A fact with one value for each row is a column of that row. A group of facts has its own table in two cases: other
--     rows belong to the group, or it has more than three facts that are set together and that most rows do not have.
--     Such a table has its parent's `id` as its key. When the row is missing, the parent does not have these facts. An
--     image or another large value also has its own table, because SQLite writes the whole row again when one column
--     changes.
--     SQLite itself computes a column only when a foreign key, an index or a check needs that column. Any other value that
--     the row already gives is computed by its reader.
--
--   Names.
--     A table's name starts with the part of the application that the table belongs to, such as `floorplan_`.
--     No name has an abbreviated word. When the value of a column has a unit, the name ends with it.
--     These endings have one meaning in every table:
--       _by        the `author` who did it. It is a foreign key
--       _method    how something was created, found, measured or computed, as a word from a list
--       _number    counts the parts of one thing, from 1
--       _position  a place in an order, from 0
--       _sha256    a hash, which says whether a file or an input changed
--     A `mark` is a fact that is 0 or 1. A thing that one person took out of a list or a picture has the mark `hidden`.
--     Each word names one thing, and the spelling is American. When Home Assistant's documentation names a thing, the schema
--     uses that name for the same thing, such as:
--       scanner      a radio that receives Bluetooth signals: an adapter, a proxy, or a node of ESPresense or Tasmota
--       vacuum       a robot that cleans the floors
--       level        the number of a floor: 0 is the ground floor, and a basement is below 0
--       signal strength   how strongly a scanner hears a signal. The name of such a column contains `rssi`
--       manufacturer   the company that makes a thing: a device, a model of furniture or a vacuum
--       announcement   a message that a media player speaks to a person
--     Four words look like a word of Home Assistant and name another thing:
--       room         a part of the house with an outline, a bottom and a top. It can represent a Home Assistant area,
--                    which has no outline
--       device       a thing that sends Bluetooth signals or that Home Assistant tracks. Home Assistant's own device is an
--                    entry in its registry, and a column that holds the id of one is `home_assistant_device_id`
--       entity id    `entity_id` is the `id` of a row of `entity`. Home Assistant's own entity id is a text such as
--                    `light.desk`, and only `entity.home_assistant_entity_id` holds it
--       tag          a device that moves with a person, a guest or a vacuum. Home Assistant's `tag` is an NFC tag
--     The other words:
--       floorplan    an image of one floor
--       place        where a thing is in the house, in three dimensions: its x, its y and its z
--       viewer       the one picture of the house on a screen. One renderer draws one scene, and a person moves its camera:
--                    straight above the house, at an angle, or into a room. The camera is orthographic, as in a
--                    CAD program, or it has a perspective. All tables and columns apply to every one of these views
--       layer        a group of things that the viewer can show or hide, such as the furniture or the floorplans
--                    (`viewer_appearance_layer`)
--       marker       a flat sign that the viewer or a floorplan's image shows at the place of a thing. A `mark` is something
--                    else: a fact that is 0 or 1
--       position     the number of a thing in an order, such as in a list or along a line. It never says where a thing is
--       placement    the place, the size and the rotation of a floorplan or of a vacuum's map in the house
--       width, depth and height   the size of a thing: its two sides seen from above, and how high it is
--       floor material   the material of a room's floor, indoors and outdoors
--       line-up      the act that gives a floorplan or a vacuum's map its placement, by a person or by the engine
--       outline      the closed line around a room or a subzone as seen from above, and a `corner` is a point of it
--       wall         one straight side of a room, from one corner to the next one
--       building element   a built wall, a door, a window, a doorway or an open edge. It is an upright surface with a place
--                    in the house. The term comes from the built element in IFC, the standard of the building industry
--       built wall   a building element that weakens a signal and has no opening. It stands where no side of a room is, or
--                    it goes through several rooms
--       entity       a Home Assistant entity
--       report       one item of a feed: what one scanner heard of one address at one time
--       signal strength at 1m   how strongly a scanner hears one sender at a distance of 1m. The name of such a column
--                    contains `rssi` and `1m`
--       spot         a small area around one place, such as a cell of 0.5m. All measurements in it count as one
--       visit        all calibration points of one sender at one spot, which the radio model counts as one
--       outing       one trip of a vacuum from its start to its end: a clean, a mapping pass or a room location run
--       standstill   a period in which a vacuum did not move
--       offset       a value that the engine adds to a signal strength, to an answer or to a time
--       confidence   how sure the solver is of an answer
--       correction   the fit of a floorplan to a room scan, and nothing else
--       map          a vacuum's own map, and nothing else
--       segment      an area of a vacuum's map that the vacuum cleans as one
--       group        several lights that work as one light, as in Home Assistant
--       scene        the states of lights and fans that a person saved under one name (`house_scene`)
--       view         from where the viewer shows the house: the place of its camera, and the floors (`viewer_view`)
--       preset       things that a person saved under one name: rooms for a vacuum to clean (`vacuum_preset`).
--                    Valetudo also uses `preset` for a setting such as the fan speed, and this schema never does. The
--                    `preset_mode` of a fan is Home Assistant's own word
--       appearance   what the viewer draws and how: the theme, the light, and which things it shows (`viewer_appearance`)
--       automation   an action that an event starts. A `presence_automation` is PadSpan's own, and it is not in Home
--                    Assistant's list of automations
--       wall control a dimmer or a switch on the wall that controls smart bulbs
--       strip        an object that is a line of lights: a strip of LEDs or a string of bulbs (`house_object_strip`)
--       object       a thing that stands, hangs or lies in the house: furniture, stairs, a lamp, a sensor, a scanner or a
--                    beacon (`house_object`). It can represent an entity, a device or a scanner
--       suggestion   a thing that a file or an AI proposes for the house. It changes nothing until a person accepts it
--                    (`floorplan_suggestion`)
--       form         how an object looks: its type, its size and its colors
--       director     the part of the viewer that moves its camera by itself
--       configuration   everything that a person or an AI set up: the rooms, the floorplans, the lights, the rules and the
--                    settings. Each of these things has its own table. The `configuration_` tables hold only its changes
--       setting      one choice with one value for the whole house, in a row of `setting`
--       job          what an entity does for the house (`entity_house_job`), or at a door or a window
--                    (`building_element_entity`)
--       power        an electrical power in watts, or the transmit power of a sender in dBm. For a light, the words are
--                    `turned on` and `turned off`
--       location     what the solver gave for a device at one time: its floor, its room and its place
--       beacon       a device at a place that a person gave it. `Beacon program` is the name of a feature: it measures a
--                    vacuum's tag
--       stationary   describes a device that never moves
--       known        describes a device that the engine keeps, because a person or a rule did something with it. The view
--                    `device_known` lists these devices
--       alarm        a state that needs a person now, such as smoke, or a tag that fell off a vacuum
--       notification rule   what says when the engine sends a person a notification about the move of a device
--       recipient    a phone, an e-mail address or an action of Home Assistant to which PadSpan sends notifications
--       notice       a text on a screen that a person can dismiss
--       tip          a notice about a feature of PadSpan or about its accuracy. The client has the list of all tips
--       shared library   the furniture that houses share over a server. A furniture library is a file that a person imported
--       span         a period with a start and an end
--       snapshot     a copy of the database that the engine creates. Part 11 says which tables it does not have
--     While a span runs, its `end_ms` is NULL. In the history and in `guest_stay_room`, `end_ms` holds the last known time
--     instead, and the live state in memory says whether the span still runs. In a part of a capture, such as a statement, a
--     NULL means that the part holds until the end of the capture. The row of a standstill is created at its end, so a NULL
--     there means that the time is not known.
--     In a column that says who or what did something, the word 'person' means whoever used the screen. It does not mean a
--     row of `person`, which holds Home Assistant's persons. An `author` is who or what creates or updates a row.
--     Each verb names one operation on a row. All comments, documents and messages use these verbs:
--       create       to insert a new row into a table
--       read         to get a row and change nothing
--       update       to change a value in an existing row
--       delete       to remove a row from its table permanently
--       reference    to hold the key of another row in a foreign key
--       clear        to update a column to NULL
--       retire       to set `retired_ms`. The row still exists, and the house no longer uses the thing, or the vacuum or
--                    the library that it came from no longer has it
--       reactivate   to clear `retired_ms`, so that the house uses the thing again
--       keep         not to delete a row, or not to update a value
--       merge        to turn the rows of two things into the rows of one thing
--       undo         to give each row of an act its values from before the act
--       restore      to replace the original with a copy, such as a snapshot
--       drop         to remove a table or a column from the schema, in a step to a later version
--     These verbs name what the engine or a person does:
--       measure      to get a value from a radio or from a sensor. A person measures a length, for the scale of a floorplan
--       compute      to get a value from other values
--       hear         to receive an advertisement, as a scanner does
--       discard      to take an advertisement or a report and to store nothing of it
--       omit         to create no row for a part of a file
--       assign       to say to which room, floor or device a thing belongs
--       place        to give a thing its place in the house
--       move         to give a thing another place
--       line up      to give a floorplan or a vacuum's map its placement
--       save         to keep what a person changed on a screen. The engine then creates, updates or deletes the rows
--       install      to put a version of PadSpan into Home Assistant. No text calls a new version an update
--       upgrade      to move a home and its data to a later version. The upgrade from the pre-engine version creates the
--                    rows of this database from the files of that version
--
--   Ids and names.
--     A thing has the key `id`, an INTEGER that SQLite gives. Some rows are only a part of one thing, and nothing references
--     them. Such a row has no `id`. Its key is the key of the thing together with what separates the parts: a position, a
--     time, a word or another thing. No update changes an `id`. A client, the bridge, a file and a Home Assistant entity
--     use the same `id`, so no row has a second key from PadSpan.
--     Each `id` has AUTOINCREMENT, so SQLite never gives the `id` of a deleted row to a new one. An older file does not have
--     the rows that were created after it. So when the engine restores it, the engine sets each counter in
--     `sqlite_sequence` to the counter of the replaced file, or to a much higher number when nothing can read that file. An
--     `id` that Home Assistant, the bridge or a client still holds then never means another thing. A table that has only one
--     row has the key 1.
--     An id from another system is TEXT, and the column's name contains that system, such as `home_assistant_area_id`. The
--     name contains `manufacturer_` when a vacuum's own software gives the id. It is not a foreign key, because the other
--     system owns it.
--     `name` is the text that a screen shows for a thing. A person can update it, so no row and no client uses it as a key.
--     It has 1 character or more. NULL means that nobody gave the thing a name. A floor and a
--     room always have a name. When they represent a Home Assistant floor or area, the name comes from there, and a person
--     changes it there. The row holds a copy for two cases: Home Assistant did not answer yet, or it deleted the area.
--     A relation between two rows is a foreign key, and no query matches two tables by a name. Only a guess that the engine
--     computes at a read can compare two names, such as the room of a vacuum's segment, and no row holds its result. The
--     name of a foreign key is the parent's name with `_id`, such as `room_id`. When the reference has a special purpose,
--     the name says the purpose, and it does not repeat the table: `created_by`, `merged_into`, `wall_control_id`. The name
--     keeps the table when it would be misleading without it, such as `tag_device_id`, because a tag id is something else in
--     Home Assistant.
--
--   Home Assistant's entities.
--     Each entity that PadSpan uses is a row of `entity`, and every other table references that row. When Home Assistant
--     gives an entity a new id, the engine updates that one row. A new id never changes the domain, which is the part before
--     the dot, and a trigger checks that. When a foreign key accepts only some domains, its comment says so. Some rows let
--     PadSpan switch an entity while no person is present. For security, such a row repeats `entity.domain` in a column, a
--     CHECK lists the allowed domains, and the foreign key includes that column. For all other foreign keys, the engine's
--     code checks the domain when it saves the row. A column of `entity` that applies to only one domain has a CHECK.
--
--   Places.
--     The house has one coordinate system in meters, with an x, a y and a z that points up. The z is 0 at the surface of the
--     ground floor, unless a person gave that floor another z. The place of each thing is stored once. The solver, the
--     calibration, the rules and the viewer all read that place. The type and the size of a thing are stored once too. The
--     name of a table starts with `viewer_` only when its facts are about the picture and not about the thing.
--     A place always has all three numbers. When a row is itself a place, such as a calibration point, its columns are
--     `x_m`, `y_m` and `z_m`. When the place is one of several facts about a thing, its columns are `placed_x_m`,
--     `placed_y_m` and `placed_z_m`. When nobody gave the height of a thing, the engine uses the usual height for its type
--     and sets a mark that ends in `_is_provisional`. So each reader gets a complete place, and a screen can ask for the
--     real height. A scanner, an entity and a device that lies somewhere have no place of their own. Their place is the
--     one of the object that represents them (`house_object`).
--     A floor, a room, a subzone and a building element have a bottom and a top: `bottom_z_m` and `top_z_m`. When a subzone
--     or a building element has none of its own, it gets them from its room, and outside of a room from its floor. When a
--     room has none of its own, it gets them from its floor. One engine function gives them to every reader.
--     No column holds a height above a floor. A person types and reads such a height, and the engine computes the z from
--     it and from the surface at that place. A column that ends in `height_m` is a size.
--     When the bottom of a floor or a room changes, the engine moves each thing on it by the same difference, in the same
--     transaction. When a thing moves to another floor, its z changes by the difference between the two surfaces. When the
--     top of a floor changes, a room with its own top keeps that top.
--     These tables have a z that moves with its floor:
--       room building_element subzone house_object calibration_point accuracy_finding_answer vacuum_map_placement
--     And these keep their z. The first three are records of the past. The last one holds the point at which a camera looks,
--     and that point does not belong to a thing:
--       history_device_location capture_device_location capture_statement viewer_view
--     The floor of a thing is a fact of its own. The viewer draws the thing with that floor, and the solver
--     counts the floors that a signal crosses from it. The z cannot give the floor: a lamp under a gallery hangs higher
--     than the surface of the gallery, but it belongs to the hall.
--     Three kinds of place are stored in coordinates of their own. The engine computes the place in the house from them:
--       - a place on an image, as a fraction of its width and height: the two ends of a known length, the places in an
--         imported file, and the places that an AI proposed
--       - a place on a vacuum's own map, in meters from the map's origin (`map_x_m` and `map_y_m`). The placement of the
--         map gives the place in the house with its z, so a better placement corrects all of these places.
--       - a point of an object that is a line, in meters from the place of the object (`object_x_m`, `object_y_m` and
--         `object_z_m`). So a move or a rotation of the object moves all of its points.
--     Only the calibration points of a vacuum are stored with a place in the house although the map gives it. A fit reads
--     the points of persons and of vacuums in one query, so all points have the same form. The comment of
--     `vacuum_map_placement` says when the engine computes them again.
--     No column says on which floorplan a thing is. A floorplan shows each thing on its floor whose place is inside the area
--     of the image. For an outline or the line of a building element, the place is its middle. So a person can drag a thing
--     to another floorplan or to another floor, and the engine updates only its place and its floor.
--     When a person changes the place, the size, the rotation or the shear of a floorplan, they choose what moves: only the
--     image, or the image with the things on it. The screen lists the things. The engine then updates these places in the
--     same transaction, so that each thing stays at the same point of the image. The rotation of the things changes too, and
--     when the image is mirrored, the hinges of a door change sides. When a thing is also on another measured floorplan, the
--     engine does not move it unless the person selects it, because its place fits the other floorplan.
--     `Provisional` has two forms. When only floorplans with a provisional placement show a thing, or when its floor has no
--     other floorplan, its x and its y are a guess of the engine, and no solve reads the place. A mark that ends in
--     `_is_provisional` at a thing says that one number is the usual one, such as the height of a scanner. The solver uses
--     such a number, and a screen asks for the real one.
--
--   The order of the columns.
--     First `id`, or the other columns of the key in the key's order. Then the foreign keys to the rows that the row belongs
--     to. Then the name and the type. Then the row's own facts in groups of one function, each group under one comment line
--     of dashes. Then what the engine computes and keeps. Then `retired_ms`, and last the four columns of who and when. In a
--     group, `x` comes before `y` and `z`, and a start comes before its end.
--
--   Who created a row and when, and who updated it last.
--     Four columns say it in each table. Their comments are only here, and the tables do not repeat them:
--       created_ms            the time at which the row was created
--       created_by   the `author` that created it
--       updated_ms            the time of the last update of the row. Before the first one, it is the time of the create
--       updated_by   the `author` of that update, and before the first one the author of the create
--     So a reader of a row needs no search in the history. The history in part 1 says what an update changed. It holds only
--     the configuration, and the engine deletes its old acts after some time.
--     The four columns describe the row. A fact about the thing has its own column, such as the time of a measurement or how
--     the thing was created (`creation_method`). When such a time is always the time of the row, no column repeats it, and
--     the comment of the table says so. An example is the time of a notification. Only a time in the table's key and the
--     start of a span have their own column even then, because their names say what the time is of. For a row from the
--     upgrade, the author is the upgrade, and the time is the one in the old file. When the old file has no time, it is the
--     time of the upgrade. None of the four has a default, so an INSERT without them is an error. An UPDATE cannot forget
--     them, because a TEMP trigger sets the last two after each update, also after one by a foreign key. When an undo
--     creates a deleted row again, the row gets its original time and author, and the undo counts as its last update.
--     Nine tables do not have the four columns. For `author`, `configuration_act`, `configuration_change` and
--     `configuration_change_value`, the act gives the author and the time. The other five have one row for each measurement
--     or solve: `history_rssi_report`, `history_device_location`, `capture_rssi_report`, `capture_device_location` and
--     `vacuum_outing_track`. Only the engine creates their rows, each row has its own time, and the four columns would make
--     the largest tables much larger.
--
--   Descriptions.
--     Each table and each column has a comment directly above it that says what it means. Only the four columns of who and
--     when have none. Each check, key of several columns, index and trigger has a comment too. It says why the rule exists,
--     or what the index is for. For a column whose values are unique, the comment of the column says it.
--     When a column can be NULL, its comment says what NULL means. When several columns are always NULL together, only the
--     comment of the first one or of the group says it. For example, the comment of an x also holds for its y.
--
--   Types and units.
--     Each table is STRICT, so a column holds only values of its declared type (SQLite 3.37.0 and later). The engine needs
--     SQLite 3.45.3 or later.
--     The engine does not round. A value that it measures, computes or stores is a REAL in full precision, and only a
--     screen rounds. A computation uses a whole number only where its method needs one, such as the column of a cell in a
--     grid. An INTEGER holds a count, a time, an order, or a whole number that a person or a sender gave.
--     A time is an INTEGER of milliseconds since 1970-01-01 UTC, in a column that ends in `_ms`.
--     A length is a REAL in meters (`_m`), in each table.
--     A share of a whole is a REAL from 0 to 1, in a column that ends in `_fraction`, such as a brightness or a loudness. No
--     column holds a percentage. A screen can show one.
--     A place on a floorplan's image is a REAL, a fraction of the image's width or height (`_fraction`). x counts from the
--     left edge and y from the top edge. On the image it is from 0 to 1.
--     An angle is a REAL in degrees (`_degrees`), in each table. So a quarter turn is exactly 90. Each thing stands upright,
--     so a rotation is always around the vertical axis.
--     A duration that a person sets is in seconds (`_s`). How long the engine keeps rows is in days (`_days`). A duration
--     that the engine measures is an INTEGER in milliseconds (`_ms`), as a time is. A time of the day is an INTEGER of
--     minutes after midnight (`_minute_of_day`). An unknown fact is NULL. No list of words has a word such as `unknown`.
--     A signal strength that a scanner measured is a REAL in dBm (`_dbm`). A power that a sender states about itself is a
--     whole number of dBm.
--     An id that has a format is TEXT in that format. A Bluetooth address is `AA:BB:CC:DD:EE:FF` in upper case. A
--     UUID has 36 characters with its hyphens, in lower case. A hash, a key and an Eddystone id are hexadecimal
--     digits in lower case. A BLOB holds only raw data.
--     A color is TEXT in the form `#rrggbb`, in lower case.
--     No row holds a text that PadSpan itself writes for a person. The row holds the id of the text and the values in it.
--     The catalog of each language holds the words, under a key that starts with that id. So a person reads an old row in
--     the language that they use now.
--     A word that PadSpan's own code gives, such as the id of a text, a type or a reason, is lower case English with
--     underscores, such as `guest_tags`. When a column accepts only some words, its CHECK lists them. When a later version
--     adds words, the CHECK holds only this form.
--     Every other text has 1 character or more. A column has a maximum length only when a standard or another system gives
--     one, such as 254 characters for an e-mail address, 255 for the id of an entity, or 248 for a Bluetooth name. The
--     engine never shortens a text, because a shortened id would be a different id.
--     Normally, each fact has a column, and each item of a list has a row. A column holds a JSON text only when three things
--     are true: another program defines the form of the value, every reader reads the whole value, and no query reads a part
--     of it. These are all such columns:
--       - what another system gave and gets back, or what a replay needs byte for byte: the answer of an AI in
--         `floorplan_ai_read`, the settings and the states of a WLED light in `light_wled_original_sync` and
--         `light_wled_state`, and the
--         map of a vacuum in `vacuum_map_read`
--       - the solver's own input and state in `capture`, `capture_input_change` and `capture_device`. Their form
--         belongs to the version of the solver that wrote them
--       - `parameters` and `details` in `house_object`. Each of the 40 types of objects has different parameters, and the
--         client's builders define them. The shared library defines the fields of the sheet
--       - the key of a changed row in `configuration_change`, because each table has different key columns
--     A mark is an INTEGER of 0 or 1.
--     A `list_position` only gives an order. Two rows can have the same number, and the row with the smaller key is first.
--     An `outline_position` and a `line_position` are the position of a point in its outline or its line, from 0. They only
--     give an order and do not identify the point. When a person can edit a point, its row has its own `id`. So an update of
--     one point changes no other row, and the history says which point changed. SQLite checks after each row that no
--     position occurs twice. So before the engine creates a point between two others, it increases the position of each
--     later point by 1, one row at a time, from the last point back. After a delete, it lowers them, from the first later
--     point on. The points from a file or an AI have no `id`, because nobody edits them.
--     An outline has three corners or more, or exactly two. An outline with two corners is a circle: the corner at the
--     position 0 is its center, and the corner at the position 1 is a point on the circle. No other outline can have two
--     corners, because a closed line with two corners has no area. One engine function gives the outline of a room or a
--     subzone to every reader, and it computes the circle. When a person moves the center, both corners move.
--     When an outline has three corners, the engine refuses to delete one, because the other two would become a circle.
--
--   Rows that the engine keeps.
--     The engine never deletes a row of `vacuum_outing` or `vacuum_standstill`. It keeps a row of `floor`, `room`,
--     `scanner`, `vacuum`, `vacuum_map`, `vacuum_segment` or `furniture_model` while the history, the calibration or
--     another thing in the house references it. Those foreign keys refuse the delete, and the engine retires the row when
--     the table has `retired_ms`. A person can delete a row that nothing references, such as a room that the house never
--     used. The engine then also deletes the parts of the row, such as the corners of a room, and what it can learn or
--     compute again, such as a learned signal strength. A survey spot is a choice that the engine must keep, so it refuses
--     the delete.
--     While a floor or a room is retired, a reference to it counts as no floor or no room. A list of rooms is the exception,
--     such as the rooms of a notification rule. A retired room stays in its list and matches nothing. Otherwise the list
--     could become empty, and an empty list means every room.
--     An index exists only when a query needs it, or when a delete searches a large table.
--
--   What a delete also deletes.
--     A foreign key deletes its row together with the parent (`CASCADE`) in only three cases. The row is part of a thing
--     that only a person deletes, such as a corner of a subzone. Or it is a result that the engine computes again, such as a
--     learned signal strength. Or it is an answer about a thing, which has no meaning without the thing
--     (`accuracy_finding_answer`).
--     The engine itself deletes a device that nobody identified, an address, and an entity that no row references. None of
--     these can delete a person's work or a measured history, because those foreign keys refuse it (`RESTRICT`). Most
--     foreign keys to a person and to a scanner refuse it too. So the engine's code first deletes the rows of each table
--     that it names. If the code forgets a table, the delete fails with an error, so nothing is ever deleted unnoticed.
--     A foreign key is cleared (`SET NULL`) when the row is still true without it, such as the person of a device.
--     No trigger deletes or updates a person's work. The comments of `floorplan` and `device` give the steps of the two
--     deletes that affect the most tables. Part 4.5.4 of `docs/04_DATABASE.md` gives the others.
--
--   What an undo needs.
--     The history in part 1 holds each change of the configuration, with the value before and after it. So no table has a
--     column for an undo, and when a person deletes a thing, its row is really deleted.
--
--   Rules in the schema.
--     A list of allowed words, a limit, and a rule for several columns are each a CHECK with a name. The check of a mark and
--     the check of a JSON text have none. They are the same in each table, and SQLite's error then contains the check itself
--     with its column. For a CHECK with a name, the error contains that
--     name, and ALTER TABLE can replace such a CHECK (SQLite 3.53.0 and later). An older SQLite needs a copy of the table,
--     by the steps in part 5.6 of `docs/05_SQLITE_RULES.md`. A rule for several columns handles NULL
--     explicitly, because SQLite accepts a row when a CHECK gives NULL. Only the limit of a count by another count stands at
--     the column, because the two counts are NULL together.
--     Some tables hold facts for only one type of their parent. Such a table repeats the type in a column with one possible
--     value, and its foreign key includes that column. So it can never have a row for a parent of another type.
--     A trigger runs AFTER its statement. Each foreign key says what happens at a delete. When the key of a parent is itself
--     the `id` of an owner, such as `device_notification_rule.device_id`, the foreign keys to it also follow an update of
--     that key (`ON UPDATE CASCADE`). So at a merge, the row and all its parts go to the kept thing.

-- ====================================================================== 1. The authors and the history of the configuration

-- Who or what creates and updates rows. Each row of the database references its authors here, and so does each act of the
-- history. The engine creates an author at the first thing that one does, and it never deletes one.
CREATE TABLE author (
    -- The key of the row.
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The type of the author. 'person': somebody at a screen. 'ai': an AI proposed it, and a person agreed or let it act.
    -- 'home_assistant': Home Assistant itself, such as at the new name of an area, or an automation there. 'engine': a rule
    -- or a computation of the engine. 'upgrade': the upgrade, for each row that it creates from an old file.
    author_type            TEXT NOT NULL CONSTRAINT author_author_type_words CHECK (author_type IN ('person', 'ai', 'home_assistant', 'engine', 'upgrade')),
    -- The user of Home Assistant: the one at the screen, or the one who agreed with the AI. NULL: no user did it, or it is
    -- not known.
    home_assistant_user_id TEXT CONSTRAINT author_home_assistant_user_id_limit CHECK (length(home_assistant_user_id) >= 1),
    -- The name of that user, as Home Assistant gives it. The engine updates it when the user gets another one, and keeps it
    -- when Home Assistant deletes the user. NULL: no user is known, or the user has no name.
    name                   TEXT CONSTRAINT author_name_limit CHECK (length(name) >= 1),
    -- Only a Home Assistant user has a name here.
    CONSTRAINT author_name_needs_user CHECK (name IS NULL OR home_assistant_user_id IS NOT NULL),
    -- The parent key of a user's own choice.
    UNIQUE (id, author_type),
    -- The engine and the upgrade are not users.
    CONSTRAINT author_engine_has_no_user CHECK (home_assistant_user_id IS NULL OR author_type NOT IN ('engine', 'upgrade'))
) STRICT;
-- One row for each type with each user, and one row for each type with no user.
CREATE UNIQUE INDEX author_identity ON author (author_type, ifnull(home_assistant_user_id, ''));

-- ------------------------------------------------ the history of the configuration
-- Every change to what a person or an AI set up, with each value before and after it. A person can undo one act, a group of
-- acts, or every act after a point in time.
--
-- How the engine records a change. When it opens the database, it creates a TEMP trigger for each create, update and delete
-- in the tables below, from the columns that each table has. So these triggers are not in this script, and no code can
-- forget to record a change. A trigger also runs for a row that a foreign key deletes or updates. The triggers write into
-- the open act. The engine opens one act for each command, and the whole command is one transaction. The triggers do not
-- record `updated_ms` and `updated_by`, because the act has both.
--
-- How an undo works. It reads the changes of the act from the last to the first. It deletes each row that the act created,
-- creates each row that the act deleted, and gives every other row its earlier values. It computes nothing. An undo is an
-- act too, so a person can undo it. An undo to a point in time undoes every act after it, and the configuration is then as
-- it was at that time. There are five exceptions, and the screen lists each row that they affect:
--   - When a person undoes only an older act, the engine does not change a row that a later act updated in the same columns.
--     It also does not create a row whose key or name another row has now.
--   - When the act created a row that a measured history now references, such as a room, the engine retires the row and does
--     not delete it.
--   - A deleted row can reference a row that an undo cannot create again, such as a device that the engine deleted. The
--     delete rule of that foreign key then decides: the engine clears the reference, or does not create the row, or refuses
--     the undo.
--   - An undo cannot create a deleted measured history again, and no row of the third list. It also does not give back a
--     reference that the act cleared in a row of that list: the device of an ended stay, the device of a capture, the
--     preset of an outing, and the room of an alarm or an error of a vacuum.
--   - Before the undo of a device's delete, the engine deletes each device that nobody identified and that got an
--     identifier of the deleted device since then. So the device gets its identifiers back.
-- After an undo, the engine computes the results of the updated rows again, such as the calibration points of a vacuum's
-- map. It also compares the floors, the rooms and the entities with Home Assistant again. So a name or an id that Home
-- Assistant changed since then is right at once.
--
-- Each table of the database is in one of three lists:
--
--   needs an act: a change without an open act is an error, so the history contains every change of the configuration.
--     floor room room_corner floorplan floorplan_known_length floorplan_file floorplan_file_omitted_part
--     floorplan_file_wall_end floorplan_vacuum_map building_element building_element_point
--     building_element_door building_element_entity notification_recipient device_notification_rule
--     device_notification_rule_room device_notification_rule_recipient person
--     person_figure entity entity_media_player entity_media_source
--     entity_house_job house_scene house_scene_light house_scene_fan light_room_rule light_room_rule_entity light_day_curve
--     light_day_curve_sun_event light_group light_group_member light_group_wake_up light_group_wake_up_weekday
--     light_group_bedtime light_group_bedtime_weekday light_wled_group light_wled relay_build relay_build_part subzone
--     subzone_corner presence_automation identifier_ingest_rule house_object house_object_color house_object_stairs
--     house_object_strip house_object_strip_point viewer_director_subject viewer_director_subject_room
--     viewer_view viewer_appearance viewer_appearance_layer vacuum_map_placement vacuum_preset
--     vacuum_preset_room accuracy_finding_answer
--
--   recorded with an act: the engine also creates and updates these rows by itself, and that is not a change of the
--   configuration.
--     device scanner identifier_address identifier_address_guess identifier_address_refusal
--     identifier_advertised_identity_device identifier_entity floorplan_ai_session floorplan_ai_question
--     floorplan_ai_question_point floorplan_suggestion floorplan_suggestion_point floorplan_suggestion_placement
--     calibration_sender calibration_walk calibration_point calibration_point_signal_strength vacuum
--     vacuum_beacon_program vacuum_map vacuum_segment guest_stay_off_limits_room setting upgrade_device_key
--
--   never recorded: a measurement, a result, a recording, a large file, a secret, what a screen remembers for a user, and
--   the report of the upgrade. A survey spot is the engine's own choice. A guest's name is not recorded either, because a
--   person must be able to delete it permanently. When a person deletes an Identity Resolving Key, no undo creates it again.
--     author configuration_act configuration_change configuration_change_value floorplan_image floorplan_ai_read
--     identifier_address_payload identifier_address_question identifier_advertised_identity
--     identifier_identity_resolving_key light_wled_original_sync light_wled_state
--     client_locate_device calibration_radio_sender_signal_strength calibration_radio_scanner_line
--     accuracy_calibration_score accuracy_test_point calibration_radio_model history_rssi_report history_device_location
--     history_room_span history_heard_span history_heard_span_scanner capture capture_device capture_device_address
--     capture_rssi_report capture_device_location capture_input_change capture_statement accuracy_daily_statistic
--     accuracy_occupancy_check guest_stay guest_stay_room guest_stay_earlier_total guest_stay_earlier_total_room
--     guest_stay_recipient guest_stay_notification furniture_model_library furniture_model
--     furniture_model_rotation
--     furniture_model_file client_notice vacuum_tag_alarm vacuum_error_stop vacuum_map_read vacuum_outing
--     vacuum_outing_track vacuum_standstill vacuum_wifi_signal_strength vacuum_survey_spot vacuum_room_offset_batch
--     vacuum_room_offset upgrade_store_file upgrade_note upgrade_unique_id

-- One act: everything that one command from a person, an AI, Home Assistant or the engine changed. An act that changed
-- nothing has no row.
CREATE TABLE configuration_act (
    -- The key of the row. A later act has a higher key.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The first act of the group that the act belongs to, such as the first save in a session of an AI. A person can undo
    -- the whole group together. NULL: the act is the first one of its group, or it does not belong to a group.
    first_act_id  INTEGER REFERENCES configuration_act (id) ON DELETE SET NULL,
    -- The act that this one undoes. For an undo to a point in time, it is the oldest of the undone acts. NULL: the act is
    -- not an undo, or the engine deleted the undone act because of its age.
    undoes_act_id INTEGER REFERENCES configuration_act (id) ON DELETE SET NULL,
    -- What the act did, such as 'floorplan_move'. It is the id of the sentence that a screen shows. A later version adds
    -- acts, so the list is open.
    act_type      TEXT NOT NULL CONSTRAINT configuration_act_act_type_form CHECK (act_type GLOB '[a-z]*' AND act_type NOT GLOB '*[^a-z0-9_]*'),
    -- Who did it. When a rule of the engine did it, such as the line-up of a vacuum's new map, it is the engine. When it
    -- comes from the undo list of the pre-engine version, it is the upgrade.
    author_id     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The time of the act.
    acted_ms      INTEGER NOT NULL
) STRICT;
-- The acts of a group.
CREATE INDEX configuration_act_by_first_act ON configuration_act (first_act_id) WHERE first_act_id IS NOT NULL;
-- Finds the acts that undid an act, so that a screen can show it beside the act.
CREATE INDEX configuration_act_by_undone_act ON configuration_act (undoes_act_id) WHERE undoes_act_id IS NOT NULL;
-- Finds the old acts that the engine deletes.
CREATE INDEX configuration_act_by_time ON configuration_act (acted_ms);

-- One row of one table that an act created, updated or deleted.
CREATE TABLE configuration_change (
    -- The key of the row. The changes of an act have the order of their keys.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The act.
    configuration_act_id INTEGER NOT NULL REFERENCES configuration_act (id) ON DELETE CASCADE,
    -- The table that holds the row, by its name in this script. When a later schema version gives a table another name, that
    -- step updates the name here too.
    table_name           TEXT NOT NULL CONSTRAINT configuration_change_table_name_form CHECK (table_name GLOB '[a-z]*' AND table_name NOT GLOB '*[^a-z0-9_]*'),
    -- The key of the row in that table, as a list of its key columns, such as [12]. It is not a foreign key, because an act
    -- can delete the row.
    row_key              TEXT NOT NULL CHECK (json_valid(row_key)),
    -- What happened to the row.
    change_type          TEXT NOT NULL CONSTRAINT configuration_change_change_type_words CHECK (change_type IN ('create', 'update', 'delete'))
) STRICT;
-- The changes of an act.
CREATE INDEX configuration_change_by_act ON configuration_change (configuration_act_id);
-- The changes of one row, for the history of one thing.
CREATE INDEX configuration_change_by_row ON configuration_change (table_name, row_key);

-- One column of a changed row, with its value before the act and after it. Because both are here, an undo does not need to
-- search the earlier changes. For a created or a deleted row, each column with a value has a row here. The support report
-- shows the acts, the tables and the columns, and never a value, because a value can be an e-mail address.
CREATE TABLE configuration_change_value (
    -- The change.
    configuration_change_id INTEGER NOT NULL REFERENCES configuration_change (id) ON DELETE CASCADE,
    -- The column, by its name in this script. When a later schema version gives a column another name, that step updates the
    -- name here too. When it drops a column, it deletes the rows here.
    column_name             TEXT NOT NULL CONSTRAINT configuration_change_value_column_name_form CHECK (column_name GLOB '[a-z]*' AND column_name NOT GLOB '*[^a-z0-9_]*'),
    -- The value before the act, in its own type and its full precision. NULL: the column was NULL, or the act created the
    -- row.
    before_value            ANY,
    -- The value after the act. NULL: the column is NULL, or the act deleted the row.
    after_value             ANY,
    -- A change has one row for each column.
    PRIMARY KEY (configuration_change_id, column_name),
    -- A value that did not change has no row.
    CONSTRAINT configuration_change_value_states_a_change CHECK (before_value IS NOT after_value)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 2. The house

-- One floor of the house, with all of its rooms up to their ceilings.
CREATE TABLE floor (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the floor.
    name                    TEXT NOT NULL CONSTRAINT floor_name_limit CHECK (length(name) >= 1),
    -- The Home Assistant floor that the floor represents, by Home Assistant's id. NULL: the floor represents no Home
    -- Assistant floor. The live state says whether Home Assistant still has that floor.
    home_assistant_floor_id TEXT CONSTRAINT floor_home_assistant_floor_id_limit CHECK (length(home_assistant_floor_id) >= 1),
    -- ---- the place of the floor in the house
    -- The level of the floor, as in Home Assistant: 0 is the ground floor, and a basement is below 0. The engine updates it
    -- at each change of the floors in Home Assistant. It uses the level that each floor has there, and the names and the
    -- order of the floors when one of them has no level. The order by the level is always the order by the z of the
    -- surfaces, and the engine refuses a save that breaks this.
    level                   INTEGER NOT NULL CONSTRAINT floor_level_limit CHECK (level BETWEEN -1000 AND 1000),
    -- The z of the floor's finished surface. The usual ground floor has 0.
    bottom_z_m              REAL NOT NULL CONSTRAINT floor_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 500),
    -- 1: nobody gave that z. It is then the top of the next floor down, and the engine computes it again when a floor below
    -- changes. The z is stored anyway, because the z of each thing on the floor was computed from it, and a later version
    -- of the engine can have another usual height.
    bottom_z_is_provisional INTEGER NOT NULL DEFAULT 1 CHECK (bottom_z_is_provisional IN (0, 1)),
    -- The z at which the floor ends. It is the ceiling of each room that has no top of its own. A person gives it as the
    -- height of the floor. It is not always the surface of the next floor: a hall ends above the surface of its gallery.
    top_z_m                 REAL NOT NULL CONSTRAINT floor_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- 1: nobody gave the height of the floor, so the engine uses the usual 2.8m. The setup asks for the real height.
    top_z_is_provisional    INTEGER NOT NULL DEFAULT 1 CHECK (top_z_is_provisional IN (0, 1)),
    -- ---- how the viewer draws the floor
    -- The color of the floor's outside walls. NULL: the default color.
    outside_wall_color      TEXT CONSTRAINT floor_outside_wall_color_form CHECK (outside_wall_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- ---- the life of the row
    -- The time at which the engine retired the floor. NULL: the floor is in use.
    retired_ms              INTEGER,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A floor ends above its own surface.
    CONSTRAINT floor_top_above_bottom CHECK (top_z_m > bottom_z_m)
) STRICT;
-- Only one floor in use can represent a Home Assistant floor. A retired floor can have the same id, because Home Assistant
-- computes the id from the name. So a new floor with the name of a deleted one gets the same id.
CREATE UNIQUE INDEX floor_home_assistant_floor ON floor (home_assistant_floor_id) WHERE retired_ms IS NULL;

-- One room of the house: a named area on one floor. It has an outline, a bottom and a top, in meters in the house, or no
-- outline when nobody drew it yet. `room_corner` holds the corners of the outline. Every floorplan of the floor shows the
-- outline at the place where it is in the house.
--
-- The floor of a room is the floor of its area in Home Assistant. When a person assigns the room to another floor in
-- PadSpan, the bridge first updates the area, so the two never differ. The outline keeps its x and its y, because all floors
-- have the same coordinate system. In the same transaction, the engine updates the floor of each thing inside the outline or
-- on one of its sides, and it changes the z of the thing by the difference between the two surfaces. These things are the
-- subzones, the objects, and the doors and windows.
--
-- A Home Assistant area can have no floor. In a home with only one floor, the room is on that floor. In any other home, the
-- room has no floor until a person draws it or assigns it to one. Until then a person can draw it on any floorplan, and no
-- rule that compares floors uses it. A room that the upgrade knows only by an old name has no floor either.
--
-- When a person merges rooms, the kept room gets an outline around all of them, and the engine retires the other rooms.
-- A row that applies from now on gets the kept room, such as the room where a device belongs. A row about the past keeps the
-- retired room, and a screen shows the name that it had. Part 4.5.3 of `docs/04_DATABASE.md` says it for each table.
CREATE TABLE room (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the room is on. NULL: no floor is known. Such a room has no outline.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name of the room.
    name                    TEXT NOT NULL CONSTRAINT room_name_limit CHECK (length(name) >= 1),
    -- The Home Assistant area that the room represents. NULL: the room represents no area.
    home_assistant_area_id  TEXT CONSTRAINT room_home_assistant_area_id_limit CHECK (length(home_assistant_area_id) >= 1),
    -- The room of ESPresense Companion that the room represents, by its id there. With this id, a new import finds the room
    -- even after a person gave it another name. NULL: the room represents none.
    espresense_room_id      TEXT CONSTRAINT room_espresense_room_id_limit CHECK (length(espresense_room_id) >= 1),
    -- ---- the outline
    -- How the present outline was created. 'drawn': a person drew it or changed it. 'import': it came with an imported
    -- house or from another program. 'starter_house': the starter house created the room as a box from a Home Assistant
    -- area, and nobody changed the box since then. NULL: the room has no outline, and so it has no corners.
    outline_creation_method TEXT CONSTRAINT room_outline_creation_method_words CHECK (outline_creation_method IN ('drawn', 'import', 'starter_house')),
    -- ---- the bottom and the top of the room
    -- The z of the room's floor, when it is some steps above or below the surface of its floor. A person types the height
    -- difference, and the engine computes the z. NULL: `floor.bottom_z_m`.
    bottom_z_m              REAL CONSTRAINT room_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 500),
    -- The z of the room's ceiling, when it differs from `floor.top_z_m`, such as in a hall. NULL: `floor.top_z_m`.
    top_z_m                 REAL CONSTRAINT room_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- ---- the type of space
    -- 'indoor', 'open' (a deck or a patio under the sky) or 'covered' (a roof over it and open sides), as a person set it.
    -- NULL: nobody set it. The engine then computes it at each read, from the name and from the rooms on the floor above.
    enclosure_type          TEXT CONSTRAINT room_enclosure_type_words CHECK (enclosure_type IN ('indoor', 'open', 'covered')),
    -- ---- how the viewer draws the room
    -- The color that tells the room apart from the others, in the layer of the room colors. NULL: the client computes one
    -- from the room's `id`.
    color                   TEXT CONSTRAINT room_color_form CHECK (color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The material of the room's floor, indoors and outdoors: 'wood', 'light_wood', 'tile', 'stone', 'carpet', 'concrete',
    -- 'pavers_2ft' for gray tiles of 2ft by 2ft, or a word of a later version of the client, as a person set it. NULL:
    -- nobody set it. The engine then uses the material from a vacuum's newest map. Without such a map, it uses the usual
    -- material for the type of space.
    floor_material          TEXT CONSTRAINT room_floor_material_form CHECK (floor_material GLOB '[a-z]*' AND floor_material NOT GLOB '*[^a-z0-9_]*'),
    -- The color of the room's floor. NULL: the color of the material.
    floor_color             TEXT CONSTRAINT room_floor_color_form CHECK (floor_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of each wall of the room that has no color of its own in `room_corner`. NULL: the default color.
    wall_color              TEXT CONSTRAINT room_wall_color_form CHECK (wall_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The material of each wall of the room that has none of its own in `room_corner`, by PadSpan's word, as in
    -- `building_element.material`. NULL: nobody gave one.
    wall_material           TEXT CONSTRAINT room_wall_material_form CHECK (wall_material GLOB '[a-z]*' AND wall_material NOT GLOB '*[^a-z0-9_]*'),
    -- ---- how the walls of the room weaken a signal
    -- How much weaker a signal is after it went through a wall of the room, when a person typed a value for all of its
    -- walls. NULL: nobody did. A wall for which no row gives a loss or a material does not count for the solver
    -- (`room_corner`).
    wall_attenuation_db     REAL CONSTRAINT room_wall_attenuation_db_limit CHECK (wall_attenuation_db BETWEEN 0 AND 30),
    -- ---- the life of the row
    -- The time at which the engine retired the room: Home Assistant deleted its area, a person retired the room, or a merge
    -- retired it. The row keeps its outline, and a person can reactivate it or delete it. NULL: the room is in use.
    retired_ms              INTEGER,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A room without a floor cannot have an outline.
    CONSTRAINT room_outline_needs_floor CHECK (outline_creation_method IS NULL OR floor_id IS NOT NULL),
    -- A person types a height above or below the floor's surface, so a room without a floor cannot have a z.
    CONSTRAINT room_z_needs_floor CHECK (floor_id IS NOT NULL OR (bottom_z_m IS NULL AND top_z_m IS NULL)),
    -- The ceiling is above the floor.
    CONSTRAINT room_top_above_bottom CHECK (bottom_z_m IS NULL OR top_z_m IS NULL OR top_z_m > bottom_z_m)
) STRICT;
-- Two rooms in use that represent no area cannot have the same name. `Hall` and `hall` are different names. A retired room
-- keeps its name, and another room can still use that name. Home Assistant refuses a second area with one name, so the index
-- does not have the rooms with an area. When a new area has the name of a room with no area, the engine creates a second
-- room, and the screen asks whether the two are one.
--
-- When a person reactivates a room, it has its corners and its calibration points again. After a merge, the kept room keeps
-- the points that it got. Home Assistant computes the id of an area from its name. So a new area with the name of a deleted
-- one gets the same id, and it can be a different place. The engine then creates a new room, and the screen also offers the
-- retired one. A person decides, because neither the name nor the id proves that it is the same room.
CREATE UNIQUE INDEX room_name ON room (name) WHERE retired_ms IS NULL AND home_assistant_area_id IS NULL;
-- Only one room in use can represent a Home Assistant area.
CREATE UNIQUE INDEX room_home_assistant_area ON room (home_assistant_area_id) WHERE retired_ms IS NULL;
-- Only one room in use can represent an ESPresense room.
CREATE UNIQUE INDEX room_espresense_room ON room (espresense_room_id) WHERE retired_ms IS NULL;

-- One corner of a room's outline. The corners, in the order of `outline_position`, form the outline, and the last corner
-- connects to the first one. An outline has three corners or more. A round room has exactly two: the center of the circle,
-- and a point on it. The floor of a room is flat, so all corners share the bottom and the top in `room`.
--
-- A wall of the room goes from one corner to the next one. So a corner holds the color, the material and the loss of the
-- wall that starts there, and a client names a wall by the `id` of that corner. When a person adds a corner to a wall, the
-- engine creates one row, and all other walls keep their id and their facts. So a wall follows each change of the outline.
--
-- The loss of a wall is the first one of these that somebody gave: the loss in its corner, the usual loss of the material in
-- its corner, the loss in `room`, and the usual loss of the material in `room`. The engine has the list of the usual losses,
-- so no row holds one.
--
-- Where two rooms share a wall, each of them has its side, with its own color. The solver counts the wall only once, with
-- the higher loss of the two sides. Where a building element stands on the wall, the solver uses the loss of that element.
CREATE TABLE room_corner (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The room.
    room_id             INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- The position of the corner in the order around the outline, from 0.
    outline_position    INTEGER NOT NULL CONSTRAINT room_corner_outline_position_limit CHECK (outline_position >= 0),
    -- The x of the corner's place in the house.
    x_m                 REAL NOT NULL,
    -- The y of the corner's place in the house.
    y_m                 REAL NOT NULL,
    -- The color, inside the room, of the wall that starts at this corner. In a round room, the point on the circle holds the
    -- color of the whole wall, and the center has none. NULL: `room.wall_color`.
    wall_color          TEXT CONSTRAINT room_corner_wall_color_form CHECK (wall_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The material of the wall that starts at this corner. NULL: `room.wall_material`.
    wall_material       TEXT CONSTRAINT room_corner_wall_material_form CHECK (wall_material GLOB '[a-z]*' AND wall_material NOT GLOB '*[^a-z0-9_]*'),
    -- How much weaker a signal is after it went through the wall that starts at this corner, when a person typed a value for
    -- it. NULL: nobody did.
    wall_attenuation_db REAL CONSTRAINT room_corner_wall_attenuation_db_limit CHECK (wall_attenuation_db BETWEEN 0 AND 30),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- Finds the corners of a room in their order. Two corners cannot have the same position.
CREATE UNIQUE INDEX room_corner_by_room ON room_corner (room_id, outline_position);

-- ====================================================================== 3. The floorplans

-- A floorplan: one image of one floor, or a blank area of it, on which a person draws the rooms and places the scanners. A
-- floor can have several floorplans. The row holds the placement of the image in the house, and `floorplan_image` holds the
-- image and its size. The image lies on the surface of its floor, so its placement needs no z. When a person draws or places
-- a thing on the image, the engine uses the placement to compute the place in meters, and it stores only that. The z of the
-- thing comes from its height above the surface at that place.
--
-- A new floorplan has a provisional placement, because an image does not say how large the floor is. The engine uses a usual
-- size and lines up the image with the rooms of the floor. When nothing on the floor is measured, a person can draw at once.
-- When a person later measures the floorplan or lines it up with another one, the engine updates its placement. In the same
-- transaction, it moves the things that are on this floorplan and not on a measured one. When the floor already has a
-- measured floorplan at that place, a person must line up the new one before they draw on it. So provisional and measured
-- places are never mixed, and no thing needs a mark for it.
--
-- When a person moves a measured floorplan or changes its scale, they choose whether the things on it move too, as the
-- comment at the top of this script says. The screen lists the things before the save, and it lists the calibration points
-- separately. When an AI lines up a floorplan, only the image moves.
--
-- What a vacuum measured is stored on its own map. When a person moves the floorplan of such a map, the engine updates the
-- placement of the map. When the rooms that the map covers move, the map gets a new placement in the same transaction. When
-- all of these rooms move by the same amount, the map moves with them. When only some of them move, the engine lines up the
-- map with the rooms again, and a person checks it. The measured places on the map never change (`vacuum_map_placement`).
--
-- When a person assigns a floorplan to another floor, they also choose whether the things on it move too. For each such
-- thing, the engine updates the floor and changes the z by the difference between the two surfaces.
--
-- The engine deletes a floorplan in one transaction. Before that, the screen lists what the engine will delete, and the
-- engine creates a snapshot.
--   - When the floorplan was measured, each thing on it keeps its place.
--   - When the placement is provisional, the engine deletes each outline and each place that is only on this floorplan,
--     because nobody measured them. It deletes each building element, each subzone and each object there. The scanner, the
--     device or the entity that such an object represents keeps its row.
-- Then the engine deletes the floorplan with its parts: its known lengths, its file and what an AI read on it. It keeps the
-- image as long as an undo can create the floorplan again.
CREATE TABLE floorplan (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the image shows. NULL: nobody assigned the floorplan to a floor yet, or the map of a vacuum gives it.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name that a person gave the floorplan. NULL: nobody gave one, and the screen shows the name of its floor.
    name                     TEXT CONSTRAINT floorplan_name_limit CHECK (length(name) >= 1),
    -- What the image is. 'sketch': a person's own drawing, which is not to scale. 'scale_drawing': a drawing whose lengths
    -- have one scale, such as an architect's. 'blank': a blank area of a size that a person typed. 'starter_house': a blank
    -- area that the starter house created from the rooms of Home Assistant. These two have no image. 'scan': an image that
    -- PadSpan drew from the file of a room scan. 'drawing_file': an image that PadSpan drew from the file of a drawing
    -- program, such as a DXF file. The facts of these two are in `floorplan_file`. 'vacuum_map': the image of a vacuum's own
    -- map.
    floorplan_type           TEXT NOT NULL DEFAULT 'scale_drawing' CONSTRAINT floorplan_floorplan_type_words CHECK (floorplan_type IN ('sketch', 'scale_drawing', 'blank', 'starter_house', 'scan', 'drawing_file', 'vacuum_map')),
    -- 1: a person hid the floorplan in the lists of all floorplans. They can show it again.
    hidden                   INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    -- ---- the placement of the image in the house. At a rotation of 0, the house's x goes to the right of the image, and
    -- ---- its y goes down it. A positive rotation goes from the x axis to the y axis. A mirrored image has a shear of 180.
    -- ---- When a client saves a line-up, it also sends the old numbers that it saw. When one of them differs from the row,
    -- ---- somebody else moved the floorplan in the meantime, and the engine refuses the save. NULL in the six columns: the
    -- ---- image is the one of a vacuum's map. The engine computes its placement from the one of the map
    -- ---- (`floorplan_vacuum_map`).
    -- The x of the place in the house of the image's top left corner.
    placed_origin_x_m        REAL,
    -- The y of the place in the house of the image's top left corner.
    placed_origin_y_m        REAL,
    -- The width of the area in the house that the image shows.
    placed_width_m           REAL CONSTRAINT floorplan_placed_width_m_limit CHECK (placed_width_m > 0),
    -- The depth of the area in the house that the image shows, along the height of the image. When the image is not to
    -- scale, the two lengths do not have the same proportion as the image.
    placed_depth_m           REAL CONSTRAINT floorplan_placed_depth_m_limit CHECK (placed_depth_m > 0),
    -- The rotation of the image in the house.
    placed_rotation_degrees  REAL,
    -- The shear of the image's vertical axis against its horizontal axis.
    placed_shear_degrees     REAL,
    -- 1: the placement is the engine's guess, because nobody measured the floorplan or lined it up with another one. The
    -- first measurement or line-up sets 0. An undo of that act sets 1 again, and so does a new image with another scale.
    placement_is_provisional INTEGER NOT NULL DEFAULT 1 CHECK (placement_is_provisional IN (0, 1)),
    -- ---- the scale
    -- 1: the sizes of the rooms look wrong for the measured scale, and a person said that the scale is right. No screen then
    -- asks again. A new measurement sets 0.
    scale_confirmed          INTEGER NOT NULL DEFAULT 0 CHECK (scale_confirmed IN (0, 1)),
    -- 1: a person dismissed the notice that asks for the scale of the floorplan. A screen shows this notice while the
    -- placement is provisional.
    scale_notice_dismissed   INTEGER NOT NULL DEFAULT 0 CHECK (scale_notice_dismissed IN (0, 1)),
    -- ---- the image
    -- The present image, which no other floorplan has. When a person cuts, turns or replaces the image, the engine creates a
    -- new row and updates this reference. So a browser can compare this number with the image that it shows, and a drawing
    -- on an older image is out of date. After a cut or a turn, the engine updates the places on the image: the known
    -- lengths, the places from a file, and the questions and suggestions of an AI. The things in the house do not move.
    --
    -- At a replace, the places on the old image say nothing about the new one. So the engine deletes the known lengths, the
    -- row of `floorplan_file`, the questions and the suggestions, and the type becomes the one of the new image. The
    -- placement stays only when the new image has the same proportions and the person says that it shows the same area.
    -- Otherwise the placement is provisional again, and the screen asks for a new measurement. NULL: a blank floorplan.
    floorplan_image_id       INTEGER UNIQUE REFERENCES floorplan_image (id) ON DELETE RESTRICT,
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of `floorplan_file`.
    UNIQUE (id, floorplan_type),
    -- A person can only confirm a measured scale, and not a guessed one.
    CONSTRAINT floorplan_confirmed_scale_is_measured CHECK (scale_confirmed = 0 OR placement_is_provisional = 0),
    -- The floorplan of a vacuum's map has the place of that map, and no second one here. Every other floorplan has a whole
    -- placement.
    CONSTRAINT floorplan_placement_fits_type
        CHECK ((floorplan_type = 'vacuum_map') = (placed_origin_x_m IS NULL) AND (placed_origin_x_m IS NULL) = (placed_origin_y_m IS NULL)
               AND (placed_origin_x_m IS NULL) = (placed_width_m IS NULL) AND (placed_origin_x_m IS NULL) = (placed_depth_m IS NULL)
               AND (placed_origin_x_m IS NULL) = (placed_rotation_degrees IS NULL) AND (placed_origin_x_m IS NULL) = (placed_shear_degrees IS NULL)),
    -- The map of a vacuum gives the floor too, and a laser measured it, so nothing about its placement is a guess.
    CONSTRAINT floorplan_vacuum_map_is_measured CHECK (floorplan_type <> 'vacuum_map' OR (floor_id IS NULL AND placement_is_provisional = 0)),
    -- Only a blank floorplan has no image.
    CONSTRAINT floorplan_image_fits_type CHECK ((floorplan_image_id IS NULL) = (floorplan_type IN ('blank', 'starter_house'))),
    -- The parent key of a known length, which needs a measured placement.
    UNIQUE (id, placement_is_provisional)
) STRICT;

-- An image of a floorplan, with its size. The engine never updates a row. When a person cuts, turns or replaces an image,
-- the engine creates a new row. It keeps the old row as long as a floorplan or a value in the history of the configuration
-- references it, so that an undo can use the image.
CREATE TABLE floorplan_image (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The width of the image.
    width_pixels  INTEGER NOT NULL CONSTRAINT floorplan_image_width_pixels_limit CHECK (width_pixels > 0),
    -- The height of the image.
    height_pixels INTEGER NOT NULL CONSTRAINT floorplan_image_height_pixels_limit CHECK (height_pixels > 0),
    -- The bytes of a PNG file, 20MB at most. NULL: the upgrade found the size of the image but not the file. The size still
    -- gives the proportions of the floorplan, so the things on it keep their places.
    image         BLOB CONSTRAINT floorplan_image_image_limit CHECK (length(image) BETWEEN 1 AND 20971520),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A known length that a person or a tool marked between two points on the image. The size of the floorplan in the house
-- comes from these lengths. The two points are fractions of the image, because meters are not known before the length is.
-- The engine computes the scale and the angle of the line from the two points, the length and the size of the image, so no
-- column holds them. A floorplan with a known length never has a provisional placement. When a person changes the size of a
-- measured floorplan by hand, its known lengths are no longer right. The screen says that first, and the engine then deletes
-- them in the same act, so an undo creates them again.
CREATE TABLE floorplan_known_length (
    -- The floorplan that the length was marked on.
    floorplan_id             INTEGER NOT NULL,
    -- A copy of `floorplan.placement_is_provisional`. Its only possible value is 0, so a floorplan with a provisional
    -- placement cannot have a known length. The engine sets 0 there before it creates the first measurement. An undo deletes
    -- the measurements before it sets 1 again.
    placement_is_provisional INTEGER NOT NULL DEFAULT 0 CONSTRAINT floorplan_known_length_needs_measured_place CHECK (placement_is_provisional = 0),
    -- The number of the known length on its floorplan, from 1.
    known_length_number      INTEGER NOT NULL CONSTRAINT floorplan_known_length_known_length_number_limit CHECK (known_length_number >= 1),
    -- The x of the length's first end on the image.
    first_point_x_fraction   REAL NOT NULL,
    -- The y of the length's first end on the image.
    first_point_y_fraction   REAL NOT NULL,
    -- The x of the length's second end on the image.
    second_point_x_fraction  REAL NOT NULL,
    -- The y of the length's second end on the image.
    second_point_y_fraction  REAL NOT NULL,
    -- The length between the two points in the house.
    length_m                 REAL NOT NULL CONSTRAINT floorplan_known_length_length_m_limit CHECK (length_m > 0),
    -- How the length was measured. 'person': a person used the measure tool. Other tools have their own word, such as
    -- `scan` for a room scan, `blank` for a blank floor and `ai` for a session of the AI, so the list is open.
    measurement_method       TEXT NOT NULL DEFAULT 'person' CONSTRAINT floorplan_known_length_measurement_method_form CHECK (measurement_method GLOB '[a-z]*' AND measurement_method NOT GLOB '*[^a-z0-9_]*'),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The known lengths of a floorplan have the numbers from 1.
    PRIMARY KEY (floorplan_id, known_length_number),
    -- It includes the mark of the floorplan, so a floorplan with a guessed placement cannot have a measurement.
    FOREIGN KEY (floorplan_id, placement_is_provisional) REFERENCES floorplan (id, placement_is_provisional) ON DELETE CASCADE,
    -- The two ends must be different points, because a length of 0 on the image gives no scale.
    CONSTRAINT floorplan_known_length_has_two_points
        CHECK (first_point_x_fraction <> second_point_x_fraction OR first_point_y_fraction <> second_point_y_fraction)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what a file gave

-- The facts about a floorplan that PadSpan drew from a file: a room scan, or a drawing from another program. The places from
-- the file are places on the image, because they belong to the image and move with it. The rooms and the furniture of the
-- file are suggestions (`floorplan_suggestion`).
CREATE TABLE floorplan_file (
    -- The floorplan.
    floorplan_id           INTEGER PRIMARY KEY,
    -- The type of that floorplan. Only a floorplan of these two types can have a row here.
    floorplan_type         TEXT NOT NULL CONSTRAINT floorplan_file_floorplan_type_words CHECK (floorplan_type IN ('scan', 'drawing_file')),
    -- 1: the import cannot tell whether a room scan needs a rotation of 90 degrees. The correction of the floorplan then
    -- shows the scan both ways, and a person picks one.
    quarter_turn_uncertain INTEGER NOT NULL DEFAULT 0 CHECK (quarter_turn_uncertain IN (0, 1)),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so only a floorplan from a file has such a row.
    FOREIGN KEY (floorplan_id, floorplan_type) REFERENCES floorplan (id, floorplan_type) ON DELETE CASCADE,
    -- Only a room scan can need such a rotation.
    CONSTRAINT floorplan_file_quarter_turn_needs_scan CHECK (quarter_turn_uncertain = 0 OR floorplan_type = 'scan')
) STRICT;

-- How many parts of one type the import omitted from the file. The screen of the floorplan shows it.
CREATE TABLE floorplan_file_omitted_part (
    -- The floorplan from the file.
    floorplan_id INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- What the parts are. 'device' and 'furniture': a symbol of one. 'annotation': a text or a measure. 'small_shape' and
    -- 'thin_shape': too small or too thin for a room. 'curve': a line that is not straight. 'other_design': another design
    -- in the same file. 'extra_room': a room after the 60th. 'unreadable': a part with a fault. 'other': anything else.
    part_type    TEXT NOT NULL CONSTRAINT floorplan_file_omitted_part_part_type_words CHECK (part_type IN ('device', 'furniture', 'annotation', 'small_shape', 'thin_shape', 'curve', 'other_design', 'extra_room', 'unreadable', 'other')),
    -- How many the import omitted.
    part_count   INTEGER NOT NULL CONSTRAINT floorplan_file_omitted_part_part_count_limit CHECK (part_count >= 1),
    created_ms   INTEGER NOT NULL,
    created_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms   INTEGER NOT NULL,
    updated_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One count for each type of part.
    PRIMARY KEY (floorplan_id, part_type)
) STRICT, WITHOUT ROWID;

-- An end of a wall in the file. When a person draws a corner on the image, the corner snaps to the nearest wall end. The
-- import reads 3000 walls at most, so a file has 6000 wall ends at most.
CREATE TABLE floorplan_file_wall_end (
    -- The floorplan from the file.
    floorplan_id    INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- The number of the wall end in the file's order, from 1.
    wall_end_number INTEGER NOT NULL CONSTRAINT floorplan_file_wall_end_wall_end_number_limit CHECK (wall_end_number BETWEEN 1 AND 6000),
    -- The x of the wall end's place on the image.
    x_fraction      REAL NOT NULL,
    -- The y of the wall end's place on the image.
    y_fraction      REAL NOT NULL,
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The ends of a file's walls have the numbers of their order.
    PRIMARY KEY (floorplan_id, wall_end_number)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ a floorplan from the map of a vacuum

-- The facts about a floorplan whose image PadSpan drew from the map of a vacuum: which map it is, and which part of the map
-- the image shows. The floorplan has no placement of its own. The engine computes it from the placement of the map and from
-- this part, so the two can never disagree. When a person cuts or turns the image, only this part changes. A floorplan of a
-- map that nobody lined up has no placement yet, and no screen shows it in the house.
CREATE TABLE floorplan_vacuum_map (
    -- The floorplan.
    floorplan_id         INTEGER PRIMARY KEY,
    -- The type of that floorplan. Only a floorplan of this type can have a row here.
    floorplan_type       TEXT NOT NULL DEFAULT 'vacuum_map' CONSTRAINT floorplan_vacuum_map_floorplan_type_words CHECK (floorplan_type IN ('vacuum_map')),
    -- The map. It has one floorplan at most. The engine keeps the row of a map that the vacuum lost, so the floorplan keeps
    -- its place too.
    vacuum_map_id        INTEGER NOT NULL UNIQUE REFERENCES vacuum_map (id) ON DELETE RESTRICT,
    -- ---- the part of the map that the image shows, in meters on the map
    -- The x of the image's top left corner.
    map_origin_x_m       REAL NOT NULL,
    -- The y of that corner.
    map_origin_y_m       REAL NOT NULL,
    -- The width of the part.
    map_width_m          REAL NOT NULL CONSTRAINT floorplan_vacuum_map_map_width_m_limit CHECK (map_width_m > 0),
    -- The depth of the part.
    map_depth_m          REAL NOT NULL CONSTRAINT floorplan_vacuum_map_map_depth_m_limit CHECK (map_depth_m > 0),
    -- The rotation of the image on the map.
    map_rotation_degrees REAL NOT NULL DEFAULT 0,
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so only a floorplan from a vacuum's map has such a row.
    FOREIGN KEY (floorplan_id, floorplan_type) REFERENCES floorplan (id, floorplan_type) ON DELETE CASCADE
) STRICT;

-- ------------------------------------------------ what an AI read and asked

-- One session in which an AI reads floorplans and proposes something. The bridge asks the AI in Home Assistant, and the
-- engine creates the rows from the answers. The engine keeps the newest 10 sessions. When it deletes an older one, it keeps
-- only the suggestions that a person called wrong. The acts of a session are one group in the history of the configuration,
-- so a person can undo the whole session.
CREATE TABLE floorplan_ai_session (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the AI looks for. 'scale': a printed measure. 'line_up': the places of several floorplans of one floor.
    -- 'rooms': the outlines of the rooms, with their doors and windows. 'stairs_and_lights': stairs and light symbols.
    session_type        TEXT NOT NULL CONSTRAINT floorplan_ai_session_session_type_words CHECK (session_type IN ('scale', 'line_up', 'rooms', 'stairs_and_lights')),
    -- The first act of the session in the history of the configuration. An undo of its group undoes the whole session. NULL:
    -- a person accepted nothing yet, or the engine deleted the act because of its age.
    first_act_id        INTEGER REFERENCES configuration_act (id) ON DELETE SET NULL,
    -- 1: the session waits until a person measures a scale again. It is the scale of the floorplan in the session's newest
    -- read.
    waits_for_new_scale INTEGER NOT NULL DEFAULT 0 CHECK (waits_for_new_scale IN (0, 1)),
    -- The start of the session.
    start_ms            INTEGER NOT NULL,
    -- The end of the session. NULL: it is still open, and it waits for the AI or for a person.
    end_ms              INTEGER,
    -- Why it ended. 'finished': a person answered every suggestion. 'person': a person ended it before that. 'failed': the
    -- AI gave no answer that PadSpan can use. The history of the configuration says whether a person undid the session.
    end_reason          TEXT CONSTRAINT floorplan_ai_session_end_reason_words CHECK (end_reason IN ('finished', 'person', 'failed')),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a question.
    UNIQUE (id, session_type),
    -- A session that ended says why, and a running one has no reason.
    CONSTRAINT floorplan_ai_session_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No session ends before its start.
    CONSTRAINT floorplan_ai_session_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    -- Only an open session can wait for a new scale.
    CONSTRAINT floorplan_ai_session_wait_needs_open_session CHECK (waits_for_new_scale = 0 OR end_ms IS NULL)
) STRICT;

-- A question to a person in a session that lines up floorplans, with the answer. Such a session has 3 questions at most, and
-- its next step uses the answers. A session of another type asks nothing, because each of its suggestions is a question
-- already.
CREATE TABLE floorplan_ai_question (
    -- The session.
    floorplan_ai_session_id INTEGER NOT NULL,
    -- The type of that session. Only a session of this type asks questions.
    session_type            TEXT NOT NULL DEFAULT 'line_up' CONSTRAINT floorplan_ai_question_session_type_words CHECK (session_type IN ('line_up')),
    -- The number of the question in the session, from 1.
    question_number         INTEGER NOT NULL CONSTRAINT floorplan_ai_question_question_number_limit CHECK (question_number BETWEEN 1 AND 3),
    -- The floorplan that the question is about.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- What the question asks. 'printed_length': whether the AI read a printed length correctly. 'same_corners': where two
    -- corners of the house are on this floorplan and on another one.
    question_type           TEXT NOT NULL CONSTRAINT floorplan_ai_question_question_type_words CHECK (question_type IN ('printed_length', 'same_corners')),
    -- The other floorplan, for the type 'same_corners'. NULL: the question has the other type.
    other_floorplan_id      INTEGER REFERENCES floorplan (id) ON DELETE CASCADE,
    -- ---- what the AI read, for 'printed_length'
    -- The text on the image, as the AI read it. NULL: the question has the other type.
    printed_text            TEXT CONSTRAINT floorplan_ai_question_printed_text_limit CHECK (length(printed_text) >= 1),
    -- The length that the text says, by the AI.
    read_length_m           REAL CONSTRAINT floorplan_ai_question_read_length_m_limit CHECK (read_length_m > 0),
    -- ---- the person's answer
    -- 'right': the AI read the length correctly. 'other_length': the person typed another one. 'corners': the person gave
    -- the corners. 'skipped': the person gave no answer and goes on. NULL: the question waits for an answer.
    answer                  TEXT CONSTRAINT floorplan_ai_question_answer_words CHECK (answer IN ('right', 'other_length', 'corners', 'skipped')),
    -- The length that the person typed. NULL: another answer.
    typed_length_m          REAL CONSTRAINT floorplan_ai_question_typed_length_m_limit CHECK (typed_length_m BETWEEN 0.1 AND 200),
    -- 1: the two floorplans did not fit at the corners that the person gave, so the session asks for them again.
    corners_did_not_fit     INTEGER NOT NULL DEFAULT 0 CHECK (corners_did_not_fit IN (0, 1)),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The questions of a session have the numbers from 1.
    PRIMARY KEY (floorplan_ai_session_id, question_number),
    -- It includes the type, so only a session that lines up floorplans has questions.
    FOREIGN KEY (floorplan_ai_session_id, session_type) REFERENCES floorplan_ai_session (id, session_type) ON DELETE CASCADE,
    -- A question about the same corners names the other floorplan. A question about a printed length has the text and the
    -- length that the AI read.
    CONSTRAINT floorplan_ai_question_facts_fit_type
        CHECK ((other_floorplan_id IS NOT NULL) = (question_type = 'same_corners') AND (printed_text IS NOT NULL) = (question_type = 'printed_length')
               AND (printed_text IS NULL) = (read_length_m IS NULL)),
    -- Only a question about the same corners can have corners as its answer. A person can skip any question.
    CONSTRAINT floorplan_ai_question_answer_fits_type
        CHECK (answer IS NULL OR answer = 'skipped' OR (answer = 'corners') = (question_type = 'same_corners')),
    -- The answer 'other_length' always has a typed length, and no other answer has one.
    CONSTRAINT floorplan_ai_question_typed_length_needs_answer CHECK ((typed_length_m IS NOT NULL) = (ifnull(answer, '') = 'other_length')),
    -- Only corners that a person gave can fail to fit.
    CONSTRAINT floorplan_ai_question_fit_needs_corners CHECK (corners_did_not_fit = 0 OR ifnull(answer, '') = 'corners')
) STRICT, WITHOUT ROWID;
-- Finds the questions about a floorplan when the engine deletes it.
CREATE INDEX floorplan_ai_question_by_floorplan ON floorplan_ai_question (floorplan_id);

-- A point on an image that belongs to a question.
CREATE TABLE floorplan_ai_question_point (
    -- The session.
    floorplan_ai_session_id INTEGER NOT NULL,
    -- The question.
    question_number         INTEGER NOT NULL,
    -- The number of the point, from 1. For 'printed_length', 1 and 2 are the ends of the length, by the AI. For
    -- 'same_corners', 1 is the first corner on the question's floorplan, and 2 is that corner on the other one. 3 and 4 are
    -- the second corner.
    point_number            INTEGER NOT NULL CONSTRAINT floorplan_ai_question_point_point_number_limit CHECK (point_number BETWEEN 1 AND 4),
    -- The x of the point.
    x_fraction              REAL NOT NULL,
    -- The y of the point.
    y_fraction              REAL NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The points of a question have the numbers of their order.
    PRIMARY KEY (floorplan_ai_session_id, question_number, point_number),
    -- The point is a part of its question.
    FOREIGN KEY (floorplan_ai_session_id, question_number) REFERENCES floorplan_ai_question (floorplan_ai_session_id, question_number) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- One read of a floorplan by the AI. When the AI reads the same floorplan twice, a person can see where the AI is not sure.
-- The reads of a session also say which floorplans the session is about.
--
-- When a later session needs the same read of the same image by the same AI, the engine uses the answer here, and nobody
-- pays for it again. A session that stopped goes on only with the same AI.
CREATE TABLE floorplan_ai_read (
    -- The session.
    floorplan_ai_session_id INTEGER NOT NULL REFERENCES floorplan_ai_session (id) ON DELETE CASCADE,
    -- The number of the read in the session, from 1.
    read_number             INTEGER NOT NULL CONSTRAINT floorplan_ai_read_read_number_limit CHECK (read_number >= 1),
    -- The floorplan that the AI read.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The image that the AI saw. NULL: the engine deleted it, because a person cut, turned or replaced the image of the
    -- floorplan.
    floorplan_image_id      INTEGER REFERENCES floorplan_image (id) ON DELETE SET NULL,
    -- The AI Task entity of Home Assistant that read it: the one of the job 'ai_task', or the second one when the first gave
    -- no answer. NULL: the upgrade created the row, and the old file does not say which one it was.
    ai_task_entity_id       INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The start of the read.
    start_ms                INTEGER NOT NULL,
    -- The end of the read. NULL: it still runs. After a restart, the engine ends every read that ran.
    end_ms                  INTEGER,
    -- What the AI answered, in the form that PadSpan asks for. The engine creates the suggestions from it. When the read
    -- also failed, it is the part that the AI gave before that. NULL: the AI gave nothing.
    ai_answer               TEXT CHECK (ai_answer IS NULL OR json_valid(ai_answer)),
    -- The engine's estimate of what the read cost. NULL: the read still runs, or the AI did not say how much it read and
    -- wrote.
    estimated_cost_usd      REAL CONSTRAINT floorplan_ai_read_estimated_cost_usd_limit CHECK (estimated_cost_usd >= 0),
    -- Why the read failed, by the engine's word, such as 'timeout'. The screen says it. A later version adds words, so the
    -- list is open. NULL: the read did not fail, or it still runs.
    failure_code            TEXT CONSTRAINT floorplan_ai_read_failure_code_form CHECK (failure_code GLOB '[a-z]*' AND failure_code NOT GLOB '*[^a-z0-9_]*'),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The reads of a session have the numbers of their order.
    PRIMARY KEY (floorplan_ai_session_id, read_number),
    -- No read ends before its start.
    CONSTRAINT floorplan_ai_read_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    -- A read that ended has an answer, a failure, or both. A read that still runs has neither.
    CONSTRAINT floorplan_ai_read_end_has_answer_or_failure CHECK ((end_ms IS NULL) = (ai_answer IS NULL AND failure_code IS NULL))
) STRICT, WITHOUT ROWID;
-- Finds the reads of a floorplan when the engine deletes it, and the last session about it.
CREATE INDEX floorplan_ai_read_by_floorplan ON floorplan_ai_read (floorplan_id);
-- Finds an earlier read of the same image.
CREATE INDEX floorplan_ai_read_by_image ON floorplan_ai_read (floorplan_image_id) WHERE floorplan_image_id IS NOT NULL;

-- ------------------------------------------------ what a file or an AI proposes for the house

-- A suggestion: one thing that a file or an AI proposes for the house, with a person's answer. The screen shows it as a
-- numbered marker, an outline, a line or a plain box on the image. It changes nothing in the house until a person accepts
-- it. The engine then creates or updates the thing in the house, and the suggestion references it.
--
-- The suggestions of a file stay as long as the floorplan. When a person corrects the floorplan, the engine compares the
-- outline of a room in the file with the room of the house. The suggestions of an AI go with their session, except the ones
-- that a person called wrong. A later session then does not propose the same type at that place again. When a person
-- replaces the image of a floorplan, the engine deletes its suggestions, because their places are on the old image. After a
-- cut or a turn of the image, the engine updates these places.
--
-- The ends of a length, of a door and of a window, and the corners of a room, are in `floorplan_suggestion_point`. A
-- proposed placement is in `floorplan_suggestion_placement`.
CREATE TABLE floorplan_suggestion (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floorplan that the suggestion is about.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- What proposes it: the file of the floorplan (`floorplan_file`), or an AI.
    source_type             TEXT NOT NULL CONSTRAINT floorplan_suggestion_source_type_words CHECK (source_type IN ('file', 'ai')),
    -- The session of the AI. NULL: a file proposes it, or the engine deleted the session and a person called the suggestion
    -- wrong.
    floorplan_ai_session_id INTEGER REFERENCES floorplan_ai_session (id) ON DELETE SET NULL,
    -- The number of the suggestion in its session or in its file, from 1, as its marker shows it.
    suggestion_number       INTEGER NOT NULL CONSTRAINT floorplan_suggestion_suggestion_number_limit CHECK (suggestion_number >= 1),
    -- What the source proposes. 'known_length': a known length. 'placement': a new placement for the floorplan. 'floor':
    -- another floor for it. 'room': an outline. 'door', 'window' and 'stairs': one of these. 'railing': the railing beside
    -- stairs. 'light': the type of a light. 'furniture': a piece of furniture from a room scan. A file proposes only rooms,
    -- 60 at most, and furniture.
    suggestion_type         TEXT NOT NULL CONSTRAINT floorplan_suggestion_suggestion_type_words CHECK (suggestion_type IN ('known_length', 'placement', 'floor', 'room', 'door',
                                     'window', 'stairs', 'railing', 'light', 'furniture')),
    -- How many reads of the session found it. For the rooms, the AI reads a floorplan two times or more, and the screen
    -- selects in advance only what two reads found. NULL: a file proposes it.
    found_in_read_count     INTEGER CONSTRAINT floorplan_suggestion_found_in_read_count_limit CHECK (found_in_read_count >= 1),
    -- ---- the place of the marker on the image
    -- The x of the place. NULL: the suggestion is about the whole floorplan.
    x_fraction              REAL,
    -- The y of the place.
    y_fraction              REAL,
    -- The rotation on the image, for stairs and for furniture. NULL: another type.
    rotation_degrees        REAL,
    -- ---- what the source proposes
    -- The name of a room or of a piece of furniture, as the image prints it or as the file gives it. NULL: there is none, or
    -- another type.
    source_name             TEXT CONSTRAINT floorplan_suggestion_source_name_limit CHECK (length(source_name) >= 1),
    -- The width, for stairs and for furniture. NULL: another type.
    width_m                 REAL CONSTRAINT floorplan_suggestion_width_m_limit CHECK (width_m > 0),
    -- The depth, for stairs and for furniture. NULL: another type.
    depth_m                 REAL CONSTRAINT floorplan_suggestion_depth_m_limit CHECK (depth_m > 0),
    -- The height of a piece of furniture, or of the walls of a room, which a room scan gives. When a person accepts the room
    -- and the room of the house has no top of its own, the engine sets `room.top_z_m` from this height. NULL: the source
    -- gives none, or another type.
    height_m                REAL CONSTRAINT floorplan_suggestion_height_m_limit CHECK (height_m > 0),
    -- The type of the object, for a light and for furniture, as in `house_object.form_type`. NULL: another type of
    -- suggestion.
    form_type               TEXT CONSTRAINT floorplan_suggestion_form_type_form CHECK (form_type GLOB '[a-z]*' AND form_type NOT GLOB '*[^a-z0-9_]*'),
    -- The length that the image prints, for a known length. NULL: another type.
    length_m                REAL CONSTRAINT floorplan_suggestion_length_m_limit CHECK (length_m > 0),
    -- The type of the door, as in `building_element_door`. NULL: the image does not show it, or another type of suggestion.
    door_type               TEXT CONSTRAINT floorplan_suggestion_door_type_words CHECK (door_type IN ('hinged', 'double', 'sliding', 'barn', 'pocket', 'bifold', 'overhead', 'rollup', 'tiltup', 'gate')),
    -- The sides of the stairs that have a railing. NULL: the AI did not say which, or another type.
    railing_sides           TEXT CONSTRAINT floorplan_suggestion_railing_sides_words CHECK (railing_sides IN ('left', 'right', 'both')),
    -- The shape of the stairs, by the client's word, such as `straight`. A later version adds words, so the list is open.
    -- NULL: another type.
    stairs_shape            TEXT CONSTRAINT floorplan_suggestion_stairs_shape_form CHECK (stairs_shape GLOB '[a-z]*' AND stairs_shape NOT GLOB '*[^a-z0-9_]*'),
    -- Whether the stairs go up or down from this floor. NULL: the image does not show it, or another type.
    stairs_direction        TEXT CONSTRAINT floorplan_suggestion_stairs_direction_words CHECK (stairs_direction IN ('up', 'down')),
    -- The hash of what the AI saw: the image, its placement and the thing in the house, such as the outline of a room. When
    -- a person accepts the suggestion and the hash is different now, the engine saves nothing, and the screen says so. NULL:
    -- a file proposes it.
    seen_sha256             TEXT CONSTRAINT floorplan_suggestion_seen_sha256_form CHECK (length(seen_sha256) = 64 AND seen_sha256 NOT GLOB '*[^0-9a-f]*'),
    -- ---- the thing in the house that the suggestion is about, or that the engine created when a person accepted it
    -- The floor, for a suggestion of the type 'floor'. NULL: another type.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room, for the outline of a room. NULL: the house does not have this room yet, or another type. For a room of a
    -- file, nobody assigned one yet, and the engine computes at each read which room the shape fits.
    room_id                 INTEGER REFERENCES room (id) ON DELETE SET NULL,
    -- The door or the window. NULL: the house does not have it yet, or another type.
    building_element_id     INTEGER REFERENCES building_element (id) ON DELETE SET NULL,
    -- For a railing, the suggestion of the stairs beside it. When a person called the stairs wrong, the railing needs no
    -- answer. NULL: the stairs were already in the house, or the engine deleted that suggestion, or another type.
    stairs_suggestion_id    INTEGER REFERENCES floorplan_suggestion (id) ON DELETE SET NULL,
    -- The object in the house: the stairs, for stairs and for a railing, the light whose type the suggestion corrects, or
    -- the piece of furniture that the person kept. NULL: none is there yet, or another type.
    house_object_id         INTEGER REFERENCES house_object (id) ON DELETE SET NULL,
    -- ---- the person's answer
    -- 'new': the person accepted it as a new thing. The viewer then shows that thing, and no longer the suggestion.
    -- 'change': the person accepted it for a thing that exists. 'right': the thing in the house is already right. 'wrong':
    -- the suggestion is wrong. 'later': the person decides later. 'no_room': the printed space is not a room. NULL: no
    -- answer yet.
    answer                  TEXT CONSTRAINT floorplan_suggestion_answer_words CHECK (answer IN ('new', 'change', 'right', 'wrong', 'later', 'no_room')),
    -- Why it is wrong, as the person said it. The list of the wrong suggestions shows it. For a thing: it is somewhere else
    -- ('wrong_place'), nothing is there, it is already in the house, or it has another type. For the placement of a
    -- floorplan: the AI matched corners that are not the same ('wrong_match'), or the scale or the floor is wrong.
    -- 'cannot_tell': the person does not know. NULL: another answer, or the person gave no reason.
    wrong_reason            TEXT CONSTRAINT floorplan_suggestion_wrong_reason_words CHECK (wrong_reason IN ('wrong_place', 'nothing_there', 'already_there', 'wrong_type',
                                     'wrong_match', 'wrong_scale', 'wrong_floor', 'cannot_tell')),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A screen names a suggestion by its number in the session.
    UNIQUE (floorplan_ai_session_id, suggestion_number),
    -- A suggestion has both the x and the y of its marker, or neither.
    CONSTRAINT floorplan_suggestion_place_complete CHECK ((x_fraction IS NULL) = (y_fraction IS NULL)),
    -- Only a suggestion about the whole floorplan has no marker on the image.
    CONSTRAINT floorplan_suggestion_marker_fits_type CHECK ((x_fraction IS NULL) = (suggestion_type IN ('placement', 'floor'))),
    -- The engine keeps a suggestion of an AI longer than its session only when a person called it wrong, so that no later
    -- session proposes it again.
    CONSTRAINT floorplan_suggestion_without_session_is_wrong
        CHECK (source_type = 'file' OR floorplan_ai_session_id IS NOT NULL OR ifnull(answer, '') = 'wrong'),
    -- Only an AI has sessions and reads, and only its suggestions have a hash of what it saw.
    CONSTRAINT floorplan_suggestion_facts_fit_source
        CHECK ((source_type = 'ai') = (found_in_read_count IS NOT NULL) AND (source_type = 'ai') = (seen_sha256 IS NOT NULL)
               AND (source_type = 'ai' OR floorplan_ai_session_id IS NULL)),
    -- A file proposes only rooms and furniture, and only a file proposes furniture.
    CONSTRAINT floorplan_suggestion_type_fits_source
        CHECK ((source_type <> 'file' OR suggestion_type IN ('room', 'furniture')) AND (suggestion_type <> 'furniture' OR source_type = 'file')),
    -- Each reference belongs to its own type of suggestion, such as a room to a proposed room.
    CONSTRAINT floorplan_suggestion_reference_fits_type
        CHECK ((floor_id IS NOT NULL) = (suggestion_type = 'floor') AND (room_id IS NULL OR suggestion_type = 'room')
               AND (house_object_id IS NULL OR suggestion_type IN ('stairs', 'railing', 'light', 'furniture'))
               AND (stairs_suggestion_id IS NULL OR suggestion_type = 'railing')
               AND (building_element_id IS NULL OR suggestion_type IN ('door', 'window'))),
    -- Each proposed fact belongs to its own type of suggestion, such as a length to a known length.
    CONSTRAINT floorplan_suggestion_proposal_fits_type
        CHECK ((length_m IS NOT NULL) = (suggestion_type = 'known_length') AND (source_name IS NULL OR suggestion_type IN ('room', 'furniture'))
               AND (door_type IS NULL OR suggestion_type = 'door') AND (railing_sides IS NULL OR suggestion_type = 'railing')
               AND (form_type IS NOT NULL) = (suggestion_type IN ('light', 'furniture'))
               AND (stairs_shape IS NOT NULL) = (suggestion_type = 'stairs') AND (stairs_direction IS NULL OR suggestion_type = 'stairs')
               AND (height_m IS NULL OR suggestion_type IN ('room', 'furniture'))),
    -- Stairs and furniture have a size and a rotation, and no other suggestion has them.
    CONSTRAINT floorplan_suggestion_size_fits_type
        CHECK ((width_m IS NOT NULL) = (suggestion_type IN ('stairs', 'furniture')) AND (width_m IS NULL) = (depth_m IS NULL)
               AND (width_m IS NULL) = (rotation_degrees IS NULL)),
    -- Only a proposed room can be a space that is not a room.
    CONSTRAINT floorplan_suggestion_no_room_needs_room CHECK (answer IS NOT 'no_room' OR suggestion_type = 'room'),
    -- Only a wrong suggestion has a reason.
    CONSTRAINT floorplan_suggestion_reason_needs_wrong CHECK (wrong_reason IS NULL OR ifnull(answer, '') = 'wrong'),
    -- The parent key of the points and of a proposed placement.
    UNIQUE (id, suggestion_type)
) STRICT;
-- The suggestions of a file have the numbers of their order in it.
CREATE UNIQUE INDEX floorplan_suggestion_of_file ON floorplan_suggestion (floorplan_id, suggestion_number) WHERE source_type = 'file';
-- Finds the suggestions of a floorplan when the engine deletes it, and the ones that a person called wrong.
CREATE INDEX floorplan_suggestion_by_floorplan ON floorplan_suggestion (floorplan_id);

-- A point of a suggestion on the image: an end of a known length, of a door or of a window, or a corner of a room.
CREATE TABLE floorplan_suggestion_point (
    -- The suggestion.
    floorplan_suggestion_id INTEGER NOT NULL,
    -- The type of that suggestion. Only a suggestion of these types can have points.
    suggestion_type         TEXT NOT NULL CONSTRAINT floorplan_suggestion_point_suggestion_type_words CHECK (suggestion_type IN ('known_length', 'room', 'door', 'window')),
    -- The position of the point in the line or in the outline, from 0.
    line_position           INTEGER NOT NULL CONSTRAINT floorplan_suggestion_point_line_position_limit CHECK (line_position >= 0),
    -- The x of the point.
    x_fraction              REAL NOT NULL,
    -- The y of the point.
    y_fraction              REAL NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A suggestion has one point at each position.
    PRIMARY KEY (floorplan_suggestion_id, line_position),
    -- It includes the type, so a suggestion with one place has no points.
    FOREIGN KEY (floorplan_suggestion_id, suggestion_type) REFERENCES floorplan_suggestion (id, suggestion_type) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- The placement that a suggestion of the type 'placement' proposes for its floorplan. The columns are the ones of
-- `floorplan`.
CREATE TABLE floorplan_suggestion_placement (
    -- The suggestion.
    floorplan_suggestion_id INTEGER PRIMARY KEY,
    -- The type of that suggestion. Only a suggestion of this type can have a row here.
    suggestion_type         TEXT NOT NULL DEFAULT 'placement' CONSTRAINT floorplan_suggestion_placement_suggestion_type_words CHECK (suggestion_type IN ('placement')),
    -- The x of the place in the house of the image's top left corner.
    placed_origin_x_m       REAL NOT NULL,
    -- The y of that place.
    placed_origin_y_m       REAL NOT NULL,
    -- The width.
    placed_width_m          REAL NOT NULL CONSTRAINT floorplan_suggestion_placement_placed_width_m_limit CHECK (placed_width_m > 0),
    -- The depth.
    placed_depth_m          REAL NOT NULL CONSTRAINT floorplan_suggestion_placement_placed_depth_m_limit CHECK (placed_depth_m > 0),
    -- The rotation.
    placed_rotation_degrees REAL NOT NULL,
    -- The shear.
    placed_shear_degrees    REAL NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so only a proposed placement has such a row.
    FOREIGN KEY (floorplan_suggestion_id, suggestion_type) REFERENCES floorplan_suggestion (id, suggestion_type) ON DELETE CASCADE
) STRICT;

-- ====================================================================== 4. The building elements

-- A building element: a built wall, a door, a window, a doorway or an open edge. It is an upright surface in the house: its
-- line as seen from above, from its bottom to its top. For example, a window starts at its sill and not at the floor. This
-- table holds the facts that all types have, and the one fact that only an open edge has: its railing. The entities of a
-- door or a window are in `building_element_entity`. The facts that only a door has are in `building_element_door`. The
-- solver computes a weaker signal when the straight line from the device to the scanner goes through a building element, and
-- not when that line passes above or below it. A wall of a room is not a building element: it is a side of the room's
-- outline, and its loss is in `room_corner`. A built wall stands somewhere else, such as in the middle of a room or outside
-- of all rooms. An open edge says that a part of a room's side has no wall. A built wall has no color, and the viewer draws
-- it in the color of its material.
--
-- No column references the wall that contains a door, because the two ends of the door already say it. A door, a window, a
-- doorway or an open edge on the line of a wall is a gap in that wall. The solver uses the loss of the opening there, and
-- the loss of the wall when nobody gave the opening a loss or a material. When two elements of one type are at the same
-- place, it uses only the one with the lower `id`.
--
-- When a person moves a room, the engine also moves each door, window, doorway and open edge on a side of the room, even
-- when the next room shares that side.
CREATE TABLE building_element (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the element belongs to.
    floor_id                INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name that a person gave the building element. NULL: a person gave none.
    name                    TEXT CONSTRAINT building_element_name_limit CHECK (length(name) >= 1),
    -- How the building element was created. 'drawn': a person drew it, or accepted it from a file or a proposal. 'import':
    -- it came with an imported house, and the next import of a house replaces it.
    creation_method         TEXT NOT NULL DEFAULT 'drawn' CONSTRAINT building_element_creation_method_words CHECK (creation_method IN ('drawn', 'import')),
    -- ---- what the building element is
    -- What it is. A doorway is an opening without a door.
    building_element_type   TEXT NOT NULL CONSTRAINT building_element_building_element_type_words CHECK (building_element_type IN ('built_wall', 'door', 'window', 'doorway', 'open_edge')),
    -- The material, by PadSpan's word, such as `drywall`. It gives the element its usual loss, and a later version can add
    -- words. A metal door or window does not weaken a signal while its sensor says that it is open. When a person types a
    -- text of their own, it goes into the name. NULL: the material is not known, or there is nothing, as at an open edge.
    material                TEXT CONSTRAINT building_element_material_form CHECK (material GLOB '[a-z]*' AND material NOT GLOB '*[^a-z0-9_]*'),
    -- How much weaker a signal is after it went through the building element, when a person typed a value. NULL: nobody did,
    -- and the usual loss of the material counts. With no material, a built wall has the usual loss of an unknown one. A
    -- door, a window or a doorway then counts as the wall around it, as if the opening was not there. An open edge has no
    -- loss.
    attenuation_db          REAL CONSTRAINT building_element_attenuation_db_limit CHECK (attenuation_db BETWEEN 0 AND 30),
    -- The railing on an open edge. NULL: nobody said whether it has one, or the element has another type.
    railing_type            TEXT CONSTRAINT building_element_railing_type_words CHECK (railing_type IN ('glass', 'none')),
    -- ---- the bottom and the top
    -- The z of the bottom, for a window's sill or for a built wall that does not start at the floor. NULL: the surface of
    -- the floor there.
    bottom_z_m              REAL CONSTRAINT building_element_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 600),
    -- 1: nobody gave the height of the window's sill, and the engine took the usual one.
    bottom_z_is_provisional INTEGER NOT NULL DEFAULT 0 CHECK (bottom_z_is_provisional IN (0, 1)),
    -- The z of the top. Every door, window and doorway has one. NULL: a built wall that goes up to the ceiling, or an open
    -- edge.
    top_z_m                 REAL CONSTRAINT building_element_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- 1: nobody gave the height of the opening, and the engine took the usual one.
    top_z_is_provisional    INTEGER NOT NULL DEFAULT 0 CHECK (top_z_is_provisional IN (0, 1)),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- There is nothing at an open edge, so it has no material, and no person types a loss for it.
    CONSTRAINT building_element_open_edge_is_empty CHECK (building_element_type <> 'open_edge' OR (material IS NULL AND attenuation_db IS NULL)),
    -- Only an open edge has a railing.
    CONSTRAINT building_element_railing_needs_open_edge CHECK (railing_type IS NULL OR building_element_type = 'open_edge'),
    -- A window has a sill. Where nobody gave its height, the engine took the usual one.
    CONSTRAINT building_element_window_has_bottom CHECK (building_element_type <> 'window' OR bottom_z_m IS NOT NULL),
    -- A door, a doorway and an open edge start at the floor.
    CONSTRAINT building_element_bottom_needs_wall_or_window CHECK (bottom_z_m IS NULL OR building_element_type IN ('built_wall', 'window')),
    -- A door, a window and a doorway end below the ceiling, so each one has a top.
    CONSTRAINT building_element_opening_has_top CHECK (building_element_type IN ('built_wall', 'open_edge') OR top_z_m IS NOT NULL),
    -- There is nothing at an open edge, so it has no top.
    CONSTRAINT building_element_open_edge_has_no_top CHECK (building_element_type <> 'open_edge' OR top_z_m IS NULL),
    -- The top is above the bottom.
    CONSTRAINT building_element_top_above_bottom CHECK (bottom_z_m IS NULL OR top_z_m IS NULL OR top_z_m > bottom_z_m),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT building_element_provisional_needs_z
        CHECK ((bottom_z_is_provisional = 0 OR bottom_z_m IS NOT NULL) AND (top_z_is_provisional = 0 OR top_z_m IS NOT NULL)),
    -- The parent key of the points, of the entities and of the facts of a door.
    UNIQUE (id, building_element_type)
) STRICT;

-- One point of a building element's line. A built wall has 2 to 1000 points. All other building elements have only their two
-- ends. All points share the bottom and the top in `building_element`.
CREATE TABLE building_element_point (
    -- The key of the row.
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The building element that the point belongs to.
    building_element_id   INTEGER NOT NULL,
    -- The type of that building element. It is updated with the building element, so a built wall with three points never
    -- becomes a door.
    building_element_type TEXT NOT NULL,
    -- The position of the point along the line, from 0.
    line_position         INTEGER NOT NULL CONSTRAINT building_element_point_line_position_limit CHECK (line_position BETWEEN 0 AND 999),
    -- The x of the point's place in the house.
    x_m                   REAL NOT NULL,
    -- The y of the point's place in the house.
    y_m                   REAL NOT NULL,
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the type too, and it follows a change of the type.
    FOREIGN KEY (building_element_id, building_element_type) REFERENCES building_element (id, building_element_type) ON DELETE CASCADE ON UPDATE CASCADE,
    -- Only a built wall can have more points than its two ends.
    CONSTRAINT building_element_point_opening_has_two_ends CHECK (building_element_type = 'built_wall' OR line_position <= 1)
) STRICT;
-- The points of a building element, in their order. No two points have one position.
CREATE UNIQUE INDEX building_element_point_by_element ON building_element_point (building_element_id, line_position);

-- The facts that only a door has: its style, and how it opens. A door without a row has none of these facts.
-- When a column of the style is NULL, the viewer guesses that fact. Before a door becomes another type of element, the
-- engine deletes the row.
--
-- 'In' is the side of the door that has an indoor room. When both sides have one, or neither side has one, 'in' is the right
-- side of the line, as seen from above and from its first point to its second one. 'Left' and 'right' are from the view of a
-- person who is on the other side and looks in.
CREATE TABLE building_element_door (
    -- The door.
    building_element_id   INTEGER PRIMARY KEY,
    -- The type of that building element. The one value refuses a row for a building element of another type.
    building_element_type TEXT NOT NULL DEFAULT 'door' CONSTRAINT building_element_door_building_element_type_words CHECK (building_element_type IN ('door')),
    -- ---- the style, which the viewer draws. NULL in a column: the viewer guesses that fact.
    -- What type of door it is.
    door_type             TEXT CONSTRAINT building_element_door_door_type_words CHECK (door_type IN ('hinged', 'double', 'sliding', 'barn', 'pocket', 'bifold', 'overhead', 'rollup', 'tiltup', 'gate')),
    -- The side of the door that has the hinges.
    hinge_side            TEXT CONSTRAINT building_element_door_hinge_side_words CHECK (hinge_side IN ('left', 'right')),
    -- The way that the door swings.
    swing_direction       TEXT CONSTRAINT building_element_door_swing_direction_words CHECK (swing_direction IN ('in', 'out')),
    -- The way that a sliding or folding door moves.
    slide_direction       TEXT CONSTRAINT building_element_door_slide_direction_words CHECK (slide_direction IN ('left', 'right', 'both')),
    -- The face of the wall that a barn door runs on.
    facing_direction      TEXT CONSTRAINT building_element_door_facing_direction_words CHECK (facing_direction IN ('in', 'out')),
    -- The count of panels: 2 to 4 for a folding door, and 1 or 2 for a gate.
    panel_count           INTEGER CONSTRAINT building_element_door_panel_count_limit CHECK (panel_count BETWEEN 1 AND 4),
    -- 1: the door has glass.
    glazed                INTEGER CHECK (glazed IN (0, 1)),
    -- The color of the door.
    color                 TEXT CONSTRAINT building_element_door_color_form CHECK (color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- How the viewer shows a door with no entity for its state.
    shown_state           TEXT CONSTRAINT building_element_door_shown_state_words CHECK (shown_state IN ('open', 'ajar', 'closed')),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so only a door has such a row.
    FOREIGN KEY (building_element_id, building_element_type) REFERENCES building_element (id, building_element_type) ON DELETE CASCADE
) STRICT;

-- A Home Assistant entity that does a job at a door or a window, such as its contact sensor, its opener or its lock. When a
-- door becomes a window, or a window becomes a door, its entities stay. Before it becomes another type of element, the
-- engine deletes these rows.
CREATE TABLE building_element_entity (
    -- The door or the window.
    building_element_id   INTEGER NOT NULL,
    -- The type of that building element. It is updated with the building element. The two values refuse a row for a building
    -- element of another type.
    building_element_type TEXT NOT NULL CONSTRAINT building_element_entity_building_element_type_words CHECK (building_element_type IN ('door', 'window')),
    -- The job. 'state': the entity says whether the door or the window is open, such as a contact sensor or a cover. The
    -- solver and the viewer both follow it. 'opener': the entity opens it, such as the cover of a garage door. The room's
    -- controls treat it as an opener, as they do an entity with `entity.is_opener`. 'lock': the entity locks it.
    element_job           TEXT NOT NULL CONSTRAINT building_element_entity_element_job_words CHECK (element_job IN ('state', 'opener', 'lock')),
    -- The entity.
    entity_id             INTEGER NOT NULL REFERENCES entity (id) ON DELETE RESTRICT,
    -- 1: the entity reads the other way round, so its state for open means that the door or the window is closed.
    state_inverted        INTEGER NOT NULL DEFAULT 0 CHECK (state_inverted IN (0, 1)),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A door or a window has one entity for each job.
    PRIMARY KEY (building_element_id, element_job),
    -- Only the entity that gives the state can read the other way round.
    CONSTRAINT building_element_entity_inverted_needs_state CHECK (state_inverted = 0 OR element_job = 'state'),
    -- It includes the type and follows its change, so only a door or a window has entities.
    FOREIGN KEY (building_element_id, building_element_type) REFERENCES building_element (id, building_element_type) ON DELETE CASCADE ON UPDATE CASCADE
) STRICT, WITHOUT ROWID;

-- ====================================================================== 5. The devices

-- One thing that sends Bluetooth advertisements, or that Home Assistant tracks, and that the engine lists and places. An
-- address that the engine only heard, and lists as nothing, is a row of `identifier_address` with no device. The row holds
-- what the device is and what a person set. When a person put the device somewhere, such as a tag on a shelf, that place is
-- in its object (`house_object`), and the device is then a beacon. Where the solver found the device is in
-- `history_device_location`, up to its newest location. When a scanner heard it last is in its addresses.
--
-- When two rows are one device, a person merges them and chooses the row that the engine keeps. The kept device gets the
-- identifiers of the other one, and each fact and each row of a person's work that it lacks. The other row stays as a
-- merged device: it references the kept one, and it holds nothing that a person set. Its history, its captures and its
-- ended stays keep it, because they were measured under it. So an undo has nothing to separate. A reader of a device's
-- history takes the rows of the device and of each one that was merged into it. Where two of them have a row at one time,
-- the row of the kept device counts. Part 4.5.3 of `docs/04_DATABASE.md` gives the steps.
--
-- The engine deletes a device by its own code, because most rows that reference the device refuse the delete. It has two
-- such acts:
--   - The retention deletes a device that is not known (`device_known`), with its history. Its code names no table that
--     holds a person's work, so a mistake in that view gives an error, and no work is deleted. It deletes a merged device
--     when the act of the merge is older than the limit of the acts and no row references the device any more.
--   - A person deletes a device. The screen lists what the engine will delete, and the engine creates a snapshot.
--     Then the engine deletes the notification rule, the Identity Resolving Keys, the presence automations, the object, the
--     history, the line in the list of the director and the choice for the Locate screen. It deletes the calibration points
--     that the engine measured from the device as a stationary beacon. It also deletes each device that was merged into this
--     one.
-- Each of the two refuses the device of a running stay and the tag of a vacuum in use, until a person ends the stay or takes
-- the tag off. Each one clears the device and its proof in the addresses, and keeps the addresses with their signal. The
-- engine keeps the other calibration points with their sender. It keeps the ended stays of the device's guests and the
-- captures with no device.
CREATE TABLE device (
    -- The key of the row.
    id                                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that the engine kept when a person merged the two. It is never a merged device itself: at a merge of the
    -- kept device into a third one, the engine updates this column to the third one. NULL: the device was not merged.
    merged_into                                INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- ---- what the device is called
    -- The name that a person gave. NULL: a person gave none, and the screens show the name that the device sends.
    name                                       TEXT CONSTRAINT device_name_limit CHECK (length(name) >= 1),
    -- The type of the device, as one word in lower case, such as `phone`. The engine computes it from what the device
    -- sends, so the list is open. The row holds it, because a device does not always send the same content, and the newest
    -- content does not always give the type. A new version of the engine computes it again when it hears the device. The tag
    -- on a vacuum keeps its own type, such as `itag`, because the engine computes its signal strength at 1m from it.
    -- `vacuum.tag_device_id` says which device is a tag. NULL: not known.
    device_type                                TEXT CONSTRAINT device_device_type_form CHECK (device_type GLOB '[a-z]*' AND device_type NOT GLOB '*[^a-z0-9_]*'),
    -- The manufacturer of the device, as the engine computes it from what the device sends. The row holds it and the model
    -- for the same reason as the type. NULL: the engine does not know it.
    manufacturer                               TEXT CONSTRAINT device_manufacturer_limit CHECK (length(manufacturer) >= 1),
    -- The model of the device, as the engine computes it. NULL: the engine does not know it.
    model                                      TEXT CONSTRAINT device_model_limit CHECK (length(model) >= 1),
    -- ---- the marks that a person or a rule set
    -- 'followed': a person follows the device, and the engine never discards its reports as those of a background device.
    -- 'ignored': a person told the engine to ignore the device. The engine discards each advertisement of each identifier of
    -- the device before it stores anything. At this choice, the engine clears the device's place and deletes its calibration
    -- points. NULL: a person chose neither.
    tracking_choice                            TEXT CONSTRAINT device_tracking_choice_words CHECK (tracking_choice IN ('followed', 'ignored')),
    -- 1: a person said that the device never moves. When its object has a place, every screen and every rule uses that
    -- place, and the engine can measure calibration points from it. The solver computes a location for a stationary device
    -- too, but only to show its own error: how far the locations are from the place, and how much they move although the
    -- device does not. The history screen compares all other devices with that error.
    stationary                                 INTEGER NOT NULL DEFAULT 0 CHECK (stationary IN (0, 1)),
    -- 1: a person marked the device as a guest tag, which a guest carries in a stay (`guest_stay`). The engine computes the
    -- type of the tag, such as an iBeacon, from the device's identifiers.
    guest_tag                                  INTEGER NOT NULL DEFAULT 0 CHECK (guest_tag IN (0, 1)),
    -- 0: a person said that the lights of the rooms do not follow the device (`light_room_rule`). They never follow a guest
    -- tag, and this column does not change that.
    switches_room_lights                       INTEGER NOT NULL DEFAULT 1 CHECK (switches_room_lights IN (0, 1)),
    -- 1: a person took the beacon out of its group in the report that compares the signal strength of the beacons. The
    -- report changes no place.
    alone_in_beacon_report                     INTEGER NOT NULL DEFAULT 0 CHECK (alone_in_beacon_report IN (0, 1)),
    -- ---- the signal strength
    -- The signal strength of the device at 1m, as a person set it. At the same spot, scanners hear a strong tag better than
    -- a weak one, so the solver needs this value. NULL: a person set none. The solver then uses the value that the device
    -- states about itself. When the device states none, the solver uses the usual value in this house, with an offset for
    -- the type of the device, which is a setting.
    rssi_at_1m_dbm                             REAL CONSTRAINT device_rssi_at_1m_dbm_limit CHECK (rssi_at_1m_dbm BETWEEN -100 AND -20),
    -- ---- whose the device is
    -- The person who carries the device, such as a phone, a watch or the tag on their keys. A device has one person at most,
    -- because a device that two persons share says of neither where they are. NULL: a person assigned none. The engine then
    -- takes the person of Home Assistant whose list of trackers has an entity of the device.
    person_id                                  INTEGER REFERENCES person (id) ON DELETE SET NULL,
    -- ---- where the device belongs
    -- The room in which the device belongs, from the action `padspan_ha.set_room_tag_map`, such as the hall for the keys. It
    -- is not the place of the device. The engine compares it with the room in which it hears the device, and a screen lists
    -- each device that is not in its room. A stationary device with a place belongs at that place. So the engine keeps this
    -- column NULL there, and it checks that when it saves the device or its object. When the action's data names an entity
    -- that represents no device yet, the engine creates a device with that entity in `identifier_entity`. NULL: nobody said
    -- where the device belongs, or its place says it.
    expected_room_id                           INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The time at which a person cleared the last room of the device. A screen then shows no last room and no last place
    -- from before that time, and the history keeps both. NULL: nobody cleared it.
    last_room_cleared_ms                       INTEGER,
    -- ---- the address rotation rule: a device such as a phone changes its Bluetooth address, and the engine
    -- ---- follows a known device from one address to the next. The addresses that the rule guessed are the device's
    -- ---- rows of `identifier_address_guess` with the guess_rule 'address_rotation'.
    -- The time before which the rule asks no new question about the device. NULL: the rule can ask.
    address_rotation_questions_paused_until_ms INTEGER,
    -- 1: a person dismissed the notice that an Identity Resolving Key ends the guesses for a phone. The screen shows the
    -- notice after 3 new addresses: the device's guesses, its refusals and its open question.
    identity_resolving_key_notice_dismissed    INTEGER NOT NULL DEFAULT 0 CHECK (identity_resolving_key_notice_dismissed IN (0, 1)),
    created_ms                                 INTEGER NOT NULL,
    created_by                                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                                 INTEGER NOT NULL,
    updated_by                                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- No device is merged into itself.
    CONSTRAINT device_merged_into_another_one CHECK (merged_into <> id),
    -- What a person set belongs to the kept device, so the merged row holds none of it.
    CONSTRAINT device_merged_holds_no_choice
        CHECK (merged_into IS NULL
               OR (name IS NULL AND tracking_choice IS NULL AND stationary = 0 AND guest_tag = 0 AND switches_room_lights = 1
                   AND alone_in_beacon_report = 0 AND rssi_at_1m_dbm IS NULL AND person_id IS NULL
                   AND expected_room_id IS NULL AND last_room_cleared_ms IS NULL AND identity_resolving_key_notice_dismissed = 0)),
    -- The parent key of a stay that runs.
    UNIQUE (id, guest_tag),
    -- A device that belongs to a person can move, and it cannot be a guest tag.
    CONSTRAINT device_of_a_person_can_move CHECK (person_id IS NULL OR (stationary = 0 AND guest_tag = 0))
) STRICT;
-- The devices of a person, for the person's place and for the delete of the person.
CREATE INDEX device_by_person ON device (person_id) WHERE person_id IS NOT NULL;
-- The devices that were merged into a device, for each reader of its history.
CREATE INDEX device_by_kept_device ON device (merged_into) WHERE merged_into IS NOT NULL;

-- The devices with which a person or a rule of the engine did something. Such a device has a fact in its own row, or a row
-- of another table references it and refuses its delete. The engine keeps these devices and their history. All other devices
-- are strangers, and the engine deletes them after some time. When the last such fact is cleared or deleted, for example by
-- an undo, the device is no longer known. A device into which another one was merged is known. The merged device is not
-- known, and no screen lists it. A cleared last room (`last_room_cleared_ms`) alone does not make a device known. The device
-- of a scanner is not known by that alone, because no list shows it. A test compares this list with the foreign keys.
CREATE VIEW device_known AS
SELECT id FROM device
WHERE merged_into IS NULL AND (name IS NOT NULL OR tracking_choice IS NOT NULL OR stationary = 1 OR guest_tag = 1 OR switches_room_lights = 0
   OR alone_in_beacon_report = 1 OR rssi_at_1m_dbm IS NOT NULL OR expected_room_id IS NOT NULL
   OR identity_resolving_key_notice_dismissed = 1 OR person_id IS NOT NULL
   OR id IN (SELECT device_id FROM device_notification_rule UNION ALL SELECT device_id FROM identifier_identity_resolving_key
             UNION ALL SELECT device_id FROM presence_automation UNION ALL SELECT device_id FROM calibration_sender
             UNION ALL SELECT device_id FROM house_object UNION ALL SELECT device_id FROM viewer_director_subject
             UNION ALL SELECT device_id FROM client_locate_device UNION ALL SELECT tag_device_id FROM vacuum
             UNION ALL SELECT device_id FROM guest_stay WHERE end_ms IS NULL
             UNION ALL SELECT merged_into FROM device WHERE merged_into IS NOT NULL));

-- A recipient: a phone, an e-mail address or an action of Home Assistant to which PadSpan sends notifications. A person adds
-- each one once. The notification rule of a device and the stay of a guest then choose from these recipients, and the marks
-- here say which notifications of the whole house each one receives. So a new phone updates one row, and all notifications
-- follow.
--
-- A kind of notification that no row receives is off. Only `receives_by_default` has a substitute: when no row has that
-- mark, the recipient that was added first has its role, and the screen names it. While the table has no row at all, the
-- bridge picks a phone that Home Assistant knows, so that an alarm reaches somebody.
CREATE TABLE notification_recipient (
    -- The key of the row.
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ---- how a notification gets there: exactly one of the three ways
    -- The notify entity of Home Assistant, such as the one of a phone. Each entity is one recipient at most. NULL: another
    -- way.
    notify_entity_id             INTEGER UNIQUE,
    -- The domain of that entity. The one value refuses an entity of another domain. NULL: no entity.
    notify_entity_domain         TEXT CONSTRAINT notification_recipient_notify_entity_domain_words CHECK (notify_entity_domain IN ('notify')),
    -- The action of Home Assistant that sends it, by its name, such as `notify.mobile_app_phone`. Older integrations have
    -- only such an action and no notify entity. Each action is one recipient at most. NULL: another way.
    home_assistant_notify_action TEXT UNIQUE CONSTRAINT notification_recipient_home_assistant_notify_action_limit CHECK (length(home_assistant_notify_action) >= 1),
    -- The e-mail address. The engine gives it to the bridge with each request to send. No support report and no log holds
    -- it. Each address is one recipient at most. NULL: another way.
    email_address                TEXT UNIQUE CONSTRAINT notification_recipient_email_address_limit CHECK (length(email_address) BETWEEN 3 AND 254),
    -- ---- which notifications it receives
    -- 1: it receives each notification of a rule or a stay that has no recipient of its own.
    receives_by_default          INTEGER NOT NULL DEFAULT 0 CHECK (receives_by_default IN (0, 1)),
    -- 1: it receives a notification when an alarm in the house starts, when it ends, and when it lasts too long. The engine
    -- accepts this mark for 5 recipients at most.
    receives_alarms              INTEGER NOT NULL DEFAULT 1 CHECK (receives_alarms IN (0, 1)),
    -- 1: it receives the other notifications about the house: that the vacation mode ended, and that a tag fell off a
    -- vacuum. The engine accepts this mark for 5 recipients at most.
    receives_house_notifications INTEGER NOT NULL DEFAULT 1 CHECK (receives_house_notifications IN (0, 1)),
    -- 1: it receives the message of each morning about the day before. No row with this mark: the engine creates no message.
    receives_morning_message     INTEGER NOT NULL DEFAULT 0 CHECK (receives_morning_message IN (0, 1)),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the domain too, so a notification goes to no other entity.
    FOREIGN KEY (notify_entity_id, notify_entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- The reference and its domain are both set or both NULL, because the foreign key uses both.
    CONSTRAINT notification_recipient_notify_entity_complete CHECK ((notify_entity_id IS NULL) = (notify_entity_domain IS NULL)),
    -- A recipient has one way. A person who wants a message on the phone and by e-mail has two recipients.
    CONSTRAINT notification_recipient_has_one_way
        CHECK ((notify_entity_id IS NOT NULL) + (home_assistant_notify_action IS NOT NULL) + (email_address IS NOT NULL) = 1)
) STRICT;

-- The rule for the notifications of a device: when the engine sends one because the device moved. Its recipients are in
-- `device_notification_rule_recipient`. A device with no row sends none. A row with no mark sends none either, and keeps the
-- rooms and the recipients for the time when a person turns it on again. While a guest has the device in a running stay,
-- this rule is quiet, and the stay has its own notifications.
CREATE TABLE device_notification_rule (
    -- The device.
    device_id               INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE RESTRICT,
    -- 1: when the device changes its room.
    notifies_on_room_change INTEGER NOT NULL DEFAULT 0 CHECK (notifies_on_room_change IN (0, 1)),
    -- 1: when the device arrives at the house.
    notifies_on_arrival     INTEGER NOT NULL DEFAULT 0 CHECK (notifies_on_arrival IN (0, 1)),
    -- 1: when the device leaves the house.
    notifies_on_departure   INTEGER NOT NULL DEFAULT 0 CHECK (notifies_on_departure IN (0, 1)),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A room that the rule watches. A rule without a row here watches every room. A retired room stays in the list and matches
-- nothing. So a rule for only that room sends nothing, and it does not start to watch every room.
CREATE TABLE device_notification_rule_room (
    -- The device that has the rule.
    device_id  INTEGER NOT NULL REFERENCES device_notification_rule (device_id) ON DELETE CASCADE ON UPDATE CASCADE,
    -- A room that the rule watches.
    room_id    INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A rule lists each room only once.
    PRIMARY KEY (device_id, room_id)
) STRICT, WITHOUT ROWID;

-- A recipient of the notifications of a rule. A rule with no row here sends them to each recipient with the mark
-- `receives_by_default`.
CREATE TABLE device_notification_rule_recipient (
    -- The device that has the rule.
    device_id                 INTEGER NOT NULL REFERENCES device_notification_rule (device_id) ON DELETE CASCADE ON UPDATE CASCADE,
    -- The recipient. Before a person deletes a recipient, the screen names each rule that loses it.
    notification_recipient_id INTEGER NOT NULL REFERENCES notification_recipient (id) ON DELETE RESTRICT,
    created_ms                INTEGER NOT NULL,
    created_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                INTEGER NOT NULL,
    updated_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A rule has each recipient only once.
    PRIMARY KEY (device_id, notification_recipient_id)
) STRICT, WITHOUT ROWID;
-- The rules that send to a recipient, for its delete.
CREATE INDEX device_notification_rule_recipient_by_recipient ON device_notification_rule_recipient (notification_recipient_id);

-- ====================================================================== 6. The identifiers of a device
-- An identifier is a value by which the engine recognizes a device. Each kind has its own table, and each
-- table's name starts with `identifier_`.

-- The address that a report names. It is a Bluetooth address, or the id that an ESPresense node gives for a
-- device that it reports with no Bluetooth address. An address belongs to one device at most at a time, and a
-- device can have several: a phone changes its address about each quarter of an hour.
--
-- `device_id` holds only a proven device, and `device_proof` says what proved it. A guess is a row of
-- `identifier_address_guess`. The queries for the calibration and the learning read only `device_id`.
--
-- The address that a device uses now is the one with the newest time of a proof or of a guess. When a tag uses an earlier
-- address again, the engine deletes each later guess and refuses those addresses, so the rule still holds. For a Find My
-- tag, the payload of that address gives the type of the tag, and its `last_heard_ms` is the time of the tag's last report.
CREATE TABLE identifier_address (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The Bluetooth address. An address has one row. NULL: the row is for an ESPresense id with no address.
    address                  TEXT UNIQUE CONSTRAINT identifier_address_address_form CHECK (address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The id that an ESPresense node gave for the address, such as `apple:1005:9-26`. Many addresses can have the same id,
    -- so the id does not identify a device. A row without a Bluetooth address has this id as its key. NULL: no ESPresense
    -- node named the address.
    espresense_id            TEXT CONSTRAINT identifier_address_espresense_id_limit CHECK (length(espresense_id) >= 1),
    -- ---- the proven device of the address
    -- The device that the address belongs to, by a proof. The engine clears the column before it deletes the device, so
    -- that it keeps the address and its history. NULL: the engine only heard the address, or a rule guessed its device.
    device_id                INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- The proof. 'first_address': the address by which the engine first listed the device. 'person': a person's word.
    -- 'public': a public address. 'identity_resolving_key', 'ibeacon' and 'eddystone': the identifier of that kind. A later
    -- proof of another kind replaces 'first_address'.
    device_proof             TEXT CONSTRAINT identifier_address_device_proof_words CHECK (device_proof IN ('first_address', 'person', 'public', 'identity_resolving_key', 'ibeacon', 'eddystone')),
    -- The time of the proof.
    device_proven_ms         INTEGER,
    -- The time at which the engine proved that the address is a public address. NULL: no such proof.
    public_address_proven_ms INTEGER,
    -- ---- what the address sent last
    -- The name in the last advertisement that had one. An advertisement with no name does not update it. NULL: no
    -- advertisement had one.
    advertised_name          TEXT CONSTRAINT identifier_address_advertised_name_limit CHECK (length(advertised_name) BETWEEN 1 AND 248),
    -- The transmit power that the last advertisement stated. NULL: it stated none.
    transmit_power_dbm       INTEGER,
    -- ---- the life of the row
    -- The time at which the engine first heard the address.
    first_heard_ms           INTEGER NOT NULL,
    -- The time at which the engine last heard the address. The engine holds the exact time in memory, and updates this
    -- column at a slow rate.
    last_heard_ms            INTEGER NOT NULL,
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Each row has a Bluetooth address or an id from ESPresense.
    CONSTRAINT identifier_address_has_a_key CHECK (address IS NOT NULL OR espresense_id IS NOT NULL),
    -- An address of a device says what proved it and when. An address with no device has no proof.
    CONSTRAINT identifier_address_proof_complete
        CHECK ((device_id IS NULL) = (device_proof IS NULL) AND (device_id IS NULL) = (device_proven_ms IS NULL)),
    -- A proof by a public address needs the time at which the engine knew that the address is public.
    CONSTRAINT identifier_address_public_proof_has_time CHECK (device_proof IS NOT 'public' OR public_address_proven_ms IS NOT NULL)
) STRICT;
-- A row with no Bluetooth address has its ESPresense id as its key.
CREATE UNIQUE INDEX identifier_address_espresense_key ON identifier_address (espresense_id) WHERE address IS NULL;
-- The addresses of a device, in the order of their proofs.
CREATE INDEX identifier_address_by_device ON identifier_address (device_id, device_proven_ms) WHERE device_id IS NOT NULL;
-- The addresses with no proven device. The retention finds the ones that expire here.
CREATE INDEX identifier_address_stranger ON identifier_address (last_heard_ms) WHERE device_id IS NULL;

-- A guess that an address is the next address of a device. The Find My rule and the address rotation rule create guesses. A
-- guess does not prove a device. The screen shows the device at the address, and the Find My rule uses the signal strength
-- of the address for the place of the tag. The calibration and the learning never use a guess. A proof deletes the guess.
CREATE TABLE identifier_address_guess (
    -- The address.
    identifier_address_id INTEGER PRIMARY KEY REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- The device of the guess.
    device_id             INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- The rule that created the guess.
    guess_rule            TEXT NOT NULL CONSTRAINT identifier_address_guess_guess_rule_words CHECK (guess_rule IN ('findmy', 'address_rotation')),
    -- 1: a person answered yes to the engine's question about the guess. The row is a guess also then, because the person
    -- judged by the screen and not by an identity that the radio proves, such as an Identity Resolving Key. A person who
    -- assigns an address to a device by an act of their own gives a proof: `identifier_address.device_proof` has the word
    -- 'person'.
    confirmed_by_person   INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_person IN (0, 1)),
    -- Only for the Find My rule. 1: the tag was near its owner when the rule guessed this address. A tag never uses such an
    -- address again. So when the tag returns to an older one, the rule knows whether its later guesses were wrong. NULL:
    -- another rule, or the tag did not say it.
    tag_near_owner        INTEGER CHECK (tag_near_owner IN (0, 1)),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Only a tag of Apple's Find My network sends whether its owner is near.
    CONSTRAINT identifier_address_guess_near_owner_is_findmy CHECK (tag_near_owner IS NULL OR guess_rule = 'findmy')
) STRICT;
-- The guesses for a device, in their order.
CREATE INDEX identifier_address_guess_by_device ON identifier_address_guess (device_id, created_ms);
-- A proof deletes the guess of its address, and no rule creates a guess for a proven address.
CREATE TRIGGER identifier_address_proof_deletes_guess AFTER UPDATE OF device_id ON identifier_address
WHEN NEW.device_id IS NOT NULL BEGIN
    DELETE FROM identifier_address_guess WHERE identifier_address_id = NEW.id;
END;
-- An address with a proof needs no guess.
CREATE TRIGGER identifier_address_guess_needs_no_proof AFTER INSERT ON identifier_address_guess
WHEN (SELECT device_id FROM identifier_address WHERE id = NEW.identifier_address_id) IS NOT NULL BEGIN
    SELECT RAISE(ABORT, 'a proven address needs no guess');
END;

-- The content of the last advertisement of an address: one row for each company's data, each service's data
-- and each service UUID. A service UUID has no data.
CREATE TABLE identifier_address_payload (
    -- The address that sent the advertisement.
    identifier_address_id  INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- 'manufacturer': the data of a company. 'service_data': the data of a service. 'service_uuid': a service
    -- that the sender lists, with no data.
    payload_type           TEXT NOT NULL CONSTRAINT identifier_address_payload_payload_type_words CHECK (payload_type IN ('manufacturer', 'service_data', 'service_uuid')),
    -- The company's number as text, or the service's UUID.
    company_number_or_uuid TEXT NOT NULL CONSTRAINT identifier_address_payload_company_number_or_uuid_limit CHECK (length(company_number_or_uuid) >= 1),
    -- The bytes of the data. NULL: a service UUID.
    payload_data           BLOB,
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- An address has one row for each part of its last advertisement.
    PRIMARY KEY (identifier_address_id, payload_type, company_number_or_uuid),
    -- A part with only a service UUID has no other data. Every other part has data.
    CONSTRAINT identifier_address_payload_uuid_has_no_data
        CHECK ((payload_type = 'service_uuid') = (payload_data IS NULL))
) STRICT, WITHOUT ROWID;
-- The addresses that sent the data of one company or of one service.
CREATE INDEX identifier_address_payload_by_company_number_or_uuid ON identifier_address_payload (payload_type, company_number_or_uuid);

-- An address that a rule or a person refused for a device, so that no rule gives it to the device again. The address is a
-- value and no foreign key, because the engine keeps the refusal when it deletes the row of the address. It keeps the
-- newest 64 refusals of each device.
CREATE TABLE identifier_address_refusal (
    -- The device that the address was refused for.
    device_id  INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- The refused Bluetooth address.
    address    TEXT NOT NULL CONSTRAINT identifier_address_refusal_address_form CHECK (address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One refusal is enough for an address and a device.
    PRIMARY KEY (device_id, address)
) STRICT, WITHOUT ROWID;

-- A question to a person: is this address the next address of that device. The engine deletes the row when the person
-- answers. A device has one open question at most. The address has no guess, because the address rotation rule could not
-- decide.
CREATE TABLE identifier_address_question (
    -- The device that the question is about.
    device_id             INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE CASCADE,
    -- The address that the question is about.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- 'place_not_proven': the address sends the device's data, and its signal strengths do not prove the device's place.
    -- 'weak_match': the address is at the device's place, and only its manufacturer and type agree. 'long_gap': the engine
    -- first heard the address long after the device went silent, with the device's name or data.
    question_reason       TEXT NOT NULL CONSTRAINT identifier_address_question_question_reason_words CHECK (question_reason IN ('long_gap', 'place_not_proven', 'weak_match')),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The question about an address, for the delete of the address.
CREATE INDEX identifier_address_question_by_address ON identifier_address_question (identifier_address_id);

-- An identity that a sender advertises and keeps when its Bluetooth address changes: an iBeacon identity or an Eddystone
-- UID. It belongs to one device, unless the engine proved that several devices send it, such as the beacons of one pack.
-- After such a proof, the identity counts as shared permanently, even when a person deletes all of these devices except one.
-- So the proof is stored here with the identity, and `identifier_advertised_identity_device` holds the devices. An identity
-- with no device stays until the retention deletes it, so that an undo can give it back to a deleted device.
CREATE TABLE identifier_advertised_identity (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The standard that defines the identity.
    identity_type TEXT NOT NULL CONSTRAINT identifier_advertised_identity_identity_type_words CHECK (identity_type IN ('ibeacon', 'eddystone')),
    -- ---- an iBeacon identity. NULL in the three columns: an Eddystone UID
    -- The identity's UUID.
    uuid          TEXT CONSTRAINT identifier_advertised_identity_uuid_form CHECK (uuid GLOB '????????-????-????-????-????????????' AND replace(uuid, '-', '') NOT GLOB '*[^0-9a-f]*' AND length(replace(uuid, '-', '')) = 32),
    -- The identity's major number.
    major         INTEGER CONSTRAINT identifier_advertised_identity_major_limit CHECK (major BETWEEN 0 AND 65535),
    -- The identity's minor number.
    minor         INTEGER CONSTRAINT identifier_advertised_identity_minor_limit CHECK (minor BETWEEN 0 AND 65535),
    -- ---- an Eddystone UID. NULL in both columns: an iBeacon identity
    -- The UID's namespace: 20 hexadecimal digits.
    namespace     TEXT CONSTRAINT identifier_advertised_identity_namespace_form CHECK (length(namespace) = 20 AND namespace NOT GLOB '*[^0-9a-f]*'),
    -- The UID's instance: 12 hexadecimal digits.
    instance      TEXT CONSTRAINT identifier_advertised_identity_instance_form CHECK (length(instance) = 12 AND instance NOT GLOB '*[^0-9a-f]*'),
    -- ---- the proof that several devices send the identity
    -- 1: two addresses sent the identity at one time, or a person gave two of its addresses two names.
    shared        INTEGER NOT NULL DEFAULT 0 CHECK (shared IN (0, 1)),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The three parts together are an iBeacon identity.
    UNIQUE (uuid, major, minor),
    -- The two parts together are an Eddystone UID.
    UNIQUE (namespace, instance),
    -- An identity has each part of its own standard, and none of the other one.
    CONSTRAINT identifier_advertised_identity_parts_fit_type
        CHECK ((identity_type = 'ibeacon') = (uuid IS NOT NULL) AND (uuid IS NULL) = (major IS NULL) AND (uuid IS NULL) = (minor IS NULL)
               AND (identity_type = 'eddystone') = (namespace IS NOT NULL) AND (namespace IS NULL) = (instance IS NULL))
) STRICT;
-- No update takes the proof back.
CREATE TRIGGER identifier_advertised_identity_keeps_proof AFTER UPDATE OF shared ON identifier_advertised_identity
WHEN OLD.shared = 1 AND NEW.shared = 0 BEGIN
    SELECT RAISE(ABORT, 'an identity that several devices send is shared for good');
END;

-- A device that sends an advertised identity. An identity has one device, and a shared identity has 100 at most.
--
-- When the engine separates the devices of one identity, the device that a person named or placed keeps its row. For every
-- other sender, the engine creates a new device and assigns the addresses of that sender to it.
CREATE TABLE identifier_advertised_identity_device (
    -- The identity.
    identifier_advertised_identity_id INTEGER NOT NULL REFERENCES identifier_advertised_identity (id) ON DELETE CASCADE,
    -- A device that sends it.
    device_id                         INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- 1: the device gets each advertisement of the identity whose address belongs to no other device. So a sender that
    -- changes its address still has a device. When the device hears one address long enough, it keeps that address as its
    -- own. The engine then sets 0 here, and sets 1 at a new device for the next sender.
    takes_changing_addresses          INTEGER NOT NULL DEFAULT 0 CHECK (takes_changing_addresses IN (0, 1)),
    created_ms                        INTEGER NOT NULL,
    created_by                        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                        INTEGER NOT NULL,
    updated_by                        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Several devices can send one identity, and each has one row for it.
    PRIMARY KEY (identifier_advertised_identity_id, device_id)
) STRICT, WITHOUT ROWID;
-- One device at most takes the changing addresses of an identity.
CREATE UNIQUE INDEX identifier_advertised_identity_device_one_changing ON identifier_advertised_identity_device (identifier_advertised_identity_id) WHERE takes_changing_addresses = 1;
-- The identities of a device.
CREATE INDEX identifier_advertised_identity_device_by_device ON identifier_advertised_identity_device (device_id);
-- A second device needs the proof. The engine sets the proof first.
CREATE TRIGGER identifier_advertised_identity_device_insert_needs_proof AFTER INSERT ON identifier_advertised_identity_device
WHEN (SELECT shared FROM identifier_advertised_identity WHERE id = NEW.identifier_advertised_identity_id) = 0
     AND (SELECT count(*) FROM identifier_advertised_identity_device WHERE identifier_advertised_identity_id = NEW.identifier_advertised_identity_id) > 1 BEGIN
    SELECT RAISE(ABORT, 'an identity with no proof has one device');
END;

-- An Identity Resolving Key of a phone or a watch. A key belongs to one device. After a merge of two devices, one device can
-- have several keys. The history does not record keys, so an undo of the merge leaves the key with the kept device. The
-- screen says so, and a person can assign the key again.
CREATE TABLE identifier_identity_resolving_key (
    -- The key of the row.
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that the key resolves.
    device_id                     INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The key: 32 hexadecimal digits. No two devices have one key. The engine accepts it in each of its two byte orders as
    -- one key, so the column holds the order of the two whose text compares lower. It is a secret: no support report and no
    -- log holds it. Each snapshot does, and so does a backup.
    identity_resolving_key        TEXT NOT NULL UNIQUE CONSTRAINT identifier_identity_resolving_key_identity_resolving_key_form CHECK (length(identity_resolving_key) = 32 AND identity_resolving_key NOT GLOB '*[^0-9a-f]*'),
    -- The phone's name when the row was created. It tells the keys of one device apart after a merge. `device.name` is the
    -- name that a person gave the device, and the screen shows that one first.
    phone_name                    TEXT NOT NULL CONSTRAINT identifier_identity_resolving_key_phone_name_limit CHECK (length(phone_name) >= 1),
    -- How PadSpan got the key. 'typed': a person typed it. 'esp32': an ESP32 read it from the phone. The usage report counts
    -- the keys of each word, when a person agreed to that report.
    creation_method               TEXT NOT NULL DEFAULT 'typed' CONSTRAINT identifier_identity_resolving_key_creation_method_words CHECK (creation_method IN ('typed', 'esp32')),
    -- The phone's device in Home Assistant. NULL: the key is tied to none.
    home_assistant_device_id      TEXT CONSTRAINT identifier_identity_resolving_key_home_assistant_device_id_limit CHECK (length(home_assistant_device_id) >= 1),
    -- The time at which the key was tied to that device. Where two keys have one such device, the one with the later time
    -- counts. NULL: the key is tied to none, or the time of the tie is not known.
    home_assistant_device_tied_ms INTEGER,
    created_ms                    INTEGER NOT NULL,
    created_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                    INTEGER NOT NULL,
    updated_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The time of a tie needs the device to which the key is tied.
    CONSTRAINT identifier_identity_resolving_key_tie_needs_device
        CHECK (home_assistant_device_id IS NOT NULL OR home_assistant_device_tied_ms IS NULL)
) STRICT;
-- The keys of a device.
CREATE INDEX identifier_identity_resolving_key_by_device ON identifier_identity_resolving_key (device_id);

-- A Home Assistant entity that represents the device, such as a device tracker. An entity represents one device at most.
CREATE TABLE identifier_entity (
    -- The entity.
    entity_id  INTEGER PRIMARY KEY REFERENCES entity (id) ON DELETE RESTRICT,
    -- The device that the entity represents.
    device_id  INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The entities of a device.
CREATE INDEX identifier_entity_by_device ON identifier_entity (device_id);

-- A rule that discards or accepts the advertisements with one value, before the engine stores them. The first rule that
-- matches decides, in the order of `list_position`. What a person said about one device counts before each rule: the engine
-- discards each advertisement of a device with the `tracking_choice` 'ignored', and it accepts each one of any other device
-- in `device_known`. So no rule can make a person's own device silent. For an identity that a person pastes from another
-- install, and that belongs to no device of this house, the engine creates a rule that discards, with the property
-- 'advertised_identity'.
CREATE TABLE identifier_ingest_rule (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The position of the rule in the order in which the engine tests the rules.
    list_position    INTEGER NOT NULL CONSTRAINT identifier_ingest_rule_list_position_limit CHECK (list_position >= 0),
    -- What the value is compared with. 'advertised_identity': a whole iBeacon identity as `<uuid>_<major>_<minor>`, or a
    -- whole Eddystone UID as `<namespace>_<instance>`. 'uuid': an iBeacon UUID, for each major and minor number. 'oui': the
    -- manufacturer's part of an address, its first three bytes. 'address': a whole address. 'name': an advertised name.
    matched_property TEXT NOT NULL CONSTRAINT identifier_ingest_rule_matched_property_words CHECK (matched_property IN ('advertised_identity', 'uuid', 'oui', 'address', 'name')),
    -- The value, in the format of its property: an address and an `oui` in upper case, and a UUID in lower case. For a name,
    -- upper and lower case count as one. A value has no space at its start or at its end.
    matched_value    TEXT NOT NULL COLLATE NOCASE CONSTRAINT identifier_ingest_rule_matched_value_limit CHECK (length(matched_value) >= 1),
    -- What the rule does with an advertisement that matches. 'accept': no later rule discards it.
    rule_action      TEXT NOT NULL CONSTRAINT identifier_ingest_rule_rule_action_words CHECK (rule_action IN ('discard', 'accept')),
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A value has the format of its property, so a rule with a fault in its value is refused and not silent.
    CONSTRAINT identifier_ingest_rule_value_fits_property
        CHECK (CASE matched_property
                   WHEN 'advertised_identity' THEN matched_value GLOB '????????-????-????-????-????????????_[0-9]*_[0-9]*'
                       OR (length(matched_value) = 33 AND instr(matched_value, '_') = 21 AND matched_value NOT GLOB '*[^0-9a-f_]*')
                   WHEN 'uuid' THEN matched_value GLOB '????????-????-????-????-????????????' AND matched_value NOT GLOB '*[^-0-9a-f]*'
                   WHEN 'oui' THEN matched_value GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'
                   WHEN 'address' THEN matched_value GLOB '??:??:??:??:??:??' AND matched_value NOT GLOB '*[^0-9A-F:]*'
                   ELSE matched_value = trim(matched_value) END),
    -- One value has one rule.
    UNIQUE (matched_property, matched_value)
) STRICT;

-- ====================================================================== 7. The scanners

-- A radio that hears advertisements and reports each one with its signal strength, such as a Bluetooth proxy. For a report
-- that names no source, the engine creates no scanner, and it discards the report.
--
-- The place of a scanner is the place of its object (`house_object`), and the solver's distances use it. Its room is the
-- room that holds this place. For a scanner with no place, it is the room of the area that its device has in Home Assistant.
-- When a person gives a scanner a room, the bridge sets that area. A scanner with no device in Home Assistant has no area,
-- so its row holds the room (`scanner.room_id`). While the setting 'scanner_beacons_enabled' is on, the device of a scanner
-- is at the same place, and it has no object of its own.
CREATE TABLE scanner (
    -- The key of the row.
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device row of the scanner, where the scanner also sends advertisements. The device is then the one of this scanner
    -- alone. NULL: it sends none, or the device was deleted.
    device_id                 INTEGER UNIQUE REFERENCES device (id) ON DELETE SET NULL,
    -- The scanner's device in Home Assistant. NULL: Home Assistant has no device for it.
    home_assistant_device_id  TEXT CONSTRAINT scanner_home_assistant_device_id_limit CHECK (length(home_assistant_device_id) >= 1),
    -- The room of a scanner that has no device in Home Assistant, such as a node of ESPresense. A person chose it, or the
    -- import from ESPresense Companion gave it. When Home Assistant gets a device for the scanner, the bridge gives the
    -- device this room's area, and the engine clears the column. NULL: nobody said a room, or the scanner has a device.
    room_id                   INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- ---- where its reports come from
    -- The feed. 'home_assistant': Home Assistant's own Bluetooth data. 'espresense' and 'tasmota': the nodes of these two,
    -- over MQTT.
    feed_type                 TEXT NOT NULL CONSTRAINT scanner_feed_type_words CHECK (feed_type IN ('home_assistant', 'espresense', 'tasmota')),
    -- The id that the feed uses for the scanner in each report: the Bluetooth address of the scanner for 'home_assistant',
    -- the name of the node for 'espresense', and the topic for 'tasmota'. When the scanner also sends, its device has an
    -- address in `identifier_address`.
    feed_source_id            TEXT NOT NULL CONSTRAINT scanner_feed_source_id_limit CHECK (length(feed_source_id) >= 1),
    -- The name that a person gave the scanner. NULL: a person gave none.
    name                      TEXT CONSTRAINT scanner_name_limit CHECK (length(name) >= 1),
    -- ---- the signal
    -- The offset that a person set for the scanner. The solver adds it to each signal strength of the scanner, also to the
    -- signal strengths in `calibration_point_signal_strength`. It is an input of the solver, and no result.
    rssi_offset_db            REAL NOT NULL DEFAULT 0 CONSTRAINT scanner_rssi_offset_db_limit CHECK (rssi_offset_db BETWEEN -20 AND 20),
    -- The weakest signal of the scanner that the engine uses. A person sets it. NULL: no limit.
    weakest_accepted_rssi_dbm REAL CONSTRAINT scanner_weakest_accepted_rssi_dbm_limit CHECK (weakest_accepted_rssi_dbm BETWEEN -110 AND -30),
    -- ---- a scanner that a person disabled, such as after a move. It is in the house, and the engine uses no signal
    -- ---- strength of it
    -- The time from which the scanner is disabled. NULL: it is enabled.
    disabled_since_ms         INTEGER,
    -- 1: a person dismissed the notice that the scanner is disabled and still works.
    disabled_notice_dismissed INTEGER NOT NULL DEFAULT 0 CHECK (disabled_notice_dismissed IN (0, 1)),
    -- ---- the calibration
    -- The time from which the scanner's signal strengths count for a new calibration point. The engine sets it when a person
    -- deletes the scanner's calibration, and when the Cleanup card deletes its older signal strengths. NULL: each signal
    -- strength counts.
    calibration_start_ms      INTEGER,
    -- ---- the life of the row
    -- The time at which the engine or a person retired the scanner, because the house no longer has it. Its signal strengths
    -- count no more, and no screen warns that it is silent. When it reports again, the engine creates no second row, and a
    -- screen offers to reactivate it. NULL: the scanner is in the house, enabled or disabled.
    retired_ms                INTEGER,
    created_ms                INTEGER NOT NULL,
    created_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                INTEGER NOT NULL,
    updated_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A feed has each of its scanners once.
    UNIQUE (feed_type, feed_source_id),
    -- Where Home Assistant has a device for the scanner, the area of that device says the room.
    CONSTRAINT scanner_room_needs_no_device CHECK (room_id IS NULL OR home_assistant_device_id IS NULL),
    -- Only a disabled scanner has a notice that a person can dismiss.
    CONSTRAINT scanner_enabled_has_no_notice CHECK (disabled_since_ms IS NOT NULL OR disabled_notice_dismissed = 0),
    -- A scanner that the house no longer has is retired, and not disabled too.
    CONSTRAINT scanner_retired_is_not_disabled CHECK (retired_ms IS NULL OR disabled_since_ms IS NULL)
) STRICT;

-- ====================================================================== 8. The persons

-- A person of Home Assistant that PadSpan knows: someone who carries devices, and who can have a figure in the viewer. The
-- person is a row of its own and not only an entity, so that the devices, the figure and the camera of the viewer can
-- reference nothing else than a person. When Home Assistant deletes the person, the engine keeps the row until somebody
-- deletes it in PadSpan. It deletes the figure at once (`person_figure`). The delete of the row clears the person of each
-- device.
--
-- Where the person is has no column, because the engine computes it from the person's devices (`device.person_id`). A person
-- with a phone, a watch and a tag can leave some of them behind. So the place comes from the device that moved last, and not
-- from the one that a list names first or that sent last: a phone on a table also sends. Part 3.4.12 of
-- `docs/03_ENGINE.md` gives the rule.
CREATE TABLE person (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The person's entity in Home Assistant. An entity is one person.
    entity_id     INTEGER NOT NULL UNIQUE,
    -- The domain of that entity. Only an entity of this domain can have a row here.
    entity_domain TEXT NOT NULL DEFAULT 'person' CONSTRAINT person_entity_domain_words CHECK (entity_domain IN ('person')),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the domain, so the carrier of a device is always a person.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- The figure that the viewer shows for a person. A person with no row has none.
CREATE TABLE person_figure (
    -- The person.
    person_id           INTEGER PRIMARY KEY REFERENCES person (id) ON DELETE CASCADE,
    -- How the figure was created, which the list of the figures shows. 'editor': in the editor. 'photo': from a photo.
    creation_method     TEXT NOT NULL DEFAULT 'editor' CONSTRAINT person_figure_creation_method_words CHECK (creation_method IN ('editor', 'photo')),
    -- How the client draws the figure.
    figure_style        TEXT NOT NULL CONSTRAINT person_figure_figure_style_words CHECK (figure_style IN ('simple', 'lifelike')),
    -- The height of the figure.
    height_m            REAL NOT NULL CONSTRAINT person_figure_height_m_limit CHECK (height_m BETWEEN 1 AND 2.1),
    -- The build of the body.
    body_build          TEXT NOT NULL CONSTRAINT person_figure_body_build_words CHECK (body_build IN ('slim', 'medium', 'broad')),
    -- The hair.
    hair_style          TEXT NOT NULL CONSTRAINT person_figure_hair_style_words CHECK (hair_style IN ('none', 'short', 'long', 'bun', 'ponytail', 'curly')),
    -- 1: the figure has a beard.
    has_beard           INTEGER NOT NULL CHECK (has_beard IN (0, 1)),
    -- 1: the figure has glasses.
    has_glasses         INTEGER NOT NULL CHECK (has_glasses IN (0, 1)),
    -- 1: the figure has a cap.
    has_cap             INTEGER NOT NULL CHECK (has_cap IN (0, 1)),
    -- The clothes of the upper body.
    upper_clothes_type  TEXT NOT NULL CONSTRAINT person_figure_upper_clothes_type_words CHECK (upper_clothes_type IN ('short_sleeves', 'long_sleeves', 'hoodie', 'jacket')),
    -- The clothes of the legs.
    lower_clothes_type  TEXT NOT NULL CONSTRAINT person_figure_lower_clothes_type_words CHECK (lower_clothes_type IN ('trousers', 'shorts', 'skirt')),
    -- The color of the hair.
    hair_color          TEXT NOT NULL CONSTRAINT person_figure_hair_color_form CHECK (hair_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the skin.
    skin_color          TEXT NOT NULL CONSTRAINT person_figure_skin_color_form CHECK (skin_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the eyes.
    eye_color           TEXT NOT NULL CONSTRAINT person_figure_eye_color_form CHECK (eye_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the clothes of the upper body.
    upper_clothes_color TEXT NOT NULL CONSTRAINT person_figure_upper_clothes_color_form CHECK (upper_clothes_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the clothes of the legs.
    lower_clothes_color TEXT NOT NULL CONSTRAINT person_figure_lower_clothes_color_form CHECK (lower_clothes_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the shoes.
    shoe_color          TEXT NOT NULL CONSTRAINT person_figure_shoe_color_form CHECK (shoe_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 9. The Home Assistant entities

-- A Home Assistant entity that PadSpan uses: one that a person configured here, such as a lamp with a place, or one that
-- another row references, such as the sensor of a door. The row holds the choices of a person for the lists, the viewer and
-- the controls. Where the entity is in the house, and how it looks there, is in its objects (`house_object`). What only a
-- media player has is in `entity_media_player`. The room of the entity is the room that holds its object. For an entity with
-- no object, it is the room of its area in Home Assistant.
--
-- The engine creates the row when a person first stores something for the entity or references it. It deletes a row that
-- holds nothing and that no other row references. It keeps the row when Home Assistant deletes the entity. Where Home
-- Assistant gives an entity the id of another row, Home Assistant no longer has the entity of that row: the engine merges
-- the two rows into the one that gets the id.
CREATE TABLE entity (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The entity's id in Home Assistant, which no other entity has: its domain, a dot and its own part, such as
    -- `light.desk`.
    home_assistant_entity_id TEXT NOT NULL UNIQUE CONSTRAINT entity_home_assistant_entity_id_form CHECK (home_assistant_entity_id GLOB '?*.?*' AND length(home_assistant_entity_id) <= 255),
    -- The domain of that id: the part before the dot, such as `light`. SQLite computes it.
    domain                   TEXT NOT NULL GENERATED ALWAYS AS (substr(home_assistant_entity_id, 1, instr(home_assistant_entity_id, '.') - 1)) STORED,
    -- ---- the choices for the lists, the viewer and the controls
    -- 1: a person hid the entity's marker. The lists and the counts still have the entity, and so does the viewer where it
    -- draws the object itself.
    marker_hidden            INTEGER NOT NULL DEFAULT 0 CHECK (marker_hidden IN (0, 1)),
    -- Whether the entity counts as a part of the house. 'excluded': no screen that shows the house draws or counts it.
    -- 'included': a person decided that it belongs there. NULL: nobody decided. The screens treat it as included, and the
    -- list of the entities shows it as undecided.
    house_listing            TEXT CONSTRAINT entity_house_listing_words CHECK (house_listing IN ('excluded', 'included')),
    -- What the light is, as a person set it, where what the entity shows is wrong: a WLED light, a partition of a larger
    -- light, a plain light, or the light of a fan. The viewer and the controls read it. NULL: none set.
    light_type               TEXT CONSTRAINT entity_light_type_words CHECK (light_type IN ('wled', 'partition', 'plain', 'fan')),
    -- 1: a person marked the entity as the opener of a door or a window that nobody drew. The controls of the room then show
    -- it as an opener. An opener of a drawn door needs no mark, because its row of `building_element_entity` says it. The
    -- editor of a door offers each entity of the four domains, with a mark or without one.
    is_opener                INTEGER NOT NULL DEFAULT 0 CHECK (is_opener IN (0, 1)),
    -- 'excluded': a person said that this moisture sensor is not a leak sensor, such as a rain sensor. 'included': a person
    -- said that it is one. NULL: nobody decided. The bridge then excludes only the rain sensors that it knows.
    leak_sensor_listing      TEXT CONSTRAINT entity_leak_sensor_listing_words CHECK (leak_sensor_listing IN ('excluded', 'included')),
    -- 1: a person said that the metered device of this power sensor always runs, such as a fridge. Its power does not count
    -- for an empty room.
    always_on_power          INTEGER NOT NULL DEFAULT 0 CHECK (always_on_power IN (0, 1)),
    -- 1: a person chose that the vacation mode leaves this light on through the evening. Ten lights at most. It is an option
    -- of that mode, as the `vacation_` settings are.
    vacation_evening_light   INTEGER NOT NULL DEFAULT 0 CHECK (vacation_evening_light IN (0, 1)),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Only a light has a `light_type`.
    CONSTRAINT entity_light_type_needs_light CHECK (light_type IS NULL OR domain = 'light'),
    -- Only an entity of these domains can open a door.
    CONSTRAINT entity_opener_domain
        CHECK (is_opener = 0 OR domain IN ('cover', 'switch', 'button', 'script')),
    -- Home Assistant has each leak sensor in this domain.
    CONSTRAINT entity_leak_sensor_needs_binary_sensor CHECK (leak_sensor_listing IS NULL OR domain = 'binary_sensor'),
    -- Home Assistant has each measured power in this domain.
    CONSTRAINT entity_always_on_power_needs_sensor CHECK (always_on_power = 0 OR domain = 'sensor'),
    -- The vacation mode switches only lights and switches.
    CONSTRAINT entity_vacation_evening_light_domain CHECK (vacation_evening_light = 0 OR domain IN ('light', 'switch')),
    -- The parent key of a foreign key that lists its domains.
    UNIQUE (id, domain)
) STRICT;
-- A new id of an entity must have the domain of the old one, as in Home Assistant itself. So a foreign key that accepts only
-- one domain is still right after the update.
CREATE TRIGGER entity_keeps_its_domain AFTER UPDATE OF home_assistant_entity_id ON entity
WHEN NEW.domain <> OLD.domain BEGIN
    SELECT RAISE(ABORT, 'an entity keeps its domain');
END;

-- What a person set for a media player: its room and its highest volume. The room is not taken from the place of the entity,
-- because one zone of a system for the whole house has no place. When a player has no row, nobody set anything, and the
-- engine can guess its room.
CREATE TABLE entity_media_player (
    -- The media player.
    entity_id             INTEGER PRIMARY KEY,
    -- The domain of that entity. Only an entity of this domain can have a row here.
    entity_domain         TEXT NOT NULL DEFAULT 'media_player' CONSTRAINT entity_media_player_entity_domain_words CHECK (entity_domain IN ('media_player')),
    -- The room that the player plays in. NULL: the player is in none, or nobody chose one.
    room_id               INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- 1: a person chose the room, or said that the player is in no room of the house. 0: nobody did, and the engine guesses
    -- a room at each read.
    room_chosen           INTEGER NOT NULL DEFAULT 0 CHECK (room_chosen IN (0, 1)),
    -- The position of the player in the order of the players in that room. The room's controls use the first one that is
    -- available. NULL: the player has no room.
    list_position         INTEGER CONSTRAINT entity_media_player_list_position_limit CHECK (list_position >= 0),
    -- The highest volume that the room's controls set. 1 is the full volume. NULL: no limit.
    volume_limit_fraction REAL CONSTRAINT entity_media_player_volume_limit_fraction_limit CHECK (volume_limit_fraction BETWEEN 0.1 AND 1),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A player in a room has its position there.
    CONSTRAINT entity_media_player_room_complete CHECK ((room_id IS NULL) = (list_position IS NULL)),
    -- The row holds a room that a person chose, and no guess of the engine.
    CONSTRAINT entity_media_player_room_is_chosen CHECK (room_id IS NULL OR room_chosen = 1),
    -- A player about which nobody set anything needs no row.
    CONSTRAINT entity_media_player_states_something CHECK (room_chosen = 1 OR volume_limit_fraction IS NOT NULL),
    -- It holds the domain too, so only a media player has such a row.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- What a person set for one source of a media player: another name, its position in the list, or that the room's controls do
-- not show it. A source with no row has its own name and comes after each source with a position.
CREATE TABLE entity_media_source (
    -- The media player.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity. Only an entity of this domain can have a row here.
    entity_domain TEXT NOT NULL DEFAULT 'media_player' CONSTRAINT entity_media_source_entity_domain_words CHECK (entity_domain IN ('media_player')),
    -- The name of the source, as the media player gives it.
    source_name   TEXT NOT NULL CONSTRAINT entity_media_source_source_name_limit CHECK (length(source_name) >= 1),
    -- The name that a person gave the source, which the room's controls show. NULL: the source's own name.
    name          TEXT CONSTRAINT entity_media_source_name_limit CHECK (length(name) >= 1),
    -- The position of the source in the list. NULL: after each source with a position.
    list_position INTEGER CONSTRAINT entity_media_source_list_position_limit CHECK (list_position >= 0),
    -- 1: the room's controls do not show the source.
    hidden        INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A player lists each source only once.
    PRIMARY KEY (entity_id, source_name),
    -- It holds the domain too, so only a media player has such a row.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- A source about which nobody set anything needs no row.
    CONSTRAINT entity_media_source_states_something
        CHECK (name IS NOT NULL OR list_position IS NOT NULL OR hidden = 1)
) STRICT, WITHOUT ROWID;

-- The Home Assistant entity that does one job for the whole house. Some functions need exactly one entity, and a home can
-- have several of that kind, such as three weather entities. So a person selects one in the settings, and PadSpan uses it
-- everywhere. When nobody selected one, the job has no row, and this list says what happens then:
--   'rain_sensor': says whether it is wet outside, for the rain in the viewer. No row: the
--     entity of the job 'weather' says it.
--   'weather': says whether it rains or snows. No row: the first entity of the domain `weather`.
--   'weather_warning': says that an official warning is active. No row: the bridge looks for the sensor of an
--     integration that it knows.
--   'text_to_speech': speaks an announcement to a person on a media player. No row: the first entity of the domain `tts`.
--   'ai_task': the AI Task that reads a photo of furniture and a floorplan. No row: these functions are off.
--   'second_ai_task': the AI Task that PadSpan asks when the first one gives no answer. No row: there is no second one.
--
-- It is a table for three reasons. The job is the key, so a job cannot have two entities. The row references the entity, so
-- the job is still right after the entity gets a new id, and the engine cannot delete an entity that has a job. A value in
-- `setting` could not do that. And a new job needs only a new word in the list, and no new column.
CREATE TABLE entity_house_job (
    -- The job.
    house_job     TEXT PRIMARY KEY CONSTRAINT entity_house_job_house_job_words CHECK (house_job IN ('rain_sensor', 'weather', 'weather_warning', 'text_to_speech', 'ai_task', 'second_ai_task')),
    -- The entity that a person picked for it.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity. The rule below says which domains can do which job, so that a light is never the voice.
    entity_domain TEXT NOT NULL,
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Each job takes entities of the domains that can do it.
    CONSTRAINT entity_house_job_domain_fits_job
        CHECK ((house_job IN ('rain_sensor', 'weather_warning') AND entity_domain IN ('binary_sensor', 'sensor'))
               OR (house_job = 'weather' AND entity_domain = 'weather') OR (house_job = 'text_to_speech' AND entity_domain = 'tts')
               OR (house_job IN ('ai_task', 'second_ai_task') AND entity_domain = 'ai_task')),
    -- It holds the domain too, so the check above can compare it with the job.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- A scene: the states of lights and fans of the whole house that a person saved under a name, and can set again. PadSpan
-- holds it and sets it with Home Assistant's action `scene.apply`, so Home Assistant has no scene entity for it. The
-- states are in `house_scene_light` and `house_scene_fan`.
CREATE TABLE house_scene (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the scene.
    name          TEXT NOT NULL CONSTRAINT house_scene_name_limit CHECK (length(name) >= 1),
    -- The position of the scene in the list.
    list_position INTEGER NOT NULL CONSTRAINT house_scene_list_position_limit CHECK (list_position >= 0),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The state of one light in a scene. The bridge converts each value into the light attributes of Home Assistant, such as a
-- brightness from 1 to 255 and a color as three numbers.
CREATE TABLE house_scene_light (
    -- The scene.
    house_scene_id           INTEGER NOT NULL REFERENCES house_scene (id) ON DELETE CASCADE,
    -- The light.
    entity_id                INTEGER NOT NULL,
    -- The domain of that entity. The one value refuses an entity of another domain.
    entity_domain            TEXT NOT NULL DEFAULT 'light' CONSTRAINT house_scene_light_entity_domain_words CHECK (entity_domain IN ('light')),
    -- 1: the light is on.
    is_on                    INTEGER NOT NULL CHECK (is_on IN (0, 1)),
    -- The brightness. NULL: the light is off, or it has no brightness.
    brightness_fraction      REAL CONSTRAINT house_scene_light_brightness_fraction_limit CHECK (brightness_fraction BETWEEN 0 AND 1),
    -- The effect, by the light's own word. NULL: none.
    effect                   TEXT CONSTRAINT house_scene_light_effect_limit CHECK (length(effect) >= 1),
    -- ---- the color, by the one form that the light's color mode says
    -- What sets the color, by Home Assistant's word. NULL: the light is off, or it gave no mode.
    color_mode               TEXT CONSTRAINT house_scene_light_color_mode_words CHECK (color_mode IN ('onoff', 'brightness', 'color_temp', 'hs', 'xy', 'rgb', 'rgbw', 'rgbww', 'white')),
    -- The color temperature. NULL: the mode is not 'color_temp'.
    color_temperature_kelvin INTEGER CONSTRAINT house_scene_light_color_temperature_kelvin_limit CHECK (color_temperature_kelvin BETWEEN 1000 AND 12000),
    -- The hue. NULL: the mode is not 'hs'.
    hue_degrees              REAL CONSTRAINT house_scene_light_hue_degrees_limit CHECK (hue_degrees BETWEEN 0 AND 360),
    -- The saturation.
    saturation_fraction      REAL CONSTRAINT house_scene_light_saturation_fraction_limit CHECK (saturation_fraction BETWEEN 0 AND 1),
    -- The x of the color in the CIE 1931 color space. NULL: the mode is not 'xy'.
    chromaticity_x           REAL CONSTRAINT house_scene_light_chromaticity_x_limit CHECK (chromaticity_x BETWEEN 0 AND 1),
    -- The y of the color there.
    chromaticity_y           REAL CONSTRAINT house_scene_light_chromaticity_y_limit CHECK (chromaticity_y BETWEEN 0 AND 1),
    -- The red, the green and the blue as one color. NULL: the mode is not 'rgb', 'rgbw' or 'rgbww'.
    rgb_color                TEXT CONSTRAINT house_scene_light_rgb_color_form CHECK (rgb_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The white of a light with one white LED. NULL: the mode is not 'rgbw'.
    white_fraction           REAL CONSTRAINT house_scene_light_white_fraction_limit CHECK (white_fraction BETWEEN 0 AND 1),
    -- The cold white of a light with two white LEDs. NULL: the mode is not 'rgbww'.
    cold_white_fraction      REAL CONSTRAINT house_scene_light_cold_white_fraction_limit CHECK (cold_white_fraction BETWEEN 0 AND 1),
    -- The warm white of that light.
    warm_white_fraction      REAL CONSTRAINT house_scene_light_warm_white_fraction_limit CHECK (warm_white_fraction BETWEEN 0 AND 1),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A scene has each light only once.
    PRIMARY KEY (house_scene_id, entity_id),
    -- It holds the domain too, so a scene switches no other entity as a light.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- A light that is off has no brightness, no effect and no color.
    CONSTRAINT house_scene_light_off_has_no_state
        CHECK (is_on = 1 OR (brightness_fraction IS NULL AND effect IS NULL AND color_mode IS NULL)),
    -- A color in one form has all numbers of that form.
    CONSTRAINT house_scene_light_color_complete
        CHECK ((hue_degrees IS NULL) = (saturation_fraction IS NULL) AND (chromaticity_x IS NULL) = (chromaticity_y IS NULL)
               AND (cold_white_fraction IS NULL) = (warm_white_fraction IS NULL)),
    -- The row holds the color in the one form that its mode names.
    CONSTRAINT house_scene_light_color_fits_mode
        CHECK ((color_temperature_kelvin IS NOT NULL) = (ifnull(color_mode, '') = 'color_temp')
               AND (hue_degrees IS NOT NULL) = (ifnull(color_mode, '') = 'hs')
               AND (chromaticity_x IS NOT NULL) = (ifnull(color_mode, '') = 'xy')
               AND (rgb_color IS NOT NULL) = (ifnull(color_mode, '') IN ('rgb', 'rgbw', 'rgbww'))
               AND (white_fraction IS NOT NULL) = (ifnull(color_mode, '') = 'rgbw')
               AND (cold_white_fraction IS NOT NULL) = (ifnull(color_mode, '') = 'rgbww'))
) STRICT, WITHOUT ROWID;

-- The state of one fan in a scene.
CREATE TABLE house_scene_fan (
    -- The scene.
    house_scene_id INTEGER NOT NULL REFERENCES house_scene (id) ON DELETE CASCADE,
    -- The fan.
    entity_id      INTEGER NOT NULL,
    -- The domain of that entity. The one value refuses an entity of another domain.
    entity_domain  TEXT NOT NULL DEFAULT 'fan' CONSTRAINT house_scene_fan_entity_domain_words CHECK (entity_domain IN ('fan')),
    -- 1: the fan is on.
    is_on          INTEGER NOT NULL CHECK (is_on IN (0, 1)),
    -- The speed, where 1 is the highest one. NULL: the fan is off, or it has one speed.
    speed_fraction REAL CONSTRAINT house_scene_fan_speed_fraction_limit CHECK (speed_fraction BETWEEN 0 AND 1),
    -- The mode of the fan, by the fan's own word, such as `auto`. NULL: none.
    preset_mode    TEXT CONSTRAINT house_scene_fan_preset_mode_limit CHECK (length(preset_mode) >= 1),
    -- 1: the fan turns from side to side. NULL: the fan is off, or it cannot do that.
    oscillating    INTEGER CHECK (oscillating IN (0, 1)),
    -- The direction in which the blades turn. NULL: the fan is off, or it has one direction.
    direction      TEXT CONSTRAINT house_scene_fan_direction_words CHECK (direction IN ('forward', 'reverse')),
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A scene has each fan only once.
    PRIMARY KEY (house_scene_id, entity_id),
    -- It holds the domain too, so a scene switches no other entity as a fan.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- A fan that is off has no speed, no preset and no direction.
    CONSTRAINT house_scene_fan_off_has_no_state
        CHECK (is_on = 1 OR (speed_fraction IS NULL AND preset_mode IS NULL AND oscillating IS NULL AND direction IS NULL))
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ the lights that PadSpan switches
-- These tables hold what a person set up. The bridge reads them and switches the lights. The bridge keeps the present state
-- in its own stores: the brightness and the color of a light or a group, the last wake-up and the last bedtime of a group,
-- the last command to a WLED light with its result, and which lights somebody turned off by hand.

-- The lights of one room that PadSpan turns on and off as people move. A device that switches them has a 1 in
-- `device.switches_room_lights`. A room with no row: PadSpan switches no light in it. Whether PadSpan does this at all is a
-- setting. The rule of a retired room does nothing until the room is reactivated.
CREATE TABLE light_room_rule (
    -- The room.
    room_id                         INTEGER PRIMARY KEY REFERENCES room (id) ON DELETE RESTRICT,
    -- The time from which the room is empty until PadSpan turns its lights off.
    off_delay_s                     INTEGER NOT NULL DEFAULT 120 CONSTRAINT light_room_rule_off_delay_s_limit CHECK (off_delay_s BETWEEN 30 AND 3600),
    -- When PadSpan turns the lights on: always, only after sunset, or only while the light sensor is below its limit.
    turns_on_when                   TEXT NOT NULL DEFAULT 'always' CONSTRAINT light_room_rule_turns_on_when_words CHECK (turns_on_when IN ('always', 'after_sunset', 'below_illuminance_limit')),
    -- The light sensor, of the domain 'sensor'. NULL: the rule uses none.
    illuminance_sensor_id           INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The illuminance at that sensor below which PadSpan turns the lights on.
    illuminance_limit_lux           REAL CONSTRAINT light_room_rule_illuminance_limit_lux_limit CHECK (illuminance_limit_lux > 0),
    -- The start of the hours in which PadSpan turns no light on, as minutes after midnight in local time. The span can pass
    -- midnight. NULL in both columns: no quiet hours.
    quiet_hours_start_minute_of_day INTEGER CONSTRAINT light_room_rule_quiet_hours_start_minute_of_day_limit CHECK (quiet_hours_start_minute_of_day BETWEEN 0 AND 1439),
    -- The end of these hours, as minutes after midnight in local time.
    quiet_hours_end_minute_of_day   INTEGER CONSTRAINT light_room_rule_quiet_hours_end_minute_of_day_limit CHECK (quiet_hours_end_minute_of_day BETWEEN 0 AND 1439),
    created_ms                      INTEGER NOT NULL,
    created_by                      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                      INTEGER NOT NULL,
    updated_by                      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A rule by the light in the room names its sensor and its limit.
    CONSTRAINT light_room_rule_illuminance_complete
        CHECK ((turns_on_when = 'below_illuminance_limit') = (illuminance_sensor_id IS NOT NULL) AND (illuminance_sensor_id IS NULL) = (illuminance_limit_lux IS NULL)),
    -- Quiet hours have a start and an end.
    CONSTRAINT light_room_rule_quiet_hours_complete CHECK ((quiet_hours_start_minute_of_day IS NULL) = (quiet_hours_end_minute_of_day IS NULL))
) STRICT;

-- A light, a switch or a motion sensor of such a rule. One light can be in the rules of two rooms, such as a light in the
-- opening between them. PadSpan then turns it off when both rooms are empty.
CREATE TABLE light_room_rule_entity (
    -- The room of the rule.
    room_id       INTEGER NOT NULL REFERENCES light_room_rule (room_id) ON DELETE CASCADE ON UPDATE CASCADE,
    -- The entity.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity. The rule turns a light or a switch on and off. With a motion sensor, it turns the light on
    -- sooner.
    entity_domain TEXT NOT NULL CONSTRAINT light_room_rule_entity_entity_domain_words CHECK (entity_domain IN ('light', 'switch', 'binary_sensor')),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The rule of a room lists each entity only once.
    PRIMARY KEY (room_id, entity_id),
    -- It holds the domain too, so the rule switches no other type of entity.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- A day curve: how bright and how warm a light is at each time of the day. Several light groups can use the same curve, so a
-- person can change the light of the whole house in one place. A room that needs something else, such as a bedroom, has its
-- own curve. The brightness is at its highest all day, and it falls from sunset to the middle of the night.
-- The color temperature rises from sunrise to midday and falls to sunset. The shape comes from Adaptive Lighting.
--
-- The row with no name is the standard curve. The engine creates it with the first light group, from the defaults below, and
-- a person can change it.
CREATE TABLE light_day_curve (
    -- The key of the row.
    id                                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the curve. NULL: the standard curve of the house.
    name                                    TEXT CONSTRAINT light_day_curve_name_limit CHECK (length(name) >= 1),
    -- The brightness from sunrise to sunset. 1 is the full brightness of a light.
    day_brightness_fraction                 REAL NOT NULL DEFAULT 1 CONSTRAINT light_day_curve_day_brightness_fraction_limit CHECK (day_brightness_fraction BETWEEN 0.01 AND 1),
    -- The brightness in the middle of the night.
    night_brightness_fraction               REAL NOT NULL DEFAULT 0.25 CONSTRAINT light_day_curve_night_brightness_fraction_limit CHECK (night_brightness_fraction BETWEEN 0.01 AND 1),
    -- The color temperature at midday.
    midday_color_temperature_kelvin         INTEGER NOT NULL DEFAULT 5000 CONSTRAINT light_day_curve_midday_color_temperature_kelvin_limit CHECK (midday_color_temperature_kelvin BETWEEN 1500 AND 9000),
    -- The color temperature at sunrise and at sunset.
    sunrise_sunset_color_temperature_kelvin INTEGER NOT NULL DEFAULT 2200 CONSTRAINT light_day_curve_sunrise_sunset_color_temperature_kelvin_limit CHECK (sunrise_sunset_color_temperature_kelvin BETWEEN 1500 AND 9000),
    -- ---- the dim and warm setting: a wake-up starts at it, a bedtime ends at it, and a night light has it. After sunset,
    -- ---- the color of the curve goes to it until the middle of the night.
    -- The brightness.
    dim_warm_brightness_fraction            REAL NOT NULL DEFAULT 0.05 CONSTRAINT light_day_curve_dim_warm_brightness_fraction_limit CHECK (dim_warm_brightness_fraction BETWEEN 0.01 AND 1),
    -- The color temperature.
    dim_warm_color_temperature_kelvin       INTEGER NOT NULL DEFAULT 2000 CONSTRAINT light_day_curve_dim_warm_color_temperature_kelvin_limit CHECK (dim_warm_color_temperature_kelvin BETWEEN 1500 AND 9000),
    created_ms                              INTEGER NOT NULL,
    created_by                              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                              INTEGER NOT NULL,
    updated_by                              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The night is not brighter than the day.
    CONSTRAINT light_day_curve_brightness_in_order CHECK (night_brightness_fraction <= day_brightness_fraction),
    -- The light at sunrise and at sunset is not colder than at midday.
    CONSTRAINT light_day_curve_color_in_order CHECK (sunrise_sunset_color_temperature_kelvin <= midday_color_temperature_kelvin)
) STRICT;
-- The house has one standard curve.
CREATE UNIQUE INDEX light_day_curve_standard ON light_day_curve ((name IS NULL)) WHERE name IS NULL;

-- When the day of a curve starts or ends, where a person set it. An end with no row is the sun's own time.
CREATE TABLE light_day_curve_sun_event (
    -- The curve.
    light_day_curve_id     INTEGER NOT NULL REFERENCES light_day_curve (id) ON DELETE CASCADE,
    -- Which end of the day it is.
    sun_event              TEXT NOT NULL CONSTRAINT light_day_curve_sun_event_sun_event_words CHECK (sun_event IN ('sunrise', 'sunset')),
    -- A fixed time in place of the sun's, as minutes after midnight in local time. NULL: the sun's time, by the next three.
    fixed_minute_of_day    INTEGER CONSTRAINT light_day_curve_sun_event_fixed_minute_of_day_limit CHECK (fixed_minute_of_day BETWEEN 0 AND 1439),
    -- The offset from the sun's time to this end of the day. Below 0: before it.
    offset_s               INTEGER NOT NULL DEFAULT 0 CONSTRAINT light_day_curve_sun_event_offset_s_limit CHECK (offset_s BETWEEN -10800 AND 10800),
    -- The earliest time that counts, such as for a dawn at five in summer. NULL: no limit.
    earliest_minute_of_day INTEGER CONSTRAINT light_day_curve_sun_event_earliest_minute_of_day_limit CHECK (earliest_minute_of_day BETWEEN 0 AND 1439),
    -- The latest time that counts. NULL: no limit.
    latest_minute_of_day   INTEGER CONSTRAINT light_day_curve_sun_event_latest_minute_of_day_limit CHECK (latest_minute_of_day BETWEEN 0 AND 1439),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A curve has one row for the sunrise and one for the sunset.
    PRIMARY KEY (light_day_curve_id, sun_event),
    -- A fixed time follows no sun, so it has no offset and no limits.
    CONSTRAINT light_day_curve_sun_event_fixed_time_stands_alone
        CHECK (fixed_minute_of_day IS NULL OR (offset_s = 0 AND earliest_minute_of_day IS NULL AND latest_minute_of_day IS NULL)),
    -- An end that follows the sun with no change needs no row.
    CONSTRAINT light_day_curve_sun_event_states_something
        CHECK (fixed_minute_of_day IS NOT NULL OR offset_s <> 0 OR earliest_minute_of_day IS NOT NULL OR latest_minute_of_day IS NOT NULL),
    -- The earliest time is not after the latest one.
    CONSTRAINT light_day_curve_sun_event_limits_in_order
        CHECK (earliest_minute_of_day IS NULL OR latest_minute_of_day IS NULL OR earliest_minute_of_day <= latest_minute_of_day)
) STRICT, WITHOUT ROWID;

-- A light group: several smart bulbs that work as one light in Home Assistant, with the wall control that feeds them. Its
-- wake-up and its bedtime have tables of their own, because most groups have none.
CREATE TABLE light_group (
    -- The key of the row. The group's light in Home Assistant takes its unique id from it.
    id                              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the group.
    name                            TEXT NOT NULL CONSTRAINT light_group_name_limit CHECK (length(name) >= 1),
    -- The wall control: the dimmer or the switch that feeds the bulbs. NULL: none feeds them.
    wall_control_id                 INTEGER,
    -- The domain of that entity.
    wall_control_domain             TEXT CONSTRAINT light_group_wall_control_domain_words CHECK (wall_control_domain IN ('light', 'switch')),
    -- What off does. 'bulbs_off': it turns the bulbs off. 'wall_control_off': it turns the wall control off.
    off_action                      TEXT NOT NULL DEFAULT 'bulbs_off' CONSTRAINT light_group_off_action_words CHECK (off_action IN ('bulbs_off', 'wall_control_off')),
    -- 1: the lights with the role 'color_only' also follow the brightness of the day.
    color_only_follows_brightness   INTEGER NOT NULL DEFAULT 0 CHECK (color_only_follows_brightness IN (0, 1)),
    -- ---- the light of the day
    -- The curve of the day (`light_day_curve`). It also gives the dim and warm setting of the wake-up, the bedtime and the
    -- night light, so each group has one, also when it does not follow the day.
    light_day_curve_id              INTEGER NOT NULL REFERENCES light_day_curve (id) ON DELETE RESTRICT,
    -- 1: the group follows the curve. It is cool and bright at midday, warm at sunrise and sunset, and dim at night.
    follows_day                     INTEGER NOT NULL DEFAULT 0 CHECK (follows_day IN (0, 1)),
    -- After how long the group follows the day again, when a person changed the brightness or the color by hand. NULL: when
    -- the group turns on the next time.
    hand_change_ends_after_s        INTEGER CONSTRAINT light_group_hand_change_ends_after_s_limit CHECK (hand_change_ends_after_s BETWEEN 60 AND 86400),
    -- 1: the group keeps a color that a person set by hand for the day, also over off and on. It ends at four in the
    -- morning.
    hand_color_stays_for_day        INTEGER NOT NULL DEFAULT 0 CHECK (hand_color_stays_for_day IN (0, 1)),
    -- ---- the night light: a group that somebody turns on in these hours starts at the dim and warm setting of its curve
    -- The start of the hours, as minutes after midnight in local time. The span can pass midnight. NULL in both: none.
    night_light_start_minute_of_day INTEGER CONSTRAINT light_group_night_light_start_minute_of_day_limit CHECK (night_light_start_minute_of_day BETWEEN 0 AND 1439),
    -- The end of the hours.
    night_light_end_minute_of_day   INTEGER CONSTRAINT light_group_night_light_end_minute_of_day_limit CHECK (night_light_end_minute_of_day BETWEEN 0 AND 1439),
    created_ms                      INTEGER NOT NULL,
    created_by                      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                      INTEGER NOT NULL,
    updated_by                      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A wall control has its entity and that entity's domain.
    CONSTRAINT light_group_wall_control_complete CHECK ((wall_control_id IS NULL) = (wall_control_domain IS NULL)),
    -- A group can switch off at the wall only with a wall control.
    CONSTRAINT light_group_wall_control_off_needs_entity CHECK (off_action <> 'wall_control_off' OR wall_control_id IS NOT NULL),
    -- The hours of the night light have a start and an end.
    CONSTRAINT light_group_night_light_complete CHECK ((night_light_start_minute_of_day IS NULL) = (night_light_end_minute_of_day IS NULL)),
    -- It includes the domain, so the group can switch only a light or a switch.
    FOREIGN KEY (wall_control_id, wall_control_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- A member of a light group. A light is in one group at most.
CREATE TABLE light_group_member (
    -- The light.
    entity_id       INTEGER PRIMARY KEY,
    -- The domain of that entity. Only an entity of this domain can have a row here.
    entity_domain   TEXT NOT NULL DEFAULT 'light' CONSTRAINT light_group_member_entity_domain_words CHECK (entity_domain IN ('light')),
    -- The group.
    light_group_id  INTEGER NOT NULL REFERENCES light_group (id) ON DELETE CASCADE,
    -- 'bulb': the light is part of the group, and the group switches it. 'color_only': the light only gets the color of the
    -- group, and it is turned on and off separately.
    member_role     TEXT NOT NULL CONSTRAINT light_group_member_member_role_words CHECK (member_role IN ('bulb', 'color_only')),
    -- ---- only for a light with the role 'color_only'
    -- The wall control that gives the light its power. PadSpan never switches it. It only reads it, to know when the light
    -- can answer again. NULL: none, or the light is a bulb of the group.
    wall_control_id INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A bulb uses the wall control of the group. Only a light with the role 'color_only' can have its own.
    CONSTRAINT light_group_member_wall_control_needs_role CHECK (member_role = 'color_only' OR wall_control_id IS NULL),
    -- It includes the domain, so a group can have only lights.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- The wake-up of a group: the light fades up from the group's dim and warm setting. A group with no row has none.
CREATE TABLE light_group_wake_up (
    -- The group.
    light_group_id           INTEGER PRIMARY KEY REFERENCES light_group (id) ON DELETE CASCADE,
    -- 0: a person disabled the wake-up, and it keeps its times.
    enabled                  INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    -- How long the light fades up. It is full at the time of the wake-up.
    fade_s                   INTEGER NOT NULL DEFAULT 1800 CONSTRAINT light_group_wake_up_fade_s_limit CHECK (fade_s BETWEEN 60 AND 5400),
    -- The brightness at the end of the fade.
    brightness_fraction      REAL NOT NULL DEFAULT 1 CONSTRAINT light_group_wake_up_brightness_fraction_limit CHECK (brightness_fraction BETWEEN 0.01 AND 1),
    -- The color temperature at the end of the fade.
    color_temperature_kelvin INTEGER NOT NULL DEFAULT 4000 CONSTRAINT light_group_wake_up_color_temperature_kelvin_limit CHECK (color_temperature_kelvin BETWEEN 1500 AND 9000),
    -- How long the group keeps that light before it follows the day again. NULL: until somebody turns it off.
    light_stays_s            INTEGER DEFAULT 3600 CONSTRAINT light_group_wake_up_light_stays_s_limit CHECK (light_stays_s BETWEEN 60 AND 43200),
    -- The start of the local day whose wake-up a person skipped. After that day, the value has no effect. NULL: none.
    skipped_day_start_ms     INTEGER,
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The time of a wake-up on one day of the week. A day with no row has none.
CREATE TABLE light_group_wake_up_weekday (
    -- The group of the wake-up.
    light_group_id INTEGER NOT NULL REFERENCES light_group_wake_up (light_group_id) ON DELETE CASCADE,
    -- The day of the week, from 0 for Monday to 6 for Sunday.
    weekday        INTEGER NOT NULL CONSTRAINT light_group_wake_up_weekday_weekday_limit CHECK (weekday BETWEEN 0 AND 6),
    -- The time at which the light is full, as minutes after midnight in local time.
    minute_of_day  INTEGER NOT NULL CONSTRAINT light_group_wake_up_weekday_minute_of_day_limit CHECK (minute_of_day BETWEEN 0 AND 1439),
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A wake-up can have only one time for each weekday.
    PRIMARY KEY (light_group_id, weekday)
) STRICT, WITHOUT ROWID;

-- The bedtime of a group: a group that is on fades to its dim and warm setting. A group with no row has none.
CREATE TABLE light_group_bedtime (
    -- The group.
    light_group_id INTEGER PRIMARY KEY REFERENCES light_group (id) ON DELETE CASCADE,
    -- 0: a person disabled the bedtime, and it keeps its times.
    enabled        INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    -- How long the group fades, from the time of the bedtime.
    fade_s         INTEGER NOT NULL DEFAULT 1800 CONSTRAINT light_group_bedtime_fade_s_limit CHECK (fade_s BETWEEN 60 AND 7200),
    -- 1: the group turns off at the end of the fade. 0: it keeps the dim and warm setting.
    turns_off      INTEGER NOT NULL DEFAULT 1 CHECK (turns_off IN (0, 1)),
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The time of a bedtime on one day of the week. A day with no row has none.
CREATE TABLE light_group_bedtime_weekday (
    -- The group of the bedtime.
    light_group_id INTEGER NOT NULL REFERENCES light_group_bedtime (light_group_id) ON DELETE CASCADE,
    -- The day of the week, from 0 for Monday to 6 for Sunday.
    weekday        INTEGER NOT NULL CONSTRAINT light_group_bedtime_weekday_weekday_limit CHECK (weekday BETWEEN 0 AND 6),
    -- The time at which the fade starts, as minutes after midnight in local time.
    minute_of_day  INTEGER NOT NULL CONSTRAINT light_group_bedtime_weekday_minute_of_day_limit CHECK (minute_of_day BETWEEN 0 AND 1439),
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A bedtime can have only one time for each weekday.
    PRIMARY KEY (light_group_id, weekday)
) STRICT, WITHOUT ROWID;

-- WLED lights that act as one light.
CREATE TABLE light_wled_group (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the group.
    name       TEXT NOT NULL CONSTRAINT light_wled_group_name_limit CHECK (length(name) >= 1),
    -- The sync group of WLED that is this group's own, and no other group has it. The sync of WLED then controls the group
    -- and keeps its lights equal. NULL: PadSpan does that.
    sync_group INTEGER UNIQUE CONSTRAINT light_wled_group_sync_group_limit CHECK (sync_group BETWEEN 1 AND 8),
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A WLED light: one controller with its LEDs. Home Assistant can have several light entities for it, one for each part of
-- the LEDs, and they change with these parts. So the row holds the controller's address and references no entity. The bridge
-- finds the entities by the address, through the WLED integration of Home Assistant.
CREATE TABLE light_wled (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The hardware address of the controller, which no other light has. It stays the same when the light gets another
    -- network address.
    mac_address         TEXT NOT NULL UNIQUE CONSTRAINT light_wled_mac_address_form CHECK (mac_address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The group. NULL: the light is in none.
    light_wled_group_id INTEGER REFERENCES light_wled_group (id) ON DELETE RESTRICT,
    -- 1: the other lights of the group follow this one, where the sync of WLED controls the group.
    leads_group         INTEGER NOT NULL DEFAULT 0 CHECK (leads_group IN (0, 1)),
    -- 1: the sync of WLED itself controls the light. 0: PadSpan controls it. NULL: the light is in a group, and
    -- `light_wled_group.sync_group` says it. Before the engine deletes a group, it clears the group of each of its lights
    -- and sets the mark here.
    wled_sync_controls  INTEGER CHECK (wled_sync_controls IN (0, 1)),
    -- 1: PadSpan sets the light's newest state again when something else turns the light on, such as a voice command.
    sets_state_again    INTEGER NOT NULL DEFAULT 1 CHECK (sets_state_again IN (0, 1)),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The group says what controls its lights. Only a light without a group says it itself.
    CONSTRAINT light_wled_control_fits_group CHECK ((light_wled_group_id IS NULL) = (wled_sync_controls IS NOT NULL)),
    -- Only a light in a group can lead.
    CONSTRAINT light_wled_leader_needs_group CHECK (leads_group = 0 OR light_wled_group_id IS NOT NULL)
) STRICT;
-- One light leads a group at most.
CREATE UNIQUE INDEX light_wled_leader ON light_wled (light_wled_group_id) WHERE leads_group = 1;

-- The sync settings that a WLED light had before PadSpan took control of it, for itself or for a group. The bridge reads
-- them from the light. They are a fact about the light and not a choice of a person, so no undo changes them. When PadSpan
-- no longer controls the light, the bridge sets them in the light again, and the engine then deletes the row. So a light
-- that PadSpan never controlled has no row. The engine creates the row before the bridge changes the light, and a light with
-- a row refuses its delete. So nothing deletes the settings before the light has them again.
CREATE TABLE light_wled_original_sync (
    -- The light.
    light_wled_id        INTEGER PRIMARY KEY REFERENCES light_wled (id) ON DELETE RESTRICT,
    -- The settings, as WLED gives them.
    sync_settings        TEXT NOT NULL CHECK (json_valid(sync_settings)),
    -- 1: the light still has these settings. It refused the change, or the bridge did not ask, because the controller has a
    -- device on its I2C bus. The light then syncs again after a restart. So the bridge switches the sync off with each
    -- command, and at the end it sets nothing.
    light_keeps_settings INTEGER NOT NULL DEFAULT 0 CHECK (light_keeps_settings IN (0, 1)),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A state that a person saved for a WLED light. PadSpan sets the newest one each time it turns the light on. A person can
-- choose one of the 5 before it again, and the engine deletes each older one. The last command to the light is another fact,
-- and the bridge has it.
CREATE TABLE light_wled_state (
    -- The light.
    light_wled_id INTEGER NOT NULL REFERENCES light_wled (id) ON DELETE CASCADE,
    -- The time at which the person saved the state.
    saved_ms      INTEGER NOT NULL,
    -- The state, as WLED gives it: each part of the light with its LEDs, its color, its white, its effect with all settings,
    -- its brightness and its fade. It also says what can stop the state from coming back the same, such as a palette that
    -- changes by chance, a playlist, or another program that controlled the light. The bridge reads it whole.
    saved_state   TEXT NOT NULL CHECK (json_valid(saved_state)),
    -- The LED setup of the light at that time, as WLED gives it, with the version of WLED. Once each day, the bridge
    -- compares the light with it.
    led_setup     TEXT NOT NULL CHECK (json_valid(led_setup)),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The states of a light, in the order of time.
    PRIMARY KEY (light_wled_id, saved_ms)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what the relay wizard built

-- A door opener, a lock or a light that the client's relay wizard created in Home Assistant from relays. The rows are the
-- record of what the wizard created, so that a person can delete each part of it and nothing else. The relays, the times,
-- the class of the cover, its sensor and its name are in Home Assistant. They are not here too, because a person can change
-- them there.
--
-- The engine creates the row before the wizard creates the first part, and each part gets its row at once. So after a stop
-- in the middle, a person can still delete each part that exists.
CREATE TABLE relay_build (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The entity that the wizard created and that a person uses, such as a cover or a script. Two builds never share one.
    -- NULL: the wizard did not create it yet.
    entity_id  INTEGER UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- 'momentary_opener': a pulse opens and closes, as at a garage door. 'two_direction_opener': one relay for each
    -- direction, as at a blind. 'momentary_lock': an electric door strike. 'relay_light': a light behind a relay.
    build_type TEXT NOT NULL CONSTRAINT relay_build_build_type_words CHECK (build_type IN ('momentary_opener', 'two_direction_opener', 'momentary_lock', 'relay_light')),
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A thing that the wizard created in Home Assistant for a build. A person deletes it with the build.
CREATE TABLE relay_build_part (
    -- The build.
    relay_build_id    INTEGER NOT NULL REFERENCES relay_build (id) ON DELETE CASCADE,
    -- 'script', 'automation' and 'helper': the id of its configuration. 'template_entry': the id of the configuration
    -- entry that holds the template entity.
    part_type         TEXT NOT NULL CONSTRAINT relay_build_part_part_type_words CHECK (part_type IN ('script', 'automation', 'helper', 'template_entry')),
    -- The id in Home Assistant. It is not an entity id, so it stays the same when a person gives the entity another id.
    home_assistant_id TEXT NOT NULL CONSTRAINT relay_build_part_home_assistant_id_limit CHECK (length(home_assistant_id) >= 1),
    created_ms        INTEGER NOT NULL,
    created_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms        INTEGER NOT NULL,
    updated_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A build has each part only once.
    PRIMARY KEY (relay_build_id, part_type, home_assistant_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 10. The calibration

-- One sender whose signal the calibration points measured. The radio model computes the signal strength at 1m of each sender
-- from the points of that sender (`calibration_radio_sender_signal_strength`), so the points of a deleted device keep one
-- sender. The engine deletes a sender with no device and no point. The upgrade creates two senders for old points that name
-- no device: one for the points of vacuums, and one for all others.
CREATE TABLE calibration_sender (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that sends. A device is one sender. NULL: the device was deleted, or an old point names none.
    device_id  INTEGER UNIQUE REFERENCES device (id) ON DELETE SET NULL,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A walk of a person who carried a sender, so that the engine could measure its signal at several places. The walk groups
-- its calibration points, so a person can see what one walk changed, and delete it whole. When the last point of a walk is
-- deleted, the engine deletes the walk too.
CREATE TABLE calibration_walk (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- How the engine knew the places. 'room': the person said the room and walked through it. A new walk in the same room
    -- replaces it. 'camera': the phone in the person's hand followed its own place with its camera, after the person lined
    -- up the drawn house with the real walls. Such a walk can go through several rooms and floors, and it replaces no other
    -- walk.
    walk_type  TEXT NOT NULL CONSTRAINT calibration_walk_walk_type_words CHECK (walk_type IN ('room', 'camera')),
    -- The room through which the person walked. NULL: a walk with the camera, whose points have their measured places.
    room_id    INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A person starts a walk through a room by saying the room, and no other walk has one.
    CONSTRAINT calibration_walk_room_fits_type CHECK ((walk_type = 'room') = (room_id IS NOT NULL))
) STRICT;
-- The walks through a room, for the walk that replaces them. A room has more than one only after a merge of two rooms.
CREATE INDEX calibration_walk_by_room ON calibration_walk (room_id) WHERE room_id IS NOT NULL;

-- A calibration point: one known place in the house, with the signal strength that each scanner measured for a sender at
-- that place. The fit of each scanner and the match of a device's room read the points.
--
-- The engine creates no point at a provisional place, because its meters would be a guess. The room of a point is the room
-- that contains its place, so it is still right when somebody changes an outline.
--
-- A walk of a person gives several points (`calibration_walk`). A walk with the camera gives one point for each cube of 0.5m
-- through which the phone went, at the place and the height that the camera measured.
--
-- The points of a vacuum that are at the same spot of its map, 0.5m apart at most, count as one point. Each fit divides the
-- weight of each of these points by their number. The engine computes these groups at each fit, in the order of the ids. So
-- the groups are right even after a person deleted the points of an outing, and no row holds them.
CREATE TABLE calibration_point (
    -- The key of the row.
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    -- How the point was created. 'spot': a person stood at a spot. 'stationary_beacon': the engine's own measurement of a
    -- stationary beacon. 'walk': a walk of a person, which has its own row. 'beacon_tune': the tune of the house's beacons.
    -- 'vacuum': a vacuum.
    creation_method       TEXT NOT NULL DEFAULT 'spot' CONSTRAINT calibration_point_creation_method_words CHECK (creation_method IN ('spot', 'stationary_beacon', 'walk', 'beacon_tune', 'vacuum')),
    -- ---- the place
    -- The floor of the place. NULL: nothing says which floor, as at an old point from the upgrade.
    floor_id              INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room in which a person said they were at the measurement at a spot. It is a second fact beside the place, and the
    -- list of findings shows the points where the two say another room, because then an outline can be wrong. It is the room
    -- of the point only where the floor is not known. NULL: nobody said a room, as at a point of a stationary beacon or of a
    -- vacuum, or the point is from a walk, whose own row says the room.
    stated_room_id        INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    x_m                   REAL NOT NULL,
    -- The y of the place in the house.
    y_m                   REAL NOT NULL,
    -- The z of the place in the house: where the sender was during the measurement. NULL: the floor is not known. The fit
    -- then uses only the x and the y.
    z_m                   REAL CONSTRAINT calibration_point_z_m_limit CHECK (z_m BETWEEN -100 AND 600),
    -- 1: nobody gave the height of the sender, and the engine took the one that the house has for a carried device.
    z_is_provisional      INTEGER NOT NULL DEFAULT 0 CHECK (z_is_provisional IN (0, 1)),
    -- ---- the measurement
    -- The sender of the measured signal.
    calibration_sender_id INTEGER NOT NULL REFERENCES calibration_sender (id) ON DELETE RESTRICT,
    -- The time at which the engine measured the signal strengths.
    measured_ms           INTEGER NOT NULL,
    -- How much the point counts in a fit, as a fraction of a usual point. A person lowers it for one point on the Cleanup
    -- card. The fit multiplies it by the weight that the influence of the point's outing gives
    -- (`vacuum_outing.calibration_points_influence`). An old point of a vacuum with no known outing has its whole weight
    -- here.
    weight_fraction       REAL NOT NULL DEFAULT 1 CONSTRAINT calibration_point_weight_fraction_limit CHECK (weight_fraction BETWEEN 0.01 AND 1),
    -- ---- what the point belongs to
    -- The walk that gave the point. NULL: the point is from no walk.
    calibration_walk_id   INTEGER REFERENCES calibration_walk (id) ON DELETE CASCADE,
    -- The outing that the point belongs to. A person can delete the points of one outing. NULL: the point belongs to no
    -- outing.
    vacuum_outing_id      INTEGER REFERENCES vacuum_outing (id) ON DELETE RESTRICT,
    -- The standstill that gave the point. A standstill gives one point at most. NULL: not known, or the point is from no
    -- outing.
    vacuum_standstill_id  INTEGER,
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The height of a sender counts only where the floor is known.
    CONSTRAINT calibration_point_z_needs_floor CHECK ((z_m IS NULL) = (floor_id IS NULL)),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT calibration_point_provisional_needs_z CHECK (z_is_provisional = 0 OR z_m IS NOT NULL),
    -- A standstill that gave a point was in an outing.
    CONSTRAINT calibration_point_standstill_needs_outing CHECK (vacuum_standstill_id IS NULL OR vacuum_outing_id IS NOT NULL),
    -- Only the points of a walk have a walk, and each of them has one.
    CONSTRAINT calibration_point_walk_fits_method CHECK ((creation_method = 'walk') = (calibration_walk_id IS NOT NULL)),
    -- The room of a walk is stored once, in the row of the walk.
    CONSTRAINT calibration_point_walk_has_the_room CHECK (calibration_walk_id IS NULL OR stated_room_id IS NULL),
    -- Only the points of a vacuum belong to an outing.
    CONSTRAINT calibration_point_outing_needs_vacuum CHECK (vacuum_outing_id IS NULL OR creation_method = 'vacuum'),
    -- It holds the outing too, so a point and its standstill have one outing.
    FOREIGN KEY (vacuum_standstill_id, vacuum_outing_id) REFERENCES vacuum_standstill (id, vacuum_outing_id) ON DELETE RESTRICT
) STRICT;
-- The points of a walk. Most points have none.
CREATE INDEX calibration_point_by_walk ON calibration_point (calibration_walk_id) WHERE calibration_walk_id IS NOT NULL;
-- The points at which a person said a room, for a merge of two rooms.
CREATE INDEX calibration_point_by_stated_room ON calibration_point (stated_room_id) WHERE stated_room_id IS NOT NULL;
-- The points of a sender, and the automatic ones among them.
CREATE INDEX calibration_point_by_sender ON calibration_point (calibration_sender_id, creation_method);
-- The points of an outing. Most points have none.
CREATE INDEX calibration_point_by_outing ON calibration_point (vacuum_outing_id) WHERE vacuum_outing_id IS NOT NULL;
-- A standstill gives one point at most.
CREATE UNIQUE INDEX calibration_point_by_standstill ON calibration_point (vacuum_standstill_id, vacuum_outing_id)
    WHERE vacuum_standstill_id IS NOT NULL;

-- What one scanner measured at one calibration point, with no offset. The engine retires a scanner with rows here and does
-- not delete it. When a person deletes a scanner's calibration, the engine deletes its rows and each point that then has
-- none. When a scanner gets another board or another antenna, a person types how much stronger or weaker it hears now. The
-- engine adds that number to the median and the mean of each row of the scanner, in one act. So the old points stay right,
-- and the scanner needs no second offset.
CREATE TABLE calibration_point_signal_strength (
    -- The point.
    calibration_point_id       INTEGER NOT NULL REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The scanner that measured.
    scanner_id                 INTEGER NOT NULL REFERENCES scanner (id) ON DELETE RESTRICT,
    -- The median of the signal strengths that the scanner measured. The fits and the matches read it, because one signal
    -- strength can be 20dB too low for a moment.
    median_rssi_dbm            REAL NOT NULL,
    -- The mean of those signal strengths. With the spread and the count, it gives the mean and the spread of several rows
    -- together.
    mean_rssi_dbm              REAL NOT NULL,
    -- The spread of those signal strengths, as their standard deviation.
    rssi_standard_deviation_db REAL NOT NULL CONSTRAINT calibration_point_signal_strength_rssi_standard_deviation_db_limit CHECK (rssi_standard_deviation_db >= 0),
    -- The count of those signal strengths.
    sample_count               INTEGER NOT NULL CONSTRAINT calibration_point_signal_strength_sample_count_limit CHECK (sample_count >= 1),
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A point has one signal strength for each scanner.
    PRIMARY KEY (calibration_point_id, scanner_id)
) STRICT, WITHOUT ROWID;
-- The rows of a scanner, for the delete of its calibration.
CREATE INDEX calibration_point_signal_strength_by_scanner ON calibration_point_signal_strength (scanner_id);

-- ------------------------------------------- what the engine computes from the calibration points

-- The signal strength at 1m of one sender in the radio model in use. A sender with no row: the model computed none for it.
CREATE TABLE calibration_radio_sender_signal_strength (
    -- The sender.
    calibration_sender_id      INTEGER PRIMARY KEY REFERENCES calibration_sender (id) ON DELETE CASCADE,
    -- The radio model that computed the value. A delete of the model deletes each row.
    calibration_radio_model_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_radio_model (id) ON DELETE CASCADE,
    -- The signal strength of the sender at 1m.
    rssi_at_1m_dbm             REAL NOT NULL,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The line of one scanner in the radio model in use. The line gives the signal strength for each distance, from the one at
-- 1m and the loss for each tenfold distance. Some models have no lines for the scanners. The table is then empty, and the
-- engine computes the line of each scanner from the calibration points at its start.
CREATE TABLE calibration_radio_scanner_line (
    -- The scanner.
    scanner_id                 INTEGER PRIMARY KEY REFERENCES scanner (id) ON DELETE CASCADE,
    -- The radio model that has the line. A delete of the model deletes each row.
    calibration_radio_model_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_radio_model (id) ON DELETE CASCADE,
    -- The signal strength that the line gives at a distance of 1m. The scanner's difference from the house is this value
    -- less `calibration_radio_model.house_rssi_at_1m_dbm`.
    rssi_at_1m_dbm             REAL NOT NULL,
    -- How much the signal strength falls for each tenfold distance.
    slope_db_per_decade        REAL NOT NULL,
    -- The count of visits that the line was computed from.
    visit_count                INTEGER NOT NULL CONSTRAINT calibration_radio_scanner_line_visit_count_limit CHECK (visit_count >= 0),
    -- How well the line fits the visits: the coefficient of determination, R squared. NULL: not computed.
    r_squared                  REAL,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The radio model in use: the answer of the last test of each type of model against the calibration points. The table has
-- one row, or none before the first test. The solver reads the row at each solve. The test keeps the type in use unless
-- another type is clearly better, and it runs some minutes after the engine's start. So the row holds what no computation at
-- the start gives. For a new model, the engine deletes the row and creates a new one. The delete also deletes the values of
-- the senders and the lines of the scanners, so no row belongs to another model.
CREATE TABLE calibration_radio_model (
    -- The key of the one row.
    id                               INTEGER PRIMARY KEY CHECK (id = 1),
    -- The type of model in use. A visit is one sender at one spot, however many calibration points it has there.
    -- 'default': the usual numbers, with no calibration. 'lines': one line for each scanner, through the calibration points.
    -- 'visits': the model of the visits of persons and stationary beacons. 'visits_vacuum': the same with the vacuums'
    -- visits. 'scale': the usual numbers, and the solver computes the signal strength at 1m of each device beside its place.
    -- 'stationary_beacons': the usual numbers, with a difference for each scanner from the stationary beacons.
    radio_model_type                 TEXT NOT NULL CONSTRAINT calibration_radio_model_radio_model_type_words CHECK (radio_model_type IN ('default', 'lines', 'visits', 'visits_vacuum', 'scale', 'stationary_beacons')),
    -- What the test decided. 'too_few_spots': it had too few test spots, and it kept the type in use. 'kept': it kept the
    -- type in use. 'better': another type was clearly better, and it is in use now.
    test_outcome                     TEXT NOT NULL CONSTRAINT calibration_radio_model_test_outcome_words CHECK (test_outcome IN ('too_few_spots', 'kept', 'better')),
    -- The count of visits that the model was computed from. NULL: the record of the model gives no count.
    visit_count                      INTEGER CONSTRAINT calibration_radio_model_visit_count_limit CHECK (visit_count >= 0),
    -- The usual signal strength at 1m of a sender in this house. NULL: the model gives none.
    house_rssi_at_1m_dbm             REAL,
    -- ---- what the model was computed from
    -- The hash of the inputs. The engine computes the model again when this value changes.
    input_sha256                     TEXT NOT NULL CONSTRAINT calibration_radio_model_input_sha256_form CHECK (length(input_sha256) = 64 AND input_sha256 NOT GLOB '*[^0-9a-f]*'),
    -- The time from which each answer of the solver changed for good. The room offsets of the vacuums learn only from
    -- standstills after it. NULL: no such time.
    locations_changed_since_ms       INTEGER,
    -- ---- the test of the types of model, for the Calibration page
    -- The count of test spots in a room with an outline, in the set of spots that decided.
    test_spot_count                  INTEGER NOT NULL DEFAULT 0 CONSTRAINT calibration_radio_model_test_spot_count_limit CHECK (test_spot_count >= 0),
    -- The count of those spots whose room the model in use found right.
    test_correct_room_count          INTEGER NOT NULL DEFAULT 0 CONSTRAINT calibration_radio_model_test_correct_room_count_limit CHECK (test_correct_room_count BETWEEN 0 AND test_spot_count),
    -- The count of those spots whose room the model in use before found right. NULL: there was no model before.
    test_previous_correct_room_count INTEGER CONSTRAINT calibration_radio_model_test_previous_correct_room_count_limit CHECK (test_previous_correct_room_count BETWEEN 0 AND test_spot_count),
    -- ---- the choice of the floor. The solver computes a score for each floor from three values: the signal strengths of
    -- ---- its two strongest scanners, how well this model explains all signal strengths from the best spot on that floor,
    -- ---- and the nearest calibration point. The best weights for these values differ from house to house, so the engine
    -- ---- learns them from the calibration points, together with this model. NULL in the outcome and the three counts: the
    -- ---- engine did not test the weights yet.
    -- What the test decided. 'too_few_spots': it had too few test spots. 'kept': the two strongest scanners are as good
    -- without the other values, and the solver uses only them. 'better': the learned weights are better, and the solver uses
    -- them.
    floor_test_outcome               TEXT CONSTRAINT calibration_radio_model_floor_test_outcome_words CHECK (floor_test_outcome IN ('too_few_spots', 'kept', 'better')),
    -- The count of calibration spots that the test had.
    floor_test_spot_count            INTEGER CONSTRAINT calibration_radio_model_floor_test_spot_count_limit CHECK (floor_test_spot_count >= 0),
    -- The count of those spots whose floor was right with only the two strongest scanners.
    floor_test_usual_correct_count   INTEGER CONSTRAINT calibration_radio_model_floor_test_usual_correct_count_limit CHECK (floor_test_usual_correct_count BETWEEN 0 AND floor_test_spot_count),
    -- The count of those spots whose floor the learned weights found right.
    floor_test_learned_correct_count INTEGER CONSTRAINT calibration_radio_model_floor_test_learned_correct_count_limit CHECK (floor_test_learned_correct_count BETWEEN 0 AND floor_test_spot_count),
    -- The learned weight of the floor's two strongest scanners. NULL in the three weights: the test learned none.
    strongest_scanners_weight        REAL CONSTRAINT calibration_radio_model_strongest_scanners_weight_limit CHECK (strongest_scanners_weight >= 0),
    -- The learned weight of the fit of each signal strength to this model.
    radio_fit_weight                 REAL CONSTRAINT calibration_radio_model_radio_fit_weight_limit CHECK (radio_fit_weight >= 0),
    -- The learned weight of the nearest calibration point.
    nearest_point_weight             REAL CONSTRAINT calibration_radio_model_nearest_point_weight_limit CHECK (nearest_point_weight >= 0),
    created_ms                       INTEGER NOT NULL,
    created_by                       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                       INTEGER NOT NULL,
    updated_by                       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The test of the floors has its outcome and its three counts, or it did not run.
    CONSTRAINT calibration_radio_model_floor_test_complete
        CHECK ((floor_test_outcome IS NULL) = (floor_test_spot_count IS NULL) AND (floor_test_spot_count IS NULL) = (floor_test_usual_correct_count IS NULL)
               AND (floor_test_usual_correct_count IS NULL) = (floor_test_learned_correct_count IS NULL)),
    -- The solver uses the three weights together.
    CONSTRAINT calibration_radio_model_weights_complete
        CHECK ((strongest_scanners_weight IS NULL) = (radio_fit_weight IS NULL) AND (radio_fit_weight IS NULL) = (nearest_point_weight IS NULL)),
    -- Better weights are in use, so the row holds them.
    CONSTRAINT calibration_radio_model_better_floor_needs_weights CHECK (ifnull(floor_test_outcome, '') <> 'better' OR radio_fit_weight IS NOT NULL)
) STRICT;

-- ====================================================================== 11. The history
-- The tables that grow with time. The engine deletes their old rows. In this script, `the retention` names that function.
--
-- The retention for the whole database. A limit with the word setting is a key of `setting`.
--
--   The rows                      Their limit                        What the engine keeps longer, and what holds it
--   ---------------------------   --------------------------------   ------------------------------------------------
--   history_rssi_report           a setting, 7 days at first         The signal of the newest 40 outings, and the signal in
--                                                                    each standstill of a vacuum for 24 months.
--   history_device_location       a setting, 30 days at first        The newest location of each device, until a person
--                                                                    deletes the device. The answers in each standstill of a
--                                                                    vacuum for 24 months, for the device of its address.
--   history_room_span             the limit of the locations         The newest span with a room of each device, until a
--                                                                    person deletes the device.
--   history_heard_span            a setting, 14 days at first        Nothing. CASCADE deletes its scanners.
--   identifier_address with no    a setting, 1 day at first          An address with a row in `history_heard_span`, in
--   device and no guess                                              `vacuum_outing` or in `vacuum_standstill`: RESTRICT.
--   identifier_address with a     the limit of the reports           The device's newest address, an address with the
--   device or a guess                                                proof 'first_address', 'person' or 'public', and an
--                                                                    address that a row of the line above references.
--   device not in `device_known`  the limit of the strangers         A merged device, by the line for it below. A capture
--                                                                    keeps its own rows.
--   identifier_advertised_
--   identity with no device       the limit of the acts              An identity that several devices share, because its row
--                                                                    holds the proof.
--   device that was merged        the limit of the acts              A device that the history, a capture or a stay
--                                                                    references. The engine keeps no newest row for it.
--   identifier_address_refusal    the newest 64 of a device          Nothing.
--   guest_stay that ended         a setting                          Nothing.
--   configuration_act             a setting, 365 days at first       Nothing. CASCADE deletes its changes.
--   floorplan_ai_session          the newest 10                      Each suggestion that a person called wrong.
--   floorplan_image that no       at once                            An image that a value in the history references.
--   floorplan references
--   capture that ended            a setting, 14 days at first        Nothing. CASCADE deletes each of its rows.
--   vacuum_outing_track           24 months                          Nothing.
--   vacuum_map_read               the newest 6 of a map              The first one since the line-up.
--   vacuum_wifi_signal_strength   the newest 2000 from standstills   Nothing.
--                                 and the newest 5000 others
--   vacuum_room_offset_batch      the newest 20                      Nothing. CASCADE deletes its offsets.
--   accuracy_occupancy_check      the newest 100                     Nothing.
--   accuracy_daily_statistic      none                               Each row. It is the summary of days that the
--                                                                    history no longer has.
--
-- The engine never deletes a row of `vacuum_outing` or `vacuum_standstill`. The history rows during an outing or a
-- standstill are kept longer than the others, and no foreign key can express that. So the engine excludes these periods when
-- it deletes old rows. A standstill whose signal strengths were deleted still counts as a standstill of its cell, but no
-- score uses it.
--
-- The engine deletes old rows in steps, because one device or one address can have several hundred thousand.
--
-- The engine creates a snapshot once each day when the rows changed, and also before an act that can lose something. The
-- snapshot holds the setup of the house with its history, and the results of the calibration. A Home Assistant backup holds
-- the whole file. A snapshot does not have the rows of these tables, and only this list names them:
--   - all tables of this part, because of their size. The snapshot still has the rows of `history_device_location` and
--     `history_room_span` that say where each device was last
--   - `capture` and all tables whose name starts with `capture_`, because of their size
--   - `vacuum_outing_track`, because of its size. The snapshot has the outings and the standstills
--   - all tables whose name starts with `guest_stay`. Otherwise a restore could bring back the name of a guest that a person
--     deleted
-- When the engine restores a snapshot, it takes the rows of these tables from the replaced file, if it can read that file.
-- When such a row references a scanner, a room or a floor that the snapshot does not have, the engine copies that row too
-- and retires it. A device with a running stay is a guest tag again, and the engine copies its row when the snapshot does
-- not have it. When the snapshot does not have another device, the engine does not copy the history of that device, and it
-- copies an ended stay of that device without the device. It does not copy the track of an outing that the snapshot does not
-- have.
--
-- A restore takes two more things from the replaced file, because they are about the present and not about the setup:
--   - the options of the vacation mode, so that a restore never changes a mode that runs: the `vacation_` settings, and
--     `entity.vacation_evening_light` for each entity that one of the two files has
--   - `light_wled_original_sync`, with the WLED light of each row. Otherwise nothing could give a light its own sync
--     settings again when PadSpan took control of it after the snapshot

-- One signal strength that one scanner measured for one address. `identifier_address` gives the device of the address. So a
-- merge of two devices, and its undo, update only the rows of the addresses, and no row here.
--
-- The key is the address, the time and the scanner, and the table stores its rows in the order of that key. So all rows of
-- an address are together and sorted by time, and the table needs no second index. The engine collects new rows in memory
-- and creates many in one transaction, because each address is on a different page of the file.
--
-- How many rows the engine creates, for each address and each scanner:
--   - one row for each 10s, for the addresses of a known device.
--   - one row for each second, for the tag of a vacuum in an outing and in a standstill on the dock. The engine computes
--     the mean, the spread and the count of a calibration point at the standstill from these rows and their
--     `advertisement_count`.
-- A capture has its own rows, in `capture_rssi_report`.
--
-- This is the largest table. Its foreign key to the scanner has no index, because every query names the address. Only the
-- delete of a scanner must read the whole table, and that is rare.
CREATE TABLE history_rssi_report (
    -- The address that the scanner heard.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The time of the report.
    reported_ms           INTEGER NOT NULL,
    -- The scanner that measured the signal strength.
    scanner_id            INTEGER NOT NULL REFERENCES scanner (id) ON DELETE RESTRICT,
    -- The signal strength as the scanner measured it, with no offset. A signal strength of 0 or of -127dBm means no signal,
    -- and the engine creates no row for it.
    rssi_dbm              REAL NOT NULL CONSTRAINT history_rssi_report_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- The count of advertisements that the row represents. The signal strength is then their median.
    advertisement_count   INTEGER NOT NULL DEFAULT 1 CONSTRAINT history_rssi_report_advertisement_count_limit CHECK (advertisement_count >= 1),
    -- The signal strengths of an address, in the order of time.
    PRIMARY KEY (identifier_address_id, reported_ms, scanner_id)
) STRICT, WITHOUT ROWID;

-- Where the solver placed a device at one time. The key is the device and the time, and the table stores its rows in the
-- order of that key. Every query names the device, so the table has no second index. The foreign keys to a floor and a room
-- have no index either, because a delete of such a row is rare. That delete reads the whole table once. The replay also
-- shows the scanner with the strongest signal at each place. It reads that from `history_rssi_report`, for as long as the
-- engine keeps the reports.
--
-- How many rows the engine creates. Each one is the solver's answer to at least one new signal strength of the device, so a
-- solve with no new signal strength creates none:
--   - one row for each 10s, for a known device. `history_room_span` also
--     has the changes of room between two rows. For a stationary beacon, the rows show the error of the solver. It has no
--     span, because it is always in the room of its place.
--   - one row for each solve, for the tag of a vacuum in an outing and in a standstill on the dock.
--
-- Other tables hold the other kinds of place. `house_object` has the place that a person gave a device, and no solve updates
-- it. `vacuum_outing_track` and `vacuum_standstill` have the places that a vacuum measured. `capture_device_location` has
-- the answers during a capture.
--
-- The newest row of a device says at which place it was last, and its newest span with a room says in which room
-- (`history_room_span`). The Lost and Found screen reads both, and the tracker reads the last room. The engine never deletes
-- these two rows because of their age, so no other table needs to hold a last place or a last room.
--
-- A device that is away gets no new rows, so its newest row says when it left. The engine also creates no row when the
-- solver found no floor, no room and no place. It collects new rows in memory and creates many in one transaction, as it
-- does for `history_rssi_report`.
CREATE TABLE history_device_location (
    -- The device.
    device_id                INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The time of the solve.
    solved_ms                INTEGER NOT NULL,
    -- The floor of the place. NULL: the solver gave no floor.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of this one answer, before the solver's delay for a change of room. Only `history_room_span` holds the room
    -- that the screens showed at that time. NULL: the solver gave no room.
    room_id                  INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house. NULL in the x, the y and the z: the solver gave no place.
    x_m                      REAL,
    -- The y of the place in the house.
    y_m                      REAL,
    -- The z of the place in the house.
    z_m                      REAL,
    -- The solver's confidence in the room. NULL: the solver gave no room.
    room_confidence_fraction REAL CONSTRAINT history_device_location_room_confidence_fraction_limit CHECK (room_confidence_fraction BETWEEN 0 AND 1),
    -- The radius of the smallest sphere round the place that holds the device with a stated confidence. NULL: the solver
    -- gave no place.
    confidence_radius_m      REAL CONSTRAINT history_device_location_confidence_radius_m_limit CHECK (confidence_radius_m >= 0),
    -- ---- how the solver found the place. The scores of a vacuum's standstills read the three columns. NULL in the three
    -- ---- columns: the device is not the tag of a vacuum. The two columns of the offset are also NULL when no offset moved
    -- ---- the place.
    -- How the solver computed the room. 'nearest_points': from the calibration points whose signal strengths are the most
    -- similar.
    -- 'place': from the place that it computed.
    solve_method             TEXT CONSTRAINT history_device_location_solve_method_words CHECK (solve_method IN ('nearest_points', 'place')),
    -- The x of the place before a room offset moved it (`vacuum_room_offset`). An offset moves no z.
    before_room_offset_x_m   REAL,
    -- The y of the place before a room offset moved it.
    before_room_offset_y_m   REAL,
    -- The locations of a device, in the order of time.
    PRIMARY KEY (device_id, solved_ms),
    -- A place has all three numbers, or the solver gave none.
    CONSTRAINT history_device_location_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL)),
    -- A solve with no floor, no room and no place needs no row.
    CONSTRAINT history_device_location_has_an_answer CHECK (floor_id IS NOT NULL OR room_id IS NOT NULL OR x_m IS NOT NULL),
    -- An offset moves the x and the y together.
    CONSTRAINT history_device_location_before_offset_complete CHECK ((before_room_offset_x_m IS NULL) = (before_room_offset_y_m IS NULL))
) STRICT, WITHOUT ROWID;

-- A period in which a device was in one room of the house, after the solver's delay for a change of room. The previous span
-- of the device gives the room before a change. When a span starts with an arrival, the device was away since the end of the
-- span before it.
--
-- This table answers every question about where a device was and for how long: the log of the changes, the time in each
-- room, the arrivals, the departures and the last room. A guest's stay has its own rows (`guest_stay_room`).
--
-- The engine learns two things from the history, and keeps them only in memory:
--   - how strongly each scanner hears a device in each room compared with the other scanners, and how much weaker it hears
--     a device on another floor. At its start, the engine reads the reports of one day, and of more days for a room with few
--     samples. Later it adds each new report.
--   - the usual moves between the rooms, from a query of this table. A move counts when the device was in both rooms for 2
--     minutes. With each day, an old move counts a tenth less. When a short span is between two spans of the same room, the
--     solver mixed up the two rooms. In a home without outlines, the usual moves also say which rooms are next to each
--     other.
-- Both use only the rows after the time in the setting 'learning_start_ms'.
--
-- A device has only one span at a time. But a kept device and the device that was merged into it can both have a span for
-- the same time. A reader then uses the span of the kept device, and the other span only when the kept device has none.
CREATE TABLE history_room_span (
    -- The device.
    device_id    INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The time from which the device was in the room.
    start_ms     INTEGER NOT NULL,
    -- The last time at which the engine knew the device there. The live state in memory knows it at each moment, and the
    -- engine updates the column at a slow rate and at the end of the span.
    end_ms       INTEGER NOT NULL,
    -- The room. NULL: the device was in the house, and the solver gave no room.
    room_id      INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- Why the span starts. 'arrival': the device arrived at the house. 'room_change': it came from the room of the previous
    -- span. 'engine_start': the engine did not run for some time, and the device was in the house before and after that. The
    -- time between the two spans is not a departure, and it does not count for any room. The upgrade uses this word for the
    -- last room of a device when the old file does not say when the device arrived.
    start_reason TEXT NOT NULL CONSTRAINT history_room_span_start_reason_words CHECK (start_reason IN ('arrival', 'room_change', 'engine_start')),
    created_ms   INTEGER NOT NULL,
    created_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms   INTEGER NOT NULL,
    updated_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The spans of a device, in the order of time.
    PRIMARY KEY (device_id, start_ms),
    -- No span ends before its start.
    CONSTRAINT history_room_span_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT, WITHOUT ROWID;
-- The spans of each device in a time: the log of the changes, and the retention.
CREATE INDEX history_room_span_by_end ON history_room_span (end_ms);

-- A span of time in which the house heard one address, by whichever scanner. A new span starts when no scanner heard the
-- address for more than 300s. The scanners of a span are its rows of `history_heard_span_scanner`. The search for the
-- addresses that were present in a time reads both. The engine creates the rows only while the setting
-- 'history_heard_span_enabled' is 1. The recording started at `updated_ms` of that setting's row, or at the start of the
-- oldest span when that is earlier. A search that goes back before that time says so.
CREATE TABLE history_heard_span (
    -- The address. Its span refuses the delete of the address.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The time of the first advertisement in the span.
    start_ms              INTEGER NOT NULL,
    -- The time of the last advertisement in the span.
    end_ms                INTEGER NOT NULL,
    -- The strongest signal in the span, at whichever scanner. NULL: no advertisement in the span had a signal strength.
    strongest_rssi_dbm    REAL CONSTRAINT history_heard_span_strongest_rssi_dbm_limit CHECK (strongest_rssi_dbm > -127 AND strongest_rssi_dbm <= 20 AND strongest_rssi_dbm <> 0),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The spans of an address, in the order of time.
    PRIMARY KEY (identifier_address_id, start_ms),
    -- No span ends before its start.
    CONSTRAINT history_heard_span_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT, WITHOUT ROWID;
-- The retention deletes each span that ended before its limit, and a search reads each span that ended after a start time.
-- Both read the spans by their end.
CREATE INDEX history_heard_span_by_end ON history_heard_span (end_ms);

-- A scanner that heard the address in a span. The search shows the scanners of each address that it finds.
CREATE TABLE history_heard_span_scanner (
    -- The address of the span.
    identifier_address_id INTEGER NOT NULL,
    -- The start of the span.
    start_ms              INTEGER NOT NULL,
    -- The scanner.
    scanner_id            INTEGER NOT NULL REFERENCES scanner (id) ON DELETE RESTRICT,
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A span lists each scanner only once.
    PRIMARY KEY (identifier_address_id, start_ms, scanner_id),
    -- The row is a part of its span.
    FOREIGN KEY (identifier_address_id, start_ms) REFERENCES history_heard_span (identifier_address_id, start_ms) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- ====================================================================== 12. The captures

-- A capture that a person started: a recording of the house for a later replay of the solver. It holds the devices that
-- a person picked, or each known device.
--
-- The capture has its own rows for the devices, their addresses, the reports, the solver's answers and a person's
-- statements. So a recording never changes when old history is deleted, or when a device is deleted or merged. The history
-- also gets its usual rows while a capture runs. The engine deletes only whole captures: when a person deletes one, or some
-- days after its end. A setting holds the number of days, with a default of 14, because a capture shows where people were.
CREATE TABLE capture (
    -- The key of the row.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the capture. NULL: none.
    name                 TEXT CONSTRAINT capture_name_limit CHECK (length(name) >= 1),
    -- ---- the span
    -- The time of the start.
    start_ms             INTEGER NOT NULL,
    -- The time of the end. NULL: the capture runs.
    end_ms               INTEGER,
    -- Why the capture ended. 'person': a person ended it. 'planned_end': its planned time was over. 'size_limit':
    -- its count of rows in `capture_rssi_report` reached the engine's limit. 'engine_stop': the engine's own stop
    -- ended it. 'engine_restart': the engine stopped with no end, and it ended the capture at its next start. NULL: the
    -- capture runs.
    end_reason           TEXT CONSTRAINT capture_end_reason_words CHECK (end_reason IN ('person', 'planned_end', 'size_limit', 'engine_restart', 'engine_stop')),
    -- ---- what a replay needs
    -- Which devices the capture holds. 'picked': the ones that a person picked for it. 'known': each known device.
    device_selection     TEXT NOT NULL CONSTRAINT capture_device_selection_words CHECK (device_selection IN ('picked', 'known')),
    -- The engine's version.
    engine_version       TEXT NOT NULL CONSTRAINT capture_engine_version_limit CHECK (length(engine_version) >= 1),
    -- The version of the form of `solver_input`, by the solver's own count.
    solver_input_version INTEGER NOT NULL,
    -- Each input of the solver at the start, except the signals: each setting that it reads, the time between two solves,
    -- the count of solves that a change of room needs, the calibration points, and the house as the solver sees it: each
    -- scanner's place, room, floor and signal offsets, each room's center, the bottom and the top of each floor, the
    -- building elements and the lines of the scanners. The calibration points are whole where the person asked for them at
    -- the start. Where not, the value has a hash of them, so that a replay says when the points of the house are others now.
    -- A person can change the house after the capture, so a replay reads this value whole. The form belongs to the solver's
    -- version, and no query reads inside.
    solver_input         TEXT NOT NULL CHECK (json_valid(solver_input)),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A capture that ended says why, and a running one has no reason.
    CONSTRAINT capture_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No capture ends before its start.
    CONSTRAINT capture_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;
-- One capture runs at most. After a stop of the engine, the engine ends the open capture as 'engine_restart'
-- before a new one starts.
CREATE UNIQUE INDEX capture_one_running ON capture ((end_ms IS NULL)) WHERE end_ms IS NULL;

-- A device as a capture recorded it.
CREATE TABLE capture_device (
    -- The key of the row.
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The capture.
    capture_id   INTEGER NOT NULL REFERENCES capture (id) ON DELETE CASCADE,
    -- The device in the house. A merge changes nothing here: the device of the row then references the kept one. NULL: the
    -- device was deleted, and the capture keeps its recording.
    device_id    INTEGER REFERENCES device (id) ON DELETE SET NULL,
    -- The name of the device at the start of the capture, as `device.name` or the device itself gave it. It is never the
    -- name of a guest, because a capture outlives the stay. NULL: it had none.
    device_name  TEXT CONSTRAINT capture_device_device_name_limit CHECK (length(device_name) >= 1),
    -- The solver's inner state for the device after its first solve in the capture, which a replay starts from. NULL:
    -- the capture has no solve for the device.
    solver_state TEXT CHECK (solver_state IS NULL OR json_valid(solver_state)),
    created_ms   INTEGER NOT NULL,
    created_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms   INTEGER NOT NULL,
    updated_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a person's statement: its device is a device of its capture.
    UNIQUE (id, capture_id)
) STRICT;
-- The devices of a capture.
CREATE INDEX capture_device_by_capture ON capture_device (capture_id);
-- The captures of a device, for its delete.
CREATE INDEX capture_device_by_device ON capture_device (device_id) WHERE device_id IS NOT NULL;

-- An address that was a device's address in a capture, by a proof or by a guess. The solver uses the strongest signal over
-- the addresses that a device has at a solve, so a replay needs each one with its time. A later guess or merge updates the
-- address of a device in the house, and not here.
CREATE TABLE capture_device_address (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device of the capture.
    capture_device_id        INTEGER NOT NULL REFERENCES capture_device (id) ON DELETE CASCADE,
    -- The Bluetooth address, or the ESPresense id of a device with no address, as `identifier_address` held it.
    address_or_espresense_id TEXT NOT NULL CONSTRAINT capture_device_address_address_or_espresense_id_limit CHECK (length(address_or_espresense_id) >= 1),
    -- The time from which it was the device's address in the capture.
    start_ms                 INTEGER NOT NULL,
    -- The time until which it was the device's address. NULL: until the end of the capture.
    end_ms                   INTEGER,
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A device of a capture can have an address again after another one.
    UNIQUE (capture_device_id, address_or_espresense_id, start_ms),
    -- No span ends before its start.
    CONSTRAINT capture_device_address_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;

-- One signal strength that one scanner measured for an address of a device in a capture. The engine creates a row for each
-- report, and not one for each 10s as in `history_rssi_report`, because a replay runs each step of the solver again.
CREATE TABLE capture_rssi_report (
    -- The address that the scanner heard.
    capture_device_address_id INTEGER NOT NULL REFERENCES capture_device_address (id) ON DELETE CASCADE,
    -- The time of the report.
    reported_ms               INTEGER NOT NULL,
    -- The scanner that measured the signal strength.
    scanner_id                INTEGER NOT NULL REFERENCES scanner (id) ON DELETE RESTRICT,
    -- The signal strength as the scanner measured it, with no offset. A signal strength of 0 or of -127dBm means no signal,
    -- and the engine creates no row for it.
    rssi_dbm                  REAL NOT NULL CONSTRAINT capture_rssi_report_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- Only from ESPresense: the distance that the node computed. NULL: the scanner gave no distance.
    espresense_distance_m     REAL CONSTRAINT capture_rssi_report_espresense_distance_m_limit CHECK (espresense_distance_m >= 0),
    -- The signal strengths of an address in a capture, in the order of time.
    PRIMARY KEY (capture_device_address_id, reported_ms, scanner_id)
) STRICT, WITHOUT ROWID;

-- The solver's answer for a device at one solve of a capture. Each solve has a row for each device of the capture that the
-- engine heard, even when there is no new signal strength, because a replay solves at the same times. For a stationary
-- beacon, the row also has the solver's answer and not the place that a person gave.
CREATE TABLE capture_device_location (
    -- The device of the capture.
    capture_device_id        INTEGER NOT NULL REFERENCES capture_device (id) ON DELETE CASCADE,
    -- The time of the solve.
    solved_ms                INTEGER NOT NULL,
    -- The floor of the place. NULL: the solver gave no floor.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of the place. NULL: the solver gave no room.
    room_id                  INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house. NULL in the x, the y and the z: the solver gave no place.
    x_m                      REAL,
    -- The y of the place in the house.
    y_m                      REAL,
    -- The z of the place in the house.
    z_m                      REAL,
    -- The solver's confidence in the room. NULL: the solver gave no room.
    room_confidence_fraction REAL CONSTRAINT capture_device_location_room_confidence_fraction_limit CHECK (room_confidence_fraction BETWEEN 0 AND 1),
    -- The radius of the smallest sphere round the place that holds the device with a stated confidence. NULL: the solver
    -- gave no place.
    confidence_radius_m      REAL CONSTRAINT capture_device_location_confidence_radius_m_limit CHECK (confidence_radius_m >= 0),
    -- The locations of a device in a capture, in the order of time.
    PRIMARY KEY (capture_device_id, solved_ms),
    -- A place has all three numbers, or the solver gave none.
    CONSTRAINT capture_device_location_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL))
) STRICT, WITHOUT ROWID;

-- A change of the solver's inputs during a capture, such as a setting or the place of a scanner. A replay applies it at its
-- time. One row holds each part that changed at that time. A row can hold the text of a whole house, so the table keeps its
-- rowid.
CREATE TABLE capture_input_change (
    -- The capture.
    capture_id           INTEGER NOT NULL REFERENCES capture (id) ON DELETE CASCADE,
    -- The time of the change.
    changed_ms           INTEGER NOT NULL,
    -- The parts of `capture.solver_input` that changed, each with its whole new value, in the same form.
    changed_solver_input TEXT NOT NULL CHECK (json_valid(changed_solver_input)),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The changes in a capture, in the order of time.
    PRIMARY KEY (capture_id, changed_ms)
) STRICT;

-- A statement of a person during a capture: this device, or each device of the capture, was in this room in this
-- span, at this place if the person gave one. A new statement ends each span that is open. A replay scores the
-- solver's answers against the spans.
CREATE TABLE capture_statement (
    -- The key of the row.
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The capture.
    capture_id        INTEGER NOT NULL REFERENCES capture (id) ON DELETE CASCADE,
    -- The device of the capture that the statement is for. A statement for several devices is a row for each one. NULL:
    -- each device of the capture.
    capture_device_id INTEGER,
    -- The time from which the statement holds.
    start_ms          INTEGER NOT NULL,
    -- The time at which the person ended the statement or created another one. NULL: the statement holds until the end of
    -- the capture.
    end_ms            INTEGER,
    -- The room that the device was in.
    room_id           INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house that the person gave. NULL in the x, the y and the z: the person gave only a room.
    x_m               REAL,
    -- The y of that place.
    y_m               REAL,
    -- The z of that place.
    z_m               REAL,
    -- 1: the person gave no height, and the engine took the one that the house has for a carried device.
    z_is_provisional  INTEGER NOT NULL DEFAULT 0 CHECK (z_is_provisional IN (0, 1)),
    created_ms        INTEGER NOT NULL,
    created_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms        INTEGER NOT NULL,
    updated_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the capture, so a statement can only be about a device of the same capture.
    FOREIGN KEY (capture_device_id, capture_id) REFERENCES capture_device (id, capture_id) ON DELETE CASCADE,
    -- A place has all three numbers, or the person gave only a room.
    CONSTRAINT capture_statement_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL)),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT capture_statement_provisional_needs_z CHECK (z_is_provisional = 0 OR z_m IS NOT NULL),
    -- No statement ends before its start.
    CONSTRAINT capture_statement_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;
-- The spans of a capture, in the order of time.
CREATE INDEX capture_statement_by_capture ON capture_statement (capture_id, start_ms);
-- The spans of one device in a capture.
CREATE INDEX capture_statement_by_device ON capture_statement (capture_device_id, capture_id) WHERE capture_device_id IS NOT NULL;

-- ====================================================================== 13. The accuracy

-- The score of the calibration before and after new points, so that a person sees what the new points changed: each walk of
-- a person, and each room location run of a vacuum. A score is the summary of the test (`accuracy_test_point`) at that time.
-- The points change later, so no query can compute an old score again.
CREATE TABLE accuracy_calibration_score (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The walk that created the points. NULL: a room location run created them.
    calibration_walk_id INTEGER REFERENCES calibration_walk (id) ON DELETE CASCADE,
    -- The room location run that created the points. NULL: a walk created them.
    vacuum_outing_id    INTEGER,
    -- The type of that outing. Only a room location run can have a score. NULL: no outing created the points.
    outing_type         TEXT CONSTRAINT accuracy_calibration_score_outing_type_words CHECK (outing_type IN ('target')),
    -- When the engine tested: before the new points, or after it created them.
    test_moment         TEXT NOT NULL CONSTRAINT accuracy_calibration_score_test_moment_words CHECK (test_moment IN ('before', 'after')),
    -- The method to compute a place that the test judged, as in `accuracy_test_point`.
    test_method         TEXT NOT NULL CONSTRAINT accuracy_calibration_score_test_method_words CHECK (test_method IN ('nearest_points', 'trained_model')),
    -- The count of test spots in a room with an outline.
    test_spot_count     INTEGER NOT NULL CONSTRAINT accuracy_calibration_score_test_spot_count_limit CHECK (test_spot_count >= 0),
    -- The count of those spots whose room was right.
    correct_room_count  INTEGER NOT NULL CONSTRAINT accuracy_calibration_score_correct_room_count_limit CHECK (correct_room_count BETWEEN 0 AND test_spot_count),
    -- The median distance in three dimensions between the place that the method gave and the spot. NULL: it gave none.
    median_error_m      REAL CONSTRAINT accuracy_calibration_score_median_error_m_limit CHECK (median_error_m >= 0),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so no other outing has a score.
    FOREIGN KEY (vacuum_outing_id, outing_type) REFERENCES vacuum_outing (id, outing_type) ON DELETE CASCADE,
    -- A score belongs to a walk or to a room location run.
    CONSTRAINT accuracy_calibration_score_references_one_thing CHECK ((calibration_walk_id IS NULL) <> (vacuum_outing_id IS NULL)),
    -- A score of an outing names the outing with its type.
    CONSTRAINT accuracy_calibration_score_outing_has_type CHECK ((vacuum_outing_id IS NULL) = (outing_type IS NULL))
) STRICT;
-- A room location run has one score for each moment and each method.
CREATE UNIQUE INDEX accuracy_calibration_score_of_outing ON accuracy_calibration_score (vacuum_outing_id, test_moment, test_method) WHERE vacuum_outing_id IS NOT NULL;
-- A walk has one score for each moment and each method.
CREATE UNIQUE INDEX accuracy_calibration_score_of_walk ON accuracy_calibration_score (calibration_walk_id, test_moment, test_method) WHERE calibration_walk_id IS NOT NULL;

-- What the test of the calibration found for one calibration point by one method. The test leaves out one spot after the
-- other, and computes the place of each of its points from the remaining points. It tests both methods that compute a place,
-- so the engine can use the better one for this house. The engine runs the test once each day, and when a person asks.
-- Queries of the rows give how often the room was right, for the house, for a floorplan and for a room. The Calibration page
-- shows these numbers, and the learning pauses in a room where the answer is often wrong.
--
-- Each test deletes all rows and creates new ones in one transaction. So `created_ms` is the time of the test, and it is the
-- same in each row.
CREATE TABLE accuracy_test_point (
    -- The point that the test held out. The point itself gives the right room and the right place.
    calibration_point_id INTEGER NOT NULL REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The method to compute a place that the test judged: the nearest calibration points, or the trained model.
    test_method          TEXT NOT NULL CONSTRAINT accuracy_test_point_test_method_words CHECK (test_method IN ('nearest_points', 'trained_model')),
    -- The room that the method gave. Before the engine deletes such a room, it deletes all rows of the table, because the
    -- score would no longer be right. NULL: it gave none.
    answered_room_id     INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The distance in three dimensions between the place that the method gave and the point's own place. NULL: it gave none.
    error_m              REAL CONSTRAINT accuracy_test_point_error_m_limit CHECK (error_m >= 0),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The test has one result for each point and each method.
    PRIMARY KEY (calibration_point_id, test_method)
) STRICT, WITHOUT ROWID;

-- The long-term statistic of the accuracy: how often the solver gave the right floor and the right room on one day, at
-- places that are known. For the days that the history still has, and for the newest test, a query gives the same numbers
-- and more, such as the rooms that the solver mixes up. Because the engine deletes old history, it creates one row here for
-- each day and each type of known place, and it never deletes these rows. Home Assistant does the same: it keeps its states
-- for some days, and its long-term statistics permanently.
CREATE TABLE accuracy_daily_statistic (
    -- How the engine knows the places. 'dock': a vacuum is on its dock. 'clean': a vacuum stands still in a clean. The
    -- standstill holds the place, and `history_device_location` holds the solver's answer. 'spot': the calibration points of
    -- a person, in the test of that day with the method in use. `accuracy_test_point` holds the newest test.
    known_place_type    TEXT NOT NULL CONSTRAINT accuracy_daily_statistic_known_place_type_words CHECK (known_place_type IN ('dock', 'clean', 'spot')),
    -- The day: the time of its start, at midnight in Home Assistant's time zone.
    day_start_ms        INTEGER NOT NULL,
    -- The count of checks: one solver's answer against one known place.
    check_count         INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_check_count_limit CHECK (check_count >= 1),
    -- The count of checks with the right floor.
    correct_floor_count INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_correct_floor_count_limit CHECK (correct_floor_count >= 0),
    -- The count of checks at a place inside a room with an outline.
    room_check_count    INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_room_check_count_limit CHECK (room_check_count >= 0),
    -- The count of those checks with the right room.
    correct_room_count  INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_correct_room_count_limit CHECK (correct_room_count >= 0),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One row for each day and each type of known place.
    PRIMARY KEY (known_place_type, day_start_ms),
    -- No count of right answers is larger than the count of the checks.
    CONSTRAINT accuracy_daily_statistic_counts
        CHECK (correct_floor_count <= check_count AND room_check_count <= check_count AND correct_room_count <= room_check_count)
) STRICT, WITHOUT ROWID;

-- A count of the persons in the house that a person confirmed, beside the engine's estimate at that time. The engine creates
-- the row at the count. It computes the error of its estimate from the two, and it keeps the newest 100 rows.
CREATE TABLE accuracy_occupancy_check (
    -- The key of the row.
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The count of persons that a person confirmed.
    confirmed_person_count INTEGER NOT NULL CONSTRAINT accuracy_occupancy_check_confirmed_person_count_limit CHECK (confirmed_person_count >= 0),
    -- The engine's estimate of the count at that time. NULL: the engine had none.
    estimated_person_count INTEGER CONSTRAINT accuracy_occupancy_check_estimated_person_count_limit CHECK (estimated_person_count >= 0),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- What a person answered to a finding: a thing in the calibration or in the drawn house that does not fit what a vacuum or
-- the scanners measured.
--
-- The list `What the vacuum found` shows the findings, and the Cleanup card shows the ones about a scanner and about a
-- calibration point. The engine computes the findings again from the outings, the standstills and the house, and it hides
-- each one with an answer here. A finding is the same one when its type and its things are the same, and its place is at
-- most 1m away. This table holds each such answer, and no other table does. A new answer deletes the row and creates a new
-- one, so `created_ms` is the time of the answer. When a person moves a scanner, the engine deletes the answers about its
-- place and its signal, because they were about the earlier place.
CREATE TABLE accuracy_finding_answer (
    -- The key of the row.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the engine found:
    --   'scanner_weak': a scanner hears much weaker signals than its distance explains. 'scanner_weak_side': the same, but
    --     only on one side of the scanner.
    --   'scanner_silent': a scanner hears nothing near its place. 'scanner_few_packets': it hears only few packets.
    --   'scanner_misplaced': the signal strengths of a scanner fit another place better. 'scanner_changed': they changed on
    --   a date.
    --   'point_contradicted': the vacuum measured different signal strengths at the place of a calibration point.
    --   'floor_without_room': the vacuum drives where no room is. 'floor_past_room': it drives just past a room's edge.
    --   'points_in_other_room': a person stated a room at some calibration points, and another room is drawn at their place.
    --   'doorway': the vacuum drives between two rooms at one place. 'open_edge': it does so along a long line.
    --   'unused_door': the vacuum cleans both rooms of a door and never goes through it.
    finding_type         TEXT NOT NULL CONSTRAINT accuracy_finding_answer_finding_type_words CHECK (finding_type IN ('scanner_weak', 'scanner_weak_side', 'scanner_silent',
                                                                                                                'scanner_few_packets', 'scanner_misplaced', 'scanner_changed',
                                                                                                                'point_contradicted', 'floor_without_room', 'floor_past_room',
                                                                                                                'points_in_other_room', 'doorway', 'open_edge', 'unused_door')),
    -- ---- the things of the finding
    -- The scanner. NULL: the finding is about none.
    scanner_id           INTEGER REFERENCES scanner (id) ON DELETE CASCADE,
    -- The calibration point. NULL: the finding is about none, or about several.
    calibration_point_id INTEGER REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The count of spots at which the vacuum contradicted the point at the time of the answer. The card shows the point
    -- again only at a higher count. NULL: the finding is about no single point.
    contradiction_count  INTEGER CONSTRAINT accuracy_finding_answer_contradiction_count_limit CHECK (contradiction_count >= 1),
    -- The first room. For calibration points, the room that they say. NULL: the finding is about no two rooms.
    room_id              INTEGER REFERENCES room (id) ON DELETE CASCADE,
    -- The second room. For calibration points, it is the room that is drawn there. For a doorway or an open edge, it is the
    -- room with the larger `id`. NULL: the finding is not about two rooms.
    other_room_id        INTEGER REFERENCES room (id) ON DELETE CASCADE,
    -- The door that the vacuum never uses. NULL: the finding is about none.
    building_element_id  INTEGER REFERENCES building_element (id) ON DELETE CASCADE,
    -- The floor of the place. NULL: the finding has no place.
    floor_id             INTEGER REFERENCES floor (id) ON DELETE CASCADE,
    -- The x of the place in the house. NULL in the x, the y and the z: the finding has no place.
    x_m                  REAL,
    -- The y of the place in the house.
    y_m                  REAL,
    -- The z of the place in the house, on the surface on which the vacuum drives.
    z_m                  REAL,
    -- ---- the answer
    -- 'ignore': the list never shows the finding again. 'later': the list shows it again after 7 days. 'right': the scanner
    -- or the point is right as it is, and the card shows it no more. The others answer the question about a way between two
    -- rooms: a door that is open or closed there, no wall, two rooms that are one, or a wall. 'merge', two rooms that are
    -- one, merges nothing by itself: the screen sends the person to the merge of the two rooms.
    answer               TEXT NOT NULL CONSTRAINT accuracy_finding_answer_answer_words CHECK (answer IN ('ignore', 'later', 'right', 'door_open', 'door_closed', 'open_edge', 'merge', 'built_wall')),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A finding about a scanner names it, and no other finding does.
    CONSTRAINT accuracy_finding_answer_references_its_scanner CHECK ((finding_type LIKE 'scanner@_%' ESCAPE '@') = (scanner_id IS NOT NULL)),
    -- A finding about one calibration point names it, with the count of contradictions.
    CONSTRAINT accuracy_finding_answer_references_its_point
        CHECK ((finding_type = 'point_contradicted') = (calibration_point_id IS NOT NULL) AND (calibration_point_id IS NULL) = (contradiction_count IS NULL)),
    -- A finding about an unused door names the door.
    CONSTRAINT accuracy_finding_answer_references_its_door CHECK ((finding_type = 'unused_door') = (building_element_id IS NOT NULL)),
    -- A finding about two rooms names both.
    CONSTRAINT accuracy_finding_answer_references_its_rooms
        CHECK ((finding_type IN ('points_in_other_room', 'doorway', 'open_edge')) = (room_id IS NOT NULL) AND (room_id IS NULL) = (other_room_id IS NULL)),
    -- A finding about a place in the house has it whole, with its floor.
    CONSTRAINT accuracy_finding_answer_has_its_place
        CHECK ((finding_type IN ('floor_without_room', 'floor_past_room', 'doorway')) = (x_m IS NOT NULL)
               AND (x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL) AND (x_m IS NULL) = (floor_id IS NULL)),
    -- A person can ignore each finding or answer later. 'right' answers only three types of finding: a scanner at a wrong
    -- place, a scanner whose signal strengths changed, and a contradicted point. The other answers are about the way between
    -- two rooms.
    CONSTRAINT accuracy_finding_answer_fits_the_question
        CHECK (answer IN ('ignore', 'later') OR (answer = 'right') = (finding_type IN ('scanner_misplaced', 'scanner_changed', 'point_contradicted'))
               AND (answer = 'right' OR finding_type IN ('doorway', 'open_edge', 'unused_door')))
) STRICT;
-- The answers about a scanner, for the delete of the scanner.
CREATE INDEX accuracy_finding_answer_by_scanner ON accuracy_finding_answer (scanner_id) WHERE scanner_id IS NOT NULL;
-- The answers about a calibration point, for the delete of the point.
CREATE INDEX accuracy_finding_answer_by_point ON accuracy_finding_answer (calibration_point_id) WHERE calibration_point_id IS NOT NULL;

-- ====================================================================== 14. The subzones

-- A subzone: a part of a room or of a floor, such as a desk or the upper one of two beds, with a rule for when a device is
-- in it. The engine compares the place of a device with its outline, its bottom and its top. `subzone_corner` holds the
-- corners of the outline. The room of the subzone is the room that contains the middle of its outline.
CREATE TABLE subzone (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the subzone is on.
    floor_id            INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name that a person gave the subzone.
    name                TEXT NOT NULL CONSTRAINT subzone_name_limit CHECK (length(name) >= 1),
    -- ---- the bottom and the top
    -- The z of the bottom. NULL: the surface of the floor there.
    bottom_z_m          REAL CONSTRAINT subzone_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 600),
    -- The z of the top. NULL: the ceiling there.
    top_z_m             REAL CONSTRAINT subzone_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- ---- the rule for a device in the subzone
    -- How far inside the outline a device must be to enter.
    enter_margin_m      REAL NOT NULL DEFAULT 0.1 CONSTRAINT subzone_enter_margin_m_limit CHECK (enter_margin_m BETWEEN 0 AND 3),
    -- How far outside the outline a device must be to leave.
    leave_margin_m      REAL NOT NULL DEFAULT 0.3 CONSTRAINT subzone_leave_margin_m_limit CHECK (leave_margin_m BETWEEN 0 AND 3),
    -- How long a device must be inside before it counts as in the subzone, and outside before it no longer does.
    dwell_s             REAL NOT NULL DEFAULT 5 CONSTRAINT subzone_dwell_s_limit CHECK (dwell_s BETWEEN 0 AND 600),
    -- An occupancy sensor of the subzone, of the domain 'binary_sensor'. While it is on, a device in the subzone's room is
    -- in the subzone. A sensor on a subzone outside each room has no effect. NULL: no sensor.
    occupancy_sensor_id INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- ---- the furniture
    -- The object that the subzone belongs to, such as the desk. NULL: none, or the object was deleted.
    house_object_id     INTEGER REFERENCES house_object (id) ON DELETE SET NULL,
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The top is above the bottom.
    CONSTRAINT subzone_top_above_bottom CHECK (bottom_z_m IS NULL OR top_z_m IS NULL OR top_z_m > bottom_z_m)
) STRICT;

-- One corner of a subzone's outline. A subzone has 64 corners at most. A round one has two rows: the center of the circle,
-- and a point on it.
CREATE TABLE subzone_corner (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The subzone.
    subzone_id       INTEGER NOT NULL REFERENCES subzone (id) ON DELETE CASCADE,
    -- The position of the corner in the order around the outline, from 0.
    outline_position INTEGER NOT NULL CONSTRAINT subzone_corner_outline_position_limit CHECK (outline_position BETWEEN 0 AND 63),
    -- The x of the corner's place in the house.
    x_m              REAL NOT NULL,
    -- The y of the corner's place in the house.
    y_m              REAL NOT NULL,
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The corners of a subzone, in their order. No two corners have one position.
CREATE UNIQUE INDEX subzone_corner_by_subzone ON subzone_corner (subzone_id, outline_position);

-- ====================================================================== 15. The guests

-- One stay of one guest in the house, with one guest tag. Queries of its rows in `guest_stay_room` and
-- `guest_stay_notification` give the summary of the stay, while it runs and after its end.
CREATE TABLE guest_stay (
    -- The key of the row.
    id                              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The guest tag's device. NULL: the stay ended, and the device was deleted.
    device_id                       INTEGER REFERENCES device (id) ON DELETE SET NULL,
    -- The name of the guest.
    name                            TEXT NOT NULL CONSTRAINT guest_stay_name_limit CHECK (length(name) >= 1),
    -- 1: the guest counts as someone at home, as a house-sitter does for the vacation mode.
    counts_as_home                  INTEGER NOT NULL DEFAULT 0 CHECK (counts_as_home IN (0, 1)),
    -- ---- the span
    -- The time of the stay's start.
    start_ms                        INTEGER NOT NULL,
    -- The time at which the stay is planned to end. NULL: the stay has no planned end.
    planned_end_ms                  INTEGER,
    -- The time of the stay's end. NULL: the stay runs.
    end_ms                          INTEGER,
    -- Why the stay ended. 'person': a person ended it. 'planned_end': the engine ended it at its planned end. 'not_heard':
    -- the engine did not hear the guest's tag for 7 days, and ended the stay. NULL: the stay runs.
    end_reason                      TEXT CONSTRAINT guest_stay_end_reason_words CHECK (end_reason IN ('person', 'planned_end', 'not_heard')),
    -- ---- the notifications of the stay. While the stay runs, the engine does not use the tag's `device_notification_rule`.
    -- ---- The engine always sends a notification when the guest enters a room that is off limits, and at the end of the
    -- ---- stay.
    -- 1: the engine sends a notification when the guest arrives.
    notifies_on_arrival             INTEGER NOT NULL DEFAULT 1 CHECK (notifies_on_arrival IN (0, 1)),
    -- 1: the engine sends a notification when the guest leaves.
    notifies_on_departure           INTEGER NOT NULL DEFAULT 1 CHECK (notifies_on_departure IN (0, 1)),
    -- 1: the bridge also shows each notification in Home Assistant itself, as a persistent notification.
    sends_persistent_notification   INTEGER NOT NULL DEFAULT 1 CHECK (sends_persistent_notification IN (0, 1)),
    -- The start of the hours with no notification, as minutes after midnight in local time. The span can pass
    -- midnight. NULL in both columns: no quiet hours.
    quiet_hours_start_minute_of_day INTEGER CONSTRAINT guest_stay_quiet_hours_start_minute_of_day_limit CHECK (quiet_hours_start_minute_of_day BETWEEN 0 AND 1439),
    -- The end of the hours with no notification, as minutes after midnight in local time.
    quiet_hours_end_minute_of_day   INTEGER CONSTRAINT guest_stay_quiet_hours_end_minute_of_day_limit CHECK (quiet_hours_end_minute_of_day BETWEEN 0 AND 1439),
    -- 1 while the stay runs, and NULL after it. SQLite computes it. Through it, only a guest tag has a stay that runs, and
    -- a person ends the stay before the engine clears the mark.
    needs_guest_tag                 INTEGER GENERATED ALWAYS AS (CASE WHEN end_ms IS NULL THEN 1 END) STORED,
    created_ms                      INTEGER NOT NULL,
    created_by                      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                      INTEGER NOT NULL,
    updated_by                      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the mark too, so only a guest tag has a stay that runs.
    FOREIGN KEY (device_id, needs_guest_tag) REFERENCES device (id, guest_tag) ON DELETE RESTRICT,
    -- A stay runs with its guest tag. Only an ended one can lose the device.
    CONSTRAINT guest_stay_running_has_device CHECK (end_ms IS NOT NULL OR device_id IS NOT NULL),
    -- A stay that ended says why, and a running one has no reason.
    CONSTRAINT guest_stay_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No stay ends before its start.
    CONSTRAINT guest_stay_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    -- A person plans an end after the start.
    CONSTRAINT guest_stay_plan_ends_after_its_start CHECK (planned_end_ms IS NULL OR planned_end_ms > start_ms),
    -- Quiet hours have a start and an end.
    CONSTRAINT guest_stay_quiet_hours_complete
        CHECK ((quiet_hours_start_minute_of_day IS NULL) = (quiet_hours_end_minute_of_day IS NULL))
) STRICT;
-- The stays of a guest tag.
CREATE INDEX guest_stay_by_device ON guest_stay (device_id, start_ms) WHERE device_id IS NOT NULL;
-- A guest tag has one running stay at most.
CREATE UNIQUE INDEX guest_stay_running ON guest_stay (device_id) WHERE end_ms IS NULL;
-- The retention deletes each stay that ended before its limit.
CREATE INDEX guest_stay_by_end ON guest_stay (end_ms) WHERE end_ms IS NOT NULL;

-- One period in which the guest was in one room. Queries of these rows give the whole summary of the stay: the arrivals, the
-- departures, each absence, and the time in each room. The engine creates a row at the same time as the row in
-- `history_room_span` for the tag. Because the stay has its own rows, the summary does not change when the engine deletes
-- old history, or when a person deletes or merges the device.
CREATE TABLE guest_stay_room (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The room. NULL: the guest was in the house, and the solver gave no room.
    room_id       INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The time from which the guest was there.
    start_ms      INTEGER NOT NULL,
    -- The last time at which the engine knew the guest there, as in `history_room_span`.
    end_ms        INTEGER NOT NULL,
    -- Why the row starts, with the words of `history_room_span`. 'end_known_alone': the pre-engine version stored only the
    -- time of the notification for a room that is off limits. The row is then the half minute before that time. The
    -- summary shows the row and does not add its time, because `guest_stay_earlier_total_room` has that time already.
    start_reason  TEXT NOT NULL CONSTRAINT guest_stay_room_start_reason_words CHECK (start_reason IN ('arrival', 'room_change', 'engine_start', 'end_known_alone')),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- No span ends before its start.
    CONSTRAINT guest_stay_room_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT;
-- The times of a stay, in their order.
CREATE INDEX guest_stay_room_by_stay ON guest_stay_room (guest_stay_id, start_ms);

-- The totals of a stay from the pre-engine version. That version only counted the visits and the minutes, and it stored no
-- start and no end, so they cannot be rows of `guest_stay_room`. The summary adds them to those rows. A new stay never gets
-- a row here. So a later version of the schema drops this table and the next one, after the last such stay is deleted.
CREATE TABLE guest_stay_earlier_total (
    -- The stay.
    guest_stay_id      INTEGER PRIMARY KEY REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The time at which the guest was first in the house. NULL: nobody saw the guest in the counted time.
    first_arrival_ms   INTEGER,
    -- The time at which the guest last left the house. NULL: the guest did not leave in the counted time.
    last_departure_ms  INTEGER,
    -- How many times the guest returned.
    return_count       INTEGER NOT NULL CONSTRAINT guest_stay_earlier_total_return_count_limit CHECK (return_count >= 0),
    -- How many times the guest left.
    departure_count    INTEGER NOT NULL CONSTRAINT guest_stay_earlier_total_departure_count_limit CHECK (departure_count >= 0),
    -- How many notifications of the stay were sent that have no row in `guest_stay_notification`. The report adds them to
    -- those rows.
    notification_count INTEGER NOT NULL CONSTRAINT guest_stay_earlier_total_notification_count_limit CHECK (notification_count >= 0),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The time in one room that was counted for such a stay.
CREATE TABLE guest_stay_earlier_total_room (
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay_earlier_total (guest_stay_id) ON DELETE CASCADE,
    -- The room. The engine creates a retired room for one that the house no longer has, so the report still gives its name.
    room_id       INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- The time that the guest spent there, as one sum.
    duration_ms   INTEGER NOT NULL CONSTRAINT guest_stay_earlier_total_room_duration_ms_limit CHECK (duration_ms > 0),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A stay has one total for each room.
    PRIMARY KEY (guest_stay_id, room_id)
) STRICT, WITHOUT ROWID;

-- A room that is off limits for the guest of a stay now. A person can change the list while the stay runs. What the guest
-- did is not stored here. It is a notification of the type 'off_limits_room', and the engine keeps that notification when a
-- person deletes the room from the list.
CREATE TABLE guest_stay_off_limits_room (
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The room.
    room_id       INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A stay lists each room only once.
    PRIMARY KEY (guest_stay_id, room_id)
) STRICT, WITHOUT ROWID;

-- A recipient of the notifications of a stay. A stay with no row here sends them to each recipient with the mark
-- `receives_by_default`. For a new stay, the screen proposes the recipients of the newest one.
CREATE TABLE guest_stay_recipient (
    -- The stay.
    guest_stay_id             INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The recipient. When a person deletes a recipient, the engine first deletes its rows of the stays that ended.
    notification_recipient_id INTEGER NOT NULL REFERENCES notification_recipient (id) ON DELETE RESTRICT,
    created_ms                INTEGER NOT NULL,
    created_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                INTEGER NOT NULL,
    updated_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A stay has each recipient only once.
    PRIMARY KEY (guest_stay_id, notification_recipient_id)
) STRICT, WITHOUT ROWID;
-- The stays that send to a recipient, for its delete.
CREATE INDEX guest_stay_recipient_by_recipient ON guest_stay_recipient (notification_recipient_id);

-- A notification about one period of the guest in a room, which the engine asked the bridge to send. The engine creates the
-- row when it asks. The notification that the engine ended a stay by itself has no row here, because `guest_stay` holds the
-- end and its reason.
CREATE TABLE guest_stay_notification (
    -- The time in a room that gave the notification. For a departure, the last one before it.
    guest_stay_room_id INTEGER NOT NULL REFERENCES guest_stay_room (id) ON DELETE CASCADE,
    -- 'arrival': the guest arrived at the house. 'departure': the guest left the house, and the stay runs on.
    -- 'off_limits_room': the guest was in a room that is off limits for 30s.
    notification_type  TEXT NOT NULL CONSTRAINT guest_stay_notification_notification_type_words CHECK (notification_type IN ('arrival', 'departure', 'off_limits_room')),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One period in a room gives only one notification of each type.
    PRIMARY KEY (guest_stay_room_id, notification_type)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 16. The presence automations

-- A presence automation: an action on a Home Assistant entity that an arrival or a departure of a device starts. It is
-- PadSpan's own, and it is not in Home Assistant's list of automations. The engine runs it while no person is present. For
-- security, the row allows only some actions and some domains. An automation refuses the delete of its device, so it is
-- never deleted unnoticed.
CREATE TABLE presence_automation (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that starts the automation.
    device_id     INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- 0: a person disabled the automation.
    enabled       INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    -- ---- the trigger
    -- 'arrival': the device arrives at the house. 'departure': the device leaves the house.
    trigger_event TEXT NOT NULL CONSTRAINT presence_automation_trigger_event_words CHECK (trigger_event IN ('arrival', 'departure')),
    -- ---- the action
    -- The action on the entity.
    entity_action TEXT NOT NULL CONSTRAINT presence_automation_entity_action_words CHECK (entity_action IN ('turn_on', 'turn_off')),
    -- The entity that the action is for.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity: a light, a switch, a scene or a script. No action turns a scene off. This is the security
    -- rule.
    entity_domain TEXT NOT NULL CONSTRAINT presence_automation_entity_domain_words CHECK (entity_domain IN ('light', 'switch', 'scene', 'script')),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A device starts one action on an entity at each of its two events.
    UNIQUE (device_id, trigger_event, entity_id),
    -- Home Assistant cannot turn a scene off.
    CONSTRAINT presence_automation_scene_turns_on_alone CHECK (entity_domain <> 'scene' OR entity_action = 'turn_on'),
    -- It holds the domain too, so an automation switches no other type of entity.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 17. The objects in the house, and the viewer
-- The viewer has one model of the house: its floors, its rooms, its building elements and its objects. The solver and the
-- rules read the places from the same rows. The tables here hold the objects, the furniture libraries, what the director
-- follows, and the saved views and appearances.

-- A furniture library that a person imported from a file. Nothing but an import updates the row, so `updated_ms` is the time
-- of the last import.
CREATE TABLE furniture_model_library (
    -- The key of the row.
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The library's name in its file, by which a new import finds this row and updates it with its models. So no two
    -- libraries have one name, and no person changes it here.
    library_name TEXT NOT NULL UNIQUE CONSTRAINT furniture_model_library_library_name_limit CHECK (length(library_name) >= 1),
    created_ms   INTEGER NOT NULL,
    created_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms   INTEGER NOT NULL,
    updated_by   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- One model of such a library. A new import finds the row by the model's own id and updates it, so each object keeps its
-- model.
CREATE TABLE furniture_model (
    -- The key of the row.
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The library.
    furniture_model_library_id INTEGER NOT NULL REFERENCES furniture_model_library (id) ON DELETE RESTRICT,
    -- The model's own id in the library's file.
    library_model_id           TEXT NOT NULL CONSTRAINT furniture_model_library_model_id_limit CHECK (length(library_model_id) >= 1),
    -- The name of the model.
    name                       TEXT NOT NULL CONSTRAINT furniture_model_name_limit CHECK (length(name) >= 1),
    -- The category, by the library's word. NULL: the file gives none.
    category                   TEXT CONSTRAINT furniture_model_category_limit CHECK (length(category) >= 1),
    -- The manufacturer of the model. NULL: the file gives none.
    manufacturer               TEXT CONSTRAINT furniture_model_manufacturer_limit CHECK (length(manufacturer) >= 1),
    -- The license, whole, because a part of a license is another license. NULL: the file gives none.
    license                    TEXT CONSTRAINT furniture_model_license_limit CHECK (length(license) >= 1),
    -- The real width of the thing.
    width_m                    REAL NOT NULL CONSTRAINT furniture_model_width_m_limit CHECK (width_m > 0),
    -- The real depth of the thing.
    depth_m                    REAL NOT NULL CONSTRAINT furniture_model_depth_m_limit CHECK (depth_m > 0),
    -- The real height of the thing.
    height_m                   REAL NOT NULL CONSTRAINT furniture_model_height_m_limit CHECK (height_m > 0),
    -- The time of the import that no longer had the model, while an object still shows it. NULL: the library has it.
    retired_ms                 INTEGER,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A library has each model only once.
    UNIQUE (furniture_model_library_id, library_model_id)
) STRICT;

-- The matrix that sets a model upright, before the client fits the model to its size. The file gives its nine numbers. A
-- model with no row needs no rotation.
CREATE TABLE furniture_model_rotation (
    -- The model.
    furniture_model_id INTEGER PRIMARY KEY REFERENCES furniture_model (id) ON DELETE CASCADE,
    -- The number in row 1 and column 1.
    row_1_column_1     REAL NOT NULL,
    -- The number in row 1 and column 2.
    row_1_column_2     REAL NOT NULL,
    -- The number in row 1 and column 3.
    row_1_column_3     REAL NOT NULL,
    -- The number in row 2 and column 1.
    row_2_column_1     REAL NOT NULL,
    -- The number in row 2 and column 2.
    row_2_column_2     REAL NOT NULL,
    -- The number in row 2 and column 3.
    row_2_column_3     REAL NOT NULL,
    -- The number in row 3 and column 1.
    row_3_column_1     REAL NOT NULL,
    -- The number in row 3 and column 2.
    row_3_column_2     REAL NOT NULL,
    -- The number in row 3 and column 3.
    row_3_column_3     REAL NOT NULL,
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- One file of such a model. The file itself is stored beside the database, and its name is its hash. When several models use
-- the same file, it is stored only once. The files of a model reference each other by their paths in the library. So the
-- client asks for a path and gets the file with that hash. A new import deletes the rows of a model and creates new ones.
-- The engine deletes a file that no row references.
CREATE TABLE furniture_model_file (
    -- The model.
    furniture_model_id INTEGER NOT NULL REFERENCES furniture_model (id) ON DELETE CASCADE,
    -- The path of the file in the library, as the other files of the model name it.
    file_path          TEXT NOT NULL CONSTRAINT furniture_model_file_file_path_limit CHECK (length(file_path) >= 1),
    -- What the file is: the mesh of the model, a list of its materials, the picture of a material, or the picture of the
    -- model for the list.
    file_type          TEXT NOT NULL CONSTRAINT furniture_model_file_file_type_words CHECK (file_type IN ('mesh', 'materials', 'material_picture', 'list_picture')),
    -- The hash of the file, which is its name beside the database.
    file_sha256        TEXT NOT NULL CONSTRAINT furniture_model_file_file_sha256_form CHECK (length(file_sha256) = 64 AND file_sha256 NOT GLOB '*[^0-9a-f]*'),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One file can serve a model in two ways.
    PRIMARY KEY (furniture_model_id, file_path, file_type)
) STRICT, WITHOUT ROWID;
-- A model has one mesh, and one picture in the list.
CREATE UNIQUE INDEX furniture_model_file_one_each ON furniture_model_file (furniture_model_id, file_type) WHERE file_type IN ('mesh', 'list_picture');

-- An object: a thing that stands, hangs or lies in the house, such as a sofa, a set of stairs, a lamp, a sensor, a strip of
-- lights, a scanner or a beacon. The row holds its place and its form, and every part of PadSpan reads them here. The viewer
-- draws the object from its form at each position of its camera, and its marker follows from the same form. The solver reads
-- the places of the scanners and the beacons.
--
-- An object can represent one entity, one device or one scanner. It then shows the state of that thing, such as a lamp that
-- glows, and the thing is where its object is. An entity can have several objects, such as three lamps on one switch. A
-- device and a scanner have one at most. When an entity goes from Home Assistant, its object stays. An object that
-- represents nothing is only a thing, such as a table.
--
-- An object without a place has only a form. The engine then gives the place: the solver finds a tag that a person carries,
-- and an entity is in the room of its area. A person has a figure and no object (`person_figure`).
CREATE TABLE house_object (
    -- The key of the row.
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the object, which its marker shows. NULL: none. The marker then shows the name of the
    -- thing that the object represents, or the type of the object.
    name                         TEXT CONSTRAINT house_object_name_limit CHECK (length(name) >= 1),
    -- How the object was created, which the editor shows under its name. 'editor': in the editor. 'photo': from a photo.
    -- 'shared_library': from the shared library. 'import': from a file, also one of a furniture library.
    creation_method              TEXT NOT NULL DEFAULT 'editor' CONSTRAINT house_object_creation_method_words CHECK (creation_method IN ('editor', 'photo', 'shared_library', 'import')),
    -- ---- what the object represents: one of these three, or nothing
    -- The entity whose state the object shows. NULL: it represents none.
    entity_id                    INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The device. Where the object has a place, the device is a beacon that lies there. One that is not stationary lies
    -- there for one measurement, such as for Beacon Tune. A device has one object at most. NULL: it represents none.
    device_id                    INTEGER UNIQUE REFERENCES device (id) ON DELETE RESTRICT,
    -- The scanner. A scanner has one object at most. NULL: it represents none.
    scanner_id                   INTEGER UNIQUE REFERENCES scanner (id) ON DELETE RESTRICT,
    -- ---- the place in the house
    -- The floor that the object is on. NULL in the floor, the x, the y and the z: nobody gave the object a place.
    placed_floor_id              INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place.
    placed_x_m                   REAL,
    -- The y of the place.
    placed_y_m                   REAL,
    -- The z of the place. For an object that stands on something, it is the z of its bottom.
    placed_z_m                   REAL CONSTRAINT house_object_placed_z_m_limit CHECK (placed_z_m BETWEEN -100 AND 600),
    -- 1: the engine chose the x and the y, such as the middle of the room for a new scanner. The screen marks the object
    -- until a person moves it or says that the place is right.
    placed_x_y_is_provisional    INTEGER NOT NULL DEFAULT 0 CHECK (placed_x_y_is_provisional IN (0, 1)),
    -- 1: nobody gave the height, and the engine took the usual one for the type of object, such as 2.4m above the floor for
    -- a scanner. The screen asks for the real one.
    placed_z_is_provisional      INTEGER NOT NULL DEFAULT 0 CHECK (placed_z_is_provisional IN (0, 1)),
    -- The rotation of the object.
    placed_rotation_degrees      REAL NOT NULL DEFAULT 0,
    -- The object that this one stands on or hangs on, such as the shelf above a strip of lights. When a person moves or
    -- rotates that object, the engine moves this one with it. NULL: it is attached to none, or that object was deleted.
    attached_to                  INTEGER REFERENCES house_object (id) ON DELETE SET NULL,
    -- ---- the form
    -- The type of the object, by the builder's word, such as `stairs`, `pendant`, `hexagon` or `scanner`. The engine keeps a
    -- type that a version of the client does not know, and the client draws it as a box. So the list is open. NULL: nobody
    -- chose one, and the client computes it from what the object represents.
    form_type                    TEXT CONSTRAINT house_object_form_type_form CHECK (form_type GLOB '[a-z]*' AND form_type NOT GLOB '*[^a-z0-9_]*'),
    -- The width of the object. NULL: nobody gave it, and the builder uses the usual one of the type.
    width_m                      REAL CONSTRAINT house_object_width_m_limit CHECK (width_m > 0),
    -- The depth of the object. NULL: as for the width.
    depth_m                      REAL CONSTRAINT house_object_depth_m_limit CHECK (depth_m > 0),
    -- The height of the object. NULL: as for the width. Stairs that lead to a floor of the house go up to that floor then.
    height_m                     REAL CONSTRAINT house_object_height_m_limit CHECK (height_m > 0),
    -- The model from an imported furniture library that the object shows. NULL: the client's builder draws the type.
    furniture_model_id           INTEGER REFERENCES furniture_model (id) ON DELETE RESTRICT,
    -- What the client's builder draws the type from: a flat JSON object of 40 values at most, such as the count of drawers
    -- and the style of the legs. What the rules or other rows read has columns, as the stairs do (`house_object_stairs`).
    -- The engine checks the form and the words at the save, and no later step reads a value. NULL: the type has none, or
    -- each has its default.
    parameters                   TEXT CHECK (parameters IS NULL OR json_valid(parameters)),
    -- The sheet that describes the object to a person: 40 plain fields at most, which a person typed or an AI read from a
    -- photo. A share takes it to the shared library. No picture is drawn from it. NULL: nobody described the object.
    details                      TEXT CHECK (details IS NULL OR json_valid(details)),
    -- ---- the shared library
    -- The item of the shared library that the form was created from. NULL: from no library.
    shared_library_item_id       TEXT CONSTRAINT house_object_shared_library_item_id_limit CHECK (length(shared_library_item_id) >= 1),
    -- The id under which this house sent the form to the shared library. An id belongs to one object. The bridge keeps the
    -- owner token and a share that waits under it, because it keeps them over a factory reset. NULL: not sent, or a person
    -- withdrew it.
    shared_library_submission_id TEXT UNIQUE CONSTRAINT house_object_shared_library_submission_id_limit CHECK (length(shared_library_submission_id) >= 1),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- An object represents one thing at most.
    CONSTRAINT house_object_represents_one_thing
        CHECK ((entity_id IS NOT NULL) + (device_id IS NOT NULL) + (scanner_id IS NOT NULL) <= 1),
    -- An object that represents nothing has a place, a type, a width and a depth. Only for other objects can the engine and
    -- the client compute what is missing.
    CONSTRAINT house_object_alone_is_complete
        CHECK (entity_id IS NOT NULL OR device_id IS NOT NULL OR scanner_id IS NOT NULL
               OR (placed_floor_id IS NOT NULL AND form_type IS NOT NULL AND width_m IS NOT NULL AND depth_m IS NOT NULL)),
    -- A place has a floor and all three numbers, or the object has no place.
    CONSTRAINT house_object_place_complete
        CHECK ((placed_x_m IS NULL) = (placed_floor_id IS NULL) AND (placed_y_m IS NULL) = (placed_floor_id IS NULL)
               AND (placed_z_m IS NULL) = (placed_floor_id IS NULL)),
    -- A mark for a place that the engine chose needs the place.
    CONSTRAINT house_object_provisional_needs_place
        CHECK (placed_floor_id IS NOT NULL OR (placed_x_y_is_provisional = 0 AND placed_z_is_provisional = 0)),
    -- Only an object with a place can be attached, and not to itself.
    CONSTRAINT house_object_attached_needs_place CHECK (attached_to IS NULL OR (attached_to <> id AND placed_floor_id IS NOT NULL)),
    -- The parent key of the facts about stairs.
    UNIQUE (id, form_type)
) STRICT;
-- The objects of an entity, for its place and for its delete.
CREATE INDEX house_object_by_entity ON house_object (entity_id) WHERE entity_id IS NOT NULL;
-- The objects that are attached to an object, for its move.
CREATE INDEX house_object_by_attached_to ON house_object (attached_to) WHERE attached_to IS NOT NULL;

-- One color of an object. The builder of the type owns the meaning of each position, and the marker has the color at the
-- position 0. A color with no row is the builder's default.
CREATE TABLE house_object_color (
    -- The object.
    house_object_id INTEGER NOT NULL REFERENCES house_object (id) ON DELETE CASCADE,
    -- The position of the color in the order that the builder reads, from 0.
    color_position  INTEGER NOT NULL CONSTRAINT house_object_color_color_position_limit CHECK (color_position BETWEEN 0 AND 5),
    -- The color.
    color           TEXT NOT NULL CONSTRAINT house_object_color_color_form CHECK (color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- An object has one color at each position.
    PRIMARY KEY (house_object_id, color_position)
) STRICT, WITHOUT ROWID;

-- What only a set of stairs has. They connect two floors, a person can walk over them in the viewer, and they open a hole in
-- the upper floor.
CREATE TABLE house_object_stairs (
    -- The object.
    house_object_id INTEGER PRIMARY KEY,
    -- The type of that object. Only an object of this type can have a row here.
    form_type       TEXT NOT NULL DEFAULT 'stairs' CONSTRAINT house_object_stairs_form_type_words CHECK (form_type IN ('stairs')),
    -- The floor to which they lead. When a person selected none, the engine uses the next floor up. The engine refuses the
    -- floor on which they start. NULL: they do not lead to a floor of the house and have their own height.
    to_floor_id     INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The shape, by the client's word, such as `straight`. A later version adds words, so the list is open.
    stairs_shape    TEXT NOT NULL CONSTRAINT house_object_stairs_stairs_shape_form CHECK (stairs_shape GLOB '[a-z]*' AND stairs_shape NOT GLOB '*[^a-z0-9_]*'),
    -- The style of the steps, by the client's word. The list is open too. NULL: the usual one.
    stairs_style    TEXT CONSTRAINT house_object_stairs_stairs_style_form CHECK (stairs_style GLOB '[a-z]*' AND stairs_style NOT GLOB '*[^a-z0-9_]*'),
    -- The direction in which stairs with a turn go. NULL: the shape has no turn.
    turn_direction  TEXT CONSTRAINT house_object_stairs_turn_direction_words CHECK (turn_direction IN ('left', 'right')),
    -- The sides that have a railing. NULL: none.
    railing_sides   TEXT CONSTRAINT house_object_stairs_railing_sides_words CHECK (railing_sides IN ('left', 'right', 'both')),
    -- The style of the railing: with balusters, with no top rail, or one bar. NULL: no railing, or the usual one.
    railing_style   TEXT CONSTRAINT house_object_stairs_railing_style_words CHECK (railing_style IN ('balustrade', 'no_top_rail', 'single_bar')),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so only stairs have such a row, and it follows a change of the type only after its delete.
    FOREIGN KEY (house_object_id, form_type) REFERENCES house_object (id, form_type) ON DELETE CASCADE,
    -- A railing with a style is on one side at least.
    CONSTRAINT house_object_stairs_style_needs_railing CHECK (railing_style IS NULL OR railing_sides IS NOT NULL)
) STRICT;

-- An object that is a line of lights, such as a strip under a shelf or a string of bulbs. Its 2 to 64 points are rows of
-- `house_object_strip_point`. An object without a row here is not a line.
CREATE TABLE house_object_strip (
    -- The object.
    house_object_id INTEGER PRIMARY KEY REFERENCES house_object (id) ON DELETE CASCADE,
    -- The way that the lights shine: up, down, into the room or at the wall.
    shine_direction TEXT NOT NULL CONSTRAINT house_object_strip_shine_direction_words CHECK (shine_direction IN ('up', 'down', 'room', 'wall')),
    -- 1: the line closes from the last point to the first one, such as round a room.
    closed_loop     INTEGER NOT NULL DEFAULT 0 CHECK (closed_loop IN (0, 1)),
    -- How far a string of bulbs hangs down between two points. NULL: the line does not hang.
    sag_m           REAL CONSTRAINT house_object_strip_sag_m_limit CHECK (sag_m BETWEEN 0 AND 1.5),
    -- The distance between two bulbs of a string. NULL: the line has no single bulbs.
    spacing_m       REAL CONSTRAINT house_object_strip_spacing_m_limit CHECK (spacing_m BETWEEN 0.15 AND 2),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- One point of a line. Its place is in meters from the place of the object, along the axes of the object before its
-- rotation. So when a person moves or rotates the object, or assigns it to another floor, no point changes.
CREATE TABLE house_object_strip_point (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The object that is the line.
    house_object_id    INTEGER NOT NULL REFERENCES house_object_strip (house_object_id) ON DELETE CASCADE,
    -- The position of the point along the line, from 0.
    line_position      INTEGER NOT NULL CONSTRAINT house_object_strip_point_line_position_limit CHECK (line_position BETWEEN 0 AND 63),
    -- The x of the point from the place of the object.
    object_x_m         REAL NOT NULL,
    -- The y of the point from the place of the object.
    object_y_m         REAL NOT NULL,
    -- The z of the point from the place of the object.
    object_z_m         REAL NOT NULL,
    -- 1: the stretch from this point to the next point is wire with no light.
    wire_to_next_point INTEGER NOT NULL DEFAULT 0 CHECK (wire_to_next_point IN (0, 1)),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The points of a line, in their order. No two points have one position.
CREATE UNIQUE INDEX house_object_strip_point_by_line ON house_object_strip_point (house_object_id, line_position);

-- A thing to which the director moves the camera by itself: a person or a device that enters a room or arrives at the house,
-- or an entity at which something happens, such as a ring of a doorbell, an open door or a flood alarm. All of them are in
-- one list. A person or a device with no row in `viewer_director_subject_room`: each room.
CREATE TABLE viewer_director_subject (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The position of the subject in the list that a person ordered.
    list_position    INTEGER NOT NULL CONSTRAINT viewer_director_subject_list_position_limit CHECK (list_position >= 0),
    -- The person that the camera follows. The list has each person once. NULL: the subject is a device or an entity.
    person_id        INTEGER UNIQUE REFERENCES person (id) ON DELETE RESTRICT,
    -- The device that the camera follows. The list has each device once. NULL: the subject is a person or an entity.
    device_id        INTEGER UNIQUE REFERENCES device (id) ON DELETE RESTRICT,
    -- The entity at which something happens, of the domain 'event', 'binary_sensor' or 'alarm_control_panel'. The list has
    -- each entity once, and 12 entities at most. NULL: the subject is a person or a device.
    entity_id        INTEGER UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- What starts the move. 'room_change': the person or the device enters a room. 'arrival': it arrives at the house.
    -- 'entity_event': something happens at the entity. Before a subject gets the word 'arrival', the engine deletes its list
    -- of rooms.
    trigger_event    TEXT NOT NULL CONSTRAINT viewer_director_subject_trigger_event_words CHECK (trigger_event IN ('room_change', 'arrival', 'entity_event')),
    -- The camera of the house whose image the screen shows after the move to an entity, of the domain 'camera'. NULL: none.
    camera_entity_id INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A subject is a person, a device or an entity.
    CONSTRAINT viewer_director_subject_references_one_thing CHECK ((person_id IS NOT NULL) + (device_id IS NOT NULL) + (entity_id IS NOT NULL) = 1),
    -- An entity enters no room and arrives at no house. A person and a device have no event of their own.
    CONSTRAINT viewer_director_subject_trigger_fits_subject CHECK ((trigger_event = 'entity_event') = (entity_id IS NOT NULL)),
    -- Only the card of an entity shows the image of a camera.
    CONSTRAINT viewer_director_subject_camera_needs_entity CHECK (camera_entity_id IS NULL OR entity_id IS NOT NULL),
    -- The parent key of the rooms.
    UNIQUE (id, trigger_event)
) STRICT;

-- A room in which the camera moves to a subject. A retired room is still in the list and matches nothing, so the camera
-- never starts to follow the subject in each room.
CREATE TABLE viewer_director_subject_room (
    -- The subject.
    viewer_director_subject_id INTEGER NOT NULL,
    -- What starts the move of the camera to that subject. Only a subject with this word can have a list of rooms.
    trigger_event              TEXT NOT NULL DEFAULT 'room_change' CONSTRAINT viewer_director_subject_room_trigger_event_words CHECK (trigger_event IN ('room_change')),
    -- A room in which the camera moves to the subject.
    room_id                    INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A subject lists each room only once.
    PRIMARY KEY (viewer_director_subject_id, room_id),
    -- It includes the word, so a subject for its arrival has no rooms.
    FOREIGN KEY (viewer_director_subject_id, trigger_event) REFERENCES viewer_director_subject (id, trigger_event) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- A view of the house: from where the viewer shows it, and which floors. The row with no name is the view of the house, with
-- which each screen starts. Every other row is a view that a person saved under a name. When a person chooses one, only the
-- screen in front of them changes. Each browser can remember one of the rows as its home view. When there is no row with no
-- name, a screen starts with all floors in the client's default view.
CREATE TABLE viewer_view (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the view. The client proposes the name of the room at which the camera looks. NULL: the view of the house.
    name                    TEXT CONSTRAINT viewer_view_name_limit CHECK (length(name) >= 1),
    -- The position of a saved view in the list. NULL: the view of the house.
    list_position           INTEGER CONSTRAINT viewer_view_list_position_limit CHECK (list_position >= 0),
    -- ---- the camera
    -- 'orthographic': parallel lines stay parallel, as on a technical drawing. 'perspective': far things are smaller.
    projection              TEXT NOT NULL CONSTRAINT viewer_view_projection_words CHECK (projection IN ('orthographic', 'perspective')),
    -- The direction in which the camera looks, as seen from above. At 0, the house's y goes down the screen.
    camera_rotation_degrees REAL NOT NULL,
    -- How steeply the camera looks down: at 90 it looks straight down, and at 0 it looks from the side.
    camera_tilt_degrees     REAL NOT NULL CONSTRAINT viewer_view_camera_tilt_degrees_limit CHECK (camera_tilt_degrees BETWEEN 0 AND 90),
    -- The point in the house at which the camera looks: its x, its y and its z. It is in the middle of the picture. NULL in
    -- the x, the y, the z and the length below: the viewer fits all that the view shows into the picture. So the view stays
    -- right when the house gets another room.
    camera_target_x_m       REAL,
    -- Its y.
    camera_target_y_m       REAL,
    -- Its z.
    camera_target_z_m       REAL CONSTRAINT viewer_view_camera_target_z_m_limit CHECK (camera_target_z_m BETWEEN -100 AND 600),
    -- The length that fits into the shorter side of the picture, measured at the point at which the camera looks. It has the
    -- same meaning in both projections. In a perspective, it gives the distance of the camera from that point.
    visible_length_m        REAL CONSTRAINT viewer_view_visible_length_m_limit CHECK (visible_length_m > 0),
    -- ---- the floors
    -- The one floor that the view shows. NULL: it shows every floor.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- How far the viewer lifts each floor above the one below it, so that both are free to see. At 0, the floors are where
    -- they are in the house.
    floor_gap_m             REAL NOT NULL CONSTRAINT viewer_view_floor_gap_m_limit CHECK (floor_gap_m BETWEEN 0 AND 50),
    -- How far the viewer moves each floor to the side of the one below it, along the house's x.
    floor_shift_m           REAL NOT NULL CONSTRAINT viewer_view_floor_shift_m_limit CHECK (floor_shift_m BETWEEN -100 AND 100),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A saved view has a name and a position in the list.
    CONSTRAINT viewer_view_saved_complete CHECK ((name IS NULL) = (list_position IS NULL)),
    -- The camera looks at a point from a distance, or the viewer computes both.
    CONSTRAINT viewer_view_target_complete
        CHECK ((camera_target_x_m IS NULL) = (camera_target_y_m IS NULL) AND (camera_target_x_m IS NULL) = (camera_target_z_m IS NULL)
               AND (camera_target_x_m IS NULL) = (visible_length_m IS NULL))
) STRICT;
-- The house has one view of its own.
CREATE UNIQUE INDEX viewer_view_of_house ON viewer_view ((name IS NULL)) WHERE name IS NULL;

-- The appearance of the viewer: what it draws, and how. The row with no name is the appearance that the house has. Every
-- other row is an appearance that a person saved under a name. When a person chooses a saved one for the house, the engine
-- copies its values into the row with no name, so a later change there does not change the saved one. When there is no row
-- with no name, the viewer has the client's default appearance.
--
-- Each screen shows the appearance of the house. Its browser can remember a saved appearance for that one screen in its
-- place, and another one for the time after sunset.
--
-- The layers that the viewer shows with this appearance are in `viewer_appearance_layer`. The columns here say how the
-- viewer draws. They keep their values while their layer does not show.
CREATE TABLE viewer_appearance (
    -- The key of the row.
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that the person gave the appearance. NULL: the appearance of the house.
    name                        TEXT CONSTRAINT viewer_appearance_name_limit CHECK (length(name) >= 1),
    -- The position of a saved appearance in the list. NULL: the appearance of the house.
    list_position               INTEGER CONSTRAINT viewer_appearance_list_position_limit CHECK (list_position >= 0),
    -- ---- the theme and the sun
    -- The theme, by the client's word: `plain` for the colors of the rooms alone, `studio` for a stage with soft shadows, or
    -- another one. The client draws a theme that it does not know as `plain`, so the list is open.
    theme                       TEXT NOT NULL CONSTRAINT viewer_appearance_theme_form CHECK (theme GLOB '[a-z]*' AND theme NOT GLOB '*[^a-z0-9_]*'),
    -- 1: the viewer draws deeper shadows and softer bright areas.
    strong_contrast             INTEGER NOT NULL CHECK (strong_contrast IN (0, 1)),
    -- The fixed height of the sun above the horizon, in the south. NULL: the sun of the viewer follows the real one.
    fixed_sun_elevation_degrees REAL CONSTRAINT viewer_appearance_fixed_sun_elevation_degrees_limit CHECK (fixed_sun_elevation_degrees BETWEEN 0 AND 90),
    -- ---- how the viewer draws its layers
    -- How dense the rain and the snow of the layer 'weather' are. 1 is the usual density.
    weather_density             REAL NOT NULL CONSTRAINT viewer_appearance_weather_density_limit CHECK (weather_density BETWEEN 0.5 AND 1.5),
    -- 1: the viewer draws each light in the color that the light has now. 0: in amber.
    light_colors_enabled        INTEGER NOT NULL CHECK (light_colors_enabled IN (0, 1)),
    -- 1: the client draws no light larger than its room.
    lights_fitted_to_room       INTEGER NOT NULL CHECK (lights_fitted_to_room IN (0, 1)),
    -- ---- the layer 'glow': the glow of a light into its room
    -- The style of the glow, by the client's word, such as `glow`, `halo` or `honeycomb`. The client draws a style that it
    -- does not know as `glow`, so the list is open.
    glow_style                  TEXT NOT NULL CONSTRAINT viewer_appearance_glow_style_form CHECK (glow_style GLOB '[a-z]*' AND glow_style NOT GLOB '*[^a-z0-9_]*'),
    -- How far the glow reaches from the light to the shape of its room. At 1 it has that shape.
    glow_reach_fraction         REAL NOT NULL CONSTRAINT viewer_appearance_glow_reach_fraction_limit CHECK (glow_reach_fraction BETWEEN 0 AND 1),
    -- How smooth the edge of the glow is, from -1 for sharp points to 1 for a round line. At 0 the edge is straight.
    glow_edge_smoothness        REAL NOT NULL CONSTRAINT viewer_appearance_glow_edge_smoothness_limit CHECK (glow_edge_smoothness BETWEEN -1 AND 1),
    -- How faint the glow is. At 1 a person almost does not see it.
    glow_faintness_fraction     REAL NOT NULL CONSTRAINT viewer_appearance_glow_faintness_fraction_limit CHECK (glow_faintness_fraction BETWEEN 0 AND 1),
    -- ---- the view
    -- The view that the screen in front of the person takes too. NULL: the appearance moves no camera.
    viewer_view_id              INTEGER REFERENCES viewer_view (id) ON DELETE SET NULL,
    created_ms                  INTEGER NOT NULL,
    created_by                  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                  INTEGER NOT NULL,
    updated_by                  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A saved appearance has a name and a position in the list.
    CONSTRAINT viewer_appearance_saved_complete CHECK ((name IS NULL) = (list_position IS NULL)),
    -- Only a saved appearance takes a view with it. The house has a view of its own.
    CONSTRAINT viewer_appearance_view_needs_name CHECK (viewer_view_id IS NULL OR name IS NOT NULL)
) STRICT;
-- The house has one appearance of its own.
CREATE UNIQUE INDEX viewer_appearance_of_house ON viewer_appearance ((name IS NULL)) WHERE name IS NULL;

-- A layer that the viewer shows with an appearance. A layer with no row does not show. Each layer works at every position of
-- the camera. A person can turn a layer on or off on one screen, and the browser of that screen remembers it. An alarm is
-- not a layer: the viewer always shows it. This is a table and not one mark for each layer, because a later version adds
-- layers, and a new layer then needs only a word.
CREATE TABLE viewer_appearance_layer (
    -- The appearance.
    viewer_appearance_id INTEGER NOT NULL REFERENCES viewer_appearance (id) ON DELETE CASCADE,
    -- The layer. What the house is:
    --   'floorplans': the images of the floorplans. 'furniture': the objects that represent nothing, such as a table,
    --   without the stairs.
    --   'built_walls': the built walls that weaken a signal. 'outdoor_rooms': the rooms that are outdoors, such as a deck.
    --   'room_outlines' and 'room_names'. 'doors' and 'windows': with their state, open or closed. 'railings' and 'stairs'.
    -- Who and what is in it:
    --   'people': the people. 'devices': each device that has a name. Without this layer, the viewer shows only the devices
    --     that a person follows. 'away_devices': a device that is away, at the last place that it had in the house.
    --   'trails': the path of each person and each device in the last 30 minutes. 'scanners': the scanners.
    --   'lights': the lights with an object. 'strips': the lights that are a line. 'unplaced_lights': each light that has no
    --     object, in the room of its area. 'fans', 'locks' and 'motion_sensors'. 'readings': the number that a sensor
    --     measures, such as a temperature. 'marker_codes': the short code of each marker, such as `A01`.
    -- What a room has, as a marker and as controls:
    --   'shades', 'music' and 'thermostats'. 'power': the power of each room.
    -- What is drawn over the rooms:
    --   'glow': the glow of each light into its room. 'brightness_lines': lines of equal brightness round the lights.
    --   'weather': rain and snow around the house while it rains or snows. 'open_warnings': a ring round a room where a
    --     window or a door is open too long, or while it rains. 'air_colors': the color of the temperature, the humidity or
    --     the carbon dioxide in each room. 'signal_strength': the signal strength from the calibration.
    --   'signal_difference': where the signal strengths do not fit the calibration. 'wifi_signal_strength': how strongly the
    --     devices hear the Wi-Fi.
    -- What waits for an answer:
    --   'suggestions': what a file or an AI proposes for the house, such as the furniture of a room scan.
    layer                TEXT NOT NULL CONSTRAINT viewer_appearance_layer_layer_words CHECK (layer IN ('floorplans', 'furniture', 'built_walls', 'outdoor_rooms',
                             'room_outlines', 'room_names', 'doors', 'windows', 'railings', 'stairs',
                             'people', 'devices', 'away_devices', 'trails', 'scanners', 'lights', 'strips', 'unplaced_lights',
                             'fans', 'locks', 'motion_sensors', 'readings',
                             'marker_codes', 'shades', 'music', 'thermostats', 'power', 'glow', 'brightness_lines', 'weather', 'open_warnings', 'air_colors',
                             'signal_strength', 'signal_difference', 'wifi_signal_strength', 'suggestions')),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- An appearance has each layer once.
    PRIMARY KEY (viewer_appearance_id, layer)
) STRICT, WITHOUT ROWID;

-- ================================================= 18. The settings, and what the client keeps for the house

-- A setting with one value: a number, a text or a mark. It is a choice of a person for the whole house. What the engine
-- learns or computes is not a setting, and the part that it belongs to has a table for it.
--
-- The engine's code has the list of the keys, with the type, the range and the default of each one, and the document
-- `docs/reference/SETTINGS.md` shows that list. The engine checks each value when it creates, updates or reads it. When a
-- key has no row, the engine uses the default. It also does that when a value fails the check, and a screen then shows a
-- notice. A setting is a row and not a column for two reasons. New versions often add settings. And a wrong setting has a
-- safe value, its default, which no other fact in the database has.
--
-- A fact about the whole house with one value and no reference is also a key here. The entity that a person selected for a
-- job of the whole house is a row of `entity_house_job`, and never a value here. The keys of one part start with the same
-- word, such as `vacation_`.
CREATE TABLE setting (
    -- The key of the setting, as the engine's code names it.
    setting_key TEXT PRIMARY KEY CONSTRAINT setting_setting_key_form
        CHECK (setting_key GLOB '[a-z]*' AND setting_key NOT GLOB '*[^a-z0-9_]*'),
    -- The value. The column takes a number or a text, so a number is never turned into a text. A mark is 0 or 1.
    value       ANY NOT NULL CONSTRAINT setting_value_is_one_value CHECK (typeof(value) IN ('integer', 'real', 'text') AND length(value) >= 1),
    created_ms  INTEGER NOT NULL,
    created_by  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms  INTEGER NOT NULL,
    updated_by  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- What happened with a notice of the client that is about the whole house: a tip about a feature of PadSpan, a tip about the
-- accuracy of the places, a card of the Overview, or the offer of a helper. The client's code holds the list of these
-- notices, and the catalog of each language holds their words. A notice that no screen showed has no row. A notice about one
-- thing, such as a scanner, is a mark at that thing. No update clears a fact: a notice keeps its time, and a mark is never
-- set to 0 again.
CREATE TABLE client_notice (
    -- The id of the notice in the client's list, such as 'guest_tags'. The keys of its title and of its text start with it.
    -- A later version of the client adds notices, so the list is open.
    notice_id        TEXT PRIMARY KEY CONSTRAINT client_notice_notice_id_form CHECK (notice_id GLOB '[a-z]*' AND notice_id NOT GLOB '*[^a-z0-9_]*'),
    -- The time at which a screen showed the notice. No screen shows a tip about a feature again after that, and the newest
    -- time of all these tips sets the pause before the next one. NULL: no screen showed it yet, or it is a tip about the
    -- accuracy.
    shown_ms         INTEGER,
    -- 1: a person dismissed the notice.
    dismissed        INTEGER NOT NULL DEFAULT 0 CHECK (dismissed IN (0, 1)),
    -- How often a person put the notice off. Each time makes the pause before the next offer longer.
    put_off_count    INTEGER NOT NULL DEFAULT 0 CONSTRAINT client_notice_put_off_count_limit CHECK (put_off_count >= 0),
    -- The time before which no screen shows the notice again. NULL: nobody put it off.
    put_off_until_ms INTEGER,
    -- 1: a person used the feature that the notice is about.
    feature_used     INTEGER NOT NULL DEFAULT 0 CHECK (feature_used IN (0, 1)),
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A notice that a person put off says until when.
    CONSTRAINT client_notice_put_off_complete CHECK ((put_off_count = 0) = (put_off_until_ms IS NULL)),
    -- A notice about which nothing happened needs no row.
    CONSTRAINT client_notice_states_something CHECK (shown_ms IS NOT NULL OR dismissed = 1 OR put_off_count > 0 OR feature_used = 1)
) STRICT, WITHOUT ROWID;

-- The device that a person carries while they use the Locate screen, which guides them to another device: which way to walk,
-- and whether they come nearer. Each Home Assistant user has their own choice, so two people can use the screen at the same
-- time. Without a row, the screen uses the device that gives the present place of the user's person. When there is no such
-- device, the screen asks.
CREATE TABLE client_locate_device (
    -- The user: an `author` of the type 'person'.
    used_by     INTEGER PRIMARY KEY,
    -- The type of that author. The one value refuses a row for an AI or for the engine.
    author_type TEXT NOT NULL DEFAULT 'person' CONSTRAINT client_locate_device_author_type_words CHECK (author_type IN ('person')),
    -- The device that the user carries.
    device_id   INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    created_ms  INTEGER NOT NULL,
    created_by  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms  INTEGER NOT NULL,
    updated_by  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It includes the type, so only a user has such a choice.
    FOREIGN KEY (used_by, author_type) REFERENCES author (id, author_type) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 19. The vacuums
--
-- A vacuum knows its place on its own map, and a tag on the vacuum sends a Bluetooth signal. So each standstill gives a
-- known place with a measured signal. The Beacon program compares that place with the solver's answer for the tag.
--
-- The signal strengths that the scanners measured for the tag are rows of `history_rssi_report`, and the solver's answers
-- for the tag are rows of `history_device_location`. So an outing and a standstill have no copy of them: a query reads the
-- rows of the tag inside the span.
--
-- The tables use the model of Valetudo, the open software for vacuums. The bridge has one driver for each manufacturer. A
-- driver converts the words, the units and the axes of its manufacturer into Valetudo's, so the tables are the same for all
-- manufacturers. A map has its origin at the top left corner, and its y points down. All columns are in meters. Only
-- `vacuum_map_read.map_data` has Valetudo's own cm and pixels. Only the bridge keeps the user and the password of a vacuum,
-- under the `id` of its row. All other facts and all choices of a person are here.
--
-- Some facts are only in the live state in memory, and no column holds them: where the vacuum is now, its status, its
-- battery, its error, the rooms of the clean that runs, and what the vacuum can do. Whether the solver applies the room
-- offsets is a setting of the whole house.

-- A vacuum. It is not a Bluetooth device. The tag on it is a device, and the vacuum references it. The standstills reference
-- the vacuum and not the tag, so they still belong to the vacuum after it gets a new tag.
--
-- When a vacuum leaves the house, the engine retires its row, because its standstills belong to the house. The calibration
-- points of its outings still count.
CREATE TABLE vacuum (
    -- The key of the row. The bridge keeps the sign-in data under it.
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The tag on the vacuum now. Each vacuum in use has its own tag. An outing and a standstill reference the tag's address,
    -- so a merge of two devices updates neither. The engine clears the column of a retired vacuum before it deletes the
    -- tag's device. NULL: nobody set a tag, or the engine cleared it.
    tag_device_id                INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- The vacuum's entity in Home Assistant. NULL: the bridge reaches the vacuum only at its network address.
    entity_id                    INTEGER,
    -- The domain of that entity. Only the domain `vacuum` is allowed, because PadSpan starts and stops a vacuum while no
    -- person is present. NULL: the vacuum has no entity.
    entity_domain                TEXT CONSTRAINT vacuum_entity_domain_words CHECK (entity_domain IN ('vacuum')),
    -- The address of the vacuum in the home network, as a person typed it: a name or an IP address, with no user and no
    -- password. NULL: the bridge reaches the vacuum only through its entity.
    network_address              TEXT CONSTRAINT vacuum_network_address_form CHECK (length(network_address) BETWEEN 1 AND 255 AND network_address NOT GLOB '*[@ ]*'),
    -- The entity from which the bridge reads the vacuum's map, of the domain 'camera' or 'image'. A person chooses it,
    -- because it can belong to another integration than the vacuum's. NULL: the bridge reads the map at the vacuum's own
    -- address, or it finds the entity beside the vacuum's.
    map_entity_id                INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name that a person gave the vacuum. NULL: a person gave none.
    name                         TEXT CONSTRAINT vacuum_name_limit CHECK (length(name) >= 1),
    -- The position of the vacuum in the list of vacuums.
    list_position                INTEGER NOT NULL CONSTRAINT vacuum_list_position_limit CHECK (list_position >= 0),
    -- ---- what a person chose for the vacuum
    -- 1: the screens show the vacuum's live place on the house.
    shows_live_place             INTEGER NOT NULL DEFAULT 1 CHECK (shows_live_place IN (0, 1)),
    -- The mode in which each clean that PadSpan starts begins, by Valetudo's words. NULL: the one that the vacuum used last.
    -- The mode of the vacuum itself, which a card shows and changes, is a setting in the vacuum.
    new_clean_operation_mode     TEXT CONSTRAINT vacuum_new_clean_operation_mode_words CHECK (new_clean_operation_mode IN ('vacuum', 'mop', 'vacuum_and_mop')),
    -- 1: after an error, the bridge sends the vacuum home in every clean. 0: only in a clean that PadSpan started.
    sends_home_in_outside_cleans INTEGER NOT NULL DEFAULT 0 CHECK (sends_home_in_outside_cleans IN (0, 1)),
    -- 1: the engine also stores the vacuum's own Wi-Fi signal strength while it drives. 0: only at its standstills.
    collects_wifi_while_driving  INTEGER NOT NULL DEFAULT 0 CHECK (collects_wifi_while_driving IN (0, 1)),
    -- ---- what a person agreed to try, although nobody tried it with such a vacuum before. When the vacuum gets another
    -- ---- driver, the agreement does not count for that one
    -- The driver with which a person agreed to try a room location run. NULL: nobody agreed.
    accepted_run_driver          TEXT CONSTRAINT vacuum_accepted_run_driver_limit CHECK (length(accepted_run_driver) >= 1),
    -- The driver with which a person agreed to try a clean by the areas of Home Assistant. NULL: nobody agreed.
    accepted_area_clean_driver   TEXT CONSTRAINT vacuum_accepted_area_clean_driver_limit CHECK (length(accepted_area_clean_driver) >= 1),
    -- ---- the calibration points from the standstills
    -- How many standstills give a point, and how much a point counts. A person sets it with a slider. NULL: a person did not
    -- choose yet, and no standstill gives a point.
    calibration_points_influence TEXT CONSTRAINT vacuum_calibration_points_influence_words CHECK (calibration_points_influence IN ('off', 'low', 'medium', 'high')),
    -- ---- the life of the row
    -- The time at which the engine or a person retired the vacuum. NULL: the vacuum is in use.
    retired_ms                   INTEGER,
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The entity and its domain are both set or both NULL, because the foreign key uses both.
    CONSTRAINT vacuum_entity_has_domain CHECK ((entity_id IS NULL) = (entity_domain IS NULL)),
    -- It holds the domain too, so PadSpan starts no other type of entity as a vacuum.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- The bridge reaches a vacuum through its entity or at its address.
    CONSTRAINT vacuum_in_use_can_be_reached CHECK (retired_ms IS NOT NULL OR entity_id IS NOT NULL OR network_address IS NOT NULL)
) STRICT;
-- No two vacuums in use have one tag.
CREATE UNIQUE INDEX vacuum_tag_in_use ON vacuum (tag_device_id) WHERE retired_ms IS NULL AND tag_device_id IS NOT NULL;
-- No two vacuums in use are one entity.
CREATE UNIQUE INDEX vacuum_entity_in_use ON vacuum (entity_id) WHERE retired_ms IS NULL AND entity_id IS NOT NULL;

-- The Beacon program of a vacuum. It stops the vacuum in a clean, so that the engine can measure the tag. The row holds what
-- a person chose for the Beacon program, and what the Beacon program learned about this vacuum. A vacuum with no row: nobody
-- used the Beacon program yet, and it is disabled.
CREATE TABLE vacuum_beacon_program (
    -- The vacuum.
    vacuum_id              INTEGER PRIMARY KEY REFERENCES vacuum (id) ON DELETE CASCADE,
    -- ---- what a person chose
    -- 1: the Beacon program is enabled.
    enabled                INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
    -- 1: the Beacon program can also pause a clean that the vacuum's own app or timer started.
    pauses_outside_cleans  INTEGER NOT NULL DEFAULT 0 CHECK (pauses_outside_cleans IN (0, 1)),
    -- 1: a person asked for no pause in the next clean. The engine sets 0 at that clean's start.
    skips_next_clean       INTEGER NOT NULL DEFAULT 0 CHECK (skips_next_clean IN (0, 1)),
    -- ---- what the Beacon program learned
    -- 1: one pause showed that the vacuum continues the same clean after a pause.
    pause_proven           INTEGER NOT NULL DEFAULT 0 CHECK (pause_proven IN (0, 1)),
    -- 1: a mapping pass did not go on after a pause, so the Beacon program orders no more pause in one.
    avoids_mapping_passes  INTEGER NOT NULL DEFAULT 0 CHECK (avoids_mapping_passes IN (0, 1)),
    -- 1: the vacuum did not go on after its last pause. When it does not go on after the next one either, the engine
    -- disables the Beacon program. 0: the vacuum went on, or the Beacon program is disabled.
    last_pause_not_resumed INTEGER NOT NULL DEFAULT 0 CHECK (last_pause_not_resumed IN (0, 1)),
    -- Why the engine disabled the Beacon program. 'first_pause': the clean did not go on after the first pause.
    -- 'not_resumed': the vacuum did not go on after two pauses in a row. NULL: the engine did not disable it.
    disabled_reason        TEXT CONSTRAINT vacuum_beacon_program_disabled_reason_words CHECK (disabled_reason IN ('first_pause', 'not_resumed')),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Only a disabled program says why.
    CONSTRAINT vacuum_beacon_program_enabled_has_no_disabled_reason CHECK (enabled = 0 OR disabled_reason IS NULL),
    -- A person who enables the Beacon program again starts with no failed pause.
    CONSTRAINT vacuum_beacon_program_failed_pause_needs_enabled CHECK (enabled = 1 OR last_pause_not_resumed = 0)
) STRICT;

-- The alarm that the tag fell off a vacuum. While the row exists, the Beacon program does not pause the vacuum. When an
-- outing shows that the tag is on the vacuum again, or a person says so, the engine deletes the row.
CREATE TABLE vacuum_tag_alarm (
    -- The vacuum.
    vacuum_id      INTEGER PRIMARY KEY REFERENCES vacuum (id) ON DELETE CASCADE,
    -- The start of the alarm.
    start_ms       INTEGER NOT NULL,
    -- The room near which the tag last moved with the vacuum, so that a person looks for the tag there. NULL: not known, or
    -- the room was deleted.
    room_id        INTEGER REFERENCES room (id) ON DELETE SET NULL,
    -- The newest outing for which PadSpan told a person about the alarm. It does that only once for each outing. NULL: it
    -- told nobody yet.
    told_outing_id INTEGER REFERENCES vacuum_outing (id) ON DELETE RESTRICT,
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The last stop of a vacuum by an error in a clean, and its outcome. The bridge sends the vacuum home two times at most, and
-- it keeps the count and the time of its orders itself. The screens show the stop until the next clean, whose start deletes
-- the row.
CREATE TABLE vacuum_error_stop (
    -- The vacuum.
    vacuum_id  INTEGER PRIMARY KEY REFERENCES vacuum (id) ON DELETE CASCADE,
    -- The time at which the vacuum stopped.
    stopped_ms INTEGER NOT NULL,
    -- The room in which it stopped. NULL: not known, or the room was deleted.
    room_id    INTEGER REFERENCES room (id) ON DELETE SET NULL,
    -- The error in the vacuum's own words, which the card shows with the time and the room. NULL: it gave none.
    error_text TEXT CONSTRAINT vacuum_error_stop_error_text_limit CHECK (length(error_text) >= 1),
    -- The outcome, as the bridge said it at the end of its work:
    --   'left_to_person': a person has the vacuum, so the bridge sent nothing.
    --   'cannot_go_home': the vacuum takes no order to go home. 'not_sent': the order did not reach the vacuum.
    --   'did_not_move': the vacuum did not move after the last order.
    --   'stopped_again': it stopped again on its way. 'home': it is back at its dock.
    -- NULL: the bridge still waits, or the vacuum is on its way.
    outcome    TEXT CONSTRAINT vacuum_error_stop_outcome_words CHECK (outcome IN ('left_to_person', 'cannot_go_home', 'not_sent', 'did_not_move', 'stopped_again', 'home')),
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- ------------------------------------------------------- the maps of a vacuum

-- One map that a vacuum keeps. A vacuum can keep several, such as one for each floor. The live state knows which one it
-- shows now. When a vacuum loses its map and draws a new one, the engine creates a row for the new map and retires the row
-- of the lost one. A map that the vacuum did not save yet has a row too, because a mapping pass drives on it.
CREATE TABLE vacuum_map (
    -- The key of the row.
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The vacuum.
    vacuum_id              INTEGER NOT NULL REFERENCES vacuum (id) ON DELETE RESTRICT,
    -- The manufacturer's id of the map, as text. Valetudo's word for it is `vendorMapId`. NULL: the vacuum gives none, or it
    -- did not save the map yet.
    manufacturer_map_id    TEXT CONSTRAINT vacuum_map_manufacturer_map_id_limit CHECK (length(manufacturer_map_id) >= 1),
    -- 1: the vacuum saved the map. 0: it draws the map again at its next outing, so nobody lines it up.
    saved_by_vacuum        INTEGER NOT NULL DEFAULT 1 CHECK (saved_by_vacuum IN (0, 1)),
    -- ---- the backup of the map that the vacuum itself keeps, and from which a person can restore the map. NULL in both
    -- ---- columns: PadSpan ordered none.
    -- The backup's id, by the driver.
    manufacturer_backup_id TEXT CONSTRAINT vacuum_map_manufacturer_backup_id_limit CHECK (length(manufacturer_backup_id) >= 1),
    -- The time of the backup.
    backed_up_ms           INTEGER,
    -- ---- the life of the row
    -- The time at which the engine retired the row, because the vacuum no longer has the map. NULL: the vacuum has it.
    retired_ms             INTEGER,
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A backup has its id at the manufacturer and its time.
    CONSTRAINT vacuum_map_backup_complete CHECK ((manufacturer_backup_id IS NULL) = (backed_up_ms IS NULL)),
    -- The parent key of an outing and of a standstill: the map is one of their vacuum.
    UNIQUE (id, vacuum_id)
) STRICT;
-- A vacuum has one map with one id.
CREATE UNIQUE INDEX vacuum_map_manufacturer_map ON vacuum_map (vacuum_id, manufacturer_map_id) WHERE retired_ms IS NULL AND manufacturer_map_id IS NOT NULL;

-- The placement of a vacuum's map in the house. The vacuum's laser measures real lengths, so the map needs no scale, and the
-- placement has only four numbers. To get the place of a point on the map, the engine rotates it around the map's origin by
-- `placed_rotation_degrees`, and then adds the other three numbers. So a point of the flat map gets a place in three
-- dimensions. The tag is higher than that, by the height of the vacuum.
--
-- What the vacuum measured stays on the map: its tracks, its standstills, its Wi-Fi signal strengths and the survey spots.
-- The engine computes their places in the house from the placement. So a new line-up updates only one row, and it also
-- corrects the earlier outings. When a map has no row here, nothing on it has a place in the house, and the engine does not
-- use it. When a vacuum draws a new map, the engine creates a new row of `vacuum_map`, and the old map keeps its last
-- placement. The history of the configuration holds the earlier placements.
--
-- Only one result of a map is stored with its place in the house: the calibration points of the vacuum. The engine computes
-- them again in the transaction of the line-up, each one from its standstill. When a point has no standstill, the engine
-- moves it by the difference between the two placements. An undo of a line-up does the same. No table holds the part of the
-- floor that a vacuum reached. The engine computes it in the background, at its start and after a new line-up, and keeps it
-- in memory.
CREATE TABLE vacuum_map_placement (
    -- The map.
    vacuum_map_id           INTEGER PRIMARY KEY REFERENCES vacuum_map (id) ON DELETE RESTRICT,
    -- The floor that the map shows.
    floor_id                INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- ---- the placement of the map in the house
    -- The x of the map's origin.
    placed_origin_x_m       REAL NOT NULL,
    -- The y of the map's origin.
    placed_origin_y_m       REAL NOT NULL,
    -- The z of the surface on which the vacuum drives: the bottom of its floor, or of a room whose floor is higher or lower
    -- than it. A vacuum takes no steps, so a map has one.
    placed_origin_z_m       REAL NOT NULL CONSTRAINT vacuum_map_placement_placed_origin_z_m_limit CHECK (placed_origin_z_m BETWEEN -50 AND 500),
    -- The rotation of the map.
    placed_rotation_degrees REAL NOT NULL,
    -- How the map was lined up. 'person': a person did it, also by a move of the map's floorplan, or checked the line-up and
    -- agreed. 'fit': the engine was sure of the fit. 'dock': the engine placed a new map by the dock and the heading of the
    -- map before.
    line_up_method          TEXT NOT NULL CONSTRAINT vacuum_map_placement_line_up_method_words CHECK (line_up_method IN ('person', 'fit', 'dock')),
    -- ---- how good the fit was, for the person who checks it. NULL in both columns: the engine computed no fit.
    -- How good the fit was. 1 is a perfect one.
    fit_fraction            REAL CONSTRAINT vacuum_map_placement_fit_fraction_limit CHECK (fit_fraction BETWEEN 0 AND 1),
    -- The part of the map's floor that lies inside a room.
    floor_in_rooms_fraction REAL CONSTRAINT vacuum_map_placement_floor_in_rooms_fraction_limit CHECK (floor_in_rooms_fraction BETWEEN 0 AND 1),
    -- ---- when
    -- The time of the line-up. The check of a changed map compares with the first read of the map after it. An undo gives
    -- the time of the earlier line-up back, and `updated_ms` is then the time of the undo.
    placed_ms               INTEGER NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The automatic line-up computes the two results together.
    CONSTRAINT vacuum_map_placement_fit_complete CHECK ((fit_fraction IS NULL) = (floor_in_rooms_fraction IS NULL))
) STRICT;

-- A map as the vacuum gave it at one time. The engine reads it after a clean and creates a row where the map differs from
-- the newest one. It keeps the first read since the line-up, because the check of a changed map compares with it, and the
-- newest 6 reads of a map. A shape in two of them is a piece of furniture, and not a chair that stood out for one day. The
-- table keeps its rowid, because a row holds a whole map.
CREATE TABLE vacuum_map_read (
    -- The map.
    vacuum_map_id INTEGER NOT NULL REFERENCES vacuum_map (id) ON DELETE CASCADE,
    -- The time of the read.
    read_ms       INTEGER NOT NULL,
    -- The map in the form of Valetudo's own map: the size, the size of a pixel, the layers 'floor', 'wall' and 'segment' as
    -- runs of pixels, and the points, lines and areas on it, such as the dock, a carpet and an obstacle. The engine reads
    -- it whole, as it reads an image, and no query reads inside.
    map_data      TEXT NOT NULL CHECK (json_valid(map_data)),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The reads of a map, in the order of time.
    PRIMARY KEY (vacuum_map_id, read_ms)
) STRICT;

-- A segment of a map: an area that the vacuum cleans as one. A person calls it a room, but it can be a part of a room of
-- PadSpan, or more than one. The engine keeps the row while the segment is the same area. Where the vacuum split a segment,
-- merged two, or changed the area much, the engine retires the row and creates a new one for the new area, also with the
-- same id of the vacuum. So a preset with a retired segment is out of date, and no vacuum cleans another room than the
-- person meant.
CREATE TABLE vacuum_segment (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The map.
    vacuum_map_id           INTEGER NOT NULL,
    -- The vacuum of that map. With this column, the foreign key of a preset can accept only segments of its own vacuum.
    vacuum_id               INTEGER NOT NULL,
    -- The id that the vacuum's own software gives the segment, as text. A command to clean the segment holds it.
    manufacturer_segment_id TEXT NOT NULL CONSTRAINT vacuum_segment_manufacturer_segment_id_limit CHECK (length(manufacturer_segment_id) >= 1),
    -- The name that the vacuum has for the segment. NULL: it has none.
    name                    TEXT CONSTRAINT vacuum_segment_name_limit CHECK (length(name) >= 1),
    -- The room that the segment represents, as a person assigned it. NULL: nobody did. The engine then computes the room at
    -- each read. With a placement, it is the room that covers most of the segment. Without one, it is the room with the
    -- segment's name. The newest `vacuum_map_read` holds the size of the segment.
    room_id                 INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The time at which the engine retired the row, because the map no longer has the segment. NULL: the map has it.
    retired_ms              INTEGER,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a preset's room.
    UNIQUE (id, vacuum_id),
    -- It includes the vacuum, so a segment can only be on a map of its own vacuum.
    FOREIGN KEY (vacuum_map_id, vacuum_id) REFERENCES vacuum_map (id, vacuum_id) ON DELETE RESTRICT
) STRICT;
-- A map has one segment with one id.
CREATE UNIQUE INDEX vacuum_segment_in_use ON vacuum_segment (vacuum_map_id, manufacturer_segment_id) WHERE retired_ms IS NULL;

-- ------------------------------------------------------- the cleaning presets

-- A cleaning preset of a vacuum: rooms that a person saved under one name. A vacuum has 12 at most.
CREATE TABLE vacuum_preset (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The vacuum.
    vacuum_id     INTEGER NOT NULL REFERENCES vacuum (id) ON DELETE CASCADE,
    -- The name of the preset.
    name          TEXT NOT NULL CONSTRAINT vacuum_preset_name_limit CHECK (length(name) >= 1),
    -- The position of the preset in the vacuum's list.
    list_position INTEGER NOT NULL CONSTRAINT vacuum_preset_list_position_limit CHECK (list_position >= 0),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a preset's room.
    UNIQUE (id, vacuum_id)
) STRICT;

-- One room of a preset: a room of PadSpan, or a segment of the vacuum's map. A room of PadSpan is also right after a new
-- map, and the vacuum cleans it as its segment, as a zone, or as an area of Home Assistant. A preset keeps a retired room or
-- segment, and the vacuum then refuses the whole preset until a person corrects it.
CREATE TABLE vacuum_preset_room (
    -- The key of the row.
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The preset.
    vacuum_preset_id  INTEGER NOT NULL,
    -- The vacuum of the preset.
    vacuum_id         INTEGER NOT NULL,
    -- The position of the room in the preset's order.
    list_position     INTEGER NOT NULL CONSTRAINT vacuum_preset_room_list_position_limit CHECK (list_position >= 0),
    -- The room of PadSpan. NULL: the row references a segment.
    room_id           INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The segment of a map of the preset's own vacuum. The foreign key refuses a segment of another one, because the vacuum
    -- would then clean another room than the person meant. NULL: the row references a room of PadSpan.
    vacuum_segment_id INTEGER,
    created_ms        INTEGER NOT NULL,
    created_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms        INTEGER NOT NULL,
    updated_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A preset has each room of PadSpan only once.
    UNIQUE (vacuum_preset_id, room_id),
    -- A preset has each segment only once.
    UNIQUE (vacuum_preset_id, vacuum_segment_id),
    -- An entry is a room of PadSpan or a segment of the vacuum.
    CONSTRAINT vacuum_preset_room_references_one_thing CHECK ((room_id IS NULL) <> (vacuum_segment_id IS NULL)),
    -- It holds the vacuum too, for the foreign key to the segment.
    FOREIGN KEY (vacuum_preset_id, vacuum_id) REFERENCES vacuum_preset (id, vacuum_id) ON DELETE CASCADE,
    -- A preset can only have segments of its own vacuum.
    FOREIGN KEY (vacuum_segment_id, vacuum_id) REFERENCES vacuum_segment (id, vacuum_id) ON DELETE RESTRICT
) STRICT;

-- ------------------------------------------------------- the outings of a vacuum

-- One outing of a vacuum, from its start to its end: a clean, a mapping pass, or a room location run, which sends the vacuum
-- to one target after the other to measure the tag there. A vacuum has one outing that runs at most, and that row has no
-- end. After a stop of the engine, it says where the work stopped.
--
-- The tag's signal in the outing is the rows of the tag's address in `history_rssi_report` inside the span, and the
-- solver's answers in the outing are the rows of `history_device_location` of that address's device. The head of part 11
-- says how long the engine keeps them. When a person deletes the tag's device, the engine deletes the solver's answers too,
-- and the standstills then count in no score, as they do after their 24 months.
--
-- The engine keeps an outing and a standstill for good, because a calibration point references them, and the count of a
-- vacuum's standstills and of a cell's standstills is a query of them.
--
-- The forecast of an outing's length compares the outings of one type with the same preset that ended with 'docked'.
CREATE TABLE vacuum_outing (
    -- The key of the row.
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The vacuum.
    vacuum_id                    INTEGER NOT NULL REFERENCES vacuum (id) ON DELETE RESTRICT,
    -- The address of the tag that was on the vacuum in this outing. With the address and not the device, a query still finds
    -- the signal of the outing after a person deleted the device. NULL: the address is not known.
    tag_address_id               INTEGER REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The vacuum's map on which it drove. The placement of the map gives the floor. NULL: the vacuum gave no map.
    vacuum_map_id                INTEGER,
    -- The preset that the outing ran, which is one of the same vacuum. The engine checks that, because a key with the vacuum
    -- would also clear the vacuum at a delete of the preset. NULL: it ran none, or that preset was deleted.
    vacuum_preset_id             INTEGER REFERENCES vacuum_preset (id) ON DELETE SET NULL,
    -- ---- what the outing was for
    -- The type. 'full': a clean of each place that the vacuum reaches, which Valetudo calls `none`. The others are
    -- Valetudo's words. 'segment', 'zone' and 'spot': a clean of segments, of rectangles, or of a small area round one
    -- place. 'target': a room location run, which goes to one target after the other. 'mapping': the vacuum drew a new map.
    -- NULL: not known.
    outing_type                  TEXT CONSTRAINT vacuum_outing_outing_type_words CHECK (outing_type IN ('full', 'segment', 'zone', 'spot', 'target', 'mapping')),
    -- 1: the vacuum's own app or timer started the outing. 0: a command of PadSpan started it.
    started_outside              INTEGER NOT NULL CHECK (started_outside IN (0, 1)),
    -- What the vacuum did in a clean, in Valetudo's words. NULL: not known, or the outing was not a clean.
    operation_mode               TEXT CONSTRAINT vacuum_outing_operation_mode_words CHECK (operation_mode IN ('vacuum', 'mop', 'vacuum_and_mop', 'vacuum_then_mop')),
    -- ---- the span
    -- The time of the start.
    start_ms                     INTEGER NOT NULL,
    -- The time of the end. NULL: the outing runs.
    end_ms                       INTEGER,
    -- Why the outing ended:
    --   'docked': the vacuum went back to its dock. 'idle': its work ended away from the dock.
    --   'finished': the room location run went to each of its targets.
    --   'person': a person ended it. 'taken_over': a person or another program sent the vacuum a command in a room location
    --   run.
    --   'low_battery': the battery was too low. 'time_limit': the room location run took too long.
    --   'tag_fell_off': the tag fell off the vacuum in a room location run. 'failed': `failure_code` says why.
    --   'engine_stop': the engine's own stop ended it. 'engine_restart': the engine restarted while it ran.
    --   'record_cut': the pre-engine version ended its record before the clean's end. Only the upgrade creates such a row.
    -- NULL: the outing runs.
    end_reason                   TEXT CONSTRAINT vacuum_outing_end_reason_words CHECK (end_reason IN ('docked', 'idle', 'finished', 'person', 'taken_over', 'low_battery', 'time_limit',
                                                                                                            'tag_fell_off', 'failed', 'engine_stop', 'engine_restart', 'record_cut')),
    -- What failed, by the driver's word, such as `unreachable`. NULL: the outing did not fail.
    failure_code                 TEXT CONSTRAINT vacuum_outing_failure_code_form CHECK (failure_code GLOB '[a-z]*' AND failure_code NOT GLOB '*[^a-z0-9_]*'),
    -- 1: the vacuum took no order to go home at the end of a room location run, so a person must send it.
    home_command_failed          INTEGER NOT NULL DEFAULT 0 CHECK (home_command_failed IN (0, 1)),
    -- The time in which the vacuum cleaned. NULL: not known, such as after a restart of the engine.
    cleaning_duration_ms         INTEGER CONSTRAINT vacuum_outing_cleaning_duration_ms_limit CHECK (cleaning_duration_ms >= 0),
    -- The time of the pauses inside that time. NULL: not known.
    pause_duration_ms            INTEGER CONSTRAINT vacuum_outing_pause_duration_ms_limit CHECK (pause_duration_ms >= 0),
    -- ---- a room location run. NULL in both columns: the outing is not such a run, or the count is not known
    -- The count of targets that the room location run planned.
    target_count                 INTEGER CONSTRAINT vacuum_outing_target_count_limit CHECK (target_count >= 0),
    -- The count of targets that the vacuum did not reach. Its standstills do not give this count, because the vacuum can go
    -- to a target a second time to check the tag.
    unreached_target_count       INTEGER CONSTRAINT vacuum_outing_unreached_target_count_limit CHECK (unreached_target_count BETWEEN 0 AND target_count),
    -- ---- the vacuum's map against the house
    -- 'fits': the map still fits its placement. 'does_not_fit': it does not, and no standstill of the outing counts. NULL:
    -- the engine did not check it.
    placement_check              TEXT CONSTRAINT vacuum_outing_placement_check_words CHECK (placement_check IN ('fits', 'does_not_fit')),
    -- ---- the pauses that the Beacon program orders for its standstills in a clean
    -- The first reason for which the Beacon program ordered no pause, or no further pause, in the clean:
    --   'outside': the vacuum's own app or timer started the clean, and a person allows no pause then.
    --   'mop': the vacuum mops, and the Beacon program never pauses such a clean.
    --   'clean_skipped': a person asked for no pause in this clean.
    --   'short': the clean was too short for one pause.
    --   'tag_fell_off': the tag fell off the vacuum.
    --   'not_heard': no scanner heard the tag.
    --   'taken_over': a person or another program took the vacuum over.
    --   'error': the vacuum has an error.
    --   'placement_does_not_fit': the vacuum's map does not fit its placement.
    --   'not_resumed': the vacuum did not go on after a pause.
    --   'did_not_stop': the vacuum did not stop for a pause.
    --   'cannot_pause': the vacuum cannot pause and resume, or does not give the area and the time.
    --   'program_disabled': the Beacon program was disabled.
    --   'learning': the Beacon program knows no floor of the vacuum yet, and learns it in this clean.
    -- NULL: no reason stopped the pauses.
    no_pause_reason              TEXT CONSTRAINT vacuum_outing_no_pause_reason_words CHECK (no_pause_reason IN ('outside', 'mop', 'clean_skipped', 'short', 'tag_fell_off', 'not_heard', 'taken_over',
                                                                                                                      'error', 'placement_does_not_fit', 'not_resumed', 'did_not_stop', 'program_disabled', 'cannot_pause', 'learning')),
    -- The time of a pause that waits for its end. The engine commits it before it sends the order. So after a restart, the
    -- engine sees by it that it paused the vacuum itself, and it orders the vacuum to go on. NULL: no such pause.
    pause_ordered_ms             INTEGER,
    -- ---- the tag
    -- 1: the outing showed that the tag fell off the vacuum, or a person said so. Then a standstill counts only with the
    -- word 'proven'.
    tag_fell_off                 INTEGER NOT NULL DEFAULT 0 CHECK (tag_fell_off IN (0, 1)),
    -- The version of the tag rules that judged the outing. A later version can judge it again, and the engine then updates
    -- this row and the words of its standstills. After a check of the earlier outings that finds nothing new, the engine
    -- sets the version of today in each of them. NULL: no version judged it.
    tag_rules_version            INTEGER,
    -- ---- the calibration points from the outing's standstills
    -- The influence that counts for the points of the outing: 'low' gives each one a quarter of the weight of a usual point,
    -- 'medium' a half, and 'high' the whole. It is the one that the vacuum had at the end of the outing. When a person moves
    -- the slider, they choose whether the earlier outings get the new one too. NULL: the outing gave no point yet.
    calibration_points_influence TEXT CONSTRAINT vacuum_outing_calibration_points_influence_words CHECK (calibration_points_influence IN ('low', 'medium', 'high')),
    -- 1: a person took back what the outing added to the calibration. No standstill of it gives a point again, also not
    -- after a move of the slider, and no score, no room offset and no finding uses one. An undo of that act sets 0.
    excluded_by_person           INTEGER NOT NULL DEFAULT 0 CHECK (excluded_by_person IN (0, 1)),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent keys of a standstill: its vacuum and its map are those of its outing.
    UNIQUE (id, vacuum_id),
    -- The parent key of a standstill: its map is that of its outing.
    UNIQUE (id, vacuum_map_id),
    -- An outing that ended says why, and a running one has no reason.
    CONSTRAINT vacuum_outing_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No outing ends before its start.
    CONSTRAINT vacuum_outing_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    -- A failed outing says what failed.
    CONSTRAINT vacuum_outing_failure_has_code CHECK ((end_reason IS 'failed') = (failure_code IS NOT NULL)),
    -- A room location run that ended by a fallen tag has the mark for it.
    CONSTRAINT vacuum_outing_tag_end_needs_fall CHECK (end_reason IS NOT 'tag_fell_off' OR tag_fell_off = 1),
    -- Only a room location run has targets. Its two counts are both known, or neither is.
    CONSTRAINT vacuum_outing_targets_need_run
        CHECK ((target_count IS NULL OR outing_type IS 'target') AND (target_count IS NULL) = (unreached_target_count IS NULL)),
    -- Only a room location run ends with an order to go home.
    CONSTRAINT vacuum_outing_home_command_needs_run CHECK (home_command_failed = 0 OR outing_type IS 'target'),
    -- No pause waits in an outing that ended.
    CONSTRAINT vacuum_outing_pause_needs_running_outing CHECK (pause_ordered_ms IS NULL OR end_ms IS NULL),
    -- It includes the vacuum, so an outing can only be on a map of its own vacuum.
    FOREIGN KEY (vacuum_map_id, vacuum_id) REFERENCES vacuum_map (id, vacuum_id) ON DELETE RESTRICT,
    -- The parent key of the scores of a room location run.
    UNIQUE (id, outing_type)
) STRICT;
-- The outings of a vacuum, in the order of time.
CREATE INDEX vacuum_outing_by_vacuum ON vacuum_outing (vacuum_id, start_ms);
-- The outings on a map, in the order of time.
CREATE INDEX vacuum_outing_by_map ON vacuum_outing (vacuum_map_id, start_ms) WHERE vacuum_map_id IS NOT NULL;
-- The outings of an address, for the delete of the address, which the foreign key refuses.
CREATE INDEX vacuum_outing_by_tag_address ON vacuum_outing (tag_address_id) WHERE tag_address_id IS NOT NULL;
-- The outings of a preset, for the delete of the preset.
CREATE INDEX vacuum_outing_by_preset ON vacuum_outing (vacuum_preset_id) WHERE vacuum_preset_id IS NOT NULL;
-- A vacuum has one running outing at most.
CREATE UNIQUE INDEX vacuum_outing_running ON vacuum_outing (vacuum_id) WHERE end_ms IS NULL;

-- The vacuum's own place during an outing, on the map of the outing. One row for each 2s at most, and 4000 rows at most. An
-- outing with no map has none. The check of the map against its placement, the reached cells of a floor and the questions
-- about doors read it.
CREATE TABLE vacuum_outing_track (
    -- The outing.
    vacuum_outing_id INTEGER NOT NULL REFERENCES vacuum_outing (id) ON DELETE CASCADE,
    -- The time at which the vacuum reported the place.
    reported_ms      INTEGER NOT NULL,
    -- The x of the vacuum's place on the map.
    map_x_m          REAL NOT NULL,
    -- The y of the vacuum's place on the map.
    map_y_m          REAL NOT NULL,
    -- The places of an outing, in the order of time.
    PRIMARY KEY (vacuum_outing_id, reported_ms)
) STRICT, WITHOUT ROWID;


-- One standstill of a vacuum: a period in which it did not move, and the engine measured its tag. A standstill on the dock
-- at night has no outing. The engine creates the row at the end of the standstill, so `created_ms` gives the order of the
-- standstills, even when the start or the end is not known.
--
-- The engine computes the checks of a standstill from its columns and its signal strengths, such as whether three scanners
-- heard enough packets. It always uses the present limits, also for an old standstill. Every 14 days, the Beacon program
-- pauses in a cell near the stairs, which the engine computes from the map. The newest standstill of the map with the
-- `place_choice_reason` 'near_stairs' says when that was last. The cell itself does not say it, because the vacuum can stop
-- in the cell next to it.
--
-- The place is the mean of the places that the vacuum reported during the standstill, on its map. The engine computes the
-- place in the house, its floor and its room from the placement of the map. The cell is the square of 0.5m on the map that
-- contains the place, and SQLite computes the two cell columns from the place. The Beacon program asks how often and from
-- which heading it measured a cell, and the index on the cell answers that. A standstill counts for its cell when it has a
-- place and no restart ended its outing.
CREATE TABLE vacuum_standstill (
    -- The key of the row.
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The vacuum that stood still.
    vacuum_id                  INTEGER NOT NULL REFERENCES vacuum (id) ON DELETE RESTRICT,
    -- The outing of the standstill. NULL: it was on the dock at night.
    vacuum_outing_id           INTEGER,
    -- 'pause': the Beacon program stopped the vacuum for 90s in a clean. 'still': the vacuum stood still by itself in an
    -- outing. 'target': the vacuum stood at a target of a room location run. 'dock': it stood on its dock, at night or after
    -- a clean.
    standstill_type            TEXT NOT NULL CONSTRAINT vacuum_standstill_standstill_type_words CHECK (standstill_type IN ('pause', 'still', 'target', 'dock')),
    -- The address of the tag that the scanners heard. In an outing it can be another one than the outing's, because the tag
    -- can change its address, and a person can put another tag on the vacuum. NULL: the address is not known.
    tag_address_id             INTEGER REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- ---- the span
    -- The start: the vacuum stood still from this time. NULL: the vacuum stopped too late for a pause, or the start is not
    -- known, such as after a restart of the engine. `early_end_reason` says which.
    start_ms                   INTEGER,
    -- The end: the last place report of a still, and the command that ended a pause. The length of a calibration point from
    -- a still is the difference of the two times. A pause that the vacuum started too late has an end and no start. NULL:
    -- the end is not known.
    end_ms                     INTEGER,
    -- ---- the place
    -- The vacuum's map. In an outing, it is the map of the outing. NULL: the vacuum gave no map.
    vacuum_map_id              INTEGER,
    -- The x of the place on the map: the mean of the reported places. NULL: the vacuum reported no place.
    map_x_m                    REAL,
    -- The y of the place on the map.
    map_y_m                    REAL,
    -- The column of the place's cell in the map's grid of cells of 0.5m. SQLite computes it from `map_x_m`.
    half_meter_cell_x_index    INTEGER GENERATED ALWAYS AS (CAST(map_x_m * 2 AS INTEGER) - (map_x_m * 2 < CAST(map_x_m * 2 AS INTEGER))) VIRTUAL,
    -- The row of the place's cell in that grid. SQLite computes it from `map_y_m`.
    half_meter_cell_y_index    INTEGER GENERATED ALWAYS AS (CAST(map_y_m * 2 AS INTEGER) - (map_y_m * 2 < CAST(map_y_m * 2 AS INTEGER))) VIRTUAL,
    -- The count of places that the vacuum reported during the standstill. With the spread below, it says whether the vacuum
    -- really stood still, and how sure the mean is.
    place_report_count         INTEGER NOT NULL DEFAULT 0 CONSTRAINT vacuum_standstill_place_report_count_limit CHECK (place_report_count >= 0),
    -- The largest distance of a reported place from the mean. NULL: the vacuum reported no place.
    place_spread_m             REAL CONSTRAINT vacuum_standstill_place_spread_m_limit CHECK (place_spread_m >= 0),
    -- The distance from the first reported place to the last. A standstill counts for a score and for a calibration point
    -- only when this distance and the spread are both small. NULL: the vacuum reported no place.
    place_drift_m              REAL CONSTRAINT vacuum_standstill_place_drift_m_limit CHECK (place_drift_m >= 0),
    -- The vacuum's heading on the map at the first report, from the x axis to the y axis. NULL: the vacuum gave none.
    map_heading_degrees        REAL,
    -- The distance from the place to the dock of that time. A standstill near the dock counts for no score, and one on the
    -- dock counts only when the vacuum is still there. No other row says where the dock was then. NULL: the dock or the
    -- place is not known.
    dock_distance_m            REAL CONSTRAINT vacuum_standstill_dock_distance_m_limit CHECK (dock_distance_m >= 0),
    -- The fit of the vacuum's map to its placement at a standstill with no outing, by the same words. An outing has one
    -- value for all of its standstills. NULL: the standstill is in an outing, or the engine did not check it.
    placement_check            TEXT CONSTRAINT vacuum_standstill_placement_check_words CHECK (placement_check IN ('fits', 'does_not_fit')),
    -- ---- a pause, and a target
    -- Why the Beacon program chose the place of a pause. 'probe': no pause was in its cell yet. 'revisit': earlier pauses
    -- were in the cell, and the vacuum now has another heading. 'near_stairs': the cell near the stairs, each 14 days.
    -- 'survey': a cell of `vacuum_survey_spot`. Such a standstill never becomes a calibration point, so that the scores have
    -- places that the calibration never saw. NULL: no pause, or a pause whose reason the engine lost in a restart.
    place_choice_reason        TEXT CONSTRAINT vacuum_standstill_place_choice_reason_words CHECK (place_choice_reason IN ('survey', 'probe', 'revisit', 'near_stairs')),
    -- Why the standstill ended early, or measured nothing:
    --   'pause_skipped': a person ended this pause.
    --   'clean_skipped': a person asked for no more pause in this clean.
    --   'program_disabled': a person disabled the Beacon program.
    --   'not_licensed': the house has no license for the vacuums, or their import is off.
    --   'line_up_undone': a person undid the line-up of the map.
    --   'taken_over': a person or another program sent the vacuum a command.
    --   'not_paused': the vacuum no longer said that it was paused.
    --   'moved': the vacuum changed its place during the pause.
    --   'low_battery': the battery was too low. 'error': the vacuum had an error.
    --   'landed_on_return': the pause started while the vacuum drove back to its dock.
    --   'late_pause': the vacuum stopped too late. 'not_resumed': the vacuum did not go on after the pause.
    --   'engine_restart': the engine restarted. 'engine_stop': the engine's own stop ended the pause.
    -- NULL: the pause ran to its end.
    early_end_reason           TEXT CONSTRAINT vacuum_standstill_early_end_reason_words CHECK (early_end_reason IN ('pause_skipped', 'clean_skipped', 'program_disabled', 'taken_over', 'landed_on_return', 'late_pause', 'low_battery',
                                                                                                                     'error', 'not_licensed', 'moved', 'not_paused', 'engine_restart', 'engine_stop', 'line_up_undone',
                                                                                                                     'not_resumed')),
    -- The vacuum's status at the start, by Valetudo's word. A standstill with an error at its start or its end counts for no
    -- score. NULL: not known.
    vacuum_status_at_start     TEXT CONSTRAINT vacuum_standstill_vacuum_status_at_start_words CHECK (vacuum_status_at_start IN ('error', 'docked', 'idle', 'returning', 'cleaning',
                                                                                                                                   'paused', 'manual_control', 'moving')),
    -- The vacuum's status at the end, by Valetudo's word. A standstill on the dock counts only when the vacuum is still
    -- docked at its end. NULL: not known.
    vacuum_status_at_end       TEXT CONSTRAINT vacuum_standstill_vacuum_status_at_end_words CHECK (vacuum_status_at_end IN ('error', 'docked', 'idle', 'returning', 'cleaning',
                                                                                                                               'paused', 'manual_control', 'moving')),
    -- ---- a standstill on the dock
    -- 1: the alarm that the tag fell off held at that time. The engine then does not use the signal strengths of this night
    -- as the ones of the dock. NULL: the standstill is not on the dock, or it is not known.
    tag_fell_off_alarm         INTEGER CHECK (tag_fell_off_alarm IN (0, 1)),
    -- ---- what the engine decided
    -- What the tag rules decided. 'proven': the tag was on the vacuum. 'refuted': the rules have evidence against it. NULL:
    -- the rules did not decide.
    tag_judgment               TEXT CONSTRAINT vacuum_standstill_tag_judgment_words CHECK (tag_judgment IN ('proven', 'refuted')),
    -- Whether the engine created a calibration point from the standstill. It decides this once for each standstill:
    --   'created': it created a point. When no `calibration_point.vacuum_standstill_id` references this standstill now, a
    --     person deleted the point. The engine never clears this word, so it does not create the point again. Only an undo
    --     of that delete does.
    --   'covered': there were already enough points near the place, by the limit that a person set with the slider.
    -- NULL: no decision yet, or a person moved the slider, and the engine decides again. When a standstill cannot become a
    -- point, the engine computes the reason from the other columns and the signal strengths, such as too few scanners.
    calibration_point_decision TEXT CONSTRAINT vacuum_standstill_calibration_point_decision_words CHECK (calibration_point_decision IN ('created', 'covered')),
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a calibration point's standstill: the point's outing is then its standstill's outing.
    UNIQUE (id, vacuum_outing_id),
    -- The parent key of a Wi-Fi report.
    UNIQUE (id, vacuum_id),
    -- A standstill in an outing is of the same vacuum.
    FOREIGN KEY (vacuum_outing_id, vacuum_id) REFERENCES vacuum_outing (id, vacuum_id) ON DELETE RESTRICT,
    -- A standstill in an outing is on the map of the outing, and it follows when the outing gets another map.
    FOREIGN KEY (vacuum_outing_id, vacuum_map_id) REFERENCES vacuum_outing (id, vacuum_map_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    -- A standstill on the dock can only be on a map of its own vacuum.
    FOREIGN KEY (vacuum_map_id, vacuum_id) REFERENCES vacuum_map (id, vacuum_id) ON DELETE RESTRICT,
    -- A place on the map has both numbers, or the vacuum reported none.
    CONSTRAINT vacuum_standstill_place_complete CHECK ((map_x_m IS NULL) = (map_y_m IS NULL)),
    -- A place on a map needs the map.
    CONSTRAINT vacuum_standstill_place_needs_map CHECK (map_x_m IS NULL OR vacuum_map_id IS NOT NULL),
    -- No standstill ends before its start. One of the two times can be unknown.
    CONSTRAINT vacuum_standstill_times_in_order
        CHECK (start_ms IS NULL OR end_ms IS NULL OR end_ms >= start_ms),
    -- Only a pause has a reason for its place, because the Beacon program chooses only the places of pauses.
    CONSTRAINT vacuum_standstill_place_choice_needs_pause CHECK (standstill_type = 'pause' OR place_choice_reason IS NULL),
    -- Only a standstill on the dock says whether the alarm of a fallen tag was active.
    CONSTRAINT vacuum_standstill_alarm_needs_dock CHECK (tag_fell_off_alarm IS NULL OR standstill_type = 'dock'),
    -- Only a night on the dock belongs to no outing.
    CONSTRAINT vacuum_standstill_no_outing_only_at_dock CHECK (vacuum_outing_id IS NOT NULL OR standstill_type = 'dock'),
    -- In an outing, the outing holds the check of the placement.
    CONSTRAINT vacuum_standstill_check_needs_no_outing CHECK (placement_check IS NULL OR vacuum_outing_id IS NULL)
) STRICT;
-- The standstills of an outing.
CREATE INDEX vacuum_standstill_by_outing ON vacuum_standstill (vacuum_outing_id, vacuum_id);
-- The standstills of a vacuum, in the order of time.
CREATE INDEX vacuum_standstill_by_vacuum ON vacuum_standstill (vacuum_id, created_ms);
-- The standstills in one cell of a map, for the Beacon program that chooses where to pause.
CREATE INDEX vacuum_standstill_by_cell ON vacuum_standstill (vacuum_map_id, half_meter_cell_x_index, half_meter_cell_y_index);
-- The standstills of an address, for the delete of the address, which the foreign key refuses.
CREATE INDEX vacuum_standstill_by_tag_address ON vacuum_standstill (tag_address_id) WHERE tag_address_id IS NOT NULL;

-- One signal strength at which the vacuum itself heard its Wi-Fi, for the picture of the Wi-Fi coverage and for other
-- integrations. PadSpan decides nothing from it. A signal strength from a standstill counts ten times as much there as one
-- from a vacuum that drives. The engine keeps the newest 2000 signal strengths from standstills and the newest 5000 others.
CREATE TABLE vacuum_wifi_signal_strength (
    -- The vacuum.
    vacuum_id            INTEGER NOT NULL REFERENCES vacuum (id) ON DELETE CASCADE,
    -- The time of the measurement. For a standstill, the middle of its span.
    measured_ms          INTEGER NOT NULL,
    -- The standstill, which gives the map and the place. A standstill has one signal strength. NULL: the vacuum was driving,
    -- and the three columns below give them.
    vacuum_standstill_id INTEGER UNIQUE,
    -- The vacuum's map. NULL: the standstill gives it.
    vacuum_map_id        INTEGER,
    -- The x of the place on the map. NULL: the standstill gives it.
    map_x_m              REAL,
    -- The y of the place on the map.
    map_y_m              REAL,
    -- ---- what the vacuum said
    -- Whether the vacuum had a connection, in Valetudo's words. A place with no connection is a gap in the picture of the
    -- coverage. NULL: the vacuum did not say it.
    connection_state     TEXT CONSTRAINT vacuum_wifi_signal_strength_connection_state_words CHECK (connection_state IN ('connected', 'not_connected')),
    -- The signal strength at which the vacuum heard the access point. For a standstill, the median of several. NULL: it gave
    -- none.
    rssi_dbm             REAL CONSTRAINT vacuum_wifi_signal_strength_rssi_dbm_limit CHECK (rssi_dbm BETWEEN -127 AND 20),
    -- The address of the access point's radio. The Wi-Fi coverage names the access point by it. NULL: the vacuum gave none.
    access_point_bssid   TEXT CONSTRAINT vacuum_wifi_signal_strength_access_point_bssid_form CHECK (access_point_bssid GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The frequency band. The Wi-Fi coverage is drawn for each band. NULL: the vacuum gave none.
    frequency_band       TEXT CONSTRAINT vacuum_wifi_signal_strength_frequency_band_words CHECK (frequency_band IN ('2.4ghz', '5ghz')),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The signal strengths of a vacuum, in the order of time.
    PRIMARY KEY (vacuum_id, measured_ms),
    -- A signal strength from a standstill is of the same vacuum.
    FOREIGN KEY (vacuum_standstill_id, vacuum_id) REFERENCES vacuum_standstill (id, vacuum_id) ON DELETE RESTRICT,
    -- A signal strength can only be on a map of its own vacuum.
    FOREIGN KEY (vacuum_map_id, vacuum_id) REFERENCES vacuum_map (id, vacuum_id) ON DELETE RESTRICT,
    -- A place on the map has both numbers and its map.
    CONSTRAINT vacuum_wifi_signal_strength_place_complete CHECK ((map_x_m IS NULL) = (map_y_m IS NULL) AND (map_x_m IS NULL) = (vacuum_map_id IS NULL)),
    -- A signal strength references a standstill, which has the place, or it has its own place.
    CONSTRAINT vacuum_wifi_signal_strength_has_one_place CHECK ((vacuum_standstill_id IS NULL) = (map_x_m IS NOT NULL))
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- what the engine knows of a floor by the vacuums

-- A cell of 0.5m of a vacuum's map that the Beacon program keeps for the scores: a standstill there never becomes a
-- calibration point. The spot is on the map, because a new line-up must never move a measured place into a spot or out of
-- it. Before a standstill becomes a point, the engine tests it against the spots of each map on the floor, through their
-- placements. The Beacon program creates spots and never deletes one. The spot's place is the cell's middle, and the engine
-- computes its room from that place. A spot is a kept choice and no computed result, so a map with spots refuses its delete.
CREATE TABLE vacuum_survey_spot (
    -- The map of the spot.
    vacuum_map_id           INTEGER NOT NULL REFERENCES vacuum_map (id) ON DELETE RESTRICT,
    -- The column of the spot's cell in the map's grid of cells of 0.5m.
    half_meter_cell_x_index INTEGER NOT NULL,
    -- The row of the spot's cell in that grid.
    half_meter_cell_y_index INTEGER NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A cell of a map can be a survey spot only once.
    PRIMARY KEY (vacuum_map_id, half_meter_cell_x_index, half_meter_cell_y_index)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- the room offsets

-- One computation of the room offsets. A room offset is how far the solver's answers in a room are from the vacuum's own
-- places there on average, and the solver moves each later answer in that room by that much. A batch holds the offset of
-- each room, from each standstill that counted at that time.
--
-- The batch in use is the newest one that is not retired. When a person goes back to the batch before it, the engine
-- retires the batch in use. When a person discards the room offsets, the engine retires every batch, and it sets the
-- setting 'room_offset_start_ms', so that no later batch uses an earlier standstill. The engine keeps the newest 20
-- batches.
--
-- The solver applies the batch in use only while a setting of the house says that the room offsets are on. It applies
-- no offset in a room where the later answers were worse with the batches. The engine computes those rooms from the
-- standstills and the batches, at its start and after each clean.
CREATE TABLE vacuum_room_offset_batch (
    -- The key of the row. It is also the version of the batch, because a new batch always has a higher id, even after a
    -- delete.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The time of the batch's newest standstill. Each later standstill judges the batch.
    newest_standstill_ms INTEGER NOT NULL,
    -- The hash of the ids of the standstills that the batch was computed from, and of the placements of their maps. Where
    -- both are equal, the engine creates no new batch. The batch references none of them: its rows in `vacuum_room_offset`
    -- are the result, and no query asks for its standstills.
    standstills_sha256   TEXT NOT NULL CONSTRAINT vacuum_room_offset_batch_standstills_sha256_form CHECK (length(standstills_sha256) = 64 AND standstills_sha256 NOT GLOB '*[^0-9a-f]*'),
    -- The time at which the engine retired the batch, because a person went back to an earlier batch or discarded the room
    -- offsets. NULL: it is not retired.
    retired_ms           INTEGER,
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The offset of one room in one batch, or why the room has none.
CREATE TABLE vacuum_room_offset (
    -- The batch.
    vacuum_room_offset_batch_id INTEGER NOT NULL REFERENCES vacuum_room_offset_batch (id) ON DELETE CASCADE,
    -- The room.
    room_id                     INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- 'waiting': too few standstills, cells or cleans. 'disagree': the cells disagree. 'close': the answer is
    -- close already. 'ready': the solver moves each answer in the room by the two offset columns.
    offset_state                TEXT NOT NULL CONSTRAINT vacuum_room_offset_offset_state_words CHECK (offset_state IN ('waiting', 'disagree', 'close', 'ready')),
    -- The x of the offset that the solver adds to each answer in the room. An offset has no z, because a vacuum never
    -- measures at two heights. NULL: the state is not 'ready'.
    offset_x_m                  REAL,
    -- The y of that offset.
    offset_y_m                  REAL,
    -- 1: the standstills gave a longer offset, and the engine shortened it to the longest one that it allows. The card says
    -- so.
    offset_limited              INTEGER NOT NULL DEFAULT 0 CHECK (offset_limited IN (0, 1)),
    -- The median distance between the solver's answer and the vacuum's place in the room.
    median_error_m              REAL NOT NULL CONSTRAINT vacuum_room_offset_median_error_m_limit CHECK (median_error_m >= 0),
    -- The count of standstills in the room that the offset was computed from.
    standstill_count            INTEGER NOT NULL CONSTRAINT vacuum_room_offset_standstill_count_limit CHECK (standstill_count >= 1),
    -- The count of cells in the room that have such a standstill.
    cell_count                  INTEGER NOT NULL CONSTRAINT vacuum_room_offset_cell_count_limit CHECK (cell_count >= 1),
    -- The count of cleans that gave such a standstill.
    clean_count                 INTEGER NOT NULL CONSTRAINT vacuum_room_offset_clean_count_limit CHECK (clean_count >= 1),
    created_ms                  INTEGER NOT NULL,
    created_by                  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                  INTEGER NOT NULL,
    updated_by                  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A batch has one result for each room.
    PRIMARY KEY (vacuum_room_offset_batch_id, room_id),
    -- The solver adds an offset that is ready, and no other one has numbers.
    CONSTRAINT vacuum_room_offset_offset_and_state
        CHECK ((offset_state = 'ready') = (offset_x_m IS NOT NULL) AND (offset_x_m IS NULL) = (offset_y_m IS NULL)),
    -- Only an offset that the solver adds can be a shortened one.
    CONSTRAINT vacuum_room_offset_limited_needs_offset CHECK (offset_limited = 0 OR offset_state = 'ready')
) STRICT, WITHOUT ROWID;

-- ====================================================================== 20. The upgrade from the pre-engine version
-- The pre-engine version of PadSpan HA kept its data in Home Assistant's store files. When a home installs this version over
-- it, the upgrade reads those files once and creates the rows of this database. The tables of this part are only for that
-- upgrade, and a later version of the schema drops them.

-- One row for each store file of the pre-engine version that the upgrade read.
--
-- The upgrade runs once, in one transaction, into an empty database. When it stops in the middle, the database is still
-- empty, and the next start begins again. When a file has a row here, the upgrade never reads it again.
CREATE TABLE upgrade_store_file (
    -- The name of the store file, such as `padspan_ha.fabric`.
    store_file_name TEXT PRIMARY KEY CONSTRAINT upgrade_store_file_store_file_name_limit CHECK (length(store_file_name) >= 1),
    -- The SHA-256 hash of the file's bytes, as 64 hexadecimal digits.
    file_sha256     TEXT NOT NULL CONSTRAINT upgrade_store_file_file_sha256_form CHECK (length(file_sha256) = 64 AND file_sha256 NOT GLOB '*[^0-9a-f]*'),
    -- 'read': the upgrade read the file. The rows of `upgrade_note` name each record that it omitted or changed.
    -- 'unreadable': nothing could read the file, and the upgrade created no row from it.
    outcome         TEXT NOT NULL CONSTRAINT upgrade_store_file_outcome_words CHECK (outcome IN ('read', 'unreadable')),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- What the upgrade says about a record that it omitted, changed or could not place. These rows are the report of the
-- upgrade, and a screen shows them.
CREATE TABLE upgrade_note (
    -- The store file that held the record.
    store_file_name TEXT NOT NULL REFERENCES upgrade_store_file (store_file_name) ON DELETE CASCADE,
    -- The number of the note in its file, from 1.
    note_number     INTEGER NOT NULL CONSTRAINT upgrade_note_note_number_limit CHECK (note_number >= 1),
    -- The type of record, by the engine's word, such as 'room_outline'.
    record_type     TEXT NOT NULL CONSTRAINT upgrade_note_record_type_form CHECK (record_type GLOB '[a-z]*' AND record_type NOT GLOB '*[^a-z0-9_]*'),
    -- The key that the record had in the store file. NULL: it had none.
    pre_engine_key  TEXT CONSTRAINT upgrade_note_pre_engine_key_limit CHECK (length(pre_engine_key) >= 1),
    -- What the upgrade did with the record and why, such as 'color_not_readable'. It is the id of the sentence that a screen
    -- shows. The three columns below hold the values in that sentence.
    note_type       TEXT NOT NULL CONSTRAINT upgrade_note_note_type_form CHECK (note_type GLOB '[a-z]*' AND note_type NOT GLOB '*[^a-z0-9_]*'),
    -- The name of the thing, such as a room's, for a person who reads the report. NULL: it had none.
    record_name     TEXT CONSTRAINT upgrade_note_record_name_limit CHECK (length(record_name) >= 1),
    -- The value in the old file. NULL: the sentence needs none.
    old_value       TEXT CONSTRAINT upgrade_note_old_value_limit CHECK (length(old_value) >= 1),
    -- The value in the new row. NULL: the sentence needs none, or the upgrade created no row.
    new_value       TEXT CONSTRAINT upgrade_note_new_value_limit CHECK (length(new_value) >= 1),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The notes about a file have the numbers of their order.
    PRIMARY KEY (store_file_name, note_number)
) STRICT, WITHOUT ROWID;

-- One unique id by which Home Assistant knows an entity of the pre-engine version, with the row that the entity shows now.
-- The bridge gives each entity its new unique id by it. The entity keeps its entity id, so no automation that uses an entity
-- changes. When the bridge is done with all of them, the engine deletes the rows. Part 7.10.2 of `docs/07_UPGRADE.md` gives
-- the steps.
CREATE TABLE upgrade_unique_id (
    -- The unique id, as the pre-engine version wrote it.
    pre_engine_unique_id TEXT PRIMARY KEY CONSTRAINT upgrade_unique_id_pre_engine_unique_id_limit CHECK (length(pre_engine_unique_id) >= 1),
    -- The table that holds the new row, by its name in this schema.
    table_name           TEXT NOT NULL CONSTRAINT upgrade_unique_id_table_name_form CHECK (table_name GLOB '[a-z]*' AND table_name NOT GLOB '*[^a-z0-9_]*'),
    -- The `id` of the new row. It is not a foreign key, because the row can be in one of several tables, and the bridge
    -- needs it only in the minutes after the upgrade.
    table_row_id         INTEGER NOT NULL,
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- One key of a device of the pre-engine version that an automation, a script or a dashboard can hold, because the events,
-- the scans of NFC tags and one attribute carried it. While a device has its row here, the bridge sends the old key and
-- accepts it. The screen shows each reference that it finds and what it becomes. When a person agrees, the client saves the
-- new references in Home Assistant, and the engine deletes the rows of that device in the same step. From then on, the
-- bridge sends the `id` of the device. Part 7.10.3 of `docs/07_UPGRADE.md` gives the steps.
CREATE TABLE upgrade_device_key (
    -- Where Home Assistant can hold the key. 'event': in the data of an event, and in the id of an NFC tag that the bridge
    -- creates from it. 'attribute': in an attribute of a tracker or a sensor.
    key_type       TEXT NOT NULL CONSTRAINT upgrade_device_key_key_type_words CHECK (key_type IN ('event', 'attribute')),
    -- The key, as the pre-engine version wrote it.
    pre_engine_key TEXT NOT NULL CONSTRAINT upgrade_device_key_pre_engine_key_limit CHECK (length(pre_engine_key) >= 1),
    -- The device. A merge gives the key to the kept device.
    device_id      INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A key names one device at one kind of place.
    PRIMARY KEY (key_type, pre_engine_key)
) STRICT, WITHOUT ROWID;
