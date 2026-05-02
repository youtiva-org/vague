# FastAPI Clean Architecture Project

## Project Structure

```
fastapi_project/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI application entry point
│   ├── config/
│   │   ├── __init__.py
│   │   └── settings.py      # Application configuration
│   ├── core/
│   │   ├── __init__.py
│   │   └── logic.py         # Business logic and services
│   ├── dto/
│   │   ├── __init__.py
│   │   └── schemas.py       # Pydantic models for request/response
│   └── routes/
│       ├── __init__.py
│       └── example.py       # API route handlers
├── Dockerfile               # Docker configuration
├── requirements.txt         # Python dependencies
└── README.md               # Project documentation
``` 