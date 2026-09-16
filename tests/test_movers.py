from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import requests
from retail_trends_agent.amazon_movers import parse_movers, access_challenge, collect_movers, verify_movers, URL


def card(rank=1,asin='B012345678',current=10,prior=30,percent=200):
    return f'<div id="p13n-asin-index-{rank}"><div data-asin="{asin}"><span class="zg-bdg-text">#{rank}</span><img alt="Example product"><span>{percent}%</span><span>Sales rank: {current:,} (was {prior:,})</span></div></div>'


def test_robot_telemetry_is_not_a_challenge():
    html='<title>Amazon Movers &amp; Shakers</title><script>CBI_ROBOT_MITIGATION; robotdetection; captcha</script>'+card()
    assert not access_challenge(html)
    code,rows=parse_movers(html)
    assert code=='ok' and rows[0]['rank_increase_pct']==200 and rows[0]['previous_sales_rank']==30


def test_actual_challenge_empty_and_parser_failure_are_distinct():
    assert parse_movers('<form action="/errors/validateCaptcha"><input id="captchacharacters"></form>')[0]=='access_challenge'
    assert parse_movers('<p>Sorry, there are no movers and shakers available in this category. Please check back later.</p>')==('source_empty',[])
    assert parse_movers('<h1>Movers &amp; Shakers</h1><div id="zg-right-col"></div>')==('empty_response',[])
    assert parse_movers(card().replace('Sales rank:','Unknown:'))==('parse_error',[])
    assert parse_movers(card(percent=800))==('invalid_rank_change',[])
    assert parse_movers(card()+card())==('duplicate_products',[])
    assert parse_movers(card(rank=2))==('incomplete_ranking',[])


def test_collect_saves_diagnostics_and_revalidation_catches_tampering(tmp_path):
    html=card()
    class Response:
        status_code=200; url=URL; text=html; content=html.encode()
    out=collect_movers(tmp_path,lambda *a,**k:Response())
    assert out['status']=='collected' and out['records']==1 and out['http_status']==200
    assert not verify_movers(out)
    bad=deepcopy(out); bad['rows'][0]['current_sales_rank']=1
    assert verify_movers(bad)
    Response.text='<p>Sorry, there are no movers and shakers available in this category.</p>'; Response.content=Response.text.encode()
    empty=collect_movers(tmp_path,lambda *a,**k:Response())
    assert empty['code']=='source_empty' and not empty['retryable'] and empty['records']==0
    Response.status_code=503
    unavailable=collect_movers(tmp_path,lambda *a,**k:Response())
    assert unavailable['code']=='http_error' and unavailable['retryable']
    def timeout(*a,**k): raise requests.Timeout()
    assert collect_movers(tmp_path,timeout)['code']=='timeout'


def test_legacy_product_card_and_real_challenge_text():
    html=card().replace('<div id="p13n-asin-index-1">','<li class="zg-item-immersion">')
    html=html[:-6]+'</li>'
    assert parse_movers(html)[0]=='ok'
    assert access_challenge('<h1>Enter the characters you see below</h1>')
