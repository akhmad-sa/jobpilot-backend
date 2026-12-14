# JOBPILOT — PROJECT BLUEPRINT
**Version:** 1.0  
**Date:** 29 November 2026  
**Deployment:** Self-hosted VPS  
**Initial Mode:** Personal Job Hunting Assistant  
**Future Mode:** Multi-tenant Career Intelligence SaaS

## 1. Project Vision

JobPilot adalah modular job hunting intelligence platform yang membantu pengguna menemukan pekerjaan relevan, mengevaluasi kecocokan kandidat, memahami persyaratan pekerjaan dan negara tujuan, menyiapkan dokumen lamaran, serta memantau proses aplikasi.

### Initial objective
Membangun asisten job hunting pribadi yang:

1. Mengumpulkan lowongan dari Gmail, email alerts, dan sumber pekerjaan yang ditentukan.
2. Mengekstrak informasi dari job description.
3. Membandingkan persyaratan pekerjaan dengan profil dan CV pengguna.
4. Menghitung job match score secara konsisten.
5. Mengidentifikasi persyaratan bahasa, pendidikan, pengalaman, dan indikasi visa sponsorship.
6. Menyiapkan CV dan cover letter yang relevan.
7. Mengirim notifikasi dan menyediakan application tracker.
8. Meminta persetujuan pengguna sebelum aplikasi dikirim.

### Long-term objective
Mengembangkan JobPilot menjadi layanan SaaS untuk pencari kerja internasional dan career consultants, dengan dukungan multi-user, multi-country, dan multi-tenant.

## 2. Deployment Environment

JobPilot ditempatkan sebagai aplikasi mandiri dan menjadi sibling dari layanan VPS yang sudah tersedia.

```text
/opt/
├── jobpilot/                 # Core backend and services
│   ├── backend/
│   ├── workers/
│   ├── workflows/
│   ├── database/
│   ├── integrations/
│   ├── config/
│   ├── scripts/
│   ├── tests/
│   ├── storage/
│   ├── logs/
│   ├── backups/
│   ├── docker-compose.yml
│   └── .env
│
├── website/
│   └── jobpilot/             # Frontend
│       ├── app/
│       ├── components/
│       ├── lib/
│       ├── public/
│       ├── styles/
│       ├── tests/
│       ├── Dockerfile
│       └── package.json
│
├── mail/                     # Existing Docker Mailserver
│
└── caddy/                    # Existing Caddy reverse proxy
```

The frontend and core should have independent deployment lifecycles. The backend must expose a versioned API, while the frontend communicates with it through the reverse proxy.

## 3. Proposed Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | Next.js + TypeScript | User dashboard |
| Backend API | Python + FastAPI | Business logic and API |
| Database | PostgreSQL | Application data |
| Vector search | pgvector | Semantic matching |
| Workflow | n8n | Scheduled automation |
| AI | Gemini API | Job analysis and document generation |
| Local AI | Ollama, optional | Local inference fallback |
| Email | Gmail API + IMAP OAuth2 | Job email collection |
| Outbound email | Existing Mailserver SMTP | Notifications |
| Reverse proxy | Existing Caddy | HTTPS and routing |
| Deployment | Docker Compose | Service management |

Do not deploy every possible component immediately. Start with the minimum services required for the personal workflow. Redis, dedicated task queues, object storage, analytics, and monitoring can be introduced when usage justifies them.

## 4. Application Architecture

```text
                    INTERNET
                       |
                 Existing Caddy
                       |
              +--------+--------+
              |                 |
         JobPilot Web       JobPilot API
         Next.js            FastAPI
              |                 |
              +--------+--------+
                       |
                Internal Network
                       |
       +---------------+----------------+
       |               |                |
   PostgreSQL         n8n          JobPilot Worker
   + pgvector         Workflow      Background tasks
       |               |                |
       +---------------+----------------+
                       |
              Integration Layer
                       |
        +--------------+---------------+
        |              |               |
     Gmail API       IMAP          Gemini API
        |              |               |
        +--------------+---------------+
                       |
               Job Intelligence
                       |
        +--------------+---------------+
        |              |               |
     Job Parser     Job Matcher    Document Engine
        |              |               |
        +--------------+---------------+
                       |
                Application Tracker
```

### Component responsibilities

**Frontend**
- Candidate dashboard
- Job listings and search
- Match score and explanation
- CV management
- Application tracker
- Settings and integrations

**FastAPI**
- Authentication and authorization
- Candidate profile management
- Job management
- Matching engine interface
- Document generation interface
- Gmail integration management
- Application tracking API

**n8n**
- Scheduled email collection
- Workflow orchestration
- AI task triggering
- Notification dispatch
- Retry and error handling

n8n is an internal automation engine, not the public-facing SaaS API.

**Worker**
- PDF and DOCX processing
- Job description extraction
- Resume parsing
- Matching calculations
- Document generation
- Long-running AI tasks

**PostgreSQL**
- Candidate profiles
- Job records
- Skills and requirements
- Match evaluations
- Applications
- Documents
- Workflow events

## 5. Modular Domain Design

The backend should be divided into independent business modules.

```text
backend/app/
├── main.py
├── core/
│   ├── config.py
│   ├── security.py
│   ├── database.py
│   ├── permissions.py
│   └── logging.py
│
├── modules/
│   ├── identity/
│   ├── candidates/
│   ├── resumes/
│   ├── email_ingestion/
│   ├── job_sources/
│   ├── job_parser/
│   ├── job_intelligence/
│   ├── matching/
│   ├── country_intelligence/
│   ├── documents/
│   ├── applications/
│   ├── notifications/
│   └── audit/
│
├── integrations/
│   ├── gmail/
│   ├── imap/
│   ├── gemini/
│   ├── ollama/
│   └── smtp/
│
└── countries/
    ├── germany/
    ├── finland/
    ├── estonia/
    └── new_zealand/
```

Each module should have its own schemas, services, repositories, API routes, and tests where appropriate.

The country modules must not be embedded directly into the matching engine. They should provide structured country-specific requirements and evidence to it.

## 6. Gmail and IMAP Integration

Initial account: user's own Gmail.

### Preferred collection method
1. Gmail API with OAuth2.
2. IMAP OAuth2 as an alternative or secondary connector.
3. Manual email forwarding as a fallback.

Do not request or store the user's Gmail password.

### Initial email workflow

1. Connect Gmail through OAuth consent.
2. Store refresh tokens encrypted.
3. Read only the configured job-alert labels or folders where possible.
4. Retrieve message metadata and relevant content.
5. Identify job-related messages.
6. Extract job title, company, location, source URL, and job description.
7. Detect duplicates.
8. Store normalized job records.
9. Trigger matching against the candidate profile.
10. Notify the user about relevant opportunities.

### Email security
- Use minimum OAuth scopes.
- Support disconnect and token revocation.
- Encrypt stored credentials.
- Do not log access tokens or full private email content.
- Avoid collecting unrelated personal emails.
- Make email retention configurable.

## 7. Job Intelligence and Matching Engine

The matching engine combines deterministic scoring and AI-assisted semantic analysis.

### Initial scoring model

| Criterion | Weight |
|---|---:|
| Technical skills | 30 |
| Professional experience | 20 |
| Job responsibilities | 10 |
| Visa sponsorship evidence | 15 |
| Language requirements | 10 |
| Education | 5 |
| Compensation | 5 |
| Employer credibility | 5 |
| **Total** | **100** |

### Score interpretation

- 85–100: High priority
- 70–84: Good match
- 55–69: Manual review
- Below 55: Low priority

Mandatory requirements must be handled separately from the weighted score. A missing mandatory requirement may become a hard gate, but unknown information must remain UNKNOWN rather than automatically becoming a failure.

Visa sponsorship must be based on evidence. JobPilot must never infer or invent sponsorship availability.

Every evaluation should record:
- Score
- Matched requirements
- Missing requirements
- Unknown requirements
- Evidence and source URLs
- AI model and prompt version
- Evaluation timestamp

## 8. Candidate Profile and Documents

Initial candidate profile should support:

- Personal and contact information
- Education history
- Professional experience
- Technical skills
- Certifications
- Language proficiency
- Target countries
- Preferred job titles
- Salary expectations
- Work authorization information
- Relocation preferences

### Resume engine

The system should support:
- Multiple CV versions
- PDF and DOCX upload
- Structured resume extraction
- Skills normalization
- Job-specific CV preparation
- Cover letter generation
- Document version history

Generated documents must preserve factual accuracy. The AI must not invent employment history, qualifications, certifications, or language proficiency.

## 9. Application Lifecycle

```text
DISCOVERED
    |
    v
ANALYZED
    |
    v
MATCHED
    |
    v
REVIEWED
    |
    v
PREPARATION
    |
    v
AWAITING_APPROVAL
    |
    v
APPROVED
    |
    v
APPLIED
    |
    v
INTERVIEW / REJECTED / OFFER
```

Initial operation must be human-in-the-loop.

JobPilot prepares the application, but the user reviews and approves it. Actual submission remains manual in the first release.

## 10. Database Design

Initial entities:

- users
- tenants
- candidate_profiles
- resumes
- candidate_skills
- job_sources
- job_listings
- job_requirements
- job_scores
- job_score_evidence
- applications
- generated_documents
- application_events
- email_integrations
- workflow_runs
- audit_logs

For personal MVP, use one tenant and one candidate profile. Nevertheless, user-owned data should carry tenant ownership from the beginning.

A shared job listing may be reused across users in the future. Candidate CVs, personal scores, generated documents, and applications must remain isolated.

When multi-user access is introduced, implement PostgreSQL Row-Level Security (RLS), tenant-aware authorization, and automated cross-tenant isolation tests.

## 11. Country Intelligence Modules

Each country module should maintain structured information about:

- Work authorization and visa pathways
- Language requirements
- Education recognition
- Salary and compensation context
- Occupation requirements
- Relevant official resources

Every rule must include:
- Source URL
- Effective date
- Last verified date
- Version
- Applicability
- Exceptions
- Confidence or evidence status

Country intelligence is an information aid, not a legal or immigration decision.

## 12. Initial Dashboard

The personal dashboard should provide:

1. Total jobs discovered
2. New jobs since last scan
3. High-priority matches
4. Jobs awaiting review
5. Applications in progress
6. Interview invitations
7. Rejected applications
8. Country distribution
9. Skill gap analysis
10. Email integration status

## 13. Security and Operational Requirements

- HTTPS through existing Caddy.
- No public PostgreSQL, n8n, or worker ports.
- Private Docker networks.
- Secrets stored outside Git.
- Encrypted Gmail OAuth tokens.
- Authentication and role-based access.
- Audit logs for important actions.
- Rate limits on public API endpoints.
- Regular database and document backups.
- Restore testing.
- Pinned container image versions.
- Health checks and structured logs.
- Separate development and production configurations.

The JobPilot containers must not disrupt the existing Mailserver or Caddy services. Network names, aliases, and proxy conventions must be discovered from the existing deployment before integration.

## 14. Development Roadmap

### Phase 1 — Foundation
- VPS directory preparation
- Docker network integration
- PostgreSQL setup
- FastAPI skeleton
- Frontend skeleton
- Authentication for personal use
- Configuration and logging
- Database migrations

### Phase 2 — Email Intelligence
- Gmail OAuth2
- IMAP OAuth2 connector
- n8n workflows
- Email classification
- Job extraction
- Duplicate detection
- Job listing dashboard

### Phase 3 — AI Matching
- Candidate profile
- Resume parser
- Skill extraction
- Job matching engine
- Score explanations
- Country intelligence
- Gemini integration

### Phase 4 — Application Assistant
- CV generation
- Cover letter generation
- Document storage
- Approval workflow
- Application tracker
- Telegram/email notifications

### Phase 5 — Private Beta
- Multi-user authentication
- Tenant isolation
- Usage limits
- User onboarding
- Basic subscription architecture
- Pilot with 5–10 users

## 15. Definition of Done — Personal MVP

The first MVP is complete when:

1. Gmail can be connected securely.
2. Job-alert emails can be collected automatically.
3. Job descriptions can be extracted and normalized.
4. Duplicate listings are detected.
5. Jobs can be evaluated against the candidate profile.
6. Each score has an understandable explanation.
7. Germany-specific requirements can be referenced with sources.
8. CV and cover letters can be generated without fabricated facts.
9. Applications can be tracked.
10. User approval is required before submission.
11. Services can restart without losing application data.
12. Database and document backups can be restored successfully.

## 16. Scaling Strategy

**Stage 1 — Personal**
- One user
- One candidate profile
- One Gmail integration
- One VPS
- Shared database service

**Stage 2 — Private Beta**
- Multiple users
- Tenant-aware data
- Per-user Gmail OAuth
- Usage limits
- Tenant isolation tests

**Stage 3 — Public SaaS**
- Subscription management
- Payment gateway
- Background job queue
- Object storage
- Usage metering
- Observability
- Admin and consultant dashboards

**Stage 4 — Scale**
- Separate worker nodes
- Dedicated job collection service
- Redis or another queue broker
- Database connection pooling
- Object storage service
- Horizontal API scaling
- Dedicated monitoring and alerting

The architecture should allow each major module to be separated into an independent service when load or operational needs justify it. Do not begin with microservices.

## 17. Product Principles

- Evidence-based job matching.
- No fabricated CV claims.
- No invented visa sponsorship information.
- Human approval before application submission.
- Privacy-first handling of candidate data.
- Modular country intelligence.
- Reusable job intelligence.
- Transparent AI-generated recommendations.
- Open-source and cost-conscious infrastructure.
- Multi-tenant readiness without premature complexity.
