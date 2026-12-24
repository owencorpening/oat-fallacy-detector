import anthropic
from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, Reply
from fallacy_detector.core.classifier import build_prompt, parse_response
from fallacy_detector.core.fallacies import FallacyResult

# Answer room; unused room is never billed. A flag with its reason is about 110 tokens,
# so a part has room for about 37.
BATCH_MAX_TOKENS = 4096
REALTIME_MAX_TOKENS = 512


class AnthropicAdapter(LLMAdapter):
    def __init__(self, api_key: str, model: str = "claude-haiku-4-5-20251001"):
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def classify(self, transcript: str, context: list[str]) -> FallacyResult | None:
        return parse_response(self._send(build_prompt(transcript, context), REALTIME_MAX_TOKENS).text, transcript)

    def ask(self, prompt: str) -> Reply:
        return self._send(prompt, BATCH_MAX_TOKENS)

    def _send(self, prompt: str, max_tokens: int) -> Reply:
        message = self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        if message.stop_reason == "refusal":
            raise NoAnswer("the model refused to answer")
        text = "".join(block.text for block in message.content if block.type == "text")
        return Reply(text, cut_off=message.stop_reason == "max_tokens")
