#!/bin/sh
# The bench phone must charge from this computer, never power it. USB-C role negotiation with the PC makes the phone
# the power source after reconnects (2026-10-28 down to 3 %, 2026-12-02 down to 5 %), so this swaps a
# phone that is the PC's USB device (data_role=device) while it gives power (power_role=source) to sink + device.
# source + host is left alone: that is the phone powering the LEAKCAM board on purpose (test113, relay box "phone").
# The swap holds only until the next USB reconnect, and the role also flips with no reconnect (adb track-devices never
# saw that, 2026-12-02), so every phone is checked every 30 s. Runs as the systemd user service phone-sink.service
# (README.txt).
while :; do
    for d in $(adb devices -l | awk 'NR > 1 && $2 == "device" && / usb:/ { print $1 }'); do
        roles=$(adb -s "$d" shell dumpsys usb | awk '/status=\{/,/role_combinations/' | grep -E "^ *(power|data)_role=")
        if echo "$roles" | grep -q "power_role=source" && echo "$roles" | grep -q "data_role=device"; then
            adb -s "$d" shell dumpsys usb set-port-roles port0 sink device >/dev/null
            echo "$(date -u +%FT%TZ) phone $d: power role source -> sink"
        fi
    done
    sleep 30
done
