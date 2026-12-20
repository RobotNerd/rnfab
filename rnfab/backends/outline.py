"""Outline through its REST API. The skills use the Outline MCP tools instead."""

from rnfab.backends.rest import RestClient


class OutlineApi:
    def __init__(self, url, api_key):
        self.client = RestClient("Outline", f"{url.rstrip('/')}/api", api_key)

    def auth_info(self):
        """Return the signed-in user. Fails when the key is refused."""
        return self.client.request("check the API key", "POST", "/auth.info", {})["data"]

    def get_collection(self, collection_id):
        return self.client.request("get the collection", "POST", "/collections.info", {"id": collection_id})["data"]

    def document_tree(self, collection_id):
        """Return the collection's published docs as nested {id, title, children} nodes."""
        body = {"id": collection_id}
        return self.client.request("read the collection's docs", "POST", "/collections.documents", body)["data"]
