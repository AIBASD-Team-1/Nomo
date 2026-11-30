import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StrictStr

from catalog import (
    Instance,
    ModelValidationError,
    ResponseFormatError,
    Template,
    build_system_prompt,
    instantiate_model,
    load_catalog,
    parse_answer,
)
from layout import FreeGeometryError, Layout, execute_build123d_code, generate_layout
from llm import call_llm
from llm.call import load_config, setting
from llm.cli_provider import stop_running_tools

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
INDEX_HTML_PATH = STATIC_DIR / "index.html"

SCHEMA_VERSION = "1.00"
RESPONSE_TYPE = "response"
DEFAULT_SYSTEM_PROMPT = "You are Nomo CAD assistant."
# Spec: at most 10 AI calls in total, and at most 3 repairs of a model that breaks templates
MAX_AI_CALLS = 10
MAX_MODEL_REPAIRS = 3
INVALID_RESPONSE_MESSAGE = (
    f"The AI could not produce a valid response after {MAX_AI_CALLS} attempts. "
    "Please try again."
)

logger = logging.getLogger("nomo")


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    yield
    # An AI CLI still answering a prompt runs in its own process group and would
    # outlive the server
    stop_running_tools()


app = FastAPI(title="Nomo CAD Web Interface", lifespan=lifespan)


@app.middleware("http")
async def add_no_cache_headers_for_static(request: Request, call_next: Any) -> Response:
    response: Response = await call_next(request)
    request_path = request.url.path
    if request_path == "/" or request_path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["user", "assistant"]
    content: StrictStr


class PromptRequest(BaseModel):
    prompt: str
    conversation: list[ConversationMessage] = Field(default_factory=list)
    current_model: list[Instance] = Field(default_factory=list)
    # The free geometry code of the current design, so the AI can refine it
    current_code: str | None = None
    free_geometry: bool = Field(
        default=False,
        validation_alias=AliasChoices("free_geometry", "free-geometry"),
    )
    language: Literal["en", "ar"] = "en"


class PromptResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    status: str
    message: str
    prompt: str
    schema_version: str = Field(
        default=SCHEMA_VERSION,
        serialization_alias="schema-version",
        validation_alias=AliasChoices("schema-version", "schema_version"),
    )
    type: str = RESPONSE_TYPE
    reply: str
    result: Any | None = None
    layout: dict[str, Any] | None = None
    build123d_code: str | None = None


# ponytail: one model for the whole server, so two browser tabs share the downloads;
# key it by a model id in the response if Nomo ever has several users at once
active_layout: Layout | None = None


def error_response(prompt: str, message: str) -> PromptResponse:
    return PromptResponse(status="error", message=message, prompt=prompt, reply=message)


def create_repair_prompt(
    original_prompt: str, invalid_answer: str, problem: str
) -> str:
    """Sends the AI its last answer back together with what was wrong with it."""
    return (
        "Your previous response was invalid. Fix the problem below and return only "
        "a valid JSON object.\n\n"
        f"Original user request:\n{original_prompt}\n\n"
        f"Previous invalid response:\n{invalid_answer}\n\n"
        f"Problem:\n{problem}"
    )


def create_contextual_user_prompt(
    prompt: str,
    conversation: list[ConversationMessage],
    current_model: list[Instance],
    current_code: str | None,
) -> str:
    """Includes the prior chat and current design when asking the AI to refine it."""
    if not conversation and not current_model and not current_code:
        return prompt

    context: dict[str, Any] = {
        "conversation": [message.model_dump() for message in conversation],
        "current_model": [instance.model_dump() for instance in current_model],
    }
    if current_code:
        context["current_build123d_code"] = current_code
    context_json = json.dumps(context, indent=2, ensure_ascii=False)
    return (
        "Use this prior conversation and current model as context for the new request. "
        "The current model is the complete design to refine.\n\n"
        f"{context_json}\n\n"
        f"New user request:\n{prompt}"
    )


async def build_answer(
    answer_text: str, free_geometry: bool, catalog: dict[str, Template]
) -> tuple[str, list[Instance], str | None, Layout | None]:
    """
    Turns the AI's answer into (reply, model, free geometry code, layout).
    Raises ResponseFormatError, ModelValidationError or FreeGeometryError.
    """
    answer = parse_answer(answer_text, allow_free_geometry=free_geometry)
    if answer.build123d_code and not answer.model:
        layout = await asyncio.to_thread(execute_build123d_code, answer.build123d_code)
        return answer.reply, [], answer.build123d_code, layout

    model = instantiate_model(answer.model, catalog)
    if not model:
        return answer.reply, [], None, None
    layout = await asyncio.to_thread(generate_layout, model, catalog)
    return answer.reply, model, None, layout


@app.post("/api/prompt", response_model=PromptResponse, response_model_by_alias=True)
async def process_prompt(request: PromptRequest) -> PromptResponse:
    global active_layout

    catalog = load_catalog()
    try:
        current_model = instantiate_model(request.current_model, catalog)
    except ModelValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    config = load_config()
    base_prompt = setting(config, "system-prompt", DEFAULT_SYSTEM_PROMPT)
    system_prompt = build_system_prompt(
        base_prompt, catalog, request.free_geometry, request.language
    )
    original_prompt = create_contextual_user_prompt(
        request.prompt, request.conversation, current_model, request.current_code
    )
    user_prompt = original_prompt
    model_repairs = 0

    for _ in range(MAX_AI_CALLS):
        try:
            answer_text = await asyncio.to_thread(call_llm, system_prompt, user_prompt)
        except (RuntimeError, ValueError, OSError) as error:
            # A missing or failing AI (not installed, not signed in, timeout, unknown
            # provider, missing key) is shown to the user instead of a bare HTTP 500
            logger.warning("The AI provider failed: %s", error)
            return error_response(request.prompt, f"Error: {error}")
        try:
            reply, model, code, layout = await build_answer(
                answer_text, request.free_geometry, catalog
            )
        except ModelValidationError as error:
            if model_repairs == MAX_MODEL_REPAIRS:
                # The current model stays as it is, the user sees the violations
                return error_response(request.prompt, str(error))
            model_repairs += 1
            user_prompt = create_repair_prompt(original_prompt, answer_text, str(error))
            continue
        except (ResponseFormatError, FreeGeometryError) as error:
            user_prompt = create_repair_prompt(original_prompt, answer_text, str(error))
            continue

        active_layout = layout
        layout_details = None
        if layout is not None:
            layout_details = {
                "solid_count": layout.solid_count,
                "bounding_box": layout.bounding_box(),
                "stl_url": "/api/model/stl",
                "step_url": "/api/model/step",
                "mesh_url": "/api/model/mesh",
                "free_geometry": code is not None,
            }
        return PromptResponse(
            status="ok",
            message=reply,
            prompt=request.prompt,
            reply=reply,
            result=[instance.model_dump() for instance in model],
            layout=layout_details,
            build123d_code=code,
        )

    return error_response(request.prompt, INVALID_RESPONSE_MESSAGE)


def require_layout() -> Layout:
    if active_layout is None:
        raise HTTPException(status_code=404, detail="No 3D model generated yet.")
    return active_layout


def download(content: str, media_type: str, file_name: str) -> Response:
    disposition = f'attachment; filename="{file_name}"'
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": disposition},
    )


@app.get("/api/model/stl")
async def download_model_stl() -> Response:
    """The current model as an ASCII STL file."""
    stl_content = await asyncio.to_thread(require_layout().to_stl)
    return download(stl_content, "model/stl", "model.stl")


@app.get("/api/model/step")
async def download_model_step() -> Response:
    """The current model as an ISO 10303-21 STEP file."""
    step_content = await asyncio.to_thread(require_layout().to_step)
    return download(step_content, "model/step", "model.step")


@app.get("/api/model/mesh")
async def model_mesh() -> list[dict[str, Any]]:
    """One triangle mesh per part of the current model, for the 3D view."""
    return await asyncio.to_thread(require_layout().to_mesh)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def get_index():
    return FileResponse(INDEX_HTML_PATH)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
