from app.news.processor import NewsProcessor


def test_clean_body_strips_official_html_markup():
    result = NewsProcessor.clean_body(
        "Company: Example<br />Content: announcement "
        "<img src='/images/pdf.gif'><a href='/file.pdf'>Release PDF</a>"
    )
    assert result == "Company: Example\n\nContent: announcement\n\nRelease PDF"


def test_clean_body_restores_egx_disclosure_field_boundaries():
    result = NewsProcessor.clean_body(
        "Company: Example Symbols: COMI.CA Reuters: COMI Content: Board meeting"
    )
    assert result == (
        "Company: Example\n\nSymbols: COMI.CA\n\n"
        "Reuters: COMI\n\nContent: Board meeting"
    )
