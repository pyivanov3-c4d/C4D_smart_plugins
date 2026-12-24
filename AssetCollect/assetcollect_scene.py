"""Cinema 4D side of AssetCollect: discovery, copying and link rewriting."""

import os
import re
import traceback
from urllib.parse import unquote, urlparse

import c4d

import assetcollect_core as CORE


_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


class Reference:
    """One addressable asset reference in the document."""

    def __init__(
        self,
        key,
        owner,
        kind,
        raw,
        resolved=None,
        descid=None,
        param_id=None,
        container_path=None,
        node_path="",
        node_space="",
    ):
        self.key = key
        self.owner = owner
        self.kind = kind
        self.raw = raw
        self.resolved = resolved
        self.descid = descid
        self.param_id = param_id
        self.container_path = container_path
        self.node_path = node_path
        self.node_space = node_space
        self.invalid = resolved is None
        self.error = None if resolved is not None else "asset not found"
        self.plan = None
        self.updated = False


class CollectionResult:
    def __init__(self, files_moved, links_invalid, references):
        self.files_moved = files_moved
        self.links_invalid = links_invalid
        self.references = references

    def dialog_text(self):
        return CORE.dialog_text(self.files_moved, self.links_invalid)


def project_is_saved(doc):
    if doc is None:
        return False
    try:
        path = doc.GetDocumentPath()
        name = doc.GetDocumentName()
    except Exception:
        return False
    return bool(path and name and os.path.isdir(path))


def _normalized(path):
    return os.path.normcase(os.path.abspath(path))


def _param_key(descid):
    levels = []
    for index in range(descid.GetDepth()):
        levels.append(descid[index].id)
    return tuple(levels)


def _native_param_key(param_id):
    if isinstance(param_id, c4d.DescID):
        return _param_key(param_id)
    try:
        return (int(param_id),)
    except (TypeError, ValueError):
        return (str(param_id),)


def _resolve_local(doc_path, raw):
    """Resolve a stored path the same way Cinema 4D resolves textures."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if not value or _URL_SCHEME.match(value):
        return None
    if value.startswith(("asset:", "assetdb:")):
        return None
    try:
        found = c4d.GenerateTexturePath(doc_path, value, "")
    except Exception:
        found = None
    if found and os.path.isfile(found):
        return os.path.abspath(found)
    if os.path.isabs(value) and os.path.isfile(value):
        return os.path.abspath(value)
    return None


def _iter_scene_nodes(doc):
    """Visit objects, tags, shaders, render data, video posts, layers, markers."""
    result = []
    seen = set()

    def add_chain(first):
        node = first
        while node is not None:
            try:
                if node in seen:
                    break
                seen.add(node)
            except Exception:
                break
            result.append(node)

            try:
                child = node.GetDown()
            except Exception:
                child = None
            if child is not None:
                add_chain(child)

            try:
                if isinstance(node, c4d.BaseObject):
                    for tag in node.GetTags():
                        add_chain(tag)
            except Exception:
                pass

            try:
                shader = node.GetFirstShader()
            except Exception:
                shader = None
            if shader is not None:
                add_chain(shader)

            try:
                if isinstance(node, c4d.documents.RenderData):
                    video_post = node.GetFirstVideoPost()
                    if video_post is not None:
                        add_chain(video_post)
            except Exception:
                pass

            try:
                node = node.GetNext()
            except Exception:
                break

    for getter in (
        doc.GetFirstObject,
        doc.GetFirstMaterial,
        doc.GetFirstRenderData,
        doc.GetFirstShader,
    ):
        try:
            add_chain(getter())
        except Exception:
            pass
    try:
        add_chain(doc.GetLayerObjectRoot())
    except Exception:
        pass
    try:
        add_chain(c4d.documents.GetFirstMarker(doc))
    except Exception:
        pass
    # The document itself may also hold nested plugin containers. Do not add
    # it through add_chain, because BaseDocument.GetNext() walks other open
    # documents; AssetCollect must only touch the active document.
    try:
        if doc not in seen:
            seen.add(doc)
            result.append(doc)
    except Exception:
        pass
    return result


def _description_scan_excluded(owner):
    # RenderData's DTYPE_FILENAME parameters are output paths (for example
    # RDATA_PATH), not inputs. Native GetAllAssetsNew already reports any real
    # input assets owned by render data and video posts.
    try:
        return isinstance(
            owner,
            (
                c4d.documents.BaseDocument,
                c4d.documents.RenderData,
                c4d.documents.BaseVideoPost,
            ),
        )
    except Exception:
        return False


def _iter_container_strings(container, prefix=(), depth=0):
    if depth > 12:
        return
    for index in range(len(container)):
        try:
            identifier = container.GetIndexId(index)
            value = container.GetIndexData(index)
        except Exception:
            continue
        if isinstance(value, c4d.BaseContainer):
            yield from _iter_container_strings(value, prefix + (identifier,), depth + 1)
        elif isinstance(value, str) and depth > 0:
            # Top-level values are handled by the description scan and the
            # native asset list. "Plugin data container" means a nested one.
            yield prefix + (identifier,), value


def _add_reference(references, reference):
    existing = references.get(reference.key)
    if existing is None:
        references[reference.key] = reference
        return reference
    if existing.resolved is None and reference.resolved is not None:
        existing.resolved = reference.resolved
        existing.invalid = False
        existing.error = None
    if reference.descid is not None:
        existing.descid = reference.descid
    if reference.param_id is not None:
        existing.param_id = reference.param_id
    if reference.raw:
        existing.raw = reference.raw
    return existing


def _discover(doc, doc_path, project_file, progress):
    references = {}
    nodes = _iter_scene_nodes(doc)

    if progress is not None:
        progress.stage("Scanning scene", None)

    # 1. Cinema 4D's own Project Asset Inspector backend. This is the part that
    # knows about node materials, Redshift, Octane, fonts, caches and other
    # plugin-supplied asset types.
    native_assets = []
    try:
        flags = (
            c4d.ASSETDATA_FLAG_NODOCUMENT
            | c4d.ASSETDATA_FLAG_MULTIPLEUSE
            | c4d.ASSETDATA_FLAG_COLLECT_NODES_ASSETS
            | c4d.ASSETDATA_FLAG_WITHFONTS
            | c4d.ASSETDATA_FLAG_WITHCACHES
        )
        c4d.documents.GetAllAssetsNew(doc, False, "", flags, native_assets)
    except Exception:
        traceback.print_exc()
        native_assets = []

    for entry in native_assets:
        try:
            owner = entry.get("owner")
            filename = entry.get("filename") or ""
            if owner is None or not isinstance(filename, str) or not filename:
                continue
            node_path = str(entry.get("nodePath") or "")
            node_space = str(entry.get("nodeSpace") or "")
            resolved = _resolve_local(doc_path, filename)
            if node_path:
                key = (
                    "node",
                    owner,
                    node_space,
                    node_path,
                    _normalized(resolved or filename),
                )
                reference = Reference(
                    key,
                    owner,
                    "node",
                    filename,
                    resolved,
                    node_path=node_path,
                    node_space=node_space,
                )
            else:
                param_id = entry.get("paramId")
                if param_id is None or (isinstance(param_id, int) and param_id == -1):
                    # No addressable parameter; the description scan below can
                    # still find it if it is a classic DTYPE_FILENAME value.
                    continue
                key = ("param", owner, _native_param_key(param_id))
                reference = Reference(
                    key,
                    owner,
                    "param",
                    filename,
                    resolved,
                    param_id=param_id,
                )
            _add_reference(references, reference)
        except Exception:
            traceback.print_exc()

    # 2. Every classic filename parameter, including inactive/orphan shaders
    # and plugin nodes which do not implement MSG_GETALLASSETS.
    for node_index, owner in enumerate(nodes):
        if progress is not None and (node_index % 25) == 0:
            progress.stage(
                "Scanning project parameters",
                100.0 * node_index / max(1, len(nodes)),
            )
        if _description_scan_excluded(owner):
            continue
        try:
            description = owner.GetDescription(c4d.DESCFLAGS_DESC_0)
        except Exception:
            continue
        if not description:
            continue
        for bc, descid, groupid in description:
            try:
                leaf = descid[descid.GetDepth() - 1]
                if leaf.dtype != c4d.DTYPE_FILENAME:
                    continue
                raw = owner[descid]
                if not isinstance(raw, str) or not raw.strip():
                    continue
                key = ("param", owner, _param_key(descid))
                reference = Reference(
                    key,
                    owner,
                    "param",
                    raw,
                    _resolve_local(doc_path, raw),
                    descid=descid,
                )
                _add_reference(references, reference)
            except Exception:
                continue

    # 3. Recursively inspect BaseContainers inside every node. Some plugins
    # keep their real asset paths in nested, undescribed data containers;
    # those never appear in GetDescription() or in the native asset list.
    for owner_index, owner in enumerate(nodes):
        if progress is not None:
            progress.stage(
                "Scanning plugin data",
                100.0 * owner_index / max(1, len(nodes)),
            )
        try:
            root = owner.GetDataInstance()
        except Exception:
            continue
        if not isinstance(root, c4d.BaseContainer):
            continue
        for container_path, raw in _iter_container_strings(root):
            if not CORE.looks_like_file_reference(raw):
                continue
            resolved = _resolve_local(doc_path, raw)
            if resolved is None:
                if not CORE.is_absolute_reference(raw) or os.path.isdir(raw):
                    continue
                invalid = True
            else:
                if _normalized(resolved) == _normalized(project_file):
                    continue
                invalid = False
            key = ("container", owner, container_path)
            if key in references:
                continue
            reference = Reference(
                key,
                owner,
                "container",
                raw,
                resolved,
                container_path=container_path,
            )
            reference.invalid = invalid
            reference.error = None if resolved is not None else "asset not found"
            references[key] = reference

    return references


def _read_param(reference):
    if reference.descid is not None:
        return reference.owner[reference.descid]
    if reference.param_id is not None:
        return reference.owner[reference.param_id]
    raise RuntimeError("No parameter address for the link.")


def _write_param(reference, link):
    if reference.descid is not None:
        reference.owner[reference.descid] = link
    elif reference.param_id is not None:
        reference.owner[reference.param_id] = link
    else:
        raise RuntimeError("No parameter address for the link.")
    value = _read_param(reference)
    stored = str(value).replace("\\", "/")
    # Cinema 4D normalizes a relative filename parameter to './tex/file'.
    # Both spellings describe the same local link.
    if stored not in (link, "./" + link):
        raise RuntimeError("The owner refused the new link %r." % link)


def _nested_container(owner, container_path):
    container = owner.GetDataInstance()
    for identifier in container_path[:-1]:
        container = container.GetContainerInstance(identifier)
        if container is None:
            raise RuntimeError("The plugin data container is no longer available.")
    return container


def _write_container(reference, link):
    container = _nested_container(reference.owner, reference.container_path)
    container.SetString(reference.container_path[-1], link)
    if container.GetString(reference.container_path[-1]) != link:
        raise RuntimeError("The plugin data container refused the new link %r." % link)


def _url_to_local_path(text):
    if not isinstance(text, str):
        text = str(text)
    if text.startswith("file:"):
        try:
            parsed = urlparse(text)
            path = unquote(parsed.path)
            if parsed.netloc:
                path = "//" + parsed.netloc + path
            if len(path) > 2 and path[0] == "/" and path[2] == ":":
                path = path[1:]
            return path
        except Exception:
            return text
    return text.strip("\"'")


def _graph_value_candidates(value):
    candidates = []
    try:
        candidates.append(str(value))
    except Exception:
        pass
    for method_name in ("GetPath", "GetUrl", "GetString"):
        method = getattr(value, method_name, None)
        if callable(method):
            try:
                text = method()
                if isinstance(text, str):
                    candidates.append(text)
            except Exception:
                pass
    return candidates


def _graph_value_matches(value, reference):
    expected = _normalized(reference.resolved)
    raw_match = _normalized(reference.raw) if reference.raw else ""
    for candidate in _graph_value_candidates(value):
        if candidate == reference.raw or candidate == reference.raw.replace("\\", "/"):
            return True
        local = _url_to_local_path(candidate)
        if os.path.isabs(local):
            try:
                if _normalized(local) == expected:
                    return True
            except Exception:
                pass
        if raw_match and _normalized(candidate) == raw_match:
            return True
    return False


def _set_graph_port(port, link):
    try:
        result = port.SetPortValue(link)
        if result:
            return
    except Exception:
        pass
    try:
        result = port.SetValue("effectivevalue", link)
        if result:
            return
    except Exception:
        pass
    port.SetDefaultValue(link)


def _write_node_reference(reference, link):
    import maxon

    owner = reference.owner
    node_material = owner.GetNodeMaterialReference()
    if not node_material:
        raise RuntimeError("The node material is no longer available.")
    graph = node_material.GetGraph(reference.node_space)
    if graph is None or graph.IsNullValue():
        raise RuntimeError("The node material graph is not available.")
    with graph.BeginTransaction() as transaction:
        node = graph.GetNode(maxon.NodePath(reference.node_path))
        if node.IsNullValue():
            raise RuntimeError("The asset node is no longer in the graph.")
        targets = []
        # Some node spaces report only the true node (which owns the texture
        # port), while others report the port path itself. Handle both.
        try:
            own_value = node.GetValue("effectivevalue")
        except Exception:
            own_value = None
        if own_value is not None and _graph_value_matches(own_value, reference):
            targets.append(node)
        try:
            ports = node.GetInputs().GetInnerNodes(
                mask=maxon.NODE_KIND.INPORT, includeThis=False
            )
        except Exception:
            ports = []
        for port in ports:
            try:
                value = port.GetValue("effectivevalue")
            except Exception:
                try:
                    value = port.GetPortValue()
                except Exception:
                    continue
            if _graph_value_matches(value, reference):
                targets.append(port)
        if not targets:
            raise RuntimeError("The asset port is no longer in the node graph.")
        for port in targets:
            _set_graph_port(port, link)
        transaction.Commit()


def _apply_link_update(reference, link):
    if reference.kind == "container":
        _write_container(reference, link)
    elif reference.kind == "node":
        _write_node_reference(reference, link)
    else:
        _write_param(reference, link)


def collect_assets(doc, progress=None):
    """Collect the active saved document's assets in tex and localize links.

    Returns None for an unsaved document (a strict no-op). Otherwise returns
    CollectionResult. A single link which cannot be copied or rewritten is
    left untouched and counted in links_invalid.
    """
    if not project_is_saved(doc):
        return None
    doc_path = os.path.abspath(doc.GetDocumentPath())
    project_file = os.path.abspath(os.path.join(doc_path, doc.GetDocumentName()))
    tex_dir = os.path.join(doc_path, "tex")
    if os.path.exists(tex_dir) and not os.path.isdir(tex_dir):
        raise RuntimeError("The destination %r exists but is not a folder." % tex_dir)

    references = _discover(doc, doc_path, project_file, progress)
    refs = list(references.values())

    if progress is not None:
        progress.stage("Planning local copies", None)

    valid = [ref for ref in refs if ref.resolved is not None]
    sources = {}
    for reference in valid:
        sources[CORE.source_key(reference.resolved)] = reference.resolved
    try:
        plans = CORE.build_file_plans(sources.values(), tex_dir)
    except Exception:
        traceback.print_exc()
        plans = {}

    for reference in references.values():
        if reference.resolved is None:
            continue
        plan = plans.get(CORE.source_key(reference.resolved))
        if plan is None:
            reference.invalid = True
            reference.error = "the source file disappeared before planning"
        else:
            reference.plan = plan

    file_plans = sorted(
        {id(plan): plan for plan in plans.values()}.values(),
        key=lambda plan: os.path.normcase(plan.destination),
    )
    copy_plans = [plan for plan in file_plans if plan.must_copy]
    if copy_plans:
        try:
            os.makedirs(tex_dir, exist_ok=True)
        except OSError as error:
            for plan in copy_plans:
                plan.error = str(error)

    files_moved = 0
    for index, plan in enumerate(copy_plans):
        if progress is not None:
            progress.count(index, len(copy_plans), "Copying files")
        if plan.error is not None:
            continue
        try:
            CORE.copy_new_file(plan.source, plan.destination)
            plan.created = True
            files_moved += 1
        except FileExistsError:
            if os.path.isfile(plan.destination) and CORE.same_file_content(
                plan.source, plan.destination
            ):
                plan.must_copy = False
            else:
                plan.error = "the destination was created by something else"
        except Exception as error:
            plan.error = str(error)
            traceback.print_exc()
    if progress is not None:
        progress.count(len(copy_plans), len(copy_plans), "Copying files")

    # The copy must exist before any link is pointed at it. A failed copy
    # leaves every reference to that file untouched and therefore invalid.
    for reference in valid:
        plan = reference.plan
        if plan is None:
            continue
        if plan.error is not None:
            reference.invalid = True
            reference.error = plan.error
        elif not os.path.isfile(plan.destination):
            reference.invalid = True
            reference.error = "the local destination is missing"

    pending = [
        reference
        for reference in valid
        if not reference.invalid and reference.plan is not None
    ]
    if pending:
        if progress is not None:
            progress.stage("Updating project links", None)
        undos_added = set()
        try:
            doc.StartUndo()
        except Exception:
            pass
        try:
            for index, reference in enumerate(pending):
                if progress is not None:
                    progress.count(index, len(pending), "Updating project links")
                try:
                    if reference.owner not in undos_added:
                        try:
                            doc.AddUndo(c4d.UNDOTYPE_CHANGE, reference.owner)
                        except Exception:
                            pass
                        undos_added.add(reference.owner)
                    _apply_link_update(reference, reference.plan.link)
                    reference.updated = True
                except Exception as error:
                    reference.invalid = True
                    reference.error = str(error)
                    traceback.print_exc()
        finally:
            try:
                doc.EndUndo()
            except Exception:
                pass
        if progress is not None:
            progress.count(len(pending), len(pending), "Updating project links")

    links_invalid = sum(1 for reference in references.values() if reference.invalid)
    changed = any(reference.updated for reference in references.values())
    if changed:
        try:
            c4d.EventAdd()
        except Exception:
            pass
    return CollectionResult(files_moved, links_invalid, refs)
