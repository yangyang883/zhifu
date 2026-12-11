import type { ChatTurnResponse, CurriculumKey, RuleIssue, PlanCandidatePayload } from '../types/contracts'
export const curricula: CurriculumKey[] = [
  {cohort:2024,major_code:'DEMO-AI',program_track:'standard',curriculum_id:'demo-ai-2024',curriculum_version:'demo-v1'},
  {cohort:2025,major_code:'DEMO-DS',program_track:'standard',curriculum_id:'demo-ds-2025',curriculum_version:'demo-v1'},
]
export const majorName = (c: CurriculumKey) => ({'DEMO-AI':'人工智能','DEMO-DS':'数据科学与大数据技术'}[c.major_code] || c.major_code)
export const courses = [
  {code:'DEMO-101',name:'机器学习基础',credits:3,group:'专业核心',reason:'衔接编程与数学基础'},
  {code:'DEMO-102',name:'数据库系统',credits:3,group:'专业核心',reason:'构建数据组织与管理能力'},
  {code:'DEMO-103',name:'算法设计与分析',credits:3,group:'专业核心',reason:'巩固算法设计与问题求解'},
  {code:'DEMO-104',name:'科技伦理与社会',credits:2,group:'通识选修',reason:'拓展技术的人文视角'},
  {code:'DEMO-105',name:'数据可视化',credits:2,group:'专业选修',reason:'加强数据分析与表达'},
  {code:'DEMO-106',name:'概率统计进阶',credits:3,group:'学科基础',reason:'衔接后续统计建模课程'},
]
export const demoCredits = [{name:'通识教育',earned:24,required:40},{name:'学科基础',earned:28,required:40},{name:'专业课程',earned:20,required:60},{name:'实践环节',earned:6,required:20}]
export function makeResponse(curriculum: CurriculumKey, message: string, version: number, preview=false): ChatTurnResponse {
  const id=`demo-${version}-${curriculum.cohort}`
  if (!preview) return {request_id:id, session_id:`local-${curriculum.cohort}`, student_id:'demo-student',
    status:'mock', source:'mock', coverage:'PENDING', curriculum,
    message:'演示模式只提供示例规划和本机偏好操作。开放式课程、选课和职业咨询需要连接真实后端。',
    plans:[], issues:[], state_delta:[], memory_candidates:[], audit:null, plan:null, planning:null}
  const issue: RuleIssue={rule_id:'DEMO-SCHEDULE',status:'UNKNOWN',message:'尚未取得真实教学班时间，暂不能判断早八与时间冲突。',unknown_reason:'缺少当期开课时间数据',evidence_level:'UNKNOWN',source_ref:'本地演示 fixture · 非官方课程资料',curriculum}
  const candidate=(label:string,codes:string[]):PlanCandidatePayload=>({candidate_id:`${id}-${label}`,label,course_codes:codes,total_credits:codes.reduce((s,c)=>s+(courses.find(x=>x.code===c)?.credits || 0),0),valid:true,has_unknown:true,unknown_count:1,hard_issues:[issue],is_simulated:true,diff_summary:label==='方案 A'?'优先安排专业核心，保持循序渐进。':'减少一门课程，给自主学习留出空间。',unmet_preferences:['上课时间待核实'],evidence_refs:['frontend/src/mocks/chat.ts']})
  const simulation=/如果|假设|推演|延后/.test(message)
  const requested=Number(message.match(/(\d{1,2})\s*学分/)?.[1])
  const budget=requested || 16
  const selection=courses.filter(c=>!simulation || c.code!=='DEMO-101')
  const picked:string[]=[];let sum=0
  for (const c of selection) if (sum+c.credits<=budget) {picked.push(c.code);sum+=c.credits}
  const a=candidate('方案 A',picked),b=candidate('方案 B',picked.slice(0,-1))
  const hasGoal=requested>0
  return {request_id:id,session_id:`local-${curriculum.cohort}`,student_id:'demo-student',status:'mock',source:'mock',coverage:'PENDING',curriculum,
    message:simulation?'这是只读情景预览：暂时移除“机器学习基础”，比较调整后的课程组合。原方案与偏好均未修改。':`我整理了两种演示课程组合${hasGoal?`，按不超过 ${requested} 学分筛选`:''}。方案 A 优先专业基础，方案 B 留出更多自主学习空间。\n\n两种方案都缺少真实教学班时间，暂不能保证无早八或无冲突。你可以继续调整目标，或查看右侧规则依据。`,
    plans:[],issues:[issue],state_delta:[],memory_candidates:[],audit:null,plan:null,
    planning:{request_id:id,student_id:'demo-student',curriculum,is_simulated:true,planning_status:picked.length?'OK':'INSUFFICIENT_CANDIDATES',plan_candidates:picked.length?[a,b].filter(c=>c.course_codes.length>0):[],truncated:false,enumerated_count:2,errors:[],warnings:['全部课程及学分为界面演示数据'],relaxations:[],scenario_diff:simulation?{added_courses:[],removed_courses:['DEMO-101'],credit_delta:-3,summary:'演示：延后机器学习基础，具体先修影响须查询正式规则。'}:null}}
}
