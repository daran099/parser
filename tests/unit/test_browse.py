from decimal import Decimal, InvalidOperation

import pytest

from app.common.browse import (
    CaptchaError,
    DataLayerNotFoundError,
    _extract_datalayer_script_html,
    _raise_if_captcha,
    get_price,
)

EXPECTED_PRICE = Decimal("5.48")


class TestExtractDatalayer:
    def test_finds_script(self, page_with_datalayer):
        script_html = _extract_datalayer_script_html(page_with_datalayer)
        assert script_html.startswith("<script")
        assert "dataLayer=" in script_html

    def test_raises_when_missing(self, page_without_datalayer):
        with pytest.raises(DataLayerNotFoundError):
            _extract_datalayer_script_html(page_without_datalayer)

    def test_picks_right_script_among_many(self):
        html = (
            "<html><script>var a = 1;</script>"
            '<script>dataLayer=[{"price": "1.00"}]</script>'
            "<script>var b = 2;</script></html>"
        )
        assert "dataLayer=" in _extract_datalayer_script_html(html)

    def test_captcha_page_has_no_datalayer(self, page_with_captcha):
        # именно поэтому капчу нужно проверять ДО поиска dataLayer
        with pytest.raises(DataLayerNotFoundError):
            _extract_datalayer_script_html(page_with_captcha)


class TestGetPrice:
    def test_price_from_real_page(self, page_with_datalayer):
        script_html = _extract_datalayer_script_html(page_with_datalayer)
        assert get_price(script_html) == EXPECTED_PRICE

    @pytest.mark.parametrize(
        "raw, expected",
        [('"5.48"', Decimal("5.48")), ("5.48", Decimal("5.48")), ("10", Decimal(10))],
    )
    def test_price_formats(self, raw, expected):
        html = f'<script>dataLayer=[{{"price": {raw}}}]</script>'
        assert get_price(html) == expected

    def test_missing_price_key(self):
        with pytest.raises(KeyError):
            get_price('<script>dataLayer=[{"id": 1}]</script>')

    def test_broken_json(self):
        with pytest.raises(ValueError):
            get_price("<script>dataLayer=[{oops</script>")

    def test_price_is_not_a_number(self):
        with pytest.raises(InvalidOperation):
            get_price('<script>dataLayer=[{"price": "abc"}]</script>')


class TestCaptcha:
    def test_real_captcha_page(self, page_with_captcha):
        with pytest.raises(CaptchaError):
            _raise_if_captcha(page_with_captcha)

    @pytest.mark.parametrize("marker", ["captcha-delivery.com", "allegrocaptcha.com"])
    def test_both_markers(self, marker):
        with pytest.raises(CaptchaError):
            _raise_if_captcha(f'<iframe src="https://{marker}/x"></iframe>')

    def test_normal_page_passes(self, page_with_datalayer):
        _raise_if_captcha(page_with_datalayer)  # не должно бросать исключение
