"""Outline through its REST API. The skills use the Outline MCP tools instead."""

from rnfab.backends.rest import RestClient

# The most the API returns in one page.
COLLECTION_PAGE_SIZE = 100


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

    def list_collections(self):
        """Return every collection the key can see."""
        collections, offset = [], 0
        while True:
            body = {"limit": COLLECTION_PAGE_SIZE, "offset": offset}
            page = self.client.request("list the collections", "POST", "/collections.list", body)["data"]
            collections.extend(page)
            if len(page) < COLLECTION_PAGE_SIZE:
                return collections
            offset += COLLECTION_PAGE_SIZE

    def create_collection(self, name):
        return self.client.request(f"create the collection {name!r}", "POST", "/collections.create", {"name": name})[
            "data"
        ]

    def create_document(self, title, text, collection_id):
        """Publish a document at the top of a collection."""
        body = {"collectionId": collection_id, "publish": True, "text": text, "title": title}
        return self.client.request(f"create the doc {title!r}", "POST", "/documents.create", body)["data"]
