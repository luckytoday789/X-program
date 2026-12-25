"""Build the Highbay preview overrides. Uses only the local delivered USD and procedural materials."""
from pxr import Usd,UsdGeom,UsdShade,UsdPhysics,UsdLux,Sdf,Gf,Vt
from PIL import Image
from pathlib import Path
import numpy as np, sys, os
dest=Path(sys.argv[1]).resolve()
dest.mkdir(parents=True,exist_ok=True)
base=Path.home()/'xpro'
src=base/'Highbay_Live_EGO_MPC_2026-11-25/OceanSim-Highbay/data/Platform_new/Platform.final.usd'
layer=Sdf.Layer.CreateAnonymous('Highbay.usda')
stage=Usd.Stage.Open(str(src))
stage.GetSessionLayer().subLayerPaths=[layer.identifier]
stage.SetEditTarget(layer)
root=stage.GetDefaultPrim()
T=Sdf.ValueTypeNames
# Drop only trailing unused vertices. Leave all face indices, UVs and mesh subsets alone.
fixed=unused=0
for prim in list(stage.Traverse()):
    path=str(prim.GetPath())
    if not prim.IsA(UsdGeom.Mesh): continue
    mesh=UsdGeom.Mesh(prim)
    inds=np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
    if not len(inds): continue
    if path=='/Platform/Collision/Platform_collision_clean/mesh':
        assert mesh.ComputeVisibility()=='invisible' and prim.HasAPI(UsdPhysics.CollisionAPI)
        assert mesh.GetNormalsInterpolation()=='faceVarying' and len(mesh.GetNormalsAttr().Get())!=len(inds)
        # Suppress obsolete render-only data on the hidden collider, never edit its points or triangles.
        mesh.GetNormalsAttr().Block()
    if not path.startswith(('/Platform/Visual/Tile_7/','/Platform/Visual/Tile_8/')): continue
    n=int(inds.max())+1
    points=mesh.GetPointsAttr().Get()
    if n>=len(points):continue
    assert mesh.GetNormalsInterpolation()=='vertex' and len(mesh.GetNormalsAttr().Get())==len(points)
    assert not any(p.GetInterpolation() in ('vertex','varying') and p.HasValue() for p in UsdGeom.PrimvarsAPI(prim).GetPrimvars())
    for attr in [mesh.GetPointsAttr(),mesh.GetNormalsAttr()]:
        attr.Set(Vt.Vec3fArray.FromNumpy(np.asarray(attr.Get())[:n].copy()))
    fixed+=1; unused+=len(points)-n
print('Trimmed',unused,'unused vertices in',fixed,'meshes')
assert fixed==35

# PXR lighting in the USD itself, also supported by the project launcher.
for light in list(stage.GetPrimAtPath('/Platform/Lights').GetChildren()):
    # Storm counts even invisible lights. Reserve room for the vehicle.
    if light.GetName() in ('PlatformLight_5','PlatformLight_6','PlatformLight_7','PlatformLight_8') or light.GetName().startswith(('AreaLight_', 'DomeLight')):
        light.SetActive(False)
        continue
    kind=light.GetTypeName()
    if kind in ('DistantLight','SphereLight'):
        light.GetAttribute('inputs:specular').Set(0.)
        light.GetAttribute('inputs:intensity').Set(1. if kind=='DistantLight' else 2.)
def sun(name,rotation,power,color):
    light=UsdLux.DistantLight.Define(stage,'/Platform/PreviewFill/'+name)
    light.AddRotateXYZOp().Set(Gf.Vec3f(*rotation))
    light.CreateIntensityAttr(power)
    light.CreateColorAttr(Gf.Vec3f(*color))
    light.CreateSpecularAttr(0.)
    light.CreateAngleAttr(12.)
sun('Skylight',(28,-24,-35),.32,(.69,.9,1.0))
sun('Bounce',(-113,-20,-38),.11,(.48,.88,1.0))

# UVs and analytic wave gradients on the existing flat water plane. Do not displace the surface.
def set_uv(mesh,uv):
    primvar=UsdGeom.PrimvarsAPI(mesh).CreatePrimvar('st',T.TexCoord2fArray,'vertex')
    primvar.Set(Vt.Vec2fArray.FromNumpy(np.ascontiguousarray(uv,dtype='f')))
def surface_texture(material,filename):
    reader=UsdShade.Shader.Define(stage,material+'/Coordinates')
    reader.CreateIdAttr('UsdPrimvarReader_float2')
    reader.CreateInput('varname',T.Token).Set('st')
    tex=UsdShade.Shader.Define(stage,material+'/PoolOptics')
    tex.CreateIdAttr('UsdUVTexture')
    tex.CreateInput('file',T.Asset).Set(Sdf.AssetPath('./'+filename))
    tex.CreateInput('sourceColorSpace',T.Token).Set('raw')
    tex.CreateInput('st',T.Float2).ConnectToSource(reader.CreateOutput('result',T.Float2))
    shader=UsdShade.Shader.Get(stage,material+'/PreviewSurface')
    return shader,tex

def slopes(x,y,low=False):
    rng=np.random.default_rng(1523)
    sx=np.zeros_like(x+y);sy=np.zeros_like(sx)
    for lam,amp,reps in [(1.43,.024,5),(.72,.022,6),(.39,.019,6),(.19,.015,5),(.097,.009,5),(.046,.005,4)]:
        if low and lam<.3: break
        for i in range(reps):
            theta=rng.normal(1.2,.6) if i%2 else rng.uniform(-np.pi,np.pi)
            a,b=np.cos(theta),np.sin(theta)
            wave=amp/np.sqrt(reps)*np.cos((x*a+y*b)*rng.uniform(5.,7.6)/lam+rng.uniform(0,6.28))
            sx+=wave*a;sy+=wave*b
    return sx,sy

m=UsdGeom.Mesh.Get(stage,'/Platform/Water/Surface')
pts=np.asarray(m.GetPointsAttr().Get())
set_uv(m,np.column_stack([(pts[:,0]+2)/16,(pts[:,1]-1)/8]))
sx,sy=slopes(pts[:,0],pts[:,1],True)
ns=np.column_stack([-sx,-sy,np.ones_like(sx)])
ns/=np.linalg.norm(ns,axis=1,keepdims=True)
m.CreateNormalsAttr().Set(Vt.Vec3fArray.FromNumpy(ns.astype('f')))
m.SetNormalsInterpolation('vertex')
water,tex=surface_texture('/Platform/Water/Looks/Water','ripples.png')
water.GetInput('diffuseColor').Set(Gf.Vec3f(.010,.135,.168))
water.GetInput('roughness').Set(.21)
water.CreateInput('emissiveColor',T.Color3f).ConnectToSource(tex.CreateOutput('rgb',T.Float3))
water.GetInput('opacity').ConnectToSource(tex.CreateOutput('a',T.Float))
# Bake a subtle ceiling-strip reflection field from the gradients of crossing wave trains.
def pack(data,name):
    Image.fromarray(np.rint(np.clip(data,0,1)*255).astype('uint8')).save(dest/name)
x=np.linspace(-2,14,2048,dtype='f')[None,:]
y=np.linspace(9,1,1024,dtype='f')[:,None]
sx,sy=slopes(x,y)
u=x+sx*7.8+sy*1.3
v=y+sy*7.8-sx*.75
broad=(.5+.5*np.cos(v*3.4+u*.46))**3
window=np.clip((np.cos(u*2.6+.25)+.76)*4,0,1)
line=np.exp(-((np.sin(v*1.33+.17) )/.094)**2)*window
# Taper the reflection through the primary ROV viewing area.
clearance=1-.86*np.exp(-((x-5.72)/2.75)**2-((y-5.)/1.35)**2)
glint=line*(.48+.52*np.clip((u-1)*.15,0,1))*clearance
c=.004+.014*broad+.27*glint
pack(np.stack([c*.68,c*.94+.004,c+.008,.31+.06*broad+.14*glint],axis=2),'ripples.png')
# Matte, dark lining with a narrow wet edge. Project on Z for a continuous waterline.
for p in stage.GetPrimAtPath('/Platform/Visual/Tile_3').GetChildren():
    if p.GetName() not in ('Round3_SealedPoolWall','Round3_LocalClosure_4','Round3_LocalClosure_5'): continue
    mesh=UsdGeom.Mesh(p); pts=np.asarray(mesh.GetPointsAttr().Get())
    set_uv(mesh,np.column_stack([(pts[:,0]+2)/16,(pts[:,2]+1)/1.5]))
wall,wt=surface_texture('/Platform/Visual/Tile_3/Looks/Round3PoolWall','liner.png')
wall.GetInput('diffuseColor').ConnectToSource(wt.CreateOutput('rgb',T.Float3))
wall.GetInput('roughness').Set(.62)
wall.CreateInput('emissiveColor',T.Color3f).Set(Gf.Vec3f(.003,.011,.015))
z=np.linspace(.5,-1,384,dtype='f')[:,None]
x=np.linspace(-2,14,2048,dtype='f')[None,:]
edge=np.exp(-np.square((z-.2)/.018))
body=.48+.44*np.clip(z+.8,0,1)+.08*np.cos(x*3.5+z*1.5)
tint=body*(.055+.03*(z<.2))+.14*edge
pack(np.stack([tint*.41,tint*.81,tint],axis=2),'liner.png')
layer.Export(str(dest/'Highbay.usdc'))
entry=dest/'Platform.final.usd'
entry.write_text('''#usda 1.0
(
    defaultPrim = "Platform"
    metersPerUnit = 1
    kilogramsPerUnit = 1
    upAxis = "Z"
    subLayers = [
        @./Highbay.usdc@,
        @../../'''+str(src.relative_to(base))+'''@
    ]
)
''')
