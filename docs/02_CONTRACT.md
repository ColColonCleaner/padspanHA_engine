# 2. The contract

The contract is what the bridge, the engine and the client say to each other. The folder `custom_components/padspan_ha/engine/contract/` holds it as Python classes. A tool writes the JSON Schema and the client's types from these classes.

## 2.1 The forms

### 2.1.1 The classes are the one source

Each message is a plain `dataclass` in `contract/messages.py`, and it imports the standard library alone. So the bridge can import the contract with no package of the engine beside it. `tools/contract/generate.py` writes two files from the classes: `contract/schema.json` and `client/src/contract.ts`. Its option `--check` fails when one of them is out of date.

### 2.1.2 What a reader does with a difference

- A key that the class does not know is skipped.
- A missing field takes its default.
- A missing field with no default makes the payload no message. The reader counts it and answers with the reason where an answer exists.

So a new field with a default breaks no older reader. `CONTRACT_VERSION` goes up when an older reader cannot take the change: a field goes, or a field gets another meaning.

### 2.1.3 The payload is JSON

`codec.py` turns a value into bytes and back. Home Assistant ships `orjson` on each install, and the codec uses it where it is present. A run with no `orjson` uses Python's own `json`. Both give one result for each value:

- A key that is no text goes out as its text.
- `NaN` and the infinities go out as `null`.
- Bytes that hold `NaN` are refused.

## 2.2 The frame

The bridge and the engine talk over two pipes, the engine's stdin and its stdout. A frame is the unit on a pipe:

| Part | Size | Content |
|---|---|---|
| Length | 4 bytes | The count of the bytes that follow, at most 16MiB |
| Kind | 1 byte | What the frame is |
| Zero | 3 bytes | Nothing |
| Stream | 4 bytes | The number of a stream or of a request, or 0 |
| Seq | 8 bytes | The number of an event in its stream, or 0 |
| Payload | the rest | The message as bytes |

Each number is unsigned and in network byte order. The fixed header lets the bridge pass a frame on without a decode of its payload.

### 2.2.1 The kinds

| From the bridge | Number | From the engine | Number |
|---|---|---|---|
| `INIT` | 1 | `HELLO` | 17 |
| `BATCH` | 2 | `HEARTBEAT` | 18 |
| `INPUT` | 3 | `SNAPSHOT` | 19 |
| `COMMAND` | 4 | `DELTA` | 20 |
| `SUBSCRIBE` | 5 | `RESYNC` | 21 |
| `UNSUBSCRIBE` | 6 | `REPLY` | 22 |
| `SHUTDOWN` | 9 | `EVENT` | 23 |
| `RESULT` | 10 | `REQUEST` | 24 |
| | | `POLL` | 25 |

The numbers 1 to 15 go to the engine, and 17 to 31 go to the bridge. A new kind takes the next free number. A reader takes a kind that it does not know as a frame like any other, counts it and goes on.

`BATCH`, `INPUT`, `EVENT` and `POLL` have a number and no message class yet. Each one gets its class with the part of the engine that reads or sends it.

### 2.2.2 A frame that breaks the format

A length above the limit or below the header's size means that the reader lost its place in the bytes. Nothing after it can be read. The engine then stops with exit code 2, and the bridge starts it again.

## 2.3 The life of a connection

1. The engine sends `HELLO` with its contract version, its epoch and its process id. The epoch is a number that is higher at each start.
2. The bridge sends `INIT`: the config folder, the data folder, its contract version, and Home Assistant's time zone, unit system, language and location.
3. The engine sends `HEARTBEAT` each second.
4. The bridge sends `SHUTDOWN`, or it closes the pipe. The engine stops in both cases, so no engine outlives its parent.

The engine's stdout carries frames alone. The engine points `sys.stdout` at stderr at its start, so a stray `print` cannot break a frame.

## 2.4 Facts from Home Assistant

### 2.4.1 A batch of readings

A `BATCH` holds the advertisements of one window of 100ms, and the two clocks of the bridge at its making: a monotonic one and a wall clock. The engine computes each reading's age from these clocks and never from its own. So a replay of a recording gives the same ages.

The bridge also sends the batch of a window with no reading. Without it, the clocks would stand still in a quiet window, and a reading would look newer than it is.

### 2.4.2 The other inputs

An `INPUT` names one kind of fact and holds that fact whole, such as each area and floor of Home Assistant. The bridge sends the kind again after each change. A message replaces the whole content of its kind, so an entry that is missing in it is gone.

A kind enters the contract with the part of the engine that reads it. The class lists each key that the bridge may send. The bridge sends no other key, and the engine drops each other key. This list is what keeps a secret of a config entry inside Home Assistant.

## 2.5 Streams

A screen gets its live data through a stream, and never through a repeated question.

### 2.5.1 A topic, a class and a role

- **A topic** is one kind of live data, such as the devices. Its state is a set of entities, each one an object under its id. A topic can take parameters, and each value of them is a stream of its own.
- **The class** is `desktop` or `wall`. A desktop screen gets at most one change each 250ms, and a wall screen one each 1000ms.
- **The role** is `administrator` or `member`. The bridge takes it from the Home Assistant user, and never from the word of the client.

A stream holds nothing that is for one user alone. A signed link to an image is for one user, so a client asks for it with a command.

### 2.5.2 The three events

| Event | What it holds |
|---|---|
| `snapshot` | The whole state, each entity under its id, with the stream's `seq` |
| `delta` | The next `seq`, each new entity whole, each changed entity with its changed fields alone, and the id of each entity that went |
| `resync` | The reason why the engine cannot go on from the client's `seq` |

A field that left an entity comes with the value `null`, because a delta cannot say in another way that a field is gone. So `null` always means `no such field`, and a snapshot holds no `null` field.

Two values are the same only when their JSON forms are the same. `0` and `false` are two values, and so are `1` and `1.0`.

### 2.5.3 The windows

Ten changes of one entity in one window cost one delta. A window with no change costs nothing. A change that goes back inside one window is no change.

### 2.5.4 A client that comes back

The engine keeps the last deltas of each stream in a ring: 60s deep, at most 256 deltas, and at most 5MB. A client that comes back gives its last `seq` and the epoch, and it gets each delta that it missed. Where the ring does not reach back, or the epoch is of another start, it gets a `resync` and takes a new snapshot.

### 2.5.5 The reasons of a resync

| Reason | What it means | What the bridge does |
|---|---|---|
| `behind` | The ring does not reach back to the client's `seq` | It subscribes again and gets a snapshot |
| `epoch` | The client's `seq` is from another start of the engine | It subscribes again and gets a snapshot |
| `not_ready` | The engine cannot give the topic's state at this moment | It subscribes again later |
| `unknown_topic` | The engine serves no such topic | Nothing. A new subscribe gives the same answer |
| `bad_request` | The request does not fit the stream that holds its number | Nothing |
| `not_allowed` | The role may not read the topic | Nothing |

### 2.5.6 Who does what

The bridge checks the access rule and names a stream by a number that is 1 or more. The engine makes the stream at the first `SUBSCRIBE` with that number. Each later client of the same topic, class, role and parameters shares it. The engine checks the role again for a topic that only an administrator may read, because a frame is no proof of a role.

An `UNSUBSCRIBE` ends the stream, and the engine then does no more work for it. A page that is not visible unsubscribes, and it subscribes again when it shows.

### 2.5.7 Flow control

Home Assistant closes a connection when 4096 messages wait to be sent, or when more than 1024 wait for 10s. So a slow client must never collect a queue:

1. The client sends the latest `seq` of each stream one time each second, with the command `padspan_ha/ack`.
2. The bridge counts the messages of each stream that the client did not confirm. The limit is three seconds of messages: 12 for a desktop stream and 3 for a wall stream. All streams of one connection together stay below 100.
3. At a limit, the bridge stops the stream for that client and sends a `resync`. The client then takes a new snapshot.
4. A client that falls behind again within 30s waits 2s for its next snapshot. Each further time doubles the wait, up to 60s. After that the bridge ends the stream and logs one line.

So a stalled client costs one snapshot for each stream, and never a closed connection.

### 2.5.8 A topic that the bridge serves

Some live data belongs to the bridge, such as the energy figures. The bridge serves such a topic itself, with the same command, the same three events and a ring with the same bounds. The client cannot tell which part serves a topic.

## 2.6 Commands

A command asks a question one time, or it changes something.

### 2.6.1 The path of a command

1. The client calls a websocket command of Home Assistant. Its name is `padspan_ha/<thing>_<verb>`, with the word that the screen shows for the thing.
2. The bridge checks the access rule with the Home Assistant user, and it validates the fields.
3. The bridge answers a command of its own. It sends each other one to the engine as a `COMMAND` frame, with a request number in the stream field.
4. The engine runs the command as a task, so a slow command holds no other frame. It answers with a `REPLY` on the same number.

A command names a thing by its `id` in the database, and never by its name. A rename then breaks no command.

### 2.6.2 A handler

The part of the engine that owns a state registers its handlers in the `CommandRegistry`. A handler takes the fields and gives the result. The engine reads each field with `field_of`, which refuses a value of another kind. So a fault in the bridge gives a refusal, and never a wrong write.

### 2.6.3 A refusal

| Code | When |
|---|---|
| `unknown_command` | The engine has no such command |
| `bad_payload` | The frame holds no command |
| `invalid_format` | A field is missing or has another kind |
| `failed` | The handler raised an error. The log holds it |
| a word of the command, such as `not_found` | The handler refused the request |

A refusal also carries its sentence in English, the key of the sentence in the client's catalogs, and the values in the sentence. So a screen says it in its own language.

### 2.6.4 A read is no substitute for a topic

A read runs when a person asks. No client repeats one on a timer. Data that a screen keeps up to date is a topic. A large set, such as the calibration points, comes in pages through a command, and the topic holds a number that changes with the set.

### 2.6.5 A command that only the bridge sends

Some events of Home Assistant change data of the engine, such as the rename of an area. The bridge then sends a command that has no websocket name, so no client can send it.

## 2.7 Requests to the bridge

The engine decides, and the bridge acts. A rule of the engine that needs an act on Home Assistant sends a `REQUEST` with a number, and it waits for the `RESULT` with that number. After 10s with no result, the act counts as not done, and the rule goes on.

`BRIDGE_REQUESTS` names each act that the engine may ask for. The engine refuses each other one before it sends it, and the bridge checks the name and the data again. The list is empty until a part of the engine needs its first act.

A request is narrow on purpose. It names one act with its data, such as `ask this receiver for its list`, and never a general call. A fault in the engine then cannot switch or publish anything that the list does not name.

## 2.8 Events for Home Assistant

An `EVENT` asks the bridge to fire one event on Home Assistant's bus. The contract lists each type. The bridge fires no other type, so a fault in the engine cannot fire an event of Home Assistant's own.
