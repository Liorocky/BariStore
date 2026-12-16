"""BariStore's links: `ashell://baristore%20open%20…` as the website's link
maker (docs/links.html) writes them, read and checked here.

    {ashell|ashellmini|ashellplus}://baristore%20open%20<kind>%20<part>[%20<part>]
    {ashell|ashellmini|ashellplus}://baristore%20open%20<kind>.<base64url>[.<base64url>]

a-Shell takes what follows `scheme://` and decodes it once (SceneDelegate's
openURLContexts), then runs it as a command, whose arguments ios_system
splits as a shell does: a part with punctuation comes in single quotes, its
own apostrophes written %27. The kinds: `source` (an AltSource's address),
`app` (an app's identifier), `sourceapp` (both), `ipa` (an IPA's address),
`certificate` (a .p12's address and its profile's). Addresses are https://
only, with no user, no port 0, no space or backslash, no fragment; each part
is 4096 characters at most, so is its Base64url. Nothing is added or
installed from a link: the page asks first, naming what (feature 9).

On an iPhone a-Shell runs a link's command in the window's own queue, after
the command that runs there: with BariStore running, it waits until
BariStore quits. a-Shell writes each link it gets in its log first
(SceneDelegate.swift:5677), which the running BariStore reads (the bridge,
S28): the link opens at once, and the command, once it runs, ends quietly
(`seen`, `taken`)."""

import base64
import binascii
import json
import re
import shlex
import time
import urllib.parse

from . import state
from .log import line as log

KINDS = {"source": ("url",), "app": ("id",), "sourceapp": ("url", "id"), "ipa": ("url",),
         "certificate": ("url", "url")}
MOST = 4096
ID = re.compile(r"^[A-Za-z0-9.-]+$")
LOG_WORDS = "We received an URL in openURLContexts"


class LinkError(Exception):
    """Why a link cannot be opened, in a sentence the page translates (E7, E14)."""


def url(value):
    """An address as the link maker allows it (its `url`), without its fragment."""
    value = value.strip()
    if any(c.isspace() or c == "\\" for c in value):
        raise LinkError("Links open https:// addresses only.")
    try:
        u = urllib.parse.urlsplit(value)
        port = u.port
    except ValueError:
        raise LinkError("Links open https:// addresses only.")
    if u.scheme.lower() != "https" or not u.hostname or u.username is not None or u.password is not None or port == 0:
        raise LinkError("Links open https:// addresses only.")
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path or "/", u.query, ""))


def identifier(value):
    if not ID.match(value):
        raise LinkError("This is not an app's identifier: %s." % value[:80])
    return value


def _unbase64(part):
    if len(part) > MOST:
        raise LinkError("This link is too long.")
    if not part or not re.match(r"^[A-Za-z0-9_-]+$", part):
        raise LinkError("This link's Base64 is broken.")
    try:
        text = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise LinkError("This link's Base64 is broken.")
    return text


def parse(args):
    """The link `baristore open ARGS` stands for: {"kind", "parts"}, or
    LinkError."""
    args = [a for a in args if a != ""]
    if not args:
        raise LinkError("This link opens nothing.")
    if len(args) == 1 and "." in args[0]:
        kind, *parts = args[0].split(".")
        if kind not in KINDS:
            raise LinkError("This link's kind is not known: %s." % kind[:40])
        parts = [_unbase64(p) for p in parts]
    else:
        kind, parts = args[0], args[1:]
    if kind not in KINDS:
        raise LinkError("This link's kind is not known: %s." % kind[:40])
    want = KINDS[kind]
    if len(parts) < len(want):
        raise LinkError("This link is missing a part.")
    if len(parts) > len(want):
        raise LinkError("This link has a part too many.")
    if any(len(p) > MOST for p in parts):
        raise LinkError("This link is too long.")
    parts = [url(p) if w == "url" else identifier(p) for p, w in zip(parts, want)]
    if kind == "certificate" and parts[0] == parts[1]:
        raise LinkError("The certificate and its profile are the same file.")
    return {"kind": kind, "parts": parts}


def read(args):
    """A link as the store takes it: parsed, or its error (shown on the page,
    not in the terminal: E7)."""
    try:
        return parse(args)
    except LinkError as e:
        log("links: %s: %s" % (args[0].split(".")[0][:40] if args else "nothing", e))  # its parts may hold a token
        return {"kind": "", "parts": [], "error": str(e)}


def again(d):
    """A link `read` gave, as another process sends it: read once more."""
    if isinstance(d, dict) and isinstance(d.get("kind"), str) and d["kind"] \
            and isinstance(d.get("parts"), list) and all(isinstance(p, str) for p in d["parts"]):
        return read([d["kind"]] + d["parts"])
    error = d.get("error") if isinstance(d, dict) else None
    return {"kind": "", "parts": [], "error": error if isinstance(error, str) and error else "This link opens nothing."}


# ------------------------------------------------------------------ a-Shell's log
def _unescape(text):
    """A Swift string as its description writes it (`\\"`, `\\\\`, `\\n`, `\\u{…}`)."""
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c != "\\" or i + 1 == len(text):
            out.append(c)
            i += 1
            continue
        n = text[i + 1]
        if n == "u" and text[i + 2:i + 3] == "{":
            end = text.find("}", i + 3)
            try:
                out.append(chr(int(text[i + 3:end], 16)))
                i = end + 1
                continue
            except ValueError:
                pass
        out.append({"n": "\n", "r": "\r", "t": "\t", "0": "\0"}.get(n, n))
        i += 2
    return "".join(out)


def from_log(message):
    """The arguments after `baristore open` of the link a-Shell logged
    (`We received an URL in openURLContexts: Optional("ashell://…")`, the
    address decoded), or None for any other command."""
    head, _, rest = message.partition(LOG_WORDS + ": ")
    if not rest.startswith('Optional("') or not rest.endswith('")'):
        return None
    address = _unescape(rest[len('Optional("'):-2])
    scheme, sep, command = address.partition(":")
    if not sep or not scheme.startswith("ashell"):
        return None
    command = command[2:] if command.startswith("//") else command
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if words[:2] != ["baristore", "open"]:
        return None
    return words[2:]


# ------------------------------------------------------------------ opened while BariStore ran
SEEN = "links-seen.json"
KEEP = 86400        # a link's command waits for BariStore to quit: a day at most


def _key(link):
    return [link.get("kind", ""), link.get("parts", []), link.get("error", "")]


def _seen():
    d = state.read_json(state.path(SEEN), keep=False)
    now = time.time()
    return [x for x in d if isinstance(x, dict) and isinstance(x.get("link"), list)
            and isinstance(x.get("at"), (int, float)) and now - x["at"] < KEEP] if isinstance(d, list) else []


def seen(link):
    """A link the running store opened from a-Shell's log: its command, queued
    behind BariStore, is to end quietly once it runs."""
    listed = _seen() + [{"link": _key(link), "at": time.time()}]
    try:
        state.write_private(state.path(SEEN), json.dumps(listed))
    except OSError as e:
        log("links: could not keep the link seen: %s" % e)


def taken(link):
    """Whether this link's command is one whose link the store opened already
    (once each: the same link tapped twice runs twice)."""
    listed = _seen()
    i = next((k for k, x in enumerate(listed) if x["link"] == _key(link)), None)
    if i is None:
        return False
    del listed[i]
    try:
        state.write_private(state.path(SEEN), json.dumps(listed))
    except OSError:
        pass
    return True
