from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
HERE = Path(__file__).resolve().parent
POLICY_PATH = HERE / 'c0_service_region_policy.json'
POLICY = json.loads(POLICY_PATH.read_text())
POLICY_SHA256 = '4c1230c9c01c0cd37389b08acd8e75ec8ce236bb343fd230ac1f4e206f3d3a03'

class RegionInputError(ValueError):
    pass

class RegionClassifier:

    def __init__(self, countries, wpi_records):
        from shapely.geometry import Point
        from shapely.ops import unary_union
        self.Point = Point
        self.country = {}
        self.special = {}
        self.wpi = wpi_records
        for iso, (name, lon, lat) in POLICY['country_seeds'].items():
            subset = countries.loc[countries.ADM0_A3.eq(iso), 'geometry']
            if len(subset) != 1:
                raise RegionInputError('COUNTRY_GEOMETRY_NOT_UNIQUE:' + iso)
            shape = subset.iloc[0]
            self.country[iso] = shape
            parts = list(shape.geoms) if shape.geom_type == 'MultiPolygon' else [shape]
            chosen = [p for p in parts if p.covers(Point(lon, lat))]
            if len(chosen) != 1:
                raise RegionInputError('SPECIAL_REGION_SEED_NOT_UNIQUE:' + iso)
            if iso == 'USA':
                chosen = [p for p in parts if p.representative_point().y > 50 and (p.representative_point().x < -129 or p.representative_point().x > 170)]
            self.special[iso] = unary_union(chosen)

    def classify(self, node_id, iso3, lon, lat, node_type):
        lon, lat = (float(lon), float(lat))
        if not math.isfinite(lon + lat) or not (-180 <= lon <= 180 and -90 <= lat <= 90) or (not iso3) or (len(iso3) != 3):
            raise RegionInputError('INVALID_NODE_IDENTITY_OR_COORDINATE')
        result = {'node_id': str(node_id), 'iso3': iso3, 'node_type': node_type, 'lon': lon, 'lat': lat, 'policy_sha256': POLICY_SHA256}
        override = POLICY['explicit_overrides'].get(node_id)
        point = self.Point(lon, lat)
        if iso3 not in self.special:
            return dict(result, region=iso3 + '_REST', basis='NOT_LISTED_EXCEPTION', status='CLASSIFIED')
        polygon_region = POLICY['country_seeds'][iso3][0] if self.special[iso3].covers(point) else iso3 + '_REST' if self.country[iso3].covers(point) else None
        if override:
            if override['iso3'] != iso3 or (polygon_region is not None and override['region'] != polygon_region):
                raise RegionInputError('OVERRIDE_COUNTRY_OR_POLYGON_CONFLICT:' + node_id)
            return dict(result, region=override['region'], basis='EXPLICIT_STABLE_ID_SOURCE_OVERRIDE', source=override['source'], status='CLASSIFIED')
        if node_type == 'port' and iso3 == 'USA':
            record = self.wpi.get(node_id)
            if record is None:
                raise RegionInputError('USA_PORT_WPI_ID_MISSING:' + node_id)
            region = record['Region Name']
            if region in POLICY['usa_special_wpi_regions']:
                registered = 'USA_AK'
            elif region in POLICY['usa_rest_wpi_regions']:
                registered = 'USA_REST'
            else:
                registered = None
            if registered is not None:
                if polygon_region is not None and registered != polygon_region:
                    raise RegionInputError('WPI_POLYGON_CONFLICT:' + node_id)
                return dict(result, region=registered, basis='FROZEN_WPI_REGION_FIELD', source_region=region, status='CLASSIFIED')
        if polygon_region is not None:
            return dict(result, region=polygon_region, basis='FROZEN_COUNTRY_POLYGON_COVERS', status='CLASSIFIED')
        return dict(result, region=None, basis='NO_REGISTERED_ADMIN_OR_POLYGON_EVIDENCE', status='REGION_UNRESOLVED')

def land_gate(a, b, boundary_case):
    if boundary_case == 'C1':
        return 'PASS_NEW_C0_GATE_NOT_APPLICABLE'
    if boundary_case != 'C0':
        raise RegionInputError('UNKNOWN_BOUNDARY_CASE')
    if a['iso3'] != b['iso3']:
        return 'INELIGIBLE_C0_COUNTRY'
    for row in (a, b):
        if row.get('policy_sha256') != POLICY_SHA256:
            raise RegionInputError('STALE_REGION_MAPPING_OR_CHECKPOINT')
    if a.get('region') is None or b.get('region') is None:
        return 'UNRESOLVED_C0_REGION'
    if a['region'] != b['region']:
        return 'INELIGIBLE_C0_LAND_SERVICE_REGION'
    return 'PASS_NEW_C0_GATE_PHYSICAL_ELIGIBILITY_STILL_REQUIRED'

def sea_gate(supply, export_port, import_port, demand, boundary_case):
    if boundary_case == 'C1':
        return 'PASS_NEW_C0_GATE_NOT_APPLICABLE'
    if boundary_case != 'C0':
        raise RegionInputError('UNKNOWN_BOUNDARY_CASE')
    if supply['iso3'] != demand['iso3']:
        return 'INELIGIBLE_C0_COUNTRY'
    states = [land_gate(supply, export_port, 'C0'), land_gate(import_port, demand, 'C0')]
    if any((s.startswith('INELIGIBLE') for s in states)):
        return next((s for s in states if s.startswith('INELIGIBLE')))
    if any((s.startswith('UNRESOLVED') for s in states)):
        return 'UNRESOLVED_C0_REGION'
    return 'PASS_NEW_C0_GATE_PHYSICAL_ELIGIBILITY_STILL_REQUIRED'
