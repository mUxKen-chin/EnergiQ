EnergiQ quick start (see README.md for details)

Backend (terminal 1):
  cd C:\Users\muham\OneDrive\Desktop\EnergIQ\backend
  .\.venv\Scripts\Activate.ps1
  alembic upgrade head
  uvicorn app.main:app --port 8000

Frontend (terminal 2):
  cd C:\Users\muham\OneDrive\Desktop\EnergIQ\frontend
  npm run dev          -> http://localhost:3000   (API docs: http://localhost:8000/docs)

Tests:
  cd backend ; python -m pytest tests -q
