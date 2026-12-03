#!/usr/bin/env python3
"""socmon - independent SoC voltage / temperature logger for Steam Frame.

Two sampling tiers written to one CSV (one row per fast tick):
  fast  (--fast-interval, default 0.25 s): thermal zones, battery/charger ADC
        voltages and currents, fuel gauge, power_supply, USB input, fan
  slow  (--slow-interval, default 2 s):    MAX34417 SoC rail monitors (they only
        refresh every ~2 s), PMIC ADC temperature channels, misc hwmon temps
Cell values:  raw value exactly as the kernel reports it (units in header)
              blank = column not sampled on this row (slow column on a fast-only row)
              ERR   = read failed
Every row is fsync'd so the last samples before an abrupt power loss survive.

Event lines (start with '#', so CSV tools can skip them with comment='#'):
  # START   new file; previous_end=CLEAN|ABRUPT tells whether the previous
            file ended with a STOP line (ABRUPT = power was lost / crashed)
  # STOP    the logger was stopped (system_state=stopping means OS shutdown)
  # RESUME  system resumed from suspend (suspended_s = time asleep)
  # ROTATE  file reached max size; logging continues in the next part
  # RESCAN  sensor set changed; logging continues in a new file

Rotation: new file per boot; new part at --max-file-mb; files older than
--max-age-days deleted; oldest files also deleted if total > --max-total-mb.
"""
import argparse
import glob
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

SYS = "/sys"
stop_requested = None


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def read(path):
    try:
        with open(path, "rb", buffering=0) as f:
            return f.read(64).decode("ascii", "replace").strip()
    except OSError:
        return "ERR"


def label_of(path, fallback):
    try:
        with open(path) as f:
            return f.read().strip() or fallback
    except OSError:
        return fallback


FAULT_IRQS = ("max-min", "critical", "charger-error", "vconn-oc", "temp-alarm", "aicl-fail")
CHARGER_DETAIL = SYS + "/class/power_supply/pm8550b-charger/status_detailed"


def parse_interrupts():
    """{irq_number: total count across CPUs} for /proc/interrupts."""
    out = {}
    try:
        with open("/proc/interrupts") as f:
            lines = f.read().splitlines()
    except OSError:
        return out
    ncpu = len(lines[0].split()) if lines else 0
    for l in lines[1:]:
        parts = l.split()
        if not parts or not parts[0].endswith(":"):
            continue
        try:
            out[parts[0][:-1]] = str(sum(int(x) for x in parts[1:1 + ncpu]))
        except ValueError:
            continue
    return out


def fault_irq_columns():
    cols = []
    try:
        with open("/proc/interrupts") as f:
            lines = f.read().splitlines()
    except OSError:
        return cols
    for l in lines[1:]:
        parts = l.split()
        if len(parts) < 3 or not parts[0].endswith(":") or parts[-1] not in FAULT_IRQS:
            continue
        n = parts[0][:-1]
        hw = read(f"/sys/kernel/irq/{n}/hwirq")
        try:
            hwi = int(hw)
            where = f"pmic@{(hwi >> 28) & 0xf}.{(hwi >> 16) & 0xff:02x}00"
        except ValueError:
            where = "unknown"
        cols.append((f"irq.{n}.{where}.{parts[-1]}[count]", ("irq", n)))
    return cols


def parse_detail(path):
    """status_detailed 'Key: value' lines -> {key: value}."""
    out = {}
    try:
        with open(path) as f:
            for l in f:
                if ":" in l:
                    k, v = l.split(":", 1)
                    out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def discover():
    """Return (fast_cols, slow_cols), each a list of (column_name, source).
    source is a sysfs path, ("irq", n) or ("detail", path, key)."""
    fast, slow = [], []

    zones = sorted(glob.glob(SYS + "/class/thermal/thermal_zone*"),
                   key=lambda p: int(p.rsplit("zone", 1)[1]))
    for z in zones:
        t = label_of(z + "/type", os.path.basename(z))
        fast.append((f"therm.{t}[mC]", z + "/temp"))

    for h in sorted(glob.glob(SYS + "/class/hwmon/hwmon*"),
                    key=lambda p: int(p.rsplit("hwmon", 1)[1])):
        name = label_of(h + "/name", os.path.basename(h))
        if name.endswith("_thermal"):
            continue  # duplicates of thermal zones
        is_fast = name.startswith(("max1720x", "tcpm", "slg4"))  # fuel gauge, USB in, fan
        for pat, unit in (("in*_input", "mV"), ("curr*_input", "mA"),
                          ("power*_input", "uW"), ("temp*_input", "mC"),
                          ("fan*_input", "rpm")):
            for p in sorted(glob.glob(f"{h}/{pat}")):
                base = os.path.basename(p)[:-len("_input")]
                lbl = label_of(f"{h}/{base}_label", base)
                (fast if is_fast else slow).append((f"hwmon.{name}.{lbl}[{unit}]", p))
        # Alarm flags (BCL over-current / under-voltage etc.): fast.
        for p in sorted(glob.glob(f"{h}/*_alarm")):
            fast.append((f"hwmon.{name}.{os.path.basename(p)}", p))
        # BCL thresholds and enables: slow (configuration, rarely changes).
        if os.path.exists(f"{h}/device/bcl_enable"):
            for p in sorted(glob.glob(f"{h}/*_min") + glob.glob(f"{h}/*_max") +
                            glob.glob(f"{h}/*_crit") + glob.glob(f"{h}/*_lcrit") +
                            glob.glob(f"{h}/*_enable")):
                slow.append((f"hwmon.{name}.{os.path.basename(p)}", p))
            for p in sorted(glob.glob(f"{h}/device/*enable")):
                slow.append((f"hwmon.{name}.device.{os.path.basename(p)}", p))

    for d in sorted(glob.glob(SYS + "/bus/iio/devices/iio:device*")):
        name = label_of(d + "/name", os.path.basename(d))
        if "adc" not in name:
            continue
        short = name.split(":")[-1]
        for p in sorted(glob.glob(d + "/in_*_input")):
            ch = os.path.basename(p)[len("in_"):-len("_input")]
            if ch.startswith("temp_"):
                slow.append((f"iio.{short}.{ch}[mC]", p))
            elif ch.startswith("voltage_"):
                fast.append((f"iio.{short}.{ch}[uV]", p))
            elif ch.startswith("current_"):
                fast.append((f"iio.{short}.{ch}[uA]", p))
            else:
                slow.append((f"iio.{short}.{ch}[raw]", p))

    for ps in sorted(glob.glob(SYS + "/class/power_supply/*")):
        name = os.path.basename(ps)
        for attr, unit in (("status", ""), ("health", ""), ("capacity", "%"), ("voltage_now", "uV"),
                           ("current_now", "uA"), ("current_avg", "uA"), ("temp", "dC"),
                           ("online", ""), ("usb_type", "")):
            p = f"{ps}/{attr}"
            if os.path.exists(p):
                fast.append((f"psy.{name}.{attr}" + (f"[{unit}]" if unit else ""), p))

    # Charger status/fault flags (VPH UV, Buck OC, USB UV/OV, BATT OK, ...): one column each.
    for k in parse_detail(CHARGER_DETAIL):
        fast.append((f"chgdetail.{k}", ("detail", CHARGER_DETAIL, k)))

    # Cumulative fault interrupt counts (catch events between samples).
    fast += fault_irq_columns()
    return fast, slow


def sample(cols):
    """Read every column once; /proc/interrupts and status_detailed parsed once per call."""
    irq = detail = None
    vals = []
    for _, src in cols:
        if isinstance(src, str):
            vals.append(read(src))
        elif src[0] == "irq":
            if irq is None:
                irq = parse_interrupts()
            vals.append(irq.get(src[1], "ERR"))
        else:
            if detail is None:
                detail = parse_detail(src[1])
            vals.append(detail.get(src[2], "ERR"))
    return vals


def boot_id():
    return read("/proc/sys/kernel/random/boot_id").replace("-", "")


def sleep_offset():
    """Seconds the system has spent suspended since boot (BOOTTIME - MONOTONIC)."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def system_state():
    try:
        r = subprocess.run(["systemctl", "is-system-running"], capture_output=True,
                           text=True, timeout=2)
        return r.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def pon_reasons():
    """PMIC power-on / power-off reason registers logged by qcom-pon at this boot.
    These are latched by the PMIC hardware and survive an abrupt power loss."""
    try:
        r = subprocess.run(["journalctl", "-k", "-b", "0", "-o", "cat", "--no-pager",
                            "--grep", "qcom-pon"], capture_output=True, text=True, timeout=10)
        lines = [l.split(": ", 1)[-1].strip() for l in r.stdout.splitlines() if l.strip()]
        return "; ".join(lines) if lines else "none_logged"
    except Exception as e:
        return f"unavailable({type(e).__name__})"


def log_files(logdir):
    return sorted(glob.glob(os.path.join(logdir, "socmon-*.csv")), key=os.path.getmtime)


def previous_end(logdir):
    """Describe how the most recent existing log file ended."""
    files = log_files(logdir)
    if not files:
        return "previous_file=none"
    prev = files[-1]
    try:
        with open(prev, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            lines = f.read().decode("ascii", "replace").splitlines()
    except OSError:
        return f"previous_file={os.path.basename(prev)} previous_end=UNREADABLE"
    lines = [l for l in lines if l.strip()]
    last = lines[-1] if lines else ""
    last_row = next((l.split(",", 1)[0] for l in reversed(lines) if not l.startswith("#")
                     and not l.startswith("time,")), "none")
    try:
        with open(prev, "rb") as f:
            first = f.readline().decode("ascii", "replace")
    except OSError:
        first = ""
    if not first.startswith("# START"):
        end = "UNKNOWN_OLD_FORMAT"
    elif last.startswith("# STOP"):
        end = "CLEAN"
    elif last.startswith(("# ROTATE", "# RESCAN")):
        end = "CONTINUED"
    else:
        end = "ABRUPT"
    return f"previous_file={os.path.basename(prev)} previous_end={end} previous_last_row={last_row}"


def prune(logdir, max_total, max_age_s, keep):
    files = log_files(logdir)
    cutoff = time.time() - max_age_s
    for f in files:
        if f != keep and os.path.getmtime(f) < cutoff:
            try:
                os.remove(f)
            except OSError:
                pass
    files = [f for f in log_files(logdir) if f != keep]
    total = sum(os.path.getsize(f) for f in files) + (os.path.getsize(keep) if os.path.exists(keep) else 0)
    while files and total > max_total:
        victim = files.pop(0)
        try:
            total -= os.path.getsize(victim)
            os.remove(victim)
        except OSError:
            pass


class Writer:
    def __init__(self, a):
        self.a = a
        self.bid = boot_id()
        self.part = 0
        self.f = None
        self.path = None

    def event(self, text):
        self.f.write(f"# {text} time={now_iso()}\n")
        self.sync()

    def open(self, fast, slow, start_info):
        if self.f:
            self.f.close()
        self.part += 1
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = os.path.join(self.a.logdir, f"socmon-{stamp}-boot{self.bid[:8]}-p{self.part:03d}.csv")
        self.f = open(self.path, "a", buffering=1)
        self.event(f"START boot_id={self.bid} part={self.part} fast_interval_s={self.a.fast_interval} "
                   f"slow_interval_s={self.a.slow_interval} fast_columns={len(fast)} "
                   f"slow_columns={len(slow)} {start_info}")
        self.f.write("time,uptime_s," + ",".join(c for c, _ in fast + slow) + "\n")
        self.sync()
        prune(self.a.logdir, int(self.a.max_total_mb * 2**20), self.a.max_age_days * 86400, self.path)

    def sync(self):
        self.f.flush()
        os.fsync(self.f.fileno())

    def row(self, line):
        self.f.write(line)
        self.sync()
        return self.f.tell() >= int(self.a.max_file_mb * 2**20)


def on_signal(signum, _frame):
    global stop_requested
    stop_requested = signal.Signals(signum).name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--logdir", default="/home/steamos/socmon/logs")
    ap.add_argument("--fast-interval", type=float, default=0.25)
    ap.add_argument("--slow-interval", type=float, default=2.0)
    ap.add_argument("--max-file-mb", type=float, default=50)
    ap.add_argument("--max-age-days", type=float, default=14)
    ap.add_argument("--max-total-mb", type=float, default=8192)
    ap.add_argument("--rescan-s", type=float, default=60)
    ap.add_argument("--once", action="store_true", help="print one sample and exit")
    a = ap.parse_args()

    fast, slow = discover()
    if a.once:
        for tier, cols in (("fast", fast), ("slow", slow)):
            for (c, _), v in zip(cols, sample(cols)):
                print(f"[{tier}] {c} = {v}")
        print(f"{len(fast)} fast + {len(slow)} slow columns")
        return

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    os.makedirs(a.logdir, exist_ok=True)
    w = Writer(a)
    w.open(fast, slow, previous_end(a.logdir))
    w.event(f"PON {pon_reasons()}")
    print(f"socmon: {len(fast)} fast cols every {a.fast_interval}s + {len(slow)} slow cols every "
          f"{a.slow_interval}s -> {w.path}", flush=True)

    slow_every = max(1, round(a.slow_interval / a.fast_interval))
    tick = 0
    next_t = time.monotonic()
    last_scan = next_t
    last_sleep = sleep_offset()

    while stop_requested is None:
        now = time.monotonic()

        slept = sleep_offset()
        if slept - last_sleep > 1.0:
            w.event(f"RESUME suspended_s={slept - last_sleep:.1f}")
            next_t = now
        last_sleep = slept

        if now - last_scan >= a.rescan_s:
            last_scan = now
            nf, ns = discover()
            if [c for c, _ in nf + ns] != [c for c, _ in fast + slow]:
                w.event(f"RESCAN sensor set changed, continuing in a new file")
                fast, slow = nf, ns
                w.open(fast, slow, "previous_end=CONTINUED reason=rescan")
                print(f"socmon: sensor set changed -> {w.path}", flush=True)
                tick = 0

        ts = now_iso()
        up = read("/proc/uptime").split(" ", 1)[0]
        vals = sample(fast)
        if tick % slow_every == 0:
            vals += sample(slow)
        else:
            vals += [""] * len(slow)
        if w.row(ts + "," + up + "," + ",".join(vals) + "\n"):
            w.event("ROTATE max file size reached, continuing in next part")
            w.open(fast, slow, "previous_end=CONTINUED reason=rotate")
            tick = -1
        tick += 1

        next_t += a.fast_interval
        delay = next_t - time.monotonic()
        if delay < 0:  # fell behind: resync instead of bursting
            next_t = time.monotonic()
            delay = 0
        time.sleep(delay)

    w.event(f"STOP signal={stop_requested} system_state={system_state()}")
    print(f"socmon: stopped by {stop_requested}", flush=True)


if __name__ == "__main__":
    main()
