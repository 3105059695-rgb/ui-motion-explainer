// Anchors pair the original motion's progress with seconds on the voice track.
globalThis.narrationProgress = function (seconds, clock) {
  const anchors = clock.anchors;
  if (seconds <= 0) return 0;
  for (let i = 1; i < anchors.length; i++) {
    const [end, until] = anchors[i];
    if (seconds <= until) {
      const [start, from] = anchors[i - 1];
      return start + (end - start) * (seconds - from) / (until - from);
    }
  }
  return 1;
};
