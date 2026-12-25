"""Made-up transcripts, by what they are. Used to check that naming speakers never changes the text."""
UNNAMED = {
    "plain": b"We should cut the budget.\r\nNote: this is only a draft.\n\nMeet at 10:30: be there. Look: a bird.\n",
    "article": b"# Plan\n\n**The Fix:** pay more.\n\n**The Cost:** a lot.\n\nWords go here.\n\n**The Fix:** pay less.\n\n**The Cost:** little.\n",
    "srt": b"1\n00:00:01,000 --> 00:00:03,500\n<i>We should cut</i> the budget,\n\n2\n00:01:04,000 --> 00:01:06,000\n- or lose\neverything.\n",
    "vtt": b"WEBVTT\n\nNOTE a comment\n\n00:01.000 --> 00:03.500\nFish &amp; chips </v> are\n\n00:04.250 --> 00:06.000\n<c.red>are</c> <b>good</b>.\n",
    "rolling": (b"WEBVTT\n\n00:00.080 --> 00:02.510\n \nwelcome<00:00:00.400><c> to</c>\n\n00:02.510 --> 00:02.520\nwelcome to\n \n\n"
                b"00:02.520 --> 00:05.000\nwelcome to\nthe debate\n"),
}
NAMED = {
    "tags": (b"WEBVTT\n\n00:01.000 --> 00:03.000\n<v Ann>Hello   there.</v>\n\n00:03.000 --> 00:05.000\n<v.loud Bob O&apos;Hara>Hi </v> [laughs]\n<v Ann>Yes.\n\n"
             b"00:05.000 --> 00:07.000\nWho said this?\n"),
    "lines": b"ANN: Hello.\n\nBOB: Hi. Note: this is fine.\nANN: Bye.\n",
    "srt": b"1\n00:00:01,000 --> 00:00:02,000\nANN: Hello.\n\n2\n00:00:02,000 --> 00:00:03,000\nBOB: Hi\nthere\n\n3\n00:00:04,000 --> 00:00:05,000\nANN: Bye. BOB: No.\n",
}
