"""Template catalog, model validation and the prompt/answer format the AI uses."""

import ast
import json
import operator
import re
from pathlib import Path
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StrictStr,
    ValidationError,
    model_validator,
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
FENCED_JSON_PATTERN = re.compile(
    r"\A```(?:json)?[ \t]*\r?\n(.*?)\r?\n```[ \t]*\Z",
    re.DOTALL | re.IGNORECASE,
)


class Vector3(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    x: FiniteFloat
    y: FiniteFloat
    z: FiniteFloat


class Instance(BaseModel):
    """One use of a template in a model."""

    model_config = ConfigDict(extra="forbid", strict=True)

    id: StrictStr = Field(min_length=1)
    template: StrictStr = Field(min_length=1)
    parameters: dict[StrictStr, FiniteFloat]
    position: Vector3
    rotation: Vector3


class AIAnswer(BaseModel):
    """The JSON object the AI must answer with."""

    model_config = ConfigDict(extra="forbid", strict=True)

    reply: StrictStr
    model: list[Instance] = Field(default_factory=list)
    build123d_code: StrictStr | None = None

    @model_validator(mode="after")
    def validate_unique_instance_ids(self) -> Self:
        instance_ids: set[str] = set()
        for instance in self.model:
            if instance.id in instance_ids:
                raise ValueError(f"Instance id '{instance.id}' must be unique.")
            instance_ids.add(instance.id)
        return self


class ResponseFormatError(ValueError):
    """Raised when an AI answer cannot be parsed or does not match its schema."""


class Violation(BaseModel):
    instance_id: str
    template_id: str
    parameter: str | None = None
    message: str

    def format_message(self) -> str:
        parameter_detail = f", parameter '{self.parameter}'" if self.parameter else ""
        return (
            f"Instance '{self.instance_id}' (template '{self.template_id}'"
            f"{parameter_detail}): {self.message}"
        )


class ModelValidationError(ValueError):
    """Raised when one or more model instances break their template."""

    def __init__(self, violations: list[Violation]):
        self.violations = violations
        formatted_messages = [violation.format_message() for violation in violations]
        combined_message = "; ".join(formatted_messages)
        super().__init__(f"Model validation failed: {combined_message}")


class TemplateParameter(BaseModel):
    unit: str = "mm"
    min: float
    max: float
    default: float


class TemplateRule(BaseModel):
    check: str
    message: str
    parameter: str | None = None


class Template(BaseModel):
    id: str
    description: str = ""
    standards: list[StrictStr] = Field(default_factory=list)
    parameters: dict[str, TemplateParameter] = Field(default_factory=dict)
    rules: list[TemplateRule] = Field(default_factory=list)
    origin: str = ""
    base: str | None = None
    # A build123d expression over the parameters, e.g. "Sphere(diameter / 2)"
    geometry: str = ""


SAFE_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
SAFE_UNARY_OPERATORS = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Not: operator.not_,
}
SAFE_COMPARE_OPERATORS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def evaluate_ast_node(node: ast.AST, parameters: dict[str, float]) -> Any:
    """Evaluates a rule condition: numbers, parameter names, arithmetic, and/or/not."""
    if isinstance(node, ast.Expression):
        return evaluate_ast_node(node.body, parameters)

    if isinstance(node, ast.Constant):
        return node.value

    if isinstance(node, ast.Name):
        if node.id not in parameters:
            raise ValueError(f"Unknown variable in rule check: '{node.id}'")
        return parameters[node.id]

    if isinstance(node, ast.UnaryOp):
        operator_type = type(node.op)
        if operator_type not in SAFE_UNARY_OPERATORS:
            raise ValueError(f"Unsupported unary operator: {operator_type}")
        operand_value = evaluate_ast_node(node.operand, parameters)
        return SAFE_UNARY_OPERATORS[operator_type](operand_value)

    if isinstance(node, ast.BinOp):
        operator_type = type(node.op)
        if operator_type not in SAFE_BINARY_OPERATORS:
            raise ValueError(f"Unsupported binary operator: {operator_type}")
        left_value = evaluate_ast_node(node.left, parameters)
        right_value = evaluate_ast_node(node.right, parameters)
        return SAFE_BINARY_OPERATORS[operator_type](left_value, right_value)

    if isinstance(node, ast.BoolOp):
        values = [evaluate_ast_node(value, parameters) for value in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        return any(values)

    if isinstance(node, ast.Compare):
        left_value = evaluate_ast_node(node.left, parameters)
        for comparison_operator, comparator_node in zip(
            node.ops, node.comparators, strict=True
        ):
            operator_type = type(comparison_operator)
            if operator_type not in SAFE_COMPARE_OPERATORS:
                raise ValueError(f"Unsupported comparison operator: {operator_type}")
            right_value = evaluate_ast_node(comparator_node, parameters)
            if not SAFE_COMPARE_OPERATORS[operator_type](left_value, right_value):
                return False
            left_value = right_value
        return True

    raise ValueError(f"Unsupported syntax in rule condition: {type(node).__name__}")


def evaluate_rule_condition(condition_text: str, parameters: dict[str, float]) -> bool:
    parsed_ast = ast.parse(condition_text, mode="eval")
    return bool(evaluate_ast_node(parsed_ast, parameters))


def load_catalog(templates_dir: Path = TEMPLATES_DIR) -> dict[str, Template]:
    """
    Loads every template from its own JSON file and resolves `base` inheritance.
    The file name must match the template id, e.g. templates/box.json has "id": "box".
    """
    raw_templates: dict[str, Template] = {}
    for template_path in sorted(templates_dir.glob("*.json")):
        template_text = template_path.read_text(encoding="utf-8")
        template = Template.model_validate_json(template_text)
        if template.id != template_path.stem:
            raise ValueError(
                f"{template_path.name}: id must be '{template_path.stem}', "
                f"got '{template.id}'"
            )
        raw_templates[template.id] = template

    resolved_templates: dict[str, Template] = {}

    def resolve_template(template_id: str, visited_ids: list[str]) -> Template:
        if template_id in resolved_templates:
            return resolved_templates[template_id]
        if template_id not in raw_templates:
            raise ValueError(f"Unknown template '{template_id}'.")
        if template_id in visited_ids:
            cycle_path = " -> ".join(visited_ids + [template_id])
            raise ValueError(
                f"Circular template base dependency detected: {cycle_path}"
            )

        template = raw_templates[template_id]
        if template.base:
            base_template = resolve_template(template.base, visited_ids + [template_id])
            template = Template(
                id=template.id,
                description=template.description or base_template.description,
                standards=base_template.standards + template.standards,
                parameters={**base_template.parameters, **template.parameters},
                rules=base_template.rules + template.rules,
                origin=template.origin or base_template.origin,
                base=template.base,
                geometry=template.geometry or base_template.geometry,
            )
        if not template.geometry:
            raise ValueError(f"Template '{template_id}' has no geometry.")
        resolved_templates[template_id] = template
        return template

    for template_id in raw_templates:
        resolve_template(template_id, [])
    return resolved_templates


def validate_instance(instance: Instance, template: Template) -> list[Violation]:
    """Checks the instance's parameters against the template's ranges and rules."""

    def violation(parameter: str | None, message: str) -> Violation:
        return Violation(
            instance_id=instance.id,
            template_id=template.id,
            parameter=parameter,
            message=message,
        )

    violations = []
    for parameter_name in instance.parameters:
        if parameter_name not in template.parameters:
            violations.append(
                violation(
                    parameter_name,
                    f"Unknown parameter '{parameter_name}' for template '{template.id}'.",
                )
            )

    for parameter_name, definition in template.parameters.items():
        value = instance.parameters[parameter_name]
        if value < definition.min:
            message = f"Parameter '{parameter_name}' must be at least {definition.min}, got {value}."
            violations.append(violation(parameter_name, message))
        elif value > definition.max:
            message = f"Parameter '{parameter_name}' must be at most {definition.max}, got {value}."
            violations.append(violation(parameter_name, message))
    if violations:
        return violations

    for rule in template.rules:
        try:
            rule_holds = evaluate_rule_condition(rule.check, instance.parameters)
        except Exception as rule_error:
            violations.append(
                violation(rule.parameter, f"Rule evaluation error: {rule_error}")
            )
            continue
        if not rule_holds:
            violations.append(violation(rule.parameter, rule.message))
    return violations


def instantiate_model(
    instances: list[Instance], catalog: dict[str, Template]
) -> list[Instance]:
    """
    Fills in parameter defaults and validates every instance.
    Raises ModelValidationError with all violations of the model.
    """
    complete_instances = []
    violations = []
    for instance in instances:
        template = catalog.get(instance.template)
        if template is None:
            violations.append(
                Violation(
                    instance_id=instance.id,
                    template_id=instance.template,
                    message=f"Unknown template '{instance.template}'.",
                )
            )
            continue
        parameters = {}
        for parameter_name, definition in template.parameters.items():
            parameters[parameter_name] = definition.default
        parameters.update(instance.parameters)
        complete_instance = instance.model_copy(update={"parameters": parameters})
        violations.extend(validate_instance(complete_instance, template))
        complete_instances.append(complete_instance)

    if violations:
        raise ModelValidationError(violations)
    return complete_instances


INSTRUCTIONS = """\
Build the product the user describes{template_rule} from the templates in this catalog:
{catalog}

Conventions:
- All dimensions in mm. Z points up. Parts stand on the XY plane (z = 0) by default.
- Read Eastern Arabic digits (٠–٩) like Western digits (0–9). Ids, template ids and parameter names stay
  English.
- Each instance is rotated about its template origin by `rotation` (degrees, about fixed X, then Y,
  then Z, right-hand rule), then moved so its origin sits at `position`.
- Every parameter value must be a number within the template's min/max. Omitted parameters use the default.
- Treat every human-readable `standards` entry in the catalog as mandatory, including standards inherited
  from a template's `base`. Never return model data that violates a standard. If the request conflicts
  with a standard, make a compliant adjustment when feasible and explain the standard and change in
  `reply`. Otherwise return `"model": []` and explain why the request cannot be fulfilled.
- Do not use another template or free geometry to bypass an applicable standard.
{free_geometry_section}
Answer with ONE JSON object and nothing else, matching this exact structure. Do not add any other keys:
{{"reply": "<short message to the user>",
  "model": [{{"id": "<unique instance id>", "template": "<template id>",
             "parameters": {{"<name>": <number>}},
             "position": {{"x": 0, "y": 0, "z": 0}}, "rotation": {{"x": 0, "y": 0, "z": 0}}}}]{code_key}}}
Every instance must contain all five fields shown; `parameters` may be empty. `position` and `rotation`
must each contain numeric `x`, `y`, and `z` values only. `reply` must be a string and `model` must be
an array. No fit is still a valid response: explain it in `reply` and return `"model": []`.
When the user message includes a prior conversation and current model, use them to interpret the new
request and refine that design. Return the complete updated model, including unchanged instances that
should remain in the design. Replace the design only when the user asks to start over.
"""

FREE_GEOMETRY_SECTION = """
Free geometry fallback (ENABLED):
- If a matching template exists in the catalog, return `"model"` with the template instances and
  do not include `"build123d_code"`.
- ONLY when no matching template exists in the catalog for the user's request, return `"model": []`
  and provide `"build123d_code"`: valid Python code using `build123d` (`from build123d import *`)
  that builds the requested 3D solid and assigns it to a variable named `result`. Mention in `"reply"`
  that free geometry was generated because no matching template exists. To refine earlier free
  geometry, return the complete updated code.
- In `build123d`, class names use PascalCase (capitalized), NEVER lowercase:
  - 3D Solids: `Box(length, width, height)`, `Cylinder(radius, height)`, `Sphere(radius)`,
    `Cone(bottom_radius, top_radius, height)`, `Torus(major_radius, minor_radius)`,
    `Wedge(xsize, ysize, zsize, xmin, zmin, xmax, zmax)`.
  - 2D Sketches + Extrude: `with BuildPart() as p: with BuildSketch(): RegularPolygon(radius=20, side_count=6); extrude(amount=12); Cylinder(radius=8, height=12, mode=Mode.SUBTRACT); result = p.part`
  - Positioning & Rotation (Algebra mode): use `Pos(x, y, z) * Rot(rx, ry, rz) * Box(...)` (there is NO `translate()` or `rotate()` function; use `Pos` and `Rot` or `with Locations((x, y, z)):`).
  - Boolean operations: `+` (union), `-` (subtract), `&` (intersect).
"""

REPLY_LANGUAGES = {"en": "English", "ar": "Modern Standard Arabic"}


def build_system_prompt(
    base_prompt: str,
    catalog: dict[str, Template],
    free_geometry: bool = False,
    language: str = "en",
) -> str:
    """Appends the template catalog, the answer format and the reply language."""
    catalog_entries = [
        template.model_dump(exclude={"geometry"}) for template in catalog.values()
    ]
    catalog_json = json.dumps(catalog_entries, indent=2)
    if free_geometry:
        instructions = INSTRUCTIONS.format(
            template_rule=" (first try to use templates)",
            catalog=catalog_json,
            free_geometry_section=FREE_GEOMETRY_SECTION,
            code_key=',\n  "build123d_code": "<only when no template fits, see above>"',
        )
    else:
        instructions = INSTRUCTIONS.format(
            template_rule=" ONLY",
            catalog=catalog_json,
            free_geometry_section="",
            code_key="",
        )
    reply_language = REPLY_LANGUAGES.get(language, REPLY_LANGUAGES["en"])
    language_rule = f"Always write `reply` in {reply_language}, whatever language the user writes in."
    return f"{base_prompt}\n\n{instructions}\n{language_rule}\n"


def parse_answer(answer_text: str, allow_free_geometry: bool = False) -> AIAnswer:
    """
    Parses and validates the AI's answer before any of its content is used.
    Raises ResponseFormatError when it is not valid JSON or does not match the format.
    """
    normalized_answer = answer_text.strip()
    fenced_json = FENCED_JSON_PATTERN.fullmatch(normalized_answer)
    if fenced_json:
        normalized_answer = fenced_json.group(1).strip()

    try:
        answer_data = json.loads(normalized_answer)
    except json.JSONDecodeError as error:
        raise ResponseFormatError(
            f"Response is not valid JSON: {error.msg} "
            f"(line {error.lineno}, column {error.colno})."
        ) from error

    if isinstance(answer_data, dict):
        has_code_key = "build123d_code" in answer_data
        if has_code_key and not allow_free_geometry:
            raise ResponseFormatError(
                "Response does not match the required schema: 'build123d_code' is not "
                "allowed when free geometry fallback is disabled."
            )
        if "model" not in answer_data and not has_code_key:
            raise ResponseFormatError(
                "Response does not match the required schema: missing required key 'model'."
            )

    try:
        answer = AIAnswer.model_validate(answer_data)
    except ValidationError as error:
        validation_details = json.dumps(
            error.errors(include_input=False, include_context=False), ensure_ascii=False
        )
        raise ResponseFormatError(
            f"Response does not match the required schema: {validation_details}"
        ) from error

    if answer.build123d_code is not None:
        stripped_code = answer.build123d_code.strip()
        if not stripped_code:
            raise ResponseFormatError(
                "Response does not match the required schema: 'build123d_code' must not be empty."
            )
        answer.build123d_code = stripped_code
    return answer
