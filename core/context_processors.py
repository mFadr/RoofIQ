from django.conf import settings


def roofiq(request):
    cfg = settings.ROOFIQ
    return {
        "ORTOFOTO_TILES": cfg["CUZK_ORTOFOTO_TILES"],
        "KM_WMS": cfg["CUZK_KM_WMS"],
        "OFFLINE_MODE": cfg["OFFLINE"],
    }
