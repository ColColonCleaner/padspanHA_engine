# 10. The client

The client is the part of PadSpan HA that runs in the browser: all of its screens. The engine sends it a message each time a value changes, and the client then redraws the one element that shows this value. The engine computes the place of each device, and the client only draws it. It is written in TypeScript and Svelte 5.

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

The whole live state of a busy home is about 2.2MB, which is too much for a question each 5s. So live data comes only by a stream, and a command runs only when a person asks. An open screen gets no data that it does not draw.

### 10.2.3 A page that nobody sees

A hidden page ends its streams. The stores stay, so a page that comes back shows its last state at once, and then the new snapshot.

### 10.2.4 Age and time

A record holds the time at which a device was last heard. The client counts the age up each second in one form on each screen. A level that is over an hour old shows a dash and never its old number.

### 10.2.5 An edit

- **A change is saved at once.** A person can forget a button `Save`, and then waits for a message that never comes.
- **A command sends one change, and never a whole list.** Two screens that each send a whole list overwrite each other.
- **Nothing redraws under a finger.** While a person drags or types, a change from the stream waits for that one control.
- **A slider sends at most four values each second,** and the last one when the finger goes.

## 10.3 One way for each thing

### 10.3.1 The shared parts

More than one screen uses these, so each one exists one time: the table with a sort by its headers, the age, the question, the card, the tabs, the map with its pan and zoom, and the fields of a form. No code calls the browser's `alert`, `confirm` or `prompt`.

### 10.3.2 The words

A thing has the word of [1.4 The words](./01_ARCHITECTURE.md#1.4%20The%20words) on each screen. So a receiver is a receiver on each screen, and never a scanner or a radio.

Each text has a stable key, and each language has a catalog, English too. A text as its own key loses its translations when somebody corrects a letter. The bridge uses the same catalogs for its messages.

- **Each text that PadSpan writes has an id,** also a tip, a notice, an act in the history, a refusal and a line of a report. The engine, the bridge and the database hold the id and the values in the text, and never the words.
- **The id is the start of the key.** The tip `guest_tags` has the keys `tip.guest_tags.title` and `tip.guest_tags.text`.
- **A test compares the catalogs with the ids.** An id with no text in the English catalog fails it, and so does a text whose id nothing uses.

### 10.3.3 Colors and themes

A style names a color by its role, such as `the text on a card`, and never by its value. A skin is one set of values with its own layout. Both skins and each theme of the pre-engine version stay.

### 10.3.4 A name is text

A name can come from a neighbor's device, and it can look like code. So each name goes to the page as text. No code uses `innerHTML` or `{@html}`, apart from one component for the help texts, which cleans its input.

## 10.4 The screens

### 10.4.1 The address

The address holds the screen, the tab and what is open, so the browser's Back button and a bookmark work. Each address of the pre-engine version still opens its screen, because a wall screen and a message on a phone hold such an address.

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
- A figure that nothing uses says so. A person can take the reliability of a receiver for a weight in the solver.

### 10.4.5 First use

- A new install shows the sample house until the first receiver is heard. A banner says so, and each browser has its own choice.
- An alarm of the real home shows over the sample house too.
- A step of the setup is done when the home itself says so, and never because somebody pressed a button.
- **There is one map of the house.** A room that a person draws is in the house at once, with no second step.
- A floorplan needs one known length before a place on it counts. The screen asks for a long wall, because a small slip counts less on it, and a second length across it finds a stretched picture.
- A half-drawn house still lists each device, also one in a room that nobody drew.
- **A person puts a receiver on the map from the list of those that the home hears.** A click on the map creates none, because a receiver that nobody hears does nothing.
- **A receiver that PadSpan put in the middle of its room has a guessed place.** The screen marks it until a person moves it or confirms it. The same holds for receivers that all have the default height of 2.4m.
- **A person leaves the browser during a guide,** such as for an app that scans the room. The guide keeps its step for two hours.
- **A step that needs an administrator says so before the work,** and not after it.
- **A mode with fewer screens names the ones that it hides,** because a person takes a missing tab for a fault.

## 10.5 The viewer

- **The client draws the place that the engine gives.** So each screen shows the same place.
- **Two screens that draw one thing use one module for it.** With two modules, two correct changes of one attribute can undo each other.
- **A marker moves in a line** from one solved place to the next, over the time between two solves. A jump far across the screen is a new layout, and the marker appears there at once.
- **Text and markers keep their size** at each zoom.
- **All floors share one scale of color.** With one scale for each floor, a badly covered floor looks good.
- **A plain wheel scrolls the page.** `Ctrl` with the wheel zooms.
- **Things that lie on each other** show as a list under the pointer.
- **An outdoor device** has a place beside the house.
- **A map is a model and its drawing.** A change of one light changes one node.
- **One quantity has one scale of color on each map,** so 23°C never looks hot on one screen and right on the next one.
- **A colored map does not blend across a wall.** Each room takes its own sensors.
- **No zoom, no filter and no tool hides an alarm.**
- **The part of a marker that takes a tap is the part that the eye sees.**
- **Less motion takes the movement away and not the information.** Rain still shows on a device with that setting.
- A person looks at each drawing before it counts as done. A program that reads the page does not see that a turned room lies in the wrong corner.

## 10.6 The 3D house

- It draws nothing while nothing changes. A wall screen runs all day.
- Its scene takes changes in place, and it is never built again from nothing.
- **It can fail at each time:** no WebGL 2, a slow graphics chip, or a restart of the graphics while the page is open. The flat view then takes its place, the button says why, and a person can try again.
- A slow chip first gets a softer picture while the camera moves, then fewer pixels, then the low quality, then the flat view.
- A room that moves takes its doors and windows along. The message counts the ones that could not follow.
- **A camera that flies to an event leaves a person's view alone.** It stays when somebody touched the screen in the last 20s or has a card or an edit open. What a device was at the first look is no event.
- A person who changes rooms goes through the door between the two, and not through the wall.
- A thing whose entity Home Assistant no longer has stays at its place and says `Unlinked`. When Home Assistant no longer has a person, the engine deletes that person's figure.

## 10.7 Wall screens

- **After the install of another version it reloads itself,** one time, when nobody touched it for two minutes and no dialog is open. Nobody stands there to press a button.
- **The browser keeps the screen awake only over https** or on `localhost`. The screen says so where it is not.
- **The size of a text follows the screen and the distance** of the people. A 4K screen shows a text at half the size of a 1080p one.
- Most TVs cannot turn their picture, so the page turns itself, in both directions.
- An OLED screen burns in, so the picture moves by some pixels every few minutes.
- A timer that changes the view waits while somebody uses the screen, has a card open or edits.
- It shows no offer, no setup and no trial, and no card that waits for a tap.
- **A page cannot hide the header of Home Assistant for itself.** That needs an add-on or a kiosk browser. The page can hide the sidebar in that browser, and it then offers a way to bring it back.
- **The brightness of the screen itself** is open to a page only in Fully Kiosk, with `Enable JavaScript Interface` on. The page gives the brightness back when it ends.
- What belongs to one screen stays in the storage of that browser: its zoom, its arrangement, its saved views of the 3D house, and what it shows or hides. It never changes the home's setup, and no backup holds it.

## 10.8 What a person must confirm

A question comes before an act that a stray tap could start and that nobody can undo with ease: the unlock of a door, arming and disarming an alarm, `Full house` for a robovac, the end of an alarm, and the end of the vacation mode. An act that a person can undo asks nothing and offers `Undo`.

**One screen shows the history of each change:** when it was, who or what did it, and each value from before and after. A person can undo one act, or undo each act after a point there. Before an undo of several acts, the screen says what changes ([4.5.2 The history of the configuration](./04_DATABASE.md#4.5.2%20The%20history%20of%20the%20configuration)).

**The safe answer stands where the first button was.** A second tap by accident then changes nothing.

**A delete says what it also deletes.** The engine counts the rows of each kind that the delete would delete, such as two automations and a notification rule, and the screen shows that before the question.

The delete of an area removes it in Home Assistant itself, and each device in it then has no area. So the screen asks two times and says that.

## 10.9 What leaves the browser

- A shared clip of a past day holds no name of a device, no address, no level, no name of a floor, no image and no date. The screen lists what it hides before the save. The browser records it in real time, so the tab must stay in front.
- A report for support names rooms, devices and addresses, and issues are public. The screen says so before the copy.
- A piece of furniture that a person shares holds its shape, its colors and what they typed. A text that looks like an email address, a phone number or a link is refused.
- A cover of an album loads from the music service straight into the browser. The document on privacy names that.

## 10.10 The limits

| Measure | Limit |
|---|---|
| One change of one entity | At most 3 changed nodes of the page |
| A task on the main thread, with 100 devices and each stream at its full rate | At most 50ms |
| Accessibility findings of the check `axe` | No more than in the pre-engine version |
