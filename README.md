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
Login, firm and case permission checks, member removal, encrypted originals, download.

## Not done yet
Invitations, upload, folders, move/rename, preview, content search, role changes,
live permission updates, editor, live editing, versions and merge, AI suggestions.

AI help: initial code written with Claude.
