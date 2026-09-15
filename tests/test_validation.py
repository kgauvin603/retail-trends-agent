from retail_trends_agent.core import db,insert
from retail_trends_agent.validate import validate
from retail_trends_agent.providers import collect_census
from retail_trends_agent.core import import_google_trends, research
def test_unsupported_claim_gated(tmp_path):
 con=db(tmp_path/'x.db'); report={'candidates':[{'source':'amazon_movers','product':'x','metric':'rank','unit':'rank','evidence':['https://x'],'periods':{'7':{'growth':.2,'status':'ok'},'30':{'growth':None,'status':'incomplete'},'365':{'growth':None,'status':'incomplete'}}}], 'rankings':{},'as_of':'2025-01-01','limitations':[]}
 out=validate(con,report); assert out['validation']['checks'][0]['status']=='fail'; assert out['verified_rankings']=={}
def test_stale_fails_or_warns(tmp_path):
 raw=tmp_path/'raw.csv'; raw.write_text('x'); from retail_trends_agent.core import sha
 con=db(tmp_path/'x.db'); insert(con,[('x','p','US','m','u','2024-01-01',1,'https://x','2024-01-01T00:00:00+00:00',str(raw),sha(raw),'watchlist',0)])
 report={'candidates':[{'source':'x','product':'p','geography':'US','metric':'m','unit':'u','evidence':['https://x'],'periods':{'7':{'growth':None,'window':['2024-12-25','2025-01-01'],'prior_window':['2024-12-18','2024-12-25']},'30':{'growth':None,'window':['2024-12-02','2025-01-01'],'prior_window':['2024-11-02','2024-12-02']},'365':{'growth':None,'window':['2024-01-02','2025-01-01'],'prior_window':['2023-01-02','2024-01-02']}}}], 'rankings':{},'as_of':'2025-01-01','limitations':[]}
 assert validate(con,report)['validation']['checks'][0]['status']=='warn'
def test_unconfigured_provider_is_truthful(tmp_path, monkeypatch):
 monkeypatch.delenv('CENSUS_API_KEY',raising=False)
 assert collect_census(tmp_path)['status'] in ('unavailable','manual_download_required','collected')
def test_recomputes_tampering_and_gates_per_period(tmp_path):
 con=db(tmp_path/'x.db')
 for name, bump in [('widget',20),('gadget',15)]:
  p=tmp_path/(name+'.csv'); p.write_text('Category: All\n\nDay,'+name+': (United States)\n'+'\n'.join('2025-01-%02d,%d'%(i,(bump if i>=8 else 10)) for i in range(1,15)))
  import_google_trends(con,p)
 report=research(con,'2025-01-15',1); report['configuration']={'top_n':1}
 assert report['rankings']['google_trends|search_interest_index|index_0_100|7']==['widget']
 out=validate(con,report)
 assert out['verified_rankings']['google_trends|search_interest_index|index_0_100|7']==['widget']
 # 30/365 warnings do not suppress the passing 7d claim.
 assert any(x['status']=='pass' and x['claim'].endswith('/ 7d') for x in out['validation']['checks'])
 report['candidates'][0]['periods']['7']['growth']=99
 bad=validate(con,report)
 assert any('does not equal recomputation' in ' '.join(x['reasons']) for x in bad['validation']['checks'])
