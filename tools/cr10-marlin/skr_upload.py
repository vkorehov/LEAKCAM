# Send firmware.bin to the SKR's SD card over USB (Marlin BINARY_FILE_TRANSFER) and reboot into the bootloader.
# Usage: python skr_upload.py COM4 path\firmware.bin
import sys, time, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import MarlinBinaryProtocol as M
port, src = sys.argv[1], sys.argv[2]
p = M.Protocol(port, 115200, 512, 0.0, 1000)
p.connect()
ft = M.FileTransferProtocol(p)
ok = ft.copy(src, 'firmware.bin', False, False)
p.disconnect()
time.sleep(1)
p.send_ascii('M21')
if ok:
    print('transfer ok, rebooting to flash'); p.send_ascii('M997', True)
else:
    print('TRANSFER FAILED')
p.shutdown()
sys.exit(0 if ok else 1)
