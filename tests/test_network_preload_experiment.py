"""T281 (12-08), the experiment: both decisions on the network tier -- the runner's per-arm environments, its preflight and
refusals, the launcher's refusals, the reader on synthetic logs, and the documents. Nothing here starts an engine, touches a GPU,
a namespace or a switch; the runner is only run on its refusal paths (and skipped where the topology exists, where it would go
further). Stage 2's runner and launcher (T280) are not touched by this task: the two files here are separate scripts.
Session names in every reader call are ones no run banks (lm_zx / lm_zy): this module must stay green after the task's own run.
12-09, the registration's addendum: arms c and d (the two rows without the twin) in the runner, the launcher, the reader and the
documents; the hook's side of them is tests/test_network_self_gate.py."""
import io
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import test_twin_network_experiment as TE  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER = os.path.join(NT, "run_network_preload.sh")
LAUNCHER = os.path.join(NT, "launch_network_preload.sh")
STAGE2_RUNNER = os.path.join(NT, "run_twin_network.sh")
READER = os.path.join(REPO, "tools", "analysis", "analyze_network_preload.py")
NOTE = os.path.join(REPO, "docs", "notes", "network_preload_2026-12-08.md")
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))}
read, code = TE.read, TE.code


# ====================================================================================================== the runner
class TheRunnersArms(unittest.TestCase):
    KINDS = ("T", "U", "V", "B", "C", "D", "K", "N", "A")
    PRELOAD = ("U", "V", "K", "C", "D")

    def envs(self, runner=RUNNER, kinds=None, extra=None):
        kinds = kinds or self.KINDS
        t = read(runner)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        snippet = defs + "\n" + t[t.index("arm_env()"):].split("\n", 1)[0] + "\nfor K in " + " ".join(kinds) \
            + "; do echo \"$K|$(arm_env $K lm_zzv${K}_s16b4)\"; done\n"
        out = subprocess.run(["bash", "-c", snippet], capture_output=True, text=True, env=dict(CLEAN_ENV, **(extra or {}))).stdout
        return {ln.split("|", 1)[0]: ln.split("|", 1)[1].split() for ln in out.splitlines() if "|" in ln}

    def test_every_arm_loads_from_the_cache_in_the_twin_topology_and_nothing_from_a_disk(self):
        e = self.envs()
        self.assertEqual(sorted(e), sorted(self.KINDS))
        for k, v in e.items():
            self.assertIn("LMCACHE_REMOTE_URL=lm://10.78.0.2:65432", v, k); self.assertIn("LMCACHE_REMOTE_SERDE=naive", v, k)
            self.assertIn("RLKV_FUSED_COPY_FIX=1", v, k)
            self.assertEqual(len(v), len({x.split("=", 1)[0] for x in v}), f"{k}: a variable is set twice")
        self.assertNotIn("LMCACHE_LOCAL" + "_DISK", read(RUNNER))

    def test_the_control_is_stage_twos_arm_t_word_for_word(self):
        mine = self.envs()["T"]
        theirs = self.envs(STAGE2_RUNNER, ("T",), {"RLKV_T280_QUIET_MBPS": "540"})["T"]
        self.assertEqual(sorted(mine), sorted(theirs), "the control must be the arm stage 2 ran")
        self.assertIn("RLKV_SCHED_DEVQ_RS_MBPS=540", mine); self.assertIn("RLKV_SCHED_NET_TWIN=/dev/shm/rlkv_twin_lm_zzvT_s16b4.json", mine)
        self.assertIn("RLKV_SCHED_NET_TWIN_MODE=flag", mine)
        self.assertFalse([x for x in mine if "PREFETCH" in x])

    def test_u_is_t_plus_the_preload_from_the_remote_tier_and_no_gate(self):
        e = self.envs(); t, u = set(e["T"]), set(e["U"])
        twin = lambda s, k: {x.replace("zzv%s_" % k, "zzvX_") for x in s}  # noqa: E731 -- the state file carries the arm's name
        self.assertEqual(twin(u, "U") - twin(t, "T"),
                         {"RLKV_PREFETCH_AT_ARRIVAL=1", "RLKV_PREFETCH_PIN_FRAC=0.5", "RLKV_PREFETCH_TTL_S=120", "RLKV_PREFETCH_MIN_AHEAD=1",
                          "RLKV_PREFETCH_CPU_ROOM=1", "RLKV_PREFETCH_CPU_ROOM_HOLD_S=30", "RLKV_PREFETCH_NET=1", "RLKV_PREFETCH_NET_YIELD_S=2",
                          "RLKV_PREFETCH_NET_LINGER_MS=50"})
        self.assertEqual(twin(t, "T") - twin(u, "U"), set())
        self.assertFalse([x for x in u if "TWIN_GATE" in x or "LEVERS" in x or "RATE_RULE" in x or "OUTCOME" in x or "DRIVE" in x])

    def test_v_is_u_plus_the_deadline_gate_and_s_is_u_plus_the_skip_gate(self):
        e = self.envs()
        twin = lambda k: {x.replace("zzv%s_" % k, "zzvX_") for x in e[k]}  # noqa: E731
        self.assertEqual(twin("V") - twin("U"), {"RLKV_PREFETCH_NET_TWIN_GATE=deadline", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
        self.assertEqual(twin("U") - twin("V"), set())
        self.assertEqual(twin("K") - twin("U"), {"RLKV_PREFETCH_NET_TWIN_GATE=skip"}); self.assertEqual(twin("U") - twin("K"), set())

    def test_b_is_stage_twos_blind_rule_with_the_flag_from_its_own_loads_and_nothing_else(self):
        b = set(self.envs()["B"])
        w = set(self.envs(STAGE2_RUNNER, ("W",), {"RLKV_T280_QUIET_MBPS": "540"})["W"])
        self.assertEqual(b - w, {"RLKV_SCHED_NET_SELF_FLAG=1"}); self.assertEqual(w - b, {"RLKV_SCHED_NET_DEV=ndgpu0"})
        self.assertFalse([x for x in b if "PREFETCH" in x or "NET_TWIN" in x or "NET_DEV" in x])
        for s in ("RLKV_SCHED_PROBE_S=15", "RLKV_SCHED_DEVQ=1", "RLKV_SCHED_NET_TIER=1", "RLKV_SCHED_DEVQ_RS_MBPS=540", "RLKV_SCHED_DEVQ_NOPROBE=1"):
            self.assertIn(s, b)

    def test_c_is_b_plus_the_preload_u_carries_and_d_is_c_plus_the_gate_without_the_twin(self):
        """Added 12-09: the two rows without the twin. c = decision 1 (b's flag from its own loads) + always preload; d = c + the
        deadline gate on the host's own measurements, with arm v's two settings."""
        e = self.envs(); b, c, d = set(e["B"]), set(e["C"]), set(e["D"])
        twin = lambda k: {x.replace("zzv%s_" % k, "zzvX_") for x in e[k]}  # noqa: E731
        self.assertEqual(c - b, twin("U") - twin("T"), "the preload c adds to b is the one u adds to t, word for word")
        self.assertEqual(b - c, set())
        self.assertEqual(d - c, {"RLKV_PREFETCH_NET_SELF_GATE=deadline", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
        self.assertEqual(c - d, set())
        self.assertEqual({x for x in d - c if "SELF_GATE" not in x}, {x for x in twin("V") - twin("U") if "TWIN_GATE" not in x},
                         "the gate's share of the wait and its admission-rate window are arm v's")
        for k in ("C", "D"):
            self.assertIn("RLKV_SCHED_NET_SELF_FLAG=1", e[k]); self.assertIn("RLKV_PREFETCH_NET=1", e[k]); self.assertIn("RLKV_SCHED_PROBE_S=15", e[k])
            self.assertFalse([x for x in e[k] if "NET_TWIN" in x or "NET_DEV" in x or "TWIN_GATE" in x], k + ": no twin and no port anywhere")
        self.assertEqual(twin("U") - c - {x for x in twin("U") if "NET_TWIN" in x or "NET_DEV" in x}, set(), "c is u without the twin and the port")
        self.assertEqual(c - twin("U"), {"RLKV_SCHED_NET_SELF_FLAG=1"})
        self.assertFalse([x for x in e["B"] + e["T"] + e["U"] + e["V"] if "SELF_GATE" in x], "the gate without the twin is arm d's alone")

    def test_the_every_rank_count_is_added_to_the_preload_arms_only_and_only_when_asked_for(self):
        e0 = self.envs(); e1 = self.envs(extra={"RLKV_T281_EVERY_RANK": "1"})
        for k in self.KINDS:
            self.assertNotIn("RLKV_SCHED_CPU_EVERY_RANK=1", e0[k], k)
            self.assertEqual("RLKV_SCHED_CPU_EVERY_RANK=1" in e1[k], k in self.PRELOAD, k)
            self.assertEqual(set(e1[k]) - set(e0[k]), {"RLKV_SCHED_CPU_EVERY_RANK=1"} if k in self.PRELOAD else set(), k)
        t = read(RUNNER)
        self.assertIn("EVERY_RANK=${RLKV_T281_EVERY_RANK:-0}", t)
        self.assertIn('[ "$(has "SCHED CPU PART COUNTED ON EVERY RANK")" = "$ER" ] ||', t)
        self.assertIn("case $K in U|V|K|C|D) ER=$EVERY_RANK;; *) ER=0;; esac", t)

    def test_the_two_fixed_policies(self):
        e = self.envs()
        self.assertIn("LMCACHE_MIN_RETRIEVE_TOKENS=8192", e["N"])
        for k in ("N", "A"):
            self.assertFalse([x for x in e[k] if x.startswith(("RLKV_SCHED", "RLKV_PREFETCH"))], k)
        self.assertFalse([x for x in e["T"] + e["U"] + e["V"] if "SELF_FLAG" in x], "the self flag is for the arms without the twin (b, c, d)")
        self.assertFalse([x for x in e["A"] if "MIN_RETRIEVE" in x])

    def test_the_quiet_paths_rate_is_this_tasks_own_variable_with_540_registered(self):
        t = read(RUNNER)
        self.assertIn("QUIET_MBPS=${RLKV_T281_QUIET_MBPS:-540}", t)
        self.assertIn('[ "$QUIET_MBPS" = 540 ] || say "NOTE: the quiet path\'s rate is $QUIET_MBPS MB/s a worker, not the registered 540"', t)
        self.assertIn("RLKV_SCHED_DEVQ_RS_MBPS=700", self.envs(extra={"RLKV_T281_QUIET_MBPS": "700"})["V"])
        self.assertNotIn("T280_", code(t)); self.assertNotIn("t280", code(t))

    def test_the_pilot_and_the_full_session(self):
        t = read(RUNNER)
        self.assertIn('NREQ=600; PH=150; SCHEDULE="q,t,o,q"; LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V ${LMP}vb_s16b4|B"', t)
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V '
                      '${LMP}vb_s16b4|B ${LMP}vc_s16b4|C ${LMP}vd_s16b4|D ${LMP}vn_s16b4|N ${LMP}va_s16b4|A"', t)
        self.assertEqual(t.count("vc_s16b4|C"), 1, "the pilot's list is unchanged: c and d are in the full session only"); self.assertEqual(t.count("vd_s16b4|D"), 1)
        self.assertIn('[ "${RLKV_T281_SKIP_ARM:-0}" = 1 ] && LIST="$LIST ${LMP}vk_s16b4|K"', t)       # the skip gate only on purpose
        self.assertIn("[ \"$ORDER\" = reverse ] && LIST=$(echo $LIST | tr ' ' '\\n' | tac | tr '\\n' ' ')", t)
        self.assertIn("FLOWS=${RLKV_T281_FLOWS:-8}", t); self.assertIn("ONOFF=${RLKV_T281_ONOFF:-20 20}", t)
        self.assertIn('"$SCHEDULE" "$PH" 0', t)

    def test_the_preflight_asks_each_arm_for_its_banners_and_refuses_the_ones_that_must_be_absent(self):
        t = read(RUNNER)
        self.assertIn("for K in T U V B C D K N A; do", t)
        self.assertIn('case $K in T) WANT="1 1 1 1 0 0 0 0 0 0 0";; U) WANT="1 1 1 1 1 1 0 0 1 0 0";; V) WANT="1 1 1 1 1 1 1 0 1 0 0";; K) WANT="1 1 1 1 1 1 0 1 1 0 0";; '
                      'B) WANT="1 0 0 1 0 0 0 0 0 1 0";; C) WANT="1 0 0 1 1 1 0 0 1 1 0";; D) WANT="1 0 0 1 1 1 0 0 1 1 1";; N|A) WANT="0 0 0 0 0 0 0 0 0 0 0";; esac', t)
        self.assertIn('$(has "PREFETCH NET SELF GATE ACTIVE mode=deadline")"', t)
        self.assertIn('[ "$DIFF_CD" = "RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_NET_SELF_GATE=deadline RLKV_PREFETCH_RATE_WINDOW_S=60 " ]', t)
        self.assertIn("""[ "$DIFF_BC" = "$(echo $PF_ENV | tr ' ' '\\n' | sort | tr '\\n' ' ')" ]""", t)
        self.assertIn('case "$(arm_env C x) $(arm_env D x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*)', t)
        self.assertIn('$(has "SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=$QUIET_MBPS probe_s=15 ")', t)
        self.assertIn("SCHED NET SELF FLAG NOT ACTIVE|", t)
        self.assertIn('case "$(arm_env B x)" in *PREFETCH*|*NET_TWIN*|*NET_DEV*)', t)
        for needle in ('$(has "PREFETCH NET ACTIVE")', '$(has "PREFETCH NET TWIN GATE ACTIVE mode=deadline")', '$(has "PREFETCH NET TWIN GATE ACTIVE mode=skip")',
                       '$(has "SCHED NET TWIN ACTIVE mode=flag")', '$(has "PREFETCH CPU ROOM ACTIVE hold_s=30")',
                       '$(has "PREFETCH AT ARRIVAL ACTIVE.*pinned at most 2.0 GB of the 4 GB tier")',
                       'PREFETCH NET (TWIN GATE |SELF GATE )?NOT ACTIVE|PREFETCH AT ARRIVAL INERT|SCHED NET TWIN NOT ACTIVE',
                       '[ "$BAD" = 0 ] || PRE_OK=0',
                       '[ "$DIFF_UV" = "RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_NET_TWIN_GATE=deadline RLKV_PREFETCH_RATE_WINDOW_S=60 " ]',
                       'case "$(arm_env T x)" in *PREFETCH*)'):
            self.assertIn(needle, t, needle)

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3")), "no lmcache venv")
    def test_the_real_preflight_passes_for_every_arm_on_the_hook_as_it_is(self):
        """The runner's own preflight block (its text, not a copy), run on the real hook with no engine: every arm announces what its
        name says -- c the self flag and the ungated remote preload, d also the gate without the twin -- and none a banner it must not."""
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        block = t[t.index("arm_env()"):t.index("\nhard_teardown() {")]
        self.assertIn("treatment preflight PASSED", block); self.assertIn("ABORT: the treatment preflight FAILED", block)
        snippet = 'say() { echo "SAY $*"; }\n' + defs + "\n" + block + "\necho PREFLIGHT_DONE\n"
        r = subprocess.run(["bash", "-c", snippet], capture_output=True, text=True, env=CLEAN_ENV, cwd=REPO, timeout=900)
        said = r.stdout
        self.assertEqual(r.returncode, 0, said[-3000:] + r.stderr[-800:]); self.assertIn("PREFLIGHT_DONE", said)
        self.assertNotIn("ABORT", said); self.assertIn("SAY treatment preflight PASSED", said)
        for k, want in (("T", "1 1 1 1 0 0 0 0 0 0 0"), ("U", "1 1 1 1 1 1 0 0 1 0 0"), ("V", "1 1 1 1 1 1 1 0 1 0 0"), ("K", "1 1 1 1 1 1 0 1 1 0 0"),
                        ("B", "1 0 0 1 0 0 0 0 0 1 0"), ("C", "1 0 0 1 1 1 0 0 1 1 0"), ("D", "1 0 0 1 1 1 0 0 1 1 1"), ("N", "0 0 0 0 0 0 0 0 0 0 0"),
                        ("A", "0 0 0 0 0 0 0 0 0 0 0")):
            self.assertIn(f"SAY   preflight {k}: ", said, k)
            line = [ln for ln in said.splitlines() if ln.startswith(f"SAY   preflight {k}: ")][0]
            self.assertIn(f"want '{want}' got '{want}'; banners that must be absent: 0;", line, k)
        self.assertNotIn("differ in", said); self.assertNotIn("carries a", said)

    def test_stage_twos_samplers_and_checks_run_beside_every_arm_with_this_tasks_reader(self):
        t = read(RUNNER); arm = t[t.index("\nlm_arm() {"):t.index("\nlm_run() {")]
        i_poll = arm.index('twin_poller.py --api "$TWIN_API" --path "$TWIN_PATH" --out "$TWF" --log "logs/twin_poller_${ARM}.jsonl"')
        i_fresh = arm.index('fresh_json "$TWF" ok 3 ||'); i_engine = arm.index("nohup systemd-run --user --scope")
        self.assertLess(i_poll, i_fresh); self.assertLess(i_fresh, i_engine)
        for needle in ('logs/twin_mid_bytes_${ARM}.csv', 'tail -n 0 -F "$TRAFFIC_STATUS.events" > "logs/twin_traffic_${ARM}.jsonl"',
                       'analyze_twin_network.py --stamp "$SL" "logs/twin_decisions_${ARM}.log"', "analyze_network_preload.py --effect-live",
                       'analyze_network_preload.py --effect "$ARM"', "--unit=rlkv-t281-${ARM}", 'tools/guards/effect_gate.py "$ARM" --at "$EDONE"',
                       'tools/guards/effect_gate.py "$ARM" --at "$N"', "RLKV FUSED COPY FIX ACTIVE", "/tmp/rlkv_t281_cotenant"):
            self.assertIn(needle, arm, needle)
        self.assertLess(arm.index("ctl clear"), i_engine); self.assertIn("d.get('keys') == 0 and d.get('bytes') == 0", arm)
        self.assertIn("stop_samplers; traffic_off", t[t.index("trap '"):].split("\n", 1)[0])
        self.assertIn("analyze_network_preload.py --pilot \"$LMP\"", t); self.assertIn("analyze_network_preload.py --session \"$LMP\"", t)

    def test_the_part_shared_with_stage_two_is_stage_twos_line_for_line(self):
        """The engine's command, the samplers, the teardown and the retry loop are stage 2's: only the names differ."""
        def block(path, a, b):
            t = read(path); return t[t.index(a):t.index(b)]
        mine = block(RUNNER, "\nhard_teardown() {", "\nif [ \"$MODE\" = pilot ]; then\n  NREQ=")
        theirs = block(STAGE2_RUNNER, "\nhard_teardown() {", "\nif [ \"$MODE\" = pilot ]; then\n  NREQ=")
        norm = lambda s: s.replace("t281", "tNNN").replace("t280", "tNNN").replace("analyze_network_preload.py --effect", "READER --effect") \
            .replace("analyze_twin_network.py --effect", "READER --effect")  # noqa: E731
        diff = [(a, b) for a, b in zip(norm(mine).splitlines(), norm(theirs).splitlines()) if a != b]
        self.assertEqual(len(norm(mine).splitlines()), len(norm(theirs).splitlines()))
        self.assertEqual(len(diff), 2, diff)              # the comment over the poller, and the end check's message
        self.assertTrue(all("twin" in a for a, _ in diff), diff)

    def test_arm_alert_and_its_own_hold_stop_a_session_but_the_drive_hold_does_not(self):
        t = read(RUNNER)
        self.assertIn("[ -f logs/T281_HOLD ] && {", t); self.assertIn("[ -f logs/ARM_ALERT ] && {", t)
        self.assertNotIn("[ -f logs/DRIVE_HOLD ]", t)
        self.assertTrue(any(ln.startswith("# NO SSD WRITER:") for ln in t.splitlines()))
        self.assertFalse(re.search(r"\b[sbnm]\b", " ".join(re.findall(r'SCHEDULE="([^"]*)"', t))))

    def test_bad_arguments_are_refused_before_anything(self):
        r = subprocess.run(["bash", RUNNER, "zz9", "sideways"], capture_output=True, text=True, env=CLEAN_ENV)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run(["bash", RUNNER, "zz9"], capture_output=True, text=True, env=dict(CLEAN_ENV, RLKV_T281_MODE="huge"))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(subprocess.run(["bash", "-n", RUNNER], capture_output=True).returncode, 0)

    def test_it_never_reads_as_an_engine_or_a_client_to_a_detector(self):
        t = code(read(RUNNER) + read(LAUNCHER))
        for literal in ("vllm" + " serve", "bench_cl" + "ient"):
            self.assertNotIn(literal, t.replace(".venv_lmcache/bin/vllm serve", ""), literal)
        self.assertIn("V='vllm '", t); self.assertIn("B='bench_cl'", t)

    @unittest.skipIf(os.path.exists("/sys/class/net/ndgpu0"), "the topology exists: the runner would go past its first refusal")
    def test_without_the_topology_the_runner_stops_at_once(self):
        log = os.path.join(REPO, "logs", "t281_network_preload_zz8test_chain.log")
        try:
            r = subprocess.run(["bash", RUNNER, "zz8test"], capture_output=True, text=True, env=CLEAN_ENV, timeout=60)
            self.assertEqual(r.returncode, 1)
            self.assertIn("ndgpu0 does not exist -- run: sudo bash experiments/network_tier/setup_twin_topology.sh", read(log))
            self.assertFalse(os.path.exists(os.path.join(REPO, "logs", ".t281_network_preload_zz8test.lock")))
        finally:
            if os.path.exists(log):
                os.remove(log)


class TheLauncher(unittest.TestCase):
    T = read(LAUNCHER)

    def test_it_is_held_and_refuses_without_the_topology_the_twin_or_the_agent(self):
        self.assertEqual(subprocess.run(["bash", "-n", LAUNCHER], capture_output=True).returncode, 0)
        self.assertIn("[ -f logs/T281_GO ] || touch logs/T281_HOLD", self.T)
        self.assertIn('ip link show ndgpu0 >/dev/null 2>&1 || stop', self.T)
        self.assertIn('ip link show snds2-eth2 >/dev/null 2>&1 || stop', self.T)
        self.assertIn("kv_server_ctl.py stats --host 10.78.0.2 --port 65433 >/dev/null 2>&1", self.T)
        self.assertIn("twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_launch_check.json --once", self.T)
        self.assertIn("[ -s /dev/shm/rlkv_twin_traffic.status ] && [ -w /dev/shm/rlkv_twin_traffic.cmd ] || stop", self.T)
        self.assertIn('[ -f logs/ARM_ALERT ] && stop', self.T)
        self.assertIn("RUNNER=experiments/network_tier/run_network_preload.sh", self.T)
        self.assertIn("tools/guards/chain_gate.sh \"$RUNNER\"", self.T)
        self.assertNotIn("T280", self.T); self.assertNotIn("t280", self.T)

    def test_the_registered_sessions_need_a_binding_registration_and_the_pilot_does_not(self):
        i = self.T.index('if [ "$MODE" = full ]; then'); seg = self.T[i:self.T.index("\nfi\n", i)]
        self.assertIn('head -5 "$NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop', seg)
        self.assertIn("NOTE=docs/notes/network_preload_2026-12-08.md", self.T)

    def test_the_sessions_and_the_taken_names(self):
        self.assertIn('pilot) DEF="txp1 forward";; full) DEF="tx1 forward|tx2 reverse";;', self.T)
        self.assertIn("SESSIONS_STR=${RLKV_T281_SESSIONS:-$DEF}", self.T)
        self.assertIn("for K in t u v b c d k n a; do", self.T)
        self.assertIn('[ ! -f logs/T281_RESUME ] && stop', self.T)
        self.assertIn('RLKV_T281_MODE=$MODE bash "$RUNNER" "$SFX" "$S_ORDER"', self.T)

    def test_it_asks_the_tree_for_what_this_task_built(self):
        for needle in ('grep -q "PREFETCH NET SELF GATE ACTIVE" lmcache_hook/rlkv_prefetch.py', 'grep -q "PREFETCH NET SELF GATE ACTIVE" tools/guards/effect_gate.py',
                       'grep -q "PREFETCH NET ACTIVE" lmcache_hook/rlkv_prefetch.py', 'grep -q "PREFETCH NET TWIN GATE ACTIVE" lmcache_hook/rlkv_prefetch.py',
                       'grep -q "PREFETCH NET ACTIVE" tools/guards/effect_gate.py', 'grep -q "SCHED NET SELF FLAG ACTIVE" lmcache_hook/rlkv_sched_rule.py', "[ -f tools/analysis/analyze_network_preload.py ] || stop",
                       '[ -f "$NOTE" ] || stop', '[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop'):
            self.assertIn(needle, self.T, needle)

    def test_the_drive_hold_is_reported_not_obeyed_and_its_quiet_check_cannot_match_itself(self):
        self.assertNotRegex(self.T, r"\[ -f logs/DRIVE_HOLD \] && stop"); self.assertRegex(self.T, r"\[ -f logs/DRIVE_HOLD \] && say")
        self.assertIn("grep -v 'launch_network_preload'", self.T)


# ====================================================================================================== the reader
W0, W1, EC = "(Worker_TP0 pid=11)", "(Worker_TP1 pid=12)", "(EngineCore pid=10)"


class TheReader(unittest.TestCase):
    """Stage 2's synthetic arm (schedule q,t,o,q of 150, one request a second) plus an engine log with the preload's lines: every
    fourth request carries a hit on the remote cache."""

    def setUp(self):
        self.fx = TE.TheReader(); self.fx.setUp(); self.addCleanup(self.fx.tearDown)
        self.root = self.fx.root

    def serve(self, name, kind, twin_banner=True):
        """kind t: no preload. u: every remote hit preloaded; in the steady-busy phase half of them are still in flight at admission
        on one worker. v: as u, but in the steady-busy phase the gate refuses every second one (those are recomputed).
        Added 12-09 -- c: the preload as in u, beside the self flag and no twin. d: as v, the gate being the one without the twin."""
        L = ["RLKV: SCHED RULE ACTIVE -- x"]
        arm_kind = kind; kind = {"c": "u", "d": "v"}.get(kind, kind)          # the preload's behaviour; arm_kind keeps the banners
        if twin_banner:
            L.append("RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/x.json -- x")
        if kind in ("u", "v"):
            L += ["RLKV: PREFETCH AT ARRIVAL ACTIVE -- x", "RLKV: PREFETCH NET ACTIVE -- x"]
        if arm_kind == "v":
            L.append("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=deadline -- x")
        if arm_kind == "d":
            L.append("RLKV: PREFETCH NET SELF GATE ACTIVE mode=deadline -- x")
        n_busy = 0
        for i in range(0, 600, 4):
            rid = f"cmpl-rlkv{i:06d}-0-abcd"; busy = 150 <= i < 300
            hc, hs, cls = 0, 13, ("recompute" if busy else "all")
            if kind in ("u", "v"):
                n_busy += busy
                refused = kind == "v" and busy and n_busy % 2 == 0
                late = busy and not refused and n_busy % 2 == 1
                if refused:
                    for w in (W0, W1):
                        L.append(f"{w} RLKV-PF-NET req={rid} act=skip why=skip keys=13 est_mb=221 q=0 rate_mbps=25 src=left pred_ms=9000 backlog_mb=0")
                else:
                    for w in (W0, W1):
                        L.append(f"{w} RLKV-PF-NET req={rid} act=queue keys=13 est_mb=221")
                    if late:                                  # worker 1 was still fetching when the request was admitted
                        L += [f"{W0} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms=3000 end=done pinned_total_gb=0.2",
                              f"{W0} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000",
                              f"{W1} RLKV-PF-NET-ADM req={rid} state=loading pinned=5 of=13 bytes=85000000",
                              f"{W1} RLKV-PF-NET-W req={rid} keys=13 got=6 pinned=5 bytes=102000000 ms=1500 end=admitted pinned_total_gb=0.1"]
                        hc, hs, cls = 5, 8, "recompute"
                    else:
                        for w in (W0, W1):
                            L += [f"{w} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms=450 end=done pinned_total_gb=0.2",
                                  f"{w} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000"]
                        hc, hs, cls = 13, 0, "all"
            L.append(f"{EC} RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC={hc} hS={hs} p_us=260 rC_mbps=0 rS_mbps=540 waitS_ms=0 cut=3328 "
                     f"class={cls} tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=1 rule_us=1 devq=1 twin=0" + (" pf=1" if kind != "t" else "") + " admit_ms=20000")
        if arm_kind in ("b", "c", "d"):
            L += ["RLKV: SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=540 probe_s=15 -- x",
                  f"{EC} RLKV-SCHED sched_rule_on=1 sched_probe=9 sched_net_self_samples=140 sched_net_self_slow=22 sched_net_self_streaks=6 "
                  f"sched_net_self_flips=10 sched_net_self_probes=7 sched_net_self_last_mbps=512"]
        if kind in ("u", "v"):
            for w, b in ((W0, 9000000000), (W1, 8000000000)):
                L.append(f"{w} RLKV-PF-STATS pf_on=1 pf_net_started=140 pf_net_done=120 pf_net_partial=1 pf_net_bytes={b} pf_net_keys=1700 pf_net_ms=70000 "
                         f"pf_net_fg_ops=900 pf_net_yields=60 pf_net_yield_ms=4000 pf_net_yield_max_ms=210 pf_net_yield_timeouts=0 pf_no_room=2 pf_errors=0"
                         + (" pf_net_gate=2 pf_net_gate_fit=100 pf_net_gate_fit_busy=20 pf_net_gate_skip=19 pf_net_gate_drop=1 pf_net_gate_left_priced=7" if arm_kind == "v" else "")
                         + (" pf_net_gate=3 pf_net_gate_self=1 pf_net_gate_fit=100 pf_net_gate_fit_busy=20 pf_net_gate_skip=19 pf_net_gate_drop=1 pf_net_gate_left_priced=0 "
                            "pf_net_gate_own_priced=60 pf_net_gate_quiet_priced=40 pf_net_gate_held_priced=15 pf_net_gate_floor_priced=4" if arm_kind == "d" else ""))
            L.append(f"{EC} RLKV-PF-STATS pf_on=1 pf_sent=400 pf_lookup_us=2000000 pf_lookup_us_max=90000 pf_admit_cpu_only=110 pf_admit_mixed=20 "
                     f"pf_admit_disk_only=5 pf_pred_n=380 pf_pred_ms_sum=7600000 pf_actual_ms_sum=7980000 pf_abs_err_ms_sum=1900000"
                     + (" pf_net_gate=2 pf_net_gate_checks=400 pf_net_gate_quiet=300 pf_net_gate_busy=100 pf_net_gate_fallback=2" if arm_kind == "v" else "")
                     + (" pf_net_gate=3 pf_net_gate_self=1 pf_net_gate_checks=400 pf_net_gate_quiet=310 pf_net_gate_busy=90 pf_net_gate_fallback=0" if arm_kind == "d" else ""))
            if arm_kind in ("u", "v"):
                L.append(f"{EC} RLKV-SCHED sched_rule_on=1 sched_net_twin_reads=600 sched_net_twin_busy=210 sched_net_twin_stale=1")
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("\n".join(L) + "\n")

    def arm(self, prefix, k, ttft, **kw):
        name = R.arm_name(prefix, k)
        self.fx.arm(name, ttft=ttft, **kw)
        self.serve(name, k if k in ("t", "u", "v", "b", "c", "d") else "t", twin_banner=k in ("t", "u", "v"))
        return name

    def session(self, prefix, v=None, u=None, b=None, arms="tuvbna", c=None, d=None):
        base = {"t": {"q": 16.0, "t": 24.0, "o": 21.0}, "u": u or {"q": 16.0, "t": 20.0, "o": 19.0}, "v": v or {"q": 16.0, "t": 20.0, "o": 19.0},
                "b": b or {"q": 16.0, "t": 26.0, "o": 23.0},
                "c": c or {"q": 16.0, "t": 22.0, "o": 20.0}, "d": d or {"q": 16.0, "t": 20.0, "o": 19.0},      # added 12-09: the rows without the twin
                "n": {"q": 19.0, "t": 19.5, "o": 19.0}, "a": {"q": 16.0, "t": 42.0, "o": 25.0}}
        for k in arms:
            self.arm(prefix, k, base[k])

    # ---- the preload's table
    def test_the_control_shows_no_preload_and_its_hits_wait_on_the_remote_tier(self):
        tab = R.preload_table(self.arm("lm_zx", "t", {"q": 16.0, "t": 24.0, "o": 21.0}), self.root)
        w = tab["whole"]
        self.assertEqual((w["hits"], w["hits_all_cpu"], w["queued"], w["started"], w["bytes"], w["gate_refused"]), (150, 0, 0, 0, 0, 0))
        self.assertEqual(w["share_hits_cpu"], 0.0)
        self.assertEqual((tab["t"]["hits"], tab["t"]["recomputed"], tab["q"]["loaded"]), (37, 37, 75))

    def test_the_ungated_arm_per_phase_type(self):
        tab = R.preload_table(self.arm("lm_zx", "u", {"q": 16.0, "t": 20.0, "o": 19.0}), self.root)
        q, t, o, w = tab["q"], tab["t"], tab["o"], tab["whole"]
        self.assertEqual((q["hits"], q["queued"], q["started"], q["finished_before"], q["finished_after"], q["hits_all_cpu"]), (75, 75, 75, 75, 0, 75))
        self.assertEqual((t["hits"], t["queued"], t["started"], t["finished_before"], t["in_flight_at_admission"], t["finished_after"]), (37, 37, 37, 18, 19, 19))
        self.assertEqual((t["hits_all_cpu"], t["abandoned"], t["loaded"], t["recomputed"]), (18, 19, 18, 19))
        self.assertAlmostEqual(t["share_hits_cpu"], 18 / 37); self.assertEqual(o["share_hits_cpu"], 1.0)
        self.assertEqual((t["queued_all_cpu_at_admission"], t["queued_decided"]), (18, 37))
        self.assertEqual((t["cpu_seen_unfinished"], tab["q"]["cpu_seen_unfinished"]), (0, 0))
        self.assertEqual(t["bytes"], 18 * 2 * 221000000 + 19 * (221000000 + 102000000))
        self.assertAlmostEqual(t["seconds"], 18 * 0.9 + 19 * 4.5)
        self.assertEqual((w["queued"], w["finished_before"], w["finished_after"], w["gate_refused"]), (150, 131, 19, 0))

    def test_the_gated_arm_counts_the_gates_refusals(self):
        tab = R.preload_table(self.arm("lm_zx", "v", {"q": 16.0, "t": 20.0, "o": 19.0}), self.root)
        t = tab["t"]
        self.assertEqual((t["hits"], t["remote_waiting"], t["queued"], t["gate_refused"], t["started"]), (37, 37, 19, 18, 19))
        self.assertEqual((t["finished_before"], t["in_flight_at_admission"], t["hits_all_cpu"]), (0, 19, 0))
        self.assertEqual(tab["q"]["gate_refused"], 0)

    def test_a_request_is_finished_only_if_every_worker_that_queued_it_was(self):
        reqs = R.requests("\n".join([
            f"{W0} RLKV-PF-NET req=cmpl-rlkv000004-0-a act=queue keys=13 est_mb=221", f"{W1} RLKV-PF-NET req=cmpl-rlkv000004-0-a act=queue keys=13 est_mb=221",
            f"{W0} RLKV-PF-NET-ADM req=cmpl-rlkv000004-0-a state=done pinned=13 of=13 bytes=1", f"{W1} RLKV-PF-NET-ADM req=cmpl-rlkv000004-0-a state=queued pinned=0 of=13 bytes=0",
            f"{W0} RLKV-PF-NET req=cmpl-rlkv000008-0-a act=drop why=busy_at_start keys=13", f"{EC} RLKV-PF-NET req=cmpl-rlkv000012-0-a act=skip why=busy_at_arrival",
            f"{W0} RLKV-PF-NET req=cmpl-rlkv000016-0-a act=skip why=cpu_room keys=13", f"{W0} RLKV-PF-NET-ADM req=cmpl-rlkv000020-0-a state=partial pinned=4 of=13 bytes=1"]))
        self.assertEqual(reqs[4]["adm"], "queued"); self.assertEqual(reqs[4]["queued"], 2)
        self.assertEqual((reqs[8]["dropped"], reqs[12]["why"], reqs[16]["why"], reqs[20]["adm"]), (1, {"busy_at_arrival": 1}, {"cpu_room": 1}, "partial"))

    def test_a_hit_the_rule_saw_in_cpu_memory_while_a_workers_half_was_unfinished_is_counted(self):
        """Decision 1 reads one rank's split: rank 0 had finished (hC=13 hS=0) while rank 1 was still fetching."""
        name = R.arm_name("lm_zx", "u"); self.fx.arm(name, ttft={"q": 16.0, "t": 20.0, "o": 19.0})
        rid = "cmpl-rlkv000160-0-abcd"
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("\n".join([
                f"{W0} RLKV-PF-NET req={rid} act=queue keys=13 est_mb=221", f"{W1} RLKV-PF-NET req={rid} act=queue keys=13 est_mb=221",
                f"{W0} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms=3000 end=done pinned_total_gb=0.2",
                f"{W0} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000",
                f"{W1} RLKV-PF-NET-ADM req={rid} state=loading pinned=5 of=13 bytes=85000000",
                f"{EC} RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC=13 hS=0 p_us=260 rC_mbps=0 rS_mbps=90 waitS_ms=0 cut=3328 class=all tie=0 pf=1 admit_ms=9000"]) + "\n")
        t = R.preload_table(name, self.root)["t"]
        self.assertEqual((t["hits"], t["hits_all_cpu"], t["finished_before"], t["in_flight_at_admission"], t["cpu_seen_unfinished"]), (1, 1, 0, 1, 1))

    def test_the_hooks_counters_sum_the_workers_and_keep_the_schedulers(self):
        c = R.hook_counters(self.arm("lm_zx", "v", {"q": 16.0, "t": 20.0, "o": 19.0}), self.root)
        self.assertEqual((c["net_started"], c["net_bytes"], c["fg_ops"], c["yields"], c["yield_max_ms"]), (280, 17000000000, 1800, 120, 210))
        self.assertEqual((c["sent"], c["gate_checks"], c["gate_busy"], c["gate_fit"], c["gate_skip"], c["gate_left_priced"]), (400, 400, 100, 200, 38, 14))
        self.assertAlmostEqual(c["lookup_ms_mean"], 5.0); self.assertAlmostEqual(c["pred_s"], 20.0); self.assertAlmostEqual(c["abs_err_s"], 5.0)
        self.assertEqual(c["twin_busy_records"], 210)
        self.assertEqual(R.hook_counters("lm_zxvq_s16b4", self.root)["net_started"], 0, "no log: zeros, no error")
        self.assertIsNone(R.preload_table("lm_zxvq_s16b4", self.root))

    # ---- the check per arm
    def test_effect_is_stage_twos_check_plus_the_twins_poller_for_every_arm_that_reads_the_twin(self):
        ok, why = R.effect(self.arm("lm_zx", "v", {"q": 16.0, "t": 20.0, "o": 19.0}), root=self.root)
        self.assertTrue(ok, why)
        name = R.arm_name("lm_zy", "u"); self.fx.arm(name, twin_ok=False); self.serve(name, "u")
        ok, why = R.effect(name, root=self.root)
        self.assertFalse(ok); self.assertTrue(any("the twin's poller answered" in x for x in why), why)
        name = R.arm_name("lm_zy", "a"); self.fx.arm(name, twin_ok=False); self.serve(name, "t", twin_banner=False)
        self.assertTrue(R.effect(name, root=self.root)[0], "an arm that does not read the twin is not asked for it")
        name = R.arm_name("lm_zy", "t"); self.fx.arm(name, twin_ok=False); self.serve(name, "t")
        ok, why = R.effect(name, root=self.root)
        self.assertEqual(sum("the twin's poller answered" in x for x in why), 1, "stage 2's own check already covers the letter t: once")
        name = R.arm_name("lm_zy", "v"); self.fx.arm(name, mid_busy=100.0); self.serve(name, "v")
        ok, why = R.effect(name, root=self.root)
        self.assertFalse(ok); self.assertTrue(any("steady-busy" in x for x in why), why)
        self.assertTrue(R.effect(name, live=True, root=self.root)[0], "the live check asks only for the schedule so far")

    # ---- the readings
    def test_r1_helps_where_both_decisions_are_faster_and_level_where_they_are_not(self):
        self.session("lm_zx")
        r = R.pooled(["lm_zx"], self.root, n=300)
        self.assertEqual((r["t"]["r1"]["verdict"], r["o"]["r1"]["verdict"], r["q"]["r1"]["verdict"]), ("HELPS", "HELPS", "LEVEL"))
        self.assertAlmostEqual(r["t"]["r1"]["d"][0], -4.0, places=2); self.assertAlmostEqual(r["t"]["means"]["v"], 20.03, places=1)

    def test_r2_reads_whether_the_gate_matters(self):
        self.session("lm_zx")                                               # v = u everywhere
        r = R.pooled(["lm_zx"], self.root, n=300)
        self.assertEqual({k: r[k]["r2"]["verdict"] for k in ("q", "t", "o", "whole")}, dict.fromkeys(("q", "t", "o", "whole"), "LEVEL"))
        self.assertEqual(r["t"]["u_t"]["verdict"], "HELPS")
        self.session("lm_zy", u={"q": 16.0, "t": 27.0, "o": 19.0})         # the ungated preload hurts on the full link
        r = R.pooled(["lm_zy"], self.root, n=300)
        self.assertEqual((r["t"]["r2"]["verdict"], r["t"]["u_t"]["verdict"], r["o"]["r2"]["verdict"]), ("HELPS", "HURTS", "LEVEL"))
        self.session("lm_zw", v={"q": 16.0, "t": 23.0, "o": 19.0})         # the gate holds back what would have helped
        self.assertEqual(R.pooled(["lm_zw"], self.root, n=300)["t"]["r2"]["verdict"], "HURTS")

    def test_r3_is_against_the_better_of_the_two_fixed_policies_in_the_same_cell(self):
        self.session("lm_zx")
        r = R.pooled(["lm_zx"], self.root, n=300)
        self.assertEqual((r["q"]["r3"]["best"], r["q"]["r3"]["verdict"]), ("a", "FOLLOWS"))
        self.assertEqual((r["t"]["r3"]["best"], r["t"]["r3"]["verdict"]), ("n", "BEHIND"))
        self.assertEqual((r["o"]["r3"]["best"], r["o"]["r3"]["verdict"]), ("n", "FOLLOWS"))
        self.session("lm_zy", v={"q": 16.0, "t": 17.0, "o": 18.0})
        r = R.pooled(["lm_zy"], self.root, n=300)
        self.assertEqual((r["t"]["r3"]["verdict"], r["o"]["r3"]["verdict"]), ("LEADS", "LEADS"))

    def test_r4_reads_the_twin_against_the_rule_that_learns_from_its_own_loads(self):
        self.session("lm_zx")                                               # b pays for its detections: slower than t when busy
        r = R.pooled(["lm_zx"], self.root, n=300)
        self.assertEqual({k: r[k]["r4"]["t_b"]["verdict"] for k in ("q", "t", "o")}, {"q": "LEVEL", "t": "HELPS", "o": "HELPS"})
        self.assertEqual(r["t"]["r4"]["v_b"]["verdict"], "HELPS"); self.assertAlmostEqual(r["t"]["r4"]["v_b"]["d"][0], -6.0, places=2)
        self.session("lm_zy", b={"q": 16.0, "t": 24.0, "o": 20.0})         # a blind rule that does as well as the twin, or better
        r = R.pooled(["lm_zy"], self.root, n=300)
        self.assertEqual((r["t"]["r4"]["t_b"]["verdict"], r["o"]["r4"]["t_b"]["verdict"]), ("LEVEL", "HURTS"))
        self.session("lm_zw", arms="tuvna")
        self.assertEqual(R.pooled(["lm_zw"], self.root, n=100)["t"]["r4"]["t_b"]["verdict"], "RUNNING")

    def test_the_blind_arms_own_lines(self):
        buf = io.StringIO()
        x = R.blind_lines("b", self.arm("lm_zx", "b", {"q": 16.0, "t": 26.0, "o": 23.0}, lag=6.0), self.root, out=lambda s: buf.write(s + "\n"))
        self.assertIn("b the self flag: 140 sample(s) of its own remote reads, 22 slow in 6 streak(s), 10 flip(s); probes 9 (7 while the flag read busy)", buf.getvalue())
        self.assertIn("AGAINST the middle link's state / all: quiet ", buf.getvalue())
        self.assertEqual(x["self"]["self_flips"], 10); self.assertGreater(x["against_state"]["steady"][1], 0, "it trails the link by 6 s")
        self.assertIsNone(R.blind_lines("b", "lm_zxvq_s16b4", self.root, out=lambda s: None))

    def test_a_missing_arm_reads_running_and_two_sessions_pool(self):
        self.session("lm_zx", arms="tu")
        r = R.pooled(["lm_zx"], self.root, n=100)
        self.assertEqual((r["t"]["r1"]["verdict"], r["t"]["r2"]["verdict"], r["t"]["r3"]["verdict"], r["t"]["r3"]["best"]), ("RUNNING", "RUNNING", "RUNNING", None))
        self.assertEqual(r["t"]["u_t"]["verdict"], "HELPS")
        self.session("lm_zx"); self.session("lm_zy")
        one = R.pooled(["lm_zx"], self.root, n=100); two = R.pooled(["lm_zx", "lm_zy"], self.root, n=100)
        self.assertEqual(two["t"]["r1"]["d"][2], 2 * one["t"]["r1"]["d"][2])

    def test_the_report_and_the_pilot_print_every_reading_and_the_json_is_written(self):
        self.session("lm_zx")
        buf = io.StringIO()
        r = R.report(["lm_zx"], self.root, out=lambda s: buf.write(s + "\n"), n=100)
        text = buf.getvalue()
        for needle in ("R1 v - t", "R2 v - u", "R3 v - best fixed (n)", "u - t", "R4 t - b -2.00 +- ", "| v - b -6.00 +- ",
                       "the smarter blind rule and the reaction to the middle link's switches", "lm_zx b the self flag: 140 sample(s)",
                       "lm_zx b after the link turned busy", "lm_zx t after the link turned busy", "lm_zx v after the link turned quiet", "-> HELPS", "-> LEVEL", "-> BEHIND", "(described)", "steady busy", "on-off", "whole run",
                       "lm_zx u steady busy: hits 37, in CPU memory at admission 18 (49 %)", "finished before admission 18 (+ 0 in part), after 19 (in flight 19, not started 0)",
                       "lm_zx v the gate: consulted 400 (quiet 300, busy 100", "lm_zx v the guard: 1800 lookups / admission-time loads",
                       "lm_zx v the wait predictor: predicted 20.00 s, actual 21.00 s, mean absolute error 5.00 s",
                       "lm_zx t whole run  : hits 150, in CPU memory at admission 0 (0 %)"):
            self.assertIn(needle, text, needle)
        self.assertEqual(sorted(r["preload"]), ["lm_zx t", "lm_zx u", "lm_zx v"]); self.assertEqual(sorted(r["blind"]), ["lm_zx"])
        self.assertEqual(sorted(r["reaction"]["lm_zx"]), ["lm_zx b", "lm_zx c", "lm_zx d", "lm_zx t", "lm_zx v"])
        self.assertEqual((r["reaction"]["lm_zx"]["lm_zx c"], r["blind_added"]), ({}, {}), "c and d not run yet: named, empty")
        self.assertIn("added 12-09 (described; c and d ran after the cells they are compared with): d - v -- -> RUNNING | c - u -- -> RUNNING | "
                      "d - c -- -> RUNNING | d - b -- -> RUNNING", text)
        buf = io.StringIO()
        p = R.pilot("lm_zx", self.root, out=lambda s: buf.write(s + "\n"), n=100)
        text = buf.getvalue()
        for needle in ("T281 PILOT lm_zx", "  t: 600 requests; mean TTFT quiet 16.0", "  v: 600 requests", "  b: 600 requests", "the noise the bars are set against", "v - t -4.00 +- ",
                       "v - u ", "u - t ", "| t - b -2.00 +- ", "| v - b -6.00 +- ", "b the self flag:", "b after the link turned busy",
                       "read from it before the registration binds"):
            self.assertIn(needle, text, needle)
        self.assertEqual(sorted(p), ["b", "noise", "t", "u", "v"])
        js = os.path.join(self.root, "out.json")
        real = (R.report, R.pilot)
        R.report = lambda names, root=None, out=print, n=2000: real[0](names, self.root, out=lambda s: None, n=50)
        try:
            self.assertEqual(R.main(["--session", "lm_zx", "--json", js]), 0)
        finally:
            R.report, R.pilot = real
        with open(js) as fh:
            self.assertIn("readings", json.load(fh))
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(R.main([]), 2); self.assertEqual(R.main(["--effect", "lm_zzvq_s16b4"]), 1)
        self.assertIn("T281 EFFECT lm_zzvq_s16b4: FAIL", said.getvalue())


class TheRowsWithoutTheTwin(TheReader):
    """Added 12-09 (the registration's addendum): arms c and d in the reader -- four described readings, the preload's table and
    the self flag's lines per arm. Session names no run banks (lm_zx / lm_zy)."""
    ALL = "tuvbcdna"

    def test_the_four_added_readings_carry_the_registered_words(self):
        self.session("lm_zx", arms=self.ALL)                                # d = v; c 2 s behind u on the full link, 1 s behind on-off
        r = R.pooled(["lm_zx"], self.root, n=300)
        ad = {k: {n: r[k]["added"][n]["verdict"] for n in ("d_v", "c_u", "d_c", "d_b")} for k in ("q", "t", "o")}
        self.assertEqual(ad["q"], dict.fromkeys(("d_v", "c_u", "d_c", "d_b"), "LEVEL"))
        self.assertEqual(ad["t"], {"d_v": "LEVEL", "c_u": "HURTS", "d_c": "HELPS", "d_b": "HELPS"})
        self.assertEqual(ad["o"], {"d_v": "LEVEL", "c_u": "HURTS", "d_c": "HELPS", "d_b": "HELPS"})
        self.assertAlmostEqual(r["t"]["added"]["c_u"]["d"][0], 2.0, places=2); self.assertAlmostEqual(r["t"]["added"]["d_b"]["d"][0], -6.0, places=2)
        self.assertAlmostEqual(r["t"]["means"]["c"], 22.03, places=1); self.assertAlmostEqual(r["t"]["means"]["d"], 20.03, places=1)
        self.session("lm_zy", arms=self.ALL, d={"q": 16.0, "t": 23.0, "o": 19.0})      # without the twin the gate holds back what would have helped
        r = R.pooled(["lm_zy"], self.root, n=300)
        self.assertEqual((r["t"]["added"]["d_v"]["verdict"], r["t"]["added"]["d_c"]["verdict"]), ("HURTS", "HURTS"))
        self.assertEqual([n for n, _a, _b, _w in R.ADDED], ["d_v", "c_u", "d_c", "d_b"])
        self.assertEqual([(a, b) for _n, a, b, _w in R.ADDED], [("d", "v"), ("c", "u"), ("d", "c"), ("d", "b")])

    def test_a_session_without_them_reads_running_and_the_registered_numbers_do_not_move(self):
        """c and d run after the other cells: until then every added reading is RUNNING, and adding them changes no registered number
        (the added readings draw from a generator of their own)."""
        self.session("lm_zx")
        before = R.pooled(["lm_zx"], self.root, n=200)
        self.assertEqual({n: before["t"]["added"][n]["verdict"] for n in before["t"]["added"]}, dict.fromkeys(("d_v", "c_u", "d_c", "d_b"), "RUNNING"))
        self.assertIsNone(before["t"]["means"]["c"]); self.assertIsNone(before["t"]["means"]["d"])
        self.session("lm_zx", arms="cd")
        after = R.pooled(["lm_zx"], self.root, n=200)
        for key in R.KEYS:
            for name in ("r1", "r2", "r3", "u_t"):
                self.assertEqual(after[key][name]["d"], before[key][name]["d"], (key, name))
            for name in ("t_b", "v_b"):
                self.assertEqual(after[key]["r4"][name]["d"], before[key]["r4"][name]["d"], (key, name))
            for k in "tuvbna":
                self.assertEqual(after[key]["means"][k], before[key]["means"][k], (key, k))
        self.assertEqual(after["t"]["added"]["d_v"]["verdict"], "LEVEL")
        self.assertIn("rng_added = random.Random(seed + 1)", read(READER))

    def test_c_and_d_in_the_preloads_table_and_the_hooks_counters(self):
        c = R.preload_table(self.arm("lm_zx", "c", {"q": 16.0, "t": 22.0, "o": 20.0}), self.root)
        self.assertEqual((c["t"]["hits"], c["t"]["queued"], c["t"]["started"], c["t"]["gate_refused"], c["whole"]["queued"]), (37, 37, 37, 0, 150))
        d = R.preload_table(self.arm("lm_zx", "d", {"q": 16.0, "t": 20.0, "o": 19.0}), self.root)
        self.assertEqual((d["t"]["hits"], d["t"]["remote_waiting"], d["t"]["queued"], d["t"]["gate_refused"], d["q"]["gate_refused"]), (37, 37, 19, 18, 0))
        hc = R.hook_counters(R.arm_name("lm_zx", "d"), self.root)
        self.assertEqual((hc["gate_self"], hc["gate_checks"], hc["gate_quiet"], hc["gate_busy"], hc["gate_fit"], hc["gate_skip"]), (1, 400, 310, 90, 200, 38))
        self.assertEqual((hc["gate_own_priced"], hc["gate_quiet_priced"], hc["gate_held_priced"], hc["gate_floor_priced"], hc["gate_left_priced"]), (120, 80, 30, 8, 0))
        self.assertEqual((hc["self_samples"], hc["self_flips"], hc["twin_busy_records"]), (140, 10, 0), "its own flag, and no twin record read")
        hc = R.hook_counters(R.arm_name("lm_zx", "c"), self.root)
        self.assertEqual((hc["gate_self"], hc["gate_checks"], hc["net_started"], hc["self_samples"]), (0, 0, 280, 140))
        self.assertEqual(R.hook_counters(R.arm_name("lm_zx", "v"), self.root)["gate_self"], 0)

    def test_their_effect_check_asks_for_no_twin(self):
        name = R.arm_name("lm_zy", "d"); self.fx.arm(name, twin_ok=False); self.serve(name, "d", twin_banner=False)
        self.assertTrue(R.effect(name, root=self.root)[0], "an arm that does not read the twin is not asked for the poller")

    def test_the_report_prints_them(self):
        self.session("lm_zx", arms=self.ALL)
        buf = io.StringIO()
        r = R.report(["lm_zx"], self.root, out=lambda s: buf.write(s + "\n"), n=100)
        text = buf.getvalue()
        for needle in ("added 12-09, run after the other cells: c b + the preload, d c + the deadline gate on the host's own measurements",
                       "added 12-09 (described; c and d ran after the cells they are compared with): d - v ", " | c - u +2.00 +- ", " | d - c -2.00 +- ",
                       " | d - b -6.00 +- ", "R1 v - t", "R4 t - b -2.00 +- ",
                       "lm_zx c steady busy: hits 37, in CPU memory at admission 18 (49 %)", "lm_zx d steady busy: hits 37, in CPU memory at admission 0 (0 %)",
                       "lm_zx d the gate (no twin): consulted 400 (the self flag read quiet 310, busy 90); fits 200 (40 on a busy path), refused 38, "
                       "dropped at the start 2, no wait estimate 0, no rate 0; priced at the worker's own fresh rate 120, the quiet rate 80, the last "
                       "slow read held 30, the slow threshold 8",
                       "lm_zx v the gate: consulted 400 (quiet 300, busy 100", "lm_zx c the self flag: 140 sample(s) of its own remote reads",
                       "lm_zx d the self flag: 140 sample(s)", "lm_zx b the self flag: 140 sample(s)", "lm_zx c after the link turned busy",
                       "lm_zx d after the link turned quiet"):
            self.assertIn(needle, text, needle)
        self.assertNotIn("lm_zx c the gate", text, "arm c has no gate"); self.assertNotIn("lm_zx d the gate: consulted", text)
        self.assertEqual(sorted(r["preload"]), ["lm_zx c", "lm_zx d", "lm_zx t", "lm_zx u", "lm_zx v"])
        self.assertEqual(sorted(r["blind_added"]), ["lm_zx c", "lm_zx d"]); self.assertEqual(sorted(r["blind"]), ["lm_zx"])
        self.assertEqual(r["readings"]["t"]["added"]["c_u"]["verdict"], "HURTS")
        self.assertTrue(all(k in r["readings"]["t"]["means"] for k in "cd"))

    def test_the_pilots_arms_are_unchanged(self):
        self.session("lm_zx", arms=self.ALL)
        p = R.pilot("lm_zx", self.root, out=lambda s: None, n=50)
        self.assertEqual(sorted(p), ["b", "noise", "t", "u", "v"], "the pilot ran t u v b: c and d are not read into it")
        self.assertEqual((R.PRELOAD_ARMS, R.REACT_ARMS, R.ADDED_ARMS), (("u", "v", "k"), ("b", "t", "v"), ("c", "d")))
        self.assertEqual(R.ARMS, ("t", "u", "v", "b", "c", "d", "k", "n", "a"))


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_readings_and_disclosures(self):
        t = read(NOTE)
        head = t.split("\n", 4)[2] + t.split("\n", 4)[0]   # DRAFT before the pilot, BINDING after it -- the test must survive the task's own run
        self.assertTrue("DRAFT" in head or "BINDING" in head, head[:120])
        for needle in ("T281", "R1", "R2", "R3", "R4", "t - b", "v - b", "RLKV_SCHED_NET_SELF_FLAG=1", "pays for each detection with slow loads",
                       "t u v b n a", "v - t", "v - u", "HELPS", "LEVEL", "HURTS", "LEADS", "FOLLOWS", "BEHIND", "fails if", "2 SE",
                       "q t q o q t q o q o", "lm_tx1", "lm_tx2", "lm_txp1", "RLKV_PREFETCH_NET=1", "RLKV_PREFETCH_NET_TWIN_GATE", "deadline", "skip",
                       "RLKV_T281_QUIET_MBPS", "540", "chunk in flight", "ONE connection", "Not carried over", "new code", "emulated", "one model",
                       "rides the same link", "left bandwidth", "the control", "CPU memory at admission", "pilot",
                       "RLKV_T281_EVERY_RANK=1", "ONE rank's count"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "smart ", "tbw"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_addendum_names_the_two_added_arms_their_order_in_time_and_the_four_readings(self):
        t = read(NOTE)
        self.assertEqual(t.count("\n## ADDENDUM"), 1); add = t[t.index("\n## ADDENDUM"):]
        self.assertGreater(t.index("\n## ADDENDUM"), t.index("\n## 8. Disclosures"), "after section 8: sections 1-8 stand as registered")
        for needle in ("12-09", "after the registered sessions had started", "on the user's word", "| c |", "| d |", "RLKV_SCHED_NET_SELF_FLAG=1",
                       "RLKV_PREFETCH_NET=1", "RLKV_PREFETCH_NET_SELF_GATE=deadline", "lm_tx1", "lm_tx2", "after the other", "later in time",
                       "skips", "d - v", "c - u", "d - c", "d - b", "HELPS", "LEVEL", "HURTS", "2 SE", "described", "not registered as primary",
                       "the worker's own", "60 s", "quiet", "held", "270 MB/s", "0.8", "its own rate", "first run on the live engine",
                       "logs/T281_RESUME"):
            self.assertIn(needle, add, needle)
        self.assertNotRegex(add.lower(), r"falsif")
        head = t[:t.index("\n## ADDENDUM")]
        self.assertIn("**Status: BINDING since 2026-12-08 18:35", head); self.assertIn("One reading added from the pilot before any session: R1u.**", head)
        self.assertIn("## 3. Arms (one session runs t u v b n a)", head, "the registered arms table is not rewritten")
        self.assertNotIn("SELF_GATE", head)

    def test_the_readmes_and_the_names_table_carry_the_new_files(self):
        names = read(os.path.join(REPO, "docs", "NAMES.md"))
        for f in ("experiments/network_tier/run_network_preload.sh", "experiments/network_tier/launch_network_preload.sh",
                  "tools/analysis/analyze_network_preload.py", "docs/notes/network_preload_2026-12-08.md",
                  "tests/test_network_preload_hook.py", "tests/test_network_preload_experiment.py", "tests/test_network_self_flag.py",
                  "tests/test_network_self_gate.py"):
            self.assertIn(f"| `{f}` | T281 |", names, f)
            self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
            self.assertNotRegex(os.path.basename(f), r"t\d{3}|step|stage|slide")                      # descriptive names only
        rd = read(os.path.join(NT, "README.md"))
        for needle in ("touch logs/T281_GO", "RLKV_T281_MODE=pilot", "RLKV_T281_MODE=full", "launch_network_preload.sh", "run_network_preload.sh",
                       "analyze_network_preload.py --pilot lm_txp1", "analyze_network_preload.py --session lm_tx1 lm_tx2", "RLKV_PREFETCH_NET=1",
                       "RLKV_PREFETCH_NET_TWIN_GATE=deadline|skip", "RLKV_T281_QUIET_MBPS", "docs/notes/network_preload_2026-12-08.md"):
            self.assertIn(needle, rd, needle)
        self.assertIn("T281", read(os.path.join(REPO, "experiments", "README.md")))
        self.assertIn("`analyze_network_preload.py`", read(os.path.join(REPO, "tools", "README.md")))
        cfg = read(os.path.join(REPO, "config", "README.md"))
        self.assertIn("`RLKV_PREFETCH_NET=1`", cfg); self.assertIn("`RLKV_PREFETCH_NET_TWIN_GATE=skip\\|deadline`", cfg)
        self.assertIn("`RLKV_SCHED_NET_SELF_FLAG=1`", cfg); self.assertIn("RLKV_SCHED_NET_SELF_FLAG=1", rd)
        self.assertIn("`RLKV_PREFETCH_NET_SELF_GATE=deadline`", cfg); self.assertIn("RLKV_PREFETCH_NET_SELF_GATE=deadline", rd)
        for needle in ("arms c and d", "touch logs/T281_RESUME", "d - v", "c - u", "d - c", "d - b"):
            self.assertIn(needle, rd, needle)
        for f in (RUNNER, LAUNCHER, READER):
            self.assertIn("T281", read(f).split("\n", 4)[1] + read(f).split("\n", 4)[0] + read(f).split("\n", 4)[2], f)

    def test_nothing_in_the_new_files_speaks_of_the_drive_beyond_the_hold_it_does_not_obey(self):
        for f in (RUNNER, LAUNCHER, READER, NOTE):
            low = read(f).lower()
            for word in ("wear", "smart ", "tbw", "reallocat"):
                self.assertNotIn(word, low, (f, word))


if __name__ == "__main__":
    unittest.main()
