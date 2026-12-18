"""BariStore, or an app to open with JIT, on the Home Screen without a
Shortcut (1.5.1; untested on device): a configuration profile with a Web Clip
(`com.apple.webClip.managed`, Apple's DeviceManagement "WebClip") whose address
is the URL scheme of the app BariStore runs in, which opens it and runs BariStore's command:
`ashellplus://baristore` or a link (links.py), `ashellplus://baristore%20open%20jit%20<id>`
(`lcjit` for an app in LiveContainer), which the page answers by starting JIT,
waiting for the loopback VPN if it is not connected. Safari installs a profile it is given
as `application/x-apple-aspen-config` (Settings › Profile Downloaded). The
same identifier replaces a profile added before; the user removes it with its
icon or in Settings › General › VPN & Device Management."""

import io
import pkgutil
import plistlib
import re
import urllib.parse
import uuid

from . import ashell, icons, texts

KIND = "application/x-apple-aspen-config"
PREFIX = "io.github.barismd.baristore.home"
SIZE = 180      # a Web Clip's icon, px


class Target:
    """What a Home Screen icon opens: its label, the command's words, the profile's identifier (stable for it, so
    adding it again replaces it), and where its icon is (`icons.get`'s address; "" BariStore's own)."""

    def __init__(self, label, words, key, icon):
        self.label, self.words, self.key, self.icon = label, words, key, icon


def address(words):
    """The command as the app's own URL scheme runs it: the words percent-encoded, joined by %20. Both apps take
    `ashell` and iOS picks either when both are installed (owner, alpha.4): `ashellplus` is a-Shell's alone,
    `ashellmini` a-Shell mini's."""
    scheme = "ashellmini" if ashell.app_name() == "a-Shell mini" else "ashellplus"
    return "%s://%s" % (scheme, "%20".join(urllib.parse.quote(w, safe="") for w in words))


def picture(data):
    """A PNG of at most 180 px of a picture (any Pillow reads), or None. Without Pillow (a-Shell mini) a PNG as it
    is."""
    if icons.Image is None:
        return data if icons.kind(data) == "image/png" else None
    try:
        img = icons.Image.open(io.BytesIO(data))
        img.load()
        if max(img.size) > SIZE:
            img.thumbnail((SIZE, SIZE), icons.LANCZOS)
        elif icons.kind(data) == "image/png":
            return data
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None


def icon(client, url):
    """The target's icon as a PNG for the profile ("" url: BariStore's own), or None. Raises ValueError."""
    data = icons.get(client, url, icons.BIG) if url else pkgutil.get_data(__package__, "icon.png")
    return picture(data)


def file_name(label):
    return re.sub(r'[\x00-\x1f\\/:*?"<>|]', "_", label).strip(". ")[:60] + ".mobileconfig"


def profile(target, picture):
    """The profile's bytes (a property list); `picture`: the icon's PNG or None."""
    ident = "%s.%s" % (PREFIX, target.key)
    name = texts.say("BariStore on the Home Screen") if target.words == ["baristore"] else texts.say("{0} with JIT", target.label)
    clip = {"PayloadType": "com.apple.webClip.managed", "PayloadVersion": 1, "PayloadIdentifier": ident + ".clip",
            "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_URL, ident + ".clip")), "PayloadDisplayName": target.label,
            "Label": target.label, "URL": address(target.words), "IsRemovable": True, "Precomposed": True,
            # Full screen, as LiveContainer's own: a web app, not Safari, opens the scheme, with no question (a
            # Web Clip in Safari asked "Open in a-Shell?" at every tap, alpha.4).
            "FullScreen": True, "IgnoreManifestScope": True}
    if picture:
        clip["Icon"] = picture
    return plistlib.dumps({"PayloadType": "Configuration", "PayloadVersion": 1, "PayloadIdentifier": ident,
                           "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_URL, ident)), "PayloadDisplayName": name,
                           "PayloadOrganization": "BariStore", "PayloadContent": [clip]})
