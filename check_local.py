"""Verify installed models with a short local speech sample, no YouTube request."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pipeline
from loadmeter import LoadMeter

TEXT = "We won the match by two goals. Our goalkeeper saved a penalty in the final minute."
ID = "testSpeech1"


def check_setup():
    import imageio_ffmpeg
    import local_translate
    import voice

    directory = pipeline.DATA / "check"
    directory.mkdir(exist_ok=True)
    target = directory / "check.m4a"
    print("Тест без YouTube. Контрольная фраза —", TEXT)
    with LoadMeter(directory / "load.txt"), tempfile.TemporaryDirectory(dir=directory) as tmp:
        folder = Path(tmp) / "cache" / ID
        folder.mkdir(parents=True)
        wave = folder / "test.wav"
        command = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $speech.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'en-*' } | Select-Object -First 1
    if ($null -eq $voice) {exit 5}
    $speech.SelectVoice($voice.VoiceInfo.Name)
    $speech.Rate = -2
    $speech.SetOutputToWaveFile($env:PEREVOD_SAMPLE)
    $speech.Speak($env:PEREVOD_SENTENCE)
} finally { $speech.Dispose() }
"""
        try:
            ok = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                     timeout=35, env=dict(os.environ, PEREVOD_SAMPLE=str(wave), PEREVOD_SENTENCE=TEXT)).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        if ok and wave.is_file():
            print("Проверяю распознавание Whisper на английской речи Windows.")
            pipeline.write_json(folder / "recognize.json", {"input": str(wave), "title": "Football"})
            # Keep all test input separate from the cache of real videos.
            helper = ("import sys,pipeline; from pathlib import Path; "
                      "pipeline.CACHE = Path(sys.argv[1]); pipeline.asr_process(sys.argv[2],sys.argv[3])")
            for device in pipeline.devices():
                result = subprocess.run([sys.executable, "-c", helper, str(folder.parent), ID, device],
                    cwd=pipeline.BASE, env=dict(os.environ, HF_HUB_OFFLINE="1"))
                if not result.returncode:
                    break
            if result.returncode:
                raise RuntimeError("Whisper не запустился. Проверь установку и драйвер.")
            data = pipeline.read_json(folder / "transcript.json")
            print("Whisper", data["device"], "—", " ".join(c["text"] for c in data["cues"]))
        else:
            print("Английский голос Windows недоступен. Пропускаю распознавание, проверяю только перевод и озвучку.")
            data = {"language": "en", "cues": [{"text": TEXT, "start": 0.1, "end": 7.6}], "duration": 8.0}
        progress = lambda fraction, message: print(f"{fraction:.0%}  {message}")
        model = local_translate.preflight()
        try:
            cues = local_translate.translate(data["cues"], data["language"], "Football", progress, lambda: None)
        finally:
            pipeline.unload(model)
        print("Перевод —", " ".join(cue["text"] for cue in cues))
        voice.render(cues, data["duration"], target, pipeline.MODELS, imageio_ffmpeg.get_ffmpeg_exe(),
                     progress, lambda: None)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-xerror", "-i", str(target),
                        "-f", "null", "-"], check=True)
    print("Проверка завершена. Прослушай файл", target)
    print("Замеры для короткой фразы —", directory / "load.txt")
