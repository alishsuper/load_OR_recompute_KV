"""baselines/*.env are exactly what the runners set for each baseline (12-04, the user: the baselines folder should let a teammate run
each baseline). Each file's KEY=VALUE settings must equal the arm's recorded environment in config/arms_ttft_under_changing_load.md,
for every model -- the offline estimate with each model's two fitted constants (listed in the file's comments) swapped in."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = {"always_load.env": "a", "always_recompute.env": "n", "offline_estimate.env": "e", "load_and_preload.env": "h"}
MODELS = ("Llama-3.1-8B", "Qwen3-8B", "Mistral-7B")


def settings(text):
    """KEY=VALUE lines (comments and blank lines dropped, trailing comments stripped)."""
    out = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def recorded(arm):
    """{model: settings} for one arm, from the record of every arm's environment."""
    with open(os.path.join(REPO, "config", "arms_ttft_under_changing_load.md")) as fh:
        text = fh.read()
    sec = re.search(r"^## .*-- arm `%s`\n(.*?)(?=^## |\Z)" % arm, text, re.S | re.M).group(1)
    return {m: settings(block) for m, block in re.findall(r"\*\*(.+?)\*\* .*?```\n(.*?)```", sec, re.S)}


class EachBaselineFileIsWhatRan(unittest.TestCase):
    def test_every_model_matches(self):
        for name, arm in FILES.items():
            with open(os.path.join(REPO, "baselines", name)) as fh:
                text = fh.read()
            mine = settings(text)
            rec = recorded(arm)
            self.assertEqual(sorted(rec), sorted(MODELS), (name, sorted(rec)))
            for model, env in rec.items():
                want = dict(mine)
                if arm == "e" and model != "Llama-3.1-8B":       # the file sets Llama's constants and lists the others
                    m = re.search(r"%s:\s+RLKV_SCHED_OFFLINE_P_US=(\d+)\s+RLKV_SCHED_OFFLINE_RS_MBPS=(\d+)" % re.escape(model), text)
                    self.assertIsNotNone(m, (name, model))
                    want["RLKV_SCHED_OFFLINE_P_US"], want["RLKV_SCHED_OFFLINE_RS_MBPS"] = m.group(1), m.group(2)
                self.assertEqual(want, env, (name, model))

    def test_the_readme_lists_every_file(self):
        with open(os.path.join(REPO, "baselines", "README.md")) as fh:
            readme = fh.read()
        for name in FILES:
            self.assertIn(name, readme)


if __name__ == "__main__":
    unittest.main()
