# SkillSaathi AI

**Learn. Speak. Practise. Improve.** A multilingual, voice-first skill trainer for students, built for the Sarvam AI Year-End Hackathon (Learn a New Skill track).

## Features

- Adaptive five-question practice for communication, interviews, coding, public speaking, group discussions, and hackathon pitches.
- Sarvam 105B generates questions, structured answer assessments, adaptive follow-ups, and personalized seven-day learning plans.
- Sarvam Saaras v4 transcribes short voice answers; Sarvam Bulbul v4 Flash reads questions aloud.
- Text answer fallback, feedback criteria, session history, SQLite persistence, roadmap check-offs, and score charts.
- Responsive dark interface with dashboard, skill explorer, pitch simulator, analytics, and project overview.
- No seeded users, sample sessions, or fabricated scores. Empty states remain until you complete real sessions.

## Requirements

- Node.js 20+ and npm
- Python 3.10+
- A Sarvam API subscription key for AI and voice practice

## Start locally

1. Install frontend packages: `npm install`
2. Install backend packages: `python -m pip install -r backend/requirements.txt`
3. Copy `backend/.env.example` to `backend/.env` and set `SARVAM_API_KEY` to your key. The key stays on the backend and is ignored by Git.
4. Start the API from the project root: `python -m uvicorn backend.main:app --reload --port 8000`
5. In another terminal, start Vite: `npm run dev`
6. Open `http://localhost:5173`.

The SQLite database is created automatically at `database/skillsaathi.db`. The frontend shell and empty dashboard work without a key; AI session start, transcription, and speech output return a clear setup error until the key is configured. Do not put the key in frontend environment variables.

## Architecture

`frontend` is React, TypeScript, Vite, Tailwind CSS, Lucide, and Recharts. `backend/main.py` is a FastAPI service with a reusable Sarvam chat call and documented REST calls for speech. SQLite stores session metadata, answers with assessments, and roadmap progress. Raw microphone recordings are only held in memory for the transcription request and are not written to disk.

Sarvam docs used: [Sarvam API docs](https://docs.sarvam.ai/), [chat completions](https://docs.sarvam.ai/api/token-factory/chat-completions), [Saaras speech-to-text REST API](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api), and [Bulbul text-to-speech](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/overview).

## API routes

- `GET /api/health` — service readiness and key configuration state
- `POST /api/session/start` — generate a first practice question
- `POST /api/session/answer` — assess an answer and return an adaptive next question
- `POST /api/session/{id}/finish` — save average score and generate the seven-day plan
- `POST /api/speech/transcribe` — transcribe an uploaded short clip
- `POST /api/speech/speak` — generate spoken question audio
- `GET /api/dashboard` — real saved session, assessment, and roadmap data
- `PATCH /api/roadmap/{item_id}` — save a roadmap completion toggle

## Deployment

Build the frontend with `npm run build`; serve `dist/` from a static host and point the frontend API constant at your HTTPS backend. Deploy the FastAPI service with a persistent volume for `database/skillsaathi.db`, set `SARVAM_API_KEY` through the hosting provider’s secret manager, and configure CORS for the deployed frontend origin before public deployment.
