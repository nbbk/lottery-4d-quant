"""Build a standalone Cloudflare Pages report from a backtest summary JSON."""

import argparse
import html
import json
import shutil
from pathlib import Path

EXAMPLE = {
    "evaluated_targets": 100,
    "conclusion": "这是合成示例，用于演示报告阅读方式。",
    "metrics": [
        {"mask": "HT", "k": 36, "n": 100, "hits": 34, "hit_rate": 0.34,
         "baseline_probability": 0.36, "significant_after_bonferroni": False},
        {"mask": "T123", "k": 72, "n": 100, "hits": 8, "hit_rate": 0.08,
         "baseline_probability": 0.072, "significant_after_bonferroni": False},
    ],
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--version", default="local")
    parser.add_argument("--tool-dir", type=Path, help="Built exclusion tool assets for Pages")
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--data-date", help="Data cutoff shown in the report")
    args = parser.parse_args()
    if args.summary and not args.data_date:
        parser.error("--summary requires --data-date")
    summary = json.loads(args.summary.read_text(encoding="utf-8-sig")) if args.summary else EXAMPLE
    rows = []
    for row in summary["metrics"]:
        significance = "待独立复验" if row["significant_after_bonferroni"] else "未达阈值"
        rows.append(
            f"<tr><th scope='row'>{html.escape(row['mask'])}</th><td>{int(row['k'])}</td>"
            f"<td>{int(row['hits'])}/{int(row['n'])}</td><td>{row['hit_rate']:.2%}</td>"
            f"<td>{row['baseline_probability']:.2%}</td><td>{significance}</td></tr>"
        )
    dataset = html.escape(args.data_date) if args.summary else "合成示例"
    version = html.escape(args.version)
    conclusion = html.escape(summary["conclusion"])
    args.output.mkdir(parents=True, exist_ok=True)
    tool_link = ""
    scripts = ""
    if args.tool_dir:
        for filename in ("exclude.html", "exclude.js", "exclude.css"):
            shutil.copyfile(args.tool_dir / filename, args.output / filename)
        tool_link = '<a href="exclude.html">打开组码排除</a> · '
        scripts = "script-src 'self'; "
    (args.output / "index.html").write_text(
        f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>四位数开奖研究报告</title>
<link rel="stylesheet" href="report.css">
<main>
  <h1>四位数开奖研究报告</h1>
  <p class="metadata">数据：{dataset} · 版本：{version} · 样本：{int(summary["evaluated_targets"])} 期</p>
  <p>{conclusion}</p>
  <div class="table"><table><caption>命中覆盖与均匀随机基准</caption>
  <thead><tr><th scope="col">候选空间</th><th scope="col">Top-K</th><th scope="col">命中期数</th>
  <th scope="col">覆盖率</th><th scope="col">随机基准</th><th scope="col">多重检验</th></tr></thead>
  <tbody>{''.join(rows)}</tbody></table></div>
  <p>{tool_link}<a href="https://github.com/nbbk/lottery-4d-quant/releases">下载研究工具</a> ·
  <a href="https://github.com/nbbk/lottery-4d-quant/blob/main/docs/METHODOLOGY.md">回测方法</a></p>
</main>
</html>
""",
        encoding="utf-8",
    )
    (args.output / "report.css").write_text(
        """
:root { font: 16px/1.65 system-ui, sans-serif; color: #172b36; background: #eef5f4; }
main { max-width: 64rem; margin: 4rem auto; padding: 1.5rem; }
h1 { margin: 0; line-height: 1.2; font-size: clamp(2rem, 5vw, 3.5rem); }
.metadata { color: #486268; }
.table { overflow-x: auto; background: white; border: 1px solid #cbdedc; border-radius: .6rem; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
caption, th, td { padding: .9rem; text-align: left; white-space: nowrap; }
caption { font-weight: 650; }
thead { background: #dceae7; }
tbody tr + tr { border-top: 1px solid #dceae7; }
a { color: #12665b; }
""",
        encoding="utf-8",
    )
    (args.output / "_headers").write_text(
        "/*\n  X-Content-Type-Options: nosniff\n"
        "  Referrer-Policy: no-referrer\n"
        f"  Content-Security-Policy: default-src 'none'; {scripts}style-src 'self'; base-uri 'none'; frame-ancestors 'none'\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
