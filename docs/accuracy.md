# How accurate is it?

A test you can repeat with any model. It counts what the detector finds, and also what it
wrongly flags: a detector that flags everything finds every fallacy.

**So far only two small local models have been tested, llama3.2 with 3B and with 1B, and neither is
good enough to trust.** The 1B one is worse: it named 2 of 22. For the 3B one: on our own short passages it named the fallacy in 20 of 30, and also flagged 20 of 30
passages that have nothing wrong with them. On MAFALDA, which others wrote and labelled, it named 4
of 14 and flagged 7 of 13 sound ones. The default model, Claude Haiku 4.5, hasn't been tested yet
([#30](https://github.com/owencorpening/oat-fallacy-detector/issues/30)), so these numbers say
nothing about it.

## Run it

From a clone (the test isn't in the installed package):

```bash
.venv/bin/python -m accuracy --llm ollama --model llama3.2    # our 60 passages, on a local model
.venv/bin/python -m accuracy --llm anthropic                  # the same on the default Claude model: costs money
.venv/bin/python -m accuracy --set mafalda --sample 30        # 30 of MAFALDA's, always the same ones
.venv/bin/python -m accuracy --score accuracy/results/own-ollama-llama3.2-latest.jsonl   # score saved answers again
```

`--llm` takes any profile in your config. Each passage goes through the same code as
`--source text`. Answers are saved as they arrive, so a run you stop goes on where it was. It
never runs in CI.

## How it's counted

- **Found:** at least one flag has a right name. Other flags on the same passage count as wrong names.
- **Wrongly flagged:** any flag on a sound passage.
- **Not scored:** a failed request or an unreadable reply. These are never counted as "no fallacy".
- **Dropped:** the tool throws away a flag whose quote isn't in the passage, so you never see it.
- **Confidence:** the flags in each band that were right, on all passages.

## llama3.2 on our own passages

llama3.2:latest (3.2B, Q4_K_M) on Ollama, 2026-12-24, fallacy-detector 0.1.5 plus the unreleased
changes. All 60 passages, about 24 s each on a laptop processor.
[Every answer](../accuracy/results/own-ollama-llama3.2-latest.jsonl) is in the repo.

| Measure | Result |
| ------- | ------ |
| Fallacies found, with a right name | 20 of 30 (67%) |
| Flagged, but only with wrong names | 9 of 30 (30%) |
| Missed: nothing flagged | 1 of 30 (3%) |
| Sound passages wrongly flagged | 20 of 30 (67%) |
| … written to look suspicious | 14 of 20 (70%) |
| … plain | 6 of 10 (60%) |
| Wrong names, of all flags on flawed passages | 26 of 46 (57%) |
| Not scored: the request failed | 0 of 60 (0%) |
| Not scored: the reply was unreadable | 0 of 60 (0%) |
| Replies with a flag dropped, because its quote isn't in the passage | 32 of 60 (53%) |
| … leaving no flag at all | 11 of 60 (18%) |
| Replies cut off | 10 of 60 (17%) |

| Confidence | Flags that were right |
| ---------- | --------------------- |
| 0.90 to 1.00 | 15 of 51 (29%) |
| 0.80 to 0.89 | 5 of 15 (33%) |
| 0.70 to 0.79 | none to count |
| 0.50 to 0.69 | 0 of 6 (0%) |
| below 0.50 | 0 of 1 (0%) |

| Fallacy | Found | Wrong flags on sound passages |
| ------- | ----- | ----------------------------- |
| Straw Man | 3 of 3 (100%) | 4 |
| Ad Hominem | 3 of 3 (100%) | 3 |
| False Dichotomy | 3 of 3 (100%) | 6 |
| Slippery Slope | 3 of 3 (100%) | 3 |
| Appeal to Authority | 1 of 3 (33%) | 0 |
| Hasty Generalization | 1 of 3 (33%) | 1 |
| Circular Reasoning | 1 of 3 (33%) | 6 |
| Red Herring | 3 of 3 (100%) | 3 |
| Appeal to Emotion | 1 of 4 (25%) | 1 |
| Bandwagon | 1 of 3 (33%) | 0 |

- **Its confidence means little.** Flags at 0.90 or more were right 15 times in 51.
- **It copies the prompt.** In 23 of 60 replies it "found" one of the prompt's own examples, such as
  "You're either with us or against us". The tool drops those.

## llama3.2 1B on our own passages

llama3.2:1b on Ollama, 2026-12-25, fallacy-detector 0.1.5 plus the unreleased changes. All 60
passages, about 21 s each on a laptop processor. 13 replies couldn't be read, so 47 are scored.
[Every answer](../accuracy/results/own-ollama-llama3.2-1b.jsonl) is in the repo.

| Measure | Result |
| ------- | ------ |
| Fallacies found, with a right name | 2 of 22 (9%) |
| Flagged, but only with wrong names | 11 of 22 (50%) |
| Missed: nothing flagged | 9 of 22 (41%) |
| Sound passages wrongly flagged | 7 of 25 (28%) |
| … written to look suspicious | 5 of 17 (29%) |
| … plain | 2 of 8 (25%) |
| Wrong names, of all flags on flawed passages | 12 of 14 (86%) |
| Not scored: the request failed | 0 of 60 (0%) |
| Not scored: the reply was unreadable | 13 of 60 (22%) |
| Replies with a flag dropped, because its quote isn't in the passage | 46 of 47 (98%) |
| … leaving no flag at all | 27 of 47 (57%) |
| Replies cut off | 46 of 47 (98%) |

| Confidence | Flags that were right |
| ---------- | --------------------- |
| 0.90 to 1.00 | 1 of 4 (25%) |
| 0.80 to 0.89 | 1 of 10 (10%) |
| 0.70 to 0.79 | 0 of 3 (0%) |
| 0.50 to 0.69 | 0 of 3 (0%) |
| below 0.50 | 0 of 1 (0%) |

| Fallacy | Found | Wrong flags on sound passages |
| ------- | ----- | ----------------------------- |
| Straw Man | 2 of 2 (100%) | 7 |
| Ad Hominem | 0 of 3 (0%) | 0 |
| False Dichotomy | 0 of 2 (0%) | 0 |
| Slippery Slope | 0 of 3 (0%) | 0 |
| Appeal to Authority | 0 of 3 (0%) | 0 |
| Hasty Generalization | 0 of 2 (0%) | 0 |
| Circular Reasoning | 0 of 1 (0%) | 0 |
| Red Herring | 0 of 2 (0%) | 0 |
| Appeal to Emotion | 0 of 2 (0%) | 0 |
| Bandwagon | 0 of 3 (0%) | 0 |

- **It says Straw Man to almost anything** (20 of its 21 flags), which is why it finds both of the straw men.
- **Nearly every reply was cut off** (46 of 47), and 46 had a flag whose quote isn't in the passage.

## llama3.2 on MAFALDA

The 3B model, same version, 2026-12-25, on 30 of the 158 MAFALDA passages that can be scored: 15
with a fallacy and 15 sound. Three replies couldn't be read, so 27 are scored.

| Measure | Result |
| ------- | ------ |
| Fallacies found, with a right name | 4 of 14 (29%) |
| Flagged, but only with wrong names | 6 of 14 (43%) |
| Missed: nothing flagged | 4 of 14 (29%) |
| Sound passages wrongly flagged | 7 of 13 (54%) |
| Wrong names, of all flags on flawed passages | 12 of 17 (71%) |
| Not scored: the request failed | 0 of 30 (0%) |
| Not scored: the reply was unreadable | 3 of 30 (10%) |
| Replies with a flag dropped, because its quote isn't in the passage | 23 of 27 (85%) |
| … leaving no flag at all | 10 of 27 (37%) |
| Replies cut off | 11 of 27 (41%) |

| Confidence | Flags that were right |
| ---------- | --------------------- |
| 0.90 to 1.00 | 3 of 9 (33%) |
| 0.80 to 0.89 | 1 of 13 (8%) |
| 0.70 to 0.79 | 1 of 3 (33%) |
| 0.50 to 0.69 | 0 of 3 (0%) |
| below 0.50 | none to count |

| Fallacy | Found | Wrong flags on sound passages |
| ------- | ----- | ----------------------------- |
| Straw Man | 1 of 2 (50%) | 2 |
| Ad Hominem | 1 of 3 (33%) | 1 |
| False Dichotomy | none to count | 0 |
| Slippery Slope | 1 of 3 (33%) | 2 |
| Appeal to Authority | 0 of 1 (0%) | 1 |
| Hasty Generalization | 1 of 3 (33%) | 0 |
| Circular Reasoning | none to count | 1 |
| Red Herring | 0 of 1 (0%) | 3 |
| Appeal to Emotion | 1 of 2 (50%) | 0 |
| Bandwagon | 0 of 1 (0%) | 1 |

## The passages

**Ours** ([accuracy/passages.jsonl](../accuracy/passages.jsonl)): 30 with a fallacy, three for each
of the ten, and 30 sound, of which 20 were written to look suspicious. **They aren't independent.**
Claude wrote them for this project, knowing the prompt and the ten definitions, and they are short
and clear. Real speech is harder. They were written before any model saw them, and neither they nor
the prompt were changed afterwards.

**MAFALDA** ([paper](https://aclanthology.org/2024.naacl-long.270/),
[data](https://github.com/ChadiHelwe/MAFALDA)): 200 texts labelled by its authors, not by us.

- **Licence:** checked 2026-12-25. The data's repository states none. The paper is CC BY-SA 4.0 on
  [arXiv](https://arxiv.org/abs/2311.09761) and CC BY 4.0 in the ACL Anthology, but neither says it
  covers the data. So the texts aren't in this repo: the test downloads them from a fixed commit,
  and its saved answers, which quote them, are git-ignored.
- **Left out:** 42 of the 200, where every label is outside our ten or "no fallacy" is also accepted.

| MAFALDA's label | Ours |
| --------------- | ---- |
| ad hominem, tu quoque | Ad Hominem |
| ad populum | Bandwagon |
| appeal to (false) authority | Appeal to Authority |
| appeal to anger, fear, pity, positive emotion | Appeal to Emotion |
| appeal to worse problems | Red Herring |
| circular reasoning | Circular Reasoning |
| false dilemma | False Dichotomy |
| hasty generalization | Hasty Generalization |
| slippery slope | Slippery Slope |
| straw man | Straw Man |

No match in ours: appeal to nature, appeal to ridicule, appeal to tradition, causal
oversimplification, equivocation, fallacy of division, false analogy, false causality, guilt by
association. A passage can also carry one of these; naming it with one of our ten counts as wrong.

## Limits

- Two small models, one run each, and only 27 scored passages from MAFALDA. Another run can answer differently.
- Three passages per fallacy is too few to compare fallacies with each other.
- Passages are a few sentences long. Long transcripts, speech recognition errors and several
  speakers aren't tested.
