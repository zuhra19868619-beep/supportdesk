function exportSheet(rows){
  const doc=document.implementation.createDocument("urn:schemas-microsoft-com:office:spreadsheet","Workbook")
  const ns=doc.documentElement.namespaceURI
  doc.documentElement.setAttributeNS("http://www.w3.org/2000/xmlns/","xmlns:ss",ns)
  const add=(p,name)=>p.appendChild(doc.createElementNS(ns,name))
  const sheet=add(doc.documentElement,"Worksheet")
  sheet.setAttributeNS(ns,"ss:Name","SupportDesk")
  const table=add(sheet,"Table")
  for(const cells of rows){
    const row=add(table,"Row")
    for(const value of cells){
      const cell=add(add(row,"Cell"),"Data")
      cell.setAttributeNS(ns,"ss:Type",typeof value==="number"?"Number":"String")
      cell.textContent=String(value)
    }
  }
  const content=new XMLSerializer().serializeToString(doc)
  const url=URL.createObjectURL(new Blob([content],{type:"application/xml"}))
  const a=document.createElement("a")
  a.href=url;a.download="SupportDesk.xml";a.click()
  setTimeout(()=>URL.revokeObjectURL(url),5000)
}

function printSheet(rows){
  const w=window.open("","_blank")
  if(!w)return alert("Разрешите всплывающие окна для печати")
  w.opener=null
  const d=w.document
  d.title="SupportDesk"
  const table=d.body.appendChild(d.createElement("table"))
  table.style.cssText="font:14px sans-serif;width:100%;border-spacing:8px"
  for(const cells of rows){
    const row=table.insertRow()
    for(const value of cells)row.insertCell().textContent=String(value)
  }
  w.print()
}

export default function Report({data,jump}){
  const rows=[
    ["SupportDesk",data.start,data.end],
    ["Обращения",data.total],["Решено за период",data.solved],
    ["Предыдущий период",data.previousStart,data.previousEnd],["Обращения",data.previous],
    ["Изменение %",data.change??"—"],["Средняя оценка",data.stars??"—"],
    ["Клиенты с повторными обращениями",data.repeats],
    ["Категория","Чаты"],...data.categories.map(x=>[x.category__name,x.n]),
    ["Час · Самарканд","Чаты"],...data.hours.map(x=>[x.hour,x.n]),
    ["Первый сотрудник","Чаты","Ответ, с"],...data.staff.map(x=>[x.agent,x.n,x.seconds])]
  return <details>
    <summary>Пиковые часы, сотрудники и экспорт</summary>
    <button onClick={()=>exportSheet(rows)}>Excel XML</button>
    <button onClick={()=>printSheet(rows)}>Печать / PDF</button>
    <p>Часы · Самарканд</p>
    {[...data.hours].sort((a,b)=>a.hour-b.hour).map(x=><label key={x.hour} title={x.n+" обращений"}>{x.hour}:00 <progress value={x.n} max={data.hours[0].n}/> {x.n}</label>)}
    {data.staff.length?<div style={{overflowX:"auto"}}><table>
      <thead><tr><th>Первый ответ</th><th>Чаты</th><th>Среднее, с</th></tr></thead>
      <tbody>{data.staff.map(x=><tr key={x.agent}><td>{x.agent}</td><td>{x.n}</td><td>{x.seconds}</td></tr>)}</tbody>
    </table></div>:<p>Нет ответов сотрудников</p>}
    {data.links.map(id=><button key={id} onClick={()=>jump(id)}>#{id}</button>)}
  </details>
}
