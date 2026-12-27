// Which flag is shown over the video, and when. No page here, so tests/test_watch.py runs it in Node.
// Each flag comes up at its time for SHOWN seconds. If others follow sooner, each still gets LEAST
// seconds, so the later ones wait their turn.
const SHOWN = 8, LEAST = 4;

// flags: [{ start }]. Returns [{ flag, from, to }], in order and never overlapping.
function turns(flags) {
  const all = [];
  for (const flag of [...flags].sort((a, b) => a.start - b.start)) {
    const last = all[all.length - 1];
    const from = last ? Math.max(flag.start, last.from + LEAST) : flag.start;
    if (last) last.to = Math.min(last.to, from);
    all.push({ flag, from, to: from + SHOWN });
  }
  return all;
}

// The turn at a time, or null.
function turnAt(all, time) {
  return all.find((turn) => turn.from <= time && time < turn.to) || null;
}
