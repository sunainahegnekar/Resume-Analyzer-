from flask import Flask, request, render_template
import pdfplumber
import google.generativeai as genai
import os
import re
import json

app = Flask(__name__)

# Configure Gemini
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

# ---------- PDF extraction ----------
def extract_text_from_pdf(file):
    text = ""
    with pdfplumber.open(file) as pdf:
        for page in pdf.pages:
            extracted = page.extract_text()
            if extracted:
                text += extracted + "\n"
    return text

# ---------- Strict ATS scoring ----------
def compute_ats_score(text):
    t = text.lower()

    def has_email(s): return bool(re.search(r'[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}', s))
    def has_phone(s): return bool(re.search(r'(\+?\d{1,3}[\s-])?(?:\d{10}|\d{3}[\s-]\d{3}[\s-]\d{4})', s))
    def count_action_verbs(s):
        verbs = ["designed","developed","implemented","led","managed","improved",
                 "increased","reduced","created","built","organized","optimized",
                 "launched","delivered","achieved","collaborated","researched"]
        return sum(v in s for v in verbs)

    # Contact Info (15)
    contact = 0
    if has_email(t): contact += 6
    if has_phone(t): contact += 6
    if any(x in t for x in ["linkedin.com","behance.net","github.com","portfolio"]):
        contact += 3
    contact = min(contact, 15)

    # Sections (20)
    sections = 0
    if "education" in t: sections += 7
    if any(x in t for x in ["experience","projects","work experience"]): sections += 8
    if "skill" in t: sections += 5
    sections = min(sections, 20)

    # Keywords (20)
    keywords_list = ["ui/ux","ui ux","ux","ui","product designer","graphic designer",
                     "figma","prototype","wireframe","user research","usability",
                     "interaction design","visual design","typography"]
    matched = sum(kw in t for kw in keywords_list)
    keywords_score = int((matched / len(keywords_list)) * 20)

    # Metrics (15)
    metrics_found = 0
    if re.search(r'\b\d+%\b', t): metrics_found += 1
    if re.search(r'(increase|improv|boost|reduce|growth)', t): metrics_found += 1
    metrics_score = 0 if metrics_found == 0 else 8 if metrics_found == 1 else 15

    # Action Verbs (10)
    av_count = count_action_verbs(t)
    if av_count >= 6: format_score = 10
    elif av_count >= 3: format_score = 6
    elif av_count >= 1: format_score = 3
    else: format_score = 0

    # Skills (10)
    skills_list = ["figma","photoshop","illustrator","indesign","framer","protopie",
                   "adobe","css","html","react","django","python","user research",
                   "wireframe","prototype"]
    skills_matched = sum(s in t for s in skills_list)
    skills_score = min(int((skills_matched / len(skills_list)) * 10), 10)

    # Length (10)
    words = len(re.findall(r'\w+', text))
    if 400 <= words <= 1200: length_score = 10
    elif words >= 250: length_score = 7
    elif words >= 150: length_score = 4
    else: length_score = 0

    total = contact + sections + keywords_score + metrics_score + format_score + skills_score + length_score
    total = max(0, min(100, int(total)))

    breakdown = {
        "contact_info": contact,
        "sections": sections,
        "keywords": keywords_score,
        "metrics": metrics_score,
        "action_format": format_score,
        "skills": skills_score,
        "length": length_score,
        "total": total
    }
    return total, breakdown

# ---------- Analyze with Gemini ----------
def analyze_resume(text, ats_score, breakdown):

    prompt = f"""
You are an expert resume analyst. Use ONLY the ATS score provided ({ats_score}). 
Do NOT compute your own score.

Return HTML in this format:

<h2><span class='icon'>🎯</span> Job Role Prediction</h2>
<ul><li>...</li></ul>

<h2><span class='icon'>⚠️</span> Missing Skills (Gap Analysis)</h2>
<ul><li>...</li></ul>

<h2><span class='icon'>📊</span> ATS Score</h2>
<div class="score-badge">{ats_score} / 100</div>

<h2><span class='icon'>💡</span> Suggestions to Improve the Resume</h2>
<ol>
<li>[HIGH] ...</li>
<li>[MEDIUM] ...</li>
<li>[LOW] ...</li>
</ol>

Rules:
- Give very short, clean points.
- ALWAYS use [HIGH] [MEDIUM] [LOW] tags.
- Do NOT include extracted skills section.
- Keep everything formatted professionally.

Resume:
{text}
"""

    model = genai.GenerativeModel("models/gemini-2.5-flash")
    response = model.generate_content(prompt)

    try:
        html = response.text
    except:
        html = response.candidates[0].content.parts[0].text

    return html

# ---------- Routes ----------
@app.route("/")
def home():
    return render_template("index.html")

@app.route("/analyze", methods=["POST"])
def analyze():
    file = request.files['resume']
    text = extract_text_from_pdf(file)

    ats_score, breakdown = compute_ats_score(text)
    result_html = analyze_resume(text, ats_score, breakdown)

    # Add debug visible breakdown
    debug_html = "<h2>Debug: ATS Breakdown</h2><ul>"
    for k, v in breakdown.items():
        debug_html += f"<li>{k}: {v}</li>"
    debug_html += "</ul>"

    result_html += f"<div style='margin-top:10px;font-size:13px;color:#666;'>{debug_html}</div>"

    # Add hidden JSON breakdown safely
    breakdown_json = json.dumps(breakdown)
    result_html += f"<!-- BREAKDOWN_JSON={breakdown_json} -->"

    return render_template("index.html", result=result_html)

if __name__ == "__main__":
    app.run(debug=True)
