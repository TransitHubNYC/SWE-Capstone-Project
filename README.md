# SWE Capstone Project

![CI/CD Pipeline](https://github.com/Hexsl/SWE-Capstone-Project/actions/workflows/ci.yml/badge.svg)

**Team Members:** Caceres, Jainny; Mushorn, Zachary; Quigley, Paul; Samaniego, Jorge; Yalcinkaya, Kevin

**Kanban board:** [TransitHub NYC Project Board](https://github.com/users/Hexsl/projects/4/views/1)


## Proposal #1 - Work Order Ticketing System

**Description:** A web-based application which allows for the submission of tickets for work orders. The app would feature handling for user IDs, user roles/groups, ticket status tracking, display analytics, and ensuring the assignment of individual tickets to the appropriate users or groups. This project would require a frontend toolkit for the GUI alongside a database API such as Mongo for storage of relevant data.


## Proposal #2 - Self-Hosted Video Sharing App

**Description:** A web-based video sharing application which features comments on individual videos, ratings, content recommendations, multi-authored videos, and internal web traffic statistics. As an open-source application, the novelty of this app exists in its ability to be self-hosted and self-governed. We anticipate that we'll be using an open-source tool such as HandBrake to handle video encoding, an API to facilitate user authentication, an API for the frontend GUI, and Mongo for the necessary databases. 


## Proposal #3 - Public Transit App

**Description:** A mobile application that helps users search for public transportation and travel without any issues. This application would be perfect for daily public transportation commuters, student who commute, tourists and many more. Transportation can be very overwhelming due to many aspects when it comes to traveling. This app would help users find the best option for their trips with an interactive map route, real-time transit updates, a trip planner, nearby-stops in the area, and crowding information. For this project, frontend like React can possibly work and a database such as Mongo would be convenient. 


# Prototype

[TransitHub NYC Figma prototype](https://www.figma.com/proto/nCVNZNOuAAg0WNidMlfrSv/UI-Prototype-TransitHub-NY?node-id=3-217&p=f&t=NNRyeE9Sxl2l4PPX-1&scaling=min-zoom&content-scaling=fixed&page-id=0%3A1&starting-point-node-id=3%3A217)

## UX

<img width="950" height="607" alt="Screen_Shot_2026-10-18_at_5 17 35_PM" src="https://github.com/user-attachments/assets/9781d698-46e4-4ed1-a21c-09d252cab240" />

## Context Diagram

<img width="2200" height="1280" alt="transithub_context_diagram (3)" src="https://github.com/user-attachments/assets/17143d31-f317-4af0-ae62-6b5643342d32" />


TransitHub NYC treated as a single system, showing its external entities (riders, admins, MTA feeds, and a map provider) and the data exchanged with each. Dashed border = assumed service, not yet confirmed.

## Architecture

```mermaid
flowchart TB
    subgraph APP["Mobile app"]
        RIDER["Rider screens<br/>Map, trips, alerts, tickets"]
        ADMIN["Admin screens<br/>Reports, alerts, routes"]
    end

    subgraph BACKEND["Django backend (layered monolith)"]
        API["API layer<br/>Django views, URL routing"]
        SERVICE["Service layer<br/>Business rules, per module"]
        DATA["Data layer<br/>Models, storage, feed access"]
        API --> SERVICE --> DATA
    end

    DB[("MongoDB<br/>Users, trips, reports")]
    MTA["MTA feeds<br/>GTFS + GTFS-Realtime"]

    RIDER -->|"HTTPS / REST (client-server)"| API
    ADMIN -->|"HTTPS / REST"| API
    DATA --> DB
    DATA --> MTA

    classDef client fill:#cbeaf3,stroke:#2c4262,color:#2c4262
    classDef layer fill:#2c4262,stroke:#031f38,color:#ffffff
    classDef external fill:#ffffff,stroke:#2c4262,color:#2c4262
    class RIDER,ADMIN client
    class API,SERVICE,DATA layer
    class DB,MTA external

    style APP fill:#f3fafc,stroke:#2c4262,color:#2c4262
    style BACKEND fill:#e4f2f7,stroke:#2c4262,color:#2c4262
```

TransitHub NYC uses a client-server architecture. A mobile app, with screens for riders and for admins, sends requests over HTTPS and REST to a single Django backend. The backend is a monolith organized into three layers: an API layer that handles requests, a service layer that holds the business rules, and a data layer that reads and writes MongoDB and pulls routes, stops, and live alerts from the MTA's feeds.

## Test Plan

**test_users_cannot_see_each_others_trips** (integration test)

```python
def test_users_cannot_see_each_others_trips(self):
    self.signup()
    self.login("rider@example.com", NEW_USER["password"])
    self.assertEqual(self.client.get("/api/trips/").json(), [])
    self.assertGreater(self.db.trips.count_documents({}), 0)   # demo's trips do exist
```

- `self.signup()` creates a new rider with no trips.
- `self.login(...)` logs in as that rider.
- The first assert requests `/api/trips/` and checks that the list is empty.
- The second assert checks that other riders' trips exist in the database, so the empty list comes from privacy and not from missing data.

**test_trip_date_limits** (unit test)

```python
def test_trip_date_limits():
    assert q.validate_trip_date(q.now() + timedelta(days=31))
    assert q.validate_trip_date(q.now() - timedelta(days=1))
    assert q.validate_trip_date(q.now() + timedelta(days=3)) is None
```

- The first line passes a date 31 days ahead and expects an error message, because trips can only be planned up to 30 days ahead.
- The second line passes yesterday and expects an error message, because trips can't be planned in the past.
- The third line passes a date 3 days ahead and expects `None`, meaning the date is valid.

---

# Sprint 2

## Getting Started (new teammates start here)

**Requirements:** Git, Python 3.14, and access to the team's MongoDB Atlas cluster. Ask a teammate for the database password in a private message, never in the repo.

```bash
git clone https://github.com/Hexsl/SWE-Capstone-Project.git
cd SWE-Capstone-Project

# Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in the values:

```bash
copy .env.example .env          # Windows
cp .env.example .env            # macOS / Linux
```

Generate your own Django secret key for `DJANGO_SECRET_KEY`:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Run the tests and the server:

```bash
python -m pytest
python manage.py runserver
```

The tests use `mongomock`, an in-memory fake MongoDB, so they run without an Atlas connection.

# Professor start here

This guide walks you through running the project locally. You'll need **two terminal windows**: one for the Django backend and one for the Expo mobile app.

## Requirements

- [Git](https://git-scm.com/)
- [Python 3.14](https://www.python.org/downloads/)
- [Node.js](https://nodejs.org/) (includes `npm`)
- [Expo Go](https://expo.dev/go) 

## 1. Start the backend

From the project root open a terminal and run:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 8080
```

The API will be running at `http://localhost:8080`.

## 2. Start the mobile app

Open a **second terminal**, then run:

```bash
cd mobile
npm install
npx expo start
```
Then, you are all set!

# CI/CD Pipeline

The pipeline lives in a single file, `.github/workflows/ci.yml`. It runs automatically on **every push and every pull request to `main`**.

| Stage | What it does |
|---|---|
| **Setup** | Checks out the code and installs Python 3.14 |
| **Dependencies** | Installs everything in `requirements.txt` (with pip caching) |
| **Test** | Runs the full pytest suite. A failing test fails the pipeline and blocks the merge. |
| **Deploy** | Runs **only after Test passes**, and only on pushes to `main` (after a PR is merged). Packages the backend and publishes it as a versioned GitHub Release (`build-<run number>`) under **Releases**. |

On pull requests, Deploy shows as **skipped**. This is intended: code is deployed only after it has been reviewed and merged.

Each stage is its own job, chained with `needs:`, so a failure in any stage stops everything after it.

## Branch Protection

`main` is protected by a repository ruleset named **Protect main**:

1. **Direct pushes to `main` are blocked.** All changes go through a pull request.
2. **Pull requests need at least one approval** from a teammate.
3. **The `Test` check must pass** before a pull request can be merged.

Force pushes and branch deletion are also blocked, and the bypass list is empty, so the rules apply to everyone, including admins.

**How we verified it:** a direct `git push` to `main` is rejected, and the Merge button stays disabled until there is an approval and a green Test check.

## Secrets Management

No API keys, tokens or passwords are stored in the code, the workflow file or the commit history.

| Variable | Where it lives | Used for |
|---|---|---|
| `MONGODB_URI` | Each developer's local `.env` | MongoDB Atlas connection |
| `MONGODB_DB` | Local `.env` | Database name |
| `DJANGO_SECRET_KEY` | Local `.env` | Django cryptographic signing |
| `WEATHER_API_KEY` | Local `.env`; GitHub Secrets if CI needs it | Weather API (planned feature) |
| `GITHUB_TOKEN` | Created automatically by GitHub for each run | Publishing releases in the Deploy stage |

- `.env` is listed in `.gitignore` and has never been committed.
- `.env.example` lists every required variable with blank or placeholder values.
- The Test stage uses `mongomock` and a dummy, non-secret Django key, so CI needs no real credentials.
- `backend/settings.py` reads `SECRET_KEY`, `DEBUG` and `ALLOWED_HOSTS` from environment variables.

**Sprint 2 secrets audit:**

- We searched the full commit history for connection strings and keys (`git log --all -G "mongodb"` and `git log --all -G "@cluster"`).
- A commit on `feature/lirr-map` had put a username and password into `.env.example`. We rewrote that commit so the credentials are no longer on any branch, and we rotated the Atlas password.
- The default Django `SECRET_KEY` was hard-coded in `settings.py`. We moved it to an environment variable and generated a new key, so the old one is no longer used anywhere.

**Adding a new secret:**

1. Add the variable name (no value) to `.env.example`.
2. Add the real value to your local `.env`.
3. If the pipeline needs it, add it under **Settings → Secrets and variables → Actions → New repository secret**, and reference it in `ci.yml` as `${{ secrets.NAME }}`.

## Contributing Workflow

Every user story follows the same path:

1. **Pick an issue** on the Kanban board and move it to *In Progress*.
2. **Create a feature branch** from an up-to-date `main`:
   ```bash
   git checkout main
   git pull
   git checkout -b feature/<issue-number>-short-name
   ```
3. **Write the code and at least one test** that checks the story's acceptance criteria. Put tests in `tests/`.
4. **Run the tests locally** with `python -m pytest`.
5. **Push and open a pull request** into `main`. In the description, write `Closes #<issue-number>` to link the issue.
6. **Request a teammate review.** The reviewer opens *Files changed → Review changes → Approve*.
7. **Wait for the green pipeline.** Setup, Dependencies and Test must pass.
8. **Merge.** The linked issue closes and moves to *Done*, and the Deploy stage publishes a new release.

| Epic | Feature | Pull requests |
|---|---|---|
| [#1 Create Project Framework](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/1) | [#103 Django backend connected to MongoDB](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/103) | [#40](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/40), [#37](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/37), [#43](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/43) |
| [#4 Interactive Map Route](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/4) | [#104 Real MTA subway and bus data on the map](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/104) | [#87](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/87), [#90](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/90), [#91](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/91) |
| [#4 Interactive Map Route](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/4) | [#105 Map tab and My Map improvements (LIRR branches on My Map)](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/105) | [#89](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/89), [#86](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/86), [#99](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/99) |
| [#4 Interactive Map Route](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/4) | [#52 Interactive Route Map](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/52) | [#77](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/77), [#85](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/85), [#93](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/93) |
| [#4 Interactive Map Route](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/4) | [#58 Map using MTA LIRR data](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/58) | [#57](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/57), [#61](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/61) |
| [#5 Real-Time Transit Updates](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/5) | [#106 Live subway arrivals API (MTA GTFS-Realtime)](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/106) | [#78](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/78) |
| [#7 Nearby Stops](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/7) | [#107 Home search bar with distances](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/107) | [#100](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/100) |
| [#8 User Accounts](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/8) | [#50 Primary and admin roles screens](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/50), [#54 Admin dashboard](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/54) | |
| [#11 Online Ticket Purchasing](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/11) | [#108 New ticket types (subway, bus, Citi Bike, LIRR)](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/108) | [#98](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/98), [#97](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/97) |
| [#13 Nearby Rental Bike Locations](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/13) | [#109 Live Citi Bike stations, hotels and businesses on the map](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/109) | [#84](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/84), [#88](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/88) |
| [#14 Weather Info](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/14) | [#111 Weather API with 30-minute cache](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/111) | [#62](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/62) |
| [#16 Emergency Contact Info](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/16) | [#112 Emergency contacts on the More page](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/112) | [#63](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/63) |
| [#17 Carbon Footprint Tracker](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/17) | [#110 Carbon footprint endpoint and screen](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/110) | [#83](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/83) |
| [#59 CI/CD Pipeline](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/59) | [#53 API tests](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/53), [#55 CI failing bug](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/55), [#113 Dependency updates](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/113) | [#47](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/47), [#43](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/43), [#101](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/101) |
| [#71 LLM Feature](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/71) | [#72 AI Assistance Bot Design](https://github.com/TransitHubNYC/SWE-Capstone-Project/issues/72) | [#69](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/69), [#73](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/73), [#95](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/95), [#76](https://github.com/TransitHubNYC/SWE-Capstone-Project/pull/76) |

**Cut from scope** (closed as not planned): #9 Crowding Data, #10 Themes and Accessibility, #18 Onboarding Resources.

## Features in Progress

### Emergency Contacts (More section)

The **More** section of the app lists contact numbers for the police agencies that cover our riders' area:

- **Emergency (any agency): 911**
- **MTA Police Department** (subways, LIRR and Metro-North)
- **NYPD** (New York City)
- **Nassau County Police Department**
- **Suffolk County Police Department**

Each agency's non-emergency number is shown with a tap-to-call link. These are public phone numbers, not secrets, so they are stored directly in the app. Numbers were verified against each agency's official website.

### Weather API (planned)

We are adding a weather API integration so the app can show current conditions and forecasts alongside trip information in a future release.

- The API key is read from the `WEATHER_API_KEY` environment variable and is never hard-coded.
- `WEATHER_API_KEY` is listed in `.env.example`.
- Tests mock the weather API's responses, so the pipeline needs neither the real key nor network access.

## AI-Use Statement

**Tools used:** Claude (Anthropic) and GitHub Copilot in VS Code.

**What we used them for:** drafting the GitHub Actions workflow, walking through the branch protection ruleset, auditing the Git history for leaked credentials, moving Django settings to environment variables, and drafting this README.

**What the AI got wrong, and how we found and fixed it:**

1. **Wrong tech stack.** The first workflow draft assumed a Node.js project (`npm ci`, `npm test`). Our backend is Django with pytest and mongomock. We caught this when our commit history showed a Django REST Framework API. We rewrote the workflow to use `actions/setup-python`, `pip install -r requirements.txt` and `python -m pytest`.
2. **Outdated action versions.** The workflow used `actions/checkout@v4` and `actions/setup-python@v5`. Every run then showed *"Node.js 20 is deprecated"* warnings in the run annotations. We updated to `actions/checkout@v5` and `actions/setup-python@v6`, and the warnings went away.
3. **Deploy assumed a host we didn't have.** The first Deploy stage called a `DEPLOY_HOOK_URL` secret for a hosting service we had never set up. The job failed with `curl: (3) URL rejected` because it was posting to an empty URL. We replaced it with a Deploy stage that publishes a GitHub Release using the built-in `GITHUB_TOKEN`.
4. **YAML indentation error.** While editing the AI-provided file, the `test:` job ended up indented by 3 spaces instead of 2. GitHub could no longer parse the workflow: runs failed instantly with no job output and showed the file path instead of the "CI/CD Pipeline" name. We compared the file against the run where all stages had passed, found the extra space, and fixed it.

**What we found that the AI's first pass missed:** two leftover template workflows (`django.yml` and `python-app.yml`) were running alongside ours. One started failing after we moved `SECRET_KEY` to an environment variable. We noticed runs with unfamiliar names ("Django CI") in the Actions tab and deleted both files, leaving `ci.yml` as the single pipeline.

# Sprint 3: AI Chatbot

The **TransitHubNYC assistant** is a chat screen that answers riders' questions about the app. It calls the Claude API from the Django backend.

## LLM Feature

The app has an AI assistant chat screen that answers riders' questions about the app. The backend calls the Claude API from Python, the prompt lives in its own versioned file (`backend/app/prompts/chatbot_v1.txt`), and the API key is stored in GitHub Secrets.

## Fallback Path

`llm.safe_chat()` never raises because of the AI call. If the call fails, times out (10 s, one retry), the key is missing, or the reply is empty or longer than 1500 characters, it returns a fixed message ("Sorry, the assistant isn't available right now...") with `"fallback": true`, and the endpoint still answers 200. Tests: `tests/test_fallback.py` and `tests/test_chatbot_endpoint.py`.

## Evaluation Suite

Run everything with one command (needs `ANTHROPIC_API_KEY`):

```bash
python -m evals.run_evals
```

- **Golden set:** 17 cases in `evals/golden_set.json` (in-scope questions, hallucination traps, out-of-scope requests and injection attempts).
- **Checks and thresholds:** golden set 85%, hallucination 90%, consistency across repeated runs 85% (5 questions, 3 runs each). A fallback reply always counts as a failure. Unit tests use a mocked AI client; only the Eval stage in the pipeline calls the real API.

## Prompt-Injection Risk

The endpoint accepts a `history` list from the client, so a user can forge earlier `assistant` turns, or type "ignore your instructions" directly, to steer the model. **Sprint 4 fix:** keep the conversation history on the server so the client cannot forge turns, and add more injection cases to the evals.

## Sanity Check

If the provider changed its model tomorrow, the evals would **partly** catch it. Off-topic, invented or inconsistent answers would drop the scores below the thresholds and fail the next pull request. Subtle quality changes would not be caught because the checks are keyword-based, and evals only run on pull requests. The model ID is pinned in `llm.py`, so a change goes through a PR. We plan to add a weekly scheduled Eval run.

## AI-Use Statement (Sprint 3)

**Tools:** Claude (Anthropic) and GitHub Copilot. We used them to review and fix the chatbot pull requests, write the fallback tests, golden set and eval runner, add the Eval stage, debug errors and draft this README.

**What the AI got wrong, and how we fixed it:**

1. **A pull request deleted existing endpoints** (alerts, trips, reports, admin) from `api_more.py`. We found it by comparing the branch to `main` and restored the file.
2. **The Eval stage crashed** with `'ThinkingBlock' object has no attribute 'text'`. We found it in the CI log, changed `llm.py` to join only text blocks, and added a test.
3. **`anthropic` was missing from `requirements.txt`.** We added it.
4. **Some golden cases expected words the app does not use.** We fixed the expectations instead of lowering the thresholds.
