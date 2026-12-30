# Hive Mind | Local vs. frontier coding models

[Results](RESULTS.md) · [GGUF catalog](catalog.json) · [B65 preflight](B65.md)

![Tasks solved by local and hosted models, and separate LiveCodeBench scores](comparison.svg)

The first chart uses the latest idle-start run per model and GPU. Each model gets the same 12 prompts. Local runs use llama.cpp. Hosted references use a fresh Codex CLI session per task, low reasoning effort and the same graders. Inference settings, system instructions and output budgets differ. No cloud throughput is inferred. A one-task difference is 8.3 percentage points on this small sample.

Published scores in the second chart come from the [Qwen3.5 397B model card](https://huggingface.co/Qwen/Qwen3.5-397B-A17B#benchmark-results) and the [Qwen3.5 4B model card](https://huggingface.co/Qwen/Qwen3.5-4B#benchmark-results). The two tables report LiveCodeBench v6 and may use different inference settings. These are reference scores for the original models.

## Reproduce the chart

Run `python -B chart.py` to redraw the SVG from the saved records. Optional hosted evaluations use `python -B reference.py gpt-6.3-astra` or `python -B reference.py gpt-6.2-sol` with the Windows Codex app and an active ChatGPT subscription. These consume subscription quota. Each run resumes from its local checkpoint.

## Prepare before installing an Arc Pro B65

Run `python -B prefetch.py` to stage the first B65-only model on this drive. It checks catalog metadata, refuses to mix downloads, and stores a local receipt only after SHA-256 verification. Run the same command after an interruption. This explicit prefetch is the only download path that does not require the target GPU.

After installation, run `Run-B65.cmd`. The runner checks the staged file against its receipt and catalog before inference, without contacting the model host again. Publication still needs GitHub access. Managed weights are removed only after publication succeeds.

## Run locally

Use `Run-B65.cmd --plan` or `Run-AMD.cmd --plan` to check a fresh queue before installing a card. This verifies existing library hashes, estimates total network transfer and checks the largest download plus the disk reserve. It skips inference, downloads and GitHub writes. Resumed or already scored runs can use less data.

Windows, Python 3.11+, Git, authenticated GitHub CLI. Place the Vulkan llama.cpp Windows distribution in runtime/ (tested b13599, 06a0bf671). Run from the benchmarks branch. No inference API, no login to Hugging Face. Some model repositories may require separate license acceptance.

- Run-AMD.cmd and Run-B65.cmd select an RX 6700 XT or Arc Pro B65 respectively, wait up to 12 hours per idle check and publish to the public benchmarks branch. Only one runner at a time.
- For a local-only run use `python -B bench.py --gpu amd --models qwen35-4b`. This retains downloads. Add --publish to verify the remote commit before managed cleanup. --repeat forces another measurement. Launchers accept --models followed by catalog IDs.
- The GPU must be present before downloading. At each start check, application 3D and compute counters on the matched DXGI adapter must total under 25%, with enough VRAM free. The Windows desktop compositor is excluded. If adapter matching fails, all adapters are checked. This is a conservative start check, not continuous isolation. Stop with Ctrl+C. Rerun after interruption to resume partial downloads. The runner retries a pending results-only commit when its parent matches the remote and the records are unchanged. Automatic publication stages only results and the generated comparison chart. A local status file in tmp/live.json updates once per second while running. The Hive Mind desktop Benchmarks tab reads it and the local results. No status file is published.
- Existing models under ../LocalAI/models or --library are reused only after SHA-256 verification and never removed. Cache entries are uniquely marked. New downloads are processed one at a time. A failed transfer, test or push stops the queue with data retained.
- runs/*.json are the portable records. data/bench.sqlite indexes runs and scores locally. Rebuild with `python -B -c "import bench; bench.DB.parent.mkdir(exist_ok=True); bench.index()"`. Test with `python -B -m unittest discover`.

## Interpretation

Eight strict JSON repair tasks accept listed line replacements only. Alternative valid code can fail. Four expressions are checked on hidden inputs using a restricted arithmetic interpreter. Model output is never executed as a program. No repository-scale agent quality inference. Context 4096, seed 42, temperature 0, max 256 tokens, reasoning disabled. Median of per-request decode rates, request time excluding model load. Compare only matching suites, builds and conditions. Pilot-uncontrolled runs lack an idle check and are excluded from deduplication. No raw replies, logs, weights or machine paths in results.

## Verification

Run `python -B audit.py --remote` to check the task lists and score totals, compare SQLite to JSON, regenerate the chart in a temporary directory, and check the published branch against local records. The audit lists unmeasured models for each GPU. It does not start inference or download any weights.
