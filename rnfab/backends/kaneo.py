"""Kaneo through its REST API. The skills use the Kaneo MCP tools instead."""

from rnfab.backends.rest import RestClient

# The most the API returns in one page.
TASK_PAGE_SIZE = 100


class KaneoApi:
    def __init__(self, url, api_key):
        self.client = RestClient("Kaneo", f"{url.rstrip('/')}/api", api_key)

    def get_project(self, project_id):
        return self.client.request("get project", "GET", f"/project/{project_id}")

    def list_projects(self, workspace_id):
        return self.client.request("list projects", "GET", "/project", query={"workspaceId": workspace_id})

    def create_project(self, workspace_id, name, slug, icon):
        body = {"icon": icon, "name": name, "slug": slug, "workspaceId": workspace_id}
        return self.client.request("create project", "POST", "/project", body)

    def list_columns(self, project_id):
        return self.client.request("list columns", "GET", f"/column/{project_id}")

    def create_column(self, project_id, name, is_final):
        body = {"isFinal": is_final, "name": name}
        return self.client.request(f"create column {name!r}", "POST", f"/column/{project_id}", body)

    def mark_column_final(self, column_id, name):
        return self.client.request(f"mark column {name!r} final", "PUT", f"/column/{column_id}", {"isFinal": True})

    def delete_column(self, column_id, name):
        return self.client.request(f"delete column {name!r}", "DELETE", f"/column/{column_id}")

    def reorder_columns(self, project_id, column_ids):
        body = {"columns": [{"id": column_id, "position": index} for index, column_id in enumerate(column_ids)]}
        return self.client.request("reorder columns", "PUT", f"/column/reorder/{project_id}", body)

    def list_workspace_labels(self, workspace_id):
        return self.client.request("list labels", "GET", f"/label/workspace/{workspace_id}")

    def create_label(self, workspace_id, name, color):
        body = {"color": color, "name": name, "workspaceId": workspace_id}
        return self.client.request(f"create label {name!r}", "POST", "/label", body)

    def list_tasks(self, project_id, page, related_page):
        query = {"limit": TASK_PAGE_SIZE, "page": page, "relatedPage": related_page}
        return self.client.request("list tasks", "GET", f"/task/tasks/{project_id}", query=query)

    def task_relations(self, task_id):
        return self.client.request("get task relations", "GET", f"/task-relation/{task_id}")

    def task_activity(self, task_id):
        return self.client.request("get task activity", "GET", f"/activity/{task_id}")

    def get_task(self, task_id):
        return self.client.request("get task", "GET", f"/task/{task_id}")

    def set_status(self, task_id, status):
        return self.client.request("set status", "PUT", f"/task/status/{task_id}", {"status": status})

    def add_comment(self, task_id, content):
        return self.client.request("add comment", "POST", f"/comment/{task_id}", {"content": content})

    def create_task(self, project_id, title, description, status):
        body = {"description": description, "priority": "no-priority", "status": status, "title": title}
        return self.client.request("create task", "POST", f"/task/{project_id}", body)

    def task_comments(self, task_id):
        return self.client.request("get comments", "GET", f"/comment/{task_id}")

    def replace_task(self, task, **changes):
        """Send the whole task, as the API requires. Leaving out the description keeps it."""
        fields = ("dueDate", "position", "priority", "projectId", "startDate", "status", "title")
        body = {field: task[field] for field in fields if task.get(field) is not None}
        return self.client.request("update task", "PUT", f"/task/{task['id']}", {**body, **changes})

    def attach_label(self, label_id, task_id):
        return self.client.request("attach label", "PUT", f"/label/{label_id}/task", {"taskId": task_id})

    def create_relation(self, source_task_id, target_task_id, relation_type):
        body = {"relationType": relation_type, "sourceTaskId": source_task_id, "targetTaskId": target_task_id}
        return self.client.request("create relation", "POST", "/task-relation", body)
