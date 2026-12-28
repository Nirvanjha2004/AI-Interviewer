"""Technical words the speech-to-text service should expect in this interview.

Only words from this fixed list are ever sent out. That way a name, phone number or employer
from the resume cannot end up in the speech provider's records.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

MAX_KEY_TERMS = 50  # Deepgram advises 20-50 terms, and allows 500 tokens in total

TECH_TERMS: Tuple[str, ...] = (
    # Languages and frameworks
    "Python", "Java", "JavaScript", "TypeScript", "Golang", "Rust", "Kotlin", "Scala", "Swift",
    "C++", "C#", ".NET", "Ruby on Rails", "PHP", "Laravel", "FastAPI", "Django", "Flask",
    "Spring Boot", "Node.js", "NestJS", "Express.js", "React", "Next.js", "Angular", "Vue",
    "Redux", "Tailwind", "Flutter", "React Native",
    # Data
    "SQL", "PostgreSQL", "Postgres", "MySQL", "SQLite", "MongoDB", "Redis", "Cassandra",
    "DynamoDB", "Elasticsearch", "ClickHouse", "Snowflake", "BigQuery", "Kafka", "RabbitMQ",
    "Celery", "Spark", "Airflow", "Hadoop", "pgvector",
    # Infrastructure
    "Docker", "Kubernetes", "Helm", "Terraform", "Ansible", "Jenkins", "GitHub Actions", "CI/CD",
    "AWS", "GCP", "Azure", "S3", "EC2", "Lambda", "Nginx", "Linux", "Prometheus", "Grafana",
    "Datadog", "OpenTelemetry",
    # Concepts and protocols
    "GraphQL", "gRPC", "REST API", "WebSockets", "WebRTC", "OAuth", "JWT", "Microservices",
    "Distributed Systems", "System Design", "Rate Limiting", "Load Balancing", "Sharding",
    "Idempotency", "Circuit Breaker",
    # Machine learning
    "PyTorch", "TensorFlow", "scikit-learn", "Pandas", "NumPy", "LLM", "RAG", "LangChain",
    "Embeddings", "Transformers", "Fine-tuning",
)

# These are also everyday words, so they count only when written with a capital letter.
_CASE_SENSITIVE = {"Rust", "Swift", "Flask", "React", "Angular", "Spark", "Helm", "Lambda", "RAG", "Pandas"}

# Other ways to write a term.
_ALSO_WRITTEN: Dict[str, Tuple[str, ...]] = {
    "Golang": ("Go lang",),
    "Kubernetes": ("k8s",),
    "Node.js": ("NodeJS",),
    "Next.js": ("NextJS",),
    "Express.js": ("ExpressJS",),
    "WebSockets": ("WebSocket",),
    "Microservices": ("Microservice",),
    "REST API": ("REST APIs", "RESTful"),
    "LLM": ("LLMs",),
    # People say "Postgres" whichever one they write, and the other way round.
    "PostgreSQL": ("Postgres",),
    "Postgres": ("PostgreSQL",),
}


# Said in most technical interviews, and rarely written in a resume. Always expected.
COMMON_TERMS: Tuple[str, ...] = (
    "singly linked list", "doubly linked list", "linked list", "hash map", "binary search tree",
    "binary search", "time complexity", "space complexity", "Big O", "dynamic programming",
    "recursion", "priority queue", "race condition", "deadlock", "mutex", "idempotent",
    "latency", "throughput", "Redis", "Postgres",
)


def with_common_terms(terms) -> List[str]:
    """The terms of this interview first, then the usual ones, up to the limit."""
    return list(dict.fromkeys([*terms, *COMMON_TERMS]))[:MAX_KEY_TERMS]


def _pattern(term: str) -> re.Pattern[str]:
    spellings = "|".join(re.escape(s) for s in (term, *_ALSO_WRITTEN.get(term, ())))
    flags = 0 if term in _CASE_SENSITIVE else re.IGNORECASE
    return re.compile(rf"(?<![A-Za-z0-9])(?:{spellings})(?![A-Za-z0-9+#])", flags)


_PATTERNS = [(term, _pattern(term)) for term in TECH_TERMS]


def find_key_terms(*texts: str) -> List[str]:
    """Known technical terms in the texts, those of the first text first, without repeats."""
    found = [term for text in texts for term, pattern in _PATTERNS if pattern.search(text)]
    return list(dict.fromkeys(found))[:MAX_KEY_TERMS]
