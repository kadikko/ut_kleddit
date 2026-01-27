from prometheus_client import Counter, Histogram, Gauge

# HTTP request metrics
REQUEST_COUNT = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "endpoint"]
)

ERROR_COUNT = Counter("http_errors_total", "Total HTTP errors", ["method", "endpoint"])

REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds", "Latency of HTTP requests", ["method", "endpoint"]
)

# Application-level metrics
POST_COUNT = Counter("posts_created_total", "Total number of posts created")

USER_COUNT = Counter("users_registered_total", "Total number of registered users")

# WebSocket metrics
WEBSOCKET_CONNECTIONS = Gauge(
    "websocket_connections_active", "Number of active WebSocket connections"
)
