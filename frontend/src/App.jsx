import { useState } from 'react'
import Leaderboard from './components/Leaderboard'
import SiteManager from './components/SiteManager'
import ScraperControl from './components/ScraperControl'
import BenchmarkTab from './components/BenchmarkTab'
import './App.css'

const TABS = [
  { id: 'leaderboard', label: 'Leaderboard' },
  { id: 'scraper', label: 'Scraper' },
  { id: 'sites', label: 'Sites' },
  { id: 'benchmark', label: 'Benchmark' },
]

function App() {
  const [tab, setTab] = useState('leaderboard')

  return (
    <div className="app">
      <header className="app-header">
        <h1>Celebrity News Tracker</h1>
        <nav className="tab-nav">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`tab-btn ${tab === t.id ? 'active' : ''}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>
      <main className="app-main">
        {tab === 'leaderboard' && <Leaderboard />}
        {tab === 'scraper' && <ScraperControl />}
        {tab === 'sites' && <SiteManager />}
        {tab === 'benchmark' && <BenchmarkTab />}
      </main>
    </div>
  )
}

export default App
