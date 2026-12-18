# TrueContext — Serverless Document RAG Application

TrueContext is a document question-answering application built around Retrieval-Augmented Generation (RAG). Users upload PDF documents, the application extracts and chunks their content, generates embeddings, stores document metadata and vectors, and answers questions using relevant passages retrieved from the uploaded documents.

The FastAPI backend is deployed as a Docker container image on AWS Lambda. Original PDF files are stored in Amazon S3, while document metadata, text chunks, and vector embeddings are stored in Amazon Aurora PostgreSQL with pgvector.

> **Project status:** The FastAPI backend is deployed and the public Lambda Function URL has been tested successfully with Postman. The Streamlit frontend is currently intended to run locally. This repository describes the implemented TrueContext application; RAGMirror is a separate project and is not part of this codebase.

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Application workflow](#application-workflow)
- [Repository structure](#repository-structure)
- [Database design](#database-design)
- [Configuration](#configuration)
- [Run locally](#run-locally)
- [API reference](#api-reference)
- [Deploy the backend to AWS Lambda](#deploy-the-backend-to-aws-lambda)
- [Testing](#testing)
- [Current implementation decisions](#current-implementation-decisions)
- [Known limitations and security considerations](#known-limitations-and-security-considerations)
- [Troubleshooting notes](#troubleshooting-notes)

---

## Features

- **PDF document management:** Upload, process, list, and delete PDF documents.
- **Document extraction and chunking:** Extract text page by page with `pypdf` and split it into overlapping chunks.
- **Embedding generation:** Generate 1536-dimensional embeddings with OpenAI `text-embedding-3-small`.
- **Vector storage and retrieval:** Store embeddings in PostgreSQL using pgvector and retrieve relevant chunks for a question.
- **Multi-document question answering:** Search across all documents whose processing status is `ready`; clients do not need to select a document ID.
- **Grounded answers:** Generate answers using the retrieved document context, with a fallback when the context does not contain the answer.
- **Source metadata:** Return the source filename, page number, and chunk index alongside the answer.
- **Streamlit interface:** Provides separate pages to manage documents and chat with uploaded documents.
- **Serverless backend deployment:** Package FastAPI as a Lambda container image with Docker and Mangum, publish it to Amazon ECR, and expose it through a Lambda Function URL.

## Architecture

### Cloud architecture

```mermaid
flowchart TD
    Client[Postman / API client / future RAGMirror client]
    URL[Lambda Function URL - HTTPS]
    Lambda[AWS Lambda - FastAPI + Mangum]
    S3[Amazon S3 - original PDF files]
    DB[(Aurora PostgreSQL - pgvector)]
    OpenAI[OpenAI API - embeddings and answer generation]
    ECR[Amazon ECR - private container image]

    Client --> URL --> Lambda
    Lambda --> S3
    Lambda --> DB
    Lambda --> OpenAI
    ECR -. image used by Lambda .-> Lambda
```

### Application architecture

```mermaid
flowchart TD
    UI[Streamlit frontend]
    API[FastAPI application]
    Docs[Document routes]
    Query[Query route]
    S3Service[S3 service]
    DBLayer[PostgreSQL database layer]
    Ingestion[Document ingestion pipeline]
    Retrieval[Retriever / pgvector]
    LLM[OpenAI chat model]
    S3[(Amazon S3)]
    DB[(Aurora PostgreSQL + pgvector)]

    UI --> API
    API --> Docs
    API --> Query
    Docs --> S3Service --> S3
    Docs --> DBLayer --> DB
    Docs --> Ingestion
    Ingestion --> S3Service
    Ingestion --> DBLayer
    Query --> Retrieval --> DB
    Query --> LLM
```

### Deployment flow

```mermaid
flowchart LR
    Code[TrueContext backend source] --> Build[Docker build for linux/amd64]
    Build --> Image[Local Docker image]
    Image --> Tag[Tag with ECR repository URI]
    Tag --> Push[Push image to private ECR]
    Push --> Lambda[AWS Lambda container function]
    Lambda --> FunctionURL[Public HTTPS Function URL]
```

### AWS deployment configuration

The deployed backend uses the following AWS resources and settings:

| Resource | Configuration / purpose |
|---|---|
| AWS Region | `ap-south-1` (Asia Pacific — Mumbai) |
| Amazon ECR | Private repository named `true-context` |
| ECR image tags | `v1` initial image; `v2` includes explicit `/query` and `/query/` route variants |
| AWS Lambda | Function named `true-context-api` |
| Lambda package | Container image, built for `linux/amd64` / `x86_64` |
| Lambda memory | 1024 MB |
| Lambda timeout | 15 minutes |
| Lambda ephemeral storage | 512 MB default |
| Lambda adapter | Mangum |
| API exposure | Lambda Function URL over HTTPS |
| Function URL auth | `NONE` in the current MVP deployment |
| Object storage | Existing Amazon S3 bucket |
| Relational / vector database | Existing Aurora PostgreSQL cluster with pgvector |

The actual Function URL and S3 bucket name are intentionally not published in this README. Configure your own values when deploying.

## Technology stack

| Area | Technology |
|---|---|
| Language | Python |
| Backend framework | FastAPI |
| Frontend | Streamlit |
| Lambda ASGI adapter | Mangum |
| Containerization | Docker |
| Container registry | Amazon ECR |
| Serverless compute | AWS Lambda |
| Object storage | Amazon S3 |
| Database | Amazon Aurora PostgreSQL |
| Vector extension | pgvector |
| Database driver | psycopg 3 |
| RAG / orchestration libraries | LangChain components and `langchain-postgres` |
| PDF extraction | pypdf |
| Text splitting | RecursiveCharacterTextSplitter |
| Embedding model | OpenAI `text-embedding-3-small` |
| Chat model | `gpt-6-luna` (as configured in the application) |
| Configuration | Environment variables loaded locally with python-dotenv |

## Application workflow

### 1. Document ingestion

1. A client uploads a PDF through `POST /documents/upload` using `multipart/form-data`.
2. The backend validates the `.pdf` extension and checks that the uploaded content begins with the PDF magic bytes `%PDF-`.
3. The backend generates a UUID-based S3 object key in the form `documents/{uuid}.pdf` and uploads the original file to S3.
4. Document metadata is inserted into PostgreSQL with status `uploaded`.
5. The client calls `POST /documents/{document_id}/process` to start ingestion.
6. The backend retrieves the document metadata, marks the document as `processing`, and downloads the PDF from S3.
7. `pypdf` extracts text page by page.
8. `RecursiveCharacterTextSplitter` creates chunks with `chunk_size=500` and `chunk_overlap=50`.
9. OpenAI `text-embedding-3-small` creates a 1536-dimensional embedding for each chunk.
10. Chunk text, embeddings, document ID, chunk index, page number, and metadata are stored in `document_chunks`.
11. The document status is changed to `ready`. If processing fails, its status is set to `failed` and an error message is recorded.

### 2. Question answering

1. A client sends a question to `POST /query` or `POST /query/`.
2. FastAPI validates the body using the `QueryRequest` Pydantic model.
3. The RAG pipeline obtains the IDs of all documents with status `ready`.
4. The question is embedded using `text-embedding-3-small`.
5. The vector retriever searches `document_chunks`, filters to the ready document IDs, and retrieves the top 4 chunks across the complete ready-document collection.
6. Retrieved chunk text is assembled into context.
7. The chat model receives the question and retrieved context. The system prompt instructs it to use only the supplied context, avoid inventing facts, and say when the context does not contain the answer. Responses are constrained to 100 words, plain text, without Markdown or lists.
8. The API returns the answer and source metadata.

**Retrieval detail:** `k=4` means four chunks in total across all ready documents, not four chunks per document.

**Conversation behaviour:** Streamlit maintains visible chat history in its session state, but prior turns are not sent to the LLM. Each backend query uses the current question and its retrieved context only.

## Repository structure

The project is organized as follows. This shows the application structure and deployment files; exact local files may vary as the project evolves.

```text
true_context/
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── rag_pipeline.py
│   │
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── documents.py
│   │   └── query.py
│   │
│   └── services/
│       ├── s3_service.py
│       └── rag_service.py
│
├── frontend/
│   ├── streamlit_app.py
│   ├── api.py
│   └── pages/
│       ├── upload_delete.py
│       └── chat.py
│
├── lambda_handler.py
├── Dockerfile
├── requirements.txt
├── requirements-lambda.txt
├── .env
├── .env.example
├── .gitignore
├── .dockerignore
└── README.md
```

### Main file responsibilities

| File | Responsibility |
|---|---|
| `app/main.py` | Creates the FastAPI app, exposes `/health`, and registers the document and query routers. |
| `app/config.py` | Reads OpenAI, database, and AWS/S3 settings from environment variables. |
| `app/database.py` | Provides PostgreSQL connection and document/chunk database operations. |
| `app/rag_pipeline.py` | Coordinates document processing, retrieval, answer generation, and source construction. |
| `app/routes/documents.py` | Implements PDF upload, processing, listing, and deletion endpoints. |
| `app/routes/query.py` | Validates question requests, invokes `ask_question`, and maps errors to HTTP responses. |
| `app/services/s3_service.py` | Wraps S3 upload, download, and delete operations. |
| `app/services/rag_service.py` | Configures LangChain PostgreSQL vector storage and retrieval. |
| `frontend/streamlit_app.py` | Configures the Streamlit application and two-page navigation. |
| `frontend/api.py` | Calls the FastAPI endpoints from Streamlit. |
| `frontend/pages/upload_delete.py` | Implements the Manage Documents page. |
| `frontend/pages/chat.py` | Implements the Chat with Documents page and displays answer sources. |
| `lambda_handler.py` | Wraps the FastAPI ASGI application with Mangum for Lambda invocation. |
| `Dockerfile` | Builds the Python 3.12 Lambda container image. |
| `requirements.txt` | Local development dependencies, including Streamlit. |
| `requirements-lambda.txt` | Backend-only dependencies installed in the Lambda image. |
| `.env.example` | Documents required configuration keys with placeholder values. |
| `.dockerignore` | Excludes local secrets, caches, virtual environments, Git data, and the frontend from the Lambda image build context. |

## Database design

The application uses the existing Aurora PostgreSQL database `demo_rag`. The `vector` extension is enabled for pgvector storage.

### `documents`

Stores the uploaded document metadata and processing state.

| Column | Type | Description |
|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | Document identifier |
| `filename` | `VARCHAR(255) NOT NULL` | Original/sanitized filename |
| `s3_key` | `TEXT UNIQUE` | S3 object key |
| `mime_type` | `VARCHAR(100)` | Uploaded document MIME type |
| `file_size_bytes` | `BIGINT` | Original file size |
| `status` | `VARCHAR(20)` | `uploaded`, `processing`, `ready`, or `failed` |
| `error_message` | `TEXT` | Processing failure details, when present |
| `created_at` | `TIMESTAMP` | Creation timestamp |
| `updated_at` | `TIMESTAMP` | Last update timestamp |

### `document_chunks`

Stores extracted chunk text, its source location, and its vector embedding.

| Column | Type | Description |
|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | Chunk row identifier |
| `document_id` | `BIGINT NOT NULL` | Parent document; foreign key to `documents(id)` with `ON DELETE CASCADE` |
| `chunk_index` | `INT NOT NULL` | Chunk position within its document |
| `page_number` | `INT` | Source PDF page number |
| `content` | `TEXT NOT NULL` | Extracted chunk text |
| `embedding` | `VECTOR(1536) NOT NULL` | OpenAI embedding |
| `metadata` | `JSONB` | Additional chunk metadata; defaults to an empty JSON object |
| `created_at` | `TIMESTAMP` | Creation timestamp |

A unique constraint exists on `(document_id, chunk_index)`. A B-tree index named `idx_document_chunks_document_id` exists on `document_id`. No HNSW or IVFFlat vector index was recorded in the current implementation.

## Configuration

### Local `.env`

Create a local `.env` file from `.env.example` and fill in your own values:

```env
# OpenAI
OPENAI_API_KEY=your-openai-api-key

# Aurora PostgreSQL
DB_HOST=your-aurora-cluster-endpoint
DB_PORT=5432
DB_NAME=demo_rag
DB_USER=your-database-username
DB_PASSWORD=your-database-password

# AWS / S3
AWS_REGION=ap-south-1
S3_BUCKET_NAME=your-existing-s3-bucket-name
```

`DB_HOST` should be the Aurora cluster/writer endpoint, not a hard-coded IP address. Keep the database name as `demo_rag` unless the actual database is deliberately migrated or renamed.

The local `boto3` client uses the standard AWS credential provider chain. Configure local AWS credentials/profile separately (for example, with the AWS CLI); do not put long-lived AWS access keys in the README or commit them to Git.

### Lambda environment variables

Configure these variables in **Lambda → Configuration → Environment variables**:

| Key | Value source |
|---|---|
| `OPENAI_API_KEY` | OpenAI API key |
| `DB_HOST` | Aurora cluster/writer endpoint |
| `DB_PORT` | `5432` |
| `DB_NAME` | `demo_rag` |
| `DB_USER` | Valid Aurora PostgreSQL username |
| `DB_PASSWORD` | Password belonging to `DB_USER` |
| `S3_BUCKET_NAME` | Existing S3 bucket name |

Lambda provides `AWS_REGION` automatically. The application reads it from the environment. Do not configure AWS access key ID or secret access key in Lambda; the Lambda execution role supplies AWS credentials.

**Do not commit `.env`, paste secrets into issues, or bake credentials into the Docker image.** Use `.env.example` only as a placeholder template.

## Run locally

### Prerequisites

- Python 3.12 recommended for alignment with the Lambda image.
- Docker Desktop (needed for container builds).
- AWS CLI configured with an identity that can access the required S3 bucket.
- Access to an Aurora PostgreSQL database with the required schema and pgvector extension.
- An OpenAI API key.

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd true_context
```

### 2. Create and activate a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and replace every placeholder with your local values. Do not commit `.env`.

### 5. Start FastAPI

From the project root, in terminal 1:

```bash
uvicorn app.main:app --reload
```

The local API will be available at `http://127.0.0.1:8000`. Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### 6. Start Streamlit

From the project root, in terminal 2:

```bash
streamlit run frontend/streamlit_app.py
```

Open `http://localhost:8501` in a browser. The Streamlit API client defaults to `http://127.0.0.1:8000`. If you use a different backend address, set `API_BASE_URL` for the Streamlit process.

## API reference

The following routes are registered by the FastAPI application. They are all exposed through the same Lambda Function URL in the current deployment.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Basic application health response |
| `POST` | `/documents/upload` | Upload a PDF (`multipart/form-data`, field name `file`) |
| `GET` | `/documents/` | List uploaded documents and statuses |
| `POST` | `/documents/{document_id}/process` | Extract, chunk, embed, and store a document |
| `DELETE` | `/documents/{document_id}` | Delete document metadata/chunks and its S3 object |
| `POST` | `/query` | Ask a question across all ready documents |
| `POST` | `/query/` | Same query endpoint with trailing slash |

### Health check

```http
GET /health
```

Example response:

```json
{
  "status": "ok",
  "service": "TrueContext"
}
```

### Query documents

```http
POST /query
Content-Type: application/json
```

Request:

```json
{
  "question": "How many Earned, Casual and Sick leave days are provided annually?"
}
```

Example response shape:

```json
{
  "question": "How many Earned, Casual and Sick leave days are provided annually?",
  "answer": "The documents state ...",
  "retrieved_chunks": 4,
  "sources": [
    {
      "filename": "leave_policy.pdf",
      "page_number": 1,
      "chunk_index": 0
    }
  ]
}
```

The answer is generated dynamically; the example text is illustrative. The `sources` field contains source metadata, not the full text of the retrieved passages.

### Postman test

1. Create a `POST` request to `<FUNCTION_URL>/query` (or `<FUNCTION_URL>/query/`).
2. Add header `Content-Type: application/json`.
3. Select **Body → raw → JSON**.
4. Use the query request JSON shown above and click **Send**.

For a deployed environment, replace `<FUNCTION_URL>` with the Lambda Function URL. Do not include credentials in the request unless application-level authentication is added in a future version.

## Deploy the backend to AWS Lambda

The backend is deployed as a Lambda container image. The Streamlit frontend is not included in the Lambda image.

### 1. Build the Lambda image

The provided `Dockerfile` uses the AWS Lambda Python 3.12 base image. It installs `requirements-lambda.txt`, copies the `app/` package and `lambda_handler.py`, and starts `lambda_handler.handler`.

From the project root, build an x86_64-compatible image:

```powershell
docker buildx build --platform linux/amd64 --provenance=false --load -t true-context:v1 .
```

For a later release, use a new tag such as `v2` rather than overwriting the previous release tag.

### 2. Create the private ECR repository

Create a private repository named `true-context` in `ap-south-1`.

The repository URI follows this pattern:

```text
<AWS_ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com/true-context
```

### 3. Authenticate Docker with ECR

PowerShell example:

```powershell
$ACCOUNT_ID = aws sts get-caller-identity --query Account --output text
$REGION = "ap-south-1"
$REGISTRY = "$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com"

aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $REGISTRY
```

The AWS identity used by the CLI needs permission to authenticate and push images to the ECR repository.

### 4. Tag and push the image

```powershell
$REPO_URI = "$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com/true-context"

docker tag true-context:v1 "${REPO_URI}:v1"
docker push "${REPO_URI}:v1"
```

The repository URI ends at `/true-context`. The image URI includes the tag, for example `/true-context:v1`.

### 5. Create or update the Lambda function

Create a Lambda function using the ECR image URI:

```text
<AWS_ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com/true-context:v1
```

Use these settings:

- Function name: `true-context-api`
- Package type: Container image
- Architecture: `x86_64`
- Memory: 1024 MB
- Timeout: 15 minutes
- Ephemeral storage: 512 MB (default)
- Execution role: a role with basic CloudWatch Logs permissions and the S3 permissions below

For a new image release, build and push a new image tag (for example `v2`), then update the Lambda function's container image URI to that tag.

### 6. Lambda execution role — S3 permissions

The Lambda execution role needs permission to perform the S3 operations used by the document service. Scope the policy to the specific bucket and its objects; replace `YOUR_BUCKET_NAME` before applying it.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "BucketAccess",
      "Effect": "Allow",
      "Action": [
        "s3:ListBucket",
        "s3:GetBucketLocation",
        "s3:ListBucketMultipartUploads"
      ],
      "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME"
    },
    {
      "Sid": "DocumentAccess",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:DeleteObject",
        "s3:AbortMultipartUpload",
        "s3:ListMultipartUploadParts"
      ],
      "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME/*"
    }
  ]
}
```

The Lambda execution role provides temporary AWS credentials to boto3. Do not put static AWS credentials in Lambda environment variables.

### 7. Configure Lambda environment variables

Add the variables listed in [Lambda environment variables](#lambda-environment-variables). The actual values must match the Aurora cluster, database user, OpenAI account, and existing S3 bucket.

### 8. Create a Lambda Function URL

The deployed function has a Lambda Function URL configured with auth type `NONE`. It provides a public HTTPS endpoint. The URL is generated by AWS and is not hard-coded into the application.

After creation, verify:

```text
<FUNCTION_URL>/health
```

Then test `POST <FUNCTION_URL>/query` using Postman.

## Testing

The deployed application was manually verified using the following checks:

- `GET /health` returned `{"status":"ok","service":"TrueContext"}`.
- PDF upload and processing were exercised through the Streamlit application during local testing.
- Query requests were sent to the deployed Lambda Function URL through Postman.
- The successful query returned an answer and source metadata.
- Initial deployment issues were diagnosed using Lambda CloudWatch logs and resolved before the successful query test.

Example fictional policy PDFs used for manual RAG testing included:

- `leave_policy.pdf`
- `separation_policy.pdf`
- `dress_code_policy.pdf`

The test documents cover leave entitlements, separation/notice periods, and workplace dress code. They are sample fixtures, not real company policies.

## Current implementation decisions

- One shared retrieval collection is used across all documents with status `ready`.
- The public query contract accepts a question only; it does not accept a `document_id`.
- Retrieval top-k is 4 across the complete ready-document set.
- Chunk size is 500 characters with overlap of 50 characters.
- Embedding dimensionality is 1536.
- The system prompt restricts answer generation to retrieved context and limits output to 100 words in plain text.
- The answer response includes source metadata (filename, page number, chunk index).
- Streaming was considered but not implemented.
- Conversational memory was considered but not implemented.
- The Lambda deployment uses a container image from ECR and Mangum to adapt FastAPI to Lambda.
- The Lambda function runs outside the Aurora VPC; Aurora is reached using its public endpoint.
- No ECS service, EC2 instance, NAT Gateway, or RDS Data API integration is used for this deployment.

## Known limitations and security considerations

> **Important:** The current AWS network and endpoint settings were chosen as an MVP deployment trade-off. They should not be treated as a hardened production configuration for confidential data.

1. **Public database ingress:** Aurora is publicly accessible, and its security group currently allows inbound IPv4 TCP port `5432` from `0.0.0.0/0`. PostgreSQL still requires valid credentials and the application uses TLS (`sslmode=require`), but the database listener is reachable for connection attempts from any IPv4 address. Restrict ingress before using sensitive or production data.
2. **Unauthenticated Function URL:** The Lambda Function URL uses auth type `NONE`. All FastAPI routes behind that Function URL—including document upload, processing, listing, deletion, and querying—are reachable without an application-level API key in the current implementation. Add authentication and authorization before broader use.
3. **Secrets management:** OpenAI and database credentials are currently supplied as Lambda environment variables. Consider moving secrets to AWS Secrets Manager and granting the Lambda role only the required read access. Rotate any credential that may have been exposed.
4. **Synchronous ingestion:** PDF extraction and embedding generation run in the request path. Large PDFs or concurrent ingestion requests can be slow and may hit Lambda execution or request-size limits. Presigned S3 uploads and asynchronous processing can be considered later.
5. **Cross-service deletion:** The current delete flow removes PostgreSQL rows before deleting the S3 object. If S3 deletion fails, the database rows may already be gone while the S3 object remains.
6. **Retrieved text is not in the query response:** The API returns source metadata, not the complete retrieved passage text. A downstream evaluator that needs to score faithfulness or retrieval relevance will need access to the retrieved context through a controlled diagnostic/evaluation interface.
7. **No conversation memory:** Previous user turns are not passed to the LLM. The Streamlit chat history is for display only.
8. **No streaming:** Answers are returned after generation completes.
9. **Vector indexing:** A document ID B-tree index exists, but no HNSW/IVFFlat vector index was recorded. Benchmark before adding one as the corpus grows.
10. **Frontend hosting:** Streamlit is not deployed to AWS; it is run locally and configured to call the backend API.
11. **No automated deployment pipeline:** Docker build, ECR push, and Lambda image update are currently manual steps. GitHub Actions/CI-CD has not been configured.

## Troubleshooting notes

| Symptom | Cause / resolution |
|---|---|
| Function URL `/health` works but query route returns 307 | FastAPI route slash canonicalization. Both `/query` and `/query/` are explicitly registered in the deployed `v2` route. |
| Query returns 422 JSON decode error | Request body was malformed by shell quoting. Use Postman Body → raw → JSON, with a valid JSON object. |
| Query returns generic HTTP 500 | Check CloudWatch logs in the Lambda's region and inspect the traceback. An earlier failure was caused by an incorrect PostgreSQL username/password; correcting Lambda's `DB_USER`/`DB_PASSWORD` resolved it. |
| PostgreSQL authentication failure | Verify the Aurora database username and matching password. The AWS master credentials secret can be inspected in Secrets Manager if managed credentials are enabled. |
| PowerShell output looks truncated | PowerShell may format nested JSON compactly. Use Postman, `$result.answer`, or `ConvertTo-Json -Depth 10` to inspect the full response. |
| CloudWatch logs appear missing | Select region `ap-south-1` and log group `/aws/lambda/true-context-api`. Filter by request ID or log stream. |

Useful CloudWatch log group:

```text
/aws/lambda/true-context-api
```

## Future improvements

These are possible follow-ups, not features currently implemented:

- Add API-key or another application-level authentication mechanism, with separate query and document-administration permissions.
- Restrict Aurora network ingress and move database credentials to Secrets Manager.
- Add an evaluation mode that returns retrieved chunk text for controlled downstream assessment.
- Introduce background document processing for larger PDFs and concurrent ingestion.
- Use presigned S3 uploads for larger documents.
- Add retry/reconciliation for S3 cleanup failures.
- Add automated tests, structured logs, and deployment automation.
- Benchmark vector retrieval and add an appropriate vector index if justified by corpus size and query latency.
- Deploy Streamlit separately if a hosted UI is needed.

## License

No license has been specified in this repository. Add a `LICENSE` file before explicitly granting others permission to reuse or redistribute the code.
