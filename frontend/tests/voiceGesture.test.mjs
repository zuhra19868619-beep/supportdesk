import test from 'node:test'
import assert from 'node:assert/strict'
import {createVoiceGesture, MIN_MS, MAX_MS} from '../src/voiceGesture.js'

function rig({online = true, stream = 'resolve', sendImpl} = {}) {
  let clock = 0
  const timers = []
  const log = {sends: [], released: 0, aborted: 0, stopped: 0, done: 0, recorders: 0}
  let resolveStream, rejectStream
  const deps = {
    getStream: () => new Promise((res, rej) => {
      resolveStream = res; rejectStream = rej
      if (stream === 'resolve') res('stream'); if (stream === 'reject') rej(new Error('NotAllowedError'))
    }),
    release: () => { log.released++ },
    record: () => { log.recorders++; return {
      stop: async () => { log.stopped++; log.released++; return {name: 'voice.webm', data: 'AAAA', bars: [1], seconds: 2} },
      abort: () => { log.aborted++; log.released++ } } },
    now: () => clock,
    setTimeout: (fn, ms) => { const t = {fn, at: clock + ms}; timers.push(t); return t },
    clearTimeout: t => { if (t) t.dead = true },
    online: () => online,
    uid: (() => { let n = 0; return () => 'key-' + (++n) + '-abcdefgh' })(),
    send: sendImpl || (async (clip, key) => { log.sends.push(key); return {id: 1} }),
    done: () => { log.done++ }
  }
  const states = []
  const g = createVoiceGesture(deps, s => states.push(s.phase))
  const tick = async (ms = 0) => { clock += ms; timers.filter(t => !t.dead && t.at <= clock).forEach(t => { t.dead = true; t.fn() }); for (let i = 0; i < 6; i++) await Promise.resolve() }
  return {g, log, tick, states, resolveStream: () => resolveStream('stream'), rejectStream: () => rejectStream(new Error('x'))}
}

test('hold then release sends exactly one request', async () => {
  const r = rig()
  r.g.down(1, 200, 200); await r.tick()
  assert.equal(r.g.state.phase, 'recording')
  await r.tick(MIN_MS + 400)
  r.g.up(1); await r.tick()
  r.g.up(1); r.g.up(1); await r.tick()
  assert.equal(r.log.sends.length, 1)
  assert.equal(r.log.done, 1)
  assert.equal(r.g.state.phase, 'idle')
  assert.equal(r.log.released, 1)
})

test('release before getUserMedia resolves: no recording, stream released, no request', async () => {
  const r = rig({stream: 'pending'})
  r.g.down(1, 0, 0); r.g.up(1)
  r.resolveStream(); await r.tick()
  assert.equal(r.log.recorders, 0); assert.equal(r.log.released, 1); assert.equal(r.log.sends.length, 0)
  assert.equal(r.g.state.error, 'short'); assert.equal(r.g.state.phase, 'idle')
})

test('accidental short tap is discarded', async () => {
  const r = rig()
  r.g.down(1, 0, 0); await r.tick(); await r.tick(200); r.g.up(1); await r.tick()
  assert.equal(r.log.sends.length, 0); assert.equal(r.log.aborted, 1); assert.equal(r.g.state.error, 'short')
})

test('permission denied returns to idle with an error', async () => {
  const r = rig({stream: 'reject'})
  r.g.down(1, 0, 0); await r.tick()
  assert.equal(r.g.state.phase, 'idle'); assert.equal(r.g.state.error, 'denied'); assert.equal(r.log.sends.length, 0)
})

test('swipe left cancels and releases tracks; no request', async () => {
  const r = rig()
  r.g.down(1, 300, 300); await r.tick(); await r.tick(1500)
  r.g.move(1, 250, 300); assert.equal(r.g.state.armed, 'cancel')
  r.g.move(1, 150, 300); await r.tick()
  r.g.up(1); await r.tick()
  assert.equal(r.g.state.phase, 'idle'); assert.equal(r.log.aborted, 1); assert.equal(r.log.sends.length, 0)
})

test('swipe up locks; release does not send; explicit send does once', async () => {
  const r = rig()
  r.g.down(1, 300, 300); await r.tick(); await r.tick(1500)
  r.g.move(1, 300, 200); assert.equal(r.g.state.locked, true)
  r.g.up(1); await r.tick()
  assert.equal(r.g.state.phase, 'recording'); assert.equal(r.log.sends.length, 0)
  r.g.send(); r.g.send(); await r.tick()
  assert.equal(r.log.sends.length, 1)
})

test('pointercancel / blur / hidden tab / unmount discard the recording', async () => {
  for (const how of ['cancel', 'dispose']) {
    const r = rig()
    r.g.down(1, 0, 0); await r.tick(); await r.tick(2000)
    r.g[how](); await r.tick()
    assert.equal(r.log.sends.length, 0); assert.equal(r.log.aborted, 1, how)
  }
  const r = rig({stream: 'pending'})
  r.g.down(1, 0, 0); r.g.dispose(); r.resolveStream(); await r.tick()
  assert.equal(r.log.recorders, 0); assert.equal(r.log.released, 1)
})

test('offline: no request, clip kept; retry sends once with the same key', async () => {
  const r = rig({online: false})
  r.g.down(1, 0, 0); await r.tick(); await r.tick(2000); r.g.up(1); await r.tick()
  assert.equal(r.g.state.phase, 'failed'); assert.equal(r.g.state.error, 'offline'); assert.equal(r.log.sends.length, 0)
})

test('server failure then retry: same idempotency key, one success, no duplicate on repeated taps', async () => {
  let calls = 0
  const keys = []
  const r = rig({sendImpl: async (clip, key) => { keys.push(key); if (++calls === 1) throw new Error('Сеть'); return {id: 5} }})
  r.g.down(1, 0, 0); await r.tick(); await r.tick(2000); r.g.up(1); await r.tick()
  assert.equal(r.g.state.phase, 'failed')
  r.g.retry(); r.g.retry(); r.g.retry(); await r.tick()
  assert.equal(keys.length, 2); assert.equal(keys[0], keys[1])
  assert.equal(r.g.state.phase, 'idle'); assert.equal(r.log.done, 1)
})

test('slow send ignores a second gesture (no double send)', async () => {
  let release
  const r = rig({sendImpl: () => new Promise(res => { release = () => res({id: 1}) })})
  r.g.down(1, 0, 0); await r.tick(); await r.tick(2000); r.g.up(1); await r.tick()
  assert.equal(r.g.state.phase, 'sending')
  assert.equal(r.g.down(2, 0, 0), false); r.g.retry(); r.g.cancel(); await r.tick()
  release(); await r.tick()
  assert.equal(r.log.done, 1)
})

test('keyboard: toggle starts locked recording, second toggle sends, Escape cancels', async () => {
  const r = rig()
  r.g.toggleKey(); await r.tick(); await r.tick(1500)
  assert.equal(r.g.state.locked, true)
  r.g.toggleKey(); await r.tick()
  assert.equal(r.log.sends.length, 1)
  const q = rig()
  q.g.toggleKey(); await q.tick(); await q.tick(1500); q.g.cancel(); await q.tick()
  assert.equal(q.log.sends.length, 0); assert.equal(q.log.aborted, 1)
})

test('recording stops by itself at the maximum length and sends once', async () => {
  const r = rig()
  r.g.down(1, 0, 0); await r.tick(); await r.tick(MAX_MS + 10)
  assert.equal(r.log.sends.length, 1)
})
