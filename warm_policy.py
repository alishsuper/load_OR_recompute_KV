"""4A warming-intensity policies: WHEN to fire warms, not whom.

Gate 3 settled selection (redistribution invariance: any reasonable target
set delivers the same total benefit), so 4A holds the target rule fixed and
varies only the fire/hold decision. Every policy sees the same observable
vector; only `clair` may additionally read the schedule file (it is the
ceiling, not a contender).

Observables contract (all client-side, queue-observable -- the deployable
story; nothing here reads engine internals or the truth sidecar):
  t            seconds since run start
  cursor       next request index to be issued
  inflight     requests currently in flight (issued - completed)
  in_pause     True while the client sits in a scheduled pause window
  since_issue  seconds since a request was last issued
  ewma_rate    EWMA of completions/sec (tau ~ 10s, maintained by caller)
  budget_left  warm budget remaining for the current opportunity window

Env: RLKV_WARM_POLICY = none | blanket | trough | qthresh:N | rate:X
                       | clair:<sched.json>:<late_s> | learned:<weights.json>
"""
import json
import math


class Policy:
    name = "base"
    def allow(self, obs: dict) -> bool:      # noqa: D401
        raise NotImplementedError


class Never(Policy):
    name = "none"
    def allow(self, obs):
        return False


class Blanket(Policy):
    """Always fire: gate 2's known-bad extreme (net-negative under load);
    kept as the lower anchor of the intensity axis."""
    name = "blanket"
    def allow(self, obs):
        return True


class Trough(Policy):
    """PEEK-class binary guard: fire only when the client observes an idle
    window (in a pause, or nothing in flight). The incumbent to beat."""
    name = "trough"
    def allow(self, obs):
        return obs["in_pause"] or obs["inflight"] == 0


class QueueThreshold(Policy):
    """Fire when in-flight <= N. N=0 is Trough minus the pause signal;
    the N sweep gives the best FIXED rule ('tuned threshold' arm)."""
    def __init__(self, n: int):
        self.n = n
        self.name = f"qthresh:{n}"
    def allow(self, obs):
        return obs["inflight"] <= self.n


class RateThreshold(Policy):
    """Fire when observed completion rate < X/s (EWMA). Rate is the
    observable that distinguishes 'drain' segments from bursts even when
    inflight is momentarily low inside a burst."""
    def __init__(self, x: float):
        self.x = x
        self.name = f"rate:{x}"
    def allow(self, obs):
        return obs["ewma_rate"] < self.x


class Clairvoyant(Policy):
    """Reads the schedule: fires only inside a pause AND within `late_s`
    seconds of its end (late-firing survives retention; the deep3 lesson),
    or during drain segments closer than the retention window to the next
    burst. This is the regret denominator, never a deployable arm."""
    def __init__(self, sched_path: str, late_s: float = 12.0):
        s = json.load(open(sched_path))
        self.pauses = {p["at_index"]: p["seconds"] for p in s["pauses"]}
        self.drain = set()
        segs = s["segments"]
        for k, seg in enumerate(segs):
            if seg["regime"] != "drain":
                continue
            nxt = segs[k + 1]["regime"] if k + 1 < len(segs) else None
            if nxt == "burst":
                self.drain.update(range(seg["start"],
                                        seg["start"] + seg["count"]))
        self.late_s = late_s
        self.name = f"clair:{late_s}"
    def allow(self, obs):
        if obs["in_pause"]:
            # obs carries pause bookkeeping from the client: fire only in
            # the last late_s seconds of the pause window.
            remain = obs.get("pause_remaining", 0.0)
            return remain <= self.late_s
        return obs["cursor"] in self.drain


class ClairvoyantV2(Clairvoyant):
    """Clairvoyance done FAIRLY: occupancy gate UNION schedule knowledge.

    WHY THIS EXISTS. v1 lost to a one-bit occupancy rule by 1,127 ms, which is
    the project's headline claim -- but v1 has two documented defects that make
    it a straw man:
      (a) LATE-FIRE: inside a pause it fires only in the final `late_s` seconds,
          so a 35 s pause had ~23 s of free capacity thrown away;
      (b) NARROW FIRE-SET: outside pauses it fires only in pre-burst `drain`
          segments, ignoring mid-segment lulls where inflight happens to be 0.
    So v1 fires LESS than trough and at worse moments. "One bit beats
    clairvoyance" is only defensible against an oracle that is not crippled.

    v2 has STRICTLY MORE information than trough: it fires on the same
    occupancy signal, plus the schedule's pre-burst drains even when busy.
      v2 ~ trough  -> foresight adds nothing beyond occupancy (claim STRENGTHENS
                      and sharpens: the extra information is worthless)
      v2 >> trough -> foresight does pay; the inversion dissolves and the claim
                      must be withdrawn.
    """
    def __init__(self, sched_path: str, late_s: float = 12.0):
        super().__init__(sched_path, late_s)
        self.name = "clairv2"

    def allow(self, obs):
        # occupancy gate -- identical to Trough
        if obs["in_pause"] or obs["inflight"] == 0:
            return True
        # plus what only the schedule can know: a burst is imminent
        return obs["cursor"] in self.drain


class Learned(Policy):
    """Linear scorer over the observable vector, weights from JSON:
    {"w": {...}, "b": float}. Trained first by behavior-cloning the
    clairvoyant's decisions from logged observables, then (only if the
    BC-vs-clairvoyant gap warrants) RLOO fine-tuning."""
    def __init__(self, path: str):
        d = json.load(open(path))
        self.w, self.b = d["w"], d.get("b", 0.0)
        self.name = f"learned:{path.rsplit('/', 1)[-1]}"
    def allow(self, obs):
        z = self.b + sum(self.w.get(k, 0.0) * float(obs.get(k, 0.0))
                         for k in self.w)
        # Clamp before exp: BC weights on separable data reach |z| > 709 and
        # unclamped math.exp raises OverflowError, killing the warmer task
        # (found by train_warm_policy's self-test; confirmed by ultra review).
        z = max(-30.0, min(30.0, z))
        return 1.0 / (1.0 + math.exp(-z)) > 0.5


def from_env(spec: str) -> Policy:
    """Parse RLKV_WARM_POLICY. Unknown spec raises -- a silently-default
    policy arm is a lost run (the modulo-1 warm-nothing lesson)."""
    if not spec or spec == "none":
        return Never()
    if spec == "blanket":
        return Blanket()
    if spec == "trough":
        return Trough()
    head, _, rest = spec.partition(":")
    if head == "qthresh":
        return QueueThreshold(int(rest))
    if head == "rate":
        return RateThreshold(float(rest))
    if head == "clair":
        path, _, late = rest.partition(":")
        return Clairvoyant(path, float(late) if late else 12.0)
    if head == "clairv2":
        path, _, late = rest.partition(":")
        return ClairvoyantV2(path, float(late) if late else 12.0)
    if head == "learned":
        return Learned(rest)
    raise ValueError(f"unknown RLKV_WARM_POLICY: {spec!r}")
