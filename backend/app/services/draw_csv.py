"""Portable CSV exchange for historical draws."""

import csv
import hashlib
import io
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.enums import Game
from app.models import Draw
from app.services.sources import normalize_p5_issue, rule_version_for

COLUMNS = ("game", "issue", "draw_date", "full_result")
MAX_CSV_BYTES = 2 * 1024 * 1024


def export_draws(session: Session, game: Game) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(COLUMNS)
    valid_rows = session.execute(
        select(Draw.game, Draw.issue, Draw.draw_date, Draw.full_result)
        .where(Draw.game == game.value)
        .order_by(Draw.draw_date, Draw.issue)
    )
    for record in valid_rows:
        writer.writerow(
            value if not isinstance(value, str) or not value.startswith(("=", "+", "-", "@", "\t", "\r"))
            else "'" + value
            for value in record
        )
    return output.getvalue().encode("utf-8-sig")


def import_draws(session: Session, content: bytes) -> dict[str, int]:
    if len(content) > MAX_CSV_BYTES:
        raise ValueError("CSV 最大 2 MiB。")
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != list(COLUMNS):
        raise ValueError("CSV 表头须为 game,issue,draw_date,full_result。")
    seen = set()
    records = []
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    for row in reader:
        try:
            if None in row:
                raise ValueError()
            game = Game(row["game"].strip())
            issue = row["issue"].strip()
            if game == Game.P5:
                issue = normalize_p5_issue(issue)
            if not re.fullmatch(r"[0-9]{5,8}", issue):
                raise ValueError()
            raw_date = row["draw_date"].strip()
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date):
                raise ValueError()
            draw_date = date.fromisoformat(raw_date)
            if draw_date > today:
                raise ValueError()
            result = row["full_result"].strip()
            pattern = r"[0-9](?: [0-9]){4}"
            if game != Game.P5:
                pattern = r"[0-9](?: [0-9]){5} (?:[0-9]|1[0-4])"
            if re.fullmatch(r"[0-9]{5}" if game == Game.P5 else r"[0-9]{7}", result):
                result = " ".join(result)
            if not re.fullmatch(pattern, result):
                raise ValueError()
            if (game, issue) in seen:
                raise ValueError("同一彩种和期号重复")
            seen.add((game, issue))
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"CSV 第 {reader.line_num} 行无效。请检查彩种、期号、日期和号码。") from exc
        p1, p2, p3, p4 = map(int, result.split()[:4])
        records.append(dict(
            game=game.value, issue=issue, draw_date=draw_date, full_result=result,
            p1=p1, p2=p2, p3=p3, p4=p4, verified=False,
            rule_version=rule_version_for(game, draw_date),
            source_url="urn:lottery4d:csv-import",
            source_hash=hashlib.sha256(f"{game.value}|{issue}|{draw_date}|{result}".encode()).hexdigest(),
            source_payload={"csv_import": True},
        ))
    if not records:
        raise ValueError("CSV 没有记录。")
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
    inserted = 0
    for index in range(0, len(records), 50):
        stmt = insert(Draw).values(records[index:index + 50]).on_conflict_do_nothing(
            index_elements=[Draw.game, Draw.issue]
        ).returning(Draw.id)
        inserted += len(session.scalars(stmt).all())
    session.commit()
    return {"inserted": inserted, "skipped": len(records) - inserted}
