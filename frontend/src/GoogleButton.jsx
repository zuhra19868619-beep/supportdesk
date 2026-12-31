import {useEffect,useRef,useState} from 'react'
import {post,save} from './api'

const SCRIPT = 'https://accounts.google.com/gsi/client'
let loading

function loadGoogle() {
  if (window.google?.accounts?.id) return Promise.resolve(window.google)
  loading ??= new Promise((resolve,reject)=>{
    const tag = document.createElement('script')
    tag.src = SCRIPT
    tag.async = true
    tag.onload = () => window.google?.accounts?.id ? resolve(window.google) : reject(Error())
    tag.onerror = () => reject(Error())
    document.head.appendChild(tag)
  }).catch(error=>{loading = null; document.querySelector(`script[src="${SCRIPT}"]`)?.remove(); throw error})
  return loading
}

async function freshNonce() {
  const response = await fetch('/api/signin/google/nonce/',{credentials:'same-origin'})
  if (!response.ok) throw Error()
  return (await response.json()).nonce
}

export default function GoogleButton({clientId,disabled,onError,onBusy}) {
  const box = useRef(null)
  const alive = useRef(true)
  const callbacks = useRef({onError,onBusy})
  const [state,setState] = useState('loading')
  const [working,setWorking] = useState(false)
  const [attempt,setAttempt] = useState(0)

  useEffect(()=>{callbacks.current = {onError,onBusy}})

  useEffect(()=>{
    alive.current = true
    return ()=>{alive.current = false}
  },[])

  useEffect(()=>{
    if (!clientId) return
    let stopped = false
    async function finish({credential}) {
      if (!alive.current) return
      setWorking(true); callbacks.current.onBusy(true); callbacks.current.onError('')
      try {
        const pair = await post('/signin/google/',{credential})
        if (!pair.access || !pair.refresh) throw Error('Не удалось войти через Google.')
        save(pair)
        location.reload()
      } catch(error) {
        if (!alive.current) return
        callbacks.current.onError(error.message || 'Не удалось войти через Google.')
        setWorking(false); setState('loading'); callbacks.current.onBusy(false)
        setAttempt(n=>n+1) // a nonce is single use: prepare a new button
      }
    }
    Promise.all([loadGoogle(),freshNonce()]).then(([google,nonce])=>{
      if (stopped || !box.current) return
      google.accounts.id.initialize({
        client_id: clientId, callback: finish, nonce, ux_mode: 'popup',
        auto_select: false, cancel_on_tap_outside: true, itp_support: true,
      })
      box.current.replaceChildren()
      google.accounts.id.renderButton(box.current,{
        type:'standard', theme:'filled_black', size:'large', text:'continue_with',
        shape:'pill', logo_alignment:'left', locale:'ru',
        width: Math.min(400,Math.max(220,Math.floor(box.current.parentElement.clientWidth))),
      })
      setState('ready')
    }).catch(()=>{ if (!stopped) setState('failed') })
    return ()=>{stopped = true}
  },[clientId,attempt])

  if (!clientId) return <button type="button" className="googleFallback" disabled>Продолжить с Google · недоступно</button>
  return <div className={'googleSlot '+state+(working?' working':'')} aria-busy={state==='loading'||working}>
    <div ref={box} className={'googleHost'+(disabled||working?' locked':'')} aria-hidden={disabled||working}/>
    {state==='loading' && <span className="googleLoading" role="status"><i className="spinner"/>Загружаем вход через Google…</span>}
    {state==='failed' && <button type="button" className="googleFallback" onClick={()=>{onError('');setState('loading');setAttempt(n=>n+1)}}>
      Не удалось загрузить Google. Повторить</button>}
    {working && <span className="googleLoading overlay" role="status"><i className="spinner"/>Входим…</span>}
  </div>
}
