"""The a-Shell bridge (bridge.py) over a fake Objective-C runtime: a-Shell's
windows, web views, edge pans and navigator bar as plain objects, each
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


class EdgePan(Obj):
    kinds = ("UIScreenEdgePanGestureRecognizer",)

    def __init__(self, edges=bridge.UI_RECT_EDGE_LEFT, stuck=False):
        super().__init__(on=True, edge_mask=edges, stuck=stuck)

    def edges(self):
        return self.edge_mask

    def isEnabled(self):
        return self.on

    def setEnabled_(self, on):
        if not self.stuck:
            self.on = on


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

    def __init__(self, url, nav=None, swipes_stay=False):
        super().__init__(url=url, swipes=True, pans=[EdgePan()], window=True, reloads=0, swipes_stay=swipes_stay,
                         up=Hosting(nav) if nav else None)

    def setAllowsBackForwardNavigationGestures_(self, on):
        if not self.swipes_stay:
            self.swipes = on

    def allowsBackForwardNavigationGestures(self):
        return self.swipes

    def gestureRecognizers(self):
        return list(self.pans)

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
        return bool(obj) and hasattr(obj, name.replace(":", "_"))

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
    return not wv.swipes or not all(p.on for p in wv.pans) or (wv.up and wv.up.nav.hidden)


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
        self.assertFalse(self.wv.swipes)
        self.assertFalse(self.wv.pans[0].on)
        self.assertTrue(self.nav.hidden)
        self.assertEqual(self.b.state(), {"on": True, "bar": True, "links": False})
        self.assertFalse(changed(self.terminal))        # a window that shows another page is left as it is
        self.assertTrue(self.b.start(URL))              # asked again: nothing more
        self.b.stop(to_terminal=True)
        self.assertFalse(changed(self.wv))
        self.assertEqual(self.rt.center.posted, ["hideWebView"])
        self.assertEqual([self.wv.retained, self.wv.pans[0].retained, self.nav.retained], [0, 0, 0])
        self.assertEqual(self.b.state()["on"], False)
        self.b.stop()                                   # twice: nothing more
        self.assertEqual(self.rt.center.posted, ["hideWebView"])

    def test_not_shown_yet_asked_again(self):
        self.wv.url = ""
        self.assertFalse(self.b.start(URL))
        self.assertFalse(changed(self.wv))
        self.wv.url = URL
        self.assertTrue(self.b.start(URL))

    def test_a_step_that_fails_changes_nothing_for_good(self):
        self.wv.swipes_stay = True
        self.assertFalse(self.b.start(URL))
        self.assertFalse(changed(self.wv))
        self.assertEqual(self.wv.retained, 0)
        self.wv.swipes_stay = False
        self.assertFalse(self.b.start(URL))             # given up: the page goes on with the web alone
        self.assertFalse(self.b.state()["on"])

    def test_an_edge_pan_that_stays_on(self):
        self.wv.pans = [EdgePan(stuck=True)]
        self.assertFalse(self.b.start(URL))
        self.assertTrue(self.wv.swipes)
        self.assertFalse(self.nav.hidden)

    def test_main_thread_that_does_not_answer(self):
        self.rt.stuck = True
        self.assertFalse(self.b.start(URL))
        self.assertFalse(self.b.state()["on"])

    def test_another_window_and_a_new_edge_pan(self):
        self.assertTrue(self.b.start(URL))
        other = WebView(URL, Nav())
        self.rt.app.scenes.append(Scene("w3", other))
        self.wv.pans.append(EdgePan())                  # SwiftUI made the web view's pan again
        self.wv.pans.append(EdgePan(edges=8))           # a right edge one is not a-Shell's
        self.assertTrue(self.b.start(URL))
        self.assertFalse(other.swipes)
        self.assertEqual([p.on for p in self.wv.pans], [False, False, True])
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
        self.assertTrue(self.b.state()["on"])           # the swipes stay the page's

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
        self.assertFalse(b.hide_bar() or b.reload() or b.shown() or b.window_shows("w1", URL) or b.watch_links())
        self.assertFalse(b.to_window("w1", "w2"))
        b.stop(to_terminal=True)
        self.assertEqual(b.state(), {"on": False, "bar": False, "links": False})
        self.assertEqual(bridge.context(), "")


if __name__ == "__main__":
    unittest.main()
