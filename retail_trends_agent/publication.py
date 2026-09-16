"""One fail-closed publication policy for email and future API clients."""
import hashlib
import json
import re
from pathlib import Path

DIMENSIONS = ('accuracy', 'completeness', 'quality')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def all_pass(validation):
    return isinstance(validation, dict) and all(isinstance(validation.get(k), dict) and validation[k].get('status') == 'pass' for k in DIMENSIONS)


def approval_errors(deterministic, independent, payload):
    from .llm_agents import strict_validator_errors, expected_validation_ids
    if not all(isinstance(v,dict) for v in (deterministic,independent,payload)): return ['malformed_review']
    errors = []
    if not isinstance(deterministic.get('report',{}),dict): return ['malformed_review']
    if deterministic.get('ok') is not True or not all_pass(deterministic.get('dimensions')):
        errors.append('deterministic_not_pass')
    checks = deterministic.get('report', {}).get('validation', {}).get('checks', [])
    if not isinstance(checks,list) or not checks or any(not isinstance(x,dict) or x.get('status') != 'pass' for x in checks): errors.append('claim_checks_not_pass')
    ids = expected_validation_ids(payload)
    if not ids: errors.append('claim_inventory_missing')
    if independent.get('status') != 'ok': return errors + ['independent_review_unavailable']
    result = independent.get('result', {})
    if not isinstance(result,dict): return errors+['independent_contract_invalid']
    expected = digest(payload)
    try: invalid = strict_validator_errors(result, expected, ids)
    except (KeyError, TypeError, ValueError): invalid = ['malformed_verdict']
    if invalid or independent.get('report_digest') != expected: errors.append('independent_contract_invalid')
    if result.get('approved') is not True or not all_pass(result): errors.append('independent_not_pass')
    claims = result.get('claims', [])
    if not isinstance(claims,list) or not claims or any(not isinstance(c,dict) or any(c.get(k)!='pass' for k in DIMENSIONS) for c in claims): errors.append('independent_claims_not_pass')
    urls = set(independent.get('response_metadata', {}).get('source_urls', []))
    if not independent.get('response_metadata', {}).get('web_search_completed'): errors.append('independent_web_search_missing')
    if isinstance(claims,list):
        for c in claims:
            evidence=c.get('evidence_urls',[]) if isinstance(c,dict) else []
            if not evidence or not all(isinstance(u,str) and u in urls for u in evidence):
                errors.append('claim_citations_unverified'); break
    return sorted(set(errors))


def run_directory(base, run_id):
    if not isinstance(run_id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,159}',run_id): raise ValueError('invalid run id')
    root=(Path(base)/'runtime/runs').resolve(); directory=root/run_id
    if directory.resolve().parent != root: raise ValueError('invalid run location')
    return directory


def release_errors(base, run_id, output):
    """Recheck the actual saved proof, not a caller's approved boolean."""
    from .tools import email_output_sha, validate_email_output
    try:
        validate_email_output(output)
        if output['validation']['approved'] is not True or not all_pass(output['validation']): return ['output_not_pass']
        directory=run_directory(base,run_id)
        final=json.loads((directory/'final.json').read_text())
        det=json.loads((directory/'validation.json').read_text())
        independent=json.loads((directory/'astra.json').read_text())
        payload=json.loads((directory/'review-payload.json').read_text())
        meta=final['orchestration']
        errors=approval_errors(det,independent,payload)
        if final.get('run_id')!=run_id or meta.get('run_id')!=run_id or meta.get('released') is not True: errors.append('release_not_approved')
        if meta.get('email_output_sha256')!=email_output_sha(output): errors.append('output_digest_mismatch')
        if payload.get('report_markdown')!=output['report_markdown'] or meta.get('validated_markdown_sha256')!=hashlib.sha256(output['report_markdown'].encode()).hexdigest(): errors.append('reviewed_content_mismatch')
        if payload.get('report')!=final.get('reviewed_report'): errors.append('reviewed_report_mismatch')
        return errors
    except (OSError, ValueError, TypeError, KeyError, AttributeError): return ['release_proof_missing_or_invalid']
