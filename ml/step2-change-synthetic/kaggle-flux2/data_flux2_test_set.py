"""Make the FLUX.2 leak test set for Kaggle (ML.txt 4.18).

Two approved Nano Banana leaks per kind (the smallest area and the median one) from output/leaks: the scene shot
(-base), the Nano Banana leak (-nb) and its mask (-mask), named NN-<kind>-areaAAA-*.jpg. FLUX.2 paints into the
same masks, so the two models are judged on identical places.

  python3 data_flux2_test_set.py OUTDIR            # then: kaggle datasets create -p OUTDIR (needs dataset-metadata.json)
"""
import collections, os, re, shutil, sys

LEAKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output", "leaks")


def test_picks():
    """[(kind, area, file)]: the smallest and the median leak of each kind (the LoRA training set leaves them out)."""
    by = collections.defaultdict(list)
    for f in sorted(os.listdir(LEAKS)):
        m = re.match(r"nano-banana-leak-(\w+-[\w-]+?)-(\d{3})-.*area(\d+).*-b4\.jpg$", f)
        if m and not f.endswith(("-base.jpg", "-mask.jpg")):
            by[m.group(1)].append((int(m.group(3)), f))
    picks = []
    for kind, found in sorted(by.items()):
        found.sort()
        picks += [(kind, area, f) for area, f in (found[0], found[len(found) // 2])]
    return picks


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for n, (kind, area, f) in enumerate(test_picks(), 1):
        stem = os.path.join(out, f"{n:02d}-{kind}-area{area:03d}")
        src = os.path.join(LEAKS, f)
        shutil.copy(os.path.realpath(src.replace(".jpg", "-base.jpg")), stem + "-base.jpg")
        shutil.copy(src, stem + "-nb.jpg")
        shutil.copy(src.replace(".jpg", "-mask.jpg"), stem + "-mask.jpg")
        print(os.path.basename(stem), "<-", f)

if __name__ == "__main__":
    main()
