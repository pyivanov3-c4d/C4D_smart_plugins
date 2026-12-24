"""Pure path and file-planning helpers for AssetCollect.

This module deliberately does not import c4d so the naming, collision and
statistics rules can be tested with ordinary Python.
"""

import hashlib
import ntpath
import os
import re
import shutil


_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_HASH_CHUNK = 1024 * 1024


class FilePlan:
    """One source file and the local copy that represents it."""

    def __init__(self, source, destination, link, must_copy):
        self.source = source
        self.destination = destination
        self.link = link
        self.must_copy = must_copy
        self.created = False
        self.error = None


def source_key(path):
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def is_within(path, root):
    try:
        path = os.path.normcase(os.path.abspath(path))
        root = os.path.normcase(os.path.abspath(root))
        return os.path.commonpath((path, root)) == root
    except (AttributeError, ValueError):
        return False


def is_absolute_reference(value):
    """True for a local absolute path, but not for an asset/web URL."""
    if not isinstance(value, str) or _URL_SCHEME.match(value):
        return False
    return ntpath.isabs(value)


def looks_like_file_reference(value):
    """Conservative test for strings found inside plugin data containers.

    A data container has no description, so the only useful evidence is the
    shape of the string: one local, non-empty path with a file extension and
    no control characters. Existence is checked by the host module.
    """
    if not isinstance(value, str):
        return False
    if not value or value != value.strip() or len(value) > 4096:
        return False
    if any(character in value for character in "\x00\r\n\t"):
        return False
    if _URL_SCHEME.match(value):
        return False
    if value.startswith(("asset:", "assetdb:")):
        return False
    if value.endswith(("/", "\\")):
        return False
    basename = ntpath.basename(value)
    if not basename or basename in (".", ".."):
        return False
    if "." not in basename[1:]:
        return False
    return True


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            block = stream.read(_HASH_CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.digest()


def same_file_content(first, second):
    """Compare two existing files, including hard-link / same-path cases."""
    try:
        if os.path.samefile(first, second):
            return True
    except OSError:
        pass
    try:
        if os.path.getsize(first) != os.path.getsize(second):
            return False
        return _sha256(first) == _sha256(second)
    except OSError:
        return False


def _link_for(tex_dir, destination):
    relative = os.path.relpath(destination, tex_dir).replace("\\", "/")
    return "tex/" + relative


def build_file_plans(sources, tex_dir):
    """Map each existing source file to a never-clobbering local destination.

    Files already inside tex keep their relative subpath. Everything else is
    flattened into tex; a basename conflict gets _1, _2, ... instead of
    replacing an existing file. Two identical files share one destination.
    """
    tex_dir = os.path.abspath(tex_dir)
    tex_real = os.path.realpath(tex_dir)
    unique = {}
    for source in sources:
        if not source:
            continue
        source = os.path.abspath(source)
        if not os.path.isfile(source):
            continue
        unique.setdefault(source_key(source), source)

    plans = {}
    claimed = {}

    def claim(destination, plan):
        claimed[os.path.normcase(os.path.abspath(destination))] = plan

    inside = []
    outside = []
    for key, source in unique.items():
        real_source = os.path.realpath(source)
        if is_within(real_source, tex_real):
            inside.append((key, source, real_source))
        else:
            outside.append((key, source))

    for key, source, real_source in sorted(inside, key=lambda item: source_key(item[2])):
        relative = os.path.relpath(real_source, tex_real)
        destination = os.path.normpath(os.path.join(tex_dir, relative))
        plan = FilePlan(source, destination, _link_for(tex_dir, destination), False)
        plans[key] = plan
        claim(destination, plan)

    for key, source in sorted(outside, key=lambda item: source_key(item[1])):
        basename = os.path.basename(source)
        stem, extension = os.path.splitext(basename)
        chosen = None
        must_copy = False
        reused_plan = None
        number = 0
        while chosen is None:
            name = basename if number == 0 else "%s_%d%s" % (stem, number, extension)
            candidate = os.path.join(tex_dir, name)
            number += 1
            if number > 100000:
                raise OSError("Could not find a free name for %r in tex." % basename)
            claimed_key = os.path.normcase(os.path.abspath(candidate))
            if claimed_key in claimed:
                existing_plan = claimed[claimed_key]
                if same_file_content(source, existing_plan.source):
                    reused_plan = existing_plan
                    chosen = candidate
                    break
                continue
            if os.path.lexists(candidate):
                if os.path.isfile(candidate) and same_file_content(source, candidate):
                    chosen = candidate
                    must_copy = False
                    break
                continue
            chosen = candidate
            must_copy = True
            break
        if reused_plan is not None:
            plans[key] = reused_plan
            continue
        plan = FilePlan(source, chosen, _link_for(tex_dir, chosen), must_copy)
        claim(chosen, plan)
        plans[key] = plan
    return plans


def copy_new_file(source, destination):
    """Create destination exclusively and copy metadata; never overwrite."""
    parent = os.path.dirname(destination)
    os.makedirs(parent, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_BINARY", 0)
    descriptor = os.open(destination, flags, 0o666)
    try:
        with os.fdopen(descriptor, "wb") as output, open(source, "rb") as input_file:
            descriptor = None
            shutil.copyfileobj(input_file, output, _HASH_CHUNK)
        try:
            shutil.copystat(source, destination)
        except OSError:
            pass
    except Exception:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        try:
            os.remove(destination)
        except OSError:
            pass
        raise


def stats_lines(files_moved, links_invalid):
    file_word = "file" if files_moved == 1 else "files"
    link_word = "link" if links_invalid == 1 else "links"
    return "%d %s moved.\n%d %s invalid." % (
        files_moved,
        file_word,
        links_invalid,
        link_word,
    )


def dialog_text(files_moved, links_invalid):
    return "AssetCollect\n" + stats_lines(files_moved, links_invalid)
