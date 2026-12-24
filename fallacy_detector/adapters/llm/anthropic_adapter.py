import anthropic
from fallacy_detector.adapters.llm.base import LLMAdapter, Reply
from fallacy_detector.core.classifier import build_prompt, parse_response
from fallacy_detector.core.fallacies import FallacyResult

BATCH_MAX_TOKENS = 2048  # answer room per part; unused room is never billed


class AnthropicAdapter(LLMAdapter):
    def __init__(self, api_key: str, model: str = "claude-haiku-4-5-20251001"):
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        prompt = build_prompt(transcript, context)
        message = self._client.messages.create(
            model=self._model,
            max_tokens=256,
            messages=[{"role": "user", "content": prompt}],
        )
        return parse_response(message.content[0].text, transcript)

    def ask(self, prompt: str) -> Reply:
        message = self._client.messages.create(
            model=self._model,
            max_tokens=BATCH_MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        )
        if message.stop_reason == "refusal":
            raise RuntimeError("the model refused to answer")
        text = "".join(block.text for block in message.content if block.type == "text")
        return Reply(text, cut_off=message.stop_reason == "max_tokens")
