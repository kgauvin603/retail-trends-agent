"""Bounded repair orchestration. No relaxed verdicts and no transport side effects."""
from copy import deepcopy


def bounded_cycle(evaluate, repair, max_attempts=3, record=lambda event:None):
    limit=max(1,min(3,int(max_attempts))); history=[]; feedback=[]
    for number in range(1,limit+1):
        record({'state':'validating','attempt':number})
        result=evaluate(number,feedback)
        history.append({'attempt':number,'approved':result['approved'],'issues':deepcopy(result['issues'])})
        if result['approved']:
            return {**result,'state':'approved','stop_reason':'all_pass','attempts':history}
        if number==limit:
            return {**result,'state':'blocked','stop_reason':'attempt_limit','attempts':history}
        actions=result.get('actions',[])
        if not actions:
            return {**result,'state':'blocked','stop_reason':'external_action_required','attempts':history}
        record({'state':'repairing','attempt':number,'issues':deepcopy(result['issues'])})
        changed=repair(actions,result)
        if not changed:
            return {**result,'state':'blocked','stop_reason':'no_progress','attempts':history}
        feedback=deepcopy(result['issues'])
    raise AssertionError('unreachable')


def issue(code, source=None, candidate_id=None):
    messages={
      'coverage_incomplete':'Required product or period coverage is incomplete; additional source evidence is needed.',
      'source_unavailable':'A required source has no verified current observations.',
      'source_integrity':'Saved observations failed integrity or freshness checks.',
      'validator_contract':'Deterministic validation failed or returned an invalid contract.',
      'credit_balance_exhausted':'Model API credit is exhausted. Restore credit before retrying.',
      'model_unconfigured':'Model access is not configured.',
      'model_request_failed':'The model request did not complete successfully.',
      'research_rejected':'Candidate research needs correction using the validator feedback.',
      'independent_not_pass':'Independent accuracy, completeness, or quality review did not pass.',
      'publication_rejected':'Publication proof or a claim-level check did not pass.',
      'replay_not_publishable':'Replay runs cannot be published.',
    }
    return {'code':code,'message':messages.get(code,'Review is required.'),'source':source,'candidate_id':candidate_id}
