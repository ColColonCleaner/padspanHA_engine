# 2. The contract

The contract defines the messages between the bridge, the engine and the client. The folder `custom_components/padspan_ha/engine/contract/` holds it as Python classes. A tool writes the JSON Schema and the client's types from these classes.

## 2.1 The format of a message

### 2.1.1 The classes are the one source

Each message is a plain `dataclass` in `contract/messages.py`. That file imports only the standard library, so the bridge can import the contract without any other engine package. `tools/contract/generate.py` writes two files from the classes: `contract/schema.json` and `client/src/contract.ts`. Its option `--check` fails when one of them is out of date.

### 2.1.2 A payload that does not match its class

- The reader skips a key that the class does not have.
- A missing field gets its default value.
- When a field with no default is missing, the payload is not a valid message. The reader counts it. If the frame has a reply, the reply gives the reason.

So an older reader can still read a message that has a new field with a default. `CONTRACT_VERSION` increases when an older reader cannot read the changed message. This happens when a field is removed or gets a different meaning.

### 2.1.3 The payload is JSON

`codec.py` turns a value into bytes and back with Python's own `json`. The bridge uses the same file, so both ends of a pipe follow the same rules:

- A key that is not a string is written as a string.
- `NaN` and the infinities are written as `null`.
- Bytes that hold `NaN` are refused.

Home Assistant ships `orjson`, which is faster, and the codec does not use it. Its newest version, 3.13.0, has four known faults with no correction ([CVE-2026-111182](https://osv.dev/vulnerability/PYSEC-2026-4403), [CVE-2026-111186](https://osv.dev/vulnerability/PYSEC-2026-4404), [CVE-2026-111189](https://osv.dev/vulnerability/PYSEC-2026-4405), [CVE-2026-120506](https://osv.dev/vulnerability/PYSEC-2026-4406)). Two of them write past the end of a buffer, for a list with texts before numbers and for lists in lists. A message of the engine has both, and a text in it can come from any Bluetooth device near the house. For a message of 48KB, `json` needs 1.6ms to write it, and `orjson` 0.3ms.

## 2.2 The frame

The bridge and the engine talk over two pipes, the engine's stdin and its stdout. A frame is the unit on a pipe:

| Part | Size | Content |
|---|---|---|
| Length | 4 bytes | The count of the bytes that follow, at most 16MiB |
| Kind | 1 byte | What the frame is |
| Reserved | 3 bytes | Each byte is 0 |
| Stream | 4 bytes | The number of a stream or of a request, or 0 |
| Seq | 8 bytes | The number of an event in its stream, or 0 |
| Payload | the rest | The message as bytes |

Each number is unsigned and in network byte order. Because the header has a fixed form, the bridge can pass a frame on without decoding its payload.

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

The bridge sends the kinds 1 to 15 to the engine, and the engine sends the kinds 17 to 31 to the bridge. A new kind gets the next free number. When a reader gets a kind that it does not know, it reads the frame to its end, counts it and continues with the next frame.

`BATCH`, `INPUT` and `EVENT` have a number but no message class yet. Each class is added when the engine part that reads or sends it is built.

### 2.2.2 A frame that breaks the format

A length above the limit or below the header's size means that the reader lost its place in the bytes. Nothing after it can be read. The engine then stops with exit code 2, and the bridge starts it again.

## 2.3 The life of a connection

1. The engine sends `HELLO` with its contract version, its epoch and its process id. The epoch is a number that is higher at each start.
2. The bridge sends `INIT`: the config folder, the data folder, its contract version, and Home Assistant's time zone, unit system, language and location.
3. The engine sends `HEARTBEAT` every second.
4. The bridge sends `SHUTDOWN`, or it closes the pipe. The engine stops in both cases, so no engine outlives its parent.

The engine's stdout carries only frames. The engine points `sys.stdout` at stderr at its start, so a stray `print` cannot break a frame.

## 2.4 Facts from Home Assistant

### 2.4.1 A batch of reports

A `BATCH` holds the advertisements of one 100ms window. It also holds two times that the bridge read when it made the batch: one from its monotonic clock and one from its wall clock. The engine computes the age of each report from these times and never from its own clocks. So a replay of a recording gives the same ages.

The bridge also sends a batch for a window that has no report. Without that batch, the engine would not know that time passed, and a report would look newer than it is.

### 2.4.2 The other inputs

An `INPUT` names one kind of fact and holds the complete set, such as all areas and floors in Home Assistant. After each change, the bridge sends a new `INPUT` of that kind with the complete set. The engine replaces the old set with it, so an entry that the new message does not hold is deleted.

A kind is added to the contract when the engine part that reads it is built. The class lists every key that the bridge may send. The bridge sends no other key, and the engine ignores any other key. So the secrets in a config entry never leave Home Assistant.

## 2.5 Streams

A screen gets its live data through a stream, and never by polling.

### 2.5.1 A topic, a class and a role

- **A topic** is one kind of live data, such as the devices. Its state is a set of entities, and each entity is an object with its id as the key. A topic can take parameters, and each set of parameter values gives a stream of its own.
- **The class** is `desktop` or `wall`. A desktop screen gets at most one change every 250ms, and a wall screen one every 1000ms.
- **The role** is `administrator` or `member`. The bridge takes the role from the Home Assistant user, and never from what the client sends.

A stream holds no data that is only for one user. A signed link to an image is for one user, so a client asks for it with a command.

### 2.5.2 The three events

| Event | What it holds |
|---|---|
| `snapshot` | The complete state, with the id of each entity as its key, and the stream's `seq` |
| `delta` | The next `seq`, all fields of each new entity, only the changed fields of each changed entity, and the id of each removed entity |
| `resync` | The reason why the engine cannot continue from the client's `seq` |

When a field is removed from an entity, the delta holds that field with the value `null`. So `null` always means that the field does not exist, and a snapshot holds no `null` field.

Two values are the same only when their JSON forms are the same. So `0` and `false` are different values, and so are `1` and `1.0`.

### 2.5.3 The windows

A window is the shortest time between two deltas of a stream: 250ms for a desktop screen, and 1000ms for a wall screen. The engine puts all changes of one window into one delta. When nothing changed during a window, the engine sends nothing. When a value changes and returns to its earlier value during the same window, the delta does not hold it.

### 2.5.4 A client that reconnects

The engine keeps the newest deltas of each stream in a ring buffer: those of the last 60s, at most 256 deltas, and at most 5MB. A client that reconnects sends its last `seq` and the epoch, and it gets every delta that it missed. When the ring buffer no longer holds the next delta, or the epoch belongs to an earlier start, the client gets a `resync` and then takes a new snapshot.

### 2.5.5 The reasons for a resync

| Reason | What it means | What the bridge does |
|---|---|---|
| `behind` | The ring buffer no longer holds the delta after the client's `seq` | It subscribes again and gets a snapshot |
| `epoch` | The client's `seq` is from another start of the engine | It subscribes again and gets a snapshot |
| `not_ready` | The engine cannot give the topic's state at this moment | It subscribes again later |
| `unknown_topic` | The engine serves no such topic | Nothing. A new subscribe gives the same answer |
| `bad_request` | The request is not valid, or its number already belongs to a stream with another topic, class, role or parameters | Nothing |
| `not_allowed` | The role may not read the topic | Nothing |

### 2.5.6 Who does what

The bridge checks the access rule and gives each stream a number, starting at 1. The engine creates the stream at the first `SUBSCRIBE` with that number. Every later client with the same topic, class, role and parameters shares it. For a topic that only an administrator may read, the engine checks the role again, so a fault in the bridge alone cannot show that data to a member.

**The bridge is a reader too.** Its entities and its lights need the room and the place of each device. It gets them from the same topics, with a stream of its own, and no frame sends the whole result of a solve.

An `UNSUBSCRIBE` ends the stream, and the engine then does no more work for it. A page that is not visible unsubscribes, and it subscribes again when it becomes visible.

### 2.5.7 Flow control

Home Assistant closes a connection when 4096 messages wait to be sent, or when more than 1024 wait for 10s. So the bridge must never let a queue build up for a slow client:

1. The client sends the latest `seq` of each stream once a second, with the command `padspan_ha/ack`.
2. The bridge counts the messages of each stream that the client did not confirm. The limit is three seconds of messages: 12 for a desktop stream and 3 for a wall stream. All streams of one connection together have at most 99 such messages.
3. At a limit, the bridge stops the stream for that client and sends a `resync`. The client then takes a new snapshot.
4. A client that falls behind again within 30s waits 2s for its next snapshot. The wait doubles each time that this happens again, up to 60s. After that the bridge ends the stream and logs one line.

So a stalled client costs one snapshot for each stream, and never a closed connection.

### 2.5.8 A topic that the bridge serves

Some live data belongs to the bridge, such as the energy figures. The bridge serves such a topic itself, with the same command, the same three events and a ring buffer with the same limits. The client does not know which part serves a topic.

## 2.6 Commands

A command reads data once, or it changes something.

### 2.6.1 The path of a command

1. The client calls a Home Assistant websocket command. Its name is `padspan_ha/<thing>_<verb>`, with the term that the screen shows for the thing.
2. The bridge checks the access rule with the Home Assistant user, and it validates the fields.
3. If the command is for the bridge, the bridge answers it. The bridge sends every other command to the engine as a `COMMAND` frame, with a request number in the stream field.
4. The engine runs the command as a task, so a slow command does not delay any other frame. It answers with a `REPLY` that has the same number.

A command names a thing by its `id` in the database, and never by its name. So a new name does not break a command.

### 2.6.2 A handler

The engine part that owns a state registers its handlers in the `CommandRegistry`. A handler gets the fields and returns the result. It reads each field with `field_of`, which refuses a value of the wrong type. So a fault in the bridge leads to a refusal, and never to wrong data.

### 2.6.3 A refusal

| Code | When |
|---|---|
| `unknown_command` | The engine has no such command |
| `bad_payload` | The engine cannot read the payload as a command |
| `invalid_format` | A field is missing or has the wrong type |
| `failed` | The handler raised an error. The log holds it |
| a code that the command defines, such as `not_found` | The handler refused the request |

A refusal also holds its message in English, the key of that message in the client's catalogs, and the values in the message. So a screen can show the message in the user's language.

### 2.6.4 When data is a command and when it is a topic

A command reads data when a person asks for it, and no client repeats it on a timer. Data that a screen keeps up to date comes from a topic. A large set, such as the calibration points, is too large for a topic. A command returns it in pages. The topic holds only a number that changes when the set changes, so the screen knows when to read the pages again.

### 2.6.5 A command that only the bridge sends

Some events in Home Assistant change data that the engine owns, such as a new name for an area. The bridge then sends a command that has no websocket name, so no client can send it.

## 2.7 Requests to the bridge

The engine decides, and the bridge acts. When an engine rule needs an action in Home Assistant, the engine sends a `REQUEST` with a number, and it waits for the `RESULT` with that number. When no result arrives within 10s, the engine treats the action as not done, and the rule continues.

`BRIDGE_REQUESTS` lists every action that the engine may request. The engine cannot send any other request, and the bridge checks the name and the data again. An action gets its name there when the engine part that needs it is built:

| Request | Its data | What the bridge does |
|---|---|---|
| `give_upgrade_facts` | Nothing | It gives the facts that the upgrade needs, as an `UpgradeFacts` message. It answers after Home Assistant started, so the engine waits up to 15 minutes |
| `report_failed_upgrade` | An `UpgradeFailure` message | It creates a repair issue with the file and the reason |

Each request is for one specific action with its data, such as `ask this scanner for its list`. There is no general request that can call any action. So a fault in the engine cannot switch or publish anything that the list does not name.

## 2.8 Events for Home Assistant

An `EVENT` asks the bridge to fire one event on Home Assistant's bus. The contract lists each type. The bridge fires no other type, so a fault in the engine cannot fire one of Home Assistant's own events.
