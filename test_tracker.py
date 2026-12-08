import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import main
import resume


class TrackerTests(unittest.TestCase):
    def test_resume_profile_and_rank(self):
        text = resume.read_resume("resume.txt", b"Data Analyst. Built dashboards with Python, PostgreSQL and Power BI.")
        profile = resume.profile_from_text(text, main.ROLE_PATTERNS)
        self.assertIn("SQL", profile["skills"])
        self.assertIn("Data & Analytics", profile["categories"])
        job = dict(title="Data Analyst Intern", description="Python and SQL.", category="Data & Analytics", area="Noida", level="Internship")
        matched_score, matches = resume.rank(job, profile)
        self.assertEqual(matches, ["Python", "SQL"])
        self.assertGreater(matched_score, resume.rank(job, {"skills": ["Docker"], "categories": []})[0])

    def test_word_resume(self):
        file = io.BytesIO()
        with zipfile.ZipFile(file, "w") as doc:
            doc.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Python and SQL</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(resume.read_resume("resume.docx", file.getvalue()), "Python and SQL")

    def test_search_role_prefers_specific_resume_focus(self):
        profile = resume.profile_from_text(
            "Data science intern. Data science thesis. Machine learning and product management coursework.",
            main.ROLE_PATTERNS,
        )
        self.assertEqual(profile["search_roles"][0], "Data Science")

    @unittest.skipUnless(sys.platform == "darwin", "Uses macOS PDFKit")
    def test_pdf_resume(self):
        stream = b"BT /F1 12 Tf 60 200 Td (Data Analyst with Python and SQL) Tj ET"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        ]
        data, offsets = b"%PDF-1.4\n", []
        for number, content in enumerate(objects, 1):
            offsets.append(len(data))
            data += b"%d 0 obj\n" % number + content + b"\nendobj\n"
        xref = len(data)
        data += b"xref\n0 6\n0000000000 65535 f \n"
        data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        data += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
        self.assertIn("Python and SQL", resume.read_resume("resume.pdf", data))

    def test_location_and_role_filters(self):
        url = "https://example.com/jobs/1"
        make = lambda title, loc: main.make_job("Example", title, loc, url)
        self.assertEqual(make("Data Analyst Intern", "Greater Noida")[4], "Noida")
        self.assertEqual(make("Cloud Engineer Intern", "Gurgaon")[4], "Rest of NCR")
        self.assertEqual(make("Data Analyst Intern", "Delhi")[10], "Internship")
        self.assertIsNone(make("Noida Data Analyst Intern", "Remote India"))
        self.assertEqual(make("Data Analyst Intern", "Bengaluru")[4], "Bangalore")
        self.assertEqual(main.location_areas("Noida / Gurugram / Bangalore"), ["Noida", "Rest of NCR", "Bangalore"])
        self.assertFalse(main.location_areas("Remote India"))
        self.assertEqual(make("Business Analyst I", "Noida")[10], "Entry level")
        self.assertIsNone(make("Senior Data Analyst", "Noida"))
        self.assertIsNone(make("Talent Acquisition Intern - Product", "Noida"))

    def test_workable_public_locations(self):
        row = {"title": "Product Design Intern", "url": "https://apply.workable.com/j/1",
               "locations": [{"city": "Bengaluru"}, {"city": "Noida", "hidden": True}]}
        with patch.object(main, "get_json", return_value={"jobs": [row]}):
            _, jobs, status, _ = main.fetch({"type": "workable", "board": "test", "company": "Test"})
        self.assertEqual(status, "OK")
        self.assertEqual(main.location_areas(jobs[0][3]), ["Bangalore"])

    def test_refresh_preserves_notes_and_status(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(main, "DB", Path(tmp) / "jobs.db"):
            main.init()
            job = main.make_job("Paytm", "Growth Intern", "Noida", "https://example.com/1")
            result = ("Paytm", [job, job], "OK", "")
            with patch.object(main, "fetch", return_value=result):
                main.run_refresh()
                rows = main.snapshot()["jobs"]
                self.assertEqual(len(rows), 1)
                job_id = rows[0]["id"]
                with main.connect() as db:
                    db.execute("UPDATE jobs SET notes='Follow up', status='saved' WHERE id=?", (job_id,))
                main.run_refresh()
            with patch.object(main, "fetch", return_value=("Paytm", [], "Unavailable", "")):
                main.run_refresh()
                self.assertTrue(main.snapshot()["jobs"][0]["active"])
            with patch.object(main, "fetch", return_value=("Paytm", [], "OK", "")):
                main.run_refresh()
            row, = main.snapshot()["jobs"]
            self.assertEqual((row["id"], row["status"], row["notes"], row["active"]), (job_id, "saved", "Follow up", 0))
