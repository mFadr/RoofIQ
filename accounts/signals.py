from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver


@receiver(user_logged_in)
def claim_anonymous_analyses(sender, request, user, **kwargs):
    """Analyses made before logging in are attached to the account."""
    if request is None:
        return
    from reports.services import SESSION_KEY, claim_session_analyses

    claim_session_analyses(request, user)
    request.session[SESSION_KEY] = []
