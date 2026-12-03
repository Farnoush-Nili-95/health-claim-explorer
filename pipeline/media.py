"""Audio download (yt-dlp) and transcription (Whisper base), as in our
data-collection pipeline, for one video at a time."""
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from .common import ROOT, STOP, read_json

VIDEO_ID = re.compile(r'(?:v=|youtu\.be/|shorts/|embed/|live/|/v/)([A-Za-z0-9_-]{11})')
# ffmpeg and deno live next to this Python in the conda env; Whisper and yt-dlp look them
# up on PATH, which is not set when the env is not activated (e.g. under the web server).
_BIN = str(Path(sys.executable).parent)
if _BIN not in os.environ.get('PATH', '').split(os.pathsep):
    os.environ['PATH'] = _BIN + os.pathsep + os.environ.get('PATH', '')


class YouTubeBlocked(RuntimeError):
    """YouTube asked this server to confirm it is not a bot (a temporary block)."""


class VideoRejected(RuntimeError):
    """The video cannot be analyzed (too long, live, unavailable)."""


def parse_video_id(text):
    text = (text or '').strip()
    if re.fullmatch(r'[A-Za-z0-9_-]{11}', text):
        return text
    m = VIDEO_ID.search(text)
    if not m:
        raise ValueError('That does not look like a YouTube video link.')
    return m.group(1)


def _env():
    env = dict(os.environ)
    # yt-dlp needs deno (YouTube's JS challenge); it lives next to this Python.
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
    return env


CHILDREN = set()  # running yt-dlp / ffmpeg processes, so a stopped job can end them too


def kill_children():
    for proc in list(CHILDREN):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass


def _run(args, timeout):
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          start_new_session=True, env=_env()) as proc:
        CHILDREN.add(proc)
        try:
            return _wait(proc, timeout)
        finally:
            CHILDREN.discard(proc)


def _wait(proc, timeout):
    deadline = time.monotonic() + timeout
    while True:
        try:
            out, err = proc.communicate(timeout=1)
            if proc.returncode:
                text = (err or '').lower()
                if 'not a bot' in text:
                    raise YouTubeBlocked('YouTube is temporarily blocking downloads from this '
                                         'server. Try again later or pick a prepared example.')
                if 'private video' in text or 'video unavailable' in text:
                    raise VideoRejected('This video is private or unavailable.')
                raise RuntimeError(f'Download failed (exit {proc.returncode}).')
            return out
        except subprocess.TimeoutExpired:
            if STOP.is_set() or time.monotonic() > deadline:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.communicate()
                raise RuntimeError('Download interrupted or timed out.')


def download(c, video_id, folder):
    """Returns (16 kHz mono wav path, metadata dict)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    limit = int(c['max_video_seconds'])
    cmd = [sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--no-progress',
           '--retries', '2', '--fragment-retries', '2', '--socket-timeout', '30',
           '--match-filter', f'!is_live & duration <= {limit}', '--write-info-json',
           '-f', 'bestaudio/best', '-x', '--audio-format', 'wav',
           '-o', str(folder / 'audio.%(ext)s'), f'https://www.youtube.com/watch?v={video_id}']
    # YouTube may block a server's IP ("confirm you're not a bot"); then downloads can sign in
    # with an exported cookie file (youtube_cookies in config.json, never committed). Each run
    # gets its own private copy, because yt-dlp rewrites the cookie file it is given and parallel
    # runs must not write the shared one. The copy is deleted with the job's folder.
    cookies = ROOT / c.get('youtube_cookies', 'data/youtube_cookies.txt')
    if cookies.exists():
        copy = folder / 'cookies.txt'
        shutil.copyfile(cookies, copy)
        os.chmod(copy, 0o600)
        cmd[-1:-1] = ['--cookies', str(copy)]
    try:
        _run(cmd, c['download_timeout_seconds'])
    finally:
        (folder / 'cookies.txt').unlink(missing_ok=True)
    info_path = folder / 'audio.info.json'
    info = read_json(info_path) if info_path.exists() else {}
    audio = folder / 'audio.wav'
    if not audio.exists():
        if info.get('duration') and info['duration'] > limit:
            raise VideoRejected(f'The demo analyzes videos up to {limit // 60} minutes; this one is '
                                f'{int(info["duration"]) // 60} minutes long.')
        raise VideoRejected('No audio was downloaded (the video may be live, too long or unavailable).')
    converted = folder / 'input.wav'
    _run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(audio), '-ar', '16000', '-ac', '1',
          str(converted)], 300)
    audio.unlink()
    upload = info.get('upload_date') or ''
    meta = dict(title=info.get('title', ''), channel=info.get('channel') or info.get('uploader', ''),
                channel_id=info.get('channel_id', ''),
                published_at=f'{upload[:4]}-{upload[4:6]}-{upload[6:]}' if len(upload) == 8 else '',
                duration_seconds=info.get('duration'),
                url=f'https://www.youtube.com/watch?v={video_id}')
    return converted, meta


_MODEL = {}


def transcribe(c, wav_path):
    """Whisper result dict (text, segments, language) on the configured physical GPU."""
    if 'model' not in _MODEL:
        raw = subprocess.check_output(['nvidia-smi', '--query-gpu=index,uuid',
                                       '--format=csv,noheader'], text=True)
        devices = dict(line.replace(' ', '').split(',') for line in raw.strip().splitlines())
        os.environ['CUDA_VISIBLE_DEVICES'] = devices[str(c['gpu_index'])]
        import torch
        import whisper
        if not torch.cuda.is_available():
            raise RuntimeError('No CUDA GPU visible; refusing to run Whisper on the CPU.')
        _MODEL.update(model=whisper.load_model(c['whisper_model'], device='cuda:0'),
                      whisper=whisper)
    whisper, model = _MODEL['whisper'], _MODEL['model']
    audio = whisper.load_audio(str(wav_path))
    result = model.transcribe(audio, task='transcribe', language=None, fp16=True,
                              verbose=None, temperature=0)
    result['duration_seconds'] = len(audio) / 16000
    return result


def cleanup(folder):
    shutil.rmtree(folder, ignore_errors=True)
