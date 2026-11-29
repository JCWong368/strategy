import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAMILIES = {
    "macro_weekly": re.compile(r"^(?P<period>\d{4}-W\d{2})\.html$"),
    "a_share_framework": re.compile(r"^(?P<period>\d{4}W\d{2})\.html$"),
}
NAV_START = "<!-- WEEKLY_PERIOD_NAV_START -->"
NAV_END = "<!-- WEEKLY_PERIOD_NAV_END -->"
NAV_STYLE = """<style id="weekly-period-style">.weekly-period-nav{position:relative;display:flex;align-items:center;gap:7px;margin:0 0 10px;font:12px/1.4 Arial,"Microsoft YaHei",sans-serif}.weekly-period-nav a,.weekly-period-nav summary{color:#534ab7;text-decoration:none;padding:4px 8px;border:1px solid #e5e2da;border-radius:6px;background:#fff;white-space:nowrap}.weekly-period-nav details{position:relative;margin-left:auto}.weekly-period-nav summary{cursor:pointer;list-style:none}.weekly-period-nav summary::-webkit-details-marker{display:none}.weekly-period-nav details div{position:absolute;right:0;top:34px;z-index:100;min-width:190px;padding:5px;border:1px solid #e5e2da;border-radius:8px;background:#fff;box-shadow:0 5px 20px #0002}.weekly-period-nav details a{display:block;border:0;border-radius:4px}.weekly-period-nav details a[aria-current]{background:#f6f4fc;font-weight:700}.weekly-period-nav .disabled{color:#aaa;border:1px solid #e5e2da;border-radius:6px;padding:4px 8px}.weekly-period-nav .latest{color:#b8860b}@media(max-width:600px){.weekly-period-nav{flex-wrap:wrap}.weekly-period-nav details{margin-left:0}}</style>"""


def period_key(period):
    return tuple(int(x) for x in re.findall(r"\d+", period))


def display_title(family, period):
    return f"{period} 宏观周报" if family == "macro_weekly" else f"A股策略框架分析 · {period}"


def reports_for(family):
    directory = HERE / family
    reports = []
    for path in directory.glob("*.html"):
        match = FAMILIES[family].match(path.name)
        if match:
            reports.append({"period": match.group("period"), "file": path.name, "title": display_title(family, match.group("period"))})
    return sorted(reports, key=lambda x: period_key(x["period"]))


def navigation(reports, current):
    index = next(i for i, item in enumerate(reports) if item["period"] == current)
    previous = f'<a href="{html.escape(reports[index-1]["file"], quote=True)}">← 上一期</a>' if index else '<span class="disabled">← 上一期</span>'
    following = f'<a href="{html.escape(reports[index+1]["file"], quote=True)}">下一期 →</a>' if index + 1 < len(reports) else '<span class="disabled">下一期 →</span>'
    links = "".join(
        f'<a href="{html.escape(item["file"], quote=True)}"{(" aria-current=\"page\"" if item["period"] == current else "")}>{html.escape(item["title"])}</a>'
        for item in reversed(reports)
    )
    latest = reports[-1]
    latest_link = '<span class="latest">当前最新</span>' if current == latest["period"] else f'<a class="latest" href="{html.escape(latest["file"], quote=True)}">最新 {html.escape(latest["period"])}</a>'
    return f'{NAV_START}<nav class="weekly-period-nav" aria-label="周报周期切换">{previous}{following}<details><summary>{html.escape(current)} · 切换周期</summary><div>{links}</div></details>{latest_link}</nav>{NAV_END}'


def inject_navigation(path, reports, current):
    text = path.read_text(encoding="utf-8")
    text = re.sub(re.escape(NAV_START) + ".*?" + re.escape(NAV_END), "", text, flags=re.S)
    if 'id="weekly-period-style"' not in text:
        text = text.replace("</head>", NAV_STYLE + "</head>", 1)
    text = re.sub(r"<main\b[^>]*>", lambda match: match.group(0) + navigation(reports, current), text, count=1)
    path.write_text(text, encoding="utf-8")


def update_index(manifests):
    path = HERE / "index.html"
    text = path.read_text(encoding="utf-8")
    for family, manifest in manifests.items():
        latest = manifest["latest"]
        pattern = rf'url: "{re.escape(family)}/[^"]+",\s*\n\s*name: "[^"]+",'
        replacement = f'url: "{family}/{latest["file"]}",\n    name: "{latest["title"]}",'
        text, count = re.subn(pattern, replacement, text, count=1)
        if count != 1:
            raise RuntimeError(f"无法更新总站 {family} 入口")
    path.write_text(text, encoding="utf-8")


def sync(sources):
    manifests = {}
    copied = []
    for family, source in sources.items():
        if source:
            period_match = re.search(r"\d{4}-W\d{2}" if family == "macro_weekly" else r"\d{4}W\d{2}", source.name)
            if not period_match:
                raise RuntimeError(f"无法从文件名识别期次：{source.name}")
            destination = HERE / family / f"{period_match.group(0)}.html"
            shutil.copy2(source, destination)
            copied.append((source, destination))
    for family in FAMILIES:
        reports = reports_for(family)
        if not reports:
            raise RuntimeError(f"{family} 未发现周报")
        for report in reports:
            inject_navigation(HERE / family / report["file"], reports, report["period"])
        manifest = {"family": family, "latest": reports[-1], "periods": reports}
        (HERE / family / "latest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        manifests[family] = manifest
    update_index(manifests)
    for source, destination in copied:
        shutil.copy2(destination, source)
    return manifests


def deploy(manifests):
    paths = ["index.html", "publish_weekly.py", *FAMILIES]
    subprocess.run(["git", "add", "--", *paths], cwd=HERE, check=True)
    changed = subprocess.run(["git", "diff", "--cached", "--quiet", "--", *paths], cwd=HERE).returncode
    if changed == 0:
        print("周报内容无变化，跳过提交")
        return
    if changed != 1:
        raise RuntimeError("git diff --cached 失败")
    periods = " / ".join(manifest["latest"]["period"] for manifest in manifests.values())
    subprocess.run(["git", "commit", "-m", f"publish weekly dashboards {periods}"], cwd=HERE, check=True)
    for attempt in range(1, 6):
        result = subprocess.run(["git", "push", "origin", "main"], cwd=HERE)
        if result.returncode == 0:
            return
        if attempt < 5:
            time.sleep(15)
    raise RuntimeError("git push 连续 5 次失败，本地提交已保留")


def main():
    parser = argparse.ArgumentParser(description="同步周报、生成最新清单与周期导航，并可自动提交推送")
    parser.add_argument("--macro", type=Path, help="新的宏观周报 HTML 路径")
    parser.add_argument("--ashare", type=Path, help="新的 A 股策略 HTML 路径")
    parser.add_argument("--deploy", action="store_true", help="同步后提交并推送 main")
    args = parser.parse_args()
    sources = {"macro_weekly": args.macro, "a_share_framework": args.ashare}
    for source in sources.values():
        if source and not source.is_file():
            raise FileNotFoundError(source)
    manifests = sync(sources)
    for family, manifest in manifests.items():
        print(f'{family}: {manifest["latest"]["title"]}，共 {len(manifest["periods"])} 期')
    if args.deploy:
        deploy(manifests)


if __name__ == "__main__":
    sys.exit(main())
