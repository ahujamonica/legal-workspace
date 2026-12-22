# Legal Workspace (in progress)

Needs Python 3.10+ and Node 18+.

## Run
Terminal 1:
    cd backend
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python seed.py                   # also resets everything
    uvicorn main:app --reload
Terminal 2:
    cd frontend
    npm install
    npm run dev                      # open http://localhost:5173

Tests: `cd backend && pytest`

Logins (password `Demo@1234`): maya@mehtarao.example, arjun@mehtarao.example,
nisha@mehtarao.example, kabir@reviewer.example, leena@iyermenon.example

## Done
Login, permissions, invitations (single use, expiry), roles, removal, encrypted upload and
download, folders, rename, move, search inside files, preview, activity.
Open tabs refresh every 3 seconds. DOCX preview is plain text.
Editor with autosave, Word import/export, comments, review table, newer source versions.
Bold and italic are typed as **marks**. Word tables, images and fonts are not kept.

Live editing: presence, offline retry, paragraph-level merge with conflicts, safe retries.
Timing: run `python measure.py` in backend with the server running.

## Still not done
Screens for new firms, clients and cases.

Done in Part 5: branches, history, restore, review states, partner approval, atomic merge.
Crash demo: start the server with CRASH_MERGE=1, then merge.
AI rewrite (demo mode): states, cancel, retry, feedback, accept, reject, undo, case instructions.

AI help: code written with Claude.
