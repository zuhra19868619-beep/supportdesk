import {api} from './api'
export async function download(id,comment){
  const file=await api('/chats/'+id+'/download/?comment='+comment)
  const bytes=Uint8Array.from(atob(file.data), c=>c.charCodeAt(0))
  const url=URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}))
  const link=document.createElement('a')
  link.href=url
  link.download=file.name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),30000)
}
