"""只读诊断：复现 case3 fixture 的 4 轮，打印恢复轮的真实工具参数与 trace。不修改测试。"""
import json, tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app import business_http as bh
from backend.app.business_http import initialize_dev
from ai.provider import ProviderConfig, QwenProvider, ModelResponse

path = Path(tempfile.mkdtemp(prefix='f06case3_'))/'scope.sqlite'
initialize_dev(path, phase2=True)
import os
for k,v in dict(DEV_DB=str(path),DEV_TOKEN='x'*32,IDENTITY_MODE='isolated-dev',
                AI_MODE='qwen',AGENT_PROTOCOL='native').items():
    os.environ['PATHPILOT_'+k]=v
goals=[]
def model(self,messages,*,request_id,**kw):
    data=json.loads(messages[-1]['content'])
    if 'recorded_courses' in data:
        goals.append(data['goal'])
        term='数据库' if len(goals)==1 else '算法'
        answer={'objectives':[{'skill':term,'domains':[term],'terms':[term],'weight':'core'}]}
    elif '顺序' in data['question']:
        answer={'operation':'sequence'}
    elif '方案' in data['question']:
        answer={'deliverable':'semester','action_quote':'生成选课方案','plan':{'max_credits':25}}
    else:
        answer={'operation':'recommend_courses','count':2}
        if '假设' in data['question']:
            answer.update(target_scope='hypothetical',topic_quote='算法研究')
        else:
            answer.update(goal_quote='数据库开发')
    return ModelResponse(json.dumps(answer,ensure_ascii=False),request_id,'fixture','qwen','')
with patch.object(ProviderConfig,'from_env',lambda:ProviderConfig('http://unused','fixture','fake')), \
     patch.object(ProviderConfig,'check_real_call',lambda self:None), \
     patch.object(QwenProvider,'chat_json',model):
    with TestClient(bh.app,headers={'Authorization':'Bearer '+'x'*32,'X-State-Version':'0'}) as c:
        sid=c.post('/sessions').json()['session_id']
        def ask(text):
            r=c.post('/chat/turn',json={'session_id':sid,'message':text},headers={'accept':'application/x-ndjson'})
            ev=json.loads(r.text.strip().splitlines()[-1]); return ev
        for i,msg in enumerate(['我的目标是数据库开发，推荐两门课程','假设方向换成算法研究，推荐两门课程',
                               '那这几门按什么顺序学？','回到原目标，之前几门按什么顺序学？'],1):
            ev=ask(msg); cards=ev.get('cards') or {}; rec=cards.get('recommend_courses') or {}
            rows=rec.get('recommendations') or []
            codes=[x['course']['code'] for x in rows]
            tr=cards.get('recommendationTrace') or {}
            print(f'--- turn{i}: {msg}')
            print('   codes=',codes,' tools=',cards.get('tools'))
            print('   trace=',json.dumps({k:tr.get(k) for k in ('task','deliverable','decision','decisionBasis','targetScope','executed','status','goalSource')},ensure_ascii=False)[:500])
            print('   rec keys=',list(rec.keys())[:15],' goal=',rec.get('goal'),' queries=',rec.get('queries'))
print('goals=',goals)
