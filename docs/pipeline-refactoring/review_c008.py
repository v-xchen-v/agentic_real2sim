"""Prepare an offline visual review of the archived c008 replay, without signing off."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from string import Template

from verify_c008 import check


def review_page(result):
    checked = check(result)
    package = Path("samples/droid_one_rpl/cp2_m9_grasp_alignment/alignment_package.json")
    manifest = json.loads(package.read_text())
    if manifest["selected_candidate"] != "c008" or manifest["selection_revision"] != 2:
        raise ValueError("Expected the c008 revision 2 package")
    expected = {asset["path"]: asset["sha256"] for asset in manifest["assets"]}
    if checked["states_sha256"] != expected["candidates/c008/cache/states.npz"]:
        raise ValueError("State differs from the c008 revision 2 package")

    # Both c009 videos have the same format and duration as c008.
    videos = {}
    for name in checked["videos"]:
        data = (result / name).read_bytes()
        if sha256(data).hexdigest() != expected[name]:
            raise ValueError(f"{name} differs from the archived c008 video")
        videos[Path(name).stem] = b64encode(data).decode("ascii")
    return PAGE.substitute(run=escape(result.parent.name), state=checked["states_sha256"][:12], **videos)


PAGE = Template("""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>R9 · c008 双机位复核</title>
<style>
body{background:#111a22;color:#f1f5f9;font:15px/1.5 system-ui;margin:12px auto;padding:0 16px;max-width:1440px}
header,nav,section{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{justify-content:space-between}h1{font-size:20px;margin:0}small,p{color:#bed0dd}
nav{margin:10px 0}button{background:#233545;color:inherit;border:1px solid #476078;border-radius:7px;padding:7px 12px;cursor:pointer}
button:hover,button:focus{background:#365370}button[data-start]{color:#83ead9}
video{display:block;width:100%;max-height:34vh;background:#080e14;margin:6px 0}
input{flex:1;accent-color:#65dec8}output{font-variant-numeric:tabular-nums}strong{color:#ffd08b}
</style>
<header><h1>R9　双机位复核 · c008</h1><small>$run　状态 $state　·　待人工判断</small></header>
<nav>
<button data-start="7">7 s　抓起</button><button data-start="16">16 s　入碗 · ¼ 速</button>
<button data-start="19">19 s　末态</button>
<button id="toggle">播放</button><button id="prev">上一帧</button><button id="next">下一帧</button>
</nav>
<section><input type="range" min="0" max="615" value="0" aria-label="展示帧"><output></output></section>
<video muted playsinline preload="auto" aria-label="ext1" src="data:video/mp4;base64,$ext1"></video>
<video muted playsinline preload="auto" aria-label="ext2" src="data:video/mp4;base64,$ext2"></video>
<p>上方 ext1，下方 ext2。每路从左到右为实拍、零偏移、c008。暂停后记录机位、帧号和实际观察。遮挡时注明无法判断。</p>
<p><strong>实拍边界</strong>　第 607–615 帧两路均缺少实拍。末帧播放位置 20.500 秒，对应仿真 20.475 秒。展示帧从 0 编号。</p>
<script>
const views = [...document.querySelectorAll('video')], first = views[0];
const bar = document.querySelector('input'), label = document.querySelector('output');
const toggle = document.querySelector('#toggle');
function show(n) {
  bar.value = n;
  const note = n === 0 ? ' · ext2 无实拍' : n >= 607 ? ' · 两路无实拍' : '';
  label.textContent = '帧 ' + n + ' / 615　' + (n/30).toFixed(3) + ' s' + note;
}
function frame() { return Math.min(615, Math.floor(first.currentTime * 30 + 1e-6)); }
function seek(n) {
  n = Math.max(0, Math.min(615, n));
  // Seek inside a frame to avoid landing on the previous frame at a rounded boundary.
  for (const v of views) { v.pause(); v.currentTime = (n + .5) / 30; }
  toggle.textContent = '播放';
  show(n);
}
async function play(n, speed) {
  if (n > 614) n = 0;
  try {
    for (const v of views) { v.currentTime = n / 30; v.playbackRate = speed; }
    await Promise.all(views.map(v => v.play()));
    toggle.textContent = '暂停';
  } catch (error) {
    if (error.name !== 'AbortError') { seek(n); label.textContent = '播放失败，请检查浏览器的 H.264 支持'; }
  }
}
for (const button of document.querySelectorAll('[data-start]')) {
  const t = Number(button.dataset.start);
  button.onclick = () => play(t * 30, t === 16 ? .25 : 1);
}
toggle.onclick = () => first.paused ? play(+bar.value, first.playbackRate) : seek(frame());
document.querySelector('#prev').onclick = () => seek(frame()-1);
document.querySelector('#next').onclick = () => seek(frame()+1);
bar.oninput = () => seek(+bar.value);
first.ontimeupdate = () => { if (!first.paused) show(frame()); };
first.onended = () => seek(615);
show(0);
</script></html>
""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="fixed replay result directory")
    parser.add_argument("page", type=Path, help="new HTML file outside the replay")
    args = parser.parse_args()
    result = args.result.resolve()
    if args.page.resolve().is_relative_to(result):
        parser.error("Write the review page outside the replay directory")
    page = review_page(result)
    with args.page.open("x", encoding="utf-8") as output:
        output.write(page)
