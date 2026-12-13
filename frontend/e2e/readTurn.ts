import type {Page,Response} from '@playwright/test'

// Chromium may discard no-store streaming bodies before Playwright asks for them.
// Observe a clone of the real response in the test page without issuing a second turn.
export async function observeTurns(page:Page){
  await page.addInitScript(()=>{
    const original=window.fetch
    window.fetch=async (...args)=>{
      const response=await original(...args)
      if(response.url.endsWith('/chat/turn') && response.headers.get('content-type')?.includes('application/x-ndjson')){
        const target=window as Window & {lastStream?:Promise<string>}
        target.lastStream=response.clone().text()
      }
      return response
    }
  })
}

export async function readTurn(response:Response){
  if(!response.headers()['content-type']?.includes('application/x-ndjson'))return response.json()
  await response.finished()
  const raw=await response.frame().evaluate(()=>(window as Window & {lastStream?:Promise<string>}).lastStream)
  const events=(raw || '').trim().split('\n').map(line=>JSON.parse(line))
  const final=events.at(-1)
  if(!final?.result)throw new Error(final?.failure?.message || 'No final response')
  const text=events.map(e=>e.text || '').join('')
  if(!events.some(e=>e.stage) || (text && text!==final.result.message))throw new Error('Incomplete stream')
  return final.result
}
