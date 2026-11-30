import pytest

from catalog import (
    Instance,
    ModelValidationError,
    Template,
    TemplateParameter,
    TemplateRule,
    instantiate_model,
    load_catalog,
)

CATALOG = load_catalog()


def make_instance(instance_id, template, parameters=None, position=(0, 0, 0)):
    x, y, z = position
    return Instance(
        id=instance_id,
        template=template,
        parameters=parameters or {},
        position={"x": x, "y": y, "z": z},
        rotation={"x": 0, "y": 0, "z": 0},
    )


def violations_of(instances, catalog=CATALOG):
    with pytest.raises(ModelValidationError) as error_info:
        instantiate_model(instances, catalog)
    return error_info.value.violations


def test_missing_parameters_take_the_template_defaults():
    instances = [make_instance("box_1", "box", {"length": 150})]

    model = instantiate_model(instances, CATALOG)

    assert model[0].parameters == {"length": 150, "width": 100.0, "height": 100.0}


def test_cylinder_and_sphere_defaults():
    instances = [make_instance("rod", "cylinder"), make_instance("ball", "sphere")]

    model = instantiate_model(instances, CATALOG)

    assert model[0].parameters == {"diameter": 100.0, "height": 100.0}
    assert model[1].parameters == {"diameter": 100.0}


def test_small_box_is_valid():
    model = instantiate_model([make_instance("b", "box", {"height": 5})], CATALOG)
    assert model[0].parameters["height"] == 5


@pytest.mark.parametrize(
    "template, parameters, expected_parameter, expected_message",
    [
        ("sphere_x", {}, None, "Unknown template 'sphere_x'"),
        ("box", {"depth": 10}, "depth", "Unknown parameter 'depth'"),
        ("box", {"length": 0}, "length", "must be at least 1.0"),
        ("box", {"length": 20000}, "length", "must be at most 10000.0"),
    ],
)
def test_spec_violations(template, parameters, expected_parameter, expected_message):
    violations = violations_of([make_instance("i1", template, parameters)])

    assert violations[0].instance_id == "i1"
    assert violations[0].parameter == expected_parameter
    assert expected_message in violations[0].message


def test_all_violations_of_the_model_are_reported():
    instances = [
        make_instance("a", "box", {"length": 0}),
        make_instance("b", "sphere", {"diameter": 0}),
    ]

    violations = violations_of(instances)

    assert [violation.instance_id for violation in violations] == ["a", "b"]


def test_template_rule_from_spec():
    rule_message = "Table tops longer than 1200 mm must be at least 25 mm thick"
    table_top = Template(
        id="table-top",
        parameters={
            "length": TemplateParameter(min=100, max=3000, default=1600),
            "height": TemplateParameter(min=10, max=100, default=27),
        },
        rules=[
            TemplateRule(
                check="length <= 1200 or height >= 25",
                message=rule_message,
                parameter="height",
            )
        ],
        geometry="Box(length, 1, height)",
    )
    catalog = {"table-top": table_top}
    too_thin = make_instance("top", "table-top", {"length": 2000, "height": 18})
    thick_enough = make_instance("top", "table-top", {"length": 2000, "height": 27})

    violations = violations_of([too_thin], catalog)
    model = instantiate_model([thick_enough], catalog)

    assert violations[0].message == rule_message
    assert violations[0].parameter == "height"
    assert model[0].parameters["height"] == 27


def write_template(folder, template_id, text):
    path = folder / f"{template_id}.json"
    path.write_text(text, encoding="utf-8")


def test_base_template_inherits_parameters_standards_origin_and_geometry(tmp_path):
    write_template(
        tmp_path,
        "box",
        """{"id": "box", "standards": ["Use approved material."],
        "parameters": {
            "length": {"min": 1, "max": 10000, "default": 100},
            "height": {"min": 1, "max": 10000, "default": 100}},
        "origin": "centre of bottom", "geometry": "Box(length, length, height)"}""",
    )
    write_template(
        tmp_path,
        "panel",
        """{"id": "panel", "base": "box", "standards": ["Panels are thin."],
        "parameters": {"height": {"min": 5, "max": 50, "default": 19}}}""",
    )

    panel = load_catalog(tmp_path)["panel"]

    assert panel.parameters["length"].default == 100.0
    assert panel.parameters["height"].default == 19.0
    assert panel.origin == "centre of bottom"
    assert panel.geometry == "Box(length, length, height)"
    assert panel.standards == ["Use approved material.", "Panels are thin."]


def test_catalog_rejects_cycles_wrong_ids_and_missing_geometry(tmp_path):
    write_template(tmp_path, "a", '{"id": "a", "base": "b"}')
    write_template(tmp_path, "b", '{"id": "b", "base": "a"}')
    with pytest.raises(ValueError, match="Circular template base dependency"):
        load_catalog(tmp_path)

    for path in tmp_path.iterdir():
        path.unlink()
    write_template(tmp_path, "box", '{"id": "cube", "geometry": "Box(1, 1, 1)"}')
    with pytest.raises(ValueError, match="id must be 'box'"):
        load_catalog(tmp_path)

    write_template(tmp_path, "box", '{"id": "box"}')
    with pytest.raises(ValueError, match="has no geometry"):
        load_catalog(tmp_path)
