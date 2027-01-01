// Hold-to-record state machine. Pure logic: every side effect is injected, so it is unit-tested without a browser.
export const MIN_MS = 600
export const MAX_MS = 45000
export const SWIPE_CANCEL = 90
export const SWIPE_HINT = 45
export const SWIPE_LOCK = 70

export function createVoiceGesture(deps, notify) {
  let state = {phase: 'idle', locked: false, armed: '', error: ''}
  let run = 0, rec = null, t0 = 0, origin = null, pointer = null
  let released = false, lockOnStart = false, clip = null, key = '', deadline = null, sending = false, disposed = false

  const set = patch => { state = {...state, ...patch}; notify(state) }
  const idle = error => set({phase: 'idle', locked: false, armed: '', error: error || ''})
  const drop = () => {
    run++
    deps.clearTimeout(deadline); deadline = null
    if (rec) { rec.abort(); rec = null }
  }

  function begin(id, x, y, locked) {
    if (disposed || state.phase !== 'idle') return false
    const mine = ++run
    released = false; lockOnStart = locked; origin = {x, y}; pointer = id
    set({phase: 'starting', locked: false, armed: '', error: ''})
    deps.getStream().then(stream => {
      if (disposed || mine !== run) { deps.release(stream); return }
      if (released) { deps.release(stream); idle('short'); return }
      rec = deps.record(stream)
      t0 = deps.now()
      deadline = deps.setTimeout(() => finish(), MAX_MS)
      set({phase: 'recording', locked: lockOnStart})
    }, () => {
      if (disposed || mine !== run) return
      idle('denied')
    })
    return true
  }

  function finish() {
    if (state.phase !== 'recording') return
    const mine = run
    deps.clearTimeout(deadline); deadline = null
    if (deps.now() - t0 < MIN_MS) { drop(); idle('short'); return }
    const current = rec; rec = null
    set({phase: 'processing', armed: ''})
    current.stop().then(result => {
      if (disposed || mine !== run) return
      if (!result) { idle('empty'); return }
      clip = result; key = deps.uid()
      submit()
    }, () => { if (!disposed && mine === run) idle('empty') })
  }

  function submit() {
    if (sending || !clip || disposed) return
    if (!deps.online()) { set({phase: 'failed', error: 'offline'}); return }
    sending = true
    set({phase: 'sending', error: ''})
    deps.send(clip, key).then(result => {
      sending = false
      clip = null; key = ''
      if (disposed) return
      idle('')
      deps.done(result)
    }, e => {
      sending = false
      if (!disposed) set({phase: 'failed', error: (e && e.message) || 'failed'})
    })
  }

  return {
    get state() { return state },
    down: (id, x, y) => begin(id, x, y, false),
    toggleKey() {
      if (state.phase === 'idle') return begin('key', 0, 0, true)
      if (state.phase === 'recording' && state.locked) { finish(); return true }
      return false
    },
    move(id, x, y) {
      if (state.phase !== 'recording' || state.locked || id !== pointer) return
      const dx = x - origin.x, dy = y - origin.y
      if (dy < -SWIPE_LOCK && Math.abs(dx) < SWIPE_CANCEL) { set({locked: true, armed: ''}); return }
      if (dx < -SWIPE_CANCEL) { drop(); idle(''); return }
      const armed = dx < -SWIPE_HINT ? 'cancel' : ''
      if (armed !== state.armed) set({armed})
    },
    up(id) {
      if (id !== pointer) return
      if (state.phase === 'starting') { if (!lockOnStart) released = true; return }
      if (state.phase === 'recording' && !state.locked) finish()
    },
    // pointercancel, lost capture, blur, hidden tab, Escape: throw the recording away
    cancel() {
      if (disposed) return
      if (state.phase === 'starting' || state.phase === 'recording') { drop(); idle('') }
    },
    send() { if (state.phase === 'recording' && state.locked) finish() },
    retry() { if (state.phase === 'failed') submit() },
    discard() { if (state.phase === 'failed' && !sending) { clip = null; key = ''; idle('') } },
    dispose() { disposed = true; drop(); clip = null }
  }
}
