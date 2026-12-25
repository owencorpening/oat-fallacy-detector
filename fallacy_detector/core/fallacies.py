from dataclasses import dataclass, field


@dataclass
class FallacyDefinition:
    name: str
    description: str
    examples: list[str]


@dataclass
class FallacyResult:
    name: str
    confidence: float
    trigger_phrase: str
    reason: str = ""  # one sentence; "" if the model gave none
    start: float | None = None  # seconds into the recording; None if the source has no times
    link: str | None = None  # opens the video at that time
    speakers: list[str] = field(default_factory=list)  # who says the quote; [] if the transcript doesn't clearly say
    position: int | None = field(default=None, compare=False, repr=False)  # offset in the checked text
    end: int | None = field(default=None, compare=False, repr=False)  # where the quote ends in it

    def __str__(self) -> str:
        """The line scripts match. details() has the rest."""
        return f"[{self.name.upper()} {self.confidence:.2f}] \"{self.trigger_phrase}\""

    def details(self) -> list[str]:
        """The indented lines under the flag in text output."""
        lines = []
        if self.start is not None:
            lines.append(f"  at {clock(self.start)}" + (f"  {self.link}" if self.link else ""))
        if self.speakers:
            lines.append(f"  said by: {self.speakers[0]}" if len(self.speakers) == 1
                         else f"  runs across speakers: {' / '.join(self.speakers)}")
        if self.reason:
            lines.append(f"  why: {self.reason}")
        return lines

    def as_dict(self) -> dict:
        """For JSON output. What isn't known is left out, except speakers, which is then empty."""
        found = {"fallacy": self.name, "confidence": self.confidence, "quote": self.trigger_phrase,
                 "speakers": self.speakers}
        if self.reason:
            found["reason"] = self.reason
        if self.start is not None:
            found["start"] = round(self.start, 3)
        if self.link:
            found["link"] = self.link
        return found


def clock(seconds: float) -> str:
    """75.4 -> "1:15", 3675 -> "1:01:15"."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


FALLACIES: list[FallacyDefinition] = [
    FallacyDefinition(
        name="Straw Man",
        description="Misrepresenting someone's argument to make it easier to attack.",
        examples=[
            "Person A: We should have stricter gun laws. Person B: So you want to ban all guns and leave us defenseless.",
            "She said we should cut the defense budget, so she must want no military at all.",
        ],
    ),
    FallacyDefinition(
        name="Ad Hominem",
        description="Attacking the person making the argument rather than the argument itself.",
        examples=[
            "You can't trust his economic policy — he went bankrupt twice.",
            "Why would we listen to her climate advice? She drives an SUV.",
        ],
    ),
    FallacyDefinition(
        name="False Dichotomy",
        description="Presenting only two options when more exist; framing a choice as either/or.",
        examples=[
            "You're either with us or against us.",
            "If you don't support this bill, you support crime.",
        ],
    ),
    FallacyDefinition(
        name="Slippery Slope",
        description="Claiming one event will inevitably lead to extreme consequences without justification.",
        examples=[
            "If we allow same-sex marriage, next people will want to marry animals.",
            "If we raise the minimum wage, businesses will close, the economy will collapse.",
        ],
    ),
    FallacyDefinition(
        name="Appeal to Authority",
        description="Using an authority figure's opinion as evidence without other support, especially outside their domain.",
        examples=[
            "A Nobel Prize winner says vaccines are dangerous, so they must be.",
            "My doctor says astrology is real, so it must have merit.",
        ],
    ),
    FallacyDefinition(
        name="Hasty Generalization",
        description="Drawing a broad conclusion from a small or unrepresentative sample.",
        examples=[
            "I met two rude people from that city — everyone there is rude.",
            "That politician lied once, so all politicians always lie.",
        ],
    ),
    FallacyDefinition(
        name="Circular Reasoning",
        description="Using the conclusion as a premise; the argument assumes what it's trying to prove.",
        examples=[
            "The Bible is true because it says so in the Bible.",
            "He's a criminal because he does criminal things.",
        ],
    ),
    FallacyDefinition(
        name="Red Herring",
        description="Introducing irrelevant information to distract from the actual issue.",
        examples=[
            "Why worry about pollution when people are dying of cancer?",
            "You say I broke the law, but what about all the good I've done for this community?",
        ],
    ),
    FallacyDefinition(
        name="Appeal to Emotion",
        description="Manipulating emotions to substitute for a logical argument.",
        examples=[
            "Think of the children — how can you vote against this?",
            "Our soldiers died for this country. Are you saying their sacrifice meant nothing?",
        ],
    ),
    FallacyDefinition(
        name="Bandwagon",
        description="Arguing something is true or good because many people believe or do it.",
        examples=[
            "Millions of people use this supplement, so it must work.",
            "Everyone supports this candidate — you should too.",
        ],
    ),
]

FALLACY_MAP: dict[str, FallacyDefinition] = {f.name.upper(): f for f in FALLACIES}
