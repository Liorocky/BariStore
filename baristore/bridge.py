"""The a-Shell bridge (1.5.0, the owner's S1): BariStore runs inside a-Shell's
own process, so Python reaches the web view that shows the page, while
BariStore runs, and puts back what it changed as it quits. The screen's
edge is the page's own swipe (nav.js): WebKit's are off in every web view
it holds (alpha.3's native one at a tab's home showed the exit screen up to
a second late). Read in holzschu/a-shell (master, 2026-12-15) and WebKit:

* a-Shell's history entries before the page's are cleared as the page comes
  (WKBackForwardList's _clear, WebKit's own, which keeps the current entry):
  the exit screen's is then the first, and a-Shell's swipe at its edge goes
  to the terminal (ContentView.swift:1204-1211). WebKit's swipes are turned
  off as each web view is taken, and back on as the bridge puts back.

* The browser is one WKWebView per window, SceneDelegate's `webView` ("The
  WkWebView used for browsing", SceneDelegate.swift:5352).
* The "a-Shell navigator" bar (a SwiftUI NavigationView, its four buttons)
  is hidden, the owner's S6; SwiftUI may show it again, so the page asks for
  it again when its size changes, a few times at most.
* "hideWebView", a-Shell's own notification (ContentView.swift:1523-1528),
  takes every window back to its terminal (M19, S20). On an iPhone a-Shell
  sizes its web view at each keyboard notification (ContentView.swift:
  1440-1535) and never after a turn: the bridge posts a "UIKeyboardWillHide
  Notification" with no userInfo then, which it takes as a keyboard closing
  (the page's usual place, either way up) and WebKit and a-Shell's other
  observers ignore (`relayout`).
* SwiftUI animates its own keyboard safe area while the web view shows,
  a-Shell's frame follows at once: the page started low and slid up as the
  keyboard closed; and WebKit insets its scroll view for the keyboard, so it
  pans the page up to a field. On an iPhone, while BariStore runs, SwiftUI's
  hosting view answers keyboardWillShow/HideWithNotification: and WebKit's
  scroll views UIScrollView's _adjustForAutomaticKeyboardInfo:animated:
  lastAdjustment: (WKWebViewIOS.mm, _keyboardChangedWithInfo) with nothing,
  where iOS has them (`_keyboard_off`, logged).
* On an iPhone a-Shell runs an ashell:// link's command after the command
  running in that window (SceneDelegate.swift:5671-5697, scene:
  openURLContexts:): BariStore's own, so the link waits for BariStore to
  quit. While BariStore runs, that method's implementation is replaced by
  one of ours that takes BariStore's links to the store at once and hands
  every other URL to a-Shell's own (S28; `catch_links`, `links.py`).
* iPad windows are scenes: one is brought in front and another closed by
  UIApplication's own requests (S29).

Public calls but one (_clear, looked for first): the Objective-C runtime (objc_getClass, sel_registerName,
objc_msgSend, class_getInstanceVariable, object_getIvar, class_getInstanceMethod, method_getImplementation,
method_setImplementation, class_getName, class_getSuperclass, class_addMethod, method_getTypeEncoding), NSInvocation and
performSelectorOnMainThread:withObject:waitUntilDone: (UIKit and WebKit are
changed on the main thread only, and WebKit read there too, through an
NSPredicate that answers yes or no) and NSNotificationCenter. Only that one
implementation calls back into Python, on an iPhone while BariStore runs
(it never waits for the main thread, and falls back to a-Shell's own at
anything it does not know); `stop` puts a-Shell's own back as its first
step: nothing of BariStore's is left in a-Shell once it quits. Each step is
checked; one that fails undoes what was done.
Off a device (Linux, the tests) there is no runtime and the bridge does
nothing. iOS keeps its system libraries in the shared cache, not as files:
the runtime is opened, never looked for on disk (alpha.1 looked, so it never
started). Untested on a device until the owner says so."""

import contextlib
import ctypes
import queue
import threading

from . import ashell, links
from .log import line as log

MAIN_WAIT = 3.0         # seconds a call on the main thread may take; later, the bridge is let go
KEYBOARD_ANSWERS = ("keyboardWillShowWithNotification:", "keyboardWillHideWithNotification:")    # SwiftUI's hosting view
KEYBOARD_INSET = "_adjustForAutomaticKeyboardInfo:animated:lastAdjustment:"     # UIScrollView's, which WebKit calls
NAV_AGAIN = 6           # how many times the navigator bar is hidden again (SwiftUI showing it each time)

_id, _sel, _bool, _long, _ulong = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool, ctypes.c_long,
                                    ctypes.c_ulong)
_imp = ctypes.CFUNCTYPE(None, _id, _id, _id, _id)      # scene:openURLContexts: (self, _cmd, scene, contexts)
# The callbacks made, for good: a call may be running on the main thread as one is put back. Kept on ctypes, which
# outlives an update's restart (launcher.py lets BariStore's own modules go).
_kept = vars(ctypes).setdefault("_baristore_imps", [])


class Missing(Exception):
    """What the bridge needs is not there (a class, a method, the web view)."""


class Runtime:
    """The Objective-C runtime, through ctypes. Each message is sent with its
    own prototype (arm64 needs the exact one)."""

    FRAMEWORKS = ("/System/Library/Frameworks/Foundation.framework/Foundation",
                  "/System/Library/Frameworks/UIKit.framework/UIKit",
                  "/System/Library/Frameworks/WebKit.framework/WebKit")

    def __init__(self):
        self.objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        for path in self.FRAMEWORKS:
            ctypes.CDLL(path)
        o = self.objc
        o.objc_getClass.restype, o.objc_getClass.argtypes = _id, [ctypes.c_char_p]
        o.sel_registerName.restype, o.sel_registerName.argtypes = _sel, [ctypes.c_char_p]
        o.object_getClass.restype, o.object_getClass.argtypes = _id, [_id]
        o.class_getInstanceVariable.restype, o.class_getInstanceVariable.argtypes = _id, [_id, ctypes.c_char_p]
        o.object_getIvar.restype, o.object_getIvar.argtypes = _id, [_id, _id]
        o.class_getInstanceMethod.restype, o.class_getInstanceMethod.argtypes = _id, [_id, _sel]
        o.method_getImplementation.restype, o.method_getImplementation.argtypes = ctypes.c_void_p, [_id]
        o.method_setImplementation.restype, o.method_setImplementation.argtypes = ctypes.c_void_p, [_id, ctypes.c_void_p]
        o.class_getName.restype, o.class_getName.argtypes = ctypes.c_char_p, [_id]
        o.class_getSuperclass.restype, o.class_getSuperclass.argtypes = _id, [_id]
        o.class_addMethod.restype = _bool
        o.class_addMethod.argtypes = [_id, _sel, ctypes.c_void_p, ctypes.c_char_p]
        o.method_getTypeEncoding.restype, o.method_getTypeEncoding.argtypes = ctypes.c_char_p, [_id]
        self.send_at = ctypes.cast(o.objc_msgSend, ctypes.c_void_p).value
        self.protos = {}
        self.stuck = False

    def cls(self, name):
        c = self.objc.objc_getClass(name.encode())
        if not c:
            raise Missing("no class %s" % name)
        return c

    def sel(self, name):
        return self.objc.sel_registerName(name.encode())

    def send(self, obj, name, *args, restype=_id, argtypes=()):
        """[obj name args…] on this thread."""
        key = (restype, tuple(argtypes))
        fn = self.protos.get(key)
        if fn is None:
            fn = self.protos[key] = ctypes.CFUNCTYPE(restype, _id, _sel, *argtypes)(self.send_at)
        return fn(obj, self.sel(name), *args)

    def responds(self, obj, name):
        return bool(obj) and self.send(obj, "respondsToSelector:", self.sel(name), restype=_bool, argtypes=[_sel])

    def kind_of(self, obj, class_name):
        try:
            return bool(obj) and self.send(obj, "isKindOfClass:", self.cls(class_name), restype=_bool, argtypes=[_id])
        except Missing:
            return False

    def string(self, text):
        return self.send(self.cls("NSString"), "stringWithUTF8String:", text.encode(), argtypes=[ctypes.c_char_p])

    def text(self, obj):
        if not obj:
            return ""
        raw = self.send(obj, "UTF8String", restype=ctypes.c_char_p)
        return raw.decode("utf-8", "replace") if raw else ""

    def ivar(self, obj, name):
        """A stored property of a Swift class made for Objective-C (its ivar)."""
        v = self.objc.class_getInstanceVariable(self.objc.object_getClass(obj), name.encode())
        return self.objc.object_getIvar(obj, v) if v else None

    def items(self, collection):
        """The objects of an NSArray or NSSet."""
        if not collection:
            return []
        if self.responds(collection, "allObjects"):
            collection = self.send(collection, "allObjects")
        n = self.send(collection, "count", restype=_ulong)
        return [self.send(collection, "objectAtIndex:", i, argtypes=[_ulong]) for i in range(n)]

    def pool(self):
        return Pool(self)

    def class_of(self, obj):
        return self.objc.object_getClass(obj)

    def method(self, cls, name):
        """The Method of `cls`'s instance method `name` (its own or inherited), or None."""
        return self.objc.class_getInstanceMethod(cls, self.sel(name)) or None

    def imp(self, method):
        """The address of a Method's implementation."""
        return self.objc.method_getImplementation(method)

    def set_imp(self, method, address):
        self.objc.method_setImplementation(method, address)

    def class_name(self, cls):
        return (self.objc.class_getName(cls) or b"").decode("utf-8", "replace")

    def superclass(self, cls):
        return self.objc.class_getSuperclass(cls) or None

    def type_encoding(self, method):
        return self.objc.method_getTypeEncoding(method)

    def add_method(self, cls, name, address, types):
        """Whether `cls` got its own method `name` (not one it only inherits)."""
        return self.objc.class_addMethod(cls, self.sel(name), address, types)

    def make_imp(self, function):
        """(the callback, its address) of a Python function as an implementation
        of scene:openURLContexts:. Keep the callback while the address is used."""
        callback = _imp(function)
        return callback, ctypes.cast(callback, ctypes.c_void_p).value

    def imp_caller(self, address):
        """The implementation at `address`, to call as (self, _cmd, scene, contexts)."""
        return _imp(address)

    def on_main(self, obj, name, args=(), ret=None):
        """[obj name args…] on the main thread, its answer when `ret` (a
        ctypes scalar type) is given. `args`: (ctypes type, value) each. A
        call that does not come back in MAIN_WAIT leaves the bridge stuck."""
        if self.stuck:
            raise Missing("the main thread did not answer before")
        sel = self.sel(name)
        sig = self.send(obj, "methodSignatureForSelector:", sel, argtypes=[_sel])
        if not sig:
            raise Missing("no method %s" % name)
        inv = self.send(self.cls("NSInvocation"), "invocationWithMethodSignature:", sig, argtypes=[_id])
        self.send(inv, "setTarget:", obj, restype=None, argtypes=[_id])
        self.send(inv, "setSelector:", sel, restype=None, argtypes=[_sel])
        kept = []
        for i, (kind, value) in enumerate(args):
            buf = kind(value)
            kept.append(buf)
            self.send(inv, "setArgument:atIndex:", ctypes.addressof(buf), i + 2, restype=None, argtypes=[_id, _long])
        self.send(inv, "retainArguments", restype=None)
        self.send(inv, "retain")
        done = threading.Event()

        def perform():
            self.send(inv, "performSelectorOnMainThread:withObject:waitUntilDone:", self.sel("invoke"), None, True,
                      restype=None, argtypes=[_sel, _id, _bool])
            done.set()

        threading.Thread(target=perform, daemon=True, name="bridge-main").start()
        if not done.wait(MAIN_WAIT):
            self.stuck = True       # the invocation stays kept: the main thread may still run it
            raise Missing("the main thread did not answer %s" % name)
        try:
            if ret is None:
                return None
            buf = ret()
            self.send(inv, "getReturnValue:", ctypes.addressof(buf), restype=None, argtypes=[_id])
            return buf.value
        finally:
            self.send(inv, "release", restype=None)


class Pool:
    """An autorelease pool around what one call of the bridge makes."""

    def __init__(self, rt):
        self.rt = rt

    def __enter__(self):
        self.pool = self.rt.send(self.rt.send(self.rt.cls("NSAutoreleasePool"), "alloc"), "init")
        return self

    def __exit__(self, *exc):
        self.rt.send(self.pool, "drain", restype=None)


def context():
    """This thread's a-Shell window (its scene session's identifier), from
    ios_system's context, which a-Shell sets for a command's own thread
    (SceneDelegate.swift:5247-5253); "" elsewhere (one of Python's threads,
    off a device)."""
    if not ashell.is_ashell():
        return ""
    try:
        get = ctypes.CDLL(None).ios_getContext
    except (OSError, AttributeError):
        return ""
    get.restype, get.argtypes = ctypes.c_void_p, []
    at = get()
    return ctypes.string_at(at).decode("utf-8", "replace") if at else ""


class View:
    """A web view that shows the page, as the bridge changed it."""

    def __init__(self, web_view):
        self.web_view = web_view        # retained while kept
        self.nav = None                 # the navigation controller whose bar is hidden (retained)
        self.nav_again = 0
        self.edge_off = False           # WebKit's swipes at the edges turned off


class Bridge:
    """What the bridge changed in a-Shell, to put it back. `on`: it holds
    the web views that show the page."""

    def __init__(self, runtime=None):
        self.rt = runtime
        self.lock = threading.RLock()
        self.on = False
        self.views = []
        self.page_url = ""
        self.given_up = False           # a step failed: a-Shell is left as it is
        self.catch = None               # what catch_links changed in a-Shell (Catch), until put back
        self.catch_lock = threading.Lock()
        self.keyboard = []              # (Method, the implementation to put back) of the keyboard's answers made nothing
        self.keyboard_tried = False

    @classmethod
    def make(cls):
        """The bridge where it can be (a-Shell on iOS), else one that does nothing."""
        if not ashell.is_ashell():
            return cls(None)
        try:
            return cls(Runtime())
        except (OSError, AttributeError, Missing) as e:
            log("bridge: no Objective-C runtime (%s): the page goes on alone" % e)
            return cls(None)

    def state(self):
        """For the page (its `bridge`): whether it holds the page's web views,
        and whether links reach a running BariStore on an iPhone."""
        return {"on": self.on, "bar": self.on and all(v.nav is not None for v in self.views),
                "edges": self.on and all(v.edge_off for v in self.views),
                "links": self.catch is not None}

    # ------------------------------------------------------------ the web views
    def start(self, page_url):
        """Turns WebKit's swipes off and hides the navigator bar on each web
        view that shows `page_url`, those it did not yet; whether it holds them. Asked again as the page
        loads and comes in front (another window may show it now). A step
        that fails puts everything back, for good."""
        if self.rt is None or self.given_up:
            return False
        with self.lock:
            self.page_url = page_url
            try:
                with self.rt.pool():
                    found = self._find_web_views()
                    if not found and not self.views:
                        return False        # not shown yet: asked again
                    for wv in found:
                        view = next((v for v in self.views if v.web_view == wv), None)
                        if view is None:
                            view = self._take(wv)
                        self._keyboard_off(wv)
                        self._hide_bar(view)
                if not self.on:
                    log("bridge: on%s" % (" (navigator bar hidden)" if self.state()["bar"] else ""))
                self.on = True
                return True
            except Exception as e:      # a runtime that is not as read: never a crash of BariStore
                log("bridge: could not start (%s): a-Shell is left as it is" % e)
                self.given_up = True
                self._undo()
                return False

    def _find_web_views(self):
        """Each window's browser (SceneDelegate's `webView`) that shows the
        page: asked on the main thread whether its address is the page's."""
        rt = self.rt
        app = rt.send(rt.cls("UIApplication"), "sharedApplication")
        shows = rt.send(rt.cls("NSPredicate"), "predicateWithFormat:",
                        rt.string("URL.absoluteString BEGINSWITH '%s'" % self.page_url), argtypes=[_id])
        out = []
        for scene in rt.items(rt.send(app, "connectedScenes")):
            wv = self._browser(scene)
            if wv and rt.on_main(shows, "evaluateWithObject:", [(_id, wv)], ret=_bool):
                out.append(wv)
        return out

    def _browser(self, scene):
        delegate = self.rt.send(scene, "delegate")
        wv = self.rt.ivar(delegate, "webView") if delegate else None
        return wv if wv and self.rt.kind_of(wv, "WKWebView") else None

    def _take(self, wv):
        if not self.rt.responds(wv, "reload"):
            raise Missing("the web view is not one")
        self.rt.send(wv, "retain")
        view = View(wv)
        self.views.append(view)
        self._edge(view, False)
        return view

    def hide_bar(self):
        """The navigator bar hidden again where SwiftUI showed it (the page
        asks as its size changes); whether it is hidden everywhere."""
        if self.rt is None or not self.on:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    for view in self.views:
                        self._hide_bar(view)
            except Exception as e:
                log("bridge: the navigator bar stays (%s)" % e)
            return self.state()["bar"]

    def relayout(self):
        """a-Shell never lays its web view out after a turn (the page stayed at
        the other way's height): a keyboard notification does. A "UIKeyboard
        WillHideNotification" with no userInfo is the one that closes the
        keyboard for it (ContentView.swift:1440-1535: its keyboard height 0
        and the web view in the page's usual place, either way up) and WebKit
        and a-Shell's other observers ignore it (they need its frame). Not on
        an iPad (its layout follows the window); whether it was posted."""
        if self.rt is None or not self.on or self.ipad():
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    center = self.rt.send(self.rt.cls("NSNotificationCenter"), "defaultCenter")
                    self.rt.on_main(center, "postNotificationName:object:",
                                    [(_id, self.rt.string("UIKeyboardWillHideNotification")), (_id, None)])
                return True
            except Exception as e:
                log("bridge: could not lay the page out again (%s)" % e)
                return False

    def _keyboard_off(self, wv):
        """On an iPhone, once `wv` is in its window: two answers to the
        keyboard made nothing until `_undo`, each on its own (one that is not
        there or fails leaves the other, and never gives the bridge up):
        SwiftUI's hosting view (a-Shell's root views, their class) animating
        its keyboard safe area, and WebKit's scroll views taking the
        keyboard's inset, which lets WebKit pan the page up to a field on
        every iOS (the viewport's interactive-widget does it from 27.3)."""
        if self.keyboard_tried or self.ipad():
            return
        rt = self.rt
        try:
            window = rt.on_main(wv, "window", ret=_id)
            root = window and rt.on_main(window, "rootViewController", ret=_id)
            host = root and rt.on_main(root, "view", ret=_id)
            noop = host and rt.imp(rt.method(rt.cls("NSObject"), "self"))  # ignores its arguments; the answer is ignored
            if host and not noop:
                raise Missing("NSObject's self")
        except Exception as e:
            log("bridge: the keyboard's answers stay (%s)" % e)
            return
        if not host:
            return                      # not in its window yet: asked again at the next start
        self.keyboard_tried = True
        for what, find, names in (
                ("SwiftUI's keyboard animation", lambda: self._hosting_class(host), KEYBOARD_ANSWERS),
                ("WebKit's keyboard inset", lambda: rt.cls("WKScrollView"), (KEYBOARD_INSET,))):
            try:
                self.keyboard += self._silence(find(), names, noop)
                log("bridge: %s off" % what)
            except Exception as e:
                log("bridge: %s stays (%s)" % (what, e))

    def _hosting_class(self, host):
        cls = self.rt.class_of(host)
        if "UIHostingView" not in self.rt.class_name(cls):
            raise Missing("the root view is %s" % self.rt.class_name(cls))
        return cls

    def _silence(self, cls, names, noop):
        """`cls`'s methods `names` answer with `noop`, for `cls` and its
        subclasses alone (one it only inherits gets its own); [(Method, the
        implementation to put back)]. All or none."""
        rt = self.rt
        parent = rt.superclass(cls)
        methods = [(rt.method(cls, name), name) for name in names]
        if not all(m for m, _ in methods):
            raise Missing("iOS has no %s" % " or ".join(n for m, n in methods if not m))
        done = []
        try:
            for method, name in methods:
                first = rt.imp(method)
                if parent is not None and rt.method(parent, name) == method:
                    if not rt.add_method(cls, name, noop, rt.type_encoding(method)):
                        raise Missing("no method added for %s" % name)
                    method = rt.method(cls, name)
                else:
                    rt.set_imp(method, noop)
                done.append((method, first))
        except Exception:
            for method, first in done:
                with contextlib.suppress(Exception):
                    rt.set_imp(method, first)
            raise
        return done

    def _hide_bar(self, view):
        """Hides the "a-Shell navigator" bar over `view` (S6); left as it is
        when it cannot be, or keeps coming back."""
        rt = self.rt
        if view.nav_again > NAV_AGAIN:
            return
        nav = view.nav or self._navigation(view.web_view)
        if nav is None:
            return
        if not rt.on_main(nav, "isNavigationBarHidden", ret=_bool):
            if view.nav is not None:
                view.nav_again += 1
                if view.nav_again > NAV_AGAIN:
                    log("bridge: the navigator bar keeps coming back: left as it is")
                    self._show_bar(view)
                    return
            rt.on_main(nav, "setNavigationBarHidden:animated:", [(_bool, True), (_bool, False)])
            if not rt.on_main(nav, "isNavigationBarHidden", ret=_bool):
                log("bridge: the navigator bar could not be hidden")
                return
        if view.nav is None:
            rt.send(nav, "retain")
            view.nav = nav

    def _navigation(self, web_view):
        """The navigation controller over the web view (its responders up)."""
        rt = self.rt
        r = web_view
        for _ in range(64):
            r = rt.send(r, "nextResponder")
            if not r:
                return None
            if rt.kind_of(r, "UIViewController"):
                nav = r if rt.kind_of(r, "UINavigationController") else rt.send(r, "navigationController")
                if nav:
                    return nav
        return None

    def _show_bar(self, view):
        nav, view.nav = view.nav, None
        if nav is not None:
            try:
                self.rt.on_main(nav, "setNavigationBarHidden:animated:", [(_bool, False), (_bool, False)])
            finally:
                self.rt.send(nav, "release", restype=None)

    def clear_history(self):
        """a-Shell's history entries before the page's go, the page's own
        kept (WKBackForwardList's _clear keeps the current entry): the
        exit screen's is then the first, whose swipe at the edge a-Shell
        takes to its terminal (ContentView.swift:1204-1211, only where the
        web view cannot go back). Only where one web view shows the page
        (another window's history is its own); whether it was done."""
        if not self.on or len(self.views) != 1:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    entries = self.rt.on_main(self.views[0].web_view, "backForwardList", ret=_id)
                    if not self.rt.responds(entries, "_clear"):
                        raise Missing("no _clear")
                    self.rt.on_main(entries, "_clear")
                log("bridge: a-Shell's history before the page cleared")
                return True
            except Exception as e:
                log("bridge: a-Shell's history stays (%s)" % e)
                return False

    def _edge(self, view, on):
        if view.edge_off == (not on):
            return
        self.rt.on_main(view.web_view, "setAllowsBackForwardNavigationGestures:", [(_bool, on)])
        view.edge_off = not on

    def shown(self):
        """Whether a web view that shows the page is in a window now (not
        a-Shell's terminal in front of it); None when that cannot be told."""
        if not self.on:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    there = self.rt.send(self.rt.cls("NSPredicate"), "predicateWithFormat:",
                                         self.rt.string("window != nil"), argtypes=[_id])
                    return any(self.rt.on_main(there, "evaluateWithObject:", [(_id, v.web_view)], ret=_bool)
                               for v in self.views)
            except Exception as e:
                log("bridge: could not tell whether the page is shown (%s)" % e)
                return None

    def window_shows(self, window, page_url=""):
        """Whether the a-Shell window `window` (its session's identifier)
        shows the page in its browser (M8: brought in front, not loaded again)."""
        page_url = page_url or self.page_url
        if self.rt is None or not window or not page_url:
            return False
        rt = self.rt
        with self.lock:
            try:
                with rt.pool():
                    app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                    shows = rt.send(rt.cls("NSPredicate"), "predicateWithFormat:",
                                    rt.string("URL.absoluteString BEGINSWITH '%s'" % page_url), argtypes=[_id])
                    for scene in rt.items(rt.send(app, "connectedScenes")):
                        if rt.text(rt.send(rt.send(scene, "session"), "persistentIdentifier")) != window:
                            continue
                        wv = self._browser(scene)
                        return bool(wv) and rt.on_main(shows, "evaluateWithObject:", [(_id, wv)], ret=_bool)
            except Exception as e:
                log("bridge: could not tell what the window shows (%s)" % e)
            return False

    def reload(self):
        """The page loaded again in its own web views (no new history entry):
        iOS ended its web process while a-Shell was away (M16)."""
        if not self.on:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    for v in self.views:
                        self.rt.on_main(v.web_view, "reload", ret=_id)
                log("bridge: the page was loaded again")
                return True
            except Exception as e:
                log("bridge: could not load the page again (%s)" % e)
                return False

    def stop(self, to_terminal=False):
        """Puts back all that was changed; with `to_terminal`, a-Shell's
        terminal comes back in front (every window's, M19)."""
        if self.rt is None:
            return
        self.put_back_links()
        with self.lock:
            try:
                with self.rt.pool():
                    self._undo()
                    if to_terminal:
                        center = self.rt.send(self.rt.cls("NSNotificationCenter"), "defaultCenter")
                        self.rt.on_main(center, "postNotificationName:object:",
                                        [(_id, self.rt.string("hideWebView")), (_id, None)])
                        log("bridge: back to the terminal")
            except Exception as e:
                log("bridge: could not put everything back (%s)" % e)

    def _undo(self):
        errors = []
        keyboard, self.keyboard, self.keyboard_tried = self.keyboard, [], False
        for method, first in keyboard:
            try:
                self.rt.set_imp(method, first)
            except Exception as e:
                errors.append(str(e))
        views, self.views = self.views, []
        for view in views:
            for step in (self._show_bar, lambda v: self._edge(v, True), self._release):
                try:
                    step(view)
                except Exception as e:
                    errors.append(str(e))
        if self.on and not errors:
            log("bridge: a-Shell's bar and swipes put back")
        self.on = False
        if errors:
            log("bridge: putting back: %s" % "; ".join(errors))

    def _release(self, view):
        wv, view.web_view = view.web_view, None
        if wv:
            self.rt.send(wv, "release", restype=None)

    # ------------------------------------------------------------ iPad windows
    def ipad(self):
        """Whether a-Shell opens each link in a window of its own (its
        SceneDelegate asks UIDevice's model for "iPad"), not in the queue of
        the window BariStore runs in."""
        if self.rt is None:
            return False
        try:
            with self.rt.pool():
                device = self.rt.send(self.rt.cls("UIDevice"), "currentDevice")
                return self.rt.text(self.rt.send(device, "model")).startswith("iPad")
        except Exception as e:
            log("bridge: could not tell the device's model (%s)" % e)
            return False

    def windows(self):
        """The windows (their sessions' identifiers) whose browser shows the page."""
        if self.rt is None or not self.page_url:
            return []
        rt = self.rt
        with self.lock:
            try:
                with rt.pool():
                    app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                    shows = rt.send(rt.cls("NSPredicate"), "predicateWithFormat:",
                                    rt.string("URL.absoluteString BEGINSWITH '%s'" % self.page_url), argtypes=[_id])
                    out = []
                    for scene in rt.items(rt.send(app, "connectedScenes")):
                        wv = self._browser(scene)
                        if wv and rt.on_main(shows, "evaluateWithObject:", [(_id, wv)], ret=_bool):
                            out.append(rt.text(rt.send(rt.send(scene, "session"), "persistentIdentifier")))
                    return out
            except Exception as e:
                log("bridge: could not list the windows (%s)" % e)
                return []

    def to_window(self, show, close):
        """Brings the window whose session is `show` in front and closes the
        one whose session is `close` (an iPad's link, S29); whether both were
        found and asked for."""
        if self.rt is None or not show or not close or show == close:
            return False
        rt = self.rt
        try:
            with rt.pool():
                app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                sessions = {}
                for scene in rt.items(rt.send(app, "connectedScenes")):
                    s = rt.send(scene, "session")
                    sessions[rt.text(rt.send(s, "persistentIdentifier"))] = s
                if show not in sessions or close not in sessions:
                    raise Missing("the windows are not both there")
                rt.on_main(app, "requestSceneSessionActivation:userActivity:options:errorHandler:",
                           [(_id, sessions[show]), (_id, None), (_id, None), (_id, None)])
                rt.on_main(app, "requestSceneSessionDestruction:options:errorHandler:",
                           [(_id, sessions[close]), (_id, None), (_id, None)])
            log("bridge: the link's window closed, BariStore's in front")
            return True
        except Exception as e:
            log("bridge: the link's window stays (%s)" % e)
            return False

    # ------------------------------------------------------------ links on an iPhone
    def catch_links(self, take, wants):
        """On an iPhone, BariStore's links tapped while it runs go to
        `take(link)` (links.read's) at once, from a thread of their own:
        a-Shell's `scene:openURLContexts:` is replaced by one that takes a
        set of BariStore's links and hands any other (another URL, a mixed
        set, one it cannot read, `wants()` false) to a-Shell's own, with the
        same arguments (S28). It never raises into Objective-C and never
        waits for the main thread it runs on. `stop` puts a-Shell's own
        back first. Whether it is installed; a step that fails leaves
        a-Shell as it is (the link then opens once BariStore quits)."""
        if self.rt is None or self.catch is not None or self.ipad():
            return False
        rt = self.rt
        try:
            with rt.pool():
                app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                delegates = [rt.send(scene, "delegate") for scene in rt.items(rt.send(app, "connectedScenes"))]
                delegate = next((d for d in delegates if d), None)
                if delegate is None:
                    raise Missing("no scene delegate")
                method = rt.method(rt.class_of(delegate), "scene:openURLContexts:")
                if method is None:
                    raise Missing("no scene:openURLContexts:")
                original = rt.imp(method)
                found = queue.Queue()
                callback, ours = rt.make_imp(self._handler(rt.imp_caller(original), found, wants))
                _kept.append(callback)
                rt.set_imp(method, ours)
            self.catch = Catch(method, original, found)
        except Exception as e:
            log("bridge: links are not taken from a-Shell's handler (%s): a link waits until BariStore quits" % e)
            return False
        threading.Thread(target=self._deliver, args=(found, take), daemon=True, name="links").start()
        log("bridge: links reach the running BariStore")
        return True

    def _handler(self, original, found, wants):
        """a-Shell's `scene:openURLContexts:`, as BariStore replaces it: on
        a-Shell's main thread, so only plain Python and messages sent from
        here, no lock of the bridge and nothing that waits for the main thread."""
        rt = self.rt

        def handler(this, cmd, scene, contexts):
            taken = False
            try:
                if wants():
                    with rt.pool():
                        urls = [rt.text(rt.send(rt.send(c, "URL"), "absoluteString")) for c in rt.items(contexts)]
                    args = [links.from_url(u) for u in urls]
                    if args and all(a is not None for a in args):
                        taken = True
                        for a in args:
                            found.put(a)
            except BaseException:
                pass
            if not taken:
                try:
                    original(this, cmd, scene, contexts)
                except BaseException:
                    pass
        return handler

    def _deliver(self, found, take):
        while True:
            args = found.get()
            if args is None:
                return
            try:
                link = links.read(args)
                log("bridge: a link came while BariStore runs (%s)" % (link["kind"] or "an error"))
                take(link)
            except Exception as e:
                log("bridge: a link could not be opened (%s)" % type(e).__name__)

    def put_back_links(self):
        """a-Shell's own `scene:openURLContexts:` back, whatever is there now
        (ours must not outlive BariStore; nothing else replaces it); twice is
        harmless. Direct, without the bridge's lock."""
        with self.catch_lock:
            caught, self.catch = self.catch, None
        if caught is None:
            return
        try:
            self.rt.set_imp(caught.method, caught.original)
            log("bridge: links go to a-Shell again")
        except Exception as e:
            log("bridge: could not put a-Shell's link handler back (%s)" % e)
        caught.found.put(None)


class Catch:
    """What `catch_links` changed: the Method, a-Shell's own implementation
    (its address), and the links waiting for `Bridge._deliver`."""

    def __init__(self, method, original, found):
        self.method, self.original, self.found = method, original, found
