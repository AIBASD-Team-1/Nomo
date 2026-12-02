"""3D geometry with build123d: template instances and the AI's free geometry code."""

import ast
import io
import math
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import build123d

from catalog import Instance, Template

FENCED_CODE_PATTERN = re.compile(
    r"\A```(?:python|py)?[ \t]*\r?\n(.*?)\r?\n```[ \t]*\Z",
    re.DOTALL | re.IGNORECASE,
)
# Mesh fineness for STL and the 3D view: chord deviation in mm and angle in radians
MESH_TOLERANCE = 0.5
MESH_ANGULAR_TOLERANCE = 0.2
# Names in build123d.__all__ that read or write files
FILE_ACCESS_NAME_PREFIXES = ("export", "import", "mesher")
ALLOWED_IMPORT_MODULES = {"build123d", "math"}
FORBIDDEN_CALL_NAMES = {
    "eval",
    "exec",
    "compile",
    "open",
    "input",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "breakpoint",
}
SAFE_BUILTINS = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "pow": pow,
    "range": range,
    "reversed": reversed,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "True": True,
    "False": False,
    "None": None,
}


class FreeGeometryError(ValueError):
    """Raised when the AI's build123d code fails validation or execution."""


def build123d_namespace() -> dict[str, Any]:
    """
    The build123d classes and functions that geometry code may use: build123d.__all__
    without the ones that read or write files. No modules, so no way to os or sys.
    """
    namespace = {}
    for name in build123d.__all__:
        is_file_access = name.lower().startswith(FILE_ACCESS_NAME_PREFIXES)
        if not is_file_access:
            namespace[name] = getattr(build123d, name)
    return namespace


BUILD123D_NAMESPACE = build123d_namespace()


class Layout:
    """A built model: one labelled build123d shape per part."""

    def __init__(self, parts: list[build123d.Shape]):
        self.parts = parts
        self.compound = build123d.Compound(children=parts)

    @property
    def solid_count(self) -> int:
        return len(self.compound.solids())

    def bounding_box(self) -> dict[str, dict[str, float]]:
        box = self.compound.bounding_box()
        corners = {"min": box.min, "max": box.max, "size": box.size}
        result = {}
        for corner_name, vector in corners.items():
            result[corner_name] = {
                "x": round(vector.X, 4),
                "y": round(vector.Y, 4),
                "z": round(vector.Z, 4),
            }
        return result

    def to_stl(self) -> str:
        """ASCII STL; build123d only writes STL to a file."""
        with tempfile.TemporaryDirectory() as temporary_folder:
            stl_path = Path(temporary_folder) / "model.stl"
            build123d.export_stl(
                self.compound,
                stl_path,
                tolerance=MESH_TOLERANCE,
                angular_tolerance=MESH_ANGULAR_TOLERANCE,
                ascii_format=True,
            )
            return stl_path.read_text(encoding="utf-8")

    def to_step(self) -> str:
        step_buffer = io.BytesIO()
        build123d.export_step(self.compound, step_buffer)
        step_bytes = step_buffer.getvalue()
        return step_bytes.decode("utf-8")

    def to_mesh(self) -> list[dict[str, Any]]:
        """One triangle mesh per part for the 3D view: flat vertex and index lists."""
        meshes = []
        for part in self.parts:
            vertices, triangles = part.tessellate(
                MESH_TOLERANCE, MESH_ANGULAR_TOLERANCE
            )
            flat_vertices = []
            for vertex in vertices:
                flat_vertices.extend(
                    [round(vertex.X, 3), round(vertex.Y, 3), round(vertex.Z, 3)]
                )
            flat_triangles = []
            for triangle in triangles:
                flat_triangles.extend(triangle)
            meshes.append(
                {
                    "id": part.label,
                    "vertices": flat_vertices,
                    "triangles": flat_triangles,
                }
            )
        return meshes


def build_instance(instance: Instance, template: Template) -> build123d.Shape:
    """
    Builds the template's geometry from the instance's parameters, rotates it about the
    template origin (fixed X, then Y, then Z) and moves the origin to the position.
    """
    namespace = {"__builtins__": {}, **BUILD123D_NAMESPACE, **instance.parameters}
    shape = eval(template.geometry, namespace)  # template files are trusted
    rotation = build123d.Rotation(
        instance.rotation.x,
        instance.rotation.y,
        instance.rotation.z,
        ordering=build123d.Extrinsic.XYZ,
    )
    position = build123d.Pos(
        instance.position.x, instance.position.y, instance.position.z
    )
    placed_shape = position * rotation * shape
    placed_shape.label = instance.id
    return placed_shape


def generate_layout(instances: list[Instance], catalog: dict[str, Template]) -> Layout:
    """Builds every instance of a validated model."""
    parts = []
    for instance in instances:
        template = catalog[instance.template]
        parts.append(build_instance(instance, template))
    return Layout(parts)


def validate_build123d_ast(code_text: str) -> ast.Module:
    """Checks that the AI's code only imports build123d/math and calls no unsafe names."""
    try:
        parsed_tree = ast.parse(code_text, mode="exec")
    except SyntaxError as error:
        raise FreeGeometryError(
            f"Invalid Python syntax in build123d code: {error}"
        ) from error

    for node in ast.walk(parsed_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_module = alias.name.split(".")[0]
                if root_module not in ALLOWED_IMPORT_MODULES:
                    raise FreeGeometryError(
                        f"Disallowed import '{alias.name}' in build123d code."
                    )
        elif isinstance(node, ast.ImportFrom):
            module_name = node.module or ""
            root_module = module_name.split(".")[0]
            if root_module not in ALLOWED_IMPORT_MODULES:
                raise FreeGeometryError(
                    f"Disallowed import from '{node.module}' in build123d code."
                )
        elif isinstance(node, ast.Call):
            is_forbidden_call = (
                isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALL_NAMES
            )
            if is_forbidden_call:
                raise FreeGeometryError(
                    f"Disallowed function call '{node.func.id}' in build123d code."
                )
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise FreeGeometryError(
                    f"Disallowed private attribute access '{node.attr}' in build123d code."
                )

    return parsed_tree


def translate(offset: tuple[float, float, float], shape: Any = None) -> Any:
    """OpenSCAD-style translate, which the AI often uses instead of Pos."""
    location = build123d.Pos(*offset)
    if shape is None:
        return location
    return location * shape


# Lowercase names the AI often confuses with OpenSCAD
OPENSCAD_ALIASES = {
    "box": build123d.Box,
    "cylinder": build123d.Cylinder,
    "sphere": build123d.Sphere,
    "cone": build123d.Cone,
    "torus": build123d.Torus,
    "wedge": build123d.Wedge,
    "translate": translate,
}


def safe_import(
    name: str,
    globals_dict: Any = None,
    locals_dict: Any = None,
    fromlist: Any = (),
    level: int = 0,
) -> Any:
    """`import build123d` gives only the allowed names, never the real module."""
    root_name = name.split(".")[0]
    if root_name == "build123d":
        return SimpleNamespace(**BUILD123D_NAMESPACE)
    if root_name == "math":
        return math
    raise ImportError(f"Import of '{name}' is not permitted.")


def execute_build123d_code(code_text: str) -> Layout:
    """Runs the AI's build123d code and returns the shape it assigns to `result`."""
    normalized_code = code_text.strip()
    fenced_match = FENCED_CODE_PATTERN.fullmatch(normalized_code)
    if fenced_match:
        normalized_code = fenced_match.group(1).strip()
    if not normalized_code:
        raise FreeGeometryError("build123d code must not be empty.")

    parsed_tree = validate_build123d_ast(normalized_code)
    builtins = {"__import__": safe_import, **SAFE_BUILTINS}
    execution_namespace: dict[str, Any] = {
        "__builtins__": builtins,
        "math": math,
        "build123d": SimpleNamespace(**BUILD123D_NAMESPACE),
        **OPENSCAD_ALIASES,
        **BUILD123D_NAMESPACE,
    }

    # ponytail: in-process sandbox without a timeout; an endless loop blocks a worker
    # thread. Run it in a subprocess or container if Nomo is ever exposed publicly.
    try:
        compiled_code = compile(parsed_tree, filename="<build123d_code>", mode="exec")
        exec(compiled_code, execution_namespace)
    except Exception as execution_error:
        raise FreeGeometryError(
            f"Error executing build123d code: {execution_error}"
        ) from execution_error

    result = execution_namespace.get("result", execution_namespace.get("part"))
    if isinstance(result, build123d.BuildPart):
        result = result.part
    if not isinstance(result, build123d.Shape) or not result.solids():
        raise FreeGeometryError(
            "build123d code did not produce a valid 3D shape. "
            "Assign the resulting 3D solid to `result`."
        )
    result.label = "free_geometry"
    return Layout([result])
