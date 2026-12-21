"""The SIE bill reader (galai.bill_reader) on recorded Superlinked SIE responses: no key, no network.

The inputs are MSEDCL's public sample bills and inputs made only from their pages
(galai.bill_reader_demo.INPUTS). A bill read by SIE is accepted only when bill.reconcile rebuilds
every printed line to the paisa; the deliberate bad input (pages of two bills) must be flagged
with the lines that disagree.
"""

import json
import shutil
from pathlib import Path

import pytest

from galai import bill_reader as br
from galai import bill_reader_demo as demo

ROOT = Path(__file__).resolve().parents[2]
SIE_INPUTS = [i for i in demo.INPUTS if i["kind"] in ("sie", "bad", "photo")]


@pytest.fixture(scope="module")
def replay():
    return br.Replay(demo.FIXTURE)


@pytest.mark.parametrize("inp", SIE_INPUTS, ids=lambda i: i["id"])
def test_sie_input_verdict(inp, replay):
    out = demo.read_input(inp, replay)
    assert out["read"]["reader"] == "sie"
    assert out["verdict"]["status"] == inp["expect"], out["verdict"]
    # every call carries its model, latency and credits as recorded
    for c in out["read"]["calls"]:
        assert c["model"] in (br.OCR_MODEL, br.EXTRACT_MODEL)
        assert c["latency_ms"] > 0 and c["credits"] > 0 and c["replayed"]
    if inp["expect"] == "accepted":
        r = out["reconcile"]
        assert r["ok"] and all(abs(x["diff"]) <= 0.01 for x in r["lines"].values())
        assert out["record"]["read"]["verified"] is True


def test_sie_dec_2025_reads_the_same_bill_as_the_text_layer(replay):
    """The SIE path and the pdftotext path give the same figures on the Dec 2025 sample."""
    from galai.bill import read_bill
    text = read_bill((demo.BILLS / "msedcl_ht-ia_2025-12.txt").read_text())
    sie = demo.read_input(next(i for i in demo.INPUTS if i["id"] == "sie-2025-12"), replay)["record"]
    for k in ("month", "tariff_id", "kwh", "kvah", "billing_demand_kva", "contract_demand_kva", "zone_units"):
        assert sie[k] == text[k], k
    assert sie["charges"]["total"] == text["charges"]["total"] == 354798.96


def test_bad_input_names_the_lines_and_fields(replay):
    out = demo.read_input(next(i for i in demo.INPUTS if i["kind"] == "bad"), replay)
    v = out["verdict"]
    assert not v["accepted"] and v["reason"] == "line differs"
    energy = next(x for x in v["lines"] if x["line"] == "energy")
    assert energy["printed"] == 40717.88 and energy["model"] == 183330.28   # solar page 3 vs Dec units
    assert "charges.energy" in v["fields"] and "kvah" in v["fields"]


def test_simulated_photo_second_look_and_owner_completion(replay):
    """The simulated phone photo (make_photos.py): the OCR left the ToD pie chart as a picture, so the
    first pass is flagged for the zone units; the second look reads them and the bill is accepted. The
    owner's completion path (typing the four printed figures) reaches the same verdict."""
    inp = next(i for i in demo.INPUTS if i["kind"] == "photo")
    out = demo.read_input(inp, replay)
    first = out["read"]["first_pass"]
    assert first["reason"] == "unread" and first["fields"] == [f"zone_units.{z}" for z in "ABCD"]
    assert out["record"]["second_look"]["values"] == {"A": 3874.0, "B": 2634.0, "C": 7825.0, "D": 6788.0}
    assert [c["kind"] for c in out["read"]["calls"]] == ["ocr", "ocr", "ocr", "extract", "look"]
    assert out["verdict"]["accepted"] and out["reconcile"]["ok"]
    c = out["completion"]
    assert c["before"]["reason"] == "unread" and c["after"]["accepted"]


def test_completion_with_a_wrong_typed_figure_is_still_flagged(replay):
    inp = next(i for i in demo.INPUTS if i["kind"] == "photo")
    files = [p.read_bytes() for p in demo.photos(inp)]
    first = br.read(files, replay, second_look=False)
    wrong = br.complete(first["record"], {"zone_units": {"A": 3874, "B": 2634, "C": 7852, "D": 6788}})
    assert not wrong["verdict"]["accepted"] and "zone_units" in wrong["verdict"]["fields"]


def test_thousands_comma_read_as_point_is_repaired_only_when_zones_then_add_up():
    warn = []
    z = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 4.692}
    br._fix_thousands(z, 4691.0, warn)
    assert z["D"] == 4692.0 and "thousands comma" in warn[0]
    z2, warn2 = {"A": 0.0, "B": 50.5, "C": 0.0, "D": 4.692}, []
    br._fix_thousands(z2, 4691.0, warn2)                     # no single repair makes it add up: left as read
    assert z2["D"] == 4.692 and not warn2


def test_unread_fields_are_flagged_not_guessed():
    f = {"discom": "MAHARASHTRA STATE ELECTRICITY DISTRIBUTION CO. LTD.", "bill_month": "DEC-2025",
         "tariff": "155 HT-I A", "total_consumption": {"kwh": 20128, "kvah": None}}
    b = br.fields_to_bill(f)
    v = br.verdict(b, br._reconcile(b))
    assert v["status"] == "flagged" and v["reason"] == "unread"
    assert "kvah" in v["fields"] and "charges.total" in v["fields"]


def test_unknown_discom_or_month_is_refused():
    with pytest.raises(ValueError):
        br.fields_to_bill({"discom": "SOME OTHER CO", "bill_month": "DEC-2025"})
    with pytest.raises(ValueError):
        br.fields_to_bill({"discom": "MAHARASHTRA STATE ELECTRICITY DISTRIBUTION", "bill_month": None})


def test_ocr_markdown_to_plain_lines():
    md = "<table><tr><td>Total Consumption</td><td>20128.000</td></tr></table>\n<!-- Image: bars A, B 67, 123 -->"
    assert br.plain(md).splitlines() == ["Total Consumption | 20128.000", "Image: bars A, B 67, 123"]


def test_sniff():
    assert br.sniff(b"%PDF-1.4") == "pdf" and br.sniff(b"\xff\xd8\xff\xe0") == "jpeg"
    with pytest.raises(ValueError):
        br.sniff(b"hello")


def test_replay_without_a_recording_says_so(replay):
    with pytest.raises(KeyError, match="no recorded SIE"):
        replay.ocr(b"", "jpeg", "0" * 64)


def test_photo_without_sie_is_refused_cleanly():
    with pytest.raises(br.sie.SieUnavailable):
        br.read([b"\xff\xd8\xff\xe0 not really a photo"], None)


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="needs poppler-utils")
def test_data_file_is_what_the_fixture_gives():
    """data/bill_reader.json is written by `galai bill-reader` from the fixture: nothing typed in."""
    fresh = demo.run(br.Replay(demo.FIXTURE))
    on_disk = json.loads((ROOT / "data" / "bill_reader.json").read_text())
    assert json.loads(json.dumps(fresh, sort_keys=True)) == on_disk
    assert on_disk == json.loads((ROOT / "web" / "public" / "demo" / "bill_reader.json").read_text())
    s = on_disk["summary"]
    assert s["all"]["as_expected"] == s["all"]["read"]
    assert s["text_layer"]["read"] == s["text_layer"]["accepted"] == 3
