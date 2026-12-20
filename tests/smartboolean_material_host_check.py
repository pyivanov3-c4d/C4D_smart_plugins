"""Host check: materials survive Boolean/bevel and the bevel gets its own material."""
import c4d, json, traceback
from pathlib import Path

base = Path(__file__).resolve().parents[1] / 'artifacts/smartBoolean'
report = {'passed': False}


def material(doc, name, color):
    mat = c4d.BaseMaterial(c4d.Mmaterial)
    mat.SetName(name)
    mat[c4d.MATERIAL_COLOR_COLOR] = c4d.Vector(*color)
    doc.InsertMaterial(mat)
    return mat


def cube(name, pos):
    obj = c4d.BaseObject(c4d.Ocube)
    obj.SetName(name)
    obj[c4d.PRIM_CUBE_LEN] = c4d.Vector(100, 100, 100)
    obj.SetAbsPos(c4d.Vector(*pos))
    return obj


def tag(obj, mat):
    texture = c4d.TextureTag()
    texture[c4d.TEXTURETAG_PROJECTION] = c4d.TEXTURETAG_PROJECTION_UVW
    texture.SetMaterial(mat)
    obj.InsertTag(texture)
    return texture


def evaluate(doc, op):
    doc.ExecutePasses(None, True, True, True, c4d.BUILDFLAGS_NONE)
    cache = op.GetCache()
    assert cache is not None and cache.CheckType(c4d.Opolygon)
    return cache


def polygon_cube(doc, name, pos):
    generator = cube(name, pos)
    doc.InsertObject(generator)
    doc.ExecutePasses(None, True, True, True, c4d.BUILDFLAGS_NONE)
    result = c4d.utils.SendModelingCommand(
        command=c4d.MCOMMAND_CURRENTSTATETOOBJECT, list=[generator],
        doc=doc, mode=c4d.MODELINGCOMMANDMODE_ALL, bc=c4d.BaseContainer())
    mesh = result[0]
    generator.Remove()
    doc.InsertObject(mesh)
    mesh.SetName(name)
    for item in list(mesh.GetTags()):
        if item.CheckType(c4d.Ttexture):
            item.Remove()
    return mesh


def polygon_selection(mesh, name, indices):
    item = c4d.BaseTag(c4d.Tpolygonselection)
    item.SetName(name)
    for index in indices:
        item.GetBaseSelect().Select(index)
    mesh.InsertTag(item)
    return item


def selection(mesh, name):
    for item in mesh.GetTags():
        if item.CheckType(c4d.Tpolygonselection) and item.GetName() == name:
            base_select = item.GetBaseSelect()
            return {i for i in range(mesh.GetPolygonCount())
                    if base_select.IsSelected(i)}
    return None


def material_tags(mesh):
    return [item for item in mesh.GetTags() if item.CheckType(c4d.Ttexture)]


def coverage(mesh):
    """Return [(polygon, [material names])] for every polygon."""
    tags = material_tags(mesh)
    restricted = {}
    for item in tags:
        name = item[c4d.TEXTURETAG_RESTRICTION]
        if name:
            restricted[item] = selection(mesh, name)
    result = []
    for i in range(mesh.GetPolygonCount()):
        names = []
        for item in tags:
            selected = restricted.get(item)
            if selected is None or i in selected:
                names.append(item.GetMaterial().GetName() if item.GetMaterial() else None)
        result.append(names)
    return result


def geometry_snapshot(mesh):
    points = [(p.x, p.y, p.z) for p in mesh.GetAllPoints()]
    faces = [(p.a, p.b, p.c, p.d) for p in mesh.GetAllPolygons()]
    uvs = []
    for item in mesh.GetTags():
        if not item.CheckType(c4d.Tuvw):
            continue
        values = []
        for i in range(mesh.GetPolygonCount()):
            corners = item.GetSlow(i)
            values.append([(corners[k].x, corners[k].y, corners[k].z)
                           for k in 'abcd'])
        uvs.append((item.GetName(), values))
    return points, faces, uvs, str(mesh[1099001])


def build_variant(doc, link, points_remove, where, shape):
    red = material(doc, 'Red', (0.8, 0.1, 0.1))
    green = material(doc, 'Green', (0.1, 0.8, 0.1))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = points_remove
    op[1006] = green if link else None
    doc.InsertObject(op)
    if shape == 'cylext':
        a = c4d.BaseObject(c4d.Ocylinder)
        a.SetName('Cylinder')
        a[c4d.PRIM_CYLINDER_RADIUS] = 40
        a[c4d.PRIM_CYLINDER_HEIGHT] = 100
        b = c4d.BaseObject(c4d.Oextrude)
        b.SetName('Extrude')
        b.SetAbsPos(c4d.Vector(50, 0, 0))
        rectangle = c4d.BaseObject(c4d.Osplinerectangle)
        rectangle.SetName('Rectangle')
        rectangle.InsertUnderLast(b)
    else:
        a = cube('A', (0, 0, 0))
        b = cube('B', (50, 0, 0))
    if where == 'center':
        tag(op, red)
    elif where == 'children':
        tag(a, red)
        tag(b, red)
    elif where == 'cyl':
        tag(a, red)
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    return op, red, green


def build(doc, mats, bevel_material=None, points_remove=False, width=5.0):
    op = c4d.BaseObject(1069992)
    assert op is not None
    op[1000] = 1  # union
    op[1001] = width
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = points_remove
    op[1006] = bevel_material
    doc.InsertObject(op)
    red, blue = mats
    a = cube('A', (0, 0, 0))
    tag(a, red)
    b = cube('B', (50, 0, 0))
    tag(b, blue)
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    return op


def check_all_material_links(mesh, allowed):
    for item in material_tags(mesh):
        linked = item.GetMaterial()
        assert linked is not None, 'Texture tag lost its material link'
        assert any(linked == mat for mat in allowed), linked.GetName()


passed_cases = []
doc = None
try:
    # Default bevel material: first material of the first submesh.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    op = build(doc, (red, blue), None, False, 5.0)
    mesh = evaluate(doc, op)
    assert mesh.GetPolygonCount() > 30
    check_all_material_links(mesh, (red, blue))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Blue'}, names
    bevel = selection(mesh, 'smartBoolean bevel')
    assert bevel, 'Bevel polygon selection is missing'
    coverage_map = coverage(mesh)
    bevel_names = {name for i in bevel for name in coverage_map[i]}
    assert bevel_names == {'Red'}, bevel_names
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount())), 'Overlapping or missing material assignment'
    passed_cases.append('default bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Explicit linked material, also when it is not used by any input tag.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    green = material(doc, 'Green', (0, 1, 0))
    op = build(doc, (red, blue), green, False, 5.0)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue, green))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Blue', 'Green'}, names
    bevel = selection(mesh, 'smartBoolean bevel')
    coverage_map = coverage(mesh)
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    passed_cases.append('explicit bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Single unrestricted material: original faces are restricted so the
    # explicit bevel material never fights the source tag.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    green = material(doc, 'Green', (0, 1, 0))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    op[1006] = green
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    tag(a, red)
    b = cube('B', (50, 0, 0))
    tag(b, red)
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, green))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Green'}, names
    original = selection(mesh, 'smartBoolean original')
    bevel = selection(mesh, 'smartBoolean bevel')
    assert bevel is not None
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    if original is not None:
        assert original.isdisjoint(bevel)
        assert original | bevel == set(range(mesh.GetPolygonCount()))
    assert {name for i in range(mesh.GetPolygonCount())
            if i not in bevel for name in coverage_map[i]} == {'Red'}
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    passed_cases.append('same source material with explicit bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Points Remove rebuild path must keep the material assignment.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    op = build(doc, (red, blue), None, True, 5.0)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Blue'}, names
    bevel = selection(mesh, 'smartBoolean bevel')
    assert bevel
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert {name for i in bevel for name in coverage_map[i]} == {'Red'}
    passed_cases.append('points remove rebuild')
    c4d.documents.KillDocument(doc); doc = None

    # No bevel width: no bevel material/selection is added and materials stay.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    op = build(doc, (red, blue), None, False, 0.0)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue))
    assert {item.GetMaterial().GetName() for item in material_tags(mesh)} == {'Red', 'Blue'}
    assert selection(mesh, 'smartBoolean bevel') is None
    passed_cases.append('no bevel')
    c4d.documents.KillDocument(doc); doc = None

    # One child: no Boolean and no bevel, but its material must survive.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    op = c4d.BaseObject(1069992)
    op[1001] = 5.0
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    tag(a, red)
    a.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red,))
    assert {item.GetMaterial().GetName() for item in material_tags(mesh)} == {'Red'}
    assert selection(mesh, 'smartBoolean bevel') is None
    passed_cases.append('single submesh material')
    c4d.documents.KillDocument(doc); doc = None

    # First material of the first submesh across a nested hierarchy.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    doc.InsertObject(op)
    group = c4d.BaseObject(c4d.Onull)
    group.SetName('Group')
    group.InsertUnderLast(op)
    a = cube('A', (0, 0, 0))
    tag(a, blue)
    a.InsertUnderLast(group)
    b = cube('B', (50, 0, 0))
    tag(b, red)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue))
    bevel = selection(mesh, 'smartBoolean bevel')
    coverage_map = coverage(mesh)
    assert {name for i in bevel for name in coverage_map[i]} == {'Blue'}
    passed_cases.append('first material of nested first submesh')
    c4d.documents.KillDocument(doc); doc = None

    # Single direct child whose hierarchy contains several submeshes: one_mesh
    # joins them; every material must survive the native Join.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    op = c4d.BaseObject(1069992)
    op[1001] = 5.0
    doc.InsertObject(op)
    group = c4d.BaseObject(c4d.Onull)
    group.SetName('Group')
    group.InsertUnderLast(op)
    a = cube('A', (0, 0, 0))
    tag(a, red)
    a.InsertUnderLast(group)
    b = cube('B', (150, 0, 0))
    tag(b, blue)
    b.InsertUnderLast(group)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue))
    assert {item.GetMaterial().GetName() for item in material_tags(mesh)} == {'Red', 'Blue'}
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    passed_cases.append('joined submeshes preserve materials')
    c4d.documents.KillDocument(doc); doc = None

    # Restricted source material tags on an editable submesh must survive.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    blue = material(doc, 'Blue', (0, 0, 1))
    green = material(doc, 'Green', (0, 1, 0))
    a = polygon_cube(doc, 'A', (0, 0, 0))
    polygon_selection(a, 'Red faces', range(3))
    polygon_selection(a, 'Blue faces', range(3, 6))
    first = c4d.TextureTag(); first.SetMaterial(red)
    first[c4d.TEXTURETAG_RESTRICTION] = 'Red faces'
    a.InsertTag(first)
    second = c4d.TextureTag(); second.SetMaterial(blue)
    second[c4d.TEXTURETAG_RESTRICTION] = 'Blue faces'
    a.InsertTag(second)
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    op[1006] = green
    doc.InsertObject(op)
    b = cube('B', (50, 0, 0))
    tag(b, green)
    a.Remove(); a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue, green))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Blue', 'Green'}, names
    bevel = selection(mesh, 'smartBoolean bevel')
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    originals = {name for i in range(mesh.GetPolygonCount())
                 if i not in bevel for name in coverage_map[i]}
    assert originals == {'Red', 'Blue', 'Green'}, originals
    passed_cases.append('restricted source materials')
    c4d.documents.KillDocument(doc); doc = None

    # Same source material on both operands with Points Remove: allows the
    # rebuilt selection transfer to succeed with restricted material tags.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (1, 0, 0))
    green = material(doc, 'Green', (0, 1, 0))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = True
    op[1006] = green
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    tag(a, red)
    b = cube('B', (50, 0, 0))
    tag(b, red)
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, green))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Green'}, names
    bevel = selection(mesh, 'smartBoolean bevel')
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    report['same_material_points_remove_status'] = str(mesh[1099001])
    passed_cases.append('same material with points remove')
    c4d.documents.KillDocument(doc); doc = None

    # Untextured inputs + explicit bevel material + Points Remove: the
    # rebuilt transition path runs with a restricted bevel material tag.
    doc = c4d.documents.BaseDocument()
    green = material(doc, 'Green', (0, 1, 0))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = True
    op[1006] = green
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    b = cube('B', (50, 0, 0))
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (green,))
    bevel = selection(mesh, 'smartBoolean bevel')
    coverage_map = coverage(mesh)
    assert bevel
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    assert all(not coverage_map[i] for i in range(mesh.GetPolygonCount())
               if i not in bevel)
    assert material_tags(mesh)[0].GetMaterial().GetName() == 'Green'
    report['untextured_points_remove_status'] = str(mesh[1099001])
    passed_cases.append('untextured explicit bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Material tag on the smartBoolean generator itself: its material must keep
    # the source faces while the bevel material only covers the new faces.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (0.8, 0.1, 0.1))
    green = material(doc, 'Green', (0.1, 0.8, 0.1))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    op[1006] = green
    tag(op, red)
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    b = cube('B', (50, 0, 0))
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, green))
    assert {item.GetMaterial().GetName() for item in material_tags(mesh)} == {'Red', 'Green'}
    bevel = selection(mesh, 'smartBoolean bevel')
    generator_faces = selection(mesh, 'smartBoolean generator material')
    assert bevel and generator_faces
    assert bevel.isdisjoint(generator_faces)
    assert bevel | generator_faces == set(range(mesh.GetPolygonCount()))
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    assert {name for i in generator_faces for name in coverage_map[i]} == {'Red'}
    passed_cases.append('generator material with bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Without a bevel material the generator material covers all faces.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (0.8, 0.1, 0.1))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    tag(op, red)
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    b = cube('B', (50, 0, 0))
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red,))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red'}, names
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert selection(mesh, 'smartBoolean bevel') is None
    passed_cases.append('generator material without bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Generator material fills only faces no child material covers.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (0.8, 0.1, 0.1))
    blue = material(doc, 'Blue', (0.1, 0.1, 0.8))
    green = material(doc, 'Green', (0.1, 0.8, 0.1))
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    op[1006] = green
    tag(op, blue)
    doc.InsertObject(op)
    a = cube('A', (0, 0, 0))
    tag(a, red)
    b = cube('B', (50, 0, 0))
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, blue, green))
    names = {item.GetMaterial().GetName() for item in material_tags(mesh)}
    assert names == {'Red', 'Blue', 'Green'}, names
    bevel = selection(mesh, 'smartBoolean bevel')
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    assert 'Red' in {name for i in range(mesh.GetPolygonCount())
                     if i not in bevel for name in coverage_map[i]}
    assert 'Blue' in {name for i in range(mesh.GetPolygonCount())
                      if i not in bevel for name in coverage_map[i]}
    passed_cases.append('generator material fills uncovered faces')
    c4d.documents.KillDocument(doc); doc = None

    # Adding a bevel material must not change geometry, UVs or the cleanup path.
    parity = []
    for shape, where, points_remove in (
            ('cubes', 'none', False), ('cubes', 'none', True),
            ('cubes', 'center', False), ('cubes', 'center', True),
            ('cubes', 'children', False), ('cubes', 'children', True),
            ('cylext', 'center', True), ('cylext', 'children', True)):
        snapshots = []
        for link in (False, True):
            variant_doc = c4d.documents.BaseDocument()
            variant_op, _, _ = build_variant(variant_doc, link, points_remove,
                                             where, shape)
            variant_mesh = evaluate(variant_doc, variant_op)
            snapshots.append(geometry_snapshot(variant_mesh))
            if link:
                bevel_tags = [item for item in material_tags(variant_mesh)
                              if item.GetMaterial() is not None
                              and item.GetMaterial().GetName() == 'Green'
                              and item[c4d.TEXTURETAG_RESTRICTION].startswith('smartBoolean bevel')]
                assert bevel_tags, (shape, where, points_remove)
                assert all(item[c4d.TEXTURETAG_PROJECTION] == c4d.TEXTURETAG_PROJECTION_UVW
                           for item in bevel_tags), (shape, where, points_remove)
            c4d.documents.KillDocument(variant_doc)
        assert snapshots[0] == snapshots[1], (shape, where, points_remove)
        parity.append('%s/%s/PR=%s' % (shape, where, points_remove))
    report['uv_parity_cases'] = parity
    passed_cases.append('bevel material leaves geometry and UVs unchanged')

    # Material tag on an upper Group above the generator.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (0.8, 0.1, 0.1))
    green = material(doc, 'Green', (0.1, 0.8, 0.1))
    group = c4d.BaseObject(c4d.Onull)
    group.SetName('Group')
    group_tag = tag(group, red)
    doc.InsertObject(group)
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    op[1006] = green
    op.InsertUnderLast(group)
    a = cube('A', (0, 0, 0))
    b = cube('B', (50, 0, 0))
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red, green))
    assert {item.GetMaterial().GetName() for item in material_tags(mesh)} == {'Red', 'Green'}
    bevel = selection(mesh, 'smartBoolean bevel')
    inherited = selection(mesh, 'smartBoolean generator material')
    assert bevel and inherited
    assert bevel.isdisjoint(inherited)
    assert bevel | inherited == set(range(mesh.GetPolygonCount()))
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert {name for i in bevel for name in coverage_map[i]} == {'Green'}
    assert {name for i in inherited for name in coverage_map[i]} == {'Red'}
    bevel_tag = next(item for item in material_tags(mesh)
                     if item.GetMaterial().GetName() == 'Green')
    assert bevel_tag[c4d.TEXTURETAG_PROJECTION] == group_tag[c4d.TEXTURETAG_PROJECTION]
    passed_cases.append('upper group material with bevel material')
    c4d.documents.KillDocument(doc); doc = None

    # Same upper Group material, no bevel material: it covers the whole result.
    doc = c4d.documents.BaseDocument()
    red = material(doc, 'Red', (0.8, 0.1, 0.1))
    group = c4d.BaseObject(c4d.Onull)
    group.SetName('Group')
    tag(group, red)
    doc.InsertObject(group)
    op = c4d.BaseObject(1069992)
    op[1000] = 1
    op[1001] = 5.0
    op[1002] = 3
    op[1003] = 1.0
    op[1004] = False
    op.InsertUnderLast(group)
    a = cube('A', (0, 0, 0))
    b = cube('B', (50, 0, 0))
    a.InsertUnderLast(op)
    b.InsertUnderLast(op)
    mesh = evaluate(doc, op)
    check_all_material_links(mesh, (red,))
    assert {item.GetMaterial().GetName() for item in material_tags(mesh)} == {'Red'}
    coverage_map = coverage(mesh)
    assert all(len(coverage_map[i]) == 1 for i in range(mesh.GetPolygonCount()))
    assert selection(mesh, 'smartBoolean bevel') is None
    passed_cases.append('upper group material without bevel material')
    c4d.documents.KillDocument(doc); doc = None

    report.update(passed=True, cases=passed_cases)
except BaseException:
    report['error'] = traceback.format_exc()
    traceback.print_exc()
finally:
    if doc is not None:
        c4d.documents.KillDocument(doc)
    base.mkdir(parents=True, exist_ok=True)
    (base / 'material-host.json').write_text(json.dumps(report, indent=2))
    print('MATERIAL_REPORT', json.dumps(report))
