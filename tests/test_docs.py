"""The docs' examples, options, settings and file names, taken from the docs themselves and tried."""
import importlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fallacy_detector import cli
from fallacy_detector.core.fallacies import FALLACIES
from tests.conftest import FixedLLM, FixedSTT, make_wav, needs_faster_whisper

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"


def read(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def blocks(text: str, language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```$", text, re.S | re.M)


# ---- extending.md: every example is put into a copy of the package and run ----

EXTENDING = read("extending.md")
SAID = "Everyone supports this candidate, so you should too."
FLAG = json.dumps({"fallacy": "Bandwagon", "confidence": 0.9, "trigger_phrase": SAID, "why": "Popular isn't right."})

# Stand-ins for the services' own packages. FAKE says how they behave.
FAKES = {
    "myprovider.py": f'''
import os
from types import SimpleNamespace

class KeyRefused(Exception): pass

class MyProviderClient:
    def __init__(self, api_key):
        assert api_key == "llm-key"
        self.sent = 0
    def complete(self, model, prompt):
        assert model == "my-model-name" and isinstance(prompt, str)
        self.sent += 1
        fake = os.environ.get("FAKE")
        print("asked", file=__import__("sys").stderr)
        if fake == "key": raise KeyRefused("no such key")
        batch = "JSON array" in prompt
        text = {FLAG!r} if {SAID!r} in prompt.split("TRANSCRIPT:")[-1] else ("" if batch else "null")
        if batch: text = "[" + text + "]"
        if fake == "empty": text = ""
        return SimpleNamespace(text=text, refused=fake == "refused", hit_length_limit=fake == "long")
''',
    "mystt.py": f'''
import os
from types import SimpleNamespace

class MySTTClient:
    def __init__(self, api_key):
        assert api_key == "stt-key"
        self.calls = 0
    def transcribe(self, audio, rate):
        self.calls += 1
        assert audio.dtype == "float32" and audio.ndim == 1 and rate == 16000
        print(f"heard {{len(audio) / rate:g}} s", file=__import__("sys").stderr)
        fake = os.environ.get("FAKE")
        error = "too busy" if fake == "stt-first" or (fake == "stt-later" and self.calls > 1) else None
        if fake == "silence":
            return SimpleNamespace(error=None, text="", phrases=[])
        phrases = [SimpleNamespace(start=0.5, text="Hello."), SimpleNamespace(start=2.0, text={SAID!r})]
        if fake == "second" and self.calls == 1: phrases.pop()
        return SimpleNamespace(error=error, text=" ".join(p.text for p in phrases), phrases=phrases)
''',
    "mysource.py": '''
import os
import numpy as np

def MyConnection(rate):
    fake = os.environ.get("FAKE")
    for number in range(10):  # 20 s of sound, then half a second more
        yield np.zeros(2 * rate, np.float32)
        if number == 3 and fake == "breaks": raise ConnectionError("the line went dead")
        if number == 3 and fake == "ctrl-c": raise KeyboardInterrupt
    yield np.zeros(rate // 2, np.float32)
''',
}


def put_together(folder: Path, stt: int) -> None:
    """Follow the guide in a copy of the package. stt: which of the two speech examples to use."""
    shutil.copytree(ROOT / "fallacy_detector", folder / "fallacy_detector", ignore=shutil.ignore_patterns("__pycache__"))
    for name, code in FAKES.items():
        (folder / name).write_text(code, encoding="utf-8")

    sections = re.split(r"^1\. Create ", EXTENDING, flags=re.M)[1:]
    assert len(sections) == 3
    path = folder / "fallacy_detector/cli.py"
    program = path.read_text(encoding="utf-8")
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    for section in sections:
        new_file = re.match(r"`(fallacy_detector/[\w/]+\.py)`", section)[1]
        assert not (folder / new_file).exists()
        files = [code for code in blocks(section, "python") if re.search(r"^class ", code, re.M)]
        (folder / new_file).write_text(files[stt if len(files) > 1 else 0], encoding="utf-8")

        step = section[section.index("2. Register it in `fallacy_detector/cli.py`"):]
        function = re.search(r"inside `(\w+)\(\)`, before the last `else:`", step)[1]
        start = program.index(f"def {function}(")
        last_else = program.rindex("\n    else:", start, program.index("\n\n\n", start)) + 1
        branch = "".join(f"    {line}\n" for line in blocks(step, "python")[0].splitlines())
        program = program[:last_else] + branch + program[last_else:]

        for lines in blocks(step, "yaml"):
            for name, settings in yaml.safe_load(lines).items():
                config[name].update(settings)
        if "choices in `build_parser()`" in step:
            choices = blocks(step, "python")[1].strip()
            program, count = re.subn(r'parser\.add_argument\("--source".*', lambda _: choices, program)
            assert count == 1
    path.write_text(program, encoding="utf-8")
    (folder / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")


@pytest.fixture(scope="module", params=[0, 1], ids=["speech with times", "speech without times"])
def with_each_stt(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp("extended")
    put_together(folder, request.param)
    return folder, request.param == 0


@pytest.fixture(scope="module")
def extended(tmp_path_factory):
    folder = tmp_path_factory.mktemp("extended")
    put_together(folder, 0)
    return folder


def run(folder: Path, *args: str, fake: str = "") -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(folder), "FAKE": fake, "PYTHONIOENCODING": "utf-8",
           "MY_PROVIDER_API_KEY": "llm-key", "MY_STT_API_KEY": "stt-key"}
    code = "import fallacy_detector.cli as c, os; assert c.__file__.startswith(os.getcwd()); c.main()"
    done = subprocess.run([sys.executable, "-c", code, *args], cwd=folder.resolve(), env=env,
                          capture_output=True, encoding="utf-8", timeout=120)
    assert "Traceback" not in done.stderr or fake == "stt-first", done.stderr
    return done


def test_all_three_additions_work_together(with_each_stt):
    folder, _ = with_each_stt
    done = run(folder, "--source", "mysource", "--format", "json", "--html", "r.html", "--force")
    result = json.loads(done.stdout)
    assert done.returncode == 0 and result["complete"], done.stderr
    assert {(f["fallacy"], f["quote"]) for f in result["flags"]} == {("Bandwagon", SAID)}
    page = (folder / "r.html").read_text(encoding="utf-8")
    assert "my-model-name (myprovider)" in page and "mysource" in page


def test_the_pieces_are_as_long_as_the_guide_says(with_each_stt):
    folder, has_times = with_each_stt
    make_wav(str(folder / "a.wav"), 100)
    heard = [float(s) for s in re.findall(r"heard ([\d.]+) s", run(folder, "--source", "file", "--file", "a.wav").stderr)]
    assert heard == ([100] if has_times else [15] * 6 + [10])
    if has_times:
        heard = [float(s) for s in re.findall(r"heard ([\d.]+) s", run(folder, "--source", "mysource").stderr)]
        assert heard == [20.5]  # the last half second too


def test_times_count_from_the_start_of_the_recording(with_each_stt):
    folder, has_times = with_each_stt
    make_wav(str(folder / "b.wav"), 700 if has_times else 20)
    done = run(folder, "--source", "file", "--file", "b.wav", "--format", "json", fake="second")
    first = float(re.search(r"heard ([\d.]+) s", done.stderr)[1])
    [flag] = json.loads(done.stdout)["flags"]
    # The phrase is 2 s into the second piece; without times, only the piece's own start is known.
    assert flag["start"] == pytest.approx(first + (2 if has_times else 0), abs=0.01)


def test_realtime(with_each_stt):
    folder, _ = with_each_stt
    done = run(folder, "--source", "mysource", "--realtime")
    assert done.returncode == 0 and "BANDWAGON" in done.stdout, done.stderr


@pytest.mark.parametrize("fake, says", [
    ("key", "Error: MyProvider refused the API key: no such key"),
    ("refused", "the model refused to answer"),
    ("empty", "the model's reply was empty"),
    ("breaks", "Error: MySource stopped: the line went dead"),
    ("stt-first", "MySTT: too busy"),
])
def test_no_answer_is_never_no_fallacies(extended, fake, says):
    done = run(extended, "--source", "mysource", fake=fake)
    assert done.returncode == 1 and says in done.stderr
    assert "No fallacies found" not in done.stderr and "No speech" not in done.stderr


def test_a_later_piece_that_fails_is_named_and_the_rest_is_checked(tmp_path):
    put_together(tmp_path, 1)
    make_wav(str(tmp_path / "a.wav"), 20)
    done = run(tmp_path, "--source", "file", "--file", "a.wav", fake="stt-later")
    assert done.returncode == 1 and "BANDWAGON" in done.stdout
    assert "not transcribed: 0:15 to 0:20 of the audio: MySTT: too busy" in done.stderr


def test_a_cut_off_reply_keeps_its_flags_with_a_warning(extended):
    done = run(extended, "--source", "mysource", fake="long")
    assert done.returncode == 0 and "BANDWAGON" in done.stdout and "cut off" in done.stderr


def test_silence_is_silence(extended):
    done = run(extended, "--source", "mysource", fake="silence")
    assert done.returncode == 0 and "No speech detected." in done.stderr


def test_ctrl_c_keeps_what_the_source_was_holding(extended):
    done = run(extended, "--source", "mysource", fake="ctrl-c")
    assert "heard 8 s" in done.stderr and "BANDWAGON" in done.stdout


def test_a_setup_error_from_speech_is_one_message(monkeypatch, tmp_path, capsys):
    from fallacy_detector.adapters.llm.base import SetupError

    class Refused(FixedSTT):
        def transcribe(self, audio_chunk):
            raise SetupError("wrong key")

    monkeypatch.chdir(tmp_path)
    make_wav("a.wav", 1)
    monkeypatch.setattr(cli, "build_llm", lambda *a: FixedLLM(None))
    monkeypatch.setattr(cli, "build_stt", lambda *a: Refused(""))
    monkeypatch.setattr(sys, "argv", ["fallacy-detector", "--source", "file", "--file", "a.wav"])
    with pytest.raises(SystemExit) as e:
        cli.main()
    err = capsys.readouterr().err
    assert e.value.code == 1 and "Error: wrong key" in err and "Fatal" not in err


def test_a_new_fallacy_reaches_the_prompt_and_the_parser(tmp_path):
    entry = next(code for code in blocks(EXTENDING, "python") if code.startswith("FallacyDefinition("))
    shutil.copytree(ROOT / "fallacy_detector", tmp_path / "fallacy_detector", ignore=shutil.ignore_patterns("__pycache__"))
    path = tmp_path / "fallacy_detector/core/fallacies.py"
    source = path.read_text(encoding="utf-8")
    end = source.index("\n]\n", source.index("FALLACIES: list"))
    path.write_text(source[:end + 1] + entry.rstrip() + ",\n" + source[end + 1:], encoding="utf-8")
    code = """if True:
        from fallacy_detector.core.classifier import build_batch_prompt, parse_response
        assert "One sentence describing the pattern." in build_batch_prompt("Hello there.")
        reply = '{"fallacy": "My Fallacy", "confidence": 1, "trigger_phrase": "Hello there."}'
        assert parse_response(reply, "Hello there.").name == "My Fallacy"
    """
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(tmp_path)}, check=True)


# ---- config.md: every setting and default matches the code ----

CONFIG = read("config.md")


def rows(text: str) -> list[list[str]]:
    return [[cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            for line in text.splitlines() if line.startswith("|") and not re.match(r"\|[\s|:-]+$", line)]


def table(heading: str) -> list[list[str]]:
    """The first table under a heading, without its header row."""
    under = CONFIG[CONFIG.index(f"\n{heading}"):]
    return rows(re.search(r"(?:^\|.*\n)+", under, re.M)[0])[1:]


def value(cell: str):
    return yaml.safe_load(re.search(r"`(.*?)`", cell)[1]) if "`" in cell else None


class Settings(dict):
    """An empty section that notes which keys were looked up."""

    def __init__(self):
        super().__init__()
        self.asked = set()

    def get(self, key, default=None):
        self.asked.add(key)
        return default


@pytest.mark.parametrize("section, build, adapters", [
    pytest.param("stt", cli.build_stt, {
        "groq": "adapters.stt.groq_whisper.GroqWhisperAdapter",
        "openai-whisper": "adapters.stt.openai_whisper.OpenAIWhisperAdapter",
        "whisper-local": "adapters.stt.whisper_local.WhisperLocalAdapter"}, marks=needs_faster_whisper),
    ("llm", cli.build_llm, {
        "anthropic": "adapters.llm.anthropic_adapter.AnthropicAdapter",
        "ollama": "adapters.llm.ollama_adapter.OllamaAdapter",
        "openai": "adapters.llm.openai_adapter.OpenAIAdapter"}),
])
def test_provider_settings(monkeypatch, section, build, adapters):
    documented: dict = {}
    for provider, key, default, _ in table(f"## `{section}`"):
        current = value(provider) or current  # noqa: F821  a row without a provider belongs to the one above
        documented.setdefault(current, {})[value(key)] = value(default)
    assert set(documented) == set(adapters)

    branches = set(re.findall(r'provider == "([\w-]+)"', (ROOT / "fallacy_detector/cli.py").read_text(encoding="utf-8")))
    assert {p for p in branches if f"`{p}`" not in CONFIG} == set(), "a provider the page doesn't name"

    for variable in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(variable, "${" + variable + "}")
    for provider, adapter in adapters.items():
        given: dict = {}
        module, name = f"fallacy_detector.{adapter}".rsplit(".", 1)
        monkeypatch.setattr(importlib.import_module(module), name, lambda **kwargs: given.update(kwargs))
        settings = Settings()
        build(provider, settings)
        assert settings.asked == set(documented[provider]), provider
        assert {k: v for k, v in given.items() if k in settings.asked} == documented[provider], provider


def test_what_is_used_without_a_default(monkeypatch):
    assert "`whisper-local` and `ollama`, the two that need no key" in CONFIG
    asked = []
    monkeypatch.setattr(cli, "load_config", lambda path: {})
    monkeypatch.setattr(cli, "build_llm", lambda provider, cfg: asked.append(provider))
    monkeypatch.setattr(cli, "build_stt", lambda provider, *a: asked.append(provider) or sys.exit(0))
    monkeypatch.setattr(sys, "argv", ["fallacy-detector"])
    with pytest.raises(SystemExit):
        cli.main()
    assert asked == ["ollama", "whisper-local"]


def test_pipeline_settings():
    source = (ROOT / "fallacy_detector/cli.py").read_text(encoding="utf-8")
    used = {k: yaml.safe_load(v) for k, v in re.findall(r'pipeline_cfg\.get\("(\w+)", (\d+)\)', source)}
    packaged = cli.load_config(None)["pipeline"]
    documented = {value(key): value(default) for key, default, _ in table("## `pipeline`")}
    assert set(used) == set(documented)
    assert documented == {k: v for k, v in packaged.items() if k != "phone"}
    assert {k: v for k, v in used.items() if v != documented[k]} == {"chunk_seconds": 5}
    assert "(`5` if left out of your own file)" in CONFIG

    phone = dict(re.findall(r'phone_cfg\.get\("(\w+)", "?([\w.]+)"?\)', source))
    shown = next(yaml.safe_load(b) for b in blocks(CONFIG, "yaml") if "phone:" in b)["pipeline"]["phone"]
    assert {k: str(v) for k, v in shown.items()} == phone
    assert shown == packaged["phone"]


def test_the_yaml_shown_is_the_packaged_default():
    packaged = cli.load_config(None)
    assert packaged == yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    shown = [yaml.safe_load(b) for b in blocks(CONFIG, "yaml")]
    assert all(set(s) <= {"stt", "llm", "pipeline"} for s in shown)
    assert {"stt": packaged["stt"]} in shown and {"llm": packaged["llm"]} in shown


# ---- The options and commands ----

def test_the_options_table_is_what_the_program_takes():
    actions = {a.option_strings[-1]: a for a in cli.build_parser()._actions if a.dest != "help"}
    documented = {value(option): (default, text) for option, default, text in table("## Command-line options")}
    assert set(documented) == set(actions)
    for option, action in actions.items():
        default, text = documented[option]
        if action.choices:
            assert re.findall(r"`(\w+)`", text)[:len(action.choices)] == action.choices, option
            assert value(default) == action.default
        elif action.nargs == 0:
            assert default == "off" and action.default is False, option
        else:
            assert default == {"--llm": "from the config", "--stt": "from the config",
                               "--config": "`./config.yaml`, else the packaged one"}.get(option, ""), option


PAGES = [ROOT / "README.md", *sorted(DOCS.glob("*.md"))]


def commands(text: str) -> list[list[str]]:
    lines = [line for block in blocks(text, "(?:bash|sh)") for line in block.splitlines()]
    found = [re.search(r"(?:^|\| |^\s+)fallacy-detector( .*)?$", line) for line in lines]
    return [list(_words(m[1] or "")) for m in found if m]


def _words(rest: str):
    lexer = shlex.shlex(rest, posix=True, punctuation_chars=True)  # stops at a pipe, > or a comment
    lexer.whitespace_split = True
    for word in lexer:
        if set(word) <= set("|&;<>()"):
            return
        yield word


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_command_shown_has_options_the_program_takes(page):
    for args in commands(page.read_text(encoding="utf-8")):
        if "--help" not in args:
            cli.build_parser().parse_args(args)  # exits if it doesn't know one


def test_the_getting_started_commands_run(monkeypatch, tmp_path, capsys):
    page = read("getting-started.md")
    shown = commands(page)
    assert len(shown) >= 6
    said = re.search(r'^> "(.*)"$', page, re.M)[1]
    output = next(b for language, b in re.findall(r"^```(\w*)\n(.*?)^```$", page, re.S | re.M) if not language and b.startswith("["))
    name, confidence = re.match(r"\[([A-Z ]+) ([\d.]+)\]", output).groups()
    assert name in {f.name.upper() for f in FALLACIES}
    why = re.search(r"why: (.*)", output)[1]

    monkeypatch.chdir(tmp_path)
    Path("path/to").mkdir(parents=True)
    make_wav("path/to/audio.mp3", 1)
    Path("debate.txt").write_text(said, encoding="utf-8")

    from fallacy_detector.adapters.llm.base import LLMAdapter, Reply
    from fallacy_detector.core.classifier import parse_response
    from fallacy_detector.core.transcript import parse_transcript
    from fallacy_detector.transport import youtube
    from fallacy_detector.transport.file import FileAudioSource
    answer = json.dumps({"fallacy": name, "confidence": float(confidence), "trigger_phrase": said, "why": why})

    class Model(LLMAdapter):
        def ask(self, prompt):
            return Reply(f"[{answer}]")

        def classify(self, transcript, context):
            return parse_response(answer, transcript)

    real_source = cli.build_source

    def source(args, cfg):  # a recording in place of the microphone
        return FileAudioSource("path/to/audio.mp3") if args.source == "mic" else real_source(args, cfg)

    monkeypatch.setattr(cli, "build_llm", lambda *a: Model())
    monkeypatch.setattr(cli, "build_stt", lambda *a: FixedSTT(said))
    monkeypatch.setattr(cli, "build_source", source)
    monkeypatch.setattr(youtube, "fetch_captions", lambda url, log: ("manual", parse_transcript(said.encode())))
    printed = {}
    for args in shown:
        monkeypatch.setattr(sys, "argv", ["fallacy-detector", *args])
        try:
            cli.main()
        except SystemExit as e:
            assert not e.code, args
        printed[" ".join(args)] = capsys.readouterr().out
    assert "--source" in printed.pop("--help")
    assert all(out.strip().startswith(f"[{name} {confidence}]") for out in printed.values())
    assert output in {printed["--source text --file debate.txt"]}


# ---- File and class names ----

def test_the_architecture_page_names_only_what_exists():
    page = read("architecture.md")
    names = set(re.findall(r"`([\w./-]+(?:\.(?:py|js|md|yaml|html)|/))`", page)) | set(re.findall(r"\]\(([\w./-]+)[#)]", page))
    assert len(names) > 15
    package = ROOT / "fallacy_detector"
    places = [ROOT, DOCS, package, package / "core", package / "transport"]
    assert [n for n in sorted(names) if not any((p / n).exists() for p in places)] == []

    source = "\n".join(p.read_text(encoding="utf-8") for p in package.rglob("*.py"))
    classes = set(re.findall(r"\b([A-Z]\w+(?:Adapter|Source|Result|Definition)|Pipeline|Reply)\b", page))
    assert {c for c in classes if f"class {c}" not in source} == set()
    shipped = set(re.findall(r"^class (\w+(?:Adapter|Source))\((?:STTAdapter|LLMAdapter|AudioSource)\)", source, re.M))
    assert shipped - classes == set(), "shipped, but not on the page"
