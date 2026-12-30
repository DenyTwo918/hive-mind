# Hive Mind · local coding benchmark

[Results](RESULTS.md) · [GGUF catalog](catalog.json) · [B65 preflight](B65.md)

Windows, Python 3.11+, Git, authenticated GitHub CLI. Place the Vulkan llama.cpp Windows distribution in runtime/ (tested b13599, 06a0bf671). Run from the benchmarks branch. No inference API, no login to Hugging Face. Some model repositories may require separate license acceptance.

- Run-AMD.cmd and Run-B65.cmd select an RX 6700 XT or Arc Pro B65 respectively, wait up to 12 hours per idle check and publish to the public benchmarks branch. Only one runner at a time.
- For a local-only run use `python -B bench.py --gpu amd --models qwen35-4b`. This retains downloads. Add --publish to verify the remote commit before managed cleanup. --repeat forces another measurement. Launchers accept --models followed by catalog IDs.
- The GPU must be present before downloading. At each start check, 3D and compute counters summed across Windows adapters must be below 25%, Warframe closed and enough VRAM available. This is a conservative start check, not continuous isolation. Stop with Ctrl+C. Rerun after interruption to resume partial downloads. The runner retries a pending results-only commit when its parent matches the remote and the records are unchanged. Automatic publication stages only results.
- Existing models under ../LocalAI/models or --library are reused only after SHA-256 verification and never removed. Cache entries are uniquely marked. New downloads are processed one at a time. A failed transfer, test or push stops the queue with data retained.
- runs/*.json are the portable records. data/bench.sqlite indexes runs and scores locally. Rebuild with `python -B -c "import bench; bench.DB.parent.mkdir(exist_ok=True); bench.index()"`. Test with `python -B -m unittest discover`.

## Interpretation

Eight strict JSON repair tasks accept listed line replacements only. Alternative valid code can fail. Four expressions are checked on hidden inputs using a restricted arithmetic interpreter. Model output is never executed as a program. No repository-scale agent quality inference. Context 4096, seed 42, temperature 0, max 256 tokens, reasoning disabled. Median of per-request decode rates, request time excluding model load. Compare only matching suites, builds and conditions. Pilot-uncontrolled runs lack an idle check and are excluded from deduplication. No raw replies, logs, weights or machine paths in results.
