const storage = localStorage
export const signedIn = !!storage.getItem('access')

export function save(tokens) {
  storage.setItem('access', tokens.access)
  storage.setItem('refresh', tokens.refresh)
}

export function leave() {
  for (const name of ['access', 'refresh', 'active']) storage.removeItem(name)
  location.reload()
}

export function remember(id) {
  storage.setItem('active', String(id))
}

export function remembered() {
  return Number(storage.getItem('active')) || 0
}

let refreshing
async function renew() {
  const refresh = storage.getItem('refresh')
  if (!refresh) return leave()
  const response = await fetch('/api/token/refresh/', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({refresh}),
  })
  if (response.status === 401 || response.status === 400) return leave()
  if (!response.ok) throw Error('Сервер не отвечает. Повторите позже.')
  const data = await response.json()
  if (storage.getItem('refresh') !== refresh) throw Error('Сессия изменилась')
  save({access:data.access, refresh:data.refresh || refresh})
}

export async function api(path, options = {}) {
  const open = path==='/register/' || path.startsWith('/token/') || path.startsWith('/signin/')
  const access = open ? null : storage.getItem('access')
  const run = token => fetch('/api' + path, {
    ...options, headers: {'Content-Type': 'application/json', ...(token && {Authorization:'Bearer ' + token})},
  }).catch(() => {throw Error('Нет связи с сервером. Проверьте интернет.')})
  let res = await run(access)
  if (res.status === 401 && access) {
    if (storage.getItem('access') === access) {
      refreshing ??= renew().finally(() => { refreshing = null })
      await refreshing
    }
    const next = storage.getItem('access')
    if (!next) throw Error('Сессия завершена')
    res = await run(next)
    if (res.status === 401) return leave()
  }
  const data = await res.json().catch(() => ({}))
  if (res.status === 429 && !open) throw Error('Слишком много запросов. Повторите чуть позже.')
  if (!res.ok) throw Object.assign(Error(data.detail || Object.values(data).flat().join(' ') || 'Запрос не выполнен'), {status:res.status,restart:data.restart===true,retryAfter:Number(data.retry_after||res.headers.get('Retry-After'))||0})
  return data
}

export const post = (path, data) => api(path, {method:'POST',body:JSON.stringify(data)})
