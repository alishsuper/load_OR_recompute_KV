#!/usr/bin/env python3
"""T278 (2026-12-05): A REAL DATA LOADER AS THE OTHER JOB ON THE CPU -- in place of tools/cotenants/cpu_cotenant.py's memory copies.
N worker processes tokenize real text (Wikipedia articles, data/workload/_corpus_cache/minchars20000.jsonl) with Llama-3.1-8B's own
tokenizer, as fast as they can, one core each (TOKENIZERS_PARALLELISM=false), until SIGTERM or until the parent named by --parent-pid
dies: what a training job's data loader does beside a serving engine. The 12-04 pilot (~/rlkv_ops/step28, heavy set): 48 processes
held the CPU at 99 % and cut the bare CPU->GPU copy to 8.76 GB/s, as the memory-copy job did (8.58).

It prints the memory-copy job's line format, so the schedule driver and every reader keep working unchanged:

    CPUJOB START t=<epoch> workers=<N> buf_mb=0 kind=data_loader
    CPUJOB t=<epoch> workers=<alive> gb_s=<GB of text tokenized in the last second, all workers> tok_s=<tokens a second>
    CPUJOB END t=<epoch> workers=<N> secs=<s> gb=<GB of text tokenized in all> tokens=<tokens in all>

(buf_mb=0: there is no copy buffer; gb_s / gb count the TEXT tokenized, not memory copied.) Like the memory-copy job it accepts and
ignores a writer's arguments (--dir, --rate-mbps, --max-gb), writes nothing to any drive, and its workers die with it
(PR_SET_PDEATHSIG).

    tools/cotenants/data_loader_cotenant.py --workers 44 [--secs S] [--corpus F] [--tokenizer F | --model ID] [--parent-pid P]
"""
import argparse
import ctypes
import glob
import json
import multiprocessing as mp
import os
import signal
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORPUS = os.path.join(REPO, "data", "workload", "_corpus_cache", "minchars20000.jsonl")
MODEL = "unsloth/Llama-3.1-8B-Instruct"          # the model of the published Llama-3.1-8B runs (config/README.md)
DOCS = 2000                                      # documents each worker cycles through (~40 MB of text)
BATCH = 8


def hub_cache():
    """The local Hugging Face hub cache, as huggingface_hub resolves it (HF_HUB_CACHE, then HF_HOME/hub, then ~/.cache/huggingface/hub)."""
    if os.environ.get("HF_HUB_CACHE"):
        return os.environ["HF_HUB_CACHE"]
    if os.environ.get("HF_HOME"):
        return os.path.join(os.environ["HF_HOME"], "hub")
    return os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")


def find_tokenizer(model=MODEL, cache=None):
    """The newest local snapshot's tokenizer.json of a model id; None if the model is not in the cache."""
    root = os.path.join(cache or hub_cache(), "models--" + model.replace("/", "--"), "snapshots")
    found = sorted(glob.glob(os.path.join(root, "*", "tokenizer.json")), key=os.path.getmtime)
    return found[-1] if found else None


def load_texts(corpus, n=DOCS):
    texts = []
    with open(corpus) as fh:
        for line in fh:
            try:
                t = json.loads(line).get("text") or ""
            except ValueError:
                continue
            if t:
                texts.append(t)
            if len(texts) >= n:
                break
    return texts


def _die_with_parent():
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)      # PR_SET_PDEATHSIG
    except OSError:
        pass


def _worker(tokenizer, corpus, wid, nbytes, ntok, ppid):
    _die_with_parent()
    if os.getppid() != ppid:                       # the parent died before the prctl took effect
        os._exit(0)
    signal.signal(signal.SIGTERM, lambda *a: os._exit(0))
    os.environ["TOKENIZERS_PARALLELISM"] = "false"   # one core a worker: the worker count sets the load
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(tokenizer)
    texts = load_texts(corpus)
    if not texts:
        os._exit(3)
    sizes = [len(t.encode("utf-8")) for t in texts]
    i = (wid * BATCH) % len(texts)
    while True:
        j = min(i + BATCH, len(texts))
        enc = tok.encode_batch(texts[i:j])
        nbytes.value += sum(sizes[i:j]); ntok.value += sum(len(e.ids) for e in enc)
        i = j if j < len(texts) else 0


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def run(workers, tokenizer, corpus, secs=None, parent_pid=None, out=sys.stdout):
    ctx = mp.get_context("fork")
    nb = [ctx.Value("q", 0, lock=False) for _ in range(workers)]
    nt = [ctx.Value("q", 0, lock=False) for _ in range(workers)]
    me = os.getpid()
    procs = [ctx.Process(target=_worker, args=(tokenizer, corpus, w, nb[w], nt[w], me), daemon=True) for w in range(workers)]
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *a: stop.__setitem__("now", True))
    signal.signal(signal.SIGINT, lambda *a: stop.__setitem__("now", True))
    t0 = time.time()
    for p in procs:
        p.start()
    print(f"CPUJOB START t={int(t0)} workers={workers} buf_mb=0 kind=data_loader", file=out, flush=True)
    last_b = last_t = 0
    try:
        while not stop["now"]:
            time.sleep(1.0)
            b = sum(c.value for c in nb); t = sum(c.value for c in nt)
            alive = sum(1 for p in procs if p.is_alive())
            print(f"CPUJOB t={int(time.time())} workers={alive} gb_s={(b - last_b) / 1e9:.3f} tok_s={t - last_t}", file=out, flush=True)
            last_b, last_t = b, t
            if secs is not None and time.time() - t0 >= secs:
                break
            if parent_pid and not _alive(parent_pid):
                break
            if alive == 0:
                break
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
        for p in procs:
            p.join(timeout=5)
            if p.is_alive():
                p.kill()
        b = sum(c.value for c in nb); t = sum(c.value for c in nt)
        print(f"CPUJOB END t={int(time.time())} workers={workers} secs={time.time() - t0:.0f} gb={b / 1e9:.0f} tokens={t}", file=out, flush=True)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 8) - 4))
    ap.add_argument("--secs", type=float, default=None)
    ap.add_argument("--parent-pid", type=int, default=None)
    ap.add_argument("--corpus", default=CORPUS)
    ap.add_argument("--tokenizer", default=None)
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--dir"); ap.add_argument("--rate-mbps"); ap.add_argument("--max-gb")       # a writer's; accepted and ignored
    a = ap.parse_args(argv)
    tok = a.tokenizer or find_tokenizer(a.model)
    if not tok or not os.path.exists(tok):
        print(f"CPUJOB FAIL no tokenizer.json for {a.model} in {hub_cache()} (pass --tokenizer)", file=sys.stderr)
        return 2
    if not os.path.exists(a.corpus):
        print(f"CPUJOB FAIL no corpus at {a.corpus}", file=sys.stderr)
        return 2
    return run(a.workers, tok, a.corpus, a.secs, a.parent_pid)


if __name__ == "__main__":
    sys.exit(main())
