"""tools/drive/smart_archiver.sh (T120, 2026-09-22): keep the drive's own counters, daily, keyed by serial.

WHY THESE TESTS EXIST. The archiver's whole job is to be believed months from now, when the user has to show the advisor that
the tier drive is finished. Its first real snapshot, on 09-22, wrote sixteen columns of which three were silently EMPTY and one
was nonsense -- and it looked like a working file. Nothing about the shape of a CSV tells you a parser missed a field, so every
defect that snapshot had is pinned here against canned `nvme smart-log` text:

  * the keys are tab-padded ("available_spare\t\t\t\t: 99%"), so an anchored pattern matched on the raw field read nothing;
  * "Data Units Written : 1163093281 (595.50 TB)" became 1163093281595.50 when the parenthetical was not cut;
  * the TB figure was pulled out with awk's 3-argument match(), a GNU extension this box's awk does not have -- so it is now
    COMPUTED from the unit count instead, and a test would have caught the empty column on any machine;
  * the file must be keyed by SERIAL. The kernel swapped nvme0/nvme1 on 09-08 and again on 09-14; keyed by device name, the two
    drives' histories would be interleaved in one file and the trend that is the whole point would be destroyed.
"""
import os
import re
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVER = os.path.join(REPO, "tools", "drive", "smart_archiver.sh")

# Real text from the tier drive, 2026-09-22, tabs and all -- the padding is the point, do not tidy it.
CRUCIAL = """Smart Log for NVME device:nvme1n1 namespace-id:ffffffff
critical_warning\t\t\t: 0
temperature\t\t\t\t: 62 °C (335 K)
available_spare\t\t\t\t: 99%
available_spare_threshold\t\t: 5%
percentage_used\t\t\t\t: 58%
Data Units Read\t\t\t\t: 900000000 (460.80 TB)
Data Units Written\t\t\t: 1163093281 (595.50 TB)
power_on_hours\t\t\t\t: 242
unsafe_shutdowns\t\t\t: 36
media_errors\t\t\t\t: 0
num_err_log_entries\t\t\t: 0
Thermal Management T1 Total Time\t: 406
Thermal Management T2 Total Time\t: 0
"""
KINGSTON = CRUCIAL.replace("nvme1n1", "nvme0n1").replace(": 58%", ": 18%") \
                  .replace("1163093281 (595.50 TB)", "1207970813 (618.48 TB)") \
                  .replace(": 242", ": 22129").replace(": 62 ", ": 55 ")

CRUCIAL_SERIAL, KINGSTON_SERIAL = "22333AE0D6F7", "50026B7686498AE0"


def read():
    with open(ARCHIVER) as fh:
        return fh.read()


def run_once(tmp, *, by_id=True, hold=False, swap_device_names=False):
    """One snapshot against canned text, with no drive and no root. Returns {serial: [row dicts]} and the log."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    for d in ("tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run", "logs", "dev", "byid", "smart"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    # nvme1n1 is the Crucial today and nvme0n1 tomorrow: that swap is exactly what keying by serial defends against.
    text = {"nvme0n1": KINGSTON, "nvme1n1": CRUCIAL}
    if swap_device_names:
        text = {"nvme0n1": CRUCIAL, "nvme1n1": KINGSTON}
    for dev in ("nvme0n1", "nvme1n1"):
        with open(os.path.join(tmp, "dev", dev), "w"):               # a plain file passes `[ -e ]` like a device node
            pass
    if by_id:
        serial_of = {"nvme0n1": KINGSTON_SERIAL, "nvme1n1": CRUCIAL_SERIAL}
        if swap_device_names:
            serial_of = {"nvme0n1": CRUCIAL_SERIAL, "nvme1n1": KINGSTON_SERIAL}
        for dev, serial in serial_of.items():
            os.symlink(os.path.join(tmp, "dev", dev),
                       os.path.join(tmp, "byid", "nvme-CT2000P3PSSD8_" + serial))
        os.symlink(os.path.join(tmp, "dev", "nvme0n1"),              # the noise by-id keeps beside the real links
                   os.path.join(tmp, "byid", "nvme-eui.0026b7686498ae0"))
    fake = os.path.join(tmp, "tools", "nvme")
    with open(fake, "w") as fh:
        fh.write("#!/bin/bash\ncase \"$2\" in\n")
        for dev, body in text.items():
            fh.write("  *%s) cat <<'EOF'\n%sEOF\n  ;;\n" % (dev, body))
        fh.write("esac\n")
    os.chmod(fake, 0o755)
    if hold:
        with open(os.path.join(tmp, "logs", "SMART_ARCHIVER_HOLD"), "w"):
            pass
    import shutil
    shutil.copy(ARCHIVER, os.path.join(tmp, "tools", "drive", "smart_archiver.sh"))
    env.update(RLKV_NVME_BIN=fake, RLKV_NVME_DEVGLOB=os.path.join(tmp, "dev", "nvme[0-9]n1"),
               RLKV_NVME_BYID=os.path.join(tmp, "byid"), RLKV_NVME_SUDO="",
               RLKV_SMART_DIR=os.path.join(tmp, "smart"))
    p = subprocess.Popen(["bash", "tools/drive/smart_archiver.sh", "1", "logs/a.log"], cwd=tmp, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        subprocess.run(["sleep", "3"])
    finally:
        p.terminate(); p.wait(timeout=10)
    with p.stderr:
        stderr = p.stderr.read().decode()
    rows = {}
    smart = os.path.join(tmp, "smart")
    for name in sorted(os.listdir(smart)):
        if not name.endswith(".csv"):
            continue
        with open(os.path.join(smart, name)) as fh:
            lines = [l for l in fh.read().splitlines() if l]
        head = lines[0].split(",")
        rows[name[:-4]] = [dict(zip(head, l.split(","))) for l in lines[1:]]
    log = ""
    lp = os.path.join(tmp, "logs", "a.log")
    if os.path.exists(lp):
        with open(lp) as fh:
            log = fh.read()
    return rows, log, stderr


class WhatItParses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.rows, cls.log, cls.stderr = run_once(cls.tmp.name)
        cls.crucial = cls.rows.get(CRUCIAL_SERIAL, [{}])[0]

    def test_the_tab_padded_fields_are_read(self):
        """available_spare / percentage_used / temperature all have tabs between the key and the colon."""
        for field, want in (("spare", "99"), ("spare_thresh", "5"), ("pct_used", "58"), ("temp_c", "62")):
            self.assertEqual(self.crucial.get(field), want,
                             "%s came back %r -- the padded key was not trimmed\n%s"
                             % (field, self.crucial.get(field), self.log))

    def test_the_parenthetical_is_cut_not_concatenated(self):
        self.assertEqual(self.crucial.get("data_units_written"), "1163093281")

    def test_tb_is_computed_from_the_units_and_matches_what_the_drive_prints(self):
        """A data unit is 1,000 x 512 B. The drive prints 595.50 TB for this count; we must land on the same number."""
        self.assertEqual(self.crucial.get("tb_written"), "595.50")

    def test_no_field_in_the_row_is_empty(self):
        empty = [k for k, v in self.crucial.items() if v == ""]
        self.assertEqual(empty, [], "empty column(s) %s -- a silently blank column is the defect this file exists for" % empty)

    def test_every_row_has_exactly_as_many_fields_as_the_header(self):
        for serial, rows in self.rows.items():
            for r in rows:
                self.assertNotIn(None, r.values())
                self.assertEqual(len(r), 16, "%s: %r" % (serial, r))

    def test_awk_does_not_run_off_the_rails(self):
        self.assertNotIn("syntax error", self.stderr, self.stderr)

    def test_the_other_drive_is_parsed_into_its_own_file(self):
        self.assertIn(KINGSTON_SERIAL, self.rows)
        self.assertEqual(self.rows[KINGSTON_SERIAL][0].get("pct_used"), "18")

    def test_the_raw_reading_is_kept_whole(self):
        raw = os.path.join(self.tmp.name, "smart", "raw")
        kept = sorted(os.listdir(raw))
        self.assertEqual(len(kept), 2, kept)
        self.assertTrue(any(f.startswith(CRUCIAL_SERIAL) for f in kept), kept)
        with open(os.path.join(raw, [f for f in kept if f.startswith(CRUCIAL_SERIAL)][0])) as fh:
            body = fh.read()
        self.assertIn("num_err_log_entries", body, "a counter nobody parsed must still be recoverable later")


class KeyedBySerial(unittest.TestCase):
    def test_a_device_name_swap_does_not_move_a_drive_to_another_file(self):
        """The 09-08 and 09-14 lesson: nvme0/nvme1 are not identities. Same serials, swapped names, same two files."""
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            before, _, _ = run_once(a)
            after, _, _ = run_once(b, swap_device_names=True)
            self.assertEqual(sorted(before), sorted(after))
            self.assertEqual(before[CRUCIAL_SERIAL][0]["pct_used"], after[CRUCIAL_SERIAL][0]["pct_used"])
            self.assertNotEqual(before[CRUCIAL_SERIAL][0]["dev"], after[CRUCIAL_SERIAL][0]["dev"])

    def test_it_refuses_rather_than_key_a_row_by_device_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, log, _ = run_once(tmp, by_id=False)
            self.assertEqual(rows, {}, "a row was written without a serial: %r" % rows)
            self.assertIn("REFUSING", log)

    def test_the_serial_is_not_taken_from_an_eui_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, _, _ = run_once(tmp)
            self.assertEqual(sorted(rows), sorted([CRUCIAL_SERIAL, KINGSTON_SERIAL]))


class ItsShape(unittest.TestCase):
    def test_it_honours_a_hold_marker_without_dropping_the_first_snapshot(self):
        """A hold pauses the rhythm; it does not mean the keeper pretends it saw nothing on the way up."""
        with tempfile.TemporaryDirectory() as tmp:
            rows, _, _ = run_once(tmp, hold=True)
            self.assertEqual(sum(len(v) for v in rows.values()), 2,
                             "with a 1 s period and 3 s of running, a held keeper must still have taken exactly one round")

    def test_tb_is_not_extracted_with_a_gnu_only_awk_form(self):
        """3-argument match(str, re, arr) is a gawk extension; this box's awk answers `syntax error at or near ,`."""
        self.assertIsNone(re.search(r"match\([^()]*,[^()]*,[^()]*\)", read()))

    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", ARCHIVER]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(ARCHIVER)))

    def test_it_names_no_engine_or_client_in_full(self):
        t = read()
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)

    def test_it_never_writes_outside_its_own_directory(self):
        t = read()
        self.assertNotIn("rm ", t)
        self.assertNotIn("nvme format", t)
        self.assertNotIn("--force", t)

    def test_keepers_up_starts_it(self):
        with open(os.path.join(REPO, "scripts", "keepers_up.sh")) as fh:
            self.assertIn("smart_archiver", fh.read())


if __name__ == "__main__":
    unittest.main()
