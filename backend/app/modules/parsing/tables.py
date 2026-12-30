"""仅保存单元格文字及合并范围，不传递解析服务的 HTML。"""

from html.parser import HTMLParser


class Grid(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None
        self.count = 0

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in ("th", "td") and self.rows:
            self.count += 1
            if self.count > 5000:
                raise ValueError
            attr = dict(attrs)
            self.cell = {"text": "", "header": tag == "th"}
            for name in ("rowspan", "colspan"):
                size = int(attr.get(name) or 1)
                if not 1 <= size <= 128:
                    raise ValueError
                self.cell[name] = size
            self.rows[-1].append(self.cell)
        elif tag == "br" and self.cell:
            self.cell["text"] += "\n"

    def handle_data(self, data):
        if self.cell:
            self.cell["text"] += data

    def handle_endtag(self, tag):
        if tag in ("td", "th", "tr"):
            self.cell = None


def table_cells(body):
    if not isinstance(body, str) or len(body) > 250000:
        return []
    grid = Grid()
    try:
        grid.feed(body)
        grid.close()
    except (ValueError, AssertionError):
        return []
    if not any(c["text"].strip() for row in grid.rows for c in row):
        return []
    return [row for row in grid.rows if row]
