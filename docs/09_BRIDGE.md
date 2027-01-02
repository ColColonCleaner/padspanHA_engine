# 9. The bridge

The bridge is the part of PadSpan HA that runs inside Home Assistant. It is the only part that touches Home Assistant, and it computes no place. Its work on the event loop is short, because all integrations of the home share that loop.

## 9.1 How the bridge runs the engine

### 9.1.1 The start

The integration's setup ends before the engine is ready, so the engine never delays Home Assistant's start. The bridge starts the process ([3.1.1 The start](./03_ENGINE.md#3.1.1%20The%20start)), sends `INIT`, and then sends the facts from Home Assistant and the first batch.

### 9.1.2 The watchdog

- The engine sends a heartbeat every second. The engine has 60s to send the first one, because a cold start loads numpy and checks the database.
- After 5s of silence, the bridge ends the process and starts it again. It waits 1s before the first new start, and it doubles the wait each time after that, up to 60s.
- After 5 failures within 10 minutes it stops, and a repair issue names the last lines of the engine's log.
- Three exit codes mean that a new start cannot help: another engine holds the lock, the engine cannot open the database, or the upgrade from the pre-engine version failed. The bridge then does not start the engine again. The bridge creates a repair issue at once.

### 9.1.3 The stop

The bridge sends `SHUTDOWN` and waits 10s for the end. Then it asks the system to end the process, and after 5s more it forces it. The engine also ends when its input closes, so it never outlives Home Assistant.

### 9.1.4 A short gap is not visible in Home Assistant

While the engine starts again, each entity keeps its last state for up to 30s. A short restart then fires no automation. After that the entities are `unavailable`, and an action answers with a clear message.

### 9.1.5 The log

The engine writes its log to stderr. The bridge passes each line to Home Assistant's logger with its level, so a person finds one log.

## 9.2 The Bluetooth feed

### 9.2.1 The paths

| Path | Home Assistant | What it gives |
|---|---|---|
| The general callback | Each version | Each new address, and each change in an advertisement |
| The callback for one address | From 2026.10 | Each packet of that address from each scanner |
| The list of a scanner | Each version | What the scanner holds, with the time at which it heard it |
| MQTT | Each version, when a person turned the MQTT switch on | The messages of ESPresense and of Tasmota, which the engine reads |

The bridge follows each address that it hears with a callback of its own, and it stops when the engine reports that the address was removed. Before 2026.10, the list of each scanner is the feed. The engine takes the same batches in both cases.

### 9.2.2 What the paths leave out

- **Repeat reports of a passive scanner can be held back** from Home Assistant 2026.4 on. A Shelly is such a scanner. The remedy is a read of its list every 5s. The interval is a configuration key: 0 in a new install, which turns the read off, and 5s in an upgraded home that never chose one. A separate switch keeps the interval at 5s for a home that needs it. Whether the callback for one address carries these reports is not proven on a real passive scanner ([12.4 What is not proven](./12_RELEASE.md#12.4%20What%20is%20not%20proven)).
- **Some packets of Apple devices never reach the callback for one address.** The type of a device can be in such a packet. So the bridge reads each list slowly too, every 30s, only for the type.
- **A scanner keeps a device in its list after the device left.** Tasmota does so with its default settings. So a list does not prove that something is there now, and only the scanner's own time counts.
- **A Tasmota scanner needs three commands in its console:** `TelePeriod 10`, `BLEMaxAge 30` and `BLEAddrFilter 1`. Without the first one it reports every 300s, and without the last one it never reports a device that changes its address. 10s is the shortest period that Tasmota takes ([its commands](https://tasmota.github.io/docs/Commands/)).
- **An iBeacon needs its whole payload.** A scanner that truncates the manufacturer data for the company identifier `0x004C` makes one beacon look like several devices.

### 9.2.3 The batch

The bridge collects for 100ms and sends one batch, even an empty one. It discards the oldest reports of unknown addresses when the pipe is full, and it counts them. The callbacks do nothing but append to a list.

### 9.2.4 The scanners

- The area of a scanner is the area of its device in Home Assistant. When Home Assistant has no device for a scanner, such as for a node of ESPresense, the database holds its room (`scanner.room_id`). In Home Assistant, the scanner of a Shelly is a separate device beside the Shelly itself. When the scanner has no area, the bridge uses the area of the Shelly.
- A scanner with no area gives no room. A phone next to it then gets the room that belongs to the next scanner. The screen then shows a wrong room, and not an empty answer. So the screen names each scanner with no area before anything else.
- The home's own Bluetooth adapter is a scanner like any other, in the room of the machine.

### 9.2.5 Phones and watches

A phone changes its address every few minutes. It identifies itself through a beacon in the Companion app, or somebody gives Home Assistant its key.

- **Home Assistant takes a key only while it hears the phone.** So the bridge listens first, for up to 30s, and it shows what to do, instead of Home Assistant's own message: wake the phone and hold it near a scanner.
- **A key comes in four forms:** 32 hexadecimal digits, the same with colons, base64 that ends with `=`, and each of them with `irk:` in front.
- **A key that somebody adds in Home Assistant itself counts at once.** The bridge follows the entries of Private BLE Device through their events, and it does not poll a list.
- **A watch has its own key,** which is not the key of its phone. A watch with a fixed address needs none.
- **The beacon of the Companion app starts at its weakest transmit power,** so a scanner hears it only from nearby. The bridge reads the power and tells the person which setting to change. The beacon can also be off in two places, in the app and as a disabled entity of Home Assistant, and the two need different steps.
- **Android can stop the app to save its battery.** The phone then goes silent after a time, and the screen names this cause.

## 9.3 What Home Assistant sees

The entities, events and actions are a stable interface. People's automations depend on them, so a name, a unique id, an attribute or a field of an event changes only with a new major version and a note.

### 9.3.1 Entities

- **Only a device with a name gets entities.** A home hears thousands of unnamed ones.
- **The bridge finds an entity by its unique id,** and never by its entity id, because a person can rename that. The unique id holds the `id` of the device in the database.
- **An entity writes its state only when the state or an attribute changed.**
- **An attribute that changes with each solve stays out of the recorder,** such as the signal strength, the age, the confidence and the reason for a room. It stays on the entity, so that a template can read it.
- **The state of a tracker is the room's name exactly as Home Assistant writes the area,** because automations compare the text. `not_home` means that no scanner heard the device for the away time. `unknown` means that it has no room yet.
- **A distance is empty while the scanner does not hear the device.** A frozen number would be wrong.
- **A new kind of entity appears at once** for each device when a person turns it on, without a reload.

A person entity can still show `home` and no room, when it has another tracker such as GPS. Home Assistant prefers that one. The screen shows that next to the person.

### 9.3.2 Events

- An event goes out only for a named or followed device.
- **The key of a device in an event is its `id`.** A device from the pre-engine version keeps its old key there until a person agrees to the new one ([7.10.3 The references to an old key](./07_UPGRADE.md#7.10.3%20The%20references%20to%20an%20old%20key)). The id of a tag and the attribute `padspan_id` follow the same rule.
- **Each event also has `device_id`,** which is Home Assistant's own id of the device. Its editor offers that one, so a new automation needs no key of PadSpan.
- **The first solve after a start fires nothing.** The first room is not a move, and a device that is there did not arrive.
- **The rate limit on events never loses the last move.** The events for two room changes by one device are at least 30s apart. When the limit held a move back, the bridge sends one event at the end. That event names the room where the device is then, and the room that the last event named.

### 9.3.3 Actions

An action that the engine handles has 5s for its answer, and an action that writes reports what it did. An action that writes a whole house runs as a dry run by default. A dry run names each change and makes none.

### 9.3.4 Assist

When somebody asks where a person is, Home Assistant answers with the state of that person, which can come from GPS. So PadSpan has an intent of its own for the room. It matches a name that starts with the spoken one, and it says `probably` when the confidence is low. When several names match, it takes the device that was heard last. The intent answers only after a person added its sentences to Home Assistant.

### 9.3.5 MQTT and tags

- **PadSpan can publish each named device over MQTT.** The topic holds the device's name, and the broker keeps the last message. After a rename, the bridge clears the message of the former topic.
- **PadSpan can report a change of room as the scan of a tag.** Each such tag then enters Home Assistant's list of tags and stays there.
- Both are off until a person turns them on.

### 9.3.6 The name of a guest

The tracker of a lent tag and the event of a stay hold the guest's name, because automations use it. Home Assistant's recorder keeps an event, and `Forget` in PadSpan cannot remove it there. So the attributes with a name stay out of the recorder, and the screen says how long the recorder keeps the event.

## 9.4 Who may do what

- **The bridge decides, for each command and each topic.** A screen also hides a button that a user may not use, but that is only a convenience and not a protection. A wall screen is signed in as somebody, and each person who passes has the rights of that user.
- **A command has one of three rules:** always for an administrator, for an administrator while `Enhanced security` is on, or for each user. A test names each command with its rule, and a command with no rule fails it.
- **`Enhanced security` is on in a new install.** An upgraded home keeps what it had until an administrator chooses.
- **Each user can switch a light and set a scanner's room.** The second one is open on purpose, because a wrong room is the most common fault, and the person in the room sees it.
- **`Administrators only` hides the panels, and not the entities.** The text of the switch says so.

### 9.4.1 What never reaches a browser

A phone's key, the license key, the sign-in data of a vacuum, and the token of an outside service. A phone's key lets its holder follow the phone anywhere. In a report for support, the bridge puts a number in its place, and one phone has the same number in the whole report.

### 9.4.2 An image and a file

- An image of a floorplan goes only to a signed-in user, through a link that expires. The image is never in a folder that Home Assistant serves without a sign-in, such as `www`.
- An uploaded file has a limit on its size, and its type is checked by its content.
- When an archive has a path that leads out of its folder, the bridge refuses the whole archive.

## 9.5 Actions on real things

### 9.5.1 Rules for every action

- **A person's manual change wins.** A light that a person turned off stays off until everybody left the room. A color that a person chose stays until the light is turned on again. When somebody else gives a vacuum an order, the bridge does not control it until that clean ends.
- **The bridge does each action once.** The bridge marks a daily action, such as the morning message, as done before it sends it. A restart then never does it twice.
- **A missing state is not `off`.** `unavailable` and `unknown` never end an alarm, never mean `dry` and never mean `closed`.
- When the bridge changes a value on another device, it stores the old one and restores it at the end. The sync of a WLED light is such a value.
- **What the bridge creates in Home Assistant** is always on one list, so the bridge can delete each one. The parts of a relay are rows of `relay_part`, and the bridge's own list holds everything else. An entry of Private BLE Device is on no list. A person asked for it, and it stays when PadSpan goes.

### 9.5.2 Lights

- The bridge turns a light on only when a person comes in. It turns a light off only when a tracked person left the room, so a person without a tag does not suddenly sit in the dark.
- The vote for a room takes 20s to 40s, which is too slow for a light. So the newest report together with a motion sensor of that room is enough. A sensor alone turns on nothing.
- When the light sensor gives no value, the bridge assumes that it is dark.
- `Room off` never touches a lock, a cover, a thermostat or a plug, and a scene never holds a lock.
- A tag that stays in one place, such as keys, keeps a room lit. So a person can exclude any device from the light rule.
- **A smart bulb behind a wall switch loses its power with the switch,** and it comes back in the wrong color. A light group combines the switch and its bulbs into one light. When the switch is on again, the bridge sets the bulbs again, and the screen names a bulb that did not answer.
- **A smart bulb needs the full output of a dimmer.** So the dimmer goes back to full, and the level that a person set at the wall becomes the brightness of the bulbs.
- **A WLED light can be in the same group as smart bulbs.** The bridge sends it one command for the whole light. When the role of the light says that it keeps its color, the command contains its newest saved state with the brightness of the group. When WLED's sync controls the group, only the WLED light that leads gets a command.
- **A wake-up does not change a light that is already on.**
- **A day curve belongs to the house and not to one group.** Several groups can use the same curve, so a person can change the light of the whole house in one place. [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting), Circadian Lighting, FLARE and LightLayer all keep the curve separate from the lights. The sun's part of the curve comes from Adaptive Lighting.
- **A brightness that a person set and a color that a person set are two separate facts.** Somebody who dims a group at the wall keeps the color of the day, and somebody who sets a color keeps the brightness of the day.
- **The bridge compares a light with its own last command** before it says that somebody changed the light by hand. It counts a difference only beyond the rounding of the light, and not while a fade runs. The sender that Home Assistant names for a change is not a proof by itself, because a light can report a state later with no sender. A light can also report the same color in a different color mode, and nobody changed it. Adaptive Lighting documents both ([its page on manual control](https://adaptive-lighting.nijho.lt/advanced/manual-control/), [issue 1636](https://github.com/basnijholt/adaptive-lighting/issues/1636)).
- **A bulb behind a wall control that is off** can still say `on`. So the bridge sends it nothing, and it ignores the state of the bulb until the wall control is on again.
- **A command to a group goes to each light once.** A Home Assistant group inside a light group, or two entities for the same bulb, would give a light two commands. Each of them would then look like a change by hand. The screen names such a member.
- **The state of a motion sensor is not reliable for some minutes after Home Assistant starts,** because its last change is then the time of the start.

### 9.5.3 Doors and locks

- A single tap on a screen never locks or unlocks a lock. Before an unlock, the screen asks the person to confirm.
- `All shades` never moves a garage door or a gate. A cover with no device class is known by its name or by its link to a door, so the bridge checks both.
- The code of an alarm panel is passed on and never stored. A refusal shows in Home Assistant's own words.

### 9.5.4 Alarms

- **An alarm stays active** until a person resets it, or for 2 days. A sensor that is wet for only a short time still shows a real leak.
- **Rain is not a leak.** Some weather integrations report rain with the device class `moisture`, which a leak sensor has too. The bridge has a list of them, and an administrator can move each sensor in both directions.
- One message goes out when the alarm starts and one when it ends, however often the sensor changes.
- An alarm depends on this integration. The screen says that an automation of Home Assistant on the sensor itself is the safer way.
- An alarm and the unlock of a door never depend on a license.
- **The end of a test of the emergency lights can end a real emergency.** When an automation for an emergency ran after the test started, the end of the test switches nothing off. To check whether it still runs is not enough, because such an automation often ends at once.

### 9.5.5 Messages

- The bridge sends only to a target that somebody picked, or to the one that the screen named for `Auto-detect`. When that target fails, the bridge does not use a different one.
- A link in a message names a thing by its `id`, because the message leaves the home. A Bluetooth address never goes into it.
- When Home Assistant refuses a message with a link, the bridge sends it again without the link.
- An announcement goes only to a speaker that can resume the music afterwards, or to a speaker that is silent.
- **Home Assistant's recorder keeps the words of each message** as long as its events, which is 10 days by default. PadSpan cannot prevent that, and the screen says so.
- Each user has a limit, because each person at a wall screen can send.

### 9.5.6 Vacuums

The bridge has one driver for each manufacturer. All drivers have the same interface, which follows Valetudo, the open software for robot vacuums. A driver translates the manufacturer's data into Valetudo's words:

- the status, with one of the values `error`, `docked`, `idle`, `returning`, `cleaning`, `paused`, `manual_control` and `moving`, and a flag such as `segment`, `zone`, `target` or `mapping`
- the map in cm, with its origin at the top left corner and y down, with its layers, its segments and the things on it
- the names of the capabilities, such as `GoToLocationCapability` or `MapSegmentationCapability`

The driver of a vacuum with Valetudo passes all of this on as it comes. The engine decides where a run goes, when a pause comes and what a map means, and the driver acts. A command names a capability, and a screen shows a control only when the vacuum has that capability. The bridge stores the user name and the password of a vacuum, and its orders after an error. It gets the address from the engine. It stores nothing else about it.

- **The map can change.** A vacuum can lose its map and create a new one with a different rotation. Before each use, the engine checks that the map is still the one that was lined up. The engine never lines up a map that the vacuum did not save.
- **A segment can become a different area and keep its id.** The engine compares each new map with the one before and then retires the old segment. When a clean names a retired segment, the engine refuses the whole clean, and never only a part. Home Assistant silently leaves such a room out.
- **An order that the vacuum accepted does not prove a start.** After a minute, the bridge checks whether the vacuum cleans.
- **A vacuum that the bridge paused never stays paused:** the bridge lets it continue before an unload, before Home Assistant stops, and when the battery is low. Each order to pause has an end time, and at that time the bridge lets the vacuum continue by itself, even when the engine does not answer. After a restart, the engine says which pause was its own.
- **A run starts on the charging dock with 40% or more,** and it ends below 20%.
- **A place from a manufacturer's cloud is old when it arrives.** An arrival counts only with a new sample.
- **Some vacuums clean a small square at each stop, and some speak aloud at volume 0.** The screen says that before the first run, and a person must accept it.
- **An entity that is disabled stays disabled.** The rooms of some vacuums need a camera with map data that is off by default. The screen names it, and a person turns it on.
- **A vacuum takes a limited number of zones in one order:** four, and five for a Roborock. Home Assistant's integration for Shark takes a room's name only in title case.
- **A vacuum that stopped with an error goes home at most twice** on the bridge's order. After that it needs help from a person, and the screen reports that.
- **After a vacuum's first pause, the engine checks whether the same clean continues.** Some vacuums start a new one. The engine then disables the Beacon program of that vacuum.

### 9.5.7 Music

- **Some players cannot be turned off.** The bridge then uses the first of these actions that the player supports: pause, stop, mute.
- **Some players change their volume only in steps and accept no level,** and the `On` of some rooms can start a TV. So the screen offers only what a player can do.
- **A volume limit applies to every control that sets the volume,** because the bridge applies the limit, and not a single control.
- **Home Assistant does not know the room of a zone in a whole-house system.** The engine guesses it from the area and the name during each read, until a person chooses a room or chooses none. So no later guess brings back a player that a person took out of a room. When Home Assistant does not show a player at the moment, its link stays, because the player can load later.

### 9.5.8 Rain

Three facts decide whether it rains: a rain sensor, the weather entity and a warning.

- **Dew and frost make a sensor wet on a clear morning.** So a sensor with the states on and off does not count while the weather entity says `sunny`, `clear-night` or `partlycloudy`. A sensor with a rate or an amount always counts, because the water that it measured fell as rain.
- **A sensor can go silent while it is wet, or stay wet.** It no longer counts when nothing came from its device for 3 hours, or when it says wet for more than 3 hours against the weather entity.
- **A sensor cannot prove heavy rain.** That needs a warning or the state `pouring`.
- A gap of up to 2 minutes changes nothing on the screen.

### 9.5.9 The vacation mode

- **It learns from the days before the trip.** When a person turns it on again within 3 weeks, it uses the same routine again. Otherwise it would learn from an empty house.
- **It needs a history of the lights.** The screen says so at the moment when a person turns it on, and not after they left.
- Exact times look like a timer, so each time moves a little.
- When somebody turns it off, a message says who did it, when and from where.
- A restore of a backup leaves it as it is.

### 9.5.10 A cover or a lock from relays

The relay that opens and the relay that closes must be different, and the form checks that. When a cover has no sensor, nothing measures its position. The bridge computes the position from its orders, and the screen marks it as an estimate.

## 9.6 The network

- The bridge makes each call to the outside, and the engine makes none. The list of calls is in the documents for the user, with what each one sends and how to turn it off.
- A daily check starts at a random time after the start, so that all homes do not ask at the same moment.
- The report on use is off until an administrator has seen its content and turns it on. Before each send, the bridge checks each value. When one looks like an address, a key or an entity id, it sends nothing.
- The engine holds the rules and the sessions for the reading of floorplans by an AI. The bridge makes each call to the AI Task that a person chose, and it counts the cost as an estimate.
- No read by an AI starts by itself, for two reasons. A read costs money. A floorplan also shows everything that is printed on it, such as a name or an address. A result never changes the calibration or a floor component.

### 9.6.1 A read by an AI

- **It needs Home Assistant 2025.8,** and PadSpan HA runs from 2024.8. So the feature has a check of its own.
- **A small read without a floorplan comes first.** A person then finds out about an account with no credit before they measure their floorplan.
- **An AI Task can hide which model it uses,** so the bridge takes a model only by its full name. Home Assistant does not pass on what a read used, so each cost is an estimate, and the screen marks it as an estimate.
- An image reaches the AI Task through Home Assistant's media folder. The bridge removes it when the call ends, and it says so when that folder is read only.
- **Rooms are matched by their place on the floorplan,** and never by the names printed on it.
- Two reads of one floorplan show where the AI is not sure. Only what both found is selected in advance, and a third read can decide ([3.9.8 The sessions of an AI](./03_ENGINE.md#3.9.8%20The%20sessions%20of%20an%20AI)).
- A photo of a person needs that person's consent first.
- What a read found before it failed or ran out of time is kept.

## 9.7 The config flow and the repairs

- **The config flow imports as little as it can.** An import error in any module of the integration shows as `Config flow could not be loaded`, with no cause.
- **There is only one config entry.** It never repeats a choice that is in the database.
- **A repair issue** exists for: an engine that does not stay up, a database that failed its check, an upgrade that stopped, a write that failed, a disk with little space, a network share, and files of two versions. Each one names the cause and the next step, and it goes away by itself when the cause does.

## 9.8 Two versions at the same time

An install puts new files on the disk while the old code runs, and a browser can hold an old client. The bridge serves the topic `build` even with no engine. It holds three numbers: the version on the disk, the version that runs, and the client's build.

| The difference | What the screen says |
|---|---|
| The disk is newer than what runs | Restart Home Assistant |
| The bridge is newer than the client | Reload this page. A wall screen does it by itself when nobody touched it for two minutes |
| The bridge and the engine speak two contract versions | The files are not all from the same version. Install it again |

Two copies of the integration in `custom_components` also cause this, and the message names that case.

## 9.9 Next to Bermuda

Bermuda reads the same scanners at the same time, and both work. The bridge never writes to Bermuda's devices and entities, and a test checks that. Its devices can appear in PadSpan a second time, so a switch hides them.

## 9.10 The license

The bridge holds the key and asks the developer's server once a day. The engine gets only the list of open features.

- **The end of a license deletes nothing.** What a person set up stays, and it comes back whole with a new key. A key works for 14 days after its date.
- **A missing answer from the server is not a refusal.** A home with no internet keeps its features. Only an answer that names a refund or a block ends them.
- **A right that this version does not know opens nothing.** A key with a newer add-on asks for a newer version, and it never counts as the full license.
- **A trial keeps an add-on key aside and puts it back at its end.** When a person enters another key during the trial, the bridge asks before it drops the one that it kept.
- **A former name of a right stays valid.** `Forensics` was sold separately before, and it opens all of `Presence insights`.
- The trial needs the report on use. The screen says before the start that nobody can turn the report off until the trial ends.
- A closed feature shows what a person needs to open it. An offer goes only to an administrator, and never to a wall screen.

## 9.11 What the bridge stores

What a person set up is in the database of the engine ([4.4.10 Home Assistant entities](./04_DATABASE.md#4.4.10%20Home%20Assistant%20entities)). The bridge keeps three kinds of data in its own stores: secrets, counts of its own work, and the state of actions that are not finished. The bridge runs these actions, and they must continue while the engine restarts.

| What | Why it must outlive a restart | In a backup of PadSpan |
|---|---|---|
| The license with its state, and the sign-up as a tester with the details that the person gave | It opens the features | Yes. The better license stays after a restore |
| The keys that the server refused, 8 at most, each as a hash | No backup brings a refused key back | No |
| A random id for the license server, when Home Assistant has no id of its own | The server counts the homes of a license | No |
| The time of the last check for a new version, and the offers that PadSpan's server switched off | A restart repeats no check and shows no old offer | No |
| The user name and the password of a vacuum, and the keys of a cloud service | They are secrets, and the engine never gets one | No |
| Whether the report on use is on, with its counters, such as how long the setup took | Only the bridge sends it | No |
| Each share of a piece of furniture: its id, its owner token, and the piece itself while it waits for the server | The token is a secret, and a person can take a share back after a factory reset too | No |
| Who may do what: `Enhanced security` and `Administrators only` | The bridge checks each command, even while the engine starts | Yes |
| Each active alarm: its sensor, its kind, its start, and which of its messages went out | No alarm gets lost, and no message is sent twice | No |
| Each announcement that waits, and how the last one of each sender ended | A message can wait for hours | No, because it holds the words of a person |
| When the rain sensor got wet | A sensor that stays wet for hours does not count as rain, even after a restart | No |
| The last day of the morning message | No day gets the morning message twice | No |
| A test of the emergency lights that runs, with the lights that were on before | Its end leaves these lights on | No |
| The brightness and the color that a light group and its members have now, with the last wake-up and the last bedtime | A restart never repeats a wake-up | No |
| The last command to each WLED light, with its result, and a change to its sync that the light did not get yet | The light has the correct state after a power cut, and no light keeps the sync of a group that is gone | No |
| The backups of the configuration and the presets of each WLED light, as files. The 20 newest stay | A person can restore a light after a wrong change | No |
| The clean of a vacuum that runs, with its rooms | The screen shows how far the clean is, even after a restart | No |
| How often the bridge sent a vacuum home after an error, and when | It sends at most two such orders | No |
| The vacation mode: whether it runs, since when and by whom, when and how it last ended, the routine that it learned, the earlier vacations, and what it switched | The routine never learns from an empty house | No. A restore leaves it as it is |
| The reads of an AI in each month, with the estimate of their cost, and why line-ups stopped | One notification for each month | No |
| A notice of the bridge itself that it sent or that a person dismissed, such as the one about copies of a file. The client's notices are in the engine's database | A person gets it only once, even while the engine does not run | No |
| What the bridge created in Home Assistant for itself, without the parts of a relay | It can delete each part | Yes |

**The bridge stores no copy of a measurement that Home Assistant has.** For example, the standby power of the house comes from Home Assistant's long-term statistics. They hold the average, the lowest and the highest power for each hour, and Home Assistant never deletes them by itself. The bridge reads the hours in which nobody was home.

When an entity gets a new id, the bridge updates its own stores by itself, because Home Assistant tells the bridge first.
