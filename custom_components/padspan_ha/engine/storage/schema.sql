-- The PadSpan engine's database, schema version 25. This one script creates each table, each index and each trigger.
--
-- The parts of the script, in order:
--    1. The authors, and the history of the configuration for each undo
--    2. The house: the floors, the rooms and their corners
--    3. The floorplans: the images of a floor, and what a person draws on them
--    4. The building elements: the built walls, the doors, the windows, the doorways and the open edges
--    5. The devices
--    6. The identifiers of a device
--    7. The receivers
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
--   17. The furniture, and what the viewer shows
--   18. The settings
--   19. The robovacs
--   20. The upgrade from the pre-engine version
--
-- Rules that hold in each table:
--
--   What gets a table or a column.
--     Something reads each fact here, or a person set it. A value that other rows give is a query, and a value that
--     the engine computes in a moment lives in its memory. A later function adds its own column.
--     A fact with one value for a row is a column of that row. A group of facts is a table of its own in two cases:
--     other rows belong to the group, or it has more than three facts that are set together and that most rows lack.
--     Such a table has its parent's `id` as its key, and no row says that the group is absent. An image or another large
--     value has a table of its own too, because an update of one column makes SQLite write the whole row again.
--
--   Names.
--     A table's name starts with the part of the application that the table belongs to, such as `floorplan_`.
--     A column's name spells each word whole, and it ends with its unit where it has one.
--     One word names one thing. Where Home Assistant has a word for it, that word is used here too, such as `group`,
--     `scene`, `notification` or `automation`, and the spelling is American. Four words differ, because the thing differs or
--     because the maintainers chose so:
--       room         a volume of the house, which an area of Home Assistant can stand for. An area has no shape
--       receiver     what Home Assistant calls a scanner. A node of ESPresense or of Tasmota is a receiver too
--       robovac      what Home Assistant calls a vacuum
--       tag          no NFC tag, which is what Home Assistant means by the word
--     The other words:
--       floorplan    an image of one floor
--       place        where a thing is in the house, in three dimensions: its x, its y and its z
--       viewer       the one picture of the house on a screen. One renderer draws one scene, and a person moves its camera:
--                    straight above the house for the plan, at an angle, or into a room. The camera is orthographic, as in a
--                    CAD program, or it has a perspective. No table and no column belongs to one of these views alone
--       layer        a group of things that the viewer draws or leaves out, such as the furniture or the floorplans
--       marker       a flat sign that the viewer or a floorplan's image shows at the place of a thing. A `mark` is another
--                    thing: a fact that is 0 or 1
--       position     the number of a thing in an order, such as in a list or along a line. It is never where a thing is
--       placement    the place, the size and the rotation of a floorplan or of a robovac's map in the house
--       width, depth and height   the size of a thing: its two sides seen from above, and how high it is
--       floor material   the material of a room's floor, indoors and outdoors
--       line-up      the act that gives a floorplan or a robovac's map its placement, by a person or by the engine
--       outline      the closed line round a room or a subzone as seen from above, and a `corner` is a point of it
--       volume       a floor, a room, a subzone or a building element: its outline or its line, with a bottom and a top
--       wall         one straight side of a room, from one corner to the next one
--       building element   a built wall, a door, a window, a doorway or an open edge. The word follows the built element of
--                    the building industry's standard, IFC. It is an upright surface with a place in the house
--       built wall   a building element that weakens a signal and has no opening. It is drawn apart from the walls of the
--                    rooms
--       entity       an entity of Home Assistant
--       report       one item of a feed: what one receiver heard of one address at one time. No text calls it a reading
--       level        the strength of a signal. A column that holds one says `rssi`, the radio standard's own word
--       visit        one sender at one spot, in the radio model
--       outing       one trip of a robovac from its start to its end: a clean, a mapping pass or a room location run
--       standstill   a time in which a robovac stood at one place
--       offset       a value that the engine adds to a level, to an answer or to a time
--       confidence   how sure the solver is of an answer
--       correction   the fit of a floorplan to a room scan, and nothing else
--       map          a robovac's own map, and nothing else
--       segment      an area of a robovac's map that the robovac cleans as one
--       group        several lights that work as one light, as in Home Assistant
--       scene        the states of lights and fans that a person saved under one name (`house_scene`)
--       view         where the camera of the viewer is, and which floors it shows. A person can save one under a name
--                    (`viewer_saved_view`)
--       preset       other things that a person saved under one name: rooms to clean (`robovac_preset`), or the look that
--                    the viewer has on every screen (`viewer_preset`). Valetudo's word `preset`, for a setting such as the
--                    fan speed, stands nowhere here. The `preset_mode` of a fan is Home Assistant's own word
--       automation   an action that an event starts. A `presence_automation` is PadSpan's own, and it is not in Home
--                    Assistant's list of automations
--       wall control a dimmer or a switch on the wall that feeds smart bulbs
--       strip        a light that is a line of lights: a strip of LEDs or a string of bulbs (`entity_light_strip`)
--       piece        a piece of furniture, a set of stairs or a model that stands in the house (`furniture_piece`)
--       recipe       what the client's builder needs to draw the form of one thing: its type, its size and its colors
--                    (`viewer_recipe`)
--       director     the part of the viewer that moves its camera by itself
--       power        an electrical power in watts, or the transmit power of a sender in dBm. It is never the supply of a
--                    light
--       tag          a device that moves with a person, a guest or a robovac
--       location     what the solver gave for a device at one time: its floor, its room and its place
--       beacon       a device at a place that a person gave it. `Beacon program` is the name of a feature: it measures a
--                    robovac's tag
--       stationary   said of a device that never moves
--       known        said of a device about which a person or a rule did something, so that the engine keeps it. The view
--                    `device_known` lists them
--       maker        the company that makes a thing: a device, a model of furniture or a robovac
--       alarm        a state that needs a person now, such as smoke, or a tag that fell off a robovac
--       notification a message that goes to a person when a device moves
--       notice       a text on a screen that a person can dismiss
--       tip          a notice about a feature of PadSpan or about its accuracy, which the client's own list names
--       shared library   the furniture that houses share over a server. A furniture library is a file that a person imported
--       span         a time with a start and an end
--     A span that runs has NULL in `end_ms`, except in the history: a history span has the last known time there, and
--     the live state in memory knows whether it runs.
--     A column that says who or what did a thing holds the word 'person' for whoever used the screen. That is no row of
--     `person`, which holds the persons of Home Assistant. An `author` is who or what creates or updates a row.
--     One verb names one operation on a row. These are the verbs of each comment here, of each document and of each message:
--       create       to insert a new row into a table
--       read         to get a row and change nothing
--       update       to change a value of a row that exists
--       delete       to remove a row from its table for good
--       reference    to hold the key of another row in a foreign key
--       clear        to update a column to NULL
--       retire       to set `retired_ms`. The row exists, and the house no longer uses the thing
--       reactivate   to clear `retired_ms`, so that the house uses the thing again
--       keep         not to delete a row, or not to update a value
--       merge        to turn the rows of two things into the rows of one thing
--       undo         to give each row of an act its values from before the act
--       restore      to put a copy, such as one of the database, in the place of the original
--       drop         to remove a table or a column from the schema, at a step to a later version
--     And one verb names one step of the engine or of a person:
--       measure      to get a value from a radio or from a sensor
--       compute      to get a value from other values
--       hear         to receive an advertisement, as a receiver does
--       discard      to take an advertisement or a report and to store nothing of it
--       omit         to create no row for a part of a file
--       assign       to say to which room, floor or device a thing belongs
--       place        to give a thing its place in the house
--       move         to give a thing another place
--       line up      to give a floorplan or a robovac's map its placement
--       install      to put a version of PadSpan into Home Assistant. No text calls a new version an update
--       upgrade      to create the rows of this database one time from the files of the pre-engine version
--
--   Ids and names.
--     A thing has the key `id`, an INTEGER that SQLite gives. A row that is a part of one thing alone, and that nothing
--     references, has the thing's key in place of an own one, with what tells the parts apart: a position, a time, a word
--     or another thing. No update changes an `id`. A client, the bridge, a file and a Home Assistant entity use it for the
--     row too, so no row has a second key of PadSpan's own.
--     Each `id` has AUTOINCREMENT, so SQLite never gives the `id` of a deleted row to a new one. A restore of an older
--     file lacks the rows that were created after it. So at a restore, the engine raises each counter in `sqlite_sequence`
--     to the counter of the file that it replaces, or by a large step where nothing can read that file. Home Assistant, the
--     bridge and a client then never find another thing under an `id` that they hold. A table with one row has the key 1.
--     An id of another system is TEXT in a column with that system's name, such as `home_assistant_area_id`, or with
--     `maker_` where a robovac's own software gives it. It is no foreign key, because the other system owns it.
--     `name` is the text that a screen shows for a thing. A person can update it, so no row and no client uses it as a key.
--     It has 1 character or more, up to the limit of its table, and a thing that a person gave no name has NULL. A floor and
--     a room always have a name. One that stands for a floor or an area of Home Assistant has the name from there, and a
--     person changes it there. The row holds it for the time before Home Assistant answers and after it deleted the area.
--     A relation between two rows is a foreign key. No query matches two tables by a name. A foreign key has the name of
--     its parent with `_id`, such as `room_id`. Where the row has another relation to the parent, the name says that
--     relation and not the table again, because the foreign key names the table: `created_by`, `merged_into`,
--     `wall_control_id`. The table stays in the name where the relation alone would mislead, such as `tag_device_id`,
--     because a tag id is something else in Home Assistant.
--
--   Home Assistant's entities.
--     Each entity that PadSpan uses is a row of `entity`, and each other table references that row. When Home Assistant
--     gives an entity a new id, the engine updates that one row. A new id never changes the domain, the part before the dot,
--     and a trigger holds that. A foreign key that takes entities of some domains alone says so. Where a row lets PadSpan
--     switch an entity with no person present, that is a security rule: the row repeats `entity.domain` in a column, a CHECK
--     lists the domains, and the foreign key holds both. At each other such foreign key, the engine tests the domain at the
--     save. A column of `entity` itself that belongs to one domain has a CHECK.
--
--   Places.
--     The house has three dimensions and one frame, in meters: an x, a y and a z that goes up. The z is 0 at the surface of
--     the ground floor, unless a person gave that floor another one. Each thing has one place in the frame, stored one
--     time, and each part of the application reads that one: the solver, the calibration, the rules and the
--     viewer. The same holds for what a thing is and how large it is, such as the type of a lamp. A table starts with
--     `viewer_` only where its facts are about the picture and not about the thing.
--     A point has all three numbers, or it has no place. A row that is a place itself, such as a calibration point, has
--     `x_m`, `y_m` and `z_m`. A thing that has a place among its other facts has `placed_x_m`, `placed_y_m` and
--     `placed_z_m`. Where nobody gave the height of a thing, the engine takes the usual one for its type and sets a mark
--     that ends in `_is_provisional`. So each reader gets a whole place, and a screen can ask for the real height. A thing
--     that another thing shows has no second place: where a piece of furniture shows an entity, the entity is at the piece.
--     A volume has a bottom and a top: `bottom_z_m` and `top_z_m`. Where a subzone or a building element has none, it has
--     those of the room at its place, or else those of its floor. A room with none has those of its floor. One function of
--     the engine gives them to each reader.
--     No column holds a height above a floor. A person types such a height and reads it, and the engine computes the z from
--     it and from the surface at that place. A column that ends in `height_m` is a size.
--     When the bottom of a floor or of a room gets another z, the engine moves each thing on it by the same difference, in
--     the same transaction. A thing that gets another floor moves by the difference of the two surfaces. When the top of a
--     floor moves, a room with a top of its own keeps it.
--     These tables have a z that moves with its floor:
--       room building_element subzone device receiver entity entity_light_strip_point furniture_piece calibration_point
--       accuracy_finding_answer robovac_map_placement
--     And these keep their z. The first three say what was true at their time. The last one holds the point at which a
--     camera looks, and no thing is there:
--       history_device_location capture_device_location capture_statement viewer_saved_view
--     The floor of a thing says to which storey a thing belongs, and so with which storey the viewer draws it and how many
--     floors a signal crosses. It is no second form of the z: a lamp under a gallery hangs higher than the gallery's surface
--     and belongs to the hall.
--     Two kinds of place are stored where something measured them, and the engine computes the house's place from them:
--       - a place on an image, as a fraction of it: the two ends of a known length, what a file gave, what an AI proposed
--       - a place on a robovac's own map, in meters from the map's origin (`map_x_m` and `map_y_m`): what the robovac
--         measured. The line-up of the map gives the place in the house with its z, so a better line-up corrects each of
--         them.
--     No column says on which floorplan a person placed a thing, because its place says it: a thing is on each floorplan of
--     its floor whose area holds the place. An outline, a line or a strip is where its middle is, and it moves whole. So a
--     person can drag a thing to another floorplan or to another floor, and the engine updates its place and its floor, and
--     nothing else.
--     When the place, the size, the rotation or the shear of a floorplan changes, the save moves the image alone, or the
--     image with the things on it. The screen lists the things, and a person chooses. The engine then updates each such
--     place in the same transaction, as if the place were a fraction of the image. The rotation of a thing follows too, and
--     on a mirrored image a door changes the side of its hinges. A thing that is also on another measured floorplan stays
--     at first, because it fits that one.
--     A place that is on no measured floorplan and on one with a provisional placement is provisional too, and no solve
--     reads it.
--
--   The order of the columns.
--     First `id`. Then the foreign keys to the rows that the row belongs to. Then the name and the type. Then the row's own
--     facts in groups of one function, each group under one comment line of dashes. Then what the engine computes and
--     keeps. Then `retired_ms`, and last the four columns of who and when. In a group, `x` comes before `y` and `z`, and a
--     start comes before its end.
--
--   Who created a row and when, and who updated it last.
--     Four columns say it in each table, and their comment is here alone:
--       created_ms            the time at which the row was created
--       created_by   the `author` that created it
--       updated_ms            the time of the last update of the row. Before the first one, it is the time of the create
--       updated_by   the `author` of that update, and before the first one the author of the create
--     So whoever looks at a row sees it at once. The history of part 1 says what an update changed. It holds the
--     configuration alone, and the retention deletes its old acts.
--     The four are facts of the row. A fact of the thing has a column of its own: the time of a measurement, and the way in
--     which a thing was created (`creation_method`). Where such a time can never differ from the time of the row, no column
--     repeats it: the comment of the table then says which time it is, as for a notification to a person. A row that the
--     upgrade creates has the time that the old file gives for the thing, or else the time of the upgrade, and the author is
--     the upgrade. A create that forgets them is an error, because none of the four has a default. No update can forget
--     them: a TEMP trigger sets the last two after each update, also after one by a foreign key. An undo that creates a
--     deleted row again gives it the time and the author of its first create, and the undo is its last update.
--     Nine tables lack the four. In `author`, `config_act`, `config_change` and `config_change_value`, the act itself is who
--     and when. These five hold one row for each measurement or each solve: `history_rssi_report`,
--     `history_device_location`, `capture_rssi_report`, `capture_device_location` and `robovac_outing_track`. The engine
--     alone creates their rows, each row has its own time, and the four columns would make the largest tables much larger.
--
--   Descriptions.
--     Each table and each column has a comment directly above it, except the four columns of who and when. It says what the
--     row and the column mean. Each rule, each key of several columns, each index and each trigger has one too. It says
--     why the rule holds, or what the index is for.
--     A column that can be NULL says what NULL means. Where columns are NULL together, the first one of them or the
--     group's line says it, such as the x of a place for its y.
--
--   Types and units.
--     Each table is STRICT, so a column holds its declared type alone (SQLite 3.37.0 and later).
--     The engine rounds no value that it measures, computes or stores, so each one is a REAL in its full precision. A
--     screen rounds a value for its reader. A step rounds only where a whole number is a part of its method, such as the
--     column of a cell in a grid. An INTEGER holds a count, a time, an order, or a whole number that a person or a sender
--     gave.
--     A time is an INTEGER of milliseconds since 1970-01-01 UTC, in a column that ends in `_ms`.
--     A length is a REAL in meters (`_m`), in each table.
--     A share is a REAL from 0 to 1, in a column that ends in `_fraction`, such as a brightness or a loudness. No
--     column holds a percentage. A screen shows one.
--     A place on a floorplan's image is a REAL, a fraction of the image's width or height (`_fraction`). x counts from the
--     left edge and y from the top edge. On the image it is from 0 to 1.
--     An angle is a REAL in degrees (`_degrees`), in each table. So a quarter turn is exactly 90. Each thing stands upright,
--     so a rotation is round the vertical axis.
--     A duration that a person sets is in seconds (`_s`). A duration that the engine measures is an INTEGER in
--     milliseconds (`_ms`), as a time is. A time of the day is an INTEGER of minutes after midnight (`_minute_of_day`).
--     A fact that is not known is NULL. No word list has a word for it.
--     A signal level that a receiver measured is a REAL in dBm (`_dbm`). A power that a sender states about itself is a
--     whole number of dBm.
--     An id that has a written form is TEXT in that form. A Bluetooth address is `AA:BB:CC:DD:EE:FF` in upper case. A
--     UUID has 36 characters with its hyphens, in lower case. A hash, a key and an Eddystone id are hexadecimal
--     digits in lower case. A BLOB holds raw data alone.
--     A color is TEXT in the form `#rrggbb`, in lower case.
--     No row holds a text that PadSpan itself writes for a person. The row holds the id of the text and the values in it.
--     The words are in the catalog of each language, under a key that starts with that id. So a person reads an old row in
--     the language that is set now. Such an id is lower case English with underscores, such as `guest_tags`.
--     A text has 1 character or more. Three kinds of text have three kinds of limit:
--       - a text that a person typed has the limit that the screen gives
--       - a text that only a person reads, and that a radio, a feed or a file gave, has a limit against a sender that sends
--         too much. The engine cuts it there
--       - an id, a path or a word of another system, by which PadSpan finds a thing or gives an order, has no upper limit,
--         and the engine never cuts one, because a cut id is another id. The id of an entity is the exception: Home
--         Assistant itself allows 255 characters at most
--     A fact has a column, and a list has rows. A column holds a JSON text only where somebody else owns the form of the
--     value, each reader reads it whole, and no query reads inside. These are all of them:
--       - what another system gave and gets back, or what a replay needs byte for byte: the answer of an AI in
--         `floorplan_ai_read`, the settings and the states of a WLED light in `light_wled` and `light_wled_state`, and the
--         map of a robovac in `robovac_map_read`
--       - the solver's own input and state in `capture_session`, `capture_input_change` and `capture_device`. Their form
--         belongs to the version of the solver that wrote them
--       - `parameters` and `details` in `viewer_recipe`. Each of the 40 types of a thing has other parameters, the client's
--         builders own them, and the shared library owns the fields of the sheet
--       - the key of a changed row in `config_change`, because each table has other key columns
--     A switch is an INTEGER of 0 or 1.
--     A `list_position` is an order alone. Two rows can hold one number, and the row with the smaller key is then first.
--     An `outline_position` and a `line_position` are the position of a point in its outline or its line, from 0. It is an
--     order and no identity. A point that a person edits is a row with its own `id`, so an update of one point changes no
--     other row, and the history says which point changed. SQLite tests the order after each row. So before the engine
--     creates a point between two others, it raises the position of each later one by 1, one row at a time, from the last
--     one down. After a delete, it lowers them from the first one up. The points that a file or an AI gave have no `id`,
--     because nobody edits them.
--     An outline has three corners or more, or exactly two. An outline with two is a circle: the corner at the position 0
--     is its center, and the corner at the position 1 is a point on the circle. No other outline can have two corners,
--     because a closed line with two corners has no area. One function of the engine gives the outline of a room or a
--     subzone to each reader, and it computes the circle there. A move of the center moves both corners.
--     The engine refuses to delete a corner of an outline with three, because the other two would be a circle.
--
--   Rows that the engine keeps.
--     The engine keeps a row of `floor`, `room`, `receiver`, `robovac`, `robovac_map`, `robovac_segment`, `robovac_outing`
--     or `robovac_standstill` while the history, the calibration or another thing of the house references it. Those foreign
--     keys refuse the delete, and the engine retires the row where the table has `retired_ms`. A person can delete a row
--     that nothing of this kind references, such as a room that the house never used. The delete also deletes its own parts,
--     such as the corners of a room, and what the engine learns or computes again, such as a learned level. A choice that
--     the engine keeps, such as a survey spot, is no such result, so it refuses the delete.
--     A reference to a retired floor or room counts as no floor or no room, until the row is reactivated. A list of rooms is
--     the exception, such as the rooms of a notification rule: a retired room is still in its list and matches nothing. So a
--     list never becomes empty by it, because an empty list means each room.
--     An index exists where a query needs it, or where a delete searches a large table.
--
--   What a delete also deletes.
--     A foreign key deletes its row with the parent (`CASCADE`) in three cases alone. The row is a part of a thing that only
--     a person deletes, such as a corner of a subzone. Or it is a result that the engine computes again, such as a learned
--     level. Or it is an answer about a thing, and it says nothing without the thing (`accuracy_finding_answer`).
--     The engine itself deletes a device that nobody identified, an address, and an entity that no row references. No such
--     delete can delete a person's work or a measured history: those foreign keys refuse it (`RESTRICT`), and so do the ones
--     to a person and to a receiver. So the engine's code first deletes each such kind of row by its name. A kind that the
--     code forgets gives an error, and no row is deleted with no word.
--     A foreign key is cleared (`SET NULL`) where the row is true without it.
--     No trigger deletes or updates a person's work. The comments of `floorplan` and `device` give the steps of the two
--     deletes that touch the most. Part 4.5.4 of `docs/04_DATABASE.md` gives each other one.
--
--   What an undo needs.
--     Each change of the configuration is in the history of part 1 with the value from before and the value after it. So no
--     table has a column for an undo, and a person's delete deletes the row from its table. One thing has an undo of its
--     own: a batch of room offsets, because the engine computes the batches and judges each one
--     (`robovac_room_offset_batch`).
--
--   Rules in the schema.
--     A word list, a limit and a rule over several columns are a CHECK with a name. An error gives the name, and
--     ALTER TABLE can replace such a CHECK (SQLite 3.53.0 and later). A rule over several columns names each case of a NULL,
--     because SQLite lets a row pass where a CHECK gives NULL.
--     Where a table holds the facts of one type of its parent alone, it repeats the type in a column with one possible
--     value, and its foreign key holds the type too. A row for a parent of another type is then impossible.
--     A trigger runs AFTER its statement. Each foreign key says what it does at a delete. Where the key of a parent is
--     itself the `id` of an owner, such as `device_notification_rule.device_id`, the foreign keys to it also follow an
--     update of that key (`ON UPDATE CASCADE`). So a merge gives the row and its own rows to the thing that the engine
--     keeps.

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
    name                   TEXT CONSTRAINT author_name_limit CHECK (length(name) BETWEEN 1 AND 255),
    -- Home Assistant gives the name of a user alone.
    CONSTRAINT author_name_needs_user CHECK (name IS NULL OR home_assistant_user_id IS NOT NULL),
    -- No user stands behind the engine and the upgrade.
    CONSTRAINT author_engine_has_no_user CHECK (home_assistant_user_id IS NULL OR author_type NOT IN ('engine', 'upgrade'))
) STRICT;
-- One row for each type with each user, and one row for each type with no user.
CREATE UNIQUE INDEX author_identity ON author (author_type, ifnull(home_assistant_user_id, ''));

-- ------------------------------------------------ the history of the configuration
-- Each change of what a person or an AI set up, with the value from before and the value after it. A person can undo one
-- act, a group of acts, or each act after a point in time.
--
-- How the engine records a change. When it opens the database, it creates a TEMP trigger for each create, update and delete
-- in the tables below, from the columns that each table has. So this script holds none of them, and no path in the code can
-- forget a change. A trigger also runs for a row that a foreign key deletes or updates. The triggers write into the open
-- act: the engine opens one act for each command, and the whole command is one transaction. They record no change of
-- `updated_ms` and `updated_by`, because the act has both.
--
-- How an undo works. It reads the changes of the act from the last to the first. It deletes each row that the act created,
-- creates each row that the act deleted, and updates each other row to its values from before. It computes nothing. An undo
-- is an act too, so a person can undo it. An undo to a point in time undoes each act after it, and the configuration is
-- then as it was. Four cases differ, and the screen lists each row of them:
--   - In the undo of one older act, the engine keeps a row that a later act updated in the same columns. It creates no row
--     whose key or name another row has now.
--   - The engine retires a row that the act created and that a measured history now references, such as a room. It does not
--     delete it.
--   - A deleted row can reference a row that no undo creates again, such as a device that the engine deleted. The foreign
--     key's own delete rule then holds: the engine clears the reference, or it does not create the row, or it refuses the
--     undo.
--   - An undo creates no measured history again that a delete deleted, and no row of the third list.
-- After an undo, the engine computes the results of the updated rows again, such as the calibration points of a robovac's
-- map.
--
-- Each table of the database is in one of three lists:
--
--   needs an act: a change with no open act is an error, so no change of the configuration can be missing in the history.
--     floor room room_corner floorplan floorplan_known_length floorplan_file floorplan_file_omitted_part
--     floorplan_file_room
--     floorplan_file_room_corner floorplan_file_wall_end floorplan_file_piece building_element building_element_point
--     building_element_door building_element_window building_element_open_edge device_notification_rule
--     device_notification_rule_room receiver person person_figure entity entity_media_player entity_media_source
--     entity_light_strip entity_light_strip_point entity_house_job house_scene
--     house_scene_light house_scene_fan
--     light_room_rule light_room_rule_entity light_day_curve light_day_curve_end light_group light_group_member
--     light_group_wake_up light_group_wake_up_weekday light_group_bedtime
--     light_group_bedtime_weekday light_wled_group light_wled relay_build relay_build_part subzone subzone_corner
--     presence_automation identifier_ingest_rule furniture_piece viewer_recipe viewer_recipe_color
--     viewer_director_subject
--     viewer_director_subject_room viewer_director_alarm viewer_saved_view viewer_preset
--     robovac_map_placement
--     robovac_preset robovac_preset_room accuracy_finding_answer
--
--   recorded with an act: the engine creates and updates these rows by itself too, and that is no change of the
--   configuration. A setting that only holds how far a person came with a guide also needs no act.
--     device identifier_address identifier_address_guess identifier_address_refusal identifier_ibeacon_device
--     identifier_eddystone identifier_entity floorplan_ai_session floorplan_ai_question floorplan_ai_question_point
--     floorplan_ai_suggestion floorplan_ai_suggestion_point floorplan_ai_suggestion_placement
--     floorplan_ai_suggestion_stairs calibration_sender
--     calibration_point calibration_receiver_level robovac robovac_map robovac_segment setting
--
--   never recorded: a measurement, a result, a recording, a large file, the name of a guest, which a person can delete for
--   good, and a secret. No undo creates a phone key again that a person deleted.
--     author config_act config_change config_change_value floorplan_image floorplan_ai_read
--     identifier_address_payload identifier_address_question identifier_ibeacon identifier_phone_key light_wled_state
--     client_locate_device
--     calibration_radio_sender_level calibration_radio_receiver_line calibration_accuracy_test
--     calibration_accuracy_test_point calibration_radio_model history_rssi_report
--     history_device_location history_room_span history_heard_span history_heard_span_receiver capture_session
--     capture_device capture_device_address capture_rssi_report capture_device_location capture_input_change
--     capture_statement accuracy_daily_statistic accuracy_occupancy_check guest_stay guest_stay_room
--     guest_stay_earlier_total guest_stay_earlier_total_room guest_stay_off_limits_room guest_stay_notification
--     furniture_model_library furniture_model furniture_model_rotation furniture_model_file client_tip robovac_tag_alarm
--     robovac_error_stop
--     robovac_map_read robovac_outing robovac_outing_track robovac_outing_accuracy robovac_standstill robovac_wifi_level
--     robovac_survey_spot robovac_room_offset_batch robovac_room_offset upgrade_store_file upgrade_note upgrade_key

-- One act: what one command of a person, of an AI, of Home Assistant or of the engine changed. An act that changed nothing
-- has no row.
CREATE TABLE config_act (
    -- The key of the row. A later act has a higher one.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The first act of the group that the act belongs to, such as the first save in a session of an AI. A person can undo
    -- the whole group at one time. NULL: the act is the first one of its group, or it belongs to no group.
    first_act_id  INTEGER REFERENCES config_act (id) ON DELETE SET NULL,
    -- The act that this one undoes. For an undo to a point in time, the oldest act of those. NULL: the act is no undo, or
    -- the retention deleted that act.
    undoes_act_id INTEGER REFERENCES config_act (id) ON DELETE SET NULL,
    -- What the act did, such as 'floorplan_move'. It is the id of the sentence that a screen shows. A later version adds
    -- acts, so the list is open.
    act_type      TEXT NOT NULL CONSTRAINT config_act_act_type_limit CHECK (length(act_type) BETWEEN 1 AND 60),
    -- Who did it. For a rule of the engine, such as the line-up of a robovac's new map, it is the engine. For an act of the
    -- pre-engine version, with its undo, it is the upgrade.
    author_id     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The time of the act.
    acted_ms      INTEGER NOT NULL
) STRICT;
-- The acts of a group, and the undo of an act.
CREATE INDEX config_act_by_first_act ON config_act (first_act_id) WHERE first_act_id IS NOT NULL;
-- The acts that undid an act, so that a screen can say it beside the act.
CREATE INDEX config_act_by_undone_act ON config_act (undoes_act_id) WHERE undoes_act_id IS NOT NULL;
-- The retention deletes the acts before its limit.
CREATE INDEX config_act_by_time ON config_act (acted_ms);

-- One row of one table that an act created, updated or deleted.
CREATE TABLE config_change (
    -- The key of the row. The changes of an act have the order of their keys.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The act.
    config_act_id INTEGER NOT NULL REFERENCES config_act (id) ON DELETE CASCADE,
    -- The table that holds the row, by its name in this script. A step to a later schema version that renames a table
    -- updates the name here too.
    table_name    TEXT NOT NULL CONSTRAINT config_change_table_name_limit CHECK (length(table_name) BETWEEN 1 AND 60),
    -- The key of the row in that table, as a list of its key columns, such as [12]. It is no foreign key, because an act
    -- can delete the row.
    row_key       TEXT NOT NULL CHECK (json_valid(row_key)),
    -- What happened to the row.
    change_type   TEXT NOT NULL CONSTRAINT config_change_change_type_words CHECK (change_type IN ('create', 'update', 'delete'))
) STRICT;
-- The changes of an act, and the history of one thing.
CREATE INDEX config_change_by_act ON config_change (config_act_id);
-- The changes of one row, for the history of one thing.
CREATE INDEX config_change_by_row ON config_change (table_name, row_key);

-- One column of such a row: its value before the act and its value after it. Both are here, so an undo reads one row and
-- searches no earlier change. For a created row and a deleted one, each column with a value has a row. The support report
-- gives the acts, the tables and the columns of the history, and never a value, because one can be an e-mail address.
CREATE TABLE config_change_value (
    -- The change.
    config_change_id INTEGER NOT NULL REFERENCES config_change (id) ON DELETE CASCADE,
    -- The column, by its name in this script. A step to a later schema version that renames a column updates the name here
    -- too, and one that drops a column deletes its rows here.
    column_name      TEXT NOT NULL CONSTRAINT config_change_value_column_name_limit CHECK (length(column_name) BETWEEN 1 AND 80),
    -- The value before the act, in its own type and its full precision. NULL: the column was NULL, or the act created the
    -- row.
    before_value     ANY,
    -- The value after the act. NULL: the column is NULL, or the act deleted the row.
    after_value      ANY,
    -- A change has one row for each column.
    PRIMARY KEY (config_change_id, column_name),
    -- A value that stayed the same has no row.
    CONSTRAINT config_change_value_states_a_change CHECK (before_value IS NOT after_value)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 2. The house

-- One storey of the house.
CREATE TABLE floor (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The Home Assistant floor that the floor represents, by Home Assistant's id. NULL: the floor represents no Home
    -- Assistant floor. The live input says whether Home Assistant still has that floor.
    home_assistant_floor_id TEXT CONSTRAINT floor_home_assistant_floor_id_limit CHECK (length(home_assistant_floor_id) >= 1),
    -- The name of the floor.
    name                    TEXT NOT NULL CONSTRAINT floor_name_limit CHECK (length(name) BETWEEN 1 AND 80),
    -- ---- the place of the floor in the house
    -- The storey number: 0 is the ground floor, and a basement is below 0. The engine updates it at each change of the
    -- floors in Home Assistant: by their levels when each floor there has one, or else by their names and their order. The
    -- floors have one order, by this number and by the z of their surfaces: a save that breaks it is refused.
    storey_number           INTEGER NOT NULL CONSTRAINT floor_storey_number_limit CHECK (storey_number BETWEEN -1000 AND 1000),
    -- The z of the floor's finished surface. The usual ground floor has 0.
    bottom_z_m              REAL NOT NULL CONSTRAINT floor_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 500),
    -- 1: nobody gave that z. The engine then computes it again at each change of a floor below: it is the top of the next
    -- floor down. The z is stored all the same, because the z of each thing on the floor was computed from it, and a later
    -- version of the engine can take another usual height.
    bottom_z_is_provisional INTEGER NOT NULL DEFAULT 1 CHECK (bottom_z_is_provisional IN (0, 1)),
    -- The z at which the storey ends: the ceiling of each room with no top of its own. A person gives it as the height from
    -- this surface to the next one. The hall under a gallery ends above the gallery's surface, so it is a fact of its own.
    top_z_m                 REAL NOT NULL CONSTRAINT floor_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- 1: nobody gave the height of the storey, and the engine took the usual one of 2.8m. The setup asks for the real one.
    top_z_is_provisional    INTEGER NOT NULL DEFAULT 1 CHECK (top_z_is_provisional IN (0, 1)),
    -- ---- how the views draw the floor
    -- The color of the floor's outside walls. NULL: the default color.
    outside_wall_color      TEXT CONSTRAINT floor_outside_wall_color_form CHECK (outside_wall_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- 1: a person chose that the viewer shows this floor alone. One floor at most has it. No floor has it: the viewer shows
    -- each one.
    shown_alone             INTEGER NOT NULL DEFAULT 0 CHECK (shown_alone IN (0, 1)),
    -- ---- the life of the row
    -- The time at which the engine retired the floor. NULL: the floor is in use.
    retired_ms              INTEGER,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A storey ends above its own surface.
    CONSTRAINT floor_top_above_bottom CHECK (top_z_m > bottom_z_m)
) STRICT;
-- One floor at most is shown alone.
CREATE UNIQUE INDEX floor_shown_alone ON floor (shown_alone) WHERE shown_alone = 1;
-- One floor in use represents a floor of Home Assistant. Home Assistant computes the id from the name, so a new floor with
-- the name of a deleted one gets its id, as at a room.
CREATE UNIQUE INDEX floor_home_assistant_floor ON floor (home_assistant_floor_id) WHERE retired_ms IS NULL;

-- One room of the house: a named area of one floor. A room is a volume: it has one outline at most, a bottom and a top, in
-- the house, in meters. Each floorplan of the floor shows that outline through its own place in the house. The outline is
-- the room's corners in `room_corner`.
--
-- The floor of a room is the floor of its area in Home Assistant. Where a person assigns the room to another floor in
-- PadSpan, also through its floorplan, the bridge first updates the area. So the two never differ. The outline keeps its x
-- and its y, because each floor has the same frame. In the same transaction, the engine updates the floor of each thing
-- inside the outline or on one of its sides, and it moves the thing's z by the difference of the two surfaces: the
-- subzones, the receivers, the beacons, the entities, the doors and windows, and the furniture.
--
-- Home Assistant can give an area no floor. In a home with one floor, the room is on that one. In each other home, the room
-- has no floor until a person draws it or assigns it to one. Each floorplan then offers it, and it takes part in no rule
-- that compares floors. A room that the upgrade knows by an old name alone has no floor either.
--
-- A merge of rooms gives the outline round all of them to the room that the engine keeps. The engine retires each other
-- room. Three things happen to the rows that reference a retired one:
--   - A row that holds from now on gets the kept room: the devices that belong in it, the players, the segments of a
--     robovac, the rooms in a preset, and the rooms that persons named at calibration points. A list of rooms,
--     such as the rooms of a notification rule, holds it one time. The rule for the room's lights gets the kept room where
--     that room has none.
--   - A row that was true at a time keeps the retired room, and a screen shows its name of then: the history, the captures,
--     the scores, and the answers to a finding.
--   - The engine deletes each row that it computes again: the room's offsets by a robovac.
CREATE TABLE room (
    -- The key of the row.
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the room is on. NULL: no floor is known. Such a room has no outline.
    floor_id               INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name of the room.
    name                   TEXT NOT NULL CONSTRAINT room_name_limit CHECK (length(name) BETWEEN 1 AND 100),
    -- The Home Assistant area that the room represents. NULL: the room represents no area.
    home_assistant_area_id TEXT CONSTRAINT room_home_assistant_area_id_limit CHECK (length(home_assistant_area_id) >= 1),
    -- The room of ESPresense Companion that the room represents, by its id there. A new import finds the room by it, also
    -- after a person gave the room another name. NULL: the room represents none.
    espresense_room_id     TEXT CONSTRAINT room_espresense_room_id_limit CHECK (length(espresense_room_id) >= 1),
    -- ---- the outline
    -- Where the outline of today comes from. 'drawn': a person drew it or changed it. 'import': the import of a house, or
    -- another program. 'starter_house': the starter house created the room as a box from a Home Assistant area, and nothing
    -- changed the box since. NULL: the room has no outline, and so it has no corner.
    outline_source         TEXT CONSTRAINT room_outline_source_words CHECK (outline_source IN ('drawn', 'import', 'starter_house')),
    -- ---- the bottom and the top of the room
    -- The z of the room's floor, for a room some steps above or below its storey. A person types how far it is above or
    -- below, and the engine computes the z. NULL: `floor.bottom_z_m`.
    bottom_z_m             REAL CONSTRAINT room_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 500),
    -- The z of the room's ceiling, where it is not that of the storey, such as in a hall. NULL: `floor.top_z_m`.
    top_z_m                REAL CONSTRAINT room_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- ---- the type of space
    -- 'indoor', 'open' (a deck or a patio under the sky) or 'covered' (a roof over it and open sides), as a person set it.
    -- NULL: nobody set it, and the engine computes it at each read, from the name and from the rooms of the floor above.
    enclosure_type         TEXT CONSTRAINT room_enclosure_type_words CHECK (enclosure_type IN ('indoor', 'open', 'covered')),
    -- ---- how the viewer draws the room
    -- The color that tells the room apart from the others, in the layer of the room colors. NULL: the client computes one
    -- from the room's `id`.
    color                  TEXT CONSTRAINT room_color_form CHECK (color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The material of the room's floor, indoors and outdoors: 'wood', 'light_wood', 'tile', 'stone', 'carpet', 'concrete',
    -- 'pavers_2ft' for gray tiles of 2ft by 2ft, or a word of a later version of the client, as a person set it. NULL:
    -- nobody set it. The room then has the material that a robovac's newest map gives for its segment, or else the usual
    -- one for its type of space. The engine computes that at each read.
    floor_material         TEXT CONSTRAINT room_floor_material_form CHECK (length(floor_material) BETWEEN 1 AND 24 AND floor_material GLOB '[a-z]*' AND floor_material NOT GLOB '*[^a-z0-9_]*'),
    -- The color of the room's floor. NULL: the color of the material.
    floor_color            TEXT CONSTRAINT room_floor_color_form CHECK (floor_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of each wall of the room that has no color of its own in `room_corner`. NULL: the default color.
    wall_color             TEXT CONSTRAINT room_wall_color_form CHECK (wall_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- ---- the life of the row
    -- The time at which the engine retired the room: Home Assistant deleted its area, a person retired the room, or a merge
    -- retired it. The row keeps its outline, and a person can reactivate it or delete it. NULL: the room is in use.
    retired_ms             INTEGER,
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Nobody can draw a room before it is on a floor.
    CONSTRAINT room_outline_needs_floor CHECK (outline_source IS NULL OR floor_id IS NOT NULL),
    -- A person types a height above or below the storey, so a room with no floor has no z.
    CONSTRAINT room_z_needs_floor CHECK (floor_id IS NOT NULL OR (bottom_z_m IS NULL AND top_z_m IS NULL)),
    -- The ceiling is above the floor.
    CONSTRAINT room_top_above_bottom CHECK (bottom_z_m IS NULL OR top_z_m IS NULL OR top_z_m > bottom_z_m)
) STRICT;
-- No two rooms in the house have one name. Upper and lower case are different letters here. A retired room keeps its name
-- and blocks it for no other room.
--
-- When a person reactivates a room, its calibration points and its corners are its own again. After a merge, the room that
-- got the points keeps them. Home Assistant computes the id of an area from its name, so a new area with the name of a
-- deleted one gets its id too, and it can be another place. So the engine creates a new room for it, and the screen offers
-- the retired one. Neither an equal name nor an equal id decides, and a person does.
CREATE UNIQUE INDEX room_name ON room (name) WHERE retired_ms IS NULL;
-- One room in use represents an area of Home Assistant.
CREATE UNIQUE INDEX room_home_assistant_area ON room (home_assistant_area_id) WHERE retired_ms IS NULL;
-- One room in use represents a room of ESPresense.
CREATE UNIQUE INDEX room_espresense_room ON room (espresense_room_id) WHERE retired_ms IS NULL;

-- One corner of a room's outline. The corners in the order of `outline_position` are the outline in the house, and it
-- closes from the last one to the first one. A room with an outline has three rows or more. A round room has exactly two:
-- the center of the circle, and a point on it. The floor of a room is flat, so one bottom and one top hold for each corner
-- (`room`).
--
-- A wall of the room goes from one corner to the next one, so a corner carries the color of the wall that starts at it, and
-- a client names one wall by the corner's `id`. For a new corner in a wall, the engine creates one row, and each other wall
-- keeps its id and its color.
CREATE TABLE room_corner (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The room.
    room_id          INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- The position of the corner in the order round the outline, from 0.
    outline_position INTEGER NOT NULL CONSTRAINT room_corner_outline_position_limit CHECK (outline_position >= 0),
    -- The x of the corner's place in the house.
    x_m              REAL NOT NULL,
    -- The y of the corner's place in the house.
    y_m              REAL NOT NULL,
    -- The color of the face in the room of the wall that starts at this corner. On the point of a round room, it is the
    -- color of the whole round wall, and the center has none. NULL: `room.wall_color`.
    wall_color       TEXT CONSTRAINT room_corner_wall_color_form CHECK (wall_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The corners of a room, in their order. No two corners have one position.
CREATE UNIQUE INDEX room_corner_by_room ON room_corner (room_id, outline_position);

-- ====================================================================== 3. The floorplans

-- A floorplan: one image of one floor, on which a person draws the rooms and places the receivers. A floor can have
-- several. The row holds the image's placement in the house, from its create on. `floorplan_image` holds the image and its
-- size.
-- The image lies on the surface of its floor, so its place needs no z. With that place, the engine computes meters from a
-- place on the image, and each thing that a person draws or places on the floorplan is stored in meters at once. Such a
-- thing gets its z from its height above the surface there.
--
-- A new floorplan has a provisional placement, because an image alone does not say its size: the engine takes a usual size
-- and lines the image up with the rooms of the floor. On a floor with nothing measured, a person can draw on it at once.
-- When a person measures the floorplan or lines it up with another one, the engine updates its placement, and in the same
-- transaction it moves each thing that is on it and on no measured floorplan. Where the floor has a measured floorplan at
-- that place, a person lines the new one up before they draw on it. So a provisional place never stands beside measured
-- ones, and no thing needs a mark for it.
--
-- When a person moves a measured floorplan or gives it another scale, they choose whether the things on it follow, as the
-- head of this script says. The save lists them, with the calibration points apart. So no question about a move is open
-- after the save. A session of the AI moves an image alone.
--
-- What a robovac measured is on its own map, because its laser measured it there. Where the image is that of the map, or
-- where the rooms above the map move, the map gets a new line-up in the same transaction. It moves by the same change where
-- each room above it moves. Where only some of them move, the engine lines the map up with the rooms again, and a person
-- checks it. No measured place changes (`robovac_map_placement`).
--
-- When a person assigns a floorplan to another floor, they choose in the same way whether the things on it follow. The
-- engine then updates the floor of each one and moves its z by the difference of the two surfaces.
--
-- The engine deletes a floorplan in one transaction. First the screen lists what the engine will delete, and the engine
-- creates a copy of the database.
--   - After the delete of a measured floorplan, each thing keeps its place.
--   - With a floorplan of a provisional placement, the engine deletes each outline and each place that is on it and on no
--     other floorplan, because nobody measured them, and no row would then say so. It deletes a thing
--     that is nothing but its place whole: a building element, a subzone, a strip of lights and a piece of furniture. A
--     receiver, a device and an entity keep their row and lose their place.
-- Then the engine deletes the floorplan. The delete also deletes its parts: its known lengths, its file and what an AI read
-- on it. The engine keeps its image while an undo can create the floorplan again.
CREATE TABLE floorplan (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the image shows. This column is the one place that states the floor of a floorplan. NULL: nobody
    -- assigned the floorplan to a floor yet.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name of the floorplan.
    name                     TEXT NOT NULL CONSTRAINT floorplan_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- What the image is. 'sketch': a person's own drawing, which is not to scale. 'scale_drawing': a drawing whose lengths
    -- have one scale, such as an architect's. 'blank': a blank floor of a size that a person typed. 'starter_house': a blank
    -- floor that the starter house created from the rooms of Home Assistant. 'scan': an image that PadSpan drew from the
    -- file of a room scan. 'drawing_file': an image that PadSpan drew from the file of a drawing program, such as a DXF
    -- file. The facts of these two are in `floorplan_file`. 'robovac_map': the image of a robovac's own map.
    floorplan_type           TEXT NOT NULL DEFAULT 'scale_drawing' CONSTRAINT floorplan_floorplan_type_words CHECK (floorplan_type IN ('sketch', 'scale_drawing', 'blank', 'starter_house', 'scan', 'drawing_file', 'robovac_map')),
    -- 1: a person hid the floorplan in the views that show each floorplan, and can show it again.
    hidden                   INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    -- ---- the placement of the image in the house. At a rotation of 0, the house's x goes to the right of the image, and
    -- ---- its y goes down it. A positive rotation goes from the x axis to the y axis. A mirrored image has a shear of 180.
    -- ---- A client that saves a line-up sends these numbers too, as it saw them. Where one differs from the row, somebody
    -- ---- moved the floorplan in the meantime, and the engine refuses the save.
    -- The x of the place in the house of the image's top left corner.
    placed_origin_x_m        REAL NOT NULL,
    -- The y of the place in the house of the image's top left corner.
    placed_origin_y_m        REAL NOT NULL,
    -- The length in the house of the image's whole width.
    placed_width_m           REAL NOT NULL CONSTRAINT floorplan_placed_width_m_limit CHECK (placed_width_m > 0),
    -- The length in the house of the other side of the image, along its height in pixels. The two lengths differ from the
    -- image's own proportions where the image is not to scale.
    placed_depth_m           REAL NOT NULL CONSTRAINT floorplan_placed_depth_m_limit CHECK (placed_depth_m > 0),
    -- The rotation of the image in the house.
    placed_rotation_degrees  REAL NOT NULL DEFAULT 0,
    -- The shear of the image's vertical axis against its horizontal axis.
    placed_shear_degrees     REAL NOT NULL DEFAULT 0,
    -- 1: the placement is a guess of the engine, and nobody measured the floorplan or lined it up with another one. The
    -- first measurement or line-up sets 0. Only the undo of that act sets 1 again.
    placement_is_provisional INTEGER NOT NULL DEFAULT 1 CHECK (placement_is_provisional IN (0, 1)),
    -- ---- the scale
    -- 1: the sizes of the rooms do not fit the measured scale, and a person said that the scale is right all the same. No
    -- screen says again that the size looks wrong. A new measurement sets 0.
    scale_confirmed          INTEGER NOT NULL DEFAULT 0 CHECK (scale_confirmed IN (0, 1)),
    -- 1: a person dismissed the notice that asks for the scale of the floorplan. The notice shows while the placement is
    -- provisional.
    scale_notice_dismissed   INTEGER NOT NULL DEFAULT 0 CHECK (scale_notice_dismissed IN (0, 1)),
    -- ---- the image
    -- The image now. When a person cuts, turns or replaces it, the engine creates another row and updates this reference.
    -- So the number also says to a browser which image it holds, and a line-up or an unsaved drawing on another image is
    -- out of date. At a cut or a turn, the engine updates the places on the image: the known lengths, what a file gave, and
    -- the suggestions of an AI. No thing in the house moves.
    floorplan_image_id       INTEGER NOT NULL UNIQUE REFERENCES floorplan_image (id) ON DELETE RESTRICT,
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of `floorplan_file`.
    UNIQUE (id, floorplan_type),
    -- A person can confirm a measured scale alone, and no guess.
    CONSTRAINT floorplan_confirmed_scale_is_measured CHECK (scale_confirmed = 0 OR placement_is_provisional = 0),
    -- The parent key of a known length, which needs a measured placement.
    UNIQUE (id, placement_is_provisional)
) STRICT;

-- An image of a floorplan, with its size. The engine never updates a row: for an image that a person cut, turned or
-- replaced, it creates another one. It keeps the row while a floorplan or a value in the history of the configuration
-- references it, so that an undo finds the image. Then it deletes it.
CREATE TABLE floorplan_image (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The width of the image.
    width_pixels  INTEGER NOT NULL CONSTRAINT floorplan_image_width_pixels_limit CHECK (width_pixels > 0),
    -- The height of the image.
    height_pixels INTEGER NOT NULL CONSTRAINT floorplan_image_height_pixels_limit CHECK (height_pixels > 0),
    -- The image, as the bytes of a PNG file of 20MB at most. NULL: the upgrade found the size of the image and no file. The
    -- size gives the proportions of the floorplan, so the things on it keep their places.
    image         BLOB CONSTRAINT floorplan_image_image_limit CHECK (length(image) BETWEEN 1 AND 20971520),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A known length that a person or a tool marked between two points of the image. The size of the floorplan in the house
-- comes from these. The two points are places on the image and no meters, because the length is what gives the meters. The
-- engine computes the scale in pixels and the angle of the line from the two points, the length and the image's size, so no
-- column holds them. A floorplan with such a row has no provisional place. When a person gives a measured floorplan another
-- size by hand, its known lengths no longer hold. The screen says so first, and the engine then deletes them in the same
-- act, so an undo creates them again.
CREATE TABLE floorplan_known_length (
    -- The floorplan that the length was marked on.
    floorplan_id             INTEGER NOT NULL,
    -- `floorplan.placement_is_provisional`. The one value refuses a floorplan whose place is provisional. The engine sets 0
    -- there before it creates the first measurement, and the undo of an act deletes the act's measurements before it sets 1
    -- again.
    placement_is_provisional INTEGER NOT NULL DEFAULT 0 CONSTRAINT floorplan_known_length_needs_measured_place CHECK (placement_is_provisional = 0),
    -- The number of the measurement on its floorplan, from 0.
    measurement_number       INTEGER NOT NULL CONSTRAINT floorplan_known_length_measurement_number_limit CHECK (measurement_number >= 0),
    -- The x of the length's first end on the image.
    first_point_x_fraction   REAL NOT NULL,
    -- The y of the length's first end on the image.
    first_point_y_fraction   REAL NOT NULL,
    -- The x of the length's second end on the image.
    second_point_x_fraction  REAL NOT NULL,
    -- The y of the length's second end on the image.
    second_point_y_fraction  REAL NOT NULL,
    -- The length between the two points in the house.
    distance_m               REAL NOT NULL CONSTRAINT floorplan_known_length_distance_m_limit CHECK (distance_m > 0),
    -- What measured the length. 'person': a person, with the measure tool. A tool gives its own word, such as `scan` for a
    -- room scan, `blank` for a blank floor and `ai` for a session of the AI, so the list is open.
    measured_by              TEXT NOT NULL DEFAULT 'person' CONSTRAINT floorplan_known_length_measured_by_limit CHECK (length(measured_by) BETWEEN 1 AND 40),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The measurements of a floorplan have the numbers from 1.
    PRIMARY KEY (floorplan_id, measurement_number),
    -- It holds the mark of the floorplan too, so a guessed placement never has a measurement.
    FOREIGN KEY (floorplan_id, placement_is_provisional) REFERENCES floorplan (id, placement_is_provisional) ON DELETE CASCADE,
    -- A length between a point and the same point gives no scale.
    CONSTRAINT floorplan_known_length_has_two_points
        CHECK (first_point_x_fraction <> second_point_x_fraction OR first_point_y_fraction <> second_point_y_fraction)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what a file gave

-- The facts of a floorplan that PadSpan drew from a file: a room scan, or a drawing from another program. Each place that
-- the file gave is a place on the image, because it is a part of that image and moves with it.
CREATE TABLE floorplan_file (
    -- The floorplan.
    floorplan_id           INTEGER PRIMARY KEY,
    -- The type of that floorplan. The two values refuse a row for a floorplan of another type.
    floorplan_type         TEXT NOT NULL CONSTRAINT floorplan_file_floorplan_type_words CHECK (floorplan_type IN ('scan', 'drawing_file')),
    -- 1: the import cannot tell whether a room scan needs a rotation of 90 degrees.
    quarter_turn_uncertain INTEGER NOT NULL DEFAULT 0 CHECK (quarter_turn_uncertain IN (0, 1)),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the type too, so only a floorplan from a file has such a row.
    FOREIGN KEY (floorplan_id, floorplan_type) REFERENCES floorplan (id, floorplan_type) ON DELETE CASCADE
) STRICT;

-- The count of the parts of one type that the import omitted from the file. The floorplan's screen says it.
CREATE TABLE floorplan_file_omitted_part (
    -- The floorplan from the file.
    floorplan_id INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- What the parts are. 'small_shape' and 'thin_shape': too small or too thin for a room. 'other_design': another design
    -- in the same file. 'extra_room': a room after the 60th. 'unreadable': a part with a fault.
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

-- A room that the file gave. A file has 60 at most. It is what the file says, and it is no row of `room`. A correction
-- compares the room here with the outline of the room of the house that it represents.
CREATE TABLE floorplan_file_room (
    -- The floorplan from the file.
    floorplan_id     INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- The number of the room in the file's order, from 0.
    file_room_number INTEGER NOT NULL CONSTRAINT floorplan_file_room_file_room_number_limit CHECK (file_room_number BETWEEN 0 AND 59),
    -- The name that the file gives the room. NULL: the file gives none.
    file_room_name   TEXT CONSTRAINT floorplan_file_room_file_room_name_limit CHECK (length(file_room_name) BETWEEN 1 AND 200),
    -- The room of the house that it represents, as a person assigned it. NULL: nobody did, and the engine computes at each
    -- read into which room the shape fits.
    room_id          INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The rooms of a file have the numbers of their order in it.
    PRIMARY KEY (floorplan_id, file_room_number)
) STRICT, WITHOUT ROWID;

-- One corner of the outline of a room that the file gave, on the floorplan's image.
CREATE TABLE floorplan_file_room_corner (
    -- The floorplan from the file.
    floorplan_id     INTEGER NOT NULL,
    -- The number of the room in the file.
    file_room_number INTEGER NOT NULL,
    -- The position of the corner in the order round the outline, from 0.
    outline_position INTEGER NOT NULL CONSTRAINT floorplan_file_room_corner_outline_position_limit CHECK (outline_position >= 0),
    -- The x of the corner's place on the image.
    x_fraction       REAL NOT NULL,
    -- The y of the corner's place on the image.
    y_fraction       REAL NOT NULL,
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A room of a file has one corner at each position.
    PRIMARY KEY (floorplan_id, file_room_number, outline_position),
    -- The corner is a part of its room in the file.
    FOREIGN KEY (floorplan_id, file_room_number) REFERENCES floorplan_file_room (floorplan_id, file_room_number) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- An end of a wall in the file. A corner that a person draws on the image lands on the nearest of these. A file has
-- 3000 walls at most, and so 6000 of these.
CREATE TABLE floorplan_file_wall_end (
    -- The floorplan from the file.
    floorplan_id    INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- The number of the wall end in the file's order, from 0.
    wall_end_number INTEGER NOT NULL CONSTRAINT floorplan_file_wall_end_wall_end_number_limit CHECK (wall_end_number BETWEEN 0 AND 5999),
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

-- A piece of furniture that a room scan saw, before a person places it in the house. Its form is its row of
-- `viewer_recipe`.
CREATE TABLE floorplan_file_piece (
    -- The floorplan from the file.
    floorplan_id      INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- The number of the piece in the file's order, from 0.
    file_piece_number INTEGER NOT NULL CONSTRAINT floorplan_file_piece_file_piece_number_limit CHECK (file_piece_number >= 0),
    -- The name that the file gives the piece. NULL: the file gives none.
    file_piece_name   TEXT CONSTRAINT floorplan_file_piece_file_piece_name_limit CHECK (length(file_piece_name) BETWEEN 1 AND 200),
    -- The x of the piece's place on the image.
    x_fraction        REAL NOT NULL,
    -- The y of the piece's place on the image.
    y_fraction        REAL NOT NULL,
    -- The rotation of the piece.
    rotation_degrees  REAL NOT NULL DEFAULT 0,
    created_ms        INTEGER NOT NULL,
    created_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms        INTEGER NOT NULL,
    updated_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The pieces of a file have the numbers of their order in it.
    PRIMARY KEY (floorplan_id, file_piece_number)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what an AI read and proposed

-- One session in which an AI reads floorplans and proposes something. The bridge asks the AI of Home Assistant, and the
-- engine creates the rows from the answers. The engine keeps the newest 10 sessions. Before it deletes an older one, it
-- deletes the suggestions of that session that no person called wrong. The acts of a session are one group in the history
-- of the configuration, so a person can undo the whole session.
CREATE TABLE floorplan_ai_session (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the AI looks for. 'scale': a printed measure. 'line_up': the places of several floorplans of one floor.
    -- 'rooms': the outlines of the rooms, with their doors and windows. 'stairs_and_lights': stairs and light symbols.
    session_type        TEXT NOT NULL CONSTRAINT floorplan_ai_session_session_type_words CHECK (session_type IN ('scale', 'line_up', 'rooms', 'stairs_and_lights')),
    -- The first act of the session in the history of the configuration. The undo of its group undoes the session. NULL: a
    -- person accepted nothing yet, or the retention deleted the act.
    first_act_id        INTEGER REFERENCES config_act (id) ON DELETE SET NULL,
    -- 1: the session waits until a person measures the scale of its floorplan again.
    waits_for_new_scale INTEGER NOT NULL DEFAULT 0 CHECK (waits_for_new_scale IN (0, 1)),
    -- The start of the session.
    start_ms            INTEGER NOT NULL,
    -- The end of the session. NULL: it is open, and it waits for the AI or for a person.
    end_ms              INTEGER,
    -- Why it ended. 'finished': a person answered each suggestion. 'closed': a person closed it before that. 'failed': the
    -- AI gave no answer that PadSpan can use. The history of the configuration says whether a person undid the session.
    end_reason          TEXT CONSTRAINT floorplan_ai_session_end_reason_words CHECK (end_reason IN ('finished', 'closed', 'failed')),
    created_ms          INTEGER NOT NULL,
    created_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms          INTEGER NOT NULL,
    updated_by          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A session that ended says why, and a running one has no reason.
    CONSTRAINT floorplan_ai_session_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No session ends before its start.
    CONSTRAINT floorplan_ai_session_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    -- An ended session waits for nothing.
    CONSTRAINT floorplan_ai_session_wait_needs_open_session CHECK (waits_for_new_scale = 0 OR end_ms IS NULL)
) STRICT;

-- A question of the session to a person, with the answer. A session has 3 at most. The next step of the session uses the
-- answer.
CREATE TABLE floorplan_ai_question (
    -- The session.
    floorplan_ai_session_id INTEGER NOT NULL REFERENCES floorplan_ai_session (id) ON DELETE CASCADE,
    -- The number of the question in the session, from 1.
    question_number         INTEGER NOT NULL CONSTRAINT floorplan_ai_question_question_number_limit CHECK (question_number BETWEEN 1 AND 3),
    -- The floorplan that the question is about.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- What the question asks. 'printed_length': whether the AI read a printed length correctly. 'same_corners': where two
    -- corners of the house are on this floorplan and on another one.
    question_type           TEXT NOT NULL CONSTRAINT floorplan_ai_question_question_type_words CHECK (question_type IN ('printed_length', 'same_corners')),
    -- The other floorplan of 'same_corners'. NULL: the other type.
    other_floorplan_id      INTEGER REFERENCES floorplan (id) ON DELETE CASCADE,
    -- ---- what the AI read, for 'printed_length'
    -- The text on the image, as the AI read it. NULL: the other type.
    printed_text            TEXT CONSTRAINT floorplan_ai_question_printed_text_limit CHECK (length(printed_text) BETWEEN 1 AND 200),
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
    -- A question about equal corners names the other floorplan. A question about a printed length has its text and the
    -- length that the AI read.
    CONSTRAINT floorplan_ai_question_facts_fit_type
        CHECK ((other_floorplan_id IS NOT NULL) = (question_type = 'same_corners') AND (printed_text IS NOT NULL) = (question_type = 'printed_length')
               AND (printed_text IS NULL) = (read_length_m IS NULL)),
    -- Corners answer the question about equal corners alone. A person can skip each question.
    CONSTRAINT floorplan_ai_question_answer_fits_type
        CHECK (answer IS NULL OR answer = 'skipped' OR (answer = 'corners') = (question_type = 'same_corners')),
    -- A typed length and the answer 'other_length' stand together.
    CONSTRAINT floorplan_ai_question_typed_length_needs_answer CHECK ((typed_length_m IS NOT NULL) = (ifnull(answer, '') = 'other_length')),
    -- Only corners that a person gave can fail to fit.
    CONSTRAINT floorplan_ai_question_fit_needs_corners CHECK (corners_did_not_fit = 0 OR ifnull(answer, '') = 'corners')
) STRICT, WITHOUT ROWID;
-- The questions about a floorplan, for its delete.
CREATE INDEX floorplan_ai_question_by_floorplan ON floorplan_ai_question (floorplan_id);

-- A point on an image that belongs to a question.
CREATE TABLE floorplan_ai_question_point (
    -- The session.
    floorplan_ai_session_id INTEGER NOT NULL,
    -- The question.
    question_number         INTEGER NOT NULL,
    -- The number of the point. For 'printed_length', 0 and 1 are the ends of the length, by the AI. For 'same_corners', 0 is
    -- the first corner on the question's floorplan and 1 is that corner on the other one, and 2 and 3 are the second corner.
    point_number            INTEGER NOT NULL CONSTRAINT floorplan_ai_question_point_point_number_limit CHECK (point_number BETWEEN 0 AND 3),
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

-- One read of a floorplan by the AI. Two reads of one floorplan show a person where the AI is not sure. The reads of a
-- session also say which floorplans the session is about.
CREATE TABLE floorplan_ai_read (
    -- The session.
    floorplan_ai_session_id INTEGER NOT NULL REFERENCES floorplan_ai_session (id) ON DELETE CASCADE,
    -- The number of the read in the session, from 0.
    read_number             INTEGER NOT NULL CONSTRAINT floorplan_ai_read_read_number_limit CHECK (read_number >= 0),
    -- The floorplan that the AI read.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The start of the read.
    start_ms                INTEGER NOT NULL,
    -- The end of the read. NULL: it runs. After a restart, the engine ends each read that ran.
    end_ms                  INTEGER CONSTRAINT floorplan_ai_read_end_ms_limit CHECK (end_ms >= start_ms),
    -- What the AI answered, in the form that PadSpan asks for. The engine creates the suggestions from it. NULL: the AI
    -- gave no answer.
    ai_answer               TEXT CHECK (ai_answer IS NULL OR json_valid(ai_answer)),
    -- Why the AI gave no answer, by the engine's word, such as 'timeout'. The screen says it. A later version adds words,
    -- so the list is open. NULL: the AI gave one, or the read runs.
    failure_code            TEXT CONSTRAINT floorplan_ai_read_failure_code_limit CHECK (length(failure_code) BETWEEN 1 AND 40),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The reads of a session have the numbers of their order.
    PRIMARY KEY (floorplan_ai_session_id, read_number),
    -- A read that ended has the answer of the AI or a failure, and never both. A running one has neither.
    CONSTRAINT floorplan_ai_read_ends_with_answer_or_failure
        CHECK ((end_ms IS NOT NULL) = ((ai_answer IS NOT NULL) + (failure_code IS NOT NULL) = 1) AND (ai_answer IS NULL OR failure_code IS NULL))
) STRICT, WITHOUT ROWID;
-- The reads of a floorplan, for its delete and for the last session about it.
CREATE INDEX floorplan_ai_read_by_floorplan ON floorplan_ai_read (floorplan_id);

-- One thing that the AI proposed, with a person's answer. The screen shows it as a numbered marker, an outline or a line on
-- the image. Nothing of it counts in the house before a person accepts it. The engine keeps a suggestion that a person
-- called wrong also after it deletes the session, and a later session creates no suggestion of the same type at that place.
-- When a person puts another image into a floorplan, the engine deletes the suggestions on it, because their places are on
-- the old one. After a cut or a turn of the image, it updates those places.
CREATE TABLE floorplan_ai_suggestion (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The session. NULL: the engine deleted the session, and a person called the suggestion wrong.
    floorplan_ai_session_id INTEGER REFERENCES floorplan_ai_session (id) ON DELETE SET NULL,
    -- The floorplan that the suggestion is about.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The number of the suggestion in its session, from 1, as its marker shows it.
    suggestion_number       INTEGER NOT NULL CONSTRAINT floorplan_ai_suggestion_suggestion_number_limit CHECK (suggestion_number >= 1),
    -- What the AI proposes. 'known_length': a known length. 'placement': a new place for the floorplan. 'floor': another
    -- floor for it. 'room': an outline. 'door', 'window' and 'stairs': such a thing. 'railing': the railing beside stairs.
    -- 'light': the type of a light.
    suggestion_type         TEXT NOT NULL CONSTRAINT floorplan_ai_suggestion_suggestion_type_words CHECK (suggestion_type IN ('known_length', 'placement', 'floor', 'room', 'door',
                                     'window', 'stairs', 'railing', 'light')),
    -- ---- the place of the marker on the image
    -- The x of the place. NULL: the suggestion is about the whole floorplan.
    x_fraction              REAL,
    -- The y of the place.
    y_fraction              REAL,
    -- ---- what the AI proposes
    -- The ends of a length, of a door and of a window, and the corners of a room, are in `floorplan_ai_suggestion_point`.
    -- A placement is in `floorplan_ai_suggestion_placement`, and the size of stairs in `floorplan_ai_suggestion_stairs`.
    -- The length that the image prints, for a known length. NULL: another type.
    length_m                REAL CONSTRAINT floorplan_ai_suggestion_length_m_limit CHECK (length_m > 0),
    -- The name that the image prints in the room. NULL: it prints none, or another type.
    printed_room_name       TEXT CONSTRAINT floorplan_ai_suggestion_printed_room_name_limit CHECK (length(printed_room_name) BETWEEN 1 AND 100),
    -- The type of the door, as in `building_element_door`. NULL: the image does not show it, or another type of suggestion.
    door_type               TEXT CONSTRAINT floorplan_ai_suggestion_door_type_words CHECK (door_type IN ('hinged', 'double', 'sliding', 'barn', 'pocket', 'bifold', 'overhead', 'rollup', 'tiltup', 'gate')),
    -- The sides of the stairs that have a railing. NULL: the AI did not say which, or another type.
    railing_sides           TEXT CONSTRAINT floorplan_ai_suggestion_railing_sides_words CHECK (railing_sides IN ('left', 'right', 'both')),
    -- The type of the light, as `entity.light_fixture_type` has it. NULL: the suggestion is of another type.
    light_fixture_type      TEXT CONSTRAINT floorplan_ai_suggestion_light_fixture_type_limit CHECK (length(light_fixture_type) BETWEEN 1 AND 40),
    -- The digest of what the AI saw: the image, its placement and the thing in the house, such as the outline of a room.
    -- When a person accepts the suggestion and the digest is another one now, the engine saves nothing and says so.
    seen_sha256             TEXT NOT NULL CONSTRAINT floorplan_ai_suggestion_seen_sha256_form CHECK (length(seen_sha256) = 64 AND seen_sha256 NOT GLOB '*[^0-9a-f]*'),
    -- ---- the thing of the house that the suggestion is about, or that an accept created
    -- The floor, for a suggestion of the type 'floor'. NULL: another type.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room, for the outline of a room. NULL: a printed space that is no room of the house yet, or another type.
    room_id                 INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The light whose type the suggestion corrects. NULL: no light of the house is there, or the suggestion is of another
    -- type.
    entity_id               INTEGER REFERENCES entity (id) ON DELETE SET NULL,
    -- The suggested stairs that a railing stands beside. It has no answer of its own while a person calls the stairs wrong.
    -- NULL: the stairs were in the house before, or the engine deleted that suggestion, or another type.
    stairs_suggestion_id    INTEGER REFERENCES floorplan_ai_suggestion (id) ON DELETE SET NULL,
    -- The stairs in the house, for stairs and for a railing. NULL: none are there yet, or another type.
    furniture_piece_id      INTEGER REFERENCES furniture_piece (id) ON DELETE SET NULL,
    -- ---- the person's answer
    -- 'new': the person accepted it as a new thing. 'change': the person accepted it for a thing that exists. 'right': the
    -- thing that exists is right already. 'wrong': the AI is wrong. 'later': the person decides later. 'no_room': a printed
    -- space that belongs to no room. NULL: no answer yet.
    answer                  TEXT CONSTRAINT floorplan_ai_suggestion_answer_words CHECK (answer IN ('new', 'change', 'right', 'wrong', 'later', 'no_room')),
    -- Why the AI is wrong, as the person said it. The list of the wrong suggestions shows it. For a thing: it is at another
    -- place ('wrong_place'), nothing is there, it is in the house already, or it is of another type. For the placement of a
    -- floorplan: the AI took other corners for the same ones ('wrong_match'), or the scale or the floor is wrong.
    -- 'cannot_tell': the person does not know. NULL: another answer, or the person gave no reason.
    wrong_reason            TEXT CONSTRAINT floorplan_ai_suggestion_wrong_reason_words CHECK (wrong_reason IN ('wrong_place', 'nothing_there', 'already_there', 'wrong_type',
                                     'wrong_match', 'wrong_scale', 'wrong_floor', 'cannot_tell')),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A screen names a suggestion by its number in the session.
    UNIQUE (floorplan_ai_session_id, suggestion_number),
    -- A marker has both numbers, or the suggestion has no marker.
    CONSTRAINT floorplan_ai_suggestion_place_complete CHECK ((x_fraction IS NULL) = (y_fraction IS NULL)),
    -- The engine keeps a suggestion longer than its session for one reason: a person called it wrong, and no session
    -- proposes it again.
    CONSTRAINT floorplan_ai_suggestion_without_session_is_wrong CHECK (floorplan_ai_session_id IS NOT NULL OR ifnull(answer, '') = 'wrong'),
    -- Each reference belongs to its own type of suggestion, such as a room to a proposed room.
    CONSTRAINT floorplan_ai_suggestion_reference_fits_type
        CHECK ((floor_id IS NOT NULL) = (suggestion_type = 'floor') AND (room_id IS NULL OR suggestion_type = 'room')
               AND (entity_id IS NULL OR suggestion_type = 'light') AND (furniture_piece_id IS NULL OR suggestion_type IN ('stairs', 'railing'))
               AND (stairs_suggestion_id IS NULL OR suggestion_type = 'railing')),
    -- Each proposed fact belongs to its own type of suggestion, such as a length to a known length.
    CONSTRAINT floorplan_ai_suggestion_proposal_fits_type
        CHECK ((length_m IS NOT NULL) = (suggestion_type = 'known_length') AND (printed_room_name IS NULL OR suggestion_type = 'room')
               AND (door_type IS NULL OR suggestion_type = 'door') AND (railing_sides IS NULL OR suggestion_type = 'railing')
               AND (light_fixture_type IS NOT NULL) = (suggestion_type = 'light')),
    -- Only a wrong suggestion has a reason.
    CONSTRAINT floorplan_ai_suggestion_reason_needs_wrong CHECK (wrong_reason IS NULL OR ifnull(answer, '') = 'wrong'),
    -- The parent key of the two tables for one type.
    UNIQUE (id, suggestion_type)
) STRICT;
-- The suggestions of a floorplan, for its delete and for the ones that a person called wrong.
CREATE INDEX floorplan_ai_suggestion_by_floorplan ON floorplan_ai_suggestion (floorplan_id);

-- A point of a suggestion on the image: an end of a known length, of a door or of a window, or a corner of a room.
CREATE TABLE floorplan_ai_suggestion_point (
    -- The suggestion.
    floorplan_ai_suggestion_id INTEGER NOT NULL REFERENCES floorplan_ai_suggestion (id) ON DELETE CASCADE,
    -- The position of the point in the line or in the outline.
    line_position              INTEGER NOT NULL CONSTRAINT floorplan_ai_suggestion_point_line_position_limit CHECK (line_position >= 0),
    -- The x of the point.
    x_fraction                 REAL NOT NULL,
    -- The y of the point.
    y_fraction                 REAL NOT NULL,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A suggestion has one point at each position.
    PRIMARY KEY (floorplan_ai_suggestion_id, line_position)
) STRICT, WITHOUT ROWID;

-- The placement that a suggestion of the type 'placement' proposes for its floorplan. The columns are the ones of
-- `floorplan`.
CREATE TABLE floorplan_ai_suggestion_placement (
    -- The suggestion.
    floorplan_ai_suggestion_id INTEGER PRIMARY KEY,
    -- The type of that suggestion. The one value refuses each other one.
    suggestion_type            TEXT NOT NULL DEFAULT 'placement' CONSTRAINT floorplan_ai_suggestion_placement_suggestion_type_words CHECK (suggestion_type IN ('placement')),
    -- The x of the place in the house of the image's top left corner.
    placed_origin_x_m          REAL NOT NULL,
    -- The y of that place.
    placed_origin_y_m          REAL NOT NULL,
    -- The width.
    placed_width_m             REAL NOT NULL CONSTRAINT floorplan_ai_suggestion_placement_placed_width_m_limit CHECK (placed_width_m > 0),
    -- The depth.
    placed_depth_m             REAL NOT NULL CONSTRAINT floorplan_ai_suggestion_placement_placed_depth_m_limit CHECK (placed_depth_m > 0),
    -- The rotation.
    placed_rotation_degrees    REAL NOT NULL,
    -- The shear.
    placed_shear_degrees       REAL NOT NULL,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the type too, so only a proposed placement has such a row.
    FOREIGN KEY (floorplan_ai_suggestion_id, suggestion_type) REFERENCES floorplan_ai_suggestion (id, suggestion_type) ON DELETE CASCADE
) STRICT;

-- The stairs that a suggestion of the type 'stairs' proposes. Their middle is the place of the suggestion's marker.
CREATE TABLE floorplan_ai_suggestion_stairs (
    -- The suggestion.
    floorplan_ai_suggestion_id INTEGER PRIMARY KEY,
    -- The type of that suggestion. The one value refuses each other one.
    suggestion_type            TEXT NOT NULL DEFAULT 'stairs' CONSTRAINT floorplan_ai_suggestion_stairs_suggestion_type_words CHECK (suggestion_type IN ('stairs')),
    -- The width of the stairs.
    width_m                    REAL NOT NULL CONSTRAINT floorplan_ai_suggestion_stairs_width_m_limit CHECK (width_m > 0),
    -- The depth of the stairs.
    depth_m                    REAL NOT NULL CONSTRAINT floorplan_ai_suggestion_stairs_depth_m_limit CHECK (depth_m > 0),
    -- The rotation of the stairs in the house.
    rotation_degrees           REAL NOT NULL,
    -- The shape of the stairs, by the word of the client's builder, such as `straight`. A later version adds words, so the
    -- list is open.
    stairs_shape               TEXT NOT NULL CONSTRAINT floorplan_ai_suggestion_stairs_stairs_shape_limit CHECK (length(stairs_shape) BETWEEN 1 AND 40),
    -- The way in which the stairs go from this floor. NULL: the image does not say it.
    direction                  TEXT CONSTRAINT floorplan_ai_suggestion_stairs_direction_words CHECK (direction IN ('up', 'down')),
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the type too, so only proposed stairs have such a row.
    FOREIGN KEY (floorplan_ai_suggestion_id, suggestion_type) REFERENCES floorplan_ai_suggestion (id, suggestion_type) ON DELETE CASCADE
) STRICT;

-- ====================================================================== 4. The building elements

-- A building element: a built wall, a door, a window, a doorway or an open edge. It is an upright surface in the house: its
-- line as seen from above, from its bottom to its top. So a window begins at its sill, and nothing of it is on the floor. A
-- person draws each one in the viewer. This table holds what each type has. What one type alone has is in
-- `building_element_door`, `building_element_window` or `building_element_open_edge`. The solver
-- computes a weaker signal for each building element that the straight way from the device to the receiver goes through, and
-- not for one that it passes above or below. A building element is not a wall of a room: a person draws it apart from the
-- rooms, and it can cross a room or stand outside each room. An open edge is no wall: it says that a side of a room is open.
--
-- No column references the built wall that a door stands in, because its two ends say it. When a person moves a room, the
-- engine also moves each door, window, doorway and open edge that lies on a side of the room, also where the next room
-- shares that side.
CREATE TABLE building_element (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The storey that the element belongs to.
    floor_id                INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name that a person gave the building element. NULL: a person gave none.
    name                    TEXT CONSTRAINT building_element_name_limit CHECK (length(name) BETWEEN 1 AND 200),
    -- The position in the list of building elements. Where two building elements lie on one line, the first one in the list
    -- counts.
    list_position           INTEGER NOT NULL,
    -- How the building element was created. 'drawn': a person drew it, or accepted it from a file or a proposal. 'import':
    -- the import of a whole house, and the next such import replaces it.
    creation_method         TEXT NOT NULL DEFAULT 'drawn' CONSTRAINT building_element_creation_method_words CHECK (creation_method IN ('drawn', 'import')),
    -- ---- what the building element is
    -- What it is. At each save where the client gives no type, the engine computes it from the material, the
    -- name and the class of the door's entity. A doorway is an opening with no door in it.
    building_element_type   TEXT NOT NULL CONSTRAINT building_element_building_element_type_words CHECK (building_element_type IN ('built_wall', 'door', 'window', 'doorway', 'open_edge')),
    -- The material, by the client's word, such as `drywall`. The solver reads the word `metal`: a door or a window of metal
    -- weakens no signal while its sensor says open. A person's own text is stored in the name. NULL: no material is known,
    -- or nothing stands there.
    material                TEXT CONSTRAINT building_element_material_form CHECK (length(material) BETWEEN 1 AND 24 AND material GLOB '[a-z]*' AND material NOT GLOB '*[^a-z_]*'),
    -- How much weaker a signal is after it crossed the building element. It is 0 for an open edge. A doorway, and a door or
    -- a window that a person drew for its look alone, have 0 until a person gives a value.
    attenuation_db          REAL NOT NULL DEFAULT 0 CONSTRAINT building_element_attenuation_db_limit CHECK (attenuation_db BETWEEN 0 AND 30),
    -- ---- the bottom and the top
    -- The z of the bottom, for a window's sill or for a built wall that does not start at the floor. NULL: the surface of
    -- the floor there.
    bottom_z_m              REAL CONSTRAINT building_element_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 600),
    -- 1: nobody gave the height of the window's sill, and the engine took the usual one.
    bottom_z_is_provisional INTEGER NOT NULL DEFAULT 0 CHECK (bottom_z_is_provisional IN (0, 1)),
    -- The z of the top. Each door, window and doorway has one. NULL: a built wall that goes up to the ceiling, or an open
    -- edge.
    top_z_m                 REAL CONSTRAINT building_element_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- 1: nobody gave the height of the opening, and the engine took the usual one.
    top_z_is_provisional    INTEGER NOT NULL DEFAULT 0 CHECK (top_z_is_provisional IN (0, 1)),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Nothing stands at an open edge, so it has no material and weakens no signal.
    CONSTRAINT building_element_open_edge_is_empty CHECK (building_element_type <> 'open_edge' OR (material IS NULL AND attenuation_db = 0)),
    -- A window has a sill. Where nobody gave its height, the engine took the usual one.
    CONSTRAINT building_element_window_has_bottom CHECK (building_element_type <> 'window' OR bottom_z_m IS NOT NULL),
    -- A door, a doorway and an open edge start at the floor.
    CONSTRAINT building_element_bottom_needs_wall_or_window CHECK (bottom_z_m IS NULL OR building_element_type IN ('built_wall', 'window')),
    -- A door, a window and a doorway end below the ceiling, so each one has a top.
    CONSTRAINT building_element_opening_has_top CHECK (building_element_type IN ('built_wall', 'open_edge') OR top_z_m IS NOT NULL),
    -- Nothing stands at an open edge, so it has no top.
    CONSTRAINT building_element_open_edge_has_no_top CHECK (building_element_type <> 'open_edge' OR top_z_m IS NULL),
    -- The top is above the bottom.
    CONSTRAINT building_element_top_above_bottom CHECK (bottom_z_m IS NULL OR top_z_m IS NULL OR top_z_m > bottom_z_m),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT building_element_provisional_needs_z
        CHECK ((bottom_z_is_provisional = 0 OR bottom_z_m IS NOT NULL) AND (top_z_is_provisional = 0 OR top_z_m IS NOT NULL)),
    -- The parent key of the points and of the three tables for one type.
    UNIQUE (id, building_element_type)
) STRICT;

-- One point of a building element's line. A built wall has 2 to 1000 points, and each other building element has its two
-- ends. The bottom and the top of the building element hold for each point (`building_element`).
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
    -- A built wall alone can have a corner in its line. Each other element has its two ends.
    CONSTRAINT building_element_point_opening_has_two_ends CHECK (building_element_type = 'built_wall' OR line_position <= 1)
) STRICT;
-- The points of a building element, in their order. No two points have one position.
CREATE UNIQUE INDEX building_element_point_by_element ON building_element_point (building_element_id, line_position);

-- What holds for a door alone: its entities, its style, and how it opens. A door with no row: nobody set such a fact. NULL
-- in a column of the style: the viewer guesses that fact. Before a door becomes another type of element, the engine
-- deletes the row. A door that stands open and has an entity is still a door, and no doorway.
--
-- 'In' is the side of the door with an indoor room. Where each side has one, or neither side has, it is the right side of
-- the line as seen from above, from its first point to its second one. 'Left' and 'right' count for a person who stands on
-- the other side and looks in.
CREATE TABLE building_element_door (
    -- The door.
    building_element_id   INTEGER PRIMARY KEY,
    -- The type of that building element. The one value refuses a row for a building element of another type.
    building_element_type TEXT NOT NULL DEFAULT 'door' CONSTRAINT building_element_door_building_element_type_words CHECK (building_element_type IN ('door')),
    -- ---- the entities of the door
    -- The entity that says whether the door is open, such as a contact sensor or a cover. The solver and the viewer both
    -- follow it. NULL: none.
    state_entity_id       INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- 1: that entity reads the other way round, so its state for open means that the door is closed.
    state_entity_inverted INTEGER NOT NULL DEFAULT 0 CHECK (state_entity_inverted IN (0, 1)),
    -- The entity that opens the door, such as the cover of a garage door. The room's controls treat it as an opener, as
    -- they do an entity with `entity.opens_a_door`. NULL: none.
    opener_id             INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The entity of the lock. NULL: none.
    lock_id               INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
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
    -- The count of panels of a folding door or of a gate.
    panel_count           INTEGER CONSTRAINT building_element_door_panel_count_limit CHECK (panel_count BETWEEN 2 AND 4),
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
    -- The mark turns the state of an entity round, so it needs the entity.
    CONSTRAINT building_element_door_inverted_needs_entity CHECK (state_entity_inverted = 0 OR state_entity_id IS NOT NULL),
    -- It holds the type too, so only a door has such a row.
    FOREIGN KEY (building_element_id, building_element_type) REFERENCES building_element (id, building_element_type) ON DELETE CASCADE
) STRICT;

-- What holds for a window alone: its entities. A window with no row has none. Before a window becomes another type of
-- element, the engine deletes the row.
CREATE TABLE building_element_window (
    -- The window.
    building_element_id   INTEGER PRIMARY KEY,
    -- The type of that building element. The one value refuses a row for a building element of another type.
    building_element_type TEXT NOT NULL DEFAULT 'window' CONSTRAINT building_element_window_building_element_type_words CHECK (building_element_type IN ('window')),
    -- ---- the entities of the window
    -- The entity that says whether the window is open, such as a contact sensor or a cover. The solver and the viewer both
    -- follow it. NULL: none.
    state_entity_id       INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- 1: that entity reads the other way round, so its state for open means that the window is closed.
    state_entity_inverted INTEGER NOT NULL DEFAULT 0 CHECK (state_entity_inverted IN (0, 1)),
    -- The entity that opens the window, such as the cover of a roof window. The room's controls treat it as an opener, as
    -- they do an entity with `entity.opens_a_door`. NULL: none.
    opener_id             INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The entity of the lock. NULL: none.
    lock_id               INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A window with no entity needs no row.
    CONSTRAINT building_element_window_has_an_entity CHECK (state_entity_id IS NOT NULL OR opener_id IS NOT NULL OR lock_id IS NOT NULL),
    -- The mark turns the state of an entity round, so it needs the entity.
    CONSTRAINT building_element_window_inverted_needs_entity CHECK (state_entity_inverted = 0 OR state_entity_id IS NOT NULL),
    -- It holds the type too, so only a window has such a row.
    FOREIGN KEY (building_element_id, building_element_type) REFERENCES building_element (id, building_element_type) ON DELETE CASCADE
) STRICT;

-- What holds for an open edge alone: its railing. An open edge with no row: nobody said whether it has one.
CREATE TABLE building_element_open_edge (
    -- The open edge.
    building_element_id   INTEGER PRIMARY KEY,
    -- The type of that building element. The one value refuses a row for a building element of another type.
    building_element_type TEXT NOT NULL DEFAULT 'open_edge' CONSTRAINT building_element_open_edge_building_element_type_words CHECK (building_element_type IN ('open_edge')),
    -- The railing on it.
    railing_type          TEXT NOT NULL CONSTRAINT building_element_open_edge_railing_type_words CHECK (railing_type IN ('glass', 'none')),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the type too, so only an open edge has such a row.
    FOREIGN KEY (building_element_id, building_element_type) REFERENCES building_element (id, building_element_type) ON DELETE CASCADE
) STRICT;

-- ====================================================================== 5. The devices

-- One thing that sends Bluetooth advertisements, or that Home Assistant tracks, and that the engine lists and places. An
-- address that the engine only heard, and lists as nothing, is a row of `identifier_address` with no device. The row holds
-- what the device is and what a person set, with the place that a person gave it. Where the solver found the device is in
-- `history_device_location`, up to its newest location. When a receiver heard it last is in its addresses.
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
--   - A person deletes a device. The screen lists what the engine will delete, and the engine creates a copy of the
--     database. Then the engine deletes the notification rule, the phone keys, the presence automations, the recipe, the
--     history and the line in the list of the director. It deletes the automatic calibration points of the device, because
--     they are its own measurement of a stationary beacon. It also deletes each device that was merged into this one.
-- Each of the two refuses the device of a running stay and the tag of a robovac in use, until a person ends the stay or
-- takes the tag off. Each one clears the device and its proof in the addresses, and keeps the addresses with their signal.
-- The engine keeps the other calibration points with their sender. It keeps the ended stays of the device's guests and the
-- captures with no device.
CREATE TABLE device (
    -- The key of the row.
    id                                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The type of the device, as one word in lower case, such as `phone`. The engine computes it from what the device
    -- sends, so the list is open. The row holds it, because a device sends other contents at other times, and the last one
    -- alone does not always say the type. A new version of the engine computes it again when it hears the device. The tag on
    -- a robovac keeps its own type, such as `itag`, because the engine computes its strength from it.
    -- `robovac.tag_device_id` says which device is a tag. NULL: not known.
    device_type                                TEXT CONSTRAINT device_device_type_form CHECK (length(device_type) BETWEEN 1 AND 40 AND device_type NOT GLOB '*[^a-z0-9_]*'),
    -- The device that the engine kept when a person merged the two. It is never a merged device itself: at a merge of the
    -- kept device into a third one, the engine updates this column to the third one. NULL: the device was not merged.
    merged_into                                INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- ---- what the device is called
    -- The name that a person gave. NULL: a person gave none, and the screens show the name that the device sends.
    name                                       TEXT CONSTRAINT device_name_limit CHECK (length(name) BETWEEN 1 AND 48),
    -- The maker of the device. NULL: the engine does not know it.
    maker                                      TEXT CONSTRAINT device_maker_limit CHECK (length(maker) BETWEEN 1 AND 120),
    -- The model of the device. NULL: the engine does not know it.
    model                                      TEXT CONSTRAINT device_model_limit CHECK (length(model) BETWEEN 1 AND 120),
    -- ---- the marks that a person or a rule set
    -- 1: a person follows the device. The engine then never discards its reports as those of a background device.
    followed                                   INTEGER NOT NULL DEFAULT 0 CHECK (followed IN (0, 1)),
    -- 1: a person told the engine to ignore the device. The engine discards each advertisement of each identifier of the
    -- device before it stores anything. When a person sets the mark, the engine clears the device's place and deletes its
    -- calibration points.
    ignored                                    INTEGER NOT NULL DEFAULT 0 CHECK (ignored IN (0, 1)),
    -- 1: a person said that the device never moves. With a place below, the device is pinned there: it is at that place on
    -- each screen and for each rule, and it can give automatic calibration points. The solver computes a location for a
    -- stationary device too, but only to show its error: how far the locations lie from the place, and how far they move
    -- while the device does not. The history screen compares each other device with that.
    stationary                                 INTEGER NOT NULL DEFAULT 0 CHECK (stationary IN (0, 1)),
    -- 1: a person marked the device as a guest tag, which a guest carries in a stay (`guest_stay`). The engine computes the
    -- type of the tag, such as an iBeacon, from the device's identifiers.
    guest_tag                                  INTEGER NOT NULL DEFAULT 0 CHECK (guest_tag IN (0, 1)),
    -- 0: a person said that the device switches no light of a room as it moves (`light_room_rule`). A guest tag switches
    -- none, whatever stands here.
    switches_room_lights                       INTEGER NOT NULL DEFAULT 1 CHECK (switches_room_lights IN (0, 1)),
    -- 1: a person took the beacon out of its group in the report that compares the strength of the beacons. The report
    -- changes no place.
    alone_in_beacon_report                     INTEGER NOT NULL DEFAULT 0 CHECK (alone_in_beacon_report IN (0, 1)),
    -- ---- the place that a person gave the device, such as a tag on a shelf. The device is then a beacon. One that is not
    -- ---- stationary lies there for one measurement, such as for Beacon Tune. A device that a person carries has none. A
    -- ---- receiver's own beacon has none here either: while the setting 'receiver_beacons' is on, it is where the receiver
    -- ---- is, and the engine reads the receiver's place (`receiver.device_id`).
    -- The floor of the place. NULL in the floor, the x, the y and the z: nobody gave the device a place.
    placed_floor_id                            INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    placed_x_m                                 REAL,
    -- The y of the place in the house.
    placed_y_m                                 REAL,
    -- The z of the place in the house.
    placed_z_m                                 REAL CONSTRAINT device_placed_z_m_limit CHECK (placed_z_m BETWEEN -100 AND 600),
    -- 1: nobody gave the height, and the engine took the usual one for the type of device.
    placed_z_is_provisional                    INTEGER NOT NULL DEFAULT 0 CHECK (placed_z_is_provisional IN (0, 1)),
    -- ---- the strength
    -- The level of the device at a distance of 1m, as a person set it, because a loud tag and a quiet tag at one spot give
    -- different levels. It is an input of the solver. NULL: a person set none. The solver then uses the strength that the
    -- device states about itself, or else the house's own strength with the difference of the device's type, which is a
    -- setting.
    rssi_at_1m_dbm                             REAL CONSTRAINT device_rssi_at_1m_dbm_limit CHECK (rssi_at_1m_dbm BETWEEN -100 AND -20),
    -- ---- whose the device is
    -- The person who carries the device, such as a phone, a watch or the tag on their keys. A device has one person at most,
    -- because a device that two persons share says of neither where they are. NULL: a person assigned none. The engine then
    -- takes the person of Home Assistant whose list of trackers has an entity of the device.
    person_id                                  INTEGER REFERENCES person (id) ON DELETE SET NULL,
    -- ---- where the device belongs
    -- The room in which the device belongs, from the action `padspan_ha.set_room_tag_map`, such as the hall for the keys. It
    -- is no place: the engine compares it with the room in which it hears the device, and a screen lists each device that is
    -- missing from its room. A device with a place has none, because it is in the room that holds the place. For an entity
    -- in the action's data that represents no device, the engine creates a device with that entity in
    -- `identifier_entity`. NULL: nobody said where the device belongs.
    expected_room_id                           INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The time at which a person cleared the last room of the device. A screen then shows no last room and no last place
    -- from before that time, and the history keeps both. NULL: nobody cleared it.
    last_room_cleared_ms                       INTEGER,
    -- ---- the address rotation rule: a device such as a phone changes its Bluetooth address, and the engine
    -- ---- follows a known device from one address to the next. The addresses that the rule guessed are the device's
    -- ---- rows of `identifier_address_guess` with the guess_rule 'address_rotation'.
    -- The time before which the rule asks no new question about the device. NULL: the rule can ask.
    address_rotation_questions_paused_until_ms INTEGER,
    -- 1: a person dismissed the notice that a phone key ends the guesses for a phone. The screen shows the notice after 3
    -- new addresses: the device's guesses, its refusals and its open question.
    phone_key_notice_dismissed                 INTEGER NOT NULL DEFAULT 0 CHECK (phone_key_notice_dismissed IN (0, 1)),
    created_ms                                 INTEGER NOT NULL,
    created_by                                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                                 INTEGER NOT NULL,
    updated_by                                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Nobody can follow a device and ignore it.
    CONSTRAINT device_followed_is_not_ignored CHECK (followed = 0 OR ignored = 0),
    -- No device is merged into itself.
    CONSTRAINT device_merged_into_another_one CHECK (merged_into <> id),
    -- What a person set belongs to the kept device, so the merged row holds none of it.
    CONSTRAINT device_merged_holds_no_choice
        CHECK (merged_into IS NULL
               OR (name IS NULL AND followed = 0 AND ignored = 0 AND stationary = 0 AND guest_tag = 0 AND switches_room_lights = 1
                   AND alone_in_beacon_report = 0 AND placed_floor_id IS NULL AND rssi_at_1m_dbm IS NULL AND person_id IS NULL
                   AND expected_room_id IS NULL AND last_room_cleared_ms IS NULL AND phone_key_notice_dismissed = 0)),
    -- The parent key of a stay that runs.
    UNIQUE (id, guest_tag),
    -- A place has a floor and all three numbers, or the device has no place.
    CONSTRAINT device_place_complete
        CHECK ((placed_x_m IS NULL) = (placed_floor_id IS NULL) AND (placed_y_m IS NULL) = (placed_floor_id IS NULL)
               AND (placed_z_m IS NULL) = (placed_floor_id IS NULL)),
    -- A mark for a usual height needs a place.
    CONSTRAINT device_provisional_needs_place CHECK (placed_z_is_provisional = 0 OR placed_floor_id IS NOT NULL),
    -- A device that a person carries moves, and it is no guest's.
    CONSTRAINT device_of_a_person_can_move CHECK (person_id IS NULL OR (stationary = 0 AND guest_tag = 0)),
    -- A device with a place is in the room that holds the place.
    CONSTRAINT device_with_a_place_has_no_expected_room CHECK (placed_floor_id IS NULL OR expected_room_id IS NULL)
) STRICT;
-- The devices of a person, for the person's place and for the delete of the person.
CREATE INDEX device_by_person ON device (person_id) WHERE person_id IS NOT NULL;
-- The devices that were merged into a device, for each reader of its history.
CREATE INDEX device_by_kept_device ON device (merged_into) WHERE merged_into IS NOT NULL;

-- The devices that a person or a rule of the engine did something about: a fact in the device's own row, or a row of
-- another table that refuses the delete of the device. The engine keeps these devices and their history. It lists each
-- other device by itself, and deletes it when its retention ends. When the last such fact goes, such as after an undo, the
-- device is not known any more. A device into which another one was merged is known. The merged one is not, and no screen
-- lists it. A test holds the list to the foreign keys.
CREATE VIEW device_known AS
SELECT id FROM device
WHERE name IS NOT NULL OR followed = 1 OR ignored = 1 OR stationary = 1 OR guest_tag = 1 OR switches_room_lights = 0
   OR alone_in_beacon_report = 1 OR placed_floor_id IS NOT NULL OR rssi_at_1m_dbm IS NOT NULL OR expected_room_id IS NOT NULL
   OR phone_key_notice_dismissed = 1 OR person_id IS NOT NULL
   OR id IN (SELECT device_id FROM device_notification_rule UNION ALL SELECT device_id FROM identifier_phone_key
             UNION ALL SELECT device_id FROM presence_automation
             UNION ALL SELECT device_id FROM viewer_recipe UNION ALL SELECT device_id FROM viewer_director_subject
             UNION ALL SELECT device_id FROM client_locate_device UNION ALL SELECT tag_device_id FROM robovac
             UNION ALL SELECT device_id FROM guest_stay WHERE end_ms IS NULL
             UNION ALL SELECT merged_into FROM device WHERE merged_into IS NOT NULL);

-- The rule for the notifications of a device: when a message goes to a person because the device moved, and where it goes. A
-- device with no row sends none. While a guest has the device in a running stay, this rule is quiet, and the stay has its
-- own.
CREATE TABLE device_notification_rule (
    -- The device.
    device_id                    INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE RESTRICT,
    -- ---- when the engine sends the notification
    -- 1: when the device changes its room.
    notifies_on_room_change      INTEGER NOT NULL DEFAULT 0 CHECK (notifies_on_room_change IN (0, 1)),
    -- 1: when the device arrives at the house.
    notifies_on_arrival          INTEGER NOT NULL DEFAULT 0 CHECK (notifies_on_arrival IN (0, 1)),
    -- 1: when the device leaves the house.
    notifies_on_departure        INTEGER NOT NULL DEFAULT 0 CHECK (notifies_on_departure IN (0, 1)),
    -- ---- where the engine sends the notification
    -- The e-mail address. The engine gives it to the bridge with each request to send. No support report and no log holds
    -- it. NULL: the engine sends no e-mail.
    email_address                TEXT CONSTRAINT device_notification_rule_email_address_limit CHECK (length(email_address) BETWEEN 3 AND 254),
    -- The action of Home Assistant that sends it, by its name, such as `notify.mobile_app_phone`. NULL: none.
    home_assistant_notify_action TEXT CONSTRAINT device_notification_rule_home_assistant_notify_action_limit CHECK (length(home_assistant_notify_action) >= 1),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A room that the rule watches. A rule with no row here watches each room. A retired room is still in the list and matches
-- nothing, so a rule for that room alone is silent and never starts to watch each room.
CREATE TABLE device_notification_rule_room (
    -- The device that has the rule.
    device_id  INTEGER NOT NULL REFERENCES device_notification_rule (device_id) ON DELETE CASCADE ON UPDATE CASCADE,
    -- A room that the rule watches.
    room_id    INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A room is in the list of a rule one time.
    PRIMARY KEY (device_id, room_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 6. The identifiers of a device
-- An identifier is a value by which the engine recognises a device. Each kind has its own table, and each
-- table's name starts with `identifier_`.

-- The address that a report names. It is a Bluetooth address, or the id that an ESPresense node gives for a
-- device that it reports with no Bluetooth address. An address belongs to one device at most at a time, and a
-- device can have several: a phone changes its address about each quarter of an hour.
--
-- `device_id` holds a proven identity alone, and `device_proof` lists the proofs. A guess is a row of
-- `identifier_address_guess`. Each query that feeds the calibration or the learning reads `device_id` alone.
--
-- The address that a device uses now is the one with the newest time of a proof or of a guess. When a tag uses an earlier
-- address again, the engine deletes each later guess and refuses those addresses, so the rule still holds. For a Find My
-- tag, the payload of that address gives the type of the tag, and its `last_heard_ms` is the time of the tag's last report.
CREATE TABLE identifier_address (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The Bluetooth address. NULL: the row is for an ESPresense id with no address.
    address                  TEXT UNIQUE CONSTRAINT identifier_address_address_form CHECK (address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The id that an ESPresense node gave for the address, such as `apple:1005:9-26`. Many addresses can
    -- have one id, so the id is no identity. A row with no Bluetooth address has the id as its key. NULL: no ESPresense
    -- node named the address.
    espresense_id            TEXT CONSTRAINT identifier_address_espresense_id_limit CHECK (length(espresense_id) >= 1),
    -- What a radio said of the address. NULL: no radio said it. The proof of a public address is a fact of its own, in
    -- `public_address_proven_ms`, and the rules read that one. The engine computes the form of the top bits itself.
    address_type             TEXT CONSTRAINT identifier_address_address_type_words CHECK (address_type IN ('public', 'random')),
    -- ---- the proven device of the address
    -- The device that the address belongs to, by a proof. The engine clears the column before it deletes the device, so
    -- that it keeps the address and its history. NULL: the engine only heard the address, or a rule guessed its device.
    device_id                INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- The proof. 'first': the address by which the engine first listed the device. 'person': a person's word. 'public': a
    -- public address. 'phone_key', 'ibeacon' and 'eddystone': the identifier of that kind. A later proof of another kind
    -- replaces 'first'.
    device_proof             TEXT CONSTRAINT identifier_address_device_proof_words CHECK (device_proof IN ('first', 'person', 'public', 'phone_key', 'ibeacon', 'eddystone')),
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
    -- A receiver hears a Bluetooth address, or ESPresense gives an id of its own.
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
-- guess is no identity. The screen shows the device at the address, and the Find My rule reads the address's level for the
-- tag's place. No calibration and no learning reads a guess, also after a person confirmed it. A proof deletes a guess.
CREATE TABLE identifier_address_guess (
    -- The address.
    identifier_address_id INTEGER PRIMARY KEY REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- The device of the guess.
    device_id             INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- The rule that created the guess.
    guess_rule            TEXT NOT NULL CONSTRAINT identifier_address_guess_guess_rule_words CHECK (guess_rule IN ('findmy', 'address_rotation')),
    -- 1: a person answered yes to the engine's question about the guess. The row is a guess also then, because the person
    -- judged by the screen and not by an identity that the radio proves, such as a phone key. A person who assigns an
    -- address to a device by an act of their own gives a proof: `identifier_address.device_proof` has the word 'person'.
    confirmed_by_person   INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_person IN (0, 1)),
    -- The Find My rule alone. 1: the tag was near its owner when the rule guessed this address. NULL: another rule, or the
    -- tag did not say it.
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
    -- A service UUID is all that such a part says. Each other part has data.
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
    -- A person refuses an address for a device one time.
    PRIMARY KEY (device_id, address)
) STRICT, WITHOUT ROWID;

-- A question to a person: is this address the next address of that device. The engine deletes the row at the answer. A
-- device has one open question at most. The question is no guess: the address rotation rule could not decide, so the
-- address has none.
CREATE TABLE identifier_address_question (
    -- The device that the question is about.
    device_id             INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE CASCADE,
    -- The address that the question is about.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- 'place': the address sends the device's data, and its levels do not prove the device's place. 'weak': the address is
    -- at the device's place, and only its maker and type agree. 'gap': the engine first heard the address long after the
    -- device went silent, with the device's name or data.
    question_reason       TEXT NOT NULL CONSTRAINT identifier_address_question_question_reason_words CHECK (question_reason IN ('gap', 'place', 'weak')),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The question about an address, for the delete of the address.
CREATE INDEX identifier_address_question_by_address ON identifier_address_question (identifier_address_id);

-- An iBeacon identity. One identity is one device, unless the engine proved that several devices send it. Once proven, the
-- identity is shared for good, also when a person deletes devices until one is left. So the proof is a fact of the
-- identity, and the devices are rows of `identifier_ibeacon_device`.
CREATE TABLE identifier_ibeacon (
    -- The key of the row.
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The identity's UUID.
    uuid            TEXT NOT NULL CONSTRAINT identifier_ibeacon_uuid_form CHECK (uuid GLOB '????????-????-????-????-????????????' AND replace(uuid, '-', '') NOT GLOB '*[^0-9a-f]*' AND length(replace(uuid, '-', '')) = 32),
    -- The identity's major number.
    major           INTEGER NOT NULL CONSTRAINT identifier_ibeacon_major_limit CHECK (major BETWEEN 0 AND 65535),
    -- The identity's minor number.
    minor           INTEGER NOT NULL CONSTRAINT identifier_ibeacon_minor_limit CHECK (minor BETWEEN 0 AND 65535),
    -- ---- the proof that several devices send the identity. NULL in both columns: no such proof.
    -- The time of the proof.
    shared_since_ms INTEGER,
    -- 'in_use_at_one_time': two addresses sent the identity at one time. 'named_as_two_things': a person gave two
    -- of the addresses two names.
    shared_reason   TEXT CONSTRAINT identifier_ibeacon_shared_reason_words CHECK (shared_reason IN ('in_use_at_one_time', 'named_as_two_things')),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The three parts together are the identity.
    UNIQUE (uuid, major, minor),
    -- An iBeacon identity that several things share says since when and by what the engine knows it.
    CONSTRAINT identifier_ibeacon_proof_complete CHECK ((shared_since_ms IS NULL) = (shared_reason IS NULL))
) STRICT;

-- No update clears the proof.
CREATE TRIGGER identifier_ibeacon_keeps_proof AFTER UPDATE OF shared_since_ms ON identifier_ibeacon
WHEN OLD.shared_since_ms IS NOT NULL AND NEW.shared_since_ms IS NULL BEGIN
    SELECT RAISE(ABORT, 'an identity that several devices send is shared for good');
END;

-- A device that sends an iBeacon identity. An identity with no proof has one device. A shared one has 100 at most.
--
-- When the engine separates the devices of one identity, it keeps the row, the name and the place for the device that a
-- person named or placed. It creates a new device for each other sender, and updates the addresses of that sender to it.
CREATE TABLE identifier_ibeacon_device (
    -- The identity.
    identifier_ibeacon_id    INTEGER NOT NULL REFERENCES identifier_ibeacon (id) ON DELETE CASCADE,
    -- A device that sends it.
    device_id                INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- 1: the one device for each sender of the identity whose address can change. An advertisement of the identity from an
    -- address that belongs to no other device counts for this device. When it uses one address long enough, the device
    -- keeps that address, and the engine sets the mark at a new device.
    takes_changing_addresses INTEGER NOT NULL DEFAULT 0 CHECK (takes_changing_addresses IN (0, 1)),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Several devices can send one identity, and each has one row for it.
    PRIMARY KEY (identifier_ibeacon_id, device_id)
) STRICT, WITHOUT ROWID;
-- One device at most takes the changing addresses of an identity.
CREATE UNIQUE INDEX identifier_ibeacon_device_one_changing ON identifier_ibeacon_device (identifier_ibeacon_id) WHERE takes_changing_addresses = 1;
-- The identities of a device.
CREATE INDEX identifier_ibeacon_device_by_device ON identifier_ibeacon_device (device_id);
-- A second device needs the proof. The engine sets the proof first.
CREATE TRIGGER identifier_ibeacon_device_insert_needs_proof AFTER INSERT ON identifier_ibeacon_device
WHEN (SELECT shared_since_ms FROM identifier_ibeacon WHERE id = NEW.identifier_ibeacon_id) IS NULL
     AND (SELECT count(*) FROM identifier_ibeacon_device WHERE identifier_ibeacon_id = NEW.identifier_ibeacon_id) > 1 BEGIN
    SELECT RAISE(ABORT, 'an identity with no proof has one device');
END;
-- The delete of the last device deletes an identity with no proof. The engine keeps a shared one, because the row holds the
-- proof.
CREATE TRIGGER identifier_ibeacon_deleted_with_last_device AFTER DELETE ON identifier_ibeacon_device
WHEN NOT EXISTS (SELECT 1 FROM identifier_ibeacon_device WHERE identifier_ibeacon_id = OLD.identifier_ibeacon_id) BEGIN
    DELETE FROM identifier_ibeacon WHERE id = OLD.identifier_ibeacon_id AND shared_since_ms IS NULL;
END;

-- An Eddystone UID. One UID is one device.
CREATE TABLE identifier_eddystone (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The UID's namespace: 20 hexadecimal digits.
    namespace  TEXT NOT NULL CONSTRAINT identifier_eddystone_namespace_form CHECK (length(namespace) = 20 AND namespace NOT GLOB '*[^0-9a-f]*'),
    -- The UID's instance: 12 hexadecimal digits.
    instance   TEXT NOT NULL CONSTRAINT identifier_eddystone_instance_form CHECK (length(instance) = 12 AND instance NOT GLOB '*[^0-9a-f]*'),
    -- The device that sends the UID.
    device_id  INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The two parts together are the UID.
    UNIQUE (namespace, instance)
) STRICT;
-- The UIDs of a device.
CREATE INDEX identifier_eddystone_by_device ON identifier_eddystone (device_id);

-- A phone key (the Bluetooth Identity Resolving Key). One key is one device, and a device can have several keys after a
-- merge of two devices. No act records a key. So the undo of a merge leaves the key with the kept device, the screen says
-- so, and a person assigns the key again.
CREATE TABLE identifier_phone_key (
    -- The key of the row.
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that the phone key resolves.
    device_id                     INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The phone key: 32 hexadecimal digits. The engine accepts it in each of its two byte orders as one key, so
    -- the column holds the order of the two whose text compares lower. It is a secret: no support report and no log holds
    -- it. Each copy of the database does.
    identity_resolving_key        TEXT NOT NULL UNIQUE CONSTRAINT identifier_phone_key_identity_resolving_key_form CHECK (length(identity_resolving_key) = 32 AND identity_resolving_key NOT GLOB '*[^0-9a-f]*'),
    -- The phone's name when the row was created. `device.name` is the name that a person gave the device, and the screen
    -- shows that one first.
    phone_name                    TEXT NOT NULL CONSTRAINT identifier_phone_key_phone_name_limit CHECK (length(phone_name) BETWEEN 1 AND 120),
    -- How the key came here. 'typed': a person typed it. 'capture_board': an ESP32 board captured it from the phone.
    creation_method               TEXT NOT NULL DEFAULT 'typed' CONSTRAINT identifier_phone_key_creation_method_words CHECK (creation_method IN ('typed', 'capture_board')),
    -- The phone's device in Home Assistant. NULL: the key is tied to none.
    home_assistant_device_id      TEXT CONSTRAINT identifier_phone_key_home_assistant_device_id_limit CHECK (length(home_assistant_device_id) >= 1),
    -- The time at which the key was tied to that device. Where two keys have one such device, the one with the later time
    -- counts. NULL: the key is tied to none, or the time of the tie is not known.
    home_assistant_device_tied_ms INTEGER,
    created_ms                    INTEGER NOT NULL,
    created_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                    INTEGER NOT NULL,
    updated_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The time of a tie needs the device to which the key is tied.
    CONSTRAINT identifier_phone_key_tie_needs_device
        CHECK (home_assistant_device_id IS NOT NULL OR home_assistant_device_tied_ms IS NULL)
) STRICT;
-- The keys of a device.
CREATE INDEX identifier_phone_key_by_device ON identifier_phone_key (device_id);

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
-- matches decides, in the order of `list_position`. The engine also discards each advertisement of a device whose row has
-- ignored = 1, before each rule. For a beacon's identity that a person pastes from another install, and that belongs to no
-- device of this house, the engine creates a rule that discards, with the property 'beacon_identity'.
CREATE TABLE identifier_ingest_rule (
    -- The key of the row.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The position of the rule in the order in which the engine tests the rules.
    list_position        INTEGER NOT NULL,
    -- 'discard': the engine discards each advertisement that matches. 'accept': the engine accepts it, and no later rule
    -- discards it. SQLite computes it from the reason below.
    advertisement_action TEXT NOT NULL GENERATED ALWAYS AS (CASE WHEN discard_reason IS NULL THEN 'accept' ELSE 'discard' END) VIRTUAL,
    -- What the value is compared with. 'beacon_identity': the whole identity of a beacon as one text, such as
    -- `IBEACON:<uuid>_<major>_<minor>` or an address, as a person pastes it from another install. 'uuid': an
    -- iBeacon UUID, for each major and minor number. 'oui': the maker's part of an address, its first three
    -- bytes. 'address': a whole address. 'name': an advertised name.
    matched_property     TEXT NOT NULL CONSTRAINT identifier_ingest_rule_matched_property_words CHECK (matched_property IN ('beacon_identity', 'uuid', 'oui', 'address', 'name')),
    -- The value, in the written form of its property. Upper and lower case count as one here. A value has no space at its
    -- start or at its end.
    matched_value        TEXT NOT NULL COLLATE NOCASE CONSTRAINT identifier_ingest_rule_matched_value_form CHECK (matched_value = trim(matched_value) AND length(matched_value) BETWEEN 1 AND 250),
    -- The word under which the engine counts the advertisements that the rule discarded. NULL: the rule accepts its
    -- advertisements.
    discard_reason       TEXT CONSTRAINT identifier_ingest_rule_discard_reason_limit CHECK (length(discard_reason) BETWEEN 1 AND 60),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One value has one rule.
    UNIQUE (matched_property, matched_value)
) STRICT;

-- ====================================================================== 7. The receivers

-- A radio that hears advertisements and reports each one with its signal level, such as a Bluetooth proxy. For a report
-- that names no source, the engine creates no receiver, and it discards the report.
CREATE TABLE receiver (
    -- The key of the row.
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The word by which a feed names the receiver in each report, which is no key of PadSpan's own: a Bluetooth address as
    -- text, `espresense_<node>` or `tasmota_<topic>`. Upper and lower case count as one here. The address of a receiver
    -- that also sends is a row of `identifier_address`, through `device_id`.
    feed_source_id            TEXT NOT NULL UNIQUE COLLATE NOCASE CONSTRAINT receiver_feed_source_id_limit CHECK (length(feed_source_id) >= 1),
    -- The type of feed that the receiver's reports come from. SQLite computes it from the word above.
    feed_type                 TEXT NOT NULL GENERATED ALWAYS AS (CASE WHEN feed_source_id LIKE 'espresense@_%' ESCAPE '@' THEN 'espresense'
                                    WHEN feed_source_id LIKE 'tasmota@_%' ESCAPE '@' THEN 'tasmota' ELSE 'bluetooth' END) STORED,
    -- The name that a person gave the receiver. NULL: a person gave none.
    name                      TEXT CONSTRAINT receiver_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- The device row of the receiver, where the receiver also sends advertisements. NULL: it sends none, or the device was
    -- deleted.
    device_id                 INTEGER UNIQUE REFERENCES device (id) ON DELETE SET NULL,
    -- The receiver's device in Home Assistant. NULL: Home Assistant has no device for it.
    home_assistant_device_id  TEXT CONSTRAINT receiver_home_assistant_device_id_limit CHECK (length(home_assistant_device_id) >= 1),
    -- ---- the place in the house. The room of the receiver has no column: it is the room that holds the place. For a
    -- ---- receiver with no place, it is the room of the area that its device has in Home Assistant. When a person gives a
    -- ---- receiver a room, the bridge sets that area.
    -- The floor of the place. NULL in the floor, the x, the y and the z: nobody placed the receiver.
    placed_floor_id           INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    placed_x_m                REAL,
    -- The y of the place in the house.
    placed_y_m                REAL,
    -- The z of the place in the house. The solver's distances use the three numbers.
    placed_z_m                REAL CONSTRAINT receiver_placed_z_m_limit CHECK (placed_z_m BETWEEN -100 AND 600),
    -- 1: the engine put the receiver into the middle of its room. The screen marks it until a person moves it or says that
    -- the place is right.
    placed_x_y_is_provisional INTEGER NOT NULL DEFAULT 0 CHECK (placed_x_y_is_provisional IN (0, 1)),
    -- 1: nobody gave the height, and the engine took the usual 2.4m above the floor. The screen asks for the real one.
    placed_z_is_provisional   INTEGER NOT NULL DEFAULT 0 CHECK (placed_z_is_provisional IN (0, 1)),
    -- ---- the signal
    -- ---- The solver's level is the measured one with the two offsets added. They are inputs of the solver, and no results.
    -- The offset that a person set for the receiver.
    rssi_offset_db            REAL NOT NULL DEFAULT 0 CONSTRAINT receiver_rssi_offset_db_limit CHECK (rssi_offset_db BETWEEN -20 AND 20),
    -- The offset that makes the levels of a new board equal to those of the board that it replaced, so that the calibration
    -- of the old board stays right.
    new_board_rssi_offset_db  REAL NOT NULL DEFAULT 0 CONSTRAINT receiver_new_board_rssi_offset_db_limit CHECK (new_board_rssi_offset_db BETWEEN -30 AND 30),
    -- The weakest level of the receiver that the engine uses. A person sets it. NULL: no limit.
    weakest_accepted_rssi_dbm REAL CONSTRAINT receiver_weakest_accepted_rssi_dbm_limit CHECK (weakest_accepted_rssi_dbm BETWEEN -110 AND -30),
    -- ---- a receiver that a person disabled. It is still in the house, and the engine uses no level of it. NULL in the
    -- ---- reason and in the time: the receiver is enabled.
    -- Why it is disabled, for the mark on the screens. 'lost': a person marked it as lost. 'switched_off': a person switched
    -- it off in PadSpan, such as after a move.
    disabled_reason           TEXT CONSTRAINT receiver_disabled_reason_words CHECK (disabled_reason IN ('lost', 'switched_off')),
    -- The time from which it is disabled.
    disabled_since_ms         INTEGER,
    -- 1: a person dismissed the notice that the receiver is disabled and still works.
    disabled_notice_dismissed INTEGER NOT NULL DEFAULT 0 CHECK (disabled_notice_dismissed IN (0, 1)),
    -- ---- the calibration
    -- The time from which the receiver's levels count for a new calibration point. The engine sets it when a person deletes
    -- the receiver's calibration, and when the Cleanup card deletes its older levels. NULL: each level counts.
    calibration_start_ms      INTEGER,
    -- ---- the life of the row
    -- The time at which the engine or a person retired the receiver. NULL: the receiver is in the house, enabled or
    -- disabled.
    retired_ms                INTEGER,
    created_ms                INTEGER NOT NULL,
    created_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                INTEGER NOT NULL,
    updated_by                INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A place has a floor and all three numbers, or the receiver has no place.
    CONSTRAINT receiver_place_complete
        CHECK ((placed_x_m IS NULL) = (placed_floor_id IS NULL) AND (placed_y_m IS NULL) = (placed_floor_id IS NULL)
               AND (placed_z_m IS NULL) = (placed_floor_id IS NULL)),
    -- A mark for a guessed place needs the place.
    CONSTRAINT receiver_provisional_needs_place
        CHECK (placed_floor_id IS NOT NULL OR (placed_x_y_is_provisional = 0 AND placed_z_is_provisional = 0)),
    -- A disabled receiver says why and since when.
    CONSTRAINT receiver_disabled_complete CHECK ((disabled_reason IS NULL) = (disabled_since_ms IS NULL)),
    -- Only a disabled receiver has a notice that a person can dismiss.
    CONSTRAINT receiver_enabled_has_no_notice CHECK (disabled_reason IS NOT NULL OR disabled_notice_dismissed = 0)
) STRICT;

-- ====================================================================== 8. The persons

-- A person of Home Assistant that PadSpan knows: someone who carries devices, and who can have a figure in the viewer.
-- When Home Assistant deletes the person, the engine keeps the row until somebody deletes it in PadSpan. It deletes the
-- figure at once (`person_figure`). The delete of the row clears the person of each device.
--
-- Where the person is has no column, because the engine computes it from the person's devices (`device.person_id`). A person
-- with a phone, a watch and a tag can leave some of them behind. So the place comes from the device that moved last, and not
-- from the one that a list names first or that sent last: a phone on a table also sends. Part 3.4.12 of
-- `docs/03_ENGINE.md` gives the rule.
CREATE TABLE person (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The person's entity in Home Assistant, of the domain `person`.
    entity_id  INTEGER NOT NULL UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The figure that the viewer shows for a person. A person with no row has none.
CREATE TABLE person_figure (
    -- The person.
    person_id       INTEGER PRIMARY KEY REFERENCES person (id) ON DELETE CASCADE,
    -- How the figure was created: from a photo, or by hand in the editor.
    creation_method TEXT NOT NULL CONSTRAINT person_figure_creation_method_words CHECK (creation_method IN ('photo', 'build')),
    -- How the client draws the figure.
    figure_style    TEXT NOT NULL CONSTRAINT person_figure_figure_style_words CHECK (figure_style IN ('simple', 'lifelike')),
    -- The height of the figure.
    height_m        REAL NOT NULL CONSTRAINT person_figure_height_m_limit CHECK (height_m BETWEEN 1 AND 2.1),
    -- The build of the body.
    body_build      TEXT NOT NULL CONSTRAINT person_figure_body_build_words CHECK (body_build IN ('slim', 'medium', 'broad')),
    -- The hair.
    hair_style      TEXT NOT NULL CONSTRAINT person_figure_hair_style_words CHECK (hair_style IN ('none', 'short', 'long', 'bun', 'ponytail', 'curly')),
    -- 1: the figure has a beard.
    has_beard       INTEGER NOT NULL CHECK (has_beard IN (0, 1)),
    -- 1: the figure has glasses.
    has_glasses     INTEGER NOT NULL CHECK (has_glasses IN (0, 1)),
    -- 1: the figure has a cap.
    has_cap         INTEGER NOT NULL CHECK (has_cap IN (0, 1)),
    -- The clothes of the upper body.
    top_type        TEXT NOT NULL CONSTRAINT person_figure_top_type_words CHECK (top_type IN ('short_sleeves', 'long_sleeves', 'hoodie', 'jacket')),
    -- The clothes of the legs.
    bottom_type     TEXT NOT NULL CONSTRAINT person_figure_bottom_type_words CHECK (bottom_type IN ('trousers', 'shorts', 'skirt')),
    -- The color of the hair.
    hair_color      TEXT NOT NULL CONSTRAINT person_figure_hair_color_form CHECK (hair_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the skin.
    skin_color      TEXT NOT NULL CONSTRAINT person_figure_skin_color_form CHECK (skin_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the eyes.
    eye_color       TEXT NOT NULL CONSTRAINT person_figure_eye_color_form CHECK (eye_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the clothes of the upper body.
    top_color       TEXT NOT NULL CONSTRAINT person_figure_top_color_form CHECK (top_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the clothes of the legs.
    bottom_color    TEXT NOT NULL CONSTRAINT person_figure_bottom_color_form CHECK (bottom_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The color of the shoes.
    shoe_color      TEXT NOT NULL CONSTRAINT person_figure_shoe_color_form CHECK (shoe_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 9. The Home Assistant entities

-- A Home Assistant entity that PadSpan uses: one that a person configured here, such as a lamp with a place, or one that
-- another row references, such as the sensor of a door. The row holds what a person can store for each entity: its place in
-- the house, its rotation and its size, what type of light it is, its marker, and the choices for the lists
-- and the controls. What only a media player has is in `entity_media_player`. The room of the entity is the room that holds
-- its place.
--
-- The engine creates the row when a person first stores something for the entity or references it. It deletes a row that
-- holds nothing and that no other row references. It keeps the row when Home Assistant deletes the entity. Where Home
-- Assistant gives an entity the id of another row, Home Assistant no longer has the entity of that row: the engine merges
-- the two rows into the one that gets the id.
CREATE TABLE entity (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The entity's id in Home Assistant: its domain, a dot and its own part, such as `light.desk`.
    home_assistant_entity_id TEXT NOT NULL UNIQUE CONSTRAINT entity_home_assistant_entity_id_form CHECK (home_assistant_entity_id GLOB '?*.?*' AND length(home_assistant_entity_id) <= 255),
    -- The domain of that id: the part before the dot, such as `light`. SQLite computes it.
    domain                   TEXT NOT NULL GENERATED ALWAYS AS (substr(home_assistant_entity_id, 1, instr(home_assistant_entity_id, '.') - 1)) STORED,
    -- The label of the entity's marker, as a person set it. NULL: a person set none.
    name                     TEXT CONSTRAINT entity_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- ---- the place in the house. An entity that a piece of furniture shows (`furniture_piece`) is where the piece is, and
    -- ---- a light that is a strip is where its points are (`entity_light_strip`). The engine then clears the place here.
    -- The floor of the entity. NULL in the floor, the x, the y and the z: the entity has no place, or no place of its own.
    placed_floor_id          INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    placed_x_m               REAL,
    -- The y of the place in the house.
    placed_y_m               REAL,
    -- The z of the place in the house.
    placed_z_m               REAL CONSTRAINT entity_placed_z_m_limit CHECK (placed_z_m BETWEEN -100 AND 600),
    -- 1: nobody gave the height, and the engine took the usual one for the type of entity.
    placed_z_is_provisional  INTEGER NOT NULL DEFAULT 0 CHECK (placed_z_is_provisional IN (0, 1)),
    -- The rotation of the thing.
    placed_rotation_degrees  REAL NOT NULL DEFAULT 0,
    -- ---- what the thing is, and its real size
    -- What type of light it is, by the client's word, such as `pendant`, `sconce`, `chandelier` or `fan`. The engine keeps
    -- a word that a version of the client does not know, so the list is open. NULL: the client guesses.
    light_fixture_type       TEXT CONSTRAINT entity_light_fixture_type_limit CHECK (length(light_fixture_type) BETWEEN 1 AND 40),
    -- The width of the thing. Where a person chose a form for the thing (`viewer_recipe`), the size is in that row, and
    -- the engine clears the two columns here. NULL: the usual size of its type.
    width_m                  REAL CONSTRAINT entity_width_m_limit CHECK (width_m > 0),
    -- The depth of the thing. NULL: the usual size of its type.
    depth_m                  REAL CONSTRAINT entity_depth_m_limit CHECK (depth_m > 0),
    -- ---- the marker
    -- The shape of the marker that a person set. NULL: the client computes the shape from the entity and from its type of
    -- light.
    marker_shape             TEXT CONSTRAINT entity_marker_shape_words CHECK (marker_shape IN ('hex', 'circle', 'bar', 'line', 'square', 'triangle',
                                         'diamond', 'perimeter', 'motion', 'temperature', 'humidity', 'air_quality', 'lock', 'door',
                                         'flood', 'smoke_alarm', 'wifi_access_point')),
    -- The color of the marker. NULL: the default color.
    marker_color             TEXT CONSTRAINT entity_marker_color_form CHECK (marker_color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The distance from the room's walls to a marker with the shape `perimeter`. At 0, the marker is on the wall line. NULL:
    -- the default distance.
    marker_margin_m          REAL CONSTRAINT entity_marker_margin_m_limit CHECK (marker_margin_m >= 0),
    -- 1: a person hid the entity's marker. The lists and the counts still have the entity, and so does the viewer where it
    -- draws the form of the thing.
    marker_hidden            INTEGER NOT NULL DEFAULT 0 CHECK (marker_hidden IN (0, 1)),
    -- ---- the choices for the lists and the controls
    -- Whether the entity counts as a part of the house. 'excluded': no screen that shows the house draws or counts it.
    -- 'included': a person decided that it belongs there. NULL: nobody decided. The screens treat it as included, and the
    -- list of the entities shows it as undecided.
    house_listing            TEXT CONSTRAINT entity_house_listing_words CHECK (house_listing IN ('excluded', 'included')),
    -- How a light is controlled, as a person set it, where what the entity shows is wrong: as a WLED light, as a partition
    -- of a larger light, as a plain light, or as the light of a fan. NULL: none set.
    light_control_type       TEXT CONSTRAINT entity_light_control_type_words CHECK (light_control_type IN ('wled', 'partition', 'plain', 'fan')),
    -- 1: a person marked the entity as one that opens a door or a window, because nothing in Home Assistant says so. The
    -- editor of a door then offers it as the opener, and the room's controls treat it as one, also with no door drawn.
    opens_a_door             INTEGER NOT NULL DEFAULT 0 CHECK (opens_a_door IN (0, 1)),
    -- 'excluded': a person said that this moisture sensor is no leak sensor, such as a rain sensor. 'included': it is one
    -- in any case. NULL: nobody decided, and the bridge does not count the rain sensors that it knows.
    leak_sensor_listing      TEXT CONSTRAINT entity_leak_sensor_listing_words CHECK (leak_sensor_listing IN ('excluded', 'included')),
    -- 1: a person said that the metered device of this power sensor always runs, such as a fridge. Its power does not count
    -- for an empty room.
    always_on_power          INTEGER NOT NULL DEFAULT 0 CHECK (always_on_power IN (0, 1)),
    -- 1: a person chose that the vacation mode leaves this light on through the evening. Ten lights at most.
    vacation_evening_light   INTEGER NOT NULL DEFAULT 0 CHECK (vacation_evening_light IN (0, 1)),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A place has a floor and all three numbers, or the entity has no place of its own.
    CONSTRAINT entity_place_complete
        CHECK ((placed_x_m IS NULL) = (placed_floor_id IS NULL) AND (placed_y_m IS NULL) = (placed_floor_id IS NULL)
               AND (placed_z_m IS NULL) = (placed_floor_id IS NULL)),
    -- A mark for a usual height needs a place.
    CONSTRAINT entity_provisional_needs_place CHECK (placed_z_is_provisional = 0 OR placed_floor_id IS NOT NULL),
    -- Only a light has a type of lamp and a way of control.
    CONSTRAINT entity_light_facts_need_light CHECK ((light_control_type IS NULL AND light_fixture_type IS NULL) OR domain = 'light'),
    -- Only an entity of these domains can open a door.
    CONSTRAINT entity_opener_domain
        CHECK (opens_a_door = 0 OR domain IN ('cover', 'switch', 'button', 'script')),
    -- Home Assistant has each leak sensor in this domain.
    CONSTRAINT entity_leak_sensor_needs_binary_sensor CHECK (leak_sensor_listing IS NULL OR domain = 'binary_sensor'),
    -- Home Assistant has each measured power in this domain.
    CONSTRAINT entity_always_on_power_needs_sensor CHECK (always_on_power = 0 OR domain = 'sensor'),
    -- The vacation mode switches lights and switches alone.
    CONSTRAINT entity_vacation_evening_light_domain CHECK (vacation_evening_light = 0 OR domain IN ('light', 'switch')),
    -- The parent key of a foreign key that lists its domains.
    UNIQUE (id, domain)
) STRICT;
-- A new id of an entity has the domain of the old one, as Home Assistant itself demands. So a foreign key that takes one
-- domain is right also after the update.
CREATE TRIGGER entity_keeps_its_domain AFTER UPDATE OF home_assistant_entity_id ON entity
WHEN NEW.domain <> OLD.domain BEGIN
    SELECT RAISE(ABORT, 'an entity keeps its domain');
END;

-- What a person set for a media player alone: its room and its highest volume. The room is apart from the place of the
-- entity's marker, because a zone of a system for the whole house has no place of its own. A player with no row: nobody set
-- anything, and the engine can guess its room.
CREATE TABLE entity_media_player (
    -- The media player.
    entity_id             INTEGER PRIMARY KEY,
    -- The domain of that entity. The one value refuses each other one.
    entity_domain         TEXT NOT NULL DEFAULT 'media_player' CONSTRAINT entity_media_player_entity_domain_words CHECK (entity_domain IN ('media_player')),
    -- The room that the player plays in. NULL: the player is in none, or nobody chose one.
    room_id               INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- 1: a person chose the room, or said that the player is in no room of the house. 0: nobody did, and the engine guesses
    -- a room at each read.
    room_chosen           INTEGER NOT NULL DEFAULT 0 CHECK (room_chosen IN (0, 1)),
    -- The position of the player in the order of the players in that room. The room's controls use the first one that is
    -- available. NULL: the player has no room.
    list_position         INTEGER,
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
    entity_id     INTEGER NOT NULL REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name of the source, as the media player gives it.
    source_name   TEXT NOT NULL CONSTRAINT entity_media_source_source_name_limit CHECK (length(source_name) >= 1),
    -- The name that a person gave the source, which the room's controls show. NULL: the source's own name.
    name          TEXT CONSTRAINT entity_media_source_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The position of the source in the list. NULL: after each source with a position.
    list_position INTEGER,
    -- 1: the room's controls do not show the source.
    hidden        INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A player names each source one time.
    PRIMARY KEY (entity_id, source_name),
    -- A source about which nobody set anything needs no row.
    CONSTRAINT entity_media_source_states_something
        CHECK (name IS NOT NULL OR list_position IS NOT NULL OR hidden = 1)
) STRICT, WITHOUT ROWID;

-- A light that is a line of lights, such as a strip under a shelf or a string of bulbs. Its 2 to 64 points are rows of
-- `entity_light_strip_point`, and they are the place of the light. A light with no row here is no strip, and the screen
-- draws its line by a guess.
CREATE TABLE entity_light_strip (
    -- The light.
    entity_id          INTEGER PRIMARY KEY REFERENCES entity (id) ON DELETE RESTRICT,
    -- The floor of the strip.
    floor_id           INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The piece of furniture that the strip follows. When a person moves or rotates the piece, the engine moves each point
    -- of the strip with it. Before the engine deletes a piece, it clears this column, and the points keep their places.
    -- NULL: the strip follows no piece.
    furniture_piece_id INTEGER REFERENCES furniture_piece (id) ON DELETE RESTRICT,
    -- The way that the lights shine: up, down, into the room or at the wall.
    shine_direction    TEXT NOT NULL CONSTRAINT entity_light_strip_shine_direction_words CHECK (shine_direction IN ('up', 'down', 'room', 'wall')),
    -- 1: the strip closes from the last point to the first one.
    closed_loop        INTEGER NOT NULL DEFAULT 0 CHECK (closed_loop IN (0, 1)),
    -- How far a string of bulbs hangs down between two points. NULL: the strip does not hang.
    sag_m              REAL CONSTRAINT entity_light_strip_sag_m_limit CHECK (sag_m BETWEEN 0 AND 1.5),
    -- The distance between two bulbs of a string. NULL: the strip has no single bulbs.
    spacing_m          REAL CONSTRAINT entity_light_strip_spacing_m_limit CHECK (spacing_m BETWEEN 0.15 AND 2),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- One point of a strip.
CREATE TABLE entity_light_strip_point (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The strip's light.
    entity_id          INTEGER NOT NULL REFERENCES entity_light_strip (entity_id) ON DELETE CASCADE ON UPDATE CASCADE,
    -- The position of the point along the strip, from 0.
    line_position      INTEGER NOT NULL CONSTRAINT entity_light_strip_point_line_position_limit CHECK (line_position BETWEEN 0 AND 63),
    -- The x of the point's place in the house.
    x_m                REAL NOT NULL,
    -- The y of the point's place in the house.
    y_m                REAL NOT NULL,
    -- The z of the point's place in the house.
    z_m                REAL NOT NULL CONSTRAINT entity_light_strip_point_z_m_limit CHECK (z_m BETWEEN -100 AND 600),
    -- 1: the stretch from this point to the next point is wire with no light.
    wire_to_next_point INTEGER NOT NULL DEFAULT 0 CHECK (wire_to_next_point IN (0, 1)),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;
-- The points of a strip, in their order. No two points have one position.
CREATE UNIQUE INDEX entity_light_strip_point_by_strip ON entity_light_strip_point (entity_id, line_position);

-- The entity of Home Assistant that does one job for the whole house. For some functions PadSpan needs one entity of its
-- kind, and a home can have several, such as three weather entities. So a person picks one in the settings, and PadSpan
-- uses that one at each place. Where nobody picked one, the job has no row, and the line of the job says what happens:
--   'rain_sensor': says whether it is wet outside, for the rain in the viewer. No row: the
--     entity of the job 'weather' says it.
--   'weather': says whether it rains or snows. No row: the first entity of the domain `weather`.
--   'weather_warning': says that an official warning is active. No row: the bridge looks for the sensor of an
--     integration that it knows.
--   'spoken_message_voice': speaks a message to a person on a media player. No row: the first entity of the domain `tts`.
--   'picture_reader': the AI that reads a photo of furniture and a floorplan. No row: these functions are off.
--   'second_picture_reader': the AI for the time in which the first one gives no answer. No row: nothing takes its place.
--
-- It is a table for three reasons. The job is the key, so a job never has two entities. The row references the entity, so
-- the job still has the right one after Home Assistant gives it a new id, and the engine deletes no entity that has a job.
-- A value in `setting` could hold neither. And a new job is a new word in the list, with no new column.
CREATE TABLE entity_house_job (
    -- The job.
    house_job     TEXT PRIMARY KEY CONSTRAINT entity_house_job_house_job_words CHECK (house_job IN ('rain_sensor', 'weather', 'weather_warning', 'spoken_message_voice', 'picture_reader', 'second_picture_reader')),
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
               OR (house_job = 'weather' AND entity_domain = 'weather') OR (house_job = 'spoken_message_voice' AND entity_domain = 'tts')
               OR (house_job IN ('picture_reader', 'second_picture_reader') AND entity_domain = 'ai_task')),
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
    name          TEXT NOT NULL CONSTRAINT house_scene_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The position of the scene in the list.
    list_position INTEGER NOT NULL,
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The state of one light in a scene. The names are the ones of Home Assistant's light, and the bridge gives each share in
-- Home Assistant's own unit, such as a brightness from 1 to 255.
CREATE TABLE house_scene_light (
    -- The scene.
    house_scene_id           INTEGER NOT NULL REFERENCES house_scene (id) ON DELETE CASCADE,
    -- The light.
    entity_id                INTEGER NOT NULL,
    -- The domain of that entity. The one value refuses an entity of another domain.
    entity_domain            TEXT NOT NULL DEFAULT 'light' CONSTRAINT house_scene_light_entity_domain_words CHECK (entity_domain IN ('light')),
    -- 1: the light is on.
    turned_on                INTEGER NOT NULL CHECK (turned_on IN (0, 1)),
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
    -- The red, from 0 to 255 as each number after it. NULL: the mode is none of 'rgb', 'rgbw' and 'rgbww'.
    red                      INTEGER CONSTRAINT house_scene_light_red_limit CHECK (red BETWEEN 0 AND 255),
    -- The green.
    green                    INTEGER CONSTRAINT house_scene_light_green_limit CHECK (green BETWEEN 0 AND 255),
    -- The blue.
    blue                     INTEGER CONSTRAINT house_scene_light_blue_limit CHECK (blue BETWEEN 0 AND 255),
    -- The white of a light with one white LED. NULL: the mode is not 'rgbw'.
    white                    INTEGER CONSTRAINT house_scene_light_white_limit CHECK (white BETWEEN 0 AND 255),
    -- The cold white of a light with two white LEDs. NULL: the mode is not 'rgbww'.
    cold_white               INTEGER CONSTRAINT house_scene_light_cold_white_limit CHECK (cold_white BETWEEN 0 AND 255),
    -- The warm white of that light.
    warm_white               INTEGER CONSTRAINT house_scene_light_warm_white_limit CHECK (warm_white BETWEEN 0 AND 255),
    created_ms               INTEGER NOT NULL,
    created_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms               INTEGER NOT NULL,
    updated_by               INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A light is in a scene one time.
    PRIMARY KEY (house_scene_id, entity_id),
    -- It holds the domain too, so a scene switches no other entity as a light.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- A light that is off has no brightness, no effect and no color.
    CONSTRAINT house_scene_light_off_has_no_state
        CHECK (turned_on = 1 OR (brightness_fraction IS NULL AND effect IS NULL AND color_mode IS NULL)),
    -- A color in one form has all numbers of that form.
    CONSTRAINT house_scene_light_color_complete
        CHECK ((hue_degrees IS NULL) = (saturation_fraction IS NULL) AND (chromaticity_x IS NULL) = (chromaticity_y IS NULL)
               AND (red IS NULL) = (green IS NULL) AND (green IS NULL) = (blue IS NULL) AND (cold_white IS NULL) = (warm_white IS NULL)),
    -- The row holds the color in the one form that its mode names.
    CONSTRAINT house_scene_light_color_fits_mode
        CHECK ((color_temperature_kelvin IS NOT NULL) = (ifnull(color_mode, '') = 'color_temp')
               AND (hue_degrees IS NOT NULL) = (ifnull(color_mode, '') = 'hs')
               AND (chromaticity_x IS NOT NULL) = (ifnull(color_mode, '') = 'xy')
               AND (red IS NOT NULL) = (ifnull(color_mode, '') IN ('rgb', 'rgbw', 'rgbww'))
               AND (white IS NOT NULL) = (ifnull(color_mode, '') = 'rgbw')
               AND (cold_white IS NOT NULL) = (ifnull(color_mode, '') = 'rgbww'))
) STRICT, WITHOUT ROWID;

-- The state of one fan in a scene, by the names of Home Assistant's fan.
CREATE TABLE house_scene_fan (
    -- The scene.
    house_scene_id INTEGER NOT NULL REFERENCES house_scene (id) ON DELETE CASCADE,
    -- The fan.
    entity_id      INTEGER NOT NULL,
    -- The domain of that entity. The one value refuses an entity of another domain.
    entity_domain  TEXT NOT NULL DEFAULT 'fan' CONSTRAINT house_scene_fan_entity_domain_words CHECK (entity_domain IN ('fan')),
    -- 1: the fan is on.
    turned_on      INTEGER NOT NULL CHECK (turned_on IN (0, 1)),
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
    -- A fan is in a scene one time.
    PRIMARY KEY (house_scene_id, entity_id),
    -- It holds the domain too, so a scene switches no other entity as a fan.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- A fan that is off has no speed, no preset and no direction.
    CONSTRAINT house_scene_fan_off_has_no_state
        CHECK (turned_on = 1 OR (speed_fraction IS NULL AND preset_mode IS NULL AND oscillating IS NULL AND direction IS NULL))
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ the lights that PadSpan switches
-- These tables hold what a person set up. The bridge reads them and switches the lights. It keeps what runs in stores of
-- its own: the brightness and the color that a light or a group has now, the last wake-up and the last bedtime of a group,
-- the last command to a WLED light with its result, and a light that somebody turned off by hand.

-- The lights of one room that PadSpan turns on and off as people move. A device that switches them has a 1 in
-- `device.switches_room_lights`. A room with no row: PadSpan switches no light in it. The switch for the whole house is a
-- setting. The rule of a retired room does nothing until the room is reactivated.
CREATE TABLE light_room_rule (
    -- The room.
    room_id                         INTEGER PRIMARY KEY REFERENCES room (id) ON DELETE RESTRICT,
    -- The time from which the room is empty until PadSpan turns its lights off.
    off_delay_s                     INTEGER NOT NULL DEFAULT 120 CONSTRAINT light_room_rule_off_delay_s_limit CHECK (off_delay_s BETWEEN 30 AND 3600),
    -- When PadSpan turns the lights on: always, after sunset alone, or while the light sensor is below its limit.
    turns_on_when                   TEXT NOT NULL DEFAULT 'always' CONSTRAINT light_room_rule_turns_on_when_words CHECK (turns_on_when IN ('always', 'after_sunset', 'below_illuminance_limit')),
    -- The light sensor, of the domain 'sensor'. NULL: the rule uses none.
    light_sensor_id                 INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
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
        CHECK ((turns_on_when = 'below_illuminance_limit') = (light_sensor_id IS NOT NULL) AND (light_sensor_id IS NULL) = (illuminance_limit_lux IS NULL)),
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
    -- An entity is in the rule of a room one time.
    PRIMARY KEY (room_id, entity_id),
    -- It holds the domain too, so the rule switches no other type of entity.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- A curve of the day: how bright and how warm a light is at each time of the day. It is one row that several light groups
-- use, so a person changes the light of the whole house at one place. A room that needs another day, such as a bedroom,
-- has a curve of its own. The brightness is at its highest all day, and it falls from sunset to the middle of the night.
-- The color temperature rises from sunrise to midday and falls to sunset. The shape comes from Adaptive Lighting.
CREATE TABLE light_day_curve (
    -- The key of the row.
    id                                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the curve.
    name                                    TEXT NOT NULL CONSTRAINT light_day_curve_name_limit CHECK (length(name) BETWEEN 1 AND 60),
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

-- When the day of a curve starts or ends, where a person set it. An end with no row is the sun's own time.
CREATE TABLE light_day_curve_end (
    -- The curve.
    light_day_curve_id     INTEGER NOT NULL REFERENCES light_day_curve (id) ON DELETE CASCADE,
    -- Which end of the day it is.
    sun_event              TEXT NOT NULL CONSTRAINT light_day_curve_end_sun_event_words CHECK (sun_event IN ('sunrise', 'sunset')),
    -- A fixed time in place of the sun's, as minutes after midnight in local time. NULL: the sun's time, by the next three.
    fixed_minute_of_day    INTEGER CONSTRAINT light_day_curve_end_fixed_minute_of_day_limit CHECK (fixed_minute_of_day BETWEEN 0 AND 1439),
    -- The offset from the sun's time to this end of the day. Below 0: before it.
    offset_s               INTEGER NOT NULL DEFAULT 0 CONSTRAINT light_day_curve_end_offset_s_limit CHECK (offset_s BETWEEN -10800 AND 10800),
    -- The earliest time that counts, such as for a dawn at five in summer. NULL: no limit.
    earliest_minute_of_day INTEGER CONSTRAINT light_day_curve_end_earliest_minute_of_day_limit CHECK (earliest_minute_of_day BETWEEN 0 AND 1439),
    -- The latest time that counts. NULL: no limit.
    latest_minute_of_day   INTEGER CONSTRAINT light_day_curve_end_latest_minute_of_day_limit CHECK (latest_minute_of_day BETWEEN 0 AND 1439),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A curve has one row for the sunrise and one for the sunset.
    PRIMARY KEY (light_day_curve_id, sun_event),
    -- A fixed time follows no sun, so it has no offset and no limits.
    CONSTRAINT light_day_curve_end_fixed_time_stands_alone
        CHECK (fixed_minute_of_day IS NULL OR (offset_s = 0 AND earliest_minute_of_day IS NULL AND latest_minute_of_day IS NULL)),
    -- An end that follows the sun with no change needs no row.
    CONSTRAINT light_day_curve_end_states_something
        CHECK (fixed_minute_of_day IS NOT NULL OR offset_s <> 0 OR earliest_minute_of_day IS NOT NULL OR latest_minute_of_day IS NOT NULL),
    -- The earliest time is not after the latest one.
    CONSTRAINT light_day_curve_end_limits_in_order
        CHECK (earliest_minute_of_day IS NULL OR latest_minute_of_day IS NULL OR earliest_minute_of_day <= latest_minute_of_day)
) STRICT, WITHOUT ROWID;

-- A light group: several smart bulbs that work as one light in Home Assistant, with the wall control that feeds them. Its
-- wake-up and its bedtime have tables of their own, because most groups have none.
CREATE TABLE light_group (
    -- The key of the row. The group's light in Home Assistant takes its unique id from it.
    id                              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the group.
    name                            TEXT NOT NULL CONSTRAINT light_group_name_limit CHECK (length(name) BETWEEN 1 AND 60),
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
    -- night light, so a group can have one and not follow the day. NULL: the standard curve of PadSpan, by the defaults
    -- there.
    light_day_curve_id              INTEGER REFERENCES light_day_curve (id) ON DELETE RESTRICT,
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
    -- It holds the domain too, so the group switches a light or a switch alone.
    FOREIGN KEY (wall_control_id, wall_control_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- A member of a light group. A light is in one group at most.
CREATE TABLE light_group_member (
    -- The light.
    entity_id       INTEGER PRIMARY KEY,
    -- The domain of that entity. The one value refuses each other one.
    entity_domain   TEXT NOT NULL DEFAULT 'light' CONSTRAINT light_group_member_entity_domain_words CHECK (entity_domain IN ('light')),
    -- The group.
    light_group_id  INTEGER NOT NULL REFERENCES light_group (id) ON DELETE CASCADE,
    -- 'bulb': the group feeds the light and switches it. 'color_only': the light stands beside the group. It shares the
    -- color, and it keeps its own on and off.
    member_role     TEXT NOT NULL CONSTRAINT light_group_member_member_role_words CHECK (member_role IN ('bulb', 'color_only')),
    -- ---- a light with the role 'color_only' alone
    -- The wall control that feeds the light. PadSpan reads it alone, to know when the light can answer again. NULL: none, or
    -- the light is a bulb of the group.
    wall_control_id INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A lamp behind the group's wall control has none of its own. A lamp that shares the color alone can have one.
    CONSTRAINT light_group_member_wall_control_needs_role CHECK (member_role = 'color_only' OR wall_control_id IS NULL),
    -- It holds the domain too, so a group has lights alone.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- The wake-up of a group: the light fades up from the group's dim and warm setting. A group with no row has none.
CREATE TABLE light_group_wake_up (
    -- The group.
    light_group_id           INTEGER PRIMARY KEY REFERENCES light_group (id) ON DELETE CASCADE,
    -- 0: a person switched the wake-up off, and it keeps its times.
    enabled                  INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    -- How long the light fades up. It is full at the time of the wake-up.
    fade_s                   INTEGER NOT NULL DEFAULT 1800 CONSTRAINT light_group_wake_up_fade_s_limit CHECK (fade_s BETWEEN 60 AND 5400),
    -- The brightness at the end of the fade.
    brightness_fraction      REAL NOT NULL DEFAULT 1 CONSTRAINT light_group_wake_up_brightness_fraction_limit CHECK (brightness_fraction BETWEEN 0.01 AND 1),
    -- The color temperature at the end of the fade.
    color_temperature_kelvin INTEGER NOT NULL DEFAULT 4000 CONSTRAINT light_group_wake_up_color_temperature_kelvin_limit CHECK (color_temperature_kelvin BETWEEN 1500 AND 9000),
    -- How long the group keeps that light before it follows the day again. NULL: until somebody turns it off.
    light_stays_s            INTEGER DEFAULT 3600 CONSTRAINT light_group_wake_up_light_stays_s_limit CHECK (light_stays_s BETWEEN 60 AND 43200),
    -- The start of the local day whose wake-up a person skipped. A day that is over counts for nothing. NULL: none.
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
    -- A wake-up has one time on each day of the week.
    PRIMARY KEY (light_group_id, weekday)
) STRICT, WITHOUT ROWID;

-- The bedtime of a group: a group that is on fades to its dim and warm setting. A group with no row has none.
CREATE TABLE light_group_bedtime (
    -- The group.
    light_group_id INTEGER PRIMARY KEY REFERENCES light_group (id) ON DELETE CASCADE,
    -- 0: a person switched the bedtime off, and it keeps its times.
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
    -- A bedtime has one time on each day of the week.
    PRIMARY KEY (light_group_id, weekday)
) STRICT, WITHOUT ROWID;

-- WLED lights that act as one light.
CREATE TABLE light_wled_group (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the group.
    name          TEXT NOT NULL CONSTRAINT light_wled_group_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- What controls the group and keeps its lights equal: PadSpan, or the sync of WLED itself. SQLite computes it from the
    -- sync group.
    controlled_by TEXT NOT NULL GENERATED ALWAYS AS (CASE WHEN sync_group IS NULL THEN 'padspan' ELSE 'wled_sync' END) VIRTUAL,
    -- The sync group of WLED that is this group's own. NULL: PadSpan controls the group, so it needs none.
    sync_group    INTEGER UNIQUE CONSTRAINT light_wled_group_sync_group_limit CHECK (sync_group BETWEEN 1 AND 8),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A WLED light: one controller with its LEDs. Home Assistant can have several light entities for it, one for each segment,
-- and they change with the segments. So the row holds the controller's address and references no entity. The bridge finds
-- the entities by the address, through the WLED integration of Home Assistant.
CREATE TABLE light_wled (
    -- The key of the row.
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The hardware address of the controller. It is the same when the light gets another network address.
    mac_address            TEXT NOT NULL UNIQUE CONSTRAINT light_wled_mac_address_form CHECK (mac_address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The group. NULL: the light is in none.
    light_wled_group_id    INTEGER REFERENCES light_wled_group (id) ON DELETE RESTRICT,
    -- 1: the other lights of the group follow this one, where the sync of WLED controls the group.
    leads_group            INTEGER NOT NULL DEFAULT 0 CHECK (leads_group IN (0, 1)),
    -- What controls the light: PadSpan, or the sync of WLED itself. NULL: the light is in a group, whose word counts. Before
    -- the engine deletes a group, it clears the group of each of its lights and sets the word here.
    controlled_by          TEXT CONSTRAINT light_wled_controlled_by_words CHECK (controlled_by IN ('padspan', 'wled_sync')),
    -- The sync settings of the light from before PadSpan changed them, for itself or for a group, as WLED gives them. The
    -- bridge sets them in the light again when PadSpan no longer controls the light and it is in no group. NULL: PadSpan
    -- changed none.
    original_sync_settings TEXT CHECK (original_sync_settings IS NULL OR json_valid(original_sync_settings)),
    -- 1: the light keeps its stored sync settings, because PadSpan never changes the settings of a controller with a device
    -- on its I2C bus. The light then syncs again after a restart. So the bridge switches the sync off with each command,
    -- and it sets no stored setting at the end.
    keeps_stored_sync      INTEGER NOT NULL DEFAULT 0 CHECK (keeps_stored_sync IN (0, 1)),
    -- 1: PadSpan sets the light's newest state again when something else turns the light on, such as a voice command.
    sets_state_again       INTEGER NOT NULL DEFAULT 1 CHECK (sets_state_again IN (0, 1)),
    created_ms             INTEGER NOT NULL,
    created_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms             INTEGER NOT NULL,
    updated_by             INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- PadSpan can leave a setting in the light only after it changed one.
    CONSTRAINT light_wled_kept_sync_needs_change CHECK (keeps_stored_sync = 0 OR original_sync_settings IS NOT NULL),
    -- The group says what controls its lights, and a light in no group says it itself.
    CONSTRAINT light_wled_controlled_by_fits_group CHECK ((light_wled_group_id IS NULL) = (controlled_by IS NOT NULL)),
    -- Only a light in a group can lead.
    CONSTRAINT light_wled_leader_needs_group CHECK (leads_group = 0 OR light_wled_group_id IS NOT NULL)
) STRICT;
-- One light leads a group at most.
CREATE UNIQUE INDEX light_wled_leader ON light_wled (light_wled_group_id) WHERE leads_group = 1;

-- A state that PadSpan set in a WLED light. The newest one of a light is its state now, and a person can choose one of the 5
-- before it again. The engine deletes each older one.
CREATE TABLE light_wled_state (
    -- The light.
    light_wled_id INTEGER NOT NULL REFERENCES light_wled (id) ON DELETE CASCADE,
    -- The time at which PadSpan set the state.
    set_ms        INTEGER NOT NULL,
    -- The state: each part of the light with its color, its white, its effect, its brightness and its fade, as WLED gives
    -- them. The bridge reads it whole.
    saved_state   TEXT NOT NULL CHECK (json_valid(saved_state)),
    -- The LED setup of the light at that time, as WLED gives it. The bridge compares the light with it one time each day.
    led_setup     TEXT NOT NULL CHECK (json_valid(led_setup)),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The states of a light, in the order of time.
    PRIMARY KEY (light_wled_id, set_ms)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what the relay wizard built

-- A door opener, a lock or a light that the client's relay wizard created in Home Assistant from relays. The rows are the
-- record of what the wizard created, so that a person can delete each part of it and nothing else. The relays, the times,
-- the class of the cover and its sensor are in the scripts, the automations and the template entity of Home Assistant. They
-- are not here too, because a person can change them there.
CREATE TABLE relay_build (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The entity that the wizard created and that a person uses, such as a cover or a script. It is of one build alone.
    entity_id  INTEGER NOT NULL UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name that a person gave it.
    name       TEXT NOT NULL CONSTRAINT relay_build_name_limit CHECK (length(name) BETWEEN 1 AND 120),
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
    -- The id in Home Assistant. It is no entity's id, so it is the same when a person gives the entity another id.
    home_assistant_id TEXT NOT NULL CONSTRAINT relay_build_part_home_assistant_id_limit CHECK (length(home_assistant_id) >= 1),
    created_ms        INTEGER NOT NULL,
    created_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms        INTEGER NOT NULL,
    updated_by        INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A build has each part one time.
    PRIMARY KEY (relay_build_id, part_type, home_assistant_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 10. The calibration

-- One sender whose signal the calibration points measured. The radio model computes the strength of each sender from the
-- points of that sender (`calibration_radio_sender_level`), so the points of a deleted device keep one sender. The engine
-- deletes a sender with no device and no point.
CREATE TABLE calibration_sender (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that sends. NULL: the device was deleted.
    device_id  INTEGER UNIQUE REFERENCES device (id) ON DELETE SET NULL,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A calibration point: one known place in the house, with the signal level that each receiver measured for a
-- sender at that place. The fit of each receiver and the match of a device's room read the points.
--
-- The engine creates no point at a provisional place, because the point's meters would be a guess. The room of a point is
-- the room that holds its place, as for each other thing, so it is right also after a change of the outlines.
--
-- A walk of a person through a room creates several points with the `creation_method` 'room_walk'. A room has one walk's
-- points at most, because a new walk replaces the points of the one before it, so the room says which walk it is. The newest
-- such points give the room of the last walk.
--
-- The points of the robovacs that lie at one spot of one robovac's map, 0.5m apart at most, count as one point: each fit
-- divides the weight of each of them by their count. The engine computes these groups at each fit, in the order of the ids.
-- So a group is right also after the undo of an outing, and no row says who belongs to it.
CREATE TABLE calibration_point (
    -- The key of the row.
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    -- How the point was created. 'spot': a person stood at a spot. 'automatic': the engine's own measurement of a stationary
    -- beacon. 'room_walk': a walk through a room. 'beacon_tune': the tune of the house's beacons. 'robovac': a robovac.
    creation_method       TEXT NOT NULL DEFAULT 'spot' CONSTRAINT calibration_point_creation_method_words CHECK (creation_method IN ('spot', 'automatic', 'room_walk', 'beacon_tune', 'robovac')),
    -- ---- the place
    -- The floor of the place. NULL: nothing says which floor, as at an old point from the upgrade.
    floor_id              INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room in which a person said they were at the measurement: in a walk, and at a spot. It is a second fact beside the
    -- place, and the list of findings shows the points where the two say another room, because then an outline can be
    -- wrong. It is the room of the point only in a walk and where the floor is not known. NULL: nobody said a room, as at a
    -- point of a stationary beacon or of a robovac.
    stated_room_id        INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    x_m                   REAL NOT NULL,
    -- The y of the place in the house.
    y_m                   REAL NOT NULL,
    -- The z of the place in the house: where the sender was during the measurement. NULL: the floor is not known. The fit
    -- then uses the x and the y alone.
    z_m                   REAL CONSTRAINT calibration_point_z_m_limit CHECK (z_m BETWEEN -100 AND 600),
    -- 1: nobody gave the height of the sender, and the engine took the one that the house has for a carried device.
    z_is_provisional      INTEGER NOT NULL DEFAULT 0 CHECK (z_is_provisional IN (0, 1)),
    -- ---- the measurement
    -- The sender of the measured signal. NULL: the point has no sender. The points of a robovac with no sender count as one
    -- sender, and so do the other points with none.
    calibration_sender_id INTEGER REFERENCES calibration_sender (id) ON DELETE RESTRICT,
    -- The time at which the engine measured the levels.
    measured_ms           INTEGER NOT NULL,
    -- How much the point counts in a fit, against a usual point with the weight 1.
    weight                REAL NOT NULL DEFAULT 1 CONSTRAINT calibration_point_weight_limit CHECK (weight > 0 AND weight <= 10),
    -- ---- what a robovac's point belongs to
    -- The outing that the point belongs to. A person can delete the points of one outing. NULL: the point belongs to no
    -- outing.
    robovac_outing_id     INTEGER REFERENCES robovac_outing (id) ON DELETE RESTRICT,
    -- The standstill that gave the point. A standstill gives one point at most. NULL: not known, or the point is from no
    -- outing.
    robovac_standstill_id INTEGER,
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The height of a sender counts only where the floor is known.
    CONSTRAINT calibration_point_z_needs_floor CHECK ((z_m IS NULL) = (floor_id IS NULL)),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT calibration_point_provisional_needs_z CHECK (z_is_provisional = 0 OR z_m IS NOT NULL),
    -- A standstill that gave a point was in an outing.
    CONSTRAINT calibration_point_standstill_needs_outing CHECK (robovac_standstill_id IS NULL OR robovac_outing_id IS NOT NULL),
    -- A person starts a walk by saying the room.
    CONSTRAINT calibration_point_walk_needs_room CHECK (creation_method <> 'room_walk' OR stated_room_id IS NOT NULL),
    -- The engine measures such a point from one beacon, so it knows the sender.
    CONSTRAINT calibration_point_automatic_needs_sender CHECK (creation_method <> 'automatic' OR calibration_sender_id IS NOT NULL),
    -- Only the points of a robovac belong to an outing.
    CONSTRAINT calibration_point_outing_needs_robovac CHECK (robovac_outing_id IS NULL OR creation_method = 'robovac'),
    -- It holds the outing too, so a point and its standstill have one outing.
    FOREIGN KEY (robovac_standstill_id, robovac_outing_id) REFERENCES robovac_standstill (id, robovac_outing_id) ON DELETE RESTRICT
) STRICT;
-- The points of the last walk through a room.
CREATE INDEX calibration_point_by_stated_room ON calibration_point (stated_room_id) WHERE stated_room_id IS NOT NULL;
-- The points of a sender, and the automatic ones among them.
CREATE INDEX calibration_point_by_sender ON calibration_point (calibration_sender_id, creation_method);
-- The points of an outing. Most points have none.
CREATE INDEX calibration_point_by_outing ON calibration_point (robovac_outing_id) WHERE robovac_outing_id IS NOT NULL;
-- A standstill gives one point at most.
CREATE UNIQUE INDEX calibration_point_by_standstill ON calibration_point (robovac_standstill_id, robovac_outing_id)
    WHERE robovac_standstill_id IS NOT NULL;

-- What one receiver measured at one calibration point. The engine retires a receiver with rows here and does not delete it.
-- When a person deletes a receiver's calibration, the engine deletes its rows and each point that then has none.
CREATE TABLE calibration_receiver_level (
    -- The point.
    calibration_point_id       INTEGER NOT NULL REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The receiver that measured.
    receiver_id                INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The median of the levels that the receiver measured. The fits and the matches read it, because one level can be
    -- 20dB too low for a moment.
    median_rssi_dbm            REAL NOT NULL,
    -- The mean of those levels. With the spread and the count, it gives the mean and the spread of several rows
    -- together.
    mean_rssi_dbm              REAL NOT NULL,
    -- The spread of those levels, as their standard deviation.
    rssi_standard_deviation_db REAL NOT NULL CONSTRAINT calibration_receiver_level_rssi_standard_deviation_db_limit CHECK (rssi_standard_deviation_db >= 0),
    -- The count of those levels.
    sample_count               INTEGER NOT NULL CONSTRAINT calibration_receiver_level_sample_count_limit CHECK (sample_count >= 1),
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A point has one level for each receiver.
    PRIMARY KEY (calibration_point_id, receiver_id)
) STRICT, WITHOUT ROWID;
-- The rows of a receiver, for the delete of its calibration.
CREATE INDEX calibration_receiver_level_by_receiver ON calibration_receiver_level (receiver_id);

-- ------------------------------------------- what the engine computes from the calibration points

-- The strength of one sender in the radio model in use. A sender with no row: the model computed no strength for it.
CREATE TABLE calibration_radio_sender_level (
    -- The sender.
    calibration_sender_id      INTEGER PRIMARY KEY REFERENCES calibration_sender (id) ON DELETE CASCADE,
    -- The radio model that computed the level. A delete of the model deletes each row.
    calibration_radio_model_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_radio_model (id) ON DELETE CASCADE,
    -- The level of the sender at a distance of 1m.
    rssi_at_1m_dbm             REAL NOT NULL,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The line of one receiver in the radio model in use: the level at 1m and the loss for each decade of distance. Where the
-- model has no line of its own for the receivers, the table is empty, and the engine computes the line of each receiver
-- from the calibration points at its start.
CREATE TABLE calibration_radio_receiver_line (
    -- The receiver.
    receiver_id                INTEGER PRIMARY KEY REFERENCES receiver (id) ON DELETE CASCADE,
    -- The radio model that has the line. A delete of the model deletes each row.
    calibration_radio_model_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_radio_model (id) ON DELETE CASCADE,
    -- The level that the line gives at a distance of 1m. The receiver's difference from the house is this level less
    -- `calibration_radio_model.house_rssi_at_1m_dbm`.
    rssi_at_1m_dbm             REAL NOT NULL,
    -- How much the level falls for each tenfold distance.
    slope_db_per_decade        REAL NOT NULL,
    -- The count of visits that the line was computed from.
    visit_count                INTEGER NOT NULL CONSTRAINT calibration_radio_receiver_line_visit_count_limit CHECK (visit_count >= 0),
    -- How well the line fits the visits: the coefficient of determination, R squared. NULL: not computed.
    r_squared                  REAL,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The Calibration page's test of the points: the test holds out each calibration point one time, and computes its place
-- from the other points. A person starts it, and it takes too long for each start of the engine. The test judges both ways
-- to compute a place, so the engine can use the better one for the house. The table has one row, or none before the first
-- test. The shares of right rooms for the house, for a floorplan and for a room are queries of
-- `calibration_accuracy_test_point`.
CREATE TABLE calibration_accuracy_test (
    -- The key of the one row.
    id                             INTEGER PRIMARY KEY CHECK (id = 1),
    -- The time of the test.
    tested_ms                      INTEGER NOT NULL,
    -- ---- what the same test found before the last walk of a person, so that the screen shows the score before and after
    -- ---- the walk. NULL in both columns: nobody walked a room yet, or a person deleted that walk.
    -- The count of test spots in a room with an outline.
    before_walk_test_spot_count    INTEGER CONSTRAINT calibration_accuracy_test_before_walk_test_spot_count_limit CHECK (before_walk_test_spot_count >= 0),
    -- The count of those spots whose room was right.
    before_walk_correct_room_count INTEGER CONSTRAINT calibration_accuracy_test_before_walk_correct_room_count_limit CHECK (before_walk_correct_room_count BETWEEN 0 AND before_walk_test_spot_count),
    created_ms                     INTEGER NOT NULL,
    created_by                     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                     INTEGER NOT NULL,
    updated_by                     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The result from before a walk has both counts, or no walk was tested.
    CONSTRAINT calibration_accuracy_test_before_walk_complete CHECK ((before_walk_test_spot_count IS NULL) = (before_walk_correct_room_count IS NULL))
) STRICT;

-- What the test found for one calibration point by one way. Each test deletes the rows and creates new ones.
CREATE TABLE calibration_accuracy_test_point (
    -- The point that the test held out. The point itself gives the right room and the right place.
    calibration_point_id         INTEGER NOT NULL REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The way to compute a place that the test judged: the nearest calibration points, or the trained model.
    test_method                  TEXT NOT NULL CONSTRAINT calibration_accuracy_test_point_test_method_words CHECK (test_method IN ('nearest_points', 'trained_model')),
    -- The test. A delete of the test deletes each row.
    calibration_accuracy_test_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_accuracy_test (id) ON DELETE CASCADE,
    -- The room that the way gave. Before the engine deletes such a room, it deletes the whole test, because its shares
    -- would no longer be right. NULL: it gave none.
    answered_room_id             INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The distance in three dimensions between the place that the way gave and the point's own place. NULL: it gave none.
    error_m                      REAL CONSTRAINT calibration_accuracy_test_point_error_m_limit CHECK (error_m >= 0),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The test judges each point one time with each method.
    PRIMARY KEY (calibration_point_id, test_method)
) STRICT, WITHOUT ROWID;

-- The radio model in use: the answer of the last test of each type of model against the calibration points. The table has
-- one row, or none before the first test. The solver reads the row at each solve. The test keeps the type in use unless
-- another type is clearly better, and it runs some minutes after the engine's start. So the row holds what no computation at
-- the start gives. For a new model, the engine deletes the row and creates a new one. The delete also deletes the levels of
-- the senders and the lines of the receivers, so no row belongs to another model.
CREATE TABLE calibration_radio_model (
    -- The key of the one row.
    id                               INTEGER PRIMARY KEY CHECK (id = 1),
    -- The type of model in use. A visit is one sender at one spot, however many calibration points it has there.
    -- 'default': the usual numbers, with no calibration. 'lines': one line for each receiver, through the calibration
    -- points. 'visits': the model of the visits of persons and stationary beacons. 'visits_robovac': the same with the
    -- robovacs' visits. 'scale': the usual numbers, and the solver computes the strength of each device beside its place.
    -- 'stationary_beacons': the usual numbers, with a difference for each receiver from the stationary beacons.
    radio_model_type                 TEXT NOT NULL CONSTRAINT calibration_radio_model_radio_model_type_words CHECK (radio_model_type IN ('default', 'lines', 'visits', 'visits_robovac', 'scale', 'stationary_beacons')),
    -- What the test decided. 'too_few': it had too few test spots, and it kept the type in use. 'kept': it kept the type in
    -- use. 'better': another type was clearly better, and it is in use now.
    test_outcome                     TEXT NOT NULL CONSTRAINT calibration_radio_model_test_outcome_words CHECK (test_outcome IN ('too_few', 'kept', 'better')),
    -- The count of visits that the model was computed from. NULL: the record of the model gives no count.
    visit_count                      INTEGER CONSTRAINT calibration_radio_model_visit_count_limit CHECK (visit_count >= 0),
    -- ---- the levels at a distance of 1m that belong to no row of `calibration_sender`
    -- The usual level of a sender in this house. NULL: the model gives none.
    house_rssi_at_1m_dbm             REAL,
    -- The level for the points of the robovacs that have no sender. NULL: the model computed none.
    robovac_rssi_at_1m_dbm           REAL,
    -- The level for each other point that has no sender. NULL: the model computed none.
    no_sender_rssi_at_1m_dbm         REAL,
    -- ---- what the model was computed from
    -- A digest of the inputs. The engine computes the model again when this value changes.
    input_digest                     TEXT NOT NULL CONSTRAINT calibration_radio_model_input_digest_form CHECK (length(input_digest) = 64 AND input_digest NOT GLOB '*[^0-9a-f]*'),
    -- The time from which each answer of the solver changed for good. The room offsets of the robovacs learn only
    -- from standstills after it. NULL: no such time.
    locations_changed_since_ms       INTEGER,
    -- ---- the test of the types of model, for the Calibration page
    -- The count of test spots in a room with an outline, in the set of spots that decided.
    test_spot_count                  INTEGER NOT NULL DEFAULT 0 CONSTRAINT calibration_radio_model_test_spot_count_limit CHECK (test_spot_count >= 0),
    -- The count of those spots whose room the model in use found right.
    test_correct_count               INTEGER NOT NULL DEFAULT 0 CONSTRAINT calibration_radio_model_test_correct_count_limit CHECK (test_correct_count BETWEEN 0 AND test_spot_count),
    -- The count of those spots whose room the model in use before found right. NULL: there was no model before.
    test_previous_correct_count      INTEGER CONSTRAINT calibration_radio_model_test_previous_correct_count_limit CHECK (test_previous_correct_count BETWEEN 0 AND test_spot_count),
    -- ---- the choice of the floor. Three things speak for a floor, and the solver adds them with the weights here: its two
    -- ---- loudest receivers, how well this model explains each level from the best spot on that floor, and the nearest
    -- ---- calibration point. The best weights differ from house to house, so the engine learns them from the calibration
    -- ---- points. They hold for this model alone. NULL in the outcome and the three counts: the engine did not test them
    -- ---- yet.
    -- What the test decided. 'too_few': it had too few test spots. 'kept': the two loudest receivers alone are as good, and
    -- the solver uses them alone. 'better': the learned weights are better, and the solver uses them.
    floor_test_outcome               TEXT CONSTRAINT calibration_radio_model_floor_test_outcome_words CHECK (floor_test_outcome IN ('too_few', 'kept', 'better')),
    -- The count of calibration spots that the test had.
    floor_test_spot_count            INTEGER CONSTRAINT calibration_radio_model_floor_test_spot_count_limit CHECK (floor_test_spot_count >= 0),
    -- The count of those spots whose floor the two loudest receivers alone found right.
    floor_test_usual_correct_count   INTEGER CONSTRAINT calibration_radio_model_floor_test_usual_correct_count_limit CHECK (floor_test_usual_correct_count BETWEEN 0 AND floor_test_spot_count),
    -- The count of those spots whose floor the learned weights found right.
    floor_test_learned_correct_count INTEGER CONSTRAINT calibration_radio_model_floor_test_learned_correct_count_limit CHECK (floor_test_learned_correct_count BETWEEN 0 AND floor_test_spot_count),
    -- The learned weight of the floor's two loudest receivers. NULL in the three weights: the test learned none.
    strongest_receivers_weight       REAL CONSTRAINT calibration_radio_model_strongest_receivers_weight_limit CHECK (strongest_receivers_weight >= 0),
    -- The learned weight of the fit of each level to this model.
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
        CHECK ((strongest_receivers_weight IS NULL) = (radio_fit_weight IS NULL) AND (radio_fit_weight IS NULL) = (nearest_point_weight IS NULL)),
    -- Better weights are in use, so the row holds them.
    CONSTRAINT calibration_radio_model_better_floor_needs_weights CHECK (ifnull(floor_test_outcome, '') <> 'better' OR radio_fit_weight IS NOT NULL)
) STRICT;

-- ====================================================================== 11. The history
-- The tables that grow with time. The retention deletes their old rows.
--
-- The retention for the whole database. A limit with the word setting is a key of `setting`.
--
--   The rows                      Their limit                        What the engine keeps longer, and what holds it
--   ---------------------------   --------------------------------   ------------------------------------------------
--   history_rssi_report           a setting, 7 days at first         The signal of the newest 40 outings, and the signal in
--                                                                    each standstill of a robovac for 24 months.
--   history_device_location       a setting, 30 days at first        The newest location of each device, until a person
--                                                                    deletes the device. The answers in each standstill of a
--                                                                    robovac for 24 months, for the device of its address.
--   history_room_span             the limit of the locations         The newest span with a room of each device, until a
--                                                                    person deletes the device.
--   history_heard_span            a setting, 14 days at first        Nothing. CASCADE deletes its receivers.
--   identifier_address with no    a setting, 1 day at first          An address with a row in `history_heard_span`, in
--   device and no guess                                              `robovac_outing` or in `robovac_standstill`: RESTRICT.
--   identifier_address with a     the limit of the reports           The device's newest address, an address with the
--   device or a guess                                                proof 'first', 'person' or 'public', and an address
--                                                                    that a row of the line above references.
--   device not in `device_known`  the limit of the strangers         Nothing. A capture keeps its own rows.
--   device that was merged        the limit of the acts              A device that the history, a capture or a stay
--                                                                  references. The engine keeps no newest row for it.
--   guest_stay that ended         a setting                          Nothing.
--   config_act                    a setting, 365 days at first       Nothing. CASCADE deletes its changes.
--   floorplan_image that no       at once                            An image that a value in the history references.
--   floorplan references
--   capture_session that ended    a setting, 14 days at first        Nothing. CASCADE deletes each of its rows.
--   robovac_outing_track          24 months                          Nothing.
--   robovac_map_read              the newest 6 of a map              The first one since the line-up.
--   robovac_wifi_level           the newest 2000 from standstills   Nothing.
--                                 and the newest 5000 others
--   accuracy_daily_statistic      none                               Each row. It is the summary of days that the
--                                                                    history no longer has.
--
-- The engine keeps each row of `robovac_outing` and `robovac_standstill` for good. For a row that it keeps longer by its
-- time, it gives the delete the protected spans, because no foreign key can hold them. A standstill with no levels counts as
-- a standstill of its cell, and it counts in no score.
--
-- The engine deletes old rows in steps, because one device or one address can have some hundred thousand.
--
-- The engine creates a copy of the database one time each day, when the rows that the copy holds changed, and before an act
-- that can lose something. The copy holds the set-up of the house with its history, and the results of the calibration. A
-- backup of Home Assistant holds the whole file. The copy has no rows of these tables, and no other place lists them:
--   - each table of this part and each table whose name starts with `capture_`, for their size. Of
--     `history_device_location`, and of `history_room_span` the copy has the row that says where each device was last
--   - each table whose name starts with `guest_stay`, because no restore may create the name of a guest again that a person
--     deleted
-- At a restore of such a copy, the engine copies the rows of these tables from the file that it replaces, where it can read
-- that file. It also copies each receiver, room and floor that such a row references and that the copy lacks, and retires
-- it. A device whose stay runs is a guest tag again. The engine does not copy the history of a device that the copy lacks,
-- and it copies an ended stay of such a device with no device.

-- One signal level that one receiver measured for one address. The address is what the receiver heard, and
-- `identifier_address` gives its device. So a merge of two devices, and its undo, update the address rows and no row here.
--
-- The key is the address, the time and the receiver, and the table stores its rows in the order of that key. So the rows of
-- one address lie together in the order of time, and the table needs no second index. The engine collects new rows in
-- memory and creates many in one transaction, because each address has a page of its own.
--
-- How many rows the engine creates, for each address and each receiver:
--   - one row for each 10s, for the addresses of a known device. A setting holds the 10s.
--   - one row for each second, for the tag of a robovac in an outing and in a standstill on the dock. The engine computes
--     the mean, the spread and the count of a calibration point at the standstill from these rows and their
--     `advertisement_count`.
-- A capture has its own rows, in `capture_rssi_report`.
--
-- The table is the largest one, and its foreign key to the receiver has no index, because each query names the address. A
-- delete of a receiver that no row references reads the table one time, and it is rare.
CREATE TABLE history_rssi_report (
    -- The address that the receiver heard.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The time of the report.
    reported_ms           INTEGER NOT NULL,
    -- The receiver that measured the level.
    receiver_id           INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The level as the receiver measured it, with no offset. A level of 0 or of -127dBm means no level, and the engine
    -- creates no row for it.
    rssi_dbm              REAL NOT NULL CONSTRAINT history_rssi_report_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- The count of advertisements that the row represents. The level is then their median.
    advertisement_count   INTEGER NOT NULL DEFAULT 1 CONSTRAINT history_rssi_report_advertisement_count_limit CHECK (advertisement_count >= 1),
    -- ESPresense alone: the distance that the node computed. The solver uses it in place of its own. NULL: the
    -- receiver gave no distance.
    espresense_distance_m REAL CONSTRAINT history_rssi_report_espresense_distance_m_limit CHECK (espresense_distance_m >= 0),
    -- The levels of an address, in the order of time.
    PRIMARY KEY (identifier_address_id, reported_ms, receiver_id)
) STRICT, WITHOUT ROWID;

-- Where the solver placed a device at one time. The key is the device and the time, and the table stores its rows in the
-- order of that key. Each query names the device, so the table has no second index. The foreign keys to a floor, a room and
-- a receiver have none, because a delete of such a row is rare. It reads the table one time.
--
-- How many rows the engine creates. Each one is the solver's answer to at least one new level of the device, so a solve
-- with no new level creates none:
--   - one row for each 10s, for a known device. The setting of the reports holds the 10s. A change of room between two rows
--     is in `history_room_span`. For a stationary beacon, the row shows the error of the solver, and the history has no
--     span, because the device is in the room of its place.
--   - one row for each solve, for the tag of a robovac in an outing and in a standstill on the dock.
--
-- The other kinds of place are elsewhere. The place that a person gave a device is in `device`, and no solve updates it. A
-- robovac's own place is in `robovac_outing_track` and `robovac_standstill`. A capture has its own answers in
-- `capture_device_location`.
--
-- The newest row of a device says at which place it was last, and its newest span with a room says in which room
-- (`history_room_span`). The Lost and Found screen reads both, and the tracker reads the last room. The retention keeps the
-- two, however old they are, so no other table holds a last place or a last room.
--
-- A device that is away has no row: the end of its rows says when it left. The engine creates no row where the solver gave
-- no floor, no room and no place. It collects new rows in memory and creates many in one transaction, as it does for
-- `history_rssi_report`.
CREATE TABLE history_device_location (
    -- The device.
    device_id                INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The time of the solve.
    solved_ms                INTEGER NOT NULL,
    -- The floor of the place. NULL: the solver gave no floor.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of this one answer, before the solver's delay rule for a change of room. The room that each screen showed at
    -- that time is in `history_room_span` alone. NULL: the solver gave no room.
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
    -- The receiver with the strongest level at the solve. NULL: the row holds none.
    strongest_receiver_id    INTEGER REFERENCES receiver (id) ON DELETE RESTRICT,
    -- That receiver's level.
    strongest_rssi_dbm       REAL,
    -- ---- how the solver found the place. The scores of a robovac's standstills read the three columns. NULL in the
    -- ---- three columns: the device is no robovac's tag.
    -- How the solver computed the room. 'nearest_points': from the calibration points whose levels are the most alike.
    -- 'place': from the place that it computed.
    solve_method             TEXT CONSTRAINT history_device_location_solve_method_words CHECK (solve_method IN ('nearest_points', 'place')),
    -- The x of the place before a room offset moved it (`robovac_room_offset`). An offset moves no z. NULL: none moved it.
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
    CONSTRAINT history_device_location_before_offset_complete CHECK ((before_room_offset_x_m IS NULL) = (before_room_offset_y_m IS NULL)),
    -- The strongest receiver and its level stand together.
    CONSTRAINT history_device_location_strongest_receiver_complete
        CHECK ((strongest_receiver_id IS NULL) = (strongest_rssi_dbm IS NULL))
) STRICT, WITHOUT ROWID;

-- A span of time in which a device was in the house and in one room, after the solver's delay rule for a change of
-- room. The room before a change is the room of the span before it, and a device was away between the end of a span and
-- the next span that starts with an arrival.
--
-- The table answers each question about where a device was and for how long: the log of the changes, the time in each room,
-- the arrivals, the departures and the last room. A guest's stay has rows of its own (`guest_stay_room`).
--
-- The engine learns from the history, and what it learned is in its memory alone:
--   - how strongly each receiver hears a device in each room against the other receivers, and how much weaker a receiver on
--     another floor hears. At its start it reads the reports of one day, and of more days for a room with few samples.
--     Later it adds each new one.
--   - the usual ways of the house, by a query over this table.
-- A move counts where the device was 2 minutes in
-- both rooms, and the count of a day falls by a tenth with each day after it. A short span between two spans of one room is
-- a bounce: the solver mixes the two rooms up. Where no room has an outline, the usual moves also say which rooms lie
-- beside each other. Both read only what is after the time in the setting 'learning_start_ms'.
--
-- A device has one span at a time. A device and one that was merged into it can have two, because a receiver heard both. A
-- reader of the two then takes the span of the kept device, and of the other one the times in which the kept one has none.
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
    -- Why the span starts. 'arrival': the device arrived at the house. 'room_change': it was in the room of the span
    -- before. 'engine_start': the engine stood still between the span before and this one, and the device was in the house
    -- at the engine's stop and again at its first solves. The time between the two is no departure, and it counts for no
    -- room. The upgrade gives this word to the last room of a device whose arrival the old file does not hold.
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

-- A span of time in which the house heard one address, by whichever receiver. A new span starts when no receiver heard the
-- address for more than 300s. The receivers of a span are its rows of `history_heard_span_receiver`. The search for the
-- addresses that were present in a time reads both. The engine creates the rows only while a person has this recorder
-- switched on, which is a setting. It is off at first.
CREATE TABLE history_heard_span (
    -- The address. Its span refuses the delete of the address.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The time of the first advertisement in the span.
    start_ms              INTEGER NOT NULL,
    -- The time of the last advertisement in the span.
    end_ms                INTEGER NOT NULL,
    -- The strongest level in the span, at whichever receiver. NULL: no advertisement in the span had a level.
    strongest_rssi_dbm    REAL CONSTRAINT history_heard_span_strongest_rssi_dbm_limit CHECK (strongest_rssi_dbm > -127 AND strongest_rssi_dbm <= 20),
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

-- A receiver that heard the address in a span. The search shows the receivers of each address that it finds.
CREATE TABLE history_heard_span_receiver (
    -- The address of the span.
    identifier_address_id INTEGER NOT NULL,
    -- The start of the span.
    start_ms              INTEGER NOT NULL,
    -- The receiver.
    receiver_id           INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A receiver is in a span one time.
    PRIMARY KEY (identifier_address_id, start_ms, receiver_id),
    -- The row is a part of its span.
    FOREIGN KEY (identifier_address_id, start_ms) REFERENCES history_heard_span (identifier_address_id, start_ms) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- ====================================================================== 12. The captures

-- A capture that a person started: a recording of the house for a later replay of the solver. It holds the devices that
-- a person picked, or each known device.
--
-- Each of its rows belongs to the capture: the devices, their addresses, the reports, the solver's answers and a person's
-- statements. So the retention of the history, a delete and a merge of two devices change no recording, and the history
-- keeps its usual rows while a capture runs. A delete deletes the whole capture: when a person deletes it, or when it ended
-- more days ago than a setting says, 14 at first. The rows hold where persons were, so the engine keeps none of them alone.
CREATE TABLE capture_session (
    -- The key of the row.
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the capture. NULL: none.
    name                          TEXT CONSTRAINT capture_session_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- ---- the span
    -- The time of the start.
    start_ms                      INTEGER NOT NULL,
    -- The time of the end. NULL: the capture runs.
    end_ms                        INTEGER,
    -- Why the capture ended. 'person': a person ended it. 'planned_end': its planned time was over. 'size_limit':
    -- its count of rows in `capture_rssi_report` reached the limit, which is a setting. 'captures_deleted': a person
    -- deleted the captures while it ran. 'engine_stop': the engine's own stop ended it. 'engine_restart':
    -- the engine stopped with no end, and it ended the capture at its next start. NULL: the capture runs.
    end_reason                    TEXT CONSTRAINT capture_session_end_reason_words CHECK (end_reason IN ('person', 'planned_end', 'size_limit', 'engine_restart', 'captures_deleted', 'engine_stop')),
    -- The count of records of a device that the recorder discarded, because a solve had more devices than its limit.
    discarded_device_record_count INTEGER NOT NULL DEFAULT 0 CONSTRAINT capture_session_discarded_device_record_count_limit CHECK (discarded_device_record_count >= 0),
    -- ---- what a replay needs
    -- Which devices the capture holds. 'picked': the ones that a person picked for it. 'known': each known device.
    device_selection              TEXT NOT NULL CONSTRAINT capture_session_device_selection_words CHECK (device_selection IN ('picked', 'known')),
    -- The engine's version.
    engine_version                TEXT NOT NULL CONSTRAINT capture_session_engine_version_limit CHECK (length(engine_version) BETWEEN 1 AND 40),
    -- The house that the engine served: 'live' is the person's own house, and 'sample' is the sample house with invented
    -- signals. A replay must not take a sample for a real house.
    data_mode                     TEXT NOT NULL CONSTRAINT capture_session_data_mode_words CHECK (data_mode IN ('live', 'sample')),
    -- The version of the form of `solver_input`, by the solver's own count.
    solver_input_version          INTEGER NOT NULL,
    -- Each input of the solver at the start, except the signals: each setting that it reads, the time between two solves,
    -- the count of solves that a change of room needs, the calibration points, and the house as the solver sees it: each
    -- receiver's place, room, floor and signal offsets, each room's center, the floors' volumes, the building elements and
    -- the lines of the receivers. The calibration points are whole where the person asked for them at the start. Where not,
    -- the value has a digest of them, so that a replay says when the points of the house are others now. A person can
    -- change the house after the capture, so a replay reads this value whole. The form belongs to the solver's version, and
    -- no query reads inside.
    solver_input                  TEXT NOT NULL CHECK (json_valid(solver_input)),
    created_ms                    INTEGER NOT NULL,
    created_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                    INTEGER NOT NULL,
    updated_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A capture that ended says why, and a running one has no reason.
    CONSTRAINT capture_session_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No capture ends before its start.
    CONSTRAINT capture_session_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;
-- One capture runs at most. After a stop of the engine, the engine ends the open capture as 'engine_restart'
-- before a new one starts.
CREATE UNIQUE INDEX capture_session_one_running ON capture_session ((end_ms IS NULL)) WHERE end_ms IS NULL;

-- A device as a capture recorded it.
CREATE TABLE capture_device (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The capture.
    capture_session_id INTEGER NOT NULL REFERENCES capture_session (id) ON DELETE CASCADE,
    -- The device in the house. A merge changes nothing here: the device of the row then references the kept one. NULL: the
    -- device was deleted, and the capture keeps its recording.
    device_id          INTEGER REFERENCES device (id) ON DELETE SET NULL,
    -- The name of the device at the start of the capture, as `device.name` or the device itself gave it. It is never the
    -- name of a guest, because a capture outlives the stay. NULL: it had none.
    device_name        TEXT CONSTRAINT capture_device_device_name_limit CHECK (length(device_name) BETWEEN 1 AND 248),
    -- The solver's inner state for the device after its first solve in the capture, which a replay starts from. NULL:
    -- the capture has no solve for the device.
    solver_state       TEXT CHECK (solver_state IS NULL OR json_valid(solver_state)),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a person's statement: its device is a device of its capture.
    UNIQUE (id, capture_session_id)
) STRICT;
-- The devices of a capture, and the captures of a device, for the delete of the device.
CREATE INDEX capture_device_by_session ON capture_device (capture_session_id);
-- The captures of a device, for its delete.
CREATE INDEX capture_device_by_device ON capture_device (device_id) WHERE device_id IS NOT NULL;

-- An address that was a device's address in a capture, by a proof or by a guess. The solver uses the highest level over the
-- addresses that a device has at a solve, so a replay needs each one with its time. A later guess or merge updates the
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

-- One signal level that one receiver measured for an address of a device in a capture. The engine creates a row for each
-- report, and not one for each 10s as in `history_rssi_report`, because a replay runs each step of the solver again.
CREATE TABLE capture_rssi_report (
    -- The address that the receiver heard.
    capture_device_address_id INTEGER NOT NULL REFERENCES capture_device_address (id) ON DELETE CASCADE,
    -- The time of the report.
    reported_ms               INTEGER NOT NULL,
    -- The receiver that measured the level.
    receiver_id               INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The level as the receiver measured it, with no offset. A level of 0 or of -127dBm means no level, and the engine
    -- creates no row for it.
    rssi_dbm                  REAL NOT NULL CONSTRAINT capture_rssi_report_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- ESPresense alone: the distance that the node computed. NULL: the receiver gave no distance.
    espresense_distance_m     REAL CONSTRAINT capture_rssi_report_espresense_distance_m_limit CHECK (espresense_distance_m >= 0),
    -- The levels of an address in a capture, in the order of time.
    PRIMARY KEY (capture_device_address_id, reported_ms, receiver_id)
) STRICT, WITHOUT ROWID;

-- The solver's answer for a device at one solve of a capture. Each solve has a row for each device of the capture that
-- the engine heard, also with no new level, because a replay solves at the same times. The answer is the solver's own,
-- also for a stationary beacon.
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

-- A change of the solver's inputs during a capture, such as a setting or the place of a receiver. A replay applies it
-- at its time. One row holds each part that changed at that time. A row can hold the text of a whole house, so the table
-- keeps its rowid.
CREATE TABLE capture_input_change (
    -- The capture.
    capture_session_id   INTEGER NOT NULL REFERENCES capture_session (id) ON DELETE CASCADE,
    -- The time of the change.
    changed_ms           INTEGER NOT NULL,
    -- The parts of `capture_session.solver_input` that changed, each with its whole new value, in the same form.
    changed_solver_input TEXT NOT NULL CHECK (json_valid(changed_solver_input)),
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The changes in a capture, in the order of time.
    PRIMARY KEY (capture_session_id, changed_ms)
) STRICT;

-- A statement of a person during a capture: this device, or each device of the capture, was in this room in this
-- span, at this place if the person gave one. A new statement ends each span that is open. A replay scores the
-- solver's answers against the spans.
CREATE TABLE capture_statement (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The capture.
    capture_session_id INTEGER NOT NULL REFERENCES capture_session (id) ON DELETE CASCADE,
    -- The device of the capture that the statement is for. A statement for several devices is a row for each one. NULL:
    -- each device of the capture.
    capture_device_id  INTEGER,
    -- The time from which the statement holds.
    start_ms           INTEGER NOT NULL,
    -- The time at which the person ended the statement or created another one. NULL: the statement holds until the end of
    -- the capture.
    end_ms             INTEGER,
    -- The room that the device was in.
    room_id            INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house that the person gave. NULL in the x, the y and the z: the person gave a room alone.
    x_m                REAL,
    -- The y of that place.
    y_m                REAL,
    -- The z of that place.
    z_m                REAL,
    -- 1: the person gave no height, and the engine took the one that the house has for a carried device.
    z_is_provisional   INTEGER NOT NULL DEFAULT 0 CHECK (z_is_provisional IN (0, 1)),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the capture too, so a statement names a device of its own capture.
    FOREIGN KEY (capture_device_id, capture_session_id) REFERENCES capture_device (id, capture_session_id) ON DELETE CASCADE,
    -- A place has all three numbers, or the person gave a room alone.
    CONSTRAINT capture_statement_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL)),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT capture_statement_provisional_needs_z CHECK (z_is_provisional = 0 OR z_m IS NOT NULL),
    -- No statement ends before its start.
    CONSTRAINT capture_statement_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;
-- The spans of a capture in the order of time, and the spans of a device of the capture.
CREATE INDEX capture_statement_by_session ON capture_statement (capture_session_id, start_ms);
-- The spans of one device in a capture.
CREATE INDEX capture_statement_by_device ON capture_statement (capture_device_id, capture_session_id) WHERE capture_device_id IS NOT NULL;

-- ====================================================================== 13. The accuracy

-- The long-term statistic of the accuracy: how often the solver gave the right floor and the right room on one day, against
-- places that are known. The history gives the same numbers for the days that it still has, and each other question, such as
-- which two rooms the solver mixes up. The retention deletes the history, so the engine creates one row here for each day
-- and each type of known place. It deletes none of them. Home Assistant splits its data in the same way: states for some
-- days, and long-term statistics for good.
CREATE TABLE accuracy_daily_statistic (
    -- The day: the time of its start, at midnight in Home Assistant's time zone.
    day_start_ms        INTEGER NOT NULL,
    -- How the engine knows the places. 'dock': a robovac is on its dock. 'clean': a robovac stands still in a clean. The
    -- standstill holds the place, and `history_device_location` holds the solver's answer. 'spot': the calibration points of
    -- a person, each held out one time in the day's own test. No other row holds the answers of that test. The test that a
    -- person starts on the Calibration page has rows of its own (`calibration_accuracy_test_point`).
    known_place_type    TEXT NOT NULL CONSTRAINT accuracy_daily_statistic_known_place_type_words CHECK (known_place_type IN ('dock', 'clean', 'spot')),
    -- The count of checks: one solver's answer against one known place.
    check_count         INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_check_count_limit CHECK (check_count >= 1),
    -- The count of checks with the right floor.
    correct_floor_count INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_correct_floor_count_limit CHECK (correct_floor_count >= 0),
    -- The count of checks at a place inside a room with an outline.
    room_check_count    INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_room_check_count_limit CHECK (room_check_count >= 0),
    -- The count of those checks with the right room.
    correct_room_count  INTEGER NOT NULL CONSTRAINT accuracy_daily_statistic_correct_room_count_limit CHECK (correct_room_count >= 0),
    -- The median distance in three dimensions between the solver's place and the known place. NULL: no check gave a
    -- distance.
    median_error_m      REAL CONSTRAINT accuracy_daily_statistic_median_error_m_limit CHECK (median_error_m >= 0),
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

-- What a person answered to a finding: a thing in the calibration or in the drawn house that does not fit what a robovac
-- or the receivers measured.
--
-- The list `What the robovac found` shows the findings, and the Cleanup card shows the ones about a receiver and
-- about a calibration point. The engine computes the findings again from the outings, the standstills and the house, and it
-- hides each one with an answer here. A finding is the same one when its type and its things are the same, and its place is
-- at most 1m away. This table holds each such answer, and no other table does.
CREATE TABLE accuracy_finding_answer (
    -- The key of the row.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the engine found:
    --   'receiver_weak': a receiver hears far less than its distance lets expect. 'receiver_weak_side': on one side alone.
    --   'receiver_silent': a receiver hears nothing near its place. 'receiver_few_packets': it hears few of the packets.
    --   'receiver_misplaced': the levels of a receiver fit another place better. 'receiver_changed': they changed at a date.
    --   'point_contradicted': the robovac measured other levels at the place of a calibration point.
    --   'floor_without_room': the robovac drives where no room is. 'floor_past_room': it drives just past a room's edge.
    --   'points_in_other_room': calibration points say another room than the one that is drawn at their place.
    --   'doorway': the robovac goes from one room to the other at one place. 'open_edge': it does so along a long line.
    --   'unused_door': the robovac cleans both rooms of a door and never goes through it.
    finding_type         TEXT NOT NULL CONSTRAINT accuracy_finding_answer_finding_type_words CHECK (finding_type IN ('receiver_weak', 'receiver_weak_side', 'receiver_silent',
                                                                                                                'receiver_few_packets', 'receiver_misplaced', 'receiver_changed',
                                                                                                                'point_contradicted', 'floor_without_room', 'floor_past_room',
                                                                                                                'points_in_other_room', 'doorway', 'open_edge', 'unused_door')),
    -- ---- the things of the finding
    -- The receiver. NULL: the finding is about none.
    receiver_id          INTEGER REFERENCES receiver (id) ON DELETE CASCADE,
    -- The calibration point. NULL: the finding is about none, or about several.
    calibration_point_id INTEGER REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The count of spots at which the robovac contradicted the point at the time of the answer. The card shows the point
    -- again only at a higher count. NULL: the finding is about no single point.
    contradiction_count  INTEGER CONSTRAINT accuracy_finding_answer_contradiction_count_limit CHECK (contradiction_count >= 1),
    -- The first room. For calibration points, the room that they say. NULL: the finding is about no two rooms.
    room_id              INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The second room. For calibration points, the room that is drawn. Of two rooms with a way between them, it is the one
    -- with the larger `id`. NULL: the finding is about no two rooms.
    other_room_id        INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The door that the robovac never uses. NULL: the finding is about none.
    building_element_id  INTEGER REFERENCES building_element (id) ON DELETE CASCADE,
    -- The floor of the place. NULL: the finding has no place of its own.
    floor_id             INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house. NULL in the x, the y and the z: the finding has no place of its own.
    x_m                  REAL,
    -- The y of the place in the house.
    y_m                  REAL,
    -- The z of the place in the house, on the surface on which the robovac drives.
    z_m                  REAL,
    -- ---- the answer
    -- 'ignore': the list never shows the finding again. 'later': the list shows it again after 7 days. 'right': the receiver
    -- or the point is right as it is, and the card shows it no more. The others answer the question about a way between two
    -- rooms: a door that is open or closed there, no wall, two rooms that are one, or a wall. 'merge', two rooms that are
    -- one, merges nothing by itself: the screen sends the person to the merge of the two rooms.
    answer               TEXT NOT NULL CONSTRAINT accuracy_finding_answer_answer_words CHECK (answer IN ('ignore', 'later', 'right', 'door_open', 'door_closed', 'open_edge', 'merge', 'built_wall')),
    -- The time of the answer.
    answered_ms          INTEGER NOT NULL,
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A finding about a receiver names it, and no other finding does.
    CONSTRAINT accuracy_finding_answer_references_its_receiver CHECK ((finding_type LIKE 'receiver@_%' ESCAPE '@') = (receiver_id IS NOT NULL)),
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
    -- A person can ignore each finding or answer later. 'right' answers the findings about a receiver or a point. The other
    -- answers are about the way between two rooms.
    CONSTRAINT accuracy_finding_answer_fits_the_question
        CHECK (answer IN ('ignore', 'later') OR (answer = 'right') = (finding_type IN ('receiver_misplaced', 'receiver_changed', 'point_contradicted'))
               AND (answer = 'right' OR finding_type IN ('doorway', 'open_edge', 'unused_door')))
) STRICT;
-- The answers about a receiver and about a calibration point, for the delete of the thing.
CREATE INDEX accuracy_finding_answer_by_receiver ON accuracy_finding_answer (receiver_id) WHERE receiver_id IS NOT NULL;
-- The answers about a calibration point, for the delete of the point.
CREATE INDEX accuracy_finding_answer_by_point ON accuracy_finding_answer (calibration_point_id) WHERE calibration_point_id IS NOT NULL;

-- ====================================================================== 14. The subzones

-- A subzone: a part of a room or of a floor, such as a desk or the upper one of two beds, with a rule for when a device is
-- in it. It is a volume, and the engine tests the place of a device against its outline, its bottom and its top. The
-- outline is the subzone's corners in `subzone_corner`. The room of the subzone is the room that holds the middle of its
-- outline, as the room of an entity is the one that holds its place.
CREATE TABLE subzone (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the subzone is on.
    floor_id           INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name that a person gave the subzone.
    name               TEXT NOT NULL CONSTRAINT subzone_name_limit CHECK (length(name) BETWEEN 1 AND 40),
    -- ---- the bottom and the top
    -- The z of the bottom. NULL: the surface of the floor there.
    bottom_z_m         REAL CONSTRAINT subzone_bottom_z_m_limit CHECK (bottom_z_m BETWEEN -50 AND 600),
    -- The z of the top. NULL: the ceiling there.
    top_z_m            REAL CONSTRAINT subzone_top_z_m_limit CHECK (top_z_m BETWEEN -50 AND 600),
    -- ---- the rule for a device in the subzone
    -- How far inside the outline a device must be to enter.
    enter_margin_m     REAL NOT NULL DEFAULT 0.1 CONSTRAINT subzone_enter_margin_m_limit CHECK (enter_margin_m BETWEEN 0 AND 3),
    -- How far outside the outline a device must be to leave.
    leave_margin_m     REAL NOT NULL DEFAULT 0.3 CONSTRAINT subzone_leave_margin_m_limit CHECK (leave_margin_m BETWEEN 0 AND 3),
    -- How long a device must be inside before it counts as in the subzone, and outside before it no longer does.
    dwell_s            REAL NOT NULL DEFAULT 5 CONSTRAINT subzone_dwell_s_limit CHECK (dwell_s BETWEEN 0 AND 600),
    -- A presence sensor of the subzone, of the domain 'binary_sensor'. While it is on, a device in the subzone's room is in
    -- the subzone. A sensor on a subzone outside each room has no effect. NULL: no sensor.
    sensor_id          INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- ---- the furniture
    -- The piece of furniture that the subzone belongs to, such as the desk. NULL: none, or the piece was deleted.
    furniture_piece_id INTEGER REFERENCES furniture_piece (id) ON DELETE SET NULL,
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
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
    -- The position of the corner in the order round the outline, from 0.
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

-- One stay of one guest in the house, with one guest tag. Its report is a query of its own rows of `guest_stay_room` and
-- `guest_stay_notification`, while it runs and after its end.
CREATE TABLE guest_stay (
    -- The key of the row.
    id                              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The guest tag's device. NULL: the stay ended, and the device was deleted.
    device_id                       INTEGER REFERENCES device (id) ON DELETE SET NULL,
    -- The name of the guest.
    name                            TEXT NOT NULL CONSTRAINT guest_stay_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- 1: the guest counts as someone at home, as a house-sitter does for the vacation mode.
    counts_as_home                  INTEGER NOT NULL DEFAULT 0 CHECK (counts_as_home IN (0, 1)),
    -- ---- the span
    -- The time of the stay's start.
    start_ms                        INTEGER NOT NULL,
    -- The time at which the stay ends by its plan. NULL: the stay has no planned end.
    planned_end_ms                  INTEGER,
    -- The time of the stay's end. NULL: the stay runs.
    end_ms                          INTEGER,
    -- Why the stay ended. 'person': a person ended it. 'planned_end': the engine ended it at its planned end. 'stale': the
    -- engine did not hear the guest's tag for 7 days, and ended the stay. NULL: the stay runs.
    end_reason                      TEXT CONSTRAINT guest_stay_end_reason_words CHECK (end_reason IN ('person', 'planned_end', 'stale')),
    -- ---- the notifications of the stay. While the stay runs, they replace the ones of `device_notification_rule`, which is
    -- ---- quiet. The stay always sends one when the guest enters a room that is off limits, and for its own end.
    -- 1: the engine sends a notification when the guest arrives.
    notifies_on_arrival             INTEGER NOT NULL DEFAULT 1 CHECK (notifies_on_arrival IN (0, 1)),
    -- 1: the engine sends a notification when the guest leaves.
    notifies_on_departure           INTEGER NOT NULL DEFAULT 1 CHECK (notifies_on_departure IN (0, 1)),
    -- 1: the bridge also shows each notification in Home Assistant itself, as a persistent notification.
    sends_persistent_notification   INTEGER NOT NULL DEFAULT 1 CHECK (sends_persistent_notification IN (0, 1)),
    -- The action of Home Assistant that sends each notification, by its name, such as `notify.mobile_app_phone`. The engine
    -- gives the name to the bridge with each one. NULL: none.
    home_assistant_notify_action    TEXT CONSTRAINT guest_stay_home_assistant_notify_action_limit CHECK (length(home_assistant_notify_action) >= 1),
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

-- One time of the guest in one room. The rows of a stay are its whole report: the arrivals, the departures, each time out
-- and back, and the time in each room are queries of them. The engine creates a row together with the row of
-- `history_room_span` of the tag's device. Each row belongs to the stay, as in a capture. So the report needs neither the
-- history nor the tag, and a merge or a delete of the device changes nothing in it.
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
    -- Why the row starts, by the words of `history_room_span`. 'end_known_alone': an old store held one time alone of a
    -- visit to a room that is off limits. The row is the half minute before that time, which gave the notification.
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

-- What is known of an old stay as sums alone: PadSpan once counted the visits and the minutes, and stored no start and no
-- end. So they cannot be rows of `guest_stay_room`. A report adds them to those rows. The delete of a stay deletes its rows
-- here. No new stay gets such a row. So a later version of the schema drops the two tables, when the retention has deleted
-- the last such stay.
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
    -- One time for each room of a stay.
    PRIMARY KEY (guest_stay_id, room_id)
) STRICT, WITHOUT ROWID;

-- A room that is off limits for the guest of a stay now. A person can change the list while the stay runs. What the guest
-- did is no part of it: that is a notification of the type 'off_limits_room', which the engine keeps when a person deletes
-- the room from the list.
CREATE TABLE guest_stay_off_limits_room (
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The room.
    room_id       INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A room is off limits for a stay one time.
    PRIMARY KEY (guest_stay_id, room_id)
) STRICT, WITHOUT ROWID;

-- A notification that the engine asked the bridge to send, about one time of the guest in a room. The engine creates the
-- row when it asks. The message that the engine ended a stay by itself is no row here: `guest_stay` holds that end with its
-- reason.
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
    -- One time in a room gives one notification of each type.
    PRIMARY KEY (guest_stay_room_id, notification_type)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 16. The presence automations

-- A presence automation: an action on a Home Assistant entity that an arrival or a departure of a device starts. It is
-- PadSpan's own, and it is not in Home Assistant's list of automations. The engine runs it with no person present, so the
-- lists of the action and of the entity's domain are a security rule. No automation is deleted with no word: it refuses
-- the delete of its device.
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
    -- Home Assistant cannot turn a scene off.
    CONSTRAINT presence_automation_scene_turns_on_alone CHECK (entity_domain <> 'scene' OR entity_action = 'turn_on'),
    -- It holds the domain too, so an automation switches no other type of entity.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 17. The furniture, and what the viewer shows
-- The viewer draws the floors, the rooms, the building elements and each other thing from the places that the solver and the
-- rules read too. The tables here hold the furniture, the form of each thing that has one, and what the director follows.

-- A furniture library that a person imported from a file. Nothing but an import updates the row, so `updated_ms` is the time
-- of the last import.
CREATE TABLE furniture_model_library (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the library. A new import of a library with this name updates this row and its models.
    name       TEXT NOT NULL UNIQUE CONSTRAINT furniture_model_library_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- One model of such a library. A new import finds the row by the model's own id and updates it, so each piece keeps its
-- model.
CREATE TABLE furniture_model (
    -- The key of the row.
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The library.
    furniture_model_library_id INTEGER NOT NULL REFERENCES furniture_model_library (id) ON DELETE RESTRICT,
    -- The model's own id in the library's file.
    library_model_id           TEXT NOT NULL CONSTRAINT furniture_model_library_model_id_limit CHECK (length(library_model_id) >= 1),
    -- The name of the model.
    name                       TEXT NOT NULL CONSTRAINT furniture_model_name_limit CHECK (length(name) BETWEEN 1 AND 200),
    -- The category, by the library's word. NULL: the file gives none.
    category                   TEXT CONSTRAINT furniture_model_category_limit CHECK (length(category) >= 1),
    -- The maker of the model. NULL: the file gives none.
    maker                      TEXT CONSTRAINT furniture_model_maker_limit CHECK (length(maker) BETWEEN 1 AND 200),
    -- The license, whole, because a part of a license is another license. NULL: the file gives none.
    license                    TEXT CONSTRAINT furniture_model_license_limit CHECK (length(license) >= 1),
    -- The real width of the thing.
    width_m                    REAL NOT NULL CONSTRAINT furniture_model_width_m_limit CHECK (width_m > 0),
    -- The real depth of the thing.
    depth_m                    REAL NOT NULL CONSTRAINT furniture_model_depth_m_limit CHECK (depth_m > 0),
    -- The real height of the thing.
    height_m                   REAL NOT NULL CONSTRAINT furniture_model_height_m_limit CHECK (height_m > 0),
    -- The time of the import that no longer had the model, while a piece still shows it. NULL: the library has it.
    retired_ms                 INTEGER,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A library names each model one time.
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

-- One file of such a model. The bytes lie beside the database, each file one time under its hash, also where several models
-- use it. The files of a model name each other by their paths in the library, so the client asks for a path and gets the
-- file with that hash. A new import deletes the rows of a model and creates new ones. The engine deletes a file that no row
-- references.
CREATE TABLE furniture_model_file (
    -- The model.
    furniture_model_id INTEGER NOT NULL REFERENCES furniture_model (id) ON DELETE CASCADE,
    -- The path of the file in the library, as the other files of the model name it.
    file_path          TEXT NOT NULL CONSTRAINT furniture_model_file_file_path_limit CHECK (length(file_path) >= 1),
    -- What the file is: the form of the model, a list of its materials, the picture of a material, or the picture of the
    -- model for the list.
    file_type          TEXT NOT NULL CONSTRAINT furniture_model_file_file_type_words CHECK (file_type IN ('form', 'materials', 'material_picture', 'list_picture')),
    -- The hash of the file, which is its name beside the database.
    file_sha256        TEXT NOT NULL CONSTRAINT furniture_model_file_file_sha256_form CHECK (length(file_sha256) = 64 AND file_sha256 NOT GLOB '*[^0-9a-f]*'),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One file can serve a model in two ways.
    PRIMARY KEY (furniture_model_id, file_path, file_type)
) STRICT, WITHOUT ROWID;
-- A model has one form, and one picture in the list.
CREATE UNIQUE INDEX furniture_model_file_one_each ON furniture_model_file (furniture_model_id, file_type) WHERE file_type IN ('form', 'list_picture');

-- A piece of furniture, a set of stairs or a model that stands in the house. Its form is its row of
-- `viewer_recipe`.
CREATE TABLE furniture_piece (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the piece. NULL: none.
    name                    TEXT CONSTRAINT furniture_piece_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- How the piece was created. 'build': in the editor. 'photo': from a photo. 'shared_library': from the shared library.
    -- 'import': from a file, also one of a furniture library.
    creation_method         TEXT NOT NULL CONSTRAINT furniture_piece_creation_method_words CHECK (creation_method IN ('build', 'photo', 'shared_library', 'import')),
    -- ---- the place in the house
    -- The floor that the piece stands on.
    placed_floor_id         INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    placed_x_m              REAL NOT NULL,
    -- The y of the place in the house.
    placed_y_m              REAL NOT NULL,
    -- The z of the place in the house, at the bottom of the piece.
    placed_z_m              REAL NOT NULL CONSTRAINT furniture_piece_placed_z_m_limit CHECK (placed_z_m BETWEEN -100 AND 600),
    -- The rotation of the piece.
    placed_rotation_degrees REAL NOT NULL DEFAULT 0,
    -- A set of stairs alone: the floor that it goes to. Where a person picked none, the engine takes the next floor up.
    -- NULL: the piece is no set of stairs, or the stairs go to no floor of the house and have a height of their own.
    stair_to_floor_id       INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- ---- the real thing that the piece shows
    -- The entity whose state the piece shows, such as a lamp that glows. The entity is then where the piece is, on each
    -- screen and for each rule: the engine clears the place of the entity itself and deletes its recipe. Where several
    -- pieces show one entity, such as three lamps on one switch, the entity is at each of them. NULL: the piece shows no
    -- entity.
    entity_id               INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- Stairs lead to another floor than the one on which they stand.
    CONSTRAINT furniture_piece_stair_goes_to_another_floor CHECK (stair_to_floor_id IS NULL OR stair_to_floor_id <> placed_floor_id)
) STRICT;

-- The form of a thing: what the builder of the client draws. A recipe has exactly one owner. The delete of a piece
-- deletes its recipe. A recipe refuses the delete of a device, a receiver or an entity, because a person chose that form.
--
-- A piece in the house and a piece that a room scan saw have one recipe each, and the engine creates the
-- two rows in one transaction. A device, a receiver and an entity have a recipe only where a person chose a form for it. A
-- person's figure is another thing, and it is in `person_figure`.
CREATE TABLE viewer_recipe (
    -- The key of the row.
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ---- the owner: exactly one of the five. NULL in each other one of them.
    -- The piece of furniture that the recipe is the form of.
    furniture_piece_id           INTEGER UNIQUE REFERENCES furniture_piece (id) ON DELETE CASCADE,
    -- The device that the recipe is the form of.
    device_id                    INTEGER UNIQUE REFERENCES device (id) ON DELETE RESTRICT,
    -- The receiver that the recipe is the form of.
    receiver_id                  INTEGER UNIQUE REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The entity that the recipe is the form of. An entity that a piece shows has none.
    entity_id                    INTEGER UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- The piece from the file of a room scan that the recipe is the form of: the scan's floorplan.
    file_floorplan_id            INTEGER,
    -- The number of that piece in the file.
    file_piece_number            INTEGER,
    -- ---- the shared library
    -- The item of the shared library that the recipe was created from. NULL: from no library.
    shared_library_item_id       TEXT CONSTRAINT viewer_recipe_shared_library_item_id_limit CHECK (length(shared_library_item_id) >= 1),
    -- The id under which this house sent the recipe to the shared library. The bridge keeps the owner token and a share that
    -- waits under it, because it keeps them over a factory reset. NULL: not sent, or a person withdrew it.
    shared_library_submission_id TEXT UNIQUE CONSTRAINT viewer_recipe_shared_library_submission_id_limit CHECK (length(shared_library_submission_id) >= 1),
    -- ---- the form
    -- The type of thing, by the builder's word, such as `stairs`. The engine keeps a type that a version of the client does
    -- not know, and the client draws it as a box. So the list is open.
    recipe_type                  TEXT NOT NULL CONSTRAINT viewer_recipe_recipe_type_limit CHECK (length(recipe_type) BETWEEN 1 AND 40),
    -- The width of the thing.
    width_m                      REAL NOT NULL CONSTRAINT viewer_recipe_width_m_limit CHECK (width_m > 0),
    -- The depth of the thing.
    depth_m                      REAL NOT NULL CONSTRAINT viewer_recipe_depth_m_limit CHECK (depth_m > 0),
    -- The height of the thing. NULL: a set of stairs that goes to a floor of the house. Its height is the gap from its
    -- bottom to that floor, and the engine computes it.
    height_m                     REAL CONSTRAINT viewer_recipe_height_m_limit CHECK (height_m > 0),
    -- 1: nobody gave the height, such as for a piece that a room scan saw, and the import took the usual one.
    height_is_provisional        INTEGER NOT NULL DEFAULT 0 CHECK (height_is_provisional IN (0, 1)),
    -- A model alone: the model of an imported furniture library. NULL: the recipe is no model.
    furniture_model_id           INTEGER REFERENCES furniture_model (id) ON DELETE RESTRICT,
    -- What the client's builder draws the type from: a flat object of 40 values at most, such as the shape, the style and
    -- the railing of a set of stairs. The engine checks the form and the words at the save, and no later step reads a value.
    -- NULL: the type has none, or each has its default.
    parameters                   TEXT CHECK (parameters IS NULL OR json_valid(parameters)),
    -- The sheet that describes the piece to a person: 40 plain fields at most, which a person typed or an AI read from a
    -- photo. A share takes it to the shared library. No picture is drawn from it. NULL: nobody described the piece.
    details                      TEXT CHECK (details IS NULL OR json_valid(details)),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A piece of a room scan has one recipe.
    UNIQUE (file_floorplan_id, file_piece_number),
    -- The recipe is a part of its piece in the file.
    FOREIGN KEY (file_floorplan_id, file_piece_number) REFERENCES floorplan_file_piece (floorplan_id, file_piece_number) ON DELETE CASCADE,
    -- A piece of a room scan has a key of two columns.
    CONSTRAINT viewer_recipe_file_piece_complete CHECK ((file_floorplan_id IS NULL) = (file_piece_number IS NULL)),
    -- Each thing has a height. Stairs in the house alone have none, because they reach to the floor to which they lead.
    CONSTRAINT viewer_recipe_height_or_stairs CHECK (height_m IS NOT NULL OR (recipe_type = 'stairs' AND furniture_piece_id IS NOT NULL)),
    -- A mark for a usual height needs the height.
    CONSTRAINT viewer_recipe_provisional_needs_height CHECK (height_is_provisional = 0 OR height_m IS NOT NULL),
    -- A recipe is the form of exactly one thing.
    CONSTRAINT viewer_recipe_has_one_owner
        CHECK ((furniture_piece_id IS NOT NULL) + (device_id IS NOT NULL) + (receiver_id IS NOT NULL)
               + (entity_id IS NOT NULL) + (file_floorplan_id IS NOT NULL) = 1)
) STRICT;

-- One color of a recipe. The builder of the type owns the meaning of each position. A color with no row is the builder's
-- default.
CREATE TABLE viewer_recipe_color (
    -- The recipe.
    viewer_recipe_id INTEGER NOT NULL REFERENCES viewer_recipe (id) ON DELETE CASCADE,
    -- The position of the color in the order that the builder reads, from 0.
    color_position   INTEGER NOT NULL CONSTRAINT viewer_recipe_color_color_position_limit CHECK (color_position BETWEEN 0 AND 5),
    -- The color.
    color            TEXT NOT NULL CONSTRAINT viewer_recipe_color_color_form CHECK (color GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A recipe has one color at each position.
    PRIMARY KEY (viewer_recipe_id, color_position)
) STRICT, WITHOUT ROWID;

-- A person or a device to which the director moves the camera when it enters a room or arrives at the house. A subject with
-- no row in `viewer_director_subject_room`: each room.
CREATE TABLE viewer_director_subject (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The position of the subject in the list that a person ordered.
    list_position INTEGER NOT NULL,
    -- The person that the camera follows. NULL: the subject is a device.
    person_id     INTEGER UNIQUE REFERENCES person (id) ON DELETE RESTRICT,
    -- The device that the camera follows. NULL: the subject is a person.
    device_id     INTEGER UNIQUE REFERENCES device (id) ON DELETE RESTRICT,
    -- 'room_change': the camera moves to the subject when it enters a room. 'arrival': when it arrives at the house. A
    -- subject for its arrival has no list of rooms.
    trigger_event TEXT NOT NULL DEFAULT 'room_change' CONSTRAINT viewer_director_subject_trigger_event_words CHECK (trigger_event IN ('room_change', 'arrival')),
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A subject is a person or a device.
    CONSTRAINT viewer_director_subject_references_one_thing CHECK ((person_id IS NULL) <> (device_id IS NULL))
) STRICT;

-- A room in which the camera moves to a subject. A retired room is still in the list and matches nothing, so the camera
-- never starts to follow the subject in each room.
CREATE TABLE viewer_director_subject_room (
    -- The subject.
    viewer_director_subject_id INTEGER NOT NULL REFERENCES viewer_director_subject (id) ON DELETE CASCADE,
    -- A room in which the camera moves to the subject.
    room_id                    INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A room is in the list of a subject one time.
    PRIMARY KEY (viewer_director_subject_id, room_id)
) STRICT, WITHOUT ROWID;

-- An entity to whose alarm the director moves the camera, such as a doorbell or a flood sensor. The house has 12 at most.
CREATE TABLE viewer_director_alarm (
    -- The entity whose alarm the director shows, of the domain 'event', 'binary_sensor' or 'alarm_control_panel'.
    entity_id     INTEGER PRIMARY KEY REFERENCES entity (id) ON DELETE RESTRICT,
    -- The position of the alarm in the list that a person ordered.
    list_position INTEGER NOT NULL,
    -- The camera of the house whose image the screen shows at the alarm, of the domain `camera`. NULL: none.
    camera_id     INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A view of the house that a person saved under a name: where the camera of the viewer is, and which floors it shows. When a
-- person chooses the view, only the screen in front of them changes. Each browser remembers which view is its home view.
CREATE TABLE viewer_saved_view (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the view. The client proposes the name of the room at which the camera looks.
    name                    TEXT NOT NULL CONSTRAINT viewer_saved_view_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The position of the view in the list.
    list_position           INTEGER NOT NULL,
    -- ---- the camera
    -- 'orthographic': parallel lines stay parallel, as on a plan. 'perspective': what is farther away is smaller.
    projection              TEXT NOT NULL CONSTRAINT viewer_saved_view_projection_words CHECK (projection IN ('orthographic', 'perspective')),
    -- The point in the house at which the camera looks: its x, its y and its z. It is in the middle of the picture.
    camera_target_x_m       REAL NOT NULL,
    -- Its y.
    camera_target_y_m       REAL NOT NULL,
    -- Its z.
    camera_target_z_m       REAL NOT NULL CONSTRAINT viewer_saved_view_camera_target_z_m_limit CHECK (camera_target_z_m BETWEEN -100 AND 600),
    -- The direction in which the camera looks, as seen from above. At 0, the house's y goes down the screen.
    camera_rotation_degrees REAL NOT NULL,
    -- How steeply the camera looks down: 90 is the plan from straight above, and 0 is a look from the side.
    camera_tilt_degrees     REAL NOT NULL CONSTRAINT viewer_saved_view_camera_tilt_degrees_limit CHECK (camera_tilt_degrees BETWEEN 0 AND 90),
    -- The length that fits into the shorter side of the picture, measured at the point at which the camera looks. It has the
    -- same meaning in both projections. In a perspective, it gives the distance of the camera from that point.
    visible_length_m        REAL NOT NULL CONSTRAINT viewer_saved_view_visible_length_m_limit CHECK (visible_length_m > 0),
    -- ---- the floors
    -- The one floor that the view shows. NULL: it shows every floor.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- How far the viewer lifts each floor above the one below it, so that both are free to see. At 0, the floors are where
    -- they are in the house.
    floor_gap_m             REAL NOT NULL CONSTRAINT viewer_saved_view_floor_gap_m_limit CHECK (floor_gap_m BETWEEN 0 AND 50),
    -- How far the viewer moves each floor to the side of the one below it, along the house's x.
    floor_shift_m           REAL NOT NULL CONSTRAINT viewer_saved_view_floor_shift_m_limit CHECK (floor_shift_m BETWEEN -100 AND 100),
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- A look for the viewer that a person saved under a name, and can choose again. When a person applies a preset, the engine
-- copies its values into the settings of the viewer, and every screen then has that look.
CREATE TABLE viewer_preset (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that the person gave the preset.
    name                    TEXT NOT NULL CONSTRAINT viewer_preset_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The position of the preset in the list.
    list_position           INTEGER NOT NULL,
    -- ---- the theme and the markers
    -- 1: the viewer is in its show mode, which draws it with the theme.
    theme_on                INTEGER NOT NULL CHECK (theme_on IN (0, 1)),
    -- The theme, by the client's word, such as `classic`. The client draws a theme that it does not know as `classic`, so
    -- the list is open.
    theme                   TEXT NOT NULL CONSTRAINT viewer_preset_theme_limit CHECK (length(theme) BETWEEN 1 AND 40),
    -- 1: the client draws no light larger than its room.
    lights_fitted_to_room   INTEGER NOT NULL CHECK (lights_fitted_to_room IN (0, 1)),
    -- 1: the viewer shows lines of equal brightness round the lights.
    brightness_lines_shown  INTEGER NOT NULL CHECK (brightness_lines_shown IN (0, 1)),
    -- 1: the viewer shows the beacons that work.
    beacons_shown           INTEGER NOT NULL CHECK (beacons_shown IN (0, 1)),
    -- 1: the markers have no short code, such as `A01`.
    marker_codes_hidden     INTEGER NOT NULL CHECK (marker_codes_hidden IN (0, 1)),
    -- 1: the viewer shows no light whose size, rotation, color and shape nobody changed.
    unchanged_lights_hidden INTEGER NOT NULL CHECK (unchanged_lights_hidden IN (0, 1)),
    -- ---- the glow of a light into its room
    -- 1: the client draws the glow.
    glow_on                 INTEGER NOT NULL CHECK (glow_on IN (0, 1)),
    -- The style of the glow, by the client's word, such as `glow`, `halo` or `honeycomb`. The client draws a style that it
    -- does not know as `glow`, so the list is open.
    glow_style              TEXT NOT NULL CONSTRAINT viewer_preset_glow_style_limit CHECK (length(glow_style) BETWEEN 1 AND 40),
    -- How far the glow reaches from the light to the shape of its room. At 1 it has that shape.
    glow_reach_fraction     REAL NOT NULL CONSTRAINT viewer_preset_glow_reach_fraction_limit CHECK (glow_reach_fraction BETWEEN 0 AND 1),
    -- How smooth the edge of the glow is, from -1 for sharp points to 1 for a round line. At 0 the edge is straight.
    glow_edge_smoothness    REAL NOT NULL CONSTRAINT viewer_preset_glow_edge_smoothness_limit CHECK (glow_edge_smoothness BETWEEN -1 AND 1),
    -- How faint the glow is. At 1 a person almost does not see it.
    glow_faintness_fraction REAL NOT NULL CONSTRAINT viewer_preset_glow_faintness_fraction_limit CHECK (glow_faintness_fraction BETWEEN 0 AND 1),
    -- ---- the view
    -- The view that the screen in front of the person takes too. NULL: the preset moves no camera.
    viewer_saved_view_id    INTEGER REFERENCES viewer_saved_view (id) ON DELETE SET NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 18. The settings

-- A setting with one value: a number, a text or a switch. It is what a person set, or how far a person came with a guide of
-- the client. What the engine learns or computes is no setting, and it has a table of its part.
--
-- The engine's code holds the list of the keys, with the type, the range and the default of each one. It tests each value
-- at each create, update and read. A key with no row has its default, and so has a key whose value fails the test: the
-- engine then shows a notice. A setting is a row and no column for two reasons. A version often has new
-- settings, and a wrong one has a safe value, which no other fact here has.
--
-- A fact of the house that has one value and references no row is a key here too. An entity of Home Assistant that a person
-- chose for a job of the whole house is a row of `entity_house_job`, and never a value here. The keys of a group start with
-- one word:
--   accuracy_tips_dismissed: a person dismissed each accuracy tip at one time, also a later one.
--   floorplan_helper_: whether a screen offered the floorplan helper, whether a person dismissed it, the time before
--     which no screen offers it again and how often a person put it off, the page load that first showed each of the
--     setup's two steps for a floorplan, whether a person left one of them before its end, the time at which a person
--     finished the helper, and whether that person undid its rooms.
--   guest_: whether guest tags are on, how long the engine keeps an ended stay, and where the last stay sent its
--   notifications,
--     because the retention can delete that stay before the next one starts.
--   learning_start_ms: the time from which the learning counts. A person's delete of the learning sets it.
--   shared_library_: the terms of the shared library that a person accepted, their time, and the house's prefix.
--   main_list_: a switch for each expert screen that a person moved into the main list.
--   purpose_: the answer to the first question, one key for each purpose. The value is its position in the order in
--     which a person chose them, from 1.
--   setup_: the step of the setup that was open last, a switch for each step that a person skipped, whether the end was
--     counted, when the house was set up, how it got its own data, and how long its first room and its first calibration
--     point took, with a switch for each of the two that a support report carried.
--   vacation_: each option of the vacation mode. A restore does not change them. The bridge keeps whether the mode runs, the
--     routine that it learned, and what it switched.
CREATE TABLE setting (
    -- The key of the setting, as the engine's code names it.
    setting_key TEXT PRIMARY KEY CONSTRAINT setting_setting_key_form
        CHECK (length(setting_key) <= 80 AND setting_key GLOB '[a-z]*' AND setting_key NOT GLOB '*[^a-z0-9_]*'),
    -- The value. The column takes a number or a text, so a number is never turned into a text. A switch is 0 or 1.
    value       ANY NOT NULL CONSTRAINT setting_value_is_one_value CHECK (typeof(value) IN ('integer', 'real', 'text') AND length(value) <= 1000),
    created_ms  INTEGER NOT NULL,
    created_by  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms  INTEGER NOT NULL,
    updated_by  INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- What happened with a tip: a notice of the client about a feature of PadSpan, or about the accuracy of the places in this
-- house. The client's code holds the list of the tips, and the catalog of each language holds their words. A tip that no
-- screen showed has no row. It is a table and no group of settings, because a tip has four facts. No update clears a fact:
-- a tip keeps its first time, and a mark is never set to 0 again.
CREATE TABLE client_tip (
    -- The id of the tip in the client's list, such as 'guest_tags'. The keys of its title and of its text start with it. A
    -- later version of the client adds tips, so the list is open.
    tip_id         TEXT PRIMARY KEY CONSTRAINT client_tip_tip_id_form CHECK (tip_id GLOB '[a-z]*' AND tip_id NOT GLOB '*[^a-z0-9_]*'),
    -- The time at which a screen first showed the tip. NULL: no screen showed it yet, or it is an accuracy tip.
    first_shown_ms INTEGER,
    -- The time at which a screen last showed it. The newest time of all tips sets the pause before the next one. NULL: no
    -- screen showed it yet, or it is an accuracy tip.
    last_shown_ms  INTEGER,
    -- 1: a person dismissed the tip.
    dismissed      INTEGER NOT NULL DEFAULT 0 CHECK (dismissed IN (0, 1)),
    -- 1: a person used the feature that the tip is about.
    feature_used   INTEGER NOT NULL DEFAULT 0 CHECK (feature_used IN (0, 1)),
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A tip that a screen showed has a first and a last time, in that order.
    CONSTRAINT client_tip_shown_complete CHECK ((first_shown_ms IS NULL) = (last_shown_ms IS NULL) AND last_shown_ms >= first_shown_ms IS NOT 0),
    -- A tip about which nothing happened needs no row.
    CONSTRAINT client_tip_states_something CHECK (first_shown_ms IS NOT NULL OR dismissed = 1 OR feature_used = 1)
) STRICT, WITHOUT ROWID;

-- The device that a person carries while they use the Locate screen, which guides them to another device: which way to walk,
-- and whether they come nearer. Each user of Home Assistant has a choice of their own, so two persons can use the screen at
-- one time. With no row, the screen takes the device that gives the place of the user's person now, and asks where there is
-- none.
CREATE TABLE client_locate_device (
    -- The user, as an author of the type 'person'.
    author_id  INTEGER PRIMARY KEY REFERENCES author (id) ON DELETE RESTRICT,
    -- The device that the user carries.
    device_id  INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 19. The robovacs
--
-- A robovac knows its own place on its own map. A tag on the robovac sends a Bluetooth signal. So each place where the
-- robovac stands is a known place with a measured signal, and the robovacs' Beacon program compares the solver's answer for
-- the tag with that place.
--
-- The levels that the receivers measured for the tag are rows of `history_rssi_report`, and the solver's answers for
-- the tag are rows of `history_device_location`. So an outing and a standstill have no copy of them: a query reads the
-- rows of the tag inside the span.
--
-- The model is that of Valetudo, the open software for robovacs. The bridge has one driver for each maker. A driver turns
-- the words, the units and the axes of its maker into Valetudo's, so no row here knows a maker. A map has its origin at
-- the top left corner and its y down. Each column is in meters, and `robovac_map_read.map_data` alone is in Valetudo's cm
-- and pixels. The bridge alone keeps the sign-in data of a robovac, its user and its password, under the `id` of its row.
-- Each other fact is here, and also each choice of a person.
--
-- What the live state in memory holds has no column: where the robovac is now, its status, its battery, its error, the
-- rooms to which PadSpan sent it in the clean that runs, and what it can do. Two settings hold for the house: whether the
-- solver applies the room offsets, and whether a robovac's measurements decide the floor of a room.

-- A robovac. It is no Bluetooth device. The tag on it is a device, and the robovac references it. The standstills reference
-- the robovac and not the tag, so each earlier standstill belongs to the robovac also after it gets a new tag.
--
-- When a robovac leaves the house, the engine retires its row, because its standstills belong to the house. The calibration
-- points of its outings still count.
CREATE TABLE robovac (
    -- The key of the row. The bridge keeps the sign-in data under it.
    id                                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The tag on the robovac now. Each robovac in use has its own tag. An outing and a standstill reference the tag's
    -- address, so a merge of two devices updates neither. The engine clears the column of a retired robovac before it
    -- deletes the tag's device. NULL: nobody set a tag, or the engine cleared it.
    tag_device_id                       INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- The robovac's entity in Home Assistant. NULL: the bridge reaches the robovac at its own address alone.
    entity_id                           INTEGER,
    -- The domain of that entity. The one value refuses each other one, because PadSpan starts and stops a robovac with no
    -- person present.
    entity_domain                       TEXT NOT NULL DEFAULT 'vacuum' CONSTRAINT robovac_entity_domain_words CHECK (entity_domain IN ('vacuum')),
    -- The address of the robovac in the home network, as a person typed it: a name or an IP address, with no user and no
    -- password. NULL: the bridge reaches the robovac through its entity alone.
    network_address                     TEXT CONSTRAINT robovac_network_address_form CHECK (length(network_address) BETWEEN 1 AND 255 AND network_address NOT GLOB '*[@ ]*'),
    -- The entity from which the bridge reads the robovac's map, of the domain 'camera' or 'image'. A person chooses it,
    -- because it can belong to another integration than the robovac's. NULL: the bridge reads the map at the robovac's own
    -- address, or it finds the entity beside the robovac's.
    map_entity_id                       INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name that a person gave the robovac. NULL: a person gave none.
    name                                TEXT CONSTRAINT robovac_name_limit CHECK (length(name) BETWEEN 1 AND 40),
    -- The position of the robovac in the list of robovacs.
    list_position                       INTEGER NOT NULL,
    -- ---- what a person chose for the robovac
    -- 1: the screens show the robovac's live place on the house.
    shows_live_place                    INTEGER NOT NULL DEFAULT 1 CHECK (shows_live_place IN (0, 1)),
    -- The mode in which each clean that PadSpan starts begins, by Valetudo's words. NULL: the one that the robovac used
    -- last. The mode of the robovac itself, which a card shows and changes, is a setting in the robovac.
    new_clean_operation_mode            TEXT CONSTRAINT robovac_new_clean_operation_mode_words CHECK (new_clean_operation_mode IN ('vacuum', 'mop', 'vacuum_and_mop')),
    -- 1: after an error, the bridge sends the robovac home in each clean. 0: in a clean that PadSpan started alone.
    sends_home_in_outside_cleans        INTEGER NOT NULL DEFAULT 0 CHECK (sends_home_in_outside_cleans IN (0, 1)),
    -- 1: the engine stores the robovac's own Wi-Fi level also while it drives. 0: at its standstills alone.
    collects_wifi_while_driving         INTEGER NOT NULL DEFAULT 0 CHECK (collects_wifi_while_driving IN (0, 1)),
    -- 1: nobody tried a room location run with this maker, and a person agreed to try it. The engine sets 0 again at a new
    -- driver.
    untried_runs_accepted               INTEGER NOT NULL DEFAULT 0 CHECK (untried_runs_accepted IN (0, 1)),
    -- 1: the same for a clean by the areas of Home Assistant.
    untried_area_cleans_accepted        INTEGER NOT NULL DEFAULT 0 CHECK (untried_area_cleans_accepted IN (0, 1)),
    -- ---- the calibration points from the standstills
    -- How many standstills give a point, and how much a point counts. A person sets it with a slider. NULL: a person did not
    -- choose yet, and no standstill gives a point.
    calibration_points_influence        TEXT CONSTRAINT robovac_calibration_points_influence_words CHECK (calibration_points_influence IN ('off', 'low', 'medium', 'high')),
    -- ---- the Beacon program, which stops the robovac in a clean to measure the tag
    -- 1: the program is enabled.
    beacon_program_enabled              INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_enabled IN (0, 1)),
    -- Why the engine disabled the program. 'first_pause': the clean did not go on after the first pause. 'not_resumed': the
    -- robovac did not go on after two pauses in a row. NULL: the engine did not disable it.
    beacon_program_disabled_reason      TEXT CONSTRAINT robovac_beacon_program_disabled_reason_words CHECK (beacon_program_disabled_reason IN ('first_pause', 'not_resumed')),
    -- 1: one pause showed that the same clean goes on after it.
    beacon_program_pause_proven         INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_pause_proven IN (0, 1)),
    -- 1: a mapping pass did not go on after a pause, so the program orders no more pause in one.
    beacon_program_avoids_mapping       INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_avoids_mapping IN (0, 1)),
    -- The count of pauses in a row after which the robovac did not go on. At 2, the engine disables the program.
    beacon_program_resume_failure_count INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_beacon_program_resume_failure_count_limit CHECK (beacon_program_resume_failure_count BETWEEN 0 AND 2),
    -- 1: a person allows a pause also in a clean that the robovac's own app or timer started.
    beacon_program_in_outside_cleans    INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_in_outside_cleans IN (0, 1)),
    -- 1: a person asked for no pause in the next clean. The engine sets 0 at that clean's start.
    beacon_program_skips_next_clean     INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_skips_next_clean IN (0, 1)),
    -- ---- the life of the row
    -- The time at which the engine or a person retired the robovac. NULL: the robovac is in use.
    retired_ms                          INTEGER,
    created_ms                          INTEGER NOT NULL,
    created_by                          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                          INTEGER NOT NULL,
    updated_by                          INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- It holds the domain too, so PadSpan starts no other type of entity as a robovac.
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT,
    -- The bridge reaches a robovac through its entity or at its address.
    CONSTRAINT robovac_in_use_can_be_reached CHECK (retired_ms IS NOT NULL OR entity_id IS NOT NULL OR network_address IS NOT NULL),
    -- Only a disabled program says why.
    CONSTRAINT robovac_enabled_program_has_no_disabled_reason CHECK (beacon_program_enabled = 0 OR beacon_program_disabled_reason IS NULL)
) STRICT;
-- No two robovacs in use have one tag, and no two are one entity.
CREATE UNIQUE INDEX robovac_tag_in_use ON robovac (tag_device_id) WHERE retired_ms IS NULL AND tag_device_id IS NOT NULL;
-- No two robovacs in use are one entity.
CREATE UNIQUE INDEX robovac_entity_in_use ON robovac (entity_id) WHERE retired_ms IS NULL AND entity_id IS NOT NULL;

-- The alarm that the tag fell off a robovac, while it holds. The Beacon program orders no pause until an outing shows that
-- the tag is on the robovac again, or a person says so. The engine then deletes the row.
CREATE TABLE robovac_tag_alarm (
    -- The robovac.
    robovac_id     INTEGER PRIMARY KEY REFERENCES robovac (id) ON DELETE CASCADE,
    -- The start of the alarm.
    start_ms       INTEGER NOT NULL,
    -- What showed the fall. 'driving': the levels were equal while the robovac drove on. 'standstills': they were equal at
    -- standstills far from each other. 'dock': they were far from the usual levels at the dock.
    detected_by    TEXT NOT NULL CONSTRAINT robovac_tag_alarm_detected_by_words CHECK (detected_by IN ('driving', 'standstills', 'dock')),
    -- The room near which the tag last moved with the robovac. NULL: not known, or the room was deleted.
    room_id        INTEGER REFERENCES room (id) ON DELETE SET NULL,
    -- The newest outing for which PadSpan told a person of the alarm. It tells one time for each outing. NULL: it told
    -- nobody yet.
    told_outing_id INTEGER REFERENCES robovac_outing (id) ON DELETE RESTRICT,
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The last stop of a robovac by an error in a clean, and its outcome. The bridge sends the robovac home two times at most,
-- and it keeps the count and the time of its orders itself. The screens show the stop until the next clean, whose start
-- deletes the row.
CREATE TABLE robovac_error_stop (
    -- The robovac.
    robovac_id INTEGER PRIMARY KEY REFERENCES robovac (id) ON DELETE CASCADE,
    -- The time at which the robovac stopped.
    stopped_ms INTEGER NOT NULL,
    -- The room in which it stopped. NULL: not known, or the room was deleted.
    room_id    INTEGER REFERENCES room (id) ON DELETE SET NULL,
    -- The error in the robovac's own words. NULL: it gave none.
    error_text TEXT CONSTRAINT robovac_error_stop_error_text_limit CHECK (length(error_text) BETWEEN 1 AND 200),
    -- The outcome, as the bridge said it at the end of its work:
    --   'left_to_person': a person has the robovac, so the bridge sent nothing.
    --   'cannot': the robovac takes no order to go home. 'not_sent': the order did not reach the robovac.
    --   'no_move': the robovac did not move after the last order.
    --   'stopped_again': it stopped again on its way. 'home': it is back at its dock.
    -- NULL: the bridge still waits, or the robovac is on its way.
    outcome    TEXT CONSTRAINT robovac_error_stop_outcome_words CHECK (outcome IN ('left_to_person', 'cannot', 'not_sent', 'no_move', 'stopped_again', 'home')),
    created_ms INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- ------------------------------------------------------- the maps of a robovac

-- One map that a robovac keeps. A robovac can keep several, such as one for each floor. The live state knows which one it
-- shows now. When a robovac loses its map and draws a new one, the engine creates a row for the new map and retires the row
-- of the lost one. A map that the robovac did not save yet has a row too, because a mapping pass drives on it.
CREATE TABLE robovac_map (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac.
    robovac_id       INTEGER NOT NULL REFERENCES robovac (id) ON DELETE RESTRICT,
    -- The maker's id of the map, as text. Valetudo's word for it is `vendorMapId`. NULL: the robovac gives none, or it did
    -- not save the map yet.
    maker_map_id     TEXT CONSTRAINT robovac_map_maker_map_id_limit CHECK (length(maker_map_id) >= 1),
    -- 1: the robovac saved the map. 0: it draws the map again at its next outing, so nobody lines it up.
    saved_by_robovac INTEGER NOT NULL DEFAULT 1 CHECK (saved_by_robovac IN (0, 1)),
    -- The floorplan whose image is this map. When a person moves that floorplan or assigns it to another floor, the engine
    -- updates the line-up by the same move. NULL: no floorplan shows the map, or that floorplan was deleted. The engine
    -- then keeps the line-up.
    floorplan_id     INTEGER UNIQUE,
    -- The type of that floorplan. The one value refuses a floorplan of another type. NULL: the map has no floorplan.
    floorplan_type   TEXT CONSTRAINT robovac_map_floorplan_type_words CHECK (floorplan_type IN ('robovac_map')),
    -- ---- the backup of the map that the robovac itself keeps, and from which a person can restore the map. NULL in both
    -- ---- columns: PadSpan ordered none.
    -- The backup's id, by the driver.
    maker_backup_id  TEXT CONSTRAINT robovac_map_maker_backup_id_limit CHECK (length(maker_backup_id) >= 1),
    -- The time of the backup.
    backed_up_ms     INTEGER,
    -- ---- the life of the row
    -- The time at which the engine retired the row, because the robovac no longer has the map. NULL: the robovac has it.
    retired_ms       INTEGER,
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A backup has its id at the maker and its time.
    CONSTRAINT robovac_map_backup_complete CHECK ((maker_backup_id IS NULL) = (backed_up_ms IS NULL)),
    -- The parent key of an outing and of a standstill: the map is one of their robovac.
    UNIQUE (id, robovac_id),
    -- The type goes with the reference, for the foreign key that holds both.
    CONSTRAINT robovac_map_floorplan_has_type CHECK ((floorplan_id IS NULL) = (floorplan_type IS NULL)),
    -- It holds the type too, so only the image of a robovac's map stands for the map.
    FOREIGN KEY (floorplan_id, floorplan_type) REFERENCES floorplan (id, floorplan_type) ON DELETE SET NULL
) STRICT;
-- A robovac has one map with one id.
CREATE UNIQUE INDEX robovac_map_maker_map ON robovac_map (robovac_id, maker_map_id) WHERE retired_ms IS NULL AND maker_map_id IS NOT NULL;

-- The line-up of a map: its placement in the house. The robovac's own laser measured the map, so its lengths are real, and
-- the placement is four numbers. The engine rotates a point of the map, in meters from the map's origin, by
-- `placed_rotation_degrees`, and then moves it by the three others. So a point of the flat map has a place in three
-- dimensions. The place of the tag is higher than that by the height of the robovac.
--
-- What the robovac measured is on the map: its tracks, its standstills, its Wi-Fi levels and the survey spots. The engine
-- computes their places in the house through the line-up. So a new line-up is an update of one row, and it is right for the
-- earlier outings too. A map with no row has no placement, and no reader counts what is on it. When a robovac
-- draws a new map, the engine creates a new row of `robovac_map`, and the old map keeps its last line-up. The history of
-- the configuration holds each earlier line-up.
--
-- One result of a map is stored with its place in the house: the calibration points of the robovac. The engine computes
-- them again in the transaction of the line-up, each one from its standstill. It moves a point with no standstill by the
-- change between the two line-ups. An undo of a line-up does the same. The part of the floor that a robovac reached is no
-- row. The engine computes it from the maps and from the tracks of the outings at its start and at a new line-up, beside its
-- other work, and holds it in memory.
CREATE TABLE robovac_map_placement (
    -- The map.
    robovac_map_id          INTEGER PRIMARY KEY REFERENCES robovac_map (id) ON DELETE RESTRICT,
    -- The floor that the map shows.
    floor_id                INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- ---- the placement of the map in the house
    -- The x of the map's origin.
    placed_origin_x_m       REAL NOT NULL,
    -- The y of the map's origin.
    placed_origin_y_m       REAL NOT NULL,
    -- The z of the surface on which the robovac drives: the bottom of its floor, or of a room whose floor is not level with
    -- it. A robovac takes no steps, so a map has one.
    placed_origin_z_m       REAL NOT NULL CONSTRAINT robovac_map_placement_placed_origin_z_m_limit CHECK (placed_origin_z_m BETWEEN -50 AND 500),
    -- The rotation of the map.
    placed_rotation_degrees REAL NOT NULL,
    -- What lined the map up. 'person': a person did, or checked the line-up and agreed. 'automatic': the engine was sure of
    -- the fit. 'dock': the engine placed a new map by the dock and the heading of the map before. 'floorplan': a person
    -- moved the map's floorplan.
    lined_up_by             TEXT NOT NULL CONSTRAINT robovac_map_placement_lined_up_by_words CHECK (lined_up_by IN ('person', 'automatic', 'dock', 'floorplan')),
    -- ---- how good the fit was, for the person who checks it. NULL in both columns: the engine computed no fit.
    -- How good the fit was. 1 is a perfect one.
    fit_fraction            REAL CONSTRAINT robovac_map_placement_fit_fraction_limit CHECK (fit_fraction BETWEEN 0 AND 1),
    -- The part of the map's floor that lies inside a room.
    floor_in_rooms_fraction REAL CONSTRAINT robovac_map_placement_floor_in_rooms_fraction_limit CHECK (floor_in_rooms_fraction BETWEEN 0 AND 1),
    -- ---- when
    -- The time of the line-up.
    placed_ms               INTEGER NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The automatic line-up computes the two results together.
    CONSTRAINT robovac_map_placement_fit_complete CHECK ((fit_fraction IS NULL) = (floor_in_rooms_fraction IS NULL))
) STRICT;

-- A map as the robovac gave it at one time. The engine reads it after a clean and creates a row where the map differs from
-- the newest one. It keeps the first read since the line-up, because the check of a changed map compares with it, and the
-- newest 6 reads of a map. A shape in two of them is a piece of furniture, and not a chair that stood out for one day. The
-- table keeps its rowid, because a row holds a whole map.
CREATE TABLE robovac_map_read (
    -- The map.
    robovac_map_id INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE CASCADE,
    -- The time of the read.
    read_ms        INTEGER NOT NULL,
    -- The map in the form of Valetudo's own map: the size, the size of a pixel, the layers 'floor', 'wall' and 'segment' as
    -- runs of pixels, and the points, lines and areas on it, such as the dock, a carpet and an obstacle. The engine reads
    -- it whole, as it reads an image, and no query reads inside.
    map_data       TEXT NOT NULL CHECK (json_valid(map_data)),
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The reads of a map, in the order of time.
    PRIMARY KEY (robovac_map_id, read_ms)
) STRICT;

-- A segment of a map: an area that the robovac cleans as one. A person calls it a room, but it can be a part of a room of
-- PadSpan, or more than one. The engine keeps the row while the segment is the same area. Where the robovac split a
-- segment, merged two, or changed the area much, the engine retires the row and creates a new one for the new area, also
-- with the same id of the robovac. So a preset with a retired segment is out of date, and no robovac cleans another room
-- than the person meant.
CREATE TABLE robovac_segment (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The map.
    robovac_map_id   INTEGER NOT NULL,
    -- The robovac of that map. The foreign key holds it, so that a preset can reference segments of its own robovac alone.
    robovac_id       INTEGER NOT NULL,
    -- The id that the robovac's own software gives the segment, as text. A command to clean the segment holds it.
    maker_segment_id TEXT NOT NULL CONSTRAINT robovac_segment_maker_segment_id_limit CHECK (length(maker_segment_id) >= 1),
    -- The name that the robovac has for the segment. NULL: it has none.
    name             TEXT CONSTRAINT robovac_segment_name_limit CHECK (length(name) BETWEEN 1 AND 100),
    -- The room of PadSpan that the segment represents, as a person assigned it. NULL: nobody did. The engine then computes
    -- it at each read: the room that shares the most floor with the segment through the line-up, or else the one with the
    -- segment's name. The size of the segment is in the newest `robovac_map_read`.
    room_id          INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The time at which the engine retired the row, because the map no longer has the segment. NULL: the map has it.
    retired_ms       INTEGER,
    created_ms       INTEGER NOT NULL,
    created_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms       INTEGER NOT NULL,
    updated_by       INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a preset's room.
    UNIQUE (id, robovac_id),
    -- It holds the robovac too, so a segment is on a map of its own robovac.
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT
) STRICT;
-- A map has one segment with one id.
CREATE UNIQUE INDEX robovac_segment_in_use ON robovac_segment (robovac_map_id, maker_segment_id) WHERE retired_ms IS NULL;

-- ------------------------------------------------------- the cleaning presets

-- A cleaning preset of a robovac: rooms that a person saved under one name. A robovac has 12 at most.
CREATE TABLE robovac_preset (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac.
    robovac_id    INTEGER NOT NULL REFERENCES robovac (id) ON DELETE CASCADE,
    -- The name of the preset.
    name          TEXT NOT NULL CONSTRAINT robovac_preset_name_limit CHECK (length(name) BETWEEN 1 AND 40),
    -- The position of the preset in the robovac's list.
    list_position INTEGER NOT NULL,
    created_ms    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a preset's room.
    UNIQUE (id, robovac_id)
) STRICT;

-- One room of a preset: a room of PadSpan, or a segment of the robovac's map. A room of PadSpan is also right after a new
-- map, and the robovac cleans it as its segment, as a zone, or as an area of Home Assistant. A preset keeps a retired room
-- or segment, and the robovac then refuses the whole preset until a person corrects it.
CREATE TABLE robovac_preset_room (
    -- The preset.
    robovac_preset_id  INTEGER NOT NULL,
    -- The robovac of the preset.
    robovac_id         INTEGER NOT NULL,
    -- The position of the room in the preset's order, from 0.
    list_position      INTEGER NOT NULL CONSTRAINT robovac_preset_room_list_position_limit CHECK (list_position BETWEEN 0 AND 39),
    -- The room of PadSpan. NULL: the row references a segment.
    room_id            INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The segment of a map of the preset's own robovac. The foreign key refuses a segment of another one, because the
    -- robovac would then clean another room than the person meant. NULL: the row references a room of PadSpan.
    robovac_segment_id INTEGER,
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A preset has one entry at each position.
    PRIMARY KEY (robovac_preset_id, list_position),
    -- An entry is a room of PadSpan or a segment of the robovac.
    CONSTRAINT robovac_preset_room_references_one_thing CHECK ((room_id IS NULL) <> (robovac_segment_id IS NULL)),
    -- It holds the robovac too, for the foreign key to the segment.
    FOREIGN KEY (robovac_preset_id, robovac_id) REFERENCES robovac_preset (id, robovac_id) ON DELETE CASCADE,
    -- A preset cleans segments of its own robovac alone.
    FOREIGN KEY (robovac_segment_id, robovac_id) REFERENCES robovac_segment (id, robovac_id) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- the outings of a robovac

-- One outing of a robovac, from its start to its end: a clean, a mapping pass, or a room location run, which sends the
-- robovac to one target after the other to measure the tag there. A robovac has one outing that runs at most, and that
-- row has no end. After a stop of the engine, it says where the work stopped.
--
-- The tag's signal in the outing is the rows of the tag's address in `history_rssi_report` inside the span, and the
-- solver's answers in the outing are the rows of `history_device_location` of that address's device. The head of part 11
-- says how long the engine keeps them. When a person deletes the tag's device, the engine deletes the solver's answers too,
-- and the standstills then count in no score, as they do after their 24 months.
--
-- The engine keeps an outing and a standstill for good, because a calibration point references them, and the count of a
-- robovac's standstills and of a cell's standstills is a query of them.
--
-- The forecast of an outing's length compares the outings of one type with the same preset, and it does not count one that
-- a restart ended.
CREATE TABLE robovac_outing (
    -- The key of the row.
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac.
    robovac_id                    INTEGER NOT NULL REFERENCES robovac (id) ON DELETE RESTRICT,
    -- The address of the tag that was on the robovac in this outing. The address gives the tag's device. So a query finds
    -- the signal of the outing also after a person deleted that device. NULL: the address is not known.
    tag_address_id                INTEGER REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The robovac's map on which it drove. The line-up of the map gives the floor. NULL: the robovac gave no map.
    robovac_map_id                INTEGER,
    -- The preset that the outing ran. NULL: it ran none, or that preset was deleted.
    robovac_preset_id             INTEGER REFERENCES robovac_preset (id) ON DELETE SET NULL,
    -- ---- what the outing was for
    -- The type. 'full': a clean of each place that the robovac reaches, which Valetudo calls `none`. The others are
    -- Valetudo's words. 'segment', 'zone' and 'spot': a clean of segments, of rectangles, or of a small area round one
    -- place. 'target': a room location run, which goes to one target after the other. 'mapping': the robovac drew a new
    -- map. NULL: not known.
    outing_type                   TEXT CONSTRAINT robovac_outing_outing_type_words CHECK (outing_type IN ('full', 'segment', 'zone', 'spot', 'target', 'mapping')),
    -- 'padspan': a command of PadSpan started the outing. 'outside': the robovac's own app or timer did.
    started_by                    TEXT NOT NULL CONSTRAINT robovac_outing_started_by_words CHECK (started_by IN ('padspan', 'outside')),
    -- What the robovac did in a clean, by Valetudo's words. NULL: not known, or the outing was no clean.
    operation_mode                TEXT CONSTRAINT robovac_outing_operation_mode_words CHECK (operation_mode IN ('vacuum', 'mop', 'vacuum_and_mop', 'vacuum_then_mop')),
    -- ---- the span
    -- The time of the start.
    start_ms                      INTEGER NOT NULL,
    -- The time of the end. NULL: the outing runs.
    end_ms                        INTEGER,
    -- Why the outing ended:
    --   'docked': the robovac went back to its dock. 'idle': its work ended away from the dock.
    --   'finished': the run went to each of its targets.
    --   'person': a person ended it. 'taken_over': a person or another program sent the robovac a command in a run.
    --   'low_battery': the battery was too low. 'time_limit': the run took too long.
    --   'tag_fell_off': the tag fell off the robovac in a run. 'failed': `failure_code` says why.
    --   'engine_stop': the engine's own stop ended it. 'engine_restart': the engine restarted while it ran.
    --   'record_cut': the pre-engine version ended its record before the clean's end. Only the upgrade creates such a row.
    -- NULL: the outing runs.
    end_reason                    TEXT CONSTRAINT robovac_outing_end_reason_words CHECK (end_reason IN ('docked', 'idle', 'finished', 'person', 'taken_over', 'low_battery', 'time_limit',
                                                                                                            'tag_fell_off', 'failed', 'engine_stop', 'engine_restart', 'record_cut')),
    -- What failed, by the driver's word, such as `unreachable`. NULL: the outing did not fail.
    failure_code                  TEXT CONSTRAINT robovac_outing_failure_code_limit CHECK (length(failure_code) BETWEEN 1 AND 40),
    -- 1: the robovac took no order to go home at the end of a run, so a person must send it.
    home_command_failed           INTEGER NOT NULL DEFAULT 0 CHECK (home_command_failed IN (0, 1)),
    -- The time in which the robovac cleaned.
    cleaning_duration_ms          INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_outing_cleaning_duration_ms_limit CHECK (cleaning_duration_ms >= 0),
    -- The time of the pauses inside that time.
    pause_duration_ms             INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_outing_pause_duration_ms_limit CHECK (pause_duration_ms >= 0),
    -- ---- a room location run. NULL in both columns: the outing is no such run.
    -- The count of targets that the run planned.
    target_count                  INTEGER CONSTRAINT robovac_outing_target_count_limit CHECK (target_count >= 0),
    -- The count of targets that the robovac did not reach.
    unreached_target_count        INTEGER CONSTRAINT robovac_outing_unreached_target_count_limit CHECK (unreached_target_count BETWEEN 0 AND target_count),
    -- ---- the robovac's map against the house
    -- 'fits': the map still fits its line-up. 'moved': it does not, and no standstill of the outing counts. NULL: the
    -- engine did not check it.
    line_up_check                 TEXT CONSTRAINT robovac_outing_line_up_check_words CHECK (line_up_check IN ('fits', 'moved')),
    -- ---- the pauses that the Beacon program orders for its standstills in a clean
    -- The first reason for which the program ordered no pause, or no further pause, in the clean:
    --   'outside': the robovac's own app or timer started the clean, and a person allows no pause then.
    --   'mop': the robovac mops, and the program never pauses such a clean.
    --   'clean_skipped': a person asked for no pause in this clean.
    --   'short': the clean was too short for one pause.
    --   'tag_fell_off': the tag fell off the robovac.
    --   'not_heard': no receiver heard the tag.
    --   'taken_over': a person or another program took the robovac over.
    --   'error': the robovac has an error.
    --   'line_up_moved': the robovac's map does not fit its line-up.
    --   'not_resumed': the robovac did not go on after a pause.
    --   'did_not_stop': the robovac did not stop for a pause.
    --   'cannot_pause': the robovac cannot pause and resume, or does not give the area and the time.
    --   'off': the program was off.
    --   'learning': the program knows no floor of the robovac yet, and learns it in this clean.
    -- NULL: no reason stopped the pauses.
    no_pause_reason               TEXT CONSTRAINT robovac_outing_no_pause_reason_words CHECK (no_pause_reason IN ('outside', 'mop', 'clean_skipped', 'short', 'tag_fell_off', 'not_heard', 'taken_over',
                                                                                                                      'error', 'line_up_moved', 'not_resumed', 'did_not_stop', 'off', 'cannot_pause', 'learning')),
    -- The time of a pause that waits for its end. After a restart, the engine sees by it that it paused the robovac itself,
    -- and it orders the robovac to go on. NULL: no such pause.
    pause_ordered_ms              INTEGER,
    -- ---- the tag
    -- 1: the outing showed that the tag fell off the robovac, or a person said so. Then a standstill counts only with the
    -- word 'proven'.
    tag_fell_off                  INTEGER NOT NULL DEFAULT 0 CHECK (tag_fell_off IN (0, 1)),
    -- The version of the tag rules that judged the outing. A later version can judge it again, and the engine then updates
    -- this row and the words of its standstills. After a check of the earlier outings that finds nothing new, the engine
    -- sets the version of today in each of them. NULL: no version judged it.
    tag_rules_version             INTEGER,
    -- ---- the calibration points from the outing's standstills
    -- The influence that held when the engine last created points of the outing. NULL: the outing gave no point yet.
    calibration_points_influence  TEXT CONSTRAINT robovac_outing_calibration_points_influence_words CHECK (calibration_points_influence IN ('low', 'medium', 'high')),
    -- The time of the engine's last decision about the outing's points. NULL: no decision yet.
    calibration_points_decided_ms INTEGER,
    created_ms                    INTEGER NOT NULL,
    created_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                    INTEGER NOT NULL,
    updated_by                    INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent keys of a standstill: its robovac and its map are those of its outing.
    UNIQUE (id, robovac_id),
    -- The parent key of a standstill: its map is that of its outing.
    UNIQUE (id, robovac_map_id),
    -- An outing that ended says why, and a running one has no reason.
    CONSTRAINT robovac_outing_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No outing ends before its start.
    CONSTRAINT robovac_outing_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    -- A failed run says what failed.
    CONSTRAINT robovac_outing_failure_has_code CHECK ((end_reason IS 'failed') = (failure_code IS NOT NULL)),
    -- A run that ended by a fallen tag has the mark for it.
    CONSTRAINT robovac_outing_tag_end_needs_fall CHECK (end_reason IS NOT 'tag_fell_off' OR tag_fell_off = 1),
    -- Only a room location run has targets, and it counts the ones that it did not reach.
    CONSTRAINT robovac_outing_run_has_targets
        CHECK ((outing_type IS 'target') = (target_count IS NOT NULL) AND (target_count IS NULL) = (unreached_target_count IS NULL)),
    -- No pause waits in an outing that ended.
    CONSTRAINT robovac_outing_pause_needs_running_outing CHECK (pause_ordered_ms IS NULL OR end_ms IS NULL),
    -- It holds the robovac too, so an outing is on a map of its own robovac.
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT
) STRICT;
-- The outings of a robovac and of a map, in the order of time.
CREATE INDEX robovac_outing_by_robovac ON robovac_outing (robovac_id, start_ms);
-- The outings on a map, in the order of time.
CREATE INDEX robovac_outing_by_map ON robovac_outing (robovac_map_id, start_ms) WHERE robovac_map_id IS NOT NULL;
-- The outings of an address, for the delete of the address, which the foreign key refuses, and the outings of a preset.
CREATE INDEX robovac_outing_by_tag_address ON robovac_outing (tag_address_id) WHERE tag_address_id IS NOT NULL;
-- The outings of a preset, for the delete of the preset.
CREATE INDEX robovac_outing_by_preset ON robovac_outing (robovac_preset_id) WHERE robovac_preset_id IS NOT NULL;
-- A robovac has one running outing at most.
CREATE UNIQUE INDEX robovac_outing_running ON robovac_outing (robovac_id) WHERE end_ms IS NULL;

-- The robovac's own place during an outing, on the map of the outing. One row for each 2s at most, and 4000 rows at most. An
-- outing with no map has none. The check of the map against its line-up, the reached cells of a floor and the questions
-- about doors read it.
CREATE TABLE robovac_outing_track (
    -- The outing.
    robovac_outing_id INTEGER NOT NULL REFERENCES robovac_outing (id) ON DELETE CASCADE,
    -- The time at which the robovac reported the place.
    reported_ms       INTEGER NOT NULL,
    -- The x of the robovac's place on the map.
    map_x_m           REAL NOT NULL,
    -- The y of the robovac's place on the map.
    map_y_m           REAL NOT NULL,
    -- The places of an outing, in the order of time.
    PRIMARY KEY (robovac_outing_id, reported_ms)
) STRICT, WITHOUT ROWID;

-- The accuracy at a person's own test spots before a room location run and after it, so that a person sees what the run
-- changed. The points change later, so no query can compute the two values again.
CREATE TABLE robovac_outing_accuracy (
    -- The run.
    robovac_outing_id  INTEGER NOT NULL REFERENCES robovac_outing (id) ON DELETE CASCADE,
    -- When the engine tested: before the run, or after it created the run's points.
    test_moment        TEXT NOT NULL CONSTRAINT robovac_outing_accuracy_test_moment_words CHECK (test_moment IN ('before', 'after')),
    -- The way to compute a place that the test judged, as in `calibration_accuracy_test`.
    test_method        TEXT NOT NULL CONSTRAINT robovac_outing_accuracy_test_method_words CHECK (test_method IN ('nearest_points', 'trained_model')),
    -- The count of test spots.
    test_spot_count    INTEGER NOT NULL CONSTRAINT robovac_outing_accuracy_test_spot_count_limit CHECK (test_spot_count >= 1),
    -- The count of those spots whose room was right.
    correct_room_count INTEGER NOT NULL CONSTRAINT robovac_outing_accuracy_correct_room_count_limit CHECK (correct_room_count BETWEEN 0 AND test_spot_count),
    -- The median distance in three dimensions between the place that the method gave and the spot. NULL: it gave none.
    median_error_m     REAL CONSTRAINT robovac_outing_accuracy_median_error_m_limit CHECK (median_error_m >= 0),
    created_ms         INTEGER NOT NULL,
    created_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms         INTEGER NOT NULL,
    updated_by         INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- One result for each method, before the run and after it.
    PRIMARY KEY (robovac_outing_id, test_moment, test_method)
) STRICT, WITHOUT ROWID;

-- One standstill of a robovac: a time in which it stood at one place, and the engine measured the tag there. A standstill
-- at night has no outing. The engine creates the row at the end of the standstill, so `created_ms` orders the standstills,
-- also one with no start or no end.
--
-- The engine computes the checks of a standstill, such as three receivers with enough packets, from its columns and its
-- levels, with the limits of today for an old standstill too. It computes from the map the cell near the stairs where the
-- program pauses again each 14 days. The last time of that is the newest standstill of the map with the
-- `place_choice_reason` 'near_stairs', because the robovac can stop in the cell beside it.
--
-- The place is the mean of the places that the robovac reported during the standstill, on its map. The engine computes the
-- place in the house, its floor and its room through the line-up of the map. The cell is the square of 0.5m of the map that
-- holds the place, and SQLite computes the two cell columns from the place. The program asks how often and from which
-- heading it measured a cell, and the index on the cell answers it. A standstill with a place, in an outing that a restart
-- did not end, counts one time for its cell.
CREATE TABLE robovac_standstill (
    -- The key of the row.
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac that stood still.
    robovac_id                 INTEGER NOT NULL REFERENCES robovac (id) ON DELETE RESTRICT,
    -- The outing of the standstill. NULL: it was on the dock at night.
    robovac_outing_id          INTEGER,
    -- 'pause': the program stopped the robovac for 90s in a clean. 'still': the robovac stood still by itself in
    -- an outing. 'target': the robovac stood at a target of a room location run. 'dock': it stood on its dock, at night or
    -- after a clean.
    standstill_type            TEXT NOT NULL CONSTRAINT robovac_standstill_standstill_type_words CHECK (standstill_type IN ('pause', 'still', 'target', 'dock')),
    -- The address of the tag that the receivers heard. In an outing it can be another one than the outing's, because the
    -- tag can change its address, and a person can put another tag on the robovac. NULL: the address is not known.
    tag_address_id             INTEGER REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- ---- the span
    -- The start: the robovac stood still from this time. NULL: the robovac never came to a stop.
    start_ms                   INTEGER,
    -- The end: the last place report of a still, and the command that ended a pause. The length of a calibration point
    -- from a still is the difference of the two times. A pause that the robovac started too late has an end and no start.
    -- NULL: the end is not known.
    end_ms                     INTEGER,
    -- ---- the place
    -- The robovac's map. In an outing, it is the map of the outing. NULL: the robovac gave no map.
    robovac_map_id             INTEGER,
    -- The x of the place on the map: the mean of the reported places. NULL: the robovac reported no place.
    map_x_m                    REAL,
    -- The y of the place on the map.
    map_y_m                    REAL,
    -- The column of the place's cell in the map's grid of cells of 0.5m. SQLite computes it from `map_x_m`.
    half_meter_cell_x_index    INTEGER GENERATED ALWAYS AS (CAST(map_x_m * 2 AS INTEGER) - (map_x_m * 2 < CAST(map_x_m * 2 AS INTEGER))) VIRTUAL,
    -- The row of the place's cell in that grid. SQLite computes it from `map_y_m`.
    half_meter_cell_y_index    INTEGER GENERATED ALWAYS AS (CAST(map_y_m * 2 AS INTEGER) - (map_y_m * 2 < CAST(map_y_m * 2 AS INTEGER))) VIRTUAL,
    -- The count of places that the robovac reported during the standstill.
    place_report_count         INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_standstill_place_report_count_limit CHECK (place_report_count >= 0),
    -- The largest distance of a reported place from the mean. NULL: the robovac reported no place.
    place_spread_m             REAL CONSTRAINT robovac_standstill_place_spread_m_limit CHECK (place_spread_m >= 0),
    -- The distance from the first reported place to the last. NULL: the robovac reported no place.
    place_drift_m              REAL CONSTRAINT robovac_standstill_place_drift_m_limit CHECK (place_drift_m >= 0),
    -- The robovac's heading on the map at the first report, from the x axis to the y axis. NULL: the robovac gave none.
    map_heading_degrees        REAL,
    -- The distance from the place to the dock of that time. NULL: the dock or the place is not known.
    dock_distance_m            REAL CONSTRAINT robovac_standstill_dock_distance_m_limit CHECK (dock_distance_m >= 0),
    -- The fit of the robovac's map to its line-up at a standstill with no outing: 'fits' or 'moved'. An outing has one value
    -- for all of its standstills. NULL: the standstill is in an outing, or the engine did not check it.
    line_up_check              TEXT CONSTRAINT robovac_standstill_line_up_check_words CHECK (line_up_check IN ('fits', 'moved')),
    -- ---- a pause, and a target
    -- Why the program chose the place of a pause. 'probe': no pause was in its cell yet. 'revisit': earlier pauses were in
    -- the cell, and the robovac now has another heading. 'near_stairs': the cell near the stairs, each 14 days. 'survey':
    -- a cell of `robovac_survey_spot`. Such a standstill never becomes a calibration point, so that the scores have places
    -- that the calibration never saw. NULL: no pause.
    place_choice_reason        TEXT CONSTRAINT robovac_standstill_place_choice_reason_words CHECK (place_choice_reason IN ('survey', 'probe', 'revisit', 'near_stairs')),
    -- Why the standstill ended early, or measured nothing:
    --   'pause_skipped': a person ended this pause.
    --   'clean_skipped': a person asked for no more pause in this clean.
    --   'off': a person disabled the program.
    --   'not_licensed': the house has no license for the robovacs, or their import is off.
    --     'line_up_ended': a person undid the line-up of the map.
    --   'taken_over': a person or another program sent the robovac a command.
    --   'not_paused': the robovac no longer said that it was paused.
    --     'moved': the robovac changed its place during the pause.
    --   'low_battery': the battery was too low. 'error': the robovac had an error.
    --     'landed_on_return': the pause started while the robovac drove back to its dock.
    --   'late_pause': the robovac stopped too late. 'not_resumed': the robovac did not go on after the pause.
    --   'engine_restart': the engine restarted. 'engine_stop': the engine's own stop ended the pause.
    -- NULL: the pause ran to its end.
    early_end_reason           TEXT CONSTRAINT robovac_standstill_early_end_reason_words CHECK (early_end_reason IN ('pause_skipped', 'clean_skipped', 'off', 'taken_over', 'landed_on_return', 'late_pause', 'low_battery',
                                                                                                                     'error', 'not_licensed', 'moved', 'not_paused', 'engine_restart', 'engine_stop', 'line_up_ended',
                                                                                                                     'not_resumed')),
    -- The robovac's status at the start, by Valetudo's word. NULL: not known.
    robovac_status_at_start    TEXT CONSTRAINT robovac_standstill_robovac_status_at_start_words CHECK (robovac_status_at_start IN ('error', 'docked', 'idle', 'returning', 'cleaning',
                                                                                                                                   'paused', 'manual_control', 'moving')),
    -- The robovac's status at the end, by Valetudo's word. NULL: not known.
    robovac_status_at_end      TEXT CONSTRAINT robovac_standstill_robovac_status_at_end_words CHECK (robovac_status_at_end IN ('error', 'docked', 'idle', 'returning', 'cleaning',
                                                                                                                               'paused', 'manual_control', 'moving')),
    -- ---- a standstill on the dock
    -- 1: the alarm that the tag fell off held at that time. NULL: the standstill is not on the dock.
    tag_fell_off_alarm         INTEGER CHECK (tag_fell_off_alarm IN (0, 1)),
    -- ---- what the engine decided
    -- The word of the tag rules. 'proven': the tag was on the robovac. 'refuted': the rules have evidence against it. NULL:
    -- the rules gave no word.
    tag_judgement              TEXT CONSTRAINT robovac_standstill_tag_judgement_words CHECK (tag_judgement IN ('proven', 'refuted')),
    -- What the engine decided about a calibration point from the standstill. It decides a standstill one time:
    --   'created': it created a point. `calibration_point.robovac_standstill_id` says which points exist now. Where none
    --     does, a person deleted the point, alone or with each point of the outing. The engine then creates none from the
    --     standstill again, so it never clears this word. An undo of that delete creates the point again.
    --   'covered': the slider's rule found the place covered, and the engine created no point.
    -- NULL: no decision yet, or a person applied another setting of the slider, and the engine decides again. The engine
    -- computes from the other columns and the levels why a standstill cannot become a point now, such as too few receivers.
    calibration_point_decision TEXT CONSTRAINT robovac_standstill_calibration_point_decision_words CHECK (calibration_point_decision IN ('created', 'covered')),
    created_ms                 INTEGER NOT NULL,
    created_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                 INTEGER NOT NULL,
    updated_by                 INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The parent key of a calibration point's standstill: the point's outing is then its standstill's outing.
    UNIQUE (id, robovac_outing_id),
    -- The parent key of a Wi-Fi report.
    UNIQUE (id, robovac_id),
    -- A standstill in an outing is of the same robovac.
    FOREIGN KEY (robovac_outing_id, robovac_id) REFERENCES robovac_outing (id, robovac_id) ON DELETE RESTRICT,
    -- A standstill in an outing is on the same map, also after the outing gets another one.
    FOREIGN KEY (robovac_outing_id, robovac_map_id) REFERENCES robovac_outing (id, robovac_map_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    -- A standstill on the dock is on a map of its own robovac.
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT,
    -- A place on the map has both numbers, or the robovac reported none.
    CONSTRAINT robovac_standstill_place_complete CHECK ((map_x_m IS NULL) = (map_y_m IS NULL)),
    -- A place on a map needs the map.
    CONSTRAINT robovac_standstill_place_needs_map CHECK (map_x_m IS NULL OR robovac_map_id IS NOT NULL),
    -- No standstill ends before its start. One of the two times can be unknown.
    CONSTRAINT robovac_standstill_times_in_order
        CHECK (start_ms IS NULL OR end_ms IS NULL OR end_ms >= start_ms),
    -- The program chooses the place of a pause alone.
    CONSTRAINT robovac_standstill_place_choice_needs_pause CHECK (standstill_type = 'pause' OR place_choice_reason IS NULL),
    -- The alarm of a fallen tag counts at the dock alone, so each standstill there says whether it held.
    CONSTRAINT robovac_standstill_alarm_and_dock CHECK ((standstill_type = 'dock') = (tag_fell_off_alarm IS NOT NULL)),
    -- Only a night on the dock belongs to no outing.
    CONSTRAINT robovac_standstill_no_outing_only_at_dock CHECK (robovac_outing_id IS NOT NULL OR standstill_type = 'dock'),
    -- In an outing, the outing holds the check of the line-up.
    CONSTRAINT robovac_standstill_check_needs_no_outing CHECK (line_up_check IS NULL OR robovac_outing_id IS NULL)
) STRICT;
-- The standstills of an outing and of a robovac, and the standstills of a cell.
CREATE INDEX robovac_standstill_by_outing ON robovac_standstill (robovac_outing_id, robovac_id);
-- The standstills of a robovac, in the order of time.
CREATE INDEX robovac_standstill_by_robovac ON robovac_standstill (robovac_id, created_ms);
-- The standstills in one cell of a map, for the program that chooses where to pause.
CREATE INDEX robovac_standstill_by_cell ON robovac_standstill (robovac_map_id, half_meter_cell_x_index, half_meter_cell_y_index);
-- The standstills of an address, for the delete of the address, which the foreign key refuses.
CREATE INDEX robovac_standstill_by_tag_address ON robovac_standstill (tag_address_id) WHERE tag_address_id IS NOT NULL;

-- One level at which the robovac itself heard its Wi-Fi, for the map of the Wi-Fi coverage and for other integrations.
-- PadSpan decides nothing from it. A level from a standstill counts ten times as much there as one from a robovac that
-- drives. The engine keeps the newest 2000 levels from standstills and the newest 5000 others.
CREATE TABLE robovac_wifi_level (
    -- The robovac.
    robovac_id            INTEGER NOT NULL REFERENCES robovac (id) ON DELETE CASCADE,
    -- The time of the measurement. For a standstill, the middle of its span.
    measured_ms           INTEGER NOT NULL,
    -- The standstill, which gives the map and the place. NULL: the robovac was driving, and the three columns below give
    -- them.
    robovac_standstill_id INTEGER UNIQUE,
    -- The robovac's map. NULL: the standstill gives it.
    robovac_map_id        INTEGER,
    -- The x of the place on the map. NULL: the standstill gives it.
    map_x_m               REAL,
    -- The y of the place on the map.
    map_y_m               REAL,
    -- ---- what the robovac said
    -- Whether the robovac had a connection, by Valetudo's word. NULL: the robovac did not say it.
    connection_state      TEXT CONSTRAINT robovac_wifi_level_connection_state_words CHECK (connection_state IN ('connected', 'not_connected')),
    -- The level at which the robovac heard the access point. For a standstill, the median of several. NULL: it gave none.
    rssi_dbm              REAL CONSTRAINT robovac_wifi_level_rssi_dbm_limit CHECK (rssi_dbm BETWEEN -127 AND 20),
    -- The address of the access point's radio. NULL: the robovac gave none.
    access_point_bssid    TEXT CONSTRAINT robovac_wifi_level_access_point_bssid_form CHECK (access_point_bssid GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The frequency band. NULL: the robovac gave none.
    frequency_band        TEXT CONSTRAINT robovac_wifi_level_frequency_band_words CHECK (frequency_band IN ('2.4ghz', '5ghz')),
    created_ms            INTEGER NOT NULL,
    created_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms            INTEGER NOT NULL,
    updated_by            INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The levels of a robovac, in the order of time.
    PRIMARY KEY (robovac_id, measured_ms),
    -- A level from a standstill is of the same robovac.
    FOREIGN KEY (robovac_standstill_id, robovac_id) REFERENCES robovac_standstill (id, robovac_id) ON DELETE RESTRICT,
    -- A level is on a map of its own robovac.
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT,
    -- A place on the map has both numbers and its map.
    CONSTRAINT robovac_wifi_level_place_complete CHECK ((map_x_m IS NULL) = (map_y_m IS NULL) AND (map_x_m IS NULL) = (robovac_map_id IS NULL)),
    -- A level is from a standstill, which has the place, or it has a place of its own.
    CONSTRAINT robovac_wifi_level_has_one_place CHECK ((robovac_standstill_id IS NULL) = (map_x_m IS NOT NULL))
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- what the engine knows of a floor by the robovacs

-- A cell of 0.5m of a robovac's map that the program keeps for the scores: a standstill there never becomes a calibration
-- point. The spot is on the map, because a new line-up must never move a measured place into a spot or out of it. Before a
-- standstill becomes a point, the engine tests it against the spots of each map on the floor, through their line-ups. The
-- program creates spots and never deletes one. The spot's place is the cell's middle, and the engine computes its room from
-- that place. A spot is a kept choice and no computed result, so a map with spots refuses its delete.
CREATE TABLE robovac_survey_spot (
    -- The map of the spot.
    robovac_map_id          INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE RESTRICT,
    -- The column of the spot's cell in the map's grid of cells of 0.5m.
    half_meter_cell_x_index INTEGER NOT NULL,
    -- The row of the spot's cell in that grid.
    half_meter_cell_y_index INTEGER NOT NULL,
    created_ms              INTEGER NOT NULL,
    created_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms              INTEGER NOT NULL,
    updated_by              INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A cell of a map is a survey spot one time.
    PRIMARY KEY (robovac_map_id, half_meter_cell_x_index, half_meter_cell_y_index)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- the room offsets

-- One computation of the room offsets. A room offset is how far the solver's answers in a room are from the robovac's own
-- places there on average, and the solver moves each later answer in that room by that much. A batch holds the offset of
-- each room, from each standstill that counted at that time.
--
-- The engine keeps the newest 20 batches. When a person undoes the room offsets, the engine retires each batch, and it
-- keeps the batches of the newest 5 such undos. The engine still creates no new batch from the standstills of a retired
-- one. The batch in use is the newest one that is not undone and not retired.
--
-- The solver applies the batch in use only while a setting of the house says that the room offsets are on. It applies
-- no offset in a room where the later answers were worse with the batches. The engine computes those rooms from the
-- standstills and the batches, at its start and after each clean.
CREATE TABLE robovac_room_offset_batch (
    -- The key of the row. It is the batch's version: the id of a new batch is higher than each id before it, also after a
    -- delete.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The time of the batch's newest standstill. Each later standstill judges the batch.
    newest_standstill_ms INTEGER NOT NULL,
    -- The count of standstills that the batch was computed from.
    standstill_count     INTEGER NOT NULL CONSTRAINT robovac_room_offset_batch_standstill_count_limit CHECK (standstill_count >= 0),
    -- A digest of the ids of the standstills that the batch was computed from, and of the line-ups of their maps. Where
    -- both are equal, the engine creates no new batch. The batch references none of them: its rows in `robovac_room_offset`
    -- are the result, and no query asks for its standstills.
    standstills_digest   TEXT NOT NULL CONSTRAINT robovac_room_offset_batch_standstills_digest_form CHECK (length(standstills_digest) = 64 AND standstills_digest NOT GLOB '*[^0-9a-f]*'),
    -- 1: a person undid this batch alone, and the one before it is in use. The next batch takes its standstills again,
    -- which a retired batch does not allow. No query asks when.
    undone               INTEGER NOT NULL DEFAULT 0 CHECK (undone IN (0, 1)),
    -- The time at which a person undid the room offsets, and the engine retired the batch. NULL: it is not retired.
    retired_ms           INTEGER,
    created_ms           INTEGER NOT NULL,
    created_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms           INTEGER NOT NULL,
    updated_by           INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT
) STRICT;

-- The offset of one room in one batch, or why the room has none.
CREATE TABLE robovac_room_offset (
    -- The batch.
    robovac_room_offset_batch_id INTEGER NOT NULL REFERENCES robovac_room_offset_batch (id) ON DELETE CASCADE,
    -- The room.
    room_id                      INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- 'waiting': too few standstills, cells or cleans. 'disagree': the cells disagree. 'close': the answer is
    -- close already. 'ready': the solver moves each answer in the room by the two offset columns.
    offset_status                TEXT NOT NULL CONSTRAINT robovac_room_offset_offset_status_words CHECK (offset_status IN ('waiting', 'disagree', 'close', 'ready')),
    -- The x of the offset that the solver adds to each answer in the room. An offset has no z, because a robovac never
    -- measures at two heights. NULL: the status is not 'ready'.
    offset_x_m                   REAL,
    -- The y of that offset.
    offset_y_m                   REAL,
    -- The length of the offset before its limit. Where it is longer than the offset in the two columns above, the limit cut
    -- the offset. NULL: the status is 'waiting'.
    unlimited_offset_m           REAL CONSTRAINT robovac_room_offset_unlimited_offset_m_limit CHECK (unlimited_offset_m >= 0),
    -- How much the cells of the room disagree about the offset. NULL: the status is 'waiting'.
    cell_disagreement_m          REAL CONSTRAINT robovac_room_offset_cell_disagreement_m_limit CHECK (cell_disagreement_m >= 0),
    -- The median distance between the solver's answer and the robovac's place in the room.
    median_error_m               REAL NOT NULL CONSTRAINT robovac_room_offset_median_error_m_limit CHECK (median_error_m >= 0),
    -- The count of standstills in the room that the offset was computed from.
    standstill_count             INTEGER NOT NULL CONSTRAINT robovac_room_offset_standstill_count_limit CHECK (standstill_count >= 1),
    -- The count of cells in the room that have such a standstill.
    cell_count                   INTEGER NOT NULL CONSTRAINT robovac_room_offset_cell_count_limit CHECK (cell_count >= 1),
    -- The count of cleans that gave such a standstill.
    clean_count                  INTEGER NOT NULL CONSTRAINT robovac_room_offset_clean_count_limit CHECK (clean_count >= 1),
    created_ms                   INTEGER NOT NULL,
    created_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms                   INTEGER NOT NULL,
    updated_by                   INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A batch has one result for each room.
    PRIMARY KEY (robovac_room_offset_batch_id, room_id),
    -- The solver adds an offset that is ready, and no other one has numbers.
    CONSTRAINT robovac_room_offset_offset_and_status
        CHECK ((offset_status = 'ready') = (offset_x_m IS NOT NULL) AND (offset_x_m IS NULL) = (offset_y_m IS NULL)),
    -- With too few standstills there is no result yet. Each other status has both numbers.
    CONSTRAINT robovac_room_offset_unlimited_offset_and_status
        CHECK ((offset_status = 'waiting') = (unlimited_offset_m IS NULL)
               AND (unlimited_offset_m IS NULL) = (cell_disagreement_m IS NULL))
) STRICT, WITHOUT ROWID;

-- ====================================================================== 20. The upgrade from the pre-engine version
-- The pre-engine version of PadSpan HA kept its data in store files of Home Assistant. When a home installs this version
-- over it, the upgrade reads those files one time and creates the rows of this database. These three tables serve that
-- upgrade alone, and a later version of the schema drops them.

-- One row for each store file of the pre-engine version that the upgrade read.
--
-- The upgrade runs one time, in one transaction, into a database with no other row. After a stop halfway the database
-- is empty, and the next start begins again. The upgrade never reads a file again that has a row here.
CREATE TABLE upgrade_store_file (
    -- The name of the store file, such as `padspan_ha.fabric`.
    store_file_name TEXT PRIMARY KEY,
    -- The SHA-256 hash of the file's bytes, as 64 hexadecimal digits.
    sha256          TEXT NOT NULL CONSTRAINT upgrade_store_file_sha256_form CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    -- 'read': the upgrade read the file. The rows of `upgrade_note` name each record that it omitted or changed.
    -- 'unreadable': nothing could read the file, and the upgrade created no row from it.
    result          TEXT NOT NULL CONSTRAINT upgrade_store_file_result_words CHECK (result IN ('read', 'unreadable')),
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
    -- The number of the note in its file, from 0.
    note_number     INTEGER NOT NULL CONSTRAINT upgrade_note_note_number_limit CHECK (note_number >= 0),
    -- The type of record, by the engine's word, such as 'room_outline'.
    record_type     TEXT NOT NULL CONSTRAINT upgrade_note_record_type_limit CHECK (length(record_type) BETWEEN 1 AND 60),
    -- The key that the record had in the store file. NULL: it had none.
    pre_engine_key  TEXT,
    -- What the upgrade did with the record and why, such as 'color_not_readable'. It is the id of the sentence that a screen
    -- shows. The three columns below hold the values in that sentence.
    note_type       TEXT NOT NULL CONSTRAINT upgrade_note_note_type_form CHECK (note_type GLOB '[a-z]*' AND note_type NOT GLOB '*[^a-z0-9_]*'),
    -- The name of the thing, such as a room's, for a person who reads the report. NULL: it had none.
    record_name     TEXT,
    -- The value in the old file. NULL: the sentence needs none.
    old_value       TEXT,
    -- The value in the new row. NULL: the sentence needs none, or the upgrade created no row.
    new_value       TEXT,
    created_ms      INTEGER NOT NULL,
    created_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms      INTEGER NOT NULL,
    updated_by      INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- The notes about a file have the numbers of their order.
    PRIMARY KEY (store_file_name, note_number)
) STRICT, WITHOUT ROWID;

-- One key by which Home Assistant knows a thing of the pre-engine version, with the row that the thing has now. The bridge
-- gives each entity its new unique id by it. The entity keeps its entity id, so no automation that uses an entity changes.
--
-- An automation, a script or a dashboard can also hold such a key itself, because the events, the scans of tags and one
-- attribute of the pre-engine version carried it. While a device has its row here, the bridge sends the old key and accepts
-- it. The screen shows each reference that it finds and what it becomes. When a person agrees, the client saves the new
-- references in Home Assistant, and the engine deletes the rows of that device in the same step. From then on, the bridge
-- sends the `id`. Part 7.10 of `docs/07_UPGRADE.md` gives the steps.
CREATE TABLE upgrade_key (
    -- The table that holds the new row, by its name in this schema.
    table_name     TEXT NOT NULL,
    -- Where Home Assistant can hold the key. 'unique_id': in the unique id of an entity. 'event': in the data of an event,
    -- and in the id of a tag that the bridge creates from it. 'attribute': in an attribute of a tracker or a sensor.
    key_type       TEXT NOT NULL CONSTRAINT upgrade_key_key_type_words CHECK (key_type IN ('unique_id', 'event', 'attribute')),
    -- The key, as the pre-engine version wrote it.
    pre_engine_key TEXT NOT NULL,
    -- The `id` of the new row. It is no foreign key, because it can be the `id` of a row of several tables.
    table_row_id   INTEGER NOT NULL,
    created_ms     INTEGER NOT NULL,
    created_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    updated_ms     INTEGER NOT NULL,
    updated_by     INTEGER NOT NULL REFERENCES author (id) ON DELETE RESTRICT,
    -- A key names one thing at one place.
    PRIMARY KEY (table_name, key_type, pre_engine_key)
) STRICT, WITHOUT ROWID;
