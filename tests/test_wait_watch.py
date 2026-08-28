"""wait_watch: live lookup-wait guard for every engine; alerts on a slow Llama, logs Qwen, re-arms per engine."""
import os
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "scripts", "wait_watch.sh")


def metrics(model, count, total):
    return (f'vllm:kv_offload_lookup_async_delay_seconds_count{{engine="0",model_name="{model}"}} {count}.0\n'
            f'vllm:kv_offload_lookup_async_delay_seconds_sum{{engine="0",model_name="{model}"}} {total}\n'
            f'vllm:kv_offload_tiering_lookup_async_delay_seconds_sum{{engine="0",model_name="{model}"}} 1.0\n')


def run(model, count, total, secs=2.5):
    d = tempfile.mkdtemp()
    mf, log, flag = (os.path.join(d, n) for n in ("m.txt", "w.csv", "FLAG"))
    open(mf, "w").write(metrics(model, count, total))
    env = dict(os.environ, WAIT_WATCH_METRICS_FILE=mf, WAIT_WATCH_LOG=log, WAIT_WATCH_FLAG=flag)
    p = subprocess.Popen(["bash", S, "1", "12.8", "1200"], env=env, start_new_session=True)
    try:
        time.sleep(secs)
    finally:
        os.killpg(p.pid, 9); p.wait(timeout=5)
    rows = open(log).read().splitlines()[1:]
    return rows, (open(flag).read() if os.path.exists(flag) else "")


class WaitWatchTest(unittest.TestCase):
    def test_slow_llama_over_min_lookups_raises_the_flag_once(self):
        rows, flag = run("/home/x/models/llama-2-7b-hf", 2000, 2000 * 15.6)
        self.assertIn("WAIT_SLOW", flag); self.assertIn("wait=15.60s", flag)
        self.assertNotIn("/home/x/", open(os.path.join(REPO, "logs", "wait_watch.log")).read() if os.path.exists(os.path.join(REPO, "logs", "wait_watch.log")) else "", "the test must not write into the real log")
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(sum(1 for r in rows if r.endswith(",1")), 1, "alerted once per engine, not every poll")
        self.assertTrue(all(",llama-2-7b-hf,2000,15.60," in r or "/llama-2-7b-hf,2000,15.60," in r for r in rows))

    def test_fast_llama_and_few_lookups_do_not_alert(self):
        rows, flag = run("/home/x/models/llama-2-7b-hf", 2000, 2000 * 7.9)
        self.assertEqual(flag, "")
        rows, flag = run("/home/x/models/llama-2-7b-hf", 600, 600 * 15.6)
        self.assertEqual(flag, "", "fill-phase noise: below MIN_LOOKUPS never alerts")

    def test_qwen_is_logged_never_alerted(self):
        rows, flag = run("Qwen/Qwen2.5-7B-Instruct", 3000, 3000 * 3.5)
        self.assertEqual(flag, ""); self.assertGreaterEqual(len(rows), 1)
        self.assertIn("Qwen/Qwen2.5-7B-Instruct,3000,3.50,0", rows[0])

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
