import test from 'node:test'
import assert from 'node:assert/strict'
import { summarizeImpact } from '../src/impact.ts'

const e = { guarded:'model', policy_versions:['safety@1','contact@2'], policy_hits:['safety@1'],
  blocking_policies:[], origin:'proxy', decision:'allow', shadow_decision:'block' }

test('excludes previews, attributes shared policies and groups by endpoint', () => {
  const r = summarizeImpact([e, {...e,origin:'playground'}, {...e,origin:'sample'},
    {...e,guarded:'tools',policy_hits:['contact@2'],blocking_policies:['contact@2'],decision:'block',shadow_decision:'allow'}])
  assert.equal(r.compared, 2)
  assert.equal(r.extra, 1)
  assert.equal(r.missed, 1)
  assert.equal(r.policies.length, 4)
  assert.equal(r.policies.find(p => p.guarded==='tools' && p.policy==='contact@2').blocks, 1)
  assert.equal(r.policies.find(p => p.guarded==='model' && p.policy==='safety@1').blocks, 0)
})

test('does not report an unavailable judge or missing legacy telemetry as a match', () => {
  const r = summarizeImpact([{...e,policy_hits:undefined,shadow_decision:'error'}])
  assert.equal(r.errors, 1)
  assert.equal(r.compared, 0)
  assert.deepEqual(r.policies, [])
})
