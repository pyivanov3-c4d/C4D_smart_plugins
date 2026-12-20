"""Offline topology/selection regression checks. Does not emulate C4D's engine."""
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch, Mock, MagicMock

class Selection:
    def __init__(self, selected=()): self.selected=set(selected)
    def DeselectAll(self): self.selected.clear()
    def Merge(self, other): self.selected.update(other.selected)
    def IsSelected(self, i): return i in self.selected
    def Select(self, i): self.selected.add(i)

class Mesh:
    def __init__(self, points, polys):
        self.points=[types.SimpleNamespace(x=x,y=y,z=z) for x,y,z in points]
        self.polys=[types.SimpleNamespace(a=p[0],b=p[1],c=p[2],d=p[-1]) for p in polys]
        self.selection=Selection()
        self.tags=[]
    def GetAllPoints(self): return self.points
    def GetAllPolygons(self): return self.polys
    def GetPolygonCount(self): return len(self.polys)
    def GetEdgeS(self): return self.selection
    def GetTags(self): return self.tags
    def CheckType(self, kind): return kind==5100
    def GetMl(self): return None
    def InsertTag(self, tag, pred=None):
        tag.mesh=self
        if pred is None:
            self.tags.insert(0,tag)
        else:
            self.tags.insert(self.tags.index(pred)+1,tag)
    def GetLastTag(self):
        return self.tags[-1] if self.tags else None
    def GetDown(self): return None
    def GetNext(self): return None

fake=types.ModuleType('c4d')
fake.plugins=types.SimpleNamespace(ObjectData=object)
fake.bitmaps=fake.documents=fake.utils=types.SimpleNamespace()
fake.Tedgeselection=5701
fake.Tpoint,fake.Tpolygon,fake.Tphong=5600,5604,5612
fake.Tnormal,fake.Ttexture,fake.Tuvw=5711,5616,5671
fake.TEXTURETAG_RESTRICTION=1001
fake.TEXTURETAG_PROJECTION=1000
fake.TEXTURETAG_PROJECTION_UVW=6
fake.HIERARCHYCLONEFLAGS_ASPOLY=1
fake.Tpolygonselection=5673
fake.BaseMaterial=object
fake.Opolygon=5100
with patch.dict(sys.modules, {'c4d':fake}):
    sb=runpy.run_path(str(Path(__file__).resolve().parents[1]/'smartBoolean/smart_boolean.pyp'))

class FakeTag:
    def __init__(self, kind, name=''):
        self.kind=kind; self.name=name; self.material=None; self.restriction=''
        self.projection=0; self.selection=Selection(); self.mesh=None
    def GetType(self): return self.kind
    def CheckType(self, kind): return kind==self.kind
    def GetName(self): return self.name
    def SetName(self, name): self.name=name
    def GetMaterial(self): return self.material
    def SetMaterial(self, material): self.material=material
    def GetBaseSelect(self): return self.selection
    def __getitem__(self, key):
        if key==fake.TEXTURETAG_RESTRICTION: return self.restriction
        if key==fake.TEXTURETAG_PROJECTION: return self.projection
        raise KeyError(key)
    def __setitem__(self, key, value):
        if key==fake.TEXTURETAG_RESTRICTION: self.restriction=value
        elif key==fake.TEXTURETAG_PROJECTION: self.projection=value
        else: raise KeyError(key)
    def Remove(self):
        if self.mesh is not None and self in self.mesh.tags:
            self.mesh.tags.remove(self)
    def GetClone(self):
        clone=FakeTag(self.kind,self.name)
        clone.material=self.material; clone.restriction=self.restriction
        clone.projection=self.projection
        return clone

class FakeMaterial:
    def __init__(self, name):
        self.name=name; self.clone=None
    def GetName(self): return self.name
    def GetClone(self):
        self.clone=FakeMaterial(self.name)
        return self.clone

class FakeDoc:
    def __init__(self): self.materials=[]
    def InsertMaterial(self, material): self.materials.append(material)

def install_fake_tags():
    fake.BaseTag=lambda kind: FakeTag(kind)
    fake.TextureTag=lambda: FakeTag(fake.Ttexture)
    fake.Tpolygonselection=5673

def tetra():
    return Mesh([(0,0,0),(1,0,0),(0,1,0),(0,0,1)],
                [(0,2,1),(0,1,3),(1,2,3),(2,0,3)])

class TopologyTests(unittest.TestCase):
    def test_cached_generator_does_not_start_progress(self):
        op=MagicMock();cached=object()
        op.GetAndCheckHierarchyClone.return_value={'dirty':False,'clone':cached}
        with patch.object(sb['progress_ui'],'Progress') as progress:
            result=sb['SmartBoolean'].GetVirtualObjects(object(),op,MagicMock())
        self.assertIs(result,cached);progress.assert_not_called()

    def test_conversion_progress_closes_on_error(self):
        job=Mock()
        fn=sb['convert_and_hide']
        with patch.object(sb['progress_ui'],'Progress',return_value=job),patch.dict(fn.__globals__,_convert_and_hide=Mock(side_effect=RuntimeError('failed'))):
            with self.assertRaises(RuntimeError):fn(Mock())
        job.stage.assert_called_once();job.close.assert_called_once()

    def test_generator_cancellation_always_closes_progress(self):
        op=MagicMock();op.GetAndCheckHierarchyClone.return_value={'dirty':True,'clone':Mock()}
        job=Mock();job.stage.side_effect=sb['progress_ui'].Cancelled()
        empty=object()
        with patch.object(sb['progress_ui'],'Progress',return_value=job),patch.object(fake,'threading',types.SimpleNamespace(GeGetCurrentThread=lambda:None),create=True):
            result=sb['SmartBoolean'].GetVirtualObjects(object(),op,MagicMock())
        self.assertIsNone(result);job.close.assert_called_once()

    def test_convert_and_hide_preserves_source_and_orders_copy(self):
        fn=sb['_convert_and_hide'];op=MagicMock();child=MagicMock();grandchild=MagicMock();copy=MagicMock()
        op.GetDown.return_value=child;child.GetDown.return_value=grandchild
        child.GetNext.return_value=None;grandchild.GetDown.return_value=None;grandchild.GetNext.return_value=None
        copy.GetDown.return_value=None;copy.CheckType.return_value=True;copy.GetPolygonCount.return_value=4
        op.GetName.return_value='Boolean';doc=op.GetDocument.return_value
        constants=dict(threading=types.SimpleNamespace(GeIsMainThread=lambda:True),StopAllThreads=Mock(),
            MCOMMAND_CURRENTSTATETOOBJECT=245,Opolygon=5100,MODE_UNDEF=2,MODE_OFF=1,
            UNDOTYPE_NEWOBJ=1,UNDOTYPE_CHANGE=2,SELECTION_NEW=0,EventAdd=Mock())
        def evaluate(*args):
            for node in (op,child,grandchild):node.SetDeformMode.assert_not_called()
            return [copy]
        with patch.multiple(fake,create=True,**constants),patch.dict(fn.__globals__,command=Mock(side_effect=evaluate)):
            self.assertIs(fn(op),copy)
        doc.InsertObject.assert_called_once_with(copy,parent=op.GetUp(),pred=op)
        copy.SetMl.assert_called_once_with(op.GetMl())
        copy.SetName.assert_called_once_with('Boolean (converted)')
        for node in (op,child,grandchild):
            node.SetDeformMode.assert_called_once_with(False)
            node.SetEditorMode.assert_called_once_with(1)
            node.SetRenderMode.assert_called_once_with(1)
        self.assertEqual(doc.AddUndo.call_count,4)
        doc.StartUndo.assert_called_once();doc.EndUndo.assert_called_once()

    def test_failed_conversion_does_not_hide_source(self):
        fn=sb['_convert_and_hide'];op=MagicMock()
        with patch.multiple(fake,create=True,threading=types.SimpleNamespace(GeIsMainThread=lambda:True),
                StopAllThreads=Mock(),MCOMMAND_CURRENTSTATETOOBJECT=245),patch.dict(fn.__globals__,command=Mock(return_value=False)):
            with self.assertRaises(RuntimeError):fn(op)
        op.SetDeformMode.assert_not_called();op.SetEditorMode.assert_not_called()
        op.GetDocument().StartUndo.assert_not_called()

    def test_points_remove_default_is_off(self):
        op={}
        self.assertTrue(sb['SmartBoolean'].Init(types.SimpleNamespace(InitAttr=lambda *a:None),op))
        self.assertIs(op[sb['POINTS_REMOVE']],False)
    def test_points_remove_controls_both_heavy_passes(self):
        import re
        source=(Path(__file__).resolve().parents[1]/'smartBoolean/smart_boolean.pyp').read_text(encoding='utf-8-sig')
        constants={name:name for name in re.findall(r'c4d\.((?:MDATA_|MODELINGCOMMANDMODE_|ID_XBEVEL)[A-Z_0-9]*)',source)}
        constants['BaseContainer']=dict
        fn=sb['bevel']; context=fn.__globals__
        for enabled in (False,True):
            mesh=MagicMock(); candidate=MagicMock(); mesh.GetClone.return_value=candidate
            mesh.GetRad.return_value.GetLength.return_value=100.
            candidate.GetTags.return_value=[]
            prepare=Mock(return_value=mesh); finish=Mock(return_value=candidate)
            with patch.multiple(fake,create=True,**constants),patch.dict(context,
                seam_selection=Mock(return_value=1),sound_mesh=Mock(return_value=True),
                mesh_arrays=Mock(return_value=([],[])),
                command=Mock(return_value=True),prepare_bevel=prepare,finish_bevel=finish):
                fn(MagicMock(),mesh,10,3,1,enabled)
            self.assertEqual(prepare.call_count,int(enabled))
            self.assertEqual(finish.call_count,int(enabled))
    def test_native_geometry_storage_does_not_disable_retopology(self):
        mesh=tetra()
        def tag(kind,name=''):
            return types.SimpleNamespace(GetType=lambda:kind,
                CheckType=lambda t:t==kind,GetName=lambda:name)
        # Exact tag inventory observed on the user's evaluated mesh.
        mesh.tags=[tag(fake.Tphong),tag(fake.Tedgeselection,sb['SEAM']),
                   tag(fake.Tuvw),tag(fake.Tpolygon),tag(fake.Tpoint)]
        self.assertTrue(sb['topology_tags_supported'](mesh))
        mesh.tags.append(tag(999999))
        self.assertFalse(sb['topology_tags_supported'](mesh))
    def test_closed_tetrahedron(self):
        self.assertTrue(sb['sound_mesh'](tetra(),True))
    def test_hole_rejected_for_closed_input(self):
        mesh=tetra(); mesh.polys.pop()
        self.assertFalse(sb['sound_mesh'](mesh,True))
        self.assertTrue(sb['sound_mesh'](mesh,False))
    def test_nonmanifold_rejected(self):
        mesh=tetra(); mesh.polys.append(mesh.polys[0])
        self.assertFalse(sb['sound_mesh'](mesh))
    def test_nan_rejected(self):
        mesh=tetra(); mesh.points[0].x=float('nan')
        self.assertFalse(sb['sound_mesh'](mesh))
    def test_empty_bevel_result_rejected(self):
        self.assertFalse(sb['sound_mesh'](Mesh([],[]),True))
    def test_out_of_range_face_rejected(self):
        mesh=tetra(); mesh.polys[0].a=8
        self.assertFalse(sb['sound_mesh'](mesh))
    def test_seam_selects_both_sides_only(self):
        mesh=tetra()
        tag=types.SimpleNamespace(CheckType=lambda t:t==5701,
            GetName=lambda:sb['SEAM'],GetBaseSelect=lambda:Selection([3]))
        mesh.tags=[tag]
        self.assertEqual(sb['seam_selection'](mesh),1)
        self.assertEqual(mesh.selection.selected,{3,4})
    def test_no_intersection_does_not_bevel_all_edges(self):
        mesh=tetra(); mesh.selection.Select(0)
        self.assertIs(sb['bevel'](None,mesh,10,3,1),mesh)
        self.assertEqual(mesh.selection.selected,set())
    def test_zero_width_bypasses_modeling(self):
        mesh=tetra()
        self.assertIs(sb['bevel'](None,mesh,0,3,1),mesh)

    def test_restricted_texture_tags_force_conservative_cleanup(self):
        mesh=tetra()
        texture=FakeTag(fake.Ttexture,'Material'); texture.restriction='Material #0'
        mesh.tags=[texture,FakeTag(fake.Tpolygonselection,'Material #0')]
        self.assertFalse(sb['topology_tags_supported'](mesh))
        texture.restriction=''
        self.assertTrue(sb['topology_tags_supported'](mesh))

    def test_first_material_uses_first_submesh(self):
        mesh=tetra()
        first=FakeMaterial('A'); second=FakeMaterial('B')
        one=FakeTag(fake.Ttexture); one.material=first
        two=FakeTag(fake.Ttexture); two.material=second
        mesh.tags=[one,two]
        self.assertIs(sb['first_material'](mesh),first)
        mesh.tags=[FakeTag(fake.Tuvw)]
        self.assertIsNone(sb['first_material'](mesh))

    def test_prepare_and_restore_materials_clones_once(self):
        one=FakeMaterial('M1'); two=FakeMaterial('M2')
        mesh=tetra()
        tags=[]
        for material in (one,one,two):
            texture=FakeTag(fake.Ttexture); texture.material=material; tags.append(texture)
        mesh.tags=tags
        doc=FakeDoc()
        pairs=sb['prepare_materials'](mesh,doc)
        self.assertEqual(len(pairs),2)
        self.assertEqual(len(doc.materials),2)
        self.assertIs(tags[0].GetMaterial(),tags[1].GetMaterial())
        self.assertIsNot(tags[0].GetMaterial(),one)
        self.assertIsNot(tags[2].GetMaterial(),two)
        sb['restore_materials'](mesh,pairs)
        self.assertIs(tags[0].GetMaterial(),one)
        self.assertIs(tags[1].GetMaterial(),one)
        self.assertIs(tags[2].GetMaterial(),two)

    def test_apply_bevel_material_covers_only_new_faces(self):
        install_fake_tags()
        mesh=tetra()
        red=FakeMaterial('Red'); green=FakeMaterial('Green')
        texture=FakeTag(fake.Ttexture); texture.material=red
        mesh.tags=[texture]
        original=sb['select_polygons'](mesh,range(2),sb['ORIGINAL_SELECTION'])
        bevel_name=sb['bevel_face_selection'](mesh,original)
        self.assertIsNone(sb['selection_tag'](mesh,original))
        sb['apply_bevel_material'](mesh,bevel_name,green)
        self.assertEqual(texture.GetMaterial(),red)
        self.assertIsNotNone(sb['selection_tag'](mesh,texture.restriction))
        bevel=sb['selection_tag'](mesh,bevel_name)
        self.assertIsNotNone(bevel)
        selected={i for i in range(4) if bevel.GetBaseSelect().IsSelected(i)}
        self.assertEqual(selected,{2,3})
        added=[tag for tag in mesh.GetTags()
               if tag.CheckType(fake.Ttexture) and tag is not texture]
        self.assertEqual(len(added),1)
        self.assertIs(added[0].GetMaterial(),green)
        self.assertEqual(added[0].restriction,bevel_name)

    def test_bevel_material_skips_empty_new_face_set(self):
        install_fake_tags()
        mesh=tetra()
        red=FakeMaterial('Red'); green=FakeMaterial('Green')
        texture=FakeTag(fake.Ttexture); texture.material=red
        mesh.tags=[texture]
        original=sb['select_polygons'](mesh,range(4),sb['ORIGINAL_SELECTION'])
        bevel_name=sb['bevel_face_selection'](mesh,original)
        self.assertIsNone(bevel_name)
        sb['apply_bevel_material'](mesh,bevel_name,green)
        self.assertIsNone(sb['selection_tag'](mesh,original))
        self.assertEqual([tag for tag in mesh.GetTags()
                          if tag.CheckType(fake.Ttexture)],[texture])

    def test_submesh_material_isolation_keeps_names_unique(self):
        install_fake_tags()
        red=FakeMaterial('Red')
        mesh=tetra()
        texture=FakeTag(fake.Ttexture); texture.material=red
        mesh.tags=[texture]
        used=set()
        sb['isolate_submesh_materials'](mesh,used)
        self.assertEqual(texture.restriction,'smartBoolean material')
        selection=sb['selection_tag'](mesh,texture.restriction)
        self.assertEqual({i for i in range(4)
                          if selection.GetBaseSelect().IsSelected(i)},set(range(4)))
        second=tetra()
        reused=FakeTag(fake.Tpolygonselection,'smartBoolean material')
        other=FakeTag(fake.Ttexture); other.material=red
        other.restriction='smartBoolean material'
        second.tags=[other,reused]
        sb['isolate_submesh_materials'](second,used)
        self.assertNotEqual(reused.GetName(),'smartBoolean material')
        self.assertEqual(other.restriction,reused.GetName())

    def test_generator_material_covers_only_uncovered_polygons(self):
        install_fake_tags()
        mesh=tetra()
        green=FakeMaterial('Green'); blue=FakeMaterial('Blue')
        child=sb['select_polygons'](mesh,range(2),'child cover')
        child_tag=FakeTag(fake.Ttexture); child_tag.material=green
        child_tag.restriction=child
        mesh.tags.append(child_tag)
        generator_tag=FakeTag(fake.Ttexture); generator_tag.material=blue
        generator=types.SimpleNamespace(GetTags=lambda:[generator_tag],GetUp=lambda:None)
        sb['apply_generator_materials'](mesh,generator)
        tags=[tag for tag in mesh.GetTags() if tag.CheckType(fake.Ttexture)]
        self.assertEqual(len(tags),2)
        added=[tag for tag in tags if tag is not child_tag][0]
        self.assertIsNot(added,generator_tag)
        self.assertIs(added.GetMaterial(),blue)
        self.assertIs(added.mesh,mesh)
        allowed=sb['selection_tag'](mesh,added.restriction)
        self.assertIsNotNone(allowed)
        self.assertEqual({i for i in range(4)
                          if allowed.GetBaseSelect().IsSelected(i)},{2,3})
        self.assertEqual(sb['covered_polygons'](mesh),{0,1,2,3})

    def test_generator_material_stays_unrestricted_when_all_faces_are_open(self):
        install_fake_tags()
        mesh=tetra()
        blue=FakeMaterial('Blue')
        generator_tag=FakeTag(fake.Ttexture); generator_tag.material=blue
        generator=types.SimpleNamespace(GetTags=lambda:[generator_tag],GetUp=lambda:None)
        sb['apply_generator_materials'](mesh,generator)
        tags=[tag for tag in mesh.GetTags() if tag.CheckType(fake.Ttexture)]
        self.assertEqual(len(tags),1)
        self.assertEqual(tags[0].restriction,'')
        self.assertIs(tags[0].GetMaterial(),blue)

    def test_bevel_material_copies_mapping_settings_from_template(self):
        install_fake_tags()
        mesh=tetra()
        green=FakeMaterial('Green')
        template=FakeTag(fake.Ttexture); template.projection=6
        original=sb['select_polygons'](mesh,range(2),sb['ORIGINAL_SELECTION'])
        bevel_name=sb['bevel_face_selection'](mesh,original)
        sb['apply_bevel_material'](mesh,bevel_name,green,template)
        added=[tag for tag in mesh.GetTags()
               if tag.CheckType(fake.Ttexture)][0]
        self.assertEqual(added.projection,6)
        self.assertEqual(added.restriction,bevel_name)
        self.assertIs(added.GetMaterial(),green)
        self.assertIsNot(added,template)

    def test_bevel_material_default_projection_uses_uvw(self):
        install_fake_tags()
        mesh=tetra()
        green=FakeMaterial('Green')
        original=sb['select_polygons'](mesh,range(2),sb['ORIGINAL_SELECTION'])
        bevel_name=sb['bevel_face_selection'](mesh,original)
        sb['apply_bevel_material'](mesh,bevel_name,green)
        added=[tag for tag in mesh.GetTags()
               if tag.CheckType(fake.Ttexture)][0]
        self.assertEqual(added.projection,fake.TEXTURETAG_PROJECTION_UVW)

    def test_ancestor_material_fills_uncovered_faces(self):
        install_fake_tags()
        mesh=tetra()
        green=FakeMaterial('Green'); blue=FakeMaterial('Blue')
        child=sb['select_polygons'](mesh,range(2),'child cover')
        child_tag=FakeTag(fake.Ttexture); child_tag.material=green
        child_tag.restriction=child
        mesh.tags.append(child_tag)
        ancestor_tag=FakeTag(fake.Ttexture); ancestor_tag.material=blue
        ancestor=types.SimpleNamespace(GetTags=lambda:[ancestor_tag],GetUp=lambda:None)
        generator=types.SimpleNamespace(GetTags=lambda:[],GetUp=lambda:ancestor)
        sb['apply_generator_materials'](mesh,generator)
        tags=[tag for tag in mesh.GetTags() if tag.CheckType(fake.Ttexture)]
        self.assertEqual(len(tags),2)
        added=[tag for tag in tags if tag is not child_tag][0]
        self.assertIs(added.GetMaterial(),blue)
        allowed=sb['selection_tag'](mesh,added.restriction)
        self.assertEqual({i for i in range(4)
                          if allowed.GetBaseSelect().IsSelected(i)},{2,3})

if __name__=='__main__': unittest.main()
