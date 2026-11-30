"""Licence texts kept in the repository for third-party packages whose published distribution carries none.

Used by setup/notices.py. Each package has a folder setup/licence_texts/<kind>/<name>-<version>/ holding its licence
files and a SOURCE.txt that says where they came from: the upstream file at a named commit or tag, or, when no file
exists upstream, the SPDX standard text with the holders the package's metadata names. When a crate, npm package or
Python distribution ships without a licence file, the notices print the texts from its folder and a line naming their
source. A folder whose package no longer ships, or whose text the notices do not carry, fails `notices.py --check`.
"""

from __future__ import annotations

import os
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licence_texts")
SOURCE = "SOURCE.txt"
KINDS = ("crate", "npm", "python")
NO_FILE = {
    "crate": "The published crate carries no licence file",
    "npm": "The published package carries no licence file",
    "python": "The distribution carries no licence file",
}
FILE_URL = re.compile(r"^\s+(\S+): (https://\S+)$")
RECONSTRUCTED = re.compile(r"^reconstructed from SPDX ([^\s,]+)")
HOLDERS = "Copyright holders named in the metadata: "


def folder(kind: str, name: str, version: str) -> str:
    return os.path.join(ROOT, kind, f"{name}-{version}")


def _relative(path: str) -> str:
    return os.path.relpath(path, os.path.dirname(os.path.dirname(ROOT))).replace(os.sep, "/")


def texts(kind: str, name: str, version: str) -> list[tuple[str, str]]:
    """The licence files kept for the package, as (file name, text), without SOURCE.txt; empty when none are kept."""
    where = folder(kind, name, version)
    if kind not in KINDS or not os.path.isdir(where):
        return []
    files = []
    for base in sorted(os.listdir(where)):
        if base != SOURCE and os.path.isfile(os.path.join(where, base)):
            with open(os.path.join(where, base), encoding="utf-8", errors="replace") as handle:
                files.append((base, handle.read()))
    return files


def note(kind: str, name: str, version: str) -> str:
    """One line naming where the kept texts came from, read from the package's SOURCE.txt."""
    where = folder(kind, name, version)
    with open(os.path.join(where, SOURCE), encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    kept = f"kept with its SOURCE.txt in {_relative(where)}"
    urls = [match.groups() for match in map(FILE_URL.match, lines) if match]
    reconstructed = RECONSTRUCTED.match(lines[0]) if lines else None
    if reconstructed:
        holders = next((line[len(HOLDERS) :] for line in lines if line.startswith(HOLDERS)), "")
        named = f" with the holders its metadata names ({holders})" if holders else ""
        standard = ", ".join(url for _file, url in urls)
        return (
            f"{NO_FILE[kind]} and none exists upstream; the text below is reconstructed from the SPDX "
            f"{reconstructed.group(1)} text ({standard}){named}, {kept}."
        )
    later = any("later" in line for line in lines[1:])
    upstream = "; ".join(f"{file} from {url}" for file, url in urls)
    when = " (from a commit after this version was published; SOURCE.txt says why)" if later else ""
    files = "file" if len(urls) == 1 else "files"
    return f"{NO_FILE[kind]}; the text below is from the upstream licence {files}, {upstream}{when}, {kept}."


def fill(section_type: type, section: object) -> object:
    """section, or a copy carrying the kept licence texts when it has no licence file and texts are kept for it."""
    if section.files or section.kind not in KINDS:
        return section
    files = texts(section.kind, section.name, section.version)
    if not files:
        return section
    return section_type(
        section.kind,
        section.name,
        section.version,
        section.licence,
        section.source,
        files,
        note(section.kind, section.name, section.version),
    )


FOLDER_NAME = re.compile(r"^(.+?)-(\d.*)$")


def kept(listed: set[tuple[str, str, str]] | frozenset = frozenset()) -> list[tuple[str, str, str]]:
    """Every package that has a folder here, as (kind, name, version). A folder name is matched to a listed package
    first, since a version may itself hold a hyphen (spirv 0.3.0+sdk-1.3.268.0), then split at the first -<digit>."""
    by_folder = {(kind, f"{name}-{version}"): (kind, name, version) for kind, name, version in listed}
    found = []
    for kind in KINDS:
        base = os.path.join(ROOT, kind)
        if not os.path.isdir(base):
            continue
        for entry in sorted(os.listdir(base)):
            if not os.path.isdir(os.path.join(base, entry)):
                continue
            match = FOLDER_NAME.match(entry)
            package = by_folder.get((kind, entry)) or (match and (kind, match.group(1), match.group(2)))
            found.append(package or (kind, entry, ""))
    return found


def problems(sections: list) -> list[str]:
    """Folders here whose package the notices do not list, lack SOURCE.txt, or whose texts the notices do not carry."""
    listed = {(s.kind, s.name, s.version): s for s in sections}
    found = []
    for kind, name, version in kept(set(listed)):
        where = _relative(folder(kind, name, version))
        section = listed.get((kind, name, version))
        if not os.path.isfile(os.path.join(folder(kind, name, version), SOURCE)):
            found.append(f"{where} has no {SOURCE}")
        elif section is None:
            found.append(f"{where} is kept but {kind} {name} {version} no longer ships; remove the folder")
        elif [(file, body.rstrip("\n")) for file, body in section.files] != [
            (file, body.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")) for file, body in texts(kind, name, version)
        ]:
            found.append(f"{kind} {name} {version} does not carry the licence texts kept in {where}; regenerate the notices")
    return found
