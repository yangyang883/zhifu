import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const schema = JSON.parse(fs.readFileSync(path.join(root, '../artifacts/contracts-v3-rc3/contracts-schema.json'), 'utf8'))
function type(s) {
  if (s.$ref) return s.$ref.split('/').pop()
  if (s.const !== undefined) return JSON.stringify(s.const)
  if (s.enum) return s.enum.map(x => JSON.stringify(x)).join(' | ')
  if (s.anyOf || s.oneOf) return (s.anyOf || s.oneOf).map(type).join(' | ')
  if (s.allOf) return s.allOf.map(type).join(' & ')
  if (s.type === 'array') return `Array<${type(s.items || {})}>`
  if (s.type === 'object' || s.properties) {
    if (!s.properties) return `Record<string, ${typeof s.additionalProperties === 'object' ? type(s.additionalProperties) : 'unknown'}>`
    return '{\n' + Object.entries(s.properties).map(([k,v]) => `  ${JSON.stringify(k)}${(s.required || []).includes(k) ? '' : '?'}: ${type(v)};`).join('\n') + '\n}'
  }
  return ({string:'string',integer:'number',number:'number',boolean:'boolean',null:'null'})[s.type] || 'unknown'
}
const output='// Generated from contracts-v3-rc3/contracts-schema.json. Do not hand-edit.\n'+Object.entries(schema.$defs).map(([name,s])=>`export type ${name} = ${type(s)}\n`).join('\n')
fs.mkdirSync(path.join(root,'src/types'),{recursive:true})
fs.writeFileSync(path.join(root,'src/types/contracts.ts'),output)
console.log(`Generated ${Object.keys(schema.$defs).length} contract types`)
