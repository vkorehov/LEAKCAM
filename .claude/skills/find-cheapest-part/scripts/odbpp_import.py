"""designator -> {x, y, px, py (pad centroid), side} from an ODB++ tgz, for cross-checks."""
import sys, os
sys.path.insert(0, os.path.expanduser('~/.claude/skills/analyze-altium-pcb/scripts'))
from odbpp import Odb
def load_odb(path):
    o = Odb(path); out = {}
    for c in o.comps:
        xs = [p['x'] for p in c['pins']] or [c['x']]; ys = [p['y'] for p in c['pins']] or [c['y']]
        out[c['desig']] = {'x': c['x'], 'y': c['y'], 'px': sum(xs)/len(xs), 'py': sum(ys)/len(ys), 'side': c['side'],
                           'x0': min(xs), 'x1': max(xs), 'y0': min(ys), 'y1': max(ys)}
    return out
