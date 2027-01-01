// Browser side of the voice recorder: getUserMedia + MediaRecorder + a light level meter.
// Tracks are stopped the moment recording ends or is aborted.
const TYPES = ['audio/webm', 'audio/mp4', 'audio/ogg']
export const supported = () => Boolean(window.MediaRecorder && navigator.mediaDevices?.getUserMedia)

export function getStream() {
  if (!supported()) return Promise.reject(new Error('unsupported'))
  return navigator.mediaDevices.getUserMedia({audio: true})
}
export const release = stream => stream.getTracks().forEach(t => t.stop())

export function record(stream) {
  const mimeType = TYPES.find(x => MediaRecorder.isTypeSupported(x))
  const started = performance.now()
  const chunks = [], samples = []
  let level = 0, context, timer, recorder, finished = false
  const end = () => {
    finished = true
    clearInterval(timer)
    release(stream)
    if (context && context.state !== 'closed') context.close().catch(() => {})
  }
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext
    if (Ctx) {
      context = new Ctx()
      const analyser = context.createAnalyser()
      analyser.fftSize = 256
      context.createMediaStreamSource(stream).connect(analyser)
      const data = new Uint8Array(analyser.frequencyBinCount)
      timer = setInterval(() => {
        analyser.getByteTimeDomainData(data)
        const energy = Math.sqrt(data.reduce((s, v) => s + ((v - 128) / 128) ** 2, 0) / data.length)
        level = Math.min(1, energy * 4)
        samples.push(level)
      }, 65)
      context.resume().catch(() => {})
    }
  } catch { /* recording works without the meter */ }
  if (!mimeType) { end(); throw new Error('unsupported') }
  recorder = new MediaRecorder(stream, {mimeType, audioBitsPerSecond: 48000})
  recorder.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data) }
  recorder.start()
  return {
    level: () => level,
    abort() {
      if (finished) return
      recorder.ondataavailable = null; recorder.onstop = null
      try { if (recorder.state !== 'inactive') recorder.stop() } catch { /* already stopped */ }
      end()
    },
    stop: () => new Promise((resolve, reject) => {
      recorder.onstop = () => {
        end()
        const blob = new Blob(chunks, {type: mimeType})
        if (!blob.size || blob.size > 1500000) return resolve(null)
        const reader = new FileReader()
        reader.onerror = () => reject(new Error('read'))
        reader.onload = () => {
          const rate = Math.max(1, samples.length / 26)
          const bars = Array.from({length: Math.min(26, samples.length)}, (_, i) =>
            Math.round(Math.max(...samples.slice(Math.floor(i * rate), Math.max(Math.floor(i * rate) + 1, Math.floor((i + 1) * rate)))) * 100))
          const seconds = Math.min(45, Math.max(1, Math.round((performance.now() - started) / 1000)))
          resolve({name: 'voice.' + mimeType.split('/')[1], data: String(reader.result).split(',')[1], bars, seconds})
        }
        reader.readAsDataURL(blob)
      }
      try { if (recorder.state !== 'inactive') recorder.stop(); else recorder.onstop() } catch (e) { end(); reject(e) }
    })
  }
}
