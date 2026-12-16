"""The a-Shell bridge (bridge.py) over a fake Objective-C runtime: a-Shell's
windows, web views, their histories and navigator bar as plain objects, each
message a method. What it changes, it puts back; a step that fails leaves
nothing changed; off a device it does nothing."""

import contextlib
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import helpers  # noqa: E402,F401
from baristore import bridge  # noqa: E402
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


class WebView(Obj):
    kinds = ("WKWebView",)

    def __init__(self, url, nav=None):
        super().__init__(url=url, swipes=True, window=True, reloads=0, up=Hosting(nav) if nav else None,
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
        super().__init__(posted=[])

    def postNotificationName_object_(self, name, obj):
        self.posted.append(name.value)


class FakeRuntime:
    """bridge.Runtime's calls, on the objects above; `stuck`: the main thread
    does not answer."""

    def __init__(self):
        self.app, self.center = App(), Center()
        self.lines = []             # (when, line) of the process's log
        self.has_log = True
        self.stuck = False
        self.classes = {
            "UIApplication": Obj(sharedApplication=lambda: self.app),
            "NSPredicate": Obj(predicateWithFormat_=lambda f: Predicate(f.value)),
            "NSNotificationCenter": Obj(defaultCenter=lambda: self.center),
            "UIDevice": Obj(currentDevice=lambda: Obj(model=lambda: Text(self.model))),
        }
        self.model = "iPhone"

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

    def nslog(self, text):
        self.lines.append((time.time(), text))

    def log_store(self):
        return Obj().retain() if self.has_log else None

    def log_lines(self, store, since, word):
        return [(at, m) for at, m in self.lines if at >= since and word in m]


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
        self.assertTrue(self.wv.swipes)                 # WebKit's swipes stay as they are (owner after alpha.1)
        self.assertTrue(self.nav.hidden)
        self.assertEqual(self.b.state(), {"on": True, "bar": True, "links": False})
        self.assertFalse(changed(self.terminal))        # a window that shows another page is left as it is
        self.assertTrue(self.b.start(URL))              # asked again: nothing more
        self.assertTrue(self.b.edge(False))             # a page over a tab's home: the edge is the page's
        self.assertFalse(self.wv.swipes)
        self.b.stop(to_terminal=True)
        self.assertFalse(changed(self.wv))
        self.assertEqual(self.rt.center.posted, ["hideWebView"])
        self.assertEqual([self.wv.retained, self.nav.retained], [0, 0])
        self.assertEqual(self.b.state()["on"], False)
        self.b.stop()                                   # twice: nothing more
        self.assertEqual(self.rt.center.posted, ["hideWebView"])
        self.assertFalse(self.b.edge(True))             # off: nothing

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
        self.assertTrue(self.b.edge(False))
        self.assertFalse(self.wv.swipes or other.swipes)
        self.assertTrue(self.b.edge(True))
        self.assertTrue(self.wv.swipes and other.swipes)
        self.b.edge(False)
        self.b.stop()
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
        self.assertEqual(self.b.state(), {"on": True, "bar": False, "links": False})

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

    def test_links_read_each_once(self):
        self.assertTrue(self.b.watch_links())
        self.assertTrue(self.b.state()["links"])
        now = time.time()
        self.rt.lines.append((now + 1, "We received an URL in openURLContexts: ashell://baristore%20open%20x"))
        self.assertEqual([m for _, m in self.b.links()], ["We received an URL in openURLContexts: ashell://baristore%20open%20x"])
        self.assertEqual(self.b.links(), [])
        self.rt.lines.append((now + 2, "We received an URL in openURLContexts: ashell://baristore%20open%20y"))
        self.assertEqual(len(self.b.links()), 1)

    def test_the_test_line_read_back_late(self):
        # The unified log takes a line in asynchronously: the mark shows up at the fourth look.
        self.b.read_delay = 0
        looks = []
        late = self.rt.log_lines

        def log_lines(store, since, word):
            looks.append(word)
            return late(store, since, word) if len(looks) >= 4 else []
        self.rt.log_lines = log_lines
        self.assertTrue(self.b.watch_links())
        self.assertEqual(len(looks), 4)
        self.assertTrue(self.b.state()["links"])
        self.assertTrue(self.b.watch_links())           # works already: no second test
        self.assertEqual(len(looks), 4)

    def test_the_test_line_never_read_back_says_how_long(self):
        from baristore import log as log_mod
        self.b.read_delay, self.b.read_tries = 0, 3
        self.rt.log_lines = lambda store, since, word: []
        self.assertFalse(self.b.watch_links())
        self.assertIn("not read back in 3 looks", "\n".join(log_mod.recent()))
        self.assertFalse(self.b.state()["links"])
        self.rt.log_lines = type(self.rt).log_lines.__get__(self.rt)
        self.assertTrue(self.b.watch_links())           # a later test works

    def test_shown_is_none_when_it_cannot_tell(self):
        self.assertTrue(self.b.start(URL))
        self.rt.stuck = True
        self.assertIsNone(self.b.shown())

    def test_no_log(self):
        self.rt.has_log = False
        self.assertFalse(self.b.watch_links())
        self.assertEqual(self.b.links(), [])
        self.rt.has_log = True
        self.rt.nslog = lambda text: None               # written, never read back
        self.assertFalse(self.b.watch_links())
        self.assertFalse(self.b.state()["links"])

    def test_off_a_device(self):
        b = Bridge.make()
        self.assertIsNone(b.rt)
        self.assertFalse(b.start(URL))
        self.assertFalse(b.hide_bar() or b.reload() or b.shown() or b.window_shows("w1", URL) or b.watch_links()
                         or b.edge(False) or b.clear_history())
        self.assertFalse(b.to_window("w1", "w2"))
        b.stop(to_terminal=True)
        self.assertEqual(b.state(), {"on": False, "bar": False, "links": False})
        self.assertEqual(bridge.context(), "")


if __name__ == "__main__":
    unittest.main()
