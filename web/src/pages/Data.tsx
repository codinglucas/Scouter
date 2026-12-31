import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { TEMPLATE_COLUMNS } from '../ownfile.ts'
import { useStore } from '../store.tsx'

const TEMPLATE = `${TEMPLATE_COLUMNS.join(',')}
Example Striker,Example FC,Example League,ST,24,2310,14,4,71,28,520,63,18,9,12,140
Example Keeper,Example FC,Example League,GK,29,2700,0,0,0,0,810,0,1,4,0,20
`

export default function Data() {
  const { pool, warnings, loadFile, useOpenData: backToOpen } = useStore()
  const [error, setError] = useState('')
  const [over, setOver] = useState(false)
  const go = useNavigate()
  const own = pool.data.own

  async function take(file: File | undefined) {
    if (!file) return
    setError('')
    if (file.size > 15e6) return setError('That file is over 15 MB. Export fewer columns or one league at a time.')
    try {
      if (!loadFile(await file.text(), file.name).length) go('/')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The file could not be read.')
    }
  }

  return (
    <div className="page narrow">
      <h1>Use your own data</h1>
      <p className="lead">
        Any team, any league, any season: load a CSV with one row per player. Scouter rates everyone in it the same way and recommends
        from that pool. The file is read in your browser and never uploaded.
      </p>
      <label
        className={over ? 'drop over' : 'drop'} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); void take(e.dataTransfer.files[0]) }}
      >
        <input type="file" accept=".csv,text/csv,text/plain" onChange={(e) => { void take(e.target.files?.[0]); e.target.value = '' }} />
        <b>Choose a CSV file</b> or drop it here
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      {own && (
        <div className="notice" role="status">
          <p><b>{pool.data.season}</b> is loaded: {pool.data.players.length.toLocaleString('en')} players, {pool.data.clubs.length} teams.</p>
          {warnings.length > 0 && <ul>{warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
          <button type="button" className="primary" onClick={() => go('/')}>Choose a team</button>{' '}
          <button type="button" className="text" onClick={backToOpen}>Go back to the built-in data</button>
        </div>
      )}
      <h2>What the file needs</h2>
      <p>
        <b>Required:</b> name, team, position, minutes. <b>For ratings:</b> goals, assists, shots, key_passes, passes, dribbles, tackles,
        interceptions, as season totals. <b>Optional:</b> league, age, crosses, aerials.
      </p>
      <p>
        Include the whole league, not only your team. Players are compared with others in the same position and league, so it does not
        matter which provider the numbers come from, as long as it is one provider per file.
      </p>
      <p><a className="button" download="scouter-template.csv" href={`data:text/csv;charset=utf-8,${encodeURIComponent(TEMPLATE)}`}>Download the template</a></p>
      <p className="small">Only load data you have the right to use. Many football sites do not allow copying their statistics.</p>
    </div>
  )
}
