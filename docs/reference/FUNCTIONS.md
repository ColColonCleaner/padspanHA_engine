# The functions of the pre-engine PadSpan

PadSpan is an integration for Home Assistant. It shows a house on a map, and it finds the room of each phone, watch and tag by the strength of its Bluetooth signal. The first version of PadSpan ran entirely inside Home Assistant. This document calls it the pre-engine version, because the version after it has an engine in a process of its own.

This document names each function of the pre-engine version: what a person can do or see, and what PadSpan does by itself. It is the reference for the new version, which has the same functions and takes nothing from the old code. It comes from the pre-engine version's documentation. A few functions had no documentation, and those come from its code.

The new version keeps the result of each function. It does not have to keep the way in which a person sets a function up. The steps, the screens and the buttons that a block names show where the function was in the pre-engine version. The new version can have fewer of them, or different ones, as long as a person gets the same result.

Each function is one block:

- **Does** says what a person can do or see, or what PadSpan does by itself.
- **Remembers** names each fact that must still be there after a restart, with who sets it, how many there can be, and how long it stays.
- **Limits** gives each number, each range and each count.
- **Outside** names every other system, with its protocol.
- **Public names** holds the names that a person writes into an automation or a template.

An administrator is a person whose Home Assistant account has administrator rights. A person is any other user. A key is a paid license for PadSpan.

## The house and its floorplans

### FN001 Take the rooms from the areas in Home Assistant

- **Does:** PadSpan's rooms are the areas in Home Assistant. A person adds, renames and removes a room there, and PadSpan follows. PadSpan shows and reports a room's name exactly as Home Assistant spells it.
- **Remembers:**
  - for each room, only what Home Assistant has no place for: its outline on a floorplan, its color, its ceiling height, its split level and the like. Other functions name each one.
- **Limits:** A room that a person wants only on the map needs an area and an outline, but no scanner. A room with no floor in Home Assistant is offered on every floorplan.
- **Outside:** Home Assistant's area registry.

### FN002 Take the floors from Home Assistant and stack them

- **Does:** PadSpan's floors are the floors in Home Assistant. PadSpan puts them in order from the bottom. When every floor in Home Assistant has a level, the level gives the order. Otherwise a floor's name gives its place. The other floors go above the named ones, in the order in which they were made. Two floors on one level, such as the ground floor and the garden, have no slab between them. The order decides how many floors a signal crosses, and how the house is drawn. A house with no floors in Home Assistant has one floor.
- **Remembers:** nothing of its own. A floor that Home Assistant does not have any more stays while a room is on it.
- **Limits:** A floor with the name basement or cellar goes below ground level. A floor with the name ground, main or first floor goes at ground level. A floor with the name Outside, Outdoor, Outdoors, Exterior, Garden or Yard is the outdoor floor. It is at ground level, the 3D view draws it, and the flat map does not show its rooms.
- **Outside:** Home Assistant's floor registry.

### FN003 Add a room to Home Assistant from the map

- **Does:** A person who draws rooms on a floorplan types a name and chooses **Add to Home Assistant** when the floor has no room left to choose. Home Assistant gets an area with that name on the floorplan's floor. The AI's room helper makes the same offer.
- **Remembers:** nothing
- **Limits:** A name that is already an area is used, and never made twice.
- **Outside:** Home Assistant's area registry.

### FN004 Delete a room from Home Assistant

- **Does:** A person deletes an area on the **Manage** screen. It asks twice. The area disappears from Home Assistant itself, and each device and entity in it has no area after that.
- **Remembers:** nothing
- **Outside:** Home Assistant's area registry.

### FN005 Carry a new room name through PadSpan

- **Does:** When a person renames an area in Home Assistant, PadSpan gives the new name to everything that it keeps for that room: the outline, the color and the height, the neighbors, the scanners placed in it, its bounds on each floorplan, its calibration points and room walks, the Follow alerts that watch it, what PadSpan learned about it, and the map from rooms to tags. It makes a backup first and renames nothing without one, and it writes one line into Home Assistant's log.
- **Remembers:**
  - an automatic backup from before the change, with the text **Before renaming room …** in the backup list. The last 3 stay.
  - Past records keep the old name: the movement history, lost and found, the recordings, the time line, the guest stays, the room label of a sub-zone, the room list of the Live Aboard director, the ESPresense room map, and the names inside a saved room scan or inside the undo of an AI plan.
- **Limits:** It works only while PadSpan runs. When PadSpan already holds a room with the new name, it renames nothing and says so in the log.
- **Outside:** Home Assistant's area registry.

### FN006 Keep a room that is no longer an area

- **Does:** A room whose area went away in Home Assistant, or got a new name while PadSpan did not run, stays on the **Rooms** screen as **PadSpan only, not a Home Assistant area**. A person draws the outline again for the new name and removes the old one, by itself or with all others of that kind.
- **Remembers:**
  - the outline and the details of the room, with the name that it had. They stay until a person removes them.

### FN007 See every room in one table

- **Does:** The **Rooms** screen lists each room with its name, its floor, its color, whether its outline is drawn, its ceiling height, its split level, its kind of space, its surface, its scanners, who is in it now, and its lights. From a row, a person opens the outline on its floorplan, the scanners, or Home Assistant's own page for the name.
- **Remembers:** nothing

### FN008 Give a room its color

- **Does:** A person picks one color for a room, and every map shows it. One button takes all picked colors back, and each room then has a color that comes from its name.
- **Remembers:**
  - for each room, its color. A person sets it. It saves at once.

### FN009 Give a room its own ceiling height

- **Does:** A person types the ceiling height of one room. A blank field means the height of the floor. It changes the 3D house and never the positions.
- **Remembers:**
  - for each room, its ceiling height, or none. A person sets it. It saves at once.
- **Limits:** 1.5m to 30m.

### FN010 Give a room a split level

- **Does:** A person says that a room is a few steps above or below its floor.
- **Remembers:**
  - for each room, its height above or below the floor, or none for a level room. A person sets it. It saves at once.
- **Limits:** Up to 3m up, and 1.5m down.

### FN011 Say what kind of space a room is

- **Does:** A person says that a room on a house floor is indoors, or that it is a covered or an open deck or patio. **Work it out** makes PadSpan guess it from the room's name and from a room above it on a higher floor.
- **Remembers:**
  - for each room, its kind of space, or that PadSpan works it out. A person sets it.

### FN012 Choose the surface of an outdoor room

- **Does:** A person chooses what the 3D view draws on the ground of an outdoor room.
- **Remembers:**
  - for each outdoor room, its surface. A person sets it. It is the usual floor, or gray paving tiles of 2ft by 2ft.

### FN056 Upload a picture of a floor

- **Does:** An administrator uploads a picture or a PDF of one floor, chooses the floor in Home Assistant that it belongs to, and gives it a name. For a PDF with several pages, PadSpan asks which page it is. A person can crop the picture on its preview. A check mark says that the picture is a sketch and not to scale. PadSpan keeps the picture where only people who signed in can see it. A floor can have more than one floorplan, such as a wing that is drawn separately.
- **Remembers:**
  - for each floorplan: its picture, its name, its floor, and whether it is a sketch. An administrator sets them.
  - It stays until an administrator deletes it.
  - for each floorplan, when it was made and when it last changed. The library shows it.
- **Limits:** PNG, JPG, GIF, BMP, WebP, SVG or PDF. 20MB at most. The longest side is 1600 pixels unless a person changes it. A PDF with a password cannot be read. A name that is left blank takes the file's name, and a name has 120 characters at most. A house can have one floorplan for the outside.

### FN057 Set the scale of a floorplan

- **Does:** A person clicks both ends of a line with a known length and types the length. A second length in the other direction checks that the picture is not stretched. When it is stretched, each direction gets a scale of its own. A person can measure again at any time. PadSpan asks for the scale once after an upload.
- **Remembers:**
  - for each floorplan, its scale, with one value for each direction where a person asks for it.
  - that a new floorplan still waits for its scale, until a person answers.
- **Limits:** Without a scale, nothing goes on the map, and the calibration cannot start.

### FN058 Draw a room's outline on a floorplan

- **Does:** A person presses a room's name, clicks each corner on the floorplan, and ends with a double click. A box counts the rooms that are drawn and lists the ones that are not. A room that another floorplan already holds gets a warning, because a second drawing makes a second copy. A person can change the outline later.
- **Remembers:**
  - for each floorplan and each room on it, the outline as a list of corners in their order. A person sets it. In the wizard, each room saves when it is finished.
- **Limits:** Three corners or more, on a grid of 5cm once the floorplan has a scale. A corner snaps to a nearby corner or edge of another room, unless a person holds Alt.

### FN059 Set the height of each floor

- **Does:** A person types the distance from one finished floor to the next, and for an unusual house the height at which a floor starts. A new sync from Home Assistant never overwrites them.
- **Remembers:**
  - for each floor, its height and its base elevation, each one optional. A person sets them.
- **Limits:** 2.8m where nobody set a height. The setup has this step only when the house has two indoor floors or more.

### FN060 Put a floorplan's rooms and scanners on the map of the house

- **Does:** What a person draws on a floorplan is first only on that picture. **Put it on the map** adds its rooms and its scanners to the map of the house. The positions, the Overview and the Atlas use that map. It adds only what the map does not have yet, and it changes nothing that is there. From the **Rooms** screen, one room can go on the map by itself.
- **Remembers:**
  - for the house, each room's outline and each scanner's place in meters, separate from the drawing on the floorplan.
- **Limits:** A scanner that is on the map of the house is locked on each floorplan. A person moves it on the map, and the pin on each floorplan follows. A blank scanner that belongs to no real scanner is left out.

### FN061 Move the rooms and the scanners on the map of the house

- **Does:** In Advanced mode, a person drags and resizes each room in meters and moves each scanner, and saves the corrections or discards them. One press straightens the edges that are nearly square. A person can also add a room there with no picture, by its name. A layout that the floorplans give can take the place of the saved one, after a look at both. PadSpan names the rooms that are drawn over each other. After a floorplan moved, one press draws its rooms again from it, and a room that a person corrected by hand stays as it is.
- **Remembers:**
  - for the house, each room's outline and each scanner's place in meters. A person sets them.
- **Limits:** A corner snaps to a nearby corner or edge, or to steps of 5cm, unless a person holds Alt. An edge that is less than 5cm out of square is straightened.

### FN062 Make a rough house from the rooms in Home Assistant

- **Does:** While no room is drawn, a person can let PadSpan make a blank floorplan for each floor with one square box for each room. It first shows what it makes and what it leaves out, with the reason. A person chooses the floor for the rooms that have none. The devices then show in their rooms at once. A person reshapes a box, or uploads a real floorplan later. The rooms of that one take the place of their boxes. A box that a person reshaped is never replaced.
- **Remembers:**
  - for each room, whether it is still a box that PadSpan made.
  - for each floorplan, that it is a rough start.
- **Limits:** A box is 3.5m wide, larger for a room with more than four devices, and 6m at most. A second press does nothing. It changes no calibration point, no scanner and no wall.

### FN063 Start from a blank floor

- **Does:** A person types the width and the depth of a floor, and PadSpan makes an empty floorplan of that size with a line every meter.
- **Remembers:**
  - the floorplan with its scale, as for a picture.
- **Limits:** 2m to 200m for each side. Not for the outside.

### FN064 Import a floorplan from another program

- **Does:** PadSpan reads a drawing from Easy Floorplan, from a CAD program as DXF, or from Floorplanner, and draws the floorplan to scale. Its walls, doors and windows come in. Its rooms are outlines, and a person gives each one to a room of Home Assistant. For a file with several floors, PadSpan asks which one it is. PadSpan lists what it does not use.
- **Remembers:**
  - the floorplan with its scale, its walls, its doors and its windows.
  - the outlines that the file gives, with the names in the file, and the corners of its walls. They stay until a person turns, crops or replaces the picture, or it gets more space at its edges.
- **Limits:** 2.8MB at most. 60 outlines, 3,000 walls and 200m at most. Easy Floorplan has no unit, so a person types the width of the drawing, or PadSpan takes the scale from the doors at 85cm each. A DXF must be text. Its unit comes from its own header, or a person types the width. A drawing with a layer for the walls is read by its layers.
- **Outside:** Files of Easy Floorplan (YAML), DXF, and Floorplanner (FML, or a zip that holds one).

### FN065 Import a room scan from an iPhone or an iPad

- **Does:** A person scans a room with an app on an iPhone or an iPad that has LiDAR, and PadSpan draws the walls, the doors, the windows and the furniture to scale. A person can say which drawn room the scan is of, and the scan goes into that room, turned to its walls. PadSpan asks when two rooms fit about equally well, and when the numbers in a file do not fit its unit.
- **Remembers:**
  - the floorplan that the scan makes, with its scale.
  - for a scan of one room, the room that a person named, and the room into which PadSpan put it.
  - the furniture of the scan and the heights of its walls, until a person turns, crops or replaces the picture, or it gets more space at its edges. Another function shows the furniture.
- **Limits:** It needs a Pro key or the add-on for map creation. A DXF with no unit cannot be read here.
- **Outside:** Files from OpenPlan3D or Polycam (DXF), and from RoomPlan apps (USDZ or JSON).

### FN066 Guide a person through a room scan on the phone

- **Does:** A guide shows the steps of a scan one screen at a time on the phone. PadSpan gives its address, so that another person can do the scan. After the person comes back from the App Store or from the scanning app, the guide continues at the right step.
- **Remembers:**
  - in the browser of the phone, the step of the guide.
- **Limits:** The browser keeps the step for two hours.

### FN067 Import a floorplan from Sweet Home 3D

- **Does:** PadSpan reads the rooms of a Sweet Home 3D file as a candidate for one floor. A person checks and edits it before it counts.
- **Remembers:**
  - the rooms that a person accepts.
- **Outside:** Files of Sweet Home 3D (SH3D).

### FN068 Line up the floorplans of the floors

- **Does:** A person chooses one floorplan that stays and one that moves, and drags, turns and resizes the second one until the stairs and the outer walls fit. For a closer fit, a person clicks the same real point on both. PadSpan computes the fit and rates it Excellent, Fair or Poor, in meters. PadSpan can also suggest the position from the rooms that both floorplans have.
- **Remembers:**
  - for each floorplan, its position, its angle and its size in the house. A person sets them with **Save Alignment**.
  - for each floorplan, its floor in Home Assistant, its floor level, and whether it shows. The preview has its own distance, its own sideways move and its own floor, only for the setup.
  - for each pair of floorplans, a tie that a person set, so that a later move that disagrees is noticed. Only for the setup.
- **Limits:** Three pairs of points or more. A turn is 15 degrees for each press. PadSpan refuses a position that puts more than half of a floorplan's calibration points off the map.


### FN069 Rate how well the floors line up

- **Does:** **Compare Maps** in the map library rates how well the floorplans fit over each other. It measures how far apart rooms with the same name lie on two floorplans, and rates the worst pair Excellent, Good, Fair or Poor.
- **Remembers:** nothing

### FN070 Delete a floorplan

- **Does:** A person deletes a floorplan from the library. Its picture, its place in the house and what was drawn on it go with it. The rooms on the map of the house stay, and so do the calibration points that have a place in meters. When another floorplan has the same floor level, a person can first move the data there, and can take that back within 10 minutes. The other picture gets more space at its edges when the data needs it.
- **Remembers:**
  - the space that a move added at the edges of the other picture, for the undo.

### FN113 Draw a wall that weakens the signal

- **Does:** A person picks a material and clicks the corners of a wall on the map. The wall tells PadSpan how much it weakens a Bluetooth signal, so a device behind it is not counted in the wrong room. A person can give a wall a name.
- **Remembers:**
  - for each wall: its corners in meters, its floor, its material, its loss in decibels, and its name. A person sets them. It saves when the person finishes it.
- **Limits:** Two corners or more, and 1,000 at most. Open weakens the signal by 0dB, Brick by 4dB, Custom by 6dB or a number from 0dB to 30dB, Concrete by 8dB, and Metal by 12dB. A wall with no material counts as Custom with 6dB. It needs a map with a scale. PadSpan never learns a wall's loss by itself.

### FN114 Draw walls around a whole room at once

- **Does:** **Enclose (3dB walls)** draws thin walls around the room that a person picked.
- **Remembers:**
  - the walls, as for a wall that a person draws.
- **Limits:** 3dB for each wall.

### FN115 Mark a room's edge as open

- **Does:** A person taps the edge of a room where no wall stands, such as between a kitchen and a living room. Only the part that the room shares with the next room opens. **Open all edges** opens each edge of one room and asks first. The 3D house leaves the wall out there. **Remove open edges** takes them back.
- **Remembers:**
  - for each open edge: its two ends, its room, and that this tool made it. A person sets it.
- **Limits:** The outline of the room must be saved.

### FN116 Mark a door or a window on a wall

- **Does:** A person clicks the two ends of a door or a window on a wall, picks its sensor in Home Assistant, and picks its material. A door or a window of metal does not weaken the signal while its sensor says open. An opener and a lock can be linked to it too. One of another material shows as open or shut on the maps and changes nothing for the signal.
- **Remembers:**
  - for each door or window: its wall, its two ends, whether it is a door or a window, its sensor, and its material. A person sets them. The material starts as the material of the wall.
- **Limits:** Two readings in a row before PadSpan changes the signal.
- **Outside:** Door and window sensors in Home Assistant.

### FN117 Learn how much a floor weakens the signal

- **Does:** Each floor between a device and a scanner weakens the signal. PadSpan starts with one number and learns the real one for each pair of floors from the house's own data.
- **Remembers:**
  - for each pair of floors, the loss that PadSpan learned.
  - whether PadSpan learns it. A person sets it. One for the house. It is off by default.
- **Limits:** 10dB for each slab before it has enough data.


### FN198 Import a whole house from a plan file

- **Does:** An administrator gives PadSpan a file with the exact numbers of a house from a CAD program. It sets the floorplans, the floor heights and the rooms. It can give a floorplan a new picture and a new name. It can move the scanners, the pinned beacons, the lights and the walls into the frame of the plan, erase the calibration points, mark open edges, set walls with material and loss, put each light and device at its measured spot with its kind and its height, and put doors, windows, stairs and furniture into the 3D house. A room that the file has on another floor moves there with everything in it. A later import replaces its own walls. A dry run says what each step changes and writes nothing.
- **Remembers:**
  - what it set, as for every other function.
- **Limits:** The file is under Home Assistant's config folder, as JSON, and 2MB at most. The dry run is the default. The 3D parts need a Pro key.
- **Public names:** `padspan_ha.house_import` with `file` and `dry_run`

### FN329 Use rooms that are not areas in Home Assistant

- **Does:** A house can take its rooms from what a person draws in PadSpan alone, with no area in Home Assistant.
- **Remembers:**
  - which of the two sources the house has. A person sets it. The areas are the default.

### FN335 Merge rooms into one

- **Does:** A person merges two or more rooms on the map. The outline of the room that stays goes around the others, and the others disappear. A backup comes first. A person also adds and removes single corners of an outline.
- **Remembers:**
  - the new outline of the room that stays. The calibration points of the rooms that go keep the old name of their room, and the scanners of these rooms have no room in PadSpan until the next look at Home Assistant.
- **Limits:** The rooms are on one floor and at most 1m apart. The last 3 backups of a merge stay.

### FN356 Check a floorplan's size against a room scan

- **Does:** PadSpan compares a floorplan with a room scan of the same floor and says how far the size is off. A person gives the floorplan the true scale of the scan, and everything on it keeps its spot on the picture. Where PadSpan is not sure, a person lays the scan over the floorplan or taps the same points on both. A backup comes first, and **Undo** takes the change back. Where the size of a floorplan looks wrong, a note beside it says so, and a person hides that note for good.
- **Remembers:**
  - for each floorplan, that a person hid the note about its size.
  - for each floorplan, its last correction with everything as it was before, for the undo. It holds until the floorplan moves or gets another scale.

### FN357 Save copies of the maps

- **Does:** A person saves a floorplan's picture, its rooms and scanners as a line drawing, both together, or the whole house with its floors one above the other. One file can hold every floorplan with its picture, its place and its size. PadSpan reads such a file back and leaves out a floorplan whose name already exists.
- **Remembers:** nothing
- **Limits:** PNG and SVG for the pictures, and JSON for the file.

### FN359 Learn which rooms lie beside each other

- **Does:** PadSpan learns which rooms lie beside each other: two rooms belong together when their scanners often hear the same device strongly. The way to a device follows these connections.
- **Remembers:**
  - for each room, the rooms beside it. PadSpan learns them only while no room is drawn on the map. A new room name carries through to them.

### FN368 Change the picture of a floorplan

- **Does:** An administrator turns the picture, crops it, or puts a new picture in its place. The rooms, the scanners and the scale go with it. When PadSpan cannot keep the scale, it asks for a new measurement.
- **Remembers:**
  - for each floorplan, its picture as it is now. The previous one is not kept.
- **Limits:** Turns of 5, 15 and 90 degrees. A floorplan that is lined up with another one cannot be turned.

### FN369 Let Claude read the scale off a floorplan

- **Does:** A person with a floorplan that has no scale lets Claude look for a printed measurement on it. PadSpan puts the two ends and the length on the floorplan, and a person checks them. The person can also type a length instead, and Claude then reads nothing. When the sizes of the rooms do not fit the scale, PadSpan says so, and a person measures again or says that the scale is right. An undo takes the scale back.
- **Remembers:**
  - for each floorplan, its scale, and that this helper set it.
  - the floorplans whose scale a person called right, 20 at most. PadSpan does not ask about them again.
  - what Claude read on the picture, so that the same read costs nothing the next time.
  - whether it was the first scale of the house, for the undo.
- **Limits:** It is an experiment. Three reads at most. The undo works as long as nothing that is measured in meters came after it. A floorplan with calibration points is left as it is.
- **Outside:** Home Assistant's Anthropic integration.

### FN370 Keep the things of a floorplan in their place when it moves

- **Does:** When a floorplan got another place or another scale, PadSpan lists what stood on it and did not move with it. A person moves these things too, or says that they are right.
- **Remembers:**
  - for each floorplan, that a person said that its things are right. Only for the setup: a house that keeps each place in meters does not need the question.

## The scanners

### FN013 Hear Bluetooth through Home Assistant's scanners

- **Does:** PadSpan uses each Bluetooth scanner that Home Assistant has, with nothing to set up: ESPHome Bluetooth proxies, Shelly devices as scanners, the Bluetooth of the Home Assistant machine, and USB adapters. A new scanner shows up by itself.
- **Remembers:** nothing of its own. The place, the signal adjustment and the calibration readings of a scanner stay when Home Assistant does not have it any more.
- **Limits:** A reading that is older than about 15 seconds does not count for a room. A new scanner shows up within a minute. A Shelly scanner with no area of its own takes the area of its Shelly.
- **Outside:** Home Assistant's Bluetooth integration.

### FN014 Read ESPresense scanners over MQTT

- **Does:** A person switches it on, and PadSpan reads the ESPresense nodes as scanners. The nodes show up within about ten seconds. The card says **Experimental**.
- **Remembers:**
  - whether it is on. A person sets it. One for the house.
  - the topic prefix, such as `espresense`. A person sets it.
- **Limits:** It needs Home Assistant's MQTT integration.
- **Outside:** ESPresense, over MQTT through Home Assistant.

### FN015 Read Tasmota scanners over MQTT

- **Does:** A person switches it on, and PadSpan reads the Bluetooth lists of Tasmota devices with an ESP32. It is experimental.
- **Remembers:**
  - whether it is on. A person sets it. One for the house.
- **Limits:** Each Tasmota needs the settings `TelePeriod 10`, `BLEMaxAge 30` and `BLEAddrFilter 1`. A reading that is older than about 15 seconds does not count.
- **Outside:** Tasmota, over MQTT with the topics `tele/+/BLE` and `stat/+/BLE`.

### FN016 Fetch the readings of passive scanners again on a timer

- **Does:** Home Assistant 2026.4 and newer can hold back repeated readings of scanners that only listen, such as Shellys. PadSpan reads them again on a timer. One switch keeps the timer at 5 seconds even when the interval is longer.
- **Remembers:**
  - the interval. A person sets it. One for the house.
  - whether passive scanners always get 5 seconds. A person sets it. One for the house. Only for the setup: the result is that the readings are never older than a few seconds.
- **Limits:** 5 seconds on a new install.
- **Outside:** Home Assistant's Bluetooth integration.

### FN017 Give a scanner its room

- **Does:** A scanner's room is the area of its device in Home Assistant. PadSpan lists each scanner with no area, and a person chooses its room with **Set room**, **Assign** or **Change**. That sets the area in Home Assistant. When the scanner's name contains a room's name, PadSpan already has that room chosen and says so.
- **Remembers:** nothing
- **Limits:** A scanner with no area gives no room.
- **Outside:** Home Assistant's device registry and area registry.

### FN018 Place a scanner on the floorplan

- **Does:** A person puts a scanner at the spot on the floorplan where it is mounted, and drags it. **Put my receivers in their rooms** puts each scanner into the middle of its room, and a person drags it from there.
- **Remembers:**
  - for each scanner, one place in the house, in meters, that each floorplan follows. A person sets it, or PadSpan sets it to the middle of the room. PadSpan does not keep which of the two it was.
- **Limits:** It needs a floorplan with a scale to give places between scanners.

### FN019 Set the height of a scanner

- **Does:** A person sets how high above its own floor a scanner is, on the calibration screen, in the scanner step of the map, or in the table of scanners. All three show the same value.
- **Remembers:**
  - for each scanner, its height above its floor. A person sets it.
- **Limits:** It starts at 2.4m. A height can be set only for a scanner that has a place on a floorplan.

### FN020 Adjust the signal of a scanner

- **Does:** A person gives a scanner a number of decibels that PadSpan adds to each reading from it. PadSpan shows a suggestion beside each box, and it never applies the suggestion by itself.
- **Remembers:**
  - for each scanner, its adjustment. A person sets it. It is 0 where nobody set one.
- **Limits:** From -20dB to +20dB on the screens.

### FN021 See every scanner in one table

- **Does:** The **Receivers** screen lists each scanner with its room, its floor, whether it is on a floorplan, its height, its signal adjustment, its status, how many devices it hears now, and when something last came from it. The Overview also says which ones ask the devices for more data at the moment, and which ones only listen. A list beside the floorplan also shows each scanner's room, its network address and its Wi-Fi network. **Problems only** shows the ones that need a person. A scanner that is gone shows faded, and a person removes it together with its place. **Place** opens the map with that scanner picked.
- **Remembers:** nothing
- **Limits:** The status is **Silent**, **Hearing less**, **Not in use**, **Not heard yet** or **Online**.

### FN022 See that a scanner is silent

- **Does:** PadSpan calls a scanner **Silent** when nothing came from it for some time, and the status dot in the top bar shows it. The setup of the map also lists the scanners on the floorplans that Home Assistant does not hear now. The list removes nothing.
- **Remembers:** nothing. After a restart, a scanner is **Not heard yet** until it sends something.
- **Limits:** 10 minutes.

### FN023 See that a scanner hears less than usual

- **Does:** The **Health** screen says that a scanner hears far fewer Bluetooth messages than normal while the other scanners are fine.
- **Remembers:** nothing. PadSpan learns the normal count again after each restart.
- **Limits:** Less than 30% of its normal count for 10 minutes, while another scanner is normal. It is over after 3 minutes above 60%. The normal count comes from about the last hour, after 30 minutes of learning. It counts the messages of each device, so that an empty room does not count.

### FN024 See how often a scanner agrees with the others

- **Does:** The **Health** screen shows for each scanner how often it points to the same room as the other scanners. The figure **Reliability** is for a person to read. It never makes a scanner count for less.
- **Remembers:** nothing. The figure starts again after a restart.
- **Limits:** From 0.5 to 1, over the last 30 checks. Only the scanner that hears a device best is judged, and only when PadSpan is very sure about the room. It shows after 6 checks, and a warning below 0.7 comes after 12.

### FN025 Switch a scanner off in PadSpan

- **Does:** A person excludes a scanner, and PadSpan uses nothing from it. When an excluded scanner still works after a few days, an administrator sees one line about it on the Overview and on the scanner's row, with **Turn it back on** and **Keep it off**. PadSpan never turns it on by itself.
- **Remembers:**
  - for each scanner, whether it is excluded, and since when. A person sets it.
  - for each excluded scanner, that a person chose **Keep it off**.
- **Limits:** The line comes after 3 days.

### FN026 See the room of each scanner by its address

- **Does:** The **Health** screen lists each scanner by its Bluetooth address with its room.
- **Remembers:** nothing

### FN071 Put each scanner into the middle of its room

- **Does:** **Put my receivers in their rooms** puts each scanner whose room has an outline in the middle of that room, on the map of the house. It says what it placed, what it could not place, and why. **Undo** takes the last ones back.
- **Remembers:**
  - which scanners it placed the last time and where, for the undo. They stay until the next press or the undo. The undo does not move a scanner that somebody moved since then.
- **Limits:** Only an administrator. A scanner gets a height of 2.4m. One that already has a place stays there.

### FN072 Say that a scanner sounds like it is in another room

- **Does:** Once there are calibration points, the setup says when the points that a scanner hears best are in a room other than its own. A person changes its room with one button, or keeps it.
- **Remembers:** nothing. A room that a person chose to keep is not suggested again until the page loads again.
- **Limits:** PadSpan looks at the 5 points that the scanner hears best, and needs 3 of them in the other room. The text gives the count, such as 4 of 5 points.
- **Outside:** Home Assistant's area registry.

### FN118 Ignore weak readings of one scanner

- **Does:** For a scanner that also hears the street or the neighbors, a person sets the weakest signal that counts. Positions and the count of phones do not use weaker readings from it. The lists, Forensics, Traceback and the calibration still see them.
- **Remembers:**
  - for each scanner, its weakest signal, or none. A person sets it. It is off by default.
- **Limits:** From -110dBm to -30dBm. The examples are -90dBm for an outside wall and -80dBm beside a front door.

### FN119 See what each scanner hears

- **Does:** The **Bluetooth** screen shows as lines and as lists which scanner hears which device and how strongly, the list of Bluetooth advertisements, and the table of scanners with the signal adjustment, the exclusion and the weakest signal of each.
- **Remembers:** nothing

### FN120 Get a ready ESPHome configuration for a scanner

- **Does:** **ESPHome Configs** shows ready configurations for a person who builds a scanner from an ESP32.
- **Remembers:** nothing
- **Outside:** ESPHome.

### FN326 Put a new scanner in the place of an old one

- **Does:** When a scanner goes and another one takes its place, a person moves the calibration of the old one to the new one.
- **Remembers:** nothing of its own. The readings of the points then belong to the new scanner. A point that the new scanner already heard keeps the new reading and loses the old one.

### FN330 Mark a scanner as lost

- **Does:** A person marks a scanner that is gone for good as lost or disabled, and can bring it back later. It does not count as silent then, and what it recorded stays.
- **Remembers:**
  - for each scanner, whether it is lost or disabled, and since when. A person sets it.

### FN349 Erase everything about one scanner

- **Does:** An administrator resets a scanner that was replaced or moved, and PadSpan forgets everything that it holds about it: its pins on the floorplans, its signal adjustment, whether it is lost or disabled, what PadSpan learned about it, and its readings in the calibration points. A point with no reading left is removed too.
- **Remembers:**
  - for each scanner, the date when a person erased it. Older readings of a vacuum never bring the erased readings back. It stays when a person erases all points.
- **Limits:** PadSpan does not make a backup first.

### FN360 See where one more scanner helps

- **Does:** PadSpan marks a room that is far from every scanner, and shows the spot where one more scanner helps most. A person can also drag a scanner that does not exist over the map, to see whether it would tell the rooms apart.
- **Remembers:** nothing

### FN361 Shift the readings of a scanner with another antenna

- **Does:** When a scanner gets another antenna, a person types how much stronger or weaker it hears now. PadSpan shifts its saved calibration readings by that number, so that the calibration stays good.
- **Remembers:** nothing of its own. The readings of the calibration points change.
- **Limits:** From -30dB to +30dB.

### FN362 See where the calibration puts a scanner

- **Does:** From the calibration points, PadSpan estimates where each scanner sits, and shows it on the floorplan.
- **Remembers:** nothing

### FN377 Measure the adjustment of each scanner with one tag

- **Does:** A person holds one tag 1m from each placed scanner, one scanner after another. PadSpan reads the tag there and gives each scanner the adjustment that makes all of them read the tag the same. A scanner that did not hear the tag is left out, and a list shows what each one got.
- **Remembers:**
  - for each scanner, its adjustment, the same one that a person can also type by hand.
- **Limits:** 15 seconds or more for each scanner, and 5 signals or more.

## The devices

### FN027 Give a device a name

- **Does:** A person gives a name to a phone, a tag or another Bluetooth device. PadSpan then follows it, shows it by its name, and makes entities for it in Home Assistant. A device with no name gets no entity.
- **Remembers:**
  - for each device, its name and when a person gave it. It stays until a person removes it.
- **Outside:** Home Assistant's entities.
- **Limits:** 48 characters. A name that is only a Bluetooth address is not saved.

### FN028 Track a device that Home Assistant already recognizes

- **Does:** The card **Who's where now** shows a phone or a watch that Home Assistant knows by its key, with the button **Track**. One tap gives it a name and makes PadSpan follow it.
- **Remembers:**
  - the device's name, as for a device that a person names by hand.
- **Limits:** With Enhanced security on, only an administrator sees the button.
- **Outside:** Home Assistant's Private BLE Device integration.

### FN029 Set up an Android phone

- **Does:** PadSpan lists the phones that have Home Assistant's Companion app. One button takes the name that the phone has in Home Assistant, follows the phone, and asks the app to start sending. The button says **Setup** when the transmitter is not on in the app, and **Enable & Track** when the sensor is switched off in Home Assistant. It then switches the sensor on. PadSpan says how it went: **Tracked!**, **Registered — waiting for signal** or **Registered — enable BLE**.
- **Remembers:**
  - for each phone, the ID that its app sends, with the device in Home Assistant that it belongs to.
- **Limits:** The row of a phone says when its transmitter is on a weak setting, and what to change.
- **Outside:** Home Assistant's Companion app, with its BLE Transmitter sensor and a command to the phone as a notification.

### FN030 Recognize a phone or a watch by its key

- **Does:** An iPhone, an iPad or an Apple Watch changes its Bluetooth address every few minutes. PadSpan reads the keys (Identity Resolving Keys) that Home Assistant's Private BLE Device integration holds and the ones that a person added in PadSpan, and it finds one device behind the changing addresses. The device has the name that it has there.
- **Remembers:**
  - each key that a person added in PadSpan, with its name, the phone in Home Assistant to which it belongs, and whether an ESP32 read it. A key that Home Assistant holds stays only there.
- **Limits:** PadSpan reads the list of keys again every five minutes.
- **Outside:** Home Assistant's Private BLE Device integration.


### FN031 Add a phone's key to Home Assistant from PadSpan

- **Does:** An administrator types a name and pastes a key. PadSpan listens to check that the key fits a phone that the scanners hear. Then it keeps the key itself, or it adds an entry to Home Assistant's Private BLE Device integration. The screen on which the administrator adds the key decides which. A key that is the ID of a beacon is refused, and so is a key that is already there. With no match, the person can still save the key. An administrator can also delete such an entry from Home Assistant.
- **Remembers:** the key, as for the phones that PadSpan recognizes. An entry in Home Assistant stays when a person removes PadSpan.
- **Limits:** It listens for up to 30 seconds. A key can be 32 hex characters, base64, separated by colons, or start with `irk:`.
- **Outside:** Home Assistant's Private BLE Device integration.

### FN032 Find the keys of devices paired with the Home Assistant machine

- **Does:** **Auto-Detect IRKs** finds the keys of devices that are paired with the Bluetooth of the Home Assistant machine, and the keys that an ESP32 with irk-capture holds now.
- **Remembers:** nothing
- **Outside:** The Bluetooth service of the Home Assistant machine.

### FN033 Read a phone's key with a spare ESP32

- **Does:** A person puts the ESPHome package irk-capture on a spare ESP32. The wizard then takes the person through one device at a time: type its name and whose it is, pair the phone or the watch with the ESP32, find the key, and save it. Between two devices, the ESP32 gets a new Bluetooth identity.
- **Remembers:**
  - for each device, its name, its key, and that an ESP32 read it. All of this stays in PadSpan. Whose device it is goes into the list of the devices that each person carries.
- **Limits:** The ESP32 cannot be a scanner at the same time. Some watches need a kind of pairing that it cannot do.
- **Outside:** irk-capture, an ESPHome package, through its entities in Home Assistant.

### FN034 Check a key without saving it

- **Does:** In the phone wizard, a person pastes a key and chooses **Check**. PadSpan says how many of the changing addresses that it hears now belong to that phone.
- **Remembers:** nothing

### FN035 Follow the steps of the phone wizard

- **Does:** The wizard **Track your phone** has three ways in: **I have an Android phone**, **I have an iPhone** and **I have an IRK Capture ESP32**. It shows the steps of each inside PadSpan.
- **Remembers:**
  - whether the wizard is on. A person sets it. One for the house. Only for the setup.
  - whether iPhones get the steps for an iPhone. A person sets it. It is on for a new install, and an install from before version 0.38.165 has to switch it on. Only for the setup.

### FN036 Tell apart two beacons with the same ID

- **Does:** A beacon keeps one ID even when its Bluetooth address changes, so PadSpan knows it by that ID. Beacons from one pack can have the same ID. PadSpan shows them as one device until it hears two of them at the same time for long enough, or until a person gave a name to two of them. After that, each is a device of its own.
- **Remembers:**
  - that the beacons with one ID are more than one device, with the address of each one. It stays for good.
  - which of these beacons keeps the name, the pin and the calibration points from before.
- **Limits:** Ten minutes at the same time, with ten signals from each, or three hours when an address can change.

### FN037 Carry a name over when a tag changes its address

- **Does:** The experimental switch **MAC Rotation Bridging** keeps an AirTag or another changing device going. When a named tag gets a new address, PadSpan carries its name, its room and its history over. It does so when the new address is the same kind of tag, appeared at the moment when the old one stopped, and is heard in the same place. Two tags that lie together and change at the same time stay apart. A tag that changed out of range comes back as a new device. A person takes the last link back with **Not this tag**.
- **Remembers:**
  - whether it is on. A person sets it. It is off by default.
  - for each named tag, the last 16 addresses that it had. PadSpan forgets them when it did not hear the tag for 3 days.
  - each address that a person refused for a tag with **Not this tag**. PadSpan never links it to that tag again.
- **Limits:** An AirTag changes its address about every 15 minutes near its owner, and once a day away from the owner.

### FN121 See every device in lists

- **Does:** The **Devices** screen has a list of all devices, a list by room with each device's signal, the registry, and the door openers. A person names a device there, searches by name, address, manufacturer or room, and shows only the devices with a name, without one, or not heard now. A slider limits the list to the devices that PadSpan heard within a period, from the last minute up to the last week. When very many unknown devices are near, the ones that no scanner heard lately stay out until a person opens the list.
- **Remembers:** nothing
- **Limits:** Above 2,000 unknown devices, the ones with no signal for 15 minutes stay out, until fewer than 1,800 are there.

### FN122 Give each device an ID that stays

- **Does:** PadSpan has one ID of its own for each device, which stays when the device's address changes. A person joins two entries that are one device, deletes an entry, or adds an identifier by hand.
- **Remembers:**
  - for each device, its ID, with the addresses and the other identifiers that belong to it.
  - which devices a person joined.

### FN123 Clear the devices that nobody named

- **Does:** **Clear unidentified** removes the devices that nobody named or follows. One that a scanner hears again comes back.
- **Remembers:** nothing

### FN124 Hide the devices that nobody named

- **Does:** **Quiet** hides the devices that nobody named or follows, on the Overview and on the other screens. PadSpan tracks them as before.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.

### FN297 Find out which unknown device belongs to a person

- **Does:** With **Walk-to-Identify**, a person walks into a room, and PadSpan lists the unknown devices that the scanners of that room hear much better than the others do, each with a percentage. The person names the right one.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** It is experimental. It uses the last 30 seconds, and the room needs a scanner.

### FN298 Say what kind of Apple device a signal is

- **Does:** PadSpan says whether a signal from Apple's Find My network is an AirTag, an accessory such as AirPods, or an Apple device. It changes only what shows.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** It is experimental.

### FN299 Drop chosen devices as they arrive

- **Does:** A person ignores a device, and it leaves PadSpan at once. PadSpan removes its pin, its marks on the floorplans and its calibration points, after a backup of the points. After that it costs nothing and has no history. A list shows the ignored devices, and **Stop ignoring** tracks one again, without what was removed. Rules drop or keep devices by their ID, their beacon ID, their manufacturer, their address or their name.
- **Remembers:**
  - the devices that it drops, by an ID that stays and never by an address.
  - each rule, with what it looks at and whether it drops or keeps. A person sets them.
- **Limits:** The rules have no control in the panel.

### FN327 Name the manufacturer of a device

- **Does:** PadSpan names the manufacturer of a device from what the device sends and from lists inside PadSpan. It does not ask a server. It calls the manufacturer certain only for an address that a scanner confirmed as fixed. For every other one it says **Probably**.
- **Remembers:**
  - for each address, that a scanner confirmed it as fixed. It stays until a factory reset. PadSpan keeps the 2,000 newest ones.

### FN346 Show one name for a device on every screen

- **Does:** A device has the same name everywhere. The name that a person gave comes first, then the name in Home Assistant, then the name that the device sends, then its manufacturer, such as **Samsung device**, and last **Unnamed device**. The address shows beside the name. The device that PadSpan makes in Home Assistant never takes the name of a manufacturer. An address is never saved as a name. Two devices with the same generic beacon name stay two devices.
- **Remembers:** nothing of its own.
- **Outside:** Home Assistant's device registry.

### FN347 Give a device its own strength

- **Does:** A loud tag and a quiet tag at one spot read as the same distance, because each device has its own strength at one meter. A person sets it for a device or for a type of device, or takes the value that PadSpan works out from its pinned place. With none set, PadSpan takes the strength that a beacon sends, then the strength of its type, then the strength of the house.
- **Remembers:**
  - for each device, its strength at one meter, or none. A person sets it.
  - for each type of device, how much it differs from the house's strength, or the default. A person sets it.
  - The value that PadSpan tries by itself for each place is not kept.
- **Limits:** From -100dBm to -20dBm for a device, and up to 30dB more or less for a type. The types are Apple, Tile, iTag, Nut, Mi Flora and an exposure notice.

### FN348 Find the device in the hand

- **Does:** A person presses start and holds a device against one scanner, or hides it in a metal box. PadSpan lists the devices whose signal became stronger or weaker, and the person names the right one.
- **Remembers:** nothing
- **Limits:** About 20 seconds.

### FN363 Ask whether a new device is the one with a name

- **Does:** A named or followed device with no key and no fixed ID can get a new address. When everything fits, PadSpan shows the name on the new address by itself: the new address started when the old one stopped, it sends the same name or data, the manufacturer and the kind are the same, and two scanners hear it in the same place. When one of these is missing, PadSpan asks **This looks like Car Keys: same device?** **Undo** puts the name back.
- **Remembers:**
  - for each such device, the address on which its name shows now, its first address, and the last 16 between them.
  - for each device, a **No** from a person, and when PadSpan last asked.
  - for each such device, that a person closed the advice to add its key.
- **Limits:** After a **No**, 7 days with no question. One question a day for each device. The advice to add a key comes after 3 changes. The calibration, the learning, the alerts and Home Assistant stay on the first address.


### FN364 See what PadSpan knows about a device

- **Does:** The details of a device show its manufacturer, its kind, how PadSpan knows it, its scanners, its address, and whether the address is fixed or changes. A person copies the raw signal for a report. The lists group the changing addresses with no name by their kind, such as Windows PCs.
- **Remembers:**
  - for each device that PadSpan still knows, what it last sent: its name, its manufacturer, its kind, its beacon ID, its raw signal and its addresses. A device that no scanner hears after a restart still has its name and its kind in the lists.
- **Limits:** PadSpan reads only what kind of device sends, never what a person does, and it never connects to a device that is not the person's.

## The presence

### FN038 Put a device in the room whose scanner hears it best

- **Does:** With no floorplan, a device is in the room of the scanner that hears it best. One scanner in the house gives only home or away.
- **Remembers:** nothing
- **Limits:** One scanner in each room that a person wants told apart.

### FN039 Place a device between the scanners

- **Does:** With enough scanners on a floorplan with a scale, PadSpan works out a place between them. The device is then in the room whose outline contains that place, even in a room with no scanner.
- **Remembers:** nothing
- **Limits:** Three or more scanners that have a place.

### FN040 See who is where now, room by room

- **Does:** The card **Who's where now** on the Overview lists each room that the scanners cover, the named devices in it, and a count of the other Bluetooth devices heard there. A row **Heard, no room yet** holds the named devices that only a scanner with no area hears. One line at the top says where the setup stands: no scanner yet, no area yet, one room only, one scanner with no area, or how many scanners cover how many rooms. The card needs no floorplan. Once the first room is on the map, the house takes its place.
- **Remembers:** nothing

### FN041 Say when a device is away

- **Does:** A device that no scanner hears for some time is not at home any more.
- **Remembers:**
  - the time. A person sets it. One for the house.
- **Limits:** Five minutes by default, from 1 minute to 24 hours.

### FN042 Keep the last room of things that nobody carries

- **Does:** With the switch **Things keep their room**, a tag on a bag or on keys keeps its last room for a longer time after its last signal. It does not count as away during that time.
- **Remembers:**
  - the number of hours, or none. A person sets it. One for the house. It is off by default.
  - for each such thing, its last room and when it was last heard.
- **Limits:** Half an hour to 48 hours. A device counts as carried when Home Assistant has it with a person, when a person says in PadSpan who carries it, or when it has the name of a person. Every other named device is a thing.

### FN043 Count a phone that nobody set up as a person

- **Does:** The card **People in building** lists who is at home with the room of each person. It counts a phone with no name as an **Unknown phone** in its room, when enough scanners hear it fairly strongly and what it sends looks like a phone or a watch. It gets no entity and no name. Keys, beacons, boxes and vehicles are not people.
- **Remembers:** nothing
- **Limits:** Two or more scanners.

### FN044 Lend a guest tag to a guest

- **Does:** An administrator switches guest tags on, picks a named tag as a guest tag, and lends it to a guest. The stay holds the guest's name, an optional end, the rooms that the guest should not go into, whether PadSpan reports when the guest arrives and when the guest leaves, whether the guest stays in the house and counts as someone home for Vacation Mode, where the notices go, and quiet hours. An administrator changes the stay while it runs. The tag keeps its own name and its own entity from one guest to the next.
- **Remembers:**
  - whether guest tags are on. An administrator sets it. They are off by default.
  - which tags are guest tags. An administrator adds each one.
  - for each stay: the tag, the guest's name, the start, the end if one is set, the off-limits rooms, the two notices, whether the guest stays in the house, where the notices go, and the quiet hours. One tag has one running stay, and many past ones.
  - for the next stay, the place where the last one sent its notices.
  - A new room name does not carry through to a stay. Guests' names are not in a backup and not in the usage report. A factory reset deletes all guest tags and stays.

### FN045 See a guest's stay while it runs

- **Does:** The **Guests** screen shows for each running stay where the guest is, or that no scanner hears the tag, since when, until when, and the time in each room so far. **Traceback** opens the tag's history for that stay. On the Overview, the Atlas and Live Aboard, the tag has the guest's name with a **Guest** badge. The Atlas lists the visitors in the house in a corner, each with the room.
- **Remembers:**
  - for each stay, the time in each room.
  - for each running stay, whether the guest was in the house, in which room, and since when. So a guest who comes or leaves during a restart still gives a notice.
- **Limits:** The list on the Atlas shows on the new layout and on each wall screen. With Enhanced security on, only an administrator's screen shows the names.

### FN046 Report when a guest goes into an off-limits room

- **Does:** PadSpan sends a notice when a guest's tag is in a room that the stay names as off-limits. A walk past a doorway does not count. A notice for an off-limits room comes even during the quiet hours.
- **Remembers:**
  - for each stay, each off-limits visit and each notice that went out.
- **Limits:** After half a minute in the room.
- **Outside:** Home Assistant's notify services and notifications.

### FN047 Keep a report of a guest's stay

- **Does:** **Tag returned** ends a stay. The stay goes to **Past stays** with its report: first in, last out, each time out and back, the time in each room, the off-limits visits, and the notices. **Forget** deletes a stay with its name at once. A stay also ends at its end time, or by itself when no scanner hears the tag for a long time.
- **Remembers:**
  - for each finished stay, its report. It stays for the time that an administrator sets, and then PadSpan deletes it.
- **Limits:** The time is 7, 30 or 90 days, or none at all, with 30 days as the default. A stay ends by itself after a week with no signal.

### FN125 Count the people in the building

- **Does:** The **Occupancy** screen estimates how many people are in the building, never how many devices. Known people come from the persons in Home Assistant. Unknown people come from phones that nobody claimed, and from rooms whose sensors say that someone is there when no known person is. It shows the count, a range, how sure it is, each person with how they were found, the rooms with evidence, and how the number came about. A phone with the Companion app counts as the person who has its tracker, and a watch of that person joins it. Phones in one room count as one person, and a known person in that room owns them. An occupied room with nobody in it widens the range and not the count. Keys and tags are listed under **Seen, not people**.
- **Remembers:**
  - whether it also counts by persons and by occupancy and motion sensors. A person sets it. One for the house.
  - how near the signals of two phones must be to count as one person. A person sets it. One for the house.
- **Outside:** Persons, occupancy sensors and motion sensors in Home Assistant.
- **Limits:** The count is never a count of devices. A phone with no name counts when two or more scanners hear it strongly. A motion sensor that is on for over an hour does not count. The limit within which two phones count as one person is from 2dB to 30dB.

### FN126 Compare the count of people with the real count

- **Does:** A person types how many people are really there. A card then shows how often the estimate and the real count agree. On the map of the house, a badge on each room compares Bluetooth with the room's motion and occupancy sensors: both agree, only the sensor says that somebody is there, or only Bluetooth does.
- **Remembers:**
  - each real count that a person typed, with its time and the estimate at that moment. The last 100 stay.

### FN127 Follow one device

- **Does:** The **Follow** screen shows one device: its room, its floor, when a scanner heard it last, and how its place was found: by the calibration points with a percentage, by the signal map, by what the scanners hear, or **Floor unsure**. A person picks it from a list with the strongest signal first, or searches by name, room or address. A diagram shows the rooms as boxes with a dot in the device's room. In Advanced mode it shows the scanners that hear it and its last changes of room.
- **Remembers:**
  - which devices are followed. A person sets it. The Overview draws a followed device as a marker. One list serves the house. A device that a person follows gets a name when it has none.

### FN128 Find the way to a device

- **Does:** **Locate** tells a person who carries a phone which way to walk to find another device. In the same room it shows the distance and whether it gets shorter. In another room it names the next room, and up or down a floor, by the rooms that lead into each other. It uses no compass.
- **Remembers:** which device the person carries. A person sets it. One for the house.
- **Limits:** It needs a Pro key or the add-on for presence insights.

### FN129 Check each day how often PadSpan was right

- **Does:** Once a day, PadSpan compares its own answers with things whose place is really known: the beacon of a vacuum at its dock and at its stops, or the calibration points with their neighbors left out. One line on the Overview tells an administrator how often the floor and the room were right this week, from how many checks, and one thing to do about it.
- **Remembers:**
  - for each day, how many checks there were and how many had the right floor and the right room. It is in the backups.
  - in the browser, that a person hid the line.
- **Limits:** The days stay about a year, and the counts for each room stay 30 days. The check runs at 03:30. The line stays hidden for 7 days. The line shows only when there is something to say.

### FN130 Record where the devices were

- **Does:** For each device that a person named or follows, PadSpan records where it is, with its room, its place and its time. Devices with no name are not recorded, and neither are pinned beacons.
- **Remembers:**
  - for each such device, its place at each moment.
  - for each place, how certain the room was, how strong the signal was, and which scanner heard the device best.
- **Limits:** About every 10 seconds, and it stays for 7 days.

### FN131 Play back where the devices went

- **Does:** **Traceback** plays a time range on the floors, for all devices or for one. A person chooses how long the replay takes, steps one frame, or drags the timeline. A device with no place stands in the middle of its room. The frames can be saved as CSV or JSON.
- **Remembers:** nothing
- **Limits:** A range of 1 minute to 7 days. A replay takes 1 to 60 minutes.

### FN132 Share a replay as a clip

- **Does:** A person makes a short clip of people who move through the house. The names become **Person 1** or initials. Device names, addresses, signals, floor names, the date and the picture of the floorplan stay out. A person can make the room names generic. The dialog shows what it hides before it saves. The browser makes the clip, and nothing goes out.
- **Remembers:** nothing
- **Limits:** 10 to 30 seconds. Wide or vertical, as MP4, WebM or GIF. A small mark names PadSpan, and a person can take it out.

### FN133 Play back the whole house

- **Does:** **Full house activity** plays the same time on the Atlas, with the lights, the locks, the motion, the doors, the windows and the sensors as they were. It marks what changed, and which lights Vacation Mode switched.
- **Remembers:**
  - the floor on which the replay opens. A person saves it. One for the house. The states come from Home Assistant.
- **Limits:** It needs a Pro key or the add-on for full house activity.
- **Outside:** Home Assistant's recorder.

### FN134 See which devices are new

- **Does:** **New Objects** lists the devices that PadSpan heard for the first time during a chosen period.
- **Remembers:**
  - for each device, when a scanner heard it first. A device with a name keeps it. For a device with no name, PadSpan forgets it when no scanner hears the device for 1, 2, 7 or 14 days. A person chooses the number for the whole house. It is 1 day by default.
- **Limits:** Up to 7 days back, and only devices that PadSpan still knows. It knows 10,000 devices with no name at most, and 2,000 on a computer with little memory.

### FN135 See the time that each device spent in each room

- **Does:** **Insights** shows for each day how long each device was in each room and how often it went in. It also shows the largest number of tracked devices that were in each room at the same time, and when. It needs no floorplan. A person saves the table as CSV, or everything as JSON.
- **Remembers:** nothing of its own. It reads the recorded places.
- **Limits:** The last 1, 3 or 7 days.

### FN136 See when each room is busy

- **Does:** **Busy Times** shows a chart of 24 hours for each room, with the busiest room first and its busiest hour marked, over the last 1, 3 or 7 days. It needs no floorplan.
- **Remembers:** nothing of its own. It reads the recorded places.
- **Limits:** It needs a Pro key or the add-on for presence insights.

### FN137 See the saved list of room changes

- **Does:** **History** lists each change of room, and a button plays that moment back.
- **Remembers:**
  - each change of room: the device, the old room, the new room and the time. The last 500 of the house stay, for 7 days at most.

### FN138 Search which devices were near between two times

- **Does:** With **Forensics** on, PadSpan records each period during which it heard a device, even one that belongs to a neighbor or to a person who passes by. A person picks a start and an end, and gets the devices that were there, the longest first, with their time during that period, the strongest signal and the scanners. A person can hide the devices that have a name, and save the list as CSV. **Possible** shows a device that may have been there before the recording began.
- **Remembers:**
  - whether it records. A person sets it and confirms it. It is off by default.
  - for each stretch: the device, its start, its end, its strongest signal and the scanners that heard it.
  - for how long the stretches stay. A person sets it. It also applies after the recording is off. **Delete all recorded data** deletes them at once.
  - for each address, the name that it sent.
- **Limits:** 5,000 addresses at most, and 12 stretches a day for each address, with 50 at least. It checks every 60 seconds. More than 5 minutes with no signal ends a stretch. 7, 14, 30, 60 or 90 days, with 14 as the default. It needs a Pro key or an add-on. Without a key it stops the recording, and what it recorded stays for its time.

### FN170 Tell a person when a device moves, arrives or leaves

- **Does:** For one device, a person gets a message on a phone or by email when it changes room, when it comes home, or when it leaves. A person can watch only some rooms. **Send Test** sends one now to the same place and says when it cannot reach it. One list shows the alerts of all devices, and a person deletes one there. When no target is chosen, PadSpan picks one and says which.
- **Remembers:**
  - for each device, its alert: which of the three kinds are on, the rooms that it watches or all rooms, and where it sends, as a notify target, an email address or both. A person sets it. A new room name carries through to it.
- **Limits:** One message about a change of room every minute for each device. PadSpan reports a later move during that minute when the minute is over. Arriving and leaving follow the away time. The first room after a restart does not count as a move. While a guest has the tag, only the stay sends messages.
- **Outside:** Home Assistant's notify services, such as the Companion app and SMTP.

### FN171 Open the right page from a message

- **Does:** A tap on a message from PadSpan opens the page that it is about, such as the device in **Follow**, the alarm on the Atlas, or the guests. An email and a notification in Home Assistant have a link. A person who may not open PadSpan gets the message with no link. When Home Assistant refuses the message with its link, PadSpan sends it again without the link.
- **Remembers:** nothing
- **Limits:** An email has a link only when Home Assistant has an address that works from outside.
- **Outside:** Home Assistant's Companion app and notify services.

### FN172 Report each morning on the day before at home

- **Does:** An administrator switches on one message each morning about the day before: who came and went and when, the guest tags, the rooms that were empty longest, the lights that were on in empty rooms, and the energy while the Energy screen is on. The administrator picks the lines, the time and the target. The message ends with a link that plays that day back.
- **Remembers:**
  - whether it is on, the time, the target, and which lines it has. An administrator sets them. One for the house. It is off by default.
  - the last day that it reported, so that no day comes twice.
- **Limits:** 08:00 by default. A gap of more than 15 minutes counts as a departure. Three rooms. A light counts after half an hour in an empty room. A message that failed is not sent again.
- **Outside:** Home Assistant's notify services and its history of the lights.

### FN173 Say a message to one person where they are

- **Does:** On the map, a person taps somebody, types a message and sends it. PadSpan says it on a speaker in the room of that person, with the sender's name first. With no such speaker, it goes to the person's phone. For a person who is out, it waits. It says at once when it cannot send. The sender sees a message that waits and can cancel it, and so can an administrator.
- **Remembers:**
  - whether it is on, the voice, and the quiet hours in which the phone gets each message. An administrator sets them. One for the house. It is off by default.
  - each message that waits, with its text, its sender, the person who gets it and its time. PadSpan removes it when it is delivered or canceled, or when its time is over. It is never in a PadSpan backup.
  - how the last message of each sender ended, with no text, for 24 hours.
- **Limits:** It needs a Pro key and Home Assistant 2024.10. 300 characters. A message waits 12 hours at most, 5 for one person and 20 in all. One message every 5 seconds for a sender, and 6 a minute for one person. A room that is older than one minute does not count. PadSpan waits 45 seconds at most for a room that changes, and one and a half minutes for a person who comes home.
- **Outside:** Home Assistant's text to speech, media players of Sonos, Music Assistant and Squeezebox, Assist satellites, persons, and the Companion app.


### FN174 Announce a message in a room

- **Does:** A person picks a room, types a message, and PadSpan says it there for whoever is in it, with the sender's name first. A person can speak instead of typing, and then reads the text before sending it. It says at once when a room has nothing that can speak.
- **Remembers:**
  - for each screen, the room of its last announcement.
- **Limits:** The limits and the quiet hours are those of a message to one person. A browser gives the microphone only over HTTPS.
- **Outside:** The speakers as for one person, and Home Assistant's speech to text.

### FN175 Turn room lights on and off as people move

- **Does:** When a person with a named device comes into a room, PadSpan turns on the lights of that room. When the room stays empty for its delay, it turns them off. A light that somebody turns off by hand stays off until everyone left the room and somebody comes back. A motion sensor in the room turns the light on sooner, but never without a tracked person. The setup shows for each room who is in it and whether a light was turned off by hand.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - for each room that a person added: its lights and switches, its delay, when it turns on (always, after sunset, or below a level of a light sensor), its quiet hours, and its sensors.
  - for each named device, whether it counts. Each one counts, except a guest tag.
  - After a restart, PadSpan does not know which light somebody turned off by hand. PadSpan then switches nothing in a room until somebody comes or goes.
- **Limits:** A delay of 30 seconds to an hour, with 2 minutes by default. A room counts as left after everyone is out of it for one minute. A sun or a light sensor with no value counts as dark.
- **Outside:** Lights, switches, light sensors and motion sensors in Home Assistant.

### FN284 Wait before a device changes room

- **Does:** A device moves to another room only when that room's scanner stays ahead for some time, so that it does not jump. A clear move next door needs half of the time.
- **Remembers:**
  - the time. A person sets it. One for the house.
- **Limits:** 0 to 300 seconds, with 40 by default.

### FN285 Hold a device's room through a short gap

- **Does:** The room of a device stays on the screens for some time when no scanner hears it. It changes only what shows.
- **Remembers:**
  - the time. A person sets it. One for the house. It is off by default.
- **Limits:** 0 to 600 seconds, where 0 means off.

### FN286 Match the live signal with the calibration points

- **Does:** PadSpan compares what the scanners hear with what they heard at each calibration point. The nearest points give the device one place in the house with its floor and its height, and the map draws the device there. The place between the scanners decides the room first, and the match decides it when that gives no room. A person can choose a learned model instead, which is experimental. **Pick the better method for this house** uses the way that did better on hidden calibration spots.
- **Remembers:**
  - which of the two it is, and whether PadSpan picks the better way. A person sets them. One for the house. The match is the default, and the pick is off.
- **Limits:** 5 calibration points or more, and two scanners or more that hear the device now. The 3 nearest points count, and the one that fits clearly best counts most. A scanner that misses one update keeps its last real reading for a short time.

### FN287 Say that a room is uncertain

- **Does:** When too few scanners hear a device, or no calibration point fits, the device keeps its room and is marked as unsure.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** Fewer than 3 scanners.

### FN288 Use motion sensors to decide between two rooms

- **Does:** When two rooms read almost the same, motion and occupancy sensors and the usual moves decide.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - the usual moves from room to room, which PadSpan learned.
- **Outside:** Motion and occupancy sensors in Home Assistant.

### FN289 Keep still things where they are

- **Does:** While the signal of a device does not change, one swing does not move it to another room or floor.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.

### FN290 Let the calibration help to pick the floor

- **Does:** The calibration and the distances to the scanners help to pick the floor, only where a test in this house shows that this is clearly better.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - the result of the test.

### FN291 Follow a device along its path on a map of the signal

- **Does:** Where a vacuum or the calibration measured enough, PadSpan follows a device along its path, with a map of what each scanner hears where. It does not place the device anew at each update.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - the map of the signal, from the readings.

### FN292 Learn the signal of each room by itself

- **Does:** With **Adaptive Learning** on, PadSpan learns the usual moves between rooms, and the signal of each room from devices whose room is certain, and from pinned beacons. A restart loses nothing that it learned. It pauses in a room where the daily check often finds it wrong. A person clears what it learned, and the calibration points stay. It is experimental.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - what it learned for each room, and in which rooms it pauses.
  - whether PadSpan also learns how much weaker a scanner on another floor hears. A person sets it. One for the house. It is off by default.


### FN293 Tune the distance and the smoothing of the signal

- **Does:** A person changes the numbers for the distance sensors, for the smoothing of the signal, and for how high a carried device is.
- **Remembers:**
  - the signal at 1 meter, how fast the signal falls with distance, the two numbers of the smoothing, and the height of a carried device. A person sets them. One of each for the house.
- **Limits:** -59dBm at 1 meter by default, from -100 to 0. A fall of 2.5 by default, from 1 to 4. The two numbers of the smoothing are 3 and 8 by default. A height of 1m by default, from 0 to 3.

### FN294 Choose how often the rooms are worked out

- **Does:** A person sets the time between two updates of the rooms, and how much of the processor the work may use.
- **Remembers:**
  - the time, and the processor mode: with Home Assistant, held to one core, or on a core of its own. A person sets them. One for the house.
- **Limits:** 1 to 60 seconds, with 5 by default.

### FN295 Watch the accuracy with devices that never move

- **Does:** A person marks a device as fixed on the **Traceback** screen, and PadSpan shows how far its place seemed to move there.
- **Remembers:**
  - which devices are fixed. A person sets them.

### FN296 Forget passing devices after some time

- **Does:** A device with no name leaves the lists some time after its last signal, and leaves the history after a few days. A device with a name stays.
- **Remembers:**
  - the two times. A person sets them. One for the house.
  - for each device with no name, when it was heard first and last.
- **Limits:** 4 hours by default in the lists, from 1 minute. 10,000 devices with no name at most in the history. 1, 2, 7 or 14 days in the history, with 1 as the default.

### FN331 Keep the last room of each device

- **Does:** PadSpan keeps the last room in which it saw each device, so that a person can find a thing that no scanner hears now. A device never goes back to an unknown room after a restart. A person can clear the last room of one device.
- **Remembers:**
  - for each device, its last room and when that was. It stays until a person clears it. It is in the backups, and a restore joins it with what came after. A device that nobody named or follows is not in it.
- **Limits:** Only a command clears the last room of one device, and no screen offers it.

### FN342 Keep a device on its floor and indoors

- **Does:** A reading from another floor counts for less. While a device is indoors, the readings for a room on an outdoor floor count for less too, and a move between indoors and outdoors needs a clear vote or a place on the map that agrees. When all scanners hear a device more weakly than they hear anything inside the house, and that lasts, PadSpan puts it into the area of the outdoor scanner that hears it best. One strong signal brings it back inside.
- **Remembers:** nothing
- **Limits:** 15dB weaker for an outdoor room, and 10dB weaker for a scanner on another floor, or what PadSpan learned for the two floors. The weak signal must last about 30 seconds.

### FN371 Place the devices without anything learned

- **Does:** To find out whether learned data puts devices in wrong rooms, a person makes PadSpan ignore everything that it learned or smoothed. It then places devices by the live signals and the places of the scanners alone. The calibration points and the configuration stay. **Resume Normal** ends it, and the status dot is amber until then.
- **Remembers:**
  - that it is on. It survives a restart of Home Assistant, and it continues until a person ends it.

### FN378 See how far each device moved

- **Does:** For a period that a person chooses, a table shows how far each device moved, how often it changed its room, and how much of its movement was real and not noise. A person marks a device that never moves. The distance that such a device shows is then the error of the house, and PadSpan rates it Excellent, Good, Fair or Poor.
- **Remembers:**
  - which devices never move. A person sets it. One list for the house.
- **Limits:** From 15 minutes to 7 days by a button, with 4 hours at first, or a number of minutes. The table has 50 devices at most. It needs the recorded places.

## The calibration

### FN109 Decide a room's floor by the loudest scanner of each floor

- **Does:** Beside an open staircase, a scanner on the floor above can hear a device more loudly than the scanners on its own floor. With this switch, PadSpan works out the place as before, and it names the floor by each floor's loudest scanner. It applies to each device.
- **Remembers:**
  - whether it is on. An administrator sets it. It is off by default.
- **Limits:** It changes the floor when another floor leads by 8dB for two readings in a row, and it goes back when the lead is under 4dB.

### FN110 Correct the places in a room by what a vacuum showed

- **Does:** In a room where the vacuum's readings agree that PadSpan's places are off to one side, PadSpan moves the later places of each device back by that distance. The card says for each room how many readings it has and whether it is corrected, waiting or left alone. PadSpan works the corrections out again after each clean, and it judges each new set on readings that came later. A room that got worse is held back. When a scanner moves, a wall changes or the radio model changes, the old corrections stop.
- **Remembers:**
  - whether it is on. An administrator sets it. It is off by default.
  - each set of corrections with its time: for each room, the distance and the direction, and how well it did later. **Go back to the previous corrections** uses the set before. **Undo** switches off both this function and the floor by its loudest scanner, and puts every set away. PadSpan keeps the last 20 sets, and the last 5 times that a person pressed **Undo**.
  - which set is in use, because it is not always the newest one, and from which sets a person went back. PadSpan never uses such a set again.
- **Limits:** 2.5m at most, and less near a wall. It needs 4 readings at 3 different spots over 2 cleans. A room whose places are within half a meter is left alone.

### FN111 Find scanners that are in the wrong place

- **Does:** From what PadSpan already stored, it lists the scanners whose place on the map is worth a look, with a link to each. It has three checks: whether the signal fits over the collected points and the runs, the same over the vacuum's stops alone, and whether the readings of a scanner changed on a date. A scanner is listed when two of the three agree, or when one alone is very strong. It moves nothing.
- **Remembers:**
  - for each scanner, that a person said **It's placed right**.
  - which finding that answer was about. Another finding about the same scanner puts it on the list again.
- **Limits:** A scanner needs six spots of the vacuum over 3m that lie around it. The check over the collected points needs 8 stays of a person or 40 stops of the vacuum.

### FN112 Clean up calibration points and scanners that look wrong

- **Does:** Once a vacuum gave readings, an administrator lets PadSpan compare the older calibration with what a vacuum heard, and gets a list. For a point, a person keeps it, counts it as half, moves it or deletes it. For a scanner, a person says that its place is right, ignores its readings from before a date, or moves it. The card says before each change what it does to the test spots. A backup comes first. **Undo** puts one change back exactly.
- **Remembers:**
  - for each point, that a person kept it, and its lower weight.
  - for each scanner, the date before which its readings do not count.
  - the last 20 changes that a person made here, each with what it was before.
  - for each kept point, how many contradictions there were. After more of them, the point comes back to the list.
- **Limits:** A point is listed when the vacuum contradicts it at 4 different spots or more. A point that a person placed by hand is asked about twice.

### FN139 Walk a room to calibrate it

- **Does:** A person picks the phone or the tag to carry, the floor and the room, and walks through that room until a ring is full. PadSpan shows how different the room sounds from the closest other room. The person saves the walk or discards it. PadSpan then tests itself again and shows the score before and after. A new walk of a room replaces only the earlier walk of that room, and a person can remove one walk.
- **Remembers:**
  - whether the function is on. A person sets it. It is on by default. The walks stay in use when it is off.
  - for each room, one walk with its points: what each scanner heard, the device, and the time.
- **Limits:** 90 seconds. The room must be on the map of the house.

### FN382 Walk the house with the phone's camera to calibrate it

- **Does:** A person walks through the house with a phone that follows its own place with its camera, and carries the device that the scanners hear. PadSpan ties each signal to the place where the phone was at that moment, and makes calibration points from it. One walk covers as many rooms and floors as the person likes.
  - **Start.** The person picks the device to carry, as for a room walk, and opens **Walk a room** in the calibration on that phone. A card says whether this browser can do it, and prepares the 3D house. **Start the AR walk with depth** opens the camera over the whole screen, with all buttons on top of the picture. A second button starts the same picture without the depth sensor. That one cannot find the phone's place, so it cannot record.
  - **Find the phone's place.** The person chooses the room they stand in, or leaves it at any room, and taps **Find my place**. They aim a small square first at the floor and then at the walls, and move the phone slowly. The phone measures the distance to what it sees. PadSpan looks for the place and the direction at which these distances fit the walls of the 3D house, again and again while the scan runs. The 3D house appears over the camera picture as soon as there is a first answer, and moves when a better answer comes. PadSpan says whether the place still changes, holds or is sure. The person taps **Done** when the drawn walls lie on the real walls. The house is then locked to the picture.
  - **Correct it.** With **Adjust**, the person moves or turns the house by small or large steps and makes it fainter or stronger. **Place again** throws the place away and starts a new scan. **Plan** shows a plan of the floor with the phone on it, and **Hide house** takes the drawn house away.
  - **Record.** The person taps **Record**, walks slowly, and taps **Stop**. PadSpan counts the signals during the walk.
  - **Save or not.** PadSpan shows how many points it can save and how many it left out because they lie in no room. **Save** stores them and starts the accuracy test again. **Discard** throws the walk away. **Undo** takes back the walk that was just saved, and only that one. Leaving with **Exit AR** before the save throws the walk away.
- **Remembers:**
  - for a walk: only its number. Each of its points carries it. PadSpan makes it. There is no list of the walks, and nothing else about a walk stays.
  - for each point: its place in meters, its floor, the height of the phone above that floor, its device, the time of the save, that a camera walk made it, the number of its walk, and for each scanner up to 200 signal values with their middle value, their spread and their count. PadSpan works all of it out, and the person only chose the device. It has no room's name and no spot on a floorplan's picture. There is no limit on the number of points or walks. A point stays until a person takes back the walk or erases the point.
  - for each scan of the walls: one record with the measured distances, the places of the phone, the walls of the house at the height of the phone and the answers that PadSpan found. It serves only to study a wrong answer later. PadSpan keeps the newest 30 for the house in Home Assistant's own folder. No screen shows them.
  - in the phone's own browser: nothing. The chosen device, the chosen room, the place of the house, the steps of the correction and the strength of the picture are gone when the page closes.
- **Limits:**
  - The phone needs a browser that can show things over its camera and follow its own place, such as Chrome on an Android phone, and a depth sensor or a depth estimate that the browser may read. The view inside an app may not have it. The page must come over https.
  - The phone needs its connection to Home Assistant for the whole recording. One message that fails ends the recording, and the walk cannot be saved.
  - The house needs at least one room with a drawn outline. The 3D house is ready after a few seconds, and PadSpan gives up after 40 seconds.
  - One walk at a time for the house. A new one closes an open one without a save. With **Enhanced security** on, only an administrator records.
  - The scan: 10 minutes at most. The square covers 10 degrees of the view. Distances from 0.5m to 3.5m count. Nothing counts while the phone turns faster than 45 degrees per second. PadSpan works out the place about every 3 seconds. The place is certain when 3 answers in a row lie within 0.25m and 4 degrees on one floor, and fit clearly better than every other place.
  - The correction: steps of 10cm and 2 degrees, or 50cm and 15 degrees. The house shows at 85% strength at the start, and from 10% to 90%.
  - The recording: no fixed time. It is made for about 30 minutes. It stops taking in more after 400,000 signals or 120,000 places of the phone, and does not say so.
  - A point: one for each cube of 50cm that the phone went through, with at least 3 signals from a scanner and at least 2 such scanners. A walking speed over 2m per second, a gap of more than half a second, and each moment when the camera lost its place do not count. A point outside every drawn room is left out. The height is kept from 0m to 3m.
  - **Undo** works until the person starts the next recording or leaves the camera picture. After that, a person can only erase the points one by one, or all points of the house.
- **Outside:** WebXR in the phone's browser, with its tracking, its depth and its detected walls. On Android the phone's ARCore does that work. Home Assistant's Bluetooth gives the signals.

### FN140 Go through the calibration step by step

- **Does:** **Guided calibration** takes a person through five steps: check where the scanners are, choose the device with the floor and the time at each spot, walk the house, compute the model, and finish. A mark on the floorplan shows the next target. A person leaves at any time and keeps each saved point.
- **Remembers:**
  - the points. The step stays while PadSpan is open in the browser, and a reload of the page starts at the first step again.

### FN141 Take a calibration point at a spot

- **Does:** A person taps the floorplan where they stand, starts the collection, stands still, and then saves the point or discards it. PadSpan says when no scanner hears the device.
- **Remembers:**
  - for each calibration point: its place in meters, its floor, its room, its device, its time, how it was made, and how strongly each scanner heard the device. It stays until a person erases it.
  - nothing about the scanners of that time. PadSpan works out from the points themselves which scanners were in use when, and marks a point that was **taken with other receivers**.
  - for each point, the height of the device above the floor, from 0m to 3m. A point with no height counts as carried.
  - for each scanner at a point, how much its signals differed and how many there were. A point with too few signals is marked.
- **Limits:** 15, 30, 60 or 90 seconds, with 15 at the start and 60 recommended. The floorplan needs a scale. 10 to 20 spots for each floor and at least 3 for each room are recommended.

### FN142 See where to stand next

- **Does:** **Roam** shows which parts of a floor the calibration covers well, partly or not at all, and marks the next target.
- **Remembers:** nothing

### FN143 Take a calibration point from a beacon that lies somewhere

- **Does:** With **Beacon Tune**, a person puts a beacon somewhere and drags its marker to that spot. PadSpan reads the beacon and saves one calibration point. A guide can choose the next best spot for a beacon and mark it on the floorplan. The person puts the beacon there and starts the reading, or skips the spot. When the beacon moves, PadSpan reads it again. After several moves within a short time, PadSpan asks whether the earlier points of that beacon were wrong, and deletes them on a yes, together with its automatic points. Points that a person took with the same device in the hand stay.
- **Remembers:**
  - for each placed beacon, its place on the floorplan. A person sets it.
  - the calibration points, each with the beacon that made it.
- **Limits:** 60 seconds. The question comes after three moves within 6 minutes. It is experimental.

### FN144 Pin a beacon that never moves

- **Does:** A person checks **Pin here: it never moves** for a placed beacon. PadSpan then shows it in that room and does not work out a room for it. A table shows how far the live place of each pinned beacon is from its pin. A phone or a followed tag is never pinned.
- **Remembers:**
  - for each beacon, that it is pinned, where, and its height above its floor. A person sets them. A check mark pins it at once.

### FN145 Take calibration points from pinned beacons by itself

- **Does:** With **Auto-Cal** on, PadSpan adds a calibration point from each pinned beacon again and again. A house that has such points gets one card that tells an administrator how many there are, with **Stop new ones** and **Leave it on**. When a person unpins a beacon, PadSpan removes its automatic points, after a backup. Points that an earlier version left are listed with **Remove them**.
- **Remembers:**
  - whether it is on. A person sets it. It is off on a new install.
  - for each point, that PadSpan took it by itself.
  - that an administrator answered the card.
- **Limits:** One point every 10 minutes at most, and 50 points for each beacon, with the oldest first to go. Two scanners or more must hear the beacon well.

### FN146 See how accurate the calibration is

- **Does:** **Results** shows the share of test spots in the right room, and how far off a place usually is. PadSpan hides one spot with its neighbors and with every point that the same pinned beacon made, and checks where it puts a person there. It tests both ways to place a person and says which one did better. A list shows the rooms that need work, each with the room that it is most often mixed up with.
- **Remembers:**
  - the scores of the last test, with when it ran.
- **Limits:** A spot hides each point within 1.5m. It needs 4 points or more. A room with fewer than 3 points or under 70% right is in the list.

### FN147 Say what would improve the accuracy most

- **Does:** **Results** gives one suggestion, the first that fits: measure a floorplan, calibrate the house, set the heights of the scanners, set the heights of the floors, compute the model again, add points in a room, or walk the house again.
- **Remembers:** nothing
- **Limits:** It suggests a new walk when the newest point is over 90 days old.

### FN148 Work out the radio model by itself

- **Does:** The radio model says how far away a device is when a scanner hears it with a certain strength. PadSpan works it out again after a change in the calibration, in a scanner or in a wall. It tests several ways, one of them from the pinned beacons, on calibration spots that it hides, and on the vacuum's spots, and it changes to another way only where that one is clearly better. **Signal vs distance** shows what it came from and how it did. **Compute Model** lets a person start it by hand.
- **Remembers:**
  - the model: for the house and for each scanner, how its signal falls with distance, and what it was worked out from.
  - for each beacon and each phone, its own strength.
- **Limits:** One or two minutes after a change. 4 points or more for the accuracy. It never changes a calibration point.

### FN149 Look through the calibration points and erase them

- **Does:** The **Model** tab lists each calibration point, with one row for all automatic points of a pinned beacon, and a person erases one point, all points of one floorplan, or all points. It shows for each scanner how strongly it hears the points.
- **Remembers:** nothing
- **Limits:** PadSpan asks once more before it erases one floorplan's points or all points, and no undo takes that back. A backup comes first, and with no backup PadSpan erases nothing.

### FN150 Save the calibration points to a file and read them back

- **Does:** A person exports all points to a file and imports such a file. The import leaves out the points that the house already has.
- **Remembers:** nothing of its own.
- **Limits:** A JSON file.

### FN151 Compare the signal with the distance at each spot

- **Does:** **Accuracy by spot** is a table with one row for each calibration point and one column for each scanner. The color of a cell says that the signal fits the real distance, or that it makes the point seem farther or closer, or that the scanner never heard it.
- **Remembers:** nothing
- **Limits:** It needs a model that PadSpan computed.

### FN300 Check the calibration for gaps and old readings

- **Does:** With **Check Now**, a person lets PadSpan check the calibration for gaps, for old readings and for a scanner that reads much stronger or weaker than the others. The result names up to three spots for each floorplan at which to stand. PadSpan never starts this check by itself, and its reminder switch changes nothing.
- **Remembers:**
  - the reminder switch. A person sets it. One for the house. It is off by default.
  - when a person last ran the check.
- **Limits:** The rebuild does not build the reminder switch, by the owner's decision. **Check Now** stays.

### FN301 Use scanners as beacons at a known place

- **Does:** A placed scanner that also sends a PadSpan beacon counts as a beacon that is pinned at that scanner. The pin follows the scanner, and nobody can move it. No list and no map shows it as a device, and it gets no entity in Home Assistant.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Public names:** the beacon ID `fde3b150-2f64-43ba-aee9-867f75ee4a6f`, with a major and a minor from the scanner's address

### FN302 Compare the strength of the beacons

- **Does:** A report shows the signal profile of each beacon. A person takes a beacon out of its group in the report, and can put it back. The report changes no position.
- **Remembers:**
  - whether the report shows. A person sets it. It is on by default.
  - for each beacon, whether it stands alone in the report.

## The vacuums

### FN073 Reach a vacuum that runs Valetudo

- **Does:** A person gives the address of the vacuum, and its user and password when its login is on. PadSpan then talks with the vacuum itself, and it needs no entity in Home Assistant and no MQTT. For a vacuum that Home Assistant knows over MQTT, PadSpan offers the address in one tap.
- **Remembers:**
  - for each vacuum, its address, its user and its password. An administrator sets them.
- **Outside:** Valetudo, over the network at the vacuum's address.

### FN074 Reach a vacuum through Home Assistant

- **Does:** A person picks one of the vacuums in Home Assistant. The list says how far PadSpan goes with each: room location runs, its map with its live place, or its card only. PadSpan reads nothing from a vacuum before a person picks it.
- **Remembers:**
  - for each vacuum, its vacuum entity in Home Assistant. An administrator sets it. A vacuum with an address goes by its address.
- **Outside:** Home Assistant's vacuum entities, with the integrations for Dreame, Xiaomi Miio, Roborock, Ecovacs, Shark and Valetudo, and the Xiaomi Cloud Map Extractor.

### FN075 See what works with a vacuum

- **Does:** The vacuum's card goes through each feature and says that it works, or the one thing to do with a link to its place, or that it does not work and why. It says when the map and the place come through the cloud of the manufacturer, and how often.
- **Remembers:** nothing

### FN076 Have more than one vacuum

- **Does:** An administrator adds another vacuum on the card. Each one has its own card, map, link to a floor, presets, configuration, beacon, runs and program switch, and tabs with their names. **Remove this vacuum** deletes its link, its presets, its runs and its configuration in PadSpan. The calibration points that it added stay.
- **Remembers:**
  - each vacuum with its name and everything that is its own. The readings of the program and the corrections from them belong to the house.
  - for each screen, which vacuum was used last.
- **Limits:** Five vacuums. The first one is never removed this way, only unlinked.

### FN077 Make a floorplan from a vacuum's map

- **Does:** A person switches the feature on and imports the map of a vacuum as a new floorplan with its rooms. Rooms that the house already has stay as they are.
- **Remembers:**
  - whether **Robovac Import** is on. A person sets it. One for the house.
  - the floorplan with its rooms and its scale, and which vacuum it came from.
  - the map camera or the image in Home Assistant from which PadSpan reads the map, where a person picked one.
- **Limits:** It needs a Pro key, a Bright Pro key or the add-on for vacuums.
- **Outside:** Valetudo, or the map camera of the vacuum in Home Assistant, or a map file.

### FN078 Line a vacuum's map up with the rooms of a floor

- **Does:** On a floor with rooms, PadSpan draws the vacuum's map over them where it fits best, with a score and the room that each room of the vacuum lands in. A person drags it, nudges it and turns it, and then links it. The house's rooms never change. The vacuum then shows live on that floor and can run in its rooms. **Undo** takes a link back.
- **Remembers:**
  - for each vacuum, the floor that its map is linked to, with the position and the turn of the map in the house. An administrator sets it.
  - the vacuum's earlier maps, until a person removes them.
- **Limits:** A map file cannot link a vacuum.

### FN079 Line a vacuum's saved map up by itself

- **Does:** After the vacuum saved its map, PadSpan tries each floor that has rooms. When it is sure, it links the map at once and offers **Undo**. When it is not sure, it draws the map over the rooms and waits for **Link it**. While the vacuum maps a floor again, PadSpan lines the new map up from the place and the direction of its dock. A map that the vacuum did not save is never lined up.
- **Remembers:**
  - for each vacuum, the place and the direction of its dock on the map that is linked.
  - how well an automatic line-up fits, as a score in percent, and that PadSpan made it by itself.
  - the link that was there before an automatic line-up, for **Undo**.
  - that a line-up from the dock is only for the time of a mapping run. The saved map must then fit the rooms too.
- **Limits:** Sure means a good fit, nearly all of the vacuum's floor inside the rooms, and no other floor that fits nearly as well.

### FN080 Say that a vacuum's map changed

- **Does:** A vacuum can lose its map and make a new one, or show another saved map. PadSpan sees it, says so on the card, and offers to fit the new map to the floor again. It starts no run and names no rooms while the map does not fit.
- **Remembers:**
  - for each vacuum, what it needs to recognize its linked map.

### FN081 Send a vacuum to map a floor

- **Does:** An administrator sends a vacuum to map the floor on which it is. The card shows how much floor it covered, its battery and the time. It says whether the vacuum saved the map. PadSpan asks before a new mapping run over a saved map.
- **Remembers:** nothing that lasts. For 3 hours PadSpan knows that it started the run, so that it can line the new map up from the dock. A restart loses that, and the vacuum continues to map.
- **Limits:** The vacuum must charge on its dock with 40% battery or more. It is for the Dreame family.
- **Outside:** The Dreame integration in Home Assistant.

### FN082 Back up a vacuum's map and restore it

- **Does:** PadSpan makes the vacuum keep a copy of its saved map after its rooms have names, and at any time with **Back up now**. When the vacuum shows another map, the card offers to restore the copy first, with its date.
- **Remembers:**
  - for each vacuum, the last copy that PadSpan made: its date and its map. PadSpan reads from the vacuum whether the copy is still there.
- **Limits:** The Dreame family.
- **Outside:** The Dreame integration in Home Assistant.

### FN083 Name a vacuum's rooms from the floorplan

- **Does:** PadSpan matches each room of the vacuum to the rooms of the house by the floor that they share, and lists the names. A room of the vacuum over two rooms of the house can be split along the wall between them. Two of its rooms in one room of the house get numbers, or are merged. A person changes the list and presses **Name them on the vacuum**. One question names everything that happens.
- **Remembers:** nothing. The names are in the vacuum.
- **Limits:** The vacuum's map must be saved and lined up.
- **Outside:** The Dreame integration in Home Assistant, or Valetudo.

### FN084 See a vacuum live on the maps

- **Does:** The vacuum shows on the Atlas and in the 3D house where it is now, with its name. A tap opens its small card, and a press and hold opens its full card. The vacuum shows even when people and tags are hidden. A tap and a badge say how far along a clean is.
- **Remembers:**
  - for each vacuum, whether its live position is on.
- **Limits:** It needs a Pro key, a Bright Pro key or the add-on for vacuums.

### FN085 Open a vacuum's card from each screen

- **Does:** A round button in the corner of the map opens the full card. With several vacuums, it opens the one that cleans, or the one that this screen used last. A smaller card can show above it with the state, the battery and the presets.
- **Remembers:**
  - for each screen, whether the button shows, and whether the small card shows. A person sets each one. The small card is off by default.
  - for the 3D house, whether a vacuum's rugs and its furniture are laid out. A person sets each. One for the house.
- **Limits:** The button is only for an administrator.


### FN086 Start, pause and dock a vacuum

- **Does:** The card shows what the vacuum does and its battery, with **Start**, **Pause** and **Dock**. It says when a vacuum does not answer. During a room location run it offers only **Dock (ends the run)**.
- **Remembers:** nothing
- **Limits:** The full card is only for an administrator. Anyone at the screen can start a clean, pause it and dock the vacuum on the small card.
- **Outside:** Valetudo, or Home Assistant's vacuum actions.

### FN087 Choose whether a vacuum vacuums or mops

- **Does:** The cards show the vacuum's cleaning mode, and a tap changes it: **Vacuum**, **Mop**, **Vacuum + mop**, or **Vacuum, then mop** where the vacuum has it. It is the vacuum's own setting, which each clean follows.
- **Remembers:** nothing. The mode is in the vacuum.
- **Outside:** Home Assistant's integrations for Dreame, Ecovacs and Valetudo over MQTT.

### FN088 Choose the mode in which new cleans start

- **Does:** An administrator sets the mode in which a clean begins when PadSpan starts it: **Vacuum**, **Mop**, **Vacuum + mop**, or **Last used**. PadSpan sets the vacuum to it just before the clean. A mode that a person taps just before a start wins for that one clean. If the mode cannot be set, the clean does not start.
- **Remembers:**
  - for each vacuum, the mode for new cleans. An administrator sets it. It is **Last used** by default.

### FN089 Clean the whole house or chosen rooms

- **Does:** The cards list **Full house**, and then each room that the vacuum can clean. A person taps rooms, and **Go** starts one clean of them in the order of the taps. **Full house** asks first. A room that is not on the vacuum's map any more is refused, and nothing is cleaned. The card says when the vacuum does not start. An administrator confirms which room of the vacuum is which area in Home Assistant, as the card proposes it.
- **Remembers:**
  - the picked rooms, only on that screen. PadSpan forgets them when the clean starts, when the card closes, or when the vacuum cleans.
  - that a person agreed once to clean by Home Assistant's own rooms.
- **Limits:** PadSpan forgets the picked rooms after 5 minutes with no tap. Rooms that are cleaned as zones go four at a time at most, and five on a Roborock. The card says so when the vacuum does not clean one minute after the start.
- **Outside:** Valetudo, or Home Assistant's vacuum actions and its cleaning by area.

### FN090 Set up a cleaning preset

- **Does:** An administrator gives a name to a group of rooms, and the cards list it as a button that starts a clean of them. The rooms are the vacuum's own rooms, or rooms of the house that are cleaned as zones, or areas in Home Assistant. A room that is gone from the vacuum's map is struck through until a person sets the preset up again.
- **Remembers:**
  - for each vacuum, each preset with its name and its rooms in their order. An administrator sets them. PadSpan deletes the preset when a person removes the vacuum.
  - for each room of a preset, the name and the size that it had in the vacuum. When the vacuum gives the number to another room, PadSpan starts no clean and asks for a new setup of the preset.
- **Limits:** 12 presets for each vacuum, with 40 rooms each.

### FN091 See how far along a clean is

- **Does:** While a vacuum cleans, the cards and the maps show the rooms that it cleans and how far along it is in percent. The number comes from the vacuum, or PadSpan estimates it from the area that is clean and the rooms of the clean.
- **Remembers:**
  - for the clean that runs, its rooms, until a restart. After a restart only the vacuum's own number shows.
- **Limits:** It never shows 100% before the clean ends. With no number and no estimate, it shows none.

### FN092 Send a vacuum home after an error

- **Does:** When a vacuum stops with an error during a clean that PadSpan started, PadSpan sends it to its dock. If it then only stands there, PadSpan sends it once more, and never a third time. The cards say in which room and when it stopped, with the vacuum's own words for the error, and what came of it. A vacuum that a person paused is left alone.
- **Remembers:**
  - for each vacuum, whether it also does this for cleans that started outside PadSpan. An administrator sets it. It is off by default.
  - for each vacuum, the last stop with its time, its room, its error and its result, until the next clean.
  - for the clean that runs, whether PadSpan started it, how often it sent the vacuum home during this stop, and whether a person has the vacuum in hand.
- **Limits:** After an error that lasts half a minute.

### FN093 See a vacuum's own map on its card

- **Does:** The card draws the vacuum's map with its rooms, its dock and its place. **House** shows the floorplan with the vacuum, and **Both** shows the two together. A vacuum with no map data shows the picture of its map camera.
- **Remembers:**
  - for each browser, which of the three a person chose last.
- **Limits:** It reads the map every 10 seconds while the card is open.

### FN094 Change a vacuum's own settings from PadSpan

- **Does:** The card lists each setting that the vacuum has in Home Assistant, in groups: cleaning settings, sound, do not disturb, maintenance and others. A change goes straight to the vacuum. A button that resets or deletes something asks first, and so does the choice of another map.
- **Remembers:** nothing. The settings are in the vacuum.
- **Outside:** The vacuum's entities in Home Assistant.

### FN095 Learn the rooms with a vacuum that carries a beacon

- **Does:** An administrator sticks a Bluetooth beacon on the vacuum and starts a room location run, for all rooms or for one. The vacuum drives to spots in each room and stands still there while PadSpan listens to the beacon. Then it goes home. **Stop** ends a run. The card shows the score of a person's own test spots before and after the run. A run ends when a person takes the vacuum over, when a schedule starts it, or when its battery is low.
- **Remembers:**
  - for each vacuum, which beacon is on it. An administrator sets it.
  - for each run: its vacuum, its map, its start and end, how it ended, and the scores before and after.
  - for each spot of a run: its place, its room, the direction of the vacuum, and each scanner's readings. The spots stay with the run, even when they do not go into the calibration.
  - that a person agreed once to a kind of vacuum that PadSpan did not drive before.
  - A run that a restart stopped is over, and its points stay.
  - for each point of a run, the height of the beacon on the vacuum.
  - for the last run, how many spots it skipped, which rooms were too small for a spot, and that the vacuum could not be sent back to its dock.
- **Limits:** Spots about 1.5m apart and 40cm or more from a wall. About 20 seconds at each spot. Two hours for a run. A run starts only while the vacuum charges on its dock with 40% battery or more, and it ends below 20%. A backup of the calibration comes before each run. PadSpan keeps the last 20 runs, and each older one whose points are still there.
- **Outside:** Valetudo, or the integrations for Dreame, Xiaomi Miio and Roborock in Home Assistant.

### FN096 Notice that the beacon fell off during a run

- **Does:** PadSpan compares the readings of the spots with each other. When the readings do not change while the vacuum moves on, the beacon came off. The run ends there, the card says so, and the later spots go neither into the calibration nor into the search for mistakes. At the end of a run, the vacuum goes back to one or two earlier spots to check.
- **Remembers:**
  - for each run, the spot from which the beacon was off.
- **Limits:** A scanner counts at a spot with 8 readings or more. It needs three scanners to show a fall. Two spots 2m or more apart with readings that stay within 2dB show it.

### FN097 Choose how much a vacuum adds to the calibration

- **Does:** A slider says how much the vacuum's spots count: **Off**, **Light**, **Medium** or **Heavy**. Nothing is picked before a person picks it, and a run needs it. When a person moves it, the card says what it changes for the earlier runs, and a person applies it to them or leaves them.
- **Remembers:**
  - for each vacuum, the choice, or that nobody chose yet. An administrator sets it.
  - for each calibration point from a vacuum, its run or its clean, and its weight.
  - for the earlier runs, the choice by which they count, when a person moved the slider and left them as they are.
  - the last change of the earlier runs, for **Undo this change**.
- **Limits:** Light adds a point at a quarter weight, where no point lies within 1m and the room has fewer than 3 points, or where PadSpan was more than 1m wrong. Medium adds one at half weight where no point lies within 1m. Heavy adds one at full weight where the vacuum has none within 0.5m. Several visits to one spot within 0.5m share the weight of one point.

### FN098 Take back what one run added

- **Does:** **Undo this run** takes out exactly the calibration points that one run added, and no others. Each earlier run whose points are still there has its own undo, even after a person restored a backup.
- **Remembers:**
  - for each run, which calibration points came from it.
  - that a person deleted a point by hand, so that no later choice brings it back.
  - for each run, that a person took it back. Its spots no longer count, not even for a new choice of the slider or for the search for mistakes.

### FN099 Add the spots that an earlier version held back

- **Does:** Runs from earlier versions can have spots that wait for the answer to an old question. The card lists them, and an administrator adds them. PadSpan can also go through earlier cleans and list how many points each one can give, and a person adds them for each clean.
- **Remembers:**
  - for each run or clean, that its spots wait, or that a person said that its beacon was off. The wait is only for the setup: it comes from a question of earlier versions.
- **Limits:** PadSpan leaves out the waiting spots of a run after 7 days.

### FN100 Read the Wi-Fi signal where a vacuum is

- **Does:** At each spot of a run, the vacuum reports its Wi-Fi signal. With a switch, PadSpan also reads it while the vacuum cleans. The map of the Wi-Fi coverage shows both, and other integrations can read them.
- **Remembers:**
  - for each vacuum, whether it collects while it cleans. An administrator sets it. It is off by default.
  - each reading with its place, its signal, its frequency band, its access point and its time, separately for spots and for cleans.
- **Limits:** The last 2,000 readings at spots, and the last 5,000 on the move. A reading every 5 seconds while it cleans. A reading on the move counts as a tenth of one at a spot.
- **Outside:** Valetudo, or the vacuum's entities in Home Assistant.

### FN101 Pause a clean to read the beacon

- **Does:** The **Beacon improvement program** makes the vacuum stop during its ordinary cleans at a place that it already cleaned. PadSpan listens to the beacon there, and then the same clean continues. A mapping run that PadSpan started makes such stops too. PadSpan never sends the vacuum anywhere for it. A clean that mops makes no stop. Its status says **Pausing for a beacon reading** with the seconds left.
- **Remembers:**
  - for each vacuum, whether the program is on. An administrator sets it. It is off by default.
  - for each vacuum, whether it also pauses cleans that started outside PadSpan. It is off by default.
  - for each stop: its place, its room, its time and each scanner's readings.
  - for the clean that runs, that it is PadSpan's own, with its rooms, so that the stops continue after a restart.
- **Limits:** 90 seconds for a stop. The stops add 30% to a clean at most.
- **Outside:** Valetudo, or Home Assistant's vacuum actions.

### FN102 Skip a beacon stop or leave the program out for one clean

- **Does:** Anyone at the screen can end a stop at once with **Skip**. **Bypass beacon improvement program** makes the next clean, or the one that runs, go with no stops. After that clean the program continues by itself.
- **Remembers:**
  - for each vacuum, that the next clean goes with no stops.

### FN103 Never leave a vacuum paused after a beacon stop

- **Does:** PadSpan starts the vacuum again when a stop ends early for any reason, such as a low battery or a restart of Home Assistant. When somebody else commands the vacuum, the clean makes no more stops. When the vacuum does not continue, the cards say so with **Resume**. After its first stop, PadSpan checks that the same clean continued. If not, or after two failed stops in a row, it switches the program off and says why.
- **Remembers:**
  - for each vacuum, the stop that runs, so that a restart can end it.
  - for each vacuum, why the program switched itself off.
  - for each vacuum, that the first check passed, how many stops failed in a row, and that the stops of a mapping run failed.
- **Limits:** PadSpan asks about a stop that it finds more than 3 minutes late after a restart.

### FN104 See how accurately PadSpan places a vacuum's beacon

- **Does:** The card scores where PadSpan placed the beacon at rest against where the vacuum was: the right floor and the right room with a range, the typical error, and one line for each room. A map shows each survey spot as right, wrong room, wrong floor or not visited yet. It also shows the last clean with its readings, the time that they added, and why a clean made none.
- **Remembers:**
  - the survey spots, a fixed set. Nothing is ever tuned on them.
  - for each reading, where PadSpan placed the beacon and where the vacuum was.
  - for each reading, what says whether it counts: how far the vacuum moved, how far it was from its dock, and its status at the start and at the end.
  - for each clean, its readings, the time added, and the reason for none.
  - for each reading, how old the signal was from which PadSpan placed the beacon. An old place does not count.
  - for each clean, whether the vacuum's map still fit the house. If not, none of its readings count.
- **Limits:** About one survey spot for every 5m² of a room.

### FN105 Say that the beacon fell off during a clean

- **Does:** When the beacon's readings stay the same while the vacuum cleans far away, the card says **Beacon fell off on last run**, the vacuum button flashes, and the phones that get alerts are told once. The later readings of that clean do not count, and no stop follows until a person presses **It's back on** or PadSpan sees the beacon ride again. When the alarm was wrong, it goes away by itself.
- **Remembers:**
  - for each vacuum, that its beacon is off, and since when.
  - the last room near which the beacon still moved. The card and the message name it.
  - for the clean that runs, which readings came before the beacon fell off. Only these count.
- **Limits:** After about two minutes with readings that stay the same.
- **Outside:** Home Assistant's notify services.

### FN106 Turn a clean's readings into calibration points

- **Does:** With the slider on Light, Medium or Heavy, the readings of a clean add calibration points while the vacuum cleans, after a backup and never at a survey spot. On Heavy, the moments at which the vacuum stood still by itself add points too. The card lists for each clean how many readings became points and why the others did not, each clean with its own undo.
- **Remembers:**
  - for each clean, its readings and which calibration points came from it.
  - for each clean, that a person took it back. Its readings never become points again.
  - for each clean, the line-up of the vacuum's map at that time.
- **Limits:** One stop in four goes to a survey spot. A spot from an earlier clean takes three visits at most.

### FN107 Keep the readings of the beacon program

- **Does:** PadSpan records the readings at each stop, a reading at the dock at night, one after a clean, the vacuum's track, the moments at which it stood still, and how strongly each scanner heard the beacon during the whole clean. **Download the readings** saves them as one file. Nothing leaves the house.
- **Remembers:**
  - all of these for the house, with the vacuum that each came from. PadSpan's own backup leaves them out.
  - for each vacuum, the day of the last reading at the dock.
- **Limits:** 50MB at most, and 24 months at most, with the oldest months first to go. PadSpan keeps the signal of the last 40 whole cleans, with a value every two seconds, and it is not in the download. The dock reading takes 2 minutes at 03:00, after 30 minutes of charging.

### FN108 See what a vacuum found wrong in the house's map

- **Does:** The card lists what looks wrong, each with how sure it is: a scanner whose place or signal is worth a look, floor that the vacuum drives on and that no room covers, calibration points in the wrong room, and doors and openings. For a doorway, it asks whether it is a door that is usually open or closed, an open space, a wall, or one room instead of two. The answer **one room** changes nothing by itself, and a person merges the rooms on the map. Nothing changes before a person chooses it. An answer changes only the walls that positions use, after a backup. Each finding has **Show me** and **Ignore**, and each change has an undo.
- **Remembers:**
  - for each finding, that a person ignored it, or the answer.
  - what each answer changed, so that the undo can take it back, the newest first.
  - for each finding about which a person was not sure, when that was. PadSpan asks again after 7 days.

## Home Assistant

### FN048 Leave the data of Bermuda out

- **Does:** PadSpan runs beside the integration Bermuda and changes nothing in it. The devices of Bermuda show up in PadSpan as devices of their own. With **Ignore all Bermuda integration data**, PadSpan uses its own readings alone.
- **Remembers:**
  - whether it is on. A person sets it. One for the house.
- **Outside:** The integration Bermuda, through its entities in Home Assistant.

### FN152 See the power of the house

- **Does:** The **Energy** screen shows the power of the house now, the standby power while everyone is out, the power in empty rooms, today's use and cost of each room and device, and the health of the sensors.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - which metered devices are always expected to run. An administrator sets them. Their power does not count for an empty room.
  - after how long a room counts as empty, and whether the screen shows who was home at a jump in the power. A person sets them.
  - whether the classic layout of the Atlas shows the power of each room. A person sets it. One for the house. It is off by default.
  - for the standby power, the power of the house every 5 minutes while everyone is out or Vacation Mode is on, for the last 14 days.
- **Limits:** It needs a Pro key or the add-on for energy. A room counts as empty after 1 to 240 minutes, with 15 by default. The jumps cover 7 days, and only administrators see who was home.
- **Outside:** Home Assistant's Energy setup.




### FN153 See the Wi-Fi coverage of the house

- **Does:** The screen **Wi-Fi coverage** draws for each floor and each band how strongly the access points hear the house, for all of them or for one. A table gives each room with its middle reading and a word for it. A list says what to fix, the most urgent first. An administrator puts each access point on the map like any other device, and says which Wi-Fi device is which phone. Until then the drawing shows the access point where the devices that hear it best suggest it.
- **Remembers:**
  - for each access point, its place on the map. An administrator sets it.
  - for each browser, whether the vacuum's readings show.
  - UniFi Utopia keeps the readings of the survey, and which Wi-Fi device belongs to which phone. PadSpan asks it for both.
- **Limits:** It needs a Pro key or the add-on for Wi-Fi coverage. It shows only while the survey answers. The colors go from -85dBm to -45dBm. The readings come from phones that sit still for about a minute, from the scanners, from placed devices, and from a vacuum.
- **Outside:** The integration UniFi Utopia with its Wi-Fi survey.




### FN176 Give each named device a tracker and sensors

- **Does:** Home Assistant gets one device for each named device in PadSpan, with a tracker whose state is the room, a sensor for the room, a sensor for the distance to the nearest scanner, and one distance sensor for each scanner. A person attaches the tracker to a person in Home Assistant. The attributes give the signal, how certain the room is, the last room, and why it is in this room. A person can switch off each kind of entity.
- **Remembers:**
  - for each kind of entity, whether PadSpan makes it. A person sets it. One for the house.
  - for each device, the ID that its entities keep, even after a new name or a new address.
  - for each device, its last room.
  - for a device whose address changes, how many addresses it had and five of them.
- **Limits:** The attributes that change at each update stay out of Home Assistant's history. The attribute that says why the device is in this room is there only with a switch of its own, which is off by default. The position as latitude and longitude is there only when the house has an origin. A distance sensor for a scanner comes when that scanner first hears the device.
- **Outside:** Home Assistant's device tracker and sensor entities.
- **Public names:** `device_tracker.<device>` with the attributes `address`, `padspan_id`, `rssi`, `age_s`, `user_label`, `home`, `last_room`, `guest_session`, `guest_name`, `guest_since`, `guest_until`, `guest_off_limits`, `guest_in_off_limits`, `source_type`, `latitude`, `longitude` and `gps_accuracy`. `sensor.<device>_area` with `kind`, `address`, `padspan_id`, `rssi`, `age_s`, `sources`, `home`, `last_room`, `room_confidence`, `rssi_margin_confidence`, `room_unsure`, `ibeacon_uuid`, `ibeacon_major`, `ibeacon_minor`, `num_addresses`, `all_addresses` and `room_reason`. `sensor.<device>_distance` with `rssi`, `tx_power`, `age_s` and `room`. `sensor.<device>_distance_<receiver>` with `scanner`, `rssi`, `age_s` and `room`. The unique IDs `padspan_ha__<id>__tracker`, `padspan_ha__<id>__area`, `padspan_ha__<id>__distance` and `padspan_ha__<id>__dist__<receiver>`.

### FN177 Give the count of people as a sensor

- **Does:** Home Assistant gets a sensor with the estimate of how many people are in the house, with the fewest and the most, the known people with their rooms, and the evidence of each room.
- **Remembers:**
  - whether PadSpan makes it. A person sets it. It is off by default.
- **Limits:** A new value every 30 seconds. It is one sensor for the house, and the rooms are in its attributes.
- **Outside:** A Home Assistant sensor.
- **Public names:** `sensor.padspan_occupancy_occupancy` with `minimum`, `maximum`, `confidence`, `known`, `unknown`, `people` and `rooms`.

### FN178 Say who is in a part of a room

- **Does:** A person draws a sub-zone inside a room, such as a bed, a couch or a desk, or makes it from a piece of furniture, and gives it a name. Home Assistant gets a sensor with the names of the devices in it, and one that is on while somebody is in it. A sub-zone can have a presence sensor of its own: while that is on, each named device of the room counts as in the sub-zone.
- **Remembers:**
  - for each sub-zone: its name, its outline, its room, its floor, its presence sensor, and how far and how long a device must be in or out before it counts. An administrator sets them.
  - whether PadSpan makes the sensors. A person sets it. It is off by default.
- **Outside:** Home Assistant sensors.
- **Public names:** `sensor.padspan_<sub-zone>_who` and `binary_sensor.padspan_<sub-zone>_occupied`, each with `people`, `count`, `room`, `floor_id` and `subzone_id`.
- **Limits:** 200 sub-zones. Only a command makes one from a piece of furniture, and no screen offers it. At first, a device counts from 0.1m inside, and it leaves from 0.3m outside, each after 5 seconds.

### FN179 Give PadSpan's own state to Home Assistant

- **Does:** PadSpan has a device in Home Assistant with sensors for its own work: how many calibration points there are, the typical error, the share of rooms that are right, how far the pinned devices drift, and how many scanners have a place. Buttons restart PadSpan and start and stop a signal recording, and a sensor says that a recording runs.
- **Remembers:** nothing of its own.
- **Limits:** A new value every 30 seconds. The button starts a recording of 60 minutes.
- **Outside:** Home Assistant sensors, a binary sensor and buttons.
- **Public names:** `sensor.padspan_calibration_points`, `sensor.padspan_positioning_typical_error`, `sensor.padspan_positioning_rooms_right`, `sensor.padspan_pinned_devices_drift`, `sensor.padspan_receivers_placed`, `binary_sensor.padspan_capture_recording`, `button.padspan_restart`, `button.padspan_capture_start`, `button.padspan_capture_stop`. The attributes `taken_by_hand`, `automatic`, `method`, `spots`, `rooms_right_pc`, `knn`, `spatial`, `untestable_rooms`, `room_spots`, `pinned`, `over_2m` and `worst`.

### FN180 Restart PadSpan without Home Assistant

- **Does:** An administrator starts PadSpan again with an action, and Home Assistant continues to run.
- **Remembers:** nothing
- **Public names:** `padspan_ha.restart`

### FN181 Say which devices belong in which room

- **Does:** An automation gives PadSpan a list of the devices that belong in each room. PadSpan compares it with what it hears now and shows the ones that are missing. A person clears the entries of entities that Home Assistant does not have any more.
- **Remembers:**
  - for each room, the devices that belong in it. The action replaces the whole list. A new room name carries through to it.
- **Public names:** `padspan_ha.set_room_tag_map` with `room_tag_map`

### FN182 Give the list of devices to a script

- **Does:** An action returns each named device with its room, its signal and its age, and makes a notification with the list unless the caller switches that off.
- **Remembers:** nothing
- **Outside:** Home Assistant's notifications.
- **Public names:** `padspan_ha.dump_devices` with `notify`, and the answer with `devices`, `count`, `version` and `timestamp`

### FN183 Fire events when a named device moves

- **Does:** Home Assistant gets an event when a named device comes home and when it leaves. With a switch, a followed device that changes room also fires an event, and it counts as a scan of a tag in Home Assistant. The screen lists the ID of that tag for the followed devices, so that a person can write an automation.
- **Remembers:**
  - whether the events for a change of room are on. A person sets it. One for the house. They are off by default.
- **Limits:** One change of room every 30 seconds for a device. The first update after a restart does not count as an arrival. The list shows 10 devices. For a device that is followed by its address, the pre-engine version listed a different ID from the one that the event has. The rebuild lists the ID that the event has, by the owner's decision.
- **Outside:** Home Assistant's event bus and its tags.
- **Public names:** `padspan_device_arrived` with `device_key`, `label` and `room`. `padspan_device_departed` with `device_key` and `label`. `padspan_room_change` with `object_key`, `label`, `from_room`, `to_room`, `tag_id` and `timestamp`. The tag IDs `padspan_…`.

### FN184 Name a device by a tap on an NFC tag

- **Does:** With a switch, a phone that scans an NFC tag makes PadSpan name the strongest device with no name in that phone's room. An event says whether it did.
- **Remembers:**
  - whether it is on. A person sets it. One for the house.
- **Outside:** NFC tags through Home Assistant.
- **Public names:** `padspan_nfc_identify_result` with `success`, `object_key`, `label`, `room`, `rssi`, `tag_id` and `reason`

### FN185 Follow a phone when it scans an NFC tag

- **Does:** With a switch, PadSpan follows a phone by its BLE Transmitter after the phone scanned an NFC tag. An event reports it.
- **Remembers:**
  - whether it is on. A person sets it. One for the house.
- **Outside:** NFC tags and the Companion app through Home Assistant.
- **Public names:** `padspan_phone_autolinked` with `device_id`, `device_name` and `ibeacon_key`

### FN186 Give a guest's stay to automations

- **Does:** Home Assistant gets a sensor that is on while a guest's tag is in the house, attributes on the tag's tracker, and an event when a stay starts or ends, and when the guest arrives, leaves or is in an off-limits room.
- **Remembers:** nothing of its own.
- **Limits:** The sensor is there from the first time that guest tags are on.
- **Outside:** A Home Assistant binary sensor and events.
- **Public names:** `binary_sensor.padspan_guest_home` with `guests`. `padspan_ha_guest` with `type` (`started`, `arrived`, `left`, `off_limits`, `ended`), `session`, `guest`, `tag`, `room` and `how` (`manual`, `scheduled`, `stale`).

### FN187 Answer the question of which room a person is in

- **Does:** PadSpan has an intent for Home Assistant's Assist. A card shows the sentences to add, with a copy button and examples with the names of the house. After a person adds them, Assist says in which room a named device is, that it is away, that the room is not known, or that nobody has that name. It also finds a name that only starts with the word, and takes the one that was heard last.
- **Remembers:** nothing
- **Limits:** The answer says `probably` when the room's confidence is below 0.5. The answers are in English.
- **Outside:** Home Assistant's Assist.
- **Public names:** `PadSpanWhereIs` with the slots `padspan_person` and `name`

### FN188 Publish the named devices over MQTT

- **Does:** With a switch, PadSpan publishes the room, the state and the distance of each named device as retained messages after each update. It is experimental.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Outside:** MQTT, through Home Assistant's MQTT integration.
- **Public names:** `padspan/devices/<device>/state` with `room`, `rssi`, `age_s`, `home` and `room_confidence`, `padspan/devices/<device>/area` and `padspan/devices/<device>/distance`

### FN189 Use blueprints for lights that follow people

- **Does:** Three Home Assistant blueprints switch lights by PadSpan's room sensors: the lights of one room, the lights of whichever room a person walks into, and the lights off in an empty room.
- **Remembers:** nothing
- **Outside:** Home Assistant's blueprints.
- **Public names:** the blueprints `room_lights_follow_people`, `lights_on_in_whichever_room` and `room_lights_off_when_empty`

### FN303 Give a device's place as latitude and longitude

- **Does:** A person says where the house is on Earth and how it is turned. The trackers then have a latitude and a longitude, and Home Assistant's map draws them. A person sets the direction as a number, or turns the compass in the 3D house, where the sun moves with it. An undo puts the old direction back.
- **Remembers:**
  - the latitude and the longitude of the house's zero point, and the direction of the house from north. A person sets them. One for the house. The 3D house uses the same direction.
- **Limits:** It is off while the place is empty.
- **Outside:** Home Assistant's map.

### FN304 Switch something when a device arrives or leaves

- **Does:** A person makes a simple rule in PadSpan: when a device arrives or leaves, a light, a switch, a scene or a script turns on or off. A person switches a rule off or deletes it.
- **Remembers:**
  - each rule: its device, whether it is for an arrival or a departure, what it switches, and how. A person sets them.
- **Outside:** Home Assistant's lights, switches, scenes and scripts.
- **Limits:** Only a light, a switch, a scene or a script, and only on or off. A rule never unlocks a door and never switches an alarm.

### FN305 Read the rooms of Ripple as motion

- **Does:** With the integration Ripple, each of its rooms counts as motion in that room, and its other sensors do not count for the room in which they hang.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** It needs a Pro key or an add-on.
- **Outside:** The integration Ripple in Home Assistant.

### FN306 Import from ESPresense Companion

- **Does:** An administrator gives the address of ESPresense Companion, and PadSpan imports its floors, its rooms and the places of its scanners. It only adds: a floor or a room that is already there stays as it is. A new import takes the places of these scanners again and keeps a room that a person gave them.
- **Remembers:**
  - the address. An administrator sets it.
  - the room of each scanner that Home Assistant has no device for: the room whose outline contains it, or the room with its name.
- **Outside:** ESPresense Companion, over HTTP.
- **Limits:** No pictures, no calibration points and no configuration of devices are imported.

### FN336 Leave the other integrations as they are

- **Does:** PadSpan reads the devices, the entities, the areas and the settings of other integrations, and it changes none of them by itself. Only a button that a person presses changes one thing: a phone's key in Private BLE Device, the area of a scanner or a light, a sensor of the Companion app that was switched off, or the removal of an area or an entity.
- **Remembers:**
  - what the door builder made in Home Assistant, so that **Remove** deletes exactly that.
- **Outside:** Every other integration in Home Assistant.

### FN337 Delete an entity from Home Assistant

- **Does:** An administrator deletes one entity from Home Assistant's registry on the **Manage** screen.
- **Remembers:** nothing
- **Outside:** Home Assistant's entity registry.

### FN372 See PadSpan's entities and what uses them

- **Does:** A list shows each entity that PadSpan made in Home Assistant with its state, whether it works, and the automations that use it. It says which ones nothing uses. Beside it, a page explains each kind of entity, with examples of automations to copy.
- **Remembers:** nothing
- **Outside:** Home Assistant's entity registry and automations.

### FN373 Install OS 2 Local for Control4 from PadSpan

- **Does:** An administrator installs the integration OS 2 Local for Control4 from a card, looks for an update, and takes the installation back. The Overview offers it once.
- **Remembers:**
  - that a person closed the offer. One for the house.
  - each folder of a Control4 integration that the installation replaced, as a backup with its time. The undo puts the newest one back.
- **Outside:** The integration OS 2 Local for Control4 and the server of its releases.
- **Limits:** It needs a Pro key or its add-on. Nobody sees the card or the offer before the integration is published, and it was not published in the last version before the engine. After that, the offer goes to a house whose Control4 failed to start or runs OS 2. A house with a local Control4 integration of its own gets none.

### FN379 Delete a PadSpan device from Home Assistant

- **Does:** A person deletes a device that PadSpan made from its page in Home Assistant, once nothing uses it any more. PadSpan refuses it for a device that still has its name, for a sub-zone that is still there, and for the count of people while its sensor is on.
- **Remembers:** nothing
- **Outside:** Home Assistant's device registry.

## The Atlas

### FN190 Keep an alarm until somebody looks at it

- **Does:** PadSpan watches each leak, smoke, gas and carbon monoxide sensor in Home Assistant. An alarm stays in PadSpan for a time or until somebody resets it, even when the sensor goes quiet. A red banner on every screen of PadSpan names it with **Reset**, and its room gets a red ring on the Atlas. The reset asks once more and never touches the sensor. When the sensor still reports the alarm at the end of the time, the alarm stays until the sensor is quiet. The banner also shows while the sample house shows.
- **Remembers:**
  - for each alarm: its sensor, its kind, and when it started. It survives a restart.
- **Limits:** 2 days. A sensor with no value does not count as quiet.
- **Outside:** Binary sensors in Home Assistant.

### FN191 Leave out sensors that are not leak sensors

- **Does:** Rain sensors and other moisture sensors do not cause a leak alarm. PadSpan leaves out the rain sensor of the Atlas and the rain sensors of known weather integrations by itself. An administrator marks another sensor as **Not a leak sensor**, or counts one that PadSpan left out. A list shows each one with its reason.
- **Remembers:**
  - for each such sensor, the choice of an administrator: not a leak sensor, or always a leak sensor.
- **Limits:** The known integrations are WeatherFlow Forecast, Velux, Ecowitt, Homematic IP, Rachio and Hydrawise. Smoke, gas and carbon monoxide are never left out this way.
- **Outside:** Moisture sensors in Home Assistant.

### FN192 Send a message when an alarm goes off and when it ends

- **Does:** PadSpan sends one message when an alarm starts, one when somebody resets it or it ends, and one when it is still on after its time. The messages go to each target of the Follow alerts, or to a target that PadSpan picks when there is none.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is on by default.
  - for each alarm, which of its messages went out, so that none comes twice after a restart.
- **Limits:** Five targets at most.
- **Outside:** Home Assistant's notify services.

### FN193 See the house alarm and arm it

- **Does:** The emergency button on the Atlas shows each alarm panel of Home Assistant by the color of its shield. A person arms and disarms it there, each time with a question, and with a code when the alarm wants one. When the alarm goes off, every screen shows it in the red banner with the sensor that set it off.
- **Remembers:** nothing. PadSpan never keeps the code.
- **Limits:** The state and the arming need a Pro key, a Bright Pro key or the add-on for alarm and security. The alarm that goes off shows without a key.
- **Outside:** Alarm panels in Home Assistant, such as Alarmo.

### FN194 Warn about something that is left open

- **Does:** With **Alert pulse** on, a room gets an amber ring when a window or a cover is open while it rains or snows, or when a door, a window, a gate or a cover is open for a long time. On a wall screen, a banner names the worst alert and how many more there are.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** 6 hours.
- **Outside:** Doors, windows and covers in Home Assistant, and the weather of the Atlas.

### FN195 Report that Vacation Mode stopped

- **Does:** PadSpan sends a message when Vacation Mode reaches its end date, and when somebody turns it off, with the time, the person, and the app or the browser. Home Assistant has a sensor and an event for it.
- **Remembers:**
  - for the last end: when it was, and who or what did it.
- **Limits:** Five targets at most, besides the notification in Home Assistant.
- **Outside:** Home Assistant's notifications, notify services, a binary sensor and events.
- **Public names:** `binary_sensor.padspan_vacation_mode` with `since`, `routine` (`own`, `resumed`, `standin`, `none`), `source` (`last_week`, `month`), `paused_someone_home`, `ends`, `intensity`, `after_dark_only`, `pause_when_home`, `bedtime`, `max_on_minutes`, `max_lights_at_once`, `anchor_lights`, `last_off` and `last_off_by`. `padspan_ha_vacation_mode` with `on` and `how` (`panel`, `resumed`, `end_date`, `reset`, `paused_home`, `unpaused`).

### FN202 See and switch the lights and devices on a map of the house

- **Does:** The Atlas draws the floors and rooms with the lights, fans, locks, sensors, doors and windows. A tap switches a light or a fan, a tap on a sensor says what it reads, and a tap on a lock opens its card. A temperature has a color by its reading, and a motion sensor flashes and then fades. A box names the devices that lie on top of each other. A list under the map has each device, including the ones with no place, and a tap on a motion sensor shows its last 7 days. **Find active** goes to the next device that does something now.
- **Remembers:**
  - for each browser, which kind of device is in front, and the last brightness of each light, so that a tap brings it back as bright as before.
- **Limits:** Blue under 20°, red from 20°, and bright orange over 34°. Motion stays quiet for a few minutes after a restart.
- **Outside:** Home Assistant's lights, fans, locks, sensors and covers.

### FN203 Open the Atlas as a page of its own

- **Does:** Home Assistant's sidebar has the Atlas as a page of its own, without the rest of PadSpan. An administrator can take it out of the sidebar.
- **Remembers:**
  - whether the page is in the sidebar. An administrator sets it. One for the house. It is on by default.
- **Outside:** Home Assistant's sidebar.

### FN204 Place a light or a device on the map

- **Does:** A person puts a Home Assistant device at the spot where it is, and can move it later. Several devices can go one after another, and one tap spreads the devices of a room that have no place yet inside its outline. A device with no place shows in its room by its area in Home Assistant.
- **Remembers:**
  - for each placed device, its place and its floor. A person sets it.
  - which lights are hidden from the Atlas, and which entities it leaves out or takes in on purpose. A person sets them.
- **Limits:** A device outdoors stands on a floor of the flat map, beside the room that it is next to.
- **Outside:** Home Assistant's entities.


### FN205 Give a light its real shape, size and angle

- **Does:** A person draws a light as a pendant, a sconce, a strip, a chandelier or another shape, in real centimeters and at its real angle. A person can pick several lights, move them together, give them the look of one light, and go back and forward through the changes before the save. Without a key it shows as a plain marker, and its shape stays for later.
- **Remembers:**
  - for each placed device, its shape, its size and its angle. A person sets them.
  - for each placed light, the color of its marker, which shows when the light reports no color. A person sets it. It is amber at first.
- **Limits:** It needs a Pro key, a Bright Pro key or the add-on for smart lighting.

### FN206 Set the height of a device

- **Does:** A person sets how high above the floor a device is: at a spot that fits its kind, in centimeters, or at the default. A list sets several at once. The 3D house uses it.
- **Remembers:**
  - for each placed device, its height, or the default. A person sets it.
- **Limits:** It needs a Pro key.

### FN207 Control a whole room

- **Does:** A tap on a room's name shows each device in it, switches all its lights on or off, and starts the room's scenes and scripts. A floor has such a sheet too.
- **Remembers:** nothing
- **Limits:** Six scenes and scripts at most.
- **Outside:** Home Assistant's scenes and scripts.

### FN208 Lock and unlock a door from the map

- **Does:** A lock on the map shows its state, and its card has **Lock** and **Unlock**. **Unlock** asks first.
- **Remembers:**
  - for each placed lock, its place, as for any device.
- **Outside:** Home Assistant's locks.

### FN209 Reverse a door sensor that reports backwards

- **Does:** A person inverts the sensor of a door or a window that shows open while it is shut.
- **Remembers:**
  - for each door or window, whether its sensor is inverted. A person sets it.

### FN210 Open and lock a door from one card

- **Does:** A person links a door or a window on the map to what opens it and to what locks it. A tap on the door then opens one card with its state, **Open**, **Close** or **Trigger**, and the lock.
- **Remembers:**
  - for each door or window, its opener and its lock. A person sets them.
  - which covers, switches, buttons and scripts are openers. A person checks them.
- **Limits:** It needs a Pro key, a Bright Pro key or the add-on for alarm and security. A cover with no sensor reports by itself whether it is open.
- **Outside:** Home Assistant's covers, switches, buttons, scripts and locks.

### FN211 Move the shades of a room

- **Does:** A room's sheet lists each blind and shade with how far it is open, with **Open**, **Stop** and **Close**, and a button for all.
- **Remembers:**
  - for each screen, whether it shows them. On the classic layout, one choice serves the house. It is off by default.
- **Limits:** Garage doors, gates, doors, windows and openers are never in it.
- **Outside:** Home Assistant's covers.

### FN212 Run a scene from a row of small maps

- **Does:** Under the map, one tile for each scene and for each house preset on one floor shows a small map of the lights that it uses. A tap runs it, and a tap while all its lights are on turns them off. An administrator opens Home Assistant's scene editor from there.
- **Remembers:** nothing
- **Outside:** Home Assistant's scenes.

### FN213 Control the music of a room

- **Does:** A room's sheet has a row for each player: on, off, mute, the volume, the source, the sound mode, the tone settings, and play, pause and skip with the title and the cover. A person groups rooms that play the same music. On a Music Assistant player, a person searches for music, picks from what was played or liked, or brings the music of another room here. A badge on the map shows a room that plays.
- **Remembers:**
  - for each screen, whether it shows the music. On the classic layout, one choice serves the house. It is off by default.
- **Limits:** It needs a Pro key or the add-on for audio. Four calls a second at most while a person moves the volume. Music Assistant needs Home Assistant 2025.1.
- **Outside:** Home Assistant's media players and their settings, and the integrations for Control4 and Music Assistant.

### FN214 Match the audio players to the rooms

- **Does:** An administrator says in which room each player is, or that it is not on the map. PadSpan guesses the first time from the area or the name. Several players can share a room in an order, and the map follows the first. The administrator renames, hides and sorts the sources of a player, and limits its volume.
- **Remembers:**
  - for each player: its room and its rank there, or that it is not on the map. A match also stays for a player that is not there now.
  - for each player: its volume limit, and for each source its own name, its rank, and whether it is hidden.
  - whether other players, such as TVs, are offered.
  - that a person matched the players once. PadSpan does not guess a room after that, not even for a player that a person took out.
- **Limits:** A volume limit of 10% to 100%.
- **Outside:** Home Assistant's media players.

### FN215 Turn a room or all music off

- **Does:** **Room off** turns off the lights and the players of a room, and never a lock, a shade, a thermostat or a plug. **Any audio in house off** asks first and turns off each player that plays. A player that cannot be turned off is paused, stopped or muted.
- **Remembers:** nothing
- **Outside:** Home Assistant's lights and media players.

### FN216 Color the rooms by temperature, humidity or carbon dioxide

- **Does:** A chip on the Atlas steps through the kinds that the house has sensors for, and colors each room from its own sensors. Nothing crosses a wall, and a room with no sensor has no color.
- **Remembers:**
  - whether the chip is there. A person sets it. One for the house. It is off by default.
  - for each browser, which of the three colorings shows.
- **Limits:** It needs a Pro key or the add-on for climate and air quality. A reading that is older than an hour does not count. A temperature is blue below 19°C, green from 20.5°C to 23.5°C, amber at 25°C and red at 28°C. A humidity is orange at 20%, green from 40% to 60% and blue at 70%. Carbon dioxide is green at 400ppm, yellow at 1,000ppm and red at 1,500ppm.
- **Outside:** Home Assistant's sensors.

### FN217 Set the thermostats of a room

- **Does:** A room's sheet shows each thermostat with its mode and its setpoint, or its two setpoints for a range, with buttons to change them, and the room's temperature and humidity.
- **Remembers:**
  - for each screen, whether it shows them. On the classic layout, one choice serves the house. It is off by default.
- **Limits:** It needs a Pro key or the add-on for climate and air quality.
- **Outside:** Home Assistant's climate entities.

### FN218 Make a wall dimmer and its smart bulbs one light

- **Does:** An administrator joins a wall dimmer or a switch with the smart bulbs that it feeds. Home Assistant gets one light for this power team. **On** powers the bulbs and sends them their brightness and color again. The wall control still works, and a low dimmer sets how bright the bulbs go. **Off** turns the bulbs off or cuts the power. The card says what the team does and which bulb did not answer. Lights beside the team can share its color and keep their own on and off.
- **Remembers:**
  - for each team: its name, its dimmer or switch or none, its bulbs, and what off does. An administrator sets them.
  - for each light that shares the color: what powers it, and a color that was set on it alone.
  - for each team, whether the lights that share its color also follow the brightness of the day.
  - for each team, the brightness and the color that a person set.
- **Limits:** A new team, a change and a removal need a Pro key, a Bright Pro key or the add-on for smart lighting. A team that already exists keeps switching without one. A fade takes 100 minutes at most.
- **Outside:** Home Assistant's lights and switches.
- **Public names:** `light.<power team>` with the effects `Adaptive` and `Sleep`, and with `padspan_power_team`, `team_id`, `power`, `bulbs`, `phase`, `missing`, `follows_the_day`, `turns_off`, `waking`, `fading`, `brightness_follows`, `going_off` and `colour_only`

### FN219 Make a team of lights follow the day

- **Does:** A power team is cool and bright at midday, warm at sunrise and sunset, and dim at night. It stops when a person chooses a color or a brightness, until the team turns on again. **Sleep** is one dim and warm light. An administrator changes the curve, and for each team when its day starts and ends.
- **Remembers:**
  - for each team: whether it follows the day, the numbers of its curve, its start and end of the day as an offset or as a fixed time, the earliest and the latest time for each of the two, and whether a color that was set by hand stays for the day.
  - for each team, after how long the day leads again when a person changed something by hand, or only at the next turn-on. An administrator sets it.
  - for each team, a color that a person set for the day, and the days of its last wake-up and its last bedtime, so that a restart never repeats them.
- **Limits:** One step every minute. A color that was set by hand ends at four in the morning. The brightness goes from 1 to 100%, the color from 1500 to 9000K, and an offset from -180 to 180 minutes. The day leads again after 24 hours at most. It needs a key or an add-on, as for a new team.


### FN220 Wake a person with a light

- **Does:** On the chosen days, a power team that is off comes on dim and warm and fades to full light by the chosen time. After a while, the light goes back to the day. A team that is on is left alone, and one in **Sleep** wakes from there. One press skips the next morning.
- **Remembers:**
  - for each team: whether the wake-up is on, a time for each day of the week, how long it fades, the brightness and the color at its end, and how long that light stays before the day leads again. An administrator sets them.
  - for each team, the morning that a person skipped.
- **Limits:** A fade of 1 to 90 minutes. The light stays for 12 hours at most, or until somebody turns it off. It needs a key or an add-on, as for a new team.

### FN221 Give the map a theme for show

- **Does:** **Showcase** gives the whole map one of its themes, with its colors, edges, glow and light pools. One theme draws a forest around the house, in 3D too.
- **Remembers:**
  - the theme. A person sets it. One for the house. Whether the show mode is on stays too.
  - that the show mode was on before. The first time, a house in a country or a region with a lot of forest gets the forest theme by itself, and never over a theme that a person picked.
- **Limits:** 20 themes. It needs a Pro key, a Bright Pro key or the add-on for looks.

### FN222 Draw the glow of a light into its room

- **Does:** **Automorph** draws a soft glow from each fixture out into its room in a chosen style. It changes the map and not the lights.
- **Remembers:**
  - the style. A person sets it. One for the house, with whether it is on, how far the glow goes, how hard its edge is, and how faint it is.
- **Limits:** 16 styles. It needs a Pro key, a Bright Pro key or the add-on for smart lighting.

### FN223 Save a look of the map

- **Does:** A person saves the theme, the style, and if wanted the floor, the spacing and the layout under a name, and brings the look back with **Apply**.
- **Remembers:**
  - each look with its name and its values. A person sets it.
  - for each look, also the switches for what the map draws, how far the glow goes, how hard and how faint it is, and the zoom.
- **Limits:** 50 looks at most. It needs a Pro key or the add-on for looks.

### FN224 Save the state of the whole house and bring it back

- **Does:** A house preset keeps the state of each light and each fan. **Apply** asks first and puts the whole house back that way. Locks are never in it.
- **Remembers:**
  - each preset with its name, and for each light and fan whether it is on, its brightness, its color, its effect and its speed. A person sets it.
  - for each fan, also its mode, whether it swings, and the direction in which it turns.
- **Limits:** 20 presets at most, with 300 devices each. It needs a Pro key or the add-on for vacation mode and presets.
- **Outside:** Home Assistant's lights and fans.

### FN225 Make the house look lived in

- **Does:** An administrator turns Vacation Mode on, and can first see what it would switch in the next 24 hours. From Home Assistant's history, PadSpan learns when each light is on for each day of the week. It switches the lights like that, a little at random. A banner on the Atlas has a slider for how much it switches. An administrator can limit it: only after dark, an end date, a pause while somebody is home, a bedtime, the longest time for a light, the most lights at the same time, and lights that stay on through the evening. The routine is the same day last week, or the average of that weekday over the last month. PadSpan checks the lights again and again, so a light that somebody switches by hand can go back to the routine. A trip that continues within a few weeks uses the routine that it had.
- **Remembers:**
  - whether it runs, since when, who turned it on or off, and each of its options. An administrator sets them. One for the house. A restore of a backup leaves it as it is.
  - the learned routine of the trip, and the routine of the last trip.
  - the earlier vacations, so that the routine never learns from days on which the house was empty.
  - what it switched and when it was on, for 14 days.
- **Limits:** 3 weeks for a trip that continues. The bedtime moves up to 20 minutes each night and holds until 5 in the morning. The slider goes from 5% to 100%. The start after sunset can move from 60 minutes before to 120 after. The card offers from 30 minutes before. A light stays on for 15 to 720 minutes at most, or with no limit. The number of lights that are on at the same time can have a limit of 1 to 50, and up to 10 lights can stay on through the evening. It needs a Pro key or the add-on for vacation mode and presets.
- **Outside:** Home Assistant's history, lights and persons.



### FN226 Show rain and snow around the house

- **Does:** The Atlas draws rain or snow around the house while it falls outside, and never over a room. It is heavy during a warning, or when the weather says so. Dew on a rain sensor does not count as rain while the sky is clear.
- **Remembers:**
  - whether it is on, the rain sensor, the weather entity, the warnings sensor, and the strength. A person sets them. One for the house. It is on by default.
  - since when the rain sensor is wet, so that one that is stuck for hours does not count.
  - whether the 3D house draws rain and snow too. A person sets it. One for the house. It is on by default.
- **Limits:** Strength from 0.5 to 1.5. Snow at 1°C or colder. A rain sensor with no report for 3 hours does not count, and neither does one that says wet for more than 3 hours while the weather entity says dry. The weather stays for 2 minutes when a sensor stops for a moment. It moves with a Pro key, and it stands still without one.
- **Outside:** Home Assistant's weather, rain sensors, and the warnings of Environment Canada, MeteoAlarm, DWD, NINA, Météo-France and two integrations for the USA.


### FN227 Test the emergency lights

- **Does:** A red button on the map switches all emergency lights on, and the end of the test leaves on the ones that were on before. **Force off** turns each one off and asks for a second tap. The end of the test turns no light off when an emergency automation ran since the start. The button's card lists the lights.
- **Remembers:**
  - whether the button shows. One choice for the house, and one for each screen. It shows by default.
  - for a test that runs, which lights were on before, even after a restart.
  - the house's own list of emergency lights, which takes the place of the search by name. Only a command sets it.
  - for a test that runs, which lights a person switched by hand on the card. They stay as the person left them.
- **Limits:** PadSpan finds the lights by the word emergency in the name of a group or of a WLED light. It needs a Pro key, a Bright Pro key or the add-on for alarm and security.
- **Outside:** Home Assistant's groups, lights and automations.

### FN228 Set up a WLED light from PadSpan

- **Does:** The card of a WLED light has a workbench with the layout, the effects, the presets and playlists, the LEDs, the sync, the settings, a backup and the info.
- **Remembers:**
  - for each WLED light, the backups that a person made, as files. A person puts back the presets alone or the settings alone, and only on the same light. When the WLED light has a settings PIN of its own, a person types it for a restore, and PadSpan does not keep it.
  - for each WLED light, the backups that PadSpan makes by itself: before each change of the light's settings, before a change of its matrix and before each restore. They are in the same list. Each backup holds all settings and all presets.
- **Limits:** It needs a Pro key, a Bright Pro key or the add-on for smart lighting. The 20 newest backups of each light stay.
- **Outside:** WLED, over the network at its address.

### FN229 Turn a WLED light on with exactly the same look

- **Does:** A person lets PadSpan remember the look of a WLED light or of a sync team. When PadSpan runs the light, it comes on with that look and with no flash. An administrator chooses whether PadSpan or WLED's own sync runs a light, and the sync comes back with the other choice. When something else turns such a light on, such as a voice command or an automation, the look comes back with the brightness that the light got. After a power cut, the light goes back to what PadSpan last told it. A light that did not answer gets its command when it is there again, unless somebody changed it in between. PadSpan says when the LED setup of the light is not the one from the time of the look. Two actions turn such lights on and off.
- **Remembers:**
  - for each WLED light, its look: each part, its color, its white, its effect, its brightness and its fade.
  - for each WLED light, who runs it, and how its own sync was before.
  - for each WLED light, whether it refused the change of its own sync settings. Its sync then comes back when the light restarts, and PadSpan switches it off with each command.
  - the last 5 earlier looks of a WLED light, so that a person can go back to one.
  - for each WLED light, whether its look comes back when something else turns it on. An administrator sets it. It is on by default.
  - for each WLED light, the last command and its result, so that the light is right after a power cut.
  - for each WLED light, the LED setup from the time of its look, and what changed since then.
  - for each part of a look, also its LEDs with their groups and gaps, the settings and the palette of its effect, the warmth of its white, its direction, whether it is mirrored or off, and which part is the main one.
  - for the look and each earlier one, when it was saved, by whom, and the version of WLED.
  - what can stop a look from coming back the same: a palette or an effect that changes at random, a playlist or a nightlight that ran, or another program that drove the light.
- **Limits:** A fade of 0 to 300 seconds. A light that did not answer gets its command again after 10 seconds and after 1 minute. PadSpan checks the LED setup once a day.
- **Outside:** WLED, over the network at its address.
- **Public names:** `padspan_ha.wled_on` with `brightness_pct` and `transition`, and `padspan_ha.wled_off` with `transition`





### FN230 Build an opener, a lock or a light from relays

- **Does:** A person picks plain relays, and PadSpan makes a proper cover, lock or light in Home Assistant from them. An opener has one relay that gives a pulse, or two relays, one to open and one to close. With two relays, both are never on at the same time. They go off when a relay is on for longer than the travel time, and when Home Assistant starts. **Remove** takes it away again.
- **Remembers:**
  - for an opener with one relay: its relay and its pulse.
  - for an opener with two relays: its open and its close relay, the travel time, what it moves, such as a window or a blind, its position sensor and whether that is inverted. Without a sensor, the position from the last commands.
  - for a lock: its relay, its pulse and its time to lock again. For a light: its relay alone.
  - for each one, what PadSpan made in Home Assistant, so that **Remove** deletes exactly that.
- **Limits:** The two relays of an opener are different ones. An opener and a lock need a Pro key or the add-on for alarm and security. A light needs a Pro key.
- **Outside:** Home Assistant's scripts, automations, helpers and template entities.


### FN307 Choose what the Atlas draws

- **Does:** A person chooses how the lights show: in their real color or in amber, with their short code or not, only the ones that somebody set up, never larger than their room, and with lines of equal light on the floor. Named beacons can show too. A light can be drawn as WLED, as a partition or as a plain one.
- **Remembers:**
  - whether each of these is on. A person sets them. One for the house. Each is off by default.
  - for each light, how it is drawn when a person chose it.
  - whether the Atlas has its new layout or the classic one.
- **Limits:** The room size, the lines, the choice of the lights that somebody set up, and the drawing as another kind need a key or the add-on for smart lighting.

### FN338 Color the lights of a floor as one picture

- **Does:** A person picks one of four color layouts, such as a sunset, and each light that is on takes the color at its spot on the floor. A preview shows it first, and a person can turn the picture. The lights change only with **Apply**.
- **Remembers:** nothing. A reload of the page loses the picked layout.
- **Limits:** The layouts are Sunset, Dusk, Ember and Ocean. It needs a Pro key, a Bright Pro key or the add-on for smart lighting.
- **Outside:** Home Assistant's lights.

### FN339 Send a wave of light through the lights

- **Does:** With **Ripple**, a tap on the map sends a pulse of brightness out from that spot through the placed lights.
- **Remembers:** nothing
- **Limits:** It needs a Pro key, a Bright Pro key or the add-on for smart lighting.
- **Outside:** Home Assistant's lights.

### FN340 Choose what one screen shows on the Atlas

- **Does:** Each phone, wall and computer has its own list of what the Atlas shows on it: people, music, shades, thermostats, buttons, the row of scenes, the other floors in a faint form, and whether a tap switches a light. In the 3D house, a screen can also draw each light as a round button, or take a tap on a room's floor as the switch for all its lights.
- **Remembers:**
  - for each screen, each choice of the list, which has 46 lines. Among them are the lights, their glow, the strips, the fans, the motion sensors, the readings, the doors, the windows, the locks, the railings, the scanners, the tags, the trails, the device codes, the stairs, the furniture, the room names, the outlines, the energy, the emergency button, the weather and the theme. A person sets each on that screen.
- **Limits:** The list is on the new layout, which a Pro key and each wall screen have. On the classic layout, the configuration of the house decides.

### FN341 Show the furniture of a room scan on the map

- **Does:** The furniture that a room scan found shows on the flat map as faint shapes, and in the 3D house as plain boxes. The flat map can also show the furniture, the doors and the windows of the 3D house in a faint form.
- **Remembers:**
  - for each screen, whether it shows. It is off by default.
  - the furniture of each scan, as for the import of a scan.
- **Limits:** It needs a Pro key or the add-on for map creation.

### FN345 Show the Wi-Fi access points on the map

- **Does:** The access points of UniFi Utopia show on the Atlas with the other devices. A person places them for free.
- **Remembers:**
  - for each access point, its place, as for any placed device.
- **Outside:** The integration UniFi Utopia.

### FN365 Use one copy of a device that Home Assistant has twice

- **Does:** One Zigbee device can be in Home Assistant through Zigbee2MQTT, ZHA and deCONZ. PadSpan uses the first of these three that has it, leaves the others out of the map and the lists, and says how many it left out. For a copy that a person already placed, one button moves everything that PadSpan keeps for it to the other one. A notification reports such copies once.
- **Remembers:**
  - which copies the notification reported.
- **Limits:** The two copies have the same Zigbee address. PadSpan changes nothing in Home Assistant.
- **Outside:** The integrations for Zigbee2MQTT, ZHA and deCONZ, and Home Assistant's notifications.

### FN374 Send a team of lights to sleep

- **Does:** On the chosen days, a power team that is on fades to its dim and warm light from its bedtime, and then goes off or stays at that light. A person can also start this by hand with **Sleep in 30 min**. A team can also have a night light: between two times, it comes on dim and warm when somebody turns it on.
- **Remembers:**
  - for each team: whether the bedtime is on, its time and its days, how long it fades, whether the team goes off at the end, and the two times of the night light. An administrator sets them.
- **Limits:** A fade of 1 to 120 minutes. It needs a Pro key, a Bright Pro key or the add-on for smart lighting.

### FN375 Make several WLED lights act as one

- **Does:** An administrator puts WLED lights into a team, and the team works as one light. WLED's own sync or PadSpan runs the team.
- **Remembers:**
  - for each team, its name, its WLED lights, and who runs it. An administrator sets them.
  - for a team that WLED's own sync runs, the light that leads it and its sync group. The others follow the one that leads.
  - for each light, how its own sync was before the team, so that the end of the team brings it back.
  - for a team that is not finished, the lights that PadSpan could not reach. The card names them and offers to try again.
- **Limits:** 16 teams at most. A light is in one team at most. A sync group from 1 to 8, and only one team has it.
- **Outside:** WLED, over the network at its address.

## Live Aboard

### FN199 Import a furniture library

- **Does:** An administrator imports a furniture library of Sweet Home 3D, and its pieces are there for the 3D house, each with its name, its size, its manufacturer and its license. A new import of the same library takes the place of the old one. A dry run counts and writes nothing.
- **Remembers:**
  - for each library: its name and its pieces, each with its model, its pictures, its size, its manufacturer and its license.
- **Limits:** The dry run is the default.
- **Outside:** Libraries of Sweet Home 3D (SH3F).
- **Public names:** `padspan_ha.models_import` with `file`, `library` and `dry_run`

### FN231 See the house in 3D

- **Does:** **Live Aboard** draws the floors, the rooms, the walls, the doors, the windows, the lights and the sensors as a small house in 3D, from the map that a person already drew. A person turns, moves and zooms it, goes to a room, looks straight down, or sees all of it. When a browser cannot draw it, the flat map shows with the reason. A house where nothing changes draws nothing new.
- **Remembers:**
  - whether it is there on the Atlas. A person sets it. One for the house. It is on for a new install.
  - for each screen, whether it shows the flat map or the 3D house.
- **Limits:** The browser needs WebGL 2.

### FN232 Choose how the walls and the floors stand

- **Does:** A person sets how far the floors stand apart, lowers the walls in front, stands all of them up, lays them down, or makes them glass, and shows the roof or not. A person steps through the floors, shows all of them, or pulls them apart.
- **Remembers:** for each screen, whether the walls are of glass, whether the floors stand apart, and whether the roof shows. A reload of the page loses the other choices.

### FN233 Save views of the 3D house

- **Does:** A person saves the current view under a name and goes back to it. One view is the home view, on which the page opens. An untouched screen flies back to it after a time, and never while a person edits or has a card open.
- **Remembers:**
  - for each screen, its saved views, 8 at most. A person sets them. The home view belongs to the screen too.
  - the time after which a screen goes home. A person sets it.
- **Limits:** Off, 30 seconds, 1 minute or 5 minutes.

### FN234 Choose the look of the 3D house

- **Does:** The house has the colors of the Atlas, its own, or **Studio** with a stage, soft shadows and a sky that follows the sun. A screen can have its own look, and another one after sunset.
- **Remembers:**
  - the look for the house. A person sets it.
  - for each screen, its own look, and its look for the night.

### FN235 Walk through the house in 3D

- **Does:** A person walks through the house at eye height with the keyboard, the mouse or a stick on the screen. Walls, railings and closed doors stop the walk, and stairs lead to the next floor. A door with a sensor is open when the real door is open. The end of the walk puts the view back as it was.
- **Remembers:** nothing
- **Limits:** Furniture does not stop a person.

### FN236 Read the state of the house in 3D

- **Does:** From far away, each floor has a tag that says how many lights are on, what is open and how many people are there. Closer, the room names, the readings and the sensors show, and in one room the codes of its devices. Lights glow in their color, the windows of lit rooms glow at night, a lock that is open glows red, and an alarm shows over everything. A motion sensor has a color by how long ago it saw something. The rooms can have the color of their temperature. A window that is open in the rain is named.
- **Remembers:** nothing
- **Limits:** A reading that is older than an hour shows a dash. Motion fades over about 2 hours. Blue when cool, green around 21°, red from 26°.
- **Outside:** Home Assistant's lights, sensors, locks, covers and sun.

### FN237 Control the devices in the 3D house

- **Does:** A tap switches a light, and a hold opens its brightness, its color and its effects. A tap on a sensor opens its card, and a motion sensor shows a calendar of its activity. The panel of a room has its devices, its scenes, and the devices of the area that the map does not show. A list of the rooms takes a person to one of them. A switch there can be taken back.
- **Remembers:**
  - for each screen, whether the room names are in a row at the top.
- **Outside:** Home Assistant's entities and history.

### FN238 Show people and tags on the map

- **Does:** The Atlas and the 3D house show where the people are, and with a second switch the tags and the scanners. On the flat map a person is a round marker with an initial, and in the 3D house a figure or a soft marker that walks. A ring around a tag says how certain its place is. A tap says where they are and since when. The 3D house can draw their trails from the last 30 minutes. There, a person steps through the people who are at home with a tap for each one, and lets the picture follow one of them through the house until somebody touches it.
- **Remembers:**
  - whether people show, and whether tags and scanners show. A person sets each. One for the house.
- **Limits:** It needs a Pro key.

### FN239 Set up the 3D house step by step

- **Does:** A wizard goes through the floor heights, the rooms, the devices, their heights, the doors and windows, the LED strips, the furniture and the extras. Each step says what is there and what is left.
- **Remembers:** nothing. The step stays while PadSpan is open in the browser, even when a person goes to a tool and comes back.
- **Limits:** It needs a Pro key.

### FN240 Draw doors, windows and doorways in the 3D house

- **Does:** A person drags along a wall, and an opening is there. A door has a height, a type, a hinge side and a swing, or the way that it slides and whether it is of glass. It follows a sensor or a cover, or it always shows as open, ajar or shut. It can have a color of its own. A window has the heights of its sill and its head. When a person moves a room on the map, its doors and windows go with it.
- **Remembers:**
  - for each opening: its wall and its place on it, its width, its height, its kind, its type, its hinge and swing, its sill and head, and what it follows. A person sets them. They save together with one press.
  - for a folding door, its 2 to 4 panels, and for a gate, its one or two wings.
- **Limits:** Steps of 5cm. It needs a Pro key.
- **Outside:** Door sensors, window sensors and covers in Home Assistant.

### FN241 Undo and redo changes in the 3D editor

- **Does:** Nothing in the editor counts before a person presses **Save**. **Undo**, **Redo** and **Discard** go through the changes. The editor asks before a person leaves with changes that are not saved.
- **Remembers:** nothing

### FN242 Lay out an LED strip

- **Does:** A person lays a strip around a room with gaps at the doors, under, behind or on top of a piece of furniture, along a rail, or by hand. A person sets its height and which way it shines. A person lets it leave gaps at doors and at windows, or runs it as plain wire where a rail ends. **Remove run** goes back to PadSpan's guess.
- **Remembers:**
  - for each light that is a strip: its path, its height, and the direction in which it shines. A person sets them.
  - for each strip, whether it is a closed ring, and the piece of furniture that it belongs to. It moves with that piece, and it stays when a person removes the piece.
  - for a string of lights, how far it hangs down and the distance between its bulbs.
- **Limits:** A string hangs down 1.5m at most, and its bulbs are 15cm to 2m apart. It needs a Pro key.

### FN243 Say what kind of lamp a light is

- **Does:** A person says that a light is a pot light, a pendant, a lamp or another kind, and the 3D house draws it like that.
- **Remembers:**
  - for each light, its kind. A person sets it.

### FN244 Draw an open upper floor with a railing

- **Does:** A mezzanine is a floor of its own in Home Assistant. With the full height of the hall under it and its real base height, the 3D house draws it inside the hall. An open edge can have a glass railing or none.
- **Remembers:**
  - for each open edge, whether it has a railing. A person sets it.

### FN245 Let an AI find stairs and lights on the floorplans

- **Does:** An AI reads a floorplan and marks stairs with their railings as numbered pins. When a person checks **Lights**, it also marks light symbols. A person answers each one: new, a correction, wrong, right, or later. One press takes the whole session back. It writes only into the 3D house, and it never places a light. For a light that is already there, it only corrects the kind.
- **Remembers:**
  - each suggestion with its place, and the person's answer.
  - the stairs that a person accepted.
  - each suggestion that a person called wrong, with the reason, so that it does not come back. A list shows them, and a person can take one out of it.
  - for a read that failed, why.
  - for each read, what came of it: how many stairs, railings and lights it found, on how many floorplans, how long it took, what it left out and why, and that the second AI read it.
  - for each suggestion, the picture and the place of the floorplan, and how the stairs or the light stood during the read. When one of them changes, the suggestion goes out of date.
  - for stairs, their size, their direction, their shape and their floor, and for a railing, its stairs and its side.
  - how each thing stood before a person accepted a suggestion, for the undo, and for the undo of the undo.
- **Limits:** It is an experiment. It needs a Pro key and the switch for AI research. No press accepts all. A read stops after 8 minutes and keeps what it found. From 5 answers on, the list says how many finds of each kind were right. The last 5 reads stay, with 200 suggestions each, and 500 refused suggestions. A refusal applies within 0.5m of the same place, on the same picture.
- **Outside:** The AI Task of Home Assistant. A cloud AI gets a copy of the floorplan.


### FN246 Let Claude line up the floorplans of one floor

- **Does:** Claude lines up several floorplans of one floor, such as a measured one and an architect's sheet. It asks at most three small questions for a floor, such as the same corner on two floorplans. Only a picture moves. One press takes the session back. A floorplan that is filed under the wrong floor can go to the right one, when nothing is drawn on it. The rooms, the scanners, the calibration points and the floorplan that set the scale stay. A backup comes before each save.
- **Remembers:**
  - for each floorplan, its new position, as for a floorplan that a person lines up.
  - for each proposal, the person's answer, and the reason for a wrong one.
  - for each proposal, its reason, such as the title and the room names that point to another floor.
  - for each line-up, how many reads it took, about how much money, and how long it took.
  - for each picture, what Claude read on it, so that Anthropic charges nothing for the same picture again.
  - for a line-up that waits or stopped, what Claude read, the questions, the answers of the person, and why it stopped. It continues only with the same AI.
  - how each floorplan stood before a save, for the undo.
- **Limits:** It is an experiment. It needs a Pro key, a switch and Claude Opus 5.5 or newer. The last 10 line-ups stay. The last 20 saves can be undone.
- **Outside:** Home Assistant's Anthropic integration.

### FN247 Let Claude draw the rooms from the floorplans

- **Does:** Claude reads a floorplan twice and proposes outlines for the rooms that the house has. It finds a room by where it lies, and never by its printed name. A person sees where the two reads differ, can ask for a third one, and accepts the rooms. A printed space in no room can go into a room, become a new room, or stay out. Doors and windows of both reads go on their walls. It says how many calibration points fall outside a new outline. A backup comes first, and one press takes the whole session back. A house with no rooms gets the same offer on its first floorplan, and there the names come from the print. A person can hide that offer for a time or for good.
- **Remembers:**
  - the proposals of the last 10 sessions, with their reads.
  - what the last session changed, for its undo.
  - that a person hid the offer, and until when. The first **Not now** lasts 7 days, and each later one 30 days.
  - for a person who leaves the helper, the step, the floorplan and the reads, so that it continues there.
  - the names that a person typed for new rooms, the spaces that a person joined, and the read that counts for each room.
  - how many reads it took and about how much money.
- **Limits:** It is an experiment. It needs Claude, and Anthropic charges for each read.
- **Outside:** Home Assistant's Anthropic integration.


### FN248 Put furniture into the 3D house

- **Does:** A person adds a piece from a list of kinds, such as a sofa, a bed, a table, a cabinet, a bath, stairs or a plain box, including one with a corner shape. Each kind has its own sizes. Some pieces come ready made, and they need no network. The person drags it, turns it, gives it colors and a label, stands it on another piece, or hangs it on a wall. PadSpan warns when a piece does not fit. A person copies a piece or deletes it.
- **Remembers:**
  - for each piece: its kind with the choices of that kind, its size, its colors, its label, its place, its floor, its angle, its height in the room, and whether it came from the editor, a photo, the shared library or a file. A person sets them. It stays until a person removes it.
- **Limits:** It needs a Pro key. A sofa is up to 5m wide and 3m deep. A base cabinet is up to 7m long and 1.6m deep. A step is 1cm or 10cm, and a turn is 15° or 1°.

### FN249 Furnish a room with a whole set

- **Does:** One tap fills the room in the middle of the view with a kitchen, a bathroom, a bedroom, a living room, a dining room or an office. The pieces stand along the walls, clear of doors, windows and other pieces. The message says what did not fit. One undo takes the set away.
- **Remembers:**
  - the pieces, as for any piece that a person adds.
- **Limits:** Seven sets.

### FN250 Build a piece of furniture from a photo

- **Does:** A person photographs a real piece, and an AI finds its kind, its size and its colors. PadSpan builds one like it. It asks for one real measurement when nothing of a known size is in the photo. When the answer makes no sense, the piece is a box.
- **Remembers:**
  - whether the function is on. An administrator sets it.
  - The photo is never kept.
- **Limits:** Home Assistant 2025.8 or newer.
- **Outside:** Home Assistant's AI Task. A cloud AI gets the photo.

### FN251 Use a real 3D model as furniture

- **Does:** A person finds a model in an imported furniture library by its name, its category, its manufacturer, its license or its library, and places it at its real size. The model keeps its own materials, or it takes one color.
- **Remembers:**
  - for each such piece: its model, and whether it has its own materials or a color.

### FN252 Import furniture and openings from a file

- **Does:** A person imports the doors, the windows, the furniture and the stairs of a Sweet Home 3D file or of a room scan. A person sees them first and picks which ones to keep. A door or a window goes on the nearest wall, and one with no wall is counted and left out.
- **Remembers:**
  - the pieces and the openings that a person keeps.
- **Limits:** The room scan needs its switch in the features.
- **Outside:** Files of Sweet Home 3D (SH3D) and of RoomPlan (USDZ or JSON).

### FN253 Place furniture that a vacuum drove around

- **Does:** PadSpan finds the shapes around which a vacuum drove, and offers each one with what it most likely is, its room, its size and how many cleans saw it. A person picks its kind, and it stands there at that size. One press places all clear ones. A person can give a piece that stands there the size of a shape. A rug that the vacuum found is offered as a rug.
- **Remembers:**
  - for each vacuum, the shapes that it found with how many cleans saw each, and one coarse copy of its newest map.
  - in the browser, the shapes that a person said are not furniture.
- **Limits:** A shape needs two maps from different cleans. A rug under 0.3m² is left out, and a carpet over 85% of a room is its floor. PadSpan looks at the last 6 different maps of a vacuum, and it offers 80 shapes at most for each vacuum.
- **Outside:** The vacuum's map, through Valetudo or through Home Assistant.

### FN254 Cut doorways where a vacuum drives through

- **Does:** PadSpan makes a doorway, or an opening with no wall over it, where the vacuum goes from one room to the next. It leaves out a place that already has a door, a window or a doorway.
- **Remembers:**
  - the openings, as for any one that a person draws, and whether a wall stands over it.

### FN255 Take the kind of floor from a vacuum

- **Does:** Each room with no chosen floor gets the kind that the vacuum's app has for it. A floor that a person chose never changes. Where the vacuum keeps photos of what it found, an administrator can send some of them to the AI, which reads the color.
- **Remembers:**
  - the floor of each room, as for one that a person chooses.
- **Limits:** Eight photos, two for each room, and five minutes at most. Nothing goes out before a person presses **Send**.
- **Outside:** The cloud of the vacuum's manufacturer for the photos, and Home Assistant's AI Task.

### FN256 Choose the floor and the wall colors of a room

- **Does:** A person gives a room a floor of wood, light wood, tile, stone, carpet or concrete, a color for it, a color for its walls, and another color for one wall. The outside walls of a floor have a color too. **As drawn** takes each choice back.
- **Remembers:**
  - for each room: the material and the color of its floor, the color of its walls, and the color of each single wall. A person sets them.
  - for each floor, the color of its outside walls.
  - All of it is in the backups.
- **Limits:** A theme of the show mode keeps its own colors.

### FN257 Read a room's floor from a photo

- **Does:** A person takes a photo of a floor, and the AI says what it is made of and what color it is. PadSpan sets both.
- **Remembers:** nothing of the photo.
- **Outside:** Home Assistant's AI Task, local or in a cloud.

### FN258 Build stairs

- **Does:** A person adds stairs with a shape, a style, a rail, a turn, and the floor to which they go. The rail is none, left, right or both, as a balustrade, with no top rail, or as one bar. Their height is the gap between the floors, and they open a hole in the upper floor. PadSpan makes a first guess for each room with the name of a staircase, and an AI can look for stairs on the floorplans.
- **Remembers:**
  - for each staircase: its shape, its style, its rail and rail style, its turn, its place, and the floor to which it goes. A person sets them.
- **Limits:** The AI needs its two switches.
- **Outside:** Home Assistant's AI Task.

### FN259 Let a piece of furniture act like its real device

- **Does:** A person links a piece to an entity in Home Assistant. A lamp then glows in its color, a TV lights up, a fan turns, a washer shakes, and a vacuum leaves its dock. The link follows a new entity name. When the entity is gone, the piece stays and says **Unlinked**.
- **Remembers:**
  - for each piece, its entity in Home Assistant. A person sets it.
- **Outside:** Home Assistant's entities.

### FN260 Give each person a figure

- **Does:** Each person in Home Assistant can have a figure in the 3D house, made with sliders for the body, the hair, the face and the clothes, or from a photo. The figure stands in the person's room, walks through the doors from room to room, and sits down on a sofa or a chair. A photo needs the person's agreement first. A tag and a scanner can have a look of their own too.
- **Remembers:**
  - for each person: the figure with its body, its hair, its face and its clothes, and whether it came from a photo. A person sets them. PadSpan deletes it when Home Assistant no longer has the person, and it never leaves the house.
  - The photo is never kept.
  - for a tag and for a scanner, its look in the 3D house, or the usual one. A person sets it.
- **Limits:** Figures need a Pro key. A figure is simple or lifelike. The editor does not open on a wall screen.
- **Outside:** Home Assistant's persons and its AI Task.


### FN261 Say which devices a person carries

- **Does:** A person picks the phones and tags that each person carries. These put the person on the Atlas and into the 3D house.
- **Remembers:**
  - for each person, the devices that they carry. A person sets them.
- **Outside:** Home Assistant's persons.

### FN262 Share a piece of furniture with other houses

- **Does:** A person shares a piece with the shared library, reports a piece that is wrong, and can take a share back later. Other houses find it there. Only its shape, its sizes, its colors and the typed details go out. A title with an email, a phone number, an address or a link is refused. With the library off, PadSpan never contacts it.
- **Remembers:**
  - whether the shared library is on, and that its terms were accepted. An administrator sets it. PadSpan asks again for a new version of the terms.
  - for each share, its ID and its owner token, so that it can be taken back. They outlive a factory reset.
  - a share that waits because the server did not answer. It goes out later.
  - six random characters that stand for this house in the library.
- **Outside:** The developer's server for the shared library.




### FN263 Remove all furniture at once

- **Does:** An administrator empties the 3D house of its furniture. A backup comes first and can bring it back.
- **Remembers:** nothing

### FN308 Fly to what goes off

- **Does:** The view of the 3D house flies to a doorbell, a door, a sensor or an alarm when it goes off, and to a person or a tag that comes into a room. A card says what happened, and it can show one picture from a camera.
- **Remembers:**
  - each entity to which it flies, with the camera whose picture the card shows, or none. An administrator sets them. One list for the house.
  - each person and tag to which it flies, with one room, any room, or an arrival at home. An administrator sets them. One list for the house.
- **Limits:** It needs a Pro key. The view goes back after 20 seconds. For one person it flies once every 2 minutes at most. The view stays when a person touched the screen during the last 20 seconds.
- **Outside:** Home Assistant's entities.


### FN309 Set the light of the sun in the 3D house

- **Does:** The light in the 3D house follows the real sun, or the sun stands at a fixed height in the south. A person can also make the contrast stronger.
- **Remembers:**
  - whether it follows the sun, the fixed height, and the contrast. A person sets them. One for the house. It follows the sun by default.
- **Limits:** 0° to 90°.
- **Outside:** Home Assistant's sun.

### FN328 Show how often the 3D house is drawn

- **Does:** A person sees in this browser how many times a second the 3D house is drawn.
- **Remembers:**
  - for each browser, whether it shows.

## The screens

### FN049 Show a sample house

- **Does:** Until PadSpan hears its first scanner, it shows a sample house with every feature set up, and a yellow banner says so. A person can also look at it later. Nothing on it can be changed, and nothing there touches the real house. A new install goes to the real house by itself when a scanner is heard. A person goes back with **Back to my house**.
- **Remembers:**
  - for each browser, whether it shows the sample house. A person sets it. A new install starts with the sample house for everyone, until the first scanner is heard.
  - for the house, that the move to the real house happened, or that a person chose before it. It happens once.

### FN050 Go through the setup step by step

- **Does:** The page **Setup** lists the steps in order: a floorplan, its scale, the rooms, the floor heights, the scanners, a phone or a watch, and the calibration. Each step opens its tool, with a bar that says which step it is and a way back. **Skip for now** goes to the next step.
- **Remembers:**
  - which step a person was at, and which steps were skipped. One for the house. Only for the setup: PadSpan reads from the house itself which steps are done.
- **Limits:** The step for the floor heights is only there with two or more indoor floors. The step for the calibration counts as done at five calibration points.

### FN154 Choose how much detail the screens show

- **Does:** A button changes between **Basic**, **Advanced** and **Development**. The mode decides which screens are in the main list of the menu, with the rest under **More tools**, and how much each screen shows. A link to a part of an expert screen opens that part alone in Basic, with a way back.
- **Remembers:**
  - for each browser, its mode. A person sets it. It is Advanced by default.

### FN155 Choose which expert screens are in the main list

- **Does:** A person moves the screens Devices, Bluetooth, Presence, Monitor, QA and Sandbox from **More tools** into the main list.
- **Remembers:**
  - for each of these screens, whether it is in the main list. A person sets it. One list for the house. It applies in Advanced and in Development.

### FN156 Show the menu of PadSpan

- **Does:** The menu is on the left side, with headings in the 2025 style. On a phone it is a bar at the bottom with four screens and **More**. A screen for a function that is off is not in the menu.
- **Remembers:** for each browser, whether **More tools** is open.

### FN157 See the house with its people and devices on the Overview

- **Does:** The **Overview** draws the floors one above the other with each room in its color, the scanners as rings that are green or gray, and the followed devices as markers with their name and how sure PadSpan is of the place. **Pins** shows the other named devices. Basic mode shows only counts and the map. Advanced mode adds cards for the people, the rooms, the objects, the scanners and the calibration, with full lists.
- **Remembers:**
  - which of these the map draws: the walls, a trail behind each device, the last place of devices that are away, and the outdoor areas. A person sets each. One for the house. Each is off by default.
- **Limits:** It updates every 5 seconds.

### FN158 Set how far apart the drawn floors stand

- **Does:** **Gap** and **L/R** set how far apart the floors stand and how far each one is moved sideways. **Fit to screen** picks the two values that draw the house largest on this screen. **Save** keeps them, and **Reset** goes back.
- **Remembers:**
  - the two values, the one floor that shows or all floors, and the zoom of the Atlas. A person sets them. One for the house.
- **Limits:** 150 and 0 by default. The distance goes from 60 to 420, the sideways move from -520 to 520, and the zoom from 0.4 to 2.5. The floors in **Mapping** have two values of their own, from 60 to 340 and from -120 to 120.

### FN159 Show the live map on a whole screen

- **Does:** The **Live Tracker** is the live map alone. A person drags and zooms it, searches for a device, a room or a scanner, and centers it on a device. It counts rooms, tracked devices and scanners, it lists the scanners with how many devices each hears, and it shows each change of room for a moment.
- **Remembers:** nothing of its own. **Save** keeps how far the floors stand apart and which floor shows, the same values as on the Overview. A reload of the page resets the other controls.

### FN160 Learn PadSpan with walkthroughs and the manual

- **Does:** **Training** has animated walkthroughs and the full manual inside the panel. Most screens and cards have help beside the heading.
- **Remembers:** nothing
- **Limits:** The help is in English, German, French and Dutch. Some training is in English only.

### FN161 Show a hint card when there is something to do

- **Does:** The Overview shows cards that come and go: **Getting started** while the setup is not done, **Improve accuracy** after it, the Pro trial, and news for an administrator, such as that the 3D house is free now.
- **Remembers:**
  - for each card that a person closed, that it is closed. One for the house.
  - for each browser, which first hints and tours a person saw or closed, and which parts of a page are folded.
- **Limits:** A wall screen never shows the news.

### FN200 Reload open screens from an automation

- **Does:** With **Open screens** on, PadSpan lists each open page, and a person or an automation loads one of them or all of them again.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
  - for each screen, its name. A person sets it. The browser of the screen keeps it. PadSpan knows only the pages that are open, and a page leaves the list when it closes.
- **Public names:** `padspan_ha.reload_screens` with `screens`
- **Limits:** 50 screens.

### FN201 Show a message on open screens from an automation

- **Does:** An automation shows a message over the open pages for a few seconds, with a chime, and a screen can read it aloud with the voice of its browser.
- **Remembers:** nothing
- **Limits:** 300 characters. 3 to 300 seconds, with 15 by default. It needs **Open screens** on.
- **Public names:** `padspan_ha.announce` with `message`, `title`, `screens`, `seconds`, `chime` and `speak`

### FN264 Use a screen on the wall

- **Does:** An address with a kiosk word makes the Atlas or the Overview a wall screen. The map fills the screen, the menus and the setup disappear, and the controls fade after some time with no touch. Home Assistant's sidebar is hidden on that browser, and the screen stays awake. Offers and news never show there. **Show HA** brings the sidebar back.
- **Remembers:**
  - for each screen, its zoom and the map's position, even after a restart.
  - for each browser, how the sidebar was before, for **Show HA**.
- **Limits:** 30 seconds with no touch. A screen stays awake only over HTTPS or on its own machine. The plain wall screen needs no key.
- **Public names:** `/padspan-lights?kiosk=1` and `/padspan-ha?kiosk=1`

### FN265 Open PadSpan on a chosen page by its address

- **Does:** An address opens one screen of PadSpan, whatever the browser used last, and can pick a tab, a light, or a time for a replay.
- **Remembers:** nothing
- **Public names:** `/padspan-ha?view=<screen>` with `tab`, `light`, `from`, `to` and `kiosk`, `/padspan-ha?room=<room>` and `/padspan-ha?follow=<device>`

### FN266 Arrange the floors to fill a wall screen

- **Does:** A wall screen can cut the edges of the map, or draw each floor as a puzzle piece in the shape of its rooms and fit the pieces together to fill the screen.
- **Remembers:**
  - for each screen, whether it cuts the edges, whether it uses the pieces, and the arrangement that it worked out.
- **Limits:** Both are off by default. The arrangement takes a few seconds the first time.

### FN267 Size a wall screen for its room

- **Does:** The text and the controls take their size from the screen, or from the size of the screen and how far away people stand. A person moves either one up or down. One screen can have its own size and its own rotation by its address, which PadSpan makes for a person to copy, and the choice for the whole house does not apply to it.
- **Remembers:**
  - for the house: which of the two ways, the size of the screen, the distance, and the text size. A person sets them.
- **Limits:** A change reaches the walls within half a minute. The text size is small, comfortable, large or very large. A screen is 10 to 120 inches, and a person stands 0.3m to 10m away.
- **Public names:** `wall_in`, `wall_m`, `wall_text` and `wall_rotate` in the address of a screen

### FN268 Turn the picture for a screen that hangs tall

- **Does:** A person turns the picture clockwise or the other way for a screen that cannot turn it by itself.
- **Remembers:** nothing for the house. The address of the screen holds it.
- **Limits:** 90° or 270°.

### FN269 Dim a wall screen at night and protect it

- **Does:** A wall screen gets darker between sunset and sunrise. It can move its picture by a few pixels again and again, so that nothing burns in.
- **Remembers:**
  - how much darker a wall gets, and whether the picture moves. A person sets them. One for the house. Both are off by default.
- **Limits:** It needs a Pro key. Up to 70% darker.
- **Outside:** Home Assistant's sun.

### FN270 Show the floors in turn on a wall screen

- **Does:** A wall screen goes to the next floor after a time, and it waits while somebody uses it.
- **Remembers:**
  - the time, or off. A person sets it. One for the house. It is off by default.
- **Limits:** 15 seconds to 5 minutes. It needs a Pro key.

### FN271 Wake and dim a tablet that runs Fully Kiosk

- **Does:** In Fully Kiosk Browser, the dimming at night turns the brightness of the screen itself down, and a person who walks up wakes a screen that sleeps.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** It needs a Pro key.
- **Outside:** Fully Kiosk Browser, through its JavaScript interface.

### FN272 Choose how finely the 3D house is drawn

- **Does:** The 3D house has the qualities **Auto**, **Low** and **High**. **Auto** goes down when the graphics chip is too slow, and finally to the flat map.
- **Remembers:**
  - the quality. A person sets it. One for the house. It is **Auto** by default.

### FN273 Serve many screens with little traffic

- **Does:** The result for a person is that many screens can show the live house at the same time and stay current, and that a screen that is off asks for nothing. The pre-engine version had a switch for it, **Optimize for scale**.
- **Remembers:** nothing that the result needs. The switch was only for the setup.
- **Limits:** Without the switch, one screen took 2.2MB every 5 seconds. With it, one took 50KB.

### FN277 Choose the colors of PadSpan

- **Does:** A person picks a theme for the panel: Night, Graphite, Ocean, Dusk or High contrast, a light one, or **Day**. **Follow the sun** shows a light one by day and the picked one at night. The frame of the panel has two styles, the 2025 style and the classic one.
- **Remembers:**
  - the theme, whether it is light, whether it follows the sun, and the style. A person sets them. One for the house. The style of 2025 is the default.
- **Limits:** Graphite, Ocean, Dusk and Day need a Pro key or the add-on for looks.

### FN278 Show lengths in feet and inches

- **Does:** A person sees and types lengths in feet and inches where the map measures something. PadSpan keeps each length in meters.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.

### FN279 Give a tip about a function that the house does not use

- **Does:** PadSpan shows a tip now and then about a function that fits the house and that nobody uses yet. A person closes a tip or switches all tips off.
- **Remembers:**
  - whether tips are on. A person sets it. One for the house. It is on by default.
  - for each tip: when it was shown, whether a person closed it, and whether its function is in use now.
  - the order of the tips that the update check last brought.
  - the first day of the install. No tip comes during the first week.
  - for each browser of a person who is not an administrator, that the tips are off there.
- **Limits:** One a day at most, none during the first week, none that was seen before, and none on a wall screen.

### FN280 Show the Overview from above

- **Does:** With an experimental switch, the Overview shows the floorplan from above, with zoom, instead of the stacked floors. The maps of the calibration and of the lights follow it.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.

### FN281 Show the Atlas as the Overview

- **Does:** The first page of PadSpan is the Atlas, and the old Overview is under the Live Tracker.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** It needs a Pro key.

### FN282 Draw the signal strength over the floorplan

- **Does:** An experimental map colors the floorplan by the strength of the signal, from the calibration. A person changes its gain, its contrast and its source.
- **Remembers:**
  - whether it is on, the gain, the contrast and the source. A person sets them. One for the house. It is off by default.
- **Limits:** The gain goes from -20 to 20, and the contrast from -15 to 15.

### FN283 Draw where the signal does not fit the calibration

- **Does:** An experimental map shows where the calibration and the live readings disagree. A person sets how strongly it is drawn.
- **Remembers:**
  - whether it is on, and its strength. A person sets them. One for the house. It is off by default.

### FN343 Speak the language of the person

- **Does:** The panel speaks the language of the person's profile in Home Assistant, when that is German, French or Dutch, and English for every other one. The notifications are in English.
- **Remembers:** nothing
- **Limits:** German covers nearly all of the panel. French and Dutch leave the Atlas, the 3D house, the furniture, the rooms and the replay in English.
- **Outside:** The user profile in Home Assistant.

### FN350 Sort tables and see live ages

- **Does:** A click on a column sorts a table, and an open table keeps its order while new data comes in. Each age counts up in one form, and the top bar says how old the live data is. A row in which a person types stays as it is.
- **Remembers:** nothing

### FN351 Ask before an act that takes something away

- **Does:** PadSpan asks each question in its own dialog. Escape or a click outside means no.
- **Remembers:** nothing

### FN352 Go back and forward between the pages

- **Does:** The back button of the browser goes to the last page of the panel, and the address names the page. A link from the Atlas opens a page with no full reload.
- **Remembers:** nothing

### FN353 Warn before unsaved work is lost

- **Does:** The browser asks before a reload or a closed tab drops a change that is not saved, in each editor.
- **Remembers:** nothing

### FN354 Zoom and move each map

- **Does:** A person zooms each map, and the marks keep their size, so that a crowded corner comes apart. The mouse wheel scrolls the page, and it zooms only with Ctrl. The zoom stays while new data comes in.
- **Remembers:** nothing
- **Limits:** Up to 20 times.

### FN381 Read the map to a person who cannot see it

- **Does:** A screen reader gets the map of the Overview and of the Atlas as text: one line for each room, with who is in it. It says a line again when somebody comes or goes. It names only what the map shows, and nobody sees the text on the screen.
- **Remembers:** nothing
- **Limits:** One message every 10 seconds at most.

## The administration

### FN051 Hold fewer passing devices on a small machine

- **Does:** The switch **Low-memory mode** makes PadSpan hold fewer passing devices for a shorter time. A device with a name, a label or a follower is never dropped. The card asks before it turns on.
- **Remembers:**
  - whether it is on. A person sets it. One for the house. It is off by default.
- **Limits:** An address that PadSpan heard stays for 15 minutes at most, instead of 4 hours. PadSpan remembers 2,000 addresses, where there is no limit without it. The device history holds 2,000 unnamed devices for 1 day, instead of 10,000 for 1 to 14 days. The panel gets 2,000 Bluetooth advertisements, instead of 5,000.

### FN052 Report that a newer version exists

- **Does:** PadSpan asks its developer's server once a day whether a newer stable version exists. Home Assistant then shows a notification with the version, where to update, and a link to the release notes. A person can switch the check off.
- **Remembers:**
  - whether the check is on. A person sets it. One for the house.
  - The version that the last notification named is not kept: after a restart, the next check can show it again.
  - when the last check was.
- **Limits:** The request carries only the installed version. The first check comes between 5 minutes and 6 hours after a start, and then once a day. When the last check was less than 20 hours ago, even before a restart, PadSpan skips the first one.
- **Outside:** The server `padspan.traks.ca`, over HTTPS, and Home Assistant's notifications.

### FN053 Say after an update what changed

- **Does:** After an update, the Overview shows **PadSpan HA updated to v…** with the release notes inside the panel, and **Dismiss**.
- **Remembers:**
  - the last version whose card somebody saw. One for the house.

### FN054 Tell a page that it runs an old version

- **Does:** A page that still runs the old version says so in a bar at the top with **Reload**. It also says when the files are new and Home Assistant did not restart yet. A wall screen loads itself again once after an update, when nobody touched it for some time.
- **Remembers:** nothing
- **Limits:** Two minutes with no touch on a wall screen.

### FN055 Leave cleanly when a person removes PadSpan

- **Does:** When a person deletes the integration, Home Assistant removes PadSpan's entities and the devices that only PadSpan used. PadSpan gives each WLED light its own sync back. With the usage report on, it sends one last report that says it was removed. PadSpan's data stays in Home Assistant's config folder. A new install finds it and comes back with the house as it was.
- **Remembers:**
  - all of its data, until a person deletes the files.
- **Limits:** Door openers built from relays stay as Home Assistant scripts, automations, a helper and an entity. Tags in Home Assistant's tag list, an iPhone key and the past states in Home Assistant's database stay too.
- **Outside:** Home Assistant, WLED, and the server of PadSpan's developer.

### FN196 Say when a save could not be confirmed

- **Does:** When PadSpan saves its data and cannot read the same data back from the disk, Home Assistant shows a repair notice. It goes away by itself with the next good save.
- **Remembers:**
  - that the notice is up, even after a restart.
- **Outside:** Home Assistant's repairs.

### FN274 Connect an AI for the picture reads

- **Does:** An administrator picks an AI Task of Home Assistant that can read pictures, and a second one for when the first cannot be reached. With none picked, PadSpan sends no picture. Each read happens only when a person starts it.
- **Remembers:**
  - the AI Task and the second one. An administrator sets them. One for the house. None is picked by default.
  - for each kind of read, whether it is on. An administrator sets it.
- **Limits:** Home Assistant 2025.8 or newer. A picture can take several reads. PadSpan adds no name, no address and no place from the house.
- **Outside:** Home Assistant's AI Task, with the picture as a file in its media folder for the time of the call.

### FN275 Check that Claude is ready

- **Does:** Before the first read, PadSpan checks that Home Assistant has Claude in a version that it accepts and that the account has credit. It says in plain words what is missing, and it offers to use a Claude that is there. A read that failed can continue, with what was already read.
- **Remembers:** nothing
- **Limits:** Claude Opus 5.5 or newer. One small read with no picture of the house checks the credit.
- **Outside:** Home Assistant's Anthropic integration.

### FN276 Count what the AI reads cost

- **Does:** PadSpan counts each read of the month, with an estimate of the cost for Claude, and the reads that stopped with the reason. With a typed monthly credit and a share, Home Assistant sends one notification a month when the estimate passes the share.
- **Remembers:**
  - for each month, the count of the reads and the estimate. A factory reset empties it, and it is not in a backup.
  - the credit and the share. An administrator sets them. They are off by default.
  - for each month, that the notification went out.
  - the counts of the last 13 months.
  - for each month, why the line-ups of the floorplans stopped, with a count for each reason.
- **Limits:** A share of 50%, 75% or 90%.
- **Outside:** Home Assistant's notifications.

### FN310 Ask what a person wants PadSpan for

- **Does:** A new install asks once what a person wants PadSpan for: the whole house on one screen, who is in which room, the floorplan and the 3D house, or the lights. A person can skip it.
- **Remembers:**
  - the answers in their order, or that the question was skipped. One for the house.

### FN311 Let only administrators do what puts the house at risk

- **Does:** PadSpan uses the accounts of Home Assistant and has none of its own. Each user can open it, see everything, and use the lights and the alarm. Some acts always need an administrator: the backups and the reset, Identity Resolving Keys, floorplans and imports, the larger steps of the layout, the erasure of all calibration, sub-zones, the AI, recordings and Forensics, the license, the usage report, guest tags, power teams, Vacation Mode, the settings of WLED, a restart, and who may see PadSpan. PadSpan says so to a person who tries.
- **Remembers:** nothing
- **Outside:** Home Assistant's users.

### FN312 Let only administrators change the shared setup

- **Does:** With **Enhanced security** on, only an administrator changes what applies to the whole house: names of devices, calibration points, rooms, scanners, walls, alerts, the history, the 3D house, and the configuration that every screen shows. A person still sees and uses everything, and can give a scanner its room.
- **Remembers:**
  - whether it is on. An administrator sets it. One for the house. It is on for a new install.

### FN313 Show PadSpan to administrators only

- **Does:** An administrator takes both pages of PadSpan out of the sidebar for everyone else, and their addresses open for no one else. It applies at once. The entities of PadSpan stay visible in Home Assistant.
- **Remembers:**
  - whether it is on. An administrator sets it. One for the house. It is off by default.
- **Outside:** Home Assistant's sidebar and users.

### FN314 Back up PadSpan's data

- **Does:** An administrator makes a backup of the configuration, the floorplans with their pictures, the layout, the calibration, the names, the alerts, the history, the look of the WLED lights and the 3D house. PadSpan makes one by itself before a large change, which holds only what that change touches. An administrator deletes a backup.
- **Remembers:**
  - each backup: its time, its name, whether a person made it, and its content.
  - for each backup, the version of PadSpan that made it.
- **Limits:** The 3 newest that a person made, and the 3 newest that PadSpan made. Some acts have a count of their own besides these: 6 for the line-up of floorplans by Claude, 6 for the rooms that Claude draws, 5 for the clean-up, 1 for the suggestions from the floorplans, and 3 each for the rename of a room, a merge, and the acts of a vacuum. Guest stays, waiting messages, recordings, the count of the AI reads and the counters of the usage report are not in it. A backup holds the last day of the replay data.

### FN315 Restore a backup in parts

- **Does:** An administrator picks which parts of a backup come back. The better license of the two stays, and so do a tester sign-up and an answer to an invite. The movements and the last rooms are joined with what came after. The 3D furniture stays when the backup has none.
- **Remembers:**
  - who runs each WLED light now, and how its own sync was before. A restore does not take these two from the backup, because an old one would lose the sync of a light.

### FN316 Set PadSpan back to its first state

- **Does:** An administrator types a phrase, and PadSpan erases its data and its own backups and starts like new, with no restart of Home Assistant. The license, a tester sign-up, the shared furniture and the learned routine of Vacation Mode stay. Nothing in Home Assistant changes.
- **Remembers:** nothing of its own.
- **Limits:** It works only while the real house shows. The phrase is `FACTORY RESET`.

### FN317 Travel with Home Assistant's own backup

- **Does:** Each backup of Home Assistant holds all of PadSpan. A house that moves to another machine that way comes back with its floorplans, its calibration, its names and its configuration.
- **Remembers:** nothing of its own.
- **Outside:** Home Assistant's backup.

### FN318 Take over a house from PadSpan Bright

- **Does:** When PadSpan Bright is on the same Home Assistant, PadSpan offers to copy its floors, rooms, walls, lights, floorplans, configuration and furniture. A backup comes first. It changes nothing in Bright.
- **Remembers:** nothing of its own.
- **Limits:** It copies only into an empty house. PadSpan copies the key of Bright too, unless a person already entered one.
- **Outside:** PadSpan Bright, through its files.

### FN319 Send a usage report when a person agrees

- **Does:** An administrator switches on a small report with counts, versions and switches, one a day at most. A preview shows it exactly. It never holds a name, an address, a key or a place, and PadSpan refuses the whole report when a value looks like one. The panel asks for it once, and once more for where a person heard of PadSpan. The trial and some licenses need the report while they run.
- **Remembers:**
  - whether it is on, and that the panel asked. An administrator sets it. It is off by default.
  - the random ID of the install, which a person can replace.
  - the day of the last report, and the numbers of the last report that the next one compares with.
  - the counters since the last report. They are not in a backup.
  - the answer to where a person heard of PadSpan.
  - which license keeps the report on.
  - while the report is on, how each run of Home Assistant ended and its highest memory use. PadSpan deletes it when the report goes off.
  - for each screen, the minutes since the last report. PadSpan resets them after each report.
- **Limits:** 32KB. No text over 64 characters. At most 10 saved looks of the map, and never the name of one.
- **Outside:** The server `padspan.traks.ca`, over HTTPS.



### FN320 Sign up as a tester

- **Does:** An administrator signs up with an email and gets a year of Pro. A preview shows what goes out. The sign-up is separate from the usage report, unless a check mark links the two. **Stop being a tester** deletes it from the server.
- **Remembers:**
  - the sign-up with its own random ID, so that a person can change it or take it back. It outlives a factory reset.
  - for a tester, what the person gave besides the email: a name, a GitHub name, interests, the person's own words of 500 characters at most, a time zone, and which lines about the setup stay out.
  - that the developer switched the offer off.
- **Limits:** The usage report stays on for that year.
- **Outside:** The server `padspan.traks.ca`, over HTTPS.

### FN321 Answer an invite to a free year

- **Does:** An invite can come with the answer to a usage report, and a card shows it to administrators. **Claim** sends an email address, and the key comes there. **Later** asks again. **No thanks** ends it.
- **Remembers:**
  - the invite with its token and its last day, the answer, and when to ask again.
  - that the developer switched the invites off.
- **Limits:** **Later** means one week. A wall screen never shows it.
- **Outside:** The server `traks.ca`, over HTTPS.

### FN322 Unlock functions with a key

- **Does:** An administrator enters a key, replaces it and shows it. The card says what it opens: Pro with everything, Bright Pro, or single add-ons, each with its end. PadSpan checks the key once a day. A locked function names what opens it. From 2026-12-01 02:00 CST on, some functions need no key: the exact place of a light, the plain wall screen, and the 3D house with its basics. On set dates, the Overview shows an administrator an offer for a key once. When a key ends, nothing that a person set up is deleted, and it comes back with a new key.
- **Remembers:**
  - the key, its kind, its end, and each add-on with its own end. An administrator enters the key. It outlives a factory reset.
  - when the last check was, and what the server said.
  - the keys that the server refused, 8 at most and not readable, so that no backup brings one back.
- **Limits:** A key works 14 days past its end. An add-on covers 2 years on up to three homes. A key that holds only add-ons newer than this version reads as an add-on key.
- **Outside:** The server `traks.ca`, over HTTPS.

### FN323 Try Pro for free

- **Does:** An administrator starts a trial of all of Pro, once for each home. Before it ends, a card says what stops and what it costs. The key of an add-on waits during the trial and comes back after it.
- **Remembers:**
  - that the key is a trial, its end, the key that waits, and which of the cards an administrator saw or refused.
- **Limits:** 90 days, and 14 more. The usage report must be on. The cards come during the last week and on the date. A wall screen never shows them.
- **Outside:** The server `traks.ca`, over HTTPS.

### FN324 Use one key in several homes

- **Does:** A key works in several homes. The card lists them, names this one, and removes one that nobody uses. With more than two homes, each one keeps its usage report on, and the card says which home has it off and until when.
- **Remembers:**
  - the name of this home, its token from the server, how many homes the key has, and the last answer and the warning from the server.
  - a random ID for the server, when Home Assistant has none of its own.
- **Limits:** Five homes with a Pro key, and three with an add-on. The first two always count. 14 days to switch a report on again. A home that did not check in for 45 days frees its place.
- **Outside:** The server `traks.ca`, over HTTPS.

### FN325 Show the panel as a lower edition

- **Does:** A person looks at the panel as an install with a lower license shows it. PadSpan Bright can show the screens for the presence too.
- **Remembers:**
  - the edition that shows, or none. A person sets it. It is off by default.

### FN376 Suggest an idea for PadSpan

- **Does:** A person posts an idea from the panel, reads the ideas of others and votes on them, or sends one by email.
- **Remembers:** nothing. The ideas and the votes are on GitHub.
- **Limits:** A wall screen does not show it.
- **Outside:** PadSpan's page for ideas on GitHub, with a person's account there, or an email.

### FN380 Install PadSpan in Home Assistant

- **Does:** A person installs PadSpan from Home Assistant's Marketplace or from HACS, or copies its files. Then the person adds it in Home Assistant's settings with one confirmation and no other question. A new version shows in Home Assistant with the other updates, unless a person copied the files.
- **Remembers:** nothing
- **Limits:** One PadSpan in one Home Assistant. An update needs a restart of Home Assistant.
- **Outside:** The Marketplace or HACS, and Home Assistant's integrations.

## The diagnosis

### FN162 Show a dot when something needs a look

- **Does:** A dot in the top bar shows only when something is wrong, with the number of issues and their names. Red means that PadSpan does not answer, that the positions failed, or that no scanner reports. Amber means that a scanner is silent, that a scanner hears far fewer devices than usual, or that the learning is paused. A press opens **Health**.
- **Remembers:** nothing
- **Limits:** Amber comes after about 10 seconds, and red after about 15. A scanner is silent after 10 minutes. For the first two minutes after the page opens, the dot does not say that no scanner reports. A scanner that a person marked as lost, disabled or excluded does not count. A wall screen shows only red.

### FN163 See whether PadSpan works

- **Does:** The **Health** screen shows the version, whether the house or the sample shows, how long the last refresh took, the health of the scanners, and the problems. A button runs a short check: whether PadSpan runs, whether it has rooms, and whether there is an error. It says what to do for each one that fails.
- **Remembers:** nothing

### FN164 List the problems of the setup

- **Does:** **Problems found** lists automatic checks of the whole setup, the most serious first, each with **Fix this**, **Worth fixing** or **Good to know**, with what to do and a button to the right screen. The checks cover the rooms that PadSpan mixes up, the accuracy of the calibration, floorplans with no scale or with a scale that does not fit their rooms, scanners that often disagree, an old calibration, and rooms whose signal keeps changing.
- **Remembers:** nothing
- **Limits:** A calibration is old after 60 days, and worth a new walk after 90. The list refreshes every 30 seconds.

### FN165 See which rooms PadSpan mixes up

- **Does:** **Room mix-ups** lists the pairs of rooms between which PadSpan keeps moving a device. **Map Calibration Quality** gives the calibration error of each floorplan.
- **Remembers:**
  - for each pair of rooms, how often a device went there and straight back, and how often it stayed. Each day the counts lose a tenth, so that a house that a person put right reads right after a few weeks. They survive a restart.
- **Limits:** A pair counts from 10 moves there and straight back, when these are at least half of the changes between the two rooms. 15 pairs at most. An error is amber from 1.2m and red from 2.25m.


### FN166 Check and repair the layout of rooms and scanners

- **Does:** **Room and receiver layout** lists checks of PadSpan's model of the house in meters that pass or fail. Its tools read the scanners' rooms again from Home Assistant, name the scanners whose room differs there, and clear the places of all scanners, beacons and walls after a backup.
- **Remembers:** nothing of its own.

### FN167 See what PadSpan hears in numbers

- **Does:** The **Monitor** screen shows what PadSpan hears by scanner and by room: how many devices each scanner hears, with a grade for its signal, and up to 8 devices in each room with the busiest room first. It also shows how fresh the readings are, the rooms with nothing in them, and the scanners with no place. **Export for support** makes a report.
- **Remembers:** nothing

### FN168 Check the setup and rank the scanners

- **Does:** The **QA** screen shows checks of the setup, the devices in rooms that PadSpan does not know, the rooms with no scanner, the backups, and each scanner with its rank. The rank comes from a score with its reason and a verdict: how loudly the scanner hears the devices that others hear too, how many devices it hears, and how recent and steady its readings are.
- **Remembers:** nothing
- **Limits:** A score of 0 to 100: 40% for the hardware, 30% for the coverage and 30% for the reliability.

### FN169 Look into the live data as an expert

- **Does:** The screen **Presence** shows in which rooms each device was seen and what each scanner hears. The screen **Sandbox** shows the live data under the surface. Both change nothing.
- **Remembers:** nothing

### FN197 Record the signals of all scanners for a replay

- **Does:** An administrator starts a recording, and PadSpan writes down what each scanner hears from each tracked device at each update, with the room and the place that it chose. A mark says where a device really is. PadSpan replays a recording with another configuration and scores the rooms that it gives. A person can put the calibration points into the recording, and can save a recording to a file.
- **Remembers:**
  - whether the function is on. A person sets it.
  - for each recording: its name, its start and end, its readings, its marks, and the calibration points if a person asked for them. A recording stays for 14 days by default.
  - for each recording, which devices it holds, and why it ended: by a person, by its time, by its size or by a restart.
  - the house as it was during the recording: the configuration, the scanners with their places and rooms, the rooms, the walls and the floors.
- **Limits:** 1 to 60 minutes, and 25MB for one recording. 10 recordings and 200MB in all.
- **Public names:** `padspan_ha.capture_start` with `minutes`, `label` and `include_calibration`. `padspan_ha.capture_mark` with `room`, `x_m`, `y_m` and `keys`. `padspan_ha.capture_stop`.

### FN332 Make a report for support

- **Does:** A person makes a report to copy or to save as a file, and PadSpan sends it nowhere. **Diagnostics** holds the versions, the timings, the state, the floorplans' names and the person's own devices. **Export for support** adds what the scanners hear now. Home Assistant's own diagnostics file holds little. A phone's key is never in a report, and the same phone has the same number in the whole report.
- **Remembers:** nothing
- **Limits:** The person's own devices from the last 24 hours. 200 devices and 200 advertisements at most, and the person's own devices always.
- **Outside:** Home Assistant's diagnostics.

### FN333 Read PadSpan's own log

- **Does:** A page shows the log of PadSpan. An administrator also reads the errors that PadSpan handled by itself. Home Assistant's switch for debug logging gives more detail.
- **Remembers:** nothing across a restart of Home Assistant.
- **Outside:** Home Assistant's log.
- **Limits:** The last 500 lines since the start, with 300 at most on the page.

### FN334 See what the usage reports add up to

- **Does:** **Install Base** is a screen for PadSpan's developer. It asks for a PIN and a license key that the server knows as the developer's, and shows what the usage reports of all installs add up to.
- **Remembers:** nothing
- **Outside:** The server `padspan.traks.ca`.

### FN355 Trace a change to the map

- **Does:** PadSpan keeps a history of each change to the map of the house, with the act and the things that it set or removed. So a pin that went away leads to the act that removed it.
- **Remembers:**
  - for each change: its time, the act, and what it set or removed. The last 200 changes stay.
- **Limits:** 40 names for each change at most. Only a person who reads the stored file sees it.

### FN366 Grade how well the signal model fits the house

- **Does:** PadSpan gives the house a grade from A to F, from four measures: how many rooms have a learned signal, how far off it is at the calibration spots, how steady each room's signal is, and how clearly the signal falls between floors. It names up to five things to do next. A table shows each room and each scanner, with the numbers of the model.
- **Remembers:** nothing
- **Limits:** The measure of the distance is full at 0m and empty at 3m.

### FN367 See what happened in the panel since it opened

- **Does:** A list shows what a person did on this page since it opened: the screens, the updates of the data, the names that were given, and the calls to the server. A click opens a screen from the list again.
- **Remembers:** nothing. The list is gone when the page loads again.
- **Limits:** The last 500 entries.
