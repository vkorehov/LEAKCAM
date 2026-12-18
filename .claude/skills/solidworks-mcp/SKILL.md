---
name: solidworks-mcp
description: Fix and use the LEAKCAM SolidWorks 2026 MCP server (tools/solidworks-mcp in ~/k230d-hw/LEAKCAM, Streamable HTTP on the Windows PC 192.168.1.131:8000/mcp) - the fix loop for server bugs with a fake-COM test harness that runs on Linux, how to restart, and the SolidWorks 2026 COM quirks (properties vs methods, sketch-plane mapping, boss/cut directions, templates) learned by modelling the LEAKCAM base. Use when a solidworks-mcp tool errors, when changing the server, or before modelling in SolidWorks through it. Also the resonance (frequency) study method for printed parts: knock test by microphone, Simulation API, variants from one script.
---

# SolidWorks MCP: fix loop and SolidWorks API notes

## 1. A tool fails: fix the server first

Rule: a failure caused by the server's own code is fixed in the server before the task goes on
(memory `fix-mcp-errors-first`). No run_python workarounds that the next session repeats.

1. Read the traceback: a path inside `solidworks_mcp.py` means a server bug; a SolidWorks error
   code or `None` from an API call means SolidWorks or its settings (still: make the server report
   it clearly, as `open_document` names a missing default template).
2. Save the user's work first if a model is open: `save_as` to
   `C:\hw\LEAKCAM\mechanical\enclosure\<name>.SLDPRT` (restarting the server does not close
   SolidWorks, but be safe).
3. Fix `~/k230d-hw/LEAKCAM/tools/solidworks-mcp/solidworks_mcp.py`.
4. Teach the fake: make `scripts/fakecom.py` behave like the real SolidWorks did, add a check to
   `scripts/test_server.py`, run it (below). A fake that differs from SolidWorks is how the first
   two bugs got through.
5. Commit, push, then call the `restart` tool yourself (never ask the user): a one-off Windows
   scheduled task (`solidworks-mcp-restart`, bat in %TEMP%) ends only this server's own
   python/py/cmd pids after ~3 s and opens `start.bat` in a new console, which pulls the repo and
   pip-installs requirements.txt first. SolidWorks and its documents stay open. Back in ~10 s; the
   client reconnects by itself (verified 2026-10-28). Only if the server is down or the COM thread
   is stuck for good does the user restart start.bat by hand.

## 2. Test harness (Linux, no SolidWorks)

```bash
V=/tmp/claude-1000/<session scratchpad>/mcpenv          # any throwaway venv
python3 -m venv $V && $V/bin/pip install -q "mcp>=2.3,<3"
$V/bin/python ~/.claude/skills/solidworks-mcp/scripts/test_server.py ~/k230d-hw/LEAKCAM/tools/solidworks-mcp
```

It stubs `pythoncom`/`win32com` (fake SolidWorks 2026, asserts every COM call runs on the COM
thread), starts the real server on a free port, calls every tool over Streamable HTTP, and checks
that a foreign Host header gets 421. Stop test servers by PID, never `pkill -f` a pattern that
also matches your own shell's command line.

## 3. Server facts

- MCP SDK 2.x (`MCPServer`, protocol 2026-07-28), not 1.x: on the legacy protocol Claude Code closed
  the connection when the PC slept, used up its 13 reconnects within the hour and never came back
  ("ENETUNREACH", "Reconnect gave up"); orac-mcp, on the new protocol, stayed up (2026-10-28).
  Tools use the server's `@tool()`, not `@mcp.tool()`: 2.x hides the text of any exception but
  `ToolError`. start.bat pip-installs requirements.txt after the pull.
- Streamable HTTP only, `/mcp`; client: `claude mcp add --transport http solidworks-mcp http://192.168.1.131:8000/mcp`.
  A 404 in `/mcp` output is the client's OAuth discovery probe: harmless.
- The MCP library's DNS-rebinding guard only accepts localhost; the server allows this PC's names
  (hostname, getaddrinfo, default-route IP) plus `--allow-host`. LAN access failing with 421 means
  a missing name.
- All COM goes through one thread (`await com(fn)`); never touch SolidWorks objects elsewhere.
  Tools are `async` and await it: a sync tool blocks FastMCP's event loop, and during a long call
  (31 s assembly build) Claude Code's tools/list after a reconnect timed out at 30 s and the client
  dropped the server ("Received a response for an unknown message ID"). Client log:
  `~/.cache/claude-cli-nodejs/<cwd>/mcp-logs-solidworks-mcp/*.jsonl`.
- `run_python` has a time limit (`timeout`, default 120 s waiting, 900 s as a job) and the `stop` tool ends a
  running one at once; both stop it between two lines of its code (a SolidWorks call in progress finishes first).
  Never walk the MIFA board's faces in a loop (~2000 bodies: a loop over its faces held SolidWorks 20 minutes,
  2026-10-14); leave it out of face searches.
- One COM call at a time. A call that finds the COM thread busy waits `--busy-wait` (20 s), then fails
  naming what holds it; the `status` tool answers without COM. A call that never returns (a modal
  dialog in SolidWorks, a loop over thousands of bodies) keeps holding it after the client gave up:
  ask the user to close the dialog, or call `restart` (it needs no COM). Keep run_python calls short; big loops
  (MIFA has ~2000 bodies, opening MIFA.SLDPRT alone takes a minute or more) run as background jobs:
  `run_python(code, wait=False)` -> job id, `job(id)` -> output so far / finished.
- Dialogs: a SolidWorks dialog shown by an API call (an open or save without the silent option, an
  import question) holds the COM thread until clicked. `status` names it (title, text, buttons) from
  the window list (no COM), `dismiss_dialog(button="Cancel")` presses a button or closes it. Silent
  options: OpenDoc6 options 1, Extension.SaveAs options 1; SaveAs3's 2 is *copy*, not silent (that
  hung and then crashed SolidWorks on 2026-10-12). Use `import_part(step, sldprt)` and
  `new_assembly(parts, sldasm)` (parts at the origin, positions kept) instead of hand-written code.
  AddComponent5 puts the component's bounding-box CENTRE at the given point: set
  component.Transform2 = transform(identity, [0, 0, 0]) afterwards to place it by its origin.
- A hang: `status` (and `stop`, when it cannot end the call) shows where the COM thread is, innermost last:
  the run_python line and the calls under it. Every call's start/end/duration, errors and run_python
  output go to `solidworks_mcp.log` next to the server (C:\hw\LEAKCAM\tools\solidworks-mcp; read it with any
  run_python, or locally on the PC when the COM thread is stuck). 2026-10-20: a job sat 48 min in one call
  after adding a feature to MIFA (stale IBody2 objects from before the feature, suspected) and nothing
  told where. Never reuse body objects fetched before a feature was added; fetch them again.
- Autostart: `SolidWorks MCP.lnk` (start.bat, minimized) in the user's Startup folder since 2026-11-03.
- SolidWorks 2026 only: ProgID `SldWorks.Application.34`, revision `34.x` (the PC runs 34.4.1).

## 4. SolidWorks 2026 COM quirks (late binding)

- Zero-argument members are often properties already read: `RevisionNumber`, `GetMathUtility`,
  `GetTitle` (sometimes), `feature.GetFaces`, `face.GetBox`, `feature.Name`, `GetTypeName2`.
  `get(obj, "Name")` handles both; a COM object that came back is itself callable (default
  member) and must not be called.
- `[out]` longs: `byref_int()`; Nothing arguments: `nothing()`.
- Objects that publish no type info (MathUtility, Interference, bodies handed out by them) hide
  members from late binding: `<unknown>.Name` although the member exists. Do not guess names or
  work around it: `typed(obj, "IInterference")` gives it the interface's type info from sldworks.tlb
  (still late-bound, `dynamic.Dispatch(raw PyIDispatch, name, None, typeinfo)`), `members("IInterference")`
  lists the real names. The interference body: `IInterference.GetInterferenceBody()` (IBody2).
  `transform(r9, t3)` builds a MathTransform (component.Transform2 = ...).
- Never generate sldworks.tlb with makepy/gencache (EnsureModule, EnsureDispatch): once its wrapper is
  in win32com's shared gen_py cache, every SolidWorks object comes out early-bound in every process,
  `[out]` arguments become return tuples and `byref_int()` fails ("int() argument ... not 'VARIANT'").
  The server deletes such a wrapper at start. Objects from typed() calls are
  `win32com.client.dynamic.CDispatch` (the base class, not `win32com.client.CDispatch`).
- Assemblies: `interference()` tool; `close_all()` before opening the next document (one window at
  a time: the MIFA board loads ~280 sub-documents). Insert parts saved as SLDPRT (AddComponent5
  with a STEP path returns None): `pcb\MIFA.SLDPRT`, `camera\Arducam_B0370_OV5647_M12.SLDPRT`.
- `sketch.ModelToSketchTransform` throws "The server threw an exception": use the fixed mappings
  below instead. `Extension.CreateMassProperty` is "Member not found" (volume: not needed so far).
- Units are metres. Planes are the English names ("Top Plane", "Front Plane", "Right Plane").
- Top Plane sketch `(x, y)` is model `(X, -Z)`; the plane's normal is +Y.
- `FeatureExtrusion3(Sd, Flip, Dir, T1, T2, D1, D2, ...)`: `Dir` (third) reverses a boss, `Flip` is
  the cut side only. Two-direction boss: D1 along +normal.
- `FeatureCut4(...)`: the first direction goes AGAINST the sketch normal (down from the Top Plane),
  D2 with the normal. Start offset `T0 = 3` goes along the normal (e.g. from Y = 1.6 upwards with
  `Dir = True`). A cut from the Front Plane with a start offset returned `None`: sketch on the
  plane the feature is extruded from instead. A cut starting BELOW the Top Plane: `T0 = 3`, start offset d,
  `FlipStartOffset` (27th argument) `True`, first direction down (e.g. the lens hole from Y -12.38
  through the floor) - verified.
- Sketch with `SketchManager.AddToDB = True` (no snapping), off afterwards.
- After every feature, check it: the min/max of its faces' `GetBox` against the intended
  coordinates. That is how the wrong directions were caught before building on them.
- A STEP/IGES import (`LoadFile4` with `GetImportFileData`) builds on the default part/assembly
  templates; a template path that no longer exists fails with the generic error 1. On this PC the
  2019 paths were stale; fixed to `SOLIDWORKS 2026\templates\MBD\...` and `data\templates\iso.drwdot`.
- `sw.CloseDoc(title)` closes without saving; `CloseAllDocuments(True)` closes everything.
- An assembly's stored component positions, unchanged by mates against rebuilt parts: set "rebuild assembly on
  load" to never first (`sw.SetUserPreferenceIntegerValue(81, 1)`, swPerformanceAssemRebuildOnLoad; read the old
  value and set it back after), open, read `Transform2`. An older version comes out of git on the PC with
  `git show HEAD:<path>` piped into `git lfs smudge`. Opening with view-only (option 4) lists no components.
  Check component boxes against the enclosure before re-mating: mate_fit takes the positions it finds as design
  (2026-12-17: fit.SLDASM had no mates and the cover, cradle, cells, board, a strip and two clamps out of place).
- Fillet on given edges: `SelectByID2("", "EDGE", x, y, z, ...)` picks whatever edge is nearest along the view ray,
  often the wrong one. Find the edges by their end points instead (`typed(body, "IBody2").GetEdges()`,
  `GetCurveParams2()[:6]`, compared rounded on both sides), select each with `typed(edge, "IEntity").Select4(True,
  None)` (`nothing()` is refused there), then `FeatureManager.FeatureFillet3(195, r, 0, 0, 0, 0, 0)`. Used for the
  cradle foot fillet, build_cover.py (2026-12-18).
- Closest distance between two components (true clearance, not mate_fit's plane-to-plane gap):
  `model.ClosestDistance(comp1, comp2, p1, p2)` with `p1 = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)`
  (same for p2); metres, p1.value the point on comp1.

## 5. LEAKCAM models on the PC

`C:\hw\LEAKCAM\mechanical`: `pcb\MIFA.step` (main board assembly, 236 parts; board x 24.0-60.5,
y 0-65, top face z 0, 1.6 thick), `pcb\LEDS.step` (one LED strip), `camera\Arducam_B0370_OV5647_M12.step`
(Pi v1.3 format 25 x 23.9 mm board with an M12 holder; its lens is not the 222 degree one, see
`camera\README.md`) and its `.SLDPRT`, `pcb\MIFA.SLDPRT` (the board as one multibody part), `models\*.step` (single-part models the user attaches in Altium: keep), `enclosure\base.SLDPRT` (the base).

Git on the PC works through run_python (the server disables git's login prompts: a GitHub popup
once held the COM thread for good; pushing needs credentials stored by one interactive `git push`
the user runs in `C:\hw\LEAKCAM`): `subprocess.run(["git", "-C", r"C:\hw\LEAKCAM", "pull", "--ff-only"])`
(git is on PATH there). Pull before opening changed files; commit/push only when the user asks.

## Docs stay true (user rule, 2026-11-18)

Any wrong, stale or unclear statement met in a README, TODO, doc or code comment (pin maps, positions, sizes,
versions) is checked against the source (netlist, ODB++, STEP, code) and fixed at once in the same session; never only
reported. Example: a README had the Hall sensor on IO29 and the beeper on IO11; the netlist says IO11 (HALL_IN) and
GPIO22 (BUZZ).

## STL export: clear the selection first (2026-11-20)

`Extension.SaveAs(path.STL, ...)` exports only the SELECTED entities when something is selected: after a chamfer
built from selected edges, the cat-feeder disc's STL came out as just the bevel (43 x 1.4 x 55 mm). Call
`model.ClearSelection2(True)` before every STL export and check the STL size / bounding box afterwards. Also close any
assembly first: with an assembly active the export writes one STL per component.

## 6. Resonance (frequency) study of a printed part (cat-feeder deck, 2026-11-28)

When a part rings, rattles or "acts like a sounding board": measure first, then simulate, then change the shape.
Worked example, numbers and the reusable code: `~/cat-feeder/mechanical/study/` (`FREQ.txt (cat-feeder repo root)`, `cwlib.py`,
`cwrun.py`, `modal_fem.py`).

**1. Measure on the real thing before simulating** (the bench PC's microphone, `arecord -D plughw:0,0`):
- a speed sweep of the exciter (motor): level and tones per speed; tones that stay at fixed Hz whatever the speed are
  the structure's, tones at multiples of the speed are the drive's;
- a knock test per part (the user knocks, 10 s takes): filter the mains hum (< 150 Hz) out, then per knock the
  ring's length (time to 1/10) and its tones. **The ring's length does not depend on how hard the knock was**: the
  part that rings 10x longer is the sounding board. Knock strength differs: never compare levels between takes.

**2. The comparison must be the SAME design with and without the change.** Build the variants from the one model
script with switches (`NEW_RIBS`, `HONEYCOMB` in build_feeder.py), never "the old part file" against "the new one":
the repo's SLDPRT can be an older design (it was: 67 g against 98 g, the "ribs lowered mode 1" result was false).
Check mass and bounding box of both before comparing.

**3. Boundary conditions decide the answer.** Free-free (no fixtures: 6 modes at 0 Hz first) is only a check of the
solver and of the bare part. Judge a change with the part held where it is screwed in the product, and with the
heavy things it carries (motor, cell). A bare free plate's first mode is a twist: open ribs do not resist a twist
and add mass at the corners; closed sections, diagonal or hexagonal ribs and the mating part do.

**4. A mode's amplitude is arbitrary: compare MAGNITUDES with a push and a shake** (user 2026-11-28: "dont compare
just freq. compare magnitude"). A frequency study gives tones and shapes only. Helpers in the project's
mechanical/study/cwrun.py:
- `push_study`: static study (type 0), the same fixture, 1 N on ONE small face at the exciter's seat
  (`lrm.AddForce(0, faces, plane_feature, err)`, then `get(fo, "ForceBeginEdit")`, `fo.Unit = 0`,
  `fo.SetForceComponentValues(False, False, True, 0, 0, newtons)` = normal to the plane, `get(fo, "ForceEndEdit")`).
  Result in um/N at the seat. `GetTranslationalDisplacement(step, Nothing, units, err)`: units 0 = mm, 2 = m.
- `shake_study`: harmonic study = `CreateNewStudy3(name, 8, 1, err)` (8 linear dynamic, third argument the
  sub-option: 1 harmonic), the same fixture and force, `DynamicStudyOptions` (`SetFrequencyOption2(0, modes)`,
  properties `HarmonicFrequencyUnits = 1` (Hz), `HarmonicFrequencyLowerLimit`, `...UpperLimit`, `HarmonicNoOfPoints`).
  **Damping must be defined or the solver stops with a popup "damping is not defined"**: `DampingOptions.DampingType
  = 1` + `SetRayleighDampingCoefficients(alpha, beta)` reads back (`GetRayleighDampingCoefficients(out, out)`); modal
  `SetDampingRatios` did not read back. Say that the damping is ASSUMED (2 % used for printed ABS). Result:
  `res.GetDisplacementComponentForAllStepsAtNode(1, node, Nothing, 2, err)` -> [step, Hz, value] per step: the
  response curve of a node; its low-frequency end must equal the static push (it did: 16.2 against 16.3 um/N).
  Slow: 151 steps took ~10 min for 52 000 nodes (the solver's window shows "Stress calculation, step n of 151").
- Log peaks only, write the curves to a CSV on the PC: a printed curve floods the context.

**5. The same fixture on every variant, one body.** A rule like "every face near the axis" also catches the ends
of new ribs that reach there (18 -> 20 -> 30 faces held: not the same test). Select by surface type
(`get(get(f, "GetSurface"), "IsCylinder")`, `CylinderParams` = origin, axis, radius) and log what was held.
Count the bodies before a study (`m.GetBodies2(0, True)`): a 0.05 g sliver left by a cut as a second body made
RunAnalysis return 19.

**6. Popups are mine to close.** `status` / `dismiss_dialog` see SolidWorks' own dialogs only. A solver window or
a popup of another process: list the desktop's windows from a one-off scheduled task in the user's session
(`schtasks /create ... /it` running a PowerShell EnumWindows script that writes a file; ssh cannot see the
desktop), click by PostMessage BM_CLICK. A long RunAnalysis with the solver's progress window open is not a hang.

**7. Read the shape as numbers, not from the picture.** Plate nodes' out-of-plane displacement binned on a 10 mm
grid, scaled to +-9 (`cwrun.py`): corners with alternating signs = twist; one end against the rest = flap. I placed
two ribs on a wrong reading of a picture and had to take them out.

**The SolidWorks Simulation API through run_python** (`exec(open(r"C:\hw\feeder_try\study\cwlib.py").read())`):
- licence: a refused solve is `RunAnalysis` 22 (authorization failed) at once; the fix was the licence order in the
  SolidNetWork License Manager client **and Apply** (user). A static study was never refused.
- `sw.LoadAddIn(cosworks.dll)` after every SolidWorks start (`GetAddInObject` returns None without it);
  `cw.ActiveDoc.StudyManager.CreateNewStudy3(name, 1 frequency / 0 static, 0 solid, err)`; err 2 = the name exists
  (studies stay in an open document: `GetStudy(i)`).
- zero-argument members are properties: `get(st, "RunAnalysis")`, `get(plot, "ActivatePlot")`, `get(body, "GetFaces")`.
- material: `SolidManager.GetComponentAt(0).GetSolidBodyAt(0).SetLibraryMaterial(<solidworks materials.sldmat>, "ABS")`.
- fixture: `lrm.AddRestraint(0, VARIANT(VT_ARRAY | VT_VARIANT, [faces]), VARIANT(VT_DISPATCH, None), err)`; a
  dispatch array, `None` or `nothing()` fail ("Type mismatch", "The server threw an exception"). Pick faces by
  their box (`get(face, "GetBox")`, metres); coplanar faces that touch are ONE face (the chamber's top with its flange).
- mesh: the same size for every variant (`st.CreateMesh(0, 4.078, 0.204)`), the default differs per part.
- results: `res.GetResonantFrequencies(err)` -> per mode [number, rad/s, Hz, period];
  `mesh.GetNodes` -> [id, x, y, z]; `res.GetTranslationalDisplacement(mode, Nothing, 0, err)` -> [id, ux, uy, uz, ures].
- animation: no export in the API. Frames: `plot.ShowDeformedPlot(True, 2, scale, True)`, `get(plot, "ActivatePlot")`,
  `model.GraphicsRedraw2()`, `model.SaveBMP(...)` with scale = A sin(phase); re-activate after every scale or the
  view does not change. BMPs over scp, a GIF with PIL.
- never print big job output: redirect the build script's `print` into a log file on the PC and read that with ssh
  (`job(id)` returns everything every time it is called).

**Without the licence**: `modal_fem.py` (cadquery-ocp STEP read, fTetWild mesh, scikit-fem, scipy eigsh; no gmsh
wheel for aarch64) agreed with SolidWorks within 0.7 % on free-free modes; a full run takes ~11 min.

**A Simulation run that never ends and uses no CPU (2026-11-29, 100 min lost):** the solver is its own process
(`dstar.exe`); its error boxes (title "Simulation") block RunAnalysis for ever and `status` cannot see them, nor can
an ssh session (no desktop). Press and log them from the user's session: `ssh home "schtasks /run /tn feeder-dstar-ok"`
(C:\hw\feeder_try\dstar_ok.py, text appended to dstar_ok.txt); run it every 30 s while a study runs. The cause then:
"matrices not positive definite" = a free body (the pinion touched nothing). Before an assembly study list the
touching pairs (InterferenceDetectionManager, TreatCoincidenceAsInterference) and suppress or fix any part that
touches nothing, adding its weight elsewhere. `stop` does not end a job whose step catches the exception: kill
dstar by its recorded PID. Solver choice: `options.SolverType = 7` (Intel direct sparse; enum from cosworks.tlb).
