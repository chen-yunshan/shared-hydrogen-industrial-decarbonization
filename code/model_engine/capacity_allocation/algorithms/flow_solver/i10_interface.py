from release_paths import release_root
import math

def apply_reviews(result, reviews):
    rows = {r['supply_id']: r for r in result['supply_rows']}
    seen = set()
    for group in reviews.values():
        for review in group['results']:
            i = review['supply_id']
            if i in seen or i not in result['mixed_supply_ids']:
                raise ValueError('I10_REVIEW_SCOPE')
            seen.add(i)
            r = rows[i]
            if review['status'] != 'PASS_CERTIFIED_SINGLE_FACTOR_DIAGNOSTIC':
                raise ValueError('I10_UNCERTIFIED_REVIEW')
            r['single_factor_review'] = review['reviewed_classification']
            if review['classification_changed']:
                if not any((x['positive_response'] and x['change_kg_y'] > 1.0 for x in review['experiments'])):
                    raise ValueError('I10_RESPONSE_EVIDENCE')
                amounts = r['mutually_exclusive_amounts_kg_y']
                amounts['cost_priority_substitution_or_capacity_competition'] += amounts['mixed_or_unresolved']
                amounts['mixed_or_unresolved'] = 0.0
                r['pre_route_classification'] = review['reviewed_classification']
                r['classification_basis'] = 'REGISTERED_ONE_SOURCE_ZERO_COST_RESPONSE; FIXED_PROXY_MODEL_NOT_CAUSAL'
            if abs(math.fsum(r['mutually_exclusive_amounts_kg_y'].values()) - r['unused_kg_y']) > max(1e-09, 4 * math.ulp(max(1.0, r['available_kg_y']))):
                raise ValueError('I10_REVIEW_PARTITION')
    result['mixed_supply_ids'] = [i for i in result['mixed_supply_ids'] if rows[i]['pre_route_classification'] == 'mixed_or_unresolved']
    result['reviewed_supply_ids'] = sorted(seen)
    add_delivery_equivalents(result)

def add_delivery_equivalents(result):
    for r in result['supply_rows']:
        eta = r['actual_net_to_gross_ratio']
        r['unused_delivery_equivalent_kg_y'] = r['unused_kg_y'] * eta if eta is not None else None
        r['category_delivery_equivalents_kg_y'] = {k: v * eta if eta is not None else None for k, v in r['mutually_exclusive_amounts_kg_y'].items()}
        r['delivery_equivalent_basis'] = 'ACTUAL_USED_FLOW_MIX_DESCRIPTIVE_ONLY_NOT_ADDITIONAL_FEASIBLE_SERVICE' if eta is not None else 'NOT_IDENTIFIABLE_NO_ACTUAL_USED_FLOW_MIX'
CATEGORIES = ('network_inaccessible', 'data_unresolved', 'cost_method_unresolved', 'demand_saturation', 'cost_priority_substitution_or_capacity_competition', 'postroute_fixed_od_correction', 'mixed_or_unresolved')

def account(supplies, demands, P, A, source_domain, *, scenario, boundary, scope):
    if not P['coverage']['complete'] or P['coverage'].get('unresolved_count', 0):
        raise ValueError('I10_INCOMPLETE_PROXY_DOMAIN')
    a = A['accounting'] if A else dict(upstream_by_supply_kg_y={i: 0.0 for i in supplies}, delivered_by_demand_kg_y={j: 0.0 for j in demands}, annual_complete_usd2024_y=0.0, annual_production_usd2024_y=0.0, annual_transport_usd2024_y=0.0)
    if set(source_domain) != set(supplies):
        raise ValueError('I10_SOURCE_DOMAIN_COVERAGE')
    grossP = P['gross_by_supply_kg_y']
    out = []
    mixed = []
    full = P.get('branch') == 'FULL_DEMAND_COST_MIN'
    for i, S in sorted(supplies.items()):
        g = a['upstream_by_supply_kg_y'].get(i, 0.0)
        gp = grossP.get(i, 0.0)
        domain = source_domain[i]
        if not (0 <= g <= S and 0 <= gp <= S):
            raise ValueError('I10_STRICT_CAPACITY')
        unused = S - g
        pre = S - gp
        signed = gp - g
        post = max(0.0, signed)
        residual = unused - post
        if residual < 0 and abs(residual) <= math.ulp(max(S, 1.0)) * 4:
            residual = 0.0
        if residual < 0:
            raise ValueError('I10_NONNEGATIVE_DECOMPOSITION')
        amounts = {k: 0.0 for k in CATEGORIES}
        amounts['postroute_fixed_od_correction'] = post
        reason = 'NO_UNUTILIZED_AMOUNT'
        category = None
        if residual > 0:
            if domain.get('unresolved_count', 0):
                category = 'data_unresolved'
                reason = 'PHYSICAL_CONTACT_EXISTS_BUT_CENTRAL_RESULT_NOT_AUTHORIZED'
            elif not domain['physical_eligible_leaves']:
                category = 'network_inaccessible'
                reason = 'COMPLETE_CURRENT_QUALIFICATION_DOMAIN_EMPTY'
            elif full:
                category = 'demand_saturation'
                reason = 'P_FULL_DEMAND_BRANCH; A_POSTROUTE_CHANGE_SEPARATE'
            elif pre <= 1.0:
                category = 'cost_priority_substitution_or_capacity_competition'
                reason = 'WITHIN_REGISTERED_EPS_G_SATURATION_ALLOWANCE; NOT_ECONOMIC_STRANDING_EVIDENCE'
            else:
                category = 'mixed_or_unresolved'
                reason = 'NONZERO_PRE_ROUTE_UNUSED_REQUIRES_REGISTERED_SINGLE_FACTOR_DIAGNOSTIC'
                mixed.append(i)
            amounts[category] = residual
        if abs(math.fsum(amounts.values()) - unused) > max(1e-09, math.ulp(max(S, 1.0)) * 4):
            raise ValueError('I10_PARTITION_MASS')
        rho = A['problem']['rho_by_supply'].get(i, 1.0) if A else None
        net = math.fsum((r['proxy_net_kg_y'] * A['problem']['rho_by_supply'][i] for r in A['problem']['frozen_od'] if r['supply_id'] == i)) if A else 0.0
        if A:
            ids = {r['candidate']['candidate_id'] for r in A['problem']['candidate_requests'] if r['candidate']['supply_id'] == i}
            net = math.fsum((v for k, v in A['flows'].items() if k in ids))
        out.append(dict(supply_id=i, scenario=scenario, boundary=boundary, available_kg_y=S, actual_net_kg_y=net, actual_net_to_gross_ratio=net / g if g else None, actual_gross_kg_y=g, proxy_gross_kg_y=gp, unused_kg_y=unused, utilization=g / S if S else None, pre_route_unused_kg_y=pre, signed_P_to_A_gross_change_kg_y=signed, rho=rho, mutually_exclusive_amounts_kg_y=amounts, pre_route_classification=category, classification_basis=reason, postroute_reason='COMMON_RHO_REDUCTION_AND_FIXED_TARGET_MODE_RESELECTION; REPORT_SEPARATELY', classification_scope=scope, causal_claim=False))
    result = dict(schema='I10_CONDITIONAL_ACTUAL_SUPPLY_ACCOUNT_1', status='READY_I10_ACCOUNTING_DIAGNOSTICS_PENDING' if mixed else 'PASS_I10_ACCOUNTING_AND_UNAMBIGUOUS_DIAGNOSTICS', supply_rows=out, actual_delivered_by_demand_kg_y=a['delivered_by_demand_kg_y'], actual_annual_complete_usd2024_y=a['annual_complete_usd2024_y'], actual_annual_production_usd2024_y=a['annual_production_usd2024_y'], actual_annual_transport_usd2024_y=a['annual_transport_usd2024_y'], mixed_supply_ids=mixed, mixed_must_not_be_silently_promoted=True, formal_global_result=False)
    add_delivery_equivalents(result)
    return result

def wilson_halfwidth(changed, n):
    if not 0 <= changed <= n or n < 1:
        raise ValueError('WILSON_COUNTS')
    z = 1.959963984540054
    p = changed / n
    return z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)

def audit_stratum(rows, callback):
    results = []
    changed = 0
    ordered = sorted(rows, key=lambda r: (r.get('sample_order_key', r['supply_id']), r['supply_id']))
    for r in ordered:
        result = callback(r)
        if result.get('status') != 'PASS_CERTIFIED_SINGLE_FACTOR_DIAGNOSTIC':
            return dict(status='UNRESOLVED_I10_DIAGNOSTIC', results=results, unresolved=result)
        changed += int(result['classification_changed'])
        results.append(result)
        half = wilson_halfwidth(changed, len(results))
        if half <= 0.1:
            break
    return dict(status='PASS_REGISTERED_I10_STRATUM_AUDIT', results=results, n=len(results), changed=changed, halfwidth_95=wilson_halfwidth(changed, len(results)) if results else None, exhausted=len(results) == len(ordered), unselected_remain_ambiguous=[r['supply_id'] for r in ordered[len(results):]])
