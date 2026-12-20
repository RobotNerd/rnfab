"""Fake Kaneo and Outline servers for `rnfab doctor`, each holding the state doctor reads."""

import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KANEO_KEY = "fake-kaneo-key-7f3a"
OUTLINE_KEY = "fake-outline-key-9c1d"
PROJECT_ID = "project-1"
WORKSPACE_ID = "workspace-1"
COLLECTION_ID = "6f1c9d52-3b7e-4c1a-9a53-0d2e8f4b7a10"
UNKNOWN_COLLECTION_ID = "0b7a3e1d-5c2f-4e86-8d19-7a4c6b2f9e03"
# Outline reads an id as a UUID or as a slug, which has only letters, digits, and hyphens.
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SLUG = re.compile(r"^[0-9A-Za-z-]+$")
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


class Raw(str):
    """A body to send as it is, so a test can send text that json.dumps would write differently."""


class FakeService:
    """An HTTP server that answers from `route`, and refuses any request without the right bearer key."""

    def __init__(self, key, refuse=False):
        self.key = key
        self.refuse = refuse
        # A (status, body) that every authorized request gets, in place of its route.
        self.fail_with = None
        # Sends a body shorter than the length it promises, then closes the connection.
        self.cut_off = False
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_request(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                fake.requests.append((method, self.path.split("?")[0]))
                if fake.refuse or self.headers["Authorization"] != f"Bearer {fake.key}":
                    return self.reply(401, {"message": "unauthorized"})
                if fake.fail_with:
                    return self.reply(*fake.fail_with)
                status, payload = fake.route(method, self.path.split("?")[0], body)
                self.reply(status, payload)

            def reply(self, status, payload):
                encoded = payload.encode() if isinstance(payload, Raw) else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded) + (50 if fake.cut_off else 0)))
                self.end_headers()
                self.wfile.write(encoded)
                if fake.cut_off:
                    self.close_connection = True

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
        # Replaces the answer to the workspace's label list.
        self.labels_answer = None

    def route(self, method, path, body):
        if method == "GET" and path == f"/api/project/{self.project['id']}":
            return 200, self.project
        if method == "GET" and path == f"/api/column/{self.project['id']}":
            return 200, self.columns
        if method == "GET" and path == f"/api/label/workspace/{WORKSPACE_ID}":
            # Each label on a task is also listed as a copy that has a taskId.
            if self.labels_answer is not None:
                return 200, self.labels_answer
            workspace = [{"id": f"label-{name}", "name": name, "taskId": None} for name in self.labels]
            copies = [{"id": f"copy-{name}", "name": name, "taskId": "task-1"} for name in LABELS]
            return 200, workspace + copies
        return 400, {"message": "Workspace ID could not be determined"}


class FakeOutline(FakeService):
    def __init__(self, refuse=False):
        super().__init__(OUTLINE_KEY, refuse)
        self.collection_found = True
        # Replaces the answer to collections.info, to give it a shape Outline doesn't.
        self.collection_answer = None
        self.tree = [
            {"id": "doc-reports", "title": "reports", "children": []},
            {"id": "doc-spec", "title": "spec", "children": [{"id": "doc-1", "title": "A spec", "children": []}]},
        ]

    def route(self, method, path, body):
        if path == "/api/auth.info":
            return 200, {"data": {"user": {"id": "user-1"}}}
        if path == "/api/collections.info":
            return self.collection_info(body["id"])
        if path == "/api/collections.documents" and body["id"] == COLLECTION_ID:
            return 200, {"data": self.tree}
        return 404, {"error": "not_found"}

    def collection_info(self, collection_id):
        if not (UUID.match(collection_id) or SLUG.match(collection_id)):
            return 400, {"error": "validation_error", "message": "id: Invalid"}
        if collection_id != COLLECTION_ID or not self.collection_found:
            return 404, {"error": "not_found", "message": "Resource not found"}
        if self.collection_answer is not None:
            return 200, self.collection_answer
        return 200, {"data": {"id": COLLECTION_ID, "name": "ex"}}


def closed_port_url():
    """Return a URL nothing listens on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}"
