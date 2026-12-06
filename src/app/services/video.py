import json
import shutil
import subprocess
from pathlib import Path


class InvalidVideo(ValueError):
    pass


FPS = 24
FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-max_alloc", "67108864", "-filter_threads", "1"]
H264 = ["-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


def _run(arguments: list[str], *, capture: bool = False) -> bytes:
    try:
        return subprocess.run(
            arguments,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        ).stdout or b""
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise InvalidVideo("Video could not be decoded or encoded") from None


def make_boomerang(video: Path) -> Path:
    output = video.with_name("boomerang.mp4")
    frame_count = _run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
        "-show_entries", "stream=nb_frames", "-of", "default=nw=1:nk=1", str(video),
    ], capture=True)
    try:
        frames = int(frame_count)
    except ValueError:
        raise InvalidVideo("Cannot read the frame count of the normalized clip") from None
    if frames < 1:
        raise InvalidVideo("Video contained no usable frames")
    if frames <= 2:
        shutil.copyfile(video, output)
        return output
    # Keep both ends once: 0, 1, …, n-1, n-2, …, 1. Reverse only normalized frames.
    graph = (
        "[0:v]split[forward][back];"
        f"[back]trim=start_frame=1:end_frame={frames - 1},reverse,setpts=N/({FPS}*TB)[return];"
        "[forward][return]concat=n=2:v=1:a=0[loop]"
    )
    _run([
        *FFMPEG, "-filter_complex_threads", "1", "-protocol_whitelist", "file", "-threads", "2",
        "-i", str(video), "-filter_complex", graph, "-map", "[loop]", "-r", str(FPS), *H264, str(output),
    ])
    return output


def prepare_video(source: Path) -> tuple[Path, Path, Path]:
    probe = _run(
        [
            "ffprobe", "-v", "error", "-max_alloc", "67108864",
            "-protocol_whitelist", "file", "-f", "mov", "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration", "-of", "json", str(source),
        ],
        capture=True,
    )
    try:
        metadata = json.loads(probe)
        stream = metadata["streams"][0]
        duration = float(metadata["format"]["duration"])
        if not (0 < duration <= 60.5 and 0 < stream["width"] <= 2048 and 0 < stream["height"] <= 2048):
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError):
        raise InvalidVideo("Expected an MP4 clip up to 60 seconds and 2048 pixels per side") from None

    video = source.with_name("video.mp4")
    poster = source.with_name("poster.jpg")
    _run([
        *FFMPEG, "-protocol_whitelist", "file", "-f", "mov", "-threads", "2", "-i", str(source),
        "-map", "0:v:0", "-an", "-sn", "-dn", "-t", "60.5",
        "-vf", f"scale=360:360:force_original_aspect_ratio=increase,crop=360:360,setsar=1,fps={FPS}",
        *H264, str(video),
    ])
    _run([*FFMPEG, "-protocol_whitelist", "file", "-i", str(video), "-frames:v", "1", "-threads", "1", "-update", "1", str(poster)])
    if not video.is_file() or not poster.is_file() or not video.stat().st_size or not poster.stat().st_size:
        raise InvalidVideo("Video contained no usable frames")
    return video, make_boomerang(video), poster
