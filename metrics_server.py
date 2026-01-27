import time

from prometheus_client import start_http_server

# Import metrics to ensure they're registered in the default registry
from metrics import (
    REQUEST_COUNT,
    ERROR_COUNT,
    REQUEST_LATENCY,
    POST_COUNT,
    USER_COUNT,
    WEBSOCKET_CONNECTIONS,
)


def start_metrics_server():
    # Expose metrics on port 9000
    # All metrics imported above will be automatically included
    start_http_server(9000)

    # Keep server running
    while True:
        time.sleep(1)


if __name__ == "__main__":
    start_metrics_server()
