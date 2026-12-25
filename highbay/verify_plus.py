import sys
from pxr import Usd,UsdGeom,UsdShade,UsdPhysics,UsdUtils
from pathlib import Path
import numpy as np
from PIL import Image
from collections import Counter
root=Path.home()/'xpro'
source=root/'Highbay_Live_EGO_MPC_2026-11-25/OceanSim-Highbay/data/Platform_new/Platform.final.usd'
enh=Path(sys.argv[1])/'Platform.final.usd'
a,b=[Usd.Stage.Open(str(f)) for f in [source,enh]]
assert not b.GetCompositionErrors(),b.GetCompositionErrors()
layers,assets,missing=UsdUtils.ComputeAllDependencies(str(enh))
print('Dependencies',len(layers),len(assets),len(missing))
assert not missing
for path in assets:
 with Image.open(path) as image: image.load()
assert a.GetDefaultPrim().GetPath()==b.GetDefaultPrim().GetPath()
assert UsdGeom.GetStageMetersPerUnit(a)==UsdGeom.GetStageMetersPerUnit(b)==1.
assert UsdGeom.GetStageUpAxis(a)==UsdGeom.GetStageUpAxis(b)=='Z'
for s in [a,b]:
 p=s.GetPrimAtPath('/Platform/Water')
 print('Water',[(key,p.GetAttribute('oceansim:water:'+key).Get()) for key in ['surfaceZ','bottomZ']],len(p.GetAttribute('oceansim:water:boundaryXY').Get()))
for attr in a.GetPrimAtPath('/Platform/Water').GetAttributes():
 assert attr.Get()==b.GetAttributeAtPath(attr.GetPath()).Get()
count=Counter()
cache=UsdGeom.XformCache()
for p in a.Traverse():
 if not (p.IsA(UsdGeom.Mesh) or p.HasAPI(UsdPhysics.CollisionAPI)):continue
 path=p.GetPath(); q=b.GetPrimAtPath(path); assert q and p.GetAppliedSchemas()==q.GetAppliedSchemas()
 assert cache.GetLocalToWorldTransform(p)==cache.GetLocalToWorldTransform(q)
 if p.HasAPI(UsdPhysics.CollisionAPI):
  count['collision']+=1
  for attr in p.GetAttributes():
   if attr.GetName()=='normals':continue
   assert attr.Get()==q.GetAttribute(attr.GetName()).Get(),attr.GetPath()
 if not p.IsA(UsdGeom.Mesh):continue
 count['meshes']+=1
 ma,mb=UsdGeom.Mesh(p),UsdGeom.Mesh(q)
 assert ma.GetFaceVertexCountsAttr().Get()==mb.GetFaceVertexCountsAttr().Get()
 I=ma.GetFaceVertexIndicesAttr().Get()
 assert I==mb.GetFaceVertexIndicesAttr().Get()
 if I is None or len(I)==0: continue
 count['faces']+=len(ma.GetFaceVertexCountsAttr().Get())
 P,Q=ma.GetPointsAttr().Get(),mb.GetPointsAttr().Get()
 n=len(Q)
 if n!=len(P):
  count['trimmed']+=1
  assert n==max(I)+1 and len(P)>n and str(path).startswith('/Platform/Visual/')
  assert np.array_equal(np.asarray(ma.GetNormalsAttr().Get())[:n],np.asarray(mb.GetNormalsAttr().Get()))
 assert np.array_equal(np.asarray(P)[:n],np.asarray(Q)),path
 assert UsdGeom.Mesh.ValidateTopology(I,ma.GetFaceVertexCountsAttr().Get(),n)[0],path
assert count['collision']==11 and count['trimmed']==35
print(count)
print('Verified identical collision geometry, water metadata, world transforms, all drawn faces and referenced points.')
