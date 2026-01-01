# Health Summary System Architecture

## Overview

The Health Summary System is a multi-agent AI system that generates comprehensive clinical summaries from patient health assessment data. It uses a ticket-based data ingestion approach and employs specialized AI agents for different assessment categories.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                        Frontend UI                          │
│  (Ticket Input → Validation → Summary Display → Chat)       │
└────────────────────┬────────────────────────────────────────┘
                     │ HTTP/REST API
┌────────────────────▼────────────────────────────────────────┐
│                      FastAPI Backend                        │
│  ┌──────────────────────────────────────────────────────┐   │
│  │              API Routes (/api/v1)                    │   │
│  │  - /summary/generate  - /summary/stream              │   │
│  │  - /chat              - /tickets/{id}/validate       │   │
│  └──────────────┬───────────────────────────────────────┘   │
│                 │                                           │
│  ┌──────────────▼───────────────────────────────────────┐   │
│  │          Orchestrator Layer                          │   │
│  │  - Coordinates data flow                             │   │
│  │  - Manages agent execution                           │   │
│  └──────────────┬───────────────────────────────────────┘   │
└─────────────────┼───────────────────────────────────────────┘
                  │
    ┌─────────────┼─────────────┐
    │             │             │
┌───▼───┐     ┌───▼───┐     ┌───▼───┐
│ Data  │     │Agents │     │Config │
│ Layer │     │ Layer │     │ Layer │
└───────┘     └───────┘     └───────┘
```

## Component Details

### 1. Data Layer

**Purpose**: Fetch and transform patient data from the database.

**Components**:

#### a. Data Ingestion Pipeline (`backend/core/data/ingestion.py`)
- Connects to PostgreSQL database
- Validates ticket existence
- Fetches data from multiple tables:
  - `tickets`, `vitals`, `xray`, `ultrasound`
  - `ultrasound_description`, `peplan_description`
  - `sum6000` (CPET data), `documents` (labs)
- Returns structured data dictionary

#### b. CPET Matrix Builder (`backend/core/data/cpet_matrix.py`)
- Builds CPET metrics matrix from SUM tables (SUM0000, SUM3000, SUM4000)
- Resolves database placeholders (e.g., `__SUM3000_1060_v2__`)
- Generates structured metrics for VO2, heart rate, blood pressure, etc.

#### c. Data Formatter (`backend/core/data/formatter.py`)
- Converts raw database data into assessment items
- Structures data by assessment type (wellness, behavior, physical)
- Prepares JSON payloads for agent processing

**Data Flow**:
```
Ticket Number → Ingestion → Raw Data → Formatter → Assessment Items
```

### 2. Agents Layer

**Purpose**: Specialized AI agents for analyzing different assessment types.

**Architecture Pattern**: Supervisor-Worker Pattern

#### a. Supervisor Agent (`backend/core/agents/supervisor.py`)
- Orchestrates workflow
- Routes assessments to appropriate workers
- Collects results from all workers
- Sends consolidated data to Plan Expert
- Uses LangGraph for workflow management

#### b. Worker Agents (`backend/core/agents/workers.py`)

**Wellness Worker**:
- Analyzes wellness assessments (sleep, happiness, quality of life)
- Identifies patterns and risk factors
- Provides wellness insights

**Behavior Worker**:
- Analyzes behavioral assessments (stress, anxiety, social support)
- Identifies behavioral patterns
- Recommends behavioral interventions

**Physical Worker**:
- Analyzes physical assessments (vitals, imaging, CPET)
- Interprets body composition, cardiovascular data
- Provides CPET risk stratification (LOW/MILD/MODERATE/HIGH)
- Analyzes X-ray and ultrasound findings

#### c. Plan Expert Agent
- Receives outputs from all workers
- Generates comprehensive clinical summary
- Uses few-shot learning with example summaries
- Produces clinician-ready documentation

**Agent Communication Flow**:
```
Supervisor → Wellness Worker    ┐
          → Behavior Worker     ├→ Collect Results → Plan Expert → Final Summary
          → Physical Worker     ┘
```

### 3. Prompts System

**Purpose**: Provide consistent, high-quality prompts for agents.

**Components**:

#### Few-Shot Learning (`backend/core/prompts/templates.py`)
- Contains 3 example clinical summaries
- Demonstrates desired output format
- Ensures consistency in summary generation

#### Prompt Templates
- **Supervisor Prompt**: Orchestration instructions
- **Worker Prompts**: Specialized analysis instructions
- **Plan Expert Prompt**: Clinical summary generation with examples

**Key Features**:
- Clinical terminology guidance
- Output format specifications
- Risk stratification guidelines
- Training recommendation templates

### 4. API Layer

**Purpose**: Expose system functionality via REST endpoints.

**Endpoints**:

#### POST `/api/v1/summary/generate`
- Generate complete clinical summary
- Input: `{ "ticket_number": 17969 }`
- Output: Complete clinical summary text

#### POST `/api/v1/summary/stream`
- Stream summary generation with progress updates
- Uses Server-Sent Events (SSE)
- Real-time status updates

#### POST `/api/v1/chat`
- Interactive Q&A about summaries
- Input: ticket number, message, context
- Future: Conversation history support

#### GET `/api/v1/tickets/{ticket_number}/validate`
- Validate ticket before processing
- Checks for all required data

### 5. Frontend

**Purpose**: Minimal web interface for system interaction.

**Features**:
- Ticket number input and validation
- Summary generation with loading states
- Copy and download functionality
- Chat interface for follow-up questions
- Responsive design

**Technology**: Vanilla JavaScript, CSS3, HTML5

### 6. Configuration Layer

**Purpose**: Centralized configuration management.

**Settings Categories**:

#### Database Settings
- Connection parameters
- Schema configuration
- Connection pooling

#### OpenAI Settings
- API key management
- Model selection (supervisor vs. worker)
- Temperature and concurrency settings

#### Server Settings
- Host and port configuration
- CORS settings
- Debug mode

**Implementation**: Pydantic Settings with environment variable loading

## Data Flow Example

### Complete Summary Generation Flow

```
1. User Input
   └─> Ticket Number: 17969

2. API Request
   └─> POST /api/v1/summary/generate

3. Orchestrator
   ├─> Fetch ticket data (DataIngestionPipeline)
   │   ├─> Validate ticket
   │   ├─> Fetch vitals
   │   ├─> Fetch X-ray
   │   ├─> Fetch ultrasound + descriptions
   │   ├─> Fetch CPET summary
   │   ├─> Build CPET matrix
   │   └─> Fetch lab documents
   │
   ├─> Format data (DataFormatter)
   │   └─> Convert to assessment items
   │
   └─> Execute supervisor agent
       ├─> Route to Wellness Worker
       │   └─> Analyze wellness data
       ├─> Route to Behavior Worker
       │   └─> Analyze behavioral data
       ├─> Route to Physical Worker
       │   └─> Analyze vitals, imaging, CPET
       └─> Route to Plan Expert
           └─> Generate clinical summary

4. Response
   └─> Complete clinical summary text
```

## Key Design Decisions

### 1. Ticket-Based Ingestion
**Why**: Simplifies user experience - just enter ticket number
**How**: Automatic data fetching from all related tables

### 2. Multi-Agent Architecture
**Why**: Specialized expertise for different assessment types
**How**: Separate agents with domain-specific prompts

### 3. Few-Shot Learning
**Why**: Ensures consistent, high-quality clinical summaries
**How**: Provide example summaries in Plan Expert prompt

### 4. Supervisor-Worker Pattern
**Why**: Flexible, scalable orchestration
**How**: LangGraph-based workflow management

### 5. Streaming Support
**Why**: Better UX for long-running operations
**How**: Server-Sent Events for progress updates

## Scalability Considerations

### Current Implementation
- Single supervisor instance
- Concurrent worker execution (configurable limit)
- Synchronous database queries

### Future Improvements
1. **Database Layer**
   - Connection pooling
   - Async database queries
   - Query caching

2. **Agent Layer**
   - Agent result caching
   - Parallel supervisor instances
   - Distributed task queue

3. **API Layer**
   - Rate limiting
   - Authentication/authorization
   - Request caching

## Security Considerations

### Current
- Environment variable configuration
- Read-only database connections
- CORS configuration

### Recommended
1. API authentication (JWT tokens)
2. Rate limiting per user
3. Input validation and sanitization
4. Database connection encryption
5. Secrets management (e.g., AWS Secrets Manager)
6. Audit logging

## Testing Strategy

### Unit Tests
- Data ingestion functions
- Data formatters
- CPET matrix builder
- Configuration validation

### Integration Tests
- API endpoints
- Database connectivity
- Agent execution

### End-to-End Tests
- Complete summary generation flow
- Error handling scenarios
- Validation edge cases

## Monitoring & Logging

### Current Implementation
- Python logging to console and file
- Request/response logging in FastAPI

### Recommended Additions
1. Structured logging (JSON format)
2. Log aggregation (e.g., ELK stack)
3. Performance metrics (e.g., Prometheus)
4. Error tracking (e.g., Sentry)
5. API analytics

## Deployment

### Development
```bash
python run.py
```

### Production Recommendations
1. **Application Server**: Gunicorn with Uvicorn workers
2. **Reverse Proxy**: Nginx
3. **Process Manager**: Systemd or Docker
4. **Environment**: Virtual environment or container
5. **Database**: PostgreSQL with connection pooling

### Docker Deployment
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## Performance Optimization

### Database Queries
- Use connection pooling
- Implement query result caching
- Optimize JOIN queries with indexes

### Agent Execution
- Configure worker concurrency based on OpenAI rate limits
- Cache agent responses for identical inputs
- Implement request debouncing

### API Response
- Implement response caching
- Use compression (gzip)
- Optimize JSON serialization

## Future Enhancements

1. **Conversation Memory**: Store chat history per ticket
2. **Export Formats**: PDF, DOCX export options
3. **Batch Processing**: Generate summaries for multiple tickets
4. **Summary Versioning**: Track summary revisions
5. **Custom Prompts**: Allow customization of output format
6. **Multi-language**: Support for multiple languages
7. **Advanced Analytics**: Summary quality metrics
8. **Integration**: HL7/FHIR integration for EHR systems
