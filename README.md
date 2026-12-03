# ClaimWorkbench

**Automated annotation and organization of claims in health videos.**

ClaimWorkbench turns YouTube health videos into a structured, claim-level
representation. Every claim in a video becomes a tuple

> (claim, aspect, stance, six pragmatic axes)

linked to its source sentence and its time in the video. The representation follows
Nilizadeh et al. (2026). The system works at three levels:

- **One video:** paste a YouTube link. The video is analyzed live, and its page shows the
  tuples, a timeline, and each claim played in the video.
- **A set of videos ("My set"):** aspects × videos, stance, and the six-axis profiles,
  compared across the videos the user selected.
- **A collection:** many videos per topic, browsable by aspect, stance and each axis.

It is incremental: adding a video computes only that video's tuples, because the aspects
are fixed per topic and the six axes are shared by all topics.

Everything runs on open-weight models on a single GPU (one LLM served locally, plus
Whisper). No audio or transcript is sent to an external API.

Topics currently supported: TRT (testosterone replacement therapy), Ozempic, Collagen,
Fasting.

## Pipeline

| Step | What it does | Code |
|---|---|---|
| Download | yt-dlp, audio only, videos up to 10 min | `pipeline/media.py` |
| Transcribe | Whisper `base` | `pipeline/media.py` |
| Screen | detects the topic, then keeps usable English transcripts on that topic | `pipeline/screen.py` |
| Denoise | fixes transcription errors in chunks of 3,000 characters; keeps the raw text if the output changes too much | `pipeline/denoise.py` |
| Atomic claims | Dense X propositions adapted to speech; each claim cites its source sentences | `pipeline/extract.py` |
| Aspect + stance | the paper's Prompt 1, in chronological batches of 8, with one-sentence reasoning | `pipeline/label.py` |
| Six axes | the paper's Prompt 2 with heuristic rules, one claim per call with ±2 claims of context | `pipeline/label.py` |

All LLM steps call one OpenAI-compatible chat endpoint at temperature 0, with thinking off.
JSON schemas restrict the outputs to the labels each prompt lists. The prompts are in
`prompts/`.

## Requirements

- A GPU with enough memory for the LLM. We use Qwen3.6-27B (4-bit GGUF) on one 48 GB GPU.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server`), or any other server
  with an OpenAI-compatible `/v1/chat/completions` endpoint that supports JSON-schema output.
- Python 3.11, `ffmpeg`, and [deno](https://deno.com) (yt-dlp needs it for YouTube).
  `ffmpeg` and `deno` must be on the PATH, or next to the Python executable.

```bash
pip install -r requirements.txt
```

## Setup

1. **Start the LLM server:**

   ```bash
   llama-server --model Qwen3.6-27B-UD-Q4_K_XL.gguf --alias qwen3.6-27b \
       --host 127.0.0.1 --port 8011 --ctx-size 16384 --n-gpu-layers 99
   ```

2. **Edit `config.json`:**
   - `llm_endpoint` and `llm_model`: your LLM server.
   - `gpu_index`: the GPU for Whisper.
   - The other settings are the ones we used.

3. **YouTube cookies (only if YouTube blocks the server):** YouTube sometimes asks a server
   to "confirm you're not a bot". If it does, export the cookies of a YouTube account to
   `data/youtube_cookies.txt` (Netscape format). Keep this file private: it is in
   `.gitignore`.

## Running

Run all commands from the repository root.

**Web interface:**

```bash
python -m uvicorn app.server:app --host 127.0.0.1 --port 8050 --no-access-log
```

Then open http://127.0.0.1:8050.

**One video from the command line:**

```bash
python -m pipeline.run_video "https://www.youtube.com/watch?v=VIDEO_ID" [--topic TRT]
```

The result is written to `data/videos/<id>.json`.

### Public access (optional)

To share the interface, put it behind a tunnel, for example Tailscale Funnel or a
Cloudflare tunnel. Requests that come through a tunnel are treated as public:

- Public visitors must log in with the shared password in `data/site_password.txt`, one
  line long. If the file is missing, public visitors are refused. Changing the password logs
  everyone out.
- Public visitors cannot change the shared collection.
- Public visitors are limited to 5 waiting analyses each, and 8 in total.

Local access does not need the password.

### Collection (optional)

`python -m pipeline.run_collection run` builds a collection from videos that were already
transcribed, screened and denoised offline. Set these in `config.json`:

- `collection_denoised_dir`: the denoised videos, as `<topic>/<video_id>.json`.
- `extractor_output_dir`: the screening records, as `<topic>/status.sqlite3`.

If these are set, a live analysis also reuses any step that was already done for that
video. If they are empty (the default), every video is processed from scratch.

`excluded_ids_file` lists video IDs that must never enter the collection; we use it for
the evaluation benchmark.

## Evaluation

`eval/eval_labels.py` scores the labelers against the human-annotated benchmark of
Nilizadeh et al. (2026). `eval/end_to_end.py` labels the system's own extracted claims and
compares them with the human labels. The benchmark is not included in this repository.
Put its files in `benchmark/` to run these scripts.

## Data

This repository contains code only. We do not release the collected transcripts or the
extracted claims.

## License

The code is released under the MIT license (see `LICENSE`). The models it uses have their
own licenses: Qwen3.6 is Apache-2.0 and Whisper is MIT. Videos and their content belong to
their creators.

## Citation

```bibtex
@inproceedings{TODO,
  title = {TODO},
  author = {TODO},
  year = {2027}
}
```
