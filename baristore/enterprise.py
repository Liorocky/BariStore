"""Signing with a certificate of the user's own instead of an Apple ID
(setup's "Use an enterprise certificate", owner, 1.2.4-alpha.2): a .p12 (its
certificate and key) and the .mobileprovision made for it, usually an
enterprise (in-house) profile for every device and every App ID of the team
(`TEAM.*`). Nothing is asked of Apple: the profile gives the team, the
entitlements and how long the apps last, so there is nothing to refresh until
it expires. Several can be kept beside an Apple ID (1.4.0, issue 41), each in
~/Documents/.baristore/enterprise/<its serial>/, readable by this app only;
the install asks which signs when there is more than one way."""

import datetime
import os
import time

from . import crypto, der, icons, state
from .log import line as log
from .sign import bundle, codesign, p12

DIR = "enterprise"
FILES = ("cert.der", "key.der", "profile.mobileprovision")
EXTENSIONS = "extensions"     # a certificate's extension profiles (feature 12), each <its App ID>.mobileprovision


class EnterpriseError(Exception):
    pass


class Enterprise:
    def __init__(self, cert_der, key, profile):
        self.cert_der, self.key, self.profile = cert_der, key, profile
        self.plist = bundle.profile_plist(profile)
        teams = self.plist.get("TeamIdentifier")
        self.team = teams[0] if isinstance(teams, list) and teams and isinstance(teams[0], str) else ""
        self.team_name = self.plist.get("TeamName") if isinstance(self.plist.get("TeamName"), str) else self.team
        self.expires = _unix(self.plist.get("ExpirationDate"))
        ents = self.plist.get("Entitlements")
        self.entitlements = dict(ents) if isinstance(ents, dict) else {}
        app_id = self.entitlements.get("application-identifier")
        prefix = self.team + "."
        self.app_id = app_id[len(prefix):] if isinstance(app_id, str) and app_id.startswith(prefix) else "*"
        self.info = der.cert_info(cert_der)
        self.name = der.name_value(self.info.subject, "2.5.4.3") or "certificate"
        self.serial = self.info.serial.hex()
        self.extensions = []        # Profile each, the most particular App ID first (`for_extension`)

    def one_app(self):
        """A profile for one App ID (not `TEAM.*` or `TEAM.prefix.*`): every
        app is signed with that App ID's application-identifier, as Feather
        and zsign sign, each under an identifier of its own (iOS tells apps
        apart by CFBundleIdentifier, so they stay side by side)."""
        return not self.app_id.endswith("*")

    def for_extension(self, identifier):
        """The extension profile for an extension under `identifier`: its own
        App ID's, else the wildcard one with the longest prefix; None (the
        certificate's own profile signs it)."""
        for p in self.extensions:
            if p.app_id == identifier or p.app_id.endswith("*") and identifier.startswith(p.app_id[:-1]):
                return p
        return None

    def json(self):
        ends = [x for x in [self.expires, self.info.not_after] + [p.expires for p in self.extensions] if x]
        return {"serial": self.serial, "name": self.name, "team": self.team, "team_name": self.team_name, "app_id": self.app_id,
                # The first of them to end: the certificate, its profile or an extension profile (feature 12).
                "expires": min(ends) if self.expires and ends else 0,
                "extensions": [{"app_id": p.app_id, "name": p.name, "expires": p.expires} for p in self.extensions]}


class Profile:
    """An extension profile: one made for the certificate's team and
    certificate, for an extension's App ID (one, or a wildcard)."""

    def __init__(self, data):
        self.data = data
        self.plist = bundle.profile_plist(data)
        ents = self.plist.get("Entitlements")
        self.entitlements = dict(ents) if isinstance(ents, dict) else {}
        teams = self.plist.get("TeamIdentifier")
        self.team = teams[0] if isinstance(teams, list) and teams and isinstance(teams[0], str) else ""
        app_id = self.entitlements.get("application-identifier")
        self.app_id = app_id[len(self.team) + 1:] if isinstance(app_id, str) and app_id.startswith(self.team + ".") else ""
        self.name = self.plist.get("Name") if isinstance(self.plist.get("Name"), str) else self.app_id
        self.expires = _unix(self.plist.get("ExpirationDate"))


def _specific(p):
    """Its App ID's own first, then the wildcards, the longest first."""
    return (p.app_id.endswith("*"), -len(p.app_id))


def _unix(v):
    if isinstance(v, datetime.datetime):
        return int(v.replace(tzinfo=v.tzinfo or datetime.timezone.utc).timestamp())
    return 0


def _read(folder):
    with open(os.path.join(folder, "cert.der"), "rb") as f:
        cert = f.read()
    with open(os.path.join(folder, "key.der"), "rb") as f:
        key = crypto.rsa_from_der(f.read())
    with open(os.path.join(folder, "profile.mobileprovision"), "rb") as f:
        profile = f.read()
    ent = Enterprise(cert, key, profile)
    try:
        names = sorted(os.listdir(os.path.join(folder, EXTENSIONS)))
    except OSError:
        names = []
    for name in names:
        try:
            with open(os.path.join(folder, EXTENSIONS, name), "rb") as f:
                ent.extensions.append(Profile(f.read()))
        except (OSError, bundle.BundleError):
            continue
    ent.extensions.sort(key=_specific)
    return ent


def _moved_in():
    """1.3.x kept its one certificate in enterprise/ itself: it goes into a
    folder of its own, as every certificate is kept now."""
    root = state.path(DIR)
    if not os.path.isfile(os.path.join(root, "cert.der")):
        return
    try:
        ent = _read(root)
    except (OSError, ValueError, bundle.BundleError):
        return
    os.makedirs(os.path.join(root, ent.serial), exist_ok=True)
    for name in FILES:
        os.replace(os.path.join(root, name), os.path.join(root, ent.serial, name))


def load_all():
    """The certificates the user added, the first added first."""
    _moved_in()
    root = state.path(DIR)
    try:
        names = os.listdir(root)
    except OSError:
        return []
    found = []
    for name in names:
        folder = os.path.join(root, name)
        try:
            found.append((os.stat(os.path.join(folder, "cert.der")).st_mtime, name, _read(folder)))
        except (OSError, ValueError, bundle.BundleError):
            continue
    return [e for _, _, e in sorted(found, key=lambda x: x[:2])]


def load(serial):
    """The certificate with this serial, or None."""
    return next((e for e in load_all() if e.serial == serial), None)


def checked_file(kind, data):
    """A file picked for a certificate, looked at before any password is
    asked (E10): a .p12 ("p12") or a provisioning profile ("profile")."""
    if kind == "p12":
        if not p12.is_p12(data):
            raise EnterpriseError("The certificate's file is not a .p12.")
        return
    try:
        plist = bundle.profile_plist(data)
    except bundle.BundleError:
        plist = None
    if not plist or not isinstance(plist.get("TeamIdentifier"), list):
        raise EnterpriseError("The profile's file is not a provisioning profile.")


def _fits(plist, cert, expires, udid):
    """A profile made for `cert`, not expired, covering this device."""
    listed = plist.get("DeveloperCertificates")
    if not isinstance(listed, list) or not any(bytes(c) == cert for c in listed if isinstance(c, (bytes, bytearray))):
        raise EnterpriseError("The profile was not made for this certificate.")
    if expires and expires < time.time():
        raise EnterpriseError("The profile has expired.")
    devices = plist.get("ProvisionedDevices")
    if plist.get("ProvisionsAllDevices") is not True and not (isinstance(devices, list) and udid in devices):
        raise EnterpriseError("The profile does not include this device.")


def save(p12_data, password, profile, udid):
    """Checks the .p12 and the profile belong together, are not expired and
    cover this device, then keeps them; the Enterprise."""
    checked_file("p12", p12_data)
    checked_file("profile", profile)
    try:
        cert, key = p12.open_p12(p12_data, password)
    except p12.P12Error as e:
        raise EnterpriseError(str(e))
    try:
        ent = Enterprise(cert, key, profile)
    except (ValueError, bundle.BundleError) as e:
        raise EnterpriseError("That is not a provisioning profile (%s)." % e)
    if ent.info.not_after and ent.info.not_after < time.time():
        raise EnterpriseError("The certificate has expired.")
    _fits(ent.plist, cert, ent.expires, udid)
    if not ent.team:
        raise EnterpriseError("The profile names no team.")
    _moved_in()
    folder = os.path.join(state.path(DIR), ent.serial)
    os.makedirs(folder, exist_ok=True)
    state.write_private(os.path.join(folder, "cert.der"), cert)
    state.write_private(os.path.join(folder, "key.der"), crypto.rsa_to_der(key))
    state.write_private(os.path.join(folder, "profile.mobileprovision"), profile)
    log("enterprise: %s (team %s, App ID %s) added" % (ent.name, ent.team, ent.app_id))
    return ent


def add_extension_profile(serial, data, udid):
    """An extension profile kept with its certificate (feature 12), in place
    of one for the same App ID; the Profile."""
    ent = load(serial)
    if ent is None:
        raise EnterpriseError("That certificate is no longer in BariStore.")
    checked_file("profile", data)
    try:
        p = Profile(data)
    except bundle.BundleError as e:
        raise EnterpriseError("That is not a provisioning profile (%s)." % e)
    if p.team != ent.team or not p.app_id:
        raise EnterpriseError("The profile is for another team.")
    _fits(p.plist, ent.cert_der, p.expires, udid)
    folder = os.path.join(state.path(DIR), serial, EXTENSIONS)
    os.makedirs(folder, exist_ok=True)
    state.write_private(os.path.join(folder, _file_of(p.app_id)), data)
    log("enterprise: an extension profile for %s added to %s" % (p.app_id, ent.name))
    return p


def remove_extension_profile(serial, app_id):
    try:
        os.remove(os.path.join(state.path(DIR), serial, EXTENSIONS, _file_of(app_id)))
    except OSError:
        pass


def _file_of(app_id):
    return app_id.replace("*", "_wildcard_").replace("/", "_") + ".mobileprovision"


def forget(serial=""):
    """One certificate (its serial), or every one."""
    state.remove_tree(os.path.join(state.path(DIR), serial) if serial else state.path(DIR))


def prepare_and_sign(ent, ipa_path, opts, previous, status, progress):
    """install.prepare_and_sign for the enterprise certificate: the same
    reading and signing, every bundle with the one profile and its
    entitlements. Every app takes BariStore's usual identifier (the original
    with the team appended, so no store app is replaced; under its prefix for
    a `TEAM.prefix.*` profile), or the one it had (`previous`, signed by this
    team: an app signed again by another team could not replace it, as its
    application-identifier would change). A profile for a single App ID gives
    every bundle, extensions included, that App ID's application-identifier,
    as Feather and zsign sign (1.3.2 gave every app its identifier: each
    install replaced the last app). With Keep the original identifier
    (`opts.keep_id`, issue 57) a new app takes its own identifier, where the
    profile allows it."""
    from . import install
    status("Reading the app")
    shown = [-1]

    def reading(done, total):
        pct = done * 100 // max(total, 1)
        if pct != shown[0]:
            shown[0] = pct
            progress("Reading the app", pct)

    ipa = bundle.Ipa(ipa_path, reading)
    if opts.remove_extensions:
        log("install: removed %d extension files" % ipa.drop_extensions())
    if opts.copy:
        bundle.livecontainer_copy(ipa, opts.copy, ent.team)
    main = ipa.main_app()
    if opts.icon:
        picture = icons.custom_icon(opts.icon)
        if picture is None:
            raise install.InstallError("The icon you chose is gone: choose it again.")
        try:
            bundle.replace_icon(ipa, main, picture)
        except ValueError as e:
            log("install: the icon cannot be used: %s" % e)
            raise install.InstallError("The icon you chose cannot be used: choose another.")
    apps = sorted((b for b in ipa.bundles() if b.kind != bundle.FRAMEWORK), key=lambda b: b.depth())
    prefix = "" if ent.one_app() else ent.app_id[:-1]
    kept = previous and (previous[1].get(main.dir) or previous[0])
    if kept and kept.startswith(prefix):
        main_new = kept
    elif opts.keep_id and main.id.startswith(prefix) and not opts.copy:
        main_new = main.id
    else:
        main_new = prefix + install.new_identifier(main.id, ent.team)
    ids = install.identifiers(apps, main, main_new, previous[1] if previous else None)
    plan_bundles, ends = {}, [x for x in (ent.expires, ent.info.not_after) if x]
    for b in apps:
        own = ent.for_extension(ids[b.dir]) if b.dir != main.dir else None
        if own is not None:
            # Its own profile (feature 12): its App ID's entitlements.
            entitlements = dict(own.entitlements)
            entitlements["application-identifier"] = "%s.%s" % (ent.team, ids[b.dir] if own.app_id.endswith("*")
                                                                 else own.app_id)
            ends.append(own.expires)
            log("enterprise: %s signed with its profile for %s" % (ids[b.dir], own.app_id))
            profile = own.data
        else:
            entitlements = dict(ent.entitlements)
            entitlements["application-identifier"] = "%s.%s" % (ent.team, ent.app_id if ent.one_app() else ids[b.dir])
            profile = ent.profile
        entitlements["com.apple.developer.team-identifier"] = ent.team
        plan_bundles[b.dir] = bundle.Signing(ids[b.dir], profile, entitlements)
    try:
        chain = install.chain_for(ent.info)
    except install.InstallError:
        log("enterprise: the certificate's issuer is no Apple CA BariStore knows; signing without a chain")
        chain = []
    plan = bundle.Plan(codesign.Identity(ent.cert_der, chain, ent.key, ent.team, ent.name), plan_bundles, {}, [])
    status("Signing")
    started = time.monotonic()
    kind = "" if opts.copy else install.kind_for(main.id, install.has_sidestore_framework(ipa))
    packing = bundle.sign(ipa, plan, install.signed_path(),
                          lambda n, t: progress("Signing %d of %d" % (n, t), n * 100 // max(t, 1)))
    status("Packing the app")
    size = ipa.write(packing)
    log("install: signed with the enterprise certificate and packed in %.1f s" % (time.monotonic() - started))
    memory = ent.entitlements.get(install.INCREASED_MEMORY) is True
    return install.Prepared(install.signed_path(), size, ids[main.dir], min(x for x in ends if x) if ent.expires else 0,
                            main.version, ids, memory, kind, ent.serial, packing.requests)
