"""stand-ins for pythoncom/win32com so solidworks_mcp.py runs on Linux: a fake SolidWorks 2026"""
import os, sys, types, threading
pc = types.ModuleType('pythoncom')
class com_error(Exception): pass
pc.com_error = com_error; pc.VT_BYREF = 0x4000; pc.VT_I4 = 3; pc.VT_DISPATCH = 9; pc.VT_ARRAY = 0x2000; pc.VT_R8 = 5
pc.TKIND_DISPATCH = 4; pc.TKIND_INTERFACE = 3; pc.INVOKE_FUNC = 1; pc.INVOKE_PROPERTYGET = 2
pc.CoInitialize = lambda: setattr(threading.current_thread(), 'com', True)


class PyIDispatch:
    """the raw interface under a CDispatch"""
    def __init__(self, obj): self.obj = obj
class DynCDispatch:
    """win32com.client.dynamic.CDispatch, the base class: what objects handed out by a typed() object
    are; win32com.client.CDispatch derives from it. Callable (its default member)"""
    def __call__(self, *a): raise com_error('Member not found.')
    @property
    def _oleobj_(self): return PyIDispatch(self)
class CDispatch(DynCDispatch):
    pass


# sldworks.tlb: interfaces with their members; SolidWorks objects implement them as _real_<name>
class FuncDesc:
    def __init__(self, memid, invkind): self.memid, self.invkind = memid, invkind
class TypeAttr:
    def __init__(self, n): self.typekind, self.cFuncs = pc.TKIND_DISPATCH, n
class TypeInfo:
    def __init__(self, name, members):
        self.name = name
        self.members = dict(members, QueryInterface=pc.INVOKE_FUNC, Invoke=pc.INVOKE_FUNC)   # IDispatch's own
        self._names = list(self.members)
    def GetTypeAttr(self): return TypeAttr(len(self._names))
    def GetFuncDesc(self, i): return FuncDesc(i, self.members[self._names[i]])
    def GetNames(self, memid): return (self._names[memid],)
P, F = pc.INVOKE_PROPERTYGET, pc.INVOKE_FUNC
TLB = [TypeInfo('IMathUtility', {'CreateTransform': F}),
       TypeInfo('IInterference', {'Components': P, 'Volume': P, 'IsPossibleInterference': P,
                                  'GetInterferenceBody': F, 'IGetComponents': F}),
       TypeInfo('IBody2', {'GetBodyBox': F})]
class TypeLib:
    def GetTypeInfoCount(self): return len(TLB)
    def GetDocumentation(self, i): return (TLB[i].name, '', 0, None)
    def GetTypeInfo(self, i): return TLB[i]
pc.LoadTypeLib = lambda path: TypeLib() if path.endswith('sldworks.tlb') else (_ for _ in ()).throw(com_error('no tlb'))
class Typed(DynCDispatch):
    """dynamic.Dispatch(ole, name, None, typeinfo): the interface's members with their real kind"""
    def __init__(self, obj, ti): self.__dict__.update(_obj=obj, _ti=ti)
    def __getattr__(self, name):
        kind = self._ti.members.get(name)
        if kind is None:
            raise AttributeError(f'{self._ti.name}.{name}')
        v = getattr(self._obj, '_real_' + name)
        return v if kind == P else (lambda *a: v(*a))


class Transform(CDispatch):
    def __init__(self, data): self.ArrayData = data
class MathUtility(CDispatch):
    """late binding cannot call its methods (no type info), as on SolidWorks 2026"""
    def _real_CreateTransform(self, arr): return Transform(arr.value)
    def __getattr__(self, name): raise AttributeError(f'<unknown>.{name}')
class Body(DynCDispatch):
    def _real_GetBodyBox(self): return (-0.001, -0.0072, 0.002, 0.001, -0.00718, 0.003)
    def __getattr__(self, name): raise AttributeError(f'<unknown>.{name}')
class Comp(CDispatch):
    def __init__(self, n): self.Name2 = n
class Interference(CDispatch):
    """late binding reaches Volume, not the body"""
    Volume = _real_Volume = 1.46e-10
    def __init__(self, comps): self.Components = self._real_Components = comps
    def _real_GetInterferenceBody(self): return Body()
    def __getattr__(self, name): raise AttributeError(f'<unknown>.{name}')
class IDM(CDispatch):
    TreatCoincidenceAsInterference = True; IncludeMultibodyPartInterferences = True
    def GetInterferences(self):
        assert self.TreatCoincidenceAsInterference is False
        return (Interference((Comp('base-1'), Comp('camera-1'))),)
    def Done(self): pass
class Surface(CDispatch):
    """IsCylinder is a method; reading it as a property throws, as SolidWorks 2026 does"""
    def __init__(self): self._methods = set()
    def _FlagAsMethod(self, *names): self._methods.update(names)
    def __getattr__(self, name):
        if name == "IsCylinder" and name in self.__dict__.get("_methods", ()):
            return lambda: True
        raise com_error("The server threw an exception.")
class Variant:
    def __init__(self, vt, v): self.vt, self.value = vt, v
class Ext:
    def SaveAs(self, path, ver, opt, data, err, warn):
        assert threading.current_thread().com, 'COM call off the COM thread'
        assert isinstance(err, Variant) and isinstance(warn, Variant), 'late binding: [out] args are byref VARIANTs'
        open(path, 'wb').write(b'\x89PNG\r\n\x1a\nfake')
        return True
class Doc:
    Extension = Ext()
    Visible = True
    GetType = 1
    def GetTitle(self): return 'MIFA'
    def GetPathName(self): return r'C:\LEAKCAM\mechanical\pcb\MIFA.step'
    def ShowNamedView2(self, v, i): pass
    def ViewZoomtofit2(self): pass
    def ViewZoomTo2(self, x0, y0, z0, x1, y1, z1): self.zoom_box = (x0, y0, z0, x1, y1, z1)
    def AddComponent5(self, path, cfg_opt, cfg, use_cfg, cfg2, x, y, z):
        """like SolidWorks: None unless the part is loaded (opened) first"""
        name = os.path.splitext(os.path.basename(path))[0]
        if name not in APP.loaded:
            return None
        c = Comp(f'{name}-1'); c.Transform2 = Transform([1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, -0.033, -0.02])  # placed by its box centre
        self.comps.append(c)
        return c
class Win:
    def __init__(self, cls, text, parent=None): self.cls, self.text, self.parent = cls, text, parent
WINDOWS = []                                   # fake top-level and child windows (test hook App.ShowDialog)
SW_PID = 4242
class App(CDispatch):
    """test hook Close(): the user closed SolidWorks - like the real dead handle, a member read throws a
    com_error, and after _FlagAsMethod the call raises AttributeError('SldWorks.Application.34.<name>')"""
    Visible = False; ActiveDoc = None
    dead = False
    def __getattribute__(self, name):
        if not name.startswith('_') and name not in ('Close', 'dead') and object.__getattribute__(self, 'dead'):
            if name in object.__getattribute__(self, '__dict__').get('flagged', ()):
                raise AttributeError(f'SldWorks.Application.34.{name}')
            raise com_error('The RPC server is unavailable.')
        return object.__getattribute__(self, name)
    def _FlagAsMethod(self, name):
        self.__dict__.setdefault('flagged', set()).add(name)
    def Close(self): self.dead = True
    RevisionNumber = '34.0.0'
    GetMathUtility = MathUtility()                # SolidWorks 2026 late binding: a property
    TestSurface = Surface()
    hidden = ()
    def GetDocuments(self): return ((self.ActiveDoc,) if self.ActiveDoc else ()) + tuple(self.hidden)
    def LoadFile4(self, path, a, d, err): self.ActiveDoc = Doc(); return self.ActiveDoc
    def GetImportFileData(self, p): return None
    def GetExecutablePath(self): return r'C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS'
    def CloseAllDocuments(self, unsaved): self.ActiveDoc = None; self.hidden = (); return True
    def OpenAssembly(self):
        """test hook: an assembly window plus two parts loaded without a window"""
        a = Doc(); a.GetType = 2; a.GetTitle = lambda: 'fit'; a.InterferenceDetectionManager = IDM()
        h = Doc(); h.Visible = False
        self.ActiveDoc, self.hidden = a, (h, h)
    template = '/nonexistent/Assembly.asmdot'
    loaded = set()
    def GetUserPreferenceStringValue(self, i): return self.template
    def SetTemplate(self, t): self.template = t     # test hook
    def OpenDoc6(self, path, t, opt, cfg, err, warn):
        assert opt & 1, 'open without the silent option shows dialogs'
        d = Doc(); name = os.path.splitext(os.path.basename(path))[0]
        d.GetTitle = lambda: name; self.loaded.add(name); return d
    def NewDocument(self, tpl, a, b, c):
        a_ = Doc(); a_.GetType = 2; a_.comps = []; a_.GetTitle = lambda: 'Assem1'
        a_.GetComponents = lambda top: tuple(a_.comps); a_.EditRebuild3 = True   # a property under late binding
        self.ActiveDoc = a_; return a_
    def CloseDoc(self, title): return True
    def ShowDialog(self, title='SOLIDWORKS', text='Save changes?', buttons=('&Yes', 'No', 'Cancel')):
        """test hook: SolidWorks shows a modal dialog (it stays until a button is clicked)"""
        d = Win('#32770', title); WINDOWS.append(d)
        WINDOWS.append(Win('Static', text, d))
        for b in buttons: WINDOWS.append(Win('Button', b, d))
    def WaitDialog(self):
        """test hook: an API call blocked by a dialog, returns once it is gone"""
        import time
        while any(w.cls == '#32770' for w in WINDOWS): time.sleep(0.05)
        return 'dialog gone'


APP = None
def _dispatch_app(p):
    global APP
    APP = App(); return APP

wg = types.ModuleType('win32gui')
def _enum(cb, extra):
    for w in [w for w in WINDOWS if w.parent is None]:
        if cb(w, extra) is False: break
def _enum_children(h, cb, extra):
    for w in [w for w in WINDOWS if w.parent is h]:
        if cb(w, extra) is False: break
def _post(h, msg, a, b):
    d = h if h.parent is None else h.parent
    if (msg == 0x00F5 and h.cls == 'Button') or msg == 0x0010:        # BM_CLICK on a button, or WM_CLOSE
        WINDOWS[:] = [w for w in WINDOWS if w is not d and w.parent is not d]
wg.EnumWindows, wg.EnumChildWindows, wg.PostMessage = _enum, _enum_children, _post
wg.GetClassName = lambda h: h.cls; wg.GetWindowText = lambda h: h.text; wg.IsWindowVisible = lambda h: True
wc = types.ModuleType('win32con'); wc.BM_CLICK, wc.WM_CLOSE = 0x00F5, 0x0010
wp = types.ModuleType('win32process')
wp.EnumProcesses = lambda: (4, SW_PID, 77)
wp.GetModuleFileNameEx = lambda h, m: {SW_PID: r'C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe'}.get(h, r'C:\Windows\x.exe')
wp.GetWindowThreadProcessId = lambda h: (1, SW_PID)
wa = types.ModuleType('win32api'); wa.OpenProcess = lambda acc, inh, pid: pid
sys.modules.update({'win32gui': wg, 'win32con': wc, 'win32process': wp, 'win32api': wa})

client = types.ModuleType('win32com.client')
client.VARIANT = Variant; client.CDispatch = CDispatch
client.GetActiveObject = lambda p: (_ for _ in ()).throw(com_error()); client.Dispatch = _dispatch_app
dynamic = types.ModuleType('win32com.client.dynamic')
dynamic.CDispatch = DynCDispatch
def _dispatch(ole, name=None, create=None, typeinfo=None):
    assert isinstance(ole, PyIDispatch), 'dynamic.Dispatch needs the raw PyIDispatch'
    return Typed(ole.obj, typeinfo)
dynamic.Dispatch = _dispatch
gencache = types.ModuleType('win32com.client.gencache')
gencache.GetGeneratePath = lambda: os.environ['FAKE_GENPY']      # the test's stand-in gen_py folder
gencache.Rebuild = lambda verbose=1: open(os.path.join(os.environ['FAKE_GENPY'], 'rebuilt'), 'w').close()
client.dynamic, client.gencache = dynamic, gencache
w = types.ModuleType('win32com'); w.client = client
sys.modules.update({'pythoncom': pc, 'win32com': w, 'win32com.client': client,
                    'win32com.client.dynamic': dynamic, 'win32com.client.gencache': gencache})
