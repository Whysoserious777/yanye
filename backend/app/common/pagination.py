from typing import Annotated

from fastapi import Depends, Query


class Page:
    def __init__(
        self,
        cursor: int = Query(0, ge=0, le=2_000_000_000),
        limit: int = Query(100, ge=1, le=200),
    ):
        self.start = cursor
        self.limit = limit

    def fetch(self, db, stmt, formatter):
        rows = db.execute(stmt.offset(self.start).limit(self.limit + 1)).all()
        return {
            "items": [formatter(*row) for row in rows[: self.limit]],
            "next_cursor": str(self.start + self.limit)
            if len(rows) > self.limit
            else None,
        }


Pagination = Annotated[Page, Depends()]
