"""OpenAI, and any server that speaks its Chat Completions format.

Checked against OpenAI's docs on 2026-12-24:
https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
https://developers.openai.com/api/docs/models/gpt-6-luna
"""
import json

from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, Reply
from fallacy_detector.adapters.openai_server import OPENAI_URL, TIMEOUT_SECONDS, OpenAIServer
from fallacy_detector.core.classifier import build_prompt, parse_response
from fallacy_detector.core.fallacies import FallacyResult

DEFAULT_MODEL = "gpt-6-luna"


class OpenAIAdapter(LLMAdapter):
    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = OPENAI_URL,
        reasoning_effort: str | None = None,
        timeout_seconds: float = TIMEOUT_SECONDS,
    ):
        self._server = OpenAIServer(base_url, "/chat/completions", api_key, model, timeout_seconds,
                                    "openai", "Chat Completions")
        self._model = model
        self._effort = reasoning_effort

    def _post(self, prompt: str) -> dict:
        body = {"model": self._model, "messages": [{"role": "user", "content": prompt}]}
        if self._effort:  # other servers may not know this one
            body["reasoning_effort"] = self._effort
        return self._server.post(json.dumps(body).encode(), "application/json")

    def ask(self, prompt: str) -> Reply:
        data = self._post(prompt)
        try:
            choice = data["choices"][0]
            message = choice["message"]
            text = message.get("content") or ""
            reason = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise self._server.wrong_format() from None
        if message.get("refusal"):
            raise NoAnswer("the model refused to answer")
        if reason == "content_filter":
            raise NoAnswer("the provider's content filter blocked the answer")
        if not isinstance(text, str) or not text.strip():
            raise NoAnswer("the model's reply was cut off before it said anything" if reason == "length"
                           else "the model's reply was empty")
        return Reply(text, cut_off=reason == "length")

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        reply = self.ask(build_prompt(transcript, context))
        if reply.cut_off:
            raise NoAnswer("the model's reply was cut off")
        return parse_response(reply.text, transcript)
