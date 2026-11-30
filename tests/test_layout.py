import math
import re

import pytest

from catalog import Instance, load_catalog
from layout import FreeGeometryError, execute_build123d_code, generate_layout

CATALOG = load_catalog()


def make_instance(instance_id, template, parameters, position, rotation=(0, 0, 0)):
    return Instance(
        id=instance_id,
        template=template,
        parameters=parameters,
        position=dict(zip("xyz", position, strict=True)),
        rotation=dict(zip("xyz", rotation, strict=True)),
    )


def box(instance_id, length, width, height, position, rotation=(0, 0, 0)):
    parameters = {"length": length, "width": width, "height": height}
    return make_instance(instance_id, "box", parameters, position, rotation)


def table_layout():
    """Spec: top 2000 x 900 x 27 at (0, 0, 723), legs 70 x 70 x 723 at (±965, ±415, 0)."""
    instances = [box("top", 2000, 900, 27, (0, 0, 723))]
    for x in (-965, 965):
        for y in (-415, 415):
            instances.append(box(f"leg_{x}_{y}", 70, 70, 723, (x, y, 0)))
    return generate_layout(instances, CATALOG)


def test_default_box_is_100_mm_cube_on_the_floor():
    layout = generate_layout([box("b", 100, 100, 100, (0, 0, 0))], CATALOG)

    assert math.isclose(layout.compound.volume, 1_000_000, rel_tol=1e-9)
    assert layout.bounding_box()["min"] == {"x": -50, "y": -50, "z": 0}
    assert layout.bounding_box()["max"] == {"x": 50, "y": 50, "z": 100}


def test_rotation_about_fixed_x_then_z_matches_spec():
    layout = generate_layout(
        [box("b", 100, 20, 10, (0, 0, 50), rotation=(90, 0, 90))], CATALOG
    )

    bounding_box = layout.bounding_box()
    assert bounding_box["min"] == pytest.approx({"x": 0, "y": -50, "z": 40}, abs=1e-6)
    assert bounding_box["max"] == pytest.approx({"x": 10, "y": 50, "z": 60}, abs=1e-6)


def test_cylinder_and_sphere_stand_on_their_origin():
    cylinder = make_instance(
        "rod", "cylinder", {"diameter": 40, "height": 80}, (0, 0, 0)
    )
    sphere = make_instance("ball", "sphere", {"diameter": 60}, (200, 0, 0))

    layout = generate_layout([cylinder, sphere], CATALOG)

    cylinder_box = layout.parts[0].bounding_box()
    sphere_box = layout.parts[1].bounding_box()
    assert math.isclose(layout.parts[0].volume, math.pi * 20**2 * 80, rel_tol=1e-6)
    assert math.isclose(cylinder_box.min.Z, 0, abs_tol=1e-6)
    assert math.isclose(sphere_box.min.Z, 0, abs_tol=1e-6)
    assert math.isclose(sphere_box.max.Z, 60, abs_tol=1e-6)


def test_table_from_spec_has_five_solids_and_its_bounding_box():
    layout = table_layout()

    assert layout.solid_count == 5
    assert layout.bounding_box()["size"] == {"x": 2000, "y": 900, "z": 750}


def test_step_export_holds_five_named_solids():
    step_text = table_layout().to_step()

    assert step_text.startswith("ISO-10303-21;")
    assert step_text.rstrip().endswith("END-ISO-10303-21;")
    assert len(re.findall(r"MANIFOLD_SOLID_BREP", step_text)) == 5
    assert "'top'" in step_text


def test_stl_export_is_ascii_with_points_inside_the_bounding_box():
    stl_text = table_layout().to_stl()

    assert stl_text.startswith("solid")
    vertex_lines = re.findall(r"vertex (\S+) (\S+) (\S+)", stl_text)
    assert len(vertex_lines) % 3 == 0
    for x, y, z in vertex_lines:
        assert -1000.001 <= float(x) <= 1000.001
        assert -450.001 <= float(y) <= 450.001
        assert -0.001 <= float(z) <= 750.001


def test_mesh_has_one_entry_per_part_with_valid_indices():
    meshes = table_layout().to_mesh()

    assert meshes[0]["id"] == "top"
    assert len(meshes) == 5
    for mesh in meshes:
        vertex_count = len(mesh["vertices"]) // 3
        assert len(mesh["triangles"]) % 3 == 0
        assert max(mesh["triangles"]) < vertex_count


def test_execute_build123d_code_cone():
    layout = execute_build123d_code(
        "from build123d import *\nresult = Cone(bottom_radius=40, top_radius=0, height=80)"
    )

    expected_volume = (math.pi * 80.0 / 3.0) * (40.0**2)
    assert layout.solid_count == 1
    assert math.isclose(layout.compound.volume, expected_volume, rel_tol=1e-2)
    assert "facet normal" in layout.to_stl()


def test_execute_build123d_code_fenced_buildpart_with_subtraction():
    code = """
```python
from build123d import *

with BuildPart() as p:
    Cylinder(radius=20, height=12)
    Cylinder(radius=8, height=12, mode=Mode.SUBTRACT)
result = p
```
"""
    layout = execute_build123d_code(code)

    expected_volume = math.pi * (20.0**2 - 8.0**2) * 12.0
    assert math.isclose(layout.compound.volume, expected_volume, rel_tol=1e-2)
    assert "ISO-10303-21;" in layout.to_step()


@pytest.mark.parametrize(
    "code, message",
    [
        ("   ", "must not be empty"),
        ("def broken(:", "Invalid Python syntax"),
        ("import os\nresult = Box(10, 10, 10)", "Disallowed import 'os'"),
        ("from subprocess import run", "Disallowed import from 'subprocess'"),
        ("open('/etc/passwd')", "Disallowed function call 'open'"),
        ("x = ().__class__", "Disallowed private attribute"),
        ("x = 42", "did not produce a valid 3D shape"),
        ("result = UnknownFunction(10)", "Error executing build123d code"),
    ],
)
def test_execute_build123d_code_rejects_unsafe_or_invalid_code(code, message):
    with pytest.raises(FreeGeometryError, match=message):
        execute_build123d_code(code)


@pytest.mark.parametrize(
    "escape",
    [
        "build123d.os.system('echo escaped')",
        "import build123d\nbuild123d.os.system('echo escaped')",
        "export_stl(Box(1, 1, 1), 'escaped.stl')",
        "import_step('model.step')",
        "Mesher().write('escaped.3mf')",
        "x = Box(1, 1, 1)._wrapped",
    ],
)
def test_execute_build123d_code_has_no_way_to_the_operating_system(escape):
    with pytest.raises(FreeGeometryError):
        execute_build123d_code(f"{escape}\nresult = Box(10, 10, 10)")
