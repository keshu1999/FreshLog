# Running the LOCA jobs on an HTCondor pool

These are the submit files the experiment ran with, on the HTCondor pool of the Center for High Throughput Computing (CHTC) at UW–Madison. For this repository only their paths and header comments changed, and they have not been re-run in this layout. Lines such as `+WantGPULab`, `+GPUJobLength`, `HasCHTCStaging` and the `osdf:///chtc/staging/...` URLs are specific to that pool. Adapt them to yours.

Each GPU job asks for one GPU with at least 120,000 MB of memory (an H200 on that pool), 8 CPUs, 96 GB of memory and 180 GB of disk. Every job prints a header (code version, machine, resources) and `CHECKPOINT` lines, so `condor_tail <job id> | grep CHECKPOINT` shows its progress.

## Once per account

1. **Site settings.** On your own computer, from `experiments/loca/`, run `NETID=<your NetID> bash htcondor/make_site_inc.sh`. It writes `htcondor/site.sub.inc` (your NetID and /staging paths), which every submit file includes and git ignores. Then copy `experiments/loca/` to the access point.
2. **The vLLM container.** `condor_submit -i build_vllm.sub`, then at the job's prompt `bash build_sifs.sh`, then `exit`. It builds the vLLM image pinned in `../common/versions.env`, checks it and moves it into /staging. It also builds a SWE-bench task image that LOCA does not use.
3. **The model.** `condor_submit model.sub` downloads Qwen3-32B at the pinned revision, checks every file against `../model/qwen3_32b_manifest.tsv` and packs it into one tar, which HTCondor copies to /staging. `condor_submit verify.sub` re-checks that tar later.
4. **The LOCA container.** `condor_submit -i build_loca.sub`, then `bash build_loca_sif.sh` at the job's prompt, then `exit`. It builds the container from `../container/loca.def`, checks inside it that every piece LOCA needs is there and pinned, and moves it into /staging. Our build was 0.71 GB, and the pool keeps files under 1 GB in /home, so we then moved it by hand to `~/freshlog/sif/`, the folder `loca.sub.inc` names.

## The runs, in order

| Submit file | What it runs | Time once started |
|---|---|---|
| `smoke.sub` | 2 tasks, to check the stack end to end | 1–2 h |
| `probe.sub` | all 15 task types, thinking off | 20 min to 1.3 h |
| `think.sub` | all 15 task types, thinking on | 30 min to 2.5 h |
| `relay.sub` | the three systems, one repeat per job: `condor_submit relay.sub -a "REPEAT=1"` | 1 to 3 h |

Each job returns a report (for example `relay_r1_report.txt`) that ends with its gate's result, and an archive (for example `loca_relay_r1_out.tgz`) that the analyses in `../README.md` read from `../data/`.
