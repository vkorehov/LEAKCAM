"""The unattended daylight runs of test166 in one table (daylight.sh rebuilds daylight/summary.md after each run).

Measured from the pictures, not taken from the logs: all of a run's pictures of one camera over the same area, without
every block any of them was metered without (the window). The logs of 2026-12-22 up to 14:00 local measured each picture
without its own lamp= blocks, so the rules' without the window and the net's with it: not comparable.
"""
import glob
import os
import re
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "daylight")
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(REPO, "tools", "test-runner"), os.path.join(REPO, "tools", "power-bringup")]
from pictures import lamp_bits, measure, shot_fields   # noqa: E402

NAME = re.compile(r"round(\d)-net(\d)-cam(\d)[^/]*\.jpg$")   # the sample sets (roundN-set-) are not in the table


def one(job):
    path, skip = job
    return path, measure(path, skip), shot_fields(open(path[:-4] + ".shot").read())


def main():
    runs, jobs = {}, []
    for log in sorted(glob.glob(os.path.join(D, "*.log"))):
        text = open(log, errors="replace").read()
        if "CHECK " not in text:
            continue                         # stopped before its end: no whole set of pictures
        run = os.path.basename(log)[:-4]
        runs[run] = len(re.findall("CHECK FAIL", text))
        skip = {}
        found = [(p, NAME.search(p)) for p in sorted(glob.glob(os.path.join(D, run + "-pictures", "*.jpg")))]
        found = [(p, m) for p, m in found if m]
        for p, m in found:
            skip[m[3]] = skip.get(m[3], 0) | lamp_bits(p)
        jobs += [(p, skip[m[3]]) for p, m in found]
    cells = {}
    with ProcessPoolExecutor(4) as pool:
        for path, v, s in pool.map(one, jobs):
            m = NAME.search(path)
            run = os.path.basename(os.path.dirname(path))[:-len("-pictures")]
            cells.setdefault((run, m[3], m[2]), []).append((v, s))
    print("# test166 daylight runs\n")
    print("Rebuilt by daylight_summary.py after every run, from the pictures: the room without the window blocks, the "
          "same area for all of a camera's pictures. netctl 0 = the rules, 2 = the net sets the LEDs only,\n3 = net metering + LEDs, 7 = + light kinds."
          "\nPer cell, the mean of the rounds: brightness / noise / edge / R:G / B:G / burnt out % of the whole picture / "
          "exposure ms x gain / LEDs.\n")
    print("| Run (UTC) | failed checks | cam | netctl 0 | netctl 2 | netctl 3 | netctl 7 |\n|---|---|---|---|---|---|---|")
    for run, fails in runs.items():
        for cam in "01":
            row = []
            for n in "0237":
                c = cells.get((run, cam, n))
                if not c:
                    row.append("")
                    continue

                def avg(q):
                    return statistics.mean(v[q] for v, _ in c)
                ms = statistics.mean(s["time"] * s["gain"] for _, s in c)
                on = sum(s["led"] > 0 for _, s in c)
                row.append(f"{avg('mean'):.0f} / {avg('noise'):.2f} / {avg('edge'):.1f} / {avg('rg'):.2f} / "
                           f"{avg('bg'):.2f} / {100 * avg('halo'):.1f} / {ms:.0f} / {on} of {len(c)}")
            print(f"| {run} | {fails} | {cam} | " + " | ".join(row) + " |")


if __name__ == "__main__":
    main()
