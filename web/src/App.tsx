import { HashRouter, Link, NavLink, Outlet, Route, Routes } from 'react-router-dom'
import Data from './pages/Data.tsx'
import Home from './pages/Home.tsx'
import Method from './pages/Method.tsx'
import TeamPage from './pages/Team.tsx'
import { StoreProvider, useStore } from './store.tsx'

function Shell() {
  const { pool } = useStore()
  return (
    <>
      <header className="top">
        <Link to="/" className="brand">Scouter</Link>
        <nav aria-label="Main">
          <NavLink to="/" end>Clubs</NavLink>
          <NavLink to="/data">Your data</NavLink>
          <NavLink to="/method">How it works</NavLink>
        </nav>
      </header>
      <main><Outlet /></main>
      <footer>
        {pool.data.own ? (
          <p>Showing your file “{pool.data.season}”. It stays in this browser.</p>
        ) : pool.data.live ? (
          <p>
            Match data: <a href="https://highlightly.net">Highlightly</a>, aggregated and modelled by Scouter. The model is trained on{' '}
            <a href="https://doi.org/10.6084/m9.figshare.c.4415000">Wyscout match events 2017/18</a>, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.
            Ages and club colours: Wikidata, CC0.
          </p>
        ) : (
          <p>
            Data: <a href="https://doi.org/10.6084/m9.figshare.c.4415000">Pappalardo et al., Wyscout match events 2017/18</a>,{' '}
            <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>, aggregated and modelled by Scouter. Also openfootball
            and Wikidata, CC0.
          </p>
        )}
        <p>Free and open source. Not affiliated with any club, league or data provider.</p>
      </footer>
    </>
  )
}

export default function App() {
  return (
    <StoreProvider>
      <HashRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/" element={<Home />} />
            <Route path="/team/:id" element={<TeamPage />} />
            <Route path="/data" element={<Data />} />
            <Route path="/method" element={<Method />} />
            <Route path="*" element={<div className="page"><h1>Page not found</h1><p><Link to="/">Choose a club</Link></p></div>} />
          </Route>
        </Routes>
      </HashRouter>
    </StoreProvider>
  )
}
