"""The in-app 5320.23 builder (src/build_5320.py): fake answers only, run through the same reader and stamper as a
generator template. The SSN used here is the obviously fake 000-00-0000."""
import shutil

import pymupdf
import pytest

from conftest import add_other_rp, atf

import build_5320 as b

FAKE_SSN = "000-00-0000"


def answers(**over):
    a = {"applicant_name": "DOE FAMILY TRUST", "applicant_street": "100 OAK ST", "applicant_city": "SPRINGFIELD",
         "applicant_state": "OH", "applicant_zip": "45501",
         "name": "JOHN Q DOE", "street": "100 OAK ST", "city": "SPRINGFIELD", "state": "Ohio", "zip": "45501",
         "phone": "(555) 555-0100", "email": "john.doe@example.com", "dob": "01/02/1980",
         "ethnicity": "Not Hispanic or Latino", "race": ["Asian", "White"], "model": "N/A",
         "cleo_agency": "SPRINGFIELD POLICE DEPARTMENT", "cleo_official": "PAT EXAMPLE", "cleo_title": "CHIEF OF POLICE",
         "cleo_street": "200 MAIN ST", "cleo_city": "SPRINGFIELD", "cleo_state": "OH", "cleo_zip": "45502",
         **{k: "No" for k, *_ in b.QUESTIONS}, "6m2": "N/A",
         "upin": "No", "us_citizen": "Yes", "birth_state": "Ohio", "birth_country": "UNITED STATES OF AMERICA"}
    a.update(over)
    return a


def signature():
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 40), 0)
    pix.clear_with(255)
    for x in range(10, 190):
        pix.set_pixel(x, 20 + (x // 10) % 5, (0, 0, 0))
    return pix.tobytes("png")


def built(tmp_path, **over):
    return b.build(answers(**over), signature(), tmp_path, today="01/01/2026")


def text(path, page=0):
    return pymupdf.open(path)[page].get_text()


def test_round_trip_through_the_reader(tmp_path):
    atf_copy, cleo_copy = built(tmp_path)
    assert atf.copy_kind(atf_copy) == "ATF" and atf.copy_kind(cleo_copy) == "CLEO"
    got = atf.read_template(atf_copy)
    assert got["trust.name"] == "DOE FAMILY TRUST" and got["responsible_persons.0.dob"] == "01/02/1980"
    assert got["firearm.model"] == "N/A" and got["cleo.department"] == "SPRINGFIELD POLICE DEPARTMENT"
    assert (got["cleo.official"], got["cleo.title"]) == ("PAT EXAMPLE", "CHIEF OF POLICE")
    assert got["cleo.address.street"] == "200 MAIN ST" and got["cleo.address.zip"] == "45502"
    assert got["responsible_persons.0.place_of_birth.state"] == "Ohio"
    assert got["responsible_persons.0.home_address.state"] == "Ohio"
    person = atf.read_person(atf_copy)
    assert (person["first_name"], person["last_name"], person["email"]) == ("JOHN", "DOE", "JOHN.DOE@EXAMPLE.COM")


def test_ssn_only_on_the_atf_copy_and_never_read_back(tmp_path):
    atf_copy, cleo_copy = built(tmp_path, ssn=FAKE_SSN, upin="Yes", upin_number="ABC123")
    assert FAKE_SSN in text(atf_copy) and "ABC123" in text(atf_copy, 1)
    assert FAKE_SSN not in text(cleo_copy) and "ABC123" not in text(cleo_copy, 1)
    assert FAKE_SSN not in str(atf.read_template(atf_copy)) and FAKE_SSN not in str(atf.read_person(atf_copy))
    none, _ = b.build(answers(), signature(), tmp_path / "none")
    assert "000-00" not in text(none)


def test_placeholders_and_serial_only_on_the_atf_copy(tmp_path):
    atf_copy, cleo_copy = built(tmp_path)
    assert "TEMPLATE" in text(atf_copy) and "TEMPLATE" not in text(cleo_copy)
    assert "SILENCER" in text(cleo_copy) and "01/01/2026" in text(cleo_copy, 1)


def test_built_template_stamps_like_a_generator_one(configured, tmp_path):
    atf_copy, cleo_copy = built(tmp_path)
    shutil.copy(atf_copy, atf.FORMS / "5320.23.pdf")
    shutil.copy(cleo_copy, atf.cleo_template())
    assert atf.template_problems() == [] and atf.template_problems(cleo=True) == []
    row = {"serial_number": "S100", "caliber": "9", "model": "EX1 9MM"}
    dest, missing = atf.stamp_5320(row, "02/03/2026", out_dir=tmp_path / "out")
    assert missing == [] and atf._check_5320(dest, row, "02/03/2026") == []
    assert "TEMPLATE" not in text(dest) and "EX1 9MM" in text(dest)
    nfa = {"serial_number": "R1", "caliber": "5.56", "type": "SHORT BARRELED RIFLE", "model": "AR15",
           "mfr_name": "ACME ARMS", "mfr_address": "1 FACTORY RD, TOWN, OH"}
    dest, missing = atf.stamp_5320(nfa, "02/03/2026", out_dir=tmp_path / "nfa")
    assert missing == [] and "ACME ARMS" in text(dest) and "SHORT BARRELED RIFLE" in text(dest)


def test_another_persons_template_stamps(configured, tmp_path):
    other = add_other_rp()
    atf_copy, _ = b.build(answers(name="JANE ROE"), signature(), tmp_path)
    shutil.copy(atf_copy, atf.FORMS / other["template"])
    assert atf.template_problems(person=other) == []


def test_checkboxes_are_drawn_not_typed(tmp_path):
    atf_copy, _ = built(tmp_path)
    doc = pymupdf.open(atf_copy)
    marks = [d for d in doc[1].get_drawings() if round(d.get("width") or 0, 2) == 1.2]
    assert len(marks) >= 2 * (len(b.QUESTIONS) + 2)  # every question, 8 and 9a: two strokes each
    assert all(" X " not in t for t in (doc[0].get_text(), doc[1].get_text()))


@pytest.mark.parametrize("over, expect", [
    ({"name": ""}, "Full legal name is missing"),
    ({"race": []}, "Race is missing"),
    ({"zip": "4550"}, "Home ZIP should be 5 digits"),
    ({"state": "XX"}, "Home state 'XX' isn't a US state"),
    ({"dob": "1980-01-02"}, "Date of birth should be MM/DD/YYYY"),
    ({"6d": "Yes"}, "You answered Yes to 6.d"),
    ({"6m2": "No"}, "6.m.2 should be N/A when 6.m.1 is No"),
    ({"6m1": "Yes", "6m2": "N/A"}, "6.m.2 needs Yes or No"),
    ({"upin": "Yes"}, "8: enter your UPIN"),
    ({"us_citizen": "No"}, "9.a: list your country"),
    ({"birth_state": ""}, "9.b: state of birth is missing"),
    ({"ssn": "12345"}, "SSN should be 9 digits"),
])
def test_problems(over, expect):
    assert any(expect in p for p in b.problems(answers(**over))), b.problems(answers(**over))


def test_complete_answers_have_no_problems_and_incomplete_ones_do_not_build(tmp_path):
    assert b.problems(answers()) == []
    with pytest.raises(ValueError, match="Full legal name"):
        b.build(answers(name=""), signature(), tmp_path)
    with pytest.raises(ValueError, match="Sign"):
        b.build(answers(), b"", tmp_path)


def test_defaults_from_settings(configured):
    d = b.defaults()
    assert d["applicant_name"] == "DOE FAMILY TRUST" and d["dob"] == "01/02/1980" and d["race"] == ["Asian"]
    assert d["cleo_agency"] == "SPRINGFIELD POLICE DEPARTMENT" and d["cleo_state"] == "OH"
    assert d["birth_state"] == "Ohio" and d["birth_country"] == "UNITED STATES OF AMERICA" and "ssn" not in d
    add_other_rp()
    jane = b.defaults(2)
    assert jane["name"] == "Jane Roe" and jane["state"] == "OH" and not any(k.startswith("cleo_") for k in jane)


def test_defaults_without_settings(sandbox):
    # A new person may open the builder before saving Settings: no data/trust.yaml yet (was FileNotFoundError).
    assert not (atf.DATA / "trust.yaml").exists()
    empty = {"model": "N/A", "birth_country": atf.US_COUNTRY}  # the form's own defaults, nothing personal
    assert b.defaults() == empty and b.defaults(2) == empty
    (atf.DATA / "trust.yaml").write_text("")  # an empty file is no settings too
    assert b.defaults() == empty


def test_fields_cover_every_question():
    keys = [f["key"] for g in b.fields() for f in g["fields"]]
    assert all(k in keys for k, *_ in b.QUESTIONS) and len(keys) == len(set(keys))
    assert next(f for g in b.fields() for f in g["fields"] if f["key"] == "ssn")["kind"] == "secret"
