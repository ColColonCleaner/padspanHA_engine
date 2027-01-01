# 10. The client

The client is the part of PadSpan HA that runs in the browser: all of its screens. The engine sends it a message each time a value changes, and the client then redraws the one element that shows this value. The engine computes the place of each device, and the client only draws it. The client is written in TypeScript and Svelte 5.

## 10.1 The form

### 10.1.1 One element

The build produces one custom element, `padspan-app`. Home Assistant sets four properties on a panel: `hass`, `narrow`, `route` and `panel`. Home Assistant replaces the whole `hass` object each time any entity in the home changes. If each component read `hass`, the whole page would do work at each of those changes.

So only one small adapter reads `hass`. It takes what the client needs: the connection, the function that calls an action, the user, the language, the themes, and the state of the entities that an open screen shows. When none of these changed, the client draws nothing.

### 10.1.2 Logic apart from drawing

The logic is in plain TypeScript modules: the streams, the stores, the geometry, the formats and the routes. These modules do not import Svelte. A component shows their results on the page and holds no rules. So a test can run the logic without a page, and a later change of framework would not touch the logic.

### 10.1.3 The build

An install does not run a build, so the built files are committed to git in `custom_components/padspan_ha/www/app/`. The build always produces the same bytes from the same source, because it uses a fixed version of Node, a lock file, and no time in any file. A check builds the client again and compares the bytes.

- **The name of each file contains a hash of its content.** A browser keeps files for a long time, and a person who gets an old file sees a fault and not an old version. With the hash, a new version of a file always has a new name.
- **Each module is loaded from only one address.** A page that loads a module from two addresses runs it twice, and the two copies have different data.

The oldest supported browsers are those of Svelte 5: Chrome 96, Firefox 95 and Safari 15.2.

## 10.2 Data

### 10.2.1 A store for each topic

A store holds the entities of one topic, with the entity's id as the key ([2.5 Streams](./02_CONTRACT.md#2.5%20Streams)). A component reads only the fields that it shows, so a new value in one field updates one text or one attribute on the page. When several changes arrive together, the client applies all of them before it draws the next frame.

### 10.2.2 No screen polls

The complete live state of a busy home is about 2.2MB, which is too much to request every 5s. So live data comes only through a stream, and the client sends a command only when a person does something. A screen subscribes only to the data that it shows.

### 10.2.3 A page that is not visible

When a page is hidden, the client ends its streams and keeps its stores. When the page becomes visible again, it shows the last known state at once and then updates it from the new snapshot of each stream.

### 10.2.4 Age and time

A record holds the time at which a device was last heard. The client computes the age from that time and updates it each second. The age has the same format on every screen. When a signal strength is more than an hour old, the screen shows a dash in place of the number.

### 10.2.5 An edit

- **A change is saved at once.** A form with a `Save` button loses the change of a person who forgets the button.
- **A command sends one change, and never a whole list.** When two screens each send a whole list, the second one overwrites what the first one changed.
- **The client does not redraw a control while a person uses it.** While a person drags a control or types into it, new data for that control waits until the person finishes.
- **A slider sends at most four values each second,** and it always sends the last value when the person lets go.

## 10.3 One way for each thing

### 10.3.1 The shared parts

Several screens need the same parts, so the client has one component for each part: the table that sorts by its headers, the age, the question, the card, the tabs, the viewer and the form fields. No code calls the browser's `alert`, `confirm` or `prompt`.

### 10.3.2 The words

Every screen uses the words of [1.4 The words](./01_ARCHITECTURE.md#1.4%20The%20words). So a scanner is called a scanner on every screen, and never a scanner or a radio.

Each text has a stable key, and each language has a catalog, English too. When the English text itself is the key, a corrected spelling error breaks every translation of that text. The bridge uses the same catalogs for its messages.

- **Each text that PadSpan writes has an id.** This includes a tip, a notice, an act in the history, a refusal and a line in a report. The engine, the bridge and the database hold only the id and the values that the text contains. They never hold the words.
- **The id is the first part of the key.** The tip `guest_tags` has the keys `tip.guest_tags.title` and `tip.guest_tags.text`.
- **A test compares the catalogs with the ids.** The test fails when an id has no text in the English catalog, and when nothing uses the id of a text.

### 10.3.3 Colors and themes

A style names a color by its role, such as `the text on a card`, and never by its value. A skin is a set of values for these roles, with its own layout. The client keeps both skins and every theme of the pre-engine version.

### 10.3.4 A name is text

The name of a neighbor's device can contain HTML code. So the client always writes a name to the page as text. No code uses `innerHTML` or `{@html}`, except one component for the help texts, which removes unsafe code from its input.

## 10.4 The screens

### 10.4.1 The address

The address in the browser contains the screen, the tab and the open item, so the Back button and bookmarks work. Each address of the pre-engine version still opens the right screen, because wall screens and phone messages contain such addresses.

### 10.4.2 A part that fails shows its error

When one part of a screen fails, the error appears in that part, with a button to try again. The other parts continue to work. A blank page with no error in the console is the worst result, because nobody knows where to look.

### 10.4.3 An empty screen gives the reason

| The case | What the screen shows |
|---|---|
| No data arrived yet | That it waits, and for what |
| A scanner has no area | The scanner's name, with a list of rooms to choose from |
| Only scanners with no area hear a device | `Heard, no room yet` |
| The engine starts again | A message that says so, over the last known state |
| A filter hides things | How many things it hides |
| The room of a device is known, and its exact place is not | `Room only`, with no point in the viewer |
| The two methods give different floors | `Floor unsure` |

### 10.4.4 What a value claims

- A place is an estimate, so a marker shows the radius or the confidence of that estimate.
- A device that no scanner hears is not `gone`. Its battery can be empty.
- A Bluetooth address does not identify a person. The search in the past calls its results leads.
- When the solver does not use a figure, the screen says so. Without that text, a person can think that the reliability of a scanner changes how much the solver trusts it.

### 10.4.5 First use

- A new install shows the sample house until a scanner hears the first device. A banner says that the house is a sample. Each browser remembers its own choice between the sample house and the real one.
- An alarm in the real home also appears while the sample house is on the screen.
- A setup step is complete when the home's own data shows that it is. A press on a button does not complete it.
- **There is one model of the house.** When a person draws a room, the room is part of the house at once, with no second step.
- A floorplan needs one known length before the client can compute a place on it. The screen asks for a long wall, because a small error matters less on a long wall. It also asks for a second length at a right angle to the first, which shows whether the image is stretched.
- When only some rooms are drawn, the screen still lists every device, also one in a room that is not drawn.
- **A person chooses a new scanner from the list of scanners that the home hears,** and then sets its place. A click in the viewer never creates a scanner, because a scanner that does not exist in the home cannot hear anything.
- **When PadSpan put a scanner in the middle of its room, its place is a guess.** The screen marks the scanner until a person moves it or confirms its place. The same applies to scanners that all have the default height of 2.4m.
- **A guide keeps its current step for two hours,** because a person can leave the browser during a guide, for example to scan a room with another app.
- **When a step needs an administrator, the screen says so before the person starts the step.**
- **A mode with fewer screens lists the screens that it hides.** Otherwise a person thinks that a missing tab is a fault.

## 10.5 The viewer

The viewer is the one component that draws the house, on every screen. It has one scene with one model of the house. A view from above, a view at an angle and a walk through the rooms are three views of its camera, and not three drawings. The pre-engine version has one program for the flat map and another one for the 3D house, and each of them draws the rooms, the people, the weather and the trees in its own way.

### 10.5.1 The camera

The camera has two projections, as in a CAD program:

| Projection | What it shows | What it is for |
|---|---|---|
| Orthographic | A meter has the same length everywhere in the picture | The view from straight above, and a view of the house or of its separated floors at an angle |
| Perspective | Near things look larger than far things, as in a photo | The 3D house, and a view from inside a room |

- **The camera moves smoothly between any two views.** A person sees the view from above tilt into the view at an angle, and so they never lose the thing that they looked at.
- **The change of projection is smooth too.** The camera moves away from the house while its angle of view gets narrower, so the house keeps its size on the screen. At a very narrow angle the two projections look the same, and the viewer then changes to the other one.
- **A person can turn the camera with a small cube in the corner of the viewer.** A click on a side of the cube shows the house from that side. There is also a button for the view from above, one for the view at an angle and one for the 3D house.
- **In the view from above, a drag moves the house and does not turn it.** An edit of a wall or a room starts in this view, and it also works in every other orthographic view that looks down.
- **A pinch and `Ctrl` with the wheel zoom in both projections.** A plain wheel scrolls the page.
- A person who set their device to less motion gets each new view at once, without the movement.

### 10.5.2 The layers

A layer is a group of things that a person can show or hide, such as the floorplans, the walls, the furniture, the scanners, the signal strength, the weather or the people. The viewer does no work for a hidden layer.

- **A layer works in every view.** A person can look at the signal strength from above, at an angle, or in the 3D house.
- **Each layer of the house is in one list,** also the shades, the music and the thermostats of a room. The appearance of the house says which layers show at first, and a person turns each one on or off on their screen.
- **A screen is a choice of layers, a view and a set of tools.** The Overview, the Atlas and the 3D house all use the same viewer with different choices.
- **A person can save a view under a name,** from above, at an angle or in the 3D house, and go back to it on any screen. Each screen has its own home view, and it returns to that view when nobody uses it for some time.
- **The viewer has one appearance for the house, and a person can save others under a name.** An appearance holds the theme, the light of the sun, which things show, and the glow of the lights. Each screen shows the appearance of the house. A person can give one screen another saved appearance, and one for the time after sunset ([4.4.1 The house](./04_DATABASE.md#4.4.1%20The%20house)).
- **All floors use the same scale of color.** If each floor had its own scale, a floor with bad coverage would look good.
- **A quantity has the same scale of color on every screen.** So 23°C never looks hot on one screen and mild on another one.
- **A colored layer does not blend through a wall.** The color of a room comes only from the sensors in that room.
- An outdoor device has a place beside the house.

### 10.5.3 The markers

- **The viewer draws the place that the engine sent.** So every screen shows a device in the same place.
- **A marker moves in a straight line** from one computed place to the next, in the time between the two. When a marker would have to cross a large part of the screen because the layout changed, it appears at the new place at once.
- **Markers and texts keep their size on the screen** at each zoom.
- **When several things lie on top of each other,** a click shows a list of them.
- **The area of a marker that reacts to a tap is the area that a person sees.**
- **No zoom, layer, filter or tool hides an alarm.**

### 10.5.4 The 3D house

- When a person moves a room, its doors and windows move with it. A message gives the number of doors and windows that could not move.
- **The camera can fly to an event by itself, but it does not take the view away from a person.** It stays where it is when somebody touched the screen in the last 20s, or has a card or an edit open. The state that the viewer finds when it opens is not an event.
- A person who changes rooms walks through the door between the rooms, and not through the wall.
- When Home Assistant no longer has the entity of a thing, the thing stays in its place with the label `Unlinked`. When Home Assistant no longer has a person, the engine deletes the figure of that person.

- **The same scene can lie over the picture of a phone's camera.** The calibration walk uses it, so a person sees the drawn walls on the real ones ([3.5.6 A walk with the phone's camera](./03_ENGINE.md#3.5.6%20A%20walk%20with%20the%20phone's%20camera)). The page needs https and a browser with WebXR and depth, such as Chrome on Android. The client asks the browser for both before it offers the walk. Where one is missing, the screen says which one, and it offers the walk through a room. No button starts a camera picture that cannot record.

### 10.5.5 The cost

- **The viewer draws a frame only when something changed.** A wall screen runs all day, so a still house must use almost no power.
- **A change updates only the objects that it affects.** The viewer never builds the whole scene again because one light changed.
- **When the graphics chip is too slow, the viewer lowers the quality step by step.** It first draws fewer pixels while the camera moves, then fewer pixels at all times, and then it removes shadows and effects. The layers and the markers stay.
- **Less motion removes the movement and keeps the information.** On a device with that setting, the viewer still shows that it rains.
- **A measurement on the weakest wall screen comes before the build of the viewer.** It gives the time for a frame in the view from above and in the 3D house, and the number of texts that the screen can move without a delay. It decides whether the texts are elements of the page or a part of the picture.

### 10.5.6 The list of the rooms

Beside the viewer there is a list of the floors and rooms, with the devices and the people in each room. It is ordinary HTML, and it has the same actions as the markers. It has three uses:

- A person who uses a keyboard or a screen reader can do everything in the list, because a screen reader cannot read a picture.
- **It replaces the viewer when the browser cannot draw it.** The viewer needs WebGL 2, the browser's interface to the graphics chip. All supported browsers have it, but it can be turned off, and the graphics chip can restart while the page is open. The screen then shows the list, the reason and a button to try again. It also tries again by itself, at most three times.
- An alarm is in the list too, so it reaches a person when the viewer does not work.

There is no second viewer for that case, because a second viewer would need its own code for each layer.

### 10.5.7 How a drawing is checked

A person looks at each new drawing before it is complete. A test that reads the page cannot see that a rotated room is in the wrong corner. The tests of the logic check the places of the camera, the coordinates and the content of each layer without a screen.

## 10.6 The parts from outside

| Part | Its job | License |
|---|---|---|
| [three.js](https://github.com/mrdoob/three.js) | It draws the scene. It needs WebGL 2 since its release 163 ([migration guide](https://github.com/mrdoob/three.js/wiki/Migration-Guide)) | MIT |
| [camera-controls](https://github.com/yomotsu/camera-controls) | It moves the camera smoothly by mouse, by touch and by code, in both projections | MIT |
| [three-viewport-gizmo](https://github.com/Fennec-hub/three-viewport-gizmo) | It draws the cube that turns the camera | MIT |

No library was found that changes the projection smoothly, so the client has its own code for that. Two problems of other projects show what the tests must cover: a pinch that stops working after the change to the orthographic projection ([an issue of That Open Engine](https://github.com/ThatOpen/engine_components/issues/531)), and a zoom that differs between the two cameras ([a discussion of React Three Fiber](https://github.com/pmndrs/react-three-fiber/discussions/709)).

## 10.7 Wall screens

- **A wall screen reloads its page after an install,** because nobody stands there to press a button. It does this once for each new version, when nobody touched the screen for two minutes and no dialog is open.
- **The browser can keep the screen on only when the page uses https** or runs on `localhost`. When it cannot, the page says so.
- **The text size depends on the size of the screen and on how far away the people are.** Without that, a text on a 4K screen is half as large as on a 1080p screen of the same size.
- Most TVs cannot rotate their picture, so the page can rotate itself in both directions.
- A still picture can burn into an OLED screen, so the page moves its picture by a few pixels every few minutes.
- A timer that changes the view waits while somebody uses the screen, has a card open or edits something.
- A wall screen never shows an offer, a setup step, a trial, or a card that waits for a tap.
- **A page cannot hide the Home Assistant header.** That needs an add-on or a kiosk browser. The page can hide the sidebar in its own browser, and it then shows a way to bring the sidebar back.
- **A page can set the brightness of the screen only in Fully Kiosk,** when `Enable JavaScript Interface` is on. The page restores the earlier brightness when it closes.
- Some choices belong to one screen: its zoom, its arrangement, its home view, and each layer that it shows or hides. The browser of that screen stores them, also the last brightness of each light for a tap, the hints and tours that a person closed there, and the folded parts of a page. They never change the setup of the home, and a backup does not contain them.

## 10.8 What a person must confirm

The screen asks a question before an action that a tap by accident could start and that is hard to undo: to unlock a door, to arm or disarm an alarm, to start `Full house` for a vacuum, to end an alarm, and to end the vacation mode. When a person can undo an action, the screen asks nothing and offers `Undo`.

**One screen shows the history of all changes.** For each act, it shows the time, who or what did it, and each value before and after. A person can undo one act, or every act after a chosen point. Before an undo of several acts, the screen shows what will change ([4.5.2 The history of the configuration](./04_DATABASE.md#4.5.2%20The%20history%20of%20the%20configuration)).

**In a question, the safe answer is in the place where the first button was.** So a second tap by accident changes nothing.

**A question about a delete says what else will be deleted.** The engine counts the other rows, and the screen shows the numbers, such as two automations and one notification rule.

When a person deletes an area, Home Assistant loses that area too, and the devices in it then have no area. The screen says that and asks twice.

## 10.9 What leaves the browser

- A person can share a clip of a past day. The clip contains no device name, address, signal strength, floor name, image or date. The screen lists what it leaves out before the person saves the clip. The browser records the clip in real time, so the tab must stay visible.
- A report for support contains the names of rooms and devices, and addresses. Issues on GitHub are public, so the screen says that before the person copies the report.
- When a person shares a piece of furniture, the shared data contains its shape, its colors and the texts that the person typed. The client refuses a text that looks like an email address, a phone number or a link.
- The browser loads an album cover directly from the music service. The privacy document says so.

## 10.10 The limits

| Measure | Limit |
|---|---|
| Elements of the page that change when one entity changes | At most 3 |
| The longest task on the main thread, with 100 devices and every stream at its full rate | 50ms |
| Frames that the viewer draws while nothing changes | 0 |
| Accessibility findings of the check `axe` | No more than in the pre-engine version |
