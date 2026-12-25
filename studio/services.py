import re
from django.db.models import F, Q
from .models import Chunk, Workflow


def redact(text):
    text = re.sub(r"(?i)\b(password|secret|token|api[_-]?key)\s*[:=]\s*(['\"]?)[^\s,;'\"]+\2", r"\1=[REDACTED]", text)
    return re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", text)


def invalidate_workflows(queryset):
    queryset.update(revision=F("revision") + 1, status="draft", published_at=None)


def invalidate_for(instance):
    name = instance.__class__.__name__
    qs = Workflow.objects.filter(workspace=instance.workspace)
    if name == "Prompt":
        qs = qs.filter(assistant__prompt=instance)
    elif name == "Assistant":
        qs = qs.filter(assistant=instance)
    elif name in ("Dataset", "Document"):
        dataset = instance if name == "Dataset" else instance.dataset
        qs = qs.filter(assistant__dataset=dataset)
    elif name == "Project":
        qs = qs.filter(project=instance)
    else:
        return
    invalidate_workflows(qs)


def retrieve(dataset, question, limit):
    terms = [term for term in re.findall(r"\w+", question.lower()) if len(term) > 2][:20]
    query = Q(pk__in=[])
    for term in terms:
        query |= Q(content__icontains=term)
    return list(Chunk.objects.filter(document__dataset=dataset).filter(query).order_by("document_id", "position")[:limit])


def simulate(workflow, question):
    chunks = retrieve(workflow.assistant.dataset, question, workflow.assistant.retrieval_limit)
    context = "\n".join(f"[{chunk.document.name}] {chunk.content}" for chunk in chunks)
    template = workflow.assistant.prompt.template.replace("{question}", question).replace("{context}", context)
    return redact("[SIMULATED AI RESPONSE]\nPrompt: " + template + "\n\nRetrieved knowledge:\n" +
                  (context if context else "No matching indexed knowledge was found."))
