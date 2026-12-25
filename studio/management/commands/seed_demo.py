import os
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from studio import models


class Command(BaseCommand):
    help = "Create fictional demo users and records (development only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data can only be seeded when DEBUG=1.")
        password = os.getenv("DEMO_PASSWORD")
        if not password or len(password) < 12:
            raise CommandError("Set DEMO_PASSWORD to at least 12 characters.")
        User = get_user_model()
        users = {}
        for username in ("demo_admin", "demo_builder", "demo_reviewer", "demo_user"):
            user, created = User.objects.get_or_create(username=username, defaults={"is_staff": username == "demo_admin"})
            if created:
                user.set_password(password)
                user.save()
            users[username] = user
        admin = users["demo_admin"]
        workspace, _ = models.Workspace.objects.get_or_create(name="Acme Demo Studio", defaults={
            "description": "A fictional workspace for testing governed AI workflows.", "owner": admin,
        })
        if workspace.owner_id != admin.id:
            raise CommandError("The demo workspace name is already in use by another owner.")
        for username, role in (("demo_admin", "admin"), ("demo_builder", "builder"),
                               ("demo_reviewer", "reviewer"), ("demo_user", "user")):
            models.Membership.objects.get_or_create(workspace=workspace, user=users[username], defaults={"role": role})
        project, _ = models.Project.objects.get_or_create(workspace=workspace, name="Customer knowledge", defaults={
            "description": "Fictional support knowledge.", "created_by": admin,
        })
        dataset, _ = models.Dataset.objects.get_or_create(workspace=workspace, name="Demo handbook", defaults={
            "description": "Sample policy content; no real customer data.", "created_by": admin,
        })
        document, created = models.Document.objects.get_or_create(workspace=workspace, dataset=dataset,
            name="welcome.txt", defaults={"created_by": admin, "content": (
                "The fictional Acme help desk is open Monday to Friday, 9 AM to 5 PM East Africa Time. "
                "Customers can request assistance through the demo support portal."
            )})
        if created:
            models.Chunk.objects.create(workspace=workspace, created_by=admin, document=document, position=0, content=document.content)
            document.status = "indexed"
            document.save()
            dataset.status = "indexed"
            dataset.save()
        prompt, _ = models.Prompt.objects.get_or_create(workspace=workspace, name="Helpful knowledge assistant", defaults={
            "template": "Answer the question using the provided knowledge.\nQuestion: {question}\nContext: {context}",
            "status": "active", "created_by": admin,
        })
        assistant, _ = models.Assistant.objects.get_or_create(workspace=workspace, name="Knowledge assistant", defaults={
            "prompt": prompt, "dataset": dataset, "retrieval_limit": 3, "created_by": admin,
        })
        models.Workflow.objects.get_or_create(workspace=workspace, name="Help desk workflow", defaults={
            "project": project, "assistant": assistant, "created_by": admin,
        })
        self.stdout.write(self.style.SUCCESS("Demo data ready. Accounts: demo_admin, demo_builder, demo_reviewer, demo_user."))
        self.stdout.write("Existing users and passwords are not changed; DEMO_PASSWORD applies only to newly created users.")
