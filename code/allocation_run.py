"""Run candidate bounds and the archived allocation stages in a new directory."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
from multiprocessing import get_context
import csv
import itertools
import json
import time
from allocation_model import initialize,execution_contract,source_identity,ACTIVE,ROOT,production_identity

def prepare_bounds(output):
    from readiness import save,load
    from controls import digest
    from packed_store import PackedAtomStore
    from root_census import init,work
    from live_guard import LiveGuard
    out=Path(output)/'candidate_bounds';out.mkdir(parents=True,exist_ok=True)
    domain,_,_=initialize();c=execution_contract()
    policy=dict(c['resource_base'],workers=8,task_rss_soft_gib=24,task_rss_hard_gib=32)
    binding=dict(domain_identity=domain.identity,production_identity=production_identity(),model_identity=source_identity(),operating_hours=ACTIVE['hours'],pipeline_case=ACTIVE['pipeline'],scenarios=c['scenarios'],boundaries=c['boundaries'],supply_ids=sorted(domain.supply_ids),demand_ids=sorted(domain.demand_ids))
    if (out/'registration.json').exists():
        if load(out/'registration.json')!=binding:raise ValueError('Candidate bounds belong to a different model or scenario')
    else:save(out/'registration.json',binding)
    if (out/'report.json').exists():return
    census={(r['boundary'],r['supply_id'],r['demand_id']):int(r['logical_leaves']) for r in csv.DictReader((ROOT/'data/allocation_model/logical_domain_census.csv').open())}
    store=PackedAtomStore(out/'atoms',binding);jobs=[];ids=binding['demand_ids']
    for sc,b,i in itertools.product(binding['scenarios'],binding['boundaries'],binding['supply_ids']):
        for off in range(0,len(ids),128):
            job=(sc,b,i,ids[off:off+128]);jobs.append(('ROOTCHUNK_'+digest(job),job))
    completed=0
    def accept(value):
        nonlocal completed
        for row in value['rows']:
            if row['logical']!=census[value['boundary'],row['supply_id'],row['demand_id']]:raise ValueError('Incomplete candidate partition')
        completed+=1
    with store.writer(),LiveGuard(policy,out/('resources_'+str(time.time_ns())+'.jsonl'),seconds=43200) as guard:
        todo=[]
        for key,job in jobs:
            value=store.read(key)
            if value is None:todo.append((key,job))
            else:accept(value)
        with ProcessPoolExecutor(max_workers=8,mp_context=get_context('spawn'),initializer=init) as pool:
            pending={};iterator=iter(todo)
            def fill():
                while len(pending)<16:
                    try:key,job=next(iterator)
                    except StopIteration:return
                    pending[pool.submit(work,job)]=key
            fill()
            while pending:
                ready,_=wait(pending,timeout=.5,return_when=FIRST_COMPLETED);guard.check()
                for future in ready:
                    key=pending.pop(future);value=future.result();accept(value);store.commit(key,value);guard.check(atomic_boundary=True)
                fill()
        if completed!=len(jobs):raise ValueError('Incomplete candidate bounds')
        save(out/'report.json',dict(chunks=completed,resources=guard.report()))

def prepare_run(output,technology,boundary):
    from readiness import save,load
    domain,_,_=initialize()
    out=Path(output)/('runs/'+boundary+'_'+technology);out.mkdir(parents=True,exist_ok=True)
    launch=dict(production_identity=production_identity(),stage=1,scenario='S1-'+technology+'-imputation',boundary=boundary,mode='FORMAL_STAGE1_I7_I10',model_identity=source_identity(),execution_contract=execution_contract(),supply_ids=sorted(domain.supply_ids),demand_ids=sorted(domain.demand_ids),operating_hours=ACTIVE['hours'],pipeline_case=ACTIVE['pipeline'],previous_road_stores=[],previous_sea_stores=[])
    if (out/'launch_contract.json').exists():
        if load(out/'launch_contract.json')!=launch:raise ValueError('This output directory belongs to another configuration')
    else:save(out/'launch_contract.json',launch)
    return out


def export_results(run):
    """Write readable results after all capacity-allocation stages complete."""
    import pandas as pd
    from allocation_model import load_state
    from packed_store import PackedAtomStore
    run,launch,_,identity=load_state(run)
    result=PackedAtomStore(run/'state',identity).read('assemble')
    if result is None:raise ValueError('Allocation stages have not completed')
    out=run/'tables';out.mkdir(exist_ok=True)
    metadata={'technology_imputation':launch['scenario'].replace('S1-','').replace('-imputation',''),'boundary_case':launch['boundary']}
    routes=[]
    for original in result['actual_route_rows']:
        row={k:v for k,v in original.items() if k not in ('stage','scenario','boundary','route_inputs','actual_route_identity')}
        row.update(metadata);routes.append(row)
    demands=[dict(row,**metadata) for row in result['demand_rows']]
    supplies=[dict(row,**metadata) for row in result['I10']['supply_rows']]
    pd.DataFrame(routes).to_parquet(out/'allocated_routes.parquet',index=False)
    pd.DataFrame(demands).to_csv(out/'facility_delivery.csv',index=False)
    pd.DataFrame(supplies).to_csv(out/'source_allocation.csv',index=False)
    (out/'proxy_summary.json').write_text(json.dumps(dict(result['proxy_summary'],**metadata),indent=2)+'\n')
