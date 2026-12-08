import io
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


SKILLS = {
    "Python": r"python", "SQL": r"sql|postgres(?:ql)?|mysql|sqlite", "Excel": r"excel",
    "Power BI": r"power\s*bi", "Tableau": r"tableau", "Figma": r"figma",
    "UI/UX": r"ui\s*[/&-]\s*ux|ux design|user experience",
    "Machine Learning": r"machine learning|ml", "Data Science": r"data science",
    "PyTorch": r"pytorch", "scikit-learn": r"scikit[- ]learn|sklearn",
    "LLMs": r"llms?|large language models?|generative ai|genai",
    "REST API": r"rest(?:ful)? apis?", "FastAPI": r"fastapi", "Java": r"java",
    "Quarkus": r"quarkus", "Docker": r"docker", "Kubernetes": r"kubernetes|k8s",
    "Helm": r"helm", "CI/CD": r"ci\s*[/–-]\s*cd", "Azure": r"azure",
    "AWS": r"aws|amazon web services", "GCP": r"gcp|google cloud",
    "Prometheus": r"prometheus", "Terraform": r"terraform",
    "Analytics": r"analytics|data analysis", "Dashboards": r"dashboards?",
    "Product Management": r"product management|product manager|product roadmap",
    "Strategy": r"strategy", "Growth": r"growth marketing|growth strategy|growth intern",
    "Operations": r"business operations|operations analyst|operations intern",
    "Git": r"git", "Linux": r"linux", "JavaScript": r"javascript", "TypeScript": r"typescript",
    "React": r"react(?:\.js|js)?", "Node.js": r"node(?:\.js|js)",
    "PowerPoint": r"powerpoint", "Google Sheets": r"google sheets",
}
PATTERNS = {name: re.compile(r"(?<!\w)(?:" + expr + r")(?!\w)", re.I) for name, expr in SKILLS.items()}
MAX_BYTES = 5 * 1024 * 1024
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SEARCH_FOCUS = {
    "Data Science": r"data scien(?:ce|tists?)",
    "Machine Learning": r"machine learning|ml engineer",
    "Data Analyst": r"data analy(?:st|tics|sis)|business analyst",
    "Product Management": r"product manage(?:ment|r)|product analyst",
    "Product Design": r"product design|ux design",
    "DevOps": r"devops|site reliability|platform engineering",
    "Backend Developer": r"back[ -]?end (?:developer|engineer|development)",
    "Software Engineering": r"software (?:engineering|engineer|developer|development)",
    "Growth Strategy": r"growth (?:strategy|marketing)|founder.?s office|business operations",
}


def read_resume(filename, data):
    suffix = Path(filename).suffix.lower()
    if suffix == ".txt":
        return data.decode("utf-8-sig")
    if suffix == ".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as doc:
            entry = doc.getinfo("word/document.xml")
            if entry.file_size > MAX_BYTES:
                raise ValueError("This Word document is too large.")
            root = ET.fromstring(doc.read(entry))
        return "\n".join("".join(n.text or "" for n in p.iter(WORD + "t")) for p in root.iter(WORD + "p"))
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("This file is not a readable PDF.")
        if sys.platform != "darwin":
            raise ValueError("PDF upload is supported on macOS. Try a Word or text file instead.")
        script = Path(__file__).with_name("read_pdf.js")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "resume.pdf"
            file.write_bytes(data)
            result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(script), str(file)],
                                    capture_output=True, timeout=15, check=False)
        if result.returncode:
            raise ValueError("Could not read this PDF. Try a text-based PDF, Word or text file.")
        return result.stdout.decode("utf-8")
    raise ValueError("Choose a PDF, DOCX or TXT file.")


def skills_in(text):
    return [name for name, pattern in PATTERNS.items() if pattern.search(text)]


def profile_from_text(text, roles):
    if len(text.strip()) < 20:
        raise ValueError("No readable resume text found. Try a text-based PDF, Word or text file.")
    text = text[:150_000]
    skills = skills_in(text)
    categories = [name for name, pattern in roles.items() if re.search(pattern, text, re.I)]
    if not skills and not categories:
        raise ValueError("No matching skills or roles found in this resume.")
    focus = {label: len(re.findall(r"\b(?:" + pattern + r")\b", text, re.I))
             for label, pattern in SEARCH_FOCUS.items()}
    return {"skills": skills, "categories": categories,
            "search_roles": sorted((label for label in focus if focus[label]), key=lambda label: -focus[label])}


def rank(job, profile):
    requested = set(skills_in(job["title"] + " " + job["description"]))
    matches = sorted(requested.intersection(profile["skills"]))
    score = round(55 * len(matches) / max(3, len(requested)))
    score += 20 if job["category"] in profile["categories"] else 0
    score += {"Internship": 15, "Entry level": 13, "Check experience": 3}[job["level"]]
    score += 10 if job["area"] == "Noida" else 5
    return score, matches
