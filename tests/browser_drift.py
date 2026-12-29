"""Непрерывное воспроизведение готовой дорожки в Chrome на локальной странице."""
import argparse
import json
import time
from pathlib import Path

import browser_playback as bp
import pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    parser.add_argument("video", type=Path)
    parser.add_argument("--rate", type=float, default=1.0, choices=(1., 1.5, 2., 4.))
    args = parser.parse_args()
    if not pipeline.ID_RE.fullmatch(args.id) or not args.video.is_file():
        parser.error("Нужны ID и локальный файл видео")
    url = "https://www.youtube.com/watch?v=" + args.id
    counts = dict(audio=0, jobs=0, blocked_writes=0)
    dest = bp.OUTPUT / (args.id + f".{args.rate:g}x.drift.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with bp.sync_playwright() as pw, bp.browser(pw) as ctx:
        bp.intercept(ctx, url, args.id, False, counts)
        page = ctx.new_page()
        bp.open_video(page, url, args.video)
        title = page.locator("#perevod-panel #title")
        bp.expect(title).to_have_text("Включить перевод", timeout=20000)
        page.locator("#perevod-panel #action").click()
        bp.expect(title).to_have_text("Готово", timeout=120000)
        client, read = bp.audio_reader(page)
        duration = read()["v"]["duration"]
        page.locator("video").evaluate("(v, rate) => v.playbackRate=rate", args.rate)
        page.locator("#play").click()
        start = time.monotonic()
        samples = []
        report = {"duration": duration, "speed": args.rate, "positions_s_delta_ms": samples,
                  "requests": counts, "fixture": "local_html", "passed": False}
        try:
            while time.monotonic() - start < duration / args.rate + 90:
                page.wait_for_timeout(250)
                state = read()
                video, audio = state["v"], state["a"]
                if video["t"] >= duration - .1 and video["paused"]:
                    break
                assert not video.get("error") and not audio.get("error"), state
                elapsed = time.monotonic() - start
                samples.append([round(elapsed, 3), video["t"], audio["t"], state["delta_ms"],
                                video["paused"], audio["paused"]])
                if len(samples) % 120 == 0:
                    print(round(video["t"], 1), max(abs(s[3]) for s in samples), flush=True)
                    pipeline.write_json(dest, report)
            report["final"] = read()
            report["elapsed"] = time.monotonic() - start
            report["max_ms"] = max(abs(s[3]) for s in samples)
            print("Время, позиция видео, позиция звука, максимум |Δ| мс",
                  report["elapsed"], video["t"], audio["t"], report["max_ms"])
            assert video["t"] >= duration - .1 and video["paused"] and audio["paused"]
            assert abs(audio["t"] - duration) < .3
            assert report["max_ms"] <= 250 and not any(s[4] or s[5] for s in samples)
            assert not counts["blocked_writes"]
            report["passed"] = True
        finally:
            pipeline.write_json(dest, report)
            client.detach()


if __name__ == "__main__":
    main()
