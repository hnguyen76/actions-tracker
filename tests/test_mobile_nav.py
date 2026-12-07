from html.parser import HTMLParser
from pathlib import Path


TEMPLATE = Path(__file__).parents[1] / "src/actions_tracker/templates/index.html"


class _NavParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_bottom = False
        self.in_tabs = False
        self.in_bottom_button = False
        self.bottom = []
        self.tabs = []
        self.bottom_text = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        classes = set(values.get("class", "").split())
        if tag == "nav" and values.get("id") == "bottombar":
            self.in_bottom = True
        elif tag == "nav" and "tabs" in classes:
            self.in_tabs = True
        elif tag == "button" and self.in_bottom:
            self.in_bottom_button = True
            self.bottom.append(values)
        elif tag == "button" and self.in_tabs:
            self.tabs.append(values)

    def handle_endtag(self, tag):
        if tag == "button":
            self.in_bottom_button = False
        elif tag == "nav" and self.in_bottom:
            self.in_bottom = False
        elif tag == "nav" and self.in_tabs:
            self.in_tabs = False

    def handle_data(self, data):
        if self.in_bottom_button and data.strip():
            self.bottom_text.append(data.strip())


def test_mobile_nav_is_five_sections_that_cover_every_page():
    """Redesign (Dec 2026): the phone bar holds five sections, an icon and one word each; every page of the site
    belongs to exactly one section (index.html NAV_GROUPS), whose pages show as chips."""
    import re
    source = TEMPLATE.read_text(encoding="utf-8")
    parser = _NavParser()
    parser.feed(source)
    assert [button["data-group"] for button in parser.bottom] == ["today", "2h", "results", "research", "soccer"]
    assert parser.bottom_text == ["Hôm nay", "2H", "Kết quả", "Phân tích", "Đá banh"]
    groups = re.findall(r'\{ id: "([\w-]+)", label: "[^"]+",\s*tabs: \[([^\]]+)\] \}', source)
    assert [g for g, _ in groups] == ["today", "2h", "results", "research", "soccer"]
    grouped = [tab for _, tabs in groups for tab in re.findall(r'"([\w-]+)"', tabs)]
    assert sorted(grouped) == sorted(tab["data-tab"] for tab in parser.tabs) and len(grouped) == len(set(grouped))
