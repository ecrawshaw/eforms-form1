"""Upload retries and useful diagnostics without contacting eForms."""
import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from conftest import atf


class UploadPage:
    def __init__(self):
        self.uploads, self.waits = [], []

    def locator(self, selector):
        loc = SimpleNamespace(
            set_input_files=lambda payload: self.uploads.append(payload),
            wait_for=lambda **kw: self.waits.append(selector))
        loc.first = loc
        return loc


def test_upload_stamp_shared_across_nested_steps_and_fresh_per_attempt(tmp_path, monkeypatch):
    ticks = iter([datetime(2026, 11, 29, 18, 30, 0, 1), datetime(2026, 11, 29, 18, 30, 0, 2)])
    monkeypatch.setattr(atf, "datetime", SimpleNamespace(now=lambda: next(ticks)))
    pdf, eft = tmp_path / "5320.23_EX3.pdf", tmp_path / "prints.eft"
    pdf.write_bytes(b"pdf contents")
    eft.write_bytes(b"eft contents")
    steps = [{"action": "upload", "selector": "#formFile", "value": str(pdf)},
             {"action": "repeat", "over": "docs", "steps": [
                 {"action": "upload", "selector": "#file-upload", "value": "{doc_path}"}]}]
    page = UploadPage()
    for _ in range(2):
        atf._run_steps(page, steps, {"docs": [{"doc_path": str(eft)}]}, False, [])
    assert [p["name"] for p in page.uploads] == [
        "5320.23_EX3_20261129-183000-000001.pdf", "prints_20261129-183000-000001.eft",
        "5320.23_EX3_20261129-183000-000002.pdf", "prints_20261129-183000-000002.eft"]
    assert page.uploads[0]["mimeType"] == "application/pdf"
    assert page.uploads[0]["buffer"] == b"pdf contents"
    assert page.uploads[1]["buffer"] == b"eft contents"
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == [pdf.name, eft.name]


def document_steps():
    steps = atf.load_mapping()["portal"]["steps"]
    supporting = next(s for s in steps if s.get("over") == "docs")
    trust_upload = next(s for s in steps if s.get("value") == "{trust_doc_path}")
    trust_wait = next(s for s in steps[steps.index(trust_upload) + 1:] if s["action"] == "wait_for")
    return [dict(supporting, steps=[s for s in supporting["steps"] if s["action"] in ("upload", "wait_for")]),
            trust_upload, trust_wait]


def test_document_waits_use_uploaded_names(tmp_path):
    doc, trust = tmp_path / 'photo "one".jpg', tmp_path / "trust.pdf"
    for path in (doc, trust):
        path.write_bytes(b"content")
    page = UploadPage()
    atf._run_steps(page, document_steps(), {"docs": [{"doc_path": str(doc)}], "trust_doc_path": str(trust)}, False, [])
    assert page.waits == [f'td:has-text({json.dumps(p["name"])})' for p in page.uploads]


def test_dry_uploads_keep_original_paths_without_reading_files(tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(atf, "emit", lambda kind, text, **kw: said.append(text))
    path = tmp_path / "missing.pdf"
    ctx = {"docs": [{"doc_path": str(path)}], "trust_doc_path": str(path)}
    atf._run_steps(None, document_steps(), ctx, True, [])
    assert f"upload #file-upload {path}" in said
    assert any('td:has-text("missing.pdf")' in line for line in said)
    assert "_upload_stamp" not in ctx


@pytest.mark.parametrize("reached_certify", [True, False])
def test_certify_failure_emits_page_message(reached_certify, monkeypatch):
    said, clicked = [], []
    monkeypatch.setattr(atf, "emit", lambda kind, text, **kw: said.append((kind, text)))
    monkeypatch.setattr(atf, "_tick", lambda *args: None)

    def fail(**kw):
        raise TimeoutError()

    def locator(selector):
        return SimpleNamespace(click=lambda: clicked.append(selector),
                               wait_for=(lambda **kw: None) if reached_certify else fail,
                               evaluate_all=lambda js: ["Attachment filename has already been used."])

    page = SimpleNamespace(locator=locator, get_by_text=lambda text: SimpleNamespace(first=SimpleNamespace(wait_for=fail)))
    atf._submit(page, {}, [], [{"status": ""}], 0)
    assert ("error", "eForms says: Attachment filename has already been used.") in said
    assert clicked == ["#nextBtn"]


@pytest.mark.parametrize("messages", [True, False])
def test_visible_messages_exclude_form_values_and_hidden_text(messages, monkeypatch):
    from playwright.sync_api import sync_playwright
    said = []
    monkeypatch.setattr(atf, "emit", lambda kind, text, **kw: said.append(text))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content('''<main><div class="error" STYLE="display:none">HIDDEN SECRET</div>
                <div CLASS="ERROR" ROLE="alert">Attachment rejected.
                <input value="PRIVATE INPUT"><textarea>PRIVATE TEXTAREA</textarea>
                <select><option selected>PRIVATE SELECT</option></select>
                <div contenteditable="true">PRIVATE EDITOR</div></div></main>'''
                if messages else '<main>Validation failed. ' + 'x' * 2000 +
                '<input value="PRIVATE INPUT"><textarea>PRIVATE TEXTAREA</textarea></main>')
            atf._emit_validation_errors(page)
        finally:
            browser.close()
    assert len(said) == 1
    assert said[0].startswith("eForms says: Attachment rejected." if messages else "eForms says: Validation failed.")
    assert "PRIVATE" not in said[0] and "HIDDEN SECRET" not in said[0]
    assert len(said[0]) <= len("eForms says: ") + 1500
