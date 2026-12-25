from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from . import models


class StudioFlowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="admin", password="safe-test-password", is_staff=True)
        self.builder = User.objects.create_user(username="builder", password="safe-test-password")
        self.reviewer = User.objects.create_user(username="reviewer", password="safe-test-password")
        self.end_user = User.objects.create_user(username="enduser", password="safe-test-password")
        self.outsider = User.objects.create_user(username="outsider", password="safe-test-password")
        self.workspace = models.Workspace.objects.create(name="Test studio", owner=self.admin)
        for user, role in [(self.admin, "admin"), (self.builder, "builder"), (self.reviewer, "reviewer"), (self.end_user, "user")]:
            models.Membership.objects.create(workspace=self.workspace, user=user, role=role)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def post(self, path, data):
        response = self.client.post(f"/api/v1/{path}/", data, format="json")
        self.assertIn(response.status_code, (200, 201), response.data)
        return response.data

    def make_flow(self):
        workspace = self.workspace.id
        project = self.post("projects", {"workspace": workspace, "name": "Support"})
        dataset = self.post("datasets", {"workspace": workspace, "name": "Handbook"})
        upload = self.client.post("/api/v1/documents/upload/", {
            "workspace": workspace, "dataset": dataset["id"],
            "file": SimpleUploadedFile("sample.txt", b"Support hours are Monday to Friday."),
        }, format="multipart")
        self.assertEqual(upload.status_code, 201, upload.data)
        self.post(f"datasets/{dataset['id']}/index", {})
        prompt = self.post("prompts", {"workspace": workspace, "name": "Answer", "template": "Question: {question}"})
        assistant = self.post("assistants", {"workspace": workspace, "name": "Helper", "prompt": prompt["id"], "dataset": dataset["id"], "retrieval_limit": 3})
        workflow = self.post("workflows", {"workspace": workspace, "name": "Help", "project": project["id"], "assistant": assistant["id"]})
        return dataset, prompt, workflow

    def test_complete_workflow_review_publish_evaluate_and_invalidation(self):
        dataset, prompt, workflow = self.make_flow()
        workflow_id = workflow["id"]
        response = self.client.post(f"/api/v1/workflows/{workflow_id}/publish/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        run = self.post(f"workflows/{workflow_id}/run", {"question": "What are support hours? token=abc123"})
        self.assertIn("[SIMULATED AI RESPONSE]", run["response"])
        self.assertNotIn("abc123", run["question"])
        self.assertIn("Monday", run["response"])
        self.client.force_authenticate(self.reviewer)
        self.post("reviews", {"workspace": self.workspace.id, "run": run["id"], "decision": "approved"})
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.post(f"workflows/{workflow_id}/publish", {})["status"], "published")
        self.client.force_authenticate(self.end_user)
        self.assertEqual(self.client.get(f"/api/v1/workflows/{workflow_id}/").status_code, 200)
        self.assertEqual(self.post(f"workflows/{workflow_id}/run", {"question": "Support hours?"})["simulated"], True)
        self.client.force_authenticate(self.admin)
        evaluation = self.post("evaluations", {"workspace": self.workspace.id, "workflow": workflow_id,
                                                "question": "What are support hours?", "expected_text": "Monday"})
        self.assertEqual(self.post(f"evaluations/{evaluation['id']}/evaluate", {})["last_result"], "passed")
        self.client.patch(f"/api/v1/prompts/{prompt['id']}/", {"template": "New template {question}"}, format="json")
        changed = self.client.get(f"/api/v1/workflows/{workflow_id}/").data
        self.assertEqual(changed["status"], "draft")
        self.assertEqual(changed["revision"], 2)
        self.assertEqual(self.client.post(f"/api/v1/workflows/{workflow_id}/publish/", {}, format="json").status_code, 400)

    def test_roles_and_tenant_isolation(self):
        _, _, workflow = self.make_flow()
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get(f"/api/v1/workflows/{workflow['id']}/").status_code, 404)
        self.client.force_authenticate(self.end_user)
        self.assertEqual(self.client.get(f"/api/v1/workflows/{workflow['id']}/").status_code, 404)
        self.assertEqual(self.client.post("/api/v1/projects/", {"workspace": self.workspace.id, "name": "Forbidden"}, format="json").status_code, 403)
        self.client.force_authenticate(self.builder)
        self.assertEqual(self.client.post(f"/api/v1/workflows/{workflow['id']}/publish/", {}, format="json").status_code, 403)

    def test_rejection_revokes_publication(self):
        _, _, workflow = self.make_flow()
        workflow_id = workflow["id"]
        first = self.post(f"workflows/{workflow_id}/run", {"question": "Support hours?"})
        self.client.force_authenticate(self.reviewer)
        self.post("reviews", {"workspace": self.workspace.id, "run": first["id"], "decision": "approved"})
        self.client.force_authenticate(self.admin)
        self.post(f"workflows/{workflow_id}/publish", {})
        second = self.post(f"workflows/{workflow_id}/run", {"question": "Support hours?"})
        self.client.force_authenticate(self.reviewer)
        self.post("reviews", {"workspace": self.workspace.id, "run": second["id"], "decision": "rejected"})
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(f"/api/v1/workflows/{workflow_id}/").data["status"], "draft")
        self.assertEqual(self.client.post(f"/api/v1/workflows/{workflow_id}/publish/", {}, format="json").status_code, 400)

    def test_cross_workspace_reference_and_invalid_upload(self):
        other = models.Workspace.objects.create(name="Other", owner=self.outsider)
        foreign = models.Dataset.objects.create(workspace=other, created_by=self.outsider, name="Private")
        response = self.client.post("/api/v1/documents/", {"workspace": self.workspace.id, "dataset": foreign.id,
                                                           "name": "No", "content": "No"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("dataset", response.data)
        response = self.client.post("/api/v1/documents/upload/", {
            "workspace": self.workspace.id, "dataset": foreign.id,
            "file": SimpleUploadedFile("bad.exe", b"bad"),
        }, format="multipart")
        self.assertEqual(response.status_code, 400)

    def test_admin_can_remove_members_but_not_owner(self):
        builder_membership = models.Membership.objects.get(workspace=self.workspace, user=self.builder)
        owner_membership = models.Membership.objects.get(workspace=self.workspace, user=self.admin)
        self.assertEqual(self.client.delete(f"/api/v1/memberships/{owner_membership.id}/").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/v1/memberships/{builder_membership.id}/").status_code, 204)
        self.assertTrue(models.AuditLog.objects.filter(resource="Membership", action="removed").exists())

    def test_search_pagination_and_dashboard(self):
        for i in range(22):
            models.Project.objects.create(workspace=self.workspace, created_by=self.admin, name=f"Project {i}")
        response = self.client.get(f"/api/v1/projects/?workspace={self.workspace.id}")
        self.assertEqual(response.data["count"], 22)
        self.assertEqual(len(response.data["results"]), 20)
        self.assertTrue(response.data["next"])
        response = self.client.get("/api/v1/projects/?search=Project%2021")
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(self.client.get("/api/v1/dashboard/").data["workspaces"], 1)

    def test_document_edit_invalidates_index_and_approval(self):
        dataset, _, workflow = self.make_flow()
        document = models.Document.objects.get(dataset_id=dataset["id"])
        result = self.client.patch(f"/api/v1/documents/{document.id}/", {"content": "Changed."}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(models.Dataset.objects.get(pk=dataset["id"]).status, "draft")
        self.assertEqual(models.Chunk.objects.filter(document=document).count(), 0)
        self.assertEqual(self.client.post(f"/api/v1/workflows/{workflow['id']}/run/", {"question": "Changed?"}, format="json").status_code, 400)

    def test_login_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        response = client.post("/api/v1/login/", {"username": "admin", "password": "safe-test-password"}, format="json")
        self.assertEqual(response.status_code, 403)
        token = client.get("/api/v1/csrf/").data["csrfToken"]
        response = client.post("/api/v1/login/", {"username": "admin", "password": "safe-test-password"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)

    @override_settings(CSRF_TRUSTED_ORIGINS=["http://127.0.0.1:5173"])
    def test_development_frontend_origin_is_trusted_but_unknown_origin_is_not(self):
        client = APIClient(enforce_csrf_checks=True)
        token = client.get("/api/v1/csrf/").data["csrfToken"]
        response = client.post("/api/v1/login/", {"username": "admin", "password": "safe-test-password"},
                               format="json", HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="https://untrusted.example")
        self.assertEqual(response.status_code, 403)
        response = client.post("/api/v1/login/", {"username": "admin", "password": "safe-test-password"},
                               format="json", HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="http://127.0.0.1:5173")
        self.assertEqual(response.status_code, 200)
