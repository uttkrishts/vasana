# Health Summary System

An intelligent health assessment summary generation system with ticket-based data ingestion and interactive chat interface.

## Features

- **Ticket-Based Data Ingestion**: Simply enter a ticket number to fetch all related health assessment data
- **Multi-Agent Analysis**: Specialized agents for wellness, behavioral, and physical assessments
- **Few-Shot Learning**: Uses example-based prompts for consistent summary generation
- **Interactive Chat**: Ask follow-up questions about generated summaries
- **Streaming Responses**: Real-time summary generation with streaming support
- **RESTful API**: FastAPI backend with comprehensive endpoints

## Project Structure

```
health-summary-system/
├── backend/
│   ├── api/              # FastAPI routes and endpoints
│   ├── core/             # Core business logic
│   │   ├── agents/       # LangGraph agent implementations
│   │   ├── data/         # Data ingestion and processing
│   │   └── prompts/      # Prompt templates and registry
│   ├── config/           # Configuration management
│   └── utils/            # Utility functions
├── frontend/             # Minimal web interface
├── tests/                # Test suite
└── docs/                 # Documentation
```

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL database access
- OpenAI API key

### Installation

```bash
# Navigate to the project directory
cd health-summary-system

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env

# Edit .env with your credentials
```

### Running the Application

```bash
# Start the backend server
python run.py

# Access the frontend
# Open http://localhost:8000 in your browser

#Start worker
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES
rq worker summary historical --url redis://localhost:6379/0
```

## API Usage

### Generate Summary

```bash
curl -X POST "http://localhost:8000/api/v1/summary/generate" \
  -H "Content-Type: application/json" \
  -d '{"ticket_number": "17969"}'
```

### Chat with Summary

```bash
curl -X POST "http://localhost:8000/api/v1/chat" \
  -H "Content-Type: application/json" \
  -d '{
    "ticket_number": "17969",
    "message": "Can you explain the CPET results in more detail?"
  }'
```

## Architecture

The system follows a supervisor-worker pattern:

1. **Data Ingestion Layer**: Fetches all relevant data from the database
2. **Supervisor Agent**: Orchestrates the analysis workflow
3. **Specialist Workers**:
   - Wellness Insights Agent
   - Behavioral Assessment Agent
   - Physical Assessment Agent
4. **Plan Expert**: Generates comprehensive health plans
5. **API Layer**: Exposes functionality via REST endpoints
6. **Frontend**: Minimal interface for interaction

## Database Schema

The system expects the following tables:
- `tickets`: Patient ticket information
- `vitals`: Body composition, vision, hearing, cardiovascular data
- `xray`: Chest X-ray findings
- `ultrasound`: Ultrasound examination data
- `ultrasound_description`: Detailed ultrasound descriptions
- `peplan_description`: Physical examination plans
- `sum6000`: CPET summary data (INTERPRETATION, AEROBIC FITNESS, EKG SUMMARY)
- `documents`: Lab reports and other documents

## Configuration

Edit `.env` file with your settings:

```env
# Database
DB_HOST=your-db-host
DB_PORT=5432
DB_NAME=vasana
DB_USER=postgres
DB_PASSWORD=your-password
DB_SCHEMA=public

# OpenAI
OPENAI_API_KEY=your-api-key
OPENAI_MODEL_SUPERVISOR=gpt-4.1
OPENAI_MODEL_WORKER=gpt-4.1

# Server
HOST=0.0.0.0
PORT=8000
```

## License

Proprietary - Vasana Team
