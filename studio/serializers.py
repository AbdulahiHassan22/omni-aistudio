from django.contrib.auth import get_user_model
from rest_framework import serializers
from . import models


class WorkspaceSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = models.Workspace
        fields = ["id", "name", "description", "owner", "role", "created_at", "updated_at"]
        read_only_fields = ["owner", "created_at", "updated_at"]

    def get_role(self, obj) -> str:
        member = obj.memberships.filter(user=self.context["request"].user).first()
        return member.role if member else None


class RecordSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        workspace = attrs.get("workspace", getattr(self.instance, "workspace", None))
        if self.instance and workspace != self.instance.workspace:
            raise serializers.ValidationError({"workspace": "A record cannot be moved to another workspace."})
        if workspace:
            for name, value in attrs.items():
                if hasattr(value, "workspace_id") and value.workspace_id != workspace.id:
                    raise serializers.ValidationError({name: "Select a record from the same workspace."})
        return attrs


class ProjectSerializer(RecordSerializer):
    class Meta:
        model = models.Project
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at"]


class DatasetSerializer(RecordSerializer):
    class Meta:
        model = models.Dataset
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at", "status"]


class DocumentSerializer(RecordSerializer):
    class Meta:
        model = models.Document
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at", "status"]


class ChunkSerializer(RecordSerializer):
    class Meta:
        model = models.Chunk
        fields = "__all__"


class PromptSerializer(RecordSerializer):
    class Meta:
        model = models.Prompt
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at"]


class AssistantSerializer(RecordSerializer):
    def validate_retrieval_limit(self, value):
        if not 1 <= value <= 10:
            raise serializers.ValidationError("Choose a value between 1 and 10.")
        return value

    class Meta:
        model = models.Assistant
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at"]


class WorkflowSerializer(RecordSerializer):
    class Meta:
        model = models.Workflow
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at", "status", "revision", "published_at"]


class RunSerializer(RecordSerializer):
    class Meta:
        model = models.Run
        fields = "__all__"


class ReviewSerializer(RecordSerializer):
    def validate(self, attrs):
        attrs = super().validate(attrs)
        if models.Review.objects.filter(run=attrs["run"], created_by=self.context["request"].user).exists():
            raise serializers.ValidationError({"run": "You have already reviewed this run."})
        return attrs

    class Meta:
        model = models.Review
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at"]


class EvaluationSerializer(RecordSerializer):
    class Meta:
        model = models.Evaluation
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at", "last_result", "last_response", "evaluated_revision"]


class MembershipSerializer(serializers.ModelSerializer):
    username = serializers.SlugRelatedField(slug_field="username", queryset=get_user_model().objects.filter(is_active=True), source="user")

    class Meta:
        model = models.Membership
        fields = ["id", "workspace", "username", "role", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs):
        if self.instance and (attrs.get("workspace", self.instance.workspace) != self.instance.workspace or
                              attrs.get("user", self.instance.user) != self.instance.user):
            raise serializers.ValidationError("A membership cannot be moved or reassigned.")
        workspace = attrs.get("workspace", getattr(self.instance, "workspace", None))
        user = attrs.get("user", getattr(self.instance, "user", None))
        role = attrs.get("role", getattr(self.instance, "role", None))
        if workspace and user == workspace.owner and role != models.Membership.Role.ADMIN:
            raise serializers.ValidationError({"role": "The workspace owner must remain an admin."})
        return attrs


class AuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = models.AuditLog
        fields = "__all__"


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)


class MessageSerializer(serializers.Serializer):
    detail = serializers.CharField()


class CsrfSerializer(serializers.Serializer):
    csrfToken = serializers.CharField()


class MeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    can_create_workspace = serializers.BooleanField()


class HealthSerializer(serializers.Serializer):
    status = serializers.CharField()


class DashboardSerializer(serializers.Serializer):
    workspaces = serializers.IntegerField()
    datasets = serializers.IntegerField()
    workflows = serializers.IntegerField()
    published = serializers.IntegerField()
    runs = serializers.IntegerField()
    estimated_tokens = serializers.IntegerField()
    cost = serializers.CharField()
    note = serializers.CharField()


class RunRequestSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=5000)


class UploadSerializer(serializers.Serializer):
    workspace = serializers.IntegerField()
    dataset = serializers.IntegerField()
    file = serializers.FileField()
