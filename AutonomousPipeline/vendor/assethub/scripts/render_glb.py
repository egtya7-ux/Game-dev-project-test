# Renderiza um GLB em 3 vistas (frente, 3/4, lado) com o Workbench e a textura, para conferir o download.
# Uso: blender -b --factory-startup --python render_glb.py -- <entrada.glb> <saida_prefixo>
import math
import sys

import bpy
from mathutils import Vector

entrada, saida = sys.argv[sys.argv.index("--") + 1 :][:2]
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=entrada)
malhas = [o for o in bpy.context.scene.objects if o.type == "MESH"]
for o in malhas:
    caixa = [o.matrix_world @ Vector(c) for c in o.bound_box]
    tam_o = max(max(p[i] for p in caixa) - min(p[i] for p in caixa) for i in range(3))
    print(f"MALHA {o.name}: {sum(len(p.vertices) - 2 for p in o.data.polygons)} tri, maior lado {tam_o:.3f}")
# Enquadra pela malha com mais triângulos e o que estiver perto dela: uma peça solta longe (plano de sombra,
# objeto esquecido) não pode encolher o modelo até virar um ponto.
principal = max(malhas, key=lambda o: len(o.data.polygons))
cx = [principal.matrix_world @ Vector(c) for c in principal.bound_box]
pmin = Vector((min(p.x for p in cx), min(p.y for p in cx), min(p.z for p in cx)))
pmax = Vector((max(p.x for p in cx), max(p.y for p in cx), max(p.z for p in cx)))
folga = (pmax - pmin) * 1.5
perto = [o for o in malhas if all(pmin[i] - folga[i] <= (o.matrix_world @ Vector(c))[i] <= pmax[i] + folga[i] for c in o.bound_box for i in range(3))]
pts = [o.matrix_world @ Vector(c) for o in (perto or [principal]) for c in o.bound_box]
mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
centro, tam = (mn + mx) / 2, max(mx - mn)
tri = sum(len(p.vertices) - 2 for o in malhas for p in o.data.polygons)
print(f"GLB malhas={len(malhas)} triangulos={tri} tamanho={tuple(round(v, 3) for v in (mx - mn))}")

cena = bpy.context.scene
cena.render.engine = "BLENDER_WORKBENCH"
cena.display.shading.light = "STUDIO"
cena.display.shading.color_type = "TEXTURE"
cena.render.resolution_x = cena.render.resolution_y = 768
cena.render.film_transparent = False
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cena.collection.objects.link(cam)
cena.camera = cam
for nome, giro in (("frente", 0), ("tres-quartos", 45), ("lado", 90)):
    a = math.radians(giro)
    cam.location = centro + Vector((math.sin(a), -math.cos(a), 0.35)) * tam * 1.9
    cam.rotation_euler = (centro - cam.location).to_track_quat("-Z", "Y").to_euler()
    cena.render.filepath = f"{saida}_{nome}.png"
    bpy.ops.render.render(write_still=True)
