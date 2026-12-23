# PadSpan fork changes

This file compares two states only. One is upstream PadSpan HA, the commit that this fork sits on: release v0.38.364 (`gbroeckling/padspanHA` commit `cef92ec5e`). The other is this fork's `main`. The file says what the fork fixes or adds, and what each change gives the person who uses PadSpan. It is no log of commits, and the fork has no versions.

Each fork commit updates this file, in the same commit, to the fork's state. When the fork takes a newer upstream, the base above changes, and each entry that upstream has taken leaves. File paths are under `custom_components/padspan_ha/`.

The owner's house gave each time, error and percent in this file. Nobody measured them on another house. The sections run from the most to the least important to upstream's developer. First come the parts that keep Home Assistant responsive and positioning accurate. Then come data and tool repairs, features and the interface. Last come the parts that concern only this fork's way of working.

## Speed and errors

- Home Assistant's event loop no longer stalls while PadSpan learns.
  - The radio model's remake runs in a child process at a lower CPU priority (`fabric_worker.py`, `fabric_work.py`, `fabric_process.py`). On the owner's house it takes 41s in place of 386.6s, with the same result. The child also runs the floor judge (`floor_choice.judge`) when `positioning_floor_choice` is on. Upstream runs the whole remake, that judge included, in Home Assistant's executor.
  - The Random Forest positioning model trains in a child process too (`rf_worker.py`), and it trains 16x faster with the same trees (`random_forest.py`, a split search of O(n log n)). Its background trainings start at least 10 minutes apart. The panel says `training` only while one runs. Its prediction counts its votes, with 36% less time on the event loop.
  - The forest's out-of-bag accuracy runs in the executor, once for each forest (`calibration_store._rf_oob_compute`). So that check no longer holds the event loop either.
- Screens put less load on Home Assistant.
  - On the owner's house about four screens poll every 5s. Each snapshot build blocked Home Assistant's event loop for about 0.4s.
  - A screen's poll now takes the presence poll's build while that build is young enough (`snapshot_builder.screen_snapshot_age_s`). The limit is one presence poll interval plus 1s, or 4.5s at least. So a screen can show data up to that age. Upstream gives a screen a build up to 2s old, or up to 4.5s old with Optimize for scale on.
  - A build decodes and cross-references the raw advertisements only when a screen asks for them (`snapshot_builder.ensure_ads_enriched`). Upstream does it in each build.
- An open page notices a fork update. The server sends its frontend digest (`build_info.ASSET_ID`). When that digest differs from the one in the page's own URL, the page shows the Reload bar, or a wall screen reloads. Upstream compared only the release id, which a fork commit never changes.
- Beacon Tune draws less.
  - A failed poll no longer makes Beacon Tune draw again every 10s, up to 1.5s each time. The poll keeps its error and shows it on Health. It draws again only a view that the poll draws. Upstream's error path drew any view again at once.
  - Each redraw costs the browser less time. `isScanner` and the beacon advertisement search read one index for each receiver list and each snapshot. A browser profile showed both reading every receiver and every advertisement again for each device. No figure for the gain was measured.
- Calibration's accuracy check measures the match that positioning uses.
  - It counts the receivers that either side lacks, as the live match does. Upstream's check counts only the query's.
  - The fingerprint match finds its nearest points in numpy (`calibration_store.fp_distances`, `knn_locate`), with the same answers as upstream's Python loop, except that a receiver's own beacon never lacks its own receiver (first entry of Positioning).
  - The check takes about 2s on the owner's 1398 points.
  - `manifest.json` lists `numpy>=1.26.0`. Home Assistant's own pin satisfies it, so the install needs no new package.
- A plan fit from a floor plan picture runs faster: its correlation sums run in numpy. Upstream's sums run in Pillow (`ImageMath` products and a 1x1 box resize for each mean). A profiled fit test went from 81.6s to 69.3s.

## Positioning

- The map draws one place for each device, the trained model's. So each calibration point that the owner adds shapes the dot itself.
  - With 5 calibration points or more, the dot is the fingerprint place (`presence_coordinator._prefer_knn_now`, `_drawn_position`). It comes from the k-NN match, or from the Random Forest with the setting `positioning_algorithm` on `rf` (`Learned model`).
  - The spatial solve draws only a device that the model gives no place.
  - The signal map is upstream's and stays first: with `positioning_signal_map` on (off by default), the map draws its place for each device where it has an answer that stands (`_drawn_position`, `_map_says`).
  - Upstream drew the solve, unless `positioning_pick_better` was on and its held-out test chose k-NN.
  - The map draws the model's place at any confidence (`_keep_knn_position`). Upstream dropped it below a confidence of 15% and drew the solve's place. So the dot no longer switches between two methods as the confidence moves.
  - The room rules are upstream's, unchanged.
- The model gives each device one place in 3D, so its floor and its height come from the same nearest spots as its x and y.
  - The match takes its 3 nearest spots from the whole house, from any floor, and gives their weighted mean x, y and height (`calibration_store.knn_locate`). A spot's height is its floor's base plus its own device height, or the setting `assumed_device_height_m`. The place's floor is the floor with the highest base at or below that height, and `z_m` is the height above that floor. Upstream voted for a floor first and averaged only that floor's spots, with no height.
  - Only a floor that has a map takes part (`mapped_floor_bases`). Any number of floors works, and floors that share a base form one storey.
  - A place in a yard takes the outside floor, even where the yard's base lies only a few cm under an indoor floor's. The floors whose rooms hold the place's x and y come first, and the height chooses among them (`place_floor`). A place that no room holds takes its floor by height alone. A place never stands under its floor: its `z_m` is 0 or more.
  - Upstream's floor choice (`floor_choice.py`, the setting `positioning_floor_choice`) is in the fork too. It weighs the floor of the spatial solve, and its weights never reach this match, which takes its floor from `place_floor`.
  - The map's floor for a device at the model's place is the model's floor (`presence_coordinator._object_floor`, `_apply_drawn_place`). Upstream put every device on the floor of its room. The spatial solve's place keeps that rule.
  - A pinned device's drift (`anchor_drift_m`, and the sensor Pinned devices drift) is a 3D distance at the model's place: each height is its floor's base plus the height above it (`beacon_drift.compute_drift_m`). The pin's own height comes from the panel, or else the setting `assumed_device_height_m`.
- The match never counts a receiver's own beacon's receiver as missing. No receiver hears its own beacon, so the calibration points of a receiver's beacon lack the very receiver that a device at that spot hears loudest. Upstream counted that as a mismatch against every device that hears the receiver, so the points at the receivers' own spots lost to points farther away. On this house's held-out test of 83 spots, the median error fell from 2.55m to 2.35m.
- The model's place follows the calibration spot that matches clearly best. Each of the 3 nearest spots weighs 1 over its RMS distance in dB to the 8th power (`calibration_store.knn_weight`, `KNN_WEIGHT_POWER`). Upstream used the 1st power, so two slightly worse spots pulled the place between them. Spots that match equally well still give their mean place. The Calibration accuracy check (`_loo_knn`) uses the same weight, so it still measures the match that positioning uses.
- A receiver that skips one poll no longer drops out of the model's query, so the dot does not jump at that poll. While its grace holds its last real reading (`_grace`), the match takes that reading (`presence_coordinator._KNN_QUERY_HELD`, `_knn_query`). Upstream's match took only the receivers that reported in this poll. So each stored point that has the missing receiver paid a penalty for it. A decayed reading never joins, and the room vote and adaptive learning keep their own input. So with `positioning_unsure` on, a poll that only two receivers heard this time no longer reads as a poor match, as long as the others' grace holds.

## Calibration and Beacon Tune

- Calibration's accuracy estimate gives a fair figure. It leaves out each point's whole spot (`calibration_store._loo_knn`, by `heldout.held_in`'s rule). That is its pinned beacon's automatic copies, and every point within 1.5m on its floor. On the owner's house it reads a median of 2.64m and 44% right rooms. Upstream left out one copy at a time. So the other 49 copies of a pinned beacon's spot answered for it, and the card read about 0.19m.
- A pinned beacon is easy to see, to set and to trust.
  - Each placed beacon shows its pin checkbox, pinned or not, so its pin state is always visible. A tick on `Pin here: it never moves` pins the beacon at once, and an untick unpins it at once, with no Save. Upstream's tick waited for the next Save. A disabled pin box says why, with `Stop following` for a followed device.
  - A pinned beacon looks different from an unpinned one on every map. It is a pink diamond on the Beacon Tune map, as on Mapping → Layout (`views/map_marks.js`). It is a pink dot on Overview, the Atlas and Live Aboard, and the Atlas draws it at its pin, as Overview does. Upstream drew pinned and unpinned beacons alike, and the Atlas drew a pinned beacon at its live estimate.
  - The owner can set a pinned beacon's height above its floor, in Beacon Tune and in the device dialog. The beacon's own solve and its automatic calibration points then use that height. So a beacon high on a wall or low near the floor counts at its own height. Upstream had no control for it, and its poll dropped the height.
  - The pinned beacons' error table is `Pinned beacons: position error`, its column `Error`. The number is the distance from a pinned beacon's live place to its pin. Upstream named the table `Anchored Beacon Drift`, which did not say what the number measures.
- Calibration's points list is short and readable. A pinned beacon adds calibration points at its pin by itself, its automatic points. The list shows one row for each pinned device, with its name, its automatic point count and a live age, and the tooltip of the age gives the newest point's local time. The error matrix names an automatic point by its device's name too. Upstream listed each stored copy as a row of its own, and each row showed its stored label, which was often an address.
- A beacon is easy to find and to pick.
  - Placed Beacons sorts by the name that each card shows, and each placed card holds Details and Relocate. BLE Objects for Calibration sorts by name, leaves out the placed beacons, and gives each row `Ignore device`. Upstream sorted BLE Objects by kind (iBeacon, private BLE, BLE, then entity), still listed a placed beacon there with a `Placed` tag, and listed Placed Beacons in each map's stored order with no sort.
  - A tap or a drag on a map beacon highlights its list row at once, so the map and the list point to the same device. At the end of a tap or a drag, upstream redraws the map, the info bar and the unsaved label, but not the list.
  - Two devices from one maker no longer share a plan beacon id, so a click selects only the device under the pointer. The id held the key's first 12 characters, `ble:` and the maker's three octets, so a washer and a dryer of one maker shared one id such as `bk_ble:10:A0:5A` and one click selected both. The id now holds the whole key, and the next start repairs a repeated id.
- Each action's name says what it does, and one name never covers two acts.
  - Upstream's `Delete` erased one calibration point in one place, and all of a receiver's stored data in another. These are now `Erase point` and `Reset receiver`.
  - Upstream's `Remove from floor` took a receiver off its plan. It is now `Unplace`, and `Unplace from all plans` does it on every plan.
  - Upstream's `Clear All` is now `Erase all points`.
  - Upstream's `Reset` and `Discard` both dropped unsaved changes. Both are now `Discard changes`.
  - `Erase calibration points`, `Ignore device` and `Stop ignoring` complete the set.
- Beacon Tune's bar above the map and the beacon's card show the same RSSI. Both stay current at each poll (`panel.js` `state._liveParts`). The bar's room reads `Placed in:`, because it is the placed spot's room. Upstream's bar kept the RSSI from the moment the tab first drew.
- A beacon's position shows in metres on its map tooltip, on its card and in the bar above the map (`_bkPosText`), so it reads as a distance that the owner can measure in the house. Upstream showed it as a percent of its plan, and in metres in the bar only for a pinned beacon. Only a plan with no scale keeps a percent.
- The fabric history records each change to PadSpan's stored radio map. It lives in the file `/config/.storage/padspan_ha.fabric` (`fabric_store`), so a person who reads that file or a backup of it can trace a change. Each spatial update now lists the keys that it set or removed, at most 40. Upstream's history entry for such an update holds the operation's name and a count of changes, and names no pin or device. So a pin that went away leads to its device and to the operation that removed it.
- The 1 m Reference card moves to the next receiver only after at least 15s and at least 5 accepted readings (`calibration.js` `_refSampleDone`). So no receiver's reference rests on fewer than 5 readings. Upstream moved on after 15s with any number of readings, zero included.
- A device's own strength at 1m, in its row on Beacon Tune, stays in the row when the list draws again at each poll (`views/tx_strength_ui.js`), and so does a value from `From its pin` or a typed value before `Set` keeps it, with the note that explains it. Upstream has no such row. The strength itself is under Learning below.
- The Cleanup card, where an administrator reviews the calibration points and receivers that a background check suspects, appears only when it has something to check.
  - Its only evidence is the robot vacuum's readings. So Calibration shows the card only when the robot vacuum gave readings (`cleanup_get` with `evidence_only`). Upstream showed it to each administrator at all times.
  - Opened with no readings, the card says that it can check nothing yet.
  - The card asks its questions in the panel's own dialog, where upstream used the browser's `confirm`.

## Device names

- A device shows the same name on every screen, and a device that Home Assistant already knows keeps its Home Assistant name.
  - PadSpan's own tracker device lists the same Bluetooth connection as the device that it tracks. In the map from address to device, PadSpan's device never takes that address from another integration's device (`device_detail.takes_address`). Upstream's map keeps the last device that lists an address (`snapshot_builder.py`), so PadSpan's own device could take it. So the tracked device keeps its name and does not read as its maker.
  - A tracker device and its three sensors show the most useful name that exists (`device_detail.own_device_name`). The order is a label that is not only an address, then the Home Assistant name, then the name that PadSpan detected. An unknown device keeps its address and never takes a maker name. So two unknown devices from one maker do not show the same name.
  - Every page asks one helper, `device_name.js` `nameOfKey`, which asks `ctx.helpers.nameOf`. That reads the live name, the stored name from the command `padspan_ha/object_names`, a label that is not an address, then the key. Upstream has no such helper for a key. Its `views/calibration.js` and `views/maps.js` name a beacon in 16 places by its label or else its raw key, which holds an address, while Objects names the same device with `deviceName`.
  - A phone shows under the name set in Home Assistant, in phone discovery and in the tag auto-follow too. So `Track` saves that name as the phone's label, not the Companion App's own device name.
- Two devices that share only a generic beacon name, such as `iBeacon fde3b150`, stay two devices, and each receiver's own beacon is a device of its own. Upstream joined every device of one stored name into one device when it built its device list. The kiosks' beacons all carried one such name, so upstream made them one device with one set of Home Assistant entities. The update splits such a device at the next start. A receiver's own beacon makes no Home Assistant entities, because it is an anchor for positioning that the panel hides.
- PadSpan never saves a label that is only a Bluetooth address (`object_store.is_address_label`). So a screen that shows the stored label never shows an address as if the owner chose it. Such a save does nothing, and the old label stays. Upstream's `ObjectStore.async_set` stores any text as a label, an address included. A device with no name still shows its address, as an address.
- The owner names a device with one set of words, all built on "label". `Tag` stays a noun and never names the act. Upstream used `Tag`, `Untag`, `Rename` and `Update label` for these acts. The help and the training texts use the new words.
  - A device with no label offers `Add label`, and a device with a label offers `Relabel`.
  - The device dialog saves with `Save label`.
  - `Remove label` removes a label on Manage, the device dialogs and the Devices page.
  - Objects and Overview have a `Label` column, and the Devices filter for devices with no label is `Unnamed`.
- A receiver shows by its display name where a person reads it, so each text says which receiver it means. This holds for each per-receiver distance sensor, and for the problems that Health finds about a receiver (`ws_diagnostics.py` `ws_system_critics`). Upstream named a receiver in Health by the scanner's own name, which can hold its address.
- Beacon Tune shows each beacon's whole label, with no `LIVE` word after it and no cut at 8 or 20 characters. Upstream added `LIVE` after the label of a beacon that it heard, and cut a label at 8 or 20 characters.

## Receivers

- Each receiver can serve as a reference beacon at an exact place, with no beacon to buy or to place. The receiver's own beacon is handled as follows.
  - The receiver beacon setting is off by default. With it on, PadSpan pins each placed receiver's own iBeacon at the receiver (`receiver_beacons.py`). The pin is a stored pin of kind `receiver_beacon`, so the model learns from it as from any other pin.
  - Each poll keeps the pin at its receiver (`model_store.async_sync_receiver_beacon_pins`). No page lists the pin, and the pin, unpin and height commands refuse it. So nobody can move it away from its receiver. PadSpan stores the pin in metres only, in the house's own map, and no plan holds it.
  - The beacon's UUID is `fde3b150-2f64-43ba-aee9-867f75ee4a6f`. Its major is `0x0100` plus the address's third octet from the end. Its minor comes from the last two octets.
  - The device lists and maps no longer show a receiver's own beacon as a device to move, rename or label. The `live_snapshot` reply keeps it on `objects.receiver_beacons`. Upstream listed each one, and each of its addresses, as a device. A plan, a Calibration 3D map or a list of placed beacons holds no beacon mark for it, and each start removes any placement that a plan still holds (`receiver_beacons.is_receiver_placement`, `maps_store.async_remove_beacons`). On Beacon Tune, only the marker of its receiver shows where the server places the beacon.
  - In its device details, the beacon carries its receiver's name, such as `Kiosk - Master Bathroom's own beacon` (`device_detail._best_name`), and its `What it is` says `PadSpan receiver beacon`. Upstream named it `iBeacon fde3b150`.
  - The beacon stays one device, whatever addresses its sender uses (`beacon_identity.decide_split`, `single_sender`). Upstream's split rule made one unidentified device for each address, so one receiver's beacon showed as several devices.
  - The beacon takes no part in the receivers' reliability scores (`presence_coordinator.is_receiver_beacon`). Its own receiver does not hear it. So the receiver that hears it best often sits in another room, and each poll would count against that receiver.
- A receiver has one place, in metres, and every plan follows it. So two plans cannot show one receiver in two places. Upstream's move of a receiver stores the new metres and leaves the pin on each plan where it was (`ws_fabric_scanner_position_set`). Upstream redraws a plan's pins from the metres when the plan's placement changes or the plan is edited, not when a receiver moves. So a plan could keep showing the old place.
  - Each plan's receiver, beacon and wall pins follow the metres (`ws_fabric._redraw_plan_pins`).
  - Mapping → Layout moves a receiver that has metres, and Mapping → Edit locks its pin.
  - A receiver placed only in Edit gets metres when the owner saves the plan. Layout offers `Add a receiver` for each receiver with no metres.
- A receiver or a beacon that the live snapshot no longer lists draws faded, with `Remove`. So a device that is gone looks gone, and the owner can remove it. Removing a receiver removes its position too.
- The English panel text uses one word, "receiver", for a receiver. Upstream used "scanner" in some places and "radio" in others. The de, fr and nl texts keep upstream's words until a pull request to upstream changes them.
- Pin & Listen lists the receivers that hear the beacon best at the top, so the strongest readings come first. Upstream lists the receivers in the readings object's own order (`readingsEntries` in `views/calibration.js`), with no sort by strength. This also holds in `Collection complete` and when a collection starts.
- The Receivers page and the Follow page draw only what changed. The Receivers page draws only its table again after a Save of a height or a signal adjustment, or a click on Problems only, and a row that did not change stays as it is, so a value typed in another row stays. The Follow page puts its Locate card in or takes it out in place, and a movement log refresh that brings a new move replaces only the log card. Upstream drew the whole page again in each case.

## Learning

- A loud tag and a quiet tag at one spot now read as one distance from each receiver, because each device has its own strength at 1m. Upstream took every sender as the house's strength. So a loud tag read nearer every receiver than a quiet one at the same spot.
  - Kind `scale` (`tx_scale.py`, ESPresense Companion's locator scale) solves each device's strength beside its place.
  - The owner can set a strength at 1m for each device and each type. A device's row on Beacon Tune keeps its value across the poll's redraw (Calibration and Beacon Tune above).
  - PadSpan takes a device's strength in ESPresense's order: the device's own value, an iBeacon's advertised value, the type's value, the device's TX Power Level, then the house's.
- With adaptive learning on, the pinned beacons tune the radio model. Kind `pins` (`pin_tune.py`) sets each receiver's offset and slope for the smallest mean error at the pins. Upstream has no such kind: its `fabric_judge.KINDS` holds `default`, `lines`, `visits` and `visits_robot`. The house's own test (`fabric_judge`) uses the tuned model only when it places devices clearly better. So a tuning that does not help stays unused.
- Adaptive learning takes each pinned beacon's room as a sure example, because the pin says where the beacon is. It records the pin's room whatever the room vote's confidence. Upstream records a room only when the vote's confidence is at least 0.7 and, in a room that has motion sensors, one of them shows someone there. So the learned rooms gain examples that are certain. The rate limit, the dwell and the novelty gate stay.
- Adaptive learning saves its unsaved observations at a Home Assistant stop and at unload, so a restart loses no learning. Upstream writes what it learned to disk after every 20th learned thing (`presence_coordinator._adaptive_saved`), and not at a stop. So a restart lost up to 19 of them.

## Maps

- Live Aboard can show the real 3D models of Sweet Home 3D's furniture libraries. An administrator imports a library file (`.sh3f`) with the action `padspan_ha.models_import`, and Furnish's Library then lists its models with their licences and creators, to place in the house. Upstream drew every piece as one of its own simple shapes, and its Sweet Home 3D import brought only a piece's kind and size. A placed model can keep its own materials or take one colour on the whole model, as Sweet Home 3D's Color does, so a model of the right shape in another finish still fits the house. A Box can also take a corner shape, a triangle seen from above, so a corner fireplace or another mass that fills a room's corner looks as it is. Upstream's Box was always a plain box.
- Live Aboard calls a screen too slow only after a fair check. It times the screen once the 3D file and every furniture model and picture are in, for up to 40 frames or 3 s, gives up at 10 s, and times a slow screen a second time before the flat Atlas shows. Upstream timed it from its first frame, while the house was still loading, at most 22 frames or 1.5 s, so a fast computer could be called too slow.
- Every 2D map zooms to 20x, by one step of 1.2 (`views/pan_zoom.js` `MAX_SCALE`, `ZOOM_STEP`), so a crowded corner can grow until one marker is easy to pick.
  - This includes the Lights map and the sidebar Atlas (2.5x in upstream), and the plan viewer (8x). It also includes the live floor (5x) and the measure tool (4x). The live floor keeps its pan and zoom across a full redraw.
  - Four maps keep their pan and zoom across a poll, a data load and a return to the tab. They are Beacon Tune, Pin & Listen, Roam and the Mapping Rooms stage. Upstream reset the view at each redraw, and stopped at 5x.
  - A zoom keeps markers and labels at one size on screen. So it spreads crowded markers apart, and the owner can read and pick each one. This holds on the same four maps (`views/pan_zoom.js` `keepSize`, `--pz-inv`).
  - The mouse wheel scrolls the page past a map. It zooms the map only with Ctrl or Cmd held, so a scroll down the page does not zoom a map by accident. A pinch still zooms.
- With the setting 2D Map Mode on, both Calibration maps and the Mapping Lights tab also draw top-down (`flat_projection.js`). So they read like a floor plan, one floor at a time. In upstream they stayed isometric. The sidebar Atlas stays isometric. On a wide panel, the Calibration map sits beside its list and stays in view while the list scrolls (`side_by_side.js`).
- Live Aboard draws what is there more truly.
  - It draws a signal wall's whole length when the wall runs on past a room's edge. Upstream drew only the part on the room's edge, so a wall beside a closet showed a gap.
  - The floor under a door, a doorway or an open edge no longer flickers. Upstream drew the slab's edge there in the same plane as the room's floor, and the two fought.
  - A door can take its own colour, `#rrggbb`, on its leaf and on each panel that is not glass. So white closet doors look white. Upstream drew every door in one colour.
  - A room's name of two or more words stands on two lines, so a long name such as "Master Bedroom" fits its room and stays readable.
  - A line of the Show on this screen list never splits across two columns, on any screen. Upstream kept a line whole on a wall screen alone, so a line's name could end one column and its box and words start the next.
- Mapping → Layout draws no pin whose only name is an address, because nobody can tell which device such a pin is.
  - A list under the map names each one, with `Remove` for each that the live snapshot no longer lists.
  - Positioning still uses the saved place until the owner removes it.
  - Before the first live snapshot, PadSpan knows no names yet, so the page hides no pin then. So no pin disappears and returns after a restart.
- Mapping → Layout no longer shows `Finalize floor`, `Unlock` or the `Committed` label, and Health has no Status column for them. The floor lock guarded a rebuild (`async_commit_floor`) that upstream deleted earlier. So these controls did nothing.
- A deleted map takes its placement in the house with it. Upstream left the placement behind, so Health still listed the gone map by its ID and counted its scale measurement, and setup still read a scale from it. An update removes the placements that earlier deletes left behind, once, at the next start.
- The Live Tracker works as a map page again.
  - It shows a map when `Overview shows the Atlas` is on: it draws the classic Overview's map. Upstream drew the Atlas there, which the Live Tracker cannot use, and the page stayed empty.
  - Each receiver on it counts the distinct addresses that it heard in the last 60s, as the Receivers page does. In upstream only ESPresense and Tasmota receivers carried a count. So each Home Assistant Bluetooth proxy showed 0.
- The control for the distance between drawn floors has one name, `Floor spacing`. Each page uses it, the Live Tracker's `Controls` bar included, and so do the help and the training text. Upstream named it `Gap` on Overview and in the Live Tracker, and `Spacing` elsewhere.
- Mapping's Atlas builder keeps its map on the page across a full draw of Mapping, as the sidebar Atlas does. So a full draw of Mapping no longer builds the builder's map from nothing. A changed filter, tool or unsaved placement still builds a new map.
- The Atlas's Light Index lists the same devices as the map: it leaves out each device hidden from the map, until `Show hidden (n)` is on. Upstream's index lists each hidden device as well, and says only `{n} hidden from map` in its heading.

## PadSpan in Home Assistant

- PadSpan shows in Home Assistant as one device, whose device page links to the PadSpan panel (`instance.py`). Its entities let a dashboard or an automation use PadSpan's state. Upstream has no such device. Its Vacation Mode and Guest home sensors name no device (`binary_sensor.py`), so they sit loose under the integration. It has no button, no Capture recording sensor and no system sensor from the list below.
  - The sensors are Calibration points, Positioning typical error, Positioning rooms right, Pinned devices drift and Receivers placed.
  - The binary sensors are Capture recording, Vacation Mode and Guest home.
  - The buttons are Restart, Capture start and Capture stop.
- Actions let an automation or a script control PadSpan. `padspan_ha.capture_start`, `capture_stop` and `capture_mark` record every receiver's live RSSI for each device into a file, for analysis later. `padspan_ha.restart` reloads PadSpan's own config entry with no Home Assistant restart. Upstream starts and stops a capture with websocket commands that the panel's Health page calls (`views/health.js`), and its `services.yaml` holds six actions, none for a capture or for a restart.
- A replay of a capture runs to its end on a real house. The capture's header keeps each room centre's floor (`capture_store.build_header`), which `_smooth_room` reads when it weighs a move to a far room. Upstream kept x and y only, so a replay, `Replay & Score` included, stopped with an error at the first such move. A capture recorded before this change replays with an empty floor for each centre (`capture_replay.build_coordinator`).
- A whole house's maps, floor heights, rooms, walls, light spots and Live Aboard pieces can be written into PadSpan in one step, from one plan file. Upstream's imports (`plan_file_import.py`, `sh3d_import.py`, `ws_house3d_import.py`) each read one file that a person uploads in the panel, and the person picks what comes in. None of them is an action. `padspan_ha.house_import` reads that JSON file under the config folder, in the layout that `house_import.py` describes, and writes each map's placement, each new map's image, the floor heights and each listed floor's rooms through PadSpan's own store methods. Admin only, as the panel's map commands are. A dry run, the default, answers with what each step would change and writes nothing.
  - **Used on one house only.** The owner's house is the only house that has used it. The owner made its plan file from the house's FreeCAD model with a script that is not in this repository, and no CAD program writes this file by itself. `tests/test_house_import.py` holds 22 test functions for the importer, and nobody has tried it on another house or another source.
  - It can erase the calibration points and move each receiver, pinned beacon, light and wall on a floor into the plan's frame.
  - A room that the file lists on another floor than the saved one moves there whole: its settings, its receivers' room, and each pin, light, wall and calibration point inside it take the new floor, and nothing of it is deleted.
  - It can set the house's walls as signal walls, each with its material and loss, so the spatial solve counts each wall and Live Aboard draws it. A later import replaces its own walls by id.
  - A map that the file keeps takes the name that its entry gives, so a map drawn again from a newer model says so.
  - The file can put each light, fan, sensor or lock at its measured spot, as a drag on the lights map does, and keep its looks and its height. It can take a pin away, as the panel's un-place does, so a light group can take the place of its bulbs' pins. It can set each light's kind for Live Aboard, such as a ceiling fan or a pendant, through the 3D editor's own checks. So a whole house's fixtures reach their places in one step.

## PadSpan's UI: one way for tables, ages and questions

- Tables, ages and questions behave the same way on every page that uses three shared modules. `tests/test_ui_paradigm_ratchet.py` caps what each page still builds by hand, so no page drifts back.
  - Upstream has no shared code for these jobs. Each page wrote its own copy, and the copies differ in small ways. Counted in upstream's `www/padspan-ha/`, with `lib/` and `vendor/` left out:
    - Tables: 42 places build a table by hand (`el("table"`, `createElement("table")` or a `<table` string). Only 3 sort on a click, and each does it its own way. The Lights index cycles up, down and off. The Atlas heights list toggles up and down. Receivers toggles up and down, then draws the whole page again. The other 39 have no click to sort.
    - Ages: 9 functions format an age. For an age of 90s, Objects writes `1m 30s`, Overview writes `2m ago` and Receivers writes `1 min ago`. Under 1s, Objects writes `<1s` and Bluetooth writes `just now`. An age of 7m 59.6s reads `7m 60s` on Objects and on Bluetooth.
    - Questions: 106 calls to the browser's `confirm` in 29 files, 9 to `prompt` and 4 to `alert`. Five places also build their own inline `Yes` and `No` buttons, and their styles differ.
    - Escaping: 22 separate HTML-escape functions. 12 turn a count of 0 into an empty text, and 18 leave `'` unescaped.
  - `views/data_table.js`: a sortable table with a default order for each table, and a key-value list. A table kept across a poll's redraw (`key`, `sig`, `keep`) draws again only the rows that changed, and keeps the row that holds the focused control.
  - `views/live_time.js`: one age format, and one 1s timer that counts each age up.
  - `views/ask.js`: questions (`ask`), messages (`tell`) and text entry (`askText`) in the panel's own dialog.
  - The shared modules serve these pages, so each of them behaves as the entries below say.
    - The device dialog's `Detection sources`, strongest first, and the Bluetooth page's ages.
    - Manage: all 9 tables, its ages and its 13 questions.
    - Overview: its 4 tables, and live ages in its device list, newest first.
    - Calibration: its 5 tables, its ages, its 4 former browser dialogs and its `Reset receiver` question.
    - Bluetooth: 3 tables and 5 questions.
    - Mapping: its 14 questions and the stack's room list.
    - Settings: the IRK table, 12 questions, 3 text prompts and the `Saved` message.
- Every question opens in the panel's own dialog, in one style, never in the browser's `confirm`, `prompt` or `alert` box. Escape, a click outside the dialog or a new dialog answers no.
  - Phone Tracking, the screens card, QA and the tester sign-up ask in the panel's dialog. So do the robot vacuum views, the robot import and Overview's `Clear unidentified`.
  - A view with no panel dialog asks in one box over the page (`views/ask.js` `overlayAsk`). Such views are the sidebar Atlas, a wall screen and the WLED workbench.
  - Where `ask.js` cannot load, the answer is no, so nothing happens without a yes.
- Every table sorts the same way, with a default order that suits its data. Each keeps its old order until a click, and a click sorts in place with no page redraw (`panel.js` `shellTable`, `views/data_table.js`).
  - The Atlas's Lights index draws on the shared table too. It keeps each unchanged row across the 5 s poll, and its three-click sort, and it sorts numbers in numeric order inside text (`L2` before `L12`), with an empty value last.
  - Objects (newest first), Receivers (by name), Follow's movement log and the Atlas heights list. Insights' Time in Room and Peak Concurrent Occupancy, and Forensics' Recorded and Possible. Monitor's receiver table, one builder for Per-Receiver Breakdown and Signal Quality. Traceback's New Objects, Install Base's tables and the device dialog's three tables.
  - Mapping's Floor Heights, its map stack and the Bluetooth chip table draw the shared table with no sortable column. Their rows hold unsaved inputs or a fixed order, so a click cannot reorder them by mistake, and they still look like every other table.
- Each age counts up between polls in one format (`views/live_time.js`). This covers Objects' rows, Receivers' last heard, a device group's newest, a Devices row and a screen's open time. Under a second, an age reads `0s`. Upstream's own formatters rounded, wrote `<1s` on some pages and `just now` on others, and could write `7m 60s`. Each page's top bar also shows how old its live data is, `Updated 7s ago`, counting up (`panel.js` `_paintDataAge`), so old data shows as old.
- Beacon Tune and the device dialog show current values while they are open. A page can be a set of parts, each drawn again on its own from the current data (`views/parts.js` `livePage` and `part`). Beacon Tune keeps every part current while it is open. The device dialog draws its live sections again at each poll: signal, sources, room and confidence. Upstream's dialog kept the values from the moment it opened.
- A count of 0 shows as 0, and every text gets the same escape. The panel has one HTML escape (`views/util_html.js` `esc`), which keeps the number 0 and escapes `& < > " '`. Upstream's copies turned a count of 0 into an empty text. Most left `'` unescaped, which is not safe inside an HTML attribute quoted with `'`.
- The panel looks as before, and its colours are easier to change. Each panel colour names its role through a token (`--ps-*` in `styles.css` and `views/colour_tokens.js`), in place of a hex colour, in about 2925 simple declarations. So a change to a role's colour happens in one place and reaches every page. The Day theme and the other palettes map each token by its role: text, edge or surface. Upstream names no role for a colour. It writes each colour as a hex value in place: 290 in `styles.css` and 7821 in `panel.js` and `views/` (counted by `grep -oE` for `#` and 3 or 6 hex digits), so a change to one role's colour means a change in each of those places.

## People in the building

- A Companion App phone counts as its person in the occupancy estimate, also with hybrid counting off (`ws_occupancy._companion_owners`, `_irk_phones`). The person is the one who has the phone's device tracker. A watch on that person joins the same person, so one person does not count twice. Upstream reads the people from Home Assistant (`_known_people`) only with hybrid counting on. With it off, its people list starts empty, and each phone that an IRK key resolves is added as a person of its own (`_irk_phones`). Phone discovery and the people count read a BLE Transmitter sensor's iBeacon id with one function (`ws_companion.transmitter_ids`, `companion_phones`), so both agree on which phone is which.

## Ignored devices

- An ignored device leaves PadSpan, and leaves nothing in the model or on the maps.
  - `Ignore device` on each Beacon Tune row and each placed card adds the device to `excluded_objects`, and the `Ignored devices` list gives `Stop ignoring` for each one. While a device is ignored, it never becomes a device again (`ingest_policy.py`). Upstream has the setting and this ingest rule, but its panel has no button and no list for them.
  - `ignored_strip.py` removes the device's pin in metres, its beacon on each plan and its calibration points. It backs up the calibration points first. It runs after each change to `excluded_objects` and once at each start.
  - `Stop ignoring` tracks the device again, but its pin, plan beacons and points stay removed. The backup file of the calibration points still holds them.

## Phone tracking

- Phone tracking has one home: Settings → `Phone Tracking`, above the IRK keys (`views/phone_card.js`).
  - It lists the phones with the Home Assistant Companion app, with `Track this phone` and `Stop tracking`. The remove button says `Stop tracking`, the same words as its confirmation. Upstream's two copies said `Unfollow` in Basic and `Untrack` in Advanced.
  - Upstream held two copies of this card on the classic Overview page, one for Basic mode and one for Advanced mode. The fork keeps one copy, the fuller Advanced one.
  - Basic Settings opens it with `Phone Tracking →`. Setup's phone step and the Bluetooth wizard's Android path open it too.
  - The help, the training text, the de, fr and nl texts and the site guides name the new place.

## Bluetooth page

- The page stays current while the browser tab keeps the focus: a poll draws it again every 5s. Upstream drew it again only when the tab took the focus back.
- The Search box works while you type and while you look. It keeps its focus while you type (`views/bluetooth.js` `keepTyping`), and a focused Search box no longer stops the poll's redraw (`data-keep-focus`). Upstream's box lost its focus at each character. It also filters the Receivers tab (`adMatches`, `scannerMatches`): that tab keeps the receivers that match or that hear a match, and the selected receiver lists only the matching devices. Upstream's Receivers tab ignored the search.
- `Find the one in your hand` takes its baseline from the live snapshot at the moment of `Start` or `Start again`. Upstream took it from the list as drawn. So on a page drawn minutes before, many devices showed the moment the owner pressed Start.

## Navigation and drafts

- The browser's Back button works inside the panel, and the Atlas's links open a PadSpan page with no full reload of the panel. The address holds the panel page as `?view=` and `?tab=`, and Back opens the page that the address names. Inside Overview a link goes through `panel.js` `_openPage`. From the sidebar Atlas it goes through a Home Assistant route change. Upstream's panel reads `?view=` only when it opens. A click on a page sets no address and adds no history entry (`panel.js` has no `pushState`), so Back has no panel page to return to. Its Atlas links load the whole panel again (`window.location.assign` in `lights_panel.js`).
- A reload cannot lose an unsaved draft without a warning. The browser asks first in Edit, Layout, the Atlas lights, the Calibration Tune draft and Furnish (`views/unsaved.js`). This is the browser's own leave-page question, which no page can replace with a dialog of its own. Upstream registers no `beforeunload` handler anywhere in its panel code, so a reload or a closed tab dropped an unsaved draft with no question.

## Tests

- This change serves a developer, not a person who only uses PadSpan. A person who runs the fork's tests sees each test end, and a test that hangs shows by name at once. Upstream's `pyproject.toml` sets only `testpaths` and `asyncio_mode`, so pytest prints its default dots and a percentage, and a test that hangs shows no name.
  - Each test writes one line as it ends, with its result and its whole time.
  - After 5s with no line, a line names the tests that still run.
  - pytest prints no percentage (`console_output_style = "classic"`).
  - The test files that took the most time in the last run start first. So no long file starts last and delays the run's end.
  - `tests/run_log.py` holds the plugin, `tests/conftest.py` loads it, and `.test-durations.json` keeps the times.

## Install

- Each fork commit reaches Home Assistant with no release to wait for. The fork publishes no release zip, so `hacs.json` has no `zip_release` and no `filename`. The Home Assistant Marketplace then installs the repository files from the newest commit on `main`. Upstream's `hacs.json` asks for `padspan_ha.zip` from a release.
- The fork's Home Assistant tests (`tests_ha`) run before each push, in the Home Assistant version that the owner's house runs. So the fork drops the two GitHub workflows that also ran them, `real-ha` and `ha-versions`. This has a cost: `ha-versions` also tried the oldest supported release, 2024.8.0, and the newest. The fork's Home Assistant tests now cover the owner's version only.

## Rebuild

- **The tree does not run while the rebuild is in work, and nobody installs it.** `README.md` says so at its top. The rebuild changes the tree in phases, and the product works again only after the last phase. Upstream's release runs as it is.
- This change serves a developer, not a person who only uses PadSpan. A push runs only the checks of the rebuild's phase in work: `python tools/conversion/run_checks.py` runs the list in `tools/conversion/checks.json`, and the workflow `Tests` and a local run use that one command. The hassfest workflow runs by hand only until the rebuild's third phase. Upstream's workflow runs the panel's lint and the whole unit suite at each push.
- This change serves a developer, not a person who only uses PadSpan. `CONVERSION_PLAN.md` at the repository root holds the whole plan for the rebuild of PadSpan HA as an engine in its own process, a thin integration and a TypeScript client: the goals, the architecture, the contract, the storage and its import, the parity rule with each decision, the phases with their gates, and the tests. No conversion code exists yet. Upstream's release holds no such file at its root.
- This change serves a developer, not a person who only uses PadSpan. One table says which Python modules of the integration can move into an engine that runs with no Home Assistant. `python tools/conversion/closure.py --out tools/conversion/tables/closure.json` reads each module's imports and gives it a class: `pure`, `hass_object`, `type_only` or `bound`, with the chain of imports that reaches Home Assistant for a bound module. Of 211 modules, 39 are pure, 7 take a `hass` object with no Home Assistant import, and 165 are bound. Upstream's release holds no such table.
- This change serves a developer, not a person who only uses PadSpan. `tools/conversion/tables/stores.json` gives each of the 43 stored names of the form `padspan_ha.<name>` its owner in the rebuild, the engine or the bridge, with what it holds. A test fails when the source holds a stored name that the table lacks. `tools/conversion/tables/modules.json` does the same for each of the 211 Python modules: its side, and what must change before an engine-bound module can move. `python tools/conversion/settings_table.py --out tools/conversion/tables/settings.json` gives each of the 312 stored settings keys its owner and says whether it is a person's choice or the product's own state. `python tools/conversion/command_table.py --out tools/conversion/tables/commands.json` gives each of the 337 websocket commands its class, `read` or `act`, its side, and for a read whether its data comes through a stream or the command stays. Upstream's release holds no such table.
- This change serves a developer, not a person who only uses PadSpan. The folder `tools/parity/list/` holds the parity list of the rebuild: 735 features of the product that a person can see or use, each with its status, its files, the commands, settings and stored keys that it uses, and its finer details. So a rebuild has a checklist of what it must carry. The index `parity-list.md` there describes each field. `tools/parity/done.json` names each finished detail of a row with the test that proves it, and `python tools/parity/done.py --check` fails on a detail that the list does not hold and on a test that does not exist. `python tools/parity/map_table.py --out tools/parity/map.json` gives each row the sides of the rebuild that carry it and its legacy view files. Upstream's release holds no such list.
- This change serves a developer, not a person who only uses PadSpan. One command lists what the integration and its panel hold, so a rebuild can show that it carries each part. `tools/parity/inventory.py` reads the source, imports nothing from the integration, and writes two files: each websocket command with the panel files, tests and tools that name it, each setting, each stored key, each `config.path` use, each HTTP view, each panel, each browser storage key, each view address and each module that reaches the network. It takes the entities, services, events, settings, menu and commands from `scripts/build_manual_reference.py`, so the list and the manual never disagree. `tests/test_parity_inventory.py` holds its tests. Upstream's manual tables hold the entities, services, events, settings, menu and commands, and no file lists the rest.
