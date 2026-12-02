#!/usr/bin/env bash
# Lance WACEPAY : API backend sur le port 8001 et interface sur le port 3000.
cd "$(dirname "$0")"

if [ -x backend/.venv/Scripts/python.exe ]; then
  PY="backend/.venv/Scripts/python.exe"
elif [ -x backend/.venv/bin/python ]; then
  PY="backend/.venv/bin/python"
else
  PY="python"
fi

(cd backend && "$PY" -m uvicorn app.main:app --reload --port 8001) &
sleep 2
(cd frontend && npm run dev) &
wait
