"""Start the mock API: `python -m mock_api` (port 8765, or $MOCK_API_PORT)."""

import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("MOCK_API_PORT", "8765"))
    uvicorn.run("mock_api.app:app", host="127.0.0.1", port=port)
