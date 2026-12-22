"""Word <-> blocks. A block is {id, type, text}; **bold** and *italic* are marks in the text."""
import io, re, uuid
import docx

STYLES = {"title": "Title", "h1": "Heading 1", "h2": "Heading 2", "bullet": "List Bullet", "number": "List Number", "p": "Normal"}

def import_docx(data):
    blocks = []
    names = {v: k for k, v in STYLES.items()}
    for p in docx.Document(io.BytesIO(data)).paragraphs:
        text = ""
        for run in p.runs:
            mark = ("**" if run.bold else "") + ("*" if run.italic else "")
            core = run.text.strip()
            text += run.text.replace(core, mark + core + mark[::-1], 1) if mark and core else run.text
        if text.strip():
            blocks.append({"id": uuid.uuid4().hex[:8], "type": names.get(p.style.name, "p"), "text": text})
    return blocks

def export_docx(blocks):
    document = docx.Document()
    for block in blocks:
        paragraph = document.add_paragraph(style=STYLES[block["type"]])
        for part in re.split(r"(\*\*\*.+?\*\*\*|\*\*.+?\*\*|\*.+?\*)", block["text"]):
            stars = len(part) - len(part.lstrip("*"))
            run = paragraph.add_run(part[stars:len(part) - stars] if stars else part)
            run.bold, run.italic = stars >= 2, stars in (1, 3)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
