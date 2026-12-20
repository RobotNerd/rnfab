"""Fake Kaneo and Outline servers for `rnfab doctor`, each holding the state doctor reads."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KANEO_KEY = "fake-kaneo-key-7f3a"
OUTLINE_KEY = "fake-outline-key-9c1d"
PROJECT_ID = "project-1"
WORKSPACE_ID = "workspace-1"
COLLECTION_ID = "collection-1"
LABELS = (
    "bug",
    "chore",
    "deferred",
    "docs",
    "epic",
    "feature",
    "follow-up",
    "manual",
    "needs-refinement",
    "refactor",
    "tier-l",
    "tier-m",
    "tier-s",
    "validation",
    "wont-do",
)


class FakeService:
    """An HTTP server that answers from `route`, and refuses any request without the right bearer key."""

    def __init__(self, key, refuse=False):
        self.key = key
        self.refuse = refuse
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_request(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                fake.requests.append((method, self.path.split("?")[0]))
                if fake.refuse or self.headers["Authorization"] != f"Bearer {fake.key}":
                    return self.reply(401, {"message": "unauthorized"})
                status, payload = fake.route(method, self.path.split("?")[0], body)
                self.reply(status, payload)

            def reply(self, status, payload):
                encoded = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def do_GET(self):
                self.handle_request("GET")

            def do_POST(self):
                self.handle_request("POST")

            def log_message(self, *arguments):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class FakeKaneoProject(FakeService):
    def __init__(self, refuse=False):
        super().__init__(KANEO_KEY, refuse)
        self.project = {"id": PROJECT_ID, "slug": "EX", "workspaceId": WORKSPACE_ID}
        self.columns = [
            {"slug": slug, "position": index, "isFinal": slug == "done"}
            for index, slug in enumerate(("to-do", "in-progress", "in-review", "done"))
        ]
        self.labels = list(LABELS)

    def route(self, method, path, body):
        if method == "GET" and path == f"/api/project/{self.project['id']}":
            return 200, self.project
        if method == "GET" and path == f"/api/column/{self.project['id']}":
            return 200, self.columns
        if method == "GET" and path == f"/api/label/workspace/{WORKSPACE_ID}":
            # Each label on a task is also listed as a copy that has a taskId.
            workspace = [{"id": f"label-{name}", "name": name, "taskId": None} for name in self.labels]
            copies = [{"id": f"copy-{name}", "name": name, "taskId": "task-1"} for name in LABELS]
            return 200, workspace + copies
        return 400, {"message": "Workspace ID could not be determined"}


class FakeOutline(FakeService):
    def __init__(self, refuse=False):
        super().__init__(OUTLINE_KEY, refuse)
        self.collection_found = True
        self.tree = [
            {"id": "doc-reports", "title": "reports", "children": []},
            {"id": "doc-spec", "title": "spec", "children": [{"id": "doc-1", "title": "A spec", "children": []}]},
        ]

    def route(self, method, path, body):
        if path == "/api/auth.info":
            return 200, {"data": {"user": {"id": "user-1"}}}
        if path == "/api/collections.info" and body["id"] == COLLECTION_ID and self.collection_found:
            return 200, {"data": {"id": COLLECTION_ID, "name": "ex"}}
        if path == "/api/collections.info":
            return 404, {"error": "not_found"}
        if path == "/api/collections.documents" and body["id"] == COLLECTION_ID:
            return 200, {"data": self.tree}
        return 404, {"error": "not_found"}


def closed_port_url():
    """Return a URL nothing listens on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}"
