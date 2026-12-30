#!/usr/bin/env python3
"""
Cause of Downtime, lab 002
The cleanup that stopped Toyota's 14 factories in Japan on 29 August 2023.

This is a small re-creation of what Toyota describes in its public statements:
servers that process parts orders, old data that is deleted and organised during
maintenance, a disk without enough room, and a backup on the same system. It is
not Toyota code, and Toyota has not published how its database works. Sources:
  Toyota, notice of 29 August 2023
  Toyota, Concerning the production order system malfunction (6 September 2023)
  SQLite, VACUUM: "as much as twice the size of the original database file"

Run it:                        python3 lab_002_disk.py
Run the repair:                python3 lab_002_disk.py --fix
Clean one server, not both:    python3 lab_002_disk.py --one
No packages needed. Python 3.8 or newer.
"""
import os
import sqlite3
import sys
import tempfile

PLANTS = 14
OLD_ORDERS = 100_000        # everything that has accumulated
KEEP = 40_000               # the recent ones, the only ones worth keeping
BATCH = 2_000               # the cleanup works and saves in batches
MONDAY = 5_000              # orders the factories will send on Monday
PAGE = 4096
PARTS = ["door, left", "door, right", "brake disc", "seat, driver", "headlamp", "dashboard"]


def order(n):
    """One line of paper: which part, for which factory."""
    return n, n % PLANTS + 1, PARTS[n * 7 % len(PARTS)], f"line {n % 28 + 1:02}, dock {n % 9 + 1}, card {n:07}, please deliver as soon as possible, thank you"


class Server:
    """A real SQLite database on a disk that ends somewhere.

    max_page_count is SQLite's own limit. Past it, SQLite gives the same answer
    that it gives on a full disk, so nothing in this file fakes the error.
    """

    def __init__(self, name, folder, disk_mb):
        self.name, self.folder = name, folder
        self.open(disk_mb)
        self.db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, plant, part, note)")
        self.db.executemany("INSERT INTO orders VALUES (?,?,?,?)", map(order, range(OLD_ORDERS)))
        self.db.commit()

    def open(self, disk_mb):
        self.disk_mb = disk_mb
        self.db = sqlite3.connect(os.path.join(self.folder, f"{self.name}_{disk_mb}.db"))
        self.db.execute(f"PRAGMA page_size = {PAGE}")
        self.db.execute("PRAGMA synchronous = OFF")     # faster, and it changes nothing here
        self.db.execute(f"PRAGMA max_page_count = {disk_mb * 1024 * 1024 // PAGE}")

    def say(self, text):
        print(f"{self.name:<9} {text}")

    def pages(self):
        one = lambda pragma: self.db.execute(f"PRAGMA {pragma}").fetchone()[0]
        return one("page_count") - one("freelist_count"), one("max_page_count")

    def full(self):
        used, total = self.pages()
        return round(100 * used / total)

    # ------------------------------------------------------------ Sunday
    def cleanup(self, ask_first):
        self.say(f"disk {self.full()}% full. cleanup starts")
        if ask_first:                                   # the repair: one question
            used, total = self.pages()
            need, free = used * KEEP // OLD_ORDERS, total - used
            mb = lambda n: n * PAGE / 1024 / 1024
            self.say(f"needs {mb(need):.1f} MB, has {mb(free):.1f} MB")
            if need > free:
                self.move(self.disk_mb * 2)
        done = 0
        try:
            # Deleted and organised: copy what we keep to a tidy table, then drop the old one.
            self.db.execute("CREATE TABLE tidy (id INTEGER PRIMARY KEY, plant, part, note)")
            for first in range(OLD_ORDERS - KEEP, OLD_ORDERS, BATCH):
                self.db.execute("INSERT INTO tidy SELECT * FROM orders WHERE id >= ? AND id < ?", (first, first + BATCH))
                self.db.commit()
                done += BATCH
            self.db.execute("DROP TABLE orders")
            self.db.execute("ALTER TABLE tidy RENAME TO orders")
            self.db.commit()
        except sqlite3.OperationalError as err:
            self.db.rollback()
            self.say(f"copied {done:,} of {KEEP:,}")
            self.say(f"ERROR  {err}")
            return
        self.say(f"copied {done:,} of {KEEP:,}. old orders deleted")
        self.say(f"disk {self.full()}% full")

    def move(self, disk_mb):
        """What Toyota did on Tuesday: the same data on a server with more capacity."""
        old = self.db
        self.open(disk_mb)
        old.backup(self.db)
        old.close()
        self.db.execute(f"PRAGMA max_page_count = {disk_mb * 1024 * 1024 // PAGE}")
        self.say(f"moved to a {disk_mb} MB disk")

    # ------------------------------------------------------------ Monday
    def save(self, n):
        self.db.execute("INSERT INTO orders VALUES (?,?,?,?)", order(n))
        self.db.commit()


def monday(primary, backup):
    """Every order goes to primary, and a copy goes to backup. If primary stops, backup takes over."""
    active, copy = primary, backup
    for i in range(MONDAY):
        try:
            active.save(OLD_ORDERS + i)
        except sqlite3.OperationalError as err:
            active.say(f"{i:,} orders later, ERROR  {err}")
            if copy is None:
                return i
            active, copy = copy, None
            active.say("taking over")
            try:
                active.save(OLD_ORDERS + i)
            except sqlite3.OperationalError as err:
                active.say(f"ERROR  {err}")
                return i
        else:
            if copy is not None:
                copy.save(OLD_ORDERS + i)
    active.say(f"{MONDAY:,} orders, all saved")
    return MONDAY


def main():
    fix, one = "--fix" in sys.argv, "--one" in sys.argv
    with tempfile.TemporaryDirectory() as folder:
        servers = primary, backup = [Server(name, folder, 10) for name in ("primary", "backup")]
        print(f"{OLD_ORDERS:,} old orders, two servers, 10 MB of disk each\n\nsunday")
        for server in (primary,) if one else servers:
            server.cleanup(fix)
        print("\nmonday")
        saved = monday(primary, backup)
        for server in servers:
            server.db.close()
    ok = saved == MONDAY
    print(f"\n{PLANTS if ok else 0} of {PLANTS} factories can order parts")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
