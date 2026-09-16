"""Production correction loop; retries only typed actions within a fixed budget."""
import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from .quality_cycle import bounded_cycle, issue
from .publication import approval_errors, all_pass, digest
from .service import status_document
from .tools import registry, candidate_inputs, build_email_output, email_output_sha, delivery_summary


def execute(base,out,con,cfg,source,as_of,timeout=60,replay=False,seed_research=()):
    from .orchestrator import atomic, safe_for_llm, valid_contract
    from .briefing import markdown
    from .source_preview import validation_payload
    base=Path(base); out=Path(out); run_id=out.name; tools=registry()
    research={x['candidate_id']:x for x in seed_research}; feedback_by_candidate={}; last={}
    maximum=max(1,min(3,int(cfg.get('max_validation_attempts',3))))

    def emit(event):
        document=status_document(run_id,event['state'],event['attempt'],source,event.get('issues',[]))
        document['max_attempts']=maximum
        atomic(out/'service.json',document)

    def build():
        calculated=tools.call('calculate_trends',actor='orchestrator',con=con,as_of=as_of,top_n=cfg.get('top_n',10))['calculation']
        calculated['configuration']={k:cfg[k] for k in ('top_n','min_products_per_period','discovery_mode','geography','required_sources') if k in cfg}
        report=tools.call('build_report',actor='orchestrator',calculation=calculated,source_status=source,candidate_research=list(research.values()),run_id=run_id)['report']
        report['research_method']='Source collectors, calculated evidence, and independently reviewed candidate research.'
        return report

    def hook(report,directory):
        path=directory/'research.json'; atomic(path,report)
        try:
            process=subprocess.run([sys.executable,'-m','retail_trends_agent.validation_hook','--db',str(base/'data/retail.sqlite'),'--report',str(path)],cwd=base,capture_output=True,text=True,timeout=timeout,check=False)
            value=json.loads(process.stdout)
            if process.returncode or not valid_contract(value,run_id,path): raise ValueError('contract')
        except (subprocess.TimeoutExpired,ValueError,OSError): value={'ok':False,'error':'validator_contract'}
        atomic(directory/'validation.json',value)
        return value

    def deterministic_actions(report,det):
        actions=[]; issues=[]
        for name in cfg.get('required_sources',[]):
            state=source.get(name,{})
            if state.get('status') not in ('collected','imported'):
                issues.append(issue('source_unavailable',name))
                if state.get('retryable') is True: actions.append({'kind':'refresh_source','source':name})
        if det.get('error'): issues.append(issue('validator_contract'))
        else:
            dimensions=det.get('dimensions',{})
            if dimensions.get('completeness',{}).get('status')!='pass':
                groups=source.get('google_shopping_discovery',{}).get('groups',[])
                counts={g['period']:sum(r.get('classification')=='product' for r in g['rows']) for g in groups}
                short=cfg.get('discovery_mode')=='source_ranked' and any(counts.get(p,0)<max(1,int(cfg.get('min_products_per_period',1))) for p in ('7','30','365'))
                if short:
                    issues.append(issue('coverage_incomplete','google_shopping_discovery'))
                    # Re-read supported imports; never manufacture missing rows.
                    actions.append({'kind':'refresh_source','source':'google_shopping_discovery'})
                elif not any(x['code']=='source_unavailable' for x in issues): issues.append(issue('coverage_incomplete'))
            if dimensions.get('accuracy',{}).get('status')!='pass':
                integrity_sources=[]
                from .discovery import verify_discovery
                from .marketplace import verify_best_sellers
                from .amazon_movers import verify_movers
                from .context_sources import verify_context
                from .validation_hook import macro_checks
                if verify_discovery(source.get('google_shopping_discovery',{}).get('groups',[]),as_of): integrity_sources.append('google_shopping_discovery'); actions.append({'kind':'refresh_source','source':'google_shopping_discovery'})
                for name,verify in (('amazon_bestsellers',verify_best_sellers),('amazon_movers',verify_movers)):
                    if verify(source.get(name,{})): integrity_sources.append(name); actions.append({'kind':'refresh_source','source':name})
                if macro_checks(report):
                    integrity_sources.append('census')
                    if source.get('census',{}).get('status') in ('collected','partial'): actions.append({'kind':'refresh_source','source':'census'})
                if verify_context(source):
                    for name in ('helium10','pinterest','google_seasonality'):
                        if verify_context({name:source.get(name,{})}): integrity_sources.append(name); actions.append({'kind':'refresh_source','source':name})
                from .scrapers import verify_apify
                if verify_apify(source.get('apify_amazon',{})):
                    integrity_sources.append('apify_amazon'); actions.append({'kind':'refresh_source','source':'apify_amazon'})
                from .editorial_sources import SOURCES as EDITORIAL_SOURCES, verify_editorial
                for name in EDITORIAL_SOURCES:
                    if verify_editorial({name:source.get(name,{})}): integrity_sources.append(name); actions.append({'kind':'refresh_source','source':name})
                issues.extend(issue('source_integrity',name) for name in integrity_sources)
                if not integrity_sources: issues.append(issue('source_integrity'))
        return issues or [issue('publication_rejected')],actions

    def model_failure(response,candidate_id=None):
        code=response.get('provider_error_code')
        if code in ('credit_balance_exhausted','insufficient_quota'): return [issue('credit_balance_exhausted',candidate_id=candidate_id)],[]
        if response.get('status')=='unconfigured': return [issue('model_unconfigured',candidate_id=candidate_id)],[]
        recoverable=response.get('error') in ('transport_error','schema_validation_failed','malformed_output_json') or response.get('http_status') in (500,502,503,504)
        action={'kind':'research_candidate','candidate_id':candidate_id} if candidate_id else {'kind':'retry_validation'}
        return [issue('model_request_failed',candidate_id=candidate_id)],[action] if recoverable else []

    def evaluate(number,feedback):
        directory=out/'attempts'/f'{number:02d}'; directory.mkdir(parents=True,exist_ok=True)
        report=build(); det=hook(report,directory); report=det.get('report',report)
        independent={'status':'skipped','reason':'deterministic_not_pass'}; actions=[]; issues=[]
        checks=report.get('validation',{}).get('checks',[])
        deterministic_ok=det.get('ok') is True and all_pass(det.get('dimensions')) and bool(checks) and all(c.get('status')=='pass' for c in checks)
        if replay: issues=[issue('replay_not_publishable')]
        elif not deterministic_ok: issues,actions=deterministic_actions(report,det)
        else:
            emit({'state':'researching','attempt':number})
            hands=candidate_inputs(report,cfg,source)[:max(0,min(10,int(cfg.get('max_research_candidates',10))))]
            for hand in hands:
                name=hand['configured_candidates'][0]['candidate_id']
                if name not in research or research[name].get('result',{}).get('status')!='ok':
                    if name in feedback_by_candidate: hand['validation_feedback']=feedback_by_candidate[name]
                    research[name]=tools.call('research_candidate',actor='orchestrator',base=base,handoff=hand,checkpoint_dir=base/'runtime/checkpoints')
                response=research[name]['result']
                if response.get('status')!='ok':
                    issues,actions=model_failure(response,name); break
            report=build(); det=hook(report,directory); report=det.get('report',report)
            if not issues and (det.get('ok') is not True or not all_pass(det.get('dimensions'))): issues,actions=deterministic_actions(report,det)
            if not issues:
                text=markdown(report); payload=validation_payload(report,text,det.get('dimensions',{}))
                emit({'state':'validating','attempt':number})
                independent=tools.call('validate_report',actor='orchestrator',base=base,report=payload,deterministic=det,allow_llm=True)['llm_validation']
                if independent.get('status')!='ok': issues,actions=model_failure(independent)
                elif approval_errors(det,independent,payload):
                    issues=[issue('independent_not_pass')]
                    inventory={c['id']:c for c in report.get('evidence_claims',[])}
                    candidate_corrections={}
                    for claim in independent.get('result',{}).get('claims',[]):
                        if all(claim.get(k)=='pass' for k in ('accuracy','completeness','quality')): continue
                        identifier=claim.get('id','')
                        names=[name for name in research if identifier.startswith(name+'-')]
                        if names:
                            name=max(names,key=len)
                            correction=candidate_corrections.setdefault(name,{'claim_id':identifier,'claims':[]})
                            correction['claims'].append({'claim_id':identifier,'reasons':claim.get('reasons',[])})
                            actions.append({'kind':'research_candidate','candidate_id':name})
                        elif identifier in inventory:
                            claim_source=inventory[identifier]
                            if claim_source.get('source')=='candidate_research':
                                name=claim_source['candidate_id']
                                candidate_corrections.setdefault(name,{'claim_id':identifier,'claims':[]})['claims'].append({'claim_id':identifier,'reasons':claim.get('reasons',[])})
                                actions.append({'kind':'research_candidate','candidate_id':name})
                            elif claim_source['source'] in ('census','google_shopping_discovery','amazon_bestsellers','amazon_movers','apify_amazon','helium10','pinterest','google_seasonality','think_with_google','coresight'):
                                actions.append({'kind':'refresh_source','source':claim_source['source']})
                    feedback_by_candidate.update(candidate_corrections)
        text=markdown(report); payload=validation_payload(report,text,det.get('dimensions',{}))
        approved=not issues and not approval_errors(det,independent,payload)
        if not approved and not issues: issues=[issue('publication_rejected')]
        for name,value in (('research.json',report),('validation.json',det),('astra.json',independent),('review-payload.json',payload)): atomic(directory/name,value)
        last.update(report=report,det=det,independent=independent,payload=payload,text=text)
        return {'approved':approved,'issues':issues,'actions':actions,'attempt':number}

    def semantic(value):
        if isinstance(value,dict): return {k:semantic(v) for k,v in value.items() if k not in ('raw_file','raw_hash','retrieved_at','response_bytes')}
        if isinstance(value,list): return [semantic(v) for v in value]
        return value

    def repair(actions,result):
        changed=False; refreshed=set(); repeated=set()
        for action in actions:
            kind=action['kind']
            if kind=='retry_validation': changed=True
            elif kind=='research_candidate':
                name=action['candidate_id']
                if name in repeated: continue
                repeated.add(name); research.pop(name,None)
                feedback_by_candidate[name]={**feedback_by_candidate.get(name,{'issues':result['issues']}),'revision':result['attempt']}
                changed=True
            elif kind=='refresh_source':
                name=action['source']
                if name in refreshed: continue
                refreshed.add(name); old=deepcopy(source.get(name,{}))
                fresh=tools.call('collect_data',actor='orchestrator',base=base,con=con,cfg=cfg,only_sources=[name])['source_status'].get(name,{})
                source[name]=fresh
                # Time alone is not progress for an empty response or unchanged facts.
                refreshed_stale=old.get('retrieved_at','')[:10]!=as_of and fresh.get('retrieved_at','')[:10]==as_of and fresh.get('status') in ('collected','imported')
                changed=changed or digest(semantic(old))!=digest(semantic(fresh)) or refreshed_stale
        return changed

    # Re-review invalidates any earlier release before starting work.
    atomic(out/'final.json',{'run_id':run_id,'orchestration':{'released':False}})
    result=bounded_cycle(evaluate,repair,maximum,emit)
    report=last['report']; det=last['det']; independent=last['independent']; text=last['text']
    dimensions,claim_reasons=delivery_summary(det,independent,result['approved'])
    output=build_email_output(text,result['approved'],dimensions,claim_reasons)
    final={**report,'reviewed_report':last['payload']['report'],'llm_validation':independent,'orchestration':{
        'run_id':run_id,'released':result['approved'],'validated_markdown_sha256':hashlib.sha256(text.encode()).hexdigest(),
        'email_output_sha256':email_output_sha(output)}}
    for name,value in (('research.json',report),('validation.json',det),('astra.json',independent),('review-payload.json',last['payload']),('output.json',output),('final.json',final),('corrections.json',result)):
        atomic(out/name,value)
    (out/'final.md').write_text(text)
    document=status_document(run_id,result['state'],len(result['attempts']),source,result['issues'],result['stop_reason']); document['max_attempts']=maximum
    atomic(out/'service.json',document)
    atomic(out/'status.json',{'run_id':run_id,'status':'approved' if result['approved'] else 'incomplete','state':result['state'],'source_status':source,'llm_validator_status':independent.get('status')})
    return {'status':'approved' if result['approved'] else 'incomplete','state':result['state'],'stop_reason':result['stop_reason'],'attempts':len(result['attempts']),
            'exit_code':0 if result['approved'] else 2,'run_dir':str(out),'run_id':run_id}
