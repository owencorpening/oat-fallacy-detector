import json
import urllib.request

from fallacy_detector.adapters.llm.base import LLMAdapter, Reply
from fallacy_detector.core.classifier import build_prompt, parse_response
from fallacy_detector.core.fallacies import FallacyResult


class OllamaAdapter(LLMAdapter):
    def __init__(self, model: str = "llama3.2", base_url: str = "http://localhost:11434"):
        self._model = model
        self._url = f"{base_url}/api/chat"

    def _chat(self, prompt: str) -> dict:
        payload = json.dumps({
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }).encode()
        req = urllib.request.Request(
            self._url,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        return parse_response(self._chat(build_prompt(transcript, context))["message"]["content"], transcript)

    def ask(self, prompt: str) -> Reply:
        data = self._chat(prompt)
        return Reply(data["message"]["content"], cut_off=data.get("done_reason") == "length")
