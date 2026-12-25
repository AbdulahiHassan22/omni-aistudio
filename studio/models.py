from django.conf import settings
from django.db import models


class Timestamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]


class Workspace(Timestamped):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True, max_length=2000)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_workspaces")

    def __str__(self):
        return self.name


class Membership(Timestamped):
    class Role(models.TextChoices):
        ADMIN = "admin", "Workspace Admin"
        BUILDER = "builder", "Builder"
        REVIEWER = "reviewer", "Reviewer"
        USER = "user", "End User"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=12, choices=Role.choices)

    class Meta(Timestamped.Meta):
        constraints = [models.UniqueConstraint(fields=["workspace", "user"], name="unique_workspace_member")]
        indexes = [models.Index(fields=["user", "workspace"])]


class WorkspaceRecord(Timestamped):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="%(class)s_created")

    class Meta:
        abstract = True


class Project(WorkspaceRecord):
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, max_length=2000)
    status = models.CharField(max_length=16, choices=[("active", "Active"), ("archived", "Archived")], default="active")

    class Meta(Timestamped.Meta):
        constraints = [models.UniqueConstraint(fields=["workspace", "name"], name="unique_project_name")]


class Dataset(WorkspaceRecord):
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, max_length=2000)
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("indexed", "Indexed")], default="draft")

    class Meta(Timestamped.Meta):
        constraints = [models.UniqueConstraint(fields=["workspace", "name"], name="unique_dataset_name")]


class Document(WorkspaceRecord):
    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="documents")
    name = models.CharField(max_length=200)
    content = models.TextField(max_length=100000)
    status = models.CharField(max_length=16, choices=[("uploaded", "Uploaded"), ("indexed", "Indexed")], default="uploaded")


class Chunk(WorkspaceRecord):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="chunks")
    position = models.PositiveIntegerField()
    content = models.TextField()

    class Meta(Timestamped.Meta):
        constraints = [models.UniqueConstraint(fields=["document", "position"], name="unique_chunk_position")]


class Prompt(WorkspaceRecord):
    name = models.CharField(max_length=120)
    template = models.TextField(max_length=10000)
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("active", "Active")], default="draft")


class Assistant(WorkspaceRecord):
    name = models.CharField(max_length=120)
    prompt = models.ForeignKey(Prompt, on_delete=models.PROTECT, related_name="assistants")
    dataset = models.ForeignKey(Dataset, on_delete=models.PROTECT, related_name="assistants")
    retrieval_limit = models.PositiveSmallIntegerField(default=3)


class Workflow(WorkspaceRecord):
    name = models.CharField(max_length=120)
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="workflows")
    assistant = models.ForeignKey(Assistant, on_delete=models.PROTECT, related_name="workflows")
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("published", "Published")], default="draft")
    revision = models.PositiveIntegerField(default=1)
    published_at = models.DateTimeField(null=True, blank=True)


class Run(WorkspaceRecord):
    workflow = models.ForeignKey(Workflow, on_delete=models.PROTECT, related_name="runs")
    revision = models.PositiveIntegerField()
    question = models.TextField(max_length=5000)
    response = models.TextField()
    status = models.CharField(max_length=16, default="completed")
    simulated = models.BooleanField(default=True)
    estimated_tokens = models.PositiveIntegerField(default=0)


class Review(WorkspaceRecord):
    run = models.ForeignKey(Run, on_delete=models.PROTECT, related_name="reviews")
    decision = models.CharField(max_length=16, choices=[("approved", "Approved"), ("rejected", "Rejected")])
    comment = models.TextField(blank=True, max_length=2000)

    class Meta(Timestamped.Meta):
        constraints = [models.UniqueConstraint(fields=["run", "created_by"], name="unique_reviewer_run")]


class Evaluation(WorkspaceRecord):
    workflow = models.ForeignKey(Workflow, on_delete=models.PROTECT, related_name="evaluations")
    question = models.TextField(max_length=5000)
    expected_text = models.CharField(max_length=500)
    last_result = models.CharField(max_length=16, choices=[("pending", "Pending"), ("passed", "Passed"), ("failed", "Failed")], default="pending")
    last_response = models.TextField(blank=True)
    evaluated_revision = models.PositiveIntegerField(null=True, blank=True)


class AuditLog(Timestamped):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=80)
    resource = models.CharField(max_length=80)
    resource_id = models.PositiveBigIntegerField()

    class Meta(Timestamped.Meta):
        indexes = [models.Index(fields=["workspace", "-created_at"])]
