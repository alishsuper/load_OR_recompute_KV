# Meeting 2026-11-16 (Mon): Prof. Du's feedback

Online, about 30 minutes; the user presented the 11-16 deck (slides/11162026, the user's own folder): the setup (1,000 requests,
16 clients, B = 4, the other job writing at requests 250 and 750, two retrieved documents and a question), decision 1 against the
three baselines (always recompute, always load = LMCache's default, the offline estimate after Mooncake) on Llama-3.1-8B, Qwen3-8B and
Mistral-7B (mean of three sessions), decision 2 beside CachedAttention (a conditional preload into CPU memory, 2 GB pinned) and the
preload table (time a preload took, the SSD quiet against the other job writing), and the busy-CPU run under way.
Raw transcript: docs/meetings/meeting_2026-11-16_transcript.txt (automatic, unedited; quotes below are taken from it).

## 1. What Prof. Du asked for
1. **A simple model that explains the decisions.** "one thing I would urge you to do is see whether you can build a simple model on
   the side ... sometimes the CPU are busy or SSD is busy ... If SSD is going through [the] PCIe bus, then [the] PCIe bus can be busy
   too ... If you can build a very simplified model to show your decision going to based on a number of factors ... [for] different
   degree[s] of busy, then I should do the recomputing or should access a preload or whatever." The model explains, the experiments
   verify: "I think you're using that model to explain the decision and why you do this and your experiment can verify that this is
   indeed the case." -- "then everything you can explain based on that simple model."
2. **Load that changes over time; eventually a "digital twin".** "the final goal is to say they maybe change dynamically ... at this
   moment ... CPU is busy to 80 % utilization or ... coming down to 20 % ... your experiment maybe you fix on some numbers there, but
   in reality, they are going to be up and down." -- "build a digital twin to monitor different components, how busy they are, then
   feed it into your decision, and you have 2 different decisions you're making."
3. **Memory.** "whether you have enough memory to do things, or you should have used the memory space as efficient as possible."
4. **Other KV-cache decisions (a possibility only).** "whether we should accept more requests or we should stop earlier or something
   like that."
5. Summary: "I think some kind of simple model to explain as well [would] be a good idea to put the story together." -- "Good
   progress."

## 2. The user's takeaway (agreed in the meeting)
"basically [it] can be one run and during this run, maybe SSD busy, maybe CPU busy, maybe both [of] them busy, like different cases
... changing dynamically" -- Prof. Du: "Yeah, yeah." -- the user: "I think that would be [a] great experiment to run."

## 3. Logistics
Prof. Du flies to Taiwan on 11-17 for 10 days at Academia Sinica and will try to visit NYCU (Jiaotong) to talk in person, next week or
the week after.

## 4. First reading (11-16, for discussion -- NOTHING DECIDED OR BUILT)
- Decision 1 already prices with a cost model (load = SSD wait + bytes / the read rate, the CPU part at its own rate; recompute = tokens
  x the GPU's time a token). The "simple model" makes it explicit and multi-resource: the read rate is the slowest of the SSD's free
  rate, the CPU's copy rate and the PCIe link's free rate; a preload costs only what does not fit in the request's wait,
  max(0, load - wait), and needs room in CPU memory. Output: a decision map (e.g. SSD busyness x CPU busyness) with the regions where
  recompute, load and preload win; the measured runs as points on it (quiet SSD; the Crucial under the heavy writer; the Kingston
  under the same writer; the busy CPU, T256/T260; the load sweep, T258, along the SSD axis).
- The model already explains T257's Kingston result: the rate variant charged a preload its whole read; only the part beyond the wait
  delays the request.
- Open questions put to the user: (1) build the model first (no GPU time; equations, parameters from the logs, the map, one or two
  slides); (2) redesign step 14 (T259) as one dynamic run whose other jobs follow a schedule (SSD busy at varying levels, CPU busy,
  both, neither) instead of separate conditions; (3) keep step 10 (T258) tonight -- it measures the SSD axis; (4) steps 8 (T255, more
  CPU memory: the memory point) and 9 (T252, the test read): run or reorder; (5) PCIe in the model from measured link rates, not as a
  separate busy-PCIe experiment (a job that loads PCIe here also competes for the GPUs).
