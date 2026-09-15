import sqlite3
from datetime import date,timedelta
from retail_trends_agent.core import growth,seasonal,windows
def rows(n=30, base=10):
 end=date(2025,1,31); return [{'observed_at':str(end-timedelta(days=i+1)),'value':base} for i in range(n)]
def test_windows_complete_and_normalized():
 a,b,c,d=windows('2025-01-31')[7]; x=rows(14); x[:7]=[dict(v,value=20) for v in x[:7]]
 assert growth(x,a,b,c,d)==(1.0,'ok')
def test_zero_and_missing_history():
 a,b,c,d=windows('2025-01-31')[7]
 assert growth([dict(v,value=0) for v in rows(14)],a,b,c,d)[1]=='zero baseline'
 assert 'incomplete' in growth(rows(3),a,b,c,d)[1]
def test_seasonal_requires_two_cycles(): assert 'insufficient' in seasonal(rows(40),'2025-01-31')[1]
def test_seasonal_evidence_and_duplicates():
 end=date(2025,1,1); x=[{'observed_at':str(end-timedelta(days=i+1)),'value':10} for i in range(730)]
 assert seasonal(x,'2025-01-01')[0] == 0
 x.append({'observed_at':x[0]['observed_at'],'value':99})
 a,b,c,d=windows('2025-01-01')[7]
 assert growth(x,a,b,c,d)[1]=='duplicate conflicting observation'
