import json

from .base import LLMProvider

MOCK_ANSWER = {
    "reply": "Mock AI: here is a 100 mm box.",
    "model": [
        {
            "id": "box-1",
            "template": "box",
            "parameters": {"length": 100, "width": 100, "height": 100},
            "position": {"x": 0, "y": 0, "z": 0},
            "rotation": {"x": 0, "y": 0, "z": 0},
        }
    ],
}


class MockProvider(LLMProvider):
    """No AI: always answers with a valid model of one box, for trying out the app."""

    def call(self, system_prompt: str, user_prompt: str) -> str:
        return json.dumps(MOCK_ANSWER)
