# T95: the parity claim across SIX sessions -- the disk tier never costs anything against cpu-only; its gain is a session-level quantity (2026-10-01 01:50)

T81's stock-anchor runner verbatim, three more sessions (suffixes n3 / n4 / n5, 09-30 15:59 -> 23:54), Crucial, LMCache 0.5.4 at
2 x 200 GB, Llama-2 TP2, 1,000 requests per arm, native vLLM / LMCache cpu-only / LMCache disk + both mechanisms. All nine arms
banked with verdict PASS; every effect gate PASS. Beside the three banked sessions of the same configuration (T76, T81, T88) this
gives six sessions of cpu-only -> both and five of the native anchor.

## The six sessions (paired on request index, n = 1,000 each; ms)

    session              native    cpu-only    both      t_a native -> cpu-only    t_b cpu-only -> both
    T76  (09-11 05:38)     --       7,624      7,644             --                   +20 +/- 63
    T81  (09-11 21:40)   6,963      7,604      7,312         +641 +/- 19             -291 +/- 61
    T88  (09-13 13:17)   7,005      7,631      7,587         +626 +/- 21              -44 +/- 62
    n3   (09-30 15:59)   7,026      7,679      7,541         +653 +/- 15             -138 +/- 59
    n4   (09-30 18:38)   7,079      7,680      7,557         +601 +/- 15             -122 +/- 64
    n5   (09-30 21:16)   7,063      7,670      7,358         +607 +/- 18             -312 +/- 58

    between-session SD      46          32        133              22                      132
    mean                  7,027       7,648     7,500             +626                    -148

## The numbers the paper can use

* **t_b, cpu-only -> both: -148 ms, between-session SD 132 ms, six sessions.** The mean of the six session estimates is
  -148 +/- 54 (SE of the mean), 95 % t-interval (5 df) **-286 to -9 ms**; precision-weighted it is -153 +/- 25, but that weight
  ignores the session component and is NOT the interval to quote. The within-session variance (mean SE^2 = 61^2) accounts for
  a small part of the spread: the session component alone is SD ~117 ms.
* **The spread lives in the both arm.** cpu-only moves 32 ms across six sessions, native 46 ms across five; the both arm moves
  133 ms, the same as t_b. The disk path (reads ~740 GB, writes ~606 GB per arm, identical in every session) is what varies
  between sessions; nothing in the arms' own logs explains which sessions land low (T81, n5) and which near zero (T76, T88).
* **t_a, native -> cpu-only: +626 ms, SD 22, five sessions** -- LMCache's CPU tier costs ~0.6 s against native vLLM on Llama,
  the most stable number in the ladder (Qwen: -649, T84).

## Against the registration (data/task_queue.json T95)

passes_if "a between-session SD for the both arm and for cpu-only, and a pooled parity interval": MET -- SD 133 (both), 32
(cpu-only), pooled interval above. fails_if "the SD exceeds 300 ms (parity re-worded as a range)": NOT triggered (132).
Per session: n3 VALID EXPECTED (-138), n4 VALID EXPECTED (-122), n5 VALID but OUTSIDE its band (-312; the band was +/- 300 of
T76's +20, i.e. a single-session parity test).

## Reading

1. **"Parity" undersells it and a point estimate oversells it.** No session has the disk tier worse than cpu-only by more than
   its own noise (the worst is T76's +20 +/- 63); the six-session interval excludes zero on the favourable side. The honest
   sentence: *"with both mechanisms the disk tier costs nothing against LMCache's cpu-only tier and saves ~150 ms on average
   (six sessions, -286 to -9 ms; between-session SD 132 ms)."* Never "saves 312 ms" or "saves 291 ms" -- those are the two low
   sessions.
2. **Any single-session difference involving the disk arm needs ~130 ms of session slack** before it means anything across
   sessions. Within a session the pair is fine (the control runs beside the treatment); across sessions, a both-arm level that
   moved 130 ms is expected. This is why every comparison in the deck is within-session (control beside treatment).
3. **What the SD is not:** it is not a slow drift between nights -- n3 -> n4 -> n5 ran back to back in one evening and still
   span -122 to -312, most of the six-session range.

## Caveats, recorded
* n3's first arm (lm_n3_stock, START 16:25:20) shared the host with ~3 minutes of a full test suite at its start (16:26-16:29,
  the T132 branch commit, stopped by hand); the stock arm has no disk path and its mean (7,026) sits inside the native spread (SD 46), so it
  is kept. n5's first arm (lm_n5_stock, also native, no disk path) shared its last ~3 minutes (about 22:07-22:10, requests
  ~930-1,000) with two runs of tests.test_sched_rule (50 s and 74 s, a few of 48 cores) -- my slip; its mean (7,063) is
  inside the native spread, so it is kept and the overlap recorded. Every other piece of the 09-30 night's off-engine work
  (the workload derivation, two full suites) ran in cool-downs with no engine, killed by process group at the next START.
* T76 has no native arm (the native anchor began with T81).

## For the register
C11 (disk tier with both mechanisms vs cpu-only): six sessions, mean -148, 95 % -286 to -9, between-session SD 132 -- "costs
nothing, saves ~150 ms on average". C5 (native anchor, Llama): +626, SD 22, five sessions.
