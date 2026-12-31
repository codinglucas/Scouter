import { useEffect, useState, type ReactNode } from 'react'
import { useStore } from '../store.tsx'

interface Report {
  action_value: { split_date: string; test_actions: number; score: { model: string; auc: number; log_loss: number }[] }
  rating: {
    players: number
    forecast: { model: string; rmse: number; correlation: number }[]
    calibration: { said: number; happened: number; pairs: number }[]
    movers: { players: number; rmse: Record<string, number> }
  }
  backtest?: {
    signings: { count: number; candidates_each: number; within_reach: number; rankings: { name: string; average_percentile: number; error: number }[] }
    sales: { players: number; left: number; auc: { name: string; auc: number }[]; by_call: { call: string; players: number; left: number }[] }
  }
}

/** Horizontal bars with the value written at the end of each one. */
function Bars({ rows, max, format }: { rows: [string, number][]; max: number; format: (v: number) => string }) {
  return (
    <ul className="bars">
      {rows.map(([name, v]) => (
        <li key={name} className={name.startsWith('Scouter') ? 'ours' : ''} title={`${name}: ${format(v)}`}>
          <span>{name}</span>
          <span className="track"><i style={{ width: `${Math.max(0, (v / max) * 100)}%` }} /></span>
          <b>{format(v)}</b>
        </li>
      ))}
    </ul>
  )
}

const Block = ({ title, children }: { title: string; children: ReactNode }) => <section className="card block"><h2>{title}</h2>{children}</section>
const percent = (v: number) => `${Math.round(v * 100)}%`

export default function Method() {
  const { pool } = useStore()
  const [r, setR] = useState<Report | null>(null)
  useEffect(() => {
    void fetch(`${import.meta.env.BASE_URL}data/evaluation.json`).then((x) => x.json()).then(setR).catch(() => setR(null))
  }, [])
  return (
    <div className="page method">
      <h1>How it works</h1>
      <p className="lead">Scouter gives opinions from data. This page shows how it forms them and how often they hold up.</p>
      <ol className="steps">
        <li><b>Value every action.</b> A model reads 2.9 million passes, duels and shots and estimates how each one changed the chance of scoring or conceding.</li>
        <li><b>Rate each player.</b> Passing, carrying, chances, finishing and saves are rated apart, against others in the position. Few minutes pull a rating towards average. Part of the credit goes to the club, not the player.</li>
        <li><b>Find the gaps.</b> Each starter is compared with the regulars of the league. Age and missing backups add urgency.</li>
        <li><b>Judge the fit.</b> The style of a player is compared with how your team and league play in that position.</li>
      </ol>

      <p className="small">
        The model is trained and tested on 2017/18, the open season with every action recorded. Current players only have match totals, so they
        are rated by its smaller version: “eight basic stats” in the first chart.
      </p>

      {r && (
        <div className="blocks">
          <Block title="Do ratings predict what comes next?">
            <p>We rated {r.rating.players.toLocaleString('en')} players on the first half of the season, then compared with the second. Higher is better; 0 means no link.</p>
            <Bars rows={r.rating.forecast.map((f) => [f.model, f.correlation])} max={0.5} format={(v) => v.toFixed(2)} />
            <p className="small">“Unseen league” is the case of your own file: the model never saw that league. Football is noisy, so treat ratings as evidence, not proof.</p>
          </Block>
          <Block title="Is “75% likely to be better” right 75% of the time?">
            <p>Pairs of players in the same position, judged by the second half of the season.</p>
            <table>
              <thead><tr><th>Scouter said</th><th>It happened</th><th>Pairs</th></tr></thead>
              <tbody>{r.rating.calibration.map((c) => <tr key={c.said}><td>{percent(c.said)}</td><td>{percent(c.happened)}</td><td>{c.pairs.toLocaleString('en')}</td></tr>)}</tbody>
            </table>
            <p className="small">Close, and slightly overconfident above 80%.</p>
          </Block>
          {r.backtest && (
            <>
              <Block title="Do real clubs sign the players it suggests?">
                <p>
                  For {r.backtest.signings.count} real signings in summer 2018, we ranked the player among about {r.backtest.signings.candidates_each} candidates.
                  50% is what guessing gets.
                </p>
                <Bars rows={r.backtest.signings.rankings.map((x) => [x.name, x.average_percentile])} max={1} format={percent} />
                <p className="small">Better than guessing, but only a little (margin of error ±{Math.round((r.backtest.signings.rankings.at(-1)?.error ?? 0) * 200)} points), and no better than team fit alone. Clubs also weigh price, contracts and wishes that no open data has.</p>
              </Block>
              <Block title="Does the sell advice match who left?">
                <p>Of {r.backtest.sales.players.toLocaleString('en')} players, {percent(r.backtest.sales.left)} changed club that summer.</p>
                <table>
                  <thead><tr><th>Advice</th><th>Players</th><th>Really left</th></tr></thead>
                  <tbody>{r.backtest.sales.by_call.map((c) => <tr key={c.call}><td>{c.call}</td><td>{c.players.toLocaleString('en')}</td><td>{percent(c.left)}</td></tr>)}</tbody>
                </table>
                <p className="small">Hardly. Clubs often lose their best players, not the ones they should move on. Read this as a review of the squad, not a forecast.</p>
              </Block>
            </>
          )}
        </div>
      )}

      <section>
        <h2>What it cannot see</h2>
        <ul className="plain">
          <li><b>The last few days.</b> Current players are refreshed once a day, and a player who moves changes club here after a first match there.</li>
          <li><b>How leagues compare.</b> Few matches are played between leagues, so the gap between them is a rough estimate.</li>
          <li><b>Good defending.</b> The value of defensive actions did not repeat from one half of the season to the other, so it is left out of ratings. Defenders are judged mostly on what they do with the ball.</li>
          <li><b>Work off the ball.</b> Pressing, runs and positioning are not in the data, so hard-working forwards can look worse than they are.</li>
          <li><b>Money.</b> Fees, wages and contract lengths have no open source, so the advice ignores them.</li>
          <li><b>People.</b> Injuries, character and whether a player would come.</li>
        </ul>
      </section>
      <section>
        <h2>Sources and licences</h2>
        <ul className="plain">
          {pool.data.sources.map((s) => (
            <li key={s.name}><b><a href={s.url}>{s.name}</a></b> (<a href={s.licence_url}>{s.licence}</a>). {s.used_for}. <span>{s.credit}</span></li>
          ))}
        </ul>
        <p>There are no club badges or player photos, because those belong to their owners. The shape on each team page is drawn from how the team plays.</p>
      </section>
    </div>
  )
}
