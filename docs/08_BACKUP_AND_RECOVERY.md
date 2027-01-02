# 8. Backup and recovery

The engine's data is one file, the database. Only the captures and the furniture libraries' 3D models are files beside it. This document says which copies of it exist, how a person restores one, and what the engine does when the file is damaged. [5.5 File maintenance](./05_SQLITE_RULES.md#5.5%20File%20maintenance) gives the SQLite rules for it.

## 8.1 Three kinds of copy

| Copy | What it is for | Who creates it |
|---|---|---|
| A snapshot | To restore the home after a damaged file, and to restore what an undo cannot | The engine, automatically and before a risky action |
| A backup of PadSpan | To restore a state that a person chose, in parts or whole | A person, with a button |
| A backup of Home Assistant | To move to a new machine, or to lose nothing when the machine fails | Home Assistant |

To undo a change, a person needs none of these. The database holds each change, and a person can undo each act after any point in time ([4.5.2 The configuration changes](./04_DATABASE.md#4.5.2%20The%20configuration%20changes)). A copy is for data that the configuration changes do not hold, such as a measured history that a person deleted.

The first two are on the same disk as the database. So the screen says that they do not replace the third one.

Everything is in `padspan_ha/` below Home Assistant's config folder, because each Home Assistant backup contains that folder.

## 8.2 Snapshots

### 8.2.1 When

- Once a day, when the setup or the calibration changed since the newest snapshot. A change to the history, to an address or to an unnamed device does not count, because those change all the time.
- Before an upgrade that changes the database, and after it.
- Before an action that can lose something, such as a merge of two rooms or the deletion of a floorplan or a device.

### 8.2.2 What a snapshot holds

A snapshot holds the setup of the house with its configuration changes, and the results of the calibration. So it has all tables except three groups:

- **The history:** the reports, the locations, the times in the rooms, and the times at which the home heard an address. The snapshot still has the newest location of each device and its newest time in a room, because they say where a thing was last.
- **The track of a vacuum during each outing,** because of its size. The snapshot has the outings and the standstills.
- **The stays of the guests,** because a restore must never bring back the name of a guest that a person deleted.

The database script lists these tables. A snapshot contains the images of the floorplans. It does not contain the files of the furniture libraries, because one library can be 400MB. It also contains no capture, because each one is a file of its own that a person can save. In a test with a history of 6 million reports, a snapshot was 16MB and took 0.2s, and a whole copy was 263MB.

**Why PadSpan creates a copy at all.** Home Assistant creates no copy of its own database. When it finds that file damaged, it renames it and starts with an empty one ([its document on the recorder](https://www.home-assistant.io/integrations/recorder/)). For Home Assistant, that loses only a history. PadSpan's file also holds the rooms, the floorplans and the calibration, and an empty start would lose all of them. A snapshot restores these. The engine can restore the history only from the damaged file or from a Home Assistant backup.

### 8.2.3 How

The engine creates a new file with the script's tables, and copies the rows in one read transaction. Then it creates the indexes, the counters and the triggers. The file has the ending `.part` until a check passes and the engine syncs the file to the disk. So a file with the name of a snapshot is always whole. The engine deletes each old `.part` when it creates the next snapshot.

The snapshots are in the folder `snapshots` beside the database. A name holds the time in UTC and the reason, such as `padspan-20270102-031500-000-daily.db`.

### 8.2.4 How long

The engine keeps one snapshot for each of the last 7 days, one for each of the last 4 weeks, and the 3 newest ones from before an action or an upgrade. Together they use less than 1GB and less than 10% of the free space. The engine always keeps the newest one.

## 8.3 The backup of Home Assistant

Home Assistant copies each file of the config folder while PadSpan runs. A plain copy of a database in use is usually damaged, because the file and its log are not copied at the same moment. SQLite's own check can still pass such a copy.

### 8.3.1 The hook

Home Assistant calls each integration before its backup and after it. The bridge passes both calls on:

1. **Before:** the engine writes its open batches, moves the whole log into the database file, and then turns the checkpoints off.
2. **During:** the engine continues to work. Each new transaction goes to the end of the log, and the database file does not change. A copy of the log that ends in the middle of a transaction loses only that transaction.
3. **After:** the engine turns the checkpoints on again.

While a capture runs, the engine does the same with its file.

A test made slow copies of a database while another connection wrote into it. With the checkpoints off, all 25 copies were correct. With them on, all 25 were damaged. Home Assistant's own recorder pauses its writes during a backup, which is the other way to do it. PadSpan does not, because a person's command would then wait for minutes.

### 8.3.2 What can go wrong with it

- **The hook never fails the backup.** An error in it would stop the backup of the whole home. The bridge waits a short time, logs a warning and lets Home Assistant continue.
- **The call after the backup can be missing.** The engine then turns the checkpoints on by itself when the log is too large or after a fixed period.
- **A backup with no hook,** such as a copy by another program, can contain a damaged file. The snapshots in the same backup are not damaged, and the check in 8.5 finds them.

## 8.4 A restore

### 8.4.1 A snapshot or a backup of PadSpan

An administrator chooses it on the screen or with the action `padspan_ha.restore_snapshot`:

1. The engine creates a snapshot of the present state, so a person can undo the restore itself with another restore.
2. It checks the chosen file ([5.7 A file from elsewhere](./05_SQLITE_RULES.md#5.7%20A%20file%20from%20elsewhere)) and migrates a copy of it to the present version of the schema.
3. It raises each counter of the ids to its value in the present database. A number that Home Assistant or a client still holds then never means a different thing ([4.5.1 SQLite never reuses an id](./04_DATABASE.md#4.5.1%20SQLite%20never%20reuses%20an%20id)).
4. It copies the history and the stays of the guests from the present file, for each device and address that the copy has. It also copies an ended stay whose device the copy lacks, and the track of each outing that the copy has. It does not change the options of the vacation mode, or the lights that stay on through the evening (`entity.vacation_evening_light`). It keeps the sync configuration that each WLED light had before PadSpan controlled it (`light_wled_original_sync`), because an older copy can lack it. The copy holds the newest location and the newest time in a room of each device, so the later one of the two is the newest row after the restore.
5. It closes the database, replaces the file, deletes the old log, and starts again. A person does not have to reload anything.

The engine does the steps 2 to 4 on a new file beside the database. So an error there, or a stop of the process, leaves the present database as it is.

- **A scanner, a room or a floor that only the history references** comes back too, and it is retired.
- **A scanner that somebody deleted and added again** has another `id` in the two files. The engine finds it by its source.

After it, the bridge deletes each entity of PadSpan whose device or subzone the database does not have. A piece of furniture with no model file shows as a box, and the screen asks for the library again.

### 8.4.2 A restore of some parts

A person can restore some parts of a backup of PadSpan. These rules hold:

- **A restore of the floorplans restores the places of the house too.** One without the other shows things in the wrong places.
- **When the backup does not have a part, the engine does not change that part.**
- **The engine adds the history from the backup to the present history,** and it replaces nothing.
- **The bridge keeps the better license.** It compares the two, because a backup can be older than a purchase.

### 8.4.3 A backup of Home Assistant

Home Assistant restores the files while PadSpan does not run. The start then finds a database that differs from the last one, and 8.5 checks it.

## 8.5 The check at the start

1. The engine opens the file for reading only, and it runs `quick_check`. A connection that can write would delete the log beside a damaged file, and a repair can need the log.
2. **The check passes:** the engine continues.
3. **The check fails:** the engine looks for the newest snapshot that passes. It then renames the damaged file and its log to `padspan.db.bad-<time>`, uses the snapshot as the database, and copies the history and the stays of the guests from the damaged file when it can read them. A repair issue names both files, and each part of the history that was lost.
4. **No snapshot passes:** the engine does not move the damaged file, and it stops with exit code 4. It never replaces a damaged database with an empty one. That would look as if all data was lost, and it would hide the file that still has the data.

**The file is missing:** when a snapshot exists, the engine uses the newest good one, as for a damaged file. With no snapshot, the home is new, and the engine creates an empty database.

**How the engine reads a damaged file:** it checks each table on a connection of its own and copies only the whole tables. After one read of a damaged page, SQLite refuses each write on the same connection (measured with SQLite 3.50.4). When nothing can read the counters of the ids, the engine adds 1,000,000 to each one, so no new thing gets the `id` of a lost one.

A file with a higher version than the engine's stops it in the same way. The message says that a newer PadSpan HA wrote it.

### 8.5.1 A save that failed

A disk can be full or read-only. A command says `saved` only after its commit, so a person sees the failure at once. When the engine cannot write a batch, the bridge creates a repair issue. The issue names the reason, and the bridge deletes the issue at the next successful write. When the free space falls below a limit, the bridge creates a repair issue before a write fails.

## 8.6 PadSpan's own backups

- A backup is a whole snapshot with a name, together with the few stores of the bridge that it needs.
- **The engine keeps the 3 newest that a person created, and the 3 newest that it created before a risky action.** The two counts are separate, so an automatic backup never replaces one from a person.
- The names of guests and the captures are not in it.
- A person can still restore a backup of the pre-engine version. The engine reads it by the rules of [7. The upgrade](./07_UPGRADE.md).

## 8.7 The factory reset

A person uses a factory reset for a new start, and sometimes for an uninstall. The screen explains the difference: PadSpan HA is still installed after the reset, and the reset changes nothing in Home Assistant.

- An administrator types `FACTORY RESET` before the button works.
- **It deletes** the database, the files of the furniture libraries, the snapshots, PadSpan's own backups, the captures, the store files of the pre-engine version, and their copy in `pre-upgrade`. A person who resets wants the data deleted.
- **It keeps** the license key, the sign-up as a tester, the ids and the owner tokens of the furniture that a person shared, the shares that wait, and the routine that the vacation mode learned. When the vacation mode is on, the reset turns it off, and the screen says so.
- Because it deletes the store files too, no later start can upgrade from them again.

## 8.8 Another machine

- **The way that works is a backup of Home Assistant,** restored on the new machine. PadSpan's rooms and devices reference floors, areas and devices in Home Assistant. With a copy of only PadSpan's files, these references are wrong in another Home Assistant.
- **A person switches the old machine off first.** Two machines with the same home both act on the same lights.
- **The Bluetooth adapter in the new machine is a different scanner.** A person places it, and one action assigns the calibration from the old adapter to it.

## 8.9 After an uninstall

Home Assistant does not delete the files of an integration that it uninstalls. So the folder `padspan_ha/` still exists, and a later install finds the home again. The screen for the uninstall names each such path, and each thing that PadSpan created in Home Assistant that a person must delete by hand.

- **The order matters.** A person removes PadSpan HA and restarts Home Assistant before they delete the folder. While PadSpan runs, it writes its files again.
- **PadSpan's own backups are in that folder,** so they are deleted with it. A person who wants the home back later creates a backup of Home Assistant first.
