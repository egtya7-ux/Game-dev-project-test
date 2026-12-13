from pathlib import Path

from tools.studio_job_runner import _stage_obj_with_recovered_materials


def _make_obj(root: Path, *, mtl="unused.mtl", materials=("_images/body.png",)):
    models = root / "Models"
    textures = root / "textures"
    models.mkdir(parents=True)
    textures.mkdir(parents=True)
    lines = []
    if mtl:
        lines.append(f"mtllib {mtl}")
    lines.extend(f"usemtl {name}" for name in materials)
    lines.append("v 0 0 0")
    obj = models / "model.obj"
    obj.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return obj, models, textures


def test_missing_mtl_is_reconstructed_from_sibling_textures_without_source_mutation(tmp_path):
    source_root = tmp_path / "source"
    obj, models, textures = _make_obj(source_root)
    (textures / "body.png").write_bytes(b"texture-payload")
    original_bytes = obj.read_bytes()

    staged = _stage_obj_with_recovered_materials(obj, tmp_path / "job")

    assert staged != obj
    assert staged.is_file()
    assert obj.read_bytes() == original_bytes
    staged_root = staged.parent.parent
    staged_mtl = staged.parent / "unused.mtl"
    assert staged_mtl.is_file()
    assert (staged_root / "textures" / "body.png").read_bytes() == b"texture-payload"
    mtl_text = staged_mtl.read_text(encoding="utf-8")
    assert "newmtl _images/body.png" in mtl_text
    assert "map_Kd ../textures/body.png" in mtl_text


def test_existing_mtl_is_not_overridden(tmp_path):
    obj, models, textures = _make_obj(tmp_path / "source")
    (models / "unused.mtl").write_text("newmtl existing\nKd 0.5 0.5 0.5\n", encoding="utf-8")
    (textures / "body.png").write_bytes(b"texture-payload")

    staged = _stage_obj_with_recovered_materials(obj, tmp_path / "job")

    assert staged == obj
    assert not (tmp_path / "job").exists()


def test_partial_texture_set_fails_closed_without_creating_a_partial_mtl(tmp_path):
    obj, models, textures = _make_obj(
        tmp_path / "source",
        materials=("_images/body.png", "_images/face.png"),
    )
    (textures / "body.png").write_bytes(b"body")

    staged = _stage_obj_with_recovered_materials(obj, tmp_path / "job")

    assert staged == obj
    assert not (tmp_path / "job").exists()


def test_obj_without_mtllib_gets_a_recovered_sidecar_when_all_textures_exist(tmp_path):
    obj, models, textures = _make_obj(tmp_path / "source", mtl="", materials=("_images/body.png",))
    (textures / "body.png").write_bytes(b"texture-payload")

    staged = _stage_obj_with_recovered_materials(obj, tmp_path / "job")

    assert staged != obj
    assert staged.read_text(encoding="utf-8").startswith("mtllib recovered_materials.mtl")
    assert (staged.parent / "recovered_materials.mtl").is_file()
