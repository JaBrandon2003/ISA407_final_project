"""Build the revised Test Analysis Report (.docx).

    uv run --no-project --with python-docx python testing/report/build_report.py
"""
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"
OUT = HERE / "Test_Analysis_Report_revised.docx"

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(3.17)
sec.top_margin = sec.bottom_margin = Cm(2.54)

st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(11.5)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
st.paragraph_format.space_after = Pt(6)
st.paragraph_format.line_spacing = 1.15

for name, size in (("Heading 1", 14), ("Heading 2", 12)):
    h = doc.styles[name]
    h.font.name, h.font.size, h.font.bold = "Calibri", Pt(size), True
    h.font.color.rgb = RGBColor(0, 0, 0)
    h.element.rPr.rFonts.set(qn("w:asciiTheme"), "")
    h.paragraph_format.space_before = Pt(12)
    h.paragraph_format.space_after = Pt(6)
    h.paragraph_format.keep_with_next = True


def p(text, bold_lead=None, align=WD_ALIGN_PARAGRAPH.JUSTIFY):
    para = doc.add_paragraph()
    para.alignment = align
    if bold_lead:
        para.add_run(bold_lead).bold = True
    para.add_run(text)
    return para


def bullets(items, style="List Bullet"):
    for it in items:
        para = doc.add_paragraph(style=style)
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        if isinstance(it, tuple):
            para.add_run(it[0]).bold = True
            para.add_run(it[1])
        else:
            para.add_run(it)


def shade(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcolor)
    tcPr.append(shd)


def table(caption, header, rows, widths):
    cap = doc.add_paragraph()
    cap.add_run(caption).bold = True
    cap.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        c.paragraphs[0].add_run(h).bold = True
        shade(c, "E8EEF7")
    for r in rows:
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = str(v)
    t.autofit = False
    for i, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
        gc.set(qn("w:w"), str(int(widths[i] * 567)))
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
            for para in row.cells[i].paragraphs:
                para.paragraph_format.space_after = Pt(0)
                for run in para.runs:
                    run.font.size = Pt(9.5)
    doc.add_paragraph()
    return t


def figure(path, width_cm, caption=None):
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.add_run().add_picture(str(path), width=Cm(width_cm))
    if caption:
        c = doc.add_paragraph()
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = c.add_run(caption)
        r.italic = True
        r.font.size = Pt(9.5)


# ---------------------------------------------------------------- title
t = doc.add_paragraph()
t.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = t.add_run("Test Analysis Report")
r.bold, r.font.size = True, Pt(18)
s = doc.add_paragraph()
s.alignment = WD_ALIGN_PARAGRAPH.CENTER
s.add_run("XJTLU Campus Assistant Agent: Functional Testing, Round 1 (24 November 2026)").italic = True

# ---------------------------------------------------------------- 1
doc.add_heading("1. Introduction", level=1)
p("Software testing is a fundamental quality assurance activity throughout the software development lifecycle. "
  "Functional testing, in particular, aims to validate whether software behaviours match predefined functional "
  "specifications from the end-user perspective. This report delivers a quantitative analysis of the test case "
  "execution records and defect logs collected in Task 1 for the XJTLU campus assistant agent.")
p("The analysis is built on standard testing metrics: test pass rate, defect severity distribution, module-level "
  "defect density, and response latency measured during test execution. These metrics quantify the current "
  "functional reliability of the system, pinpoint high-risk components, and provide objective evidence for bug "
  "prioritisation, repair planning and regression testing.")
p("The task also expects two process metrics, the average defect fix cycle and the average retest cycle. All defects "
  "were found on 24 November 2026 and the fix round has not yet been completed, so the fix and retest dates in the "
  "defect log are still empty. These two metrics will be added after the first fix round (see Section 6.2).")

# ---------------------------------------------------------------- 2
doc.add_heading("2. System Overview", level=1)
p("The system under test is a campus question-answering assistant for Xi'an Jiaotong-Liverpool University (XJTLU). "
  "Students log in with their XJTLU student e-mail address and ask questions in natural language (Chinese or "
  "English). An LLM agent searches a knowledge base built from 312 articles published by official XJTLU WeChat "
  "accounts (1,919 text chunks), answers in a streaming chat interface, and cites the source articles with links "
  "to the original posts.")
p("The system consists of a Vue web frontend, a FastAPI backend, a LangGraph agent, and a retrieval-augmented "
  "generation (RAG) component that uses the Milvus vector database, text-embedding-v4 embeddings and an LLM "
  "reranker. MongoDB stores users, sessions and messages; SeaweedFS stores uploaded files. The language model "
  "(qwen3.7-plus) and the embedding model are provided by an external API (Alibaba Cloud Bailian).")
p("For testing, the functionality was divided into eleven modules:")
table("Table 1. Modules under test",
      ["Module", "What was tested", "Cases"],
      [["Registration", "Student e-mail format, verification code (cooldown, wrong / expired code), duplicate account, password length", 9],
       ["Login", "Login, wrong password, unknown e-mail, logout, login kept after reload", 5],
       ["Sessions", "Create, auto title, rename, delete, search, history paging", 6],
       ["Q&A", "Streaming and non-streaming answers, sources, out-of-scope and English questions, multi-turn, time-sensitive questions, input limit, prompt injection, upstream failure", 11],
       ["Generation control", "Stop, regenerate, edit, delete and copy a message", 5],
       ["Citations", "Citation link opens the original article; publish date is correct", 2],
       ["Files", "Image upload, size and type checks, admin-only document upload, file download", 5],
       ["Isolation", "Account B cannot read or change account A's sessions or files", 2],
       ["Security", "Admin API authentication, exposed admin ports, forged tokens", 3],
       ["Export", "Export a session as Markdown and JSON", 2],
       ["Mobile layout", "Phone (375 × 812) and tablet (768 × 1024) layouts", 2]],
      [3.0, 10.2, 1.4])
p("The scope is functional verification. Load testing, long-run stability testing and penetration testing were not "
  "part of this round. Retrieval and answer quality were evaluated separately in the team's RAG evaluation "
  "(208 benchmark questions); three of its findings are logged as defects here (D-03 to D-05).")

# ---------------------------------------------------------------- 3
doc.add_heading("3. Test Methodology", level=1)
doc.add_heading("3.1 Test environment and execution", level=2)
p("All 52 test cases were executed on 24 November 2026 by the Task 1 tester on a complete local copy of the system "
  "(same code as the main branch, running on one laptop with all services in Docker). A local copy was used because "
  "several cases are destructive or security-related (deleting data, accessing another account, calling admin "
  "endpoints) and must not be run against the shared public server. Two dedicated test accounts (A and B) were "
  "created for the isolation cases.")
bullets([("Automated API checks (44 cases). ", "A Python test harness called the backend API, asserted the expected "
          "status codes and contents, and recorded timings for every streamed answer (time to first token, time to "
          "retrieval complete, total time)."),
         ("Manual browser checks (10 cases). ", "Login state, logout, citations, the stop button and the phone and "
          "tablet layouts were checked in a browser, with screenshots kept as evidence. Two cases (CIT-01, GEN-03) "
          "were checked both ways.")])
p("Each case has a precondition, steps, test data, an expected result and a pass/fail rule. A case is marked "
  "blocked when it cannot be executed in the test environment. When the actual outcome deviates from the "
  "expectation, the problem is recorded in the defect log with steps to reproduce, severity and evidence.")
doc.add_heading("3.2 Metrics", level=2)
p("Pass rate. ", None)
doc.paragraphs[-1].runs[0].bold = True
doc.paragraphs[-1].add_run("The number of passed cases divided by the number of executed cases (pass + fail). "
                           "Blocked cases were not executed and are reported separately.")
para = p("Defect severity. ", None)
para.runs[0].bold = True
para.add_run("A four-tier scale agreed by the team: Blocker (the system or a core workflow stops and testing "
             "cannot continue), Critical (core functionality is broken or data is at risk), Major (an important "
             "function behaves incorrectly but can be worked around), and Suggestion (cosmetic or improvement "
             "feedback).")
para = p("Defect versus limitation. ", None)
para.runs[0].bold = True
para.add_run("Problems the team can fix in its own code or configuration are logged as defects. Problems caused by "
             "model capability, the fixed knowledge base or external services are logged as limitations "
             "(Section 6.1) and are not counted as defects.")
para = p("Defect density. ", None)
para.runs[0].bold = True
para.add_run("The number of defects attributed to a module divided by the number of test cases in that module.")
para = p("Response latency. ", None)
para.runs[0].bold = True
para.add_run("For each streamed answer: time to first token, time until retrieval finished, and total time, "
             "measured by the harness from sending the question. A second source is the RAG evaluation, which "
             "measured the median end-to-end time of two retrieval pipelines on 65 benchmark questions.")

# ---------------------------------------------------------------- 4
doc.add_heading("4. Test Cases and Execution Results", level=1)
p("Of the 52 designed test cases, 51 were executed: 46 passed and 5 failed. One case (REG-01, a verification code "
  "arriving in a real mailbox) was blocked because the local environment has no working mail server; it will be "
  "run on the public site. The pass rate of executed cases is therefore 90.2 % (46 of 51); measured against all "
  "52 designed cases it is 88.5 %.")
p("A 90 % pass rate indicates that most core user flows behave as expected. The five failures, however, include "
  "two security problems and a broken upload function, so the build should not be considered release-ready until "
  "the Critical defects are fixed and retested.")
table("Table 2. Overall test and defect statistics",
      ["Statistical item", "Value"],
      [["Designed test cases", 52], ["Executed test cases", 51], ["Passed", 46], ["Failed", 5],
       ["Blocked (not executed)", 1], ["Pass rate (executed cases)", "90.2 %"],
       ["Pass rate (all designed cases)", "88.5 %"], ["Defects recorded", 11],
       ["Blocker / Critical / Major / Suggestion", "0 / 3 / 7 / 1"]],
      [8.0, 4.0])
figure(FIG / "fig1_results.png", 8.6)
p("The five failed cases are listed in Table 3.")
table("Table 3. Failed and blocked cases",
      ["Case", "Module", "Result", "What happened", "Defect"],
      [["FIL-01", "Files", "Fail", "Uploading an image inside a chat returns HTTP 500 every time.", "D-08"],
       ["SEC-03", "Security", "Fail", "Without any login, the knowledge-base admin API listed and deleted an article (local copy only).", "D-01"],
       ["SEC-04", "Security", "Fail", "Configuration publishes the Milvus admin UI (port 8002) and the raw API on all network interfaces.", "D-02"],
       ["QA-10", "Q&A", "Fail", "When the model service is slow or fails, a clear error appears only after about 3 minutes.", "D-07"],
       ["GEN-02", "Generation control", "Fail", "Regenerate produces exactly the same answer as before.", "D-10"],
       ["REG-01", "Registration", "Blocked", "No mail server in the local environment; to be run on the public site.", "–"]],
      [1.6, 2.6, 1.4, 7.6, 1.4])

# ---------------------------------------------------------------- 5
doc.add_heading("5. Defect Analysis", level=1)
p("Eleven reproducible defects were recorded: three Critical, seven Major and one Suggestion, with no Blocker. All "
  "eleven are classed as fixable. The number of defects (11) is larger than the number of failed cases (5) for two "
  "reasons: three defects (D-03 to D-05) come from the RAG evaluation rather than from a test case, and three were "
  "found in cases that still passed or during exploratory use (D-06, D-09 and D-11).")
table("Table 4. Defect list",
      ["ID", "Severity", "Module", "Defect"],
      [["D-01", "Critical", "Security", "Knowledge-base admin API (/v1/articles, /v1/search) needs no authentication; anyone can list, add or delete articles."],
       ["D-02", "Critical", "Security", "Milvus admin UI (Attu) is published on all interfaces (port 8002)."],
       ["D-08", "Critical", "Files", "Image upload inside a chat always fails with HTTP 500 (missing await in the server code)."],
       ["D-03", "Major", "Q&A", "The LLM reranker only sees the first 300 characters of each chunk and can drop the chunk that contains the answer."],
       ["D-04", "Major", "Q&A", "The LLM rerank step takes about 23 s per question and often reaches its 30 s timeout."],
       ["D-05", "Major", "Q&A", "Dense retrieval confuses near-duplicate announcements that differ only by campus or year."],
       ["D-06", "Major", "Q&A", "Before a session is selected, the send button shows 'Stop' and Enter does nothing."],
       ["D-07", "Major", "Q&A", "The agent's search timeout equals the rerank timeout, so slow searches end in 'retrieval service unavailable'."],
       ["D-09", "Major", "Mobile layout", "Header buttons wrap onto two lines on phone and tablet; the drawer stays open after creating a session."],
       ["D-10", "Major", "Generation control", "Regenerate returns an identical answer (the model runs at temperature 0)."],
       ["D-11", "Suggestion", "Login", "After logout the old login token is still accepted by the API for up to 7 days."]],
      [1.3, 1.9, 2.6, 8.8])
p("The absence of Blocker defects means no failure stopped testing or made the platform unusable. The three "
  "Critical defects, however, need attention before release: two expose administrative functions to anyone who can "
  "reach the server (D-01, D-02), and one breaks a user-facing feature completely (D-08). Major defects make up the "
  "largest share; five of them affect the core Q&A flow, either through answer quality (D-03, D-05), speed (D-04, "
  "D-07) or the first message in a new account (D-06). The single Suggestion (D-11) is low-risk.")
figure(FIG / "fig2_severity.png", 10.5)
p("To locate high-risk areas, defect density is calculated per module (Table 5 and Figure 3).")
table("Table 5. Defect density by module",
      ["Module", "Cases", "Defects", "Density"],
      [["Security", 3, 2, "0.667"], ["Mobile layout", 2, 1, "0.500"], ["Q&A", 11, 5, "0.455"],
       ["Login", 5, 1, "0.200"], ["Generation control", 5, 1, "0.200"], ["Files", 5, 1, "0.200"],
       ["Citations", 2, 0, "0.000"], ["Export", 2, 0, "0.000"], ["Isolation", 2, 0, "0.000"],
       ["Registration", 9, 0, "0.000"], ["Sessions", 6, 0, "0.000"]],
      [4.5, 2.0, 2.0, 2.0])
figure(FIG / "fig3_density.png", 13.5)
p("The Security module has the highest defect density (0.667). Both of its defects are Critical and concern "
  "access control, so this module has the highest repair priority. Q&A has the most defects in absolute terms "
  "(five), which matters most for users because it is the core function. The density of Mobile layout (0.500) "
  "comes from a single cosmetic defect in a module with only two cases, so it should not be read as a high risk. "
  "Login, Generation control and Files each have one defect; for Files it is Critical (D-08).")
p("Citations, Export, Isolation, Registration and Sessions recorded no defects in this round. This does not prove "
  "that they are defect-free; it only means the selected cases did not trigger a failure, and several of these "
  "modules have only two cases. The isolation result is still important: account B could not read, change, export "
  "or delete any of account A's sessions or files.")

doc.add_heading("5.1 Response Latency", level=2)
p("Figure 4 shows the response times measured for the streaming Q&A cases. Questions that need a knowledge-base "
  "search took between 42 and 155 seconds in total, and almost all of that time passes before the first token "
  "appears; once the answer starts, it streams within a few seconds. Questions that need no search (greeting, "
  "follow-up on the previous answer, prompt-injection attempt) answered in 6 to 11 seconds. The median total time "
  "over the eight cases is 46 seconds. The non-streaming answer (QA-11) took 183 seconds.")
figure(FIG / "fig4_qa_latency.png", 15.0)
p("The RAG evaluation explains where the time goes. In the current pipeline the LLM rerank call alone has a median "
  "of 22.9 seconds and reaches its 30-second timeout in about 8 % of queries. A pipeline without the rerank call "
  "(hybrid retrieval with query translation) needed a median of 12.7 seconds end to end instead of 36.2 seconds "
  "(Figure 5), and answered at least as accurately (0.95 versus 0.91 on 50 answerable questions; the accuracy "
  "difference is not statistically significant). The longest test cases (QA-03, QA-04) are slower still because "
  "the agent searched several times, and each slow search can hit the timeout described in D-07.")
figure(FIG / "fig5_pipeline_latency.png", 13.0)

# ---------------------------------------------------------------- 6
doc.add_heading("6. Limitations", level=1).paragraph_format.page_break_before = True
doc.add_heading("6.1 Limitations of the system", level=2)
p("The following problems were observed during testing but cannot be fixed by the team in this project, because "
  "they depend on the language model, the knowledge base or external services. They are therefore not counted as "
  "defects. The wording was confirmed with the Task 1 tester.")
table("Table 6. System limitations",
      ["ID", "Limitation", "Evidence"],
      [["L-01", "The knowledge base is a fixed snapshot of 312 articles. When an article was later corrected, both versions remain and the system cannot tell which is current, so an answer can be outdated even when retrieval is correct.",
        "Benchmark review: e.g. an event date given as 11 Nov in one article and 7 Nov in a later one."],
       ["L-02", "Only public WeChat articles are covered; there is no connection to campus systems such as timetables, the library or the clinic.",
        "QA-03: the system correctly says it has no information on clinic hours."],
       ["L-03", "Answers are slow (median about 36–46 s) because every search makes an external LLM rerank call of about 23 s.",
        "Section 5.1; the fixable part is logged as D-04 and D-07."],
       ["L-04", "The system depends on a paid external model API. When the account's quota or balance runs out, every question fails.",
        "24 Nov 2026: the shared key returned errors after its free quota was used up; QA-10."],
       ["L-05", "Questions that need information from two or more articles are answered less reliably.",
        "RAG evaluation: lowest evidence recall (0.56) on multi-document questions."],
       ["L-06", "Model output is not fully deterministic, so repeated tests can give slightly different results.",
        "RAG evaluation reruns differ by about one question."],
       ["L-07", "Registration needs a real XJTLU student mailbox and a working mail server; visitors and staff cannot register themselves.",
        "REG-01 (blocked)."]],
      [1.2, 8.3, 5.1])
doc.add_heading("6.2 Limitations of the testing and analysis", level=2)
bullets([
    ("No fix or retest data yet. ", "All defects were found on 24 November 2026 and fixes are still pending, so the "
     "average fix cycle and retest cycle cannot be calculated yet. The defect log has columns for the report, fix "
     "and retest dates, which will be filled during the fix round."),
    ("Small latency sample. ", "Latency was measured once per question on one laptop and one network, for eight "
     "streaming cases. The numbers show the order of magnitude, not a stable distribution, and the public server "
     "may be faster or slower."),
    ("Local environment. ", "The tests ran on a local copy of the system, not on the public server. Behaviour that "
     "depends on the server (mail delivery, firewall rules, network speed) was not verified; SEC-04 was checked by "
     "reading the configuration only."),
    ("Uneven coverage. ", "Some modules have only two or three cases, so a module with no defects may still contain "
     "faults that other inputs would reveal."),
    ("One round only. ", "This report covers the first round of testing. Regression results after the fixes are not "
     "included, so the effectiveness of the fixes cannot be measured yet."),
    ("Functional scope. ", "Concurrency, load, long-running stability and systematic security scanning were not "
     "tested."),
])

# ---------------------------------------------------------------- 7
doc.add_heading("7. Conclusion and Recommendations", level=1)
doc.add_heading("7.1 Conclusion", level=2)
p("Of 51 executed test cases, 46 passed (90.2 %). Most core flows work as expected: registration checks, login, "
  "session management, streaming answers with correct citations, export, and isolation between accounts. No "
  "Blocker defect was found. However, the system still has three Critical defects: two security problems that "
  "expose administrative functions, and a broken image upload. The main usability problem is latency: answers that "
  "need a search take about 40 seconds or more, mostly because of the LLM rerank step. The system should not be "
  "considered release-ready until the Critical defects are fixed and retested.")
doc.add_heading("7.2 Recommendations", level=2)
bullets([
    ("Fix the three Critical defects first. ", "Require authentication on the knowledge-base admin API (D-01), "
     "bind the Milvus admin UI to localhost or remove it in production (D-02), and add the missing await in the "
     "image upload code (D-08)."),
    ("Reduce answer latency. ", "Raise the agent's search timeout above the rerank timeout (D-07). Based on the RAG "
     "evaluation, consider switching to hybrid retrieval with query translation and no LLM rerank (D-04, D-05), "
     "which was about three times faster with similar accuracy."),
    ("Fix the remaining Major defects. ", "The first-message bug (D-06), regenerate (D-10), the reranker text window "
     "(D-03) and the mobile header (D-09)."),
    ("Run a regression round. ", "Retest every failed case and the modules with defects (Security, Q&A, Files, "
     "Generation control, Mobile layout), run REG-01 on the public site, and record the fix and retest dates so "
     "that the fix and retest cycles can be reported."),
    ("Improve test coverage. ", "Add more boundary and adversarial cases for modules with only two or three cases, "
     "and repeat the latency measurement several times on the public server."),
], style="List Number")

doc.save(OUT)
print("saved", OUT)
