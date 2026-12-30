#!/usr/bin/env python3
"""
Cause of Downtime, lab 001
The flight plan that shut down UK flight planning on 28 August 2023.

This is a small re-creation of the logic described in public reports. It is not
NATS code, and the route is simplified. Sources:
  NATS Major Incident Investigation, Preliminary Report (4 Sept 2023)
  NATS Major Incident Investigation, Final Report
  CAA CAP2993, Independent Review, Final Report (14 Nov 2024)

Run it:            python3 lab_001_dvl.py
Run the repair:    python3 lab_001_dvl.py --fix
No packages needed. Python 3.8 or newer.
"""
import multiprocessing as mp
import random
import sys
import time

ORDINARY_PLANS = 15_000


class Critical(Exception):
    """Last resort: the software cannot prove that its answer is safe."""


# ---------------------------------------------------------------- flight plans
# filed   : what the airline wrote. Points hidden inside an airway are not listed.
# expanded: the same route with every point written out, and whether it is in the UK.

def killer_plan():
    filed = ["LAX", "DVL", "OCEAN", "APSOV", "UN859", "ORY"]
    expanded = [
        ("LAX", False),
        ("DVL", False),      # Devil's Lake, North Dakota
        ("OCEAN", False),
        ("APSOV", True),     # the flight enters UK airspace here
        ("SITET", True),     # last point in the UK, hidden inside airway UN859
        ("ETRAT", False),    # hidden inside airway UN859
        ("DVL", False),      # Deauville, France. Hidden too. Same three letters.
        ("ORY", False),
    ]
    return {"id": "LAX to Paris Orly", "filed": filed, "expanded": expanded}


def ordinary_plan(n, rng):
    a, b, c, d, e = (f"P{n}{x}" for x in "ABCDE")
    expanded = [(a, False), (b, True), (c, True), (d, False), (e, False)]
    filed = [a, b, d, e] if rng.random() < 0.5 else [a, b, c, d, e]
    return {"id": f"ordinary {n}", "filed": filed, "expanded": expanded}


# ------------------------------------------------- the logic from the reports
def uk_portion(plan, say, fixed=False):
    filed, expanded = plan["filed"], plan["expanded"]
    inside = [i for i, (_, uk) in enumerate(expanded) if uk]
    first, last = inside[0], inside[-1]

    entry = expanded[first][0]
    entry_at = filed.index(entry)
    say(f"entry {entry:<6} found, position {entry_at + 1}")

    # Start at the exit point and walk outwards until a name appears in the filed plan.
    for name, _ in expanded[last:]:
        hits = [i for i, f in enumerate(filed) if f == name]
        if fixed:                       # the repair: an exit must come after the entry
            hits = [i for i in hits if i > entry_at]
        if not hits:
            say(f"exit  {name:<6} not in the filed plan")
            continue
        exit_at = hits[-1]
        say(f"exit  {name:<6} found, position {exit_at + 1}")
        if exit_at < entry_at:
            raise Critical("leaves the UK before it enters it")
        return filed[entry_at:exit_at + 1]
    raise ValueError("no exit point")


# ------------------------------------------------------- one server, one process
def server(name, plans, start_at, out, fixed):
    quiet = lambda *_: None
    for i in range(start_at, len(plans)):
        loud = plans[i]["id"].startswith("LAX")
        say = (lambda text: out.put((time.time(), name, text))) if loud else quiet
        try:
            uk_portion(plans[i], say, fixed)
        except Critical as err:
            say(f"CRITICAL  {err}")
            say("maintenance mode")
            out.put((time.time(), name, None, i))   # the plan stays in the queue
            return
    out.put((time.time(), name, "queue empty, still running"))
    out.put((time.time(), name, None, len(plans)))


def main():
    fixed = "--fix" in sys.argv
    rng = random.Random(8)
    plans = [ordinary_plan(n, rng) for n in range(ORDINARY_PLANS)] + [killer_plan()]
    print(f"queue: {ORDINARY_PLANS:,} ordinary flight plans, then Los Angeles to Paris\n")

    out, position, first_seen, last_seen = mp.Queue(), 0, None, None
    for name in ("primary", "backup"):
        if name == "backup":
            print("backup    taking over, same plan first in the queue")
        p = mp.Process(target=server, args=(name, plans, position, out, fixed))
        p.start()
        while True:
            item = out.get()
            if item[2] is None:
                position = item[3]
                break
            stamp, who, text = item
            first_seen = first_seen or stamp
            last_seen = stamp
            print(f"{who:<9} {text}")
        p.join()
        if position >= len(plans):
            print(f"\n{len(plans):,} plans processed. Nothing went down.")
            return 0
    print(f"\nno servers left, {last_seen - first_seen:.3f} seconds after the first line")
    return 1


if __name__ == "__main__":
    sys.exit(main())
