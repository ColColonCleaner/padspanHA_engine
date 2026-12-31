-- The PadSpan engine's database, schema version 22. This one script makes each table, each index and each trigger.
--
-- The parts of the script, in order:
--    1. The acts that a person can take back
--    2. The house: the floors, the rooms and their walls
--    3. The floorplans: the images of a floor, and what a person draws on them
--    4. The barriers of a floor: its walls for a signal, its doors and its windows
--    5. The devices
--    6. The identifiers of a device
--    7. The receivers
--    8. The persons
--    9. The Home Assistant entities: what a person set for them, the presets, the lights that PadSpan switches, and what
--       the relay wizard built
--   10. The calibration
--   11. The history
--   12. The captures
--   13. The accuracy scores and the learning
--   14. The subzones
--   15. The guests
--   16. The presence automations
--   17. The ingest rules
--   18. The 3D house
--   19. The settings
--   20. The robovacs
--   21. The upgrade from the pre-engine version
--
-- Rules that hold in each table:
--
--   What gets a table or a column.
--     Something reads each fact here, or a person set it. A value that other rows give is a query, and a value that
--     the engine computes in a moment lives in its memory. A later function adds its own column.
--     A fact with one value for a row is a column of that row. A group of facts is a table of its own in two cases:
--     other rows belong to the group, or it has more than three facts that come and go as one and that most rows lack.
--     Such a table has its parent's `id` as its key, and no row says that the group is absent. An image or another large
--     value has a table of its own too, because SQLite writes a whole row again when one column of it changes.
--
--   Names.
--     A table's name starts with the part of the application that the table belongs to, such as `floorplan_`.
--     A column's name spells each word whole, and it ends with its unit where it has one.
--     One word names one thing:
--       floorplan    an image of one floor
--       flat view    the house from above on a screen, with the marks of its things
--       placement    the place, the size and the turn of a floorplan or of a robovac's map in the house
--       line-up      the act that gives a floorplan or a robovac's map its placement, by a person or by the engine
--       outline      the closed line round a room or a subzone, and a `corner` is a point of it
--       wall         one straight side of a room
--       barrier      a line on a floor on which something stands, such as a door or a built wall
--       built wall   a barrier that weakens a signal and has no opening. It is drawn apart from the walls of the rooms
--       entity       an entity of Home Assistant
--       report       one item of a feed: what one receiver heard of one address at one time. No text calls it a reading
--       level        the strength of a signal. A column that holds one says `rssi`, the radio standard's own word
--       visit        one sender at one spot, in the radio model
--       outing       one way of a robovac from its start to its end: a clean, a mapping pass or a room location run
--       standstill   a time in which a robovac stood at one place
--       offset       a value that the engine adds to a level or to an answer
--       correction   the fit of a floorplan to a room scan, and nothing else
--       map          a robovac's own map, and nothing else
--       segment      an area of a robovac's map that the robovac cleans as one
--       tag          a device that moves with a person, a guest or a robovac
--       beacon       a device that lies at one place. `Beacon program` is the name of a feature: it measures a robovac's tag
--       alarm        a state that needs a person now, such as smoke, or a tag that fell off a robovac
--       alert        a message that goes to a person when a device moves
--       notice       a text on a screen that a person can dismiss
--       tip          a notice about a feature of PadSpan or about its accuracy, which the client's own list names
--       span         a time with a start and an end
--     A span that runs has NULL in `end_ms`, except in the history: a history span has the last known time there, and
--     the live state in memory knows whether it runs.
--     A column that says who or what did a thing holds the word 'person' for whoever used the screen. That is no row of
--     `person`, which holds the persons of Home Assistant.
--
--   Ids and names.
--     `id` is the one key of a row, an INTEGER that SQLite gives. It never changes. A client, the bridge, a file
--     and a Home Assistant entity name the row by it too, so no row has a second key of PadSpan's own.
--     Each `id` has AUTOINCREMENT, so SQLite never gives the `id` of a deleted row to a new one. A restore of an older
--     file takes rows away too. So at a restore, the engine raises each counter in `sqlite_sequence` to the counter of
--     the file that it replaces, or by a large step where nothing can read that file. Home Assistant, the bridge and a
--     client then never find another thing under an `id` that they hold. A table with one row has the key 1.
--     An id that another system makes is TEXT in a column with that system's name, such as `home_assistant_area_id`, or
--     with `vendor_` where the maker of a robovac made it. It is no foreign key, because the other system owns it.
--     `name` is the text that a screen shows for a thing. It can change. No row and no client uses it as a key. It has 1
--     character or more, up to the limit of its table, and a thing that a person gave no name has NULL. A floor and a room
--     always have a name: where a person gave none, the engine writes the name that Home Assistant gives, and keeps the
--     two equal.
--     A relation between two rows is a foreign key. No table joins by a name.
--
--   Home Assistant's entities.
--     Each entity that PadSpan uses is a row of `entity`, and each other table names it by a link to that row. When Home
--     Assistant gives an entity a new id, the engine writes it in that one row. A new id never changes the domain, the
--     part before the dot, and a trigger holds that. A link that takes entities of some domains alone says so. Where a row
--     makes PadSpan switch an entity with no person present, that is a security rule: the row repeats `entity.domain` in a
--     column, a CHECK lists the domains, and the link holds both. At each other such link, the engine tests the domain at
--     the save. A column of `entity` itself that belongs to one domain has a CHECK.
--
--   Places.
--     The house has one frame, in metres, and each place in the house is stored in it one time. Two kinds of place are
--     stored where something measured them, and the engine computes the house's place from them:
--       - a place on an image, as a fraction of it: the two ends of a known length, what a file gave, what an AI proposed
--       - a place on a robovac's own map, in metres from the map's origin (`map_x_m` and `map_y_m`): what the robovac
--         recorded. The line-up of the map gives the place in the house, so a better line-up corrects each of them.
--     A row that is a place itself, such as a corner or a calibration point, has `x_m` and `y_m`. A thing that
--     has a place among its other facts has `placed_x_m` and `placed_y_m`, and the solver's answer has `solved_`.
--     The height of a whole thing above its floor is `height_above_floor_m`. The solver's height is `z_m`, and it counts
--     from the house's zero level. Each other column that ends in `height_m` is a size, or the height of one part, and its
--     comment says from where the height counts.
--     `drawn_on_floorplan_id` names the floorplan on which a person drew the thing or put it. The link holds the floor
--     too, so the thing goes with the floorplan to another floor. NULL: a person put the thing in the house itself, or that
--     floorplan went. On a floorplan whose place is provisional, each such place is made up, and no solve reads it.
--
--   The order of the columns.
--     First `id`. Then the links to the rows that the row belongs to. Then the name and the
--     type. Then the row's own facts in groups of one function, each group under one comment line of dashes.
--     Then what the engine computes and keeps. Last the times of the row's life: `created_ms`, `updated_ms`
--     and `retired_ms`. In a group, `x` comes before `y` and `z`, and a start comes before its end.
--
--   Descriptions.
--     Each table and each column has a comment directly above it. It says what the row and the column mean.
--     A column that can be NULL says what NULL means. Where columns are NULL together, the first one of them or the
--     group's line says it, such as the x of a place for its y.
--
--   Types and units.
--     Each table is STRICT, so a column holds its declared type alone (SQLite 3.37.0 and later).
--     A time is an INTEGER of milliseconds since 1970-01-01 UTC, in a column that ends in `_ms`.
--     A length is a REAL in metres (`_m`), in each table. The engine rounds a length that it computes to 0.001m.
--     A place on a floorplan's image is a REAL, a fraction of the image's width or height (`_fraction`). x counts from the
--     left edge and y from the top edge. On the image it is from 0 to 1. A mark in the margin of an extension lies outside
--     these limits after the undo of the extension, and it stays right.
--     An angle is a REAL in degrees (`_degrees`). The turn and the shear in the placement of a floorplan, and the turn of a
--     robovac's map, are in radians (`_radians`), because the engine computes each place on it through them.
--     A duration that a person sets is in seconds (`_s`). A duration that the engine measures is an INTEGER in
--     milliseconds (`_ms`), as a time is.
--     A signal level that a receiver measured is a REAL in dBm (`_dbm`). The engine rounds a mean and a median to
--     0.1dBm. A power that a sender states about itself is a whole number of dBm.
--     An id that has a written form is TEXT in that form. A Bluetooth address is `AA:BB:CC:DD:EE:FF` in upper case. A
--     UUID has 36 characters with its hyphens, in lower case. A hash, a key and an Eddystone id are hexadecimal
--     digits in lower case. A BLOB holds raw data alone.
--     A colour is TEXT in the form `#rrggbb`, in lower case.
--     A text has 1 character or more. The engine cuts a text from a radio, a feed or a file at its column's limit.
--     A switch is an INTEGER of 0 or 1.
--     A `list_position` is an order alone. Two rows can hold one number, and the row with the smaller key is then first.
--     An `outline_position` and a `line_position` are the place of a point in its outline or its line, from 0. The engine
--     writes the points of a line whole.
--     An outline has three corners or more, or exactly two. An outline with two is a circle: the corner at the position 0
--     is its centre, and the corner at the position 1 is a point on the circle. No other outline can have two corners,
--     because a closed line with two corners has no area. One function of the engine gives the outline of a room or a
--     subzone to each reader, and it makes the circle there. A move of the centre moves both corners.
--     The engine refuses to delete a corner of an outline with three, because the two that stay would be a circle.
--
--   Rows that stay.
--     A row of `floor`, `room`, `receiver`, `robovac`, `robovac_map`, `robovac_segment`, `robovac_outing` or
--     `robovac_standstill` stays while the history, the calibration or another thing of the house names it. Its links refuse
--     the delete, and the engine sets `retired_ms` where the table has it. A person can delete a row that nothing of this
--     kind names, such as a room that the house never used. Then its own parts go with it, such as the walls of a room, and
--     so does what the engine learns or computes again, such as a cell that a robovac reached. A choice that the engine
--     keeps, such as a survey spot, is no such result, so it refuses the delete.
--     A link to a retired floor or room counts as no floor or no room, until the row comes back. A list of rooms is
--     the exception, such as the rooms of an alert: a retired room stays in its list and matches nothing. So a list
--     never becomes empty by it, because an empty list stands for each room.
--     An index stands where a query needs it, or where a delete searches a large table.
--
--   What a delete takes along.
--     A link takes a row along (`CASCADE`) in two cases alone. The row is a part of a thing that only a person deletes,
--     such as a corner of a subzone. Or the row is a result that the engine makes again, such as a learned level.
--     The engine itself deletes a device that nobody identified, an address, an entity that nothing names, and an old act.
--     No delete of these takes a person's work or a measured history along: those links refuse it (`RESTRICT`), and so do
--     the links to a person and to a receiver. So the engine's code first deletes each such kind of row by its name. A kind
--     that the code forgets gives an error, and nothing goes with no word.
--     A link becomes empty (`SET NULL`) where the row stays true without it.
--     No trigger deletes a person's work or changes it. The comments of `floorplan` and `device` give the steps of the two
--     deletes that touch the most. Part 4.5.4 of `docs/04_DATABASE.md` gives each other one.
--
--   What an undo needs.
--     An act that a person can take back is a row of `undo_act`. Part 1 gives the form. A row that such an act removed
--     stays, with a link to the act in `set_aside_undo_act_id`, and each reader skips it. Four acts have a form of their
--     own, because an undo needs other facts there: the extension of an image (`floorplan_extension`), a batch of
--     room offsets, where the person goes back to the batch before (`robovac_room_offset_batch`), the line-up of a
--     robovac's map, where the person goes back to the line-up before (`robovac_map_placement`), and the slider for the
--     points of a robovac, which goes back to the setting before (`robovac.calibration_points_setting_before_apply`).
--     The undo of a session of the AI also reads `floorplan_ai_suggestion.before_facts`.
--
--   Rules in the schema.
--     A word list, a limit and a rule over several columns are a CHECK with a name. An error gives the name, and
--     ALTER TABLE can replace such a CHECK (SQLite 3.53.0 and later).
--     Where a table holds the facts of one type of its parent alone, it repeats the type in a column with one possible
--     value, and its link holds the type too. A row for a parent of another type is then impossible.
--     A trigger runs AFTER its statement. Each link names what it does at a delete.

-- ====================================================================== 1. The acts that a person can take back

-- One act of a person that the person can take back. The undo writes back what the act changed, and then the row goes. The
-- engine keeps the newest 20 acts of the Cleanup card, the newest 10 answers to what the robovac found, the newest act of
-- the setup, the last correction of each floorplan, the newest session of each type of the AI, and a move of a floorplan's
-- things for 10 minutes. Before an older act goes, the engine deletes each row that the act set aside. The links of those
-- rows refuse the delete of the act, so an undo that forgets one of them loses nothing.
CREATE TABLE undo_act (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the person did. 'floorplan_correction': corrected a floorplan from a room scan, or lined a scan up with a
    -- floorplan. 'floorplan_ai_session': took over what an AI proposed in one session. 'receiver_setup': put each receiver
    -- into its room, in the setup. The others are acts of the Cleanup card. 'receiver_move': moved a receiver to the place
    -- that the robovac's standstills give. 'receiver_levels_set_aside': set the older levels of a receiver aside.
    -- 'point_weight': counted calibration points less. 'point_move': moved them. 'point_removal': deleted them.
    -- 'robovac_finding_answer': answered a question about a way between two rooms, and the answer changed the barriers there
    -- (`robovac_finding_answer`). 'floorplan_things_move': gave the things on a floorplan to another one of the floor,
    -- before the delete of the first. A person can take that back for 10 minutes, also after the delete.
    act_type                TEXT NOT NULL CONSTRAINT undo_act_act_type_words CHECK (act_type IN ('floorplan_correction', 'floorplan_ai_session', 'receiver_setup',
                                     'receiver_move', 'receiver_levels_set_aside', 'point_weight', 'point_move', 'point_removal',
                                     'robovac_finding_answer', 'floorplan_things_move')),
    -- A correction alone: the floorplan that it changed, or the scan's floorplan where the person lined the scan up and no
    -- floorplan changed its size. A new correction of the floorplan takes the place of the one before.
    -- NULL: another act.
    corrected_floorplan_id  INTEGER UNIQUE REFERENCES floorplan (id) ON DELETE CASCADE,
    -- A session of the AI alone: the session. Its suggestions say what each change was for. NULL: another act.
    floorplan_ai_session_id INTEGER UNIQUE REFERENCES floorplan_ai_session (id) ON DELETE CASCADE,
    -- A move of a floorplan's things alone: the floorplan that took them. NULL: another act.
    target_floorplan_id     INTEGER REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The time of the act.
    acted_ms                INTEGER NOT NULL,
    CONSTRAINT undo_act_correction_names_floorplan CHECK ((act_type = 'floorplan_correction') = (corrected_floorplan_id IS NOT NULL)),
    CONSTRAINT undo_act_move_names_target CHECK ((act_type = 'floorplan_things_move') = (target_floorplan_id IS NOT NULL)),
    CONSTRAINT undo_act_ai_session_names_session CHECK ((act_type = 'floorplan_ai_session') = (floorplan_ai_session_id IS NOT NULL))
) STRICT;

-- One thing that an act changed, with its state from before. The undo puts a place back only while it is still as the act
-- left it, and it skips a place that a person changed since. An outline and a line go back whole or not at all: where one
-- point of it changed since, the undo skips each point of it. A wall that it makes again takes the room's colour. A row
-- goes with its thing, because a thing that went has nothing to put back.
--
-- An act of the type 'floorplan_things_move' has a row for each place on the first floorplan, also where the place is the
-- same before and after. The undo changes a thing only while the thing is on `undo_act.target_floorplan_id`. The first
-- floorplan is usually gone by then, and the undo takes the thing off the other one. A thing from a floorplan with a
-- provisional place had no real place, so it has none before the act, and the undo takes its place away.
--
-- An answer to a finding of a robovac changes no barrier in place. It sets the old barrier aside and makes new ones. A new
-- one has a change for each of its points with no place before, and the undo deletes it whole. The undo is refused while a
-- later act set such a new barrier aside, and the screen names that act.
CREATE TABLE undo_act_change (
    -- The act.
    undo_act_id                  INTEGER NOT NULL REFERENCES undo_act (id) ON DELETE CASCADE,
    -- The number of the change in the act's order, from 0.
    change_number                INTEGER NOT NULL CONSTRAINT undo_act_change_change_number_limit CHECK (change_number >= 0),
    -- ---- the changed thing: exactly one of the eight. NULL in each other one of them.
    -- The room. The change is one corner of its outline.
    room_id                      INTEGER REFERENCES room (id) ON DELETE CASCADE,
    -- The subzone. The change is one corner of its outline.
    subzone_id                   INTEGER REFERENCES subzone (id) ON DELETE CASCADE,
    -- The barrier. The change is one point of its line.
    floor_barrier_id             INTEGER REFERENCES floor_barrier (id) ON DELETE CASCADE,
    -- The entity. The change is its place, or one point of its run of lights.
    entity_id                    INTEGER REFERENCES entity (id) ON DELETE CASCADE,
    -- The receiver. The change is its place, or the time from which its levels count.
    receiver_id                  INTEGER REFERENCES receiver (id) ON DELETE CASCADE,
    -- The device. The change is its place (`device_place`).
    device_id                    INTEGER REFERENCES device (id) ON DELETE CASCADE,
    -- The calibration point. The change is its place or its weight.
    calibration_point_id         INTEGER REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The piece of the 3D house. The change is its place.
    house3d_piece_id             INTEGER REFERENCES house3d_piece (id) ON DELETE CASCADE,
    -- The place of the point in its outline or its line. NULL: the thing is one place.
    line_position                INTEGER CONSTRAINT undo_act_change_line_position_limit CHECK (line_position >= 0),
    -- ---- the place before the act. NULL in the x and the y: the act made the point or gave the thing its place, or it
    -- ---- changed no place.
    -- The floor of the place. NULL: the thing has no floor.
    before_floor_id              INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    before_x_m                   REAL,
    -- The y of the place in the house.
    before_y_m                   REAL,
    -- The floorplan on which the thing was. The undo writes the link back where that floorplan is still on the floor of the
    -- place. NULL: it was on no floorplan, or that floorplan went.
    before_drawn_on_floorplan_id INTEGER REFERENCES floorplan (id) ON DELETE SET NULL,
    -- `room.outline_made_by` before the act, at the first corner of a room. So a box of the starter house is one again
    -- after the undo. NULL: the change is no first corner, or the room had no outline.
    before_outline_made_by       TEXT CONSTRAINT undo_act_change_before_outline_made_by_words CHECK (before_outline_made_by IN ('person', 'import', 'starter_house')),
    -- ---- the place as the act left it. NULL in the x and the y: the act removed the point, or it changed no place.
    -- The floor of the place. NULL: the thing has no floor.
    after_floor_id               INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    after_x_m                    REAL,
    -- The y of the place in the house.
    after_y_m                    REAL,
    -- ---- the other two facts that an act changes
    -- The weight of a calibration point before the act. NULL: the act changed no weight.
    before_weight                REAL CONSTRAINT undo_act_change_before_weight_limit CHECK (before_weight > 0 AND before_weight <= 10),
    -- `receiver.calibration_start_ms` before an act of the type 'receiver_levels_set_aside'. NULL: the column was empty,
    -- or the act has another type.
    before_calibration_start_ms  INTEGER,
    PRIMARY KEY (undo_act_id, change_number),
    CONSTRAINT undo_act_change_names_one_thing
        CHECK ((room_id IS NOT NULL) + (subzone_id IS NOT NULL) + (floor_barrier_id IS NOT NULL) + (entity_id IS NOT NULL)
               + (receiver_id IS NOT NULL) + (device_id IS NOT NULL) + (calibration_point_id IS NOT NULL) + (house3d_piece_id IS NOT NULL) = 1),
    CONSTRAINT undo_act_change_point_has_position
        CHECK (CASE WHEN before_x_m IS NULL AND after_x_m IS NULL THEN line_position IS NULL
                    WHEN room_id IS NOT NULL OR subzone_id IS NOT NULL OR floor_barrier_id IS NOT NULL THEN line_position IS NOT NULL
                    WHEN entity_id IS NOT NULL THEN 1
                    ELSE line_position IS NULL END),
    CONSTRAINT undo_act_change_places_complete
        CHECK ((before_x_m IS NULL) = (before_y_m IS NULL) AND (after_x_m IS NULL) = (after_y_m IS NULL)
               AND (before_floor_id IS NULL OR before_x_m IS NOT NULL) AND (after_floor_id IS NULL OR after_x_m IS NOT NULL)),
    CONSTRAINT undo_act_change_outline_maker_needs_first_corner
        CHECK (before_outline_made_by IS NULL OR (room_id IS NOT NULL AND line_position = 0 AND before_x_m IS NOT NULL)),
    CONSTRAINT undo_act_change_states_a_change
        CHECK (before_x_m IS NOT NULL OR after_x_m IS NOT NULL OR before_weight IS NOT NULL OR receiver_id IS NOT NULL),
    CONSTRAINT undo_act_change_weight_needs_point CHECK (before_weight IS NULL OR calibration_point_id IS NOT NULL),
    CONSTRAINT undo_act_change_calibration_start_needs_receiver CHECK (before_calibration_start_ms IS NULL OR receiver_id IS NOT NULL)
) STRICT, WITHOUT ROWID;
-- The changes of a calibration point, for its delete. The engine deletes many points in one transaction.
CREATE INDEX undo_act_change_by_calibration_point ON undo_act_change (calibration_point_id) WHERE calibration_point_id IS NOT NULL;
-- The changes of a device, for its delete. The retention deletes many devices, and few of them have a change.
CREATE INDEX undo_act_change_by_device ON undo_act_change (device_id) WHERE device_id IS NOT NULL;

-- A floorplan whose place an act changed, with the place from before: the corrected floorplan and each scan that the
-- correction laid on its rooms, or each floorplan that a session of the AI measured or moved. The undo writes the places
-- back, and it deletes the tie-ins that have the act's time. The undo of a correction is refused where the corrected
-- floorplan's `placed_ms` is later than the act, because a person then moved the floorplan or measured it again. Each other
-- floorplan with such a later time keeps its place, and the undo goes on.
--
-- The undo is refused too where the floorplan's place from before is provisional and a calibration point stands on the
-- floorplan, because its metres rest on the act. The screen names the points, and a person deletes them first. The
-- engine then deletes the points of the floorplan that an act set aside for good.
CREATE TABLE undo_act_floorplan_placement (
    -- The act.
    undo_act_id                     INTEGER NOT NULL REFERENCES undo_act (id) ON DELETE CASCADE,
    -- The floorplan.
    floorplan_id                    INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The floor of the floorplan before the act. NULL: it had none.
    before_floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- ---- the place before the act, as the `placed_` columns of `floorplan` hold it
    -- The x of the place in the house of the image's top left corner.
    before_origin_x_m               REAL NOT NULL,
    -- The y of the place in the house of the image's top left corner.
    before_origin_y_m               REAL NOT NULL,
    -- The length in the house of the image's whole width.
    before_width_m                  REAL NOT NULL CONSTRAINT undo_act_floorplan_placement_before_width_m_limit CHECK (before_width_m > 0),
    -- The length in the house of the image's whole height.
    before_height_m                 REAL NOT NULL CONSTRAINT undo_act_floorplan_placement_before_height_m_limit CHECK (before_height_m > 0),
    -- The turn of the image in the house.
    before_rotation_radians         REAL NOT NULL,
    -- The slant of the image's vertical axis against its horizontal axis.
    before_shear_radians            REAL NOT NULL,
    -- 1: the place before the act was provisional.
    before_placement_is_provisional INTEGER NOT NULL CHECK (before_placement_is_provisional IN (0, 1)),
    PRIMARY KEY (undo_act_id, floorplan_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 2. The house

-- One storey of the house.
CREATE TABLE floor (
    -- The key of the row.
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The Home Assistant floor that the floor stands for, by Home Assistant's id. NULL: the floor stands for no
    -- Home Assistant floor. The live input says whether Home Assistant still has that floor.
    home_assistant_floor_id     TEXT CONSTRAINT floor_home_assistant_floor_id_limit CHECK (length(home_assistant_floor_id) BETWEEN 1 AND 255),
    -- The name of the floor.
    name                        TEXT NOT NULL CONSTRAINT floor_name_limit CHECK (length(name) BETWEEN 1 AND 80),
    -- ---- the place of the floor in the house
    -- The storey number: 0 is the ground floor, and a basement is below 0. The engine writes it again at each change of the
    -- floors in Home Assistant: by their levels when each floor there has one, or else by their names and their order.
    storey_number               INTEGER NOT NULL CONSTRAINT floor_storey_number_limit CHECK (storey_number BETWEEN -1000 AND 1000),
    -- The height from this floor's finished surface to the next floor's finished surface. NULL: the default.
    storey_height_m             REAL CONSTRAINT floor_storey_height_m_limit CHECK (storey_height_m BETWEEN 1.5 AND 100),
    -- The height of this floor's surface above the house's zero level. NULL: the engine computes it as the sum
    -- of the heights of the floors below.
    base_elevation_m            REAL CONSTRAINT floor_base_elevation_m_limit CHECK (base_elevation_m BETWEEN -50 AND 500),
    -- ---- the look in the 3D house
    -- The colour of the floor's outside walls. NULL: the default colour.
    house3d_outside_wall_colour TEXT CONSTRAINT floor_house3d_outside_wall_colour_form CHECK (house3d_outside_wall_colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- 1: a person chose that the drawn house shows this floor alone. One floor at most has it. No floor has it: each shows.
    shown_alone                 INTEGER NOT NULL DEFAULT 0 CHECK (shown_alone IN (0, 1)),
    -- ---- the life of the row
    -- The time at which the floor left the house. NULL: the floor is in use.
    retired_ms                  INTEGER
) STRICT;
-- One floor at most shows alone.
CREATE UNIQUE INDEX floor_shown_alone ON floor (shown_alone) WHERE shown_alone = 1;
-- One floor in use stands for a floor of Home Assistant. Home Assistant makes the id from the name, so a new floor with the
-- name of a deleted one gets its id, as at a room.
CREATE UNIQUE INDEX floor_home_assistant_floor ON floor (home_assistant_floor_id) WHERE retired_ms IS NULL;

-- One room of the house: a named area of one floor. A room has one outline at most, in the house, in metres. Each
-- floorplan of the floor shows that outline through its own place in the house. The room has its walls in `room_wall`, and
-- the corners of those walls are the outline.
--
-- The floor of a room is the floor of its area in Home Assistant. Where a person gives the room another floor in PadSpan,
-- also through its floorplan, the bridge first writes that floor into the area. So the two never differ. When the floor
-- changes, the engine first empties `drawn_on_floorplan_id` of the room and of each subzone in it, because the floorplan
-- stays on its floor. Then it writes the floor of the room, and the subzones go along by their link. The outline keeps its
-- x and its y, because each floor has the same frame. In the same transaction, each thing that stands inside the outline
-- or on one of its sides gets the new floor too: the receivers, the beacons, the entities, the doors and windows, and the
-- furniture.
--
-- Home Assistant can give an area no floor. In a home with one floor, the room is on that one. In each other home, the room
-- has no floor until a person draws it or gives it one. Each floorplan then offers it, and it takes part in no rule that
-- compares floors. A room that the upgrade knows by an old name alone has no floor either.
--
-- A join of rooms gives the outline round all of them to the room that stays. The room that goes is retired, and three
-- things happen to the rows that name it:
--   - What holds from now on names the room that stays: the receivers, the devices that are in it or that a person assigned
--     to it, the players, the subzones, the segments of a robovac, the rooms in a preset, and the calibration points. A list
--     of rooms, such as the rooms of an alert, names it one time. The rule for the room's lights moves where the room that
--     stays has none.
--   - What was true at a time keeps the retired room, and a screen shows its name of then: the history, the captures, the
--     rooms of an outing, the scores, and the answers to a finding.
--   - What the engine learns again goes: the rows of the `learning_` tables, and the room's offsets by a robovac.
CREATE TABLE room (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the room is on. NULL: no floor is known. Such a room has no outline.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name of the room.
    name                     TEXT NOT NULL CONSTRAINT room_name_limit CHECK (length(name) BETWEEN 1 AND 100),
    -- The Home Assistant area that the room stands for. NULL: the room stands for no area.
    home_assistant_area_id   TEXT CONSTRAINT room_home_assistant_area_id_limit CHECK (length(home_assistant_area_id) BETWEEN 1 AND 255),
    -- The room of ESPresense Companion that the room stands for, by its id there. A new import finds the room by it, also
    -- after a person gave the room another name. NULL: the room stands for none.
    espresense_room_id       TEXT CONSTRAINT room_espresense_room_id_limit CHECK (length(espresense_room_id) BETWEEN 1 AND 120),
    -- ---- the outline
    -- What wrote the outline last. 'person': a person drew it or set it. 'import': a file or another program gave
    -- it. 'starter_house': the starter house made the room as a box from a Home Assistant area, and nothing changed
    -- the box since. NULL: the room has no outline, and so it has no wall.
    outline_made_by          TEXT CONSTRAINT room_outline_made_by_words CHECK (outline_made_by IN ('person', 'import', 'starter_house')),
    -- The floorplan on which a person drew the outline. When the place of that floorplan changes, the engine moves
    -- the outline with it, in the same transaction. NULL: the outline stands on its own, and no floorplan moves it.
    drawn_on_floorplan_id    INTEGER,
    -- ---- the kind of space
    -- 'indoor', 'open' (a deck or a patio under the sky) or 'covered' (a roof over it and open sides), as a person said it.
    -- NULL: nobody said it, and the engine works it out at each read, from the name and from the rooms of the floor above.
    enclosure_type           TEXT CONSTRAINT room_enclosure_type_words CHECK (enclosure_type IN ('indoor', 'open', 'covered')),
    -- ---- the look on the flat view
    -- The colour of the room on the flat view. NULL: the client makes one from the room's `id`.
    flat_view_colour         TEXT CONSTRAINT room_flat_view_colour_form CHECK (flat_view_colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The ground of an outdoor space, which the flat view and the 3D house draw. 'pavers_2ft': grey tiles of
    -- 2ft by 2ft. NULL: the usual ground.
    outdoor_surface          TEXT CONSTRAINT room_outdoor_surface_words CHECK (outdoor_surface IN ('pavers_2ft')),
    -- ---- the look in the 3D house
    -- The ceiling height of the room, where it differs from the floor's height, such as in a hall under a gallery. NULL: the
    -- floor's height.
    house3d_ceiling_height_m REAL CONSTRAINT room_house3d_ceiling_height_m_limit CHECK (house3d_ceiling_height_m BETWEEN 1.5 AND 30),
    -- How far the room's floor is above its floor's surface, for a split level. Below 0: a sunken room. NULL:
    -- level with the floor.
    house3d_floor_raise_m    REAL CONSTRAINT room_house3d_floor_raise_m_limit CHECK (house3d_floor_raise_m BETWEEN -1.5 AND 3 AND abs(house3d_floor_raise_m) >= 0.05),
    -- The material of the room's floor: 'wood', 'light_wood', 'tile', 'stone', 'carpet', 'concrete', or a word
    -- of a later version of the client, as a person chose it. NULL: nobody chose. The room then has the material that a
    -- robovac's newest map gives for its segment, or else the default. The engine works that out at each read.
    house3d_floor_material   TEXT CONSTRAINT room_house3d_floor_material_form CHECK (length(house3d_floor_material) BETWEEN 1 AND 24 AND house3d_floor_material GLOB '[a-z]*' AND house3d_floor_material NOT GLOB '*[^a-z_]*'),
    -- The colour of the room's floor. NULL: the colour of the material.
    house3d_floor_colour     TEXT CONSTRAINT room_house3d_floor_colour_form CHECK (house3d_floor_colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The colour of each wall of the room that has no colour of its own in `room_wall`. NULL: the default colour.
    house3d_wall_colour      TEXT CONSTRAINT room_house3d_wall_colour_form CHECK (house3d_wall_colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- ---- the life of the row
    -- The time at which the room left the house: Home Assistant has its area no more, a person took the room out, or a join
    -- took it in. The room keeps its outline, and a person can bring it back or remove it. NULL: the room is in use.
    retired_ms               INTEGER,
    CONSTRAINT room_outline_needs_floor CHECK (outline_made_by IS NULL OR floor_id IS NOT NULL),
    CONSTRAINT room_floorplan_needs_outline CHECK (drawn_on_floorplan_id IS NULL OR outline_made_by IS NOT NULL),
    -- The parent key of a subzone: a subzone in a room is on the room's floor.
    UNIQUE (id, floor_id),
    -- The link refuses the delete of the floorplan, as each other link of this form does (`floorplan`).
    FOREIGN KEY (drawn_on_floorplan_id, floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE
) STRICT;
-- No two rooms in the house have one name. The letter case makes a difference. A retired room keeps its name and blocks it
-- for no other room.
--
-- A room that comes back is its retired row, with `retired_ms` cleared, and its calibration points and its walls are
-- then its own again. After a join, the points stay with the room that took them. It comes back when a person chooses it.
-- Home Assistant makes the id of an area from its name, so a new area with the name of a deleted one gets its id too, and
-- it can be another place. So the engine makes a new room for it, the screen offers the retired one, and neither an equal
-- name nor an equal id decides.
CREATE UNIQUE INDEX room_name ON room (name) WHERE retired_ms IS NULL;
CREATE UNIQUE INDEX room_home_assistant_area ON room (home_assistant_area_id) WHERE retired_ms IS NULL;
CREATE UNIQUE INDEX room_espresense_room ON room (espresense_room_id) WHERE retired_ms IS NULL;

-- One wall of a room: the straight side from this row's corner to the corner of the next wall round the outline. The last
-- wall ends at the corner of the first one. So the corners of a room's walls, in the order of `outline_position`, are the
-- room's outline in the house. The engine writes three walls or more for a room with an outline, or exactly two rows for a
-- round room: the centre of the circle, and a point on it. The colour of the first row is then that of the whole round wall,
-- and the second row has none.
--
-- A wall is a row with its own id, so a change to one wall changes no other wall. A new corner in a wall makes
-- one new row, and each other wall keeps its id and its colour. The engine writes a changed outline wall by
-- wall, and it never deletes each wall and makes each one new.
CREATE TABLE room_wall (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The room that the wall is a side of.
    room_id          INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- The place of the wall in the order round the outline, from 0. It is an order and no identity: a new wall
    -- before this one gives this one a higher number.
    outline_position INTEGER NOT NULL CONSTRAINT room_wall_outline_position_limit CHECK (outline_position >= 0),
    -- The x of the corner at which the wall starts, in the house.
    corner_x_m       REAL NOT NULL,
    -- The y of that corner.
    corner_y_m       REAL NOT NULL,
    -- The colour of the wall's face in the room, in the 3D house. NULL: `room.house3d_wall_colour`.
    house3d_colour   TEXT CONSTRAINT room_wall_house3d_colour_form CHECK (house3d_colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]')
) STRICT;
-- The walls of a room, in their order. No two walls have one place in it. SQLite tests that after each row, so the engine
-- makes room for a new corner in two statements: the first one moves the later walls far up, and the second one brings each
-- of them to its place.
CREATE UNIQUE INDEX room_wall_by_room ON room_wall (room_id, outline_position);

-- One change to what the house is made of, for a person who asks why a thing went away. The engine writes one row for each
-- act that sets or removes a room, a receiver, a beacon or another placed thing, in the act's own transaction. It keeps the
-- newest 200. No screen shows them, and no function decides by them.
CREATE TABLE house_change (
    -- The key of the row.
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The time of the change.
    changed_ms     INTEGER NOT NULL,
    -- The act, by the engine's word, such as 'device_place_removed'. A later version adds words, so the list is open.
    act_word       TEXT NOT NULL CONSTRAINT house_change_act_word_limit CHECK (length(act_word) BETWEEN 1 AND 60),
    -- The names of the things that the act set and removed, as two lists, with 40 names at most in all. They are texts and
    -- no links, because a person reads the row after the thing went.
    changed_things TEXT NOT NULL CHECK (json_valid(changed_things))
) STRICT;

-- ====================================================================== 3. The floorplans

-- A floorplan: one image of one floor, on which a person draws the rooms and places the receivers. A floor can
-- have several. The row holds the image itself and the image's place in the house, which it has from its first
-- moment. With that place, the engine computes metres from a place on the image, and each thing that a person puts on
-- the floorplan is stored in metres at once.
--
-- A new floorplan has a provisional place, because an image alone does not say its size: the engine takes a usual
-- size and lays the image over the rooms of the floor. When a person measures the floorplan or lines it up with another
-- one, the engine writes its place, and in the same transaction it moves each thing that names the floorplan in
-- `drawn_on_floorplan_id`. A thing that already has a place in the house keeps it there, so a made-up place never
-- replaces a real one.
--
-- When a person moves a measured floorplan, the rooms, the receivers and the beacons on it move with it. The save shows the
-- other things that name the floorplan, and asks which of them move too. So no question about a move stays open after the
-- save. A thing that names another floorplan or none never moves. A session of the AI moves an image alone: a thing on it
-- keeps its place and loses its link.
--
-- What a robovac recorded is on its own map, because its laser measured it there. Where the image is that of the map, or
-- where the rooms above the map move, the map gets a new line-up in the same transaction. It moves by the same change where
-- each room above it moves. Where only some of them move, the engine fits the map to the rooms again, and a person looks at
-- it. No recorded place changes (`robovac_map_placement`).
--
-- When a person gives a floorplan another floor, each thing on it goes to that floor through its link. A subzone in a room
-- that stays behind first loses its room. A floorplan with things on it always has a floor.
--
-- A delete is the work of the engine, in one transaction, because each thing on the floorplan refuses it. First the screen
-- says what goes, and the engine makes its copy of the database.
--   - On a measured floorplan, each thing stays in the house and loses its link alone.
--   - On a floorplan with a provisional place, each outline and each place goes too, because its metres are made up, and no
--     row would then say so. A thing that is nothing but its place goes whole: a barrier, a subzone and a piece of the 3D
--     house. The height of a receiver and of an entity is no part of the place, so it stays.
--   - The act of the floorplan's correction goes, after the rows that it set aside.
-- Then the engine deletes the floorplan. Its image, its known lengths, its extension, its tie-ins, its file and what an AI
-- read on it are its parts, so they go with it.
CREATE TABLE floorplan (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the image shows. This column is the one place that states the floor of a floorplan.
    -- NULL: nobody gave the floorplan a floor yet.
    floor_id                 INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The name of the floorplan.
    name                     TEXT NOT NULL CONSTRAINT floorplan_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- 'sketch': a person's own drawing, which is not to scale. 'blank': a blank floor of a size that a person
    -- typed. 'scan': an image that PadSpan drew from the file of a room scan. 'drawing_file': an image that PadSpan drew
    -- from the file of a drawing program, such as a DXF file. The facts of these two are in `floorplan_file`.
    -- 'robovac_map': the image of a robovac's own map. 'to_scale': each other image, such as an architect's drawing, whose
    -- lengths have one scale.
    floorplan_type           TEXT NOT NULL DEFAULT 'to_scale' CONSTRAINT floorplan_floorplan_type_words CHECK (floorplan_type IN ('to_scale', 'sketch', 'blank', 'scan', 'drawing_file', 'robovac_map')),
    -- What made the floorplan. 'person': a person loaded it or typed its size. 'starter_house': the starter house made this
    -- blank floor from the rooms of Home Assistant.
    made_by                  TEXT NOT NULL DEFAULT 'person' CONSTRAINT floorplan_made_by_words CHECK (made_by IN ('person', 'starter_house')),
    -- 1: a person hid the floorplan in the list of floorplans, and can show it again.
    hidden                   INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    -- ---- the place of the image in the house. At a turn of 0, the house's x goes to the right of the image, and its y
    -- ---- goes down it. A positive turn goes from the x axis to the y axis. A mirrored image has a shear of pi.
    -- The x of the place in the house of the image's top left corner.
    placed_origin_x_m        REAL NOT NULL,
    -- The y of the place in the house of the image's top left corner.
    placed_origin_y_m        REAL NOT NULL,
    -- The length in the house of the image's whole width.
    placed_width_m           REAL NOT NULL CONSTRAINT floorplan_placed_width_m_limit CHECK (placed_width_m > 0),
    -- The length in the house of the image's whole height. The two lengths differ from the image's own
    -- proportions where the image is not to scale.
    placed_height_m          REAL NOT NULL CONSTRAINT floorplan_placed_height_m_limit CHECK (placed_height_m > 0),
    -- The turn of the image in the house.
    placed_rotation_radians  REAL NOT NULL DEFAULT 0,
    -- The slant of the image's vertical axis against its horizontal axis.
    placed_shear_radians     REAL NOT NULL DEFAULT 0,
    -- The time of the last change of the place. A line-up with this floorplan from before it is out of date.
    placed_ms                INTEGER NOT NULL,
    -- 1: the engine made the place up, and nobody measured the floorplan or lined it up with another one. The mark goes
    -- with the first measurement or line-up, and it never comes back, except by the undo of that act.
    placement_is_provisional INTEGER NOT NULL DEFAULT 1 CHECK (placement_is_provisional IN (0, 1)),
    -- ---- the scale
    -- 1: a person said that the scale is right. The floorplan helper then does not ask for it.
    scale_confirmed          INTEGER NOT NULL DEFAULT 0 CHECK (scale_confirmed IN (0, 1)),
    -- 1: a person dismissed the notice that asks for the scale of the floorplan. The notice shows while the place is
    -- provisional.
    scale_notice_dismissed   INTEGER NOT NULL DEFAULT 0 CHECK (scale_notice_dismissed IN (0, 1)),
    -- 1: a person dismissed the notice that says that the size of the floorplan looks wrong.
    size_notice_dismissed    INTEGER NOT NULL DEFAULT 0 CHECK (size_notice_dismissed IN (0, 1)),
    -- ---- the facts of the image. The image itself is the row of `floorplan_image`.
    -- The width of the image. It stays where the image is missing, so that the proportions stay.
    image_width_pixels       INTEGER NOT NULL CONSTRAINT floorplan_image_width_pixels_limit CHECK (image_width_pixels > 0),
    -- The height of the image.
    image_height_pixels      INTEGER NOT NULL CONSTRAINT floorplan_image_height_pixels_limit CHECK (image_height_pixels > 0),
    -- The time of the last change of the image. It is the image's version in its address for a browser. A
    -- line-up or an unsaved drawing on an image from before it is out of date.
    image_updated_ms         INTEGER NOT NULL,
    -- ---- the life of the row
    -- The time at which the floorplan came into the house.
    created_ms               INTEGER NOT NULL,
    -- The time of the last change to the row. The list of floorplans shows it.
    updated_ms               INTEGER NOT NULL,
    CONSTRAINT floorplan_starter_house_makes_blank CHECK (made_by <> 'starter_house' OR floorplan_type = 'blank'),
    -- The parent key of each thing on the floorplan: the thing is on the floorplan's floor.
    UNIQUE (id, floor_id),
    -- The parent key of `floorplan_file`.
    UNIQUE (id, floorplan_type),
    -- The parent key of a reference measurement and of a calibration point: each needs a floorplan with a measured place.
    UNIQUE (id, placement_is_provisional)
) STRICT;

-- The image of a floorplan. A floorplan with no row: the upgrade found no image for it.
CREATE TABLE floorplan_image (
    -- The floorplan.
    floorplan_id INTEGER PRIMARY KEY REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The image, as the bytes of a PNG file of 20MB at most.
    image        BLOB NOT NULL CONSTRAINT floorplan_image_image_limit CHECK (length(image) BETWEEN 1 AND 20971520)
) STRICT;


-- The last extension of a floorplan's image, which a person can undo. An extension makes the image larger with an empty
-- margin, so that things from another floorplan have room on it. The image's size before the extension is its size now
-- less the four margins. A new image deletes the row. The house does not move at an extension or at its undo. So in the
-- same transaction the engine writes again each fact that counts from the image's edges: the measurements, what a file
-- gave, the pins of an AI, and the place of the image in `floorplan`, in `floorplan_tie_in` and in
-- `undo_act_floorplan_placement`. An open session of an AI about the floorplan ends, because its proposals count from the
-- old edges.
CREATE TABLE floorplan_extension (
    -- The floorplan.
    floorplan_id  INTEGER PRIMARY KEY REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The pixels that the extension added at the left side.
    left_pixels   INTEGER NOT NULL CONSTRAINT floorplan_extension_left_pixels_limit CHECK (left_pixels >= 0),
    -- The pixels that the extension added at the right side.
    right_pixels  INTEGER NOT NULL CONSTRAINT floorplan_extension_right_pixels_limit CHECK (right_pixels >= 0),
    -- The pixels that the extension added at the top.
    top_pixels    INTEGER NOT NULL CONSTRAINT floorplan_extension_top_pixels_limit CHECK (top_pixels >= 0),
    -- The pixels that the extension added at the bottom.
    bottom_pixels INTEGER NOT NULL CONSTRAINT floorplan_extension_bottom_pixels_limit CHECK (bottom_pixels >= 0),
    CONSTRAINT floorplan_extension_adds_a_margin CHECK (left_pixels + right_pixels + top_pixels + bottom_pixels > 0)
) STRICT;

-- A known length that a person or a tool marked between two points of the image. The size of the floorplan in the
-- house comes from these. The two points are places on the image and no metres, because the length is what gives the
-- metres. The scale in pixels and the angle of the line follow from the two points, the length and the image's size,
-- so no column holds them. A floorplan with such a row has no provisional place.
CREATE TABLE floorplan_reference_measurement (
    -- The floorplan that the length was marked on.
    floorplan_id             INTEGER NOT NULL,
    -- `floorplan.placement_is_provisional`. The one value refuses a floorplan whose place is provisional. The engine clears
    -- the mark there before it adds the first measurement, and the undo of an act deletes the act's measurements before it
    -- sets the mark again.
    placement_is_provisional INTEGER NOT NULL DEFAULT 0 CONSTRAINT floorplan_reference_measurement_needs_measured_place CHECK (placement_is_provisional = 0),
    -- The number of the measurement on its floorplan, from 0.
    measurement_number       INTEGER NOT NULL CONSTRAINT floorplan_reference_measurement_measurement_number_limit CHECK (measurement_number >= 0),
    -- The x of the length's first end on the image.
    first_point_x_fraction   REAL NOT NULL,
    -- The y of the length's first end on the image.
    first_point_y_fraction   REAL NOT NULL,
    -- The x of the length's second end on the image.
    second_point_x_fraction  REAL NOT NULL,
    -- The y of the length's second end on the image.
    second_point_y_fraction  REAL NOT NULL,
    -- The length between the two points in the house.
    distance_m               REAL NOT NULL CONSTRAINT floorplan_reference_measurement_distance_m_limit CHECK (distance_m > 0),
    -- What made the measurement. 'person': a person, with the measure tool. A tool gives its own word, such as
    -- `scan` for a room scan, `blank` for a blank floor and `ai` for a session of the AI, so the list is open.
    measured_by              TEXT NOT NULL DEFAULT 'person' CONSTRAINT floorplan_reference_measurement_measured_by_limit CHECK (length(measured_by) BETWEEN 1 AND 40),
    -- The act that added the measurement, whose undo deletes it. NULL: no act that a person can still take back.
    undo_act_id              INTEGER REFERENCES undo_act (id) ON DELETE SET NULL,
    PRIMARY KEY (floorplan_id, measurement_number),
    FOREIGN KEY (floorplan_id, placement_is_provisional) REFERENCES floorplan (id, placement_is_provisional) ON DELETE CASCADE,
    CONSTRAINT floorplan_reference_measurement_has_two_points
        CHECK (first_point_x_fraction <> second_point_x_fraction OR first_point_y_fraction <> second_point_y_fraction)
) STRICT, WITHOUT ROWID;

-- A tie-in: the place that a floorplan had when a person checked it against another floorplan. Several tie-ins hold a
-- floorplan against several others. When a person moves the floorplan, the client compares the new place with each
-- tie-in: it takes the average of a small difference, and it asks about a large one.
CREATE TABLE floorplan_tie_in (
    -- The floorplan that was checked.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The floorplan that it was checked against.
    reference_floorplan_id  INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- ---- the place of the checked floorplan at that time, as the `placed_` columns of `floorplan` hold it
    -- The x of the place in the house of the image's top left corner.
    placed_origin_x_m       REAL NOT NULL,
    -- The y of the place in the house of the image's top left corner.
    placed_origin_y_m       REAL NOT NULL,
    -- The length in the house of the image's whole width.
    placed_width_m          REAL NOT NULL CONSTRAINT floorplan_tie_in_placed_width_m_limit CHECK (placed_width_m > 0),
    -- The length in the house of the image's whole height.
    placed_height_m         REAL NOT NULL CONSTRAINT floorplan_tie_in_placed_height_m_limit CHECK (placed_height_m > 0),
    -- The turn of the image in the house.
    placed_rotation_radians REAL NOT NULL,
    -- The slant of the image's vertical axis against its horizontal axis.
    placed_shear_radians    REAL NOT NULL,
    -- The time of the check.
    checked_ms              INTEGER NOT NULL,
    PRIMARY KEY (floorplan_id, reference_floorplan_id),
    CONSTRAINT floorplan_tie_in_names_two_floorplans CHECK (reference_floorplan_id <> floorplan_id)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what a file gave

-- The facts of a floorplan that PadSpan drew from a file: a room scan, or a drawing from another program. Each place that
-- the file gave is a place on the image, because it is a part of that image and moves with it.
CREATE TABLE floorplan_file (
    -- The floorplan.
    floorplan_id           INTEGER PRIMARY KEY,
    -- The type of that floorplan. The two values refuse a row for a floorplan of another type.
    floorplan_type         TEXT NOT NULL CONSTRAINT floorplan_file_floorplan_type_words CHECK (floorplan_type IN ('scan', 'drawing_file')),
    -- 1: the import cannot tell whether a room scan stands a quarter turn round.
    quarter_turn_uncertain INTEGER NOT NULL DEFAULT 0 CHECK (quarter_turn_uncertain IN (0, 1)),
    -- What the import left out of the file, as a list of a word and a count for each type of thing. The floorplan's screen
    -- says it, and the engine reads no value inside. NULL: the import left nothing out.
    skipped_parts          TEXT CHECK (skipped_parts IS NULL OR json_valid(skipped_parts)),
    FOREIGN KEY (floorplan_id, floorplan_type) REFERENCES floorplan (id, floorplan_type) ON DELETE CASCADE
) STRICT;

-- A room that the file gave. A file has 60 at most. It is what the file says, and it is no row of `room`. A correction
-- compares the room here with the outline of the room of the house that it stands for.
CREATE TABLE floorplan_file_room (
    -- The floorplan from the file.
    floorplan_id     INTEGER NOT NULL REFERENCES floorplan_file (floorplan_id) ON DELETE CASCADE,
    -- The number of the room in the file's order, from 0.
    file_room_number INTEGER NOT NULL CONSTRAINT floorplan_file_room_file_room_number_limit CHECK (file_room_number BETWEEN 0 AND 59),
    -- The name that the file gives the room. NULL: the file gives none.
    file_room_name   TEXT CONSTRAINT floorplan_file_room_file_room_name_limit CHECK (length(file_room_name) BETWEEN 1 AND 200),
    -- The room of the house that it stands for. NULL: nothing decided it.
    room_id          INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- What decided that room. 'person': a person said it. 'fit': the engine found the room into which the shape fits.
    room_decided_by  TEXT CONSTRAINT floorplan_file_room_room_decided_by_words CHECK (room_decided_by IN ('person', 'fit')),
    PRIMARY KEY (floorplan_id, file_room_number),
    CONSTRAINT floorplan_file_room_decision_complete CHECK ((room_id IS NULL) = (room_decided_by IS NULL))
) STRICT, WITHOUT ROWID;

-- One corner of the outline of a room that the file gave, on the floorplan's image.
CREATE TABLE floorplan_file_room_corner (
    -- The floorplan from the file.
    floorplan_id     INTEGER NOT NULL,
    -- The number of the room in the file.
    file_room_number INTEGER NOT NULL,
    -- The place of the corner in the order round the outline, from 0.
    outline_position INTEGER NOT NULL CONSTRAINT floorplan_file_room_corner_outline_position_limit CHECK (outline_position >= 0),
    -- The x of the corner's place on the image.
    x_fraction       REAL NOT NULL,
    -- The y of the corner's place on the image.
    y_fraction       REAL NOT NULL,
    PRIMARY KEY (floorplan_id, file_room_number, outline_position),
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
    PRIMARY KEY (floorplan_id, wall_end_number)
) STRICT, WITHOUT ROWID;

-- A piece of furniture that a room scan saw, before a person puts it into the 3D house. Its form is its row of
-- `house3d_recipe`.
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
    -- The turn of the piece.
    rotation_degrees  REAL NOT NULL DEFAULT 0,
    -- 1: the file gave no height, and the import guessed the `height_m` of the piece's recipe.
    height_guessed    INTEGER NOT NULL DEFAULT 0 CHECK (height_guessed IN (0, 1)),
    PRIMARY KEY (floorplan_id, file_piece_number)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what an AI read and proposed

-- One session in which an AI reads floorplans and proposes something. The bridge asks the AI of Home Assistant, and the
-- engine keeps what came. The engine keeps the newest 10 sessions. When it deletes an older one, it first deletes the
-- suggestions of that session that no person called wrong. The act of the session, with what its undo needs, is in
-- `undo_act`.
CREATE TABLE floorplan_ai_session (
    -- The key of the row.
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the AI looks for. 'scale': a printed measure. 'line_up': the places of several floorplans of one floor.
    -- 'rooms': the outlines of the rooms, with their doors and windows. 'stairs_and_lights': stairs and light symbols.
    session_type        TEXT NOT NULL CONSTRAINT floorplan_ai_session_session_type_words CHECK (session_type IN ('scale', 'line_up', 'rooms', 'stairs_and_lights')),
    -- The questions of the AI with a person's answers, such as the same corner on two floorplans. A line-up has 3 at most.
    -- The next read gets them, and the engine reads no value inside. NULL: the AI asked nothing.
    questions           TEXT CHECK (questions IS NULL OR json_valid(questions)),
    -- 1: the session waits until a person measures the scale of its floorplan again.
    waits_for_new_scale INTEGER NOT NULL DEFAULT 0 CHECK (waits_for_new_scale IN (0, 1)),
    -- The start of the session.
    start_ms            INTEGER NOT NULL,
    -- The end of the session. NULL: it is open, and it waits for the AI or for a person.
    end_ms              INTEGER,
    -- Why it ended. 'finished': a person went through its suggestions. 'closed': a person closed it before that. 'failed':
    -- the AI gave no answer that PadSpan can use. 'taken_back': a person took the whole session back.
    end_reason          TEXT CONSTRAINT floorplan_ai_session_end_reason_words CHECK (end_reason IN ('finished', 'closed', 'failed', 'taken_back')),
    CONSTRAINT floorplan_ai_session_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    CONSTRAINT floorplan_ai_session_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    CONSTRAINT floorplan_ai_session_wait_needs_open_session CHECK (waits_for_new_scale = 0 OR end_ms IS NULL)
) STRICT;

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
    -- What the AI answered, in the form that PadSpan asks for. The engine makes the suggestions from it. NULL: no answer
    -- came.
    ai_answer               TEXT CHECK (ai_answer IS NULL OR json_valid(ai_answer)),
    -- Why no answer came, by the engine's word, such as 'timeout'. The screen says it. A later version adds words, so the
    -- list is open. NULL: an answer came, or the read runs.
    failure_code            TEXT CONSTRAINT floorplan_ai_read_failure_code_limit CHECK (length(failure_code) BETWEEN 1 AND 40),
    PRIMARY KEY (floorplan_ai_session_id, read_number),
    CONSTRAINT floorplan_ai_read_ends_with_answer_or_failure
        CHECK ((end_ms IS NOT NULL) = ((ai_answer IS NOT NULL) + (failure_code IS NOT NULL) = 1) AND (ai_answer IS NULL OR failure_code IS NULL))
) STRICT, WITHOUT ROWID;
-- The reads of a floorplan, for its delete and for the last session about it.
CREATE INDEX floorplan_ai_read_by_floorplan ON floorplan_ai_read (floorplan_id);

-- One thing that the AI proposed, with a person's answer. The screen shows it as a numbered pin, an outline or a line on the
-- image. Nothing of it counts in the house before a person takes it over. A suggestion that a person called wrong stays
-- after its session goes, and a later session leaves out a thing of the same type at that place. When a floorplan gets
-- another image, the engine deletes the suggestions on it, because their places are on the old one.
CREATE TABLE floorplan_ai_suggestion (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The session. NULL: the session went, and a person called the suggestion wrong.
    floorplan_ai_session_id INTEGER REFERENCES floorplan_ai_session (id) ON DELETE SET NULL,
    -- The floorplan that the suggestion is about.
    floorplan_id            INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The number of the suggestion in its session, from 1, as the pin shows it.
    suggestion_number       INTEGER NOT NULL CONSTRAINT floorplan_ai_suggestion_suggestion_number_limit CHECK (suggestion_number >= 1),
    -- What the AI proposes. 'measurement': a known length. 'placement': a new place for the floorplan. 'floor': another
    -- floor for it. 'room': an outline. 'door', 'window' and 'stairs': such a thing. 'railing': the railing beside stairs.
    -- 'light': the kind of a light.
    suggestion_type         TEXT NOT NULL CONSTRAINT floorplan_ai_suggestion_suggestion_type_words CHECK (suggestion_type IN ('measurement', 'placement', 'floor', 'room', 'door',
                                     'window', 'stairs', 'railing', 'light')),
    -- ---- the place of the pin on the image
    -- The x of the place. NULL: the suggestion is about the whole floorplan.
    x_fraction              REAL,
    -- The y of the place.
    y_fraction              REAL,
    -- ---- what the AI proposes
    -- The proposal in the form of its type: the two ends and the length, the place, the outline or the kind. Its points are
    -- places on the image. It also holds a print of what it was made from, such as the room's outline at that time. The
    -- engine reads it when a person takes the suggestion over, and it saves nothing where the print is out of date.
    proposal                TEXT NOT NULL CHECK (json_valid(proposal)),
    -- ---- the thing of the house that the suggestion is about, or that it became
    -- The floor, for a suggestion of the type 'floor'. NULL: another type.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room, for the outline of a room. NULL: a printed space that is no room of the house yet, or another type.
    room_id                 INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The light whose kind the suggestion corrects. NULL: no light of the house is there, or another type.
    entity_id               INTEGER REFERENCES entity (id) ON DELETE SET NULL,
    -- The suggested stairs that a railing stands beside. It has no answer of its own while a person calls the stairs wrong.
    -- NULL: the stairs were in the 3D house before, or that suggestion went, or another type.
    stairs_suggestion_id    INTEGER REFERENCES floorplan_ai_suggestion (id) ON DELETE SET NULL,
    -- The stairs in the 3D house, for stairs and for a railing. NULL: none are there yet, or another type.
    house3d_piece_id        INTEGER REFERENCES house3d_piece (id) ON DELETE SET NULL,
    -- ---- the person's answer
    -- 'new': the person took it over as a new thing. 'change': the person took it over for a thing that was there. 'right':
    -- what is there is right already. 'wrong': the AI is wrong. 'later': the person decides later. 'left_out': a printed
    -- space that stays in no room. NULL: no answer yet.
    answer                  TEXT CONSTRAINT floorplan_ai_suggestion_answer_words CHECK (answer IN ('new', 'change', 'right', 'wrong', 'later', 'left_out')),
    -- Why the AI is wrong, as the person said it. The list of the wrong suggestions shows it. NULL: another answer, or the
    -- person gave no reason.
    wrong_reason            TEXT CONSTRAINT floorplan_ai_suggestion_wrong_reason_words CHECK (wrong_reason IN ('wrong_place', 'nothing_there', 'already_there', 'wrong_kind',
                                     'wrong_match', 'wrong_scale', 'wrong_floor', 'cannot_tell')),
    -- What the undo of the session writes back beside the places in `undo_act_change`: the size and the kind of the stairs,
    -- or the kind of the light, as they were before the answer. The undo deletes a new thing, and it retires a new room.
    -- NULL: the answer changed no such fact.
    before_facts            TEXT CHECK (before_facts IS NULL OR json_valid(before_facts)),
    UNIQUE (floorplan_ai_session_id, suggestion_number),
    CONSTRAINT floorplan_ai_suggestion_place_complete CHECK ((x_fraction IS NULL) = (y_fraction IS NULL)),
    CONSTRAINT floorplan_ai_suggestion_without_session_is_wrong CHECK (floorplan_ai_session_id IS NOT NULL OR ifnull(answer, '') = 'wrong'),
    CONSTRAINT floorplan_ai_suggestion_link_fits_type
        CHECK ((floor_id IS NOT NULL) = (suggestion_type = 'floor') AND (room_id IS NULL OR suggestion_type = 'room')
               AND (entity_id IS NULL OR suggestion_type = 'light') AND (house3d_piece_id IS NULL OR suggestion_type IN ('stairs', 'railing'))
               AND (stairs_suggestion_id IS NULL OR suggestion_type = 'railing')),
    CONSTRAINT floorplan_ai_suggestion_reason_needs_wrong CHECK (wrong_reason IS NULL OR ifnull(answer, '') = 'wrong'),
    CONSTRAINT floorplan_ai_suggestion_before_facts_need_change CHECK (before_facts IS NULL OR ifnull(answer, '') = 'change')
) STRICT;
-- The suggestions of a floorplan, for its delete and for the ones that a person called wrong.
CREATE INDEX floorplan_ai_suggestion_by_floorplan ON floorplan_ai_suggestion (floorplan_id);

-- The floorplan on which a person left the floorplan helper before its end, so that each screen can open it there again. The
-- helper takes a person through the scale and the rooms of one floorplan with an AI. The table has one row at most. The
-- helper's facts for the whole house are the settings that start with `floorplan_helper_`.
CREATE TABLE floorplan_helper_progress (
    -- The key of the one row.
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    -- The floorplan.
    floorplan_id INTEGER NOT NULL REFERENCES floorplan (id) ON DELETE CASCADE,
    -- The step, by the client's word. It is no unsaved work of a person: the session waits for the person at it.
    step         TEXT NOT NULL CONSTRAINT floorplan_helper_progress_step_limit CHECK (length(step) BETWEEN 1 AND 40)
) STRICT;

-- ====================================================================== 4. The barriers of a floor

-- A line on a floor on which something stands: a built wall, a door, a window, a doorway or an open edge. A person draws it
-- in one of two places. The mapping page draws what weakens a radio signal, and the 3D house draws its doors and
-- windows. One door is one row in both. The solver makes a signal weaker for each barrier that it crosses. A
-- barrier is not a wall of a room: a person draws it apart from the rooms, and it can cross a room or stand outside
-- each room. An open edge is no wall: it says that a side of a room is open.
--
-- No column names the built wall that a door stands in, because its two ends say it. When a person moves a room, each door,
-- window, doorway and open edge that lies on a side of the room goes along, also where the next room shares that side.
CREATE TABLE floor_barrier (
    -- The key of the row.
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the barrier is on.
    floor_id              INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The floorplan on which a person drew the barrier.
    drawn_on_floorplan_id INTEGER,
    -- The name that a person gave the barrier. NULL: a person gave none.
    name                  TEXT CONSTRAINT floor_barrier_name_limit CHECK (length(name) BETWEEN 1 AND 200),
    -- The place in the list of barriers. Where two barriers lie on one line, the first one in the list counts.
    list_position         INTEGER NOT NULL,
    -- What made the barrier. 'person': a person drew it, or took it over from a file or a proposal. 'house_import': the
    -- import of a whole house made it, and the next such import replaces it.
    made_by               TEXT NOT NULL DEFAULT 'person' CONSTRAINT floor_barrier_made_by_words CHECK (made_by IN ('person', 'house_import')),
    -- ---- what the barrier is
    -- What stands on the line. The engine sets the type at each save where the client gives none, from the
    -- material, the name and the class of the linked entity. A doorway is an opening with no door in it.
    barrier_type          TEXT NOT NULL CONSTRAINT floor_barrier_barrier_type_words CHECK (barrier_type IN ('built_wall', 'door', 'window', 'doorway', 'open_edge')),
    -- The material, by the client's word, such as `drywall`. The solver reads the word `metal`: a door or a window of metal
    -- weakens no signal while its sensor says open. A person's own text goes into the name. NULL: no material is known, or
    -- nothing stands there.
    material              TEXT CONSTRAINT floor_barrier_material_form CHECK (length(material) BETWEEN 1 AND 24 AND material GLOB '[a-z]*' AND material NOT GLOB '*[^a-z_]*'),
    -- How much weaker a signal is after it crossed the barrier. It is 0 for an open edge, a doorway, and each door
    -- or window that a person drew in the 3D house and gave no value.
    attenuation_db        REAL NOT NULL DEFAULT 0 CONSTRAINT floor_barrier_attenuation_db_limit CHECK (attenuation_db BETWEEN 0 AND 30),
    -- ---- the entities of a door or a window. A door that stands open and has an entity stays a door.
    -- The entity that says whether the door or the window is open, such as a contact sensor or a cover. The solver
    -- and the 3D house both follow it. NULL: none.
    state_entity_id       INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- 1: that entity reads the other way round, so its state for open means that the barrier is closed.
    state_entity_inverted INTEGER NOT NULL DEFAULT 0 CHECK (state_entity_inverted IN (0, 1)),
    -- The entity that opens the door, such as a garage door's cover. The room's controls treat it as an opener, as they do
    -- an entity with `entity.opens_a_door`. NULL: none.
    opener_entity_id      INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The entity of the door's lock. NULL: none.
    lock_entity_id        INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- ---- the heights of an opening
    -- The height of a window's sill above the floor. NULL: the default, or no window.
    sill_height_m         REAL CONSTRAINT floor_barrier_sill_height_m_limit CHECK (sill_height_m BETWEEN 0 AND 10),
    -- The height of the top of a door, a window or a doorway above the floor. NULL: the default, or no opening.
    head_height_m         REAL CONSTRAINT floor_barrier_head_height_m_limit CHECK (head_height_m BETWEEN 0 AND 10),
    -- ---- the look in the 3D house
    -- The railing that the 3D house draws on an open edge. NULL: the barrier is no open edge, or nobody chose.
    house3d_railing_type  TEXT CONSTRAINT floor_barrier_house3d_railing_type_words CHECK (house3d_railing_type IN ('glass', 'none')),
    -- ---- the undo
    -- The answer to a finding of a robovac that took other barriers in place of this one. Each reader skips the barrier. The
    -- undo empties the link, and the barrier goes for good with the act. NULL: the barrier stands.
    set_aside_undo_act_id INTEGER REFERENCES undo_act (id) ON DELETE RESTRICT,
    CONSTRAINT floor_barrier_inverted_needs_entity CHECK (state_entity_inverted = 0 OR state_entity_id IS NOT NULL),
    CONSTRAINT floor_barrier_entities_need_door_or_window
        CHECK (barrier_type IN ('door', 'window') OR (state_entity_id IS NULL AND opener_entity_id IS NULL AND lock_entity_id IS NULL)),
    CONSTRAINT floor_barrier_open_edge_is_empty CHECK (barrier_type <> 'open_edge' OR (material IS NULL AND attenuation_db = 0)),
    CONSTRAINT floor_barrier_railing_needs_open_edge CHECK (house3d_railing_type IS NULL OR barrier_type = 'open_edge'),
    CONSTRAINT floor_barrier_sill_needs_window CHECK (sill_height_m IS NULL OR barrier_type = 'window'),
    CONSTRAINT floor_barrier_head_needs_opening CHECK (head_height_m IS NULL OR barrier_type IN ('door', 'window', 'doorway')),
    CONSTRAINT floor_barrier_head_above_sill CHECK (head_height_m > sill_height_m),
    -- The parent key of `floor_barrier_point` and of `floor_barrier_door`.
    UNIQUE (id, barrier_type),
    FOREIGN KEY (drawn_on_floorplan_id, floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE
) STRICT;

-- One point of a barrier's line. A built wall has 2 to 1000 points, and each other barrier has its two ends. Nothing names
-- one point of a line, so a point has no id of its own, and its key is its place along the line.
CREATE TABLE floor_barrier_point (
    -- The barrier that the point belongs to.
    floor_barrier_id INTEGER NOT NULL,
    -- The type of that barrier. It changes with the barrier, so a built wall with three points never becomes a door.
    barrier_type     TEXT NOT NULL,
    -- The place of the point along the line, from 0.
    line_position    INTEGER NOT NULL CONSTRAINT floor_barrier_point_line_position_limit CHECK (line_position BETWEEN 0 AND 999),
    -- The x of the point's place in the house.
    x_m              REAL NOT NULL,
    -- The y of the point's place in the house.
    y_m              REAL NOT NULL,
    PRIMARY KEY (floor_barrier_id, line_position),
    FOREIGN KEY (floor_barrier_id, barrier_type) REFERENCES floor_barrier (id, barrier_type) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT floor_barrier_point_opening_has_two_ends CHECK (barrier_type = 'built_wall' OR line_position <= 1)
) STRICT, WITHOUT ROWID;

-- The look of a door in the 3D house. A door with no row: the client guesses each fact. NULL in a column: the client
-- guesses that fact. Before a door becomes another type of barrier, the engine deletes the row.
--
-- 'In' is the side of the door with an indoor room. Where each side has one, or neither side has, the direction of the
-- line decides. 'Left' and 'right' count for a person who stands outside and looks in.
CREATE TABLE floor_barrier_door (
    -- The door.
    floor_barrier_id INTEGER PRIMARY KEY,
    -- The type of that barrier. The one value refuses a row for a barrier of another type.
    barrier_type     TEXT NOT NULL DEFAULT 'door' CONSTRAINT floor_barrier_door_barrier_type_words CHECK (barrier_type IN ('door')),
    -- What kind of door it is.
    door_type        TEXT CONSTRAINT floor_barrier_door_door_type_words CHECK (door_type IN ('hinged', 'double', 'sliding', 'barn', 'pocket', 'bifold', 'overhead', 'rollup', 'tiltup', 'gate')),
    -- The side of the door that has the hinges.
    hinge_side       TEXT CONSTRAINT floor_barrier_door_hinge_side_words CHECK (hinge_side IN ('left', 'right')),
    -- The way that the door swings.
    swing_direction  TEXT CONSTRAINT floor_barrier_door_swing_direction_words CHECK (swing_direction IN ('in', 'out')),
    -- The way that a sliding or folding door moves.
    slide_direction  TEXT CONSTRAINT floor_barrier_door_slide_direction_words CHECK (slide_direction IN ('left', 'right', 'both')),
    -- The face of the wall that a barn door runs on.
    facing_direction TEXT CONSTRAINT floor_barrier_door_facing_direction_words CHECK (facing_direction IN ('in', 'out')),
    -- The count of panels of a folding door or of a gate.
    panel_count      INTEGER CONSTRAINT floor_barrier_door_panel_count_limit CHECK (panel_count BETWEEN 2 AND 4),
    -- 1: the door has glass.
    glazed           INTEGER CHECK (glazed IN (0, 1)),
    -- The colour of the door.
    colour           TEXT CONSTRAINT floor_barrier_door_colour_form CHECK (colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- How the 3D house shows a door with no entity for its state: open, ajar or shut.
    shown_state      TEXT CONSTRAINT floor_barrier_door_shown_state_words CHECK (shown_state IN ('open', 'ajar', 'shut')),
    FOREIGN KEY (floor_barrier_id, barrier_type) REFERENCES floor_barrier (id, barrier_type) ON DELETE CASCADE
) STRICT;

-- ====================================================================== 5. The devices

-- One thing that sends Bluetooth advertisements, or that Home Assistant tracks, and that the engine lists and
-- places. An address that the engine only heard, and lists as nothing, is a row of `identifier_address` with
-- no device.
--
-- A join of two devices moves the rows of the device that goes to the device that stays, and then deletes the device that
-- goes. Part 4.5.3 of `docs/04_DATABASE.md` gives the steps.
--
-- A delete is the work of the engine, because most rows that name the device refuse it. The engine has two such acts:
--   - The retention deletes a device that nobody identified, with its history. It never names a table that holds a person's
--     work, so a mistake in the mark `known` gives an error, and the work stays.
--   - A person deletes a device. The screen says what goes, and the engine makes its copy of the database. Then the engine
--     deletes the place, the alert, the phone keys, the rules, the look, the history, the links to the persons and the line
--     in the list of the 3D camera. It deletes the automatic calibration points of the device, because they are its own
--     measurement of a pinned device.
-- Each of the two first refuses the device of a running stay and the tag of a robovac in use: a person ends the stay, or
-- takes the tag off. Each one clears the device and its proof from the addresses, which stay with their signal. The other
-- calibration points stay with their sender. The ended stays of its guests and the captures stay with no device.
CREATE TABLE device (
    -- The key of the row.
    id                                         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The type of the device, as one word in lower case, such as `phone`. The engine takes it from what the device
    -- sends, so the list is open. The tag on a robovac keeps its own type, such as `itag`, because its strength follows from
    -- it. `robovac.tag_device_id` says which device is a tag. NULL: not known.
    device_type                                TEXT CONSTRAINT device_device_type_form CHECK (length(device_type) BETWEEN 1 AND 40 AND device_type NOT GLOB '*[^a-z0-9_]*'),
    -- ---- what the device is called
    -- The name that a person gave. NULL: a person gave none, and the screens show the name that the device sends.
    name                                       TEXT CONSTRAINT device_name_limit CHECK (length(name) BETWEEN 1 AND 48),
    -- The maker of the device. NULL: the engine does not know it.
    make                                       TEXT CONSTRAINT device_make_limit CHECK (length(make) BETWEEN 1 AND 120),
    -- The model of the device. NULL: the engine does not know it.
    model                                      TEXT CONSTRAINT device_model_limit CHECK (length(model) BETWEEN 1 AND 120),
    -- ---- the marks that a person or a rule set
    -- 1: a person or a rule of the engine identified the device, and it never expires. Each act of a person on the device
    -- sets the mark in the same transaction, also an act whose row is in another table: a place, an alert, a person who
    -- carries it, an automation, a robovac that it is the tag of, a look for the 3D house, and a line in the list of the 3D
    -- camera. The links of these rows refuse the delete of the device.
    -- 0: a device that the engine lists and that nobody identified. If nobody follows it and nobody ignores it,
    -- it goes when its retention ends. The live state in memory knows the last time heard, and it names each
    -- device that expires. Its addresses stay, with no device, until their own retention ends.
    known                                      INTEGER NOT NULL DEFAULT 0 CHECK (known IN (0, 1)),
    -- 1: a person follows the device. The engine then never drops it as a background device, it stores the
    -- reports of the device, and the device never expires.
    followed                                   INTEGER NOT NULL DEFAULT 0 CHECK (followed IN (0, 1)),
    -- 1: a person told the engine to ignore the device. The engine drops each advertisement of each identifier
    -- of the device before it stores anything. The row stays, so the mark stays, and such a device never
    -- expires. The engine removes the device's place and its calibration points at the mark.
    ignored                                    INTEGER NOT NULL DEFAULT 0 CHECK (ignored IN (0, 1)),
    -- 1: a person marked the device as one that stays at one place. The distance test of the history screen
    -- compares each other device with these.
    stationary_reference                       INTEGER NOT NULL DEFAULT 0 CHECK (stationary_reference IN (0, 1)),
    -- 1: the device that the Locate screen shows as the person who looks at it. One device at most.
    locate_screen_viewer                       INTEGER NOT NULL DEFAULT 0 CHECK (locate_screen_viewer IN (0, 1)),
    -- 1: a person made the device a guest tag, which a guest carries in a stay (`guest_stay`). The kind of the tag,
    -- such as an iBeacon, follows from the device's identifiers.
    guest_tag                                  INTEGER NOT NULL DEFAULT 0 CHECK (guest_tag IN (0, 1)),
    -- 0: a person said that the device switches no light of a room as it moves (`light_room_rule`). A guest tag never does.
    switches_room_lights                       INTEGER NOT NULL DEFAULT 1 CHECK (switches_room_lights IN (0, 1)),
    -- 1: a person took the beacon out of its group in the report that compares the strength of the beacons. The report
    -- changes no place.
    alone_in_beacon_report                     INTEGER NOT NULL DEFAULT 0 CHECK (alone_in_beacon_report IN (0, 1)),
    -- ---- the strength
    -- The level of the device at a distance of 1m, as a person set it, because a loud tag and a quiet tag at one spot give
    -- different levels. It is an input of the solver. NULL: a person set none. The solver then takes the strength that the
    -- device states about itself, or else the house's own strength with the difference of the device's type, which is a
    -- setting.
    rssi_at_1m_dbm                             REAL CONSTRAINT device_rssi_at_1m_dbm_limit CHECK (rssi_at_1m_dbm BETWEEN -100 AND -20),
    -- ---- the height
    -- The height of the device above its floor. Its place and the 3D house read it. NULL: the default height of
    -- the device's kind.
    height_above_floor_m                       REAL CONSTRAINT device_height_above_floor_m_limit CHECK (height_above_floor_m BETWEEN -50 AND 100),
    -- ---- where the device is, or where it was last, by the last solve that placed it. It is the one place that says it, so
    -- ---- the Lost and Found screen reads it too. It stays after a restart, and until a person clears it. At a restore of a
    -- ---- copy, the later one of the two places stays.
    -- The time of the last solve that gave the device a place. NULL: no solve gave the device a place yet,
    -- and the seven columns below are NULL too.
    solved_ms                                  INTEGER,
    -- The floor of that place. It is the room's floor. The one exception is a place of the trained model: its
    -- floor follows from the place's height, and can be another than the room's floor. So no rule ties the
    -- two columns. NULL: the solver gave no floor.
    solved_floor_id                            INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of that place, after the solver's delay rule for a change of room. NULL: the solver gave no room.
    solved_room_id                             INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of that place in the house. NULL: the solver gave a room and no point.
    solved_x_m                                 REAL,
    -- The y of that place in the house.
    solved_y_m                                 REAL,
    -- The height of that place above the house's zero level. NULL: the solver gave no height.
    solved_z_m                                 REAL,
    -- The solver's certainty of the room, as a percentage. NULL: the solver gave no room.
    solved_room_confidence_percent             INTEGER CONSTRAINT device_solved_room_confidence_percent_limit CHECK (solved_room_confidence_percent BETWEEN 0 AND 100),
    -- The radius of the smallest sphere round that place that holds the device with a stated certainty. NULL: the solver
    -- gave no point.
    solved_certainty_radius_m                  REAL CONSTRAINT device_solved_certainty_radius_m_limit CHECK (solved_certainty_radius_m >= 0),
    -- The last time that the engine heard an identifier of the device, as the last write of this row knew it.
    -- The live state in memory knows it at each moment. It is no copy of `identifier_address.last_heard_ms`, because a
    -- device that Home Assistant alone tracks has no address. NULL: the engine never heard the device.
    last_heard_ms                              INTEGER,
    -- ---- the room that a person assigned the device to
    -- The room, from the action `padspan_ha.set_room_tag_map`. The screens show the device in it where the solver
    -- gives no room. An entity in the action's data that stands for no device makes a device with that entity in
    -- `identifier_entity`. NULL: a person assigned none.
    assigned_room_id                           INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- ---- the address rotation rule: a device such as a phone changes its Bluetooth address, and the engine
    -- ---- follows a named or followed device from one address to the next. The addresses that the rule
    -- ---- guessed are the device's rows of `identifier_address_guess` with the guess_rule 'address_rotation'.
    -- The count of each new address that the rule guessed for the device or asked a person about.
    address_rotation_new_address_count         INTEGER NOT NULL DEFAULT 0 CONSTRAINT device_address_rotation_new_address_count_limit CHECK (address_rotation_new_address_count >= 0),
    -- The time before which the rule asks no new question about the device. NULL: the rule can ask.
    address_rotation_questions_paused_until_ms INTEGER,
    -- 1: a person dismissed the notice that a phone key ends the guesses for a phone.
    phone_key_notice_dismissed                 INTEGER NOT NULL DEFAULT 0 CHECK (phone_key_notice_dismissed IN (0, 1)),
    -- ---- the life of the row
    -- The time at which the engine first listed the device.
    created_ms                                 INTEGER NOT NULL,
    CONSTRAINT device_no_solve_no_place
        CHECK (solved_ms IS NOT NULL
               OR (solved_floor_id IS NULL AND solved_room_id IS NULL AND solved_x_m IS NULL AND solved_y_m IS NULL
                   AND solved_z_m IS NULL AND solved_room_confidence_percent IS NULL
                   AND solved_certainty_radius_m IS NULL)),
    CONSTRAINT device_followed_is_not_ignored CHECK (followed = 0 OR ignored = 0),
    -- The parent key of a stay that runs.
    UNIQUE (id, guest_tag),
    CONSTRAINT device_solved_place_complete CHECK ((solved_x_m IS NULL) = (solved_y_m IS NULL)),
    CONSTRAINT device_with_facts_of_a_person_is_known
        CHECK (known = 1 OR (name IS NULL AND height_above_floor_m IS NULL AND stationary_reference = 0 AND locate_screen_viewer = 0 AND guest_tag = 0 AND switches_room_lights = 1
                             AND alone_in_beacon_report = 0 AND rssi_at_1m_dbm IS NULL AND assigned_room_id IS NULL))
) STRICT;
-- One device at most is the viewer of the Locate screen.
CREATE UNIQUE INDEX device_locate_screen_viewer ON device (locate_screen_viewer) WHERE locate_screen_viewer = 1;

-- The place at which a person put a device, such as a beacon on a shelf. A device with no row has none. A receiver's own
-- beacon has none: its place is the receiver's place while the setting 'receiver_beacons' is on. The room of the place is
-- the room that holds it, as for an entity.
CREATE TABLE device_place (
    -- The device.
    device_id             INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE RESTRICT,
    -- 1: a person pinned the device, because it never moves. The solver then works out no place for it, and it can give
    -- automatic calibration points. 0: it lies there for one point, such as for Beacon Tune.
    pinned                INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    -- The floor of the place.
    floor_id              INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The floorplan on which a person put the device. When the placement of that floorplan changes, the engine moves the
    -- device with it.
    drawn_on_floorplan_id INTEGER,
    -- The x of the place in the house.
    x_m                   REAL NOT NULL,
    -- The y of the place in the house.
    y_m                   REAL NOT NULL,
    FOREIGN KEY (drawn_on_floorplan_id, floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE
) STRICT;

-- The alert of a device: a message to a person when the device moves. A device with no row has no alert. While a guest has
-- the device in a running stay, this alert is quiet, and the stay sends its own (`guest_stay`).
CREATE TABLE device_alert (
    -- The device.
    device_id                     INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE RESTRICT,
    -- ---- when the alert goes
    -- 1: when the device changes its room.
    on_room_change                INTEGER NOT NULL DEFAULT 0 CHECK (on_room_change IN (0, 1)),
    -- 1: when the device arrives at the house.
    on_arrival                    INTEGER NOT NULL DEFAULT 0 CHECK (on_arrival IN (0, 1)),
    -- 1: when the device leaves the house.
    on_departure                  INTEGER NOT NULL DEFAULT 0 CHECK (on_departure IN (0, 1)),
    -- ---- where the alert goes
    -- The e-mail address. The engine gives it to the bridge with each request to send. No support report and no log holds
    -- it. NULL: the alert goes to no e-mail address.
    email_address                 TEXT CONSTRAINT device_alert_email_address_limit CHECK (length(email_address) BETWEEN 3 AND 254),
    -- The notify service of Home Assistant, by its name. NULL: the alert goes to no notify service.
    home_assistant_notify_service TEXT CONSTRAINT device_alert_home_assistant_notify_service_limit CHECK (length(home_assistant_notify_service) BETWEEN 1 AND 120)
) STRICT;

-- A room that the alert of a device watches. An alert with no row here watches each room. A retired room stays
-- in the list and matches nothing, so an alert for that room alone is silent and never starts to watch each room.
CREATE TABLE device_alert_room (
    -- The device that has the alert.
    device_id INTEGER NOT NULL REFERENCES device_alert (device_id) ON DELETE CASCADE,
    -- A room that the alert watches.
    room_id   INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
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
-- The address that a device uses now is the one with the newest time of a proof or of a guess. When a tag goes back
-- to an earlier address, the engine clears each later guess and refuses those addresses, so the rule still holds. For
-- a Find My tag, the payload of that address gives the type of the tag, and its `last_heard_ms` is the time of the
-- tag's last report.
CREATE TABLE identifier_address (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The Bluetooth address. NULL: the row is for an ESPresense id with no address.
    address                  TEXT UNIQUE CONSTRAINT identifier_address_address_form CHECK (address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The id that an ESPresense node gave for the address, such as `apple:1005:9-26`. Many addresses can
    -- have one id, so the id is no identity. A row with no Bluetooth address has the id as its key. NULL: no ESPresense
    -- node named the address.
    espresense_id            TEXT CONSTRAINT identifier_address_espresense_id_limit CHECK (length(espresense_id) BETWEEN 1 AND 120),
    -- What a radio said of the address. The engine computes the form of its top bits from the address.
    address_type             TEXT NOT NULL DEFAULT 'unknown' CONSTRAINT identifier_address_address_type_words CHECK (address_type IN ('public', 'random', 'unknown')),
    -- ---- the proven device of the address
    -- The device that the address belongs to, by a proof. The engine empties the link before it deletes the device, so the
    -- address and its history stay. NULL: the engine only heard the address, or a rule guessed its device.
    device_id                INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- The proof. 'first': the address by which the engine first listed the device. 'person': a person's word.
    -- 'public': a public address. 'phone_key', 'ibeacon' and 'eddystone': the identifier of that kind. A later proof
    -- of another kind takes the place of 'first'.
    device_proof             TEXT CONSTRAINT identifier_address_device_proof_words CHECK (device_proof IN ('first', 'person', 'public', 'phone_key', 'ibeacon', 'eddystone')),
    -- The time of the proof.
    device_proven_ms         INTEGER,
    -- The time at which the engine proved that the address is a public address. NULL: no such proof.
    public_address_proven_ms INTEGER,
    -- ---- what the address sent last
    -- The name in the last advertisement that had one. An advertisement with no name leaves it as it is. NULL: no
    -- advertisement had one.
    advertised_name          TEXT CONSTRAINT identifier_address_advertised_name_limit CHECK (length(advertised_name) BETWEEN 1 AND 248),
    -- The transmit power that the last advertisement stated. NULL: it stated none.
    transmit_power_dbm       INTEGER,
    -- ---- the life of the row
    -- The time at which the engine first heard the address.
    first_heard_ms           INTEGER NOT NULL,
    -- The time at which the engine last heard the address. The engine holds the exact time in memory, and
    -- writes this column at a slow rate.
    last_heard_ms            INTEGER NOT NULL,
    CONSTRAINT identifier_address_has_a_key CHECK (address IS NOT NULL OR espresense_id IS NOT NULL),
    CONSTRAINT identifier_address_proof_complete
        CHECK ((device_id IS NULL) = (device_proof IS NULL) AND (device_id IS NULL) = (device_proven_ms IS NULL)),
    CONSTRAINT identifier_address_public_proof_has_time CHECK (device_proof IS NOT 'public' OR public_address_proven_ms IS NOT NULL)
) STRICT;
-- A row with no Bluetooth address has its ESPresense id as its key.
CREATE UNIQUE INDEX identifier_address_espresense_key ON identifier_address (espresense_id) WHERE address IS NULL;
-- The addresses of a device, in the order of their proofs.
CREATE INDEX identifier_address_by_device ON identifier_address (device_id, device_proven_ms) WHERE device_id IS NOT NULL;
-- The addresses with no proven device. The retention finds the ones that expire here.
CREATE INDEX identifier_address_stranger ON identifier_address (last_heard_ms) WHERE device_id IS NULL;

-- A guess that an address is the next address of a device. The Find My rule and the address rotation rule make guesses. A
-- guess is no identity. The screen shows the device at the address, and the Find My rule reads the address's level for the
-- tag's place. No calibration and no learning reads a guess, also after a person confirmed it. A proof ends a guess.
CREATE TABLE identifier_address_guess (
    -- The address.
    identifier_address_id INTEGER PRIMARY KEY REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- The device of the guess.
    device_id             INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- The rule that made the guess.
    guess_rule            TEXT NOT NULL CONSTRAINT identifier_address_guess_guess_rule_words CHECK (guess_rule IN ('findmy', 'address_rotation')),
    -- 1: a person answered yes to the engine's question about the guess. The guess stays a guess, because the person
    -- judged by the screen and not by an identity that the radio proves, such as a phone key.
    confirmed_by_person   INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_person IN (0, 1)),
    -- The Find My rule alone. 1: the tag was near its owner when the rule guessed this address. NULL: another rule, or the
    -- tag did not say it.
    tag_near_owner        INTEGER CHECK (tag_near_owner IN (0, 1)),
    -- The time of the guess.
    guessed_ms            INTEGER NOT NULL,
    CONSTRAINT identifier_address_guess_near_owner_is_findmy CHECK (tag_near_owner IS NULL OR guess_rule = 'findmy')
) STRICT;
-- The guesses for a device, in their order.
CREATE INDEX identifier_address_guess_by_device ON identifier_address_guess (device_id, guessed_ms);
-- A proof takes the place of a guess, and no rule guesses for a proven address.
CREATE TRIGGER identifier_address_proof_ends_guess AFTER UPDATE OF device_id ON identifier_address
WHEN NEW.device_id IS NOT NULL BEGIN
    DELETE FROM identifier_address_guess WHERE identifier_address_id = NEW.id;
END;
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
    company_number_or_uuid TEXT NOT NULL CONSTRAINT identifier_address_payload_company_number_or_uuid_limit CHECK (length(company_number_or_uuid) BETWEEN 1 AND 36),
    -- The bytes of the data. NULL: a service UUID.
    payload_data           BLOB,
    PRIMARY KEY (identifier_address_id, payload_type, company_number_or_uuid),
    CONSTRAINT identifier_address_payload_uuid_has_no_data
        CHECK ((payload_type = 'service_uuid') = (payload_data IS NULL))
) STRICT, WITHOUT ROWID;
-- The addresses that sent the data of one company or of one service.
CREATE INDEX identifier_address_payload_by_company_number_or_uuid ON identifier_address_payload (payload_type, company_number_or_uuid);

-- An address that a rule or a person refused for a device, so that no rule joins the two again. The address is
-- a value and no link, because the refusal stays when the address's own row expires. The engine keeps the newest 64
-- refusals of each device.
CREATE TABLE identifier_address_refusal (
    -- The device that the address was refused for.
    device_id  INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- The refused Bluetooth address.
    address    TEXT NOT NULL CONSTRAINT identifier_address_refusal_address_form CHECK (address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The time of the refusal.
    refused_ms INTEGER NOT NULL,
    PRIMARY KEY (device_id, address)
) STRICT, WITHOUT ROWID;

-- A question to a person: is this address the next address of that device. The answer removes the row. A device
-- has one open question at most. The question is no guess: the address rotation rule could not decide, so the
-- address has none.
CREATE TABLE identifier_address_question (
    -- The device that the question is about.
    device_id             INTEGER PRIMARY KEY REFERENCES device (id) ON DELETE CASCADE,
    -- The address that the question is about.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE CASCADE,
    -- 'place': the address sends the device's data, and its levels do not prove the device's place. 'weak':
    -- the address is at the device's place, and only its maker and kind agree. 'gap': the address came long
    -- after the device went silent, with the device's name or data.
    question_reason       TEXT NOT NULL CONSTRAINT identifier_address_question_question_reason_words CHECK (question_reason IN ('gap', 'place', 'weak')),
    -- The time at which the engine made the question.
    asked_ms              INTEGER NOT NULL
) STRICT;
-- The question about an address, for the delete of the address.
CREATE INDEX identifier_address_question_by_address ON identifier_address_question (identifier_address_id);

-- An iBeacon identity. One identity is one device, unless the engine proved that several devices send it. Once proven,
-- the identity is shared for good, also when a person deletes devices until one is left. So the proof is a fact of the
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
    UNIQUE (uuid, major, minor),
    CONSTRAINT identifier_ibeacon_proof_complete CHECK ((shared_since_ms IS NULL) = (shared_reason IS NULL))
) STRICT;

-- The proof stays while the row does.
CREATE TRIGGER identifier_ibeacon_proof_stays AFTER UPDATE OF shared_since_ms ON identifier_ibeacon
WHEN OLD.shared_since_ms IS NOT NULL AND NEW.shared_since_ms IS NULL BEGIN
    SELECT RAISE(ABORT, 'an identity that several devices send stays shared');
END;

-- A device that sends an iBeacon identity. An identity with no proof has one device. A shared one has 100 at most.
--
-- When the engine tells a device apart, the device that a person made something on keeps its row, its name and its
-- place. The engine moves the addresses that belong to the others to new devices.
CREATE TABLE identifier_ibeacon_device (
    -- The identity.
    identifier_ibeacon_id    INTEGER NOT NULL REFERENCES identifier_ibeacon (id) ON DELETE CASCADE,
    -- A device that sends it.
    device_id                INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- 1: the one device for each sender of the identity whose address can change. An advertisement of the
    -- identity from an address that belongs to no other device goes to this device. When one address of it stays long
    -- enough, the device keeps that address and gives the mark to a new device.
    takes_changing_addresses INTEGER NOT NULL DEFAULT 0 CHECK (takes_changing_addresses IN (0, 1)),
    -- ---- the life of the row
    -- The time at which the engine first heard the device send the identity.
    first_heard_ms           INTEGER NOT NULL,
    -- The time at which the engine last heard the device send the identity.
    last_heard_ms            INTEGER NOT NULL,
    PRIMARY KEY (identifier_ibeacon_id, device_id)
) STRICT, WITHOUT ROWID;
-- One device at most takes the changing addresses of an identity.
CREATE UNIQUE INDEX identifier_ibeacon_device_one_changing ON identifier_ibeacon_device (identifier_ibeacon_id) WHERE takes_changing_addresses = 1;
-- The identities of a device.
CREATE INDEX identifier_ibeacon_device_by_device ON identifier_ibeacon_device (device_id);
-- A second device needs the proof. The engine writes the proof first.
CREATE TRIGGER identifier_ibeacon_device_insert_needs_proof AFTER INSERT ON identifier_ibeacon_device
WHEN (SELECT shared_since_ms FROM identifier_ibeacon WHERE id = NEW.identifier_ibeacon_id) IS NULL
     AND (SELECT count(*) FROM identifier_ibeacon_device WHERE identifier_ibeacon_id = NEW.identifier_ibeacon_id) > 1 BEGIN
    SELECT RAISE(ABORT, 'an identity with no proof has one device');
END;
-- An identity with no proof goes with its device. A shared one stays, so that the proof stays.
CREATE TRIGGER identifier_ibeacon_goes_with_last_device AFTER DELETE ON identifier_ibeacon_device
WHEN NOT EXISTS (SELECT 1 FROM identifier_ibeacon_device WHERE identifier_ibeacon_id = OLD.identifier_ibeacon_id) BEGIN
    DELETE FROM identifier_ibeacon WHERE id = OLD.identifier_ibeacon_id AND shared_since_ms IS NULL;
END;

-- An Eddystone UID. One UID is one device.
CREATE TABLE identifier_eddystone (
    -- The key of the row.
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The UID's namespace: 20 hexadecimal digits.
    namespace      TEXT NOT NULL CONSTRAINT identifier_eddystone_namespace_form CHECK (length(namespace) = 20 AND namespace NOT GLOB '*[^0-9a-f]*'),
    -- The UID's instance: 12 hexadecimal digits.
    instance       TEXT NOT NULL CONSTRAINT identifier_eddystone_instance_form CHECK (length(instance) = 12 AND instance NOT GLOB '*[^0-9a-f]*'),
    -- The device that sends the UID.
    device_id      INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    -- The time at which the engine first heard the UID.
    first_heard_ms INTEGER NOT NULL,
    -- The time at which the engine last heard the UID.
    last_heard_ms  INTEGER NOT NULL,
    UNIQUE (namespace, instance)
) STRICT;
-- The UIDs of a device.
CREATE INDEX identifier_eddystone_by_device ON identifier_eddystone (device_id);

-- A phone key (the Bluetooth Identity Resolving Key). One key is one device, and a device can hold several keys after a
-- person joined two devices.
CREATE TABLE identifier_phone_key (
    -- The key of the row.
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that the phone key resolves.
    device_id                     INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The phone key: 32 hexadecimal digits. The engine accepts it in each of its two byte orders as one key, so
    -- the column holds the order of the two whose text compares lower. It is a secret: no support report and no log holds
    -- it. Each copy of the database does.
    identity_resolving_key        TEXT NOT NULL UNIQUE CONSTRAINT identifier_phone_key_identity_resolving_key_form CHECK (length(identity_resolving_key) = 32 AND identity_resolving_key NOT GLOB '*[^0-9a-f]*'),
    -- The phone's name at the time that the key came in. `device.name` is the name that a person gave the
    -- device, and the screen shows that one first.
    phone_name                    TEXT NOT NULL CONSTRAINT identifier_phone_key_phone_name_limit CHECK (length(phone_name) BETWEEN 1 AND 120),
    -- What brought the key in. 'person': a person typed it. 'capture_board': an ESP32 board that captures a phone's
    -- key.
    obtained_by                   TEXT NOT NULL DEFAULT 'person' CONSTRAINT identifier_phone_key_obtained_by_words CHECK (obtained_by IN ('person', 'capture_board')),
    -- The phone's device in Home Assistant. NULL: the key is tied to none.
    home_assistant_device_id      TEXT CONSTRAINT identifier_phone_key_home_assistant_device_id_limit CHECK (length(home_assistant_device_id) BETWEEN 1 AND 255),
    -- The time at which the key was tied to that device. Where two keys name one such device, the newer tie
    -- wins. NULL: the key is tied to none, or the time of the tie is not known.
    home_assistant_device_tied_ms INTEGER,
    CONSTRAINT identifier_phone_key_tie_needs_device
        CHECK (home_assistant_device_id IS NOT NULL OR home_assistant_device_tied_ms IS NULL)
) STRICT;
-- The keys of a device.
CREATE INDEX identifier_phone_key_by_device ON identifier_phone_key (device_id);

-- A Home Assistant entity that stands for the device, such as a device tracker. An entity stands for one device at most.
CREATE TABLE identifier_entity (
    -- The entity.
    entity_id INTEGER PRIMARY KEY REFERENCES entity (id) ON DELETE RESTRICT,
    -- The device that the entity stands for.
    device_id INTEGER NOT NULL REFERENCES device (id) ON DELETE CASCADE
) STRICT;
-- The entities of a device.
CREATE INDEX identifier_entity_by_device ON identifier_entity (device_id);

-- ====================================================================== 7. The receivers

-- A radio that hears advertisements and reports each one with its signal level, such as a Bluetooth proxy. A
-- report that names no source makes no receiver, and the engine drops it.
CREATE TABLE receiver (
    -- The key of the row.
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The word by which a feed names the receiver in each report, which is no key of PadSpan's own: a Bluetooth
    -- address as text, `espresense_<node>` or `tasmota_<topic>`. The letter case makes no
    -- difference. The address of a receiver that also sends is a row of `identifier_address`, through
    -- `device_id`.
    feed_source_id              TEXT NOT NULL UNIQUE COLLATE NOCASE CONSTRAINT receiver_feed_source_id_limit CHECK (length(feed_source_id) BETWEEN 1 AND 120),
    -- The kind of feed that the receiver's reports come from.
    receiver_type               TEXT NOT NULL DEFAULT 'bluetooth' CONSTRAINT receiver_receiver_type_words CHECK (receiver_type IN ('bluetooth', 'espresense', 'tasmota')),
    -- The name that a person gave the receiver. NULL: a person gave none.
    name                        TEXT CONSTRAINT receiver_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- The device row of the receiver, where the receiver also sends advertisements. NULL: it sends none, or
    -- that device went.
    device_id                   INTEGER UNIQUE REFERENCES device (id) ON DELETE SET NULL,
    -- The receiver's device in Home Assistant. NULL: Home Assistant has no device for it.
    home_assistant_device_id    TEXT CONSTRAINT receiver_home_assistant_device_id_limit CHECK (length(home_assistant_device_id) BETWEEN 1 AND 255),
    -- ---- the room
    -- The room that the receiver stands for. The floor of this room is the receiver's floor for the learned
    -- numbers of the floors, and a room with no floor gives none. NULL: the receiver stands for no room.
    room_id                     INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- 'person': a person set the room, or took it away, and the sync then changes nothing. 'home_assistant_sync': the
    -- engine takes the room from Home Assistant.
    room_decided_by             TEXT NOT NULL DEFAULT 'home_assistant_sync' CONSTRAINT receiver_room_decided_by_words CHECK (room_decided_by IN ('person', 'home_assistant_sync')),
    -- ---- the place in the house
    -- The floor of the place. The solver's distances use this floor, also where the room is on another one.
    -- NULL in the floor, the x and the y: nobody placed the receiver.
    placed_floor_id             INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    placed_x_m                  REAL,
    -- The y of the place in the house.
    placed_y_m                  REAL,
    -- The height of the receiver above its floor. A receiver can have a height and no place. NULL: the default height.
    height_above_floor_m        REAL CONSTRAINT receiver_height_above_floor_m_limit CHECK (height_above_floor_m BETWEEN -50 AND 100),
    -- The floorplan on which a person placed the receiver. When the place of that floorplan changes, the engine
    -- moves the receiver's place with it.
    drawn_on_floorplan_id       INTEGER,
    -- ---- the signal
    -- A value that the engine adds to each level of the receiver. It is an input of the solver, and no result. A person sets
    -- up to 20dB, and a shift of the levels to a new board adds up to 30dB.
    rssi_offset_db              REAL NOT NULL DEFAULT 0 CONSTRAINT receiver_rssi_offset_db_limit CHECK (rssi_offset_db BETWEEN -50 AND 50),
    -- The weakest level of the receiver that the engine uses. A person sets it. NULL: no limit.
    weakest_accepted_rssi_dbm   REAL CONSTRAINT receiver_weakest_accepted_rssi_dbm_limit CHECK (weakest_accepted_rssi_dbm BETWEEN -110 AND -30),
    -- ---- a receiver that a person took out of use. The engine then uses no level of it. NULL in the reason and in the
    -- ---- time: the receiver is in use.
    -- Why it is out of use, for the mark on the screens. 'lost': a person marked it as lost. 'switched_off': a person
    -- switched it off in PadSpan, such as after it moved.
    out_of_use_reason           TEXT CONSTRAINT receiver_out_of_use_reason_words CHECK (out_of_use_reason IN ('lost', 'switched_off')),
    -- The time from which it is out of use.
    out_of_use_since_ms         INTEGER,
    -- 1: a person dismissed the notice that the receiver is out of use and still works.
    out_of_use_notice_dismissed INTEGER NOT NULL DEFAULT 0 CHECK (out_of_use_notice_dismissed IN (0, 1)),
    -- ---- the calibration
    -- The time from which the receiver's levels count for a new calibration point. A person sets it at a clear of the
    -- receiver's calibration, and at the act of the Cleanup card that sets its older levels aside. NULL: each level counts.
    calibration_start_ms        INTEGER,
    -- What the Cleanup card said of the receiver when a person answered that it is placed right, by the word of the
    -- card's check. The card lists the receiver again only with another word. NULL: no such answer.
    cleanup_accepted_finding    TEXT CONSTRAINT receiver_cleanup_accepted_finding_limit CHECK (length(cleanup_accepted_finding) BETWEEN 1 AND 40),
    -- ---- the life of the row
    -- The time at which the receiver left the house. NULL: the receiver is in the house, in use or out of use.
    retired_ms                  INTEGER,
    CONSTRAINT receiver_place_complete
        CHECK ((placed_x_m IS NULL) = (placed_floor_id IS NULL) AND (placed_y_m IS NULL) = (placed_floor_id IS NULL)),
    CONSTRAINT receiver_floorplan_needs_place CHECK (drawn_on_floorplan_id IS NULL OR placed_floor_id IS NOT NULL),
    CONSTRAINT receiver_out_of_use_complete CHECK ((out_of_use_reason IS NULL) = (out_of_use_since_ms IS NULL)),
    CONSTRAINT receiver_in_use_has_no_notice CHECK (out_of_use_reason IS NOT NULL OR out_of_use_notice_dismissed = 0),
    FOREIGN KEY (drawn_on_floorplan_id, placed_floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE
) STRICT;

-- ====================================================================== 8. The persons

-- A person of Home Assistant that PadSpan knows: someone who carries devices, and who can have a figure in the
-- 3D house. The row stays when Home Assistant loses the person, until somebody deletes it in PadSpan.
CREATE TABLE person (
    -- The key of the row.
    id                             INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The person's entity in Home Assistant, of the domain `person`.
    entity_id                      INTEGER NOT NULL UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- ---- the person's figure in the 3D house
    -- How the figure was made: from a photo, or built by hand. NULL: the person has no figure.
    house3d_figure_creation_method TEXT CONSTRAINT person_house3d_figure_creation_method_words CHECK (house3d_figure_creation_method IN ('photo', 'build')),
    -- The settings of the figure, as the builder of figures reads them. The engine reads no value inside.
    -- NULL: the person has no figure.
    house3d_figure_parameters      TEXT CHECK (house3d_figure_parameters IS NULL OR json_valid(house3d_figure_parameters)),
    CONSTRAINT person_figure_complete CHECK ((house3d_figure_creation_method IS NULL) = (house3d_figure_parameters IS NULL))
) STRICT;

-- A device that a person carries.
CREATE TABLE person_device (
    -- The person.
    person_id     INTEGER NOT NULL REFERENCES person (id) ON DELETE RESTRICT,
    -- A device that the person carries.
    device_id     INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The place of the device in the order in which a person picked the devices.
    list_position INTEGER NOT NULL,
    PRIMARY KEY (person_id, device_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 9. The Home Assistant entities

-- A Home Assistant entity that PadSpan uses: one that a person configured here, such as a lamp with a place, or one that
-- another row names, such as the sensor of a door. The row holds what a person can store for each entity: a place on a
-- floor, a height, the look of its mark on the flat view, its look in the 3D house, and the choices for the lists and
-- the controls. The room of the entity is the room that holds its place.
--
-- The engine makes the row when a person first stores something for the entity or links to it. It deletes a row that holds
-- nothing and that no other row names. The row stays when Home Assistant loses the entity. Where Home Assistant gives an
-- entity the id of another row, the entity of that row is gone there: the engine moves the links to the row that takes the
-- id, and deletes the other one.
CREATE TABLE entity (
    -- The key of the row.
    id                                INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The entity's id in Home Assistant: its domain, a dot and its own part, such as `light.desk`.
    home_assistant_entity_id          TEXT NOT NULL UNIQUE CONSTRAINT entity_home_assistant_entity_id_form CHECK (home_assistant_entity_id GLOB '?*.?*' AND length(home_assistant_entity_id) <= 255),
    -- The domain of that id: the part before the dot, such as `light`. SQLite computes it.
    domain                            TEXT NOT NULL GENERATED ALWAYS AS (substr(home_assistant_entity_id, 1, instr(home_assistant_entity_id, '.') - 1)) STORED,
    -- The label that a person gave the entity's mark. NULL: a person gave none.
    name                              TEXT CONSTRAINT entity_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- ---- the place in the house
    -- The floor of the entity. NULL in the floor, the x and the y: the entity has no place.
    placed_floor_id                   INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    placed_x_m                        REAL,
    -- The y of the place in the house.
    placed_y_m                        REAL,
    -- The height of the entity above its floor. An entity can have a height and no place. NULL: the default
    -- height of the entity's kind.
    height_above_floor_m              REAL CONSTRAINT entity_height_above_floor_m_limit CHECK (height_above_floor_m BETWEEN -50 AND 100),
    -- The floorplan on which a person placed the entity.
    drawn_on_floorplan_id             INTEGER,
    -- ---- the mark on the flat view
    -- The shape of the mark that a person chose. NULL: the shape follows from the entity.
    flat_view_marker_shape            TEXT CONSTRAINT entity_flat_view_marker_shape_words CHECK (flat_view_marker_shape IN ('hex', 'circle', 'bar', 'line', 'square', 'triangle',
                                         'diamond', 'fan', 'sconce', 'pendant', 'chandelier', 'perimeter', 'motion', 'tempreadout',
                                         'humidityreadout', 'airquality', 'lock', 'door', 'flood', 'smokealarm', 'wifiap')),
    -- The colour of the mark. NULL: the default colour.
    flat_view_marker_colour           TEXT CONSTRAINT entity_flat_view_marker_colour_form CHECK (flat_view_marker_colour GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    -- The turn of the mark.
    flat_view_marker_rotation_degrees REAL NOT NULL DEFAULT 0,
    -- The width of the mark. NULL: the default size.
    flat_view_marker_width_m          REAL CONSTRAINT entity_flat_view_marker_width_m_limit CHECK (flat_view_marker_width_m > 0),
    -- The length of the mark. NULL: the default size.
    flat_view_marker_length_m         REAL CONSTRAINT entity_flat_view_marker_length_m_limit CHECK (flat_view_marker_length_m > 0),
    -- The distance from the room's walls to a mark with the shape `perimeter`. 0 puts the mark on the wall
    -- line. NULL: the default distance.
    flat_view_marker_margin_m         REAL CONSTRAINT entity_flat_view_marker_margin_m_limit CHECK (flat_view_marker_margin_m >= 0),
    -- 'excluded': the floorplan's screens draw and count nothing for the entity. 'included': a person decided that the
    -- entity belongs there. NULL: nobody decided, and the screens treat the entity as included.
    flat_view_listing                 TEXT CONSTRAINT entity_flat_view_listing_words CHECK (flat_view_listing IN ('excluded', 'included')),
    -- 1: a person hid the entity on the floorplan. The other screens still show and count it.
    hidden_in_flat_view               INTEGER NOT NULL DEFAULT 0 CHECK (hidden_in_flat_view IN (0, 1)),
    -- ---- the look in the 3D house
    -- What the 3D house draws a light as, by the client's word, such as `pendant`. A word that a version of
    -- the client does not know stays, so the list is open. NULL: the client guesses.
    house3d_light_fixture_type        TEXT CONSTRAINT entity_house3d_light_fixture_type_limit CHECK (length(house3d_light_fixture_type) BETWEEN 1 AND 40),
    -- ---- the choices for the controls
    -- The type of a light that a person set, where the type that the entity shows is wrong. NULL: none set.
    light_type                        TEXT CONSTRAINT entity_light_type_words CHECK (light_type IN ('wled', 'partition', 'plain', 'fan')),
    -- 1: a person marked the entity as one that opens a door or a window, because nothing in Home Assistant says so. The
    -- editor of a door then offers it as the opener, and the room's controls treat it as one, also with no door drawn.
    opens_a_door                      INTEGER NOT NULL DEFAULT 0 CHECK (opens_a_door IN (0, 1)),
    -- 'excluded': a person said that this moisture sensor is no leak sensor, such as a rain sensor. 'included': it is one in
    -- any case. NULL: nobody decided, and the bridge leaves out the rain sensors that it knows.
    leak_sensor_listing               TEXT CONSTRAINT entity_leak_sensor_listing_words CHECK (leak_sensor_listing IN ('excluded', 'included')),
    -- 1: a person said that the metered device of this power sensor always runs, such as a fridge. Its power does not count
    -- for an empty room.
    always_on_power                   INTEGER NOT NULL DEFAULT 0 CHECK (always_on_power IN (0, 1)),
    -- 1: a person chose that the vacation mode leaves this light on through the evening. Ten lights at most.
    vacation_evening_light            INTEGER NOT NULL DEFAULT 0 CHECK (vacation_evening_light IN (0, 1)),
    -- ---- a media player alone
    -- The room that the player plays in. It is apart from the place of a mark, because a zone of a system for the whole
    -- house has no place of its own. NULL: nobody matched the player to a room, or it is in none.
    media_player_room_id              INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The place of the player in the order of the players in that room. The room's controls follow the first one that is
    -- there. NULL: the player has no room.
    media_player_list_position        INTEGER,
    -- 1: a person decided that the player is in no room of the house. The engine then never guesses a room for it again.
    media_player_in_no_room           INTEGER NOT NULL DEFAULT 0 CHECK (media_player_in_no_room IN (0, 1)),
    -- The highest volume that the room's controls set, as a share of the full volume. NULL: no limit.
    media_player_volume_limit         REAL CONSTRAINT entity_media_player_volume_limit_limit CHECK (media_player_volume_limit BETWEEN 0.1 AND 1),
    CONSTRAINT entity_place_complete
        CHECK ((placed_x_m IS NULL) = (placed_floor_id IS NULL) AND (placed_y_m IS NULL) = (placed_floor_id IS NULL)),
    CONSTRAINT entity_floorplan_needs_place CHECK (drawn_on_floorplan_id IS NULL OR placed_x_m IS NOT NULL),
    CONSTRAINT entity_light_type_needs_light
        CHECK (light_type IS NULL OR domain = 'light'),
    CONSTRAINT entity_opener_domain
        CHECK (opens_a_door = 0 OR domain IN ('cover', 'switch', 'button', 'script')),
    CONSTRAINT entity_media_player_facts_need_media_player
        CHECK ((media_player_volume_limit IS NULL AND media_player_room_id IS NULL AND media_player_in_no_room = 0)
               OR domain = 'media_player'),
    CONSTRAINT entity_leak_sensor_needs_binary_sensor CHECK (leak_sensor_listing IS NULL OR domain = 'binary_sensor'),
    CONSTRAINT entity_always_on_power_needs_sensor CHECK (always_on_power = 0 OR domain = 'sensor'),
    CONSTRAINT entity_vacation_evening_light_domain CHECK (vacation_evening_light = 0 OR domain IN ('light', 'switch')),
    -- The parent key of a link that lists its domains.
    UNIQUE (id, domain),
    CONSTRAINT entity_media_player_room_complete CHECK ((media_player_room_id IS NULL) = (media_player_list_position IS NULL)),
    CONSTRAINT entity_media_player_in_no_room_names_none CHECK (media_player_in_no_room = 0 OR media_player_room_id IS NULL),
    FOREIGN KEY (drawn_on_floorplan_id, placed_floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE
) STRICT;
-- A new id of an entity has the domain of the old one, as Home Assistant itself demands. So a link that takes one domain
-- stays right after it.
CREATE TRIGGER entity_keeps_its_domain AFTER UPDATE OF home_assistant_entity_id ON entity
WHEN NEW.domain <> OLD.domain BEGIN
    SELECT RAISE(ABORT, 'an entity keeps its domain');
END;

-- What a person set for one source of a media player: another name, its place in the list, or that the room's
-- controls do not show it. A source with no row has its own name and stands after each source with a place.
CREATE TABLE entity_media_source (
    -- The media player.
    entity_id     INTEGER NOT NULL REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name of the source, as the media player gives it.
    source_name   TEXT NOT NULL CONSTRAINT entity_media_source_source_name_limit CHECK (length(source_name) BETWEEN 1 AND 100),
    -- The name that a person gave the source, which the room's controls show. NULL: the source's own name.
    name          TEXT CONSTRAINT entity_media_source_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The place of the source in the list. NULL: after each source with a place.
    list_position INTEGER,
    -- 1: the room's controls do not show the source.
    hidden        INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    PRIMARY KEY (entity_id, source_name),
    CONSTRAINT entity_media_source_states_something
        CHECK (name IS NOT NULL OR list_position IS NOT NULL OR hidden = 1)
) STRICT, WITHOUT ROWID;

-- A light that is a run along a line, such as a strip under a shelf. Its 2 to 64 points are rows of
-- `entity_light_run_point`. A light with no row here is no run, and the screen draws its line by a guess.
CREATE TABLE entity_light_run (
    -- The light.
    entity_id        INTEGER PRIMARY KEY REFERENCES entity (id) ON DELETE RESTRICT,
    -- The piece of furniture that the run follows. The points of such a run are in the frame of the piece.
    -- Before a piece goes, the engine writes each point of its runs as a point on the floor and clears this
    -- link. The link refuses the delete of a piece until then. NULL: the run is on the floor.
    house3d_piece_id INTEGER REFERENCES house3d_piece (id) ON DELETE RESTRICT,
    -- The way that the lights shine.
    facing_direction TEXT NOT NULL CONSTRAINT entity_light_run_facing_direction_words CHECK (facing_direction IN ('up', 'down', 'room', 'wall')),
    -- 1: the last point joins the first one.
    closed_loop      INTEGER NOT NULL DEFAULT 0 CHECK (closed_loop IN (0, 1)),
    -- How far a string of lights hangs down between two points. NULL: the run does not hang.
    sag_m            REAL CONSTRAINT entity_light_run_sag_m_limit CHECK (sag_m BETWEEN 0 AND 1.5),
    -- The distance between two bulbs of a string of lights. NULL: the run is a strip with no bulbs.
    spacing_m        REAL CONSTRAINT entity_light_run_spacing_m_limit CHECK (spacing_m BETWEEN 0.15 AND 2)
) STRICT;

-- One point of a run of lights. Where the run follows a piece of furniture, the point is in the frame of the piece: x
-- goes across it, y to its front, and the height counts from its bottom. Each other point is a place on the light's floor.
CREATE TABLE entity_light_run_point (
    -- The run's light.
    entity_id          INTEGER NOT NULL REFERENCES entity_light_run (entity_id) ON DELETE CASCADE,
    -- The place of the point along the run, from 0.
    line_position      INTEGER NOT NULL CONSTRAINT entity_light_run_point_line_position_limit CHECK (line_position BETWEEN 0 AND 63),
    -- The x of the point.
    x_m                REAL NOT NULL,
    -- The y of the point.
    y_m                REAL NOT NULL,
    -- The height of the point above the floor or above the bottom of the piece.
    height_m           REAL NOT NULL CONSTRAINT entity_light_run_point_height_m_limit CHECK (height_m BETWEEN 0 AND 10),
    -- 1: the stretch from this point to the next point is wire with no light.
    wire_to_next_point INTEGER NOT NULL DEFAULT 0 CHECK (wire_to_next_point IN (0, 1)),
    PRIMARY KEY (entity_id, line_position)
) STRICT, WITHOUT ROWID;

-- A preset: the states of lights and fans of the whole house that a person saved under a name, and can set again.
CREATE TABLE house_preset (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the preset.
    name          TEXT NOT NULL CONSTRAINT house_preset_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The place of the preset in the list.
    list_position INTEGER NOT NULL,
    -- The time at which a person saved it.
    created_ms    INTEGER NOT NULL
) STRICT;

-- The saved state of one entity in a preset.
CREATE TABLE house_preset_entity (
    -- The preset.
    house_preset_id INTEGER NOT NULL REFERENCES house_preset (id) ON DELETE CASCADE,
    -- The light or the fan.
    entity_id             INTEGER NOT NULL REFERENCES entity (id) ON DELETE RESTRICT,
    -- The state, in the form that Home Assistant's action `scene.apply` takes, such as the brightness and the colour of a
    -- light. The engine checks the form at the save and gives it back whole.
    saved_state           TEXT NOT NULL CHECK (json_valid(saved_state)),
    PRIMARY KEY (house_preset_id, entity_id)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ the lights that PadSpan switches
-- These tables hold what a person set up. The bridge reads them and switches the lights. It keeps what runs in stores of its
-- own: the brightness and the colour that a light or a team has now, the last wake-up and the last bedtime of a team, the
-- last command to a WLED light with its result, and a light that somebody turned off by hand.

-- The lights of one room that go on and off as people move. A device that switches them has a 1 in
-- `device.switches_room_lights`. A room with no row: PadSpan switches no light in it. The switch for the whole house is a
-- setting. The rule of a retired room waits until the room comes back.
CREATE TABLE light_room_rule (
    -- The room.
    room_id                         INTEGER PRIMARY KEY REFERENCES room (id) ON DELETE RESTRICT,
    -- The time from which the room is empty until its lights go off.
    off_delay_s                     INTEGER NOT NULL DEFAULT 120 CONSTRAINT light_room_rule_off_delay_s_limit CHECK (off_delay_s BETWEEN 30 AND 3600),
    -- When the lights go on: always, after sunset alone, or while the light sensor is below its limit.
    turns_on_when                   TEXT NOT NULL DEFAULT 'always' CONSTRAINT light_room_rule_turns_on_when_words CHECK (turns_on_when IN ('always', 'after_sunset', 'below_light_level')),
    -- The light sensor, of the domain 'sensor'. NULL: the rule uses none.
    light_sensor_entity_id          INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The level of that sensor below which the lights go on.
    light_level_limit_lux           REAL CONSTRAINT light_room_rule_light_level_limit_lux_limit CHECK (light_level_limit_lux > 0),
    -- The start of the hours in which no light goes on, as minutes after midnight in local time. The span can pass midnight.
    -- NULL in both columns: no quiet hours.
    quiet_hours_start_minute_of_day INTEGER CONSTRAINT light_room_rule_quiet_hours_start_minute_of_day_limit CHECK (quiet_hours_start_minute_of_day BETWEEN 0 AND 1439),
    -- The end of these hours, as minutes after midnight in local time.
    quiet_hours_end_minute_of_day   INTEGER CONSTRAINT light_room_rule_quiet_hours_end_minute_of_day_limit CHECK (quiet_hours_end_minute_of_day BETWEEN 0 AND 1439),
    CONSTRAINT light_room_rule_light_level_complete
        CHECK ((turns_on_when = 'below_light_level') = (light_sensor_entity_id IS NOT NULL) AND (light_sensor_entity_id IS NULL) = (light_level_limit_lux IS NULL)),
    CONSTRAINT light_room_rule_quiet_hours_complete CHECK ((quiet_hours_start_minute_of_day IS NULL) = (quiet_hours_end_minute_of_day IS NULL))
) STRICT;

-- A light, a switch or a motion sensor of such a rule. One light can be in the rules of two rooms, such as a light in the
-- opening between them. It then goes off when both rooms are empty.
CREATE TABLE light_room_rule_entity (
    -- The room of the rule.
    room_id       INTEGER NOT NULL REFERENCES light_room_rule (room_id) ON DELETE CASCADE,
    -- The entity.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity. A light or a switch goes on and off by the rule. A motion sensor makes the light come
    -- faster.
    entity_domain TEXT NOT NULL CONSTRAINT light_room_rule_entity_entity_domain_words CHECK (entity_domain IN ('light', 'switch', 'binary_sensor')),
    PRIMARY KEY (room_id, entity_id),
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- A power team: a wall dimmer or a switch with the smart bulbs that it feeds, as one light in Home Assistant.
CREATE TABLE light_power_team (
    -- The key of the row. The team's light in Home Assistant takes its unique id from it.
    id                              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the team.
    name                            TEXT NOT NULL CONSTRAINT light_power_team_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The dimmer or the switch that feeds the bulbs. NULL: the bulbs always have power.
    power_entity_id                 INTEGER,
    -- The domain of that entity.
    power_entity_domain             TEXT CONSTRAINT light_power_team_power_entity_domain_words CHECK (power_entity_domain IN ('light', 'switch')),
    -- What off does: it turns the bulbs off, or it cuts their power.
    off_action                      TEXT NOT NULL DEFAULT 'bulbs_off' CONSTRAINT light_power_team_off_action_words CHECK (off_action IN ('bulbs_off', 'power_cut')),
    -- 1: the lights with the role 'colour_only' also follow the brightness of the day.
    colour_only_follows_brightness  INTEGER NOT NULL DEFAULT 0 CHECK (colour_only_follows_brightness IN (0, 1)),
    -- ---- the light of the day. The team is cool and bright at midday, warm at sunrise and sunset, and dim at night.
    -- 1: the team follows the day.
    follows_day                     INTEGER NOT NULL DEFAULT 0 CHECK (follows_day IN (0, 1)),
    -- The brightness at midday. NULL: the default.
    brightest_percent               INTEGER CONSTRAINT light_power_team_brightest_percent_limit CHECK (brightest_percent BETWEEN 1 AND 100),
    -- The brightness at night. NULL: the default.
    dimmest_percent                 INTEGER CONSTRAINT light_power_team_dimmest_percent_limit CHECK (dimmest_percent BETWEEN 1 AND 100),
    -- The colour temperature at midday. NULL: the default.
    coolest_kelvin                  INTEGER CONSTRAINT light_power_team_coolest_kelvin_limit CHECK (coolest_kelvin BETWEEN 1500 AND 9000),
    -- The colour temperature at sunrise and at sunset. NULL: the default.
    warmest_kelvin                  INTEGER CONSTRAINT light_power_team_warmest_kelvin_limit CHECK (warmest_kelvin BETWEEN 1500 AND 9000),
    -- After how long the day leads again, when a person changed the brightness or the colour by hand. NULL: when the team
    -- turns on the next time.
    hand_change_ends_after_minutes  INTEGER CONSTRAINT light_power_team_hand_change_ends_after_minutes_limit CHECK (hand_change_ends_after_minutes BETWEEN 1 AND 1440),
    -- 1: a colour that a person sets by hand stays for the day, also over off and on. It then ends at four in the morning.
    hand_colour_stays_for_day       INTEGER NOT NULL DEFAULT 0 CHECK (hand_colour_stays_for_day IN (0, 1)),
    -- ---- the dim and warm setting, at which a wake-up starts and a bedtime ends. NULL: the default.
    -- The brightness.
    sleep_brightness_percent        INTEGER CONSTRAINT light_power_team_sleep_brightness_percent_limit CHECK (sleep_brightness_percent BETWEEN 1 AND 100),
    -- The colour temperature.
    sleep_kelvin                    INTEGER CONSTRAINT light_power_team_sleep_kelvin_limit CHECK (sleep_kelvin BETWEEN 1500 AND 9000),
    -- ---- the wake-up. Its times are the rows of `light_power_team_weekday_time`.
    -- 1: the wake-up is on.
    wake_enabled                    INTEGER NOT NULL DEFAULT 0 CHECK (wake_enabled IN (0, 1)),
    -- How long the light fades up. It is full at the time of the wake-up.
    wake_fade_minutes               INTEGER NOT NULL DEFAULT 30 CONSTRAINT light_power_team_wake_fade_minutes_limit CHECK (wake_fade_minutes BETWEEN 1 AND 90),
    -- The brightness at the end of the fade.
    wake_brightness_percent         INTEGER NOT NULL DEFAULT 100 CONSTRAINT light_power_team_wake_brightness_percent_limit CHECK (wake_brightness_percent BETWEEN 1 AND 100),
    -- The colour temperature at the end of the fade.
    wake_kelvin                     INTEGER NOT NULL DEFAULT 4000 CONSTRAINT light_power_team_wake_kelvin_limit CHECK (wake_kelvin BETWEEN 1500 AND 9000),
    -- How long that light stays before the day leads again. NULL: until somebody turns it off.
    wake_light_stays_minutes        INTEGER DEFAULT 60 CONSTRAINT light_power_team_wake_light_stays_minutes_limit CHECK (wake_light_stays_minutes BETWEEN 1 AND 720),
    -- The start of the local day whose wake-up a person skipped. A day that is over counts for nothing. NULL: none.
    wake_skipped_day_start_ms       INTEGER,
    -- ---- the bedtime. Its times are rows of the same table.
    -- 1: the bedtime is on.
    bedtime_enabled                 INTEGER NOT NULL DEFAULT 0 CHECK (bedtime_enabled IN (0, 1)),
    -- How long a team that is on fades to its dim and warm setting, from the time of the bedtime.
    bedtime_fade_minutes            INTEGER NOT NULL DEFAULT 30 CONSTRAINT light_power_team_bedtime_fade_minutes_limit CHECK (bedtime_fade_minutes BETWEEN 1 AND 120),
    -- 1: the team goes off at the end of the fade. 0: it stays at the dim and warm setting.
    bedtime_turns_off               INTEGER NOT NULL DEFAULT 1 CHECK (bedtime_turns_off IN (0, 1)),
    -- ---- the night light: a team that somebody turns on in these hours comes on at its dim and warm setting
    -- The start of the hours, as minutes after midnight in local time. The span can pass midnight. NULL in both: none.
    night_light_start_minute_of_day INTEGER CONSTRAINT light_power_team_night_light_start_minute_of_day_limit CHECK (night_light_start_minute_of_day BETWEEN 0 AND 1439),
    -- The end of the hours.
    night_light_end_minute_of_day   INTEGER CONSTRAINT light_power_team_night_light_end_minute_of_day_limit CHECK (night_light_end_minute_of_day BETWEEN 0 AND 1439),
    CONSTRAINT light_power_team_power_entity_complete CHECK ((power_entity_id IS NULL) = (power_entity_domain IS NULL)),
    CONSTRAINT light_power_team_power_cut_needs_power_entity CHECK (off_action <> 'power_cut' OR power_entity_id IS NOT NULL),
    CONSTRAINT light_power_team_brightness_in_order CHECK (dimmest_percent <= brightest_percent),
    CONSTRAINT light_power_team_colour_in_order CHECK (warmest_kelvin <= coolest_kelvin),
    CONSTRAINT light_power_team_night_light_complete CHECK ((night_light_start_minute_of_day IS NULL) = (night_light_end_minute_of_day IS NULL)),
    FOREIGN KEY (power_entity_id, power_entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- A light of a power team. A light is in one team at most.
CREATE TABLE light_power_team_light (
    -- The light.
    entity_id           INTEGER PRIMARY KEY,
    -- The domain of that entity. The one value refuses each other one.
    entity_domain       TEXT NOT NULL DEFAULT 'light' CONSTRAINT light_power_team_light_entity_domain_words CHECK (entity_domain IN ('light')),
    -- The team.
    light_power_team_id INTEGER NOT NULL REFERENCES light_power_team (id) ON DELETE CASCADE,
    -- 'bulb': the team feeds the light and switches it. 'colour_only': the light stands beside the team. It shares the
    -- colour, and it keeps its own on and off.
    team_role           TEXT NOT NULL CONSTRAINT light_power_team_light_team_role_words CHECK (team_role IN ('bulb', 'colour_only')),
    -- ---- a light with the role 'colour_only' alone
    -- The dimmer or the switch that feeds the light. PadSpan reads it alone, to know when the light has power again. NULL:
    -- none, or the light is a bulb of the team.
    power_entity_id     INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    CONSTRAINT light_power_team_light_power_needs_role CHECK (team_role = 'colour_only' OR power_entity_id IS NULL),
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- When a team's day starts or ends, where a person changed it. An end with no row is the sun's own time.
CREATE TABLE light_power_team_day_end (
    -- The team.
    light_power_team_id    INTEGER NOT NULL REFERENCES light_power_team (id) ON DELETE CASCADE,
    -- Which end of the day it is.
    sun_event              TEXT NOT NULL CONSTRAINT light_power_team_day_end_sun_event_words CHECK (sun_event IN ('sunrise', 'sunset')),
    -- A fixed time in place of the sun's, as minutes after midnight in local time. NULL: the sun's time, by the next three.
    fixed_minute_of_day    INTEGER CONSTRAINT light_power_team_day_end_fixed_minute_of_day_limit CHECK (fixed_minute_of_day BETWEEN 0 AND 1439),
    -- The minutes from the sun's time to this end of the day. Below 0: before it.
    offset_minutes         INTEGER NOT NULL DEFAULT 0 CONSTRAINT light_power_team_day_end_offset_minutes_limit CHECK (offset_minutes BETWEEN -180 AND 180),
    -- The earliest time that counts, such as for a dawn at five in summer. NULL: no limit.
    earliest_minute_of_day INTEGER CONSTRAINT light_power_team_day_end_earliest_minute_of_day_limit CHECK (earliest_minute_of_day BETWEEN 0 AND 1439),
    -- The latest time that counts. NULL: no limit.
    latest_minute_of_day   INTEGER CONSTRAINT light_power_team_day_end_latest_minute_of_day_limit CHECK (latest_minute_of_day BETWEEN 0 AND 1439),
    PRIMARY KEY (light_power_team_id, sun_event),
    CONSTRAINT light_power_team_day_end_fixed_time_stands_alone
        CHECK (fixed_minute_of_day IS NULL OR (offset_minutes = 0 AND earliest_minute_of_day IS NULL AND latest_minute_of_day IS NULL)),
    CONSTRAINT light_power_team_day_end_states_something
        CHECK (fixed_minute_of_day IS NOT NULL OR offset_minutes <> 0 OR earliest_minute_of_day IS NOT NULL OR latest_minute_of_day IS NOT NULL),
    CONSTRAINT light_power_team_day_end_limits_in_order CHECK (earliest_minute_of_day <= latest_minute_of_day)
) STRICT, WITHOUT ROWID;

-- The time of a team's wake-up or of its bedtime on one day of the week. A day with no row has none.
CREATE TABLE light_power_team_weekday_time (
    -- The team.
    light_power_team_id INTEGER NOT NULL REFERENCES light_power_team (id) ON DELETE CASCADE,
    -- 'wake': the light is full at this time. 'bedtime': the fade starts at this time.
    time_type           TEXT NOT NULL CONSTRAINT light_power_team_weekday_time_time_type_words CHECK (time_type IN ('wake', 'bedtime')),
    -- The day of the week, from 0 for Monday to 6 for Sunday.
    weekday             INTEGER NOT NULL CONSTRAINT light_power_team_weekday_time_weekday_limit CHECK (weekday BETWEEN 0 AND 6),
    -- The time, as minutes after midnight in local time.
    minute_of_day       INTEGER NOT NULL CONSTRAINT light_power_team_weekday_time_minute_of_day_limit CHECK (minute_of_day BETWEEN 0 AND 1439),
    PRIMARY KEY (light_power_team_id, time_type, weekday)
) STRICT, WITHOUT ROWID;

-- WLED lights that act as one light.
CREATE TABLE light_wled_team (
    -- The key of the row.
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the team.
    name       TEXT NOT NULL CONSTRAINT light_wled_team_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- What keeps its lights equal: PadSpan, or the sync of WLED itself.
    run_by     TEXT NOT NULL CONSTRAINT light_wled_team_run_by_words CHECK (run_by IN ('padspan', 'wled_sync')),
    -- The sync group of WLED that is this team's own. NULL: PadSpan runs the team, so it needs none.
    sync_group INTEGER UNIQUE CONSTRAINT light_wled_team_sync_group_limit CHECK (sync_group BETWEEN 1 AND 8),
    CONSTRAINT light_wled_team_sync_group_fits_run_by CHECK ((sync_group IS NOT NULL) = (run_by = 'wled_sync'))
) STRICT;

-- A WLED light: one controller with its LEDs. Home Assistant can have several light entities for it, one for each segment,
-- and they change with the segments. So the row names the controller and no entity. The bridge finds the entities by the
-- address, through the WLED integration of Home Assistant.
CREATE TABLE light_wled (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The hardware address of the controller. It stays when the light gets another network address.
    mac_address        TEXT NOT NULL UNIQUE CONSTRAINT light_wled_mac_address_form CHECK (mac_address GLOB '[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]'),
    -- The team. NULL: the light is in none.
    light_wled_team_id INTEGER REFERENCES light_wled_team (id) ON DELETE RESTRICT,
    -- 1: the other lights of the team follow this one, where the sync of WLED runs the team.
    leads_team         INTEGER NOT NULL DEFAULT 0 CHECK (leads_team IN (0, 1)),
    -- What runs the light: PadSpan, or the sync of WLED itself. NULL: the light is in a team, whose word counts. Before a
    -- team goes, the engine takes each light out of it and writes the word here.
    run_by             TEXT CONSTRAINT light_wled_run_by_words CHECK (run_by IN ('padspan', 'wled_sync')),
    -- The sync settings of the light from before PadSpan changed them, for itself or for a team, as WLED gives them. The
    -- bridge writes them back when PadSpan no longer runs the light and it is in no team. NULL: PadSpan changed none.
    sync_before        TEXT CHECK (sync_before IS NULL OR json_valid(sync_before)),
    -- 1: the light keeps its stored sync settings, because PadSpan never writes the settings of a controller with a device
    -- on its I2C bus. The sync then comes back when the light restarts. So the bridge switches the sync off with each
    -- command, and it writes no stored setting back at the end.
    keeps_stored_sync  INTEGER NOT NULL DEFAULT 0 CHECK (keeps_stored_sync IN (0, 1)),
    -- 1: the look comes back when something else turns the light on, such as a voice command.
    restores_look      INTEGER NOT NULL DEFAULT 1 CHECK (restores_look IN (0, 1)),
    CONSTRAINT light_wled_kept_sync_needs_change CHECK (keeps_stored_sync = 0 OR sync_before IS NOT NULL),
    CONSTRAINT light_wled_run_by_fits_team CHECK ((light_wled_team_id IS NULL) = (run_by IS NOT NULL)),
    CONSTRAINT light_wled_leader_needs_team CHECK (leads_team = 0 OR light_wled_team_id IS NOT NULL)
) STRICT;
-- One light leads a team at most.
CREATE UNIQUE INDEX light_wled_leader ON light_wled (light_wled_team_id) WHERE leads_team = 1;

-- A look of a WLED light. The newest one of a light is its look now, and the 5 before it are the ones that a person can go
-- back to. The engine deletes each older one.
CREATE TABLE light_wled_look (
    -- The light.
    light_wled_id INTEGER NOT NULL REFERENCES light_wled (id) ON DELETE CASCADE,
    -- The time at which PadSpan remembered the look.
    saved_ms      INTEGER NOT NULL,
    -- The look: each part of the light with its colour, its white, its effect, its brightness and its fade, as WLED gives
    -- them. The bridge gives it back whole.
    look          TEXT NOT NULL CHECK (json_valid(look)),
    -- The LED setup of the light at that time, as WLED gives it. The bridge compares the light with it one time each day.
    led_setup     TEXT NOT NULL CHECK (json_valid(led_setup)),
    PRIMARY KEY (light_wled_id, saved_ms)
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------ what the relay wizard built

-- A door opener, a lock or a light that the client's relay wizard built in Home Assistant from relays. The rows are the
-- record of what the wizard made, so that a person can remove each part of it and nothing else.
CREATE TABLE relay_build (
    -- The key of the row.
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The entity that the wizard made and that a person uses, such as a cover or a script. It is of one build alone.
    entity_id                 INTEGER NOT NULL UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name that a person gave it.
    name                      TEXT NOT NULL CONSTRAINT relay_build_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- 'momentary_opener': a pulse opens and closes, as at a garage door. 'two_direction_opener': one relay for each
    -- direction, as at a blind. 'momentary_lock': an electric door strike. 'relay_light': a light behind a relay.
    build_type                TEXT NOT NULL CONSTRAINT relay_build_build_type_words CHECK (build_type IN ('momentary_opener', 'two_direction_opener', 'momentary_lock', 'relay_light')),
    -- How long a pulse of the relay lasts. NULL: an opener with two relays and a light give none.
    pulse_s                   REAL CONSTRAINT relay_build_pulse_s_limit CHECK (pulse_s > 0),
    -- The time from one end to the other for an opener with two relays. A relay goes off after it. NULL: another build.
    travel_s                  REAL CONSTRAINT relay_build_travel_s_limit CHECK (travel_s > 0),
    -- The time after which a lock locks again. NULL: another build.
    relock_s                  REAL CONSTRAINT relay_build_relock_s_limit CHECK (relock_s > 0),
    -- What an opener with two relays moves, by Home Assistant's word for the class of a cover. NULL: another build.
    cover_class               TEXT CONSTRAINT relay_build_cover_class_words CHECK (cover_class IN ('awning', 'blind', 'curtain', 'damper', 'door', 'garage', 'gate', 'shade', 'shutter', 'window')),
    -- The sensor that says whether an opener with two relays is open. NULL: none, and the bridge computes the position from
    -- its commands.
    position_sensor_entity_id INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- 1: that sensor reads the other way round.
    position_sensor_inverted  INTEGER NOT NULL DEFAULT 0 CHECK (position_sensor_inverted IN (0, 1)),
    -- The parent key of a relay: its role fits the type.
    UNIQUE (id, build_type),
    CONSTRAINT relay_build_times_fit_type
        CHECK ((pulse_s IS NOT NULL) = (build_type IN ('momentary_opener', 'momentary_lock')) AND (travel_s IS NOT NULL) = (build_type = 'two_direction_opener')
               AND (relock_s IS NOT NULL) = (build_type = 'momentary_lock')),
    CONSTRAINT relay_build_cover_class_fits_type CHECK ((cover_class IS NOT NULL) = (build_type = 'two_direction_opener')),
    CONSTRAINT relay_build_position_sensor_needs_two_relays CHECK (position_sensor_entity_id IS NULL OR build_type = 'two_direction_opener'),
    CONSTRAINT relay_build_inverted_needs_sensor CHECK (position_sensor_inverted = 0 OR position_sensor_entity_id IS NOT NULL)
) STRICT;

-- A relay that a build uses. The wizard did not make it, so it stays when a person removes the build.
CREATE TABLE relay_build_relay (
    -- The build.
    relay_build_id INTEGER NOT NULL,
    -- The type of that build.
    build_type     TEXT NOT NULL,
    -- The entity of the relay.
    entity_id      INTEGER NOT NULL REFERENCES entity (id) ON DELETE RESTRICT,
    -- What the relay does. 'pulse': it gives the pulse of an opener or a lock. 'open' and 'close': it moves an opener with
    -- two relays that way. 'light': it switches the light.
    relay_role     TEXT NOT NULL CONSTRAINT relay_build_relay_relay_role_words CHECK (relay_role IN ('pulse', 'open', 'close', 'light')),
    PRIMARY KEY (relay_build_id, relay_role),
    -- The two relays of an opener are different ones.
    UNIQUE (relay_build_id, entity_id),
    FOREIGN KEY (relay_build_id, build_type) REFERENCES relay_build (id, build_type) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT relay_build_relay_role_fits_type
        CHECK (CASE build_type WHEN 'two_direction_opener' THEN relay_role IN ('open', 'close') WHEN 'relay_light' THEN relay_role = 'light' ELSE relay_role = 'pulse' END)
) STRICT, WITHOUT ROWID;

-- A thing that the wizard made in Home Assistant for a build. It goes when a person removes the build.
CREATE TABLE relay_build_part (
    -- The build.
    relay_build_id    INTEGER NOT NULL REFERENCES relay_build (id) ON DELETE CASCADE,
    -- 'script', 'automation' and 'helper': the id of its configuration. 'template_entry': the id of the configuration
    -- entry that holds the template entity.
    part_type         TEXT NOT NULL CONSTRAINT relay_build_part_part_type_words CHECK (part_type IN ('script', 'automation', 'helper', 'template_entry')),
    -- The id in Home Assistant. It is no entity's id, so it stays when a person gives the entity another id.
    home_assistant_id TEXT NOT NULL CONSTRAINT relay_build_part_home_assistant_id_limit CHECK (length(home_assistant_id) BETWEEN 1 AND 255),
    PRIMARY KEY (relay_build_id, part_type, home_assistant_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 10. The calibration

-- One sender whose signal the calibration points measured. The radio model finds the strength of each sender from the
-- points of that sender (`calibration_radio_sender_level`), so the points of a deleted device stay one sender. The engine
-- deletes a sender with no device and no point.
CREATE TABLE calibration_sender (
    -- The key of the row.
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that sends. NULL: that device went.
    device_id      INTEGER UNIQUE REFERENCES device (id) ON DELETE SET NULL
) STRICT;

-- A place where a robovac stood in more than one outing. Its calibration points share one weight, so the place counts as
-- one point: a fit divides the weight of each point by the count of points of the place that nobody set aside. The engine
-- deletes a place with no point.
CREATE TABLE robovac_repeat_place (
    -- The key of the row.
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac's map on which the robovac stood. A new point joins the place only on the same map, because another map
    -- can put the same spot some centimetres away.
    robovac_map_id INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE RESTRICT
) STRICT;

-- A calibration point: one known place in the house, with the signal level that each receiver measured for a
-- sender at that place. The fit of each receiver and the match of a device's room read the points.
--
-- A walk of a person through a room makes several points with `made_by` 'room_walk'. A room has the points of one walk
-- at most, because a new walk takes the place of the one before it, so the room names the walk. The newest such points
-- give the room of the last walk.
CREATE TABLE calibration_point (
    -- The key of the row.
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What made the point. 'person': a person stood there. 'automatic': the engine's own measurement of a pinned
    -- beacon. 'room_walk': a walk through a room. 'beacon_tune': the tune of the house's beacons. 'robovac': a
    -- robovac.
    made_by                     TEXT NOT NULL DEFAULT 'person' CONSTRAINT calibration_point_made_by_words CHECK (made_by IN ('person', 'automatic', 'room_walk', 'beacon_tune', 'robovac')),
    -- ---- the place
    -- The floor of the place. NULL: nothing says which floor. The fit then uses the point in two dimensions.
    floor_id                    INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of the place. A room with points is retired and not deleted, because the room of a point is a
    -- vote for a device's room. It can be on another floor than the point, because the floor is where the levels were
    -- measured. NULL: the place is in no room.
    room_id                     INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house.
    x_m                         REAL NOT NULL,
    -- The y of the place in the house.
    y_m                         REAL NOT NULL,
    -- The floorplan on which the point was made. No point is made on a floorplan with a provisional place, and a floorplan
    -- with a point never gets such a place again. The point moves with the floorplan only where a person says so at the
    -- save of the new place, because the measured levels belong to a spot in the house.
    drawn_on_floorplan_id       INTEGER,
    -- 0 for a point on a floorplan, and NULL for each other one. SQLite computes it. Through it, the floorplan has a
    -- measured place, because the point's metres would be made up on a provisional one.
    needs_measured_floorplan    INTEGER GENERATED ALWAYS AS (CASE WHEN drawn_on_floorplan_id IS NOT NULL THEN 0 END) STORED,
    -- ---- the measurement
    -- The sender of the measured signal. NULL: the point names no sender. The points of a robovac with no sender count as
    -- one sender, and so do the other points with none.
    calibration_sender_id       INTEGER REFERENCES calibration_sender (id) ON DELETE RESTRICT,
    -- The height of the sender above the floor during the measurement. NULL: not known.
    sender_height_above_floor_m REAL CONSTRAINT calibration_point_sender_height_above_floor_m_limit CHECK (sender_height_above_floor_m BETWEEN -50 AND 100),
    -- The time at which the engine collected the levels.
    collected_ms                INTEGER NOT NULL,
    -- How much the point counts in a fit, against a usual point with the weight 1.
    weight                      REAL NOT NULL DEFAULT 1 CONSTRAINT calibration_point_weight_limit CHECK (weight > 0 AND weight <= 10),
    -- ---- what a robovac's point belongs to
    -- The place that the point shares with points of other outings. NULL: the robovac stood there one time.
    robovac_repeat_place_id     INTEGER REFERENCES robovac_repeat_place (id) ON DELETE RESTRICT,
    -- The outing that owns the point. To take the points of an outing out, the engine deletes the points of that owner.
    -- NULL: no outing owns the point.
    robovac_outing_id           INTEGER REFERENCES robovac_outing (id) ON DELETE RESTRICT,
    -- The standstill that gave the point. A standstill gives one point at most. NULL: not known, or the point is from no
    -- outing.
    robovac_standstill_id       INTEGER,
    -- ---- the Cleanup card
    -- The count of findings against the point when a person answered that it is right. The card lists the point again only
    -- after more findings. NULL: no such answer.
    cleanup_kept_finding_count  INTEGER CONSTRAINT calibration_point_cleanup_kept_finding_count_limit CHECK (cleanup_kept_finding_count >= 0),
    -- The act of a person that deleted the point. Each fit, each match, each list and each count skips such a point. The
    -- undo empties the link. The engine deletes the point for good before the act goes. NULL: the point counts.
    set_aside_undo_act_id       INTEGER REFERENCES undo_act (id) ON DELETE RESTRICT,
    CONSTRAINT calibration_point_standstill_needs_outing CHECK (robovac_standstill_id IS NULL OR robovac_outing_id IS NOT NULL),
    CONSTRAINT calibration_point_walk_needs_room CHECK (made_by <> 'room_walk' OR room_id IS NOT NULL),
    CONSTRAINT calibration_point_automatic_needs_sender CHECK (made_by <> 'automatic' OR calibration_sender_id IS NOT NULL),
    CONSTRAINT calibration_point_robovac_facts_need_robovac
        CHECK (made_by = 'robovac' OR (robovac_outing_id IS NULL AND robovac_repeat_place_id IS NULL)),
    CONSTRAINT calibration_point_floorplan_needs_floor CHECK (drawn_on_floorplan_id IS NULL OR floor_id IS NOT NULL),
    FOREIGN KEY (drawn_on_floorplan_id, floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (drawn_on_floorplan_id, needs_measured_floorplan) REFERENCES floorplan (id, placement_is_provisional) ON DELETE RESTRICT,
    FOREIGN KEY (robovac_standstill_id, robovac_outing_id) REFERENCES robovac_standstill (id, robovac_outing_id) ON DELETE RESTRICT
) STRICT;
-- The points of a room.
CREATE INDEX calibration_point_by_room ON calibration_point (room_id);
-- The points of a sender, and the automatic ones among them.
CREATE INDEX calibration_point_by_sender ON calibration_point (calibration_sender_id, made_by);
-- The points of a floorplan, of a place where a robovac stood again, of an outing and of an act. Most points hold NULL in
-- each of these columns.
CREATE INDEX calibration_point_by_floorplan ON calibration_point (drawn_on_floorplan_id) WHERE drawn_on_floorplan_id IS NOT NULL;
CREATE INDEX calibration_point_by_repeat_place ON calibration_point (robovac_repeat_place_id) WHERE robovac_repeat_place_id IS NOT NULL;
CREATE INDEX calibration_point_by_outing ON calibration_point (robovac_outing_id) WHERE robovac_outing_id IS NOT NULL;
CREATE INDEX calibration_point_by_set_aside_act ON calibration_point (set_aside_undo_act_id) WHERE set_aside_undo_act_id IS NOT NULL;
-- A standstill gives one point at most.
CREATE UNIQUE INDEX calibration_point_by_standstill ON calibration_point (robovac_standstill_id, robovac_outing_id)
    WHERE robovac_standstill_id IS NOT NULL;

-- What one receiver measured at one calibration point. A receiver with rows here is retired and not deleted.
-- To clear a receiver's calibration, the engine deletes its rows and each point that then has none.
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
    -- The act of the Cleanup card that set the receiver's older levels aside, such as after the receiver moved. For each
    -- fit and each match, the point is then one that this receiver never heard. The undo empties the link, and the row goes
    -- for good with the act. NULL: the row counts.
    set_aside_undo_act_id      INTEGER REFERENCES undo_act (id) ON DELETE RESTRICT,
    PRIMARY KEY (calibration_point_id, receiver_id)
) STRICT, WITHOUT ROWID;
-- The rows of a receiver, for the clear of its calibration, and the rows that an act set aside.
CREATE INDEX calibration_receiver_level_by_receiver ON calibration_receiver_level (receiver_id);
CREATE INDEX calibration_receiver_level_by_set_aside_act ON calibration_receiver_level (set_aside_undo_act_id) WHERE set_aside_undo_act_id IS NOT NULL;

-- ------------------------------------------- what the engine computes from the calibration points

-- The strength of one sender in the radio model in use. A sender with no row: the model found no strength for it.
CREATE TABLE calibration_radio_sender_level (
    -- The sender.
    calibration_sender_id      INTEGER PRIMARY KEY REFERENCES calibration_sender (id) ON DELETE CASCADE,
    -- The radio model that found the level. The table goes empty with it.
    calibration_radio_model_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_radio_model (id) ON DELETE CASCADE,
    -- The level of the sender at a distance of 1m.
    rssi_at_1m_dbm             REAL NOT NULL
) STRICT;

-- The line of one receiver in the radio model in use: the level at 1m and the loss for each decade of distance. Where the
-- model has no line of its own for the receivers, the table is empty, and the engine computes the line of each receiver
-- from the calibration points at its start.
CREATE TABLE calibration_radio_receiver_line (
    -- The receiver.
    receiver_id                INTEGER PRIMARY KEY REFERENCES receiver (id) ON DELETE CASCADE,
    -- The radio model that has the line. The table goes empty with it.
    calibration_radio_model_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_radio_model (id) ON DELETE CASCADE,
    -- The level that the line gives at a distance of 1m. The receiver's difference from the house is this level less
    -- `calibration_radio_model.house_rssi_at_1m_dbm`.
    rssi_at_1m_dbm             REAL NOT NULL,
    -- How much the level falls for each tenfold distance.
    slope_db_per_decade        REAL NOT NULL,
    -- The count of visits that the line rests on.
    visit_count                INTEGER NOT NULL CONSTRAINT calibration_radio_receiver_line_visit_count_limit CHECK (visit_count >= 0),
    -- How well the line fits the visits: the coefficient of determination, R squared. NULL: not computed.
    r_squared                  REAL
) STRICT;

-- The Calibration page's test of the points: each calibration point is held out one time, and the other points find its
-- place. A person starts it, and it takes too long for each start of the engine. The test judges both ways to find a place,
-- so the engine can pick the better one for the house. The table has one row, or none before the first test.
-- The shares of right rooms for the house, for a floorplan and for a room are queries of `calibration_accuracy_test_point`.
CREATE TABLE calibration_accuracy_test (
    -- The key of the one row.
    id                               INTEGER PRIMARY KEY CHECK (id = 1),
    -- The time of the test.
    tested_ms                        INTEGER NOT NULL,
    -- The share of rooms that the test before the last walk of a person found right, so that the screen shows the score
    -- before and after the walk. NULL: nobody walked a room yet, or a person removed that walk.
    correct_room_percent_before_walk REAL CONSTRAINT calibration_accuracy_test_correct_room_percent_before_walk_limit CHECK (correct_room_percent_before_walk BETWEEN 0 AND 100)
) STRICT;

-- What the test found for one calibration point by one way. The engine makes the rows new at each test.
CREATE TABLE calibration_accuracy_test_point (
    -- The point that the test held out. The point itself gives the room and the place that are right.
    calibration_point_id         INTEGER NOT NULL REFERENCES calibration_point (id) ON DELETE CASCADE,
    -- The way to find a place that the test judged: the nearest calibration points, or the trained model.
    test_method                  TEXT NOT NULL CONSTRAINT calibration_accuracy_test_point_test_method_words CHECK (test_method IN ('nearest_points', 'trained_model')),
    -- The test. The table goes empty with it.
    calibration_accuracy_test_id INTEGER NOT NULL DEFAULT 1 REFERENCES calibration_accuracy_test (id) ON DELETE CASCADE,
    -- The room that the way gave. Before such a room goes, the engine deletes the whole test, because its shares would no
    -- longer be right. NULL: it gave none.
    answered_room_id             INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The distance between the place that the way gave and the point's own place. NULL: it gave no place.
    error_m                      REAL CONSTRAINT calibration_accuracy_test_point_error_m_limit CHECK (error_m >= 0),
    PRIMARY KEY (calibration_point_id, test_method)
) STRICT, WITHOUT ROWID;

-- The radio model in use: the answer of the last test of each kind of model against the calibration points.
-- The table has one row, or none before the first test. The test keeps the kind in use unless another kind is clearly
-- better, and it runs some minutes after the engine's start. So the row holds what no computation at the start gives. For
-- a new model, the engine deletes the row and writes it new. The levels of the senders and the lines of the receivers go
-- with the old row, so none of them stays from another model.
CREATE TABLE calibration_radio_model (
    -- The key of the one row.
    id                               INTEGER PRIMARY KEY CHECK (id = 1),
    -- The kind of model in use. A visit is one sender at one spot, however many calibration points it left there.
    -- 'default': the usual numbers, with no calibration.
    -- 'lines': one line for each receiver, through the calibration points. 'visits': the model of the visits of persons
    -- and pinned beacons. 'visits_robovac': the same with the robovacs' visits. 'scale': the usual numbers, and the
    -- solver finds the strength of each device beside its place. 'pins': the usual numbers, with a difference for each
    -- receiver from the pinned beacons.
    radio_model_type                 TEXT NOT NULL CONSTRAINT calibration_radio_model_radio_model_type_words CHECK (radio_model_type IN ('default', 'lines', 'visits', 'visits_robovac', 'scale', 'pins')),
    -- What the test decided. 'too_few': it had too few test spots, and the kind in use stays. 'kept': the kind in use
    -- stays. 'better': another kind was clearly better, and it is in use now.
    test_outcome                     TEXT NOT NULL CONSTRAINT calibration_radio_model_test_outcome_words CHECK (test_outcome IN ('too_few', 'kept', 'better')),
    -- The count of visits that the model was made from. NULL: the model's record gives no count.
    visit_count                      INTEGER CONSTRAINT calibration_radio_model_visit_count_limit CHECK (visit_count >= 0),
    -- ---- the levels at a distance of 1m that belong to no row of `calibration_sender`
    -- The usual level of a sender in this house. NULL: the model gives none.
    house_rssi_at_1m_dbm             REAL,
    -- The level for the points of the robovacs that name no sender. NULL: the model found none.
    robovac_rssi_at_1m_dbm           REAL,
    -- The level for each other point that names no sender. NULL: the model found none.
    unnamed_rssi_at_1m_dbm           REAL,
    -- ---- what the model was made from
    -- A print of the inputs. The engine makes the model again when this value changes.
    input_digest                     TEXT NOT NULL CONSTRAINT calibration_radio_model_input_digest_form CHECK (length(input_digest) = 64 AND input_digest NOT GLOB '*[^0-9a-f]*'),
    -- The time from which each guess of a place changed for good. The room offsets of the robovacs learn only
    -- from standstills after it. NULL: no such time.
    locations_changed_since_ms       INTEGER,
    -- ---- the test of the kinds, for the Calibration page. NULL in the three columns: too few test spots.
    -- The count of test spots in a room with an outline, in the set of spots that decided.
    test_room_spot_count             INTEGER CONSTRAINT calibration_radio_model_test_room_spot_count_limit CHECK (test_room_spot_count >= 0),
    -- The count of those spots whose room the model in use found right.
    test_correct_room_count          INTEGER CONSTRAINT calibration_radio_model_test_correct_room_count_limit CHECK (test_correct_room_count BETWEEN 0 AND test_room_spot_count),
    -- The count of those spots whose room the model in use before found right. NULL: there was no model before.
    test_previous_correct_room_count INTEGER CONSTRAINT calibration_radio_model_test_previous_correct_room_count_limit CHECK (test_previous_correct_room_count BETWEEN 0 AND test_room_spot_count),
    -- ---- the life of the row
    -- The time at which the engine made the model.
    created_ms                       INTEGER NOT NULL,
    CONSTRAINT calibration_radio_model_test_counts
        CHECK ((test_room_spot_count IS NULL) = (test_correct_room_count IS NULL)
               AND (test_previous_correct_room_count IS NULL OR test_room_spot_count IS NOT NULL))
) STRICT;

-- The weights for the choice of a floor, and the test that decided whether the solver uses them. Three things speak for a
-- floor, and each has a weight. The table has one row, or none before the first test, and the solver then uses the usual
-- weights.
CREATE TABLE calibration_floor_weight (
    -- The key of the one row.
    id                        INTEGER PRIMARY KEY CHECK (id = 1),
    -- What the test decided. 'too_few': it had too few test spots. 'kept': the usual weights stay. 'better': the learnt
    -- weights are better, and the solver uses them.
    test_outcome              TEXT NOT NULL CONSTRAINT calibration_floor_weight_test_outcome_words CHECK (test_outcome IN ('too_few', 'kept', 'better')),
    -- The count of calibration spots that the test had.
    test_spot_count           INTEGER NOT NULL CONSTRAINT calibration_floor_weight_test_spot_count_limit CHECK (test_spot_count >= 0),
    -- The count of those spots whose floor the usual weights found right.
    test_usual_correct_count  INTEGER NOT NULL CONSTRAINT calibration_floor_weight_test_usual_correct_count_limit CHECK (test_usual_correct_count BETWEEN 0 AND test_spot_count),
    -- The count of those spots whose floor the learnt weights found right.
    test_learnt_correct_count INTEGER NOT NULL CONSTRAINT calibration_floor_weight_test_learnt_correct_count_limit CHECK (test_learnt_correct_count BETWEEN 0 AND test_spot_count),
    -- ---- the learnt weights. NULL in the three columns: the test learnt none.
    -- The weight of the floor's two loudest receivers.
    loudest_receivers_weight  REAL CONSTRAINT calibration_floor_weight_loudest_receivers_weight_limit CHECK (loudest_receivers_weight >= 0),
    -- The weight of the fit of each level to the radio model.
    radio_fit_weight          REAL CONSTRAINT calibration_floor_weight_radio_fit_weight_limit CHECK (radio_fit_weight >= 0),
    -- The weight of the nearest calibration point by its fingerprint.
    fingerprint_weight        REAL CONSTRAINT calibration_floor_weight_fingerprint_weight_limit CHECK (fingerprint_weight >= 0),
    CONSTRAINT calibration_floor_weight_complete
        CHECK ((loudest_receivers_weight IS NULL) = (radio_fit_weight IS NULL) AND (loudest_receivers_weight IS NULL) = (fingerprint_weight IS NULL)),
    CONSTRAINT calibration_floor_weight_better_needs_weights CHECK (test_outcome <> 'better' OR radio_fit_weight IS NOT NULL)
) STRICT;


-- ====================================================================== 11. The history
-- The tables that grow with time. The retention removes their old rows.
--
-- The retention for the whole database. A limit with the word setting is a key of `setting`.
--
--   The rows                      Their limit                        What stays longer, and what holds it
--   ---------------------------   --------------------------------   ------------------------------------------------
--   history_rssi_report           a setting, 7 days at first         The signal of the newest 40 outings, and the signal in
--                                                                    each standstill of a robovac for 24 months.
--   history_device_location       a setting, 30 days at first        The answers in each standstill of a robovac for 24
--                                                                    months, for the device of the standstill's address.
--   history_room_span             the limit of the locations         The spans in a stay that runs, until its end.
--   history_heard_span            a setting, 14 days at first        Nothing. Its receivers go with it by CASCADE.
--   identifier_address with no    a setting, 1 day at first          An address with a row in `history_heard_span`, in
--   device and no guess                                              `robovac_outing` or in `robovac_standstill`: RESTRICT.
--   identifier_address with a     the limit of the reports           The device's newest address, an address with the
--   device or a guess                                                proof 'first', 'person' or 'public', and an address
--                                                                    that a row of the line above holds.
--   device with `known` 0 that    the limit of the strangers         Nothing. A capture keeps its own rows.
--   nobody follows or ignores
--   guest_stay that ended         a setting                          Nothing.
--   capture_session that ended    a setting, 14 days at first        Nothing. Each of its rows goes with it by CASCADE.
--   robovac_outing_track          24 months                          Nothing.
--   robovac_map_read              the newest 6 of a map              The first one of each line-up.
--   robovac_wifi_report           the newest 2000 from standstills   Nothing.
--                                 and the newest 5000 others
--   accuracy_score_day            366 days, and 30 days for its      Nothing.
--                                 rooms
--
-- `robovac_outing` and `robovac_standstill` stay for good. For a row that stays longer by its time, the engine gives the
-- delete the protected spans, because no link can hold them. A standstill with no levels counts as a standstill of its cell,
-- and it counts in no score.
--
-- The engine deletes old rows in steps, because one device or one address can have some hundred thousand.
--
-- The engine makes a copy of the database one time each day, when the rows that the copy holds changed, and before an act
-- that can lose something. The copy holds the set-up of the house and what the engine learned. A backup of Home Assistant
-- holds the whole file. The copy leaves out these tables, and no other place lists them:
--   - each table of this part and each table whose name starts with `capture_`, for their size
--   - each table whose name starts with `guest_stay`, because no copy may bring back the name of a guest that a person made
--     PadSpan forget
-- At a restore of such a copy, the engine takes the rows of these tables from the file that it replaces, where it can read
-- that file. It then also takes each receiver, room and floor that such a row names and the copy lacks, as a retired row. A
-- device whose stay runs is a guest tag again. A row of the history of a device that the copy lacks goes, and an ended stay
-- of such a device stays with no device.

-- One signal level that one receiver measured for one address. The address is what the receiver heard, and
-- `identifier_address` gives its device. So a join or a split of two devices changes the address rows of one
-- device, and no row here.
--
-- The key is the address, the time and the receiver, and the table stores its rows in the order of that key.
-- So the rows of one address lie together in the order of time, and the table needs no second index. The
-- engine collects new rows in memory and writes many in one transaction, because each address writes to its own page.
--
-- How many rows the engine writes, for each address and each receiver:
--   - one row for each 10s, for the addresses of a device that is known or followed. A setting holds the 10s.
--   - one row for each second, for the tag of a robovac in an outing and in a standstill on the dock. A calibration point
--     from the standstill takes its mean, its spread and its count from these rows and their `advertisement_count`.
-- A capture writes its own rows, in `capture_rssi_report`.
--
-- The table is the largest one, and its link to the receiver has no index, because each query names the address. A delete of
-- a receiver that nothing names reads the table one time, and it is rare.
CREATE TABLE history_rssi_report (
    -- The address that the receiver heard.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The time of the report.
    reported_ms           INTEGER NOT NULL,
    -- The receiver that measured the level.
    receiver_id           INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The level as the receiver measured it, with no offset. A level of 0 or of -127dBm stands for no level, and the engine
    -- stores no row for it.
    rssi_dbm              REAL NOT NULL CONSTRAINT history_rssi_report_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- The count of advertisements that the row stands for. The level is then their median.
    advertisement_count   INTEGER NOT NULL DEFAULT 1 CONSTRAINT history_rssi_report_advertisement_count_limit CHECK (advertisement_count >= 1),
    -- ESPresense alone: the distance that the node computed. The solver uses it in place of its own. NULL: the
    -- receiver gave no distance.
    espresense_distance_m REAL CONSTRAINT history_rssi_report_espresense_distance_m_limit CHECK (espresense_distance_m >= 0),
    PRIMARY KEY (identifier_address_id, reported_ms, receiver_id)
) STRICT, WITHOUT ROWID;

-- Where the solver placed a device at one time. The key is the device and the time, and the table stores its
-- rows in the order of that key. Each query names the device, so the table has no second index. The links to a floor, a
-- room and a receiver have none, because a delete of such a row is rare. It reads the table one time.
--
-- How many rows the engine writes. Each one is the solver's answer to at least one new level of the device, so a solve with
-- no new level writes none:
--   - one row for each 10s, for a device that is known or followed. The setting of the reports holds the 10s. A change of
--     room between two rows is in `history_room_span`.
--   - one row for each solve, for the tag of a robovac in an outing and in a standstill on the dock.
-- At a join of two devices, the rows of both become those of the device that stays. Where both have a row at one time, the
-- row of the device that stays wins.
--
-- The other kinds of place have their own tables. The place where a person put a device is in `device_place`. A robovac's
-- own place is in `robovac_outing_track` and `robovac_standstill`. A capture has its own answers in
-- `capture_device_location`.
--
-- A device that is away has no row: the end of its rows says when it left. The engine writes no row where the solver
-- gave no floor, no room and no place.
-- The engine collects new rows in memory and writes many in one transaction, as it does for `history_rssi_report`.
CREATE TABLE history_device_location (
    -- The device.
    device_id               INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The time of the solve.
    solved_ms               INTEGER NOT NULL,
    -- The floor of the place. NULL: the solver gave no floor.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of the device at that time, after the solver's delay rule for a change of room, as `device.solved_room_id`
    -- has it. So it can differ from the room that holds the place, for as long as the delay lasts. NULL: the solver gave no
    -- room.
    room_id                 INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house. NULL: the solver gave no point.
    x_m                     REAL,
    -- The y of the place in the house.
    y_m                     REAL,
    -- The height of the place above the house's zero level. NULL: the solver gave no height.
    z_m                     REAL,
    -- The solver's certainty of the room, as a percentage. NULL: the solver gave no room.
    room_confidence_percent INTEGER CONSTRAINT history_device_location_room_confidence_percent_limit CHECK (room_confidence_percent BETWEEN 0 AND 100),
    -- The radius of the smallest sphere round the place that holds the device with a stated certainty. NULL: the solver
    -- gave no point.
    certainty_radius_m      REAL CONSTRAINT history_device_location_certainty_radius_m_limit CHECK (certainty_radius_m >= 0),
    -- The receiver with the strongest level at the solve. NULL: the row holds none.
    strongest_receiver_id   INTEGER REFERENCES receiver (id) ON DELETE RESTRICT,
    -- That receiver's level.
    strongest_rssi_dbm      REAL,
    -- ---- how the solver found the place. The scores of a robovac's standstills read the three columns. NULL in the
    -- ---- three columns: the device is no robovac's tag.
    -- Where the room came from. 'calibration_match': the match with the calibration points. 'place': the place that the
    -- solver computed.
    solve_method            TEXT CONSTRAINT history_device_location_solve_method_words CHECK (solve_method IN ('calibration_match', 'place')),
    -- The x of the place before a room offset moved it (`robovac_room_offset`). NULL: no offset moved it.
    before_room_offset_x_m  REAL,
    -- The y of the place before a room offset moved it.
    before_room_offset_y_m  REAL,
    PRIMARY KEY (device_id, solved_ms),
    CONSTRAINT history_device_location_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL)),
    CONSTRAINT history_device_location_has_an_answer CHECK (floor_id IS NOT NULL OR room_id IS NOT NULL OR x_m IS NOT NULL),
    CONSTRAINT history_device_location_before_offset_complete CHECK ((before_room_offset_x_m IS NULL) = (before_room_offset_y_m IS NULL)),
    CONSTRAINT history_device_location_strongest_receiver_complete
        CHECK ((strongest_receiver_id IS NULL) = (strongest_rssi_dbm IS NULL))
) STRICT, WITHOUT ROWID;

-- A span of time in which a device was in the house and in one room, after the solver's delay rule for a change of
-- room. The room before a change is the room of the span before it, and a device was away between the end of a span and
-- the next span that starts with an arrival.
--
-- The table answers each question about where a device was and for how long: the log of the changes, the time in each room,
-- and the arrivals, the departures and the times of a guest in a room. The last room of a device is in its row of `device`.
--
-- A device has one span at a time. So at a join of two devices, the spans of the device that stays win. The engine cuts each
-- span of the other device to the time in which the first one has none, and then moves it.
CREATE TABLE history_room_span (
    -- The device.
    device_id    INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- The time from which the device was in the room.
    start_ms     INTEGER NOT NULL,
    -- The last time at which the engine knew the device there. The live state in memory knows it at each moment, and
    -- the engine writes it at a slow rate and at the end of the span.
    end_ms       INTEGER NOT NULL,
    -- The room. NULL: the device was in the house, and the solver gave no room.
    room_id      INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- Why the span starts. 'arrival': the device came to the house. 'room_change': it came from the room of the span
    -- before. 'engine_start': the engine stood still between the span before and this one, and the device was in the house
    -- at the engine's stop and again at its first solves. The time between the two is no departure, and no room gets it.
    start_reason TEXT NOT NULL CONSTRAINT history_room_span_start_reason_words CHECK (start_reason IN ('arrival', 'room_change', 'engine_start')),
    PRIMARY KEY (device_id, start_ms),
    CONSTRAINT history_room_span_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT, WITHOUT ROWID;
-- The spans of each device in a time: the log of the changes, and the retention.
CREATE INDEX history_room_span_by_end ON history_room_span (end_ms);

-- A span of time in which the house heard one address, by whichever receiver. A new span starts when no receiver heard
-- the address for more than 300s. The receivers of a span are its rows of `history_heard_span_receiver`. The search
-- for the addresses that were present in a time reads both. The engine writes the rows only while a person has this
-- recorder switched on, which is a setting. It is off at first.
CREATE TABLE history_heard_span (
    -- The address. An address with a span refuses its delete.
    identifier_address_id INTEGER NOT NULL REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The time of the first advertisement in the span.
    start_ms              INTEGER NOT NULL,
    -- The time of the last advertisement in the span.
    end_ms                INTEGER NOT NULL,
    -- The highest level in the span, at whichever receiver. NULL: no advertisement in the span had a level.
    maximum_rssi_dbm      REAL CONSTRAINT history_heard_span_maximum_rssi_dbm_limit CHECK (maximum_rssi_dbm > -127 AND maximum_rssi_dbm <= 20),
    PRIMARY KEY (identifier_address_id, start_ms),
    CONSTRAINT history_heard_span_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT, WITHOUT ROWID;
-- The retention removes each span that ended before its limit, and a search asks for each span that ended after
-- a start time. Both read the spans by their end.
CREATE INDEX history_heard_span_by_end ON history_heard_span (end_ms);

-- A receiver that heard the address in a span. The search shows the receivers of each address that it finds.
CREATE TABLE history_heard_span_receiver (
    -- The address of the span.
    identifier_address_id INTEGER NOT NULL,
    -- The start of the span.
    start_ms              INTEGER NOT NULL,
    -- The receiver.
    receiver_id           INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    PRIMARY KEY (identifier_address_id, start_ms, receiver_id),
    FOREIGN KEY (identifier_address_id, start_ms) REFERENCES history_heard_span (identifier_address_id, start_ms) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- ====================================================================== 12. The captures

-- A capture that a person started: a recording of the house for a later replay of the solver. It holds the devices that
-- a person named, or each known device and each followed device.
--
-- A capture owns each of its rows: the devices, their addresses, the reports, the solver's answers and a person's
-- statements. So the retention of the history, a delete and a join of two devices change no recording, and the history keeps
-- its usual rows while a capture runs. A capture goes whole: when a person deletes it, or when it ended more days ago than a
-- setting says, 14 at first. The rows hold where persons were, so they do not stay by themselves.
CREATE TABLE capture_session (
    -- The key of the row.
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the capture. NULL: none.
    name                        TEXT CONSTRAINT capture_session_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- ---- the span
    -- The time of the start.
    start_ms                    INTEGER NOT NULL,
    -- The time of the end. NULL: the capture runs.
    end_ms                      INTEGER,
    -- Why the capture ended. 'person': a person ended it. 'duration': its planned time was over. 'size_cap': its count of
    -- rows in `capture_rssi_report` reached the limit, which is a setting. 'cleared': a person cleared the captures while
    -- it ran. 'unload': the engine's own stop ended it. 'interrupted': the engine stopped with no end, and it ended the
    -- capture at its next start. NULL: the capture runs.
    end_reason                  TEXT CONSTRAINT capture_session_end_reason_words CHECK (end_reason IN ('person', 'duration', 'size_cap', 'interrupted', 'cleared', 'unload')),
    -- The count of records of a device that the recorder dropped, because a solve had more devices than its limit.
    dropped_device_record_count INTEGER NOT NULL DEFAULT 0 CONSTRAINT capture_session_dropped_device_record_count_limit CHECK (dropped_device_record_count >= 0),
    -- ---- what a replay needs
    -- Which devices the capture holds. 'named': the ones that a person named. 'all': each known device and each followed
    -- device.
    device_selection            TEXT NOT NULL CONSTRAINT capture_session_device_selection_words CHECK (device_selection IN ('named', 'all')),
    -- The engine's version.
    engine_version              TEXT NOT NULL CONSTRAINT capture_session_engine_version_limit CHECK (length(engine_version) BETWEEN 1 AND 40),
    -- The house that the engine served: 'live' is the person's own house, and 'sample' is the sample house
    -- with made-up signals. A replay must not take a sample for a real house.
    data_mode                   TEXT NOT NULL CONSTRAINT capture_session_data_mode_words CHECK (data_mode IN ('live', 'sample')),
    -- The version of the form of `solver_input`, by the solver's own count.
    solver_input_version        INTEGER NOT NULL,
    -- Each input of the solver at the start, except the signals: each setting that it reads, the time between two
    -- solves, the count of solves that a change of room needs, the calibration points, and the house as the solver sees it:
    -- each receiver's place, room, floor and signal offset, each room's centre, the floors' limits and heights, the
    -- barriers and the lines of the receivers. The calibration points are whole where the person asked for them at the
    -- start. Where not, a print of them stands there, so that a replay says when the points of the house are others now. A
    -- person can change the house after the capture, so a replay loads this value whole. The form belongs to the solver's
    -- version, and no query reads inside. Of the JSON values of the schema, the engine's code reads the parts of these:
    -- this one, the solver's inner state in `capture_device`, a change in `capture_input_change`, a map in
    -- `robovac_map_read`, the answer in `floorplan_ai_read`, the proposal and the facts from before in
    -- `floorplan_ai_suggestion`, and the parameters in `house3d_recipe`. Each has one owner, which reads and writes it
    -- whole.
    solver_input                TEXT NOT NULL CHECK (json_valid(solver_input)),
    CONSTRAINT capture_session_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    CONSTRAINT capture_session_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;
-- One capture runs at most. After a stop of the engine, the engine ends the open capture as 'interrupted'
-- before a new one starts.
CREATE UNIQUE INDEX capture_session_one_running ON capture_session ((end_ms IS NULL)) WHERE end_ms IS NULL;

-- A device as a capture recorded it.
CREATE TABLE capture_device (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The capture.
    capture_session_id INTEGER NOT NULL REFERENCES capture_session (id) ON DELETE CASCADE,
    -- The device in the house today. At a join of two devices the engine writes the device that stays, so two rows of one
    -- capture can name one device. NULL: the device went, and the recording of it stays.
    device_id          INTEGER REFERENCES device (id) ON DELETE SET NULL,
    -- The name of the device at the start of the capture, as `device.name` or the device itself gave it. It is never the
    -- name of a guest, because a capture outlives the stay. NULL: it had none.
    device_name        TEXT CONSTRAINT capture_device_device_name_limit CHECK (length(device_name) BETWEEN 1 AND 248),
    -- The solver's inner state for the device after its first solve in the capture, which a replay starts from. NULL:
    -- the capture has no solve for the device.
    solver_state       TEXT CHECK (solver_state IS NULL OR json_valid(solver_state)),
    -- The parent key of a person's statement: its device is a device of its capture.
    UNIQUE (id, capture_session_id)
) STRICT;
-- The devices of a capture, and the captures of a device, for the delete of the device.
CREATE INDEX capture_device_by_session ON capture_device (capture_session_id);
CREATE INDEX capture_device_by_device ON capture_device (device_id) WHERE device_id IS NOT NULL;

-- An address that was a device's address in a capture, by a proof or by a guess. The solver takes the highest level over
-- the addresses that a device has at a solve, so a replay needs each one with its time. A later guess or join changes
-- the address of a device in the house, and not here.
CREATE TABLE capture_device_address (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device of the capture.
    capture_device_id        INTEGER NOT NULL REFERENCES capture_device (id) ON DELETE CASCADE,
    -- The Bluetooth address, or the ESPresense id of a device with no address, as `identifier_address` held it.
    address_or_espresense_id TEXT NOT NULL CONSTRAINT capture_device_address_address_or_espresense_id_limit CHECK (length(address_or_espresense_id) BETWEEN 1 AND 120),
    -- The time from which it was the device's address in the capture.
    start_ms                 INTEGER NOT NULL,
    -- The time until which it was the device's address. NULL: to the end of the capture.
    end_ms                   INTEGER,
    UNIQUE (capture_device_id, address_or_espresense_id, start_ms),
    CONSTRAINT capture_device_address_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT;

-- One signal level that one receiver measured for an address of a device in a capture. The engine writes each report, and
-- not one for each 10s as in `history_rssi_report`, because a replay runs each step of the solver again.
CREATE TABLE capture_rssi_report (
    -- The address that the receiver heard.
    capture_device_address_id INTEGER NOT NULL REFERENCES capture_device_address (id) ON DELETE CASCADE,
    -- The time of the report.
    reported_ms               INTEGER NOT NULL,
    -- The receiver that measured the level.
    receiver_id               INTEGER NOT NULL REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The level as the receiver measured it, with no offset. A level of 0 or of -127dBm stands for no level, and the
    -- engine stores no row for it.
    rssi_dbm                  REAL NOT NULL CONSTRAINT capture_rssi_report_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- ESPresense alone: the distance that the node computed. NULL: the receiver gave no distance.
    espresense_distance_m     REAL CONSTRAINT capture_rssi_report_espresense_distance_m_limit CHECK (espresense_distance_m >= 0),
    PRIMARY KEY (capture_device_address_id, reported_ms, receiver_id)
) STRICT, WITHOUT ROWID;

-- The solver's answer for a device at one solve of a capture. Each solve has a row for each device of the capture that
-- the engine heard, also with no new level, because a replay solves at the same times. The answer is the solver's own,
-- also for a pinned device.
CREATE TABLE capture_device_location (
    -- The device of the capture.
    capture_device_id       INTEGER NOT NULL REFERENCES capture_device (id) ON DELETE CASCADE,
    -- The time of the solve.
    solved_ms               INTEGER NOT NULL,
    -- The floor of the place. NULL: the solver gave no floor.
    floor_id                INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The room of the place. NULL: the solver gave no room.
    room_id                 INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house. NULL: the solver gave no point.
    x_m                     REAL,
    -- The y of the place in the house.
    y_m                     REAL,
    -- The height of the place above the house's zero level. NULL: the solver gave no height.
    z_m                     REAL,
    -- The solver's certainty of the room, as a percentage. NULL: the solver gave no room.
    room_confidence_percent INTEGER CONSTRAINT capture_device_location_room_confidence_percent_limit CHECK (room_confidence_percent BETWEEN 0 AND 100),
    -- The radius of the smallest sphere round the place that holds the device with a stated certainty. NULL: the solver
    -- gave no point.
    certainty_radius_m      REAL CONSTRAINT capture_device_location_certainty_radius_m_limit CHECK (certainty_radius_m >= 0),
    PRIMARY KEY (capture_device_id, solved_ms),
    CONSTRAINT capture_device_location_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL))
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
    PRIMARY KEY (capture_session_id, changed_ms)
) STRICT;

-- A statement of a person during a capture: this device, or each device of the capture, was in this room in this
-- span, at this place if the person gave one. A new statement ends each span that is open. A replay scores the
-- solver's answers against the spans.
CREATE TABLE capture_truth_span (
    -- The key of the row.
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The capture.
    capture_session_id INTEGER NOT NULL REFERENCES capture_session (id) ON DELETE CASCADE,
    -- The device of the capture that the statement is for. A statement for several devices is a row for each one. NULL:
    -- each device of the capture.
    capture_device_id  INTEGER,
    -- The time from which the statement holds.
    start_ms           INTEGER NOT NULL,
    -- The time at which the person ended the statement or made another one. NULL: it holds to the end of the capture.
    end_ms             INTEGER,
    -- The room that the device was in.
    room_id            INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- The x of the place in the house that the person gave. NULL: the person gave a room alone.
    x_m                REAL,
    -- The y of that place.
    y_m                REAL,
    FOREIGN KEY (capture_device_id, capture_session_id) REFERENCES capture_device (id, capture_session_id) ON DELETE CASCADE,
    CONSTRAINT capture_truth_span_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL)),
    CONSTRAINT capture_truth_span_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT;
-- The spans of a capture in the order of time, and the spans of a device of the capture.
CREATE INDEX capture_truth_span_by_session ON capture_truth_span (capture_session_id, start_ms);
CREATE INDEX capture_truth_span_by_device ON capture_truth_span (capture_device_id, capture_session_id) WHERE capture_device_id IS NOT NULL;

-- ====================================================================== 13. The accuracy scores and the learning

-- How often the solver gave the right floor and the right room on one day, against places that are known. The
-- engine keeps a day for 366 days.
CREATE TABLE accuracy_score_day (
    -- The day of the score: the time of its start, at midnight in Home Assistant's time zone.
    day_start_ms        INTEGER NOT NULL,
    -- Where the known places come from. 'dock': a robovac on its dock. 'clean': a robovac's standstill in a clean.
    -- 'spots': the calibration points of a person, each held out.
    known_place_type    TEXT NOT NULL CONSTRAINT accuracy_score_day_known_place_type_words CHECK (known_place_type IN ('dock', 'clean', 'spots')),
    -- The count of checks: one solver's answer against one known place.
    check_count         INTEGER NOT NULL CONSTRAINT accuracy_score_day_check_count_limit CHECK (check_count >= 0),
    -- The count of checks with the right floor.
    correct_floor_count INTEGER NOT NULL CONSTRAINT accuracy_score_day_correct_floor_count_limit CHECK (correct_floor_count >= 0),
    -- The count of checks at a place inside a room with an outline.
    room_check_count    INTEGER NOT NULL CONSTRAINT accuracy_score_day_room_check_count_limit CHECK (room_check_count >= 0),
    -- The count of those checks with the right room.
    correct_room_count  INTEGER NOT NULL CONSTRAINT accuracy_score_day_correct_room_count_limit CHECK (correct_room_count >= 0),
    -- The median distance between the solver's place and the known place, on whichever floor. NULL: no check
    -- gave a distance.
    median_error_m      REAL CONSTRAINT accuracy_score_day_median_error_m_limit CHECK (median_error_m >= 0),
    PRIMARY KEY (known_place_type, day_start_ms),
    CONSTRAINT accuracy_score_day_counts
        CHECK (correct_floor_count <= check_count AND room_check_count <= check_count
               AND correct_room_count <= room_check_count)
) STRICT, WITHOUT ROWID;

-- The counts of one day's score for one room. The engine keeps these rows for 30 days.
CREATE TABLE accuracy_score_day_room (
    -- The day of the score, by the time of its start.
    day_start_ms        INTEGER NOT NULL,
    -- Where the known places of the score come from, by the word of the score.
    known_place_type    TEXT NOT NULL,
    -- The room.
    room_id             INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- How often the thing was in the room.
    known_in_room_count INTEGER NOT NULL CONSTRAINT accuracy_score_day_room_known_in_room_count_limit CHECK (known_in_room_count >= 0),
    -- How often the solver gave the room.
    solver_answer_count INTEGER NOT NULL CONSTRAINT accuracy_score_day_room_solver_answer_count_limit CHECK (solver_answer_count >= 0),
    -- How often both held: the thing was in the room, and the solver gave the room.
    correct_count       INTEGER NOT NULL CONSTRAINT accuracy_score_day_room_correct_count_limit CHECK (correct_count >= 0),
    PRIMARY KEY (known_place_type, room_id, day_start_ms),
    FOREIGN KEY (known_place_type, day_start_ms) REFERENCES accuracy_score_day (known_place_type, day_start_ms) ON DELETE CASCADE,
    CONSTRAINT accuracy_score_day_room_counts
        CHECK (correct_count <= known_in_room_count AND correct_count <= solver_answer_count)
) STRICT, WITHOUT ROWID;

-- A count of the persons in the house that a person confirmed, beside the engine's estimate at
-- that time. The engine computes the error of its estimate from the two. It keeps the newest 100 rows.
CREATE TABLE accuracy_occupancy_check (
    -- The key of the row.
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The time of the count.
    counted_ms             INTEGER NOT NULL,
    -- The count of persons that a person confirmed.
    confirmed_person_count INTEGER NOT NULL CONSTRAINT accuracy_occupancy_check_confirmed_person_count_limit CHECK (confirmed_person_count >= 0),
    -- The engine's estimate of the count at that time. NULL: the engine had none.
    estimated_person_count INTEGER CONSTRAINT accuracy_occupancy_check_estimated_person_count_limit CHECK (estimated_person_count >= 0)
) STRICT;

-- How far the engine's learning came. The table has one row, or none before the engine learned something. When a person
-- clears the learning, this row and each row of the tables below go.
CREATE TABLE learning_progress (
    -- The key of the one row.
    id                     INTEGER PRIMARY KEY CHECK (id = 1),
    -- The time from which the learning counts.
    start_ms               INTEGER NOT NULL,
    -- The count of observations since then.
    observation_count      INTEGER NOT NULL DEFAULT 0 CONSTRAINT learning_progress_observation_count_limit CHECK (observation_count >= 0),
    -- The time of the last fade of the recent counts of `learning_room_transition`. The engine fades them one time for each
    -- day in UTC. NULL: no fade yet.
    recent_counts_faded_ms INTEGER
) STRICT;

-- The level that a receiver measures for a device in a room, as the engine learned it from the house in use.
CREATE TABLE learning_room_fingerprint (
    -- The room.
    room_id                    INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- The receiver.
    receiver_id                INTEGER NOT NULL REFERENCES receiver (id) ON DELETE CASCADE,
    -- The mean of the levels.
    mean_rssi_dbm              REAL NOT NULL,
    -- The spread of the levels, as their standard deviation.
    rssi_standard_deviation_db REAL NOT NULL CONSTRAINT learning_room_fingerprint_rssi_standard_deviation_db_limit CHECK (rssi_standard_deviation_db >= 0),
    -- The count of levels that the mean and the spread stand for.
    sample_count               INTEGER NOT NULL CONSTRAINT learning_room_fingerprint_sample_count_limit CHECK (sample_count >= 1),
    -- The time of the last change to the row. NULL: the upgrade found no time for it.
    updated_ms                 INTEGER,
    PRIMARY KEY (room_id, receiver_id)
) STRICT, WITHOUT ROWID;

-- How often a device went from one room to another, as the engine learned it.
CREATE TABLE learning_room_transition (
    -- The room that a device left.
    from_room_id        INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- The room that the device entered.
    to_room_id          INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- The count of moves from the first room to the second, since the learning started.
    move_count          INTEGER NOT NULL DEFAULT 0 CONSTRAINT learning_room_transition_move_count_limit CHECK (move_count >= 0),
    -- The count of moves of the last days. Each day multiplies it by 0.9, so it is no whole number.
    recent_move_count   REAL NOT NULL DEFAULT 0 CONSTRAINT learning_room_transition_recent_move_count_limit CHECK (recent_move_count >= 0),
    -- The count of bounces of the last days: a device was in the first room, the solver showed it in the
    -- second room for a moment, and it was back. Each day multiplies the count by 0.9. A screen reads it to
    -- name rooms that the solver mixes up.
    recent_bounce_count REAL NOT NULL DEFAULT 0 CONSTRAINT learning_room_transition_recent_bounce_count_limit CHECK (recent_bounce_count >= 0),
    PRIMARY KEY (from_room_id, to_room_id),
    CONSTRAINT learning_room_transition_names_two_rooms CHECK (from_room_id <> to_room_id)
) STRICT, WITHOUT ROWID;

-- How much weaker a receiver on another floor hears a device than the receivers on the device's own floor,
-- as the engine learned it. The pair has a direction: the row of the home floor A and the other floor B is
-- not the row of the home floor B and the other floor A.
CREATE TABLE learning_floor_attenuation (
    -- The floor that the device is on.
    home_floor_id                     INTEGER NOT NULL REFERENCES floor (id) ON DELETE CASCADE,
    -- The floor of the receiver.
    other_floor_id                    INTEGER NOT NULL REFERENCES floor (id) ON DELETE CASCADE,
    -- The mean of the differences in level.
    mean_attenuation_db               REAL NOT NULL,
    -- The spread of the differences in level, as their standard deviation.
    attenuation_standard_deviation_db REAL NOT NULL CONSTRAINT learning_floor_attenuation_attenuation_standard_deviation_db_limit CHECK (attenuation_standard_deviation_db >= 0),
    -- The count of differences that the mean and the spread stand for.
    sample_count                      INTEGER NOT NULL CONSTRAINT learning_floor_attenuation_sample_count_limit CHECK (sample_count >= 1),
    PRIMARY KEY (home_floor_id, other_floor_id),
    CONSTRAINT learning_floor_attenuation_names_two_floors CHECK (home_floor_id <> other_floor_id)
) STRICT, WITHOUT ROWID;

-- One neighbour of a room, as the engine learned it from the receivers that hear one device together. The list
-- belongs to one room, and the other room's list can lack this room. The solver reads the list of the room that a
-- device is in, where a room has no centre: each other room that is not in the list is then a far room. A room with
-- no row here sets no limit. The Locate screen finds its way from room to room with the lists.
CREATE TABLE learning_room_neighbour (
    -- The room that has the list.
    room_id           INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- A room that is near that room.
    neighbour_room_id INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    PRIMARY KEY (room_id, neighbour_room_id),
    CONSTRAINT learning_room_neighbour_names_another_room CHECK (neighbour_room_id <> room_id)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 14. The subzones

-- A subzone: a small area on a floor, such as a desk, with a rule for when a device is in it. The engine tests
-- a device against the floor and the outline. The outline is the subzone's corners in `subzone_corner`.
CREATE TABLE subzone (
    -- The key of the row.
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The floor that the subzone is on.
    floor_id              INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The floorplan on which a person drew the subzone.
    drawn_on_floorplan_id INTEGER,
    -- The room in which a person drew the subzone. The rule for the sensor reads it. The test of a device's place reads the
    -- floor and the outline alone. NULL: the subzone lies outside each room.
    room_id               INTEGER,
    -- The name that a person gave the subzone.
    name                  TEXT NOT NULL CONSTRAINT subzone_name_limit CHECK (length(name) BETWEEN 1 AND 40),
    -- ---- the rule for a device in the subzone
    -- How far inside the outline a device must be to enter.
    enter_margin_m        REAL NOT NULL DEFAULT 0.1 CONSTRAINT subzone_enter_margin_m_limit CHECK (enter_margin_m BETWEEN 0 AND 3),
    -- How far outside the outline a device must be to leave.
    leave_margin_m        REAL NOT NULL DEFAULT 0.3 CONSTRAINT subzone_leave_margin_m_limit CHECK (leave_margin_m BETWEEN 0 AND 3),
    -- How long a device must be inside before it counts as in the subzone, and outside before it counts as gone.
    dwell_s               REAL NOT NULL DEFAULT 5 CONSTRAINT subzone_dwell_s_limit CHECK (dwell_s BETWEEN 0 AND 600),
    -- A presence sensor of the subzone, of the domain 'binary_sensor'. While it is on, a device in the subzone's room is in
    -- the subzone. A sensor on a subzone with no room has no effect until the subzone gets a room. NULL: no sensor.
    sensor_entity_id      INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- ---- the 3D house
    -- The piece of furniture that the subzone belongs to, such as the desk. NULL: none, or the piece went.
    house3d_piece_id      INTEGER REFERENCES house3d_piece (id) ON DELETE SET NULL,
    FOREIGN KEY (drawn_on_floorplan_id, floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    -- A subzone in a room is on the room's floor, and it goes with the room to another floor.
    FOREIGN KEY (room_id, floor_id) REFERENCES room (id, floor_id) ON UPDATE CASCADE ON DELETE RESTRICT
) STRICT;

-- One corner of a subzone's outline. Nothing names one corner of a subzone, so a corner has no id of its own,
-- and its key is its place in the order round the outline. A subzone has 64 corners at most. A round one has two rows: the
-- centre of the circle, and a point on it.
CREATE TABLE subzone_corner (
    -- The subzone.
    subzone_id       INTEGER NOT NULL REFERENCES subzone (id) ON DELETE CASCADE,
    -- The place of the corner in the order round the outline, from 0.
    outline_position INTEGER NOT NULL CONSTRAINT subzone_corner_outline_position_limit CHECK (outline_position BETWEEN 0 AND 63),
    -- The x of the corner's place in the house.
    x_m              REAL NOT NULL,
    -- The y of the corner's place in the house.
    y_m              REAL NOT NULL,
    PRIMARY KEY (subzone_id, outline_position)
) STRICT, WITHOUT ROWID;

-- ====================================================================== 15. The guests

-- One stay of one guest in the house, with one guest tag. While the stay runs, its report is a query of the rows of
-- `history_room_span` of the tag's device inside the stay's span. At its end, the engine writes the report into the row and
-- into `guest_stay_room_time`. The visits to a room that is off limits are in `guest_stay_alert` from the start. So an
-- ended stay needs neither the history nor its tag, and a join or a delete of the device changes nothing in the report.
CREATE TABLE guest_stay (
    -- The key of the row.
    id                                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The guest tag's device. NULL: the stay ended, and the device went.
    device_id                            INTEGER REFERENCES device (id) ON DELETE SET NULL,
    -- The name of the guest.
    name                                 TEXT NOT NULL CONSTRAINT guest_stay_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- 1: the guest counts as someone at home, as a house-sitter does for the vacation mode.
    counts_as_home                       INTEGER NOT NULL DEFAULT 0 CHECK (counts_as_home IN (0, 1)),
    -- ---- the span
    -- The time of the stay's start.
    start_ms                             INTEGER NOT NULL,
    -- The time at which the stay ends by its plan. NULL: the stay has no planned end.
    planned_end_ms                       INTEGER,
    -- The time of the stay's end. NULL: the stay runs.
    end_ms                               INTEGER,
    -- Why the stay ended. 'person': a person ended it. 'scheduled': its planned end came. 'stale': the engine
    -- did not see the guest for 7 days, and ended the stay. NULL: the stay runs.
    end_reason                           TEXT CONSTRAINT guest_stay_end_reason_words CHECK (end_reason IN ('person', 'scheduled', 'stale')),
    -- ---- the alerts of the stay. While the stay runs, they take the place of the device's own alert, which is quiet. The
    -- ---- stay always sends an alert when the guest enters a room that is off limits, and for its own end.
    -- 1: the alert goes when the guest arrives.
    alert_on_arrival                     INTEGER NOT NULL DEFAULT 1 CHECK (alert_on_arrival IN (0, 1)),
    -- 1: the alert goes when the guest leaves.
    alert_on_departure                   INTEGER NOT NULL DEFAULT 1 CHECK (alert_on_departure IN (0, 1)),
    -- 1: the bridge shows the alerts as notifications in Home Assistant itself.
    alert_as_home_assistant_notification INTEGER NOT NULL DEFAULT 1 CHECK (alert_as_home_assistant_notification IN (0, 1)),
    -- The notify service of Home Assistant that the alerts go to, by its name. The engine sends the name
    -- with each alert that it asks the bridge to send. NULL: the alerts go to no notify service.
    alert_home_assistant_notify_service  TEXT CONSTRAINT guest_stay_alert_home_assistant_notify_service_limit CHECK (length(alert_home_assistant_notify_service) BETWEEN 1 AND 120),
    -- The start of the hours with no alert, as minutes after midnight in local time. The span can pass
    -- midnight. NULL in both columns: no quiet hours.
    quiet_hours_start_minute_of_day      INTEGER CONSTRAINT guest_stay_quiet_hours_start_minute_of_day_limit CHECK (quiet_hours_start_minute_of_day BETWEEN 0 AND 1439),
    -- The end of the hours with no alert, as minutes after midnight in local time.
    quiet_hours_end_minute_of_day        INTEGER CONSTRAINT guest_stay_quiet_hours_end_minute_of_day_limit CHECK (quiet_hours_end_minute_of_day BETWEEN 0 AND 1439),
    -- ---- the report of the stay, which the engine writes at the end. NULL in the four columns: the stay runs.
    -- The time at which the guest was first in the house. It is NULL too where nobody saw the guest in the stay.
    first_arrival_ms                     INTEGER,
    -- The time at which the guest last left the house. It is NULL too where the guest did not leave before the end.
    last_departure_ms                    INTEGER,
    -- How many times the guest came back.
    return_count                         INTEGER CONSTRAINT guest_stay_return_count_limit CHECK (return_count >= 0),
    -- How many times the guest left.
    departure_count                      INTEGER CONSTRAINT guest_stay_departure_count_limit CHECK (departure_count >= 0),
    -- 1 while the stay runs, and NULL after it. SQLite computes it. Through it, only a guest tag has a stay that runs, and
    -- a person ends the stay before the mark goes.
    needs_guest_tag                      INTEGER GENERATED ALWAYS AS (CASE WHEN end_ms IS NULL THEN 1 END) STORED,
    FOREIGN KEY (device_id, needs_guest_tag) REFERENCES device (id, guest_tag) ON DELETE RESTRICT,
    CONSTRAINT guest_stay_running_has_device CHECK (end_ms IS NOT NULL OR device_id IS NOT NULL),
    CONSTRAINT guest_stay_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    CONSTRAINT guest_stay_end_has_report
        CHECK ((end_ms IS NULL) = (return_count IS NULL) AND (end_ms IS NULL) = (departure_count IS NULL)
               AND (end_ms IS NOT NULL OR (first_arrival_ms IS NULL AND last_departure_ms IS NULL))),
    CONSTRAINT guest_stay_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    CONSTRAINT guest_stay_plan_ends_after_its_start CHECK (planned_end_ms > start_ms),
    CONSTRAINT guest_stay_quiet_hours_complete
        CHECK ((quiet_hours_start_minute_of_day IS NULL) = (quiet_hours_end_minute_of_day IS NULL))
) STRICT;
-- The stays of a guest tag.
CREATE INDEX guest_stay_by_device ON guest_stay (device_id, start_ms) WHERE device_id IS NOT NULL;
-- A guest tag has one running stay at most.
CREATE UNIQUE INDEX guest_stay_running ON guest_stay (device_id) WHERE end_ms IS NULL;
-- The retention removes each stay that ended before its limit.
CREATE INDEX guest_stay_by_end ON guest_stay (end_ms) WHERE end_ms IS NOT NULL;

-- How long the guest was in one room, over a whole stay that ended. The engine writes the rows at the end of the stay.
CREATE TABLE guest_stay_room_time (
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The room. A room that left the house is a retired row, so the report still gives its name.
    room_id       INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- The time that the guest spent there, as one sum.
    duration_ms   INTEGER NOT NULL CONSTRAINT guest_stay_room_time_duration_ms_limit CHECK (duration_ms > 0),
    PRIMARY KEY (guest_stay_id, room_id)
) STRICT, WITHOUT ROWID;

-- A span of time in which a room was off limits for the guest of a stay. A person can change the list while the stay runs.
-- The guest entered the room where the guest's tag was in it for 30s or more inside the span. Each such visit is a row of
-- `guest_stay_alert`. So the report of the stay still shows a visit after a person took the room out of the list.
CREATE TABLE guest_stay_off_limits_room (
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The room.
    room_id       INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    -- The time from which the room is off limits.
    start_ms      INTEGER NOT NULL,
    -- The time at which a person took the room out of the list. NULL: it is off limits until the stay ends.
    end_ms        INTEGER CONSTRAINT guest_stay_off_limits_room_end_ms_limit CHECK (end_ms >= start_ms),
    PRIMARY KEY (guest_stay_id, room_id, start_ms)
) STRICT, WITHOUT ROWID;
-- A room is in the list of a stay one time.
CREATE UNIQUE INDEX guest_stay_off_limits_room_now ON guest_stay_off_limits_room (guest_stay_id, room_id) WHERE end_ms IS NULL;

-- An alert of a stay that the engine asked the bridge to send. The report of the stay lists them.
CREATE TABLE guest_stay_alert (
    -- The stay.
    guest_stay_id INTEGER NOT NULL REFERENCES guest_stay (id) ON DELETE CASCADE,
    -- The number of the alert in the stay, from 0.
    alert_number  INTEGER NOT NULL CONSTRAINT guest_stay_alert_alert_number_limit CHECK (alert_number >= 0),
    -- The time at which the engine asked for it.
    sent_ms       INTEGER NOT NULL,
    -- What the alert says: the guest arrived, left, or entered a room that is off limits, or the stay ended.
    alert_type    TEXT NOT NULL CONSTRAINT guest_stay_alert_alert_type_words CHECK (alert_type IN ('arrival', 'departure', 'off_limits_room', 'stay_end')),
    -- The room that is off limits. NULL: the alert is about no such room.
    room_id       INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    PRIMARY KEY (guest_stay_id, alert_number),
    CONSTRAINT guest_stay_alert_room_fits_type CHECK ((alert_type = 'off_limits_room') = (room_id IS NOT NULL))
) STRICT, WITHOUT ROWID;

-- ====================================================================== 16. The presence automations

-- A presence automation: an action on a Home Assistant entity that an arrival or a departure of a device
-- starts. It is PadSpan's own rule, and no automation of Home Assistant. The engine runs a rule with no person present, so
-- the lists of the action and of the entity's domain are a security rule. No rule goes with no word: it refuses the delete
-- of its device.
CREATE TABLE presence_automation (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that starts the rule.
    device_id     INTEGER NOT NULL REFERENCES device (id) ON DELETE RESTRICT,
    -- 0: a person switched the rule off.
    enabled       INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    -- ---- when the rule runs
    -- 'arrival': the device comes to the house. 'departure': the device leaves the house.
    trigger_event TEXT NOT NULL CONSTRAINT presence_automation_trigger_event_words CHECK (trigger_event IN ('arrival', 'departure')),
    -- ---- what the rule does
    -- The action on the entity.
    entity_action TEXT NOT NULL CONSTRAINT presence_automation_entity_action_words CHECK (entity_action IN ('turn_on', 'turn_off')),
    -- The entity that the action is for.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity: a light, a switch, a scene or a script. No action turns a scene off. This is the security
    -- rule.
    entity_domain TEXT NOT NULL CONSTRAINT presence_automation_entity_domain_words CHECK (entity_domain IN ('light', 'switch', 'scene', 'script')),
    CONSTRAINT presence_automation_scene_turns_on_alone CHECK (entity_domain <> 'scene' OR entity_action = 'turn_on'),
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 17. The ingest rules

-- A rule that drops or keeps the advertisements with one value, before the engine stores them. The first rule
-- that matches decides, in the order of `list_position`. The engine also drops each advertisement of a device
-- whose row has ignored = 1, before each rule. A key that a person pastes from another install, and that names
-- no device of this house, becomes a rule that drops, with the property 'key'.
CREATE TABLE ingest_rule (
    -- The key of the row.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The place of the rule in the order in which the engine tests the rules.
    list_position        INTEGER NOT NULL,
    -- 'mask': the engine drops each advertisement that matches. 'allow': the engine keeps it, and no later
    -- rule drops it.
    advertisement_action TEXT NOT NULL DEFAULT 'mask' CONSTRAINT ingest_rule_advertisement_action_words CHECK (advertisement_action IN ('mask', 'allow')),
    -- What the value is compared with. 'key': the whole identity of a beacon as one text, such as
    -- `IBEACON:<uuid>_<major>_<minor>` or an address, as a person pastes it from another install. 'uuid': an
    -- iBeacon UUID, for each major and minor number. 'oui': the maker's part of an address, its first three
    -- bytes. 'address': a whole address. 'name': an advertised name.
    matched_property     TEXT NOT NULL CONSTRAINT ingest_rule_matched_property_words CHECK (matched_property IN ('key', 'uuid', 'oui', 'address', 'name')),
    -- The value, in the written form of its property. The engine compares with no letter case. A value has no space at
    -- its start or at its end.
    matched_value        TEXT NOT NULL COLLATE NOCASE CONSTRAINT ingest_rule_matched_value_form CHECK (matched_value = trim(matched_value) AND length(matched_value) BETWEEN 1 AND 250),
    -- The word under which the engine counts the advertisements that the rule dropped. NULL: the rule keeps
    -- its advertisements.
    drop_reason          TEXT CONSTRAINT ingest_rule_drop_reason_limit CHECK (length(drop_reason) BETWEEN 1 AND 60),
    -- One value has one rule.
    UNIQUE (matched_property, matched_value),
    CONSTRAINT ingest_rule_mask_has_reason CHECK ((advertisement_action = 'mask') = (drop_reason IS NOT NULL))
) STRICT;

-- ====================================================================== 18. The 3D house
-- The 3D house draws the rooms from their outlines in `room` and `room_wall`, and the lights from
-- `entity`. The tables here hold what the 3D house alone has.

-- A furniture library that a person imported from a file.
CREATE TABLE house3d_model_library (
    -- The key of the row.
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name of the library. A new import of a library with this name takes the place of the old one.
    name        TEXT NOT NULL UNIQUE CONSTRAINT house3d_model_library_name_limit CHECK (length(name) BETWEEN 1 AND 120),
    -- The time of the last import.
    imported_ms INTEGER NOT NULL
) STRICT;

-- One model of such a library. A new import finds the row by the model's own id, so each piece keeps its model.
CREATE TABLE house3d_model (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The library.
    house3d_model_library_id INTEGER NOT NULL REFERENCES house3d_model_library (id) ON DELETE RESTRICT,
    -- The model's own id in the library's file.
    library_model_id         TEXT NOT NULL CONSTRAINT house3d_model_library_model_id_limit CHECK (length(library_model_id) BETWEEN 1 AND 200),
    -- The name of the model.
    name                     TEXT NOT NULL CONSTRAINT house3d_model_name_limit CHECK (length(name) BETWEEN 1 AND 200),
    -- The category, by the library's word. NULL: the file gives none.
    category                 TEXT CONSTRAINT house3d_model_category_limit CHECK (length(category) BETWEEN 1 AND 120),
    -- The maker of the model. NULL: the file gives none.
    maker                    TEXT CONSTRAINT house3d_model_maker_limit CHECK (length(maker) BETWEEN 1 AND 200),
    -- The licence. NULL: the file gives none.
    licence                  TEXT CONSTRAINT house3d_model_licence_limit CHECK (length(licence) BETWEEN 1 AND 200),
    -- The real width of the thing.
    width_m                  REAL NOT NULL CONSTRAINT house3d_model_width_m_limit CHECK (width_m > 0),
    -- The real depth of the thing.
    depth_m                  REAL NOT NULL CONSTRAINT house3d_model_depth_m_limit CHECK (depth_m > 0),
    -- The real height of the thing.
    height_m                 REAL NOT NULL CONSTRAINT house3d_model_height_m_limit CHECK (height_m > 0),
    -- The turn that sets the model upright before the client fits it to its size: nine numbers by rows, as the file gives
    -- them. NULL: the model needs none.
    model_rotation           TEXT CHECK (model_rotation IS NULL OR json_valid(model_rotation)),
    -- The time of the import that no longer had the model, while a piece still shows it. NULL: the library has it.
    retired_ms               INTEGER,
    UNIQUE (house3d_model_library_id, library_model_id)
) STRICT;

-- One file of such a model. The bytes lie beside the database, each file one time under its hash, also where several models
-- use it. The files of a model name each other by their paths in the library, so the client asks for a path and gets the
-- file with that hash. A new import writes the rows of a model new. The engine deletes a file that no row names.
CREATE TABLE house3d_model_file (
    -- The model.
    house3d_model_id INTEGER NOT NULL REFERENCES house3d_model (id) ON DELETE CASCADE,
    -- The path of the file in the library, as the other files of the model name it.
    file_path        TEXT NOT NULL CONSTRAINT house3d_model_file_file_path_limit CHECK (length(file_path) BETWEEN 1 AND 255),
    -- What the file is: the form of the model, a list of its materials, the picture of a material, or the picture of the
    -- model for the list.
    file_type        TEXT NOT NULL CONSTRAINT house3d_model_file_file_type_words CHECK (file_type IN ('form', 'materials', 'material_picture', 'list_picture')),
    -- The hash of the file, which is its name beside the database.
    file_sha256      TEXT NOT NULL CONSTRAINT house3d_model_file_file_sha256_form CHECK (length(file_sha256) = 64 AND file_sha256 NOT GLOB '*[^0-9a-f]*'),
    PRIMARY KEY (house3d_model_id, file_path, file_type)
) STRICT, WITHOUT ROWID;
-- A model has one form, and one picture in the list.
CREATE UNIQUE INDEX house3d_model_file_one_each ON house3d_model_file (house3d_model_id, file_type) WHERE file_type IN ('form', 'list_picture');

-- A piece of furniture, a set of stairs or a model that stands in the 3D house. Its form is its row of
-- `house3d_recipe`.
CREATE TABLE house3d_piece (
    -- The key of the row.
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that a person gave the piece. NULL: none.
    name                  TEXT CONSTRAINT house3d_piece_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- How the piece was made: built in the editor, from a photo, from the 3D library, or from a file.
    creation_method       TEXT NOT NULL CONSTRAINT house3d_piece_creation_method_words CHECK (creation_method IN ('build', 'photo', 'library', 'import')),
    -- ---- the place in the house
    -- The floor that the piece stands on.
    placed_floor_id       INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the piece's place on its floor.
    placed_x_m            REAL NOT NULL,
    -- The y of the piece's place on its floor.
    placed_y_m            REAL NOT NULL,
    -- The height of the piece's bottom above its floor.
    height_above_floor_m  REAL NOT NULL DEFAULT 0 CONSTRAINT house3d_piece_height_above_floor_m_limit CHECK (height_above_floor_m BETWEEN -50 AND 100),
    -- The turn of the piece.
    rotation_degrees      REAL NOT NULL DEFAULT 0,
    -- The floorplan on which a person put the piece.
    drawn_on_floorplan_id INTEGER,
    -- A set of stairs alone: the floor that it goes to. NULL: the next floor up, or no stairs.
    stair_to_floor_id     INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- ---- the real device that the piece shows
    -- The entity whose state the piece shows, such as a lamp that glows. The place of the piece is its own, and the place in
    -- `entity` is that of the entity's mark. NULL: the piece shows no entity.
    entity_id             INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    CONSTRAINT house3d_piece_stair_goes_to_another_floor CHECK (stair_to_floor_id <> placed_floor_id),
    FOREIGN KEY (drawn_on_floorplan_id, placed_floor_id) REFERENCES floorplan (id, floor_id) ON DELETE RESTRICT ON UPDATE CASCADE
) STRICT;

-- The form of a 3D thing: what the builder of the client draws. A recipe has exactly one owner. It goes with a piece, and
-- it refuses the delete of a device, a receiver or an entity, because a person chose that look.
--
-- A piece of the 3D house and a piece of furniture that a room scan saw have one recipe each, and the engine
-- writes the two rows in one transaction. A device, a receiver and an entity have a recipe only where a
-- person chose a look for it. A person's figure is another thing, and it is in `person`.
CREATE TABLE house3d_recipe (
    -- The key of the row.
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ---- the owner: exactly one of the five. NULL in each other one of them.
    -- The piece of the 3D house that the recipe is the form of.
    house3d_piece_id              INTEGER UNIQUE REFERENCES house3d_piece (id) ON DELETE CASCADE,
    -- The device whose look the recipe is.
    device_id                     INTEGER UNIQUE REFERENCES device (id) ON DELETE RESTRICT,
    -- The receiver whose look the recipe is.
    receiver_id                   INTEGER UNIQUE REFERENCES receiver (id) ON DELETE RESTRICT,
    -- The entity whose look the recipe is.
    entity_id                     INTEGER UNIQUE REFERENCES entity (id) ON DELETE RESTRICT,
    -- The piece from the file of a room scan that the recipe is the form of: the scan's floorplan.
    file_floorplan_id             INTEGER,
    -- The number of that piece in the file.
    file_piece_number             INTEGER,
    -- ---- the 3D library
    -- The item of the 3D library that the recipe came from. NULL: from no library.
    source_library_item_id        TEXT CONSTRAINT house3d_recipe_source_library_item_id_limit CHECK (length(source_library_item_id) BETWEEN 1 AND 120),
    -- The id under which this house sent the recipe to the 3D library. The bridge keeps the owner token and a share that
    -- waits under it, because they outlive a factory reset. NULL: not sent, or taken back.
    library_submission_id         TEXT UNIQUE CONSTRAINT house3d_recipe_library_submission_id_limit CHECK (length(library_submission_id) BETWEEN 1 AND 120),
    -- ---- the form
    -- The kind of thing, by the builder's word, such as `stairs`. A kind that a version of the client does
    -- not know stays, and the client draws it as a box. So the list is open.
    recipe_type                   TEXT NOT NULL CONSTRAINT house3d_recipe_recipe_type_limit CHECK (length(recipe_type) BETWEEN 1 AND 40),
    -- The width of the thing.
    width_m                       REAL NOT NULL CONSTRAINT house3d_recipe_width_m_limit CHECK (width_m > 0),
    -- The depth of the thing.
    depth_m                       REAL NOT NULL CONSTRAINT house3d_recipe_depth_m_limit CHECK (depth_m > 0),
    -- The height of the thing. For a set of stairs, it is the rise.
    height_m                      REAL NOT NULL CONSTRAINT house3d_recipe_height_m_limit CHECK (height_m > 0),
    -- A model alone: the model of an imported furniture library. NULL: the recipe is no model.
    house3d_model_id              INTEGER REFERENCES house3d_model (id) ON DELETE RESTRICT,
    -- The other parameters of the kind: a flat object of 40 values at most, such as the shape, the style and the railing
    -- of a set of stairs. The engine checks the form and the words at the save, and no later step reads a value. NULL: the
    -- kind has none, or each has its default.
    parameters                    TEXT CHECK (parameters IS NULL OR json_valid(parameters)),
    -- Six colours at most, in the order that the builder of the kind reads. The builder owns their meaning, as it does for
    -- the parameters. NULL: the default colours.
    colours                       TEXT CHECK (colours IS NULL OR json_valid(colours)),
    -- The details of the kind, as the builder reads them. The engine reads no value inside. NULL: none.
    details                       TEXT CHECK (details IS NULL OR json_valid(details)),
    UNIQUE (file_floorplan_id, file_piece_number),
    FOREIGN KEY (file_floorplan_id, file_piece_number) REFERENCES floorplan_file_piece (floorplan_id, file_piece_number) ON DELETE CASCADE,
    CONSTRAINT house3d_recipe_file_piece_complete CHECK ((file_floorplan_id IS NULL) = (file_piece_number IS NULL)),
    CONSTRAINT house3d_recipe_has_one_owner
        CHECK ((house3d_piece_id IS NOT NULL) + (device_id IS NOT NULL) + (receiver_id IS NOT NULL)
               + (entity_id IS NOT NULL) + (file_floorplan_id IS NOT NULL) = 1)
) STRICT;

-- A person or a device that the 3D camera goes to when it enters a room or arrives at home. The 3D camera's director moves
-- the view by itself. A subject with no row in `house3d_director_subject_room`: each room.
CREATE TABLE house3d_director_subject (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The place of the subject in the list that a person made.
    list_position INTEGER NOT NULL,
    -- The person that the camera follows. NULL: the subject is a device.
    person_id     INTEGER UNIQUE REFERENCES person (id) ON DELETE RESTRICT,
    -- The device that the camera follows. NULL: the subject is a person.
    device_id     INTEGER UNIQUE REFERENCES device (id) ON DELETE RESTRICT,
    -- 'room_entry': the camera goes to the subject when it enters a room. 'arrival': when it arrives at home. A subject for
    -- its arrival has no list of rooms.
    trigger_event TEXT NOT NULL DEFAULT 'room_entry' CONSTRAINT house3d_director_subject_trigger_event_words CHECK (trigger_event IN ('room_entry', 'arrival')),
    CONSTRAINT house3d_director_subject_names_one_thing CHECK ((person_id IS NULL) <> (device_id IS NULL))
) STRICT;

-- A room in which the 3D camera goes to a subject. A retired room stays in the list and matches nothing, so the camera
-- never starts to follow the subject in each room.
CREATE TABLE house3d_director_subject_room (
    -- The subject.
    house3d_director_subject_id INTEGER NOT NULL REFERENCES house3d_director_subject (id) ON DELETE CASCADE,
    -- A room in which the camera goes to the subject.
    room_id                     INTEGER NOT NULL REFERENCES room (id) ON DELETE RESTRICT,
    PRIMARY KEY (house3d_director_subject_id, room_id)
) STRICT, WITHOUT ROWID;

-- An entity whose alarm the 3D camera flies to, such as a doorbell or a flood sensor. The house has 12 at most.
CREATE TABLE house3d_director_alarm (
    -- The entity whose alarm the camera flies to, of the domain 'event', 'binary_sensor' or 'alarm_control_panel'.
    entity_id        INTEGER PRIMARY KEY REFERENCES entity (id) ON DELETE RESTRICT,
    -- The place of the alarm in the list that a person made.
    list_position    INTEGER NOT NULL,
    -- The camera whose image the screen shows at the alarm, of the domain `camera`. NULL: none.
    camera_entity_id INTEGER REFERENCES entity (id) ON DELETE RESTRICT
) STRICT;

-- ====================================================================== 19. The settings

-- A setting with one value: a number, a text or a switch. It is what a person chose, or how far a person came with a guide
-- of the client. What the engine learns or computes is no setting, and it has a table of its part.
--
-- The engine's code holds the list of the keys, with the type, the range and the default of each one. It tests each value
-- at each write and at each read. A key with no row has its default, and so has a key whose value fails the test: the engine
-- then writes a notice. A setting is a row and no column for two reasons. Versions add and drop settings often, and a wrong
-- one has a safe value, which no other fact here has.
--
-- A fact of the house that has one value and names no row of another table is a key here too. An entity of Home Assistant
-- that a person picked is a row of `setting_entity`, and never a value here. The keys of a group start with one word:
--   accuracy_tips_dismissed: a person dismissed each accuracy tip at one time, also a later one.
--   floorplan_helper_: whether a screen offered the floorplan helper, whether a person dismissed it, the time before
--     which no screen offers it again and how often a person put it off, the page load that first showed each of the
--     setup's two steps for a floorplan, whether a person left one of them before its end, the time at which a person
--     finished the helper, and whether that person took its rooms back.
--   guest_: whether guest tags are on, how long an ended stay is kept, and where the last stay sent its alerts, because that
--     stay can be gone when the next one starts.
--   library_: the terms of the 3D library that a person accepted, their time, and the house's prefix.
--   main_list_: a switch for each expert screen that a person moved into the main list.
--   onboarding_: when the house was set up, how it came to its own data, and how long its first room and its
--     first calibration point took, with a switch for each of the two that a report carried.
--   purpose_: the answer to the first question, one key for each purpose. The value is its place in the order in
--     which a person picked them, from 1.
--   setup_: the step of the setup that was open last, a switch for each step that a person skipped, and
--     whether the end was counted.
--   vacation_: each option of the vacation mode. A restore of a copy leaves them as they are. The bridge keeps whether the
--     mode runs, the routine that it learned, and what it switched.
CREATE TABLE setting (
    -- The key of the setting, as the engine's code names it.
    setting_key TEXT PRIMARY KEY CONSTRAINT setting_setting_key_form
        CHECK (length(setting_key) <= 80 AND setting_key GLOB '[a-z]*' AND setting_key NOT GLOB '*[^a-z0-9_]*'),
    -- The value. The column takes a number or a text, so a number stays a number. A switch is 0 or 1.
    value       ANY NOT NULL CONSTRAINT setting_value_is_one_value CHECK (typeof(value) IN ('integer', 'real', 'text') AND length(value) <= 1000)
) STRICT, WITHOUT ROWID;

-- An entity of Home Assistant that a person picked for one job in the house. It is no key of `setting`, because a link
-- follows the entity to its new id. A job with no row has no pick: the bridge finds the entity itself, or the job is off.
CREATE TABLE setting_entity (
    -- The job. 'rain_sensor', 'weather' and 'weather_warning': whether it rains or snows. 'spoken_message_voice': the voice
    -- of a message to a person. 'picture_reader': the AI Task that reads pictures. 'second_picture_reader': the one for when
    -- the first cannot be reached.
    entity_job    TEXT PRIMARY KEY CONSTRAINT setting_entity_entity_job_words CHECK (entity_job IN ('rain_sensor', 'weather', 'weather_warning', 'spoken_message_voice', 'picture_reader', 'second_picture_reader')),
    -- The entity.
    entity_id     INTEGER NOT NULL,
    -- The domain of that entity.
    entity_domain TEXT NOT NULL,
    CONSTRAINT setting_entity_domain_fits_job
        CHECK ((entity_job IN ('rain_sensor', 'weather_warning') AND entity_domain IN ('binary_sensor', 'sensor'))
               OR (entity_job = 'weather' AND entity_domain = 'weather') OR (entity_job = 'spoken_message_voice' AND entity_domain = 'tts')
               OR (entity_job IN ('picture_reader', 'second_picture_reader') AND entity_domain = 'ai_task')),
    FOREIGN KEY (entity_id, entity_domain) REFERENCES entity (id, domain) ON DELETE RESTRICT
) STRICT, WITHOUT ROWID;

-- A tip of the client: about a feature of PadSpan, or about the accuracy of the places in this house. It is a table and no
-- group of settings, because a tip has four facts. A purpose and a step of the setup have one fact each. A tip that no
-- screen showed has no row. The row only gains facts: a tip keeps its first time, and a mark never goes back to 0.
CREATE TABLE client_tip (
    -- The word of the tip in the client's list, such as 'guest_tags'.
    tip_word       TEXT PRIMARY KEY,
    -- The time at which a screen first showed the tip. NULL: no screen showed it yet, or it is an accuracy tip.
    first_shown_ms INTEGER,
    -- The time at which a screen last showed it. The newest time of all tips sets the pause before the next one. NULL: no
    -- screen showed it yet, or it is an accuracy tip.
    last_shown_ms  INTEGER,
    -- 1: a person dismissed the tip.
    dismissed      INTEGER NOT NULL DEFAULT 0 CHECK (dismissed IN (0, 1)),
    -- 1: a person used the feature that the tip is about.
    feature_used   INTEGER NOT NULL DEFAULT 0 CHECK (feature_used IN (0, 1)),
    CONSTRAINT client_tip_shown_complete CHECK ((first_shown_ms IS NULL) = (last_shown_ms IS NULL) AND last_shown_ms >= first_shown_ms IS NOT 0),
    CONSTRAINT client_tip_states_something CHECK (first_shown_ms IS NOT NULL OR dismissed = 1 OR feature_used = 1)
) STRICT, WITHOUT ROWID;

-- A look of the flat view that a person saved under a name, and can bring back.
CREATE TABLE flat_view_look (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The name that the person gave the look.
    name          TEXT NOT NULL CONSTRAINT flat_view_look_name_limit CHECK (length(name) BETWEEN 1 AND 60),
    -- The place of the look in the list.
    list_position INTEGER NOT NULL,
    -- The floor that the look shows. NULL: the person saved the look with no floor.
    floor_id      INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The theme, the style of the glow, the space between the floors and the layout, as the client reads them. The engine
    -- reads no value inside, and no id of another thing is inside.
    look          TEXT NOT NULL CHECK (json_valid(look))
) STRICT;

-- ====================================================================== 20. The robovacs
--
-- A robovac knows its own place on its own map. A tag on the robovac sends a Bluetooth signal. So each
-- place where the robovac stands is a known place with a measured signal, and the robovacs' Beacon program
-- compares the solver's answer for the tag with that place.
--
-- The levels that the receivers measured for the tag are rows of `history_rssi_report`, and the solver's answers for
-- the tag are rows of `history_device_location`. So an outing and a standstill have no copy of them: a query reads the
-- rows of the tag inside the span.
--
-- The model is that of Valetudo, the open software for robovacs. The bridge has one driver for each make. A driver turns
-- the words, the units and the axes of its make into Valetudo's, so no row here knows a make. A map has its origin at
-- the top left corner and its y down. Each column is in metres, and `robovac_map_read.map_data` alone is in Valetudo's cm
-- and pixels. The bridge alone keeps the network address and the sign-in data of a
-- robovac, under the `id` of its row. Each other fact is here, and also each choice of a person.
--
-- What the live state in memory holds has no column: where the robovac is now, its status, its battery, its error, and what
-- it can do. Two settings hold for the house: whether the solver applies the room offsets, and whether a robovac's
-- readings decide the floor of a room.

-- A robovac. It is no Bluetooth device. The tag on it is a device, and the robovac names it.
-- The standstills name the robovac and not the tag, so a new tag on the robovac keeps each earlier standstill.
--
-- A robovac that leaves the house keeps its row, with `retired_ms`, because its standstills stay the house's. An outing of
-- a retired robovac stays the owner of its calibration points.
CREATE TABLE robovac (
    -- The key of the row. The bridge keeps the address and the sign-in data under it.
    id                                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The tag on the robovac now. Each robovac in use has its own tag. An outing and a standstill name the tag's
    -- address, so a join of two devices changes neither. The engine empties the link of a retired robovac before it deletes
    -- the tag's device. NULL: nobody set a tag, or that device went.
    tag_device_id                           INTEGER REFERENCES device (id) ON DELETE RESTRICT,
    -- The robovac's entity in Home Assistant, of the domain 'vacuum'. NULL: the bridge reaches the robovac at its own
    -- address alone.
    entity_id                               INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The entity from which the bridge reads the robovac's map, of the domain 'camera' or 'image'. A person picks it,
    -- because another integration than the robovac's can make it. NULL: the bridge reads the map at the robovac's own
    -- address, or it finds the entity beside the robovac's.
    map_entity_id                           INTEGER REFERENCES entity (id) ON DELETE RESTRICT,
    -- The name that a person gave the robovac. NULL: a person gave none.
    name                                    TEXT CONSTRAINT robovac_name_limit CHECK (length(name) BETWEEN 1 AND 40),
    -- The place of the robovac in the list of robovacs.
    list_position                           INTEGER NOT NULL,
    -- ---- what a person chose for the robovac
    -- 1: the screens show the robovac on the house, and the engine follows it on its map.
    follows_map                             INTEGER NOT NULL DEFAULT 1 CHECK (follows_map IN (0, 1)),
    -- The mode in which each clean that PadSpan starts begins, by Valetudo's words. NULL: the one that the robovac used
    -- last. The mode of the robovac itself, which a card shows and changes, is a setting in the robovac.
    new_clean_operation_mode                TEXT CONSTRAINT robovac_new_clean_operation_mode_words CHECK (new_clean_operation_mode IN ('vacuum', 'mop', 'vacuum_and_mop')),
    -- 1: after an error, the bridge sends the robovac home in each clean. 0: in a clean that PadSpan started alone.
    sends_home_in_outside_cleans            INTEGER NOT NULL DEFAULT 0 CHECK (sends_home_in_outside_cleans IN (0, 1)),
    -- 1: the engine keeps the robovac's own Wi-Fi level while it drives, and not at its standstills alone.
    collects_wifi_while_driving             INTEGER NOT NULL DEFAULT 0 CHECK (collects_wifi_while_driving IN (0, 1)),
    -- 1: nobody tried a room location run with this make, and a person agreed to try it. The mark goes with a new driver.
    untried_runs_accepted                   INTEGER NOT NULL DEFAULT 0 CHECK (untried_runs_accepted IN (0, 1)),
    -- 1: the same for a clean by the areas of Home Assistant.
    untried_area_cleans_accepted            INTEGER NOT NULL DEFAULT 0 CHECK (untried_area_cleans_accepted IN (0, 1)),
    -- ---- the calibration points from the standstills
    -- The slider: how many standstills give a point, and how much a point counts. NULL: a person did not choose yet, and no
    -- standstill gives a point.
    calibration_points_setting              TEXT CONSTRAINT robovac_calibration_points_setting_words CHECK (calibration_points_setting IN ('off', 'light', 'medium', 'heavy')),
    -- The setting to which the undo goes back, after a person applied the slider to the earlier runs. NULL: nothing to undo.
    calibration_points_setting_before_apply TEXT CONSTRAINT robovac_calibration_points_setting_before_apply_words CHECK (calibration_points_setting_before_apply IN ('off', 'light', 'medium', 'heavy')),
    -- ---- the Beacon program, which stops the robovac in a clean to measure the tag
    -- 1: the program is on.
    beacon_program_on                       INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_on IN (0, 1)),
    -- Why the engine switched the program off. 'first_pause': the clean did not go on after the first pause.
    -- 'not_resumed': the robovac did not go on after two pauses in a row. NULL: the engine did not switch it off.
    beacon_program_off_reason               TEXT CONSTRAINT robovac_beacon_program_off_reason_words CHECK (beacon_program_off_reason IN ('first_pause', 'not_resumed')),
    -- 1: one pause showed that the same clean goes on after it.
    beacon_program_pause_proven             INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_pause_proven IN (0, 1)),
    -- 1: a mapping pass did not go on after a pause, so the program makes no more pause in one.
    beacon_program_avoids_mapping           INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_avoids_mapping IN (0, 1)),
    -- The count of pauses in a row after which the robovac did not go on. At 2, the engine switches the program off.
    beacon_program_resume_failure_count     INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_beacon_program_resume_failure_count_limit CHECK (beacon_program_resume_failure_count BETWEEN 0 AND 2),
    -- 1: a person allows a pause also in a clean that the robovac's own app or timer started.
    beacon_program_in_outside_cleans        INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_in_outside_cleans IN (0, 1)),
    -- 1: a person asked for no pause in the next clean. The engine clears it at that clean's start.
    beacon_program_skips_next_clean         INTEGER NOT NULL DEFAULT 0 CHECK (beacon_program_skips_next_clean IN (0, 1)),
    -- ---- the life of the row
    -- The time at which the robovac left the house. NULL: the robovac is in use.
    retired_ms                              INTEGER,
    CONSTRAINT robovac_program_on_has_no_off_reason CHECK (beacon_program_on = 0 OR beacon_program_off_reason IS NULL)
) STRICT;
-- No two robovacs in use have one tag, and no two are one entity.
CREATE UNIQUE INDEX robovac_tag_in_use ON robovac (tag_device_id) WHERE retired_ms IS NULL AND tag_device_id IS NOT NULL;
CREATE UNIQUE INDEX robovac_entity_in_use ON robovac (entity_id) WHERE retired_ms IS NULL AND entity_id IS NOT NULL;
-- The alarm that the tag fell off a robovac, while it stands. The Beacon program makes no pause until an outing shows that
-- the tag is back on, or a person says so. Then the row goes.
CREATE TABLE robovac_tag_alarm (
    -- The robovac.
    robovac_id             INTEGER PRIMARY KEY REFERENCES robovac (id) ON DELETE CASCADE,
    -- The time from which the alarm stands.
    raised_ms              INTEGER NOT NULL,
    -- What showed the fall. 'driving': the levels stayed as they were while the robovac drove on. 'standstills': they were
    -- equal at standstills far from each other. 'dock': they were far from the usual levels at the dock.
    detected_by            TEXT NOT NULL CONSTRAINT robovac_tag_alarm_detected_by_words CHECK (detected_by IN ('driving', 'standstills', 'dock')),
    -- The room near which the tag last moved with the robovac. NULL: not known, or the room went.
    room_id                INTEGER REFERENCES room (id) ON DELETE SET NULL,
    -- The newest outing for which PadSpan told a person of the alarm. It tells one time for each outing. NULL: it told
    -- nobody yet.
    told_robovac_outing_id INTEGER REFERENCES robovac_outing (id) ON DELETE RESTRICT
) STRICT;

-- ------------------------------------------------------- the maps of a robovac

-- One map that a robovac keeps. A robovac can keep several, such as one for each floor. The live state knows which one it
-- shows now. A robovac that loses its map and makes a new one gets a new row, and the row of the lost map is retired. A
-- map that the robovac did not save yet is one too, because a mapping pass drives on it.
CREATE TABLE robovac_map (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac.
    robovac_id       INTEGER NOT NULL REFERENCES robovac (id) ON DELETE RESTRICT,
    -- The maker's id of the map, as text. Valetudo's word for it is `vendorMapId`. NULL: the robovac gives none, or it did
    -- not save the map yet.
    vendor_map_id    TEXT CONSTRAINT robovac_map_vendor_map_id_limit CHECK (length(vendor_map_id) BETWEEN 1 AND 40),
    -- 1: the robovac saved the map. 0: it makes the map again at its next outing, so nobody lines it up.
    saved_by_robovac INTEGER NOT NULL DEFAULT 1 CHECK (saved_by_robovac IN (0, 1)),
    -- The floorplan whose image is this map. When a person moves that floorplan or gives it another floor, the engine makes
    -- a new line-up from its new place. NULL: no floorplan shows the map, or that floorplan went. The line-up then stays.
    floorplan_id     INTEGER UNIQUE,
    -- The type of that floorplan. The one value refuses a floorplan of another type. NULL: the map has no floorplan.
    floorplan_type   TEXT CONSTRAINT robovac_map_floorplan_type_words CHECK (floorplan_type IN ('robovac_map')),
    -- ---- the backup of the map that the robovac itself keeps, and from which a person can restore the map. NULL in both
    -- ---- columns: PadSpan ordered none.
    -- The backup's id, by the driver.
    vendor_backup_id TEXT CONSTRAINT robovac_map_vendor_backup_id_limit CHECK (length(vendor_backup_id) BETWEEN 1 AND 120),
    -- The time of the backup.
    backed_up_ms     INTEGER,
    -- ---- the life of the row
    -- The time at which the engine first saw the map.
    created_ms       INTEGER NOT NULL,
    -- The time from which the robovac no longer has the map. NULL: the robovac has it.
    retired_ms       INTEGER,
    CONSTRAINT robovac_map_backup_complete CHECK ((vendor_backup_id IS NULL) = (backed_up_ms IS NULL)),
    -- The parent key of an outing and of a standstill: the map is one of their robovac.
    UNIQUE (id, robovac_id),
    CONSTRAINT robovac_map_floorplan_has_type CHECK ((floorplan_id IS NULL) = (floorplan_type IS NULL)),
    FOREIGN KEY (floorplan_id, floorplan_type) REFERENCES floorplan (id, floorplan_type) ON DELETE SET NULL
) STRICT;
-- A robovac has one map with one id.
CREATE UNIQUE INDEX robovac_map_vendor_map ON robovac_map (robovac_id, vendor_map_id) WHERE retired_ms IS NULL AND vendor_map_id IS NOT NULL;

-- One line-up of a map: its place in the house, from one time to another. The robovac's own laser measured the map, so its
-- lengths are real, and the place is three numbers. The place of a point of the map, in metres from the map's origin, is
-- turned by `placed_rotation_radians` and then moved by the two others.
--
-- What the robovac recorded is on the map: its ways, its standstills, its Wi-Fi reports and the survey spots. The engine
-- computes their places in the house through the line-up in use. So a new line-up is one new row, which ends the one before,
-- and it is right for the earlier outings too. A map with no line-up in use has no place in the house, and no reader counts
-- what is on it. A robovac that makes a new map gets a new row of `robovac_map`, and the old map keeps its last line-up.
--
-- Two results of a map stand in the house, and the engine makes them again in the same transaction. The first is the
-- calibration points of the robovac: each one from its standstill, and one that names no standstill moves by the change
-- between the two line-ups. The second is the reached cells of the floor.
--
-- The undo deletes the row, opens the one before it again, and makes the same two results. The engine keeps the line-up in
-- use and the one before it.
CREATE TABLE robovac_map_placement (
    -- The key of the row.
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The map.
    robovac_map_id          INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE RESTRICT,
    -- The floor that the map shows.
    floor_id                INTEGER NOT NULL REFERENCES floor (id) ON DELETE RESTRICT,
    -- ---- the place of the map in the house
    -- The x of the map's origin.
    placed_origin_x_m       REAL NOT NULL,
    -- The y of the map's origin.
    placed_origin_y_m       REAL NOT NULL,
    -- The turn of the map.
    placed_rotation_radians REAL NOT NULL,
    -- What made the line-up. 'person': a person made it, or looked at it and agreed. 'automatic': the engine was sure of the
    -- fit. 'dock': the engine laid a new map on the dock and the heading of the map before. 'floorplan': a person moved the
    -- map's floorplan.
    placed_by               TEXT NOT NULL CONSTRAINT robovac_map_placement_placed_by_words CHECK (placed_by IN ('person', 'automatic', 'dock', 'floorplan')),
    -- ---- how good the fit was, for the person who looks at it. NULL in both columns: the engine fitted nothing.
    -- The score of the fit, from 0 to 1.
    fit_score               REAL CONSTRAINT robovac_map_placement_fit_score_limit CHECK (fit_score BETWEEN 0 AND 1),
    -- The part of the map's floor that lies inside a room, from 0 to 1.
    floor_in_rooms_fraction REAL CONSTRAINT robovac_map_placement_floor_in_rooms_fraction_limit CHECK (floor_in_rooms_fraction BETWEEN 0 AND 1),
    -- ---- from when to when the line-up held
    -- The time of the line-up.
    start_ms                INTEGER NOT NULL,
    -- The time at which another line-up took its place, or a person took it back. NULL: the line-up is in use.
    end_ms                  INTEGER,
    CONSTRAINT robovac_map_placement_fit_complete CHECK ((fit_score IS NULL) = (floor_in_rooms_fraction IS NULL)),
    CONSTRAINT robovac_map_placement_ends_after_its_start CHECK (end_ms >= start_ms)
) STRICT;
-- A map has one line-up at a time.
CREATE UNIQUE INDEX robovac_map_placement_in_use ON robovac_map_placement (robovac_map_id) WHERE end_ms IS NULL;

-- A map as the robovac gave it at one time. The engine reads it after a clean and writes a row where the map differs from
-- the newest one. It keeps the first read of each line-up, because the check of a changed map compares with it, and the
-- newest 6 reads of a map. A shape in two of them is a piece of furniture, and not a chair that stood out for one day.
-- The table keeps its rowid, because a row holds a whole map.
CREATE TABLE robovac_map_read (
    -- The map.
    robovac_map_id INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE CASCADE,
    -- The time of the read.
    read_ms        INTEGER NOT NULL,
    -- The map in the form of Valetudo's own map: the size, the size of a pixel, the layers 'floor', 'wall' and 'segment' as
    -- runs of pixels, and the points, lines and areas on it, such as the dock, a carpet and an obstacle. The engine loads it
    -- whole, as it loads an image, and no query reads inside.
    map_data       TEXT NOT NULL CHECK (json_valid(map_data)),
    PRIMARY KEY (robovac_map_id, read_ms)
) STRICT;

-- A segment of a map: an area that the robovac cleans as one. A person calls it a room, but it can be a part of a room of
-- PadSpan, or more than one. The engine keeps the row while the segment is the same area. Where a segment was split or
-- joined, or its area changed much, the row is retired and a new row stands for the new area, also under the same id. So a
-- preset with a retired segment is out of date, and no robovac cleans another room than the person meant.
CREATE TABLE robovac_segment (
    -- The key of the row.
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The map.
    robovac_map_id    INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE RESTRICT,
    -- The robovac's own id of the segment, as text. A command to clean the segment names it.
    vendor_segment_id TEXT NOT NULL CONSTRAINT robovac_segment_vendor_segment_id_limit CHECK (length(vendor_segment_id) BETWEEN 1 AND 40),
    -- The name that the robovac has for the segment. NULL: it has none.
    name              TEXT CONSTRAINT robovac_segment_name_limit CHECK (length(name) BETWEEN 1 AND 100),
    -- The size of the segment, by the newest read. NULL: the robovac gives none.
    area_m2           REAL CONSTRAINT robovac_segment_area_m2_limit CHECK (area_m2 >= 0),
    -- The room of PadSpan that the segment is. NULL: no room fits.
    room_id           INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- What decided that room: a person, the map's line-up, or the segment's name. The engine writes a new match over no word
    -- of a person.
    room_decided_by   TEXT CONSTRAINT robovac_segment_room_decided_by_words CHECK (room_decided_by IN ('person', 'line_up', 'name')),
    -- The time from which the map no longer has the segment. NULL: the map has it.
    retired_ms        INTEGER,
    CONSTRAINT robovac_segment_room_decision_complete CHECK ((room_id IS NULL) = (room_decided_by IS NULL))
) STRICT;
-- A map has one segment with one id.
CREATE UNIQUE INDEX robovac_segment_in_use ON robovac_segment (robovac_map_id, vendor_segment_id) WHERE retired_ms IS NULL;

-- ------------------------------------------------------- the cleaning presets

-- A cleaning preset of a robovac: rooms that a person put together under one name. A robovac has 12 at most.
CREATE TABLE robovac_preset (
    -- The key of the row.
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac.
    robovac_id    INTEGER NOT NULL REFERENCES robovac (id) ON DELETE CASCADE,
    -- The name of the preset.
    name          TEXT NOT NULL CONSTRAINT robovac_preset_name_limit CHECK (length(name) BETWEEN 1 AND 40),
    -- The place of the preset in the robovac's list.
    list_position INTEGER NOT NULL
) STRICT;

-- One room of a preset: a room of PadSpan, or a segment of the robovac's map. A room of PadSpan outlives a new map, and
-- the robovac cleans it as its segment, as a zone, or as an area of Home Assistant. A retired room or segment stays in
-- the preset, and the robovac then refuses the whole preset until a person corrects it.
CREATE TABLE robovac_preset_room (
    -- The preset.
    robovac_preset_id  INTEGER NOT NULL REFERENCES robovac_preset (id) ON DELETE CASCADE,
    -- The number of the room in the preset's order, from 0.
    room_number        INTEGER NOT NULL CONSTRAINT robovac_preset_room_room_number_limit CHECK (room_number BETWEEN 0 AND 39),
    -- The room of PadSpan. NULL: the row names a segment.
    room_id            INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The segment of a map of the preset's own robovac, which the engine tests at the save. NULL: the row names a room of
    -- PadSpan.
    robovac_segment_id INTEGER REFERENCES robovac_segment (id) ON DELETE RESTRICT,
    PRIMARY KEY (robovac_preset_id, room_number),
    CONSTRAINT robovac_preset_room_names_one_thing CHECK ((room_id IS NULL) <> (robovac_segment_id IS NULL))
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- the outings of a robovac

-- One outing of a robovac, from its start to its end: a clean, a mapping pass, or a room location run, which sends the
-- robovac to one target after the other to measure the tag there. A robovac has one outing that runs at most, and that
-- row has no end. After a stop of the engine, it says where the work stopped.
--
-- The tag's signal in the outing is the rows of the tag's address in `history_rssi_report` inside the span,
-- and the solver's answers in the outing are the rows of `history_device_location` of that address's device. The head of
-- part 11 says how long they stay. When a person deletes the tag's device, the solver's answers go too, and the standstills
-- then count in no score, as they do after their 24 months.
--
-- An outing and a standstill stay for good, because a calibration point names them, and the count of a robovac's
-- standstills and of a cell's standstills is a query of them.
--
-- The forecast of an outing's length compares the outings of one type with the same preset, and it leaves out one that a
-- restart ended.
CREATE TABLE robovac_outing (
    -- The key of the row.
    id                               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The robovac.
    robovac_id                       INTEGER NOT NULL REFERENCES robovac (id) ON DELETE RESTRICT,
    -- The address of the tag that was on the robovac in this outing. The address gives the tag's device. So the
    -- signal of the outing stays findable when a person deletes that device. NULL: the address is not known.
    tag_identifier_address_id        INTEGER REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- The robovac's map on which it drove. The line-up of the map gives the floor. NULL: the robovac gave no map.
    robovac_map_id                   INTEGER,
    -- The preset that the outing ran. NULL: it ran none, or that preset went.
    robovac_preset_id                INTEGER REFERENCES robovac_preset (id) ON DELETE SET NULL,
    -- ---- what the outing was for
    -- The type. 'full': a clean of each place that the robovac reaches, which Valetudo calls `none`. The others are
    -- Valetudo's words. 'segment', 'zone' and 'spot': a clean of segments, of rectangles, or of a small area round one
    -- place. 'target': a room location run, which goes to one target after the other. 'mapping': the robovac made a new map.
    -- NULL: not known.
    outing_type                      TEXT CONSTRAINT robovac_outing_outing_type_words CHECK (outing_type IN ('full', 'segment', 'zone', 'spot', 'target', 'mapping')),
    -- 'padspan': a command of PadSpan started the outing. 'outside': the robovac's own app or timer did.
    started_by                       TEXT NOT NULL CONSTRAINT robovac_outing_started_by_words CHECK (started_by IN ('padspan', 'outside')),
    -- What the robovac did in a clean, by Valetudo's words. NULL: not known, or the outing was no clean.
    operation_mode                   TEXT CONSTRAINT robovac_outing_operation_mode_words CHECK (operation_mode IN ('vacuum', 'mop', 'vacuum_and_mop', 'vacuum_then_mop')),
    -- ---- the span
    -- The time of the start.
    start_ms                         INTEGER NOT NULL,
    -- The time of the end. NULL: the outing runs.
    end_ms                           INTEGER,
    -- Why the outing ended:
    --   'docked': the robovac went back to its dock. 'idle': its work ended away from the dock.
    --   'finished': the run went to each of its targets.
    --   'person': a person ended it. 'taken_over': a person or another program sent the robovac a command in a run.
    --   'low_battery': the battery was too low. 'time_limit': the run took too long.
    --   'tag_off': the tag came off the robovac in a run. 'failed': `failure_code` says why.
    --   'unload': the engine's own stop ended it. 'restart': the engine restarted while it ran.
    --   'record_cut': the pre-engine version ended its record before the clean's end. The upgrade alone writes it.
    -- NULL: the outing runs.
    end_reason                       TEXT CONSTRAINT robovac_outing_end_reason_words CHECK (end_reason IN ('docked', 'idle', 'finished', 'person', 'taken_over', 'low_battery', 'time_limit',
                                                                                                            'tag_off', 'failed', 'unload', 'restart', 'record_cut')),
    -- What failed, by the driver's word, such as `unreachable`. NULL: the outing did not fail.
    failure_code                     TEXT CONSTRAINT robovac_outing_failure_code_limit CHECK (length(failure_code) BETWEEN 1 AND 40),
    -- 1: the robovac took no order to go home at the end of a run, so a person must send it.
    home_command_failed              INTEGER NOT NULL DEFAULT 0 CHECK (home_command_failed IN (0, 1)),
    -- The time in which the robovac cleaned.
    cleaning_duration_ms             INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_outing_cleaning_duration_ms_limit CHECK (cleaning_duration_ms >= 0),
    -- The time of the pauses inside that time.
    pause_duration_ms                INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_outing_pause_duration_ms_limit CHECK (pause_duration_ms >= 0),
    -- ---- a room location run. NULL in both columns: the outing is no such run.
    -- The count of targets that the run planned.
    target_count                     INTEGER CONSTRAINT robovac_outing_target_count_limit CHECK (target_count >= 0),
    -- The count of targets that the robovac did not reach.
    unreached_target_count           INTEGER CONSTRAINT robovac_outing_unreached_target_count_limit CHECK (unreached_target_count BETWEEN 0 AND target_count),
    -- ---- the robovac's map against the house
    -- 'fits': the map still fits its line-up. 'moved': it does not, and no standstill of the outing counts. NULL: the engine
    -- made no check.
    line_up_check                    TEXT CONSTRAINT robovac_outing_line_up_check_words CHECK (line_up_check IN ('fits', 'moved')),
    -- ---- the pauses that the Beacon program makes for its standstills in a clean
    -- The first reason for which the program made no pause, or no further pause, in the clean:
    --   'outside': the robovac's own app or timer started the clean, and a person allows no pause then.
    --   'mop': the robovac mops, and the program never pauses such a clean.
    --   'bypassed': a person asked for no pause in this clean.
    --   'short': the clean was too short for one pause.
    --   'tag_off': the tag came off the robovac.
    --   'not_heard': no receiver heard the tag.
    --   'owner': a person or another program took the robovac over.
    --   'error': the robovac has an error.
    --   'line_up_moved': the robovac's map does not fit its line-up.
    --   'resume_failed': the robovac did not go on after a pause.
    --   'no_pause': the robovac did not stop for a pause.
    --   'no_pause_resume': the robovac cannot pause and resume, or does not give the area and the time.
    --   'off': the program was off.
    --   'learning': the program knows no floor of the robovac yet, and learns it in this clean.
    -- NULL: nothing stopped the pauses.
    no_pause_reason                  TEXT CONSTRAINT robovac_outing_no_pause_reason_words CHECK (no_pause_reason IN ('outside', 'mop', 'bypassed', 'short', 'tag_off', 'not_heard', 'owner',
                                                                                                                      'error', 'line_up_moved', 'resume_failed', 'no_pause', 'off', 'no_pause_resume', 'learning')),
    -- The time of a pause that waits for its end. After a restart, the engine sees by it that it paused the robovac itself,
    -- and it lets the robovac go on. NULL: the engine holds no pause.
    pause_ordered_ms                 INTEGER,
    -- ---- the tag
    -- 1: the outing showed that the tag came off the robovac, or a person said so. Then a standstill counts only with the
    -- word 'proven'.
    tag_came_off                     INTEGER NOT NULL DEFAULT 0 CHECK (tag_came_off IN (0, 1)),
    -- The version of the tag rules that judged the outing. A later version can judge it again, and the new
    -- judgement changes this row and the words of its standstills. A look at the earlier outings that finds nothing to
    -- add writes the version of today to each of them. NULL: no version judged it.
    tag_rules_version                INTEGER,
    -- ---- the calibration points from the outing's standstills
    -- The slider's setting at the last add of points. NULL: the outing gave no point yet.
    calibration_points_setting       TEXT CONSTRAINT robovac_outing_calibration_points_setting_words CHECK (calibration_points_setting IN ('light', 'medium', 'heavy')),
    -- The time of the engine's last decision about the outing's points. NULL: no decision yet.
    calibration_points_decided_ms    INTEGER,
    -- The time at which a person took the outing's points out. Such an outing gives no point again. NULL: nobody took them
    -- out.
    calibration_points_removed_ms    INTEGER,
    -- The count of points that went then.
    calibration_points_removed_count INTEGER CONSTRAINT robovac_outing_calibration_points_removed_count_limit CHECK (calibration_points_removed_count >= 0),
    -- 1: a look found no more standstill of this outing that can become a point.
    no_more_calibration_points       INTEGER NOT NULL DEFAULT 0 CHECK (no_more_calibration_points IN (0, 1)),
    -- The parent keys of a standstill: its robovac and its map are those of its outing.
    UNIQUE (id, robovac_id),
    UNIQUE (id, robovac_map_id),
    CONSTRAINT robovac_outing_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    CONSTRAINT robovac_outing_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms),
    CONSTRAINT robovac_outing_failure_has_code CHECK ((end_reason IS 'failed') = (failure_code IS NOT NULL)),
    CONSTRAINT robovac_outing_run_has_targets
        CHECK ((outing_type IS 'target') = (target_count IS NOT NULL) AND (target_count IS NULL) = (unreached_target_count IS NULL)),
    CONSTRAINT robovac_outing_pause_needs_running_outing CHECK (pause_ordered_ms IS NULL OR end_ms IS NULL),
    CONSTRAINT robovac_outing_points_removal_complete
        CHECK ((calibration_points_removed_ms IS NULL) = (calibration_points_removed_count IS NULL)),
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT
) STRICT;
-- The outings of a robovac and of a map, in the order of time.
CREATE INDEX robovac_outing_by_robovac ON robovac_outing (robovac_id, start_ms);
CREATE INDEX robovac_outing_by_map ON robovac_outing (robovac_map_id, start_ms) WHERE robovac_map_id IS NOT NULL;
-- The outings of an address, for the delete of the address, which the link refuses, and the outings of a preset.
CREATE INDEX robovac_outing_by_tag_address ON robovac_outing (tag_identifier_address_id) WHERE tag_identifier_address_id IS NOT NULL;
CREATE INDEX robovac_outing_by_preset ON robovac_outing (robovac_preset_id) WHERE robovac_preset_id IS NOT NULL;
-- A robovac has one running outing at most.
CREATE UNIQUE INDEX robovac_outing_running ON robovac_outing (robovac_id) WHERE end_ms IS NULL;

-- One room for which PadSpan sent the robovac out: a room of PadSpan, or a segment of the robovac's map. The preset can
-- change later, so the outing has its own rows. An outing with no row: each room that the robovac reaches, or the
-- robovac's own app started it.
CREATE TABLE robovac_outing_room (
    -- The outing.
    robovac_outing_id  INTEGER NOT NULL REFERENCES robovac_outing (id) ON DELETE CASCADE,
    -- The number of the room in the order in which PadSpan sent it, from 0.
    room_number        INTEGER NOT NULL CONSTRAINT robovac_outing_room_room_number_limit CHECK (room_number >= 0),
    -- The room of PadSpan. NULL: the row names a segment.
    room_id            INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The segment of the robovac's map. NULL: the row names a room of PadSpan.
    robovac_segment_id INTEGER REFERENCES robovac_segment (id) ON DELETE RESTRICT,
    PRIMARY KEY (robovac_outing_id, room_number),
    CONSTRAINT robovac_outing_room_names_one_thing CHECK ((room_id IS NULL) <> (robovac_segment_id IS NULL))
) STRICT, WITHOUT ROWID;

-- The robovac's own place during an outing, on the map of the outing. One row for each 2s at most, and 4000 rows at most. An
-- outing with no map has none. The check of the map against its line-up, the reached cells of a floor and the questions
-- about doors read it.
CREATE TABLE robovac_outing_track (
    -- The outing.
    robovac_outing_id INTEGER NOT NULL REFERENCES robovac_outing (id) ON DELETE CASCADE,
    -- The time at which the robovac was at the place.
    positioned_ms     INTEGER NOT NULL,
    -- The x of the robovac's place on the map.
    map_x_m           REAL NOT NULL,
    -- The y of the robovac's place on the map.
    map_y_m           REAL NOT NULL,
    PRIMARY KEY (robovac_outing_id, positioned_ms)
) STRICT, WITHOUT ROWID;

-- The accuracy at a person's own test spots before a room location run and after it, so that a person sees what the run
-- changed. The points change later, so no query can give the two values again.
CREATE TABLE robovac_outing_accuracy (
    -- The run.
    robovac_outing_id  INTEGER NOT NULL REFERENCES robovac_outing (id) ON DELETE CASCADE,
    -- When the engine tested: before the run, or after its points were in the calibration.
    test_moment        TEXT NOT NULL CONSTRAINT robovac_outing_accuracy_test_moment_words CHECK (test_moment IN ('before', 'after')),
    -- The way to find a place that the test judged, as in `calibration_accuracy_test`.
    test_method        TEXT NOT NULL CONSTRAINT robovac_outing_accuracy_test_method_words CHECK (test_method IN ('nearest_points', 'trained_model')),
    -- The count of test spots.
    test_spot_count    INTEGER NOT NULL CONSTRAINT robovac_outing_accuracy_test_spot_count_limit CHECK (test_spot_count >= 1),
    -- The count of those spots whose room was right.
    correct_room_count INTEGER NOT NULL CONSTRAINT robovac_outing_accuracy_correct_room_count_limit CHECK (correct_room_count BETWEEN 0 AND test_spot_count),
    -- The median distance between the place that the method gave and the spot. NULL: it gave no place.
    median_error_m     REAL CONSTRAINT robovac_outing_accuracy_median_error_m_limit CHECK (median_error_m >= 0),
    PRIMARY KEY (robovac_outing_id, test_moment, test_method)
) STRICT, WITHOUT ROWID;

-- The last stop of a robovac by an error in an outing, and what came of it. The bridge sends the robovac home two times at
-- most, and it keeps the count and the time of its orders itself. The screens show the stop until the next outing.
CREATE TABLE robovac_outing_error_stop (
    -- The outing.
    robovac_outing_id INTEGER PRIMARY KEY REFERENCES robovac_outing (id) ON DELETE CASCADE,
    -- The time at which the robovac stopped.
    stopped_ms        INTEGER NOT NULL,
    -- The room in which it stopped. NULL: not known.
    room_id           INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The error in the robovac's own words. NULL: it gave none.
    error_text        TEXT CONSTRAINT robovac_outing_error_stop_error_text_limit CHECK (length(error_text) BETWEEN 1 AND 200),
    -- What came of it, as the bridge said it at the end of its work:
    --   'left_to_person': a person has the robovac, so the bridge sent nothing.
    --   'cannot': the robovac takes no order to go home. 'not_sent': the order did not reach the robovac.
    --   'no_move': the robovac did not move after the last order.
    --   'stopped_again': it stopped again on its way. 'home': it is back at its dock.
    -- NULL: the bridge still waits, or the robovac is on its way.
    outcome           TEXT CONSTRAINT robovac_outing_error_stop_outcome_words CHECK (outcome IN ('left_to_person', 'cannot', 'not_sent', 'no_move', 'stopped_again', 'home'))
) STRICT;

-- One standstill of a robovac: a time in which it stood at one place, and the engine measured the tag there. A standstill
-- at night has no outing.
--
-- The checks of a standstill, such as three receivers with enough packets, follow from its columns and its levels, so the
-- engine computes them, with the limits of today for an old standstill too. The cell near the stairs where the program
-- pauses again each 14 days follows from the map. Its last time is the newest standstill of the map with the
-- `place_choice_reason` 'reference', because the robovac can stop in the cell beside it.
--
-- The place is the mean of the robovac's own positions during the standstill, on the robovac's map. The engine computes the
-- place in the house, its floor and its room through the line-up of the map. The cell is the square of 0.5m of the map that
-- holds the place, and the two cell columns are computed from the place. The program asks how often and from which heading a
-- cell was measured, and the index on the cell answers it. A standstill with a place, in an outing that a restart did not
-- end, counts one time for its cell.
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
    -- The address of the tag that the receivers heard. NULL: the address is not known.
    tag_identifier_address_id  INTEGER REFERENCES identifier_address (id) ON DELETE RESTRICT,
    -- ---- the span
    -- The start: the robovac stood still from this time. NULL: the robovac never came to a stop.
    start_ms                   INTEGER,
    -- The end: the last position of a still, and the command that ended a pause. A calibration
    -- point from a still takes its length from the two times. A pause that the robovac started too late has an
    -- end and no start. NULL: the end is not known.
    end_ms                     INTEGER,
    -- ---- the place
    -- The robovac's map. In an outing, it is the map of the outing. NULL: the robovac gave no map.
    robovac_map_id             INTEGER,
    -- The x of the place on the map: the mean of the robovac's positions. NULL: the robovac gave no position.
    map_x_m                    REAL,
    -- The y of the place on the map.
    map_y_m                    REAL,
    -- The column of the place's cell in the map's grid of cells of 0.5m. SQLite computes it from `map_x_m`.
    half_metre_cell_x_index    INTEGER GENERATED ALWAYS AS (CAST(map_x_m * 2 AS INTEGER) - (map_x_m * 2 < CAST(map_x_m * 2 AS INTEGER))) VIRTUAL,
    -- The row of the place's cell in that grid. SQLite computes it from `map_y_m`.
    half_metre_cell_y_index    INTEGER GENERATED ALWAYS AS (CAST(map_y_m * 2 AS INTEGER) - (map_y_m * 2 < CAST(map_y_m * 2 AS INTEGER))) VIRTUAL,
    -- The count of positions that the robovac gave during the standstill.
    position_count             INTEGER NOT NULL DEFAULT 0 CONSTRAINT robovac_standstill_position_count_limit CHECK (position_count >= 0),
    -- The largest distance of a position from the mean. NULL: the robovac gave no position.
    position_spread_m          REAL CONSTRAINT robovac_standstill_position_spread_m_limit CHECK (position_spread_m >= 0),
    -- The distance from the first position to the last. NULL: the robovac gave no position.
    position_drift_m           REAL CONSTRAINT robovac_standstill_position_drift_m_limit CHECK (position_drift_m >= 0),
    -- The robovac's heading on the map at the first position, from the x axis to the y axis. NULL: the robovac gave none.
    map_heading_degrees        REAL,
    -- The distance from the place to the dock of that time. NULL: the dock or the place is not known.
    dock_distance_m            REAL CONSTRAINT robovac_standstill_dock_distance_m_limit CHECK (dock_distance_m >= 0),
    -- The fit of the robovac's map to its line-up at the time of the standstill: 'fits' or 'moved'. The check at
    -- the end of the outing can still change the outing's own value, and the scores read the outing's value. A standstill on
    -- the dock has this value alone. NULL: the engine made no check.
    line_up_check              TEXT CONSTRAINT robovac_standstill_line_up_check_words CHECK (line_up_check IN ('fits', 'moved')),
    -- ---- a pause, and a target
    -- Why the program chose the place of a pause. 'probe': no pause was in its cell yet. 'revisit': earlier pauses were in
    -- the cell, and the robovac now has another heading. 'reference': the cell near the stairs, each 14 days. 'survey':
    -- a cell of `robovac_survey_spot`. Such a standstill never becomes a calibration point, so that the scores have places
    -- that the calibration never saw. NULL: no pause.
    place_choice_reason        TEXT CONSTRAINT robovac_standstill_place_choice_reason_words CHECK (place_choice_reason IN ('survey', 'probe', 'revisit', 'reference')),
    -- Why the standstill ended early, or measured nothing:
    --   'skip': a person ended this pause.
    --   'bypass': a person asked for no more pause in this clean.
    --   'off': a person switched the program off.
    --   'addon': the house has no licence for the robovacs, or their import is off.
    --   'line_up_ended': a person took the line-up of the map back.
    --   'owner': a person or another program sent the robovac a command.
    --   'not_paused': the robovac no longer said that it was paused.
    --   'moved': the robovac's place moved during the pause.
    --   'battery': the battery was too low. 'error': the robovac had an error.
    --   'landed_on_return': the pause came while the robovac drove back to its dock.
    --   'late_pause': the robovac stopped too late. 'no_resume': the robovac did not go on after the pause.
    --   'restart': the engine restarted. 'unload': the engine's own stop ended the pause.
    -- NULL: the pause ran to its end.
    early_end_reason           TEXT CONSTRAINT robovac_standstill_early_end_reason_words CHECK (early_end_reason IN ('skip', 'bypass', 'off', 'owner', 'landed_on_return', 'late_pause', 'battery',
                                                                                                                     'error', 'addon', 'moved', 'not_paused', 'restart', 'unload', 'line_up_ended',
                                                                                                                     'no_resume')),
    -- The robovac's status at the start, by Valetudo's word. NULL: not known.
    robovac_status_at_start    TEXT CONSTRAINT robovac_standstill_robovac_status_at_start_words CHECK (robovac_status_at_start IN ('error', 'docked', 'idle', 'returning', 'cleaning',
                                                                                                                                   'paused', 'manual_control', 'moving')),
    -- The robovac's status at the end, by Valetudo's word. NULL: not known.
    robovac_status_at_end      TEXT CONSTRAINT robovac_standstill_robovac_status_at_end_words CHECK (robovac_status_at_end IN ('error', 'docked', 'idle', 'returning', 'cleaning',
                                                                                                                               'paused', 'manual_control', 'moving')),
    -- ---- a standstill on the dock
    -- 1: the alarm that the tag fell off stood at that time. NULL: the standstill is not on the dock.
    tag_fell_off_alarm         INTEGER CHECK (tag_fell_off_alarm IN (0, 1)),
    -- ---- what the engine decided
    -- The tag rules' word. 'proven': the tag was on the robovac. 'left_out': the rules have
    -- evidence against it. NULL: the rules gave no word.
    tag_judgement              TEXT CONSTRAINT robovac_standstill_tag_judgement_words CHECK (tag_judgement IN ('proven', 'left_out')),
    -- What became of the standstill as a calibration point. The engine decides a standstill once:
    --   'added': it gave a point. `calibration_point.robovac_standstill_id` says which points stand now. Where a person
    --     deleted the point, the standstill never gives one again, so the engine never clears this word.
    --   'covered': the slider's rule found the place covered, and the standstill gave no point.
    -- NULL: no decision yet, or a person applied another setting of the slider, and the engine decides again. Why a
    -- standstill cannot become a point now, such as too few receivers, follows from its other columns and its levels, so the
    -- engine computes it.
    calibration_point_decision TEXT CONSTRAINT robovac_standstill_calibration_point_decision_words CHECK (calibration_point_decision IN ('added', 'covered')),
    -- ---- the life of the row
    -- The time at which the engine wrote the row, after the end. It orders the standstills.
    created_ms                 INTEGER NOT NULL,
    -- The parent key of a calibration point's exact link: the point's outing is then its standstill's outing.
    UNIQUE (id, robovac_outing_id),
    -- The parent key of a Wi-Fi report.
    UNIQUE (id, robovac_id),
    FOREIGN KEY (robovac_outing_id, robovac_id) REFERENCES robovac_outing (id, robovac_id) ON DELETE RESTRICT,
    FOREIGN KEY (robovac_outing_id, robovac_map_id) REFERENCES robovac_outing (id, robovac_map_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT,
    CONSTRAINT robovac_standstill_place_complete CHECK ((map_x_m IS NULL) = (map_y_m IS NULL)),
    CONSTRAINT robovac_standstill_place_needs_map CHECK (map_x_m IS NULL OR robovac_map_id IS NOT NULL),
    CONSTRAINT robovac_standstill_times_in_order
        CHECK ((start_ms IS NULL OR created_ms >= start_ms)
               AND (end_ms IS NULL OR (created_ms >= end_ms AND (start_ms IS NULL OR end_ms >= start_ms)))),
    CONSTRAINT robovac_standstill_place_choice_needs_pause CHECK (standstill_type = 'pause' OR place_choice_reason IS NULL),
    CONSTRAINT robovac_standstill_alarm_and_dock CHECK ((standstill_type = 'dock') = (tag_fell_off_alarm IS NOT NULL)),
    CONSTRAINT robovac_standstill_no_outing_only_at_dock CHECK (robovac_outing_id IS NOT NULL OR standstill_type = 'dock')
) STRICT;
-- The standstills of an outing and of a robovac, and the standstills of a cell.
CREATE INDEX robovac_standstill_by_outing ON robovac_standstill (robovac_outing_id, robovac_id);
CREATE INDEX robovac_standstill_by_robovac ON robovac_standstill (robovac_id, created_ms);
CREATE INDEX robovac_standstill_by_cell ON robovac_standstill (robovac_map_id, half_metre_cell_x_index, half_metre_cell_y_index);
-- The standstills of an address, for the delete of the address, which the link refuses.
CREATE INDEX robovac_standstill_by_tag_address ON robovac_standstill (tag_identifier_address_id) WHERE tag_identifier_address_id IS NOT NULL;

-- One measurement of the robovac's own Wi-Fi level, for the map of the Wi-Fi coverage and for other integrations. PadSpan
-- decides nothing from it. A level from a standstill counts ten times as much there as one from a robovac that drives. The
-- engine keeps the newest 2000 levels from standstills and the newest 5000 others.
CREATE TABLE robovac_wifi_report (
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
    -- Whether the robovac had a connection, by Valetudo's word.
    connection_state      TEXT NOT NULL CONSTRAINT robovac_wifi_report_connection_state_words CHECK (connection_state IN ('connected', 'not_connected', 'unknown')),
    -- The level at which the robovac heard the access point. For a standstill, the median of several. NULL: it gave none.
    rssi_dbm              REAL CONSTRAINT robovac_wifi_report_rssi_dbm_limit CHECK (rssi_dbm BETWEEN -127 AND 20),
    -- The address of the access point's radio, in lower case, as Wi-Fi names it. NULL: the robovac gave none.
    access_point_bssid    TEXT CONSTRAINT robovac_wifi_report_access_point_bssid_form CHECK (access_point_bssid GLOB '[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]'),
    -- The frequency band. NULL: the robovac gave none.
    frequency_band        TEXT CONSTRAINT robovac_wifi_report_frequency_band_words CHECK (frequency_band IN ('2.4ghz', '5ghz')),
    PRIMARY KEY (robovac_id, measured_ms),
    FOREIGN KEY (robovac_standstill_id, robovac_id) REFERENCES robovac_standstill (id, robovac_id) ON DELETE RESTRICT,
    FOREIGN KEY (robovac_map_id, robovac_id) REFERENCES robovac_map (id, robovac_id) ON DELETE RESTRICT,
    CONSTRAINT robovac_wifi_report_place_complete CHECK ((map_x_m IS NULL) = (map_y_m IS NULL) AND (map_x_m IS NULL) = (robovac_map_id IS NULL)),
    CONSTRAINT robovac_wifi_report_has_one_place CHECK ((robovac_standstill_id IS NULL) = (map_x_m IS NOT NULL))
) STRICT, WITHOUT ROWID;

-- ------------------------------------------------------- what the engine knows of a floor by the robovacs

-- A square of 0.25m of a floor that a robovac reached, in the house. It is a result: after each new line-up and each undo of
-- one, the engine makes the cells of the floor new, from the maps on it and from the ways of their outings.
CREATE TABLE robovac_reached_cell (
    -- The floor.
    floor_id                   INTEGER NOT NULL REFERENCES floor (id) ON DELETE CASCADE,
    -- The column of the cell in the grid of cells of 0.25m.
    quarter_metre_cell_x_index INTEGER NOT NULL,
    -- The row of the cell in that grid.
    quarter_metre_cell_y_index INTEGER NOT NULL,
    -- The robovac's map from which the cell came. NULL: an outing reached the cell itself.
    seeded_from_robovac_map_id INTEGER REFERENCES robovac_map (id) ON DELETE CASCADE,
    PRIMARY KEY (floor_id, quarter_metre_cell_x_index, quarter_metre_cell_y_index)
) STRICT, WITHOUT ROWID;

-- A cell of 0.5m of a robovac's map that the program keeps for the scores: a standstill there never becomes a calibration
-- point. The spot is on the map, because a new line-up must never bring a measured place into a spot or out of it. Before a
-- standstill becomes a point, the engine tests it against the spots of each map on the floor, through their line-ups. The
-- program adds spots and never removes one. The spot's place is the cell's middle, and its room follows from that place. A
-- spot is a kept choice and no computed result, so a map with spots refuses its delete.
CREATE TABLE robovac_survey_spot (
    -- The map of the spot.
    robovac_map_id          INTEGER NOT NULL REFERENCES robovac_map (id) ON DELETE RESTRICT,
    -- The column of the spot's cell in the map's grid of cells of 0.5m.
    half_metre_cell_x_index INTEGER NOT NULL,
    -- The row of the spot's cell in that grid.
    half_metre_cell_y_index INTEGER NOT NULL,
    PRIMARY KEY (robovac_map_id, half_metre_cell_x_index, half_metre_cell_y_index)
) STRICT, WITHOUT ROWID;

-- What a person answered to a finding of the list `What the robovac found`. The engine finds the list again from the
-- outings, the standstills and the house, and it leaves out each finding with an answer here. A finding is the same one when
-- its type and the things that it names are the same, and its place is at most 1m away. The list's findings about the place
-- of a receiver and about a wrong calibration point are those of the Cleanup card, with their answers in `receiver` and in
-- `calibration_point`.
CREATE TABLE robovac_finding_answer (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- What the engine found:
    --   'receiver_weak': a receiver hears far less than its distance lets expect. 'receiver_weak_side': on one side alone.
    --   'receiver_silent': a receiver hears nothing near its place. 'receiver_few_packets': it hears few of the packets.
    --   'floor_without_room': the robovac drives where no room is. 'floor_past_room': it drives just past a room's edge.
    --   'points_in_other_room': calibration points say another room than the one that is drawn at their place.
    --   'doorway': the robovac goes from one room to the other at one place. 'open_space': it does so along a long line.
    --   'unused_door': the robovac cleans both rooms of a door and never goes through it.
    finding_type     TEXT NOT NULL CONSTRAINT robovac_finding_answer_finding_type_words CHECK (finding_type IN ('receiver_weak', 'receiver_weak_side', 'receiver_silent',
                                                                                                                'receiver_few_packets', 'floor_without_room', 'floor_past_room',
                                                                                                                'points_in_other_room', 'doorway', 'open_space', 'unused_door')),
    -- ---- the things that the finding names
    -- The receiver. NULL: the finding is about none.
    receiver_id      INTEGER REFERENCES receiver (id) ON DELETE CASCADE,
    -- The first room. For calibration points, the room that they say. NULL: the finding names no two rooms.
    room_id          INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The second room. For calibration points, the room that is drawn. Of two rooms with a way between them, it is the one
    -- with the larger `id`. NULL: the finding names no two rooms.
    other_room_id    INTEGER REFERENCES room (id) ON DELETE RESTRICT,
    -- The door that the robovac never uses. NULL: the finding is about none.
    floor_barrier_id INTEGER REFERENCES floor_barrier (id) ON DELETE CASCADE,
    -- The floor of the place. NULL: the finding has no place of its own.
    floor_id         INTEGER REFERENCES floor (id) ON DELETE RESTRICT,
    -- The x of the place in the house. NULL: the finding has no place of its own.
    x_m              REAL,
    -- The y of the place in the house.
    y_m              REAL,
    -- ---- the answer
    -- 'ignore': the finding never comes back. 'later': it comes back after 7 days. The others answer the question about a
    -- way between two rooms: a door that is open or closed there, no wall, two rooms that are one, or a wall. 'merge', two
    -- rooms that are one, joins nothing by itself: the screen sends the person to the join of the two rooms.
    answer           TEXT NOT NULL CONSTRAINT robovac_finding_answer_answer_words CHECK (answer IN ('ignore', 'later', 'door_open', 'door_closed', 'open_space', 'merge', 'wall')),
    -- The time of the answer.
    answered_ms      INTEGER NOT NULL,
    -- The act by which the answer changed the barriers. The undo deletes this row too. NULL: the answer changed nothing, or
    -- a person can no longer take it back.
    undo_act_id      INTEGER UNIQUE REFERENCES undo_act (id) ON DELETE SET NULL,
    CONSTRAINT robovac_finding_answer_names_its_receiver CHECK ((finding_type LIKE 'receiver@_%' ESCAPE '@') = (receiver_id IS NOT NULL)),
    CONSTRAINT robovac_finding_answer_names_its_door CHECK ((finding_type = 'unused_door') = (floor_barrier_id IS NOT NULL)),
    CONSTRAINT robovac_finding_answer_names_its_rooms
        CHECK ((finding_type IN ('points_in_other_room', 'doorway', 'open_space')) = (room_id IS NOT NULL) AND (room_id IS NULL) = (other_room_id IS NULL)),
    CONSTRAINT robovac_finding_answer_names_its_place
        CHECK ((finding_type IN ('floor_without_room', 'floor_past_room', 'doorway')) = (x_m IS NOT NULL)
               AND (x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (floor_id IS NULL)),
    CONSTRAINT robovac_finding_answer_fits_the_question
        CHECK (answer IN ('ignore', 'later') OR finding_type IN ('doorway', 'open_space', 'unused_door'))
) STRICT;

-- ------------------------------------------------------- the room offsets

-- From the standstills, the engine computes for each room how far the solver's answer is from the robovac's place
-- on average, and it moves each later answer in that room by that much. One batch holds the offsets of
-- each room, from each standstill that counted at the batch's time.
--
-- The engine keeps the newest 20 batches. An undo by a person archives each batch, and the engine keeps the
-- batches of the newest 5 undos. An archived batch still stops a new batch from the same standstills.
-- The batch in use is the newest one that is not rolled back and not archived.
--
-- The solver applies the batch in use only while a setting of the house says that the room offsets are on. It applies
-- no offset in a room where the batches made the later answers worse. The engine computes those rooms from the
-- standstills and the batches, at its start and after each clean.
CREATE TABLE robovac_room_offset_batch (
    -- The key of the row. It is the batch's version: the id of a new batch is higher than each id before it,
    -- also after a delete.
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The time at which the engine made the batch.
    created_ms           INTEGER NOT NULL,
    -- The time of the batch's newest standstill. Each later standstill judges the batch.
    newest_standstill_ms INTEGER NOT NULL,
    -- The count of standstills that made the batch.
    standstill_count     INTEGER NOT NULL CONSTRAINT robovac_room_offset_batch_standstill_count_limit CHECK (standstill_count >= 0),
    -- A print of the ids of the standstills that made the batch, and of the line-ups of their maps. Where both are equal,
    -- the engine makes no new batch. The batch names none of them: its rows in `robovac_room_offset` are the result, and
    -- nothing asks which standstills made it.
    standstills_digest   TEXT NOT NULL CONSTRAINT robovac_room_offset_batch_standstills_digest_form CHECK (length(standstills_digest) = 64 AND standstills_digest NOT GLOB '*[^0-9a-f]*'),
    -- 1: a person went back to the batch before this one. Nothing asks when.
    rolled_back          INTEGER NOT NULL DEFAULT 0 CHECK (rolled_back IN (0, 1)),
    -- The time at which an undo by a person archived the batch. NULL: not archived.
    archived_ms          INTEGER
) STRICT;

-- The offset of one room in one batch, or why the room has none.
CREATE TABLE robovac_room_offset (
    -- The batch.
    robovac_room_offset_batch_id INTEGER NOT NULL REFERENCES robovac_room_offset_batch (id) ON DELETE CASCADE,
    -- The room.
    room_id                      INTEGER NOT NULL REFERENCES room (id) ON DELETE CASCADE,
    -- 'waiting': too few standstills, cells or cleans. 'disagree': the cells disagree. 'close': the answer is
    -- close already. 'applied': the solver moves each answer in the room by the two offset columns.
    offset_status                TEXT NOT NULL CONSTRAINT robovac_room_offset_offset_status_words CHECK (offset_status IN ('waiting', 'disagree', 'close', 'applied')),
    -- The x of the offset that the solver adds to each answer in the room. NULL: the status is not 'applied'.
    offset_x_m                   REAL,
    -- The y of that offset.
    offset_y_m                   REAL,
    -- 1: the offset was longer than the limit, and the two offset columns hold the limited one.
    offset_limited               INTEGER NOT NULL DEFAULT 0 CHECK (offset_limited IN (0, 1)),
    -- The length of the offset before its limit. NULL: the status is 'waiting'.
    unlimited_offset_m           REAL CONSTRAINT robovac_room_offset_unlimited_offset_m_limit CHECK (unlimited_offset_m >= 0),
    -- How much the cells of the room disagree about the offset. NULL: the status is 'waiting'.
    cell_disagreement_m          REAL CONSTRAINT robovac_room_offset_cell_disagreement_m_limit CHECK (cell_disagreement_m >= 0),
    -- The median distance between the solver's answer and the robovac's place in the room.
    median_error_m               REAL NOT NULL CONSTRAINT robovac_room_offset_median_error_m_limit CHECK (median_error_m >= 0),
    -- The count of standstills in the room that the offset rests on.
    standstill_count             INTEGER NOT NULL CONSTRAINT robovac_room_offset_standstill_count_limit CHECK (standstill_count >= 1),
    -- The count of cells in the room that have such a standstill.
    cell_count                   INTEGER NOT NULL CONSTRAINT robovac_room_offset_cell_count_limit CHECK (cell_count >= 1),
    -- The count of cleans that gave such a standstill.
    clean_count                  INTEGER NOT NULL CONSTRAINT robovac_room_offset_clean_count_limit CHECK (clean_count >= 1),
    PRIMARY KEY (robovac_room_offset_batch_id, room_id),
    CONSTRAINT robovac_room_offset_offset_and_status
        CHECK ((offset_status = 'applied') = (offset_x_m IS NOT NULL) AND (offset_x_m IS NULL) = (offset_y_m IS NULL)),
    CONSTRAINT robovac_room_offset_unlimited_offset_and_status
        CHECK ((offset_status = 'waiting') = (unlimited_offset_m IS NULL)
               AND (unlimited_offset_m IS NULL) = (cell_disagreement_m IS NULL)),
    CONSTRAINT robovac_room_offset_limit_needs_offset CHECK (offset_limited = 0 OR offset_status = 'applied')
) STRICT, WITHOUT ROWID;

-- ====================================================================== 21. The upgrade from the pre-engine version
-- The pre-engine version of PadSpan HA kept its data in store files of Home Assistant. The upgrade reads them one time and
-- fills this database. These three tables serve that upgrade alone, and a later version of the schema drops them.

-- One row for each store file of the pre-engine version that the upgrade read.
--
-- The upgrade runs one time, in one transaction, into a database with no other row. After a stop halfway the database
-- is empty, and the next start begins again. The upgrade never reads a file again that has a row here.
CREATE TABLE upgrade_store_file (
    -- The name of the store file, such as `padspan_ha.fabric`.
    store_file_name TEXT PRIMARY KEY,
    -- The SHA-256 hash of the file's bytes, as 64 hexadecimal digits.
    sha256          TEXT NOT NULL CONSTRAINT upgrade_store_file_sha256_form CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    -- 'whole': each record of the file has its rows. 'with_omissions': the upgrade left out or changed some records,
    -- which are rows of `upgrade_omission`. 'unreadable': nothing could read the file, and it made no row.
    result          TEXT NOT NULL CONSTRAINT upgrade_store_file_result_words CHECK (result IN ('whole', 'with_omissions', 'unreadable')),
    -- The time at which the upgrade read the file.
    read_ms         INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

-- A record that the upgrade left out, changed or could not place. These rows are the report of the upgrade, and a screen
-- shows them.
CREATE TABLE upgrade_omission (
    -- The store file that held the record.
    store_file_name TEXT NOT NULL REFERENCES upgrade_store_file (store_file_name) ON DELETE CASCADE,
    -- The number of the omission in its file, from 0.
    omission_number INTEGER NOT NULL CONSTRAINT upgrade_omission_omission_number_limit CHECK (omission_number >= 0),
    -- The kind of record, by the engine's word, such as 'room_outline'.
    record_type     TEXT NOT NULL CONSTRAINT upgrade_omission_record_type_limit CHECK (length(record_type) BETWEEN 1 AND 60),
    -- The key that the record had in the store file. NULL: it had none.
    pre_engine_key  TEXT,
    -- What the upgrade did with the record and why, as a sentence for a person.
    reason          TEXT NOT NULL CONSTRAINT upgrade_omission_reason_limit CHECK (length(reason) BETWEEN 1 AND 500),
    PRIMARY KEY (store_file_name, omission_number)
) STRICT, WITHOUT ROWID;

-- The row that a thing of the pre-engine version became. The bridge needs it one time after the upgrade: it gives each
-- entity of a device or a subzone its new unique id in Home Assistant, and it keeps the address and the sign-in data of a
-- robovac under the new `id`. When the bridge says that it did so, the engine deletes each row.
CREATE TABLE upgrade_key (
    -- The table that holds the new row, by its name in this schema.
    table_name     TEXT NOT NULL,
    -- The key that the thing had in the pre-engine version, such as a device's key.
    pre_engine_key TEXT NOT NULL,
    -- The `id` of the new row. It is no foreign key, because it names a row of several tables.
    table_row_id   INTEGER NOT NULL,
    PRIMARY KEY (table_name, pre_engine_key)
) STRICT, WITHOUT ROWID;
