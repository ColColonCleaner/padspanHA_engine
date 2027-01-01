-- The file of one capture, form version 1. This script creates the tables of a new file.
--
-- A capture is a recording of the signals and of the solver's answers that a person started, for a later replay with another
-- solver or with another configuration. Each capture is one SQLite file beside the database `padspan.db`. The engine creates
-- the file at the start, adds rows while the capture runs, and never changes it after the end. A person can save the file,
-- and a replay reads it alone. So nothing that happens to the house later changes a capture: no delete, no merge, no
-- retention of the history and no restore. The file holds the version of its form. A replay of an older form works on a
-- migrated copy.
--
-- No row of the database names a capture. The engine reads the row of `capture` from each file at its start, and a screen
-- lists them. It deletes a file when a person deletes the capture, or some days after its end, because a capture shows where
-- people were. The configuration key 'capture_retention_days' holds the number of days.
--
-- The rules for names, units, times and comments are the ones at the top of `schema.sql`, with three differences:
--   - Here, a room, a floor, a scanner and a device have the `id` that they had in the house, and no foreign key, because
--     the house is not in this file. `capture.solver_input` holds the house as it was, with the names.
--   - No table has the four columns of who and when. Only the engine creates rows, and each row has its own time.
--   - Three columns hold a JSON text, because the version of the solver that wrote it defines its form, and a replay reads
--     it whole: `capture.solver_input`, `capture_device.solver_state` and `capture_input_change.changed_solver_input`.

-- The capture: one row, which the engine creates first.
CREATE TABLE capture (
    -- The key. The file has one capture.
    capture_number       INTEGER PRIMARY KEY CONSTRAINT capture_capture_number_limit CHECK (capture_number BETWEEN 1 AND 1),
    -- The name that a person gave the capture. NULL: none.
    name                 TEXT CONSTRAINT capture_name_limit CHECK (length(name) >= 1),
    -- ---- the span
    -- The time of the start.
    start_ms             INTEGER NOT NULL,
    -- The time of the end. NULL: the capture runs, or the engine stopped with no end. At its next start, the engine ends
    -- such a capture with the time of its newest row. At most one capture runs.
    end_ms               INTEGER,
    -- Why the capture ended. 'user': a person ended it. 'planned_end': its planned time was over. 'size_limit': the file
    -- reached the largest size that the engine allows. 'engine_stop': the engine's own stop ended it. 'engine_restart': the
    -- engine stopped with no end, and it ended the capture at its next start. NULL: the capture runs.
    end_reason           TEXT CONSTRAINT capture_end_reason_words CHECK (end_reason IN ('user', 'planned_end', 'size_limit', 'engine_restart', 'engine_stop')),
    -- ---- what a replay needs
    -- Which devices the capture holds. 'picked': the ones that a person picked for it. 'known': each known device.
    device_selection     TEXT NOT NULL CONSTRAINT capture_device_selection_words CHECK (device_selection IN ('picked', 'known')),
    -- The engine's version.
    engine_version       TEXT NOT NULL CONSTRAINT capture_engine_version_limit CHECK (length(engine_version) >= 1),
    -- The version of the form of `solver_input`, by the solver's own count.
    solver_input_version INTEGER NOT NULL,
    -- Each input of the solver at the start, except the signals: each configuration key that it reads, the time between two
    -- solves, the count of solves that a change of room needs, the calibration points, and the house as the solver sees it.
    -- The house has each scanner with its name, its place, its room and its signal offsets, each room and each floor with
    -- its name, its bottom and its top, the floor components, and the lines of the scanners. The calibration points are
    -- whole where the person asked for them at the start. Otherwise, the value has a hash of them, so that a replay says
    -- when the points of the house changed since then. The form belongs to the version of the solver.
    solver_input         TEXT NOT NULL CHECK (json_valid(solver_input)),
    -- A capture that ended says why, and a running one has no reason.
    CONSTRAINT capture_end_has_reason CHECK ((end_ms IS NULL) = (end_reason IS NULL)),
    -- No capture ends before its start.
    CONSTRAINT capture_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;

-- A device as the capture recorded it.
CREATE TABLE capture_device (
    -- The `id` of the device in the house at that time. It is not a foreign key.
    device_id    INTEGER PRIMARY KEY,
    -- The name of the device at the start of the capture, as a person or the device itself gave it. It is never the name of
    -- a guest, because a capture can exist longer than the stay. NULL: it had none.
    device_name  TEXT CONSTRAINT capture_device_device_name_limit CHECK (length(device_name) >= 1),
    -- The solver's internal state for the device after its first solve in the capture, which a replay starts from. NULL: the
    -- capture has no solve for the device.
    solver_state TEXT CHECK (solver_state IS NULL OR json_valid(solver_state))
) STRICT;

-- An address that was a device's address in the capture, by a proof or by a guess. The solver uses the strongest signal
-- among the addresses that a device has during a solve, so a replay needs each one with its time.
CREATE TABLE capture_device_address (
    -- The key of the row.
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device.
    device_id                INTEGER NOT NULL REFERENCES capture_device (device_id) ON DELETE RESTRICT,
    -- The Bluetooth address, or the ESPresense id of a device with no address.
    address_or_espresense_id TEXT NOT NULL CONSTRAINT capture_device_address_address_or_espresense_id_limit CHECK (length(address_or_espresense_id) >= 1),
    -- The time from which it was the device's address in the capture.
    start_ms                 INTEGER NOT NULL,
    -- The time until which it was the device's address. NULL: until the end of the capture.
    end_ms                   INTEGER,
    -- A device can have an address again after another one.
    UNIQUE (device_id, address_or_espresense_id, start_ms),
    -- No span ends before its start.
    CONSTRAINT capture_device_address_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;

-- One signal strength that one scanner measured for an address of a device. The engine creates a row for each report, and
-- not one every 10s as in the history, because a replay runs each step of the solver again.
CREATE TABLE capture_signal_strength (
    -- The address that the scanner heard.
    capture_device_address_id INTEGER NOT NULL REFERENCES capture_device_address (id) ON DELETE RESTRICT,
    -- The time of the report.
    reported_ms               INTEGER NOT NULL,
    -- The `id` of the scanner in the house at that time. It is not a foreign key. `capture.solver_input` has the scanner.
    scanner_id                INTEGER NOT NULL,
    -- The signal strength as the scanner measured it, with no offset. A signal strength of 0 or of -127dBm means no signal,
    -- and the engine creates no row for it.
    rssi_dbm                  REAL NOT NULL CONSTRAINT capture_signal_strength_rssi_dbm_limit CHECK (rssi_dbm > -127 AND rssi_dbm <= 20 AND rssi_dbm <> 0),
    -- Only from ESPresense: the distance that the node computed. NULL: the scanner gave no distance.
    espresense_distance_m     REAL CONSTRAINT capture_signal_strength_espresense_distance_m_limit CHECK (espresense_distance_m >= 0),
    -- The signal strengths of an address, in the order of time.
    PRIMARY KEY (capture_device_address_id, reported_ms, scanner_id)
) STRICT, WITHOUT ROWID;

-- The solver's answer for a device at one solve. Each solve has a row for each device that the engine heard, even with no
-- new signal strength, because a replay solves at the same times. For a stationary beacon, the row also has the
-- solver's answer and not the place that a person gave.
CREATE TABLE capture_device_location (
    -- The device.
    device_id                INTEGER NOT NULL REFERENCES capture_device (device_id) ON DELETE RESTRICT,
    -- The time of the solve.
    solved_ms                INTEGER NOT NULL,
    -- The `id` of the floor in the house at that time. It is not a foreign key. NULL: the solver gave no floor.
    floor_id                 INTEGER,
    -- The `id` of the room in the house at that time. It is not a foreign key. NULL: the solver gave no room.
    room_id                  INTEGER,
    -- The x of the place in the house. NULL in the x, the y and the z: the solver gave no place.
    x_m                      REAL,
    -- The y of the place in the house.
    y_m                      REAL,
    -- The z of the place in the house.
    z_m                      REAL,
    -- The solver's confidence in the room. NULL: the solver gave no room.
    room_confidence_fraction REAL CONSTRAINT capture_device_location_room_confidence_fraction_limit CHECK (room_confidence_fraction BETWEEN 0 AND 1),
    -- The radius of the smallest sphere around the place that holds the device with a stated confidence. NULL: the solver
    -- gave no place.
    confidence_radius_m      REAL CONSTRAINT capture_device_location_confidence_radius_m_limit CHECK (confidence_radius_m >= 0),
    -- The locations of a device, in the order of time.
    PRIMARY KEY (device_id, solved_ms),
    -- A place has all three numbers, or the solver gave none.
    CONSTRAINT capture_device_location_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL))
) STRICT, WITHOUT ROWID;

-- A change to the solver's inputs during the capture, such as a configuration key or the place of a scanner. A replay
-- applies it at its time. One row holds each part that changed at that time.
CREATE TABLE capture_input_change (
    -- The time of the change.
    changed_ms           INTEGER PRIMARY KEY,
    -- The parts of `capture.solver_input` that changed, each with its whole new value, in the same form.
    changed_solver_input TEXT NOT NULL CHECK (json_valid(changed_solver_input))
) STRICT;

-- A statement by a person during the capture: this device, or each device of the capture, was in this room during this span,
-- at this place if the person gave one. A new statement ends each span that is open. A replay scores the solver's answers
-- against the spans.
CREATE TABLE capture_statement (
    -- The key of the row.
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The device that the statement is for. A statement for several devices is a row for each one. NULL: each device of the
    -- capture.
    device_id        INTEGER REFERENCES capture_device (device_id) ON DELETE RESTRICT,
    -- The time from which the statement holds.
    start_ms         INTEGER NOT NULL,
    -- The time at which the person ended the statement or created another one. NULL: the statement holds until the end of
    -- the capture.
    end_ms           INTEGER,
    -- The `id` of the room in the house at that time. It is not a foreign key.
    room_id          INTEGER NOT NULL,
    -- The x of the place in the house that the person gave. NULL in the x, the y and the z: the person gave only a room.
    x_m              REAL,
    -- The y of that place.
    y_m              REAL,
    -- The z of that place.
    z_m              REAL,
    -- 1: the person gave no height, and the engine took the one that the house has for a carried device.
    z_is_provisional INTEGER NOT NULL DEFAULT 0 CHECK (z_is_provisional IN (0, 1)),
    -- A place has all three numbers, or the person gave only a room.
    CONSTRAINT capture_statement_place_complete CHECK ((x_m IS NULL) = (y_m IS NULL) AND (x_m IS NULL) = (z_m IS NULL)),
    -- A mark for a usual height needs the z that the engine computed from it.
    CONSTRAINT capture_statement_provisional_needs_z CHECK (z_is_provisional = 0 OR z_m IS NOT NULL),
    -- No statement ends before its start.
    CONSTRAINT capture_statement_ends_after_its_start CHECK (end_ms IS NULL OR end_ms >= start_ms)
) STRICT;
-- The statements in the order of time.
CREATE INDEX capture_statement_by_start ON capture_statement (start_ms);
