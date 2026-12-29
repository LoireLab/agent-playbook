"""Decode in short blocks and measure the actual delivered signal."""
import array
import json
import math
import re
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from .common import CREATE, require


def db(x):
    return round(20*math.log10(x), 3) if x else None


def measure(source, mono=False, silence_db=-60):
    path = str(Path(source).resolve(strict=True))
    raw = sp.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                           "stream=sample_rate,channels,codec_name", "-of", "json", path], creationflags=CREATE)
    streams = json.loads(raw)["streams"]
    require(streams, "Нет аудиодорожки")
    info = streams[0]
    hz, channels = int(info["sample_rate"]), info["channels"]
    require(hz > 0 and channels > 0 and math.isfinite(silence_db) and silence_db<=0, "Некорректные параметры")
    require(not mono or channels == 2, "Для проверки моно нужен стереофайл")
    n = 1 if mono else channels
    mode = "pan=mono|c0=0.5*c0+0.5*c1," if mono else ""
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-threads", "1", "-i", path,
           "-map", "0:a:0", "-filter_complex_threads", "1", "-filter_threads", "1",
           "-af", mode+"ebur128=peak=true:framelog=verbose", "-f", "f32le", "-"]
    count = clipped = 0
    peak = total = 0.
    block = max(1, round(hz*.02))
    attack = first = last = onset = end = None
    threshold = 10**(silence_db/20)
    with tempfile.TemporaryFile() as log, sp.Popen(cmd, stdout=sp.PIPE, stderr=log, creationflags=CREATE) as proc:
        try:
            while buf := proc.stdout.read(block*n*4):
                samples = array.array("f", buf)
                if sys.byteorder != "little":
                    samples.byteswap()
                require(len(samples) % n == 0, "Неполный кадр")
                if first is None:
                    first = samples[:n]
                last = samples[-n:]
                energy = sum(x*x for x in samples)
                require(math.isfinite(energy), "Некорректный сигнал")
                total += energy
                if count+block <= .24*hz and len(samples) == block*n and energy:
                    if attack is None or energy > attack[0]:
                        attack = (energy, count)
                for i, value in enumerate(samples):
                    v = abs(value)
                    if v > peak:
                        peak = v
                    if v >= 1:
                        clipped += 1
                    if v > threshold:
                        if onset is None:
                            onset = count+i//n
                        end = count+i//n
                count += len(samples)//n
        finally:
            proc.stdout.close()
        proc.wait()
        log.seek(0)
        text = log.read().decode(errors="replace")
        require(not proc.returncode and count, text[-500:] or "Пустой файл")
    def metric(pattern):
        found = re.findall(pattern, text)
        return float(found[-1]) if found else None
    loudness = metric(r"\bI:\s+(-?[\d.]+) LUFS")
    return dict(file=Path(source).name, codec=info["codec_name"], hz=hz, channels=n, frames=count,
                seconds=round(count/hz, 6), peak_dBFS=db(peak), rms_dBFS=db(math.sqrt(total/(count*n))),
                true_dBTP=metric(r"Peak:\s+(-?[\d.]+) dBFS"),
                LUFS_I=loudness if count>=.4*hz and loudness is not None and loudness > -70 else None,
                full_scale=clipped, onset_ms=round(1000*onset/hz, 3) if onset is not None else None,
                attack_ms=round(1000*attack[1]/hz, 3) if attack else None,
                tail_ms=round(1000*(count-end-1)/hz, 3) if end is not None else None,
                seam_step=round(max(abs(x-y) for x,y in zip(first,last)), 7))
