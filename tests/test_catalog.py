import pytest

from catalog import (
    ResponseFormatError,
    Template,
    build_system_prompt,
    load_catalog,
    parse_answer,
)

CATALOG = load_catalog()
SPHERE_INSTANCE = (
    '{"id": "b1", "template": "sphere", "parameters": {}, '
    '"position": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0}}'
)


def test_prompt_lists_all_templates_without_their_geometry():
    prompt = build_system_prompt("BASE", CATALOG)
    assert prompt.startswith("BASE")
    for template_id in ("box", "sphere", "cylinder"):
        assert f'"id": "{template_id}"' in prompt
    assert "ONLY from the templates in this catalog" in prompt
    assert "build123d_code" not in prompt
    assert "Align.MIN" not in prompt


@pytest.mark.parametrize("free_geometry", [False, True])
def test_prompt_includes_and_enforces_template_standards(free_geometry):
    standard = "Panels longer than 1200 mm must be at least 25 mm thick."
    catalog = {
        "company-panel": Template(
            id="company-panel", standards=[standard], geometry="Box(1, 1, 1)"
        )
    }

    prompt = build_system_prompt("BASE", catalog, free_geometry=free_geometry)

    assert standard in prompt
    assert "Treat every human-readable `standards` entry" in prompt
    assert 'return `"model": []`' in prompt
    assert "bypass an applicable standard" in prompt


def test_free_geometry_prompt_adds_the_fallback_and_keeps_refinement_rules():
    standard_prompt = build_system_prompt("BASE", CATALOG, free_geometry=False)
    free_prompt = build_system_prompt("BASE", CATALOG, free_geometry=True)

    assert free_prompt != standard_prompt
    assert "Free geometry fallback (ENABLED)" in free_prompt
    assert "build123d_code" in free_prompt
    assert "from build123d import *" in free_prompt
    assert "Return the complete updated model" in free_prompt
    for template_id in ("box", "sphere", "cylinder"):
        assert f'"id": "{template_id}"' in free_prompt


@pytest.mark.parametrize("free_geometry", [False, True])
@pytest.mark.parametrize(
    "language, reply_language",
    [("en", "English"), ("ar", "Modern Standard Arabic")],
)
def test_system_prompt_fixes_reply_language_and_reads_eastern_digits(
    free_geometry: bool, language: str, reply_language: str
):
    prompt = build_system_prompt("BASE", CATALOG, free_geometry, language)
    assert f"Always write `reply` in {reply_language}," in prompt
    assert "Eastern Arabic digits (٠–٩)" in prompt


def test_parse_answer_extracts_fenced_json():
    text = f'```json\n{{"reply": "A ball", "model": [{SPHERE_INSTANCE}]}}\n```'

    answer = parse_answer(text)

    assert answer.reply == "A ball"
    assert answer.model[0].template == "sphere"
    assert answer.model[0].position.x == 0.0


@pytest.mark.parametrize(
    "answer_text",
    [
        "Sorry, no idea.",
        '{"reply": "no model key"}',
        '{"reply": "bad model", "model": [{"id": "b1", "template": "sphere"}]}',
        'Here is the answer: {"reply": "not just JSON", "model": []}',
        '{"reply": "unexpected key", "model": [], "unexpected": true}',
        (
            '{"reply": "bad vector", "model": [{"id": "b1", "template": "sphere", '
            '"parameters": {}, "position": {"x": "0", "y": 0, "z": 0}, '
            '"rotation": {"x": 0, "y": 0, "z": 0}}]}'
        ),
        f'{{"reply": "duplicate ids", "model": [{SPHERE_INSTANCE}, {SPHERE_INSTANCE}]}}',
    ],
)
def test_parse_answer_rejects_invalid_json_or_schema(answer_text):
    with pytest.raises(ResponseFormatError):
        parse_answer(answer_text)


def test_parse_answer_accepts_build123d_code_when_free_geometry_is_enabled():
    answer_text = (
        '{"reply": "A cone", "model": [], '
        '"build123d_code": "from build123d import *\\nresult = Cone(40, 0, 80)"}'
    )

    answer = parse_answer(answer_text, allow_free_geometry=True)

    assert answer.reply == "A cone"
    assert answer.model == []
    assert answer.build123d_code == "from build123d import *\nresult = Cone(40, 0, 80)"


def test_parse_answer_rejects_build123d_code_when_free_geometry_is_disabled():
    answer_text = '{"reply": "A cone", "model": [], "build123d_code": "result = 1"}'
    with pytest.raises(ResponseFormatError, match="not allowed"):
        parse_answer(answer_text, allow_free_geometry=False)


def test_parse_answer_rejects_empty_build123d_code():
    answer_text = '{"reply": "Empty code", "model": [], "build123d_code": "   "}'
    with pytest.raises(ResponseFormatError, match="must not be empty"):
        parse_answer(answer_text, allow_free_geometry=True)
