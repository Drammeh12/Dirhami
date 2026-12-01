"""Put the narration clips on the recorded demo at the scene marks and encode an MP4.
Usage: python3 media/mix-demo.py <recording.webm> <marks.json> <out.mp4> clip0.wav clip1.wav ..."""
import json
import subprocess
import sys

video, marks_file, out, *clips = sys.argv[1:]
marks = json.load(open(marks_file))
args = ["ffmpeg", "-y", "-loglevel", "error", "-i", video]
for c in clips:
    args += ["-i", c]
parts = []
for i, (c, m) in enumerate(zip(clips, marks)):
    ms = int(round((m + 0.35) * 1000))
    parts.append(f"[{i + 1}:a]aresample=48000,adelay={ms}|{ms}[a{i}]")
mix = ";".join(parts) + ";" + "".join(f"[a{i}]" for i in range(len(parts))) + \
    f"amix=inputs={len(parts)}:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]"
args += ["-filter_complex", mix, "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out]
subprocess.run(args, check=True)
print(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout.strip())
