# 8. Backup and recovery

The engine's data is one file. This document says which copies of it exist, how a person gets back to one, and what the engine does when the file is damaged. [5.5 Care of the file](./05_SQLITE_RULES.md#5.5%20Care%20of%20the%20file) gives the rules of SQLite behind it.

## 8.1 Three kinds of copy

| Copy | What it is for | Who makes it |
|---|---|---|
| A snapshot | To bring the home back after a damaged file, and to go back where an undo cannot | The engine, by itself and before a risky act |
| A backup of PadSpan | To go back to a state that a person chose, in parts or whole | A person, with a button |
| A backup of Home Assistant | To replace the machine, or to lose nothing with it | Home Assistant |

To take back a change, a person needs none of these. The database holds the history of each change, and a person goes back to any point in it ([4.5.2 The history of the configuration](./04_DATABASE.md#4.5.2%20The%20history%20of%20the%20configuration)). A copy is for what that history does not hold, such as a measured history that a delete took along.

The first two lie on the same disk as the database. So the screen says that they do not replace the third one.

Everything lies in `padspan_ha/` below Home Assistant's config folder, because each Home Assistant backup holds that folder.

## 8.2 Snapshots

### 8.2.1 When

- One time each day, when something changed that the snapshot holds.
- Before an upgrade that changes the database, and after it.
- Before an act that can lose something, such as the join of two rooms or the delete of a floorplan or a device.

### 8.2.2 What a snapshot holds

The set-up of the house with the history of its changes, and what the engine learned: each table apart from three groups. The first is the history: the reports, the places, the times in the rooms, and the times at which the home heard an address. The second is the recordings. The third is the stays of the guests, because a restore must never bring back the name of a guest that a person made PadSpan forget. The script of the database lists these tables. The images of the floorplans are in it. The files of the furniture libraries are not, because they lie beside the database and one library can have 400MB. In a test with a history of 6 million reports, such a copy had 16MB and took 0.2s, and a whole copy had 263MB.

**Why PadSpan makes a copy at all.** Home Assistant makes none of its own database. When it finds that file damaged, it renames it and starts with an empty one ([its document on the recorder](https://www.home-assistant.io/integrations/recorder/)). That loses a history. PadSpan's file also holds the rooms, the floorplans and the calibration, and an empty start would lose the home. So the snapshot brings the home back, and the history comes back only from the damaged file or from a backup of Home Assistant.

### 8.2.3 How

The engine makes a new file with the script's tables, and copies the rows in one read transaction. Then it makes the indexes, the counters and the triggers. The file has the ending `.part` until a check passed and the disk has it. So a file with the name of a snapshot is always whole. A start deletes each `.part` that is left.

### 8.2.4 How long

The engine keeps one for each day of the last 7 days, and one for each week of the last 4 weeks. All of them together stay below 1GB and below 10% of the free space. The newest one always stays.

## 8.3 The backup of Home Assistant

Home Assistant copies each file of the config folder while PadSpan runs. A plain copy of a database in use is usually damaged: the file and its log come from two moments. SQLite's own check can still pass such a copy.

### 8.3.1 The hook

Home Assistant calls each integration before its backup and after it. The bridge passes both calls on:

1. **Before:** the engine writes its open batches, moves the whole log into the database file, and then turns the checkpoints off.
2. **During:** the engine goes on. Each new transaction goes to the end of the log, and the database file does not change. A copy of the log that ends in the middle of a transaction loses that transaction alone.
3. **After:** the engine turns the checkpoints on again.

A test made slow copies of a database while a writer went on. With the checkpoints off, 25 of 25 copies were whole. With them on, none of 25 was. Home Assistant's own recorder holds its writes during a backup, which is the other way to do it. PadSpan does not, because a person's command would then wait for minutes.

### 8.3.2 What can go wrong with it

- **The hook never fails the backup.** An error in it would stop the backup of the whole home. The bridge waits a short time, logs a warning and lets Home Assistant go on.
- **The call after the backup can stay away.** The engine then turns the checkpoints on by itself when the log is too large or after a time.
- **A backup with no hook,** such as a copy by another program, can hold a damaged file. The snapshots beside it are whole, and 8.5 finds them.

## 8.4 A restore

### 8.4.1 A snapshot or a backup of PadSpan

An administrator chooses it on the screen or with the action `padspan_ha.restore_snapshot`:

1. The engine makes a snapshot of the present state, so the restore itself can be taken back.
2. It checks the chosen file ([5.7 A file from elsewhere](./05_SQLITE_RULES.md#5.7%20A%20file%20from%20elsewhere)) and brings a copy of it to the present version of the schema.
3. It raises each counter of the ids to its value in the present database. A number that Home Assistant or a client still holds then never names another thing ([4.5.1 An id never comes back](./04_DATABASE.md#4.5.1%20An%20id%20never%20comes%20back)).
4. It takes the history, the captures and the stays of the guests from the present file, for each device and address that the copy has. An ended stay comes along also where the copy lacks its device. The options of the vacation mode stay as they are now. For each device, the later one of the two last places stays.
5. It closes the database, puts the new file in its place with no old log beside it, and starts again. No person has to reload anything.

After it, the bridge removes each entity of PadSpan whose device or subzone is gone. A piece of furniture whose model file is gone shows as a box, and the screen asks for the library again.

### 8.4.2 A restore of some parts

A backup of PadSpan can come back in parts. These rules hold:

- **A floorplan and the places of the house go together.** One without the other gives a wrong map.
- **A part that the backup does not have stays as it is.** It is never emptied.
- **The history is joined with what happened since,** and nothing of it is replaced.
- **The better licence stays.** The bridge compares the two, because a backup can be older than a purchase.

### 8.4.3 A backup of Home Assistant

Home Assistant puts the files back while PadSpan does not run. The start then finds a database that differs from the last one, and 8.5 checks it.

## 8.5 The check at the start

1. The engine opens the file to read alone, and it runs `quick_check`. A connection that can write would remove the log beside a damaged file, and the log can be needed for a repair.
2. **The check passes:** the engine goes on.
3. **The check fails:** the engine looks for the newest snapshot that passes. It then renames the damaged file and its log to `padspan.db.bad-<time>`, puts the snapshot in its place, and takes the history, the captures and the stays of the guests from the damaged file where they can be read. A repair issue names both files.
4. **No snapshot passes:** the damaged file stays where it is, and the engine stops with exit code 4. It never starts with an empty database in the place of a damaged one, because that looks like a lost home and hides the file that still has it.

A file with a higher version than the engine's stops it in the same way. The message says that a newer PadSpan HA wrote it.

### 8.5.1 A save that did not arrive

A disk can be full or read-only. A command says `saved` only after its commit, so a person sees the failure at once. When a batch cannot be written, the bridge raises a repair issue. It names the reason and goes away with the next good write. A free space below a limit raises one before that happens.

## 8.6 PadSpan's own backups

- A backup is a whole snapshot with a name, and beside it the few stores of the bridge that it needs.
- **The engine keeps the 3 newest that a person made, and the 3 newest that it made before a risky act.** The two counts are apart, so an automatic one never pushes out a person's.
- The names of guests and the captures are not in it.
- A backup of the pre-engine version can still be restored. It goes through the rules of [7. The upgrade](./07_UPGRADE.md).

## 8.7 The factory reset

A person takes a factory reset for a new start, and sometimes for an uninstall. The screen says the difference: the reset leaves PadSpan HA installed, and it changes nothing in Home Assistant.

- An administrator types `FACTORY RESET` before the button works.
- **It erases** the database, the files of the furniture libraries, the snapshots, PadSpan's own backups, the captures, the store files of the pre-engine version, and their copy in `pre-upgrade`. A person who resets asks for the data to go.
- **It keeps** the licence key, the sign-up as a tester, the ids and the owner tokens of the furniture that a person shared, the shares that wait, and the routine that the vacation mode learned. When the vacation mode is on, the reset turns it off, and the screen says so.
- The store files go too, so no later start can bring their data back.

## 8.8 Another machine

- **The way that works is a backup of Home Assistant,** restored on the new machine. PadSpan's rooms and devices name floors, areas and devices of Home Assistant. A copy of PadSpan's files alone finds none of them in another Home Assistant.
- **The old machine is off first.** Two machines with one home both act on the same lights.
- **The Bluetooth adapter of the new machine is another receiver.** A person places it, and one act moves the calibration of the old adapter to it.

## 8.9 After an uninstall

Home Assistant does not delete the files of an integration that it removes. So the folder `padspan_ha/` stays, and an install that comes later finds the home again. The screen for the uninstall names each path that stays, and what PadSpan made in Home Assistant that goes only by a person's hand.

- **The order counts.** A person removes PadSpan HA and restarts Home Assistant before they delete the folder. While PadSpan runs, it writes its files again.
- **PadSpan's own backups lie in that folder,** so they go with it. A person who wants the home back later makes a backup of Home Assistant first.
