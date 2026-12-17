"""The a-Shell bridge (bridge.py) over a fake Objective-C runtime: a-Shell's
windows, web views, their histories and navigator bar as plain objects, each
message a method. What it changes, it puts back; a step that fails leaves
nothing changed; off a device it does nothing."""

import contextlib
import ctypes
import os
import queue
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import helpers  # noqa: E402,F401
from baristore import bridge, links, log as log_mod  # noqa: E402
from baristore.bridge import Bridge, Missing  # noqa: E402


class Obj:
    kinds = ()

    def __init__(self, **kw):
        self.retained = 0
        self.__dict__.update(kw)

    def retain(self):
        self.retained += 1
        return self

    def release(self):
        self.retained -= 1


class Text(Obj):
    def __init__(self, text):
        super().__init__(value=text)


class Predicate(Obj):
    def __init__(self, fmt):
        super().__init__(fmt=fmt)

    def evaluateWithObject_(self, wv):
        if self.fmt == "window != nil":
            return wv.window
        prefix = self.fmt.split("BEGINSWITH '")[1][:-1]
        return wv.url.startswith(prefix)


class History(Obj):
    """A web view's back-forward list: a-Shell's entries, then the page's."""

    def __init__(self, entries):
        super().__init__(entries=list(entries))

    def _clear(self):
        self.entries = self.entries[-1:]


class Nav(Obj):
    kinds = ("UIViewController", "UINavigationController")

    def __init__(self):
        super().__init__(hidden=False, shows_again=False)

    def isNavigationBarHidden(self):
        return self.hidden

    def setNavigationBarHidden_animated_(self, hidden, animated):
        self.hidden = hidden


class Hosting(Obj):
    kinds = ("UIViewController",)

    def __init__(self, nav):
        super().__init__(nav=nav)

    def navigationController(self):
        return self.nav

    def nextResponder(self):
        return None


class Win(Obj):
    """A web view's window: truthy to the predicate, and what `window` answers."""

    def __init__(self, host):
        super().__init__(host=host)

    def __call__(self):
        return self

    def rootViewController(self):
        return Obj(view=lambda: self.host)


class HostClass(Obj):
    """An Objective-C class: its own instance methods (name -> Method) and its superclass."""

    def __init__(self, name, parent=None, **methods):
        super().__init__(name=name, parent=parent, methods={k: Obj(imp=v) for k, v in methods.items()})

    def find(self, name):
        c = self
        while c is not None:
            if name in c.methods:
                return c.methods[name]
            c = c.parent


def hosting(**methods):
    """A hosting view whose class (its name has UIHostingView) has `methods` of its own, over a parent with both."""
    parent = HostClass("Parent", show_="first-show", hide_="first-hide")
    host = Obj()
    host.cls = HostClass("SwiftUI._UIHostingView<A>", parent, **methods)
    return host, parent


class WebView(Obj):
    kinds = ("WKWebView",)

    def __init__(self, url, nav=None):
        super().__init__(url=url, swipes=True, window=Win(None), reloads=0, up=Hosting(nav) if nav else None,
                         history=History(["http://localhost/wasm.html", url]))

    def setAllowsBackForwardNavigationGestures_(self, on):
        self.swipes = on

    def backForwardList(self):
        return self.history

    def nextResponder(self):
        return self.up

    def reload(self):
        self.reloads += 1


class Scene(Obj):
    def __init__(self, ident, web_view):
        super().__init__(ident=ident, the_delegate=Obj(webView=web_view))

    def delegate(self):
        return self.the_delegate

    def session(self):
        return Obj(persistentIdentifier=lambda: Text(self.ident))


class App(Obj):
    def __init__(self):
        super().__init__(scenes=[], activated=[], destroyed=[])

    def connectedScenes(self):
        return list(self.scenes)

    def requestSceneSessionActivation_userActivity_options_errorHandler_(self, session, *rest):
        self.activated.append(session.persistentIdentifier().value)

    def requestSceneSessionDestruction_options_errorHandler_(self, session, *rest):
        self.destroyed.append(session.persistentIdentifier().value)


class Center(Obj):
    def __init__(self):
        super().__init__(posted=[], objects=[])

    def postNotificationName_object_(self, name, obj):
        self.posted.append(name.value)
        self.objects.append(obj)


class FakeRuntime:
    """bridge.Runtime's calls, on the objects above; `stuck`: the main thread
    does not answer."""

    def __init__(self):
        self.app, self.center = App(), Center()
        self.stuck = False
        self.has_method = True
        self.method_ = Obj(imp=ORIGINAL)    # a-Shell's scene:openURLContexts:, its implementation's address
        self.imps = {ORIGINAL: lambda *args: self.original_calls.append(args)}
        self.original_calls = []
        self.classes = {
            "UIApplication": Obj(sharedApplication=lambda: self.app),
            "NSPredicate": Obj(predicateWithFormat_=lambda f: Predicate(f.value)),
            "NSNotificationCenter": Obj(defaultCenter=lambda: self.center),
            "UIDevice": Obj(currentDevice=lambda: Obj(model=lambda: Text(self.model))),
        }
        self.model = "iPhone"
        self.classes["NSObject"] = HostClass("NSObject", self_=NOOP)
        self.classes["WKScrollView"] = HostClass("WKScrollView", HostClass("UIScrollView", inset_="first-inset"))

    def cls(self, name):
        if name not in self.classes:
            raise Missing("no class %s" % name)
        return self.classes[name]

    def send(self, obj, name, *args, restype=None, argtypes=()):
        return getattr(obj, name.replace(":", "_"))(*args)

    def responds(self, obj, name):
        return bool(obj) and callable(getattr(obj, name.replace(":", "_"), None))

    def kind_of(self, obj, class_name):
        return bool(obj) and class_name in type(obj).kinds

    def string(self, text):
        return Text(text)

    def text(self, obj):
        return obj.value if obj else ""

    def ivar(self, obj, name):
        return getattr(obj, name, None)

    def items(self, collection):
        return list(collection or [])

    @contextlib.contextmanager
    def pool(self):
        yield

    def on_main(self, obj, name, args=(), ret=None):
        if self.stuck:
            raise Missing("the main thread did not answer %s" % name)
        answer = self.send(obj, name, *[v for _, v in args])
        return answer if ret is not None else None

    def class_of(self, obj):
        return getattr(obj, "cls", "SceneDelegate")

    def class_name(self, cls):
        return cls.name

    def superclass(self, cls):
        return cls.parent

    def type_encoding(self, method):
        return b"v24@0:8@16"

    def add_method(self, cls, name, address, types):
        cls.methods[SELECTORS[name]] = Obj(imp=address)
        return True

    def method(self, cls, name):
        if isinstance(cls, HostClass):
            return cls.find(SELECTORS[name])
        return self.method_ if self.has_method and name == "scene:openURLContexts:" else None

    def imp(self, method):
        return method.imp

    def set_imp(self, method, address):
        method.imp = address

    def make_imp(self, function):
        address = max(self.imps) + 1
        self.imps[address] = function
        return function, address

    def imp_caller(self, address):
        return self.imps[address]

    def native(self, *contexts):
        """a-Shell's main thread calling the scene delegate's current implementation."""
        self.imps[self.method_.imp]("this", "cmd", "scene", list(contexts))


ORIGINAL = 1
NOOP = 99
SELECTORS = {"keyboardWillShowWithNotification:": "show_", "keyboardWillHideWithNotification:": "hide_", "self": "self_",
             bridge.KEYBOARD_INSET: "inset_"}


def context(url):
    def absolute_string():
        if isinstance(url, Exception):
            raise url
        return Text(url)
    return Obj(URL=lambda: Obj(absoluteString=absolute_string))


URL = "http://127.0.0.1:50000/" + "a" * 32 + "/"


def changed(wv):
    return not wv.swipes or (wv.up and wv.up.nav.hidden)


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.rt = FakeRuntime()
        self.nav = Nav()
        self.wv = WebView(URL, self.nav)
        self.terminal = WebView("http://localhost/wasm.html")
        self.rt.app.scenes = [Scene("w1", self.wv), Scene("w2", self.terminal)]
        self.b = Bridge(self.rt)

    def test_on_then_all_put_back(self):
        self.assertTrue(self.b.start(URL))
        self.assertFalse(self.wv.swipes)                # the edges are the page's own swipe, everywhere
        self.assertTrue(self.nav.hidden)
        self.assertEqual(self.b.state(), {"on": True, "bar": True, "edges": True, "links": False})
        self.assertFalse(changed(self.terminal))        # a window that shows another page is left as it is
        self.assertTrue(self.b.start(URL))              # asked again: nothing more
        self.assertFalse(self.wv.swipes)
        self.b.stop(to_terminal=True)
        self.assertTrue(self.wv.swipes)                 # put back
        self.assertFalse(changed(self.wv))
        self.assertEqual(self.rt.center.posted, ["hideWebView"])
        self.assertEqual([self.wv.retained, self.nav.retained], [0, 0])
        self.assertEqual(self.b.state()["on"], False)
        self.b.stop()                                   # twice: nothing more
        self.assertEqual(self.rt.center.posted, ["hideWebView"])

    def test_relayout_posts_a_keyboard_closing_without_userinfo(self):
        self.assertFalse(self.b.relayout())             # not on yet
        self.assertTrue(self.b.start(URL))
        self.assertTrue(self.b.relayout())
        self.assertEqual(self.rt.center.posted, ["UIKeyboardWillHideNotification"])
        self.assertIsNone(self.rt.center.objects[0])

    def test_relayout_not_on_an_ipad_nor_off_a_device(self):
        self.assertTrue(self.b.start(URL))
        self.rt.model = "iPad"
        self.assertFalse(self.b.relayout())
        self.b.stop()
        self.rt.model = "iPhone"
        self.assertFalse(self.b.relayout())             # off
        self.assertFalse(Bridge(None).relayout())
        self.assertEqual(self.rt.center.posted, [])

    def test_relayout_with_a_main_thread_that_does_not_answer(self):
        self.assertTrue(self.b.start(URL))
        self.rt.stuck = True
        self.assertFalse(self.b.relayout())
        self.assertEqual(self.rt.center.posted, [])

    def test_swiftuis_keyboard_answers_made_nothing_while_it_runs(self):
        host, parent = hosting(show_="own-show")        # one of its own, one inherited
        self.wv.window = Win(host)
        self.assertTrue(self.b.start(URL))
        own, inherited = host.cls.methods["show_"], host.cls.methods["hide_"]
        self.assertEqual([own.imp, inherited.imp], [NOOP, NOOP])
        self.assertEqual(parent.methods["hide_"].imp, "first-hide")     # the parent's is left
        scroll = self.rt.classes["WKScrollView"]
        self.assertEqual(scroll.methods["inset_"].imp, NOOP)                # WebKit's scroll views take no inset
        self.assertEqual(scroll.parent.methods["inset_"].imp, "first-inset")
        self.assertTrue(self.b.start(URL))              # once
        self.b.stop()
        self.assertEqual([own.imp, inherited.imp, scroll.methods["inset_"].imp], ["own-show", "first-hide", "first-inset"])

    def test_keyboard_answers_once_the_web_view_is_in_its_window(self):
        host, _ = hosting(show_="own-show")
        self.wv.window = Win(None)                      # no root view yet
        self.assertTrue(self.b.start(URL))
        self.assertEqual(self.b.keyboard, [])
        self.wv.window = Win(host)
        self.assertTrue(self.b.start(URL))              # asked again
        self.assertEqual(host.cls.methods["show_"].imp, NOOP)
        self.b.stop()

    def test_swiftuis_keyboard_answers_left_where_they_are_not_as_read(self):
        for host in (Obj(cls=HostClass("Other", None, show_=1, hide_=2)),
                     Obj(cls=HostClass("SwiftUI._UIHostingView<A>", None, show_=1)),
                     None):
            self.b = Bridge(self.rt)
            self.wv.window = Win(host)
            self.assertTrue(self.b.start(URL))
            self.assertTrue(self.b.state()["on"])
            if host is not None:
                self.assertNotIn(NOOP, [m.imp for m in host.cls.methods.values()])
            self.b.stop()
        host, _ = hosting(show_="own-show")
        self.rt.set_imp = lambda method, address: (_ for _ in ()).throw(Missing("no")) if address == NOOP else None
        self.b = Bridge(self.rt)
        self.wv.window = Win(host)
        self.assertTrue(self.b.start(URL))              # a failure there never gives the bridge up
        self.assertEqual(host.cls.methods["show_"].imp, "own-show")
        self.assertEqual(self.b.keyboard, [])

    def test_swiftuis_keyboard_answers_left_on_an_ipad(self):
        host, _ = hosting(show_="own-show")
        self.wv.window = Win(host)
        self.rt.model = "iPad"
        self.assertTrue(self.b.start(URL))
        self.assertEqual(host.cls.methods["show_"].imp, "own-show")
        self.assertNotIn("hide_", host.cls.methods)

    def test_not_shown_yet_asked_again(self):
        self.wv.url = ""
        self.assertFalse(self.b.start(URL))
        self.assertFalse(changed(self.wv))
        self.wv.url = URL
        self.assertTrue(self.b.start(URL))

    def test_a_step_that_fails_changes_nothing_for_good(self):
        class Odd(WebView):
            reload = None                               # not a web view as read
        self.rt.app.scenes = [Scene("w1", Odd(URL, self.nav))]
        self.assertFalse(self.b.start(URL))
        self.assertFalse(self.nav.hidden)
        self.rt.app.scenes = [Scene("w1", self.wv)]
        self.assertFalse(self.b.start(URL))             # given up: the page goes on with the web alone
        self.assertFalse(self.b.state()["on"])
        self.assertFalse(changed(self.wv))

    def test_swipes_that_cannot_be_turned_off_give_up(self):
        class Stubborn(WebView):
            def setAllowsBackForwardNavigationGestures_(self, on):
                raise Missing("no such setter")
        stubborn = Stubborn(URL, self.nav)
        self.rt.app.scenes = [Scene("w1", stubborn)]
        self.assertFalse(self.b.start(URL))
        self.assertFalse(self.b.state()["on"])
        self.assertFalse(self.nav.hidden)
        self.assertEqual(stubborn.retained, 0)
        self.assertTrue(self.b.given_up)
        self.assertFalse(self.b.start(URL))

    def test_history_before_the_page_cleared(self):
        self.assertFalse(self.b.clear_history())        # not on yet
        self.assertTrue(self.b.start(URL))
        self.assertTrue(self.b.clear_history())
        self.assertEqual(self.wv.history.entries, [URL])
        other = WebView(URL, Nav())
        self.rt.app.scenes.append(Scene("w3", other))
        self.assertTrue(self.b.start(URL))
        self.assertFalse(self.b.clear_history())        # two windows show the page: each history is its own
        self.assertEqual(len(other.history.entries), 2)
        self.rt.app.scenes.pop()
        self.wv.history = Obj(entries=["http://localhost/wasm.html", URL])
        b = Bridge(self.rt)
        self.assertTrue(b.start(URL))
        self.assertFalse(b.clear_history())             # a WebKit without it: the history stays
        self.assertEqual(len(self.wv.history.entries), 2)

    def test_main_thread_that_does_not_answer(self):
        self.rt.stuck = True
        self.assertFalse(self.b.start(URL))
        self.assertFalse(self.b.state()["on"])

    def test_another_window(self):
        self.assertTrue(self.b.start(URL))
        other = WebView(URL, Nav())
        self.rt.app.scenes.append(Scene("w3", other))
        self.assertTrue(self.b.start(URL))
        self.assertFalse(self.wv.swipes or other.swipes)
        self.b.stop()
        self.assertTrue(self.wv.swipes and other.swipes)
        self.assertFalse(changed(self.wv) or changed(other))

    def test_bar_hidden_again_a_few_times_at_most(self):
        self.assertTrue(self.b.start(URL))
        for _ in range(bridge.NAV_AGAIN):
            self.nav.hidden = False
            self.assertTrue(self.b.hide_bar())
            self.assertTrue(self.nav.hidden)
        self.nav.hidden = False
        self.assertFalse(self.b.hide_bar())
        self.assertFalse(self.nav.hidden)               # left shown
        self.assertEqual(self.nav.retained, 0)
        self.assertTrue(self.b.state()["on"])

    def test_no_bar_found(self):
        self.wv.up = None
        self.assertTrue(self.b.start(URL))
        self.assertEqual(self.b.state(), {"on": True, "bar": False, "edges": True, "links": False})

    def test_shown_reload_and_windows(self):
        self.assertFalse(self.b.shown())
        self.assertTrue(self.b.start(URL))
        self.assertTrue(self.b.shown())
        self.wv.window = False                          # a-Shell's terminal in front
        self.assertFalse(self.b.shown())
        self.assertTrue(self.b.reload())
        self.assertEqual(self.wv.reloads, 1)
        self.assertTrue(self.b.window_shows("w1"))
        self.assertFalse(self.b.window_shows("w2"))
        self.assertFalse(self.b.window_shows(""))
        self.assertTrue(Bridge(self.rt).window_shows("w1", URL))

    def test_to_window(self):
        self.assertTrue(self.b.to_window("w1", "w2"))
        self.assertEqual((self.rt.app.activated, self.rt.app.destroyed), (["w1"], ["w2"]))
        self.assertFalse(self.b.to_window("w1", "w9"))
        self.assertFalse(self.b.to_window("w1", "w1"))

    def test_an_ipads_windows(self):
        self.assertFalse(self.b.ipad())
        self.rt.model = "iPad"
        self.assertTrue(self.b.ipad())
        self.assertEqual(self.b.windows(), [])          # no page yet
        self.assertTrue(self.b.start(URL))
        self.rt.app.scenes.append(Scene("w3", WebView(URL + "?w=w3")))
        self.assertEqual(self.b.windows(), ["w1", "w3"])
        del self.rt.classes["UIDevice"]
        self.assertFalse(self.b.ipad())
        self.assertFalse(Bridge(None).ipad())
        self.assertEqual(Bridge(None).windows(), [])

    def catch(self, wants=lambda: True):
        got = queue.Queue()
        self.assertTrue(self.b.catch_links(got.put, wants))
        return got

    def test_links_taken_from_a_shells_handler(self):
        got = self.catch()
        self.assertTrue(self.b.state()["links"])
        self.assertNotEqual(self.rt.method_.imp, ORIGINAL)
        one, two = "ashell://baristore%20open%20app%20a.b", "ashellmini://baristore%20open%20source.aHR0cHM6Ly9hLmIv"
        self.rt.native(context(one), context(two))
        self.assertEqual([got.get(timeout=5), got.get(timeout=5)],
                         [links.read(["app", "a.b"]), links.read(["source.aHR0cHM6Ly9hLmIv"])])
        self.assertEqual(self.rt.original_calls, [])    # no command is queued
        self.b.stop()

    def test_what_is_not_baristores_goes_to_a_shell(self):
        got = self.catch()
        other, mine = context("ashell://ls%20-l"), context("ashell://baristore%20open%20app%20a.b")
        sets = [[other], [mine, other], [], [context("ashell://baristore%20open%20app%20%27x")],
                [context(ValueError("no URL"))], [context("")]]
        for contexts in sets:
            self.rt.original_calls.clear()
            self.rt.native(*contexts)
            self.assertEqual(self.rt.original_calls, [("this", "cmd", "scene", contexts)], contexts)
        self.assertTrue(got.empty())
        self.b.stop()

    def test_a_store_that_quits_leaves_links_to_a_shell(self):
        quitting = []
        got = self.catch(lambda: not quitting)
        quitting.append(1)
        mine = context("ashell://baristore%20open%20app%20a.b")
        self.rt.native(mine)
        self.assertEqual(self.rt.original_calls, [("this", "cmd", "scene", [mine])])
        self.assertTrue(got.empty())
        self.b.stop()

    def test_a_handler_that_raises_calls_a_shells_once(self):
        def wants():
            raise RuntimeError("odd")
        self.catch(wants)
        self.rt.native(context("ashell://baristore%20open%20app%20a.b"))
        self.assertEqual(len(self.rt.original_calls), 1)
        self.b.stop()

    def test_the_link_logged_by_kind_only(self):
        got = self.catch()
        self.rt.native(context("ashell://baristore%20open%20source%20https://secret.example/x?token=1"))
        got.get(timeout=5)
        text = "\n".join(log_mod.recent())
        self.assertIn("a link came while BariStore runs (source)", text)
        self.assertNotIn("secret.example", text)
        self.b.stop()

    def test_a_link_the_store_fails_on_is_logged(self):
        def take(link):
            raise ValueError("secret")
        done = threading.Event()
        self.assertTrue(self.b.catch_links(lambda link: (done.set(), take(link)), lambda: True))
        self.rt.native(context("ashell://baristore%20open%20app%20a.b"))
        self.assertTrue(done.wait(5))
        self.b.stop()
        self.assertIn("a link could not be opened (ValueError)", "\n".join(log_mod.recent()))

    def test_stop_puts_a_shells_handler_back_once_whatever_is_there(self):
        self.catch()
        self.b.stop()
        self.assertEqual(self.rt.method_.imp, ORIGINAL)
        self.assertFalse(self.b.state()["links"])
        self.rt.method_.imp = 99
        self.b.stop()                                   # twice: nothing more
        self.assertEqual(self.rt.method_.imp, 99)
        self.rt.method_.imp = ORIGINAL
        self.catch()
        self.rt.method_.imp = 98                        # ours as the runtime gives it, told apart or not
        self.b.stop()
        self.assertEqual(self.rt.method_.imp, ORIGINAL)

    def test_stop_puts_it_back_whatever_else_fails(self):
        self.assertTrue(self.b.start(URL))
        self.catch()
        self.rt.stuck = True
        self.rt.pool = None                             # the rest of stop fails
        self.b.stop(to_terminal=True)
        self.assertEqual(self.rt.method_.imp, ORIGINAL)

    def test_no_links_on_an_ipad_or_where_it_cannot_be(self):
        self.rt.model = "iPad"
        self.assertFalse(self.b.catch_links(lambda link: None, lambda: True))
        self.assertEqual(self.rt.method_.imp, ORIGINAL)
        self.rt.model = "iPhone"
        for fail in ("method", "delegate", "make"):
            self.rt = self.b.rt = FakeRuntime()
            self.rt.app.scenes = [Scene("w1", self.wv)]
            if fail == "method":
                self.rt.has_method = False
            elif fail == "delegate":
                self.rt.app.scenes = []
            else:
                self.rt.make_imp = lambda function: 1 / 0
            before = len("\n".join(log_mod.recent()).split("links are not taken from a-Shell's handler")) - 1
            self.assertFalse(self.b.catch_links(lambda link: None, lambda: True), fail)
            after = len("\n".join(log_mod.recent()).split("links are not taken from a-Shell's handler")) - 1
            self.assertEqual((after - before, self.rt.method_.imp, self.b.state()["links"]), (1, ORIGINAL, False), fail)

    def test_a_real_callback_runs_from_another_thread(self):
        # What a-Shell's main thread does: call the address as native code, through the prototype.
        ran, args = threading.Event(), []

        def function(this, cmd, scene, contexts):
            args.append((this, cmd, scene, contexts))
            ran.set()
        callback = bridge._imp(function)
        address = ctypes.cast(callback, ctypes.c_void_p).value
        result = []
        native = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(address)
        t = threading.Thread(target=lambda: result.append(native(1, 2, 3, 4)))
        t.start()
        t.join(5)
        self.assertTrue(ran.is_set() and not t.is_alive())
        self.assertEqual((args, result), ([(1, 2, 3, 4)], [None]))

    def test_shown_is_none_when_it_cannot_tell(self):
        self.assertTrue(self.b.start(URL))
        self.rt.stuck = True
        self.assertIsNone(self.b.shown())

    def test_off_a_device(self):
        b = Bridge.make()
        self.assertIsNone(b.rt)
        self.assertFalse(b.start(URL))
        self.assertFalse(b.hide_bar() or b.reload() or b.shown() or b.window_shows("w1", URL) or b.catch_links(None, None)
                         or b.clear_history())
        self.assertFalse(b.to_window("w1", "w2"))
        b.stop(to_terminal=True)
        self.assertEqual(b.state(), {"on": False, "bar": False, "edges": False, "links": False})
        self.assertEqual(bridge.context(), "")


if __name__ == "__main__":
    unittest.main()
