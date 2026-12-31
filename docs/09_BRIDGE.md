# 9. The bridge

The bridge is the part of PadSpan HA that runs inside Home Assistant. It is the only part that touches Home Assistant, and it computes no place. Its work on the event loop is short, because each integration of the home shares that loop.

## 9.1 The care of the engine

### 9.1.1 The start

The setup of the integration ends before the engine is ready, so the engine never holds Home Assistant's start. The bridge starts the process ([3.1.1 The start](./03_ENGINE.md#3.1.1%20The%20start)), sends `INIT`, and then sends the facts from Home Assistant and the first batch.

### 9.1.2 The watchdog

- The engine sends a heartbeat each second. The first one has 60s, because a cold start loads numpy and checks the database.
- After 5s of silence, the bridge ends the process and starts it again. It waits 1s before the first new start, and each further time doubles the wait, up to 60s.
- After 5 failures in 10 minutes it stops, and a repair issue names the last lines of the engine's log.
- An exit code that says that a new start cannot help is no reason for one: another engine holds the lock, or the database cannot be opened. The bridge creates a repair issue at once.

### 9.1.3 The stop

The bridge sends `SHUTDOWN` and waits 10s for the end. Then it asks the system to end the process, and after 5s more it forces it. The engine also ends when its input closes, so it never outlives Home Assistant.

### 9.1.4 A short gap shows nothing

While the engine starts again, each entity keeps its last state for up to 30s. A short restart then fires no automation. After that the entities are `unavailable`, and an action answers with a clear message.

### 9.1.5 The log

The engine writes its log to stderr. The bridge passes each line to Home Assistant's logger with its level, so a person finds one log.

## 9.2 The Bluetooth feed

### 9.2.1 The paths

| Path | Home Assistant | What it gives |
|---|---|---|
| The general callback | Each version | Each new address, and each change of an advertisement |
| The callback for one address | From 2026.10 | Each packet of that address from each receiver |
| The list of a receiver | Each version | What the receiver holds, with the time at which it heard it |
| MQTT | Each version, with the switch of a person | The messages of ESPresense and of Tasmota, which the engine reads |

The bridge follows each address that it hears with a callback of its own, and it stops when the engine says that the address is gone. Before 2026.10, the list of each receiver is the feed. The engine takes the same batches in both cases.

### 9.2.2 What the paths leave out

- **Repeat reports of a passive receiver can be held back** since Home Assistant 2026.4. A Shelly is such a receiver. The remedy is a read of its list each 5s. The interval is a setting: 0 in a new install, which turns the read off, and 5s in an upgraded home that never chose one. A second switch holds it at 5s for a home that needs it. Whether the callback for one address carries these reports is not proven on a real passive receiver ([12.4 What is not proven](./12_RELEASE.md#12.4%20What%20is%20not%20proven)).
- **Some packets of Apple devices never reach the callback for one address.** The type of a device can be in such a packet. So the bridge reads each list slowly too, each 30s, for the type alone.
- **A receiver keeps a device in its list after the device left.** Tasmota does so with its default settings. So a list is no proof that something is there now, and only the receiver's own time counts.
- **A Tasmota receiver needs three commands in its console:** `TelePeriod 10`, `BLEMaxAge 30` and `BLEAddrFilter 1`. Without the first one it reports each 300s, and without the last one it never reports a device that changes its address. 10s is the shortest period that Tasmota takes ([its commands](https://tasmota.github.io/docs/Commands/)).
- **An iBeacon needs its whole payload.** A receiver that cuts the data of the maker with the number `0x004C` makes one beacon look like several devices.

### 9.2.3 The batch

The bridge collects for 100ms and sends one batch, also an empty one. It drops the oldest reports of unknown addresses when the pipe is full, and it counts them. The callbacks do nothing but append to a list.

### 9.2.4 The receivers

- The area of a receiver is the area of its device in Home Assistant. The scanner of a Shelly is a device of its own there, apart from the Shelly. Without an area, it takes the Shelly's.
- A receiver with no area gives no room. A phone beside it then lands in the room of the next receiver, which is wrong and not empty. So the screen names each receiver with no area before anything else.
- The home's own Bluetooth adapter is a receiver like each other one, in the room of the machine.

### 9.2.5 Phones and watches

A phone changes its address each few minutes. It says who it is by a beacon of the Companion app, or somebody gives Home Assistant its key.

- **Home Assistant takes a key only while it hears the phone.** So the bridge listens first, for up to 30s, and it says what to do in place of Home Assistant's own message: wake the phone and hold it near a receiver.
- **A key comes in four forms:** 32 hexadecimal digits, the same with colons, base64 that ends with `=`, and each of them with `irk:` in front.
- **A key that somebody adds in Home Assistant itself counts at once.** The bridge follows the entries of Private BLE Device by their events, and it asks no list on a timer.
- **A watch has a key of its own,** apart from the key of its phone. A watch with a fixed address needs none.
- **The beacon of the Companion app starts on its weakest level,** so a receiver hears it only from nearby. The bridge reads the level and names the change. The beacon can also be off in two places, in the app and as a disabled entity of Home Assistant, and the two need different steps.
- **Android can stop the app to save its battery.** The phone then goes silent after a time, and the screen names this cause.

## 9.3 What Home Assistant sees

The entities, events and actions are a promise. Automations of people hang on them, so a name, a unique id, an attribute or a field of an event changes only with a new major version and a note.

### 9.3.1 Entities

- **Only a device with a name gets entities.** A home hears thousands of unnamed ones.
- **The bridge finds an entity by its unique id,** and never by its entity id, because a person can rename that. The unique id holds the `id` of the device in the database.
- **An entity writes its state only when the state or an attribute changed.**
- **An attribute that changes with each solve stays out of the recorder,** such as the level, the age, the confidence and the reason of a room. It stays on the entity for a template.
- **The state of a tracker is the room's name exactly as Home Assistant writes the area,** because automations compare the text. `not_home` means unheard for the away time. `unknown` means that it has no room yet. These are three different answers.
- **A distance is empty while the receiver does not hear the device.** A frozen number would be wrong.
- **A new kind of entity appears at once** for each device when a person turns it on, with no reload.

A person entity can still show `home` and no room, when it has another tracker such as GPS. Home Assistant prefers that one. The screen says so beside the person.

### 9.3.2 Events

- An event goes out for a named or followed device alone.
- **The key of a device in an event is its `id`.** A device from the pre-engine version keeps its old key there until a person agreed to the new one ([7.10.3 The references to an old key](./07_UPGRADE.md#7.10.3%20The%20references%20to%20an%20old%20key)). The id of a tag and the attribute `padspan_id` follow the same rule.
- **Each event also has `device_id`,** which is Home Assistant's own id of the device. Its editor offers that one, so a new automation needs no key of PadSpan.
- **The first solve after a start fires nothing.** The first room is no move, and a device that is there did not arrive.
- **A limit never loses the last move.** Two changes of room of one device have at least 30s between their events. When a move was held back, one event at the end names the room where the device is then, and the room that the last event named.

### 9.3.3 Actions

An action of the engine has 5s for its answer, and an action that writes says what it did. An act that writes a whole house has a dry run as its default, which names each change and makes none.

### 9.3.4 Assist

Home Assistant answers a question for a person with the state of the person, which can come from GPS. So PadSpan has an intent of its own for the room. It matches a name that starts with the spoken one, and it says `probably` when the confidence is low. Where several names match, it takes the device that was heard last. The intent answers only after a person added its sentences to Home Assistant.

### 9.3.5 MQTT and tags

- **PadSpan can publish each named device over MQTT.** The topic holds the device's name, and the broker keeps the last message. After a rename, the bridge clears the message of the former topic.
- **PadSpan can report a change of room as the scan of a tag.** Each such tag then enters Home Assistant's list of tags and stays there.
- Both are off until a person turns them on.

### 9.3.6 The name of a guest

The tracker of a lent tag and the event of a stay hold the guest's name, because automations use it. Home Assistant's recorder keeps an event, and `Forget` in PadSpan cannot remove it there. So the attributes with a name stay out of the recorder, and the screen says how long the recorder keeps the event.

## 9.4 Who may do what

- **The bridge decides, for each command and each topic.** The screen hides a button as a help, and that protects nothing. A wall screen is signed in as somebody, and each person who passes has the rights of that user.
- **A command has one of three rules:** always for an administrator, for an administrator while `Enhanced security` is on, or for each user. A test names each command with its rule, and a command with no rule fails it.
- **`Enhanced security` is on in a new install.** An upgraded home keeps what it had until an administrator chooses.
- **Each user can switch a light and set a receiver's room.** The second one is open on purpose, because a wrong room is the most common fault, and the person in the room sees it.
- **`Administrators only` hides the panels, and not the entities.** The text of the switch says so.

### 9.4.1 What never reaches a browser

A phone's key, the license key, the sign-in data of a robovac, and the token of an outside service. A phone's key lets its holder follow the phone anywhere. In a report for support, the bridge puts a number in its place, and one phone has the same number in the whole report.

### 9.4.2 An image and a file

- An image of a floorplan goes only to a signed-in user, by a link that ends. It never lies in a folder that Home Assistant serves with no sign-in, such as `www`.
- An uploaded file has a limit on its size, and its type is checked by its content.
- An archive with a path that leaves its folder is refused whole.

## 9.5 Acts on real things

### 9.5.1 For each act

- **A person's hand wins.** A light that a person turned off stays off until each person left the room. A color that a person chose stays until the light is turned on again. A robovac that somebody else commanded is left alone for that clean.
- **One act, one time.** A thing that happens each day, such as the morning message, is marked as done before it goes out. A restart then never does it two times.
- **No state is no `off`.** `unavailable` and `unknown` never end an alarm, never mean `dry` and never mean `closed`.
- **A setting that the bridge takes over on another device** is kept with its old value, and the bridge gives it back at the end. The sync of a WLED light is such a setting.
- **What the bridge creates in Home Assistant** is on a list: a script, a helper, an entry of Private BLE Device. With the list, the bridge can delete each one.

### 9.5.2 Lights

- A light goes on only when a person comes in. It goes off only in a room in which a tracked person was, so nobody without a tag sits in the dark.
- The vote for a room takes 20s to 40s, which is too slow for a light. So the newest report together with a motion sensor of that room is enough. A sensor alone turns on nothing.
- A sensor for light that cannot be read counts as dark.
- `Room off` never touches a lock, a cover, a thermostat or a plug, and a scene never holds a lock.
- A tag that stays at one place, such as keys, keeps a room lit. So a person can leave each device out.
- **A smart bulb behind a wall switch goes dark with the switch** and comes back in the wrong color. A light group makes the switch and its bulbs one light. It sets the bulbs again when the switch is on again, and it names a bulb that did not answer.
- **A smart bulb needs the whole wave of a dimmer.** So the dimmer goes back to full, and the level that a person set at the wall becomes the brightness of the bulbs.
- **A wake-up leaves a light alone that is on already.**
- **A curve of the day belongs to the house and not to one group.** Several groups use one curve, so a person changes the light of the whole house at one place. [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting), Circadian Lighting, FLARE and LightLayer all keep the curve apart from the lights. The sun's part of the curve comes from Adaptive Lighting.
- **The brightness and the color by hand are two facts.** Somebody who dims a group at the wall keeps the color of the day, and somebody who sets a color keeps the brightness of the day.
- **The bridge compares a light with its own last command** before it says that somebody changed the light by hand. It counts a difference only beyond the rounding of the light, and not while a fade runs. The sender that Home Assistant names for a change is no proof alone, because a light can report a state later with no sender. A light can also report the same color in another color mode, and nobody changed it. Adaptive Lighting documents both ([its page on manual control](https://adaptive-lighting.nijho.lt/advanced/manual-control/), [issue 1636](https://github.com/basnijholt/adaptive-lighting/issues/1636)).
- **A bulb behind a wall control that is off** can still say `on`. So the bridge sends it nothing and believes nothing of it until the wall control is on again.
- **A command to a group goes to each light one time.** A group of Home Assistant inside a light group, or the same bulb as two entities, gives a light two commands, and then each one looks like a change by hand. The screen names such a member.
- **A motion sensor says nothing true for some minutes after a start of Home Assistant,** because its last change is then the time of the start.

### 9.5.3 Doors and locks

- A tap never turns a lock, and an unlock asks first.
- `All shades` never moves a garage door or a gate. A cover with no device class is known by its name or by its link to a door, so the bridge checks both.
- The code of an alarm panel is passed on and never stored. A refusal shows in Home Assistant's own words.

### 9.5.4 Alarms

- **An alarm holds** until a person resets it, or for 2 days. A short burst of wet is a real leak.
- **Rain is no leak.** Some weather integrations report rain with the device class `moisture`, which a leak sensor has too. The bridge has a list of them, and an administrator can move each sensor in both directions.
- One message goes out when the alarm starts and one when it ends, however often the sensor changes.
- An alarm depends on this integration. The screen says that an automation of Home Assistant on the sensor itself is the safer way.
- An alarm and the unlock of a door never depend on a license.
- **The end of a test of the emergency lights can end a real emergency.** When an automation for an emergency ran since the test started, the end of the test switches nothing off. A look at whether it still runs is not enough, because such an automation often ends at once.

### 9.5.5 Messages

- The bridge sends only to a target that somebody picked, or to the one that the screen named for `Auto-detect`. It never takes another one when that one fails.
- A link in a message names a thing by its `id`, because the message leaves the home. A Bluetooth address never goes into it.
- When Home Assistant refuses a message with a link, the bridge sends it again without the link.
- An announcement goes only to a speaker that can give the music back, or to one that is silent.
- **Home Assistant's recorder keeps the words of each message** as long as its events, which is 10 days by default. PadSpan cannot prevent that, and the screen says so.
- Each user has a limit, because each person at a wall screen can send.

### 9.5.6 Robovacs

The bridge has one driver for each maker. A driver has the form that Valetudo, the open software for robovacs, gives each maker, and it turns its maker's own words into Valetudo's:

- the status, with one of the values `error`, `docked`, `idle`, `returning`, `cleaning`, `paused`, `manual_control` and `moving`, and a flag such as `segment`, `zone`, `target` or `mapping`
- the map in cm, with its origin at the top left corner and y down, with its layers, its segments and the things on it
- the names of the capabilities, such as `GoToLocationCapability` or `MapSegmentationCapability`

The driver of a robovac with Valetudo passes all of this on as it comes. The engine decides where a run goes, when a pause comes and what a map means, and the driver acts. A command names a capability, and a screen shows a control only where the robovac has its capability. The bridge stores the user and the password of a robovac, and its orders after an error. It gets the address from the engine. It stores nothing else about it.

- **The map can change.** A robovac can lose its map and make a new one that lies turned. Before each use the engine checks that the map is still the one that was lined up. A map that the robovac did not save is never lined up.
- **A segment is its number, its name and its size.** When one of them says that it is another area now, the whole clean is refused, and never a part of it. Home Assistant leaves such a room out with no word.
- **An order that the robovac took is no start.** The bridge looks after a minute whether it cleans.
- **A robovac that the bridge paused never stays paused:** the bridge lets it go on before an unload, before Home Assistant stops, and at a low battery. Each order to pause has an end time, and at that time the bridge lets the robovac go on by itself, also when the engine does not answer. After a restart, the engine says which pause was its own.
- **A run starts on the charging dock with 40% or more,** and it ends below 20%.
- **A place through a maker's cloud is old when it arrives.** An arrival counts only with a new sample.
- **Some robovacs clean a small square at each stop, and some speak aloud at the volume 0.** A person learns that before the first run, and says yes to it.
- **An entity that is disabled stays disabled.** The rooms of some robovacs need a camera with map data that is off by default. The screen names it, and a person turns it on.
- **A robovac takes a limited number of zones in one order:** four, and five for a Roborock. Home Assistant's integration for Shark takes a room's name only in title case.
- **A robovac that stopped with an error goes home at most two times** by the bridge's order. After that it needs a hand, and the screen says so.
- **After its first pause, the bridge looks whether the same clean goes on.** Some robovacs start a new one. The bridge then ends such pauses for that home.

### 9.5.7 Music

- **Some players cannot be turned off.** The bridge then takes the first act that the player has: pause, stop, mute.
- **Some players step their volume and take no level,** and the `On` of some rooms can start a TV. So the screen offers only what a player can do.
- **A limit of the volume holds at each place that sets it,** because the bridge applies it, and not one control.
- **Home Assistant does not know the room of a zone in a whole-house system.** The bridge guesses one time, from the area and the name. A second guess would bring back a player that a person took off. A link to a player that Home Assistant does not show now stays, because it may load later.

### 9.5.8 Rain

Three facts decide whether it rains: a rain sensor, the weather entity and a warning.

- **Dew and frost make a sensor wet on a clear morning.** So a sensor with the states on and off does not count while the weather entity says `sunny`, `clear-night` or `partlycloudy`. A sensor with a rate or an amount always counts, because what it caught fell.
- **A sensor can go silent while it is wet, or stay wet.** It counts no more when nothing came from its device for 3 hours, or when it says wet for more than 3 hours against the weather entity.
- **A sensor alone proves no heavy rain.** That needs a warning or the state `pouring`.
- A gap of up to 2 minutes changes nothing on the screen.

### 9.5.9 The vacation mode

- **It learns from the days before the trip.** When a person turns it on again within 3 weeks, it goes on with that routine. Otherwise it would learn from an empty house.
- **It needs a history of the lights.** The screen says so at the moment when a person turns it on, and not after they left.
- Exact times look like a timer, so each time moves a little.
- When somebody turns it off, a message says who did it, when and from where.
- A restore of a backup leaves it as it is.

### 9.5.10 A cover or a lock from relays

The relay to open and the relay to close must be two different ones, and the form checks it. A cover with no sensor has no real position. The bridge computes one from its orders, and the screen calls it an estimate.

## 9.6 The network

- The bridge makes each call to the outside, and the engine makes none. The list of calls is in the documents for the user, with what each one sends and how to turn it off.
- A daily check starts at a random time after the start, so not each home asks at one moment.
- The report on use is off until an administrator turns it on and saw its content. Before each send, the bridge checks each value. When one looks like an address, a key or an entity id, it sends nothing.
- The engine holds the rules and the sessions of the reading of floorplans by an AI. The bridge makes each call to the AI Task that a person chose, and it counts the cost as an estimate.
- No read by an AI starts by itself, because it costs money, and a floorplan carries what is printed on it. A result never changes the calibration or a building element.

### 9.6.1 A read by an AI

- **It needs Home Assistant 2025.8,** and PadSpan HA runs from 2024.8. So the feature has a check of its own.
- **A small read with no plan comes first.** An account with no credit then shows before a person measured their plan.
- **An AI Task can hide which model it uses,** so the bridge takes a model only by its full name. Home Assistant does not pass on what a read used, so each cost is an estimate and says so.
- An image reaches the AI Task through Home Assistant's media folder. The bridge removes it when the call ends, and it says so when that folder is read only.
- **Rooms are matched by their place on the plan,** and never by the names printed on it.
- Two reads of one plan show where the AI is not sure. Only what both found is chosen in advance, and a third read can decide.
- A photo of a person needs the yes of that person first.
- What a read found before it failed or ran out of time is kept.

## 9.7 The config flow and the repairs

- **The config flow imports as little as it can.** An import error in any module of the integration shows as `Config flow could not be loaded`, with no cause.
- **There is one entry.** It holds no setting that the database holds.
- **A repair issue** exists for: an engine that does not stay up, a database that failed its check, an upgrade that stopped, a write that did not arrive, a disk with little space, a network share, and files of two versions. Each one names the cause and the next step, and it goes away by itself when the cause does.

## 9.8 Two versions at one time

An install puts new files on the disk while the old code runs, and a browser can hold an old client. The bridge serves the topic `build` also with no engine. It holds three numbers: the version on the disk, the version that runs, and the client's build.

| The difference | What the screen says |
|---|---|
| The disk is newer than what runs | Restart Home Assistant |
| The bridge is newer than the client | Reload this page. A wall screen does it by itself when nobody touched it for two minutes |
| The bridge and the engine speak two contract versions | The files are not from one version. Install it again |

Two copies of the integration in `custom_components` also cause this, and the message names that case.

## 9.9 Next to Bermuda

Bermuda reads the same receivers at the same time, and both work. The bridge never writes to Bermuda's devices and entities, and a test holds that. Its devices can show up a second time, so a switch leaves them out.

## 9.10 The license

The bridge holds the key and asks the developer's server one time each day. The engine gets the list of the open features alone.

- **The end of a license deletes nothing.** What a person set up stays, and it comes back whole with a new key. A key works for 14 days after its date.
- **No answer is no refusal.** A home with no internet keeps its features. Only an answer that names a refund or a block ends them.
- **A right that this version does not know opens nothing.** A key with a newer add-on asks for a newer version, and it never counts as the full license.
- **A trial keeps an add-on key aside and puts it back at its end.** When a person enters another key in the trial, the bridge asks before it drops the one that it kept.
- **A former name of a right stays valid.** `Forensics` was sold alone before, and it opens all of `Presence insights`.
- The trial needs the report on use. The screen says before the start that nobody can turn the report off until the trial ends.
- A feature that is closed names what opens it. An offer goes to an administrator alone, and never to a wall screen.

## 9.11 What the bridge stores

What a person set up is in the database of the engine ([4.4.3 Home Assistant's entities](./04_DATABASE.md#4.4.3%20Home%20Assistant's%20entities)). The bridge keeps three kinds of data in stores of its own: a secret, a count of its own work, and the state of an act that runs. An act must go on while the engine restarts, so its state is where the act is.

| What | Why it must outlive a restart | In a backup of PadSpan |
|---|---|---|
| The license with its state, and the sign-up as a tester | It opens the features | Yes. The better license stays at a restore |
| The user and the password of a robovac, and the keys of a cloud service | They are secrets, and the engine never gets one | No |
| Whether the report on use is on, with its counters | The bridge alone sends it | No |
| Each share of a piece of furniture: its id, its owner token, and the piece itself while it waits for the server | The token is a secret, and a person can take a share back after a factory reset too | No |
| Who may do what: `Enhanced security` and `Administrators only` | The bridge checks each command, also while the engine starts | Yes |
| Each alarm that holds: its sensor, its kind, its start, and which of its messages went out | No alarm gets lost, and no message comes two times | No |
| Each spoken message that waits, and how the last one of each sender ended | A message can wait for hours | No, because it holds the words of a person |
| The last day of the morning message | No day comes two times | No |
| A test of the emergency lights that runs, with the lights that were on before | Its end leaves these lights on | No |
| The brightness and the color that a light group and its members have now, with the last wake-up and the last bedtime | A restart never repeats a wake-up | No |
| The last command to each WLED light, with its result | The light is right after a power cut | No |
| How often the bridge sent a robovac home after an error, and when | It never sends a third order | No |
| The vacation mode: whether it runs, since when and by whom, the routine that it learned, the earlier vacations, and what it switched | The routine never learns from an empty house | No. A restore leaves it as it is |
| The power of the house while everyone was out, for 14 days | The standby power comes from it | No |
| The reads of an AI in each month, with the estimate of their cost | One notification for each month | No |
| A notice that went out or that a person closed, such as the one about copies of a file | It comes one time | No |
| What the bridge created in Home Assistant for itself | It can delete each part | Yes |

A store that names an entity follows its new id by itself, because the bridge hears of it first.
