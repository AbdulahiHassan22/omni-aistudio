from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.db.models import F, Q, Sum
from django.middleware.csrf import get_token
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from . import models, serializers, services

ADMIN = models.Membership.Role.ADMIN
BUILDER = models.Membership.Role.BUILDER
REVIEWER = models.Membership.Role.REVIEWER
USER = models.Membership.Role.USER


@extend_schema(responses=serializers.CsrfSerializer)
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    return Response({"csrfToken": get_token(request)})


@extend_schema(request=serializers.LoginSerializer, responses=serializers.LoginSerializer)
@api_view(["POST"])
@permission_classes([AllowAny])
def login_view(request):
    SessionAuthentication().enforce_csrf(request)
    user = authenticate(request, username=request.data.get("username", ""), password=request.data.get("password", ""))
    if user is None:
        return Response({"detail": "Invalid username or password."}, status=400)
    login(request, user)
    return Response({"username": user.username})


@extend_schema(request=None, responses=serializers.MessageSerializer)
@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response({"detail": "Signed out."})


@extend_schema(responses=serializers.MeSerializer)
@api_view(["GET"])
def me(request):
    return Response({"id": request.user.id, "username": request.user.username, "can_create_workspace": request.user.is_staff})


@extend_schema(responses=serializers.HealthSerializer)
@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return Response({"status": "ok"})


def has_role(user, workspace, roles):
    return models.Membership.objects.filter(user=user, workspace=workspace, role__in=roles).exists()


def require_role(user, workspace, roles):
    if not has_role(user, workspace, roles):
        raise PermissionDenied("You do not have permission for this action in this workspace.")


def audit(request, obj, action_name):
    workspace = obj if isinstance(obj, models.Workspace) else obj.workspace
    models.AuditLog.objects.create(workspace=workspace, actor=request.user, action=action_name,
                                   resource=obj.__class__.__name__, resource_id=obj.pk)


@extend_schema(responses=serializers.DashboardSerializer)
@api_view(["GET"])
def dashboard(request):
    workspaces = models.Workspace.objects.filter(memberships__user=request.user)
    runs = models.Run.objects.filter(workspace__in=workspaces)
    return Response({
        "workspaces": workspaces.count(),
        "datasets": models.Dataset.objects.filter(workspace__in=workspaces).count(),
        "workflows": models.Workflow.objects.filter(workspace__in=workspaces).count(),
        "published": models.Workflow.objects.filter(workspace__in=workspaces, status="published").count(),
        "runs": runs.count(),
        "estimated_tokens": runs.aggregate(total=Sum("estimated_tokens"))["total"] or 0,
        "cost": "0.00",
        "note": "Usage is estimated; simulated responses incur no provider cost.",
    })


class WorkspaceViewSet(viewsets.ModelViewSet):
    queryset = models.Workspace.objects.all()
    serializer_class = serializers.WorkspaceSerializer
    search_fields = ["name", "description"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return super().get_queryset().filter(memberships__user=self.request.user)

    @transaction.atomic
    def perform_create(self, serializer):
        if not self.request.user.is_staff:
            raise PermissionDenied("Only workspace creators can create a workspace.")
        obj = serializer.save(owner=self.request.user)
        models.Membership.objects.create(workspace=obj, user=self.request.user, role=ADMIN)
        audit(self.request, obj, "created")

    def perform_update(self, serializer):
        require_role(self.request.user, serializer.instance, [ADMIN])
        obj = serializer.save()
        audit(self.request, obj, "updated")


class ScopedViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "head", "options"]
    write_roles = [ADMIN, BUILDER]
    read_roles = [ADMIN, BUILDER, REVIEWER]
    filterset_fields = ["workspace"]

    def get_queryset(self):
        queryset = super().get_queryset().filter(workspace__memberships__user=self.request.user,
                                                  workspace__memberships__role__in=self.read_roles)
        return queryset.distinct()

    @transaction.atomic
    def perform_create(self, serializer):
        workspace = serializer.validated_data["workspace"]
        require_role(self.request.user, workspace, self.write_roles)
        obj = serializer.save(created_by=self.request.user)
        services.invalidate_for(obj)
        audit(self.request, obj, "created")

    @transaction.atomic
    def perform_update(self, serializer):
        obj = serializer.instance
        require_role(self.request.user, obj.workspace, self.write_roles)
        obj = serializer.save()
        services.invalidate_for(obj)
        audit(self.request, obj, "updated")


class MembershipViewSet(ScopedViewSet):
    queryset = models.Membership.objects.select_related("workspace", "user")
    serializer_class = serializers.MembershipSerializer
    write_roles = [ADMIN]
    read_roles = [ADMIN]
    search_fields = ["user__username", "role"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_create(self, serializer):
        require_role(self.request.user, serializer.validated_data["workspace"], [ADMIN])
        obj = serializer.save()
        audit(self.request, obj, "created")

    def perform_update(self, serializer):
        require_role(self.request.user, serializer.instance.workspace, [ADMIN])
        obj = serializer.save()
        audit(self.request, obj, "updated")

    @transaction.atomic
    def perform_destroy(self, instance):
        require_role(self.request.user, instance.workspace, [ADMIN])
        if instance.user_id == instance.workspace.owner_id:
            raise ValidationError({"user": "The workspace owner cannot be removed."})
        audit(self.request, instance, "removed")
        instance.delete()


class ProjectViewSet(ScopedViewSet):
    queryset = models.Project.objects.all()
    serializer_class = serializers.ProjectSerializer
    search_fields = ["name", "description"]
    filterset_fields = ["workspace", "status"]


class DatasetViewSet(ScopedViewSet):
    queryset = models.Dataset.objects.all()
    serializer_class = serializers.DatasetSerializer
    search_fields = ["name", "description"]
    filterset_fields = ["workspace", "status"]

    @extend_schema(request=None, responses=serializers.DatasetSerializer)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def index(self, request, pk=None):
        dataset = self.get_object()
        require_role(request.user, dataset.workspace, [ADMIN, BUILDER])
        documents = list(dataset.documents.all())
        if not documents:
            raise ValidationError({"documents": "Upload at least one document before indexing."})
        for document in documents:
            document.chunks.all().delete()
            parts = [document.content[i:i + 800] for i in range(0, len(document.content), 800)]
            models.Chunk.objects.bulk_create([
                models.Chunk(workspace=dataset.workspace, created_by=request.user, document=document, position=i, content=part)
                for i, part in enumerate(parts)
            ])
            document.status = "indexed"
            document.save(update_fields=["status", "updated_at"])
        dataset.status = "indexed"
        dataset.save(update_fields=["status", "updated_at"])
        services.invalidate_for(dataset)
        audit(request, dataset, "indexed")
        return Response(self.get_serializer(dataset).data)

    @extend_schema(parameters=[OpenApiParameter("q", str, required=True)], responses=serializers.ChunkSerializer(many=True))
    @action(detail=True, methods=["get"])
    def search(self, request, pk=None):
        dataset = self.get_object()
        if dataset.status != "indexed":
            raise ValidationError({"dataset": "Index the dataset before searching."})
        question = request.query_params.get("q", "").strip()
        if not question or len(question) > 5000:
            raise ValidationError({"q": "Enter a search query of 1 to 5000 characters."})
        chunks = services.retrieve(dataset, question, 10)
        return Response(serializers.ChunkSerializer(chunks, many=True, context={"request": request}).data)


class DocumentViewSet(ScopedViewSet):
    queryset = models.Document.objects.all()
    serializer_class = serializers.DocumentSerializer
    search_fields = ["name"]
    filterset_fields = ["workspace", "dataset", "status"]

    @transaction.atomic
    def perform_create(self, serializer):
        super().perform_create(serializer)
        models.Dataset.objects.filter(pk=serializer.instance.dataset_id).update(status="draft")

    @transaction.atomic
    def perform_update(self, serializer):
        previous_dataset = serializer.instance.dataset
        super().perform_update(serializer)
        doc = serializer.instance
        doc.chunks.all().delete()
        doc.status = "uploaded"
        doc.save(update_fields=["status", "updated_at"])
        models.Dataset.objects.filter(pk__in=[previous_dataset.pk, doc.dataset_id]).update(status="draft")
        services.invalidate_for(previous_dataset)

    @extend_schema(request=serializers.UploadSerializer, responses={201: serializers.DocumentSerializer})
    @action(detail=False, methods=["post"])
    def upload(self, request):
        file = request.FILES.get("file")
        if not file or not file.name.lower().endswith((".txt", ".md")):
            raise ValidationError({"file": "Upload a UTF-8 .txt or .md file."})
        if file.size > 100000:
            raise ValidationError({"file": "The maximum file size is 100 KB."})
        try:
            content = file.read().decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError({"file": "File must be UTF-8 encoded."})
        serializer = self.get_serializer(data={"workspace": request.data.get("workspace"), "dataset": request.data.get("dataset"),
                                               "name": file.name, "content": content})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ChunkViewSet(ScopedViewSet):
    queryset = models.Chunk.objects.all()
    serializer_class = serializers.ChunkSerializer
    search_fields = ["content"]
    filterset_fields = ["workspace", "document"]
    http_method_names = ["get", "head", "options"]


class PromptViewSet(ScopedViewSet):
    queryset = models.Prompt.objects.all()
    serializer_class = serializers.PromptSerializer
    search_fields = ["name", "template"]
    filterset_fields = ["workspace", "status"]


class AssistantViewSet(ScopedViewSet):
    queryset = models.Assistant.objects.all()
    serializer_class = serializers.AssistantSerializer
    search_fields = ["name"]


class WorkflowViewSet(ScopedViewSet):
    queryset = models.Workflow.objects.select_related("assistant__dataset", "assistant__prompt", "project")
    serializer_class = serializers.WorkflowSerializer
    read_roles = [ADMIN, BUILDER, REVIEWER, USER]
    search_fields = ["name"]
    filterset_fields = ["workspace", "status", "project"]

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.filter(Q(workspace__memberships__user=self.request.user,
                           workspace__memberships__role__in=[ADMIN, BUILDER, REVIEWER]) |
                         Q(workspace__memberships__user=self.request.user,
                           workspace__memberships__role=USER, status="published")).distinct()

    @transaction.atomic
    def perform_update(self, serializer):
        require_role(self.request.user, serializer.instance.workspace, self.write_roles)
        obj = serializer.save(revision=F("revision") + 1, status="draft", published_at=None)
        audit(self.request, obj, "updated")
        obj.refresh_from_db()

    @extend_schema(request=serializers.RunRequestSerializer, responses={201: serializers.RunSerializer})
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def run(self, request, pk=None):
        workflow = self.get_object()
        require_role(request.user, workflow.workspace, [ADMIN, BUILDER, USER])
        question = request.data.get("question", "")
        if not isinstance(question, str) or not question.strip() or len(question) > 5000:
            raise ValidationError({"question": "Enter a question of 1 to 5000 characters."})
        if workflow.assistant.dataset.status != "indexed":
            raise ValidationError({"dataset": "Index the dataset before running the workflow."})
        answer = services.simulate(workflow, question)
        run = models.Run.objects.create(workspace=workflow.workspace, created_by=request.user, workflow=workflow,
                                        revision=workflow.revision, question=services.redact(question), response=answer,
                                        estimated_tokens=(len(question) + len(answer) + 3) // 4)
        audit(request, run, "executed")
        return Response(serializers.RunSerializer(run).data, status=201)

    @extend_schema(request=None, responses=serializers.WorkflowSerializer)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def publish(self, request, pk=None):
        workflow = models.Workflow.objects.select_for_update().get(pk=self.get_object().pk)
        require_role(request.user, workflow.workspace, [ADMIN])
        latest = models.Review.objects.filter(run__workflow=workflow, run__revision=workflow.revision).order_by("-created_at", "-id").first()
        if not latest or latest.decision != "approved":
            raise ValidationError({"review": "The latest review for this revision must be approved before publishing."})
        if workflow.assistant.dataset.status != "indexed":
            raise ValidationError({"dataset": "Index the dataset before publishing."})
        workflow.status = "published"
        workflow.published_at = timezone.now()
        workflow.save(update_fields=["status", "published_at", "updated_at"])
        audit(request, workflow, "published")
        return Response(self.get_serializer(workflow).data)


class RunViewSet(ScopedViewSet):
    queryset = models.Run.objects.all()
    serializer_class = serializers.RunSerializer
    read_roles = [ADMIN, BUILDER, REVIEWER, USER]
    http_method_names = ["get", "head", "options"]
    search_fields = ["question", "response"]
    filterset_fields = ["workspace", "workflow", "status"]

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.filter(Q(workspace__memberships__user=self.request.user,
                           workspace__memberships__role__in=[ADMIN, BUILDER, REVIEWER]) |
                         Q(workspace__memberships__user=self.request.user,
                           workspace__memberships__role=USER, created_by=self.request.user)).distinct()


class ReviewViewSet(ScopedViewSet):
    queryset = models.Review.objects.all()
    serializer_class = serializers.ReviewSerializer
    write_roles = [ADMIN, REVIEWER]
    search_fields = ["comment", "decision"]
    filterset_fields = ["workspace", "run", "decision"]
    http_method_names = ["get", "post", "head", "options"]

    @transaction.atomic
    def perform_create(self, serializer):
        run = serializer.validated_data["run"]
        require_role(self.request.user, run.workspace, self.write_roles)
        workflow = models.Workflow.objects.select_for_update().get(pk=run.workflow_id)
        if run.revision != workflow.revision:
            raise ValidationError({"run": "This run belongs to an outdated workflow revision."})
        if models.Review.objects.filter(run=run, created_by=self.request.user).exists():
            raise ValidationError({"run": "You have already reviewed this run."})
        super().perform_create(serializer)
        if serializer.instance.decision == "rejected" and workflow.status == "published":
            workflow.status = "draft"
            workflow.published_at = None
            workflow.save(update_fields=["status", "published_at", "updated_at"])
            audit(self.request, workflow, "unpublished")


class EvaluationViewSet(ScopedViewSet):
    queryset = models.Evaluation.objects.all()
    serializer_class = serializers.EvaluationSerializer
    search_fields = ["question", "expected_text"]
    filterset_fields = ["workspace", "workflow", "last_result"]

    def perform_update(self, serializer):
        require_role(self.request.user, serializer.instance.workspace, self.write_roles)
        obj = serializer.save(last_result="pending", last_response="", evaluated_revision=None)
        audit(self.request, obj, "updated")

    @extend_schema(request=None, responses=serializers.EvaluationSerializer)
    @action(detail=True, methods=["post"])
    def evaluate(self, request, pk=None):
        evaluation = self.get_object()
        require_role(request.user, evaluation.workspace, [ADMIN, BUILDER, REVIEWER])
        if evaluation.workflow.assistant.dataset.status != "indexed":
            raise ValidationError({"dataset": "Index the dataset before evaluation."})
        evaluation.last_response = services.simulate(evaluation.workflow, evaluation.question)
        evaluation.last_result = "passed" if evaluation.expected_text.lower() in evaluation.last_response.lower() else "failed"
        evaluation.evaluated_revision = evaluation.workflow.revision
        evaluation.save()
        audit(request, evaluation, "evaluated")
        return Response(self.get_serializer(evaluation).data)


class AuditViewSet(ScopedViewSet):
    queryset = models.AuditLog.objects.all()
    serializer_class = serializers.AuditLogSerializer
    read_roles = [ADMIN]
    http_method_names = ["get", "head", "options"]
    search_fields = ["action", "resource", "actor__username"]
