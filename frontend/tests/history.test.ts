import {beforeEach, expect, it, vi} from 'vitest'
import {createWorkbench} from '../src/stores/workbench'
import {curricula} from '../src/mocks/chat'
import {getCurricula, getSession, listSessions, readSession} from '../src/api/client'

vi.mock('../src/api/client', () => ({
  ApiError: class extends Error {}, chatTurn: vi.fn(), getCurricula: vi.fn(),
  getSession: vi.fn(), readSession: vi.fn(), listSessions: vi.fn(),
}))
class Storage {
  data=new Map<string,string>()
  getItem(key:string){return this.data.get(key) ?? null}
  setItem(key:string,value:string){this.data.set(key,value)}
  removeItem(key:string){this.data.delete(key)}
}
const curriculum=curricula[0]!
const oldMessages=[{id:'old:0:0',role:'user' as const,text:'下学期怎么选课'},
  {id:'old:0:1',role:'assistant' as const,text:'已保存的回复'}]
const state=(id:string)=>({session_id:id,state_version:0,revision:id==='old'?1:0,
  curriculum,result:null,memories:[],messages:id==='old'?oldMessages:[]})
beforeEach(()=>{
  vi.clearAllMocks()
  vi.stubGlobal('window',{location:{search:'?mode=api'}})
  vi.stubGlobal('sessionStorage',new Storage())
  vi.stubGlobal('localStorage',new Storage())
  vi.mocked(getCurricula).mockResolvedValue([curriculum])
  vi.mocked(listSessions).mockResolvedValue([{session_id:'old',title:'下学期怎么选课',updated_at:'2026-12-20',message_count:2}])
  vi.mocked(readSession).mockImplementation(async id=>state(id))
  vi.mocked(getSession).mockResolvedValue({session_id:'new',state_version:0})
})
it('restores the latest dialogue, retains the list after new chat, and reopens history',async()=>{
  const vm=createWorkbench()
  await vm.setMode('api')
  expect(vm.messages.value).toEqual(oldMessages)
  await vm.newChat()
  expect(vm.messages.value).toEqual([])
  expect(vm.sessions.value).toHaveLength(1)
  await vm.openSession('old')
  expect(vm.currentSessionId.value).toBe('old')
  expect(vm.messages.value).toEqual(oldMessages)
  expect(JSON.parse(sessionStorage.getItem('pathpilot-current-session')!).id).toBe('old')
})
it('does not discard a pending answer or the current dialogue on history read failure',async()=>{
  const vm=createWorkbench()
  await vm.setMode('api')
  vm.pending.value=true
  await vm.newChat()
  expect(getSession).not.toHaveBeenCalled()
  expect(vm.messages.value).toEqual(oldMessages)
  vm.pending.value=false
  vi.mocked(readSession).mockRejectedValueOnce(new Error('读取失败'))
  await vm.openSession('missing')
  expect(vm.messages.value).toEqual(oldMessages)
  expect(vm.error.value).toBe('读取失败')
})
