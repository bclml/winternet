"""Reads the settings file, and explains in plain words what is wrong with it."""
import re
import tomllib

from .ham import HamLink
from .hopcell import HopCellLink
from .link import SettingsError
from .meshcore import MeshCoreLink

KINDS = {kind.network: kind for kind in (MeshCoreLink, HopCellLink, HamLink)}


def _check(where, given, allowed):
    out = dict(allowed)
    for key, value in given.items():
        if key not in allowed:
            raise SettingsError(f'{where}: there is no setting called "{key}". It can be: {", ".join(allowed)}')
        want = type(allowed[key])
        if type(value) is not want:
            kinds = {str: 'text in "quotes"', int: "a whole number", bool: "true or false", list: 'a list, such as ["one", "two"]'}
            raise SettingsError(f"{where}: {key} must be {kinds[want]}.")
        if want is list and not all(type(v) is str for v in value):
            raise SettingsError(f'{where}: {key} must be a list of texts in "quotes".')
        out[key] = value
    return out


def load(path):
    """(links that are on, notes about those that are off, hours to hold messages)"""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except OSError as e:
        raise SettingsError(f"{path} can't be read: {e.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise SettingsError(f"{path} is not written correctly: {e}") from None
    given = data.pop("link", [])
    top = _check("settings", data, {"hold_hours": 1})
    if not 0 <= top["hold_hours"] <= 24:
        raise SettingsError("settings: hold_hours must be 0 to 24.")
    if type(given) is not list or not all(type(s) is dict for s in given):
        raise SettingsError("settings: each link must start with [[link]], with two brackets on each side.")
    links, notes, names, ports = [], [], set(), set()
    for number, s in enumerate(given, 1):
        kind = KINDS.get(s.pop("type", None)) if type(s.get("type", "")) is str else None
        if not kind:
            raise SettingsError(f'link {number}: type must be one of: {", ".join(KINDS)}')
        name = s.pop("name", kind.network)
        if type(name) is not str or not re.fullmatch(r"[\w -]{1,24}", name) or name in names:
            raise SettingsError(f"link {number}: every link needs its own name, of up to 24 letters or numbers.")
        names.add(name)
        s = _check(name, s, kind.settings)
        if not 1 <= s["messages_per_minute"] <= 60:
            raise SettingsError(f"{name}: messages_per_minute must be 1 to 60.")
        try:
            link = kind(name, s)
        except SettingsError as e:
            raise SettingsError(f"{name}: {e}") from None
        if link.off():
            notes.append(f"{name}: off, because {link.off()}")
            continue
        if link.address() in ports:
            raise SettingsError(f"{name}: another link already uses the same port.")
        ports.add(link.address())
        links.append(link)
    return links, notes, top["hold_hours"]
