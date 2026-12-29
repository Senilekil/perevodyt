"""Локальная страница в Chrome for Testing, настоящий плеер и расширение.

.venv\\Scripts\\python.exe tests/browser_playback.py ID PATH_TO_LOCAL_VIDEO
Нужны запущенный сервер и готовая дорожка в кэше. --probe проверяет только
стенд, без доступа к серверу. Тест не обращается к настоящему сайту YouTube.
"""
import argparse
import json
import re
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from loadmeter import LoadMeter
import profiles


CHROME = ROOT / "data/setup/chrome-win64/chrome.exe"
PROFILES = ROOT / "data/browser-playback"
OUTPUT = ROOT / "data/bench/playback" / str(time.time_ns())
SERVER = f"http://127.0.0.1:{profiles.SERVER_PORT}/v1/"
HTML = """<!doctype html><meta charset="utf-8"><title>Локальная проверка Perevodyt</title>
<style>#movie_player{position:relative;background:black}video{width:100%;height:65vh}</style>
<input type="file"><button id="play">Пуск</button><button id="full">На весь экран</button>
<div id="movie_player"><video class="html5-main-video" controls></video></div>"""


def browser(playwright):
    PROFILES.mkdir(exist_ok=True, parents=True)
    profile = tempfile.mkdtemp(dir=PROFILES)
    return playwright.chromium.launch_persistent_context(
        profile, executable_path=str(CHROME), headless=True,
        chromium_sandbox=True, ignore_default_args=True,
        args=["--headless=new", "--remote-debugging-pipe", "--no-first-run",
              "--no-default-browser-check", "--disable-background-networking",
              "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
              "--user-data-dir=" + profile, "--load-extension=" + str(ROOT / "extension"),
              "about:blank"],
    )


def intercept(context, url, video_id, probe, requests):
    def handle(route):
        req = route.request
        if re.fullmatch(r"chrome-extension://[a-p]{32}/instance\.json", req.url):
            return route.continue_()
        if req.url == url and req.method == "GET" and req.is_navigation_request():
            return route.fulfill(content_type="text/html; charset=utf-8", body=HTML, headers={
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; media-src blob:",
            })
        worker = req.service_worker
        if worker and re.fullmatch(r"chrome-extension://[a-p]{32}/worker\.js", worker.url):
            path = req.url.removeprefix(SERVER)
            if req.method != "GET":
                requests["blocked_writes"] += 1
            elif not probe and req.url.startswith(SERVER):
                if path == "jobs/" + video_id:
                    requests["jobs"] += 1
                    return route.continue_()
                if re.fullmatch(r"audio/[0-9a-f]{32}\.m4a", path):
                    requests["audio"] += 1
                    return route.continue_()
        route.abort()

    context.route("**/*", handle)


def open_video(page, url, path):
    page.goto(url)
    page.bring_to_front()
    page.locator("#perevod-panel").wait_for()
    page.locator("input[type=file]").set_input_files(path)
    page.evaluate("""() => {
        const v = document.querySelector('video');
        v.src = URL.createObjectURL(document.querySelector('input').files[0]);
        document.querySelector('#play').onclick = () => v.play();
        document.querySelector('#full').onclick = () => document.querySelector('#movie_player').requestFullscreen();
    }""")
    expect(page.locator("video")).to_have_js_property("readyState", 4, timeout=30000)


def audio_reader(page):
    """Читаем обе позиции одним вызовом в мире расширения, без подмены Audio."""
    client = page.context.new_cdp_session(page)
    worlds = []
    client.on("Runtime.executionContextCreated", lambda e: worlds.append(e["context"]))
    client.send("Runtime.enable")
    name = json.loads((ROOT / "extension/manifest.json").read_text(encoding="utf-8"))["name"]
    world, = [c["id"] for c in worlds if c["origin"].startswith("chrome-extension://")
              and c["name"] == name]
    proto = client.send("Runtime.evaluate", {
        "contextId": world, "expression": "HTMLAudioElement.prototype",
    })["result"]
    elements = client.send("Runtime.queryObjects", {"prototypeObjectId": proto["objectId"]})["objects"]

    def read():
        result = client.send("Runtime.callFunctionOn", {
            "objectId": elements["objectId"], "returnByValue": True,
            "functionDeclaration": """function() {
                if (this.length !== 1) throw Error('Ожидался один экземпляр Audio');
                const media = m => ({t: m.currentTime, duration: m.duration, paused: m.paused,
                    speed: m.playbackRate, volume: m.volume, muted: m.muted, error: m.error?.code,
                    ready: m.readyState >= 3 && !m.seeking, source: !!m.getAttribute('src')});
                const v = media(document.querySelector('video')), a = media(this[0]);
                return {v, a, delta_ms: Math.round((a.t-v.t)*1000),
                    fullscreen: document.fullscreenElement?.id === 'movie_player',
                    hidden: document.querySelector('#perevod-panel')?.hidden};
            }""",
        })
        if "exceptionDetails" in result:
            raise RuntimeError(result["result"]["description"])
        return result["result"]["value"]

    return client, read


def playing(s):
    return (all(m["ready"] and not m["paused"] for m in (s["v"], s["a"]))
            and abs(s["delta_ms"]) <= 250)


def exercise(page, path, url, args, report, repeat=False):
    open_video(page, url, path)
    title = page.locator("#perevod-panel #title")
    if not args.probe:
        expect(title).to_have_text("Включить перевод", timeout=20000)
        page.locator("#perevod-panel #action").click()
        title.filter(has_text=re.compile("^(Готово|Повторить)$")).wait_for(timeout=120000)
        if title.inner_text() != "Готово":
            raise AssertionError(page.locator("#perevod-panel #note").inner_text())
    client, read = audio_reader(page)
    video = page.locator("video")

    def check(name, condition, timeout=6):
        deadline = time.monotonic() + timeout
        while True:
            s = read()
            if s["v"].get("error") or s["a"].get("error"):
                raise AssertionError(f"Ошибка декодирования {s}")
            if condition(s):
                report["checks"][name] = s
                print("OK", name, flush=True)
                return s
            if time.monotonic() > deadline:
                raise AssertionError(f"{name} — {s}")
            page.wait_for_timeout(80)

    def fullscreen():
        page.locator("#full").click()
        check("fullscreen", lambda s: s["fullscreen"] and not s["hidden"]
              and (args.probe or playing(s)))
        page.evaluate("document.exitFullscreen()")
        check("window", lambda s: not s["fullscreen"])

    if args.probe:
        check("empty_audio", lambda s: not s["a"]["source"] and s["a"]["paused"])
        page.locator("#play").click()
        check("video", lambda s: s["v"]["t"] > 0.3)
        fullscreen()
        client.detach()
        return

    state = check("reopened" if repeat else "paused_ready",
                  lambda s: s["a"]["source"] and s["a"]["ready"] and s["a"]["paused"]
                  and s["v"]["paused"] and s["v"]["t"] == 0)
    duration = state["v"]["duration"]
    if abs(duration - state["a"]["duration"]) > 0.25:
        raise AssertionError(f"Расхождение длительности {state}")
    if repeat:
        page.locator("#play").click()
        check("replay", lambda s: playing(s) and s["a"]["t"] > 0.4
              and s["a"]["volume"] == 0.6 and s["v"]["volume"] == 0.4)
        client.detach()
        return

    with LoadMeter(OUTPUT / (args.id + ".txt")):
        page.locator("#play").click()
        check("start", lambda s: playing(s) and s["a"]["t"] > 0.3 and s["v"]["volume"] == 0.18)
        samples = []
        positions = []
        started = time.monotonic()
        end = time.monotonic() + min(args.seconds, duration - 2)
        while time.monotonic() < end:
            page.wait_for_timeout(250)
            sample = read()
            positions.append([time.monotonic() - started, sample["v"]["t"], sample["a"]["t"]])
            samples.append(sample["delta_ms"])
            if not playing(sample):
                raise AssertionError(f"Непрерывное воспроизведение — {sample}")
        report["delta_ms"] = samples
        report["positions_s"] = positions
        for column in (1, 2):
            elapsed = positions[-1][0] - positions[0][0]
            advanced = positions[-1][column] - positions[0][column]
            if advanced < elapsed - 0.5 or any(b[column] <= a[column] for a, b in zip(positions, positions[1:])):
                raise AssertionError(f"Дорожка {column} остановилась. За {elapsed} с прошло {advanced} с")
        video.evaluate("v => v.pause()")
        check("pause", lambda s: s["v"]["paused"] and s["a"]["paused"] and s["v"]["volume"] == 1)

    page.locator("#perevod-panel #extra").click()
    for slider, steps in [("source", 4), ("voice", 6)]:
        field = page.locator("#perevod-panel #" + slider)
        field.press("Home")
        for _ in range(steps):
            field.press("PageUp")
    page.locator("#play").click()
    check("resume_mix", lambda s: playing(s) and s["a"]["volume"] == 0.6 and s["v"]["volume"] == 0.4)
    for rate in (1.5, 0.75, 1):
        video.evaluate("(v, rate) => v.playbackRate = rate", rate)
        check(f"speed_{rate}", lambda s: playing(s) and s["v"]["speed"] == s["a"]["speed"] == rate)
    for fraction in (0.5, 0.9, 0.2):
        target = duration * fraction
        video.evaluate("(v, t) => v.currentTime = t", target)
        check(f"seek_{fraction}", lambda s: playing(s) and target + 0.2 < s["v"]["t"] < target + 2)
    fullscreen()
    player = page.locator("#movie_player")
    player.evaluate("p => p.classList.add('ad-showing')")
    check("ad_class", lambda s: s["hidden"] and s["a"]["paused"] and not s["v"]["paused"]
          and s["v"]["volume"] == 1)
    player.evaluate("p => p.classList.remove('ad-showing')")
    check("after_ad", lambda s: playing(s) and not s["hidden"] and s["v"]["volume"] == 0.4)
    page.evaluate("""id => {
        history.pushState(null, '', '/watch?v=' + id);
        window.dispatchEvent(new Event('yt-navigate-finish'));
    }""", "OtherVideo0" if args.id != "OtherVideo0" else "OtherVideo1")
    check("navigate", lambda s: not s["a"]["source"] and s["a"]["paused"] and s["v"]["volume"] == 1)
    client.detach()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    parser.add_argument("path", type=Path)
    parser.add_argument("--probe", action="store_true", help="проверить стенд без сервера")
    parser.add_argument("--seconds", type=float, default=12, help="интервал воспроизведения для замеров")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", args.id) or not args.path.is_file() or not args.seconds >= 5:
        parser.error("Нужны ID из 11 знаков, существующий локальный файл и интервал от 5 секунд")
    url = "https://www.youtube.com/watch?v=" + args.id
    counts = {"jobs": 0, "audio": 0, "blocked_writes": 0}
    report = {"fixture": "local_html", "id": args.id, "requests": counts, "checks": {}, "passed": False}
    try:
        with sync_playwright() as p, browser(p) as context:
            report["chrome"] = context.browser.version
            intercept(context, url, args.id, args.probe, counts)
            page = context.new_page()
            page.set_default_timeout(10000)
            exercise(page, args.path, url, args, report)
            if args.probe:
                print("Стенд работает. Кэш и озвучка не проверялись.")
                return
            exercise(page, args.path, url, args, report, repeat=True)
            if counts["audio"] != 2 or counts["blocked_writes"]:
                raise AssertionError(counts)
        report["passed"] = True
        print("Локальная страница. Максимальное расхождение, мс", max(map(abs, report["delta_ms"])))
    finally:
        if not args.probe:
            OUTPUT.mkdir(parents=True, exist_ok=True)
            (OUTPUT / (args.id + ".checks.json")).write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
