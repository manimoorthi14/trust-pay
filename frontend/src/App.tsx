import { useEffect, useState, FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import axios from 'axios'
import { ShieldCheck } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import './index.css'

const api = axios.create({ baseURL: '/api' })
api.interceptors.request.use(c => { const t = sessionStorage.getItem('t'); if (t) c.headers.Authorization = `Bearer ${t}`; return c })
const msg = (e: any) => typeof e.response?.data?.detail === 'string' ? e.response.data.detail : 'Request failed. Check the inputs and that the backend is running.'

function useGet(url: string, v = 0) {
  const [data, set] = useState<any>(), [error, err] = useState('')
  useEffect(() => { set(undefined); api.get(url).then(r => set(r.data)).catch(e => err(msg(e))) }, [url, v])
  return { data, error }
}
const Wait = ({ error }: { error: string }) => <p>{error || 'Loading…'}</p>
function Table({ rows, cols, action }: { rows: any[], cols: string[], action?: (r: any) => React.ReactNode }) {
  if (!rows.length) return <p className="card">Nothing here yet. Analyze a transaction to add one.</p>
  return <div className="card"><table className="w-full text-sm"><thead><tr>{cols.map(c => <th key={c}>{c.replaceAll('_', ' ')}</th>)}</tr></thead>
    <tbody>{rows.map(r => <tr key={r.id} className="border-t">{cols.map(c => <td key={c}>{c === 'probability' ? (r[c] * 100).toFixed(1) + '%' : String(r[c])}</td>)}{action && <td>{action(r)}</td>}</tr>)}</tbody></table></div>
}
const Chart = ({ title, data, x = 'name', y = 'value' }: any) => <div className="card"><h2>{title}</h2>
  <ResponsiveContainer height={220}><BarChart data={data}><XAxis dataKey={x} /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey={y} fill="#1d4ed8" /></BarChart></ResponsiveContainer></div>

function Dashboard() {
  const s = useGet('/dashboard/stats'), c = useGet('/dashboard/charts')
  if (!s.data || !c.data) return <Wait error={s.error || c.error} />
  return <><div className="grid grid-cols-2 lg:grid-cols-4 gap-3">{Object.entries<number>(s.data).map(([k, v]) =>
    <div className="card" key={k}><p className="text-sm text-slate-500">{k.replaceAll('_', ' ')}</p><b className="text-2xl">{k === 'flagged_rate' ? (v * 100).toFixed(1) + '%' : Math.round(v).toLocaleString()}</b></div>)}</div>
    <div className="grid md:grid-cols-2 gap-3"><Chart title="Daily transactions" data={c.data.daily} x="day" y="total" /><Chart title="Daily fraud" data={c.data.daily} x="day" y="fraud" />
      <Chart title="Risk categories" data={c.data.risk} /><Chart title="Payment methods" data={c.data.methods} /></div></>
}

const options: Record<string, string[]> = { transaction_type: ['purchase', 'transfer', 'withdrawal'], payment_method: ['upi', 'card', 'netbanking', 'wallet'], location: ['domestic', 'international'], device: ['known', 'new'] }
function Analyze() {
  const [f, set] = useState<any>({ amount: 2500, transaction_type: 'purchase', hour: 14, payment_method: 'upi', location: 'domestic', device: 'known', account_age_days: 400, previous_count: 40, failed_count: 0, frequency_24h: 3 })
  const [r, res] = useState<any>(), [error, err] = useState(''), [busy, wait] = useState(false)
  const send = async (e: FormEvent) => { e.preventDefault(); wait(true); err(''); res(undefined); try { res((await api.post('/fraud/predict', f)).data) } catch (x) { err(msg(x)) } wait(false) }
  return <><form onSubmit={send} className="card grid sm:grid-cols-2 gap-3">{Object.keys(f).map(k => <label key={k}>{k.replaceAll('_', ' ')}
    {options[k] ? <select value={f[k]} onChange={e => set({ ...f, [k]: e.target.value })}>{options[k].map(o => <option key={o}>{o}</option>)}</select>
      : <input type="number" required min="0" step={k === 'amount' ? '0.01' : '1'} value={f[k]} onChange={e => set({ ...f, [k]: e.target.value === '' ? '' : +e.target.value })} />}</label>)}
    <button disabled={busy}>{busy ? 'Analyzing…' : 'Analyze transaction'}</button></form>
    {error && <p role="alert">{error}</p>}
    {r && <div className="card"><h2 className="text-xl">{r.category} risk: {r.risk_score}/100</h2><p>Prediction: {r.prediction}. Model probability: {(r.probability * 100).toFixed(1)}%.</p>
      <p>Indicators: {r.factors.join(', ') || 'none'}. Action: {r.action}.</p><p className="text-sm text-slate-500">Risk score combines probability with rule points, so the two numbers differ.</p></div>}</>
}

function History() {
  const [page, go] = useState(1), [cat, pick] = useState('')
  const { data, error } = useGet(`/transactions?page=${page}${cat && '&category=' + cat}`)
  const download = async () => { const r = await api.get('/export', { responseType: 'blob' }); const a = document.createElement('a'); a.href = URL.createObjectURL(r.data); a.download = 'transactions.csv'; a.click() }
  if (!data) return <Wait error={error} />
  return <><div className="flex gap-2"><select value={cat} onChange={e => { pick(e.target.value); go(1) }}><option value="">All risk levels</option><option>LOW</option><option>MEDIUM</option><option>HIGH</option></select><button onClick={download}>Export CSV</button></div>
    <Table rows={data.items} cols={['id', 'created_at', 'amount', 'payment_method', 'prediction', 'probability', 'risk_score', 'category']} />
    <div className="flex gap-2"><button disabled={page === 1} onClick={() => go(page - 1)}>Previous</button><button disabled={page * 20 >= data.total} onClick={() => go(page + 1)}>Next</button></div></>
}

function Alerts({ admin }: { admin: boolean }) {
  const [v, bump] = useState(0), { data, error } = useGet('/fraud/alerts', v)
  if (!data) return <Wait error={error} />
  const mark = async (id: number, status: string) => { await api.patch(`/fraud/alerts/${id}`, { status }); bump(v + 1) }
  return <Table rows={data} cols={['id', 'transaction_id', 'severity', 'status', 'created_at']} action={admin ? r => <><button onClick={() => mark(r.id, 'reviewed')}>Review</button> <button onClick={() => mark(r.id, 'resolved')}>Resolve</button></> : undefined} />
}

function Models({ admin }: { admin: boolean }) {
  const [v, bump] = useState(0), [note, say] = useState(''), { data, error } = useGet('/ml/performance', v)
  if (!data) return <Wait error={error} />
  const upload = async (file?: File) => { if (!file) return; say('Training…'); const body = new FormData(); body.append('file', file)
    try { const r = (await api.post('/dataset/train', body)).data; say(`Trained on ${r.rows} rows (${r.fraud} fraud). Best: ${r.best}`); bump(v + 1) } catch (e) { say(msg(e)) } }
  const rows = Object.entries<any>(data.results).map(([name, m]) => ({ id: name, model: name, ...Object.fromEntries(['precision', 'recall', 'f1', 'roc_auc', 'pr_auc', 'accuracy'].map(k => [k, m[k].toFixed(3)])), confusion: JSON.stringify(m.confusion_matrix) }))
  return <><p>Active: {data.name}, trained on {data.data} data.</p><Table rows={rows} cols={Object.keys(rows[0]).slice(1)} />
    {admin && <label className="card block">Upload a training CSV<input type="file" accept=".csv" onChange={e => upload(e.target.files?.[0])} /></label>}<p>{note}</p></>
}

function App() {
  const [user, setUser] = useState<any>(), [tab, setTab] = useState('Dashboard'), [error, err] = useState(''), [join, setJoin] = useState(false)
  const load = () => api.get('/auth/me').then(r => setUser(r.data)).catch(() => sessionStorage.clear())
  useEffect(() => { if (sessionStorage.getItem('t')) load() }, [])
  const submit = async (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); err(''); const f = new FormData(e.currentTarget)
    try { if (join) await api.post('/auth/register', Object.fromEntries(f))
      const r = await api.post('/auth/login', new URLSearchParams({ username: String(f.get('email')), password: String(f.get('password')) }))
      sessionStorage.setItem('t', r.data.access_token); await load() } catch (x) { err(msg(x)) } }
  if (!user) return <main className="min-h-screen grid place-items-center bg-slate-950 p-4"><form onSubmit={submit} className="card w-full max-w-sm grid gap-3">
    <h1 className="text-2xl flex gap-2 items-center"><ShieldCheck />TrustPay</h1><p className="text-sm">Academic simulation with synthetic data.</p>
    <input name="email" type="email" placeholder="Email" required /><input name="password" type="password" placeholder="Password (8+ characters)" minLength={8} required />
    <button>{join ? 'Create account' : 'Log in'}</button><button type="button" onClick={() => setJoin(!join)}>{join ? 'I have an account' : 'New user'}</button><p role="alert">{error}</p></form></main>
  const admin = user.role === 'admin'
  return <div className="md:flex min-h-screen"><nav className="bg-slate-950 p-3 flex md:flex-col gap-1 overflow-x-auto md:w-52">
    <b className="text-white p-2">TrustPay</b>{['Dashboard', 'Analyze', 'History', 'Alerts', 'Models'].map(t => <button key={t} onClick={() => setTab(t)} className={tab === t ? '' : '!bg-transparent'}>{t}</button>)}
    <button className="!bg-transparent" onClick={() => { sessionStorage.clear(); setUser(undefined) }}>Log out</button></nav>
    <main className="flex-1 min-w-0 p-4 space-y-3"><h1 className="text-2xl">{tab}</h1>
      {tab === 'Dashboard' ? <Dashboard /> : tab === 'Analyze' ? <Analyze /> : tab === 'History' ? <History /> : tab === 'Alerts' ? <Alerts admin={admin} /> : <Models admin={admin} />}</main></div>
}
createRoot(document.getElementById('root')!).render(<App />)
