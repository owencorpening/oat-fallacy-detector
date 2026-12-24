"""Batch mode with fake model replies: no network, no key, no money."""
import io
import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from fallacy_detector import cli
from fallacy_detector.adapters.llm.anthropic_adapter import AnthropicAdapter
from fallacy_detector.adapters.llm.base import Reply
from fallacy_detector.adapters.llm.ollama_adapter import OllamaAdapter
from fallacy_detector.adapters.llm.openai_adapter import OpenAIAdapter
from fallacy_detector.core.classifier import (
    CHUNK_CHARS,
    UnreadableReply,
    build_batch_prompt,
    parse_batch_reply,
    split_transcript,
)
from fallacy_detector.core.pipeline import Pipeline
from tests.conftest import FixedSTT, ScriptedLLM

SAMPLE = (
    "So Dana wants to ban cars from downtown. "
    "Dana doesn't even own a car, so why should anyone listen to her? "
    "Either we protect our local businesses or we cater to cyclists."
)
STRAW = {"fallacy": "Straw Man", "confidence": 0.9, "trigger_phrase": "So Dana wants to ban cars from downtown"}
HOMINEM = {"fallacy": "Ad Hominem", "confidence": 0.85, "trigger_phrase": "Dana doesn't even own a car"}
STRAW_LINE = '[STRAW MAN 0.90] "So Dana wants to ban cars from downtown"'
HOMINEM_LINE = '[AD HOMINEM 0.85] "Dana doesn\'t even own a car"'

LONG = " ".join(f"Sentence {i} is about the bike lane on Main Street." for i in range(400))


def part_of(prompt: str) -> str:
    return prompt.split("<<<\n")[1].split("\n>>>")[0]


def run_batch(llm, text=SAMPLE) -> bool:
    source = SimpleNamespace(chunks=lambda: iter([np.zeros(16)]))
    return Pipeline(source=source, stt=FixedSTT(text), llm=llm).run_batch()


# --- parsing ---

ONE = json.dumps(STRAW)


@pytest.mark.parametrize("raw, count, cut_off", [
    (f"[{ONE}]", 1, False),
    (f"```json\n[{ONE},{ONE}]\n```", 2, False),
    (f"Here you go:\n```\n[{ONE}]\n```\nHope that helps.", 1, False),
    (f'{{"fallacies": [{ONE}]}}', 1, False),
    (ONE, 1, False),
    ('{"fallacy": "Red Herring", "tags": []}', 1, False),
    (f'[{ONE},{ONE},{{"fallacy":"Ad Hom', 2, True),
    (f'```json\n[{ONE},{{"fal', 1, True),
    ('[{"fallacy":"Red Herring","trigger_phrase":"a {b} \\"c","x":"} here"},{"fall', 1, True),
    ("[]", 0, False),
    ("```json\n[]\n```", 0, False),
    ("No fallacies: []", 0, False),
])
def test_readable_replies(raw, count, cut_off):
    entries, was_cut = parse_batch_reply(raw)
    assert (len(entries), was_cut) == (count, cut_off)


@pytest.mark.parametrize("raw", [
    "", "  \n", None, "null", "```", "No fallacies here.", "Sorry, I can't.", "[", '[{"fallacy": "Stra',
    "See note [1].", '["Straw Man"]', '[{"name": "Straw Man"}]', '{"error": "overloaded"}',
])
def test_unreadable_replies_raise(raw):
    with pytest.raises(UnreadableReply):
        parse_batch_reply(raw)


# --- splitting ---

def test_split_is_contiguous_and_ends_on_sentences():
    parts = split_transcript(LONG)
    assert len(parts) > 2
    assert parts[0][0] == 0 and parts[-1][1] == len(LONG)
    for (_, end), (start, _) in zip(parts, parts[1:]):
        assert start == end
        assert LONG[end - 1] == "."
    assert all(end - start <= CHUNK_CHARS for start, end in parts)


def test_split_prefers_line_ends_and_copes_without_boundaries():
    text = "x" * 5000 + "\n" + "y" * 5000
    assert split_transcript(text) == [(0, 5001), (5001, len(text))]
    assert split_transcript("x" * 13000) == [(0, 6000), (6000, 12000), (12000, 13000)]
    assert split_transcript(SAMPLE) == [(0, len(SAMPLE))]


def test_only_later_parts_carry_earlier_text():
    (_, first_end), (start, end), *_ = split_transcript(LONG)
    assert "EARLIER IN THE TRANSCRIPT" not in build_batch_prompt(LONG, 0, first_end)
    second = build_batch_prompt(LONG, start, end)
    assert LONG[start - 600:start] in second.split("TRANSCRIPT:\n<<<")[0]
    assert part_of(second) == LONG[start:end]


# --- what the user sees ---

def test_flags_go_to_stdout_in_the_usual_format(capsys):
    assert run_batch(ScriptedLLM(json.dumps([HOMINEM, STRAW]))) is True
    out, err = capsys.readouterr()
    assert out == f"{STRAW_LINE}\n{HOMINEM_LINE}\n"
    assert "No fallacies found" not in err


def test_fenced_reply_is_reported(capsys):
    assert run_batch(ScriptedLLM(f"```json\n[{ONE}]\n```")) is True
    assert capsys.readouterr().out == STRAW_LINE + "\n"


def test_clean_result_says_so_on_stderr_only(capsys):
    assert run_batch(ScriptedLLM("[]")) is True
    out, err = capsys.readouterr()
    assert out == ""
    assert "No fallacies found." in err


def test_truncated_reply_keeps_complete_entries_and_warns(capsys):
    assert run_batch(ScriptedLLM(json.dumps([STRAW, HOMINEM])[:-20])) is True
    out, err = capsys.readouterr()
    assert out == STRAW_LINE + "\n"
    assert "Warning: part 1 of 1" in err and "cut off" in err


def test_length_limit_is_reported_even_if_the_json_closed(capsys):
    assert run_batch(ScriptedLLM(Reply("[] and also", cut_off=True))) is True
    err = capsys.readouterr().err
    assert "cut off" in err
    assert "No fallacies found" not in err


@pytest.mark.parametrize("reply", ["", "Sorry, I can't.", '[{"fallacy": "Str', RuntimeError("connection refused")])
def test_failed_check_is_never_shown_as_clean(reply, capsys):
    assert run_batch(ScriptedLLM(reply)) is False
    out, err = capsys.readouterr()
    assert out == ""
    assert 'Error: not checked: part 1 of 1 (starts "So Dana wants to ban cars from downtown.' in err
    assert "No fallacies found" not in err
    if isinstance(reply, Exception):
        assert "connection refused" in err


def test_long_transcript_goes_out_in_parts_and_one_failure_keeps_the_rest(capsys):
    parts = split_transcript(LONG)

    def reply(prompt):
        part = part_of(prompt)
        if part == LONG[slice(*parts[1])]:
            return "Sorry, I can't."
        quote = part.strip().split(". ")[1]
        return json.dumps([{"fallacy": "Bandwagon", "confidence": 0.7, "trigger_phrase": quote}])

    llm = ScriptedLLM(reply)
    assert run_batch(llm, LONG) is False
    out, err = capsys.readouterr()
    assert [part_of(p) for p in llm.prompts] == [LONG[a:b] for a, b in parts]
    assert len(out.splitlines()) == len(parts) - 1
    assert f"not checked: part 2 of {len(parts)}" in err
    assert f"1 of {len(parts)} part(s) could not be checked" in err


def test_long_clean_transcript_is_one_clean_result(capsys):
    assert run_batch(ScriptedLLM("[]"), LONG) is True
    assert capsys.readouterr().err.count("No fallacies found.") == 1


def test_unsupported_names_are_dropped_and_supported_ones_normalized(capsys):
    entries = [{**STRAW, "fallacy": "Made Up"}, {**HOMINEM, "fallacy": "ad-hominem"}]
    run_batch(ScriptedLLM(json.dumps(entries)))
    assert capsys.readouterr().out == HOMINEM_LINE + "\n"


def test_same_fallacy_on_overlapping_text_is_reported_once(capsys):
    shorter = {**STRAW, "confidence": 0.6, "trigger_phrase": "Dana wants to ban cars"}
    other = {**shorter, "fallacy": "Red Herring"}
    run_batch(ScriptedLLM(json.dumps([shorter, STRAW, other])))
    assert capsys.readouterr().out.splitlines() == [STRAW_LINE, '[RED HERRING 0.60] "Dana wants to ban cars"']


def test_quote_matching_tolerates_punctuation_but_not_invention(capsys):
    entries = [
        {**HOMINEM, "trigger_phrase": "Dana doesn’t even own a car so why"},
        {**STRAW, "trigger_phrase": "this is not in the text"},
    ]
    run_batch(ScriptedLLM(json.dumps(entries)))
    out, err = capsys.readouterr()
    assert out == '[AD HOMINEM 0.85] "Dana doesn\'t even own a car, so why"\n'
    assert "dropped 1 flag(s)" in err


# --- exit status ---

@pytest.mark.parametrize("reply, code", [("[]", 0), (f"[{ONE}]", 0), ("nope", 1)])
def test_exit_status(reply, code, monkeypatch, audio_file):
    monkeypatch.setattr(sys, "argv", ["fallacy-detector", "--source", "file", "--file", audio_file])
    monkeypatch.setattr(cli, "build_stt", lambda *a: FixedSTT(SAMPLE))
    monkeypatch.setattr(cli, "build_llm", lambda *a: ScriptedLLM(reply))
    if code:
        with pytest.raises(SystemExit) as e:
            cli.main()
        assert e.value.code == code
    else:
        cli.main()


# --- adapters ---

def anthropic_adapter(text, stop_reason="end_turn"):
    adapter = AnthropicAdapter(api_key="test-key")
    adapter._client = MagicMock()
    adapter._client.messages.create.return_value = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)], stop_reason=stop_reason)
    return adapter


def test_anthropic_batch_and_realtime():
    batch = anthropic_adapter(f"[{ONE}]").classify_all(SAMPLE)
    assert [r.name for r in batch.results] == ["Straw Man"]
    assert not batch.failed and not batch.warnings
    adapter = anthropic_adapter(ONE)
    assert adapter.classify(SAMPLE, []).name == "Straw Man"
    assert adapter._client.messages.create.call_args.kwargs["max_tokens"] == 256


def test_anthropic_stop_reasons():
    assert anthropic_adapter("[]", "max_tokens").classify_all(SAMPLE).warnings
    refused = anthropic_adapter("", "refusal").classify_all(SAMPLE)
    assert "refused" in refused.failed[0].message


def ollama_reply(text, **extra):
    return patch("urllib.request.urlopen", side_effect=lambda req: io.BytesIO(
        json.dumps({"message": {"content": text}, **extra}).encode()))


def test_ollama_batch_and_realtime():
    adapter = OllamaAdapter()
    with ollama_reply(f"```json\n[{ONE}]\n```", done_reason="stop"):
        batch = adapter.classify_all(SAMPLE)
    assert [r.name for r in batch.results] == ["Straw Man"] and not batch.warnings
    with ollama_reply(f"[{ONE},", done_reason="length"):
        assert adapter.classify_all(SAMPLE).warnings
    with ollama_reply(ONE):
        assert adapter.classify(SAMPLE, []).name == "Straw Man"


def test_openai_stub_still_says_not_implemented():
    with pytest.raises(NotImplementedError):
        OpenAIAdapter(api_key="x")
