"""Halloween LIVING pins (2026-10-31, owner order 18:50 CDT).

The first build reached the owner's phone as a still picture: the
poster sat motionless while the page around it never moved. The
living rebuild makes the splash a living page INDEPENDENT of the
video — ambient CSS layers (breathing field, moon glow, drifting
fog, rising embers, card sheen) animating from first paint — sets the
video's muted state as a property (what mobile autoplay policy
reads), and guarantees the greeting animates exactly once: inside
the video when it plays, or as DOM letters below the card when
playback has not begun within ~1.1s. The greeting element is a stage
sibling AFTER the card in a column layout — clear space, never over
the art or its name block. These pins inspect the shipped sources;
the DOM rehearsal (tests/halloween_living_rehearsal.js) proves the
runtime behavior against fixture dates.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent
HOME = SRC / "site" / "index.html"
VIDEO = "/assets/halloween-night-watch.mp4"


def _home() -> str:
    return HOME.read_text(encoding="utf-8")


def _js() -> str:
    return (SRC / "static" / "js" / "home-halloween.js").read_text(
        encoding="utf-8")


def _css() -> str:
    return (SRC / "static" / "halloween-splash.css").read_text(
        encoding="utf-8")


def _block(html: str) -> str:
    start = html.index('id="sentinel-halloween"')
    end = html.index('<div class="page">', start)
    return html[start:end]


def test_markup_carries_the_living_layers():
    block = _block(_home())
    for cls in ("hw-base", "hw-moon", "hw-fog hw-fog--a", "hw-fog hw-fog--b",
                "hw-embers", "hw-card", "hw-greet"):
        assert f'class="{cls}"' in block, cls
    assert block.count('class="hw-ember"') == 12
    # The greeting is built by the controller only when the video is
    # not playing — the markup carries an empty slot, never the text.
    assert '<p class="hw-greet" aria-hidden="true"></p>' in block
    # Order in the column stage: card first, greeting after, skip last.
    assert block.index("hw-card") < block.index("hw-greet") \
        < block.index("sentinel-halloween__skip")


def test_video_markup_declares_autoplay_and_loop():
    block = _block(_home())
    assert "muted playsinline autoplay loop" in block
    assert f'data-src="{VIDEO}"' in block


def test_controller_sets_muted_as_a_property():
    js = _js()
    # THE mobile-autoplay fix: the policy reads the property.
    assert "video.muted=true" in js
    assert "video.defaultMuted=true" in js


def test_greeting_fallback_is_wired():
    js = _js()
    assert "addEventListener('playing'" in js
    assert "window.setTimeout(activateGreeting,1100)" in js
    assert "addEventListener('error',activateGreeting)" in js
    assert "played.catch(activateGreeting)" in js


def test_stylesheet_animates_every_layer():
    css = _css()
    for keyframes in ("@keyframes hwBreathe", "@keyframes hwMoonPulse",
                      "@keyframes hwFogA", "@keyframes hwFogB",
                      "@keyframes hwEmberA", "@keyframes hwEmberB",
                      "@keyframes hwEmberC", "@keyframes hwEmberD",
                      "@keyframes hwCardGlow", "@keyframes hwSheen",
                      "@keyframes hwGreetIn", "@keyframes hwGreetGlow"):
        assert keyframes in css, keyframes
    assert css.count(".hw-ember:nth-child(") == 12
    assert css.count(".hw-greet__ch:nth-child(") == 15
    # Column stage + a card that leaves room for the greeting below.
    assert "flex-direction:column" in css
    assert "height:min(68vh,1100px)" in css


def test_reduced_motion_stills_every_layer():
    css = _css()
    reduced = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".hw-embers{display:none}" in reduced
    assert "animation:none!important" in reduced


def test_dom_rehearsal_passes():
    if not shutil.which("node"):
        pytest.skip("node is not installed on this host (the rehearsal "
                    "runs on the build VM, where it passes)")
    proc = subprocess.run(
        ["node", str(SRC / "tests" / "halloween_living_rehearsal.js")],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and "HALLOWEEN_LIVING_OK" in proc.stdout, \
        proc.stdout[-2000:] + proc.stderr[-500:]
