"""Building lookup: RÚIAN building at a point, address and parcel enrichment, manual areas."""
import logging

from shapely.geometry import shape

from buildings.models import Building
from geodata import crs
from geodata.clients import cuzk
from geodata.clients.http import ExternalServiceError

log = logging.getLogger("roofiq.buildings")

MAX_MANUAL_AREA_M2 = 20000
MIN_AREA_M2 = 10


class BuildingNotFound(Exception):
    pass


class InvalidArea(ValueError):
    pass


def building_feature(record, address=None, parcel=None):
    """GeoJSON Feature for the map."""
    return {
        "type": "Feature",
        "geometry": crs.sjtsk_to_geojson(record.footprint),
        "properties": {
            **record.summary(),
            "address": address,
            "parcel": parcel,
            "source": record.source,
        },
    }


def lookup_building(lon, lat):
    """Find the RÚIAN building at the point and return (record, address, parcel). Raises BuildingNotFound."""
    if not crs.in_czechia(lon, lat):
        raise BuildingNotFound("Bod leží mimo území České republiky.")
    record = cuzk.find_building_at(lon, lat)
    if record is None:
        raise BuildingNotFound("V tomto místě nebyla v RÚIAN nalezena žádná budova.")
    address = None
    try:
        addrs = cuzk.addresses_for_building(record.code)
        address = addrs[0] if addrs else None
        if len(addrs) > 1:
            address = f"{addrs[0]} (+{len(addrs) - 1} další)"
    except ExternalServiceError as exc:
        log.info("address lookup failed: %s", exc)
    c = record.footprint.representative_point()
    clon, clat = crs.to_wgs84(c.x, c.y)
    parcel = None
    try:
        parcel = cuzk.parcel_at(clon, clat)
    except ExternalServiceError as exc:
        log.info("parcel lookup failed: %s", exc)
    return record, address, parcel


def save_ruian_building(record, address, parcel):
    c = record.footprint.centroid
    lon, lat = crs.to_wgs84(c.x, c.y)
    b, _ = Building.objects.update_or_create(
        ruian_code=record.code,
        defaults={
            "source": Building.SOURCE_RUIAN,
            "address": address or "",
            "footprint_geojson": crs.sjtsk_to_geojson(record.footprint),
            "centroid_lat": lat,
            "centroid_lon": lon,
            "attributes": record.summary(),
            "parcel": parcel or {},
        },
    )
    return b


def manual_footprint(geojson_geometry):
    """Validate a user-drawn polygon (WGS84 GeoJSON) and return it in EPSG:5514."""
    try:
        g = shape(geojson_geometry)
    except Exception as exc:  # shapely raises several types for malformed input
        raise InvalidArea("Neplatná geometrie.") from exc
    if g.geom_type not in ("Polygon", "MultiPolygon"):
        raise InvalidArea("Oblast musí být polygon.")
    c = g.centroid
    if not crs.in_czechia(c.x, c.y):
        raise InvalidArea("Oblast leží mimo území České republiky.")
    fp = crs.geom_to_sjtsk(g)
    if not fp.is_valid:
        fp = fp.buffer(0)
    if fp.area < MIN_AREA_M2:
        raise InvalidArea("Oblast je příliš malá (min. 10 m²).")
    if fp.area > MAX_MANUAL_AREA_M2:
        raise InvalidArea("Oblast je příliš velká (max. 20 000 m²).")
    return fp


def save_manual_building(footprint, label=""):
    c = footprint.centroid
    lon, lat = crs.to_wgs84(c.x, c.y)
    address = label
    if not address:
        try:
            near = cuzk.nearest_address(lon, lat)
            address = f"Ručně vybraná oblast u: {near['adresa']}" if near else "Ručně vybraná oblast"
        except ExternalServiceError:
            address = "Ručně vybraná oblast"
    return Building.objects.create(
        source=Building.SOURCE_MANUAL,
        address=address[:300],
        footprint_geojson=crs.sjtsk_to_geojson(footprint),
        centroid_lat=lat,
        centroid_lon=lon,
        attributes={"footprint_area_m2": round(footprint.area, 1)},
    )
