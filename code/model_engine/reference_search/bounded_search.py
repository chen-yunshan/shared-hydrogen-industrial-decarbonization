from release_paths import release_root
import hashlib, heapq, math, time
from dataclasses import asdict
from reference_scale_search_v6 import objective_cost, EPSILON_I4, safe_lower_bound, fingerprint
from native_transport_adapter_v6 import OPTIONS

class ExactDualBoundedSearch:

    def __init__(self, domain, production, raw, sea, bounds, access_bounds=None):
        if access_bounds is None:
            from access_bound import AccessLowerBounds
            access_bounds = AccessLowerBounds(raw)
        self.domain = domain
        self.production = production
        self.raw = raw
        self.sea = sea
        self.bounds = bounds
        self.access_bounds = access_bounds

    def run(self, context, supply_id):
        started = time.monotonic()
        raw_seconds = 0.0
        sea_seconds = 0.0
        bound_seconds = 0.0
        p = self.production.evaluate(supply_id, context.scenario_id)
        cp = p['lcoh_full_usd2024_kg']
        blocks = list(self.domain.blocks(supply_id, context.demand_id, context.boundary_case))
        land = [b for b in blocks if b['kind'] == 'LAND']
        marine = [b for b in blocks if b['kind'] == 'SEA_PORT_PAIR']
        best = {'I3': (math.inf, ''), 'I4': (math.inf, '')}
        winner = {'I3': None, 'I4': None}
        ledger = {'I3': {}, 'I4': {}}
        attempted = 0
        unresolved = []
        evaluated = hashlib.sha256()

        def consume(candidate, certificate, lbs):
            nonlocal attempted, raw_seconds
            evaluated.update((candidate.candidate_id + '\n').encode())
            t = time.monotonic()
            result = self.raw(context, candidate)
            raw_seconds += time.monotonic() - t
            attempted += 1
            if result['status'] != 'EVALUATED_RAW':
                unresolved.append({'candidate_id': candidate.candidate_id, 'status': result['status'], 'lower_bounds': dict(lbs)})
                return
            for indicator in ('I3', 'I4'):
                score = objective_cost(context, candidate, result, indicator)
                eta = result['net_delivery_kg_y'] / result['upstream_h2_kg_y']
                ledger[indicator][candidate.candidate_id] = (score, eta)
                if (score, candidate.candidate_id) < best[indicator]:
                    best[indicator] = (score, candidate.candidate_id)
                    winner[indicator] = {'candidate': asdict(candidate), 'cost': {k: v for k, v in result.items() if k != 'component_evidence'}, 'component_evidence_sha256': fingerprint(result.get('component_evidence', {})), 'distance_certificate': certificate}
        for block in land:
            for c in self.domain.candidates(block, context=context, production_result=p, production_contract_sha256=self.production.identity_hash):
                consume(c, block['certificate'], {i: safe_lower_bound(c, i) for i in ('I3', 'I4')})
        branches = []
        unreachable = 0
        unreachable_blocks = 0
        distance_proofs = []
        for block in marine:
            t = time.monotonic()
            cert = self.sea.query(block['origin_gateway']['port_id'], block['destination_gateway']['port_id'])
            sea_seconds += time.monotonic() - t
            if cert['status'] == 'UNREACHABLE':
                unreachable += block['logical_leaf_count']
                unreachable_blocks += 1
                distance_proofs.append({'block_key': block['block_key'], 'certificate': cert})
                continue
            if cert['status'] != 'REACHABLE':
                raise RuntimeError('SEA_RESOURCE_UNRESOLVED')
            distance = cert['distance_km']
            for mode in block.get('allowed_sea_modes', ('LH2_SEA_CHAIN', 'LOHC_SEA_CHAIN', 'NH3_SEA_CHAIN')):
                carrier = mode.split('_')[0]
                access = []
                for oa in block['origin_access_options']:
                    for da in block['destination_access_options']:
                        floor = self.access_bounds.annual_floor(oa[0], carrier, context.q_ref_net_kg_y, oa[1]) + self.access_bounds.annual_floor(da[0], carrier, context.q_ref_net_kg_y, da[1])
                        access.append((oa[0], da[0], floor))
                for vessel in sorted(OPTIONS[mode]):
                    t = time.monotonic()
                    if hasattr(self.bounds, 'vessel_pair'):
                        origin = block['origin_gateway']['port_id']
                        destination = block['destination_gateway']['port_id']
                        core3 = self.bounds.vessel_pair(carrier, context.q_ref_net_kg_y, origin, destination, vessel, cp, 'I3')['lower_bound']
                        core4 = self.bounds.vessel_pair(carrier, context.q_ref_net_kg_y, origin, destination, vessel, cp, 'I4')['lower_bound']
                    else:
                        core3 = self.bounds.vessel(carrier, context.q_ref_net_kg_y, distance, vessel, cp, 'I3')['lower_bound']
                        core4 = self.bounds.vessel(carrier, context.q_ref_net_kg_y, distance, vessel, cp, 'I4')['lower_bound']
                    bound_seconds += time.monotonic() - t
                    leaves = [(oa, da, core3 + floor / context.q_ref_net_kg_y, core4 + floor / context.q_ref_net_kg_y) for oa, da, floor in access]
                    branches.append((block['block_key'], mode, vessel, min((x[2] for x in leaves)), min((x[3] for x in leaves)), block, cert, leaves))
        byid = {(x[0], x[1], x[2]): x for x in branches}
        heaps = {i: [(x[3 if i == 'I3' else 4], 'B', x[0], x[1], x[2], '', '') for x in branches] for i in ('I3', 'I4')}
        for h in heaps.values():
            heapq.heapify(h)
        done = set()
        evaluated_branches = 0

        def peek(indicator):
            h = heaps[indicator]
            while h and h[0][1:] in done:
                heapq.heappop(h)
            return h[0][0] if h else math.inf

        def needed(indicator):
            lower = peek(indicator)
            incumbent = best[indicator][0]
            return math.isfinite(lower) and (not math.isfinite(incumbent) or lower <= incumbent + EPSILON_I4)
        while needed('I3') or needed('I4'):
            active = [i for i in ('I3', 'I4') if needed(i)]
            indicator = min(active, key=lambda i: (peek(i) - best[i][0], i))
            entry = heapq.heappop(heaps[indicator])
            event = entry[1:]
            if event in done:
                continue
            done.add(event)
            kind, bk, mode, vessel, oa, da = event
            key = (bk, mode, vessel)
            branch = byid[key]
            if kind == 'B':
                evaluated_branches += 1
                for loa, lda, lb3, lb4 in branch[7]:
                    heapq.heappush(heaps['I3'], (lb3, 'L', bk, mode, vessel, loa, lda))
                    heapq.heappush(heaps['I4'], (lb4, 'L', bk, mode, vessel, loa, lda))
                continue
            block, cert = (branch[5], branch[6])
            found = False
            for candidate in self.domain.candidates(block, context=context, production_result=p, production_contract_sha256=self.production.identity_hash, sea_certificate=cert, sea_identity_sha256=self.sea.identity_hash):
                r = candidate.route_inputs
                if r['mode'] == mode and r['vessel_id'] == vessel and (r['origin_access'] == oa) and (r['destination_access'] == da):
                    leaf = next((x for x in branch[7] if x[0] == oa and x[1] == da))
                    consume(candidate, cert, {'I3': leaf[2], 'I4': leaf[3]})
                    found = True
                    break
            if not found:
                raise RuntimeError('ACCESS_LEAF_CANDIDATE_NOT_FOUND')
        ties = {i: sorted(({'candidate_id': cid, 'cost_usd2024_kg': score, 'route_recovery': eta} for cid, (score, eta) in ledger[i].items() if score <= best[i][0] + EPSILON_I4), key=lambda x: x['candidate_id']) for i in ('I3', 'I4')}
        logical = sum((b['logical_leaf_count'] for b in blocks))
        pruned = logical - attempted - unreachable

        def answer(indicator):
            incumbent, candidate_id = best[indicator]
            has_winner = bool(candidate_id)
            remaining = min([peek(indicator)] + [r['lower_bounds'][indicator] for r in unresolved])
            strict = has_winner and remaining >= incumbent - EPSILON_I4
            tie_closed = strict and remaining > incumbent + EPSILON_I4
            return {'status': 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE' if strict else 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN' if logical == 0 else 'UNRESOLVED_POTENTIAL_IMPROVEMENT', 'incumbent_usd2024_kg': incumbent if has_winner else None, 'winner_candidate_id': candidate_id or None, 'co_minima': ties[indicator], 'min_remaining_lower_bound': remaining if math.isfinite(remaining) else None, 'strict_LB_stop_pass': strict, 'co_minimum_efficiency_certified': tie_closed, 'I5_I6_bilateral_input_certified': indicator == 'I4' and tie_closed}
        return {'logical_leaf_count': logical, 'attempted_leaf_count': attempted, 'certified_pruned_leaf_count': pruned, 'certified_unreachable_leaf_count': unreachable, 'unreachable_blocks': unreachable_blocks, 'domain_manifest_sha256': fingerprint(sorted(blocks, key=lambda b: b['block_key'])), 'evaluated_sequence_sha256': evaluated.hexdigest(), 'component_exclusion_certificates': distance_proofs, 'sea_branches': len(branches), 'exact_sea_branches': evaluated_branches, 'unresolved': unresolved, 'answers': {i: answer(i) for i in ('I3', 'I4')}, 'winner_evidence': winner, 'timing': {'raw_seconds': raw_seconds, 'sea_seconds': sea_seconds, 'bound_seconds': bound_seconds, 'wall_seconds': time.monotonic() - started}, 'wall_seconds': time.monotonic() - started, 'bound_cache': self.bounds.cache_stats(), 'access_bound_cache': self.access_bounds.stats()}
