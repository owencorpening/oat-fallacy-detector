"""Requests to OpenAI, or to a server with the same API, and what their failures mean.

The openai language model and the openai-whisper speech provider both use this.
"""
import http.client
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from fallacy_detector.adapters.llm.base import NoAnswer, SetupError

OPENAI_URL = "https://api.openai.com/v1"
TIMEOUT_SECONDS = 120

# 429 is usually "slow down", but with these codes no request will work until
# the account changes.
_OUT_OF_CREDIT = ("insufficient_quota", "credit_balance_exhausted", "limit_exceeded")


def endpoint(base_url: str, path: str = "/chat/completions", profile: str = "openai") -> str:
    """The address of one of the API's functions for a base_url.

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
        raise SetupError(f"{profile} base_url must look like http://localhost:8080/v1")
    if url.endswith(path):
        return url
    return url + ("" if parts.path else "/v1") + path


def is_openai(base_url: str) -> bool:
    try:
        host = urlsplit(base_url.strip()).hostname or ""
    except ValueError:  # endpoint() says what's wrong with it
        return False
    return host == "openai.com" or host.endswith(".openai.com")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key and what was said somewhere else."""

    def redirect_request(self, *args):
        return None


class OpenAIServer:
    def __init__(self, base_url: str, path: str, api_key: str | None, model: str, timeout_seconds: float,
                 profile: str, api_name: str):
        self.url = endpoint(base_url, path, profile)
        self._key = (api_key or "").strip()
        if not (self._key.isascii() and self._key.isprintable()) or " " in self._key:
            raise SetupError(f"the {profile} api_key has characters no key has; copy it again")
        if not self._key and is_openai(base_url):
            raise SetupError(f"OpenAI needs an api_key in the {profile} profile")
        self._model = model
        self._timeout = timeout_seconds
        self._profile = profile
        self._api_name = api_name
        self._opener = urllib.request.build_opener(_NoRedirect)

    def wrong_format(self) -> SetupError:
        return SetupError(f"{self.url} didn't answer in the {self._api_name} format; check base_url")

    def post(self, body: bytes, content_type: str) -> dict:
        """The server's answer. Raises SetupError if every request would fail, NoAnswer if only this one did."""
        headers = {"Content-Type": content_type}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        request = urllib.request.Request(self.url, data=body, headers=headers)
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            raise self._http_problem(e) from None
        except TimeoutError:
            raise NoAnswer(f"no answer from {self.url} within {self._timeout:g} seconds") from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, (BrokenPipeError, ConnectionResetError)):  # while an upload was being sent
                raise NoAnswer(f"the connection to {self.url} broke off ({type(e.reason).__name__})") from None
            raise SetupError(f"can't reach {self.url}: {self._clean(e.reason)}") from None
        except (OSError, http.client.HTTPException) as e:
            raise NoAnswer(f"the connection to {self.url} broke off ({type(e).__name__})") from None
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise self.wrong_format()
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
            return SetupError(f"{self.url} refused the api_key" if self._key else
                              f"{self.url} wants a key; set api_key in the {self._profile} profile")
        if error.code == 404 or code == "model_not_found":
            return SetupError(f"no model {self._model!r} at {self.url} (HTTP {error.code}){said}")
        if error.code == 429 and any(code.endswith(c) for c in _OUT_OF_CREDIT):
            return SetupError(f"the account has no credit left or reached its limit (HTTP 429){said}")
        if error.code in (408, 409, 429) or error.code >= 500:
            return NoAnswer(f"HTTP {error.code} from {self.url}{said}")
        return SetupError(f"HTTP {error.code} from {self.url}{said}")
