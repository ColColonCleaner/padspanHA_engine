# PadSpan parity list

This folder holds the parity list of the conversion that `CONVERSION_PLAN.md` describes. One row is one feature of the legacy build that a person can see or use. The legacy build is this repository at the starting commit, `9c6fc55a6`. The conversion gives each row whose status is `works`, and it treats each other row by its decision.

Each area has one file with its rows in full, such as `calibration.json`. This file is the index of those files. A script writes all of them from the owner's working notes, which also hold each row's evidence. The evidence stays there, because part of it comes from a private installation. So nobody changes these files by hand.

**When a row is wrong.** A row can be wrong, a feature can be missing, and a reader can leave an open note. For each one, open an issue in this repository that names the row's ID. The owner changes the row and writes the files again.

**How to read a row.** A row describes the legacy build, in the legacy build's words. So a detail can speak of a poll where the conversion has a stream. A detail's number is its place in the row's list, and the first detail is number 1.

## The fields of a row

| Field | Holds |
|---|---|
| `id` | `P0001` and up. An ID stays for the life of its feature |
| `feature` | What a person does or sees, in the screen's own words |
| `status` | `works`, `broken` or `unknown`, by the rule below |
| `phase` | A first sort of the row by its kind: 1 for stored data and its import, 2 for a capability with no screen, 3 for a feature on Home Assistant objects, 4 for a feature with a screen. The plan's `tools/parity/map.json` gives the side that carries a row, and the side decides the plan's phase |
| `manual` | The sections of the manual in `docs/manual/` that describe it |
| `files` | The files at the starting commit that carry it |
| `commands`, `settings`, `stores`, `entities`, `services` | The websocket commands, the settings keys, the stored keys, the entities and the actions that it uses, each by name |
| `details` | The finer behaviours of the feature. They are the build's checklist: a view is done when each detail of each of its rows is done. A detail in the first person is a reader's note on a thing that the reader did not check |
| `preparation_change` | What the preparation changed in this feature, against upstream's release v0.38.364. Some rows say `the fork` for the preparation |
| `decision` | The owner's decision, for a row that is not `works`, and for a `works` row that a design decision of the plan changes |

## The status rule

- `works`: a test runs the feature's own code, or a reader read its whole path from the screen's control to the code that does the work. A paid key is no obstacle. A device or an outside service can be a fake in the test.
- `broken`: a file in the repository shows the fault, such as a command with no caller in the panel, or a control with no handler. A second check in the code confirmed each `broken` row.
- `unknown`: no test runs the code and nobody read the whole path, or only a real device or a live installation can show it.

## The index

## atlas

The rows are in `atlas.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0001 | Stored Atlas choices: the devices hidden from the map, the type overrides, the look of the map, the look presets and the Whole house presets | `works` | 1 | 6 |  |
| P0002 | Stored power teams: each team's name, its power source, its bulbs, its colour-only lights and its options, with the colour kept for the day and the day's sleep and wake marks | `works` | 1 | 4 |  |
| P0003 | Stored WLED looks, WLED teams and WLED backups: the look that PadSpan remembers for each WLED device, the teams of WLED devices, and the copies of each device's cfg.json and presets.json | `works` | 1 | 4 |  |
| P0004 | Stored robot vacuum data, one set for each of up to five robots: the link to its floor, its map, its Valetudo address, its tag, its presets, its runs and its Wi-Fi readings, with the login kept apart | `works` | 1 | 7 |  |
| P0005 | Stored Beacon improvement program data: the readings of each clean in monthly files, a manifest, the room corrections, and one signal file for each of the last 40 cleans | `works` | 1 | 7 |  |
| P0006 | Stored Vacation Mode data: the routine learned for the trip, the earlier routine, the trip's periods, who turned it off last, and a log of what it switched | `works` | 1 | 4 |  |
| P0007 | Stored emergency lighting test: a running test and the lights that were on before it survive a restart | `works` | 1 | 3 |  |
| P0008 | Stored energy samples: the house's standby power while everyone is out, kept as timed samples | `works` | 1 | 2 |  |
| P0009 | The Atlas page in Home Assistant's sidebar: the device map alone on one page, with a header, Refresh and Show HA, on by default | `works` | 4 | 13 |  |
| P0010 | The house drawn as a tilted stack of floors: each floor a plate with its rooms, room names, a floor badge, ghost floors, and a legend | `works` | 4 | 10 |  |
| P0011 | With 2D Map Mode on, the Atlas builder's map in Mapping draws from straight above, one floor at a time; the sidebar Atlas stays tilted | `works` | 4 | 3 |  |
| P0012 | Each device on the map as a marker of its kind: lights, fans, locks, motion, temperature, humidity, air-quality and leak sensors, doors, windows, Wi-Fi access points and WLED, each with a stable device code | `works` | 4 | 9 |  |
| P0013 | A sensor's reading on the map: a temperature marker tinted by its reading, humidity as a percentage, air quality as rising bars, and temperature, humidity and air chips under a room's name | `works` | 4 | 4 |  |
| P0014 | Motion on the map: a short flash, then a fade the longer the sensor has been quiet, with one merged marker for a motion and an occupancy sensor of the same device | `works` | 4 | 5 |  |
| P0015 | A motion sensor's Activity card: a tap on a motion sensor shows its activity of the last 7 days as a calendar | `works` | 4 | 3 |  |
| P0016 | A tap switches a light or a fan, a hold selects it or opens its card, and a drag on a light dims it | `works` | 4 | 8 |  |
| P0017 | A light's control card: brightness, colour temperature, colour and effects, with Details to Home Assistant's own dialog; a fan has its own card | `works` | 4 | 6 |  |
| P0018 | A lock on the map shows its state, a tap or a hold opens its card with Lock or Unlock, and Unlock asks first | `works` | 4 | 5 |  |
| P0019 | A door or a window on a wall shows open or shut from its sensor, as a gap in the wall and a door leaf that swings | `works` | 4 | 6 |  |
| P0020 | A door's card: whether the door is open or closed, Open or Close for a cover, Trigger for a switch, a button or a script, and the door's lock | `works` | 4 | 4 |  |
| P0021 | Devices, Door Openers tab: tick each cover, switch, button or script that opens a door, a window, a gate or a garage | `works` | 4 | 3 |  |
| P0022 | Build an Opener, Lock, or Light from Relays: a card that makes a Home Assistant cover, lock or light from plain relays, and Remove takes it away again | `works` | 3 | 7 |  |
| P0023 | A room's sheet: tap the room's name for every device in it, All lights on and off, its fans, who is in the room, and a button for each of the room's scenes and scripts | `works` | 4 | 7 |  |
| P0024 | A floor's sheet: tap a floor's badge for every device on that floor, with All lights on and off | `works` | 4 | 2 |  |
| P0025 | Devices on top of each other: hover, or hold a touch, and a box at the top left names everything stacked there | `works` | 4 | 2 |  |
| P0026 | Find active: one button scrolls the map to the first device that is doing something now, a tripped sensor first, then a lit light | `works` | 4 | 2 |  |
| P0027 | Zoom and move the map: a pinch or Ctrl with the wheel zooms, a drag moves, 100% shows the whole house, and Save view and Reset view keep or drop the floor spacing, L/R and zoom | `works` | 4 | 5 |  |
| P0028 | Floor focus: floor chips or a slider pick one floor, the other floors fade or go, and a dot on a chip says that something on that floor is active | `works` | 4 | 3 |  |
| P0029 | Filter chips for each kind of device, with counts, and a list of hidden devices with Show hidden | `works` | 4 | 4 |  |
| P0030 | The Light Index under the map: a table of every device with its code, room, state and health, which sorts on a click and switches a light on a row tap | `works` | 4 | 6 |  |
| P0031 | The new layout: a slim rail down the left with drawers for floors and device types, presets, zoom and view, and Live Aboard, and a button that hides the rail (PadSpan Pro) | `works` | 4 | 4 |  |
| P0032 | Show on this screen: a list behind the map's three dots where each screen ticks what its own map shows | `works` | 4 | 5 |  |
| P0033 | The map stays live with no flicker: each 5 s poll patches the drawing in place, and a held press, a drag or an open sheet is never cut short | `works` | 4 | 7 |  |
| P0034 | People, tags and receivers on the flat Atlas, with furniture and door footprints from Live Aboard under the rooms | `works` | 4 | 6 |  |
| P0035 | Live Aboard from the Atlas: one button changes the flat map into the 3D house, and the flat map comes back when the screen cannot draw 3D | `works` | 4 | 4 |  |
| P0036 | The map alone: a full screen button, bars that step aside once the map is zoomed in past the whole house, and a double tap on a room that zooms to it | `works` | 4 | 4 |  |
| P0037 | On a house with no key, the Atlas page shows the card that offers the 90-day free trial, which a person can hide | `works` | 4 | 4 |  |
| P0038 | Place this room's devices in one tap: the Atlas spreads a room's unplaced devices inside the room | `works` | 4 | 4 |  |
| P0039 | The same Zigbee device twice in Home Assistant: the Atlas hides the duplicate copy, tells an administrator once, and Use the Zigbee2MQTT one moves PadSpan's uses to that copy | `works` | 4 | 5 |  |
| P0040 | Showcase: 20 themes for the whole map, which change the colour, the room edges, the glow and the light pools together | `works` | 4 | 5 |  |
| P0041 | The West Coast Forest theme: a forest of trees, ferns, logs and rocks behind the flat map, cut out round the house | `works` | 4 | 4 |  |
| P0042 | Automorph: a soft glow drawn on the map from each fixture out into its room, in a choice of styles, with sliders for its reach, its edge and its strength | `works` | 4 | 8 |  |
| P0043 | Fit room: a light's drawn size is capped so that it fits its room | `works` | 4 | 3 |  |
| P0044 | Light spread: each lit light draws a pool of light on the floor that spills up to the walls, with contour lines | `works` | 4 | 3 |  |
| P0045 | Scene: the map previews the colours of a lighting scene on the placed lights, with Apply | `works` | 4 | 3 |  |
| P0046 | Ripple: a tap on the map sends a wave out through the placed lights | `works` | 4 | 3 |  |
| P0047 | Hide untouched: the Atlas builder hides each device that nobody has placed or changed, with a count | `works` | 4 | 4 |  |
| P0048 | Look presets: save a whole look under a name in the Atlas builder, and Apply brings it back, on the sidebar Atlas too | `works` | 4 | 4 |  |
| P0049 | Whole house presets: Set keeps every light's and fan's state under a name, Apply puts the whole house back that way after asking, and Delete removes the preset | `works` | 4 | 7 |  |
| P0050 | The scene row under the map and in Live Aboard: a tile for each Home Assistant scene that sets a placed light and for each one-floor Whole house preset, which a tap runs | `works` | 4 | 9 |  |
| P0051 | Vacation Mode on the Atlas: the first entry of the Whole house presets turns it on, a banner in the middle of the map shows that it runs, with an Energy saving slider, and turning it off asks first | `works` | 4 | 6 |  |
| P0052 | Vacation Mode's Options box: Only after dark, Ends, Pause while someone is home, Bedtime, Longest on, the most lights on at once, the evening lights, the routine's source, and a preview of the next 24 hours | `works` | 4 | 7 |  |
| P0053 | Vacation Mode itself: it learns each light's routine from Home Assistant's history, then switches lights and fans every 5 minutes to match, with some randomness, until someone turns it off | `works` | 3 | 7 |  |
| P0054 | Outdoor weather: faint rain or snow falls around the house on the Atlas, never over a room, from a rain sensor, the weather entity and a warnings sensor | `works` | 4 | 10 |  |
| P0055 | The Heatmap chip: tap it to colour each room by its temperature, its humidity or its CO2, then off | `works` | 4 | 6 |  |
| P0056 | Energy on the Atlas: a chip by the name of each room with metering, the watts by a device's marker, and an energy part in the room's sheet | `works` | 4 | 7 |  |
| P0057 | The Energy screen: the house's power now, standby while everyone is out, the watts in empty rooms, today's kWh by room and device with cost, and the devices that are always on | `works` | 4 | 6 |  |
| P0058 | Audio in a room's sheet: a row for each of the room's players with its state, Mute, the volume and an off button, and what plays with play, pause, previous, next and stop | `works` | 4 | 10 |  |
| P0059 | A small round speaker badge beside a room's name while one of its players plays, struck through while the room's first player is muted | `works` | 4 | 5 |  |
| P0060 | Audio: Source, Mode and Sound pickers for a player, with long lists in groups and a filter | `works` | 4 | 5 |  |
| P0061 | Audio: Share, which ticks the rooms that play what this room plays, each with its own volume, and Leave group | `works` | 4 | 3 |  |
| P0062 | Audio: Play, on a Music Assistant player: Bring the music here, a search box, Recently played and Liked | `works` | 4 | 5 |  |
| P0063 | Room off and Any audio in house off: one button turns off a room's lights and players, and one turns off every playing player in the house after asking | `works` | 4 | 3 |  |
| P0064 | Match rooms: a card where an administrator gives each audio player its room, with Sources, a Volume limit and Include other Home Assistant players | `works` | 4 | 10 |  |
| P0065 | Shades in a room's sheet: a row for each blind and shade with how far open it is, Open, Stop and Close, and All shades under two or more | `works` | 4 | 3 |  |
| P0066 | Thermostats in a room's sheet: each thermostat's mode and its setpoint with minus and plus, or Heat to and Cool to for one that holds a range, under a line with the room's temperature and humidity | `works` | 4 | 4 |  |
| P0067 | Settings, Atlas, Power teams: add a team, name it, pick Power from and Its bulbs, and Save; an administrator changes or removes a team | `works` | 4 | 7 |  |
| P0068 | A power team on the map is one thing: a tap switches the team, a drag dims it, and a hold opens its card with a status line, Follow the day, Sleep, Cut power and Power on, and each bulb with Try again | `works` | 4 | 8 |  |
| P0069 | A power team's card, for an administrator: the wake-up with a time for each day, the bedtime, the night light, when the day's light starts and ends, and Advanced: the day's curve | `works` | 4 | 7 |  |
| P0070 | Power teams without the add-on: the settings card shows each team as it is, locked, and offers the Advanced smart lighting add-on | `works` | 4 | 4 |  |
| P0071 | A WLED light's card has Controls and Advanced: Controls is the light's card with a link to the device's address, and Advanced opens a workbench in tabs | `works` | 4 | 8 |  |
| P0072 | WLED workbench, Layout tab: the device's segments as a strip or a matrix, with edges to drag, a live view of the LED colours, and Identify for one segment on the hardware | `works` | 4 | 4 |  |
| P0073 | WLED workbench, Effect tab: pick an effect and a palette from the device's catalogue, with a search and filters | `works` | 4 | 2 |  |
| P0074 | WLED workbench, Presets & playlists tab: the device's presets with a search, apply for anyone, and save, rename, update, delete and the playlist editor for an administrator | `works` | 4 | 5 |  |
| P0075 | WLED workbench, LEDs tab: the LED outputs and the power limit with checks before a save, a 2D matrix editor with a preview, and a colour-order wizard | `works` | 4 | 5 |  |
| P0076 | WLED workbench, Sync & team tab: the device's WLED sync groups, live and saved for the next boot, the nodes that it sees, teams of a leader and followers, and Who gives this light its instructions | `works` | 4 | 6 |  |
| P0077 | WLED workbench, Exact look tab: Remember this look, Remember team look, the look in words and swatches, the last result, a warning when the LED setup changed, and a history of looks | `works` | 4 | 6 |  |
| P0078 | A WLED light that PadSpan runs comes on from the Atlas with its remembered look: each tap, drag, room switch and preset goes to PadSpan's exact on and off | `works` | 3 | 6 |  |
| P0079 | WLED workbench, Settings tab: the rest of WLED's settings in plain words, by section, with a mark on each one that needs a restart, and Restart device | `works` | 4 | 4 |  |
| P0080 | WLED workbench, Backup tab: PadSpan's copies of the device's cfg.json and presets.json, with Back up now, download, Restore presets and Restore all settings | `works` | 4 | 4 |  |
| P0081 | WLED workbench, Info tab: the device's own facts | `works` | 4 | 1 |  |
| P0082 | The browser never talks to a WLED device: PadSpan's backend finds the device's address from Home Assistant's WLED entry, passes only allowed reads and writes, and keeps persisting writes for an administrator | `works` | 2 | 6 |  |
| P0083 | Test emergency lighting: a round red button at the top right of the map; a tap on its centre turns every emergency light on, a second tap ends the test, the ring lists the lights, and Force off asks for a second tap | `works` | 4 | 9 |  |
| P0084 | The house alarm inside the emergency button: the centre becomes the alarm's shield, and the centre and the ring open one card with the alarm on top and the emergency lights below | `works` | 4 | 3 |  |
| P0085 | Tell a person, as a sheet on the Atlas: a tap on a person opens a card with Tell, and the sheet takes the message | `works` | 4 | 3 |  |
| P0086 | Announce in a room, as a sheet on the Atlas: a room's sheet has Announce, and the sheet takes the message for that room's speaker | `works` | 4 | 4 |  |
| P0087 | The visitors list in the Atlas's lower left corner: each guest tag that is in the house now, with its room | `works` | 4 | 4 |  |
| P0088 | Lights follow people, seen from the Atlas: lights that the rule switches go through the same team and WLED paths as a tap on the map | `works` | 3 | 3 |  |
| P0089 | Wall mode, /padspan-lights?kiosk=1: the Atlas page becomes a wall, with no header, the map card over the whole screen, and the rail, the legends and the names sized for the screen | `works` | 4 | 9 |  |
| P0090 | On a wall, the controls over the map fade 30 seconds after the last touch and come back with the next, and the first touch on a faded control only wakes it | `works` | 4 | 4 |  |
| P0091 | A wall keeps its screen awake while the page is open, where Home Assistant is reached over HTTPS or on the screen's own localhost | `unknown` | 4 | 2 | Carried as the legacy code has it, with no promise that it works. |
| P0092 | A wall opens the house a little closer than the whole house, keeps a zoom or a move that a person makes on that screen, and Edgecut cuts the left and right too | `works` | 4 | 7 |  |
| P0093 | Puzzle pieces on a wall: each floor is drawn as a piece the shape of its rooms, slanted and sized on its own, and the pieces fit together to fill the screen | `works` | 4 | 5 |  |
| P0094 | Settings, Atlas, Wall screens: Size from the screen or Size for my room, presets for usual screens, Text size, a preview of a 4K screen to scale, and a link for one screen with its own size | `works` | 4 | 6 |  |
| P0095 | Dim at night: a wall is darker between sunset and sunrise (PadSpan Pro) | `works` | 4 | 3 |  |
| P0096 | Protect against burn-in: a wall's picture moves a couple of pixels every few minutes (PadSpan Pro) | `works` | 4 | 2 |  |
| P0097 | Show each floor: a wall that nobody touches shows the next floor every 15 seconds to 5 minutes (PadSpan Pro, off until set) | `works` | 4 | 2 |  |
| P0098 | On Fully Kiosk tablets: night dimming turns the screen's own brightness down, and motion in front of a sleeping screen wakes it (PadSpan Pro, off until set) | `unknown` | 4 | 3 | Carried as the legacy code has it, with no promise that it works. |
| P0099 | Portrait walls: a link with wall_rotate=90 or 270 turns the picture for a screen that hangs on its side | `works` | 4 | 3 |  |
| P0100 | After an update, a wall screen reloads itself once, so it never runs old code; any other browser gets a bar with Reload | `works` | 4 | 6 |  |
| P0101 | The Overview as a wall, /padspan-ha?kiosk=1: the map fills the screen with People in building and the counts in a column beside it, and the buttons fade as on the Atlas's wall | `works` | 4 | 7 |  |
| P0102 | Each open PadSpan page is a screen with its own identity: an ID and a name kept in its browser, which the Open screens card lists, reloads, renames and sends a test announcement | `works` | 4 | 6 |  |
| P0103 | Optimize for scale: with several screens open, each asks only for what it draws, screens that ask close together share one build, and a hidden page asks for nothing | `works` | 2 | 5 | Carried by the stream for every home, with no switch (decision D2 in CONVERSION_PLAN.md). |
| P0104 | Show the Atlas as Overview: the main panel's Overview is the Atlas, and /padspan-lights?kiosk=1 is its wall (PadSpan Pro) | `works` | 4 | 3 |  |
| P0105 | A round robovac button in the map's lower right corner on every screen, which opens the robovac's full card for an administrator | `works` | 4 | 7 |  |
| P0106 | The robovac's small card on the Atlas, above the button: what the robovac is doing, its battery, its clean progress, and what it can clean | `works` | 4 | 7 |  |
| P0107 | Cleaning mode chips on both robovac cards: Vacuum, Mop, Vacuum + mop, and where the robovac has them Vacuum, then mop and Both at once | `works` | 4 | 4 |  |
| P0108 | Start a clean from the Atlas: Full house after a question, a tap on each room and Go, or a preset; Pause and Dock while it cleans; anyone at the screen can use them | `works` | 4 | 9 |  |
| P0109 | Clean progress: the card's status line, a badge beside the robovac's icon on the map and its name in 3D say how far the clean has got, in percent | `works` | 4 | 4 |  |
| P0110 | The robovac drawn on the Atlas under its name while its live position is on: a tap shows its small card and a press and hold opens its full card | `works` | 4 | 5 |  |
| P0111 | The robovac's full card: what the robovac is doing and its battery, Start, Pause and Dock, Open in Home Assistant, its cleaning presets under Clean, its map, its own settings, then Setup and results | `works` | 4 | 8 |  |
| P0112 | New cleans start as: a standing choice on the robovac's card for every clean that PadSpan starts: Vacuum, Mop, Vacuum + mop or Last used | `works` | 4 | 4 |  |
| P0113 | Cleaning presets on the robovac's card: an administrator gives a preset a name and its rooms, Save presets keeps them, and Delete takes one away | `works` | 4 | 6 |  |
| P0114 | A robovac that cleans rooms through Home Assistant's own room cleaning: its presets are the house's rooms that are also areas, and the card ties the robovac's rooms to those areas after a confirm | `works` | 4 | 5 |  |
| P0115 | How PadSpan reaches the robovac, and What works with this robovac: pick a robovac from Home Assistant or give a Valetudo address, and read a tick, an arrow or a cross for each feature | `works` | 4 | 8 |  |
| P0116 | The robovac's map on its card: Robovac, House or Both, read again every 10 seconds while the card is open | `works` | 4 | 4 |  |
| P0117 | The robovac's own settings on its card: every setting that its Home Assistant integration has, grouped by topic, each with a control that works | `works` | 4 | 5 |  |
| P0118 | In 3D, on the robovac's card: Build furniture from its map, and a switch for the photos of what the robovac finds on the floor | `works` | 4 | 5 |  |
| P0119 | Set up, step 1, Map this floor: the card sends the robovac to map the floor that it sits on, shows how much floor it has covered, and says whether the map was saved | `works` | 4 | 8 |  |
| P0120 | Set up, step 2, Line it up with your floor: PadSpan fits the robovac's saved map to every floor with rooms, links it at once when it is sure, with Undo, or shows the fit and waits for Link it | `works` | 4 | 7 |  |
| P0121 | Set up, step 3, Name the rooms from your floor plan: each of the robovac's rooms gets the name of the house's room that it lies in, with splits along a wall and merges, after one question | `works` | 4 | 6 |  |
| P0122 | Set up, step 4, Back up its map: PadSpan backs the saved map up on the robovac, Back up now does it at any time, and the card restores the copy when the robovac shows another map | `works` | 4 | 3 |  |
| P0123 | Room location runs from the robovac's card: Start a run sends the robovac to spots in every room or in one room, PadSpan listens to the beacon on it at each spot, and Stop and Undo this run end and reverse it | `works` | 4 | 10 |  |
| P0124 | Calibration from the robovac: a slider with Off, Light, Medium and Heavy sets how much each run and each Beacon reading adds to calibration, with Apply to earlier runs and an undo | `works` | 4 | 5 |  |
| P0125 | If the tag falls off the robovac: the card shows Beacon fell off on last run, the robovac button on the Atlas flashes, the alert phones are told once, and It's back on clears it | `works` | 4 | 5 |  |
| P0126 | Find mistakes: a card that lists the receivers whose place on the map is worth a look, from what the runs already stored, each with a link to its placement | `works` | 4 | 4 |  |
| P0127 | The Beacon improvement program: with its switch on, the robovac stops for 90 seconds at a spot during an ordinary clean so that PadSpan can check where it places the tag on it | `works` | 4 | 9 |  |
| P0128 | Beacon readings, for anyone at the screen: Skip this reading, Bypass beacon improvement program, Turn back on and Resume, on the robovac's card and on the Atlas's small card | `works` | 4 | 6 |  |
| P0129 | The robovac's tag at rest: a scoreboard of the right floor and the right room at the survey spots, with Show the results map | `works` | 4 | 4 |  |
| P0130 | Each clean's readings on the robovac's card: how many became calibration points and why the others did not, with Undo, and Look for points in earlier cleans with Add its points | `works` | 4 | 7 |  |
| P0131 | What the Beacon program records by itself: a 2-minute reading at the dock at 03:00 each night, a minute at the dock after a clean, the robovac's track, and Download the readings saves it all as one file | `works` | 2 | 6 |  |
| P0132 | Tighten PadSpan's guesses: two switches on the robovac's card, Decide the room's floor on its own and Correct guesses room by room, with one line per room, Go back to the previous corrections and Undo | `works` | 4 | 7 |  |
| P0133 | What the robovac found: a list on the robovac's card of what looks wrong, in plain words with How sure, each with Show me and Ignore, door questions, and Changed from here with Undo | `works` | 4 | 6 |  |
| P0134 | If the robovac stops with an error in a clean that PadSpan started, PadSpan sends it home, at most twice, and both cards say where it stopped and what came of it | `works` | 3 | 4 |  |
| P0135 | The robovac's Wi-Fi: a reading at each run spot, and Collect Wi-Fi while it cleans on its card, kept for the Wi-Fi coverage map and for other integrations | `works` | 2 | 5 |  |
| P0136 | More than one robovac: up to five in one house, each with its own card, link, presets, tag and runs, a row of tabs with their names, Add another robovac and Remove this robovac | `works` | 4 | 7 |  |
| P0137 | Robovacs that PadSpan drives: one that runs Valetudo at its own address, the Dreame family through Home Assistant, and any other Home Assistant vacuum for the card alone | `works` | 3 | 5 |  |
| P0138 | Robovacs that the manual calls not yet tried on a real robovac: a Xiaomi robovac through Xiaomi Miio and a Roborock cleaned as zones, with room location runs, and a Shark robovac cleaned by its own room names | `unknown` | 3 | 4 | Carried as the legacy code has it, with no promise that it works. |

## calibration

The rows are in `calibration.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0139 | Stored calibration points: each point keeps its place in metres, its floor, room, device and label, and what each receiver heard there | `works` | 1 | 11 |  |
| P0140 | Stored RSSI capture sessions: a manifest and one JSONL file for each session, kept for a set number of days | `works` | 1 | 7 |  |
| P0141 | Stored Adaptive Learning data: learned room fingerprints, usual moves, cross-floor attenuation and recent bounces | `works` | 1 | 7 |  |
| P0142 | Matched to calibration points: the fingerprint match gives a device its room and its place in 3D from the nearest calibration points | `works` | 2 | 8 |  |
| P0143 | Learned model (experimental): a Random Forest that trains on the calibration points in the background and places devices when the Positioning Algorithm is set to it | `works` | 2 | 7 |  |
| P0144 | Held-out accuracy: PadSpan tests the fingerprint match and the spatial solve on calibration spots that it hides, together with every point within 1.5 m of each spot | `works` | 2 | 9 |  |
| P0145 | The radio model: PadSpan works out each receiver's signal-to-distance numbers again after calibration, a receiver or a wall changes, and changes to another way only where its own test is clearly better | `works` | 2 | 12 |  |
| P0146 | Auto-Cal: while it is on, PadSpan adds a calibration point from each pinned beacon at its pin, at most once in 10 minutes and 50 points for each beacon | `works` | 2 | 7 |  |
| P0147 | Adaptive Learning: PadSpan learns each room's signal from devices whose room it is sure of, and pauses in a room that the location checks find often wrong | `works` | 2 | 6 |  |
| P0148 | Each device has its own strength at 1 m, taken in order: its own value, an iBeacon's advertised value, its type's amount, its TX power level, then the house value | `works` | 2 | 4 |  |
| P0149 | Actions padspan_ha.capture_start, padspan_ha.capture_stop and padspan_ha.capture_mark, so an automation or a script records an RSSI capture and marks where a device is | `works` | 3 | 5 |  |
| P0150 | Capture recording binary sensor, and the Capture start and Capture stop buttons, on the PadSpan device | `works` | 3 | 4 |  |
| P0151 | System sensors on the PadSpan device: Calibration points, Positioning typical error, Positioning rooms right and Pinned devices drift | `works` | 3 | 7 |  |
| P0152 | The Calibration screen: its tab bar, which opens on Results, with the Guided calibration button above every other tab | `works` | 4 | 6 |  |
| P0153 | Results tab: How accurate it is now, with rooms right and typical distance off from the held-out test | `works` | 4 | 7 |  |
| P0154 | Results tab: The next best thing to do, one suggestion with a button to the tab that does it | `works` | 4 | 4 |  |
| P0155 | Results tab: Room by room, the rooms that need work first, each with the room that it is mixed up with | `works` | 4 | 5 |  |
| P0156 | Guided calibration: five steps in order (Check receiver positions, Choose your device, Walk your home, Compute your model, Finish) | `works` | 4 | 7 |  |
| P0157 | This floor needs a measurement first: Calibration refuses a capture on a floor plan with no metre scale and offers Measure this floor | `works` | 4 | 4 |  |
| P0158 | Beacon and floor tab: choose the Beacon Device, the Floor and the Collection Duration | `works` | 4 | 8 |  |
| P0159 | Pin & Listen tab: tap the plan where you stand, Start Collecting, then Save Point or Discard changes | `works` | 4 | 8 |  |
| P0160 | Roam tab: a coverage map picks the Next Target, and I'm Here - Collect takes a point there | `works` | 4 | 7 |  |
| P0161 | Walk a room tab: walk one room for 90 seconds, see what PadSpan heard, then Save this walk or Discard, with the score before and after | `works` | 4 | 9 |  |
| P0162 | Settings switch Add a "Walk a room" tab to Calibration, on by default | `works` | 4 | 5 |  |
| P0163 | Model tab: Compute Model, with the Summary of points, receivers and floors and the Est. Accuracy | `works` | 4 | 6 |  |
| P0164 | Model tab: Signal vs distance, which says what the radio model was worked out from and how it did, with each receiver's fit | `works` | 4 | 4 |  |
| P0165 | Model tab: Per-Room Accuracy with the room that each is Confused With, and a coverage map of each floor with confusion lines | `works` | 4 | 3 |  |
| P0166 | Model tab: Receiver Coverage, how strongly each receiver hears the calibration points | `works` | 4 | 2 |  |
| P0167 | Model tab: the Calibration Points list, each point with Erase point, and one row for each pinned device's automatic points | `works` | 4 | 6 |  |
| P0168 | Model tab: Export JSON, Import of an exported file, and Erase all points | `works` | 4 | 7 |  |
| P0169 | Accuracy by spot tab: Pinned beacons: position error, the distance from each pinned beacon's live place to its pin | `works` | 4 | 3 |  |
| P0170 | The cards about points that PadSpan took by itself: the card told once to an administrator, and Points left by beacons that are no longer pinned | `works` | 4 | 7 |  |
| P0171 | Cleanup card on the Model tab: an administrator reviews the calibration points and receivers that the robot vacuum's readings contradict | `works` | 4 | 12 |  |
| P0172 | Accuracy by spot tab: a table of calibration points against receivers, each cell coloured by the difference between the real distance and the distance that the signal gives | `works` | 4 | 6 |  |
| P0173 | Tune tab: drag each receiver marker to where the receiver is mounted, and Save the positions | `works` | 4 | 9 |  |
| P0174 | Tune tab: click a receiver marker to set its Height above floor (m), then Save height | `works` | 4 | 2 |  |
| P0175 | Tune tab: Unplace a receiver from a plan, and Reset receiver, which clears everything that PadSpan holds about one receiver | `works` | 4 | 4 |  |
| P0176 | The Calibration maps on Tune and Beacon Tune: a tilted stack of the floors with a floor focus slider, floor spacing, pan and zoom, and a top-down view with 2D Map Mode on | `works` | 4 | 6 |  |
| P0177 | Beacon Tune tab (experimental): add a beacon to a floor's map, drag it to where it really is, and Save | `works` | 4 | 10 |  |
| P0178 | Beacon Tune: each beacon that a person places or moves gets one 60-second capture, which is saved as a calibration point | `works` | 4 | 7 |  |
| P0179 | Beacon Tune: the Pin here: it never moves checkbox on each placed beacon, and the pinned beacon's height above its floor | `works` | 4 | 7 |  |
| P0180 | Beacon Tune: hard relocation, which asks after three moves of one beacon in a few minutes and erases its earlier Beacon Tune points on OK, and Erase calibration points for one beacon | `works` | 4 | 5 |  |
| P0181 | Beacon Tune: the Auto-Cal switch and the Receivers as beacons switch | `works` | 4 | 5 |  |
| P0182 | Beacon Tune: the lists Placed Beacons and BLE Objects for Calibration, and the info bar of the selected beacon | `works` | 4 | 9 |  |
| P0183 | Beacon Tune: the Calibration Guide, which marks the next best spot for a chosen beacon with a spiral and takes a 60-second capture there | `works` | 4 | 7 |  |
| P0184 | Beacon Tune: the 1 m Reference card, which samples a tag held 1 m from each placed receiver in turn and saves a signal adjustment for each receiver | `works` | 4 | 4 |  |
| P0185 | Beacon Tune: a device's own strength at 1 m in its row, with Set, Clear and From its pin | `works` | 4 | 4 |  |
| P0186 | Settings: Strength at 1m by device type, a table of each device type's amount against the house value | `works` | 4 | 3 |  |
| P0187 | Receiver signal adjustment: a trim in dB for one receiver's readings, set on the Receivers page, on the Bluetooth page's Receivers tab and in Settings | `works` | 4 | 6 |  |
| P0188 | Settings: Distance Calibration, the house's Reference power at 1 m and the Path-loss exponent | `works` | 4 | 4 |  |
| P0189 | Settings: Positioning Algorithm, a choice between Matched to calibration points and Learned model (experimental), with the model's state beside it | `works` | 4 | 4 |  |
| P0190 | Settings: the Adaptive Learning card (experimental), with its two switches, what it has learned and Reset Learned Data | `works` | 4 | 5 |  |
| P0191 | Settings: Calibration Accuracy Reminders, Check Now, which lists stale points, receivers that read far from the average and the least covered spots of each map | `works` | 4 | 5 |  |
| P0192 | Settings: the switch Remind me to update calibration when needed for accuracy | `broken` | 4 | 3 | The switch is not built, because no code acts on its value. The button Check Now on the same card works, and the conversion carries it. |
| P0193 | Settings, Receiver Map tab: Where PadSpan Thinks Your Receivers Are, each receiver's place estimated from the calibration data on each floor plan | `works` | 4 | 3 |  |
| P0194 | Settings, Receiver Map tab: Clear the calibration points of one floor plan | `works` | 4 | 4 |  |
| P0195 | Settings, Receiver Map tab: Replace Receiver, which moves the calibration readings of an old receiver to the receiver that replaced it (Swap Readings) | `works` | 4 | 4 |  |
| P0196 | Relearn Receiver: after an antenna change, shift one receiver's stored calibration readings by a gain in dB (Settings, Receiver Map tab, and the Bluetooth page's Receivers tab) | `works` | 4 | 4 |  |
| P0197 | Manage, Beacon Characteristics tab: Beacon Signal Profiles, a report of how each beacon and each beacon model reads in the calibration data | `works` | 4 | 7 |  |
| P0198 | Health: RSSI Vector Capture, with Record, Mark room, Stop, and the list of sessions with Export .jsonl and Delete | `works` | 4 | 7 |  |
| P0199 | Health: Replay & Score, which replays a finished capture through the room smoothing and scores its rooms, with changed settings beside it | `works` | 4 | 5 |  |
| P0200 | Signals say this receiver is in another room: Setup suggests another Home Assistant area for a receiver from the calibration points that it hears best | `works` | 4 | 4 |  |
| P0201 | Radio map and distortion map overlays on the Overview and the flat map: modelled signal coverage, a heatmap from the calibration points, and a blend with the adaptive fingerprints | `works` | 4 | 10 |  |
| P0202 | The words that say how a device's spot was found: by calibration points with a percent, by the receivers only, by the signal map, or floor unsure | `works` | 4 | 4 |  |
| P0203 | The accuracy benchmark tools (tools/benchmark): score PadSpan's room answers on recorded walks that it has not seen, beside a nearest-receiver answer | `works` | 2 | 9 |  |

## diagnose

The rows are in `diagnose.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0204 | Health screen: the System card with the panel's version and build, Live or Sample and the time of the last refresh, and the Live Discovery card with the counts of rooms, receivers and devices and Open Diagnostics | `works` | 4 | 6 |  |
| P0205 | Health, System card: a line that says how many times in a row the live poll failed, with the last error and the place where it failed | `works` | 4 | 3 |  |
| P0206 | Health: at the top, the list of what the status dot says now, red or amber, each line with a Go there button to the screen that fixes it | `works` | 4 | 5 |  |
| P0207 | Health: the card Hearing less than usual, which names each receiver that hears far fewer Bluetooth messages than normal | `works` | 4 | 3 |  |
| P0208 | Health: the Receiver Health table, with each receiver's room, Agreement and Reliability, a warning for each receiver that often points to a different room than the others, and All receivers | `works` | 4 | 6 |  |
| P0209 | Health: Run Receiver Audit, which compares each Bluetooth receiver with its Home Assistant device and its place in PadSpan's layout, and lists each mismatch | `works` | 4 | 6 |  |
| P0210 | Health: Problems found, a list of automatic checks of the whole setup, most serious first, each marked Fix this, Worth fixing or Good to know, with an Action line and a button to the screen that fixes it, and Check again | `works` | 4 | 7 |  |
| P0211 | Health: Room mix-ups, a list of the room pairs that PadSpan keeps moving a device between | `works` | 4 | 5 |  |
| P0212 | Health: Map Calibration Quality, each plan's calibration error | `works` | 4 | 5 |  |
| P0213 | Health: the parts that rows of other areas hold, as a list for the build | `works` | 4 | 8 |  |
| P0214 | Diagnostics screen: a report for support as JSON text, cut to the person's own devices that were heard in the last 24 hours, with Select All, Copy and Download Report | `works` | 4 | 11 |  |
| P0215 | Diagnostics: Email support and Open an issue, which copy the report and open an email to hello@traks.ca or a new GitHub issue | `works` | 4 | 4 |  |
| P0216 | Install Verification: a card on Diagnostics and on Monitor's Export for support that shows the panel's version and build beside the backend's version | `works` | 4 | 2 |  |
| P0217 | Diagnostics: Errors PadSpan handled quietly, a table for administrators of each place in the code that caught an error since Home Assistant started, with its count, its last error and its time, and Check again | `works` | 4 | 8 |  |
| P0218 | Auto Diagnostics: a button in the side bar that runs three quick checks, and the card System Diagnostics on Manage, Events that shows the answer | `works` | 4 | 8 |  |
| P0219 | Overview: Positioning Diagnostics, a card that opens on a tap and prints, for each named device, the room that PadSpan confirmed, its candidate, its position and its strongest receivers | `works` | 4 | 5 |  |
| P0220 | Monitor screen: what PadSpan hears, in numbers, with six tabs: Calls and timing, Zones, Signal and coverage, Quick status, Export for support and Debug | `works` | 4 | 6 |  |
| P0221 | Monitor, Calls and timing: the cards Websocket Call Counts, Timing, BLE Objects, Snapshot Summary and Session Info | `works` | 4 | 7 |  |
| P0222 | Monitor, Calls and timing: Per-Receiver Breakdown, a table of each receiver with its devices now and a quality grade, and Advertisement Freshness, a bar of fresh, stale and old advertisements | `works` | 4 | 5 |  |
| P0223 | Monitor, Zones: each floor's rooms as cards with the devices in each room, where a click opens the room's or the device's details | `works` | 4 | 3 |  |
| P0224 | Monitor, Signal and coverage: occupancy bars by room, Signal Quality by receiver, object mobility, coverage gaps, a device breakdown and a preview of a dashboard card | `works` | 4 | 4 |  |
| P0225 | Monitor, Quick status: one line that says the quick status is on the Health page, with Open Health | `works` | 4 | 1 |  |
| P0226 | Monitor, Export for support: Build export collects the panel's state, the backend's status and the live view as JSON text, with Select All and Copy | `works` | 4 | 7 |  |
| P0227 | Monitor, Debug: the panel's whole state as JSON text | `works` | 4 | 3 |  |
| P0228 | Stored Traceback history: where each named or followed device was, one frame about every 10 seconds, kept for 7 days in files on the disk | `works` | 1 | 11 |  |
| P0229 | Traceback screen: a row of four modes, Playback, New Objects, Insights and Busy Times, and the two last ones also work with no floor plan | `works` | 4 | 7 |  |
| P0230 | Traceback, Playback: pick the Time range, from 5 minutes to 7 days or a Custom range, and All objects or one device from a list grouped by kind | `works` | 4 | 6 |  |
| P0231 | Traceback, Playback: play the period back on the stacked floor map, with Play and Pause, a step to the next or the previous frame, a jump to the start or the end, a timeline to drag and Run time | `works` | 4 | 6 |  |
| P0232 | Traceback, Playback: the sliders Floor focus, Floor spacing and L/R for the stacked map, with Save and Reset, shared with the Overview's map | `works` | 4 | 5 |  |
| P0233 | Traceback, Playback: Export CSV and Export JSON save the loaded frames as a file in the browser | `works` | 4 | 6 |  |
| P0234 | Traceback, Playback: Share a replay, a short clip of the chosen stretch with the names hidden | `works` | 4 | 3 |  |
| P0235 | Traceback, Playback: Full house activity plays the period back on the Atlas map with each tracked device (PadSpan Pro or the Full house activity add-on) | `works` | 4 | 8 |  |
| P0236 | Traceback, Full house activity with 💡 Devices on: each light, door, lock, motion sensor and reading on the Atlas plays back through its state from Home Assistant's recorder, with a ring on what changed and a list of the changes to jump to | `works` | 4 | 11 |  |
| P0237 | Traceback, Full house activity: a change that Vacation Mode made is marked Switched by Vacation Mode, and the house status shows a Vacation badge while it was on | `works` | 4 | 3 |  |
| P0238 | Traceback, New Objects: find the devices that were first heard in a time window, on a map with a pin for each and in a table | `works` | 4 | 6 |  |
| P0239 | Traceback: the distance table, how far each tracked device moved in a window, with its room changes, a Reliability figure, Investigate, and stationary reference devices | `works` | 4 | 8 |  |
| P0240 | A link into Traceback for one device and one stretch of time: from a guest's stay, from History's ▶ Traceback, from the Energy screen's spikes and from a notification's tap | `works` | 4 | 6 |  |
| P0241 | The Forensics recorder: while Forensics is on, every 60 seconds PadSpan notes which Bluetooth addresses it hears and keeps a presence session for each, with its start, its end, its strongest signal and the receivers that heard it | `works` | 2 | 8 |  |
| P0242 | Forensics screen: Seen between, a search for every Bluetooth device that the receivers heard between two local times, with Last hour, Last 24 h and Last 7 days | `works` | 4 | 9 |  |
| P0243 | Forensics: the results in two tables, Recorded — actually present and Possible, with Hide my labelled devices | `works` | 4 | 7 |  |
| P0244 | Forensics: Export CSV saves the results as a file in the browser | `works` | 4 | 5 |  |
| P0245 | Wi-Fi coverage: the tab is in the menu only while UniFi Utopia's Wi-Fi survey answers, with PadSpan Pro or the Wi-Fi coverage add-on | `works` | 4 | 6 |  |
| P0246 | Wi-Fi coverage screen: how strongly the access points hear each part of the house, drawn on PadSpan's rooms for one floor and one band, with the placed devices and a count line | `works` | 4 | 9 |  |
| P0247 | Wi-Fi coverage: What to fix, the findings of UniFi Utopia, most urgent first, where a click shows the finding on the plan | `works` | 4 | 6 |  |
| P0248 | Wi-Fi coverage: Where the access points are, with Place in Mapping or Move in Mapping for each access point | `works` | 4 | 5 |  |
| P0249 | Wi-Fi coverage: Which Wi-Fi device is which phone, a picker for an administrator that links a Wi-Fi device to a phone in PadSpan when the names differ | `works` | 4 | 5 |  |
| P0250 | Wi-Fi coverage: the robot vacuum's readings as a layer of their own, diamonds at its run spots and faint squares for what it read while it cleaned, each with its own show and hide choice | `works` | 4 | 7 |  |
| P0251 | QA screen: Config Health, a list of checks on the setup, where a failed check has a Go button to the screen that fixes it | `works` | 4 | 4 |  |
| P0252 | QA: Data Consistency, a list of the issues in the live data with a click through to each device, room or receiver, and Quick Actions with Refresh Snapshot, Export State and Go to Diagnostics | `works` | 4 | 5 |  |
| P0253 | QA: Propagation Health, a grade from A to F for the signal model with its accuracy and stability, a table for each room and each receiver, and the buttons Reset Adaptive Learning and Reset All Calibration | `works` | 4 | 6 |  |
| P0254 | QA: Data Backup & Recovery, a second place to create a backup with a note, to list the backups, to restore one whole and to delete one | `works` | 4 | 4 |  |
| P0255 | QA: Receiver Analysis, a ranking of each receiver with a score bar, a health verdict, and details that open for one receiver | `works` | 4 | 4 |  |
| P0256 | Sandbox screen: Experimental Features, a list of each experimental feature with ON, OFF or AVAILABLE, where a click opens the screen that holds its setting | `works` | 4 | 4 |  |
| P0257 | Sandbox: State Inspector, with counts of what the page holds, and Raw Snapshot Explorer, which opens each part of the live snapshot as JSON with a copy button | `works` | 4 | 2 |  |
| P0258 | Sandbox: live signal pictures, with RSSI Distribution, Floor Towers by room, Live Signal Bars for each receiver and Signal Pulse | `works` | 4 | 2 |  |
| P0259 | Bluetooth screen: a header with a strip of counts, warning cards for the Bluetooth feed, a Search box with a receiver filter and a row limit, and five tabs: Visualisation, Advertisements, Receivers, IRK Manager and ESPHome Configs | `works` | 4 | 10 |  |
| P0260 | Bluetooth, Visualisation: a graph of who hears what, with a line from each receiver to each device that it hears, coloured by signal strength | `works` | 4 | 3 |  |
| P0261 | Bluetooth, Advertisements: a live list of each advertisement with badges for what PadSpan knows about it, Add label or Relabel, and a detail panel with a Raw JSON switch | `works` | 4 | 6 |  |
| P0262 | Bluetooth, Receivers: pick a receiver and see the devices that it hears, with its health badge, Exclude or Include for positioning, a minimum signal, and Reset | `works` | 4 | 6 |  |
| P0263 | Bluetooth, Receivers: Find the one in your hand, which lists the devices that got louder or quieter at the selected receiver since Start, with Add label for each | `works` | 4 | 5 |  |
| P0264 | Bluetooth, IRK Manager: the phones' and watches' keys, with the registered devices, Add an IRK, Add & Validate, Test only, Auto-Detect and remove, a troubleshooting card and the Track your phone wizard | `works` | 4 | 6 |  |
| P0265 | Bluetooth, ESPHome Configs: a library of ready-made ESPHome settings for a receiver, each with Copy and a minimal variant, and a table that compares the chips | `works` | 4 | 3 |  |
| P0266 | Manage screen: seven tabs, Data, HA Entities, Beacon Characteristics, History, Events, Logs and Factory Reset, and on Data a red Danger Zone notice and a block on every button until the panel is in Live mode | `works` | 4 | 5 |  |
| P0267 | Manage, Data: Orphan Room Polygons, a list of room outlines on the plans whose room no longer exists in Home Assistant, with Delete for each | `works` | 4 | 5 |  |
| P0268 | Manage, Data: BLE Device Labels, a table of each named Bluetooth device with Remove label, and Remove all labels | `works` | 4 | 4 |  |
| P0269 | Manage, Data: Uploaded Maps, a list of each floor plan with a delete button | `works` | 4 | 5 |  |
| P0270 | Manage, Data: Integration Controls, with Reset room color settings, which says that it clears each room's own colour | `broken` | 4 | 4 | Built, and fixed: the button clears each room's own colour, as its text says. |
| P0271 | Manage, Logs: PadSpan's own log lines since the last restart, newest first, with a Min level filter and Refresh | `works` | 4 | 7 |  |
| P0272 | Manage: the tabs and cards that rows of other areas hold, as a list for the build | `works` | 4 | 12 |  |
| P0273 | Energy screen: The house now, with the metered devices and the rest of the house, Standby while you're out, and Empty rooms now with the watts in each room that nobody is in | `works` | 4 | 9 |  |
| P0274 | Energy screen: today's kWh for each room and each metered device, with what it costs | `works` | 4 | 6 |  |
| P0275 | Energy screen: Sensor health, a list of each power or energy sensor that looks wrong, with the reason | `works` | 4 | 3 |  |
| P0276 | Energy screen: Expected always on, a tick for each metered device that runs all the time, which leaves it out of the empty rooms' watts | `works` | 4 | 4 |  |
| P0277 | Energy screen: Who was home at spikes, for an administrator: the biggest jumps in the house's power over the last 7 days, who PadSpan saw at home at each, and Open Traceback then | `works` | 4 | 7 |  |
| P0278 | The performance sampler behind the usage report: the machine's load, Home Assistant's CPU and memory and PadSpan's own sizes, once a minute while the report is on | `works` | 2 | 3 |  |
| P0279 | Download diagnostics on PadSpan's page in Home Assistant's own settings | `works` | 3 | 3 |  |
| P0280 | The same Zigbee device twice in Home Assistant: PadSpan finds it, keeps the Zigbee2MQTT copy, tells an administrator once and hides the duplicate | `works` | 4 | 3 |  |
| P0281 | OS 2 Local for Control4: PadSpan installs, updates and removes that integration from its own Settings, with a backup of the folder that it replaces | `works` | 4 | 3 |  |
| P0282 | The fake robot vacuum: a stand-in for the dreame_vacuum integration with a simulated robot, for a throwaway Home Assistant, so that PadSpan's robot drivers run end to end with no robot | `works` | 3 | 6 |  |
| P0283 | The manual's reference tables are made from the code: the menu map, each screen's tabs, the entities, the actions, the events, the settings and the table of every websocket command with its fields and whether it needs an administrator | `works` | 2 | 6 |  |

## home-assistant

The rows are in `home-assistant.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0284 | Stored emergency alarms and leak sensor choices: each latched leak, smoke, gas or CO alarm with its start and end time, the sensors marked Not a leak sensor, and the sensors counted as leak sensors by choice | `works` | 1 | 7 |  |
| P0285 | Stored waiting messages of Tell a person: a message for a person who is out is kept until it is delivered, cancelled or 12 hours old | `works` | 1 | 5 |  |
| P0286 | Add PadSpan HA from Settings, Devices & services: one confirm step with no fields, and only one PadSpan in one Home Assistant | `works` | 3 | 7 |  |
| P0287 | PadSpan starts with Home Assistant: the stores load in two groups, the websocket commands, the panel and the actions register, the Bluetooth feed starts, and the five entity platforms load | `works` | 2 | 11 |  |
| P0288 | PadSpan unloads and reloads with no Home Assistant restart: each listener stops, each store writes what it holds, and a reload brings the live feeds back | `works` | 2 | 8 | The feature stays. One detail changes: the usage counters' save timer ends at unload, where the legacy build leaves it scheduled (decision D7). |
| P0289 | Manage, Data: the Reload Integration button, which reloads PadSpan's config entry after a second click | `works` | 4 | 3 |  |
| P0290 | A Home Assistant stop loses no history: Forensics sessions, Traceback frames and adaptive learning go to disk when Home Assistant stops | `works` | 2 | 4 |  |
| P0291 | Delete a PadSpan device from its Home Assistant device page when nothing uses it any more | `works` | 3 | 6 |  |
| P0292 | When the integration is deleted, each WLED light that PadSpan runs gets its own sync settings back, and one last usage report says that PadSpan was removed | `works` | 2 | 3 |  |
| P0293 | Download diagnostics on the integration's page in Home Assistant: the version, the config entry and the coordinator's status, with each tag key hidden | `works` | 3 | 5 |  |
| P0294 | A repair in Home Assistant's Settings, Repairs: PadSpan could not confirm a save, when a store's file on disk does not hold what PadSpan saved | `works` | 3 | 7 | The issue stays for each store that stays a Store file. A failed commit to the database raises a repair issue of the engine, so this is no longer the only kind of repair (section 9 of CONVERSION_PLAN.md). |
| P0295 | Each named device is one Home Assistant device with PadSpan's name for it, and its entities keep their IDs across a restart and an address change | `works` | 3 | 12 |  |
| P0296 | device_tracker.<device>: a tracker for each named device, whose state is its room, or not_home after the away timeout | `works` | 3 | 11 |  |
| P0297 | A tracker's latitude and longitude: with a GPS origin set, each named device's position in metres becomes a position on Home Assistant's map | `works` | 3 | 5 |  |
| P0298 | sensor.<device>_area: a sensor for each named device, whose state is its room, not_home or unknown, with the confidence of the room | `works` | 3 | 11 |  |
| P0299 | sensor.<device>_distance: the estimated distance in metres from a named device to the receiver that hears it best | `works` | 3 | 5 |  |
| P0300 | sensor.<device>_distance_<receiver>: the estimated distance in metres from a named device to one receiver, one sensor for each pair | `works` | 3 | 6 |  |
| P0301 | sensor.padspan_occupancy_occupancy: how many people PadSpan thinks are in the house, worked out every 30 seconds (off unless ticked) | `works` | 3 | 7 |  |
| P0302 | sensor.padspan_<sub-zone>_who: the names of the named devices in a sub-zone such as a bed, a couch or a desk | `works` | 3 | 7 |  |
| P0303 | binary_sensor.padspan_<sub-zone>_occupied: on while any named device is in the sub-zone | `works` | 3 | 5 |  |
| P0304 | The PadSpan device: PadSpan shows in Home Assistant as one device named PadSpan, which holds PadSpan's own entities and whose page links to the panel | `works` | 3 | 4 |  |
| P0305 | System sensors on the PadSpan device: Calibration points, Positioning typical error, Positioning rooms right, Pinned devices drift and Receivers placed | `works` | 3 | 9 |  |
| P0306 | binary_sensor.padspan_capture_recording: on while an RSSI capture records | `works` | 3 | 4 |  |
| P0307 | Buttons Capture start and Capture stop on the PadSpan device: start an RSSI capture of 60 minutes, and stop the capture that records | `works` | 3 | 5 |  |
| P0308 | Button Restart on the PadSpan device: PadSpan starts again with no Home Assistant restart | `works` | 3 | 3 |  |
| P0309 | binary_sensor.padspan_vacation_mode: on while Vacation Mode runs, with the trip's options and who turned it off last | `works` | 3 | 6 |  |
| P0310 | binary_sensor.padspan_guest_home: on while a guest's tag is heard in the house, with each guest who stays now | `works` | 3 | 6 |  |
| P0311 | light.<power team>: one light for each power team, a wall dimmer or switch and the smart bulbs that it feeds | `works` | 3 | 9 |  |
| P0312 | Attributes that change at each poll stay out of Home Assistant's database, and stay on the entity for automations and templates | `works` | 3 | 6 |  |
| P0313 | Manage, HA Entities: Entity Publishing Controls, a tick for each kind of entity that PadSpan makes | `works` | 4 | 8 |  |
| P0314 | Manage, HA Entities: the Entity Reference card and the Live Entity Inventory, a list of each PadSpan entity with its state, its health and the automations that use it | `works` | 4 | 5 |  |
| P0315 | Action padspan_ha.set_room_tag_map: store a list of which PadSpan objects belong in each room, which PadSpan compares with what it hears | `works` | 3 | 8 |  |
| P0316 | Manage, Data: purge the room tag entries that have no Home Assistant state | `works` | 4 | 4 |  |
| P0317 | Action padspan_ha.dump_devices: the list of every tracked device with its room, signal, age and smoothing state, as a response and as a Home Assistant notification | `works` | 3 | 6 |  |
| P0318 | Action padspan_ha.restart: PadSpan starts again with no Home Assistant restart, and the action answers with the config entry's ID | `works` | 3 | 5 |  |
| P0319 | Actions padspan_ha.wled_on and padspan_ha.wled_off: turn WLED lights on with the look that PadSpan remembers, and off so that the look is there the next time | `works` | 3 | 6 |  |
| P0320 | Action padspan_ha.reload_screens: load the open PadSpan pages again, so new code reaches a wall screen that nobody stands at | `works` | 3 | 4 |  |
| P0321 | Action padspan_ha.announce: show a message big over the open PadSpan pages for some seconds, with a chime, and read it aloud if asked | `works` | 3 | 6 |  |
| P0322 | Settings, Atlas: Open screens, a switch and a list of the PadSpan pages that are open now, each with Reload, Rename and a test announcement | `works` | 4 | 10 |  |
| P0323 | Actions padspan_ha.capture_start, padspan_ha.capture_stop and padspan_ha.capture_mark: an automation records what every receiver hears and marks where a device is | `works` | 3 | 6 |  |
| P0324 | Action padspan_ha.house_import: write a whole house's maps, floor heights, rooms, walls, light spots and Live Aboard pieces from one plan file under the config folder | `works` | 3 | 6 |  |
| P0325 | Action padspan_ha.models_import: make the pieces of a Sweet Home 3D furniture library (.sh3f) under the config folder available to Live Aboard | `works` | 3 | 7 |  |
| P0326 | Each action has a name, a description and field texts in Home Assistant's Developer Tools and automation editor | `works` | 3 | 4 |  |
| P0327 | Events padspan_device_arrived and padspan_device_departed: an automation can start when a named device is heard again or goes unheard for the away timeout | `works` | 3 | 6 |  |
| P0328 | Room-change tag events: when a followed device moves to another room, Home Assistant gets a tag scan with the device's tag ID and the event padspan_room_change | `works` | 3 | 9 |  |
| P0329 | NFC tap-to-identify: after a phone scans an NFC tag, PadSpan names the strongest unnamed Bluetooth device in that phone's room after the tag and follows it | `unknown` | 3 | 8 | Carried as the legacy code has it, with no promise that it works. |
| P0330 | Phone auto-link on NFC scan: a phone that scans any NFC tag is followed by its BLE Transmitter from then on | `unknown` | 3 | 6 | Carried as the legacy code has it, with no promise that it works. |
| P0331 | Settings, Tracking, Home Assistant and integrations: the HA Tags Integration card, with the switches Room-change tag events, NFC tap-to-identify and Phone auto-link on NFC scan | `works` | 4 | 3 |  |
| P0332 | HA Tags Integration card: the list Tag IDs for followed objects, which gives the tag ID to use in an automation for each followed device | `broken` | 4 | 5 | Built, and fixed: the card shows the tag ID that the event sends. |
| P0333 | Event padspan_ha_guest: an automation can start when a guest stay starts or ends, the guest arrives or leaves, or the guest stays in a room that is off-limits | `works` | 3 | 6 |  |
| P0334 | Event padspan_ha_vacation_mode: an automation can start when Vacation Mode is turned on or off, or pauses because someone is home | `works` | 3 | 3 |  |
| P0335 | Assist intent PadSpanWhereIs: Home Assistant's voice assistant answers which room a named person or device is in, once the user adds the sentences | `works` | 3 | 8 |  |
| P0336 | Settings card Ask Assist which room someone is in: example questions and answers in the name of one of the house's devices, the sentences file, and Copy the sentences | `works` | 4 | 5 |  |
| P0337 | MQTT publishing (experimental): after each poll PadSpan publishes each named device's room, signal and distance to the topics padspan/devices/<device>/..., retained | `works` | 3 | 10 |  |
| P0338 | Lights follow people: a room's lights go on when a named person comes in, and off once the room is empty for its off delay (free, off by default) | `works` | 3 | 13 |  |
| P0339 | Settings, Tracking, Home Assistant and integrations: the Lights follow people section, with the switch, a block for each room and the people list | `works` | 4 | 7 |  |
| P0340 | Three Home Assistant blueprints for lights from PadSpan's area sensors: Room lights follow people, Lights on in whichever room you walk into, and Lights off when a room is empty | `unknown` | 3 | 7 | Carried as the legacy code has it, with no promise that it works. |
| P0341 | Follow: the Movement Alerts card of a device, where a person chooses a phone or an email address and what to hear about, then Save and Send Test | `works` | 4 | 10 |  |
| P0342 | Movement alerts are sent when a device with saved alerts changes room, arrives home or leaves | `works` | 3 | 10 |  |
| P0343 | Where an alert goes: the picked notify target, else the typed email address together with the automatic pick, else the first mail service, else the first notify service | `works` | 3 | 11 |  |
| P0344 | Manage, Events: Saved Alerts, a list of each device's saved alert with a delete button, and Configure Alerts, an alert editor for any tracked device with Test Notification | `works` | 4 | 6 |  |
| P0345 | A tap on a PadSpan notification opens the page that it is about: Follow on the device, the Atlas, the robot vacuum's card, Guests, or Traceback on the day | `works` | 3 | 11 |  |
| P0346 | The emergency latch: a leak, smoke, gas or CO alarm from any Home Assistant binary sensor stays alarming in PadSpan for 2 days or until someone resets it | `works` | 2 | 13 |  |
| P0347 | A red banner on every PadSpan screen names each active alarm with a Reset button that asks Yes or No, and a phone shows a small alarm pill with the count | `works` | 4 | 9 |  |
| P0348 | On the Atlas the room of an alarming sensor rings red, the sensor says WET, SMOKE, GAS or CO and ALARM while latched, and its row has Reset | `works` | 4 | 5 |  |
| P0349 | Rain sensors are not leaks: a moisture sensor that reports rain never makes a leak alarm | `works` | 2 | 8 |  |
| P0350 | Settings, Atlas: Not counted as leak sensors and Counted as leak sensors by choice, two lists where an administrator changes which moisture sensors make a leak alarm | `works` | 4 | 8 |  |
| P0351 | A notification when a leak, smoke, gas or CO alarm goes off, and one when it clears, ends or is still on after 2 days | `works` | 3 | 10 |  |
| P0352 | A house alarm that goes off (Home Assistant's alarm panel) shows as a row in the red banner and as a red, pulsing shield in the Atlas's emergency button, in every edition | `works` | 4 | 8 |  |
| P0353 | The house alarm's state, arming and disarming from the Atlas's emergency button, each after a question and with the alarm's code when it wants one | `works` | 4 | 8 |  |
| P0354 | Alert pulse: the Atlas rings a room in amber for a window or cover open in the rain or snow, or a door left open over 6 hours, and a wall screen names the worst alert in a banner | `works` | 4 | 7 |  |
| P0355 | Vacation Mode notices: a notification when Vacation Mode reaches its end date or someone turns it off, with when, who and from which app or browser | `works` | 3 | 6 |  |
| P0356 | Guest notices: a notification when a guest with a lent tag arrives, leaves, goes into an off-limits room, or the stay ends | `works` | 3 | 10 |  |
| P0357 | Yesterday at home: one short message each morning about the day before, with who came and went, guest tags, the rooms empty longest and lights left on in empty rooms (free, off by default) | `works` | 3 | 13 |  |
| P0358 | Settings, Tracking, Phones and guest tags: the Yesterday at home card, with the switch, Send it at, Send it to and What it tells | `works` | 4 | 6 |  |
| P0359 | Tell a person: tap a person on the Atlas, press Tell, pick who it is for, type a message and Send; it is said on a speaker in their room, else sent to their phone, else held until they are home | `works` | 4 | 13 |  |
| P0360 | Announce in a room: tap a room on the Atlas, press Announce, type a message and Send; it is said on that room's speaker, whoever is there | `works` | 4 | 6 |  |
| P0361 | Announce, Speak instead of typing: say the message, and Home Assistant's speech-to-text writes it into the box | `works` | 4 | 4 |  |
| P0362 | Settings, Tracking, Phones and guest tags: the Tell a person card, with the switch, Speak with and Quiet hours (the phone instead) | `works` | 4 | 6 |  |
| P0363 | A Home Assistant notification PadSpan HA update available, once for each new stable version | `works` | 3 | 7 |  |
| P0364 | A Home Assistant notification PadSpan: AI credit, once a month, when the estimated cost of Claude's reads passes the chosen share of the monthly credit | `works` | 3 | 4 |  |
| P0365 | An area that a person renames in Home Assistant is renamed in every PadSpan store, after an automatic backup | `works` | 2 | 8 |  |
| P0366 | Manage, Data: delete a Home Assistant entity or a Home Assistant area from the panel | `works` | 4 | 4 |  |

## live-aboard

The rows are in `live-aboard.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0367 | Settings, Atlas, Live Aboard: Show Live Aboard on the Atlas, the switch that turns the 3D house on for the house | `works` | 4 | 7 |  |
| P0368 | The Map / Live Aboard switch on the Atlas card: the house button on the sidebar Atlas's rail, and Map \| Live Aboard beside the zoom in the Atlas builder, which each screen remembers | `works` | 4 | 9 |  |
| P0369 | The flat map comes back when the browser cannot draw 3D: the greyed house button says why (no WebGL, too slow, graphics switched off, or an error), and a tap tries again | `works` | 4 | 8 |  |
| P0370 | Settings, Atlas, Live Aboard: Quality, with Auto, Low and High | `works` | 4 | 5 |  |
| P0371 | A quiet house costs the screen nothing: with nothing changing Live Aboard draws no frame, and what moves by itself draws on a capped clock | `works` | 4 | 5 |  |
| P0372 | Settings, Atlas, Live Aboard: Show the frame rate (this browser only), a readout in the corner of the 3D house | `works` | 4 | 5 |  |
| P0373 | Set up Live Aboard: a wizard of ten steps that says what the house has for each step, sets what it can set there, and opens the tool for the rest (PadSpan Pro) | `works` | 4 | 8 |  |
| P0374 | Overview: the card The 3D house is now free, shown once to an administrator of an install without Pro | `works` | 4 | 4 |  |
| P0375 | The 3D house's own stored file: doors, windows and doorways, furniture and stairs, light heights, kinds and strip runs, device heights and looks, people's figures, floor and wall finishes, and the shared library's bookkeeping | `works` | 1 | 14 |  |
| P0376 | A one-time copy of each placed device's height from the 3D file onto its placement record, after a safety backup | `works` | 1 | 6 |  |
| P0377 | A person deleted in Home Assistant takes their figure and their carried devices out of PadSpan, and a renamed person keeps both | `works` | 2 | 6 |  |
| P0378 | Settings, Atlas, Live Aboard: Remove all furniture, for administrators, with a safety backup first | `works` | 4 | 8 |  |
| P0379 | Remove everything in Live Aboard: the command that empties the whole 3D file, with a safety backup | `broken` | 2 | 4 | Not built. Remove all furniture works, and the conversion carries it. |
| P0380 | Turn, move and zoom the house: drag to turn, two fingers or the right mouse button to move, pinch or the wheel to zoom, and the buttons Top, Iso, 90° and Fit | `works` | 4 | 6 |  |
| P0381 | The compass: a tap turns the view north up, and a spin of its needle sets the house's north, with Save and Cancel | `works` | 4 | 5 |  |
| P0382 | Go to a room: a double-tap on a room's floor flies the camera to it, and the room opens with its device codes while the other rooms fade | `works` | 4 | 7 |  |
| P0383 | Walls: Cut lowers the walls in front of the view, Up stands each wall at full height, Down lays them low, and Glass makes the walls in front see-through | `works` | 4 | 5 |  |
| P0384 | Roof: hip roofs with eaves show over the house from outside and fade away when the view comes close, or never show | `works` | 4 | 5 |  |
| P0385 | Floors: the stepper shows one floor up or down and hides the floors above, All shows every floor, Explode pulls them apart, and a tap on a floor's name opens its sheet | `works` | 4 | 7 |  |
| P0386 | Views: Whole house, each floor, views kept with Save this view, and Set as home for the view that the sidebar opens on | `works` | 4 | 5 |  |
| P0387 | Back to home view: the sidebar's Live Aboard flies back to its home view after it stays untouched for Off, 30s, 1 min or 5 min | `works` | 4 | 4 |  |
| P0388 | Look, for the house: the same look as the Atlas, Live Aboard's own colours, or Studio | `works` | 4 | 6 |  |
| P0389 | Views, Look: this screen's own look, which is Same as Settings, Classic, Studio or a Showcase theme, with By the sun for another look after sunset | `works` | 4 | 8 |  |
| P0390 | The Studio look: Live Aboard's own colours on a stage under a sky that follows the sun, with soft light and shadows | `works` | 4 | 6 |  |
| P0391 | Settings, Atlas, Live Aboard: Stronger contrast, which eases bright lit surfaces toward white and deepens the darks in Classic's colours | `works` | 4 | 3 |  |
| P0392 | The West Coast Forest theme in 3D: trees, ferns, salal, logs and rocks round the house, with mist and a sunny-day variant | `works` | 4 | 7 |  |
| P0393 | Day and night: the house's light follows the real sun, the house darkens at night, and with the walls up the windows of lit rooms glow | `works` | 4 | 5 |  |
| P0394 | Settings, Atlas, Live Aboard: Follow the real sun, and Fixed sun height for a sun that stands due south at one height at any hour | `works` | 4 | 5 |  |
| P0395 | Rooms: a menu that lists each room under its floor, or room chips along the top, and a room's panel beside the house with its devices, its scenes and More devices of the area | `works` | 4 | 9 |  |
| P0396 | The map alone and full screen: on the sidebar a zoom in past the whole house hides every bar, the menu button brings the bars back, and the corner button makes the view full screen | `works` | 4 | 7 |  |
| P0397 | Views, Edgecut: the rooms fill the screen edge to edge, with no background at any edge | `works` | 4 | 7 |  |
| P0398 | Walk: go through the house at eye height with the keys or a stick, where walls, railings, window sills and closed doors stop the walker and stairs lead to the next floor | `works` | 4 | 10 |  |
| P0399 | The house drawn from the map: each floor at its real height, each room's floor, the walls from the room outlines, and the signal walls, with no setup | `works` | 4 | 12 |  |
| P0400 | Mezzanines, galleries and split levels: a mezzanine floor drawn inside the hall under it with a railing on its open edge, and a room whose floor is raised or sunk from the rest of its floor | `works` | 4 | 8 |  |
| P0401 | Outdoor rooms in 3D: an open patio takes the rain, a covered patio stays dry under what covers it, and a porch chosen Covered gets a thin roof | `works` | 4 | 8 |  |
| P0402 | Doors and windows in 3D: one linked to a sensor or a cover opens and shuts as it does, each door type opens its own way, and a door with no sensor stands as its sheet says | `works` | 4 | 10 |  |
| P0403 | Locks and leak sensors in 3D: a lock stands as a padlock on the wall nearest its spot and flashes while unlocked, and a leak sensor is a quiet puck that rings its room when wet | `works` | 4 | 7 |  |
| P0404 | Alarms always show in 3D: leak, smoke, gas and CO draw rings across the room's floor and a red word over everything | `works` | 4 | 5 |  |
| P0405 | Lights in 3D: each placed light is a fixture of its own kind that glows in its colour and brightness, and a light that is off is a small dark fixture | `works` | 4 | 9 |  |
| P0406 | A ceiling fan in 3D turns its blades while the fan runs | `works` | 4 | 4 |  |
| P0407 | Room readings in 3D: temperature, humidity and air quality show as one chip for each room, and a reading older than an hour shows a dash | `works` | 4 | 7 |  |
| P0408 | Heat map in 3D: with Temps picked in the class chips, each room's floor takes the colour of its temperature | `works` | 4 | 3 |  |
| P0409 | Motion in 3D: a sensor that trips rings its room and tints the floor, an earlier trip keeps a ring in its age colour, and the Motion chip names the newest rooms | `works` | 4 | 11 |  |
| P0410 | Window open in the rain: an open window glows blue while it rains or snows, and a line under the Motion chip names it and flies to it | `works` | 4 | 5 |  |
| P0411 | Rain and snow fall outside the 3D house when the Atlas's weather says so, and never inside a room or under a roof (PadSpan Pro) | `works` | 4 | 11 |  |
| P0412 | Device codes, class chips and Find active in 3D: the Atlas's code chips show at room scale, a class picked in the drawer fades every other class, and Find active flies to the active device | `works` | 4 | 3 |  |
| P0413 | Markers and names keep clear of each other: after the camera rests, a marker raised on a line and a room's name move to the nearest clear spot | `works` | 4 | 6 |  |
| P0414 | Use a light in 3D: a tap switches it with an Undo note, a hold opens its brightness, colour and effects, and a hold then a drag dims it | `works` | 4 | 8 |  |
| P0415 | Show on this screen: Lights as buttons, where each light is a round button to see and press from any angle | `works` | 4 | 4 |  |
| P0416 | Show on this screen: Rooms as light switches, where a tap on a room's floor switches the room's lights together | `works` | 4 | 5 |  |
| P0417 | Cards in 3D: a tap on a sensor or a reading opens its card, a motion sensor's opens its activity calendar, and a tap on a room's name opens the room's sheet | `works` | 4 | 7 |  |
| P0418 | Show on this screen: a list beside the compass where each screen ticks what it draws, with Set it up links and Back to house defaults | `works` | 4 | 14 |  |
| P0419 | The scene row on Live Aboard's bottom bar, above its controls | `works` | 4 | 4 |  |
| P0420 | People in 3D: each person stands where their phone or tag is, as their figure or a soft marker, walks to a new place through the doors, sits on a seat, and has a small card on a tap (PadSpan Pro) | `works` | 4 | 11 |  |
| P0421 | Tags and receivers in 3D: each tag that the Atlas places stands with its name and a ring as wide as its spot is unsure, and each receiver stands at its own height (PadSpan Pro) | `works` | 4 | 6 |  |
| P0422 | Views: Trails, last 30 min, a fading ribbon on the floor for where each person and tag went | `works` | 4 | 6 |  |
| P0423 | The robovac in 3D: it is drawn under its name with a badge for how far the clean has got, in percent | `works` | 4 | 3 |  |
| P0424 | On the sidebar's Live Aboard: the People chip, which counts who is home and steps through them, and Follow, which keeps the camera on a person as they walk | `works` | 4 | 4 |  |
| P0425 | Show people and Show tags & receivers: two switches for the map and Live Aboard, in Settings and in Live Aboard's Views menu (PadSpan Pro) | `works` | 4 | 4 |  |
| P0426 | The director: on the sidebar, Live Aboard flies to a doorbell that rings, a door that opens, a sensor that goes off or an alarm, shows a card with a camera's snapshot, then goes home (PadSpan Pro) | `works` | 4 | 7 |  |
| P0427 | Edit: the 3D editor's draft, where nothing is stored until Save, with Undo, Redo, Discard and Done (PadSpan Pro) | `works` | 4 | 11 |  |
| P0428 | Edit: Door, Window and Doorway, drawn along a wall by a press and a drag or by a tap on its two ends, with the length in 5cm steps | `works` | 4 | 9 |  |
| P0429 | Edit: an opening's sheet, with a door's height, Type, hinge, swing, Shown and Follows, a window's Sill and Head, a doorway's Over it, a drag of an end to change the width, and Delete | `works` | 4 | 10 |  |
| P0430 | Doors and windows drawn in 3D go with their room when Mapping, Layout moves or reshapes it and Save corrections is pressed | `works` | 4 | 3 |  |
| P0431 | Edit, Heights: tap a device and set its height with the slider or a spot for its kind, Reset to default, and What is this? for a light's kind | `works` | 4 | 11 |  |
| P0432 | Edit, Heights: Move it, which puts a placed device at a tap on its floor, with boxes for its place, turn and size by number, a drag over the floor, and the wheel to turn and scale it | `works` | 4 | 8 |  |
| P0433 | Edit, Strip: lay out where an LED strip, a valance, a cove or a string of lights runs, by a draw along the walls or Round this room, Under, Behind or Top edge of a piece, or Along a rail, with its height and the way it shines | `works` | 4 | 13 |  |
| P0434 | Edit, Plans: the button that opens the experimental Plans tool in the 3D editor, where kept suggestions go into the editor's draft | `works` | 4 | 7 |  |
| P0435 | Mapping, Furnish: a tab beside the Atlas builder that opens the 3D house in the furniture tool, with Build, Save, Undo and the flows (PadSpan Pro, Live Aboard on, Advanced mode) | `works` | 4 | 9 |  |
| P0436 | Furnish, Build: add a piece of furniture or a device from the menu, placed in the room under the view's centre, with its own sliders and colours | `works` | 4 | 9 |  |
| P0437 | Furniture kinds, seating: sofa, chair, bench and ottoman, with a sofa's Sectional as straight, an L or a U | `works` | 4 | 7 |  |
| P0438 | Furniture kinds, rooms: bed, table, desk, dresser, shelf, wardrobe, nightstand, TV, lamp, rug and plant | `works` | 4 | 7 |  |
| P0439 | Furniture kinds, kitchen and bathroom: base, wall and tall cabinets, sink, hob or cooker, dishwasher, fridge, toilet, basin, bath and shower | `works` | 4 | 5 |  |
| P0440 | Furniture kinds, devices: washer, dryer, robovac dock, radiator, fan, speaker, mower dock, car and car charger | `works` | 4 | 5 |  |
| P0441 | Furniture kind Box: a plain box of any size, whose Shape can be corner, a triangle seen from above for a mass that fills a room's corner | `works` | 4 | 3 |  |
| P0442 | Furnish, Build, Room sets: furnish a whole room in one tap as Kitchen one wall, Kitchen L-shaped, Bathroom, Bedroom, Living room, Dining room or Office | `works` | 4 | 7 |  |
| P0443 | Furnish, Build: the starter set, ready-made pieces that are offered with no library and no network | `works` | 4 | 3 |  |
| P0444 | Furnish: move a piece by a drag across the floor, where its back snaps to the walls and two short lines show the distance to the nearest walls, or by the arrow keys and the bracket keys | `works` | 4 | 5 |  |
| P0445 | Furnish: a piece's panel, with its label, size, its builder's settings, colours, Turn, Floor up and down, Height in room, exact X, Y, Height and Angle, Stand on what's under it, Hang on wall, Duplicate and Delete | `works` | 4 | 9 |  |
| P0446 | Furnish: fit warnings on a piece that does not fit, such as through a wall, in another piece, or in a door's swing | `works` | 4 | 4 |  |
| P0447 | Furnish, Build, House, Stairs: a staircase with its Shape, Style, Rail and the floor that it goes up to, which opens a hole in that floor | `works` | 4 | 10 |  |
| P0448 | Furnish, Build, House: Stairs in stair rooms, a first guess of a staircase for each room that is named for stairs, has none yet and has a floor above | `works` | 4 | 4 |  |
| P0449 | Furnish, Build, House: Read stairs off the plans (AI), the button in Furnish that adds the stairs the AI finds, unsaved | `works` | 4 | 4 |  |
| P0450 | Furnish: This is a device, which links a piece to a Home Assistant entity so that the piece behaves like it (a lamp glows, a TV lights up, a fan turns, a washer shakes, a robovac leaves its dock, a radiator glows) | `works` | 4 | 9 |  |
| P0451 | Furnish: Floors and walls, a room's panel for its floor material and colour, its wall colour, one wall's own colour, and the floor's outside wall colour | `works` | 4 | 11 |  |
| P0452 | Furnish, Floors and walls: Read the floor from a photo, where the AI Task says what the floor is made of and its colour, and sets both | `works` | 4 | 5 |  |
| P0453 | Furnish, From a photo: photograph a real piece and the AI Task fills in its kind, style, colours and sizes, after one real measurement | `works` | 4 | 12 |  |
| P0454 | Furnish, Library: browse, search, filter and sort the furniture that other PadSpan houses shared, place a piece, and report one (Shared library on, PadSpan Pro) | `works` | 4 | 9 |  |
| P0455 | Furnish, Share: share a piece's shape, sizes, colours and details to the library after the terms are accepted, send new details for it later, and withdraw each shared piece from Settings | `works` | 4 | 10 |  |
| P0456 | Furnish, Library: Show the imported Sweet Home 3D models, which lists each imported library's real 3D models with their licence and creator, to search and to place | `works` | 4 | 11 |  |
| P0457 | Furnish, Import: bring in the doors, windows, furniture and stairs of a Sweet Home 3D file (.sh3d), after a preview where a person picks what to keep | `works` | 4 | 10 |  |
| P0458 | Furnish, Import from a phone's room scan (.usdz or .json): a RoomPlan scan's doors, windows, doorways, furniture and stairs, with RoomPlan import on in Settings, Features | `works` | 4 | 5 |  |
| P0459 | Furniture from scans: where the furniture stood when a phone scanned the room shows as guides in the 3D view, and Furnish offers a guess and Size to the scan | `works` | 4 | 6 |  |
| P0460 | Furnish, Robovac map: the robovac's map shows faintly under the house with the shapes that it drove round as dashed outlines, and a tap on an outline says what it likely is and places it as that kind | `works` | 4 | 14 |  |
| P0461 | Furnish: rugs from the robovac, where each carpet that the robovac's carpet sensor found is offered as a rug where it lies, named by the robovac | `works` | 4 | 5 |  |
| P0462 | Furnish, Build: Doorways and openings, which cuts into the walls each way from one room to the next that the robovac's map names or that the robovac drove through | `works` | 4 | 6 |  |
| P0463 | Furnish, Build: Floors from the robovac, which gives each room with no floor chosen the floor type that the robovac's app keeps for it | `works` | 4 | 6 |  |
| P0464 | Furnish, Floors from the robovac: the robovac's photos of what it finds on the floor go to the AI Task at a press of Send, to read each room's floor material and colour | `works` | 4 | 7 |  |
| P0465 | Furnish, People & devices: each Home Assistant person gets a figure made with sliders or from a photo, and a pick of the phones and tags that they carry | `works` | 4 | 9 |  |
| P0466 | A person's figure, Simple or Lifelike: a lifelike figure has a shaped body, a sculpted head with a painted face, one of six hair cuts, clothes, a beard, glasses or a cap, and walks on its legs | `works` | 4 | 8 |  |
| P0467 | Hold a person in Live Aboard: a card to change their figure where they stand, with the figure walking beside its settings, Save and Remove | `works` | 4 | 9 |  |
| P0468 | Furnish, People & devices: a look for a beacon or a receiver, so a tag or a receiver stands in the 3D house as its own small model | `works` | 4 | 5 |  |
| P0469 | The action padspan_ha.house_import fills the 3D house: it can set each light's kind for Live Aboard and write Live Aboard entries from one plan file | `works` | 1 | 4 |  |
| P0470 | Traceback, Share a replay: turn the chosen stretch into a clip of 10 to 30 seconds of people who move through the house, with names and rooms made anonymous, saved in the browser | `works` | 4 | 11 |  |
| P0471 | The sample house in 3D: Sample mode shows a made-up house with its 3D pieces, and each change to it is refused | `works` | 4 | 3 |  |
| P0472 | Carries: which phones and tags each person carries, which place the person in Live Aboard and on the Atlas | `works` | 4 | 6 |  |
| P0473 | Live Aboard on a wall screen: it rests on the home view, has its own Look and one Rooms menu, opens on Edgecut when that is ticked, and leads to no page outside the wall | `works` | 4 | 10 |  |

## mapping

The rows are in `mapping.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0474 | Stored floor plans: each plan keeps its name, its floor, its picture, its receiver pins, its beacon pins, its traced rooms and its notes, and the picture is a PNG file in the config folder | `works` | 1 | 9 |  |
| P0475 | Stored house fabric: each room's shape in metres on its floor, the position and height of each receiver, pinned beacon and placed device, each signal wall, and a history of the changes | `works` | 1 | 7 |  |
| P0476 | Stored model of the house: each plan's placement in metres, the one metre scale of the house (world gauge), the floor heights and each room's own details | `works` | 1 | 14 |  |
| P0477 | Upgrade of an older house: placements that came from a floor plan photo become placements in metres, once, after an automatic backup | `works` | 1 | 11 |  |
| P0478 | Coming from PadSpan Bright: Health offers a one-time import of a house built in PadSpan Bright, which backs up first and refuses a house that is not empty | `works` | 1 | 7 |  |
| P0479 | Stored sub-zones: each named shape inside a room, such as a bed, a couch or a desk, with its margins and its presence sensor | `works` | 1 | 4 |  |
| P0480 | Stored plan AI sessions and the AI read count: what the AI suggested on each plan, what a person said of it, and each read sent to the AI Task by month | `works` | 1 | 6 |  |
| P0481 | Floor plan pictures stay private: only a signed-in person can load a plan's picture, through a signed link that lasts 24 hours | `works` | 2 | 5 |  |
| P0482 | A receiver has one place, in metres, and its pin on each plan follows that place | `works` | 2 | 5 |  |
| P0483 | Signal walls count in positioning: a wall between a device and a receiver takes its loss in dB off the signal, and a Metal door or window loses its loss while its sensor says open | `works` | 2 | 5 |  |
| P0484 | Sub-zone entities: for each sub-zone, a binary sensor that is on while a named device is in it, and a sensor that names who is in it | `works` | 3 | 5 |  |
| P0485 | Action padspan_ha.house_import: an administrator writes a whole house's maps, floor heights, rooms, walls, open edges, light spots and Live Aboard pieces from one JSON plan file, with a dry run by default | `works` | 3 | 7 |  |
| P0486 | The Mapping screen: a header with Refresh and Setup, and the tabs Library, Upload, Edit, Line up floors, Layout, Excluded, Atlas builder, Export and Help; Basic shows Library and Upload only | `works` | 4 | 8 |  |
| P0487 | Library tab: the floor plans by floor, each with a thumbnail, its size in pixels, its floor, its receiver count, when it was updated, its placed size in metres, Open and Delete, and + Add a floor | `works` | 4 | 8 |  |
| P0488 | Library: Compare Maps, which rates how well the floors line up from the rooms that two plans share, in metres | `works` | 4 | 4 |  |
| P0489 | Library: Delete a floor plan, with Migrate data to another plan on the same floor, an option to extend that plan's picture, and Revert migration for 10 minutes | `works` | 4 | 7 |  |
| P0490 | Library: a moved plan's line, which says that rooms, receivers, points, devices, walls, beacons or zones stayed where they were, with a list to tick and Move ticked with the plan | `works` | 4 | 5 |  |
| P0491 | Library: This plan's size looks wrong, and Correct the plan from this scan, which sets a plan's scale and a room's outline from a LiDAR room scan after a preview | `works` | 4 | 9 |  |
| P0492 | Library: line a room scan up with its plan by hand, by dragging, turning and stretching the plan over the scan or by tapping tie points on both pictures | `works` | 4 | 6 |  |
| P0493 | Upload tab: Upload a floor plan from a picture, with Floor (from HA), Map name, Max size, a crop by dragging on the preview, This is my own sketch, and Upload & Convert | `works` | 4 | 8 |  |
| P0494 | Upload tab: a PDF as the floor plan, with a page choice for a PDF of several pages; the page is drawn as a picture in the browser | `works` | 4 | 5 |  |
| P0495 | Set this plan's scale now: after an upload, click both ends of a known length, type Its length, optionally Add a length the other way, and Save the scale; a plan with none shows No scale yet with Measure | `works` | 4 | 7 |  |
| P0496 | Edit tab, Measure tool: Reference Distance Calibration, which takes one or two measured lengths, checks the picture's aspect and saves the plan's scale | `works` | 4 | 7 |  |
| P0497 | Settings, Appearance: Units: Show lengths in feet and inches, for Mapping's measuring and the rooms helper | `works` | 4 | 4 |  |
| P0498 | No floor plan? Ways to get one: a card on the upload step that lists six ways, from a drawing that you already have to a blank floor | `works` | 4 | 6 |  |
| P0499 | Import a plan from another app: an Easy Floorplan card's YAML, a DXF from a CAD program, or a Floorplanner export becomes a plan drawn to scale, with its rooms as outlines to assign | `works` | 4 | 9 |  |
| P0500 | Scan the floor with an iPhone or iPad: a room scan file (DXF, USDZ or RoomPlan JSON) becomes a plan to scale, placed in the room that it is of | `works` | 4 | 9 |  |
| P0501 | Guide me step by step: the room scan's steps one screen at a time on the phone, with a check that the phone has LiDAR, an address to send to another person, and a return to the step after the scanning app | `works` | 4 | 7 |  |
| P0502 | Start from a blank floor: type the floor's width and depth, choose its floor and Make the blank floor, an empty plan of that size with a line every metre | `works` | 4 | 4 |  |
| P0503 | Start with a rough house from your Home Assistant rooms: Show what it will make, then Make the rough house, one blank plan for each empty floor with one square box for each area | `works` | 4 | 8 |  |
| P0504 | Edit tab: one plan with its picture, a Map and Floor choice, the tools Measure, Rooms, Receivers, Signal walls and Sub-zones, and Save Layout or Revert for the draft | `works` | 4 | 9 |  |
| P0505 | Edit tab, Receivers tool: the Live BLE Receivers list with Add and Edit, a pin to drag to where the receiver is mounted, Add Receiver, Undo, a label, a room and Delete receiver | `works` | 4 | 8 |  |
| P0506 | Edit tab, Receivers tool: the selected receiver's Height above floor (m), with Save height | `works` | 4 | 4 |  |
| P0507 | Edit tab, Receivers tool: Suggest Placement, which marks a Recommended zone on the plan where a new receiver would help most | `works` | 4 | 5 |  |
| P0508 | Edit tab, Rooms tool: choose a Home Assistant room, click each corner of its outline on the plan, and Finish outline, with Undo point, Clear boundary and Straighten edges | `works` | 4 | 10 |  |
| P0509 | Edit tab, Rooms tool: type a room name and Add to Home Assistant, which makes the room a Home Assistant area from the plan | `works` | 4 | 4 |  |
| P0510 | Edit tab, Rooms tool, on a plan from a file or a scan: Use the outline the file gives a room, or Use a scanned outline instead and click inside one | `works` | 4 | 4 |  |
| P0511 | Edit tab, Signal walls tool: pick a Material, click along the wall and finish it; the list Walls on this floor has Delete for each wall, Delete all walls on this floor, and Enclose (3dB walls) | `works` | 4 | 8 |  |
| P0512 | Edit tab, Signal walls tool, Open edges: Open edge: tap a room edge, Open all edges and Remove open edges, for rooms with no wall between them, and a Railing choice on each open edge | `works` | 4 | 7 |  |
| P0513 | Edit tab, Signal walls tool: Door on a wall's row (Mark a door/window on this wall), with two clicks for its ends, a Linked sensor, a Door/window material, Create door/window, and Invert for a sensor that reports backwards | `works` | 4 | 7 |  |
| P0514 | Edit tab, Sub-zones tool: draw a bed, a couch or a desk inside a room, name it, give it a presence sensor, and Delete it | `works` | 4 | 7 |  |
| P0515 | Edit tab: Trim Image and Rotate Image, which change the plan's picture and keep its receivers and rooms in place, and Re-upload picture for a plan that came back from a backup without one | `works` | 4 | 6 |  |
| P0516 | Floor Heights card: for each floor, Floor↕ (m) from one finished floor to the next and Base elevation (m), with the height In use, and Save Floor Heights | `works` | 4 | 5 |  |
| P0517 | Line up floors tab: Floor Assignment & Ceiling Heights, one row for each plan with its HA Floor, Floor level, Ceiling (m), Show and Save | `works` | 4 | 6 |  |
| P0518 | Line up floors tab: Alignment Overlay, where a Target plan is dragged, scaled and turned over a fixed Reference plan, and Save Alignment keeps its place | `works` | 4 | 8 |  |
| P0519 | Line up floors tab: Point Align, where the same real point is clicked on both plans, three pairs or more, then Compute, a Preview with the fit rated Excellent, Fair or Poor in metres, and Apply | `works` | 4 | 8 |  |
| P0520 | Line up floors tab: Suggest a fit, which places the Target over the Reference from the rooms traced on both, to check and then save | `works` | 4 | 4 |  |
| P0521 | Line up floors tab: Tie-ins, saved alignment checks between two plans, with + Tie-in, a warning Alignment Conflicts Detected with Average & Save or Override & Save, and Emergency Recovery | `works` | 4 | 6 |  |
| P0522 | Line up floors tab: Tilted map preview of all the plans stacked by level, with a Floor focus, Floor spacing, L/R, Save, Reset, a Room List and Persistent pins | `works` | 4 | 6 |  |
| P0523 | Line up floors tab: the stale receivers button, which lists the receivers on the plans that Home Assistant no longer hears and removes nothing | `works` | 4 | 3 |  |
| P0524 | Layout tab: Room and receiver layout, in metres, one floor at a time, where a click selects a room, a drag moves it, and Save corrections or Discard changes ends the draft | `works` | 4 | 7 |  |
| P0525 | Layout tab: draw and reshape rooms in metres with no picture: + Add room by name, drag a corner, add or remove a corner, a circle room's centre and radius, Straighten edges and Delete | `works` | 4 | 8 |  |
| P0526 | Layout tab: a group of rooms (Shift-click) moves, scales and turns as one, with its walls, and Merge into one puts one outline round two or more rooms | `works` | 4 | 6 |  |
| P0527 | Layout tab: a selected room's own height (Rises to (m), Set height) and Split level, its floor up or down against the rest of its floor | `works` | 4 | 4 |  |
| P0528 | Layout tab: receivers and pinned beacons in metres: drag one to move it, Add a receiver for a receiver with no place yet, and Remove for one that Home Assistant no longer lists | `works` | 4 | 6 |  |
| P0529 | Layout tab: signal walls in metres: drag a wall's points to reshape it, and Delete a wall | `works` | 4 | 3 |  |
| P0530 | Layout tab: the Layout choice between Saved layout, Map placements, Blended and Imported, with Commit this layout, Load into the layout editor and Update from map | `works` | 4 | 9 |  |
| P0531 | Layout tab: the Map placements table, each plan with where it is Placed at, and Show or Hide to draw the plan's picture and outline on the canvas | `works` | 4 | 3 |  |
| P0532 | Layout tab: What-if receiver, a ghost receiver to drag over the floor, with a score of how much it would help to tell adjacent rooms apart | `works` | 4 | 4 |  |
| P0533 | Layout tab: Show occupancy, a badge on each room that compares who Bluetooth places there with the room's occupancy and motion sensors | `works` | 4 | 2 |  |
| P0534 | Rooms that lie over each other are said: Edit and Layout name two rooms that overlap, because the walls between them cannot be drawn | `works` | 4 | 4 |  |
| P0535 | Layout tab: Import floorplan (.sh3d), which reads the rooms of a Sweet Home 3D file as a candidate layout for this floor, to check and edit before a commit | `works` | 4 | 6 |  |
| P0536 | Layout tab: Import floorplan from an Apple RoomPlan scan (.usdz or .json), with RoomPlan Import on in Settings, Features | `works` | 4 | 4 |  |
| P0537 | Layout tab: Import from a robovac, which previews a robot vacuum's map from a Valetudo file, its address or its map camera, and Add as a new map makes a floor plan with its rooms | `works` | 4 | 10 |  |
| P0538 | The robovac's map on a floor that has rooms: Line it up with this floor's rooms, drag, nudge or turn the fit, Link the robovac to this floor (keeps your rooms), and Re-fit the robovac's map after it made a new one | `works` | 4 | 9 |  |
| P0539 | Excluded tab: every entity that the Atlas could show, as Included, Excluded or Undecided, with Include and Exclude for each, a search, and Include all or Exclude all of the results | `works` | 4 | 5 |  |
| P0540 | Atlas builder tab: the Atlas's map inside Mapping with the build tools on it, a Guide me tour, an Editing or Preview badge, and a checklist of placed and unplaced devices | `works` | 4 | 9 |  |
| P0541 | Atlas builder tab: place a light or another device where it really is, by a drag or by tapping the map through a queue, then Save or Discard the placements | `works` | 4 | 9 |  |
| P0542 | Atlas builder tab: a light's inspector with its shape, colour, size, rotation and height, the Transform handles on the map, and Apply look to selection | `works` | 4 | 7 |  |
| P0543 | Atlas builder tab: a door or window circle on the map, which links a door or window sensor to the nearest wall, with its opener, its lock, Steel and Invert | `works` | 4 | 7 |  |
| P0544 | Export tab: download one plan as its PNG picture, as an SVG of its rooms and receivers, as a combined PNG, and the whole building as a tilted SVG or PNG | `works` | 4 | 6 |  |
| P0545 | Export tab: Map Data Backup (JSON), Backup All Maps with their pictures and placements in one file, and Restore from Backup, which adds the plans whose names the house does not have | `works` | 4 | 5 |  |
| P0546 | Help tab: an in-app manual of the lighting product and of building the map, in sections with steps and notes | `works` | 4 | 4 |  |
| P0547 | Setup Wizard: one floor plan at a time through Upload, Set the scale, Draw the rooms, Floor heights and Place the receivers, with chips to jump between steps, Back, Skip for now, Next and Exit setup | `works` | 4 | 8 |  |
| P0548 | Setup Wizard, Finish: a summary of the plan, Put it on the map, which adds the rooms and receivers that the map of the house does not have yet, then the next-step button, + Set up another floor and Done | `works` | 4 | 8 |  |
| P0549 | The Setup page: the house's setup as a list of steps with a count and a bar of dots, each marked Done, Next, To do or Skipped, with Start, Continue, Open, Change and Skip for now, and a bar Back to Setup over each tool | `works` | 4 | 12 |  |
| P0550 | Put my receivers in their rooms: one press puts each receiver whose room has an outline in the middle of that room, says what it placed and what it could not, and Undo takes them back | `works` | 4 | 5 |  |
| P0551 | Let Claude draw your rooms (experimental): the offer, as a card on the Overview with Not now and Don't ask again, a row in Getting started, and a line in Setup and in the wizard's scale and rooms steps | `works` | 4 | 6 |  |
| P0552 | Let Claude draw your rooms: the Connect Claude screen, which checks Home Assistant's Anthropic AI Task, its model and its credit with one tiny read, and offers Use it for PadSpan | `works` | 4 | 6 |  |
| P0553 | Let Claude draw your rooms: the plan's scale, from a length that the person measures on the plan or from a printed dimension that Claude reads, with Check the scale and an undo | `works` | 4 | 7 |  |
| P0554 | Let Claude draw your rooms: Claude reads the floor's plans twice, a check list shows each room over the plan to join, rename, tick or link to a Home Assistant area, and Save keeps the rooms with a backup and an undo | `works` | 4 | 10 |  |
| P0555 | Add data via plans (experimental): Live Aboard's Plans tool, where the AI Task reads the placed floor plans for stairs, railings and lights and lists each find to keep, correct or mark wrong | `works` | 4 | 9 |  |
| P0556 | Build from plans (experimental), Line up plans: Claude reads printed dimensions on a floor's plans and proposes each plan's place and scale, which a person accepts item by item | `works` | 4 | 8 |  |
| P0557 | Build from plans (experimental), Rooms from plans: Claude reads each plan twice and proposes room outlines, doors, windows and stairs, checked against the calibration spots before a save | `works` | 4 | 5 |  |
| P0558 | Stairs from your floor plans: Furnish's Read stairs off the plans (AI), where the AI Task looks for the stairs on each placed floor plan and adds what it finds, unsaved | `works` | 4 | 5 |  |
| P0559 | Settings, AI: Your AI, with the AI Task and the Backup AI task, and What it does for you, a switch for each AI feature | `works` | 4 | 7 |  |
| P0560 | Settings, AI: Every read PadSpan sent to your AI this month, with an estimated cost for Claude, Your monthly credit, US$ and one notification a month when the estimate passes a share of it | `works` | 4 | 5 |  |
| P0561 | Settings, AI: Ask your voice assistant where someone is, a row marked COMING SOON | `broken` | 4 | 2 | Not built. The legacy row is marked as coming soon. |
| P0562 | Health: the layout checks, with Layout active, Room layout by floor, a pass count by phase, and tables of the receiver positions, the room geometry and the receiver to room mappings in metres | `works` | 4 | 8 |  |
| P0563 | Health, layout actions: Resync Receivers, which rebuilds the receivers that came from Home Assistant, and Reset Spatial Model, which clears every receiver position, beacon position and wall after a backup | `works` | 4 | 5 |  |
| P0564 | Settings: Room and receiver layout source, a choice between Follow Home Assistant areas and Standalone, use the saved layout | `works` | 4 | 3 |  |
| P0565 | Settings: GPS Bridge, the layout's Origin latitude, Origin longitude and Bearing, and North for the 3D house, which is the same bearing | `works` | 4 | 5 |  |
| P0566 | A sub-zone from a Live Aboard furniture piece: one command makes a sub-zone over a piece's footprint, such as a bed | `broken` | 2 | 2 | Built as a command with no screen. The command acts, so it keeps its legacy name. |

## presence

The rows are in `presence.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0567 | Stored device labels: the name that a person gives a Bluetooth device, kept for each address or stable key | `works` | 1 | 8 |  |
| P0568 | Stored device identity registry: each physical device keeps one fixed PadSpan ID, with its label and each address or key that belongs to it | `works` | 1 | 6 |  |
| P0569 | Stored object history: each device that PadSpan heard stays in the list for 1, 2, 7 or 14 days, and a named device never expires | `works` | 1 | 5 |  |
| P0570 | Stored movement history: the last 500 room changes of all devices, kept for 7 days | `works` | 1 | 5 |  |
| P0571 | Stored lost and found: each tracked device's last confirmed room and its time, never reset until a person forgets it | `works` | 1 | 5 |  |
| P0572 | The followed devices list, kept on the server so that every screen follows the same devices | `works` | 1 | 7 |  |
| P0573 | Stored Follow alert settings for each device: the email address, the notify target, and which changes send an alert | `works` | 1 | 4 |  |
| P0574 | Stored guest tags and guest stays: which tags are guest tags, who has each one, and the report of each finished stay | `works` | 1 | 4 |  |
| P0575 | The Bluetooth feed: PadSpan takes every advertisement that Home Assistant's Bluetooth hears, from each ESPHome proxy, Shelly and local adapter | `works` | 2 | 10 | The reseed stays with both settings. A new install starts with the interval at 0. An upgraded home keeps its value, or 5s when it stored none (decision D2). |
| P0576 | Receivers over MQTT (experimental, off by default): ESPresense nodes, and Tasmota devices with Bluetooth | `works` | 2 | 11 |  |
| P0577 | Each receiver's name and room come from its Home Assistant device and that device's area | `works` | 2 | 8 |  |
| P0578 | One live snapshot of every device, room and receiver, which each screen reads with live_snapshot | `works` | 2 | 13 | The data stays, and the way changes: each screen gets it as a stream of topics, and no screen polls (goal 3 and section 6 of CONVERSION_PLAN.md). |
| P0579 | Private address (IRK) resolution: a phone or watch that changes its Bluetooth address stays one device once PadSpan holds its key | `works` | 2 | 9 |  |
| P0580 | A beacon is known by its iBeacon ID, and several beacons that send one ID become separate devices | `works` | 2 | 7 |  |
| P0581 | One row for one device: PadSpan joins the addresses and the Home Assistant entries of one device, and never joins a device that a person named, pinned or follows by a guess | `works` | 2 | 8 |  |
| P0582 | MAC Rotation Bridging (experimental, off by default): a named AirTag or other Find My tag keeps its name, room and history when it changes its address | `works` | 2 | 8 |  |
| P0583 | A name follows a device whose address changed: the device's row asks This looks like the same device, with yes and no, and a link can be undone | `works` | 4 | 6 |  |
| P0584 | What a device is: its maker, its type and How we know, worked out from what it sends | `works` | 2 | 10 |  |
| P0585 | Ignore device: a device that a person ignores leaves PadSpan, and the Ignored devices list gives Stop ignoring for each one | `works` | 4 | 7 |  |
| P0586 | A big Bluetooth crowd: past 2000 strangers the live update leaves out the ones not heard for 15 minutes, and a screen that lists them asks for them when it opens | `works` | 2 | 7 |  |
| P0587 | Rooms with no floor plan: a device goes to the room whose receiver hears it best | `works` | 2 | 9 |  |
| P0588 | Positions between receivers: with three or more receivers placed on a plan with a scale, PadSpan solves a device's place and takes the room whose outline holds it | `works` | 2 | 10 |  |
| P0589 | The room decision is smoothed: a filtered signal for each receiver, then a vote over the Room Change Delay, so a still device does not flip between rooms | `works` | 2 | 11 | The smoothing and the vote stay, with the window as the delay over the poll interval. The poll interval's default becomes 1s, where the legacy default is 5s (decision D13). |
| P0590 | The floor decision: a device changes floor on evidence and never on a gap in the data, with an optional floor choice by the house's own test | `works` | 2 | 7 |  |
| P0591 | Stay put (off by default): while a device's signal has not changed beyond each receiver's own noise, one swing does not move it to another room or floor | `works` | 2 | 3 |  |
| P0592 | Home or away: a device reads away after the Away timeout (5 minutes by default), and Things keep their room holds a thing that nobody carries in its last room for up to 48 hours | `works` | 2 | 8 |  |
| P0593 | Honest accuracy options (all off by default): Unsure holds and marks a room that too few receivers hear, and Sensor fusion lets motion and occupancy sensors break a near-tie between rooms | `works` | 2 | 5 |  |
| P0594 | Ripple motion as room evidence: the Ripple integration's motion sensors count as evidence for their rooms | `works` | 2 | 4 |  |
| P0595 | Outside by coverage: a device that every indoor receiver hears faintly goes to the best outdoor receiver's area | `works` | 2 | 4 |  |
| P0596 | Signal map positioning (off by default): devices are placed on a map of what each receiver hears at each half-metre cell, where enough was measured | `works` | 2 | 6 |  |
| P0597 | The presence poll keeps Home Assistant responsive: one device that fails does not stop the others, a slow cycle never runs twice, and the CPU mode sets where the work runs | `works` | 2 | 6 | The room work never runs on Home Assistant's loop, because the engine is a process of its own (decision D12). |
| P0598 | Suspend All Databases (60 min): rooms come from the live signals alone for a test, with a banner on the Overview and the Live Tracker and Resume Normal | `works` | 4 | 7 |  |
| P0599 | Events padspan_device_arrived and padspan_device_departed: Home Assistant gets an event when a named device arrives or leaves | `works` | 3 | 6 |  |
| P0600 | Automations card in Settings: simple rules that turn a light, switch, scene or script on or off when a named device arrives or departs | `works` | 3 | 5 |  |
| P0601 | An area that a person renames in Home Assistant is renamed in every PadSpan store, after an automatic backup | `works` | 2 | 5 |  |
| P0602 | Rooms are Home Assistant's areas and floors are Home Assistant's floors: PadSpan reads both and stacks the floors bottom-up | `works` | 2 | 7 |  |
| P0603 | The people count: an estimate of how many people are in the building, from person entities, phones with a key, unclaimed phones and room sensors, never a count of devices | `works` | 2 | 9 |  |
| P0604 | Hearing less than usual: PadSpan notices a receiver that hears far fewer Bluetooth messages than normal for over 10 minutes while the others are fine | `works` | 2 | 4 |  |
| P0605 | A guest stay runs by itself: the poll follows the lent tag room by room, sends the arrive, leave and off-limits notices, and ends the stay at its planned time or after a week unheard | `works` | 2 | 8 |  |
| P0606 | PadSpan HA in Home Assistant's sidebar: the whole panel on one page, with an option that shows it to administrators only | `works` | 4 | 11 |  |
| P0607 | The menu: each screen in a main list under the headings Live, Build, Diagnose and Internals, the rest under More tools, and on a phone a bar along the bottom with More | `works` | 4 | 11 |  |
| P0608 | The mode button: Basic, Advanced or Dev, which this browser remembers, and in Basic a link to an expert screen opens only one part with a way back | `works` | 4 | 7 |  |
| P0609 | The Data button and the sample house: Live shows the house, Sample shows a made-up house on three floors that refuses each change, and a new install turns to Live at its first receiver | `works` | 4 | 10 |  |
| P0610 | Live data on every screen: the panel asks for new data every 5 seconds, shows how old the data is, and wakes up when its tab comes back | `works` | 4 | 12 | The data stays, and the way changes: each screen gets its updates as a stream, and no screen polls (goal 3). The top bar still shows how old the data is. |
| P0611 | The status dot in the top bar: it shows only when something is wrong, red or amber with a count, and a click opens Health | `works` | 4 | 7 |  |
| P0612 | The address holds the page: a link with ?view=, ?tab=, ?follow= or ?room= opens that page, and the browser's Back button works inside the panel | `works` | 4 | 7 |  |
| P0613 | A kiosk link, ?kiosk=1, hides PadSpan's menu for a tablet, and the Hide HA button hides Home Assistant's own sidebar in this browser | `works` | 4 | 5 |  |
| P0614 | The panel's look, language and help: the themes and the panel style, the panel in English, German, French and Dutch, the ? beside each heading, and the Training screen | `works` | 4 | 14 |  |
| P0615 | One way for questions, tables, ages and errors on every page: questions in the panel's own dialog, tables that sort on a click, ages that count up, and a warning before a reload drops a draft | `works` | 4 | 12 |  |
| P0616 | Details dialogs: a click on a device, a room or a receiver opens everything PadSpan knows about it, with its actions | `works` | 4 | 12 |  |
| P0617 | Overview, Who's where now: before any room is drawn, a card lists each room that the receivers cover and who is in it, with Set room, Track, Make it a map and Preview a finished house | `works` | 4 | 10 |  |
| P0618 | Overview, the house map: the floors stacked as a Tilted map with rooms, receivers and devices, the controls Floor spacing, L/R, Fit to screen, Save and Reset, and a Flat map from straight above | `works` | 4 | 18 |  |
| P0619 | Overview, the counts and lists: Basic shows the Quiet tick, four counts and Your home; Advanced adds cards for Rooms, Objects, Bluetooth receivers and Calibration with their full lists | `works` | 4 | 12 |  |
| P0620 | The Occupancy screen and the Overview's People in building card: the people count, how it was reached, and Record the real count | `works` | 4 | 10 |  |
| P0621 | Overview advice: the Location checks line for an administrator, the Improve accuracy card, and at most one quiet tip a day about a feature that the house does not use | `works` | 4 | 10 |  |
| P0622 | Setup: the steps from a floor plan to a calibrated map in order, with the Overview's Getting started card and the first-run question What do you want PadSpan for | `works` | 4 | 17 |  |
| P0623 | Live Tracker: the live map on its own, as large as the screen allows, with search, counts, recent moves and Tracked Devices | `works` | 4 | 13 |  |
| P0624 | Follow: pick one phone or tag and see its room, its floor, when it was last heard, a Location map of the rooms, its Movement log and its Movement Alerts | `works` | 4 | 11 |  |
| P0625 | Follow, Locate: which way to walk to find the followed device, room by room, from the device that you carry (PadSpan Pro or the Presence insights add-on) | `works` | 4 | 7 |  |
| P0626 | Devices screen: All Devices, By Room and Registry, the lists of every device that PadSpan tracks or hears, where a person names devices and merges duplicates | `works` | 4 | 12 |  |
| P0627 | Presence screen (for experts): find the rooms that an object id is mapped to, and see the devices that each receiver hears now | `works` | 4 | 6 |  |
| P0628 | Receivers screen: every receiver in one table with its room, floor, plan, height, signal adjustment, status, devices now and last heard, and Problems only | `works` | 4 | 9 |  |
| P0629 | Rooms screen: every room with its colour, outline, ceiling height, split level, kind of space, receivers, who is in it now and its lights | `works` | 4 | 9 |  |
| P0630 | Guests screen: make a tag a guest tag, Lend to a guest, see who is Staying now, Tag returned, and the Past stays with their reports; the Atlas lists the visitors in its lower left corner | `works` | 4 | 10 |  |
| P0631 | Phone tracking: Settings, Phone Tracking with Track this phone and Stop tracking, the Track your phone wizard with its three paths, and the Private BLE keys (IRK) card with Add IRK and Auto-Detect IRKs | `works` | 4 | 18 |  |
| P0632 | Insights, in Traceback: Time in Room and Peak Concurrent Occupancy for the last 1, 3 or 7 days | `works` | 4 | 8 |  |
| P0633 | Busy Times, in Traceback: one box for each room, busiest first, with a 24-hour bar chart (PadSpan Pro or the Presence insights add-on) | `works` | 4 | 5 |  |
| P0634 | History screen: the saved list of room changes (Movement) and this page's own Session Events, opened from Manage, History, Open History | `works` | 4 | 5 |  |
| P0635 | Two views with no way in: the Events view (this page's session events) and the Debug view (the panel's whole state as JSON) | `broken` | 4 | 4 | Not built. The address ?view=events opens Manage → History → Session Events, and ?view=debug opens Diagnostics. |
| P0636 | Forget one device's lost and found record | `broken` | 2 | 2 | Built as a command with no screen. The command acts, so it keeps its legacy name. |

## settings-and-admin

The rows are in `settings-and-admin.json`.

| ID | Feature | Status | Phase | Details | Decision |
|---|---|---|---|---|---|
| P0637 | Stored settings: one store holds every setting, with a default for each key, a merge of the saved values over the defaults at load, and changes of old defaults that run once | `works` | 1 | 12 |  |
| P0638 | Read and save settings: the panel reads every setting with one command and saves one or more keys with one command, which keeps each number in its range and refuses the whole message when one value cannot be stored | `works` | 2 | 8 |  |
| P0639 | Stored PadSpan backups: one file holds the 3 newest backups that a person made and the 3 newest that PadSpan took by itself, with the floor plan pictures inside it | `works` | 1 | 8 |  |
| P0640 | Stored licence state: the key, its end date, the trial mark, this home's token, name and status, the count of the key's homes, the reports warning and the install's own ID, which a restore and a factory reset keep | `works` | 1 | 9 |  |
| P0641 | Stored usage report counters: the counts of the open report window, kept through a restart, with the report's random install ID and the day of the last send | `works` | 1 | 7 |  |
| P0642 | Stored performance runs: each Home Assistant run's start, its clean or unclean end and its worst memory and load values, kept for the usage report | `works` | 1 | 3 |  |
| P0643 | Where PadSpan keeps its data, so that Home Assistant's own backup carries all of it and a move to a new machine brings the house back | `works` | 1 | 7 |  |
| P0644 | The house's data as files to export and import: a short row for features that the finished areas hold in full | `works` | 1 | 5 |  |
| P0645 | The Settings screen: a tab bar with Appearance, Receiver Map, Tracking, Features, AI, Atlas and UI Structure, each tab with a ? that opens its help | `works` | 4 | 7 |  |
| P0646 | Settings in Basic mode: Appearance alone with no tabs, and the buttons Phone Tracking, Usage report and Guest tags, each of which opens one card by itself with one way back | `works` | 4 | 5 |  |
| P0647 | Settings, Appearance: Floors, the list of Home Assistant's floors, and Rooms, a colour for each room beside its floor, with Save floors & room settings | `works` | 4 | 6 |  |
| P0648 | Settings, Appearance: Panel Style, Classic or 2025 | `works` | 4 | 5 |  |
| P0649 | Settings, Appearance: Theme, with Night, Graphite, Ocean, Dusk, High contrast, Light (inverted) and Day | `works` | 4 | 8 |  |
| P0650 | Theme: Follow the sun, which shows Day from sunrise to sunset and the picked theme at night | `works` | 4 | 5 |  |
| P0651 | Settings, Tracking: eight folding sections, each with a ? for its help, and a folded section stays folded in this browser | `works` | 4 | 7 |  |
| P0652 | Settings, Tracking, What the panel shows: the Quiet Mode card, which says whether Quiet is on and opens the Overview, where the Quiet tick switches it | `works` | 4 | 4 |  |
| P0653 | Settings, Tracking, What the panel shows: BLE Advertisement Timeout, the seconds that a device stays listed after its last advertisement | `works` | 4 | 4 |  |
| P0654 | Settings, Tracking, Performance: Presence Poll Interval, the seconds between room updates, with Save | `works` | 4 | 5 | The card stays, with its range of 1s to 60s. The default becomes 1s, where the legacy default is 5s. Decision D13 holds what an upgraded home's stored value becomes. |
| P0655 | Settings, Tracking, Performance: CPU Mode, with Shared, Single core and, where the machine can pin a core, Dedicated core | `works` | 4 | 5 | The setting and each stored value stay. Dedicated core pins the engine process, and Shared and Single core both run it unpinned (decision D12). |
| P0656 | Settings, Tracking, Performance: Low-memory mode, for a machine with 2 GB of memory, which asks before it turns on | `works` | 4 | 7 |  |
| P0657 | Settings, Tracking, Performance: Optimize for scale, the switch for a house with several screens | `works` | 4 | 3 | The switch leaves the Settings screen, and the importer keeps its value. The stream does for every home what the switch turns on (decision D2). |
| P0658 | The performance sampler: while the usage report is on, PadSpan samples the machine's load, Home Assistant's CPU and memory and its own sizes once a minute, and each open screen sends a heartbeat that names its kind of view | `works` | 2 | 10 |  |
| P0659 | Settings, Tracking, Privacy, updates and feedback: Update Check, a switch between Enabled and Disabled | `works` | 4 | 3 |  |
| P0660 | The daily check with the server: once a day PadSpan asks padspan.traks.ca for the newest stable version, first at a random time after Home Assistant starts, and never sooner than 20 hours after the last check | `works` | 2 | 8 |  |
| P0661 | Settings, Tracking, Privacy, updates and feedback: Device makers, a card of text that says how PadSpan names a device's maker and that nothing is sent for it | `works` | 4 | 5 |  |
| P0662 | Settings, Tracking, Privacy, updates and feedback: Enhanced security, a switch that only an administrator can change, with the list What it covers now | `works` | 4 | 4 |  |
| P0663 | With Enhanced security on, each command that changes the home's shared setup refuses a person who is no administrator, and the panel says Only an admin can change this while Enhanced security is on | `works` | 2 | 7 |  |
| P0664 | What a member of the household can always do: open PadSpan and the Atlas, use the lights, change the theme and the choices of their own browser, and give a receiver its room | `works` | 2 | 6 |  |
| P0665 | Commands that only an administrator can run, whatever the settings: backups and the factory reset, phone keys, floor plan changes, the licence, the usage report, the tester sign-up, guest tags, power teams, Vacation Mode and a reload | `works` | 2 | 5 |  |
| P0666 | Settings, Tracking, Privacy, updates and feedback: Who sees PadSpan, with the switch Administrators only | `works` | 4 | 7 |  |
| P0667 | A new install's first steps: it starts with Enhanced security on and the iPhone Setup Path on, shows the sample house until a receiver is heard, and measures the time to its first room and its first calibration point | `works` | 2 | 7 |  |
| P0668 | A quiet tip on the Overview: at most one a day about a feature that this house has and does not use yet, with Show me, Got it and No more tips | `works` | 4 | 9 |  |
| P0669 | Settings, Appearance: Tips, with the switch Show a tip now and then and the list of every tip that fits this house | `works` | 4 | 3 |  |
| P0670 | A tip's quiet line where the Atlas is adjusted: under the Atlas's adjust menu, in its dots menu and on the Settings, Atlas tab | `works` | 4 | 4 |  |
| P0671 | The tips' order comes with the update check's answer: among tips that fit this house equally well, the feature most used by the installs that send the usage report comes first | `works` | 2 | 3 |  |
| P0672 | The first-run question What do you want PadSpan for?: a card on a new install's Overview, for an administrator, with four answers to tick and Skip | `works` | 4 | 7 |  |
| P0673 | After the first-run answer, a Next steps card on the Overview that names the first steps for what the person chose, and a line when a step cannot open in the sample house | `works` | 4 | 3 |  |
| P0674 | Settings, Appearance: What do you want PadSpan for?, the same four answers to change later | `works` | 4 | 3 |  |
| P0675 | Settings, Tracking, Privacy, updates and feedback: Help improve PadSpan, the opt-in switch of the usage report, which a free licence holds on and which asks first on a key used on more than two homes | `works` | 4 | 6 |  |
| P0676 | Help improve PadSpan: Preview what would be sent, which shows the report exactly as it stands with its size and address, or the reason it would be refused | `works` | 4 | 5 |  |
| P0677 | Help improve PadSpan: New anonymous ID, which replaces the report's install ID with a new random one | `works` | 4 | 3 |  |
| P0678 | Help improve PadSpan: Send a report now, which sends one report at once while the report is on | `works` | 4 | 4 |  |
| P0679 | Where you heard of PadSpan: one optional question, asked once with Skip, and a picker on the usage report's card | `works` | 4 | 4 |  |
| P0680 | The panel asks about the usage report once, on the Overview, with the Preview beside the question, and either answer ends the asking | `works` | 4 | 3 |  |
| P0681 | The usage report itself: at most one a day, of counts, versions and flags only, at most 32 KB, and refused whole when one value looks like an address, a key, an email or an entity ID | `works` | 2 | 14 |  |
| P0682 | The usage report's phones section: how many phones, watches and tablets of each kind the house has, how each is followed, and how well that worked | `works` | 2 | 6 |  |
| P0683 | The usage report's add-ons section: the licence it runs on, the add-ons that a key carries, which add-ons got used, and what the house has that an add-on is for | `works` | 2 | 4 |  |
| P0684 | The usage report's screen data: each open PadSpan page says once what kind of screen it is, and the report holds the minutes that the busiest single screen showed PadSpan, never which screen | `works` | 2 | 7 |  |
| P0685 | Install Base: the developer's screen for the usage reports of every opted-in install, under More tools, which asks for a PIN | `works` | 4 | 9 |  |
| P0686 | Settings, Tracking, Privacy, updates and feedback: Suggest an idea, with Post an idea, See and vote on ideas and Email an idea | `works` | 4 | 4 |  |
| P0687 | Become a tester: a section on the usage report's card with a form for an email, a GitHub username, a name, what to test, notes and a time zone, its own consent box and Send sign-up | `works` | 4 | 8 |  |
| P0688 | Become a tester: Preview what will be sent, with the About your setup lines to untick and the tick Link my anonymous usage reports | `works` | 4 | 4 |  |
| P0689 | Become a tester: update the details of a sign-up, and Stop being a tester, which deletes the sign-up from the server | `works` | 4 | 2 |  |
| P0690 | Overview: the card Get PadSpan Pro free by testing it, with Sign me up, shown once to an administrator of a house where PadSpan works | `works` | 4 | 5 |  |
| P0691 | Settings, Features: the PadSpan licence card, which says in words what licence this install runs on, for no key, a trial, a lapsed key, a yearly key, a lifetime key and an add-on key | `works` | 4 | 8 |  |
| P0692 | PadSpan licence card: Enter licence key and Replace licence key, which check the key with the licence server and store it when the server accepts it | `works` | 4 | 8 |  |
| P0693 | PadSpan licence card: Show licence key, for administrators only | `works` | 4 | 3 |  |
| P0694 | The 90-day free trial card: Start 90-day free trial with an email and the usage report opt-in, on the licence card and on each place that offers Pro | `works` | 4 | 10 |  |
| P0695 | Trial reminders for an administrator: the Overview card PadSpan's working in your house a week after PadSpan first placed someone, a line in the update card, and the menu entry Pro · free trial | `works` | 4 | 4 |  |
| P0696 | The trial's end card on the Overview: in the week before the trial's date and once more on that date, it says when Pro really stops, up to four things that this house used with Pro, and the price | `works` | 4 | 10 |  |
| P0697 | One key, five homes: Show this key's homes lists the homes on the key, names this one and removes one that is no longer used | `works` | 4 | 6 |  |
| P0698 | The reports rule on the licence card: a key on more than two homes needs every home's usage report on, and the card says which home has it off and by when | `works` | 4 | 6 |  |
| P0699 | The daily licence check: once a day, with a key entered, PadSpan checks the key with the licence server, so a refunded or revoked key stops, and a key past its date keeps working for 14 days | `works` | 2 | 8 |  |
| P0700 | Tiers and gates: an install runs as free, bright or pro, each paid screen or control is locked below its tier, and a locked place says what unlocks it, with the price | `works` | 2 | 8 |  |
| P0701 | Add-ons: without Pro, one key holds one or more of 14 add-ons, each with its own end date, and the licence card lists each one and links to its payment at the right price | `works` | 4 | 9 |  |
| P0702 | Free basics: from a date in the code, exact placement of lights, the plain wall screen and the 3D house's basics are free on every install, and Live Aboard turns on once | `works` | 2 | 5 |  |
| P0703 | PadSpan licence card: a wizard of three steps, Free, Bright, Bright Pro, Pro, that says what this install is, what each tier adds and where a key goes | `works` | 4 | 7 |  |
| P0704 | A free year of PadSpan Pro by invite: a card on the Overview and on the licence card for an administrator, with Claim my free year and an email, Later, and No thanks | `works` | 4 | 9 |  |
| P0705 | The server switches PadSpan's free-Pro offers: the update check's answer turns the tester offer and the invites on or off, so an offer that ended disappears with no update | `works` | 2 | 3 |  |
| P0706 | One-time sale cards on the Overview, for an administrator: Pro for life ends Dec 15, Half off every add-on until January 1, and the one-day Boxing Day offer | `works` | 4 | 6 |  |
| P0707 | Settings, UI Structure: tick a screen to move it from More tools into the main list in Advanced and Development mode, with Save | `works` | 4 | 6 |  |
| P0708 | Settings, UI Structure: Edition & tier, which names this build and the tier it runs at, with Look at this install as tier in Development mode and Show the presence tabs too on a Bright build | `works` | 4 | 5 |  |
| P0709 | Settings, Features: Experimental Features, a card with a switch for each of ten features, each marked experimental | `works` | 4 | 6 |  |
| P0710 | Apple Device Classification (experimental, off by default): a Find My signal reads as an AirTag, a Find My accessory or an Apple device, in Devices, Bluetooth, Advertisements and a device's details | `works` | 2 | 4 |  |
| P0711 | Settings, Features: the Forensics card, with a privacy notice, the switch Enable presence-session recording, Keep sessions for, a line of what is recorded, and Delete all recorded data | `works` | 4 | 7 |  |
| P0712 | Settings, Tracking, Home Assistant and integrations: the OS 2 Local for Control4 card, for an administrator, which installs the integration, checks for an update, updates it and undoes the install | `works` | 4 | 10 |  |
| P0713 | Overview: the offer of OS 2 Local for Control4, with No thanks | `works` | 4 | 3 |  |
| P0714 | Manage, HA Entities: Import from ESPresense Companion, with the Companion URL and an import of its floors, rooms and receiver positions | `unknown` | 1 | 4 | Carried as the legacy code has it, with no promise that it works. |
| P0715 | Manage, Data: Backup & Restore, with Create Backup and the list of backups, each with its time, its note, its parts and its count of map images | `works` | 4 | 7 |  |
| P0716 | Restore a backup: Restore… on a backup, a tick for each part with Map Images as its own tick, then Restore selected and a reload of PadSpan | `works` | 1 | 6 |  |
| P0717 | A restore keeps what belongs to this install and not to the house: the better licence, a tester sign-up, an invite's answer and what the update check last said, and it joins Movement and Lost & Found with what happened since | `works` | 1 | 7 |  |
| P0718 | Delete a backup from the list in Backup & Restore | `works` | 4 | 2 |  |
| P0719 | An automatic backup before a destructive action: PadSpan takes a backup by itself before a change such as clearing calibration, merging rooms, removing all furniture or an import, and refuses the change when the backup fails | `works` | 2 | 5 |  |
| P0720 | Manage, Factory Reset: type FACTORY RESET, press Erase All Data & Reset, answer a last question, and watch each step in a progress log | `works` | 4 | 8 |  |
| P0721 | What a factory reset keeps: the licence key and an active trial, a tester sign-up, the furniture shared to the library, and Vacation Mode's learned routine, and a reset during a vacation turns Vacation Mode off | `works` | 2 | 7 |  |
| P0722 | Install and update through Home Assistant: PadSpan installs from the Marketplace or HACS, or by hand, and each new version shows in Home Assistant's Updates | `works` | 3 | 7 |  |
| P0723 | After an update, the Overview shows PadSpan HA updated to v… with See what changed and Dismiss, once for each version and never to a fresh install | `works` | 4 | 5 |  |
| P0724 | The release notes inside the panel: an overlay What's new in PadSpan HA with the newest releases, a link to the full history and a link to suggest an idea | `works` | 4 | 6 |  |
| P0725 | The Training screen: the Training Hub with the tabs Walkthroughs, Quick Start and Full Manual | `works` | 4 | 4 |  |
| P0726 | Training, Walkthroughs: 16 guides, each a card that opens a run of steps with an animated picture, Previous, Next, a dot for each step and Done | `works` | 4 | 9 |  |
| P0727 | Training, Quick Start and Full Manual: a short guide, and the whole manual as folding sections that are built from the help texts | `works` | 4 | 4 |  |
| P0728 | The ? beside a heading: a click opens that card's or screen's help text in a dialog | `works` | 4 | 6 |  |
| P0729 | The panel speaks the language of the person's Home Assistant profile: English, German, French or Dutch, and a text with no translation stays English | `works` | 4 | 10 |  |
| P0730 | A language choice for one browser, apart from the Home Assistant profile's language | `broken` | 4 | 4 | Not built. Nothing writes the browser storage key that the panel reads. |
| P0731 | Home Assistant's own texts for PadSpan in 11 languages: the setup dialog, the actions and their fields | `works` | 3 | 4 |  |
| P0732 | Settings, Appearance: Overview map, the experimental switch Show the Flat map instead of the Tilted map | `works` | 4 | 4 |  |
| P0733 | Settings, Atlas: Draw lit lights in their own colour on the Atlas, a switch on the Atlas — Mapped Light Control card | `works` | 4 | 5 |  |
| P0734 | Settings, Tracking: the cards that belong to features of other areas, by section, as a list for the build | `works` | 4 | 9 | Each card stays. The reseed's two settings stay, by decision D2. |
| P0735 | The Overview's Getting started card, the onboarding checklist: a short row for a feature that the presence and mapping areas hold in full | `works` | 4 | 5 |  |
