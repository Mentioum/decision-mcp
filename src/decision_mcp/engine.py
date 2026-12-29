"""Typed decisions shared by the HTTP and MCP transports."""

import asyncio
import math
from pathlib import Path
from typing import Annotated, Literal

import httpx2 as httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$")]
Text = Annotated[str, Field(min_length=1, max_length=16000)]
Probability = Annotated[float, Field(ge=0, le=1, strict=True)]
State = Text | dict[str, JsonValue] | list[JsonValue]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Question(StrictModel):
    type: Literal["noul", "choice", "score"]
    instructions: Text | dict[str, JsonValue]
    criteria: dict[Name, Text] | list[Text] | None = None

    @model_validator(mode="after")
    def check_criteria(self):
        c = self.criteria
        if self.type == "choice" and not (isinstance(c, dict) and 2 <= len(c) <= 128):
            raise ValueError("Supply 2–128 named options")
        if self.type == "score" and not (isinstance(c, list) and 2 <= len(c) <= 10):
            raise ValueError("Supply 2–10 ordered levels")
        if (
            self.type == "noul"
            and c is not None
            and not (isinstance(c, dict) and set(c) == {"true", "false"})
        ):
            raise ValueError("Use true and false for binary criteria")
        return self


Questions = Annotated[dict[Name, Question], Field(min_length=1, max_length=128)]


class Rubric(StrictModel):
    name: Name
    version: int = Field(ge=1, strict=True)
    description: Text
    questions: Questions
    threshold: Probability = 0.5

    @property
    def key(self):
        return f"{self.name}@{self.version}"


def load_rubrics(directory: Path | None) -> dict[str, Rubric]:
    rubrics = {}
    if directory is not None:
        if not directory.is_dir():
            raise ValueError("Rubric directory does not exist")
        for path in sorted(directory.glob("*.json")):
            rubric = Rubric.model_validate_json(path.read_bytes())
            if rubric.key in rubrics:
                raise ValueError("Duplicate rubric version")
            rubrics[rubric.key] = rubric
    return rubrics


class Decision(StrictModel):
    state: State
    questions: Questions | None = None
    rubric: str | None = Field(default=None, max_length=110)
    threshold: Probability | None = None
    model: Name | None = None

    @model_validator(mode="after")
    def check_source(self):
        if (self.questions is None) == (self.rubric is None):
            raise ValueError("Provide questions or a versioned rubric")
        if not self.state:
            raise ValueError("Empty state")
        return self


Batch = Annotated[list[Decision], Field(min_length=1, max_length=16)]


class DecisionError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def number(value, maximum=1):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError()
    return value


def validate_answers(raw: dict, questions: dict[str, Question]) -> dict:
    """Only pass through the fields a decision model is expected to return."""
    if not isinstance(raw, dict) or raw.keys() != questions.keys():
        raise ValueError()
    result = {}
    for key, question in questions.items():
        answer = raw[key]
        kind = question.type
        if answer["type"] != kind:
            raise ValueError()
        if kind == "noul":
            result[key] = {"type": kind, "noul": number(answer["noul"])}
            continue
        criteria = question.criteria
        assert criteria is not None
        probs = answer["probabilities"]
        keys = set(criteria) if kind == "choice" else {str(i) for i in range(len(criteria))}
        if not isinstance(probs, dict) or probs.keys() != keys:
            raise ValueError()
        if abs(sum(number(p) for p in probs.values()) - 1) > 0.001:
            raise ValueError()
        item = {"type": kind, "probabilities": probs, "confidence": number(answer["confidence"])}
        if kind == "choice":
            if answer["choice"] not in keys:
                raise ValueError()
            item["choice"] = answer["choice"]
        else:
            item["score"] = number(answer["score"], len(criteria) - 1)
            item["legend"] = {str(i): label for i, label in enumerate(criteria)}
        result[key] = item
    return result


class Engine:
    def __init__(self, port: int, models: list[str], rubrics: dict[str, Rubric], transport=None):
        self.url = f"http://127.0.0.1:{port}/v1/systemone"
        self.models = models
        self.rubrics = rubrics
        self.transport = transport
        self.slot = asyncio.Lock()
        self.pending = 0

    def resolve(self, decision: Decision):
        model = decision.model or self.models[0]
        if model not in self.models:
            raise DecisionError("Unknown model")
        questions = decision.questions
        threshold = decision.threshold
        if decision.rubric is not None:
            rubric = self.rubrics.get(decision.rubric)
            if rubric is None:
                raise DecisionError("Unknown rubric version")
            questions = rubric.questions
            if threshold is None:
                threshold = rubric.threshold
        assert questions is not None
        return model, questions, 0.5 if threshold is None else threshold

    async def decide(self, decision: Decision) -> dict:
        model, questions, threshold = self.resolve(decision)
        payload = {
            "model": model,
            "state": decision.state,
            "questions": {k: v.model_dump(exclude_none=True) for k, v in questions.items()},
        }
        # A fresh connection lets a socket-activated backend stop after the last call.
        if self.pending >= 4:
            raise DecisionError("Local queue is full", 503)
        self.pending += 1
        try:
            async with (
                asyncio.timeout(300),
                self.slot,
                httpx.AsyncClient(
                    transport=self.transport, trust_env=False, timeout=300, follow_redirects=False
                ) as client,
            ):
                response = await client.post(
                    self.url, json=payload, headers={"Connection": "close"}
                )
        except (TimeoutError, httpx.TimeoutException):
            raise DecisionError("Local inference timed out", 504) from None
        except httpx.HTTPError:
            raise DecisionError("Local inference unavailable", 502) from None
        finally:
            self.pending -= 1
        if response.status_code in (400, 413, 422):
            raise DecisionError("Model rejected the input. Check the schema and token limit.")
        if response.status_code != 200:
            raise DecisionError("Local inference failed", 502)
        try:
            data = response.json()
            answers = validate_answers(data["answers"], questions)
            tokens = data["usage"]["input_tokens"]
            if type(tokens) is not int or tokens < 0:
                raise ValueError()
        except (
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
            RecursionError,
        ):
            raise DecisionError("Invalid local model response", 502) from None
        return {
            "model": model,
            "rubric": decision.rubric,
            "answers": answers,
            "threshold": threshold,
            "selected": [k for k, v in answers.items() if v.get("noul", -1) >= threshold],
            "usage": {"input_tokens": tokens},
        }

    async def batch(self, requests: Batch) -> list[dict]:
        for decision in requests:
            self.resolve(decision)
        return [await self.decide(decision) for decision in requests]

    def catalogue(self):
        return [
            {
                "id": r.key,
                "description": r.description,
                "questions": len(r.questions),
                "threshold": r.threshold,
            }
            for r in self.rubrics.values()
        ]

    def status(self):
        return {"status": "ok", "pending": self.pending, "inference": "not probed"}
