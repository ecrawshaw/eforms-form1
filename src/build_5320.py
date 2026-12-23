"""Make a signed 5320.23 template in the app, instead of with the external generator.

ATF's blank Form 5320.23 (forms_blank/atf_5320_23.pdf, flattened: see CLAUDE.md) gets the answers typed at the same
places, in the same embedded NimbusSans font, as the generator's output, so read_template(), stamp_5320() and
template_problems() treat both alike. Checkboxes are drawn as vector X marks (not text, so the readers never see them).
The signature is a PNG the app captured; the date next to it is the build date (each filing re-stamps it).

Two files: the ATF copy (blank pages 1-2) and the CLEO copy (blank pages 5-6: ATF's CLEO-copy pages, which have no
SSN/UPIN, photo or serial boxes; so the SSN, UPIN and serial are not typed there).

The SSN is optional. When given it is printed on the ATF copy only; it is never saved anywhere else, logged or read
back (read_template drops it). Nothing here imports the generator or its code.
"""
import datetime as _dt
import re
from pathlib import Path

import atf

# Next to this file, not atf.ROOT: NFA Desk also runs this module for a project folder that has no builder of its own.
BLANK = Path(__file__).resolve().parent.parent / "forms_blank" / "atf_5320_23.pdf"
ATF_PAGES, CLEO_PAGES = (0, 1), (4, 5)
SIZE, LEAD = 9, 8.4           # font size and top-of-text -> baseline, as the generator writes
PLACEHOLDER_CALIBER, PLACEHOLDER_SERIAL = "00", "TEMPLATE"
STATE_CODES = {name.upper(): code for code, name in atf.US_STATES.items()}

YES_NO = ["Yes", "No"]
QUESTIONS = [  # item 6 rows: (key, short label, top, bottom of the row on page 2)
    ("6a", "Do you intend to make any firearm on this form for sale or other disposition to a prohibited person?", 49.3, 73.0),
    ("6b", "Do you intend to sell or otherwise dispose of any firearm on this form in furtherance of a felony, "
           "a Federal crime of terrorism, or a drug trafficking offense?", 73.0, 94.0),
    ("6c", "Are you under indictment or information in any court for a crime punishable by more than one year?", 94.0, 110.4),
    ("6d", "Have you ever been convicted in any court of a crime punishable by more than one year?", 110.4, 134.4),
    ("6e", "Are you a fugitive from justice?", 134.4, 151.4),
    ("6f", "Are you an unlawful user of, or addicted to, marijuana or any other controlled substance?", 151.4, 183.7),
    ("6g", "Have you ever been adjudicated as a mental defective or committed to a mental institution?", 183.7, 200.4),
    ("6h", "Have you been discharged from the Armed Forces under dishonorable conditions?", 200.4, 216.4),
    ("6i", "Are you subject to a court order restraining you from harassing, stalking, or threatening an intimate "
           "partner or child?", 216.4, 231.9),
    ("6j", "Have you ever been convicted in any court of a misdemeanor crime of domestic violence?", 231.9, 248.4),
    ("6k", "Have you ever renounced your United States citizenship?", 260.2, 275.1),
    ("6l", "Are you an alien illegally or unlawfully in the United States?", 275.1, 291.8),
    ("6m1", "Are you an alien who has been admitted to the United States under a nonimmigrant visa?", 291.8, 305.7),
    ("6m2", "If yes to 6.m.1, do you fall into any of the exceptions in the instructions?", 305.7, 326.0),
]
YES_COL, NO_COL = (537.5, 561.5), (561.5, 585.5)
PROHIBITORS = [k for k, *_ in QUESTIONS if k not in ("6m1", "6m2")]

ETHNICITIES = ["Hispanic or Latino", "Not Hispanic or Latino"]
RACES = ["American Indian or Alaska Native", "Asian", "Black or African American",
         "Native Hawaiian or Other Pacific Islander", "White"]
BOXES = {  # checkbox squares (page index within a copy, rect)
    "form1": (0, (38.9, 117.3, 49.9, 128.3)),
    "Hispanic or Latino": (0, (27.3, 335.4, 36.2, 343.9)),
    "Not Hispanic or Latino": (0, (27.3, 350.4, 36.2, 358.9)),
    "American Indian or Alaska Native": (0, (147.9, 335.8, 156.8, 344.3)),
    "Native Hawaiian or Other Pacific Islander": (0, (284.5, 334.7, 293.4, 343.2)),
    "Asian": (0, (148.5, 350.7, 157.4, 359.2)),
    "Black or African American": (0, (205.5, 350.7, 214.4, 359.2)),
    "White": (0, (336.5, 350.7, 345.4, 359.2)),
    "6m2_na": (1, (503.2, 311.5, 512.1, 320.0)),
    "upin_yes": (1, (343.2, 350.4, 350.2, 357.4)),
    "upin_no": (1, (373.3, 349.9, 380.3, 356.9)),
    "citizen_usa": (1, (44.5, 388.5, 53.4, 397.0)),
    "citizen_other": (1, (176.0, 388.5, 184.9, 397.0)),
}
SIGNATURE_RECT = (32, 452, 300, 472)   # between the certification text and the "Signature of Responsible Person" line


def _field(key, label, kind="text", required=True, **extra):
    return {"key": key, "label": label, "kind": kind, "required": required, **extra}


def fields():
    """The builder's questions, grouped, for the apps. kinds: text, date (MM/DD/YYYY), state (2-letter code or name),
    zip, choice (choices), multichoice (choices; one or more), yesno (choices Yes/No), secret (shown masked, never saved)."""
    q = [_field(k, f"6.{k[1:]}. {text}", "yesno", choices=YES_NO) for k, text, *_ in QUESTIONS]
    q[-1] = _field("6m2", "6.m.2. " + QUESTIONS[-1][1], "choice", choices=["Yes", "No", "N/A"])
    return [
        {"title": "Applicant (item 2)", "note": "The trust or legal entity exactly as on the Form 1.",
         "fields": [_field("applicant_name", "Trust or entity name"), _field("applicant_street", "Street address"),
                    _field("applicant_city", "City"), _field("applicant_state", "State", "state"),
                    _field("applicant_zip", "ZIP code", "zip")]},
        {"title": "Responsible person (item 3)", "note": "The person signing this questionnaire.",
         "fields": [_field("name", "Full legal name"), _field("street", "Home street address"), _field("city", "City"),
                    _field("state", "State", "state"), _field("zip", "ZIP code", "zip"),
                    _field("phone", "Telephone", required=False), _field("email", "Email", required=False),
                    _field("other_names", "Other names used (alias, maiden name)", required=False),
                    _field("ssn", "Social Security Number (optional; printed on the ATF copy only, never saved)",
                           "secret", required=False),
                    _field("dob", "Date of birth", "date"),
                    _field("ethnicity", "Ethnicity", "choice", choices=ETHNICITIES),
                    _field("race", "Race (one or more)", "multichoice", choices=RACES)]},
        {"title": "Firearm (item 4)", "note": f"The helper replaces caliber {PLACEHOLDER_CALIBER} and serial "
                                              f"{PLACEHOLDER_SERIAL} for each filing; keep them.",
         "fields": [_field("model", "Model (as you file it, e.g. N/A)")]},
        {"title": "Chief law enforcement officer (item 5)", "note": "The CLEO where this person lives.",
         "fields": [_field("cleo_agency", "Agency or department"), _field("cleo_official", "Official's name"),
                    _field("cleo_title", "Official's title"), _field("cleo_street", "Mailing street or P.O. box"),
                    _field("cleo_city", "City"), _field("cleo_state", "State", "state"), _field("cleo_zip", "ZIP code", "zip")]},
        {"title": "Questions (item 6)", "note": "Answer each truthfully. A Yes to 6.a-6.l needs a written explanation "
                                                "attached, which the builder can't add.", "fields": q},
        {"title": "Citizenship and birth (items 7-9)",
         "fields": [_field("alien_number", "7. Alien or admission number (aliens only)", required=False),
                    _field("upin", "8. Have you been issued a UPIN?", "yesno", choices=YES_NO),
                    _field("upin_number", "8. UPIN (if yes)", required=False),
                    _field("us_citizen", "9.a. United States of America", "yesno", choices=YES_NO),
                    _field("other_countries", "9.a. Other country or countries", required=False),
                    _field("birth_state", "9.b. State of birth (born in the US)", "state", required=False),
                    _field("birth_country", "9.c. Country of birth")]},
    ]


def _code(state):
    s = str(state or "").strip().upper()
    return s if s in atf.US_STATES else STATE_CODES.get(s, "")


def defaults(person=1):
    """Answers known from Settings, for person n (1 = you): never an SSN. No Settings saved yet = nothing to
    pre-fill (the builder is often the first thing a new person opens)."""
    t = (atf.load_trust() or {}) if (atf.DATA / "trust.yaml").exists() else {}
    people = t.get("responsible_persons") or [{}]
    p = people[person - 1] if 0 < person <= len(people) else {}
    trust, cleo = t.get("trust") or {}, t.get("cleo") or {}
    home, birth, ca = p.get("home_address") or {}, p.get("place_of_birth") or {}, cleo.get("address") or {}
    name = " ".join(x for x in (p.get("first_name"), p.get("middle_name"), p.get("last_name"), p.get("suffix")) if x)
    country = str(birth.get("country") or "").upper()
    us_born = country in ("", atf.US_COUNTRY, "UNITED STATES", "USA")
    race = [r for r in RACES if any(r.split(" or ")[0].lower() in x.lower() for x in atf.races(p))]
    eth = "Hispanic or Latino" if "Hispanic or Latino" in atf.races(p) else ""
    taddr = trust.get("address") or {}
    out = {"applicant_name": trust.get("name", ""), "applicant_street": taddr.get("street", ""),
           "applicant_city": taddr.get("city", ""), "applicant_state": _code(taddr.get("state")),
           "applicant_zip": taddr.get("zip", ""),
           "name": name, "street": home.get("street", ""), "city": home.get("city", ""), "state": _code(home.get("state")),
           "zip": home.get("zip", ""), "phone": p.get("phone", ""), "email": p.get("email", ""), "dob": p.get("dob", ""),
           "ethnicity": eth, "race": race,
           "model": (t.get("firearm") or {}).get("model") or "N/A",
           "cleo_agency": cleo.get("department", ""), "cleo_official": cleo.get("official", ""),
           "cleo_title": cleo.get("title", ""), "cleo_street": ca.get("street", ""), "cleo_city": ca.get("city", ""),
           "cleo_state": _code(ca.get("state")), "cleo_zip": ca.get("zip", ""),
           "birth_state": (atf.US_STATES.get(_code(birth.get("state")), "") if us_born else ""),
           "birth_country": atf.US_COUNTRY if us_born else country}
    if person > 1:  # another person: their own CLEO is where THEY live, so don't offer yours
        out.update({k: "" for k in out if k.startswith("cleo_")})
    return {k: v for k, v in out.items() if v}


def _s(answers, key):
    return str(answers.get(key) or "").strip()


def problems(answers):
    """Plain-language problems with the answers, in form order; empty when the template can be built."""
    out = []
    for group in fields():
        for f in group["fields"]:
            v = answers.get(f["key"])
            if f["required"] and (not v if f["kind"] == "multichoice" else not str(v or "").strip()):
                out.append(f"{group['title'].split(' (')[0]}: {f['label'].split(' (')[0]} is missing")
    for key, label in (("applicant_state", "Applicant state"), ("state", "Home state"), ("cleo_state", "CLEO state")):
        if _s(answers, key) and not _code(answers[key]):
            out.append(f"{label} '{_s(answers, key)}' isn't a US state")
    for key, label in (("applicant_zip", "Applicant ZIP"), ("zip", "Home ZIP"), ("cleo_zip", "CLEO ZIP")):
        if _s(answers, key) and not re.fullmatch(r"\d{5}(-\d{4})?", _s(answers, key)):
            out.append(f"{label} should be 5 digits (or ZIP+4)")
    dob = _s(answers, "dob")
    if dob:
        try:
            born = _dt.datetime.strptime(dob, "%m/%d/%Y").date()
            if born >= _dt.date.today():
                out.append("Date of birth is in the future")
        except ValueError:
            out.append("Date of birth should be MM/DD/YYYY")
    ssn = _s(answers, "ssn")
    if ssn and not re.fullmatch(r"\d{3}-?\d{2}-?\d{4}", ssn):
        out.append("SSN should be 9 digits (or leave it blank)")
    if _s(answers, "email") and "@" not in _s(answers, "email"):
        out.append("Email doesn't look like an email address")
    bad = [k for k in PROHIBITORS if _s(answers, k) == "Yes"]
    if bad:
        out.append(f"You answered Yes to {', '.join('6.' + k[1:] for k in bad)}: ATF needs a written explanation "
                   "attached, which the builder can't add. Make this questionnaire by hand.")
    if _s(answers, "6m1") == "No" and _s(answers, "6m2") not in ("", "N/A"):
        out.append("6.m.2 should be N/A when 6.m.1 is No")
    if _s(answers, "6m1") == "Yes" and _s(answers, "6m2") == "N/A":
        out.append("6.m.2 needs Yes or No when 6.m.1 is Yes")
    if _s(answers, "upin") == "Yes" and not _s(answers, "upin_number"):
        out.append("8: enter your UPIN, or answer No")
    if _s(answers, "us_citizen") == "No" and not _s(answers, "other_countries"):
        out.append("9.a: list your country or countries of citizenship")
    country = _s(answers, "birth_country").upper()
    if country in (atf.US_COUNTRY, "UNITED STATES", "USA") and not _s(answers, "birth_state"):
        out.append("9.b: state of birth is missing")
    if _s(answers, "birth_state") and not _code(answers["birth_state"]):
        out.append(f"9.b: '{_s(answers, 'birth_state')}' isn't a US state")
    return out


def _type(page, x, top, text, width):
    """Type one value (upper case) at the generator's place; shrink to fit the box width."""
    import pymupdf
    text = str(text).strip().upper()
    if not text:
        return
    size = SIZE
    while size > 5 and pymupdf.get_text_length(text, fontname="helv", fontsize=size) > width:
        size -= 0.5
    page.insert_text((x, top + LEAD * size / SIZE), text, fontname="nimbus", fontsize=size)


def _tick(page, rect):
    import pymupdf
    r = pymupdf.Rect(rect) + (1.8, 1.8, -1.8, -1.8)
    page.draw_line(r.tl, r.br, width=1.2)
    page.draw_line(r.tr, r.bl, width=1.2)


def _ink(png):
    """The signature with its white background see-through, so it never hides the form's printing."""
    import pymupdf
    pix = pymupdf.Pixmap(png)
    if pix.alpha:
        return pix
    pix = pymupdf.Pixmap(pymupdf.csRGB, pix) if pix.n < 3 else pix
    out = pymupdf.Pixmap(pix, 1)
    out.set_alpha(None, opaque=(255, 255, 255))
    return out


def _fill(doc, pages, a, signature, today, cleo):
    """Type every answer onto one copy (pages = its two page indexes in doc)."""
    import pymupdf
    p1, p2 = doc[pages[0]], doc[pages[1]]
    font = pymupdf.Font("helv").buffer  # mupdf's built-in NimbusSans, as the generator embeds
    for pg in (p1, p2):
        pg.insert_font(fontname="nimbus", fontbuffer=font)
    city_line = lambda pre: f"{_s(a, pre + 'city')} {_code(a.get(pre + 'state'))} {_s(a, pre + 'zip')}"  # noqa: E731
    _tick(p1, BOXES["form1"][1])
    for n, line in enumerate((_s(a, "applicant_name"), _s(a, "applicant_street"), city_line("applicant_"))):  # 2
        _type(p1, 31, 150 + 9 * n, line, 550)
    for n, line in enumerate((_s(a, "name"), _s(a, "street"), city_line(""))):  # 3a
        _type(p1, 29, 204 + 9 * n, line, 280)
    _type(p1, 320, 204, _s(a, "phone"), 260)          # 3b
    _type(p1, 320, 239, _s(a, "email"), 260)          # 3c
    _type(p1, 320, 274, _s(a, "other_names"), 260)    # 3d
    if not cleo:
        _type(p1, 29, 307, _s(a, "ssn"), 280)         # 3f (ATF copy only)
    _type(p1, 317, 305, _s(a, "dob"), 120)            # 3g
    if a.get("ethnicity") in BOXES:                   # 3h
        _tick(p1, BOXES[a["ethnicity"]][1])
    for race in a.get("race") or []:                  # 3i
        if race in BOXES:
            _tick(p1, BOXES[race][1])
    _type(p1, 29, 380, "SILENCER", 400)               # 4a
    for n, line in enumerate((_s(a, "applicant_name"), _s(a, "applicant_street"), city_line("applicant_"))):  # 4b: the maker
        _type(p1, 29, 413 + 9 * n, line, 400)
    _type(p1, 31, 459, _s(a, "model") or "N/A", 100)  # 4c
    _type(p1, 138, 458, PLACEHOLDER_CALIBER, 100)     # 4d
    if not cleo:
        _type(p1, 248, 458, PLACEHOLDER_SERIAL, 300)  # 4e (ATF copy only)
    _type(p1, 28, 565, _s(a, "cleo_agency"), 270)     # 5
    _type(p1, 307, 565, f"{_s(a, 'cleo_official')}, {_s(a, 'cleo_title')}", 275)
    _type(p1, 28, 598, _s(a, "cleo_street"), 400)
    _type(p1, 28, 607, city_line("cleo_"), 400)
    for key, _, top, bottom in QUESTIONS:             # 6
        v = _s(a, key)
        col = YES_COL if v == "Yes" else NO_COL if v == "No" else None
        if col:
            mid, x = (top + bottom) / 2, (col[0] + col[1]) / 2
            _tick(p2, (x - 4.5, mid - 4.5, x + 4.5, mid + 4.5))
        elif key == "6m2" and v == "N/A":
            _tick(p2, BOXES["6m2_na"][1])
    _type(p2, 390, 329, _s(a, "alien_number"), 190)   # 7
    _tick(p2, BOXES["upin_yes" if _s(a, "upin") == "Yes" else "upin_no"][1])  # 8
    if not cleo:
        _type(p2, 462, 348, _s(a, "upin_number"), 120)
    if _s(a, "us_citizen") == "Yes":                  # 9a
        _tick(p2, BOXES["citizen_usa"][1])
    if _s(a, "other_countries"):
        _tick(p2, BOXES["citizen_other"][1])
        _type(p2, 318, 387, _s(a, "other_countries"), 215)
    birth_state = atf.US_STATES.get(_code(a.get("birth_state")), "")
    _type(p2, 95, 409, birth_state, 200)              # 9b (full name, as read_template expects)
    _type(p2, 390, 407, _s(a, "birth_country"), 190)  # 9c
    p2.insert_image(pymupdf.Rect(SIGNATURE_RECT), pixmap=_ink(signature), keep_proportion=True)
    _type(p2, 368, 459, today, 120)                   # signature date


def build(answers, signature_png, out_dir, today=None):
    """Write the ATF copy and the CLEO copy of a signed 5320.23 template. Returns (atf_path, cleo_path).
    signature_png: PNG bytes or a path. Raises ValueError with the problems when the answers aren't complete."""
    import pymupdf
    probs = problems(answers)
    if probs:
        raise ValueError("; ".join(probs))
    sig = Path(signature_png).read_bytes() if isinstance(signature_png, (str, Path)) else bytes(signature_png or b"")
    if not sig.startswith(b"\x89PNG"):
        raise ValueError("Sign in the signature box first")
    today = today or _dt.date.today().strftime("%m/%d/%Y")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = "5320.23_" + re.sub(r"[^A-Z0-9]+", "_", _s(answers, "name").upper()).strip("_")
    paths = []
    for pages, cleo, suffix in ((ATF_PAGES, False, ".pdf"), (CLEO_PAGES, True, ".cleo.pdf")):
        doc = pymupdf.open(BLANK)
        _fill(doc, pages, answers, sig, today, cleo)
        doc.select(list(pages))
        dest = out_dir / (stem + suffix)
        doc.save(dest, garbage=4, deflate=True)
        paths.append(dest)
    return tuple(paths)


def preview(pdf, out_dir, dpi=80):
    """PNG images of a built copy's two pages, for the app to show before it is kept."""
    import pymupdf
    out = []
    for n, page in enumerate(pymupdf.open(pdf)):
        dest = Path(out_dir) / f"{Path(pdf).stem}.page{n + 1}.png"
        page.get_pixmap(dpi=dpi).save(dest)
        out.append(dest)
    return out
