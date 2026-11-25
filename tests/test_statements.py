"""Offline tests for statement extraction and diffing."""

from fedwatch.statements import discover_statement_dates, extract_body, word_diff

PAGE = """<html><head><style>x{}</style><script>y</script></head><body>
<nav>Data About Careers</nav>
<p>For release at 2:00 p.m. EDT</p>
<p>The Committee decided to maintain the target range for the federal funds rate
at 3-3/4 to 4 percent. Economic activity is expanding at a strong pace.</p>
<p>Voting against the monetary policy action were A. Dove.</p>
<p>For media inquiries, please email media@example.gov</p>
<footer>Board of Governors</footer></body></html>"""


def test_extract_body_strips_chrome_and_keeps_dissent():
    body = extract_body(PAGE)
    assert body.startswith("The Committee decided to maintain")
    assert "Voting against" in body
    assert "For media inquiries" not in body
    assert "Data About Careers" not in body
    assert "Board of Governors" not in body


def test_extract_body_returns_none_without_anchors():
    assert extract_body("<html><body><p>unrelated</p></body></html>") is None


def test_discover_statement_dates_sorted_unique():
    html = ('<a href="monetary20261028a.htm">x</a><a href="monetary20260916a.htm">y</a>'
            '<a href="monetary20261028a.htm">x2</a>')
    assert discover_statement_dates(html) == ["20260916", "20261028"]


def test_word_diff_counts_changes():
    out = word_diff("a b c d", "a b x d")
    assert out["n_change_blocks"] == 1
    assert out["changes"][0]["old"] == "c" and out["changes"][0]["new"] == "x"
    assert out["similarity"] < 1.0


OLD_STYLE_HTML = """
<html><body>
<p>Information received since the Federal Open Market Committee met in October
suggests that economic activity has been expanding at a moderate pace.</p>
<p>Voting for the FOMC monetary policy action were: A; B; and C.</p>
<p>Last Update: December 16, 2015</p>
</body></html>
"""

NEW_STYLE_HTML = """
<html><body>
<p>Recent indicators suggest that economic activity has been expanding at a
solid pace.</p>
<p>For media inquiries, call 202-452-2955.</p>
</body></html>
"""


def test_extract_body_old_style_uses_last_update_end():
    body = extract_body(OLD_STYLE_HTML)
    assert body is not None
    assert body.startswith("Information received since the Federal Open Market Committee")
    assert "Last Update" not in body
    assert "Voting for" in body


def test_extract_body_new_style_still_works():
    body = extract_body(NEW_STYLE_HTML)
    assert body is not None
    assert body.startswith("Recent indicators")
    assert "media inquiries" not in body
