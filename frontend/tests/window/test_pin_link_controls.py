"""The built window, driven as a person would, for 2.24.0's three controls, each read back from the page or the engine:

- Edit corners on a clip with an applied corner pin shows its four corners on the preview; a corner dragged is marked
  as moved by hand on that frame, and undo puts it back. Turning the grips on and off shifts no layout.
- The Track workspace's "When the track is lost" choice offers Stop (the default) and Hold last position.
- A FormVFX Live Link file in the bin says it is live, offers Render and replace instead of a proxy, and with FormVFX
  closed the render fails in words on the card rather than in the console.

The engine is the one test_window.py starts, on an empty data folder, with FORMVFX_URL pointed at a closed port so
a FormVFX running on this computer is never reached.
"""

import json
import shutil
import socket
import subprocess

import pytest
from test_window import CLS_PROBE, engine  # noqa: F401 - the fixture, shared with the smoke test

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg to make a clip")
TIMEOUT = 60_000
FPS = 25
SQUARE = [0.2, 0.2, 0.8, 0.2, 0.8, 0.8, 0.2, 0.8]
LINK = {
    "format": "formvfx.link/1",
    "formvfx": "0.40.0",
    "project": "/projects/promo.fvxproj",
    "projectId": "p-1",
    "comp": {"id": 1, "name": "Lower third"},
    "width": 320,
    "height": 180,
    "frameRate": 25,
    "duration": 2.0,
}


@pytest.fixture(autouse=True, scope="module")
def no_formvfx(tmp_path_factory):
    """FormVFX's address for the engine: a port nothing listens on."""
    import os

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    before = {k: os.environ.get(k) for k in ("FORMVFX_URL", "FORMVFX_DATA_DIR")}
    os.environ["FORMVFX_URL"] = f"http://127.0.0.1:{port}"
    os.environ["FORMVFX_DATA_DIR"] = str(tmp_path_factory.mktemp("formvfx-data"))
    yield
    for key, value in before.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("pin-link") / "clip.mp4"
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=320x180:rate={FPS}:duration=2",
        "-c:v",
        "mpeg4",
        str(path),
    ]
    subprocess.run(command, check=True)
    return path


@pytest.fixture
def window(engine, clip, tmp_path):  # noqa: F811 - the imported fixture
    from playwright.sync_api import sync_playwright

    errors = []
    with sync_playwright() as p:
        claim = p.request.new_context(base_url=engine, extra_http_headers={"x-formcut-local": "1"})
        key = claim.post("/api/window/key").json()["key"]
        claim.dispose()
        api = p.request.new_context(base_url=engine, extra_http_headers={"x-formcut-local": "1", "x-formcut-window-key": key})
        uploaded = api.post("/api/media", multipart={"file": {"name": "clip.mp4", "mimeType": "video/mp4", "buffer": clip.read_bytes()}})
        assert uploaded.ok, uploaded.text()
        media_id = uploaded.json()["id"]
        pin = {"times": [0.0, 1 / FPS, 2 / FPS], "points": [SQUARE, SQUARE, SQUARE]}
        video = {"id": "plate", "kind": "video", "label": "plate", "start": 0, "duration": 2, "mediaId": media_id, "cornerPin": pin}
        project = {
            "title": "pinned",
            "width": 320,
            "height": 180,
            "fps": FPS,
            "activeTimeline": 0,
            "timelines": [{"id": "t1", "name": "Timeline 1", "tracks": [{"id": "v1", "name": "Video", "clips": [video]}]}],
        }
        made = api.post(
            "/api/rpc", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "project.create", "params": {"project": project}})
        )
        assert made.ok and "result" in made.json(), made.text()
        saved = tmp_path / "promo.fvxproj"  # the linked project is a file on this computer, as an import needs
        saved.write_text('{"uid": "p-1"}')
        linked = api.post(
            "/api/vfx-link/import",
            data=json.dumps({"link": {**LINK, "project": str(saved)}, "name": "promo - Lower third"}),
            headers={"content-type": "application/json"},
        )
        assert linked.status == 201, linked.text()
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(CLS_PROBE)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.add_init_script(f"sessionStorage.setItem('formcut-window-key', {key!r})")
        page.goto(engine + "/", wait_until="load", timeout=120_000)
        page.click(".mode-ask [data-later]", timeout=TIMEOUT)
        page.click(f'[data-open-project="{made.json()["result"]["id"]}"]', timeout=TIMEOUT)
        page.wait_for_function("() => document.querySelector('.start-overlay').hidden", timeout=TIMEOUT)
        yield page, linked.json(), errors
        browser.close()
        api.dispose()


def _show_track_section(page):
    page.locator(".clip.k-video").first.click()
    page.wait_for_selector('[data-ref="planar-btn"]', state="attached", timeout=TIMEOUT)
    for tab in ("animation", "adjust", "speed", "repair"):
        if page.locator('[data-ref="planar-btn"]').first.is_visible():
            break
        page.locator(f'[data-tab="{tab}"]').first.click()
        page.wait_for_timeout(300)


def test_a_corner_of_an_applied_pin_is_dragged_on_one_frame_and_undone(window):
    page, _, errors = window
    button = page.locator('[data-ref="pin-edit"]')
    assert button.get_attribute("hidden") is not None  # no clip chosen: nothing to edit
    _show_track_section(page)
    assert button.is_visible() and button.text_content() == "Edit corners"
    page.wait_for_timeout(500)
    before = page.evaluate("window.__cls")
    button.click()
    page.wait_for_selector(".preview-pin:not([hidden]) .pin-grip", timeout=TIMEOUT)
    page.wait_for_timeout(300)
    assert page.evaluate("window.__cls") == before, page.evaluate("window.__shifts")  # turning it on moves nothing
    assert page.locator(".preview-pin .pin-grip").count() == 4
    grip = page.locator('.preview-pin .pin-grip[data-corner="2"]')
    stage = page.locator(".stage").bounding_box()
    box = grip.bounding_box()
    assert abs(box["x"] + box["width"] / 2 - (stage["x"] + stage["width"] * 0.8)) < 3  # on the pin's bottom right
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] - 30, box["y"] - 20, steps=6)
    page.mouse.up()
    page.wait_for_function("() => document.querySelector('.pin-grip[data-corner=\"2\"]').classList.contains('is-edited')", timeout=TIMEOUT)
    moved = grip.bounding_box()
    assert moved["x"] < box["x"] - 20 and moved["y"] < box["y"] - 10
    page.keyboard.press("ControlOrMeta+z")
    page.wait_for_function("() => !document.querySelector('.pin-grip[data-corner=\"2\"]').classList.contains('is-edited')", timeout=TIMEOUT)
    back = grip.bounding_box()
    assert abs(back["x"] - box["x"]) < 2 and abs(back["y"] - box["y"]) < 2
    still = page.evaluate("window.__cls")
    button.click()
    page.wait_for_selector(".preview-pin", state="hidden", timeout=TIMEOUT)
    assert page.evaluate("window.__cls") == still
    assert not errors, errors


def test_the_track_workspace_offers_stop_or_hold_when_the_track_is_lost(window):
    page, _, errors = window
    _show_track_section(page)
    page.click('[data-ref="planar-btn"]')
    page.wait_for_selector(".pw", timeout=TIMEOUT)
    page.click('.pw [data-tool="rect"]')
    svg = page.locator(".pw [data-ref=svg]").bounding_box()
    page.mouse.move(svg["x"] + svg["width"] * 0.3, svg["y"] + svg["height"] * 0.3)
    page.mouse.down()
    page.mouse.move(svg["x"] + svg["width"] * 0.7, svg["y"] + svg["height"] * 0.7, steps=4)
    page.mouse.up()
    lost = page.locator('.pw [data-key="lost"]')
    lost.wait_for(timeout=TIMEOUT)
    assert lost.input_value() == "stop"
    assert page.eval_on_selector_all('.pw [data-key="lost"] option', "els => els.map(e => e.textContent)") == ["Stop", "Hold last position"]
    assert page.locator('.pw [data-key="perspective"]').is_checked()  # a rectangle is four corners: perspective by default
    lost.select_option("hold")
    assert lost.input_value() == "hold"
    assert "held at the last position" in (page.locator(".pw [data-ref=strip]").get_attribute("title") or "")
    assert not errors, errors


def test_a_live_link_says_so_and_render_and_replace_fails_in_words_with_formvfx_closed(window):
    page, item, errors = window
    page.click('[data-tab="Media"]', timeout=TIMEOUT)
    card = page.locator(f'.bin-card[data-media="{item["id"]}"]')
    card.wait_for(timeout=TIMEOUT)
    assert card.locator(f'[data-vfx-link="{item["id"]}"]').text_content() == "Live from FormVFX"
    assert card.locator(".bin-proxy").count() == 0 and card.locator(".bin-post").count() == 0
    render = card.locator(".bin-vfx-render")
    assert render.get_attribute("title") == "Render and replace"
    card.hover()
    render.click()
    page.wait_for_function(
        f"() => document.querySelector('[data-vfx-link=\"{item['id']}\"]').textContent === 'Render and replace failed'", timeout=TIMEOUT
    )
    assert "FormVFX" in (card.locator(f'[data-vfx-link="{item["id"]}"]').get_attribute("title") or "")
    assert not [e for e in errors if "vfx" in e.lower() or "pin" in e.lower()], errors
