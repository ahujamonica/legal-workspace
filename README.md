# Vakalat

A local prototype where legal teams keep cases private, edit agreements together and merge only approved drafts.

## Setup (Windows, macOS or Linux; Python 3.10+, Node 18+)

    cd backend
    python -m venv .venv
    .venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
    python -m pip install -r requirements.txt
    python seed.py                      # creates or resets the database (stop the server first)
    python -m uvicorn main:app

Second terminal: `cd frontend`, `npm install`, `npm run dev`, then open http://localhost:5173
No environment variables, API keys or database server are needed.
Optional: `AI_DELAY` (seconds, default 1.5), `DATA_DIR`, `CRASH_MERGE=1` (stops the server during a merge).

## Demo accounts (password `Demo@1234`)

maya@mehtarao.example, arjun@mehtarao.example, nisha@mehtarao.example, kabir@reviewer.example, leena@iyermenon.example

## Checks

`cd backend` then `python -m pytest`. Timing: with the server running, `python measure.py`, then reseed.
One edit reached a second user in: \_\_\_\_ ms (autosave also waits 800 ms after typing stops).

## Design choices

- SQLite: one file, with transactions so a merge is saved completely or not at all.
- Permission is read from the database on each request. Outsiders get "Not found".
- Paragraphs have permanent IDs. A three-way merge by ID is used for live editing and branches (simpler to explain than a CRDT).
- Saved versions are never edited. Approval is tied to a fingerprint of the previewed content.
- AI is demo mode only: prepared replies, real state and safety checks.

## Limitations

- Bold and italic show as **marks** while typing. Word tables, images and fonts are not kept. Word preview is plain text.
- The review table uses text patterns and can miss other wording.
- Restarting the server keeps saved work, but unsent text lives only in the open tab. Refreshing signs you out.
- The encryption key is stored on the same computer. Removing access cannot erase files already downloaded.
- Firm registration has no email verification. Invite links are copied by hand. Not load tested.
- Some actions use simple browser pop-ups.

## Libraries and AI help

FastAPI, Uvicorn, cryptography, python-docx, pdfplumber, python-multipart, websockets, pytest, httpx, React, Vite.
I used an AI assistant to understand difficult concepts, to plan, and to implement the project, including writing few parts of the code.
