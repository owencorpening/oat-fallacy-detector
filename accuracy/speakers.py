"""python -m accuracy.speakers RECORDING TRANSCRIPT: how often does a voice model name the right person?

Tells the voices in a recording apart with sherpa-onnx, gives each phrase to the voice that talks
most in it, and compares that with a transcript (.vtt or .srt) that names its speakers. A flag
quotes part of a phrase, so the share of phrases that are right is the share of flags that would be.

By hand only, and not part of the installed package: see docs/evaluations/speaker-labels.md.
"""
import argparse
import html
import json
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from fallacy_detector.core.speakers import read_label

RATE = 16000
LONG = 5  # words. Nobody commits a fallacy in "Yeah, okay."
TOGETHER = 0.3  # seconds of someone else's talk in a phrase that count as talking over each other
SHARED = 0.2  # of the talk in a phrase: with this much by a second person, it isn't one person's
BOTH = 0.5  # of a word: with two voices talking this long each, it is nobody's

_CLOCK = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
_TIMING = re.compile(rf"\s*{_CLOCK}\s*-->\s*{_CLOCK}")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>")


@dataclass(frozen=True)
class Phrase:
    start: float
    end: float
    text: str
    name: str | None = None

    @property
    def long(self) -> bool:
        return len(self.text.split()) >= LONG


@dataclass(frozen=True)
class Turn:
    """A stretch in which one voice talks. Turns of two voices may overlap."""
    start: float
    end: float
    voice: int


def read_phrases(text: str) -> list[Phrase]:
    """The cues of a .vtt or .srt. Each must name its own speaker, as <v Ann> or "ANN:"."""
    phrases = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        at = next((i for i, line in enumerate(lines) if _TIMING.match(line)), None)
        if at is None:
            continue
        clock = _TIMING.match(lines[at]).groups()
        start, end = (int(h or 0) * 3600 + int(m) * 60 + int(s) + int(f.ljust(3, "0")) / 1000 for h, m, s, f in (clock[:4], clock[4:]))
        said = " ".join(lines[at + 1:])
        if tag := _VOICE.search(said):
            name, said = html.unescape(tag[1]).strip(), said[tag.end():]
        else:
            label = read_label(said, 0, len(said))
            name, said = (label.name, said[label.speech:]) if label else (None, said)
        said = html.unescape(re.sub(r"<[^>]*>", "", said)).strip()
        if said:
            phrases.append(Phrase(start, end, said, name))
    return phrases


def talk(spans, start: float, end: float) -> Counter:
    """Seconds each one talks between start and end. spans: (start, end, who)."""
    seconds = Counter()
    for a, b, who in spans:
        if min(b, end) > max(a, start):
            seconds[who] += min(b, end) - max(a, start)
    return seconds


def give_truth(phrases: list[Phrase], named: list[Phrase]) -> tuple[list[Phrase], list[Phrase], int]:
    """Phrases timed by Whisper, with the person who talks most in each according to the transcript.

    Also those left out because two people talk in them, and how many have nobody.
    """
    spans = [(p.start, p.end, p.name) for p in named]
    known, shared, empty = [], [], 0
    for phrase in phrases:
        most = talk(spans, phrase.start, phrase.end).most_common(2)
        if not most:
            empty += 1
        elif len(most) > 1 and most[1][1] >= SHARED * (most[0][1] + most[1][1]):
            shared.append(phrase)
        else:
            known.append(Phrase(phrase.start, phrase.end, phrase.text, most[0][0]))
    return known, shared, empty


def best_names(heard: list[tuple[str, int | None]]) -> dict[int, str]:
    """Which voice is who: the one-to-one match that gets the most phrases right.

    heard: (who really said it, the voice it was given to). A person would do this by listening,
    so this is the best they could do. A voice left over is nobody's.
    """
    right = Counter((voice, name) for name, voice in heard if voice is not None)
    names = sorted({name for name, _ in heard})
    best: dict[int, tuple[int, dict[int, str]]] = {0: (0, {})}  # names used, as bits -> (phrases right, match)
    for voice in sorted({voice for voice, _ in right}):
        for used, (count, match) in list(best.items()):
            for bit, name in enumerate(names):
                if not used >> bit & 1 and right[voice, name]:
                    total = count + right[voice, name]
                    if total > best.get(used | 1 << bit, (-1,))[0]:
                        best[used | 1 << bit] = (total, {**match, voice: name})
    return max(best.values(), key=lambda b: b[0])[1]


def score(phrases: list[Phrase], turns: list[Turn], named: list[Phrase]) -> dict:
    """Phrases right, wrong and given to nobody: the long ones, and of those the ones talked over.

    guess: how many are right if every phrase goes to whoever says the most.
    """
    spans = [(t.start, t.end, t.voice) for t in turns]
    people = [(p.start, p.end, p.name) for p in named]
    voices = []
    for phrase in phrases:
        most = talk(spans, phrase.start, phrase.end).most_common(1)
        voices.append(most[0][0] if most else None)
    match = best_names([(p.name, v) for p, v in zip(phrases, voices) if p.long])

    result = {}
    groups = {"all": lambda p: True, "long": lambda p: p.long, "alone": lambda p: p.long and not _over(p, people),
              "over": lambda p: p.long and _over(p, people)}
    for group, belongs in groups.items():
        chosen = [(p.name, v) for p, v in zip(phrases, voices) if belongs(p)]
        right = sum(v is not None and match.get(v) == name for name, v in chosen)
        nobody = sum(v is None for _, v in chosen)
        result[group] = {"phrases": len(chosen), "right": right, "nobody": nobody, "wrong": len(chosen) - right - nobody,
                         "guess": max(Counter(name for name, _ in chosen).values(), default=0)}
    return {"voices": len({t.voice for t in turns}), "people": len({p.name for p in named}), **result}


def name_whole(phrases: list[Phrase], turns: list[Turn]) -> list[tuple[Phrase, int | None]]:
    """Each phrase with the voice that talks most in it: what a tool does that doesn't cut."""
    spans = [(t.start, t.end, t.voice) for t in turns]
    most = [talk(spans, p.start, p.end).most_common(1) for p in phrases]
    return [(p, m[0][0] if m else None) for p, m in zip(phrases, most)]


def cut(phrases: list[list[Phrase]], turns: list[Turn]) -> list[tuple[Phrase, int | None]]:
    """Each phrase, given as its words, cut where the voice changes: the pieces and the voice of each.

    A word with two voices at once is nobody's (None). One with no voice goes with the word before it,
    or at the start of a phrase the one after.
    """
    spans = [(t.start, t.end, t.voice) for t in turns]
    pieces = []
    for words in phrases:
        voices: list[int | None | str] = []
        for word in words:
            most = talk(spans, word.start, word.end).most_common(2)
            if not most:
                voices.append(voices[-1] if voices else "silent")
            elif len(most) > 1 and most[1][1] >= BOTH * (word.end - word.start):
                voices.append(None)
            else:
                voices.append(most[0][0])
        first = next((v for v in voices if v != "silent"), None)
        voices = [first if v == "silent" else v for v in voices]
        for voice, run in groupby(zip(words, voices), key=lambda pair: pair[1]):
            said = [word for word, _ in run]
            pieces.append((Phrase(said[0].start, said[-1].end, " ".join(w.text for w in said)), voice))
    return pieces


def naming(pieces: list[tuple[Phrase, int | None]], named: list[Phrase]) -> dict:
    """What a listener would see of the long pieces: how many get a name, and how many of those names are right.

    shared: two people talk in it, so no single name is right. words: in the pieces that get a name.
    """
    long = [(p, v) for p, v in pieces if p.long and v is not None]
    heard, shared, empty = [], 0, 0
    for phrase, voice in long:
        known, two, none = give_truth([phrase], named)
        shared, empty = shared + len(two), empty + none
        heard += [(p.name, voice) for p in known]
    match = best_names(heard)
    return {"named": len(long), "shared": shared, "empty": empty, "single": len(heard), "right": sum(match.get(v) == name for name, v in heard),
            "words": sum(len(p.text.split()) for p, _ in long)}


def _over(phrase: Phrase, people: list[tuple[float, float, str]]) -> bool:
    return sum(s for name, s in talk(people, phrase.start, phrase.end).items() if name != phrase.name) >= TOGETHER


# ---- Everything below needs sherpa-onnx, and is not tested in CI ----

def find_turns(audio, segmentation: Path, voices: Path, number: int | None, threshold: float, threads: int) -> list[Turn]:
    import sherpa_onnx as sherpa

    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(segmentation)), num_threads=threads),
        embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=str(voices), num_threads=threads),
        clustering=sherpa.FastClusteringConfig(num_clusters=number or -1, threshold=threshold),
    )
    if not config.validate():
        sys.exit("sherpa-onnx can't use these models; it says why above")
    found = sherpa.OfflineSpeakerDiarization(config).process(audio).sort_by_start_time()
    return [Turn(t.start, t.end, t.speaker) for t in found]


def whisper_phrases(audio, size: str, threads: int) -> list[Phrase]:
    """The phrases this tool itself would get, from local Whisper with the same settings."""
    return [Phrase(s.start, s.end, s.text.strip()) for s in _whisper(audio, size, threads)]


def whisper_words(audio, size: str, threads: int) -> list[list[Phrase]]:
    """The same with a time for each word, each phrase as its words. The phrases differ a little from those without."""
    return [[Phrase(w.start, w.end, w.word.strip()) for w in s.words] for s in _whisper(audio, size, threads, word_timestamps=True) if s.words]


def _whisper(audio, size: str, threads: int, **options):
    from faster_whisper import WhisperModel

    return list(WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=threads).transcribe(audio, vad_filter=True, **options)[0])


def timed(work, *args):
    """What it returns, and the seconds and processor seconds it took."""
    wall, cpu = time.perf_counter(), time.process_time()
    result = work(*args)
    return result, round(time.perf_counter() - wall, 1), round(time.process_time() - cpu, 1)


def share(group: dict) -> str:
    if not group["phrases"]:
        return "none"
    return f"{group['right']} of {group['phrases']} right ({group['right'] / group['phrases']:.0%}), {group['wrong']} wrong, {group['nobody']} nobody's"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m accuracy.speakers", description=__doc__.split("\n\n")[0])
    parser.add_argument("recording", type=Path)
    parser.add_argument("transcript", type=Path, help=".vtt or .srt that names the speaker of each caption")
    parser.add_argument("--segmentation", type=Path, required=True, help="the pyannote segmentation model.onnx")
    parser.add_argument("--voices", type=Path, required=True, help="a speaker recognition model, .onnx")
    parser.add_argument("--speakers", type=int, help="the number to give (default: the number of names in the transcript)")
    parser.add_argument("--threshold", type=float, nargs="*", default=[0.5], help="for when the number isn't given: one or more to try (default 0.5, sherpa-onnx's own), or none to skip that")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--whisper", metavar="SIZE", help="also score the phrases local Whisper makes, as this tool would")
    parser.add_argument("--cut", action="store_true", help="with --whisper: also cut its phrases where the voice changes, and compare")
    parser.add_argument("--json", type=Path, help="add the numbers to this file, one line for each run")
    args = parser.parse_args()
    if args.cut and not args.whisper:
        parser.error("--cut needs --whisper")

    import numpy as np

    from fallacy_detector.transport.file import FileAudioSource

    named = read_phrases(args.transcript.read_text(encoding="utf-8"))
    if not named or any(p.name is None for p in named):
        sys.exit(f"{args.transcript}: every caption must have a time and name its speaker")
    audio = np.concatenate(list(FileAudioSource(str(args.recording), sample_rate=RATE).chunks()))
    minutes = len(audio) / RATE / 60
    number = args.speakers or len({p.name for p in named})
    sets = {"transcript": (named, [], 0)}
    ideal = score(named, [Turn(p.start, p.end, i) for i, name in enumerate(sorted({p.name for p in named})) for p in named if p.name == name], named)
    print(f"{args.recording.name}: {minutes:.1f} minutes, {len({p.name for p in named})} people, {len(named)} phrases; {args.voices.stem}")
    print(f"The best this could do, with every voice told apart: {share(ideal['long'])}")

    runs = []
    for given, threshold in [(number, 0.5), *((None, t) for t in args.threshold)]:
        wall, cpu = time.perf_counter(), time.process_time()
        turns = find_turns(audio, args.segmentation, args.voices, given, threshold, args.threads)
        runs.append((given, threshold, turns, time.perf_counter() - wall, time.process_time() - cpu))
    memory = _peak_mb()  # before Whisper, which has its own
    if args.whisper:
        whole, *whole_time = timed(whisper_phrases, audio, args.whisper, args.threads)
        sets[f"whisper {args.whisper}"] = give_truth(whole, named)
    if args.cut:
        words, *words_time = timed(whisper_words, audio, args.whisper, args.threads)
        print(f"Whisper {args.whisper}: {whole_time[0]:.0f} s, {whole_time[1]:.0f} s of processor time; with word times {words_time[0]:.0f} s, {words_time[1]:.0f} s."
              + (f" At most {_peak_mb()} MB with everything loaded" if memory else ""))

    for given, threshold, turns, wall, cpu in runs:
        print(f"\nNumber of speakers {f'given: {given}' if given else f'not given, threshold {threshold}'}. {wall:.0f} s, {cpu:.0f} s of processor time, "
              f"{cpu / 60 / minutes:.2f} of the length" + (f"; at most {memory} MB over all runs" if memory else ""))
        for source, (phrases, shared, empty) in sets.items():
            result = score(phrases, turns, named)
            print(f"  {source} phrases: {result['voices']} voices found for {result['people']} people")
            print(f"    {LONG} words or more: {share(result['long'])}. Always the one who talks most: {result['long']['guess']}")
            print(f"      one person talking: {share(result['alone'])}")
            print(f"      talking over each other: {share(result['over'])}")
            print(f"    all: {share(result['all'])}")
            if shared or empty:
                print(f"    left out: {len(shared)} with two people in them ({sum(p.long for p in shared)} of {LONG} words or more), {empty} with nobody")
            if args.json:
                row = {"recording": args.recording.name, "minutes": round(minutes, 1), "model": args.voices.stem, "threshold": None if given else threshold,
                       "given": given, "phrases_from": source, "shared": len(shared), "shared_long": sum(p.long for p in shared), "empty": empty, **result,
                       "wall_s": round(wall, 1), "cpu_s": round(cpu, 1), "threads": args.threads, "peak_mb": memory}
                with open(args.json, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
        if args.cut:
            joined = [Phrase(w[0].start, w[-1].end, " ".join(x.text for x in w)) for w in words]
            pieces, *cut_time = timed(cut, words, turns)
            ways = {"old: whole phrases": name_whole(whole, turns), "whole, with word times": name_whole(joined, turns), "new: cut": pieces}
            total = {way: sum(len(p.text.split()) for p in (whole if way.startswith("old") else joined) if p.long) for way in ways}
            print(f"  phrases of {LONG} words or more that get a name ({cut_time[1]:.1f} s of processor time to cut)")
            for way, chosen in ways.items():
                n = naming(chosen, named)
                print(f"    {way}: {n['named']}. Two people {n['shared']} ({n['shared'] / max(n['named'], 1):.0%}). One person {n['single']}, right {n['right']} "
                      f"({n['right'] / max(n['single'], 1):.0%}). Words with a name {n['words'] / max(total[way], 1):.0%} of {total[way]}")
                if args.json:
                    row = {"recording": args.recording.name, "model": args.voices.stem, "given": given, "threshold": None if given else threshold, "way": way, **n,
                           "all_words": total[way], "voices_cpu_s": round(cpu, 1), "whisper_cpu_s": whole_time[1], "whisper_words_cpu_s": words_time[1],
                           "cut_cpu_s": cut_time[1], "voices_peak_mb": memory, "peak_mb": _peak_mb()}
                    with open(args.json, "a", encoding="utf-8") as f:
                        f.write(json.dumps(row) + "\n")


def _peak_mb() -> int | None:
    try:
        import resource
    except ModuleNotFoundError:  # Windows
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024))


if __name__ == "__main__":
    main()
