from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ai_assistant.providers import get_provider
from reports.models import Analysis
from reports.pdf import build_pdf
from reports.services import SESSION_KEY, visible_to


def _get(request, public_id):
    a = get_object_or_404(Analysis.objects.select_related("building"), public_id=public_id)
    if not visible_to(request, a):
        raise Http404("Analýza nenalezena")
    return a


def detail(request, public_id):
    a = _get(request, public_id)
    provider = get_provider()
    return render(request, "reports/detail.html", {
        "analysis": a,
        "r": a.result,
        "ai_mode": provider.name if provider else "rules",
    })


@login_required
def history(request):
    analyses = request.user.analyses.select_related("building").all()
    return render(request, "reports/history.html", {"analyses": analyses})


def session_history(request):
    ids = request.session.get(SESSION_KEY, [])
    return Analysis.objects.filter(public_id__in=ids, user__isnull=True).select_related("building")


@require_POST
def delete(request, public_id):
    a = _get(request, public_id)
    a.delete()
    messages.success(request, "Analýza byla smazána.")
    return redirect("reports:history" if request.user.is_authenticated else "core:dashboard")


def pdf(request, public_id):
    a = _get(request, public_id)
    content = build_pdf(a)
    resp = HttpResponse(content, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="roofiq-{str(a.public_id)[:8]}.pdf"'
    return resp
