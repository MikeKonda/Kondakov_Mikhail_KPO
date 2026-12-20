import os

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@postgres:5432/payments",
)
RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@rabbitmq:5672/")
PAYMENT_TASKS_QUEUE = os.getenv("PAYMENT_TASKS_QUEUE", "payment_tasks")
PAYMENT_RESULTS_QUEUE = os.getenv("PAYMENT_RESULTS_QUEUE", "payment_results")