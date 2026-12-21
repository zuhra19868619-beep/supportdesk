const storage = localStorage
const guest = !storage.access
const prefix = guest ? 'visitor_' : ''
const key = name => prefix + name
export const signedIn = !guest
export const hasSession = () => !!storage.getItem(key('access'))

export function save(tokens, visitor = false) {
  const p = visitor ? 'visitor_' : ''
  storage.setItem(p + 'refresh', tokens.refresh)
  storage.setItem(p + 'access', tokens.access)
}

export function leave() {
  for (const name of ['access', 'refresh', 'active']) storage.removeItem(key(name))
  location.reload()
}

export function remember(id) {
  storage.setItem(key('active'), String(id))
}

export function remembered() {
  return Number(storage.getItem(key('active'))) || 0
}

let refreshing
async function renew() {
  const refresh = storage.getItem(key('refresh'))
  if (!refresh) return leave()
  const response = await fetch('/api/token/refresh/', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({refresh}),
  })
  if (response.status === 401 || response.status === 400) return leave()
  if (!response.ok) throw Error('Сервер не отвечает. Повторите позже.')
  const data = await response.json()
  if (storage.getItem(key('refresh')) !== refresh) throw Error('Сессия изменилась')
  save({access:data.access, refresh:data.refresh || refresh}, guest)
}

export async function api(path, options = {}) {
  const open = ['/register/', '/token/'].includes(path)
  const access = open ? null : storage.getItem(key('access'))
  const run = token => fetch('/api' + path, {
    ...options, headers: {'Content-Type': 'application/json', ...(token && {Authorization:'Bearer ' + token})},
  }).catch(() => {throw Error('Нет связи с сервером. Проверьте интернет.')})
  let res = await run(access)
  if (res.status === 401 && access) {
    if (storage.getItem(key('access')) === access) {
      refreshing ??= renew().finally(() => { refreshing = null })
      await refreshing
    }
    const next = storage.getItem(key('access'))
    if (!next) throw Error('Сессия завершена')
    res = await run(next)
    if (res.status === 401) return leave()
  }
  const data = await res.json().catch(() => ({}))
  if (res.status === 429) throw Error('Слишком много запросов. Повторите чуть позже.')
  if (!res.ok) throw Object.assign(Error(data.detail || Object.values(data).flat().join(' ') || 'Запрос не выполнен'), {status:res.status})
  return data
}

export const post = (path, data) => api(path, {method:'POST',body:JSON.stringify(data)})
