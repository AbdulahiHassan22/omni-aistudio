from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register("workspaces", views.WorkspaceViewSet)
router.register("memberships", views.MembershipViewSet)
router.register("projects", views.ProjectViewSet)
router.register("datasets", views.DatasetViewSet)
router.register("documents", views.DocumentViewSet)
router.register("chunks", views.ChunkViewSet)
router.register("prompts", views.PromptViewSet)
router.register("assistants", views.AssistantViewSet)
router.register("workflows", views.WorkflowViewSet)
router.register("runs", views.RunViewSet)
router.register("reviews", views.ReviewViewSet)
router.register("evaluations", views.EvaluationViewSet)
router.register("audit", views.AuditViewSet)
urlpatterns = router.urls
