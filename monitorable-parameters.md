**Steam Frame: power, voltage, fault and temperature parameters readable from the command line**

Tested on a Steam Frame running SteamOS (kernel 6.18). Every command is read-only and works without root. Values are raw, exactly as the kernel reports them; units are in brackets (uV = microvolts, uA = microamps, uW = microwatts, mC = millidegrees C). The `hwmonN` numbers can change between boots, so the commands look sensors up by name instead.


**Battery (MAX1720x fuel gauge)**

- Battery status  
  `cat /sys/class/power_supply/max1720x_bat_7-36/status`
- Battery charge (%)  
  `cat /sys/class/power_supply/max1720x_bat_7-36/capacity`
- Battery health  
  `cat /sys/class/power_supply/max1720x_bat_7-36/health`
- Battery pack voltage, fuel gauge (uV)  
  `cat /sys/class/power_supply/max1720x_bat_7-36/voltage_now`
- Battery current, fuel gauge (uA, negative = discharging)  
  `cat /sys/class/power_supply/max1720x_bat_7-36/current_now`
- Battery average current, fuel gauge (uA)  
  `cat /sys/class/power_supply/max1720x_bat_7-36/current_avg`
- Battery temperature, fuel gauge (0.1 C)  
  `cat /sys/class/power_supply/max1720x_bat_7-36/temp`
- Battery charge cycles  
  `cat /sys/class/power_supply/max1720x_bat_7-36/cycle_count`
- Battery full capacity / design capacity (uAh)  
  `cat /sys/class/power_supply/max1720x_bat_7-36/charge_full /sys/class/power_supply/max1720x_bat_7-36/charge_full_design`

**Battery (PM8550B PMIC ADC)**

- Battery pack voltage, PMIC ADC (uV)  
  `cat /sys/bus/iio/devices/iio:device0/in_voltage_pm8550b_vbat_sns_qbg_input`
- Battery lower cell voltage, PMIC ADC (uV)  
  `cat /sys/bus/iio/devices/iio:device0/in_voltage_pm8550b_vbat_2s_mid_qbg_input`
- Battery upper cell voltage, PMIC ADC (uV)  
  `d=/sys/bus/iio/devices/iio:device0; echo $(( $(cat $d/in_voltage_pm8550b_vbat_sns_qbg_input) - $(cat $d/in_voltage_pm8550b_vbat_2s_mid_qbg_input) ))`
- Battery thermistor, PMIC ADC (mC)  
  `cat /sys/bus/iio/devices/iio:device0/in_temp_battery_temp_input`

**Charger and USB input**

- Charger status / fault flags (VPH UV, Buck OC, USB UV/OV, Die Temp Bad, ...)  
  `cat /sys/class/power_supply/pm8550b-charger/status_detailed`
- Charger online  
  `cat /sys/class/power_supply/pm8550b-charger/online`
- Charger input current (uA)  
  `cat /sys/bus/iio/devices/iio:device0/in_current_pm8550b_iin_fb_input`
- Charger charge current (uA)  
  `cat /sys/bus/iio/devices/iio:device0/in_current_pm8550b_ichg_fb_input`
- USB input voltage sense (uV)  
  `cat /sys/bus/iio/devices/iio:device0/in_voltage_pm8550b_usb_sns_v_div_16_input`
- USB-C input voltage / current (mV / mA)  
  `h=$(dirname $(grep -l '^tcpm_source_psy' /sys/class/hwmon/*/name)); cat $h/in0_input $h/curr1_input`

**SoC power rails (MAX34417 monitors; voltage is an instant sample, power is averaged, both refresh about every 2 s)**

- SoC rail VPH, main system rail (mV / uW)  
  `h=$(dirname $(grep -lx max34417_10 /sys/class/hwmon/*/name)); cat $h/in0_input $h/power1_input`
- SoC rail S1C (mV / uW)  
  `h=$(dirname $(grep -lx max34417_10 /sys/class/hwmon/*/name)); cat $h/in1_input $h/power2_input`
- SoC rail S3C (mV / uW)  
  `h=$(dirname $(grep -lx max34417_10 /sys/class/hwmon/*/name)); cat $h/in2_input $h/power3_input`
- SoC rail S6C (mV / uW)  
  `h=$(dirname $(grep -lx max34417_10 /sys/class/hwmon/*/name)); cat $h/in3_input $h/power4_input`
- SoC rail APC0, CPU cluster (mV / uW)  
  `h=$(dirname $(grep -lx max34417_12 /sys/class/hwmon/*/name)); cat $h/in0_input $h/power1_input`
- SoC rail APC2, CPU cluster (mV / uW)  
  `h=$(dirname $(grep -lx max34417_12 /sys/class/hwmon/*/name)); cat $h/in1_input $h/power2_input`
- SoC rail APC1, CPU cluster (mV / uW)  
  `h=$(dirname $(grep -lx max34417_12 /sys/class/hwmon/*/name)); cat $h/in2_input $h/power3_input`
- SoC rail NSP1, neural processor (mV / uW)  
  `h=$(dirname $(grep -lx max34417_12 /sys/class/hwmon/*/name)); cat $h/in3_input $h/power4_input`
- SoC rail GFX, GPU (mV / uW)  
  `h=$(dirname $(grep -lx max34417_1a /sys/class/hwmon/*/name)); cat $h/in0_input $h/power1_input`
- SoC rail NSP2, neural processor (mV / uW)  
  `h=$(dirname $(grep -lx max34417_1a /sys/class/hwmon/*/name)); cat $h/in1_input $h/power2_input`
- SoC rail BOB (mV / uW)  
  `h=$(dirname $(grep -lx max34417_1a /sys/class/hwmon/*/name)); cat $h/in2_input $h/power3_input`

**Battery current limit (BCL) and PMIC faults**

- BCL alarms, PMIC 1 (under-voltage)  
  `grep -H . $(dirname $(grep -lx 'c400000.spmi:pmic@1:sensor@4700' /sys/class/hwmon/*/name))/*_alarm`
- BCL alarms, PMIC 7 (over-current / under-voltage)  
  `grep -H . $(dirname $(grep -lx 'c400000.spmi:pmic@7:sensor@4700' /sys/class/hwmon/*/name))/*_alarm`
- BCL thresholds, PMIC 1 (mV)  
  `h=$(dirname $(grep -lx 'c400000.spmi:pmic@1:sensor@4700' /sys/class/hwmon/*/name)); grep -H . $h/in0_min $h/in0_lcrit $h/in0_enable`
- BCL thresholds, PMIC 7 (mA / mV)  
  `h=$(dirname $(grep -lx 'c400000.spmi:pmic@7:sensor@4700' /sys/class/hwmon/*/name)); grep -H . $h/curr1_max $h/curr1_crit $h/in0_min $h/in0_lcrit`
- BCL interrupt counts since boot (max-min / critical)  
  `grep -E 'max-min|critical' /proc/interrupts | awk '{s=0; for(i=2;i<NF-3;i++) s+=$i; print $1, $NF, s}'`
- Other PMIC fault interrupt counts (charger-error, vconn-oc, aicl-fail, temp-alarm)  
  `grep -E 'charger-error|vconn-oc|aicl-fail|temp-alarm' /proc/interrupts | awk '{s=0; for(i=2;i<NF-3;i++) s+=$i; print $1, $NF, s}'`
- PMIC power-on / power-off reason (current boot)  
  `journalctl -k -b 0 -o cat --grep qcom-pon`
- PMIC power-on / power-off reason (previous boot)  
  `journalctl -k -b -1 -o cat --grep qcom-pon`

**Temperatures**

- All thermal zones, name and temp (mC)  
  `paste <(cat /sys/class/thermal/thermal_zone*/type) <(cat /sys/class/thermal/thermal_zone*/temp)`
- One thermal zone by name, e.g. cpu7-middle-thermal (mC)  
  `cat $(dirname $(grep -lx cpu7-middle-thermal /sys/class/thermal/*/type))/temp`
- GPU temperature, gpuss-0 (mC)  
  `cat $(dirname $(grep -lx gpuss-0-thermal /sys/class/thermal/*/type))/temp`
- DDR memory temperature (mC)  
  `cat $(dirname $(grep -lx ddr-thermal /sys/class/thermal/*/type))/temp`
- PMIC die temperatures (mC)  
  `grep -H . /sys/bus/iio/devices/iio:device0/in_temp_*die_temp_input`
- Board thermistors: fan exhaust, heat sink fins, 40-pin connector, flash, Wi-Fi, nRF (mC)  
  `grep -H . /sys/bus/iio/devices/iio:device0/in_temp_pcba_*_input`
- Display thermistors, left / right (mC)  
  `grep -H . /sys/bus/iio/devices/iio:device0/in_temp_display_*_input`
- UFS storage temperature (mC)  
  `cat $(dirname $(grep -lx ufs /sys/class/hwmon/*/name))/temp1_input`
- Wi-Fi chip temperature (mC)  
  `cat $(dirname $(grep -lx ath12k_hwmon /sys/class/hwmon/*/name))/temp1_input`
- Fan speed (RPM)  
  `cat $(dirname $(grep -lx slg4ax46073v /sys/class/hwmon/*/name))/fan1_input`

**Clocks**

- CPU frequencies per core (kHz)  
  `grep -H . /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq`
- GPU frequency (Hz)  
  `cat /sys/class/devfreq/*gpu*/cur_freq`
