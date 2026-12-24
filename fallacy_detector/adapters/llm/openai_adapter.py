"""OpenAI, and any server that speaks its Chat Completions format.

Checked against OpenAI's docs on 2026-12-24:
https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
https://developers.openai.com/api/docs/models/gpt-6-luna
"""
import http.client
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from fallacy_detector.adapters.llm.base import LLMAdapter, NoAnswer, Reply, SetupError
from fallacy_detector.core.classifier import build_prompt, parse_response
from fallacy_detector.core.fallacies import FallacyResult

OPENAI_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-6-luna"
TIMEOUT_SECONDS = 120

# 429 is usually "slow down", but with these codes no request will work until
# the account changes.
_OUT_OF_CREDIT = ("insufficient_quota", "credit_balance_exhausted", "limit_exceeded")


def endpoint(base_url: str) -> str:
    """The Chat Completions address for a base_url.

    A bare host gets /v1, where servers usually put it. Any other path is used
    as given, so https://openrouter.ai/api/v1 works. Trailing slashes don't matter.
    """
    url = base_url.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and parts.hostname and parts.port != 0
    except ValueError:
        valid = False
    if not valid or parts.query or parts.fragment or parts.username:
        raise SetupError("openai base_url must look like http://localhost:8080/v1")
    if url.endswith("/chat/completions"):
        return url
    return url + ("" if parts.path else "/v1") + "/chat/completions"


def is_openai(base_url: str) -> bool:
    try:
        host = urlsplit(base_url.strip()).hostname or ""
    except ValueError:  # endpoint() says what's wrong with it
        return False
    return host == "openai.com" or host.endswith(".openai.com")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key and the transcript somewhere else."""

    def redirect_request(self, *args):
        return None


class OpenAIAdapter(LLMAdapter):
    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = OPENAI_URL,
        reasoning_effort: str | None = None,
        timeout_seconds: float = TIMEOUT_SECONDS,
    ):
        self._url = endpoint(base_url)
        self._key = (api_key or "").strip()
        if not (self._key.isascii() and self._key.isprintable()) or " " in self._key:
            raise SetupError("the openai api_key has characters no key has; copy it again")
        if not self._key and is_openai(base_url):
            raise SetupError("OpenAI needs an api_key in the openai profile")
        self._model = model
        self._effort = reasoning_effort
        self._timeout = timeout_seconds
        self._opener = urllib.request.build_opener(_NoRedirect)

    def _post(self, prompt: str) -> dict:
        body = {"model": self._model, "messages": [{"role": "user", "content": prompt}]}
        if self._effort:  # other servers may not know this one
            body["reasoning_effort"] = self._effort
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        request = urllib.request.Request(self._url, data=json.dumps(body).encode(), headers=headers)
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            raise self._http_problem(e) from None
        except TimeoutError:
            raise NoAnswer(f"no answer from {self._url} within {self._timeout:g} seconds") from None
        except urllib.error.URLError as e:
            raise SetupError(f"can't reach {self._url}: {self._clean(e.reason)}") from None
        except (OSError, http.client.HTTPException) as e:
            raise NoAnswer(f"the connection to {self._url} broke off ({type(e).__name__})") from None
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise SetupError(f"{self._url} didn't answer in the Chat Completions format; check base_url")
        return data

    def _clean(self, text) -> str:
        """Text from outside, on one short line and never with the key in it."""
        text = " ".join(str(text).split())
        if self._key:
            text = text.replace(self._key, "[key]")
        return text[:200]

    def _http_problem(self, error: urllib.error.HTTPError) -> Exception:
        code, detail = "", ""
        try:
            body = json.loads(error.read())
            info = body.get("error", body)
            if isinstance(info, dict):
                code, detail = str(info.get("code") or ""), self._clean(info.get("message") or "")
            else:
                detail = self._clean(info)
        except (ValueError, AttributeError, OSError, http.client.HTTPException):
            pass
        said = f": {detail}" if detail else ""
        if error.code == 401:  # its message repeats part of the key, so leave that out
            return SetupError(f"{self._url} refused the api_key" if self._key else
                              f"{self._url} wants a key; set api_key in the openai profile")
        if error.code == 404 or code == "model_not_found":
            return SetupError(f"no model {self._model!r} at {self._url} (HTTP {error.code}){said}")
        if error.code == 429 and any(code.endswith(c) for c in _OUT_OF_CREDIT):
            return SetupError(f"the account has no credit left or reached its limit (HTTP 429){said}")
        if error.code in (408, 409, 429) or error.code >= 500:
            return NoAnswer(f"HTTP {error.code} from {self._url}{said}")
        return SetupError(f"HTTP {error.code} from {self._url}{said}")

    def ask(self, prompt: str) -> Reply:
        data = self._post(prompt)
        try:
            choice = data["choices"][0]
            message = choice["message"]
            text = message.get("content") or ""
            reason = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise SetupError(f"{self._url} didn't answer in the Chat Completions format; check base_url") from None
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
