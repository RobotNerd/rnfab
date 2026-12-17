"""A fake Kaneo REST server that keeps tasks, labels, and relations in memory."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_KEY = "fake-kaneo-key"
PROJECT_ID = "project-1"
WORKSPACE_ID = "workspace-1"
COLUMNS = ["to-do", "in-progress", "in-review", "done"]


class FakeKaneo:
    def __init__(self, tasks, relations=(), labels=(), refuse=False):
        self.tasks = {item["id"]: {"description": "", "labels": [], "title": "", **item} for item in tasks}
        self.relations = list(relations)
        self.activity = {}
        self.labels = [{"id": f"label-{name}", "name": name, "taskId": None} for name in labels]
        self.refuse = refuse
        self.changes = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_request(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                if fake.refuse or self.headers["Authorization"] != f"Bearer {API_KEY}":
                    return self.reply(401, None)
                status, payload = fake.route(method, self.path.split("?")[0], body)
                self.reply(status, payload)

            def reply(self, status, payload):
                encoded = json.dumps(payload).encode() if payload is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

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

    def board_task(self, item):
        return {key: item[key] for key in ("id", "labels", "number", "position", "status", "title")}

    def route(self, method, path, body):
        if method == "GET" and path == f"/api/task/tasks/{PROJECT_ID}":
            columns = [
                {
                    "id": f"column-{slug}",
                    "isFinal": slug == "done",
                    "slug": slug,
                    "tasks": [self.board_task(i) for i in self.tasks.values() if i["status"] == slug],
                }
                for slug in COLUMNS
            ]
            data = {"archivedTasks": [], "columns": columns, "plannedTasks": []}
            return 200, {"data": {**data}, "pagination": {"relatedTotalPages": 1, "totalPages": 1}}
        if method == "GET" and path == f"/api/label/workspace/{WORKSPACE_ID}":
            return 200, self.labels
        if match := re.fullmatch(r"/api/task-relation/(.+)", path):
            related = [r for r in self.relations if match[1] in (r["sourceTaskId"], r["targetTaskId"])]
            return 200, [
                {**r, "sourceTask": self.summary(r["sourceTaskId"]), "targetTask": self.summary(r["targetTaskId"])}
                for r in related
            ]
        if method == "GET" and (match := re.fullmatch(r"/api/activity/(.+)", path)):
            return 200, self.activity.get(match[1], [])
        if method == "GET" and (match := re.fullmatch(r"/api/task/([^/]+)", path)):
            return 200, self.tasks[match[1]]
        if method == "GET" and (match := re.fullmatch(r"/api/comment/(.+)", path)):
            return 200, [
                {"content": text}
                for kind, task_id, text, *_ in self.changes
                if kind == "comment" and task_id == match[1]
            ]
        if method == "PUT" and (match := re.fullmatch(r"/api/task/([^/]+)", path)):
            self.tasks[match[1]].update(body)
            self.changes.append(("replace", match[1], body))
            return 200, self.tasks[match[1]]
        if method == "PUT" and (match := re.fullmatch(r"/api/task/status/(.+)", path)):
            self.tasks[match[1]]["status"] = body["status"]
            self.changes.append(("status", match[1], body["status"]))
            return 200, self.tasks[match[1]]
        if method == "POST" and (match := re.fullmatch(r"/api/comment/(.+)", path)):
            self.changes.append(("comment", match[1], body["content"]))
            return 200, {}
        if method == "PUT" and (match := re.fullmatch(r"/api/label/(.+)/task", path)):
            label = next(item for item in self.labels if item["id"] == match[1])
            self.tasks[body["taskId"]]["labels"].append({"id": label["id"], "name": label["name"]})
            self.changes.append(("label", body["taskId"], label["name"]))
            return 200, label
        if method == "POST" and path == "/api/task-relation":
            self.relations.append(body)
            self.changes.append(("relation", body["sourceTaskId"], body["relationType"], body["targetTaskId"]))
            return 200, body
        if method == "POST" and path == f"/api/task/{PROJECT_ID}":
            number = max(item["number"] for item in self.tasks.values()) + 1
            created = {"id": f"task-{number}", "labels": [], "number": number, "position": 0, **body}
            self.tasks[created["id"]] = created
            self.changes.append(("create", created["id"], body["title"]))
            return 200, created
        return 404, None

    def summary(self, task_id):
        task = self.tasks[task_id]
        return {"isCompleted": task["status"] == "done", "number": task["number"], "status": task["status"]}
