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

## Not done yet
Editor, comments, review table, live editing, versions and merge, AI suggestions.

AI help: code written with Claude.
