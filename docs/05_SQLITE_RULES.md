# 5. The rules for SQLite

These rules hold for the database script and for each part of the engine that opens the database. Each rule is followed by its reason. When the reason is SQLite's own behavior, a link names the page. When the reason is a measurement, the text says `measured`.

The first rule stands above the others: a clean and readable schema comes before a raw performance number ([4.1 The aims](./04_DATABASE.md#4.1%20The%20aims)). For a slow query, the first remedies are an index, a different form for the query or a larger batch. A table changes its form for speed only when a measurement names the person or the process that notices the difference.

## 5.1 The versions

### 5.1.1 The SQLite versions that the engine can find

Home Assistant's container supplies the SQLite library, and the engine uses the version that it finds.

| Home Assistant | SQLite in its container |
|---|---|
| 2024.8, the oldest release that PadSpan HA supports | 3.45.3 |
| From 2026.7 | 3.53 or later |

The lowest version that the engine accepts is 3.45.3 ([4.10 Design choices](./04_DATABASE.md#4.10%20Design%20choices)). The rules here hold for it. The engine reads the version at its start, logs it, and shows it in the diagnostics.

### 5.1.2 What a version changes

| From | What it gives |
|---|---|
| 3.45.2 | A fix for a bug in which an `UPSERT` puts an index out of step with its table |
| 3.46.0 | `PRAGMA optimize` limits its own work |
| 3.51.3 | A repair for a fault that can damage a database when two connections write or run a checkpoint at the same instant. The versions 3.50.7 and 3.44.6 have it too |
| 3.53.0 | `ALTER TABLE` can add and drop a named `CHECK` and a `NOT NULL` |

The source is SQLite's [release history](https://www.sqlite.org/changes.html), and its [page on the write-ahead log](https://www.sqlite.org/wal.html) for the two older repairs. The version 3.52.0 was withdrawn. So a test for `3.51.3 or later` does not prove that the library holds the fix.

## 5.2 The form of a table

### 5.2.1 Keys

- **Each table is `STRICT`.** SQLite then refuses a value of a wrong type. Three columns have the type `ANY`: the value of a configuration key, and the value before and after a configuration change.
- **A thing that other rows reference, and a point that a person edits, has `id INTEGER PRIMARY KEY AUTOINCREMENT`.** All foreign keys then have the same form, and SQLite never gives the same id twice ([4.5.1 SQLite never reuses an id](./04_DATABASE.md#4.5.1%20SQLite%20never%20reuses%20an%20id)).
- **A small table with a key of several columns is `WITHOUT ROWID`.** The option changes only how SQLite stores the rows. So the data's meaning decides the key, and the option never does.
- **The key of a history table has the thing first and the time second.** A key with the time first writes fewer pages, but a delete of one address then reads the whole table. So the batch size limits the writes, and the key order does not.

### 5.2.2 Values

| Kind of value | Its form |
|---|---|
| A time | An `INTEGER` in Unix milliseconds, in UTC, and the column ends with `_ms`. No column holds a time as text |
| A length or a signal strength | A `REAL` in meters or in dBm. No key and no join uses one |
| A word from a fixed list | Text with a `CHECK` that names each word |
| A value whose form another system owns, and which each reader reads whole | One JSON text with a `json_valid` rule. [4.6 Values that stay as JSON text](./04_DATABASE.md#4.6%20Values%20that%20stay%20as%20JSON%20text) lists each one |

Speed is not enough of a reason for a list in one column, a stored total, a shortened name, or a code number instead of a word.

### 5.2.3 Rules in the schema

- **Each column that always has a value is `NOT NULL`.** In every other column, NULL means one thing, and the comment says which.
- **A `CHECK` passes when its result is NULL.** So a rule over several columns names each NULL case itself ([the page on CREATE TABLE](https://www.sqlite.org/lang_createtable.html)).
- **A `CHECK` that can change has a name.** Later versions drop it by its name, and an error names it.
- **SQLite tests a `UNIQUE` after each row, and not at the end of the statement.** So the position in a list has no `UNIQUE`. Two rows can hold the same number, and the row with the smaller key is then first.

### 5.2.4 Foreign keys

- **Each foreign key says what it does on a delete.** **`CASCADE`** is for a part of a thing that only a person deletes, and for a result that the engine computes again. **`SET NULL`** is for a row that is still true without the reference. **`RESTRICT`** is for every other row, so the engine's code decides what it deletes ([4.5.4 What a delete also deletes](./04_DATABASE.md#4.5.4%20What%20a%20delete%20also%20deletes)).
- **`SET NULL` can change what a history row says,** such as from `in a deleted room` to `in no room`. So each foreign key from the history to a room, a floor or a scanner is `RESTRICT`, and the engine retires such a row ([4.4.2 House](./04_DATABASE.md#4.4.2%20House)).
- **A foreign key with several columns needs a rule that either all its columns are NULL or no column is NULL.** SQLite skips the test when one of them is NULL ([the page on foreign keys](https://www.sqlite.org/foreignkeys.html)).
- **The columns of a foreign key have an index when a delete would search a large table.** A small table has none. When most rows hold NULL, the index is a partial one.

### 5.2.5 Indexes

- Each index has a comment with the query, the retention or the foreign key that it serves.
- The columns with an equality test come first, and the column with a range comes last.
- No index repeats the first columns of another index, unless it is a `UNIQUE` that enforces a rule.
- No index is on a column that has only two or three different values. A partial index serves the rare value.
- No index holds a computed floating-point value, because a different processor or version can compute a different value ([the page on stale indexes](https://www.sqlite.org/staleexpridx.html)).

### 5.2.6 Triggers

A trigger is work that a reader of the table does not see. So it does only what no `CHECK`, `UNIQUE` or foreign key can state. It never deletes or updates a person's work, because that is a step of the engine's code. Each trigger is an `AFTER` trigger. A table has at most one trigger for its delete, because SQLite does not define the order of several triggers. The text of an error is one fixed string that names the rule.

## 5.3 The connections

### 5.3.1 One connection writes

One thread holds the one connection that writes. The same connection runs each checkpoint. This rule prevents the damage that 5.1.2 describes, on every version, because that bug needs two connections. Each reader has a connection of its own, in its own thread, with `query_only` on.

At the stop, the readers close first and the writer last, because the last close runs a checkpoint.

### 5.3.2 The pragmas of each connection

One function opens each connection, sets each value and reads it again. SQLite ignores an unknown pragma with no error, so only that second read proves the value.

| Pragma | Value | Why |
|---|---|---|
| `foreign_keys` | `ON` | It is off by default, and it does nothing inside a transaction |
| `journal_mode` | `WAL` | A reader never blocks the writer. When the change fails, the pragma returns the old mode |
| `synchronous` | `FULL` | A commit then outlives a power loss, at the price of one sync for each commit. The engine commits a few times a minute, so the price is small. With `NORMAL` the file stays whole too, but the last transactions can be lost |
| `busy_timeout` | A few seconds | Only one writer can run at a time |
| `trusted_schema` | `OFF` | A file from elsewhere can hold a trigger that calls a function |
| `mmap_size` | `0` | A disk error on a mapped file ends the process |
| `secure_delete` | `FAST` | The container's library has it on, and that value wrote almost twice as many pages in a large delete (measured) |
| `cache_size`, `page_size`, `wal_autocheckpoint` | The defaults | No measurement asks for another value |

### 5.3.3 Where the file is stored

The file must be on a local disk. The write-ahead log does not work on a network share. If `WAL` fails, the engine uses the rollback journal, always with `synchronous=FULL`, and the bridge creates a repair issue.

### 5.3.4 Nothing else opens the live file

- **No code opens the live file with Python's file functions.** On Linux, the close of such a file releases each lock that SQLite holds in that process ([how to corrupt a database](https://www.sqlite.org/howtocorrupt.html)).
- **No code deletes or moves the `-wal` file alone.** It can hold transactions that are not in the database yet.
- **No connection crosses into a child process.** A job gets data or the path of a finished copy.

## 5.4 Reading and writing

### 5.4.1 Transactions

- **Python opens each connection with `autocommit=True`,** and the code runs `BEGIN IMMEDIATE`, `COMMIT` and `ROLLBACK` as SQL. With `autocommit=False`, Python holds a transaction open at all times, and `foreign_keys` then has no effect (measured).
- **A transaction that writes starts with `BEGIN IMMEDIATE`,** even when it reads first. A transaction that starts with a plain `BEGIN` can fail at its first write.
- **After an error, the code runs `ROLLBACK`** and ignores an error from it. The state is then known.
- **A reply says `saved` only after the `COMMIT`.**

### 5.4.2 Writes

- The engine creates the rows of the history in batches, and each batch is one transaction. The time between two batches decides how much the disk writes ([4.7 How much the engine writes](./04_DATABASE.md#4.7%20How%20much%20the%20engine%20writes)).
- **No code uses `INSERT OR REPLACE`.** It deletes the old row, and the foreign keys then delete each part of it. `INSERT ... ON CONFLICT DO UPDATE` updates the row in place.
- A list gets a new order in one `UPDATE`.

### 5.4.3 Reads

- **A reader finishes each cursor before it does other work.** A checkpoint cannot pass a reader that is open, and the log then grows without a limit.
- **A reader's function gets one read transaction,** so all its queries see the same moment. It gives its rows as a list, and the engine refuses a cursor.
- **A long result comes in pages,** each one as a short read.
- **A query for a page of history applies its `LIMIT` first, and joins the names afterwards.** Another project measured 3.9s before that change and 5ms after it ([knx-telegram-store](https://github.com/XKNX/knx-telegram-store/blob/v0.16.0/docs/design_and_implementation.md)).
- **No code changes a table while the same connection still reads it.** The result is undefined.

### 5.4.4 Old rows

The engine deletes a limited number of old rows in each transaction, and it finds them through an index. SQLite uses the free pages again, so the file reaches a steady size. No `VACUUM` runs for it.

## 5.5 File maintenance

| When | What the writer does |
|---|---|
| When the writer opens the file | `PRAGMA optimize=0x10002`, so the planner knows the tables. Below 3.46.0 it sets `analysis_limit` first |
| Each day | `PRAGMA optimize` |
| After the daily delete, a migration or a copy | `PRAGMA wal_checkpoint(TRUNCATE)`, and it reads the first column of the answer. 1 means that a reader blocked the checkpoint |
| On a finished copy | `quick_check`, before the copy gets its final name |
| At the end of each migration step, before its commit, and after a restore | `integrity_check` and `foreign_key_check`. Neither one does the work of the other |

A copy of the live file comes from SQLite itself, by its backup function in one step or by `VACUUM INTO`. A backup in many small steps starts again at each write from another connection. [8. Backup and recovery](./08_BACKUP_AND_RECOVERY.md) says when the engine makes a copy and what it holds.

## 5.6 Migrations

### 5.6.1 The order of each step

1. The engine reads `application_id` and `user_version`. It refuses a file with a different id, or with a higher number than its own.
2. It tests the free space, which must be twice the size of the file. Then it writes a checked copy beside the file, such as `padspan.db.version-59`.
3. It runs one step for each version, with `foreign_keys` set to `OFF`. A step is one transaction, and it sets the new `user_version` inside it. A `ROLLBACK` also restores the old number (measured).
4. It runs the two checks of 5.5 before each commit. When a check fails, the step rolls back, and the file keeps the version from before the step.
5. The next start that needs no step deletes the copy.

A step adds a new column first. A later step fills the column in small parts, and it can continue after a stop. A migration is done when nothing reads the old form. That the new form works is not enough.

### 5.6.2 What a direct change can do

| Change | From version |
|---|---|
| Rename a table or a column, or add a column | Every version that the engine accepts |
| Drop a column that no key, foreign key, index, rule or trigger names | Every version that the engine accepts |
| Add or drop a named `CHECK` or a `NOT NULL` | 3.53.0 |

Every other change needs a table copy, by the steps of [SQLite's page on ALTER TABLE](https://www.sqlite.org/lang_altertable.html).

### 5.6.3 A copy of a table

SQLite's own steps are not enough for this schema. A run of these steps on each table showed two more problems (measured). A trigger on another table that names the copied table stops the rename. SQLite also gives a deleted id again after the copy. So the function `recreate_table` in `storage/migrations.py` does these steps:

1. Set `foreign_keys` to `OFF` before the `BEGIN`, and read the value again. Inside a transaction the pragma does nothing, and the drop of the table then deletes each row that references it. `foreign_key_check` finds no fault afterwards (measured).
2. Start the transaction. Save the text of the table's indexes, the text of each trigger in the schema, and the table's row in `sqlite_sequence`. Drop each trigger.
3. Create the new table under a new name, and copy the rows.
4. Drop the old table, and rename the new one. Never rename the old one first, because each foreign key to it then follows the rename.
5. Update the counter to the saved value, and create each index and each trigger again.
6. Run `foreign_key_check`, and compare the number of rows of each table that references it with the number before.
7. Set `user_version`, commit, and set `foreign_keys` to `ON`.

### 5.6.4 The tests of a step

Each step runs on the oldest and on the newest SQLite version that the engine accepts. The test starts from a database of the old version with rows in each table that the step touches.

## 5.7 A file from elsewhere

A restore can bring a file that another machine wrote or that somebody changed. The engine works on a copy of it:

1. Open it with `trusted_schema=OFF`, `cell_size_check=ON` and `mmap_size=0`.
2. Run `integrity_check`, and refuse the file on any error.
3. Read `application_id` and `user_version`, and refuse an unknown value.
4. Run `foreign_key_check`.
5. Migrate the copy to the present version, compare its tables, indexes, triggers and views with the script, and refuse a difference.

## 5.8 The checks of the script

| Check | What it proves |
|---|---|
| `tests/engine/test_schema_rules.py` | Each named rule refuses a wrong row and accepts a correct row |
| `tests/engine/test_schema_behaviour.py` | What each trigger does, and what refuses a delete |
| `tests/engine/test_schema_deletes.py` | The whole list of what a delete also deletes or clears. A new foreign key of this kind fails it until somebody reviews it |
| `tests/engine/test_schema_history.py` | Each table is in one of the three lists of the configuration changes, and an undo restores each earlier value |
| `tests/engine/test_undo.py` | What an undo does when a later act, the engine or a foreign key changed the same things |
| `tests/engine/test_database_file.py` | The pragmas, the creation, the copy and the checks of a file, and that `recreate_table` works for each table of the script |
| `tests/engine/test_snapshots.py` | What a snapshot holds, which ones the engine keeps, and what a restore takes from a whole and from a damaged file |
| `tests/engine/test_capture_file.py` | Each rule in the script for a capture's file, and that the file needs nothing from the database |
| `tools/schema/check_forms.py` | The form of each table and column: the names, the units, the comments, the verbs and the rules of 5.2 |

A commit that changes the script also changes its tests.
