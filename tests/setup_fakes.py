"""Fake Kaneo and Outline servers for `rnfab setup services`, which keep what setup creates in memory."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

KANEO_KEY = "fake-kaneo-key-7f3a"
OUTLINE_KEY = "fake-outline-key-9c1d"
WORKSPACE_ID = "workspace-1"
# What Kaneo gives a new project.
DEFAULT_COLUMNS = ("to-do", "in-progress", "in-review", "done", "backlog")
OUTLINE_READ_PATHS = ("/api/auth.info", "/api/collections.documents", "/api/collections.info", "/api/collections.list")
UUID_TEXT = "6f1c9d52-3b7e-4c1a-9a53-0d2e8f4b{:04d}"


class FakeServer:
    """An HTTP server that answers from `route`, and keeps every request it gets."""

    def __init__(self, key):
        self.key = key
        self.requests = []
        # The query of the request being answered.
        self.query = {}
        # A (method, path) that answers 500 once, then works.
        self.fail_once = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_request(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                path = urlsplit(self.path).path
                fake.query = parse_qs(urlsplit(self.path).query)
                fake.requests.append((method, path))
                if self.headers["Authorization"] != f"Bearer {fake.key}":
                    return self.reply(401, {"message": "unauthorized"})
                if fake.fail_once == (method, path):
                    fake.fail_once = None
                    return self.reply(500, {"message": "broken"})
                self.reply(*fake.route(method, path, body))

            def reply(self, status, payload):
                encoded = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def do_DELETE(self):
                self.handle_request("DELETE")

            def do_GET(self):
                self.handle_request("GET")

            def do_POST(self):
                self.handle_request("POST")

            def do_PUT(self):
                self.handle_request("PUT")

            def log_message(self, *arguments):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def changes(self):
        """Return the requests that change anything. Outline reads with POST, so its read paths are left out."""
        return [r for r in self.requests if r[0] in ("DELETE", "POST", "PUT") and r[1] not in OUTLINE_READ_PATHS]

    def creates(self):
        return [request for request in self.changes() if request[0] == "POST"]

    def deletes(self):
        return [request for request in self.changes() if request[0] == "DELETE"]


class FakeKaneo(FakeServer):
    def __init__(self, projects=(), labels=()):
        super().__init__(KANEO_KEY)
        self.projects = {project["id"]: project for project in projects}
        self.workspaces = {WORKSPACE_ID}
        self.columns = {}
        self.labels = [{"id": f"label-{name}", "name": name, "taskId": None} for name in labels]
        self.created_projects = 0

    def add_project(self, slug, columns):
        project = {"id": f"project-{slug}", "slug": slug, "workspaceId": WORKSPACE_ID}
        self.projects[project["id"]] = project
        self.columns[project["id"]] = []
        for slug_ in columns:
            self.add_column(project["id"], slug_)
        return project

    def add_column(self, project_id, slug):
        column = {"id": f"column-{project_id}-{slug}", "slug": slug, "isFinal": slug == "done"}
        self.columns[project_id].append(column)
        return column

    def ordered(self, project_id):
        return [column["slug"] for column in self.columns[project_id]]

    def route(self, method, path, body):
        if method == "GET" and (match := re.fullmatch(r"/api/project/(.+)", path)):
            project = self.projects.get(match[1])
            return (200, project) if project else (400, {"message": "not found"})
        if method == "GET" and path == "/api/project":
            if self.query.get("workspaceId", [""])[0] not in self.workspaces:
                return 400, {"message": "workspace not found"}
            return 200, list(self.projects.values())
        if method == "POST" and path == "/api/project":
            self.created_projects += 1
            project = {
                "id": f"project-new-{self.created_projects}",
                "slug": body["slug"],
                "workspaceId": body["workspaceId"],
            }
            self.projects[project["id"]] = project
            self.columns[project["id"]] = []
            for slug in DEFAULT_COLUMNS:
                self.add_column(project["id"], slug)
            return 200, project
        if method == "GET" and (match := re.fullmatch(r"/api/column/(.+)", path)):
            columns = [{**column, "position": index} for index, column in enumerate(self.columns[match[1]])]
            return 200, columns
        if method == "POST" and (match := re.fullmatch(r"/api/column/(.+)", path)):
            slug = body["name"].lower().replace(" ", "-")
            column = self.add_column(match[1], slug)
            column["isFinal"] = body["isFinal"]
            return 200, column
        if method == "DELETE" and (match := re.fullmatch(r"/api/column/(.+)", path)):
            for columns in self.columns.values():
                columns[:] = [column for column in columns if column["id"] != match[1]]
            return 200, {}
        if method == "PUT" and (match := re.fullmatch(r"/api/column/reorder/(.+)", path)):
            position = {item["id"]: item["position"] for item in body["columns"]}
            self.columns[match[1]].sort(key=lambda column: position[column["id"]])
            return 200, {}
        if method == "PUT" and (match := re.fullmatch(r"/api/column/(.+)", path)):
            for columns in self.columns.values():
                for column in columns:
                    if column["id"] == match[1]:
                        column["isFinal"] = body["isFinal"]
            return 200, {}
        if method == "GET" and path == f"/api/label/workspace/{WORKSPACE_ID}":
            # A task's copy of a label is listed too, with its task id.
            return 200, [*self.labels, {"id": "copy-feature", "name": "feature", "taskId": "task-1"}]
        if method == "POST" and path == "/api/label":
            label = {"id": f"label-{body['name']}", "name": body["name"], "taskId": None}
            self.labels.append(label)
            return 200, label
        return 404, {"message": "not found"}


class FakeOutline(FakeServer):
    def __init__(self):
        super().__init__(OUTLINE_KEY)
        self.collections = {}
        self.documents = {}

    def add_collection(self, name, titles=()):
        collection = {"id": UUID_TEXT.format(len(self.collections) + 1), "name": name}
        self.collections[collection["id"]] = collection
        self.documents[collection["id"]] = [{"id": f"doc-{title}", "title": title, "children": []} for title in titles]
        return collection

    def route(self, method, path, body):
        if path == "/api/auth.info":
            return 200, {"data": {"user": {"id": "user-1"}}}
        if path == "/api/collections.list":
            return 200, {"data": list(self.collections.values())}
        if path == "/api/collections.info":
            collection = self.collections.get(body["id"])
            return (200, {"data": collection}) if collection else (404, {"error": "not_found"})
        if path == "/api/collections.create":
            collection = self.add_collection(body["name"])
            return 200, {"data": collection}
        if path == "/api/collections.documents":
            return 200, {"data": self.documents[body["id"]]}
        if path == "/api/documents.create":
            document = {"id": f"doc-{body['title']}", "title": body["title"], "children": []}
            self.documents[body["collectionId"]].append(document)
            return 200, {"data": document}
        return 404, {"error": "not_found"}
