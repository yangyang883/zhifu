import sys,json; sys.path.insert(0,"/workspace/zhifu-catalog-base")
import backend.app.recommendation_task as rt
from backend.app.recommendation_task import parse_objectives, recall, semantic_terms, FACTORS, match_skills
from types import SimpleNamespace

objs_raw={"objectives":[
 {"skill":"数据库系统原理","terms":["ACID","B+树"],"capabilities":["设计事务处理机制","分析索引结构性能"],"domains":["计算机科学"],"weight":"core","gap":"build","foundation":"unknown"},
 {"skill":"操作系统内核机制","terms":["虚拟内存","I/O调度"],"capabilities":["实现持久化存储接口","协调磁盘与缓存一致性"],"domains":["计算机科学"],"weight":"core","gap":"explore","foundation":"unknown"},
 {"skill":"数据结构与算法优化","terms":["LSM树","哈希连接"],"capabilities":["选型与实现存储引擎核心结构","优化查询执行路径"],"domains":["计算机科学"],"weight":"foundation","gap":"build","foundation":"unknown"},
 {"skill":"并发编程与同步控制","terms":["锁管理","MVCC"],"capabilities":["构建线程安全的查询处理器"],"domains":["软件工程"],"weight":"support","gap":"explore","foundation":"unknown"},
 {"skill":"形式化建模与验证","terms":["TLA+","状态机"],"capabilities":["建模分布式事务协议"],"domains":["计算机科学"],"weight":"advanced","gap":"explore","foundation":"unknown"},
]}
rows=parse_objectives(json.dumps(objs_raw),{"valid":5,"compat":False})
cap=json.load(open("data/course_capability.json"))["courses"]
catalog={}
for r in cap:
    c=r.get("capability") or {}
    catalog[r["code"]]={"name":r["name"],"category":"专业课程",
        "skill_tags":"、".join(c.get("knowledge_topics",[])+c.get("capabilities",[])+c.get("application_domains",[])),
        "discipline":c.get("discipline",""),"code":r["code"]}
hits,usable=recall(catalog,rows)
# 计算每个code最佳命中
best={}
for oi,g in hits.items():
    for code,(lvl,term,key) in g.items():
        kind="domain" if key in rt.ANALYTICAL_FIELDS else lvl
        fac=FACTORS[kind]*(0.5 if key in rt.ANALYTICAL_FIELDS else 1)
        rel=round((rt.WEIGHT_BASE.get(rows[oi].weight,16)-min(oi,6))*fac,1)
        score=rel+round({"build":25,"extend":18,"explore":8}[rows[oi].gap]*{"direct":1.0,"synonym":1.0,"capability":0.8,"domain":0.3}[lvl],1)
        if code not in best or score>best[code]["score"]:
            best[code]={"score":score,"rel":rel,"skill":rows[oi].skill,"lvl":lvl,"kind":kind,"term":term,"field":key}
# 目标课
focus=["BDT214","BDT202","BDT209","BDT201","BDT102","AIF111","CMP205"]
print(f"{'代码':<8}{'名称':<18}{'类别':<8}{'存在':<5}{'适用':<5}{'候选':<5}{'召回':<5}{'关联能力':<16}{'命中字段':<10}{'强度':<6}{'权重':<6}{'个人基础':<7}{'其他':<6}{'总分':<6}{'过滤原因'}")
for code in focus:
    row=catalog.get(code)
    b=best.get(code)
    exists="是" if row else "否"
    if code=="AIF111": exists="通识目录"
    print(f"{code:<8}{(row['name'] if row else '-'):<18}{(row['category'] if row else '-'):<8}{exists:<5}{'是' if row else '否':<5}{'是' if row else '否':<5}{'是' if b else '否':<5}{(b['skill'] if b else '-'):<16}{(b['field'] if b else '-'):<10}{(b['kind'] if b else '-'):<6}{(b['rel'] if b else 0):<6}{'build+25' if b and rows[0].gap=='build' else '-':<7}{'-':<6}{(b['score'] if b else 0):<6}{'核心能力名未覆盖课名/标签为数据科学方向' if code=='BDT214' else ''}")
print("\n=== 最终排名(前12) ===")
for i,(code,b) in enumerate(sorted(best.items(),key=lambda x:-x[1]['score'])[:12],1):
    print(f"{i:>2}. {code} {catalog[code]['name']:<16} {b['score']:>5} [{b['skill']}/{b['kind']}/{b['field']}]")
