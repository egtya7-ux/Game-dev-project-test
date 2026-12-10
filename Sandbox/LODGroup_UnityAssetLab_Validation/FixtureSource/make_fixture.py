import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1.0)
bpy.context.active_object.name='Chassis'
bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.4, depth=0.25, location=(1.5,0,0))
bpy.context.active_object.name='Wheel_FL'
bpy.ops.export_scene.gltf(filepath=sys.argv[sys.argv.index('--')+1], export_format='GLB')
