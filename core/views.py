from django.shortcuts import render

from reports.views import session_history


def dashboard(request):
    if request.user.is_authenticated:
        recent = request.user.analyses.select_related("building")[:6]
    else:
        recent = session_history(request)[:6]
    return render(request, "core/dashboard.html", {"recent": recent})


def data_sources(request):
    return render(request, "core/data_sources.html")
