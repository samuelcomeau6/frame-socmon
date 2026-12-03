# frame-socmon
Parameter logger for steam frame to investigate brownouts


socmon - SoC voltage and temperature logger
============================================

Runs as a system service from boot, independent of any user session.

Two sampling rates, written to the same CSV (one row per fast tick):
  Fast, every 0.25 s:
    - All 48 thermal zones (CPU cores, GPU, DDR, camera, video, NSP, modem, PMICs, battery)
    - PMIC ADC voltages and currents: battery pack and 2S mid-point (cell)
      voltages, USB input voltage, charger input/charge currents
    - Fuel gauge (max1720x): voltage, current, temperature
    - power_supply: status, health, capacity, voltage_now, current_now; USB input; fan RPM
    - Fault flags and counters:
        hwmon.*sensor@4700.*_alarm   PMIC BCL (battery current limit) alarms:
                                     curr1_max/crit = over-current (10.0 / 11.5 A),
                                     in0_min/lcrit  = under-voltage
        chgdetail.*                  charger status_detailed flags, one column each:
                                     VPH UV (system rail under-voltage), Buck OC,
                                     USB UV/OV, BATT OK, Die Temp Bad, JEITA, ...
        irq.<n>.pmic@<sid>.<periph>.<name>[count]
                                     cumulative interrupt counts since boot for
                                     BCL max-min / critical, charger-error,
                                     vconn-oc, aicl-fail and PMIC temp-alarm.
                                     A count going up = a fault fired, even if it
                                     cleared between samples.
  Slow, every 2 s:
    - MAX34417 SoC rail monitors: voltage [mV] and power [uW] for apc0/apc1/apc2
      (CPU clusters), gfx (GPU), nsp1/nsp2 (neural processor), vph (main system
      rail), bob, s1c, s3c, s6c. These only refresh every ~2 s, so faster
      sampling would just repeat values.
    - PMIC ADC temperatures: PMIC die temps, PCBA thermistors (fan exhaust, heat
      sink fins, 40-pin connector, flash, wifi, nRF), display thermistors
    - UFS and Wi-Fi temperatures
    - BCL configuration: thresholds and enable flags (bcl_enable, lvl*_enable)

Note on BCL: when this was set up, the PM8550B (pmic@7) BCL block reported
bcl_enable=0 and its Voltage/Current inputs read 0, and pmic@1's voltage
monitor had in0_enable=0. If those blocks are disabled, their alarm flags and
interrupt counts may stay at 0 even during an event. The charger flags
(VPH UV, Buck OC) and the voltage/current readings are independent of this.

Cell values: raw, exactly as the kernel reports them; units in each column
header ([mC] = millidegrees C, [mV], [uV], [uW], [uA], [mA]).
  blank = not sampled on this row (slow column on a fast-only row)
  ERR   = read failed (the four vadc@9100 high-speed charger channels read ERR
          when no charger is attached)
Every row is flushed to disk immediately, so the last samples before an abrupt
power loss are kept.

Event lines start with "#" (skip them in CSV tools, e.g. pandas comment='#'):
  # START   new file. previous_end= tells how the previous file ended:
              CLEAN     it ended with a STOP line (normal stop/shutdown)
              ABRUPT    no STOP line: power was lost or the system crashed;
                        previous_last_row= is the time of the last sample
              CONTINUED the previous file rotated or rescanned into this one
  # PON     PMIC power-on/power-off reason registers for this boot, copied
            from the kernel's qcom-pon messages (PON_POFF_REASON1,
            PON_OFF_REASON1, PON_PBS_FAULT_REASON1, trigger, ...). The PMIC
            latches these in hardware, so after a crash the next file's PON
            line records why power was lost. Values are raw register codes;
            for comparison, a normal shutdown on Dec 1 gave POFF_REASON1 0x02,
            OFF_REASON1 0x00000080.
  # STOP    logger stopped; system_state=stopping means an OS shutdown/reboot
  # RESUME  system woke from suspend; suspended_s= is the time asleep
  # ROTATE / # RESCAN  logging continues in a new file

Files:     /home/steamos/socmon/logs/socmon-<start time>-boot<id>-p<part>.csv
           To find crashes: grep -l "previous_end=ABRUPT" /home/steamos/socmon/logs/*.csv
           (the crash is in the file named by previous_file= on that START line)
Rollover:  new file at every boot; new part every 50 MB; files older than 14
           days deleted; oldest also deleted if the folder exceeds 8 GB.
Size:      ~900 bytes/row, ~310 MB per 24 h of uptime.
Footprint: ~13 MB RAM, ~3% of one CPU core. Service caps: 64 MB RAM, 15% CPU.

Install or apply changes (starts now and at every boot):
    sudo bash /home/steamos/socmon/install.sh
Check it's running:
    systemctl status socmon
Stop and remove (logs are kept):
    sudo bash /home/steamos/socmon/uninstall.sh

Note: hwmon.max34417_1a.gfx[mV] (GPU rail) is normally ~0.75 V but
occasionally reads near 0 mV. Voltage is an instantaneous sample, while the
[uW] power values are averaged by the MAX34417 accumulator. A near-zero gfx
voltage most likely means the sample landed while the GPU rail was briefly
switched off, not that the voltage dropped.
