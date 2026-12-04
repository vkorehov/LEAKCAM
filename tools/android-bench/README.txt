Android bench phone: charging over USB from this computer

When the bench phone is on a USB cable to the PC, USB-C role negotiation can make the phone the power source: it
powers the PC and runs down (2026-10-28 to 3 %, 2026-12-02 to 5 %) while adb and MTP still work. The fix is a role
swap, which holds only until the next USB reconnect:
    adb shell dumpsys usb set-port-roles port0 sink device
phone_sink.sh checks every 30 s and swaps every USB-attached phone that is the PC's device (data_role=device) and the power
source. It leaves source + host alone: then the phone powers the LEAKCAM board on purpose (test113, relay box).

Installed as a systemd user service (once per machine):
    ln -sf ~/k230d-hw/LEAKCAM/tools/android-bench/phone-sink.service ~/.config/systemd/user/
    systemctl --user daemon-reload && systemctl --user enable --now phone-sink.service
Check: systemctl --user is-active phone-sink (this VM keeps no user journal, so its swap lines are not stored); role: adb shell cat /sys/class/typec/port0/power_role
