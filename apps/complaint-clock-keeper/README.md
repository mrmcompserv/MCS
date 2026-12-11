# Complaint Clock Keeper

A deterministic, local-first complaint intake workshop app.

## Run

```powershell
cd apps/complaint-clock-keeper
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:MOCK_LLM = "1"
python -m app.main
```

Open `http://localhost:8000`.

## Test

```powershell
$env:MOCK_LLM = "1"
python -m pytest -q
python evals/run_evals.py --mock --output ./eval-output
```

The app uses a local SQLite database and deterministic mock classification. It
does not send messages or call an external model.
