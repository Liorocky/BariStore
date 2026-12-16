"""BariStore's links (links.py) as the website's link maker (docs/links.html)
writes them, run as a-Shell runs them: every kind, readable and Base64, each
broken one said why. What the store makes of one (app.py): the plainest app
found once the sources were read, a source read and named before it is added,
a certificate's files checked before a password is asked. A link tapped while
BariStore runs: from a-Shell's log on an iPhone (its own command then ends
quietly), into the old window on an iPad.

    python3 -I tests/test_links.py"""

import base64
import datetime
import json
import os
import plistlib
import shlex
import sys
import threading
import time
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import helpers  # noqa: E402
from baristore import app as app_mod, http, links, main, state, store, web  # noqa: E402
from baristore import log as log_mod  # noqa: E402
from baristore.sign import p12  # noqa: E402

# What docs/links.html made of each (its generator run in Chromium), with what each opens.
MADE = [
    ("ashell://baristore%20open%20source%20https%3A%2F%2Fexample.org%2Fapps.json",
     "source", ["https://example.org/apps.json"]),
    ("ashellplus://baristore%20open%20source.aHR0cHM6Ly9leGFtcGxlLm9yZy9hcHBzLmpzb24",
     "source", ["https://example.org/apps.json"]),
    ("ashell://baristore%20open%20source%20%27https%3A%2F%2Fraw.githubusercontent.com%2Fo%2Fr%2Fmain%2Fs.json"
     "%3Ftoken%3Da%252Fb%26v%3D2%27",
     "source", ["https://raw.githubusercontent.com/o/r/main/s.json?token=a%2Fb&v=2"]),
    ("ashellplus://baristore%20open%20source.aHR0cHM6Ly9yYXcuZ2l0aHVidXNlcmNvbnRlbnQuY29tL28vci9tYWluL3MuanNvbj90b2tl"
     "bj1hJTJGYiZ2PTI",
     "source", ["https://raw.githubusercontent.com/o/r/main/s.json?token=a%2Fb&v=2"]),
    ("ashell://baristore%20open%20source%20%27https%3A%2F%2Fxn--r8jz45g.jp%2F%25E3%2582%25BD%25E3%2583%25BC%25E3"
     "%2582%25B9.json%27",
     "source", ["https://xn--r8jz45g.jp/%E3%82%BD%E3%83%BC%E3%82%B9.json"]),
    ("ashellplus://baristore%20open%20source.aHR0cHM6Ly94bi0tcjhqejQ1Zy5qcC8lRTMlODIlQkQlRTMlODMlQkMlRTMlODIlQjkuanNvbg",
     "source", ["https://xn--r8jz45g.jp/%E3%82%BD%E3%83%BC%E3%82%B9.json"]),
    ("ashell://baristore%20open%20app%20com.kdt.livecontainer", "app", ["com.kdt.livecontainer"]),
    ("ashellplus://baristore%20open%20app.Y29tLmtkdC5saXZlY29udGFpbmVy", "app", ["com.kdt.livecontainer"]),
    ("ashell://baristore%20open%20sourceapp%20https%3A%2F%2Fexample.org%2Fapps.json%20org.example.app",
     "sourceapp", ["https://example.org/apps.json", "org.example.app"]),
    ("ashellplus://baristore%20open%20sourceapp.aHR0cHM6Ly9leGFtcGxlLm9yZy9hcHBzLmpzb24.b3JnLmV4YW1wbGUuYXBw",
     "sourceapp", ["https://example.org/apps.json", "org.example.app"]),
    ("ashell://baristore%20open%20certificate%20https%3A%2F%2Fexample.org%2Fkey.p12%20https%3A%2F%2Fexample.org%2F"
     "app.mobileprovision",
     "certificate", ["https://example.org/key.p12", "https://example.org/app.mobileprovision"]),
    ("ashellplus://baristore%20open%20certificate.aHR0cHM6Ly9leGFtcGxlLm9yZy9rZXkucDEy.aHR0cHM6Ly9leGFtcGxlLm9yZy9hcHAu"
     "bW9iaWxlcHJvdmlzaW9u",
     "certificate", ["https://example.org/key.p12", "https://example.org/app.mobileprovision"]),
    ("ashellmini://baristore%20open%20ipa%20https%3A%2F%2Fexample.org%2Fa.ipa", "ipa", ["https://example.org/a.ipa"]),
]


def command(link):
    """What a-Shell runs for a link on an iPhone (SceneDelegate's openURLContexts): what follows `scheme://`,
    decoded once, as a command line."""
    _, _, rest = link.partition(":")
    return urllib.parse.unquote(rest[2:] if rest.startswith("//") else rest)


def args_of(link):
    """The arguments `baristore open` gets, split as ios_system splits a command line."""
    words = shlex.split(command(link))
    assert words[:2] == ["baristore", "open"], words
    return words[2:]


def logged(link):
    """The line a-Shell writes for a link (`String(describing: absoluteString.removingPercentEncoding)`)."""
    text = urllib.parse.unquote(link).replace("\\", "\\\\").replace('"', '\\"')
    return 'We received an URL in openURLContexts: Optional("%s")' % text


def b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


class Parse(unittest.TestCase):
    def test_every_link_the_site_makes(self):
        for link, kind, parts in MADE:
            self.assertEqual(links.read(args_of(link)), {"kind": kind, "parts": parts}, link)

    def test_broken_links_say_why(self):
        long = "https://example.org/" + "a" * links.MOST
        cases = [
            ([], "This link opens nothing."),
            (["source", "http://example.org/a.json"], "Links open https:// addresses only."),
            (["source", "https://u:p@example.org/a.json"], "Links open https:// addresses only."),
            (["source", "https://example.org:0/a.json"], "Links open https:// addresses only."),
            (["source", "https://example.org:x/a.json"], "Links open https:// addresses only."),
            (["source", "https://example.org/a b.json"], "Links open https:// addresses only."),
            (["source", "https://example.org/a\\b.json"], "Links open https:// addresses only."),
            (["source", "file:///etc/passwd"], "Links open https:// addresses only."),
            (["thing", "x"], "This link's kind is not known: thing."),
            (["thing.eA"], "This link's kind is not known: thing."),
            (["sourceapp", "https://example.org/a.json"], "This link is missing a part."),
            (["sourceapp.%s" % b64("https://example.org/a.json")], "This link is missing a part."),
            (["app", "a.b", "c.d"], "This link has a part too many."),
            (["source.%s.%s" % (b64("https://a.org/"), b64("https://b.org/"))], "This link has a part too many."),
            (["source.=="], "This link's Base64 is broken."),
            (["source.__4"], "This link's Base64 is broken."),        # not UTF-8
            (["source."], "This link's Base64 is broken."),
            (["source.a"], "This link's Base64 is broken."),
            (["source", long], "This link is too long."),
            (["source." + b64(long)], "This link is too long."),
            (["app", "com.example/app"], "This is not an app's identifier: com.example/app."),
            (["certificate", "https://example.org/k.p12", "https://example.org/k.p12"],
             "The certificate and its profile are the same file."),
        ]
        for args, error in cases:
            self.assertEqual(links.read(args), {"kind": "", "parts": [], "error": error}, args)

    def test_an_address_as_the_link_maker_takes_it(self):
        self.assertEqual(links.url("https://example.org/a.json#top"), "https://example.org/a.json")
        self.assertEqual(links.url("https://example.org"), "https://example.org/")
        self.assertEqual(links.url("HTTPS://example.org:8443/a?b=c"), "https://example.org:8443/a?b=c")

    def test_again_from_another_process(self):
        link = links.read(["app", "com.kdt.livecontainer"])
        self.assertEqual(links.again(json.loads(json.dumps(link))), link)
        self.assertEqual(links.again({"kind": "app", "parts": ["a/b"]})["error"],
                         "This is not an app's identifier: a/b.")
        self.assertEqual(links.again({"kind": "", "parts": [], "error": "This link is too long."})["error"],
                         "This link is too long.")
        for d in (None, 7, {"kind": "app", "parts": [7]}, {}):
            self.assertEqual(links.again(d)["error"], "This link opens nothing.", d)


class Log(unittest.TestCase):
    def setUp(self):
        try:
            os.remove(state.path(links.SEEN))
        except OSError:
            pass

    def test_a_link_from_a_shells_log(self):
        for link, kind, parts in MADE:
            self.assertEqual(links.read(links.from_log(logged(link))), {"kind": kind, "parts": parts}, link)
        # Swift's escapes: a quote and a backslash in the address, a character by its code.
        self.assertEqual(links.from_log('We received an URL in openURLContexts: Optional("ashell://baristore open '
                                        'app \\"a.b\\"")'), ["app", "a.b"])
        self.assertEqual(links._unescape("a\\\\b\\u{e9}\\n"), "a\\bé\n")
        for line in ('We received an URL in openURLContexts: Optional("ashell://ls -l")',
                     'We received an URL in openURLContexts: nil',
                     'We received an URL in openURLContexts: Optional("ashell://baristore open \'x")',
                     'We received an URL in openURLContexts: Optional("https://example.org/")',
                     "Something else"):
            self.assertIsNone(links.from_log(line), line)

    def test_each_seen_link_taken_once(self):
        a, b = links.read(["app", "a.b"]), links.read(["thing"])
        links.seen(a)
        links.seen(a)       # tapped twice: two commands wait
        links.seen(b)       # a broken one too (its error is on the page already)
        self.assertEqual([links.taken(a), links.taken(a), links.taken(a)], [True, True, False])
        self.assertTrue(links.taken(links.read(["thing"])))
        self.assertFalse(links.taken(links.read(["app", "c.d"])))
        # A day later, a link is not one the store opened: its command runs.
        state.write_private(state.path(links.SEEN), json.dumps([{"link": links._key(a), "at": time.time() - 2 * 86400},
                                                                 "junk", {"link": 1, "at": 0}]))
        self.assertFalse(links.taken(a))
        state.write_private(state.path(links.SEEN), "{broken")
        self.assertFalse(links.taken(a))
        links.seen(a)
        self.assertTrue(links.taken(a))


class Response:
    """An answer of store.get, with its body in pieces."""

    def __init__(self, body=b"", status=200):
        self.status, self.pieces, self.closed = status, [body[i:i + 1000] for i in range(0, len(body), 1000)], False
        self.length = None

    @property
    def ok(self):
        return 200 <= self.status < 300

    def chunk(self):
        return self.pieces.pop(0) if self.pieces else b""

    def content_length(self):
        return sum(len(p) for p in self.pieces) if self.length is None else self.length

    def read(self):
        return b"".join(iter(self.chunk, b""))

    def json(self):
        return json.loads(self.read())

    def close(self):
        self.closed = True


class Serving:
    """store.get played from `files` (address: body, an HTTP status, or an HttpError); each address asked kept."""

    def __init__(self, files):
        self.files, self.asked = files, []

    def __enter__(self):
        self.saved, store.get = store.get, self.get
        return self

    def __exit__(self, *exc):
        store.get = self.saved

    def get(self, c, url, accept):
        self.asked.append(url)
        f = self.files.get(url, 404)
        if isinstance(f, Exception):
            raise f
        if isinstance(f, int):
            return Response(status=f)
        return Response(f if isinstance(f, bytes) else json.dumps(f).encode())


def source_doc(name, *apps, identifier=""):
    return {"name": name, "identifier": identifier, "apps": [
        {"bundleIdentifier": b, "name": n, "version": "1", "downloadURL": "https://dl.example/%s.ipa" % n}
        for b, n in apps]}


def clear_sources():
    for name in ("sources.json", "defaults-seen", "catalog.json", "news.json"):
        try:
            os.remove(state.path(name))
        except OSError:
            pass
    import shutil
    shutil.rmtree(state.path("sources"), ignore_errors=True)
    store._errors.clear()
    store.save_sources([])


class Opened(unittest.TestCase):
    """What the store makes of a link, ready for the page."""

    @classmethod
    def setUpClass(cls):
        os.makedirs(state.home(), exist_ok=True)
        cls.app = app_mod.App()
        ident, _, _ = helpers.identity()
        cls.p12 = p12.pkcs12(ident.leaf, ident.key, "secret", "Test")

    def setUp(self):
        clear_sources()
        self.app.read_once.set()
        with self.app.lock:
            self.app.i["catalog"], self.app.i["sources"], self.app.i["link"] = [], [], None

    def ready(self, link, window=""):
        n = self.app.open_link(links.read(link) if isinstance(link, list) else link, window)
        until = time.monotonic() + 10
        while time.monotonic() < until:
            with self.app.lock:
                got = dict(self.app.i["link"])
            if got["step"] == "ready":
                self.assertEqual(got["id"], n)
                return got
            time.sleep(0.01)
        self.fail("the link was not made ready")

    def show(self, *docs):
        """Sources added and read: (address, doc) each."""
        with Serving(dict(docs)):
            for url, _ in docs:
                store.add(url)
        self.app.sources_changed()

    def test_an_app_opens_its_plainest_version(self):
        lc = "com.kdt.livecontainer"
        one, two = "https://one.example/s.json", "https://two.example/s.json"
        self.show((one, source_doc("One", (lc, "LiveContainer + SideStore"), ("a.b", "AB"))),
                  (two, source_doc("Two", (lc, "LiveContainer"))))
        got = self.ready(["app", lc])
        self.assertEqual((got["key"], got["app"], got.get("error", "")), (lc, "LiveContainer", ""))
        entry = next(a for a in self.app.i["catalog"] if a["key"] == got["key"])
        self.assertEqual(entry["versions"][got["version"]]["source_url"], two)
        # Apps that share the identifier are not guessed between (owner): each named with its source, the plainest
        # first; the page asks which opens.
        self.assertEqual([(c["app"], c["source"]) for c in got["choices"]],
                         [("LiveContainer", "Two"), ("LiveContainer + SideStore", "One")])
        self.assertEqual([entry["versions"][c["version"]]["source_url"] for c in got["choices"]], [two, one])
        self.assertNotIn("choices", self.ready(["app", "a.b"]))      # one app, one source: no question
        # The same name in both: the first source in the user's order, and each source a choice.
        self.show(("https://three.example/s.json", source_doc("Three", ("x.y", "XY"))),
                  ("https://four.example/s.json", source_doc("Four", ("x.y", "XY"))))
        got = self.ready(["app", "x.y"])
        entry = next(a for a in self.app.i["catalog"] if a["key"] == got["key"])
        self.assertEqual(entry["versions"][got["version"]]["source_url"], "https://three.example/s.json")
        self.app.order_sources(["https://four.example/s.json", "https://three.example/s.json", one, two])
        got = self.ready(["app", "x.y"])
        entry = next(a for a in self.app.i["catalog"] if a["key"] == got["key"])
        self.assertEqual(entry["versions"][got["version"]]["source_url"], "https://four.example/s.json")
        self.assertEqual(self.ready(["app", "no.such"])["error"], "None of your sources has this app: no.such.")

    def test_an_app_waits_for_the_first_read(self):
        # Opened as BariStore starts: the sources are not read yet (E5).
        self.app.read_once.clear()
        n = self.app.open_link(links.read(["app", "a.b"]))
        time.sleep(0.3)
        self.assertEqual(self.app.i["link"]["step"], "reading")
        self.show(("https://one.example/s.json", source_doc("One", ("a.b", "AB"))))
        self.app.read_once.set()
        until = time.monotonic() + 10
        while self.app.i["link"]["step"] != "ready" and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual((self.app.i["link"]["id"], self.app.i["link"]["key"]), (n, "a.b"))

    def test_a_source_read_before_it_is_added(self):
        url, other = "https://one.example/s.json", "https://www.ONE.example/s.json/"
        files = {url: source_doc("One", ("a.b", "AB"), ("c.d", "CD"), identifier="one.source")}
        with Serving(files) as served:
            got = self.ready(["source", url])
            self.assertEqual({k: got[k] for k in ("name", "apps", "url")}, {"name": "One", "apps": 2, "url": url})
            self.assertEqual(store.sources(), [])               # nothing added before the user says so
            added = self.app.link_add(got["id"])
            self.assertEqual(added, {"ok": True, "message": "One", "url": url})
            self.assertEqual(served.asked, [url])               # read once: for the question
        self.assertEqual([a["key"] for a in self.app.i["catalog"]], ["a.b", "c.d"])
        with self.assertRaises(app_mod.TaskError):
            self.app.link_add(got["id"])                        # once
        # Listed already, under another spelling, or by its identifier from another address.
        with Serving({}) as served:
            self.assertEqual(self.ready(["source", other])["have"], url)
            self.assertEqual(served.asked, [])
        with Serving({"https://mirror.example/s.json": files[url]}):
            got = self.ready(["source", "https://mirror.example/s.json"])
        self.assertEqual((got["have"], got["name"]), (url, "One"))
        self.app.link_done(got["id"])
        self.assertIsNone(self.app.i["link"])

    def test_a_source_and_its_app(self):
        url = "https://one.example/s.json"
        files = {url: source_doc("One", ("a.b", "AB"), ("x.y", "XY"))}
        with Serving(files):
            got = self.ready(["sourceapp", url, "a.b"])
            self.assertEqual((got["name"], got["app"]), ("One", "AB"))
            added = self.app.link_add(got["id"])
            self.assertEqual((added["message"], added["key"], added["app"], added["url"]), ("One", "a.b", "AB", url))
            # Two of one key in a source: the catalog keeps the first, and so does the question.
            files["https://dup.example/s.json"] = source_doc("Dup", ("d.e", "DE + Extra"), ("d.e", "DE"))
            self.assertEqual(self.ready(["sourceapp", "https://dup.example/s.json", "d.e"])["app"], "DE + Extra")
            self.assertEqual(self.ready(["sourceapp", url, "c.d"])["error"], "One does not offer this app: c.d.")
            got = self.ready(["sourceapp", url, "a.b"])
            self.assertEqual((got["have"], got["key"]), (url, "a.b"))
            files["https://two.example/s.json"] = source_doc("Two", ("x.y", "XY"))
            self.assertEqual(self.ready(["sourceapp", "https://two.example/s.json", "a.b"])["error"],
                             "Two does not offer this app: a.b.")

    def test_a_source_that_cannot_be_read(self):
        with Serving({"https://slow.example/s.json": http.HttpError("it did not answer in time", True),
                      "https://page.example/": {"hello": 1}}):
            self.assertEqual(self.ready(["source", "https://slow.example/s.json"])["error"],
                             "The source could not be read. It did not answer in time.")
            self.assertEqual(self.ready(["source", "https://page.example/"])["error"],
                             "The source could not be read. It is not an AltSource.")
            self.assertEqual(self.ready(["source", "https://gone.example/"])["error"],
                             "The source could not be read. It answered HTTP 404.")
        self.assertEqual(store.sources(), [])

    def test_a_broken_link_is_shown_with_its_error(self):
        got = self.ready(["thing"])
        self.assertEqual((got["kind"], got["error"]), ("", "This link's kind is not known: thing."))

    def test_an_ipa(self):
        got = self.ready(["ipa", "https://example.org/a.ipa"])
        self.assertEqual(got["url"], "https://example.org/a.ipa")

    def test_a_certificate_checked_before_its_password(self):
        k, pr = "https://example.org/My%20Key.p12", "https://example.org/app.mobileprovision?x=1"
        prof = b"\x30\x80" + plistlib.dumps({"TeamIdentifier": ["ENTTEAM123"], "TeamName": "Example Corp",
                                             "ExpirationDate": datetime.datetime(2030, 1, 1)}) + b"\x00\x00"
        with Serving({k: self.p12, pr: prof}):
            got = self.ready(["certificate", k, pr])
        self.assertEqual({x: got[x] for x in ("team", "p12_name", "profile_name")},
                         {"team": "Example Corp", "p12_name": "My Key.p12", "profile_name": "app.mobileprovision"})
        self.assertEqual((base64.b64decode(got["p12"]), base64.b64decode(got["profile"])), (self.p12, prof))
        with open(os.path.join(helpers.ROOT, "baristore", "icon.png"), "rb") as f:
            png = f.read()
        cases = [({k: png, pr: prof}, "The certificate's file is not a .p12."),
                 ({k: self.p12, pr: png}, "The profile's file is not a provisioning profile."),
                 ({k: self.p12, pr: b"\x30\x80" + plistlib.dumps({"Name": "x"})},
                  "The profile's file is not a provisioning profile."),
                 ({pr: prof}, "The certificate could not be downloaded. It answered HTTP 404."),
                 ({k: self.p12}, "The profile could not be downloaded. It answered HTTP 404."),
                 ({k: http.HttpError("it could not connect", False), pr: prof},
                  "The certificate could not be downloaded. It could not be reached."),
                 ({k: b"\x30" * (app_mod.App.LINK_FILE_MOST + 1), pr: prof},
                  "The certificate's file is too big to be a .p12."),
                 ({k: self.p12, pr: b"\x30" * (app_mod.App.LINK_FILE_MOST + 1)},
                  "The profile's file is too big to be a provisioning profile.")]
        for files, error in cases:
            with Serving(files):
                self.assertEqual(self.ready(["certificate", k, pr]).get("error"), error)

    def test_an_ipa_downloaded_for_its_page(self):
        # Add IPA from an address (feature 8): downloaded into ipas/, the app read for its page.
        plist = plistlib.dumps({"CFBundleIdentifier": "org.example.demo", "CFBundleDisplayName": "Demo",
                                "CFBundleShortVersionString": "2.1", "CFBundleExecutable": "Demo"})
        ipa = os.path.join(helpers.scratch("ipa"), "demo.ipa")
        helpers.make_ipa(ipa, [("Payload/Demo.app/Info.plist", plist, 0o644), ("Payload/Demo.app/Demo", os.urandom(5000), 0o755)])
        with open(ipa, "rb") as f:
            data = f.read()
        url = "https://example.org/demo.ipa"
        with Serving({url: data, "https://example.org/picture.ipa": b"\x89PNG" + b"x" * 3000}):
            self.assertEqual(self.app.fetch_ipa(url), "Demo 2.1")
            added = self.app.snapshot()["added"]
            self.assertEqual({k: added[k] for k in ("url", "name", "bundle_id", "version", "size")},
                             {"url": url, "name": "Demo", "bundle_id": "org.example.demo", "version": "2.1",
                              "size": len(data)})
            with open(added["path"], "rb") as f:
                self.assertEqual(f.read(), data)
            self.assertEqual(os.path.dirname(added["path"]), state.path("ipas"))
            before = set(os.listdir(state.path("ipas")))
            for address, error in (("https://example.org/picture.ipa", "This file is not an IPA."),
                                   ("https://example.org/gone.ipa", "It answered HTTP 404.")):
                with self.assertRaises(Exception) as e:
                    self.app.fetch_ipa(address)
                self.assertEqual(str(e.exception), error)
            self.assertEqual(set(os.listdir(state.path("ipas"))), before)       # nothing kept
            self.assertEqual(self.app.snapshot()["added"]["id"], added["id"])
            # Cancel, heard between pieces; a download cut short.
            self.app.cancelled.set()
            with self.assertRaises(app_mod.TaskError) as e:
                self.app.fetch_ipa(url)
            self.assertEqual(str(e.exception), "Cancelled.")
            self.app.cancelled.clear()
            short = Response(data[:2000])
            short.length = len(data)
            store.get, saved = (lambda c, u, a: short), store.get
            try:
                with self.assertRaises(app_mod.TaskError) as e:
                    self.app.fetch_ipa(url)
            finally:
                store.get = saved
            self.assertTrue(str(e.exception).startswith("The download broke off"), e.exception)
            self.assertEqual(set(os.listdir(state.path("ipas"))), before)

    def test_only_the_newest_link_counts(self):
        self.app.read_once.clear()
        first = self.app.open_link(links.read(["app", "a.b"]))
        got = self.ready(["ipa", "https://example.org/a.ipa"])
        self.assertGreater(got["id"], first)
        self.app.read_once.set()
        time.sleep(0.2)
        self.assertEqual(self.app.i["link"]["id"], got["id"])
        self.assertIn("link", self.app.snapshot())
        self.assertNotIn("read", self.app.snapshot()["link"] or {})


class FakeBridge:
    on = True
    read_since = 0.0

    def __init__(self, ipad=False, log=True, windows=(), shows=()):
        self.is_ipad, self.log, self.shown_in, self.shows_page = ipad, log, list(windows), set(shows)
        self.lines, self.moved = [], []

    def ipad(self):
        return self.is_ipad

    def watch_links(self):
        self.tests = getattr(self, "tests", 0) + 1
        works = self.log(self.tests) if callable(self.log) else self.log
        if works:
            self.read_since = time.time()           # as the bridge: what a-Shell writes from now on
        return works

    def links(self):
        lines, self.lines = self.lines, []
        return lines

    def windows(self):
        return list(self.shown_in)

    def window_shows(self, window, url=""):
        return window in self.shows_page

    def to_window(self, show, close):
        self.moved.append((show, close))
        return True


class Running(unittest.TestCase):
    """A link tapped while BariStore runs."""

    def setUp(self):
        try:
            os.remove(state.path(links.SEEN))
        except OSError:
            pass
        self.app = app_mod.App()
        self.opened = []
        self.app.open_link = lambda link, window="": self.opened.append((link, window))

    def web(self, bridge):
        return web.Web(self.app, 0, "a" * 32, lambda: None, bridge)

    def test_an_iphones_link_from_the_log(self):
        b = FakeBridge()
        w = self.web(b)
        link = MADE[6][0]
        b.lines = [(1.0, logged(link)), (2.0, logged("ashell://ls"))]
        w.read_links()
        self.assertEqual(self.opened, [({"kind": "app", "parts": ["com.kdt.livecontainer"]}, "")])
        # Its command, once BariStore quit, ends quietly: no store starts.
        self.assertEqual(main.open_link(args_of(link), None, {}), 0)
        self.assertFalse(links.taken(links.read(args_of(link))))

    def test_no_log_or_an_ipad_reads_nothing(self):
        for b in (FakeBridge(log=False), FakeBridge(ipad=True)):
            w = self.web(b)
            b.lines = [(1.0, logged(MADE[6][0]))]
            w.read_links()
            w.read_links()
            self.assertEqual(self.opened, [])
        b = FakeBridge()
        b.on = False
        w = self.web(b)
        b.lines = [(1.0, logged(MADE[6][0]))]
        w.read_links()
        self.assertEqual(self.opened, [])

    def test_a_failed_test_of_the_log_is_made_again_when_a_shell_comes_in_front(self):
        b = FakeBridge(log=lambda n: n >= 3)
        w = self.web(b)
        link = MADE[6][0]
        b.lines = [(1.0, logged(link))]
        w.read_links()                                  # the first test fails: nothing read
        w.read_links()                                  # the slow reads do not test again
        self.assertEqual((b.tests, self.opened), (1, []))
        w.read_links(retry=True, window=True)           # a-Shell in front: the second test fails too
        self.assertEqual(b.tests, 2)
        w.read_links(retry=True, window=True)           # the third works, and the line is read at once
        self.assertEqual(b.tests, 3)
        self.assertLess(b.read_since, time.time() - 4)  # from before a-Shell came in front: its link is read
        self.assertEqual(len(self.opened), 1)
        w.read_links(retry=True)
        self.assertEqual(b.tests, 3)                    # no test of what works
        self.assertIn("the test of a-Shell's log failed (2 of 5)", "\n".join(log_mod.recent()))

    def test_the_tests_of_the_log_are_bounded(self):
        b = FakeBridge(log=False)
        w = self.web(b)
        for _ in range(12):
            w.read_links(retry=True)
        self.assertEqual(b.tests, w.log_tests)

    def test_a_reading_window_after_front_and_after_a_stop(self):
        w = self.web(FakeBridge())
        self.assertLess(w.log_until, time.time())
        w.read_links()
        self.assertLess(w.log_until, time.time())       # an ordinary read opens no window
        w.read_links(retry=True, window=True)
        self.assertGreater(w.log_until, time.time() + w.look_for - 1)
        self.assertEqual(w.look_every, 0.5)
        # The watch's stop: a look this late reads for the window, as `front` does.
        w2 = self.web(FakeBridge())
        w2.tick, w2.gap = 0.05, 0.1
        reads = []
        w2.read_links = lambda **kw: reads.append(kw)
        w2.answers = lambda timeout=3: True
        real = time.time
        jumped = []

        def clock():
            return real() + (3 if jumped else 0)
        web.time.time = clock
        try:
            threading.Timer(0.2, lambda: jumped.append(1)).start()
            threading.Timer(0.6, w2.stopped.set).start()
            w2.watch()
        finally:
            web.time.time = real
        self.assertIn({"retry": True, "window": True}, reads)

    def test_a_line_that_is_not_a_baristore_link_is_logged(self):
        b = FakeBridge()
        w = self.web(b)
        b.lines = [(1.0, logged("ashell://ls")), (2.0, "We received an URL in openURLContexts: ashell://odd")]
        w.read_links()
        self.assertEqual(self.opened, [])
        text = "\n".join(log_mod.recent())
        self.assertIn("2 new line(s)", text)
        self.assertIn('a link that is not BariStore\'s was left', text)
        self.assertNotIn("ashell://odd", text)
        b.lines = [(3.0, logged(MADE[6][0]))]
        w.read_links()
        self.assertIn("a link a-Shell logged opens now: app", "\n".join(log_mod.recent()))

    def test_the_log_as_a_shell_writes_it(self):
        # `String(describing: absoluteString.removingPercentEncoding)`: decoded, Optional("…"), quotes escaped.
        for scheme in ("ashell", "ashellmini", "ashellplus"):
            line = ('We received an URL in openURLContexts: Optional("%s://baristore open sourceapp '
                    'https://example.org/a b.json com.example.app")' % scheme)
            self.assertEqual(links.from_log(line), ["sourceapp", "https://example.org/a", "b.json", "com.example.app"])
        line = ('We received an URL in openURLContexts: Optional("ashell://baristore open source '
                '\'https://example.org/a b.json\'")')
        self.assertEqual(links.from_log(line), ["source", "https://example.org/a b.json"])
        line = ('We received an URL in openURLContexts: Optional("ashell://baristore open source '
                '\'https://example.org/a\\"b\'")')
        self.assertEqual(links.from_log(line), ["source", 'https://example.org/a"b'])
        for other in ('We received an URL in openURLContexts: nil', 'We received an URL in openURLContexts: Optional("ashell://ls")',
                      'We received an URL in openURLContexts: Optional("https://baristore open x")',
                      'We received an URL in openURLContexts: Optional("ashell://baristore open \'x")',
                      "Calling openURLContexts with [x]"):
            self.assertIsNone(links.from_log(other), other)

    def test_an_ipads_link_in_the_old_window(self):
        link = links.read(["app", "a.b"])
        b = FakeBridge(ipad=True, windows=["old"])
        w = self.web(b)
        self.assertEqual(w.take_link(link, "new"), "there")
        self.assertEqual(self.opened, [(link, "")])
        time.sleep(0.9)
        self.assertEqual(b.moved, [("old", "new")])         # once its command ended
        # No window shows the page (its terminal in front): the link's own window shows it.
        b = FakeBridge(ipad=True)
        self.assertEqual(self.web(b).take_link(link, "new"), "here")
        self.assertEqual(self.opened[-1], (link, "new"))
        # The command's own window shows it (a window a-Shell gave back), or the window is not known: there.
        b = FakeBridge(ipad=True, windows=["new"], shows=["new"])
        self.assertEqual(self.web(b).take_link(link, "new"), "there")
        self.assertEqual(self.web(FakeBridge()).take_link(link, ""), "there")
        time.sleep(0.7)
        self.assertEqual(b.moved, [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
