"""Excel snapshot of one completed rolling backtest. Never recalculates predictions."""

from collections.abc import Iterable
from io import BytesIO
from itertools import groupby
from tempfile import TemporaryDirectory

from xlsxwriter import Workbook

from app.core.enums import MarketMask
from app.models import BacktestJob, BacktestResult

MODELS = {
    "ensemble": "综合四种模型",
    "uniform": "均匀随机基准",
    "bayesian_position": "位置贝叶斯",
    "decay_position": "指数衰减位置",
    "pairwise_bayesian": "两位联合贝叶斯",
}
MASKS = {
    "HT": "头尾 P1XXP4",
    "T123": "三字 P1P2P3X",
    "T124": "三字 P1P2XP4",
    "T134": "三字 P1XP3P4",
    "T234": "三字 XP2P3P4",
    "EXACT4": "四字完全定位",
}
PERCENT = "0.000%"
SUMMARY = [
    "Top-K",
    "命中率",
    "随机基准",
    "绝对提升",
    "相对Lift",
    "95%区间",
    "单侧P值",
    "校正后显著",
    "最大连续未中",
    "真实平均排名",
]
DETAIL = ["目标期", "日期", "市场", "命中", "实际组合", "实际排名", "随机基准", "选中概率质量"]
RANKING = [
    "Top-K",
    "档内排名",
    "定位",
    "命中期数",
    "评估期数",
    "命中率",
    "随机基准",
    "绝对提升",
    "相对Lift",
    "真实平均排名",
]


class Report:
    def __init__(self, book: Workbook):
        self.book = book
        self.formats = {}

    def style(self, **options):
        key = tuple(options.items())
        if key not in self.formats:
            self.formats[key] = self.book.add_format(
                {
                    "font_name": "Microsoft YaHei",
                    "font_size": 10,
                    "font_color": "#34445C",
                    "valign": "vcenter",
                    "align": "center",
                    **options,
                }
            )
        return self.formats[key]

    def sheet(self, name, title, subtitle, widths):
        sheet = self.book.add_worksheet(name)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.set_paper(9)
        sheet.set_default_row(21)
        sheet.set_tab_color("#3275CF" if name == "回测结果" else "#008768")
        for col, width in enumerate(widths):
            sheet.set_column(col, col, width)
        sheet.set_row(0, 32)
        sheet.merge_range(
            0,
            0,
            0,
            9,
            title,
            self.style(
                bg_color="#18365A",
                font_color="white",
                bold=True,
                font_size=14,
                align="left",
                indent=1,
            ),
        )
        sheet.merge_range(
            1, 0, 1, 9, subtitle, self.style(bg_color="#F2F6FC", align="left", indent=1)
        )
        return sheet

    def section(self, sheet, index, title):
        sheet.set_row(index, 25)
        sheet.merge_range(
            index,
            0,
            index,
            9,
            title,
            self.style(bold=True, font_color="#1757A4", bg_color="#E5F0FF", align="left", indent=1),
        )

    def header(self, sheet, index, labels):
        sheet.set_row(index, 24)
        sheet.write_row(
            index,
            0,
            labels,
            self.style(
                bold=True,
                font_color="#495E7B",
                bg_color="#F4F7FA",
                bottom=1,
                bottom_color="#DCE5EF",
            ),
        )

    def data(self, sheet, index, values, formats, accent):
        for col, (value, number_format) in enumerate(zip(values, formats, strict=True)):
            color = "#34445C"
            if col == accent:
                if value == "命中" or isinstance(value, float) and value > 0:
                    color = "#008356"
                elif isinstance(value, float) and value < 0:
                    color = "#BE4040"
                else:
                    color = "#66758D"
            sheet.write(
                index,
                col,
                value,
                self.style(
                    num_format=number_format,
                    font_color=color,
                    bold=col == accent,
                    bg_color="#F7F9FC" if index % 2 else "#FFFFFF",
                ),
            )


def build_report(
    job: BacktestJob, summary_mask: str, mask: str, k: int, rows: Iterable[BacktestResult]
) -> bytes:
    summary = job.summary or {}
    metrics = summary.get("metrics", [])
    count = summary.get("evaluated_targets", 0)
    tiers = summary.get("k_by_mask", {})
    expected = {(m.value, tier) for m in MarketMask for tier in tiers.get(m.value, job.k_values)}
    actual = {(m["mask"], m["k"]) for m in metrics if m["n"] == count}
    if not count or actual != expected or len(metrics) != len(expected) or (mask, k) not in actual:
        raise ValueError("Incomplete summary")
    metrics = sorted(metrics, key=lambda m: (m["k"], -m["hit_rate"], m["mask"]))
    chosen = next(m for m in metrics if m["mask"] == mask and m["k"] == k)
    game = "排列5" if job.game == "p5" else "7星彩"
    label = f"{game}   /   {MODELS[job.model_name]}   /   {count} 期"
    dates = f"{summary['target_start']} 至 {summary['target_end']}"
    output = BytesIO()
    # Keep memory bounded for long runs and clean up XML files even on failure.
    with (
        TemporaryDirectory() as tmp,
        Workbook(
            output,
            {
                "constant_memory": True,
                "tmpdir": tmp,
                "strings_to_formulas": False,
                "strings_to_urls": False,
            },
        ) as book,
    ):
        report = Report(book)
        sheet = report.sheet(
            "回测结果",
            f"滚动回测    |    {label}",
            f"{dates}      最小训练期数 {job.min_train_size}      任务 {job.id}",
            [14, 17, 16, 14, 15, 23, 16, 21, 17, 17],
        )
        sheet.freeze_panes(2, 0)
        report.section(sheet, 2, f"命中率汇总    ·    {summary_mask}   {MASKS[summary_mask]}")
        report.header(sheet, 3, SUMMARY)
        index = 4
        for m in metrics:
            if m["mask"] != summary_mask:
                continue
            report.data(
                sheet,
                index,
                [
                    m["k"],
                    m["hit_rate"],
                    m["baseline_probability"],
                    m["absolute_lift"],
                    m["relative_lift"],
                    f"{m['wilson_low']:.2%} – {m['wilson_high']:.2%}",
                    m["p_value_one_sided"],
                    "需复验" if m["significant_after_bonferroni"] else "否",
                    m["max_miss_streak"],
                    m["mean_actual_rank"],
                ],
                ["0", PERCENT, PERCENT, PERCENT, "0.0000", "@", "0.00E+00", "@", "0", "0.0"],
                3,
            )
            index += 1
        report.section(
            sheet,
            index,
            f"逐期结果    ·    {mask}   {MASKS[mask]}    /    Top {k}    /    "
            f"命中 {chosen['hits']} 期，共 {count} 期    /    实际排名 ≤ {k} 为命中",
        )
        index += 1
        report.header(sheet, index, DETAIL)
        sheet.autofilter(index, 0, index + count, len(DETAIL) - 1)
        sheet.repeat_rows(index)
        hits = total = 0
        for total, row in enumerate(rows, start=1):
            hits += int(row.hit)
            report.data(
                sheet,
                index + total,
                [
                    row.target_issue,
                    row.target_date,
                    row.market,
                    "命中" if row.hit else "未中",
                    row.actual_candidate,
                    row.actual_rank,
                    row.baseline_probability,
                    row.selected_probability_mass,
                ],
                ["@", "yyyy-mm-dd", "@", "@", "@", "0", PERCENT, PERCENT],
                3,
            )
        if total != count or hits != chosen["hits"]:
            raise ValueError("Results do not match summary")

        ranking = report.sheet(
            "命中率排名",
            f"命中率排名    |    {label}",
            f"{dates}      同档位按历史命中率降序排列。各定位的随机基准不同，"
            "请结合相对 Lift 判断。历史表现不代表下期概率。",
            [13, 15, 28, 15, 15, 16, 16, 16, 16, 18],
        )
        report.header(ranking, 2, RANKING)
        ranking.freeze_panes(3, 0)
        ranking.repeat_rows(0, 2)
        ranking.autofilter(2, 0, 2 + len(metrics), len(RANKING) - 1)
        index = 3
        for tier, group in groupby(metrics, key=lambda m: m["k"]):
            last_rate = None
            for position, m in enumerate(group, start=1):
                if m["hit_rate"] != last_rate:
                    rank, last_rate = position, m["hit_rate"]
                report.data(
                    ranking,
                    index,
                    [
                        tier,
                        rank,
                        f"{m['mask']}  {MASKS[m['mask']]}",
                        m["hits"],
                        count,
                        m["hit_rate"],
                        m["baseline_probability"],
                        m["absolute_lift"],
                        m["relative_lift"],
                        m["mean_actual_rank"],
                    ],
                    ["0", "0", "@", "0", "0", PERCENT, PERCENT, PERCENT, "0.0000", "0.0"],
                    7,
                )
                index += 1
    return output.getvalue()
