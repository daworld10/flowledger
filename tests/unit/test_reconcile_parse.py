"""Unit tests for the settlement file parser (no database, no AWS). Synthetic ids only."""
import pytest
import reconcile as r

M = "11111111-1111-4111-8111-111111111111"
OTHER = "99999999-9999-4999-8999-999999999999"
P = "22222222-2222-4222-8222-222222222222"
RF = "33333333-3333-4333-8333-333333333333"
DAY = "2026-10-30"


def parse(*lines):
    return r.parse_lines("\n".join([r.HEADER, *lines]) + "\n", M, DAY)


def test_valid_capture():
    (rec,) = parse(f"S-1,{DAY},{M},{P},,CAPTURE,5000,USD")
    assert rec["parse_error"] is None
    assert (rec["line_type"], rec["amount_cents"], rec["payment_id"], rec["refund_id"], rec["line_number"]) == ("CAPTURE", 5000, P, None, 2)
    assert isinstance(rec["amount_cents"], int)


def test_valid_refund():
    (rec,) = parse(f"S-2,{DAY},{M},{P},{RF},REFUND,1000,USD")
    assert rec["parse_error"] is None
    assert (rec["line_type"], rec["refund_id"], rec["amount_cents"]) == ("REFUND", RF, 1000)


def test_header_must_match():
    with pytest.raises(ValueError):
        r.parse_lines("wrong,header\n", M, DAY)


@pytest.mark.parametrize("line,expected", [
    ("S-g,not-a-date,,,,XX,abc,usd", "isoformat"),
    ("a,b,c", "expected 8 fields"),
    (f",{DAY},{M},{P},,CAPTURE,5000,USD", "empty line_id"),
    (f"S-1,2026-10-31,{M},{P},,CAPTURE,5000,USD", "settlement_date differs"),
    (f"S-1,{DAY},{OTHER},{P},,CAPTURE,5000,USD", "merchant_id differs"),
    (f"S-1,{DAY},{M},{P},,SALE,5000,USD", "line_type must be"),
    (f"S-1,{DAY},{M},{P},{RF},CAPTURE,5000,USD", "must not carry a refund_id"),
    (f"S-1,{DAY},{M},{P},,REFUND,500,USD", "UUID"),
    (f"S-1,{DAY},{M},{P},,CAPTURE,0,USD", "must be positive"),
    (f"S-1,{DAY},{M},{P},,CAPTURE,-5,USD", "must be positive"),
    (f"S-1,{DAY},{M},{P},,CAPTURE,10.5,USD", "invalid literal"),
    (f"S-1,{DAY},{M},{P},,CAPTURE,5000,EUR", "currency must be USD"),
])
def test_invalid_lines_are_recorded_not_raised(line, expected):
    (rec,) = parse(line)
    assert expected in rec["parse_error"]
    assert rec["raw_line"] == line
    assert rec["line_type"] is None and rec["amount_cents"] is None


def test_blank_lines_skipped_and_line_numbers_are_physical():
    recs = parse(f"S-1,{DAY},{M},{P},,CAPTURE,100,USD", "", f"S-2,{DAY},{M},{P},,CAPTURE,200,USD")
    assert [x["line_number"] for x in recs] == [2, 4]


def test_duplicate_lines_are_kept_as_separate_records():
    line = f"S-1,{DAY},{M},{P},,CAPTURE,100,USD"
    assert len(parse(line, line)) == 2


def test_filename_pattern():
    assert r.FNAME.match(f"settlement_{M}_{DAY}.csv").groups() == (M, DAY)
    assert r.FNAME.match("settlement_notauuid_2026-10-30.csv") is None
    assert r.FNAME.match(f"settlement_{M}_{DAY}.csv.bak") is None
