# 10. The client

The client is every screen of PadSpan HA. It takes a stream of changes and changes only what changed. It is written in TypeScript and Svelte 5, and it computes no place: the engine places, and the client draws.

## 10.1 The form

### 10.1.1 One element

The build gives one custom element, `padspan-app`. Home Assistant sets four properties on a panel: `hass`, `narrow`, `route` and `panel`. The object `hass` is new at each change of any entity of the home. So the client never hands it on. A small adapter takes what the client needs: the connection, the call of an action, the user, the language, the themes, and the state of the entities that an open screen names. A new `hass` with no change in these draws nothing.

### 10.1.2 Logic apart from drawing

The logic is in plain TypeScript modules: the streams, the stores, the geometry, the formats and the routes. They import nothing of Svelte. A component binds them to the page and holds no rule of its own. So a test runs the logic with no page, and another framework could draw it.

### 10.1.3 The build

An install runs no build, so git holds the built files in `custom_components/padspan_ha/www/app/`. The build gives the same bytes each time: a fixed version of Node, a lock file, and no time in a file. A check builds it again and compares.

- **The name of each file holds a hash of its content.** A browser keeps files for a long time, and an old file looks like code that does not work, and not like an old file. A stamp from the time of a file fails for a copy that keeps the time.
- **Each module loads under one address.** A module that a page loads under two runs two times, with two states.

The oldest browsers are those of Svelte 5: Chrome 96, Firefox 95 and Safari 15.2.

## 10.2 Data

### 10.2.1 A store for each topic

A store holds the entities of one topic under their ids ([2.5 Streams](./02_CONTRACT.md#2.5%20Streams)). A component reads the fields that it shows, so one changed field changes one text or one attribute. Changes that arrive together are applied in one step before the next frame of the screen.

### 10.2.2 No screen polls

A screen that asked for the whole live state each 5s moved about 2.2MB for each question in a busy home. So live data comes only by a stream, and a command runs only when a person asks. An open screen gets no data that it does not draw.

### 10.2.3 A page that nobody sees

A hidden page ends its streams. The stores stay, so a page that comes back shows its last state at once, and then the new snapshot.

### 10.2.4 Age and time

A record holds the time at which a device was last heard. The client counts the age up each second in one form on each screen. A reading that is over an hour old shows a dash and never its old number.

### 10.2.5 An edit

- **A change is saved at once.** People set an alert, forgot the button `Save` and waited for the message.
- **A command sends one change, and never a whole list.** Two screens that each send a whole list overwrite each other.
- **Nothing redraws under a finger.** While a person drags or types, a change from the stream waits for that one control.
- **A slider sends at most four values each second,** and the last one when the finger goes.

## 10.3 One way for each thing

### 10.3.1 The shared parts

More than one screen uses these, so each one exists one time: the table with a sort by its headers, the age, the question, the card, the tabs, the map with its pan and zoom, and the fields of a form. No code calls the browser's `alert`, `confirm` or `prompt`.

### 10.3.2 The words

A thing has the word of [1.4 The words](./01_ARCHITECTURE.md#1.4%20The%20words) on each screen. The old application called one thing a receiver, a scanner, a proxy and a radio.

Each text has a stable key, and each language has a catalog, English too. A text as its own key loses its translations when somebody corrects a letter. The bridge uses the same catalogs for its messages.

### 10.3.3 Colours and themes

A style names a colour by its role, such as `the text on a card`, and never by its value. A skin is one set of values with its own layout. Both skins and each theme of the application before stay.

### 10.3.4 A name is text

A name can come from a neighbour's device, and it can look like code. So each name goes to the page as text. No code uses `innerHTML` or `{@html}`, apart from one component for the help texts, which cleans its input.

## 10.4 The screens

### 10.4.1 The address

The address holds the screen, the tab and what is open, so the browser's Back button and a bookmark work. Each address of the application before still opens its screen, because a wall screen and a message on a phone hold such an address.

### 10.4.2 A screen that fails says so

An error in one part shows at its place, with a button to try again, and the other parts go on. A blank page with a clean console is the worst result, because nobody knows where to look.

### 10.4.3 An empty state names the reason

| The case | What the screen says |
|---|---|
| Nothing arrived yet | That it waits, and for what |
| A receiver has no area | Its name, with a list of rooms beside it |
| A device is only heard by such a receiver | `Heard, no room yet`, and not nothing |
| The engine starts again | That, with the last state behind it |
| A filter hides things | How many it hides |
| The room is known and the spot is not | `Room only`, with no point on the map |
| The two methods give two floors | `Floor unsure` |

### 10.4.4 What a value claims

- A place is an estimate, so a marker shows its radius or its confidence.
- A device that nobody hears is not `gone`. Its battery can be empty.
- A Bluetooth address is no person. The search in the past calls its results leads.
- A figure that nothing uses says so. People took the reliability of a receiver for a weight in the solver.

### 10.4.5 First use

- A new install shows the sample house until the first receiver is heard. A banner says so, and each browser has its own choice.
- An alarm of the real home shows over the sample house too.
- A step of the setup is done when the home itself says so, and never because somebody pressed a button.
- **There is one map of the house.** The old application had a second step that copied the rooms from the picture to the house, and people missed it. Here a room that a person draws is in the house at once.
- A floorplan needs one known length before a place on it counts. The screen asks for a long wall, because a small slip counts less on it, and a second length across it finds a stretched picture.
- A half-drawn house still lists each device, also one in a room that nobody drew.

## 10.5 Maps

- **The client draws the place that the engine gives.** The old map also computed places by itself, and it showed one that no other screen had.
- **Two screens that draw one thing use one module for it.** Two correct corrections of one attribute undid each other before.
- **A marker moves in a line** from one solved place to the next, over the time between two solves. A jump far across the screen is a new layout, and the marker appears there at once.
- **Text and markers keep their size** at each zoom.
- **All floors share one scale of colour.** With one scale for each floor, a badly covered floor looks good.
- **A plain wheel scrolls the page.** `Ctrl` with the wheel zooms.
- **Things that lie on each other** show as a list under the pointer.
- **An outdoor device** has a place beside the house.
- **A map is a model and its drawing.** A change of one light changes one node.
- A person looks at each drawing before it counts as done. A program that reads the page does not see that a turned room lies in the wrong corner.

## 10.6 The 3D house

- It draws nothing while nothing changes. A wall screen runs all day.
- Its scene takes changes in place, and it is never built again from nothing.
- **It can fail at each time:** no WebGL 2, a slow graphics chip, or a restart of the graphics while the page is open. The flat map then takes its place, the button says why, and a person can try again.
- A slow chip first gets a softer picture while the camera moves, then fewer pixels, then the low quality, then the flat map.
- A room that moves takes its doors and windows along. The message counts the ones that could not follow.

## 10.7 Wall screens

- **After an update it reloads itself,** one time, when nobody touched it for two minutes and no dialog is open. Nobody stands there to press a button.
- **The browser keeps the screen awake only over https** or on `localhost`. The screen says so where it is not.
- **The size of a text follows the screen and the distance** of the people. A 4K screen shows a text at half the size of a 1080p one.
- Most TVs cannot turn their picture, so the page turns itself, in both directions.
- An OLED screen burns in, so the picture moves by some pixels every few minutes.
- A timer that changes the view waits while somebody uses the screen, has a card open or edits.
- It shows no offer, no setup and no trial.
- What belongs to one screen stays in that browser, such as its zoom. It never changes the home's setup.

## 10.8 What a person must confirm

A question comes before an act that a stray tap could start and that is hard to take back: the unlock of a door, arming and disarming an alarm, `Full house` for a robot vacuum, the end of an alarm, and the end of the vacation mode. An act that can be taken back asks nothing and offers `Undo`.

The delete of an area removes it in Home Assistant itself, and each device in it then has no area. So the screen asks two times and says that.

## 10.9 What leaves the browser

- A shared clip of a past day holds no name of a device, no address, no level, no name of a floor, no image and no date. The screen lists what it hides before the save. The browser records it in real time, so the tab must stay in front.
- A report for support names rooms, devices and addresses, and issues are public. The screen says so before the copy.
- A cover of an album loads from the music service straight into the browser. The document on privacy names that.

## 10.10 The limits

| Measure | Limit |
|---|---|
| One change of one entity | At most 3 changed nodes of the page |
| A task on the main thread, with 100 devices and each stream at its full rate | At most 50ms |
| Accessibility findings of the check `axe` | No more than in the application before |
