"""Проверка локальной подготовки в Chrome. Использовать только новый тестовый ID.

Файл заранее помещают в data/input, кэш этого ID должен быть пустым.
Этапы выполняются настоящим сервером. Внешняя страница и интернет для вкладки
заблокированы, разрыв связи с сервером имитируется только в начале.
"""
import argparse
import json
import re
import time

import browser_playback as bp
import pipeline
from compare_translation import running


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    vid = parser.parse_args().id
    if not pipeline.ID_RE.fullmatch(vid) or pipeline.cache_folder(pipeline.CACHE, vid).exists():
        parser.error("Нужен новый тестовый ID")
    video, = pipeline.INPUT.glob(vid + ".*")
    url = "https://www.youtube.com/watch?v=" + vid
    offline = True
    report = {"fixture": "local_html", "id": vid, "events": []}

    def handle(route):
        req = route.request
        if re.fullmatch(r"chrome-extension://[a-p]{32}/instance\.json", req.url):
            return route.continue_()
        if req.url == url and req.method == "GET" and req.is_navigation_request():
            return route.fulfill(content_type="text/html; charset=utf-8", body=bp.HTML,
                                 headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; media-src blob:"})
        if not offline and req.service_worker and req.service_worker.url.endswith("/worker.js"):
            if req.url == bp.SERVER + "jobs/" + vid or (
                    req.method == "GET" and req.url.startswith(bp.SERVER)
                    and re.fullmatch(r"audio/[0-9a-f]{32}\.m4a", req.url.removeprefix(bp.SERVER))):
                return route.continue_()
        route.abort()

    with bp.sync_playwright() as pw, bp.browser(pw) as ctx:
        ctx.route("**/*", handle)
        page = ctx.new_page()
        bp.open_video(page, url, video)
        title = page.locator("#perevod-panel #title")
        button = page.locator("#perevod-panel #action")
        stop = page.locator("#perevod-panel #stop")
        note = page.locator("#perevod-panel #note")
        page.locator("video").hover()
        button.click()
        bp.expect(title).to_have_text("Повторить")
        assert page.locator("video").evaluate("v=>v.paused")
        offline = False
        button.click()
        stop.wait_for(timeout=15000)
        bp.expect(note).to_contain_text("Перевожу", timeout=180000)
        deadline = time.monotonic() + 60
        while "qwen3:8b" not in running() and time.monotonic() < deadline:
            page.wait_for_timeout(200)
        assert "qwen3:8b" in running()
        stop.click()
        bp.expect(title).to_have_text("Перевести", timeout=20000)
        start = time.monotonic()
        while "qwen3:8b" in running() and time.monotonic() - start < 25:
            page.wait_for_timeout(200)
        assert "qwen3:8b" not in running()
        report["unloaded_s_after_cancel"] = round(time.monotonic() - start, 3)
        print("Отмена, выгрузка и повтор", report["unloaded_s_after_cancel"], flush=True)
        button.click()
        stop.wait_for(timeout=15000)
        client = ctx.new_cdp_session(page)
        window = client.send("Browser.getWindowForTarget")["windowId"]
        client.send("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "minimized"}})
        page.wait_for_timeout(500)
        report["visibility"] = page.evaluate("document.visibilityState")
        print("Видимость вкладки", report["visibility"], flush=True)
        deadline = time.monotonic() + 1800
        last = ""
        while time.monotonic() < deadline:
            label = title.text_content()
            if label != last:
                report["events"].append([label, note.text_content()])
                print(label, flush=True)
                last = label
            if label in ("Готово", "Повторить", "Перевести"):
                break
            assert page.locator("video").evaluate("v=>v.paused")
            page.wait_for_timeout(1000)
        assert last == "Готово", note.text_content()
        worker = next(w for w in ctx.service_workers if w.url.endswith("/worker.js"))
        report["notification"] = worker.evaluate("async id => id in await chrome.notifications.getAll()", "perevod:" + vid)
        client.send("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}})
        page.bring_to_front()
        session, read = bp.audio_reader(page)
        assert read()["a"]["paused"] and read()["v"]["paused"]
        page.locator("#play").click()
        page.wait_for_timeout(2000)
        assert bp.playing(read())
        page.locator("video").evaluate("v=>v.pause()")
        session.detach()
        path = pipeline.DATA / "bench" / (vid + ".flow.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        assert report["notification"]
        print("Пауза, уведомление и ручной пуск подтверждены")


if __name__ == "__main__":
    main()
